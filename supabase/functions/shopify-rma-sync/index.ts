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
  minusMinutes,
  money,
  safeError,
  shopifyGraphql,
  type ShopifyStore,
  type SyncCounts,
} from "../_shared/runtime.ts";

const JOB_NAME = "shopify-rma-sync";

const RETURN_ORDERS_QUERY = `
  query ReturnOrders($first: Int!, $after: String, $query: String!) {
    orders(first: $first, after: $after, query: $query) {
      pageInfo { hasNextPage endCursor }
      edges {
        node {
          id name updatedAt returnStatus
          returns(first: 5) { edges { node { id status name } } }
        }
      }
    }
  }
`;

const RETURN_DETAIL_QUERY = `
  query ReturnDetail($returnId: ID!) {
    return(id: $returnId) {
      id name status totalQuantity
      returnShippingFees { amountSet { shopMoney { amount currencyCode } } }
      order {
        id name currencyCode createdAt updatedAt closedAt returnStatus
        customer { id email displayName }
        transactions { id gateway kind paymentId paymentMethod processedAt }
      }
      returnLineItems(first: 50) {
        edges {
          node {
            customerNote id quantity returnReason returnReasonNote
            ... on ReturnLineItem {
              restockingFee { amountSet { shopMoney { amount currencyCode } } }
              fulfillmentLineItem { lineItem { id sku name } }
            }
          }
        }
      }
      refunds(first: 50) {
        edges {
          node {
            id createdAt updatedAt
            totalRefundedSet { shopMoney { amount currencyCode } }
            refundLineItems(first: 50) {
              edges {
                node {
                  lineItem { id name sku quantity }
                  quantity
                  subtotalSet { shopMoney { amount currencyCode } }
                }
              }
            }
          }
        }
      }
    }
  }
`;

type ReturnDetail = {
  id: string;
  name?: string | null;
  status?: string | null;
  order?: {
    id?: string; name?: string | null; currencyCode?: string | null;
    customer?: { displayName?: string | null } | null;
    transactions?: Array<{
      id?: string | null; gateway?: string | null; kind?: string | null;
      paymentId?: string | null; paymentMethod?: string | null; processedAt?: string | null;
    }>;
  } | null;
  returnLineItems?: { edges?: Array<{ node: {
    id: string; quantity?: number | null; returnReason?: string | null; returnReasonNote?: string | null;
    restockingFee?: { amountSet?: { shopMoney?: { amount?: string } } } | null;
    fulfillmentLineItem?: { lineItem?: { id?: string | null; sku?: string | null; name?: string | null } | null } | null;
  } }> };
  refunds?: { edges?: Array<{ node: {
    id: string; createdAt?: string | null; updatedAt?: string | null;
    totalRefundedSet?: { shopMoney?: { amount?: string } };
  } }> };
};

async function upsertRma(supabase: SupabaseClient, detail: ReturnDetail, counts: SyncCounts): Promise<void> {
  const rmaId = gid(detail.id);
  const order = detail.order ?? {};
  const orderName = order.name ?? "";
  if (!rmaId || !orderName) throw new Error(`Return ${rmaId || "unknown"} is missing its order`);
  const firstLine = detail.returnLineItems?.edges?.[0]?.node;
  const firstRefund = detail.refunds?.edges?.[0]?.node;
  const existingRma = await supabase.from("dashboard_rma").select("id").eq("rma_id", rmaId).maybeSingle();
  assertNoError(existingRma.error, `Read RMA ${rmaId}`);
  const rmaFields: Record<string, unknown> = {
    rma_id: rmaId,
    order_id: orderName.replaceAll("#", ""),
    invoice_number: detail.name ?? "",
    customer_username: order.customer?.displayName ?? "",
    staff_username: "",
    purchase_order_number: "",
    internal_notes: "",
    currency_code: order.currencyCode ?? "",
    rma_status: detail.status ?? "",
    shipping_refund_amount: money(firstLine?.restockingFee?.amountSet?.shopMoney?.amount),
    shipping_refund_taxCode: "",
    surcharge_refund_amount: "0",
    refund_subtotal: "0",
    refund_total: "0",
    refund_tax_total: "0",
    date_issued: firstRefund?.createdAt ?? null,
    date_updated: firstRefund?.updatedAt ?? null,
    date_approved: null,
    refunded_total: money(firstRefund?.totalRefundedSet?.shopMoney?.amount),
    closed_timestamp: null,
    closed_user: "",
    item_return_condition: "",
    resolved_timestamp: null,
    resolved_user: "",
    rma_outcome: "",
    rma_reason: "",
    ticket_number: "",
  };
  if (!existingRma.data) rmaFields.timestamp = new Date().toISOString();
  const savedRma = await supabase.from("dashboard_rma").upsert(rmaFields, { onConflict: "rma_id" });
  assertNoError(savedRma.error, `Upsert RMA ${rmaId}`);
  counts[existingRma.data ? "rmasUpdated" : "rmasCreated"]++;

  for (const edge of detail.returnLineItems?.edges ?? []) {
    const line = edge.node;
    const lineId = gid(line.id);
    if (!lineId) continue;
    const shopifyLine = line.fulfillmentLineItem?.lineItem;
    const savedLine = await supabase.from("dashboard_rmalines").upsert({
      rma_line_id: lineId,
      order_id: orderName,
      sku: shopifyLine?.sku ?? "",
      quantity: line.quantity ?? 0,
      product_name: shopifyLine?.name ?? "",
      item_notes: line.returnReasonNote ?? "",
      item_number: line.id,
      extra: "",
      refund_subtotal: money(line.restockingFee?.amountSet?.shopMoney?.amount),
      tax: "0",
      tax_code: "",
      warehouse_id: 0,
      warehouse_name: "",
      warehouse_reference: "",
      resolution_outcome: "",
      return_reason: line.returnReason ?? "",
      item_status_type: "",
      item_status: "",
      resolution_status: detail.status ?? "",
      manufacturer_claims: "",
      is_restock_issued: false,
      order_line_id: gid(shopifyLine?.id) || null,
      order_line_qty: line.quantity ?? 0,
    }, { onConflict: "rma_line_id" });
    assertNoError(savedLine.error, `Upsert RMA line ${lineId}`);
    counts.lines++;
  }

  const transaction = order.transactions?.[0];
  for (const edge of detail.refunds?.edges ?? []) {
    const refund = edge.node;
    const refundId = gid(refund.id);
    if (!refundId) continue;
    const savedRefund = await supabase.from("dashboard_refunds").upsert({
      refund_id: refundId,
      order_id: orderName.replaceAll("#", ""),
      refund_amount: money(refund.totalRefundedSet?.shopMoney?.amount),
      payment_method_id: gid(transaction?.id) || null,
      payment_method_name: transaction?.paymentMethod ?? "",
      date_issued: refund.createdAt ?? null,
      date_refunded: refund.updatedAt ?? null,
      refund_status: transaction?.processedAt ? "Refunded" : "Incomplete",
    }, { onConflict: "refund_id" });
    assertNoError(savedRefund.error, `Upsert refund ${refundId}`);
    counts.refunds++;
  }
}

async function syncStore(supabase: SupabaseClient, store: ShopifyStore): Promise<SyncCounts | null> {
  const runToken = crypto.randomUUID();
  const runStartedAt = new Date().toISOString();
  const defaultLastRun = new Date(Date.now() - 2 * 60 * 60_000).toISOString();
  const claim = await claimSync(supabase, JOB_NAME, store.key, runToken, defaultLastRun);
  if (!claim.acquired) {
    log("warn", "sync_skipped_locked", { job: JOB_NAME, store: store.key });
    return null;
  }
  const counts: SyncCounts = { rmasCreated: 0, rmasUpdated: 0, lines: 0, refunds: 0, pages: 0 };
  try {
    let cursor: string | null = null;
    const updatedAfter = minusMinutes(claim.last_run, 60);
    do {
      const data = await shopifyGraphql<{
        orders: {
          edges: Array<{ node: { returns?: { edges?: Array<{ node: { id: string } }> } } }>;
          pageInfo: { hasNextPage: boolean; endCursor: string | null };
        };
      }>(store, RETURN_ORDERS_QUERY, {
        first: 200,
        after: cursor,
        query: `updated_at:>=${updatedAfter} AND updated_at:<${runStartedAt}`,
      });
      for (const orderEdge of data.orders.edges) {
        for (const returnEdge of orderEdge.node.returns?.edges ?? []) {
          const detailData = await shopifyGraphql<{ return: ReturnDetail | null }>(
            store,
            RETURN_DETAIL_QUERY,
            { returnId: returnEdge.node.id },
          );
          if (detailData.return) await upsertRma(supabase, detailData.return, counts);
        }
      }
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

