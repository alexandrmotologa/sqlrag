-- sqlrag isolated schema for Supabase PostgreSQL + pgvector (testeazycode project)
-- Enables pgvector, creates isolated sqlrag_* tables, HNSW index, RLS, and safe RPC functions.

create extension if not exists vector with schema extensions;
create extension if not exists pgcrypto with schema extensions;

create schema if not exists sqlrag_internal;

create table if not exists sqlrag_internal.app_config (
  key text primary key,
  secret_hash text not null,
  updated_at timestamptz not null default now()
);

revoke all on schema sqlrag_internal from public, anon, authenticated;
grant usage on schema sqlrag_internal to anon, authenticated;
revoke all on all tables in schema sqlrag_internal from public, anon, authenticated;

create or replace function sqlrag_internal.verify_server_secret()
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
declare
  provided text;
  expected_hash text;
begin
  provided := coalesce(current_setting('request.headers', true)::jsonb ->> 'x-sqlrag-server-secret', '');
  if provided = '' then
    return false;
  end if;

  select secret_hash into expected_hash
  from sqlrag_internal.app_config
  where key = 'server_secret'
  limit 1;

  if expected_hash is null then
    return false;
  end if;

  return encode(extensions.digest(convert_to(provided, 'UTF8'), 'sha256'), 'hex') = expected_hash;
end;
$$;

create table if not exists public.sqlrag_workspaces (
  id uuid primary key default gen_random_uuid(),
  session_key text unique not null,
  default_dialect text not null default 'postgresql' check (default_dialect in ('postgresql', 'mysql')),
  webhook_url text,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);

create table if not exists public.sqlrag_accounts (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references public.sqlrag_workspaces(id) on delete cascade,
  account_id text not null,
  name text not null,
  country text not null,
  segment text not null,
  arr_eur numeric(12, 2) not null,
  sla_tier text not null,
  status text not null,
  created_at timestamptz not null default now(),
  unique (workspace_id, account_id)
);

create table if not exists public.sqlrag_subscriptions (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references public.sqlrag_workspaces(id) on delete cascade,
  subscription_id text not null,
  account_id text not null,
  plan_code text not null,
  mrr_eur numeric(12, 2) not null,
  uptime_commitment_pct numeric(5, 3) not null,
  renewal_quarter text not null,
  auto_renew boolean not null default true,
  unique (workspace_id, subscription_id)
);

create table if not exists public.sqlrag_invoices (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references public.sqlrag_workspaces(id) on delete cascade,
  invoice_id text not null,
  account_id text not null,
  quarter text not null,
  amount_eur numeric(12, 2) not null,
  status text not null,
  issued_at date not null,
  unique (workspace_id, invoice_id)
);

create table if not exists public.sqlrag_incidents (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references public.sqlrag_workspaces(id) on delete cascade,
  incident_id text not null,
  account_id text not null,
  severity text not null,
  quarter text not null,
  downtime_minutes integer not null,
  root_cause text not null,
  resolved boolean not null default true,
  occurred_at date not null,
  unique (workspace_id, incident_id)
);

create table if not exists public.sqlrag_doc_chunks (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references public.sqlrag_workspaces(id) on delete cascade,
  chunk_id text not null,
  account_id text,
  doc_title text not null,
  section_ref text not null,
  content text not null,
  embedding extensions.vector(384) not null,
  created_at timestamptz not null default now(),
  unique (workspace_id, chunk_id)
);

create table if not exists public.sqlrag_audit_log (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references public.sqlrag_workspaces(id) on delete cascade,
  request_id text not null,
  question text not null,
  dialect text not null,
  route_mode text not null,
  decision text not null,
  block_code text,
  logical_sql text,
  postgres_sql text,
  mysql_sql text,
  sql_ms numeric(8, 2) not null default 0,
  vector_ms numeric(8, 2) not null default 0,
  matched_account_ids jsonb not null default '[]'::jsonb,
  sql_row_count integer not null default 0,
  chunk_count integer not null default 0,
  answer_summary text not null default '',
  created_at timestamptz not null default now()
);

create table if not exists public.sqlrag_outbox (
  id uuid primary key default gen_random_uuid(),
  workspace_id uuid not null references public.sqlrag_workspaces(id) on delete cascade,
  account_id text not null,
  account_name text not null,
  credit_pct numeric(5, 2) not null,
  credit_amount_eur numeric(12, 2) not null,
  sql_citation text not null,
  contract_quote text not null,
  status text not null check (status in ('PENDING_APPROVAL', 'APPROVED', 'REJECTED', 'DISPATCHED')),
  operator_note text,
  webhook_status text,
  resolved_at timestamptz,
  created_at timestamptz not null default now()
);

create table if not exists public.sqlrag_rate_limits (
  id uuid primary key default gen_random_uuid(),
  scope_key text not null,
  window_bucket text not null,
  hit_count integer not null default 0,
  updated_at timestamptz not null default now(),
  unique (scope_key, window_bucket)
);

create index if not exists idx_sqlrag_accounts_ws_acct on public.sqlrag_accounts (workspace_id, account_id);
create index if not exists idx_sqlrag_subs_ws_acct on public.sqlrag_subscriptions (workspace_id, account_id);
create index if not exists idx_sqlrag_invoices_ws_acct on public.sqlrag_invoices (workspace_id, account_id, quarter);
create index if not exists idx_sqlrag_incidents_ws_acct on public.sqlrag_incidents (workspace_id, account_id, severity, quarter);
create index if not exists idx_sqlrag_chunks_ws_acct on public.sqlrag_doc_chunks (workspace_id, account_id);
create index if not exists idx_sqlrag_chunks_hnsw on public.sqlrag_doc_chunks using hnsw (embedding extensions.vector_cosine_ops);
create index if not exists idx_sqlrag_audit_ws_created on public.sqlrag_audit_log (workspace_id, created_at desc);
create index if not exists idx_sqlrag_outbox_ws_status on public.sqlrag_outbox (workspace_id, status, created_at desc);

alter table public.sqlrag_workspaces enable row level security;
alter table public.sqlrag_accounts enable row level security;
alter table public.sqlrag_subscriptions enable row level security;
alter table public.sqlrag_invoices enable row level security;
alter table public.sqlrag_incidents enable row level security;
alter table public.sqlrag_doc_chunks enable row level security;
alter table public.sqlrag_audit_log enable row level security;
alter table public.sqlrag_outbox enable row level security;
alter table public.sqlrag_rate_limits enable row level security;

drop policy if exists sqlrag_workspaces_server_only on public.sqlrag_workspaces;
create policy sqlrag_workspaces_server_only on public.sqlrag_workspaces
  for all to anon, authenticated
  using (sqlrag_internal.verify_server_secret())
  with check (sqlrag_internal.verify_server_secret());

drop policy if exists sqlrag_accounts_server_only on public.sqlrag_accounts;
create policy sqlrag_accounts_server_only on public.sqlrag_accounts
  for all to anon, authenticated
  using (sqlrag_internal.verify_server_secret())
  with check (sqlrag_internal.verify_server_secret());

drop policy if exists sqlrag_subscriptions_server_only on public.sqlrag_subscriptions;
create policy sqlrag_subscriptions_server_only on public.sqlrag_subscriptions
  for all to anon, authenticated
  using (sqlrag_internal.verify_server_secret())
  with check (sqlrag_internal.verify_server_secret());

drop policy if exists sqlrag_invoices_server_only on public.sqlrag_invoices;
create policy sqlrag_invoices_server_only on public.sqlrag_invoices
  for all to anon, authenticated
  using (sqlrag_internal.verify_server_secret())
  with check (sqlrag_internal.verify_server_secret());

drop policy if exists sqlrag_incidents_server_only on public.sqlrag_incidents;
create policy sqlrag_incidents_server_only on public.sqlrag_incidents
  for all to anon, authenticated
  using (sqlrag_internal.verify_server_secret())
  with check (sqlrag_internal.verify_server_secret());

drop policy if exists sqlrag_doc_chunks_server_only on public.sqlrag_doc_chunks;
create policy sqlrag_doc_chunks_server_only on public.sqlrag_doc_chunks
  for all to anon, authenticated
  using (sqlrag_internal.verify_server_secret())
  with check (sqlrag_internal.verify_server_secret());

drop policy if exists sqlrag_audit_log_server_only on public.sqlrag_audit_log;
create policy sqlrag_audit_log_server_only on public.sqlrag_audit_log
  for all to anon, authenticated
  using (sqlrag_internal.verify_server_secret())
  with check (sqlrag_internal.verify_server_secret());

drop policy if exists sqlrag_outbox_server_only on public.sqlrag_outbox;
create policy sqlrag_outbox_server_only on public.sqlrag_outbox
  for all to anon, authenticated
  using (sqlrag_internal.verify_server_secret())
  with check (sqlrag_internal.verify_server_secret());

drop policy if exists sqlrag_rate_limits_server_only on public.sqlrag_rate_limits;
create policy sqlrag_rate_limits_server_only on public.sqlrag_rate_limits
  for all to anon, authenticated
  using (sqlrag_internal.verify_server_secret())
  with check (sqlrag_internal.verify_server_secret());

create or replace function public.exec_sqlrag_readonly(
  query_text text,
  p_workspace_id uuid,
  p_demo_workspace_id uuid default '00000000-0000-0000-0000-000000000001'::uuid
)
returns jsonb
language plpgsql
security invoker
set search_path = ''
as $$
declare
  cleaned text;
  cte_prefix text;
  wrapped_sql text;
  result_json jsonb;
begin
  if not sqlrag_internal.verify_server_secret() then
    raise exception 'Unauthorized sqlrag RPC request';
  end if;

  cleaned := btrim(coalesce(query_text, ''));
  if cleaned = '' then
    raise exception 'Empty SQL query';
  end if;

  if cleaned ~ ';' then
    raise exception 'Multiple statements are forbidden';
  end if;

  if cleaned !~* '^(select|with)\y' then
    raise exception 'Only SELECT or WITH queries are allowed';
  end if;

  if cleaned ~* '\y(insert|update|delete|drop|alter|truncate|create|grant|revoke|copy|merge|call|pragma|pg_sleep|dblink|lo_import|lo_export|pg_read_file|information_schema|pg_catalog|pg_shadow|sqlrag_internal|app_config|into\s+outfile|into\s+dumpfile|for\s+update)\y' then
    raise exception 'Forbidden SQL operation or catalog reference';
  end if;

  cte_prefix := format(
    $cte$
    accounts as (
      select account_id, name, country, segment, arr_eur, sla_tier, status, created_at
      from public.sqlrag_accounts
      where workspace_id in (%L::uuid, %L::uuid)
    ),
    subscriptions as (
      select subscription_id, account_id, plan_code, mrr_eur, uptime_commitment_pct, renewal_quarter, auto_renew
      from public.sqlrag_subscriptions
      where workspace_id in (%L::uuid, %L::uuid)
    ),
    invoices as (
      select invoice_id, account_id, quarter, amount_eur, status, issued_at
      from public.sqlrag_invoices
      where workspace_id in (%L::uuid, %L::uuid)
    ),
    incidents as (
      select incident_id, account_id, severity, quarter, downtime_minutes, root_cause, resolved, occurred_at
      from public.sqlrag_incidents
      where workspace_id in (%L::uuid, %L::uuid)
    )
    $cte$,
    p_demo_workspace_id, p_workspace_id,
    p_demo_workspace_id, p_workspace_id,
    p_demo_workspace_id, p_workspace_id,
    p_demo_workspace_id, p_workspace_id
  );

  if cleaned ~* '^with\y' then
    cleaned := regexp_replace(cleaned, '^with\s+', '', 'i');
    wrapped_sql := 'with ' || cte_prefix || ', ' || cleaned;
  else
    wrapped_sql := 'with ' || cte_prefix || ' ' || cleaned;
  end if;

  set local statement_timeout = '500ms';
  execute 'select coalesce(jsonb_agg(row_to_json(q)), ''[]''::jsonb) from (' || wrapped_sql || ') q'
    into result_json;

  return coalesce(result_json, '[]'::jsonb);
end;
$$;

create or replace function public.match_sqlrag_chunks(
  query_embedding text,
  account_ids text[],
  match_count integer default 6,
  include_global boolean default true,
  p_workspace_id uuid default '00000000-0000-0000-0000-000000000001'::uuid,
  p_demo_workspace_id uuid default '00000000-0000-0000-0000-000000000001'::uuid
)
returns table (
  chunk_id text,
  account_id text,
  doc_title text,
  section_ref text,
  content text,
  similarity double precision
)
language plpgsql
security invoker
set search_path = ''
as $$
declare
  vec extensions.vector(384);
  safe_limit integer;
begin
  if not sqlrag_internal.verify_server_secret() then
    raise exception 'Unauthorized sqlrag RPC request';
  end if;

  vec := query_embedding::extensions.vector(384);
  safe_limit := least(greatest(coalesce(match_count, 6), 1), 20);

  return query
  select
    c.chunk_id,
    c.account_id,
    c.doc_title,
    c.section_ref,
    c.content,
    (1 - (c.embedding OPERATOR(extensions.<=>) vec))::double precision as similarity
  from public.sqlrag_doc_chunks c
  where c.workspace_id in (p_demo_workspace_id, p_workspace_id)
    and (
      (cardinality(account_ids) > 0 and c.account_id = any(account_ids))
      or (cardinality(account_ids) = 0 and include_global and c.account_id is null)
      or (account_ids is null)
    )
  order by c.embedding OPERATOR(extensions.<=>) vec asc
  limit safe_limit;
end;
$$;
