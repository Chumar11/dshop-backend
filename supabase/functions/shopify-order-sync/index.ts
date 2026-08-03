import type { SupabaseClient } from "npm:@supabase/supabase-js@2";
import {
  assertNoError,
  authorizeCron,
  claimSync,
  finishSync,
  getAdminClient,
  getStores,
  gid,
  jsonResponse,
  log,
  money,
  safeError,
  shopifyGraphql,
  type ShopifyStore,
  type SyncCounts,
  type WarehouseMapping,
} from "../_shared/runtime.ts";

const JOB_NAME = "shopify-order-sync";
const CUTOFF = new Date("2025-02-18T14:00:00.000Z"); // 2025-02-19 00:00 Australia/Brisbane

const ORDERS_QUERY = `
  query Orders($first: Int!, $after: String, $query: String!) {
    orders(first: $first, after: $after, query: $query) {
      pageInfo { hasNextPage endCursor }
      edges {
        node {
          id name cancelledAt clientIp closedAt createdAt updatedAt email note sourceName
          taxesIncluded currencyCode displayFinancialStatus
          fulfillments { displayStatus location { id } }
          totalPriceSet { shopMoney { amount } }
          subtotalPriceSet { shopMoney { amount } }
          totalTaxSet { shopMoney { amount } }
          totalDiscountsSet { shopMoney { amount } }
          shippingAddress { firstName lastName company address1 address2 city province country zip phone }
          billingAddress { firstName lastName company address1 address2 city province country zip phone }
          shippingLines(first: 5) {
            edges { node { price taxLines { title priceSet { shopMoney { amount } } } title } }
          }
          lineItems(first: 100) {
            edges {
              node {
                id title sku quantity fulfillableQuantity fulfillmentStatus
                originalUnitPriceSet { shopMoney { amount } }
                discountedTotalSet { shopMoney { amount } }
                taxLines { title rate priceSet { shopMoney { amount } } }
                customAttributes { key value }
              }
            }
          }
          transactions { id gateway kind status amountSet { shopMoney { amount } } processedAt }
        }
      }
    }
  }
`;

type Address = {
  firstName?: string | null; lastName?: string | null; company?: string | null;
  address1?: string | null; address2?: string | null; city?: string | null;
  province?: string | null; country?: string | null; zip?: string | null; phone?: string | null;
};

type OrderNode = {
  id: string; name?: string | null; cancelledAt?: string | null; clientIp?: string | null;
  closedAt?: string | null; createdAt?: string | null; updatedAt?: string | null;
  email?: string | null; note?: string | null; sourceName?: string | null; taxesIncluded?: boolean | null;
  displayFinancialStatus?: string | null;
  fulfillments?: Array<{ displayStatus?: string | null; location?: { id?: string | null } | null }>;
  totalPriceSet?: { shopMoney?: { amount?: string } }; subtotalPriceSet?: { shopMoney?: { amount?: string } };
  totalTaxSet?: { shopMoney?: { amount?: string } }; totalDiscountsSet?: { shopMoney?: { amount?: string } };
  shippingAddress?: Address | null; billingAddress?: Address | null;
  shippingLines?: { edges?: Array<{ node: { price?: string; title?: string | null; taxLines?: Array<{ title?: string; priceSet?: { shopMoney?: { amount?: string } } }> } }> };
  lineItems?: { edges?: Array<{ node: {
    id: string; title?: string | null; sku?: string | null; quantity?: number | null;
    fulfillableQuantity?: number | null; fulfillmentStatus?: string | null;
    originalUnitPriceSet?: { shopMoney?: { amount?: string } };
    discountedTotalSet?: { shopMoney?: { amount?: string } };
    taxLines?: Array<{ title?: string | null; rate?: number | null; priceSet?: { shopMoney?: { amount?: string } } }>;
    customAttributes?: Array<{ key?: string | null; value?: string | null }>;
  } }> };
  transactions?: Array<{ id?: string; gateway?: string | null; kind?: string | null; status?: string | null; amountSet?: { shopMoney?: { amount?: string } }; processedAt?: string | null }>;
};

function addressFields(prefix: "ship" | "bill", address: Address | null | undefined): Record<string, unknown> {
  const value = address ?? {};
  return {
    [`${prefix}_first_name`]: value.firstName ?? null,
    [`${prefix}_last_name`]: value.lastName ?? null,
    [`${prefix}_company`]: value.company ?? null,
    [`${prefix}_street_line_1`]: value.address1 ?? null,
    [`${prefix}_street_line_2`]: value.address2 ?? null,
    [`${prefix}_city`]: value.city ?? null,
    [`${prefix}_country`]: value.country ?? null,
    [`${prefix}_state`]: value.province ?? null,
    [`${prefix}_post_code`]: value.zip ?? null,
    [`${prefix}_phone`]: value.phone ?? null,
    [`${prefix}_fax`]: null,
  };
}

function warehouseForOrder(store: ShopifyStore, order: OrderNode): WarehouseMapping | null {
  for (const fulfillment of order.fulfillments ?? []) {
    const fullId = fulfillment.location?.id;
    const locationId = gid(fullId);
    const mapping = store.warehouseMappings[locationId] ?? (fullId ? store.warehouseMappings[fullId] : undefined);
    if (mapping) return mapping;
  }
  return null;
}

async function deleteOldChildren(supabase: SupabaseClient, orderId: string): Promise<void> {
  const detached = await supabase
    .from("dashboard_orders")
    .update({ order_line_id: null, order_payment_id: null, sticky_note_id: null })
    .eq("order_id", orderId);
  assertNoError(detached.error, `Detach old order relationships ${orderId}`);
  for (const table of ["dashboard_orderline", "dashboard_extraoptions", "dashboard_orderpayment", "dashboard_stickynotes", "dashboard_ebay"]) {
    const removed = await supabase.from(table).delete().eq("order_id", orderId);
    assertNoError(removed.error, `Delete old ${table} rows for ${orderId}`);
  }
}

async function ensureOrderList(supabase: SupabaseClient, orderId: string, storeName: string): Promise<void> {
  const old = await supabase
    .from("orders_orderlist")
    .select("id")
    .eq("order_id", orderId)
    .eq("store", storeName)
    .maybeSingle();
  assertNoError(old.error, `Read order list ${orderId}`);
  if (!old.data) {
    const inserted = await supabase.from("orders_orderlist").insert({
      order_id: orderId.slice(0, 32),
      store: storeName,
      imported_at: new Date().toISOString(),
    });
    assertNoError(inserted.error, `Create order list ${orderId}`);
  }
}

async function syncOrder(supabase: SupabaseClient, store: ShopifyStore, order: OrderNode, counts: SyncCounts): Promise<void> {
  if (!order.updatedAt || new Date(order.updatedAt) < CUTOFF) return;
  const orderId = order.name || gid(order.id);
  if (!orderId) throw new Error("Shopify order has no usable ID");

  const financialStatus = (order.displayFinancialStatus ?? "").toLowerCase();
  const fulfillmentStatus = (order.fulfillments?.[0]?.displayStatus ?? "").toLowerCase();
  const shippingLines = order.shippingLines?.edges ?? [];
  const shippingTotal = shippingLines.reduce((sum, edge) => sum + Number(edge.node.price ?? 0), 0);
  const shippingTax = shippingLines.reduce(
    (sum, edge) => sum + (edge.node.taxLines ?? []).reduce((tax, row) => tax + Number(row.priceSet?.shopMoney?.amount ?? 0), 0),
    0,
  );
  const statusParts = [financialStatus, fulfillmentStatus].filter(Boolean).map((part) => part.replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase()));
  const salesChannel = !order.sourceName || order.sourceName === "web" ? "Shopify" : `Shopify (${order.sourceName})`;
  const orderFields: Record<string, unknown> = {
    order_id: orderId,
    shipping_option: shippingLines.at(-1)?.node.title ?? null,
    delivery_instruction: order.note ?? null,
    related_order_id: null,
    grand_total: money(order.totalPriceSet?.shopMoney?.amount),
    client_ip_address: order.clientIp ?? null,
    tax_inclusive: order.taxesIncluded ?? null,
    order_tax: money(order.totalTaxSet?.shopMoney?.amount),
    surcharge_total: null,
    surcharge_taxable: null,
    shipping_total: money(shippingTotal),
    shipping_tax: money(shippingTax),
    shipping_discount: money(order.totalDiscountsSet?.shopMoney?.amount),
    date_required: null,
    date_invoiced: order.createdAt?.slice(0, 10) ?? null,
    date_paid: financialStatus === "paid" ? order.updatedAt ?? null : null,
    date_placed: order.createdAt ?? null,
    date_updated: order.updatedAt,
    order_status: order.cancelledAt ? "Cancelled" : statusParts.join(" / ") || null,
    order_type: "Online",
    on_hold_type: null,
    email: order.email ?? null,
    username: order.email ?? null,
    sales_person: null,
    sales_channel: salesChannel,
    product_subtotal: money(order.subtotalPriceSet?.shopMoney?.amount),
    purchase_order_number: null,
    coupon_code: null,
    coupon_discount: null,
    complete_status: order.closedAt || (financialStatus === "paid" && fulfillmentStatus === "fulfilled")
      ? "Complete"
      : financialStatus && financialStatus !== "paid" ? "Incomplete" : null,
    ...addressFields("ship", order.shippingAddress),
    ...addressFields("bill", order.billingAddress),
  };
  for (let index = 1; index <= 10; index++) orderFields[`customer_ref_${index}`] = null;

  const existing = await supabase.from("dashboard_orders").select("id").eq("order_id", orderId).maybeSingle();
  assertNoError(existing.error, `Read order ${orderId}`);
  if (!existing.data) {
    orderFields.email_send = false;
    orderFields.feedback_mail_sent = false;
  }
  const saved = await supabase.from("dashboard_orders").upsert(orderFields, { onConflict: "order_id" });
  assertNoError(saved.error, `Upsert order ${orderId}`);
  counts[existing.data ? "ordersUpdated" : "ordersCreated"]++;

  await deleteOldChildren(supabase, orderId);
  const warehouse = warehouseForOrder(store, order);
  let firstLineId: number | null = null;
  for (const edge of order.lineItems?.edges ?? []) {
    const item = edge.node;
    let firstOptionId: number | null = null;
    for (const option of item.customAttributes ?? []) {
      if (!option.key || option.value === null || option.value === undefined) continue;
      const insertedOption = await supabase
        .from("dashboard_extraoptions")
        .insert({ order_id: orderId, name: option.key, value: String(option.value).slice(0, 50) })
        .select("id")
        .single();
      assertNoError(insertedOption.error, `Create line option ${orderId}`);
      firstOptionId ??= insertedOption.data.id;
      counts.options++;
    }
    const taxLine = item.taxLines?.at(-1);
    const fulfilled = item.fulfillmentStatus?.toLowerCase() === "fulfilled"
      ? item.quantity ?? 0
      : item.fulfillableQuantity === null || item.fulfillableQuantity === undefined
      ? null
      : (item.quantity ?? 0) - item.fulfillableQuantity;
    const insertedLine = await supabase.from("dashboard_orderline").insert({
      order_id: orderId,
      order_line_id: gid(item.id),
      sku: item.sku ?? "",
      product_name: item.title ?? "",
      quantity: item.quantity ?? 0,
      unit_price: money(item.originalUnitPriceSet?.shopMoney?.amount),
      product_discount: money(item.discountedTotalSet?.shopMoney?.amount),
      tax: taxLine ? money(taxLine.priceSet?.shopMoney?.amount) : null,
      tax_code: taxLine?.title ?? taxLine?.rate?.toString() ?? null,
      warehouse_id: warehouse?.warehouseId ?? null,
      warehouse_name: warehouse?.warehouseName ?? null,
      warehouse_reference: warehouse?.warehouseReference ?? null,
      shipping_method: null,
      shipping_tracking: null,
      quantity_shipped: fulfilled,
      coupon_discount: null,
      external_system_identifier: "Shopify",
      external_order_reference: orderId,
      external_order_line_reference: gid(item.id),
      extra_options_id: firstOptionId,
    }).select("id").single();
    assertNoError(insertedLine.error, `Create order line ${orderId}/${gid(item.id)}`);
    firstLineId ??= insertedLine.data.id;
    counts.lines++;
  }

  let paymentId: number | null = null;
  if (["paid", "partially_paid", "partially_refunded", "refunded"].includes(financialStatus)) {
    const transaction = order.transactions?.[0];
    const payment = await supabase.from("dashboard_orderpayment").insert({
      order_id: orderId,
      order_payment_id: transaction?.id ? gid(transaction.id) : orderId,
      payment_type: transaction?.gateway ?? transaction?.kind ?? financialStatus,
      amount: money(transaction?.amountSet?.shopMoney?.amount ?? order.totalPriceSet?.shopMoney?.amount),
      date_paid: transaction?.processedAt ?? (financialStatus === "paid" ? order.updatedAt : null),
    }).select("id").single();
    assertNoError(payment.error, `Create order payment ${orderId}`);
    paymentId = payment.data.id;
    counts.payments++;
  }

  let stickyId: number | null = null;
  if (order.note) {
    const sticky = await supabase.from("dashboard_stickynotes").insert({
      order_id: orderId,
      title: "Shopify Order Note",
      description: order.note,
    }).select("id").single();
    assertNoError(sticky.error, `Create sticky note ${orderId}`);
    stickyId = sticky.data.id;
    counts.notes++;
  }
  const linked = await supabase.from("dashboard_orders").update({
    order_line_id: firstLineId,
    order_payment_id: paymentId,
    sticky_note_id: stickyId,
  }).eq("order_id", orderId);
  assertNoError(linked.error, `Attach order relationships ${orderId}`);
  await ensureOrderList(supabase, orderId, salesChannel);
}

async function syncStore(supabase: SupabaseClient, store: ShopifyStore): Promise<SyncCounts | null> {
  const runToken = crypto.randomUUID();
  const runStartedAt = new Date().toISOString();
  const defaultLastRun = new Date(Date.now() - 60 * 60_000).toISOString();
  const claim = await claimSync(supabase, JOB_NAME, store.key, runToken, defaultLastRun);
  if (!claim.acquired) {
    log("warn", "sync_skipped_locked", { job: JOB_NAME, store: store.key });
    return null;
  }
  const counts: SyncCounts = { ordersCreated: 0, ordersUpdated: 0, lines: 0, payments: 0, options: 0, notes: 0, pages: 0 };
  try {
    let cursor: string | null = null;
    do {
      const data = await shopifyGraphql<{
        orders: { edges: Array<{ node: OrderNode }>; pageInfo: { hasNextPage: boolean; endCursor: string | null } };
      }>(store, ORDERS_QUERY, {
        first: 50,
        after: cursor,
        query: `updated_at:>=${claim.last_run} AND updated_at:<${runStartedAt}`,
      });
      for (const edge of data.orders.edges) await syncOrder(supabase, store, edge.node, counts);
      counts.pages++;
      cursor = data.orders.pageInfo.hasNextPage ? data.orders.pageInfo.endCursor : null;
    } while (cursor);
    await finishSync(supabase, JOB_NAME, store.key, runToken, "success", runStartedAt, counts, null);
    log("info", "sync_complete", { job: JOB_NAME, store: store.key, counts });
    return counts;
  } catch (error) {
    const message = safeError(error);
    await finishSync(supabase, JOB_NAME, store.key, runToken, "failed", claim.last_run, counts, message).catch((finishError) =>
      log("error", "sync_finish_failed", { job: JOB_NAME, store: store.key, error: safeError(finishError) })
    );
    log("error", "sync_failed", { job: JOB_NAME, store: store.key, error: message, counts });
    throw error;
  }
}

Deno.serve(async (req) => {
  try {
    const rejected = authorizeCron(req);
    if (rejected) return rejected;
    const supabase = getAdminClient();
    const results = [];
    let failed = false;
    for (const store of getStores()) {
      try {
        results.push({ store: store.key, counts: await syncStore(supabase, store) });
      } catch (error) {
        failed = true;
        results.push({ store: store.key, error: safeError(error) });
      }
    }
    return jsonResponse({ job: JOB_NAME, results }, failed ? 207 : 200);
  } catch (error) {
    log("error", "request_failed", { job: JOB_NAME, error: safeError(error) });
    return jsonResponse({ error: safeError(error) }, 500);
  }
});
