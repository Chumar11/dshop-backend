# Shopify cron migration

Only the three existing Shopify schedules were migrated:

| Existing Django job | Edge Function | Supabase Cron (UTC) |
| --- | --- | --- |
| `dashboard.tasks.import_shopify_products` | `shopify-product-sync` | `0 */3 * * *` |
| `dashboard.tasks.import_shopify_orders` | `shopify-order-sync` | `0 * * * *` |
| `dashboard.tasks.import_shopify_rma` | `shopify-rma-sync` | `0 * * * *` |

The old tasks, importers, and management commands remain unchanged and can still
be run manually. Their Celery Beat entries are disabled to prevent duplicate
scheduled runs.

## Environment variables

Supabase supplies `SUPABASE_URL` and either `SUPABASE_SECRET_KEYS` or the legacy
`SUPABASE_SERVICE_ROLE_KEY` automatically to hosted Edge Functions. Set these two
application secrets:

```dotenv
SHOPIFY_CRON_SECRET=use-a-long-random-value
SHOPIFY_STORES_JSON=[{"key":"main","shopDomain":"your-shop.myshopify.com","accessToken":"your-admin-api-access-token","apiVersion":"YYYY-MM","warehouseMappings":{}}]
```

For multiple stores, add another object to the JSON array. `key` must be stable
and unique because it identifies that store's checkpoint. A warehouse map is
optional; keys can be Shopify location GIDs or their numeric suffixes:

```json
[
  {
    "key": "main",
    "shopDomain": "your-shop.myshopify.com",
    "accessToken": "your-admin-api-access-token",
    "apiVersion": "YYYY-MM",
    "warehouseMappings": {
      "123456789": {
        "warehouseId": 1,
        "warehouseName": "Main Warehouse",
        "warehouseReference": "MAIN"
      }
    }
  }
]
```

Do not put actual tokens in this repository, the cron SQL, frontend code, or
function request bodies.

## Deploy

Install the Supabase CLI, then run from the repository root:

```powershell
supabase login
supabase link --project-ref YOUR_PROJECT_REF
supabase db push
supabase secrets set SHOPIFY_CRON_SECRET="YOUR_LONG_RANDOM_SECRET"
supabase secrets set 'SHOPIFY_STORES_JSON=[{"key":"main","shopDomain":"your-shop.myshopify.com","accessToken":"YOUR_TOKEN","apiVersion":"YYYY-MM","warehouseMappings":{}}]'
supabase functions deploy shopify-product-sync
supabase functions deploy shopify-order-sync
supabase functions deploy shopify-rma-sync
```

First run all existing Django migrations against the Supabase PostgreSQL database
so that the `dashboard_*`, `orders_*`, and `shipping_*` tables exist. The
Supabase migration adds only the Edge Function coordination table and two RPCs.

Open `supabase/schedules/shopify_cron.sql`, replace its two placeholders, and run
the complete file once in the Supabase SQL Editor. The cron secret in Vault must
exactly match `SHOPIFY_CRON_SECRET`.

## Local function test

Copy `supabase/functions/env.example` to the ignored file
`supabase/functions/.env`, replace placeholders, and run:

```powershell
supabase start
supabase functions serve shopify-product-sync --env-file supabase/functions/.env
supabase functions serve shopify-order-sync --env-file supabase/functions/.env
supabase functions serve shopify-rma-sync --env-file supabase/functions/.env
```

Invoke one function in a second terminal:

```powershell
$headers = @{ "x-cron-secret" = "YOUR_LONG_RANDOM_SECRET" }
Invoke-RestMethod -Method Post -Uri "http://127.0.0.1:54321/functions/v1/shopify-product-sync" -Headers $headers -ContentType "application/json" -Body "{}"
```

For a deployed smoke test, change the URL to
`https://YOUR_PROJECT_REF.supabase.co/functions/v1/FUNCTION_NAME`.

## Monitoring and recovery

```sql
select * from public.shopify_sync_state order by job_name, store_key;
select jobid, jobname, schedule, active from cron.job order by jobname;
select * from cron.job_run_details order by start_time desc limit 30;
select * from net._http_response order by created desc limit 30;
```

Each invocation claims an expiring per-store lock. A failed invocation releases
the lock without advancing `last_run`; the next run retries the same window.
Products, product settings, RMA records, RMA lines, and refunds use their existing
unique keys. Order child rows are replaced before being re-linked, which prevents
duplicate lines, payments, options, and notes after a retry.

Supabase Edge Functions are short-lived. If a store has enough changed data to
exceed the platform duration limit, reduce the Shopify page size or split the
store into a queue-based worker before enabling its cron schedule.

