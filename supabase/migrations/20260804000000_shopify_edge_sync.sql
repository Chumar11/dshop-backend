-- Coordination state for the three Shopify Edge Function cron jobs.
create table if not exists public.shopify_sync_state (
  job_name text not null,
  store_key text not null,
  last_run timestamptz not null,
  locked_until timestamptz,
  run_token uuid,
  last_status text,
  last_error text,
  last_counts jsonb not null default '{}'::jsonb,
  updated_at timestamptz not null default now(),
  primary key (job_name, store_key),
  constraint shopify_sync_state_status_check
    check (last_status is null or last_status in ('running', 'success', 'failed'))
);

alter table public.shopify_sync_state enable row level security;
revoke all on table public.shopify_sync_state from anon, authenticated;

create or replace function public.claim_shopify_sync(
  p_job_name text,
  p_store_key text,
  p_run_token uuid,
  p_default_last_run timestamptz,
  p_lock_minutes integer default 10
)
returns table (acquired boolean, last_run timestamptz)
language plpgsql
security definer
set search_path = public, pg_temp
as $$
declare
  v_last_run timestamptz;
begin
  if p_lock_minutes < 1 or p_lock_minutes > 30 then
    raise exception 'p_lock_minutes must be between 1 and 30';
  end if;

  insert into public.shopify_sync_state as state (
    job_name, store_key, last_run, locked_until, run_token, last_status, updated_at
  ) values (
    p_job_name,
    p_store_key,
    p_default_last_run,
    now() + make_interval(mins => p_lock_minutes),
    p_run_token,
    'running',
    now()
  )
  on conflict (job_name, store_key) do update
    set locked_until = excluded.locked_until,
        run_token = excluded.run_token,
        last_status = 'running',
        last_error = null,
        updated_at = now()
    where state.locked_until is null or state.locked_until < now()
  returning state.last_run into v_last_run;

  if found then
    return query select true, v_last_run;
  else
    return query
      select false, state.last_run
      from public.shopify_sync_state as state
      where state.job_name = p_job_name and state.store_key = p_store_key;
  end if;
end;
$$;

create or replace function public.finish_shopify_sync(
  p_job_name text,
  p_store_key text,
  p_run_token uuid,
  p_status text,
  p_last_run timestamptz,
  p_counts jsonb default '{}'::jsonb,
  p_error text default null
)
returns void
language plpgsql
security definer
set search_path = public, pg_temp
as $$
begin
  if p_status not in ('success', 'failed') then
    raise exception 'Invalid sync status';
  end if;

  update public.shopify_sync_state
  set last_run = case when p_status = 'success' then p_last_run else last_run end,
      locked_until = null,
      run_token = null,
      last_status = p_status,
      last_counts = coalesce(p_counts, '{}'::jsonb),
      last_error = case when p_status = 'failed' then left(p_error, 1000) else null end,
      updated_at = now()
  where job_name = p_job_name
    and store_key = p_store_key
    and run_token = p_run_token;
end;
$$;

revoke all on function public.claim_shopify_sync(text, text, uuid, timestamptz, integer) from public, anon, authenticated;
revoke all on function public.finish_shopify_sync(text, text, uuid, text, timestamptz, jsonb, text) from public, anon, authenticated;
grant execute on function public.claim_shopify_sync(text, text, uuid, timestamptz, integer) to service_role;
grant execute on function public.finish_shopify_sync(text, text, uuid, text, timestamptz, jsonb, text) to service_role;

