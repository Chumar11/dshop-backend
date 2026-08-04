-- Invoke the deployed Shopify Edge Functions from Supabase Cron.
-- The URL and authentication value are stored encrypted in Supabase Vault.
create extension if not exists pg_cron;
create extension if not exists pg_net with schema extensions;
create extension if not exists supabase_vault with schema vault;

do $$
begin
  if not exists (
    select 1 from vault.secrets where name = 'shopify_edge_function_base_url'
  ) then
    raise exception 'Missing Vault secret: shopify_edge_function_base_url';
  end if;
  if not exists (
    select 1 from vault.secrets where name = 'shopify_edge_function_cron_secret'
  ) then
    raise exception 'Missing Vault secret: shopify_edge_function_cron_secret';
  end if;
end;
$$;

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
  select net.http_post(
    url := (select decrypted_secret from vault.decrypted_secrets where name = 'shopify_edge_function_base_url')
           || '/functions/v1/shopify-order-sync',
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

