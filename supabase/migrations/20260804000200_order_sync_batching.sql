-- Durable batching for Order Sync. Each Edge invocation processes a bounded
-- Shopify page, then pg_net starts a fresh worker for the next page.
create table if not exists public.shopify_order_sync_batches (
  store_key text primary key,
  window_start timestamptz not null,
  window_end timestamptz not null,
  next_cursor text,
  accumulated_counts jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now()
);

alter table public.shopify_order_sync_batches enable row level security;
revoke all on table public.shopify_order_sync_batches from anon, authenticated;

alter table public.shopify_sync_state
  drop constraint if exists shopify_sync_state_status_check;
alter table public.shopify_sync_state
  add constraint shopify_sync_state_status_check
  check (last_status is null or last_status in ('running', 'partial', 'success', 'failed'));

-- Replace the five child-table delete requests with one database call. The
-- parent relationships are detached first so Django's cascade behavior cannot
-- remove the order itself.
create or replace function public.clear_shopify_order_children(p_order_id text)
returns void
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  update public.dashboard_orders
  set order_line_id = null,
      order_payment_id = null,
      sticky_note_id = null
  where order_id = p_order_id;

  delete from public.dashboard_orderline where order_id = p_order_id;
  delete from public.dashboard_extraoptions where order_id = p_order_id;
  delete from public.dashboard_orderpayment where order_id = p_order_id;
  delete from public.dashboard_stickynotes where order_id = p_order_id;
  delete from public.dashboard_ebay where order_id = p_order_id;
end;
$$;

revoke all on function public.clear_shopify_order_children(text) from public, anon, authenticated;
grant execute on function public.clear_shopify_order_children(text) to service_role;

-- Queue a continuation through Postgres so the next batch receives a fresh Edge
-- worker and fresh CPU/memory allowance.
create or replace function public.enqueue_shopify_order_sync(p_store_key text)
returns bigint
language plpgsql
security definer
set search_path = public, extensions, vault, net, pg_temp
as $$
declare
  request_id bigint;
begin
  select net.http_post(
    url := (
      select decrypted_secret
      from vault.decrypted_secrets
      where name = 'shopify_edge_function_base_url'
    ) || '/functions/v1/shopify-order-sync',
    headers := jsonb_build_object(
      'Content-Type', 'application/json',
      'x-cron-secret', (
        select decrypted_secret
        from vault.decrypted_secrets
        where name = 'shopify_edge_function_cron_secret'
      )
    ),
    body := jsonb_build_object('storeKey', p_store_key),
    timeout_milliseconds := 150000
  ) into request_id;

  return request_id;
end;
$$;

revoke all on function public.enqueue_shopify_order_sync(text) from public, anon, authenticated;
grant execute on function public.enqueue_shopify_order_sync(text) to service_role;

-- Keep one hourly Order Cron job, but give each store its own worker/isolate.
do $$
declare
  existing_job bigint;
begin
  for existing_job in
    select jobid from cron.job where jobname = 'shopify-order-sync'
  loop
    perform cron.unschedule(existing_job);
  end loop;
end;
$$;

select cron.schedule(
  'shopify-order-sync',
  '0 * * * *',
  $$
  select
    net.http_post(
      url := (select decrypted_secret from vault.decrypted_secrets where name = 'shopify_edge_function_base_url')
             || '/functions/v1/shopify-order-sync',
      headers := jsonb_build_object(
        'Content-Type', 'application/json',
        'x-cron-secret', (select decrypted_secret from vault.decrypted_secrets where name = 'shopify_edge_function_cron_secret')
      ),
      body := '{"storeKey":"primary"}'::jsonb,
      timeout_milliseconds := 150000
    ) as primary_request_id,
    net.http_post(
      url := (select decrypted_secret from vault.decrypted_secrets where name = 'shopify_edge_function_base_url')
             || '/functions/v1/shopify-order-sync',
      headers := jsonb_build_object(
        'Content-Type', 'application/json',
        'x-cron-secret', (select decrypted_secret from vault.decrypted_secrets where name = 'shopify_edge_function_cron_secret')
      ),
      body := '{"storeKey":"secondary"}'::jsonb,
      timeout_milliseconds := 150000
    ) as secondary_request_id;
  $$
);
