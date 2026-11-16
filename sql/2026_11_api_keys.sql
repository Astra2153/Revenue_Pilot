-- =====================================================================
-- RevenuePilot public API: keys and usage. Run ONCE in the Supabase SQL editor
-- (after 2026_11_upgrade.sql). Safe to re-run.
-- =====================================================================

-- One row per issued key. The key itself is NEVER stored: only its SHA-256
-- hash, plus the first few characters so a person can tell keys apart.
create table if not exists api_keys (
    id uuid primary key default gen_random_uuid(),
    name text not null,                                  -- who or what the key is for
    key_prefix text not null,                            -- e.g. 'rp_live_Ab3d', shown in the UI
    key_hash text not null unique,                       -- SHA-256 hex of the full key
    scopes text[] not null,                              -- e.g. {read:kpi,read:forecast}
    division text not null default 'admin',              -- table allowlist used by the 'query' scope
    rate_limit_per_minute integer not null default 60 check (rate_limit_per_minute between 1 and 600),
    created_by uuid references employees(id) on delete set null,
    created_at timestamptz not null default now(),
    revoked_at timestamptz                               -- set once; a revoked key never works again
);

-- One row per request made with a key.
create table if not exists api_usage (
    id bigint generated always as identity primary key,
    key_id uuid not null references api_keys(id) on delete cascade,
    endpoint text not null,
    status_code integer not null,
    created_at timestamptz not null default now()
);

create index if not exists idx_api_usage_key_time on api_usage(key_id, created_at desc);

-- RLS on with no policies: browsers (anon / signed-in users) can read neither
-- table. Only the backend's service_role, which bypasses RLS, can.
alter table api_keys enable row level security;
alter table api_usage enable row level security;

-- Per-key totals for the admin page, computed in the database so the API
-- never loads the whole usage table.
create or replace function api_usage_summary(days integer default 7)
returns table (key_id uuid, requests bigint, errors bigint, last_used_at timestamptz)
language sql
stable
security invoker
as $$
    select u.key_id,
           count(*) filter (where u.created_at >= now() - make_interval(days => days)) as requests,
           count(*) filter (where u.created_at >= now() - make_interval(days => days) and u.status_code >= 400) as errors,
           max(u.created_at) as last_used_at
      from api_usage u
     group by u.key_id;
$$;

revoke execute on function api_usage_summary(integer) from public, anon, authenticated;
grant execute on function api_usage_summary(integer) to service_role;

-- Housekeeping (optional, run by hand now and then): usage older than 90 days.
-- delete from api_usage where created_at < now() - interval '90 days';
