-- 2026_12_snapshot.sql
-- One row holding the last computed dashboard results, so the API does not
-- have to retrain every model each time Render's free plan wakes it up.
-- Safe to run more than once. The API works without this table, just slower.

create table if not exists analytics_snapshot (
    id          text primary key,
    fingerprint text not null,          -- identifies the exact data and code version the results came from
    payload     jsonb not null,
    created_at  timestamptz not null default now()
);

-- No policies on purpose: only the API's service_role key may read or write it.
alter table analytics_snapshot enable row level security;
revoke all on analytics_snapshot from anon, authenticated;
