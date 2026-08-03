import { createClient, type SupabaseClient } from "npm:@supabase/supabase-js@2";

export type WarehouseMapping = {
  warehouseId: string | number | null;
  warehouseName: string | null;
  warehouseReference: string | null;
};

export type ShopifyStore = {
  key: string;
  shopDomain: string;
  accessToken: string;
  apiVersion: string;
  warehouseMappings: Record<string, WarehouseMapping>;
};

export type SyncCounts = Record<string, number>;

type ClaimRow = { acquired: boolean; last_run: string };

function requiredEnv(name: string): string {
  const value = Deno.env.get(name)?.trim();
  if (!value) throw new Error(`Missing required environment variable: ${name}`);
  return value;
}

export function getStores(): ShopifyStore[] {
  let value: unknown;
  try {
    value = JSON.parse(requiredEnv("SHOPIFY_STORES_JSON"));
  } catch (error) {
    throw new Error(`SHOPIFY_STORES_JSON is not valid JSON: ${safeError(error)}`);
  }
  if (!Array.isArray(value) || value.length === 0) {
    throw new Error("SHOPIFY_STORES_JSON must be a non-empty JSON array");
  }

  const seen = new Set<string>();
  return value.map((entry, index) => {
    if (!entry || typeof entry !== "object") {
      throw new Error(`SHOPIFY_STORES_JSON[${index}] must be an object`);
    }
    const row = entry as Record<string, unknown>;
    const key = String(row.key ?? "").trim();
    const shopDomain = String(row.shopDomain ?? "").trim().toLowerCase();
    const accessToken = String(row.accessToken ?? "").trim();
    const apiVersion = String(row.apiVersion ?? "").trim();
    if (!key || !shopDomain || !accessToken || !apiVersion) {
      throw new Error(`SHOPIFY_STORES_JSON[${index}] requires key, shopDomain, accessToken and apiVersion`);
    }
    if (seen.has(key)) throw new Error(`Duplicate Shopify store key: ${key}`);
    seen.add(key);
    if (!/^[a-z0-9][a-z0-9.-]*\.myshopify\.com$/i.test(shopDomain)) {
      throw new Error(`Invalid Shopify domain for store ${key}; use shop.myshopify.com without a URL path`);
    }
    if (!/^\d{4}-\d{2}$/.test(apiVersion)) {
      throw new Error(`Invalid Shopify API version for store ${key}; expected YYYY-MM`);
    }

    const rawMappings = row.warehouseMappings ?? {};
    if (!rawMappings || typeof rawMappings !== "object" || Array.isArray(rawMappings)) {
      throw new Error(`warehouseMappings for store ${key} must be an object`);
    }
    return {
      key,
      shopDomain,
      accessToken,
      apiVersion,
      warehouseMappings: rawMappings as Record<string, WarehouseMapping>,
    };
  });
}

export function getAdminClient(): SupabaseClient {
  let adminKey = "";
  const secretKeysJson = Deno.env.get("SUPABASE_SECRET_KEYS");
  if (secretKeysJson) {
    try {
      adminKey = String((JSON.parse(secretKeysJson) as Record<string, unknown>).default ?? "");
    } catch {
      throw new Error("SUPABASE_SECRET_KEYS is not valid JSON");
    }
  }
  adminKey ||= Deno.env.get("SUPABASE_SERVICE_ROLE_KEY")?.trim() ?? "";
  if (!adminKey) throw new Error("Missing SUPABASE_SECRET_KEYS.default or legacy SUPABASE_SERVICE_ROLE_KEY");
  return createClient(
    requiredEnv("SUPABASE_URL"),
    adminKey,
    { auth: { persistSession: false, autoRefreshToken: false } },
  );
}

export function authorizeCron(req: Request): Response | null {
  if (req.method !== "POST") return jsonResponse({ error: "Method not allowed" }, 405);
  const expected = requiredEnv("SHOPIFY_CRON_SECRET");
  const supplied = req.headers.get("x-cron-secret") ?? "";
  if (!constantTimeEqual(supplied, expected)) return jsonResponse({ error: "Unauthorized" }, 401);
  return null;
}

function constantTimeEqual(left: string, right: string): boolean {
  const encoder = new TextEncoder();
  const a = encoder.encode(left);
  const b = encoder.encode(right);
  let mismatch = a.length ^ b.length;
  const length = Math.max(a.length, b.length);
  for (let i = 0; i < length; i++) mismatch |= (a[i] ?? 0) ^ (b[i] ?? 0);
  return mismatch === 0;
}

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8" },
  });
}

export function log(level: "info" | "warn" | "error", event: string, fields: Record<string, unknown> = {}): void {
  const message = JSON.stringify({ level, event, ...fields, timestamp: new Date().toISOString() });
  if (level === "error") console.error(message);
  else if (level === "warn") console.warn(message);
  else console.info(message);
}

export function safeError(error: unknown): string {
  const raw = error instanceof Error ? error.message : String(error);
  return raw
    .replace(/shpat_[A-Za-z0-9_-]+/g, "[redacted]")
    .replace(/Bearer\s+\S+/gi, "Bearer [redacted]")
    .slice(0, 1000);
}

export function gid(value: unknown): string {
  return String(value ?? "").split("/").pop() ?? "";
}

export function money(value: unknown, fallback = "0"): string {
  if (value === null || value === undefined || value === "") return fallback;
  const parsed = Number(value);
  return Number.isFinite(parsed) ? String(value) : fallback;
}

export function minusMinutes(iso: string, minutes: number): string {
  return new Date(new Date(iso).getTime() - minutes * 60_000).toISOString();
}

export async function claimSync(
  supabase: SupabaseClient,
  jobName: string,
  storeKey: string,
  runToken: string,
  defaultLastRun: string,
): Promise<ClaimRow> {
  const { data, error } = await supabase.rpc("claim_shopify_sync", {
    p_job_name: jobName,
    p_store_key: storeKey,
    p_run_token: runToken,
    p_default_last_run: defaultLastRun,
    p_lock_minutes: 10,
  });
  if (error) throw new Error(`Unable to claim sync: ${error.message}`);
  const row = (data as ClaimRow[] | null)?.[0];
  if (!row) throw new Error("Sync claim returned no result");
  return row;
}

export async function finishSync(
  supabase: SupabaseClient,
  jobName: string,
  storeKey: string,
  runToken: string,
  status: "success" | "failed",
  lastRun: string,
  counts: SyncCounts,
  errorMessage: string | null,
): Promise<void> {
  const { error } = await supabase.rpc("finish_shopify_sync", {
    p_job_name: jobName,
    p_store_key: storeKey,
    p_run_token: runToken,
    p_status: status,
    p_last_run: lastRun,
    p_counts: counts,
    p_error: errorMessage,
  });
  if (error) throw new Error(`Unable to finish sync: ${error.message}`);
}

export async function shopifyGraphql<T>(
  store: ShopifyStore,
  query: string,
  variables: Record<string, unknown>,
): Promise<T> {
  const endpoint = `https://${store.shopDomain}/admin/api/${store.apiVersion}/graphql.json`;
  for (let attempt = 1; attempt <= 4; attempt++) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 45_000);
    try {
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "content-type": "application/json", "x-shopify-access-token": store.accessToken },
        body: JSON.stringify({ query, variables }),
        signal: controller.signal,
      });
      const payload = await response.json().catch(() => ({})) as {
        data?: T;
        errors?: Array<{ message?: string }>;
      };
      if (response.ok && !payload.errors?.length && payload.data) return payload.data;
      const reason = payload.errors?.map((item) => item.message).filter(Boolean).join("; ") || `HTTP ${response.status}`;
      if ((response.status === 429 || response.status >= 500) && attempt < 4) {
        await new Promise((resolve) => setTimeout(resolve, attempt * 1000));
        continue;
      }
      throw new Error(`Shopify GraphQL request failed: ${reason}`);
    } catch (error) {
      if (attempt === 4) throw new Error(`Shopify GraphQL request failed: ${safeError(error)}`);
      await new Promise((resolve) => setTimeout(resolve, attempt * 1000));
    } finally {
      clearTimeout(timer);
    }
  }
  throw new Error("Shopify GraphQL request failed after retries");
}

export function assertNoError(error: { message: string } | null, context: string): void {
  if (error) throw new Error(`${context}: ${error.message}`);
}
