-- =====================================================================
-- RevenuePilot upgrade migration. Run ONCE in the Supabase SQL editor.
-- Safe to re-run: every statement is idempotent.
-- =====================================================================

-- ---------------------------------------------------------------------
-- 1. Real logins: link Supabase Auth users to employee rows
-- ---------------------------------------------------------------------
-- The API finds "who is this?" by employees.auth_user_id. The column is in the
-- original schema; this line only protects a database that predates it.
alter table employees
    add column if not exists auth_user_id uuid unique references auth.users(id) on delete set null;

-- Link every auth user to the employee with the same email. Re-run this
-- statement whenever you create a new login in Authentication > Users.
update employees e
   set auth_user_id = u.id
  from auth.users u
 where lower(u.email) = lower(e.email)
   and e.auth_user_id is null;

-- ---------------------------------------------------------------------
-- 2. Close direct-to-database reads
-- ---------------------------------------------------------------------
-- WHY: these policies let ANY signed-in user read whole tables straight from
-- Supabase's own REST endpoint using the public anon key plus their login
-- token -- skipping the API and its per-division rules entirely. That did not
-- matter while nobody could sign in; with real logins it would let a Marketing
-- user read finance_records. The API uses the service_role key (which bypasses
-- RLS), so it needs none of these. With RLS on and no policy, browsers get nothing.
drop policy if exists authenticated_read_sales       on sales_transactions;
drop policy if exists authenticated_read_marketing   on marketing_campaigns;
drop policy if exists authenticated_read_finance     on finance_records;
drop policy if exists authenticated_read_customers   on customers;
drop policy if exists authenticated_read_departments on departments;

-- Same reason: the read-only SQL runner must be callable by the backend only.
revoke execute on function nl_query_execute(text) from public, anon, authenticated;
grant execute on function nl_query_execute(text) to service_role;

-- ---------------------------------------------------------------------
-- 3. A query time limit that actually works
-- ---------------------------------------------------------------------
-- WHY: nl_query_execute() used "set local statement_timeout" inside its own
-- body. PostgreSQL arms the statement timer when a statement arrives, so that
-- line never limited the query already running (measured: a 12-second query
-- completed). A valid-looking SELECT that cross-joins a table with itself
-- could therefore run for a very long time. Setting the limit on the role
-- puts it in force before each request starts.
create or replace function nl_query_execute(query_text text)
returns jsonb
language plpgsql
security invoker
as $$
declare
    result jsonb;
begin
    set local transaction_read_only = on;
    execute format(
        'select coalesce(jsonb_agg(t), ''[]''::jsonb) from (%s) as t',
        query_text
    )
    into result;
    return result;
end;
$$;

revoke execute on function nl_query_execute(text) from public, anon, authenticated;
grant execute on function nl_query_execute(text) to service_role;

alter role service_role set statement_timeout = '8s';
notify pgrst, 'reload config';
