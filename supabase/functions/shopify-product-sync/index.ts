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

const JOB_NAME = "shopify-product-sync";
const INITIAL_LAST_RUN = "2025-02-17T14:00:00.000Z";

const PRODUCTS_QUERY = `
  query Products($first: Int!, $after: String, $query: String!) {
    products(first: $first, after: $after, query: $query) {
      edges {
        node {
          id title vendor productType bodyHtml createdAt updatedAt status publishedAt
          variants(first: 50) {
            edges { node { id sku inventoryItem { id } price } }
          }
          images(first: 50) {
            edges { node { id url originalSrc src altText } }
          }
        }
      }
      pageInfo { hasNextPage endCursor }
    }
  }
`;

type ProductNode = {
  id: string;
  title?: string | null;
  vendor?: string | null;
  productType?: string | null;
  bodyHtml?: string | null;
  createdAt?: string | null;
  updatedAt?: string | null;
  status?: string | null;
  publishedAt?: string | null;
  variants?: {
    edges?: Array<{
      node: {
        id: string;
        sku?: string | null;
        inventoryItem?: { id?: string };
        price?: string | null;
      };
    }>;
  };
  images?: {
    edges?: Array<{
      node: {
        src?: string | null;
        url?: string | null;
        altText?: string | null;
      };
    }>;
  };
};

async function ensureShippingIdentifier(
  supabase: SupabaseClient,
  productId: number,
  productName: string,
  currentIdentifier: number | null,
): Promise<void> {
  if (currentIdentifier) return;
  const identifierName = `${productName}_identifier`;
  let { data: identifier, error } = await supabase
    .from("shipping_shippingidentifier")
    .select("id")
    .eq("name", identifierName)
    .limit(1)
    .maybeSingle();
  assertNoError(error, "Read shipping identifier");
  if (!identifier) {
    const inserted = await supabase
      .from("shipping_shippingidentifier")
      .insert({ name: identifierName })
      .select("id")
      .single();
    assertNoError(inserted.error, "Create shipping identifier");
    identifier = inserted.data;
  }

  const carriers = await supabase.from("shipping_carrierrates").select("id");
  assertNoError(carriers.error, "Read carrier rates");
  if (carriers.data?.length) {
    const links = carriers.data.map((carrier) => ({
      shippingidentifier_id: identifier.id,
      carrierrates_id: carrier.id,
    }));
    const linked = await supabase
      .from("shipping_shippingidentifier_carrier_rates")
      .upsert(links, {
        onConflict: "shippingidentifier_id,carrierrates_id",
        ignoreDuplicates: true,
      });
    assertNoError(linked.error, "Attach carrier rates");
  }
  const updated = await supabase
    .from("dashboard_products")
    .update({ shipping_identifier_id: identifier.id })
    .eq("product_id", productId);
  assertNoError(updated.error, "Attach shipping identifier to product");
}

async function upsertCategory(
  supabase: SupabaseClient,
  productType: string,
): Promise<{ id: number; category_name: string } | null> {
  if (productType.toLowerCase() === "uncategorized") return null;
  const existing = await supabase
    .from("dashboard_categories")
    .select("id,category_name")
    .eq("category_name", productType)
    .limit(1)
    .maybeSingle();
  assertNoError(existing.error, "Read product category");
  if (existing.data) {
    const updated = await supabase
      .from("dashboard_categories")
      .update({ active: true })
      .eq("id", existing.data.id);
    assertNoError(updated.error, "Update product category");
    return existing.data;
  }
  const inserted = await supabase
    .from("dashboard_categories")
    .insert({ category_name: productType, active: true })
    .select("id,category_name")
    .single();
  assertNoError(inserted.error, "Create product category");
  return inserted.data;
}

async function syncVariant(
  supabase: SupabaseClient,
  product: ProductNode,
  variant: NonNullable<
    NonNullable<ProductNode["variants"]>["edges"]
  >[number]["node"],
  counts: SyncCounts,
): Promise<void> {
  const variantId = gid(variant.id);
  const inventoryId = variantId || gid(variant.inventoryItem?.id);
  const sku = variant.sku?.trim() || variantId;
  if (!sku || !inventoryId)
    throw new Error(
      `Product ${gid(product.id)} has a variant without an ID/SKU`,
    );

  const title = product.title?.trim() || "";
  const productType = product.productType?.trim() || "Uncategorized";
  const isActive = product.status
    ? product.status.toLowerCase() === "active"
    : Boolean(product.publishedAt);
  const productFields: Record<string, unknown> = {
    sku,
    inventory_id: inventoryId,
    product_type: productType,
    category_names: productType,
    is_active: isActive,
  };
  if (title) productFields.name = title;
  if (product.vendor) productFields.brand = product.vendor;
  if (variant.price !== null && variant.price !== undefined)
    productFields.default_price = money(variant.price);
  if (product.createdAt) {
    productFields.date_added = product.createdAt;
    productFields.date_added_utc = product.createdAt;
  }
  if (product.updatedAt) {
    productFields.date_updated = product.updatedAt;
    productFields.date_updated_utc = product.updatedAt;
  }

  const existing = await supabase
    .from("dashboard_products")
    .select("product_id,shipping_identifier_id")
    .eq("sku", sku)
    .maybeSingle();
  assertNoError(existing.error, `Read product ${sku}`);
  const saved = await supabase
    .from("dashboard_products")
    .upsert(productFields, { onConflict: "sku" })
    .select("product_id,shipping_identifier_id")
    .single();
  assertNoError(saved.error, `Upsert product ${sku}`);
  counts[existing.data ? "productsUpdated" : "productsCreated"]++;
  await ensureShippingIdentifier(
    supabase,
    saved.data.product_id,
    title || sku,
    saved.data.shipping_identifier_id,
  );

  const settingsFields: Record<string, unknown> = {
    sku,
    inventory_id: inventoryId,
    external_id: gid(product.id),
    external_name: title,
    is_active: isActive,
  };
  if (title) settingsFields.name = title;
  if (product.vendor) settingsFields.supplier = product.vendor;
  if (product.createdAt) settingsFields.date_added = product.createdAt;
  const oldSettings = await supabase
    .from("dashboard_productsettings")
    .select("product_id")
    .eq("sku", sku)
    .maybeSingle();
  assertNoError(oldSettings.error, `Read product settings ${sku}`);
  if (!oldSettings.data) {
    settingsFields.advertising_status = "current";
    settingsFields.stock_processing_status = "unprocessed";
  }
  const savedSettings = await supabase
    .from("dashboard_productsettings")
    .upsert(settingsFields, { onConflict: "sku" });
  assertNoError(savedSettings.error, `Upsert product settings ${sku}`);
  counts.productSettings++;

  const category = await upsertCategory(supabase, productType);
  if (category) {
    const relation = await supabase.from("dashboard_productcategories").upsert(
      {
        sku,
        inventory_id: inventoryId,
        category_id: category.id,
        category_name: category.category_name,
      },
      { onConflict: "sku,category_id" },
    );
    assertNoError(relation.error, `Upsert product/category relation ${sku}`);
    counts.categories++;
  }

  for (const imageEdge of product.images?.edges ?? []) {
    const imageUrl = imageEdge.node.src || imageEdge.node.url;
    if (!imageUrl) continue;
    const oldImage = await supabase
      .from("dashboard_images")
      .select("id")
      .eq("sku", sku)
      .eq("url", imageUrl)
      .limit(1)
      .maybeSingle();
    assertNoError(oldImage.error, `Read product image ${sku}`);
    const imageFields = {
      sku,
      inventory_id: inventoryId,
      url: imageUrl,
      name: imageEdge.node.altText || "Main",
      timestamp: "",
    };
    const imageResult = oldImage.data
      ? await supabase
          .from("dashboard_images")
          .update(imageFields)
          .eq("id", oldImage.data.id)
      : await supabase.from("dashboard_images").insert(imageFields);
    assertNoError(imageResult.error, `Save product image ${sku}`);
    counts.images++;
  }
}

async function syncStore(
  supabase: SupabaseClient,
  store: ShopifyStore,
): Promise<SyncCounts | null> {
  const runToken = crypto.randomUUID();
  const runStartedAt = new Date().toISOString();
  const claim = await claimSync(
    supabase,
    JOB_NAME,
    store.key,
    runToken,
    INITIAL_LAST_RUN,
  );
  if (!claim.acquired) {
    log("warn", "sync_skipped_locked", { job: JOB_NAME, store: store.key });
    return null;
  }
  const counts: SyncCounts = {
    productsCreated: 0,
    productsUpdated: 0,
    productSettings: 0,
    categories: 0,
    images: 0,
    pages: 0,
  };
  try {
    let cursor: string | null = null;
    const updatedAfter = minusMinutes(claim.last_run, 60);
    do {
      const data = await shopifyGraphql<{
        products: {
          edges: Array<{ node: ProductNode }>;
          pageInfo: { hasNextPage: boolean; endCursor: string | null };
        };
      }>(store, PRODUCTS_QUERY, {
        first: 250,
        after: cursor,
        query: "status:active",
      });
      for (const edge of data.products.edges) {
        for (const variant of edge.node.variants?.edges ?? []) {
          await syncVariant(supabase, edge.node, variant.node, counts);
        }
      }
      counts.pages++;
      cursor = data.products.pageInfo.hasNextPage
        ? data.products.pageInfo.endCursor
        : null;
    } while (cursor);
    await finishSync(
      supabase,
      JOB_NAME,
      store.key,
      runToken,
      "success",
      runStartedAt,
      counts,
      null,
    );
    log("info", "sync_complete", { job: JOB_NAME, store: store.key, counts });
    return counts;
  } catch (error) {
    const message = safeError(error);
    await finishSync(
      supabase,
      JOB_NAME,
      store.key,
      runToken,
      "failed",
      claim.last_run,
      counts,
      message,
    ).catch((finishError) =>
      log("error", "sync_finish_failed", {
        job: JOB_NAME,
        store: store.key,
        error: safeError(finishError),
      }),
    );
    log("error", "sync_failed", {
      job: JOB_NAME,
      store: store.key,
      error: message,
      counts,
    });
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
        results.push({
          store: store.key,
          counts: await syncStore(supabase, store),
        });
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
