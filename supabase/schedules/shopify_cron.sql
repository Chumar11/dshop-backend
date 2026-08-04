-- Run once in the Supabase SQL editor after deploying the functions.
-- Replace both placeholder values before running. Vault encrypts them at rest.
create extension if not exists pg_cron with schema pg_catalog;
create extension if not exists pg_net with schema extensions;
create extension if not exists supabase_vault with schema vault;

select vault.create_secret(
  'https://ymydzlcikqvrueurxtja.supabase.co',
  'shopify_edge_function_base_url',
  'Base URL used by Shopify cron jobs'
);

select vault.create_secret(
  '0b6f5c18d8d84d0ea7b9b22d6b9c8f90d1f4a8e7c5b3a2d9f6e8c1b4a7d9e2f5',
  'shopify_edge_function_cron_secret',
  'Shared authentication secret used by Shopify cron jobs'
);

do $$
declare
  existing_job bigint;
begin
  for existing_job in
    select jobid from cron.job
    where jobname in ('shopify-product-sync', 'shopify-order-sync', 'shopify-rma-sync')
  loop
    perform cron.unschedule(existing_job);
  end loop;
end;
$$;

select cron.schedule(
  'shopify-product-sync',
  '0 */3 * * *',
  $$
  select net.http_post(
    url := (select decrypted_secret from vault.decrypted_secrets where name = 'shopify_edge_function_base_url')
           || '/functions/v1/shopify-product-sync',
    headers := jsonb_build_object(
      'Content-Type', 'application/json',
      'x-cron-secret', (select decrypted_secret from vault.decrypted_secrets where name = 'shopify_edge_function_cron_secret')
    ),
    body := '{}'::jsonb,
    timeout_milliseconds := 150000
  );
  $$
);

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

select cron.schedule(
  'shopify-rma-sync',
  '0 * * * *',
  $$
  select net.http_post(
    url := (select decrypted_secret from vault.decrypted_secrets where name = 'shopify_edge_function_base_url')
           || '/functions/v1/shopify-rma-sync',
    headers := jsonb_build_object(
      'Content-Type', 'application/json',
      'x-cron-secret', (select decrypted_secret from vault.decrypted_secrets where name = 'shopify_edge_function_cron_secret')
    ),
    body := '{}'::jsonb,
    timeout_milliseconds := 150000
  );
  $$
);
