"""
local_pg.py

Builds a THROWAWAY local PostgreSQL copy of the RevenuePilot database, so the
SQL side of the project can be tested for real without touching Supabase:

  - the real schema            (sql/revenuepilot_schema.sql)
  - the real read-only runner  (sql/nl_query_function.sql)
  - the upgrade migration      (sql/2026_11_upgrade.sql)
  - the same generated data the seed scripts load into Supabase

Supabase adds a few things on top of plain PostgreSQL (an `auth` schema, the
roles `anon` / `authenticated` / `service_role`, default grants). SUPABASE_STUB
below recreates just enough of that for the schema to load and for role-based
behaviour to be tested honestly.

Usage (needs a local PostgreSQL you can create objects in; it WIPES the
`public` and `auth` schemas of the target database):

    python scripts/local_pg.py postgresql://user:password@127.0.0.1:5432/rp_test

Never point this at your Supabase database.
"""

import os
import sys
import uuid

import psycopg

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "api"))

SUPABASE_STUB = """
drop schema if exists public cascade;
drop schema if exists auth cascade;
create schema public;
create schema auth;

do $$
begin
    if not exists (select from pg_roles where rolname = 'anon') then create role anon nologin; end if;
    if not exists (select from pg_roles where rolname = 'authenticated') then create role authenticated nologin; end if;
    if not exists (select from pg_roles where rolname = 'service_role') then create role service_role nologin bypassrls; end if;
end $$;

-- Roles outlive a rebuild; clear any timeout a previous run configured.
alter role service_role reset statement_timeout;

create table auth.users (id uuid primary key default gen_random_uuid(), email text unique);

-- Supabase exposes the signed-in user's id and role to SQL through these.
create function auth.uid() returns uuid language sql stable as
    $$ select nullif(current_setting('request.jwt.claim.sub', true), '')::uuid $$;
create function auth.role() returns text language sql stable as
    $$ select coalesce(nullif(current_setting('request.jwt.claim.role', true), ''), 'anon') $$;

-- Supabase's defaults: all three API roles may use the public schema and get
-- table/function privileges automatically. Row-level security does the gating.
grant usage on schema public, auth to anon, authenticated, service_role;
alter default privileges in schema public grant all on tables to anon, authenticated, service_role;
alter default privileges in schema public grant execute on functions to anon, authenticated, service_role;
"""


# nl_query_execute() as originally installed, kept so tests can show what the
# upgrade migration changes. sql/nl_query_function.sql is the current version.
ORIGINAL_NL_QUERY_FUNCTION = """
create or replace function nl_query_execute(query_text text)
returns jsonb language plpgsql security invoker as $fn$
declare
    result jsonb;
begin
    set local transaction_read_only = on;
    set local statement_timeout = '8s';
    execute format('select coalesce(jsonb_agg(t), ''[]''::jsonb) from (%s) as t', query_text) into result;
    return result;
end;
$fn$;
revoke execute on function nl_query_execute(text) from anon;
revoke execute on function nl_query_execute(text) from authenticated;
"""


def connect_as_api(url: str):
    """
    A connection that behaves like the backend's requests through Supabase:
    it switches to service_role and applies that role's own settings (such as
    statement_timeout), which is what PostgREST does at the start of a request.
    """
    conn = psycopg.connect(url, autocommit=True)
    settings = conn.execute(
        "select unnest(coalesce(setconfig, '{}')) from pg_db_role_setting s join pg_roles r on r.oid = s.setrole "
        "where r.rolname = 'service_role' and s.setdatabase = 0"
    ).fetchall()
    conn.execute("set role service_role")
    for (setting,) in settings:
        name, value = setting.split("=", 1)
        conn.execute("select set_config(%s, %s, false)", [name, value])
    return conn


def _read_sql(name: str) -> str:
    with open(os.path.join(ROOT, "sql", name), encoding="utf-8") as f:
        return f.read()


def _insert(conn, table: str, rows: list) -> None:
    if not rows:
        return
    columns = list(rows[0].keys())
    placeholders = ", ".join(["%s"] * len(columns))
    sql = f"insert into {table} ({', '.join(columns)}) values ({placeholders})"
    with conn.cursor() as cur:
        cur.executemany(sql, [[row[c] for c in columns] for row in rows])


def build(url: str, apply_upgrade: bool = True) -> dict:
    """
    (Re)build the local database. Returns a few ids tests need.
    apply_upgrade=False leaves the database as it was BEFORE the upgrade
    migration, so tests can show what the migration changes.
    """
    os.environ.setdefault("SUPABASE_URL", "https://local.invalid")
    os.environ.setdefault("SUPABASE_ANON_KEY", "local")
    import seed_crm
    import seed_org
    from data_generator import generate_all_data

    customers, sales, marketing, finance = generate_all_data()

    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(SUPABASE_STUB)
        conn.execute(_read_sql("revenuepilot_schema.sql"))
        # Before the upgrade, the database has the function exactly as first shipped.
        conn.execute(ORIGINAL_NL_QUERY_FUNCTION)

        _insert(conn, "customers", customers.assign(signup_date=customers["signup_date"].dt.date).to_dict("records"))
        sales_cols = ["transaction_id", "customer_id", "date", "region", "product_category", "sales_channel", "revenue", "units_sold"]
        _insert(conn, "sales_transactions", sales[sales_cols].assign(date=sales["date"].dt.date).to_dict("records"))
        _insert(conn, "marketing_campaigns", marketing.assign(month=marketing["month"].dt.date).to_dict("records"))
        _insert(conn, "finance_records", finance.assign(month=finance["month"].dt.date).to_dict("records"))

        # Departments and the org chart, with a login (auth.users row) per person.
        dept_ids = {name: str(uuid.uuid4()) for name in seed_org.DEPARTMENTS}
        _insert(conn, "departments", [{"id": i, "name": n} for n, i in dept_ids.items()])

        people = [
            {"full_name": "Local Admin", "email": "admin@local.test", "role": "admin", "department": None},
            {"full_name": "Local Sales Manager", "email": "sales@local.test", "role": "manager", "department": "Sales"},
            {"full_name": "Local Marketing Manager", "email": "marketing@local.test", "role": "manager", "department": "Marketing"},
            {"full_name": "Local Finance Manager", "email": "finance@local.test", "role": "manager", "department": "Finance"},
            {"full_name": "Local Customer Manager", "email": "customer@local.test", "role": "manager", "department": "Customer Intelligence"},
        ] + [
            {"full_name": p["full_name"], "email": p["email"], "role": "employee", "department": "Sales"}
            for p in seed_crm.REP_PROFILES
        ]
        ids = {}
        for person in people:
            ids[person["email"]] = {"employee_id": str(uuid.uuid4()), "auth_user_id": str(uuid.uuid4())}
        _insert(conn, "auth.users", [{"id": ids[p["email"]]["auth_user_id"], "email": p["email"]} for p in people])
        # auth_user_id is deliberately left NULL here: the upgrade migration is what links logins.
        _insert(conn, "employees", [
            {"id": ids[p["email"]]["employee_id"], "full_name": p["full_name"], "email": p["email"],
             "role": p["role"], "department_id": dept_ids.get(p["department"])}
            for p in people
        ])

        rep_ids = {p["email"]: ids[p["email"]]["employee_id"] for p in seed_crm.REP_PROFILES}
        accounts, contacts, deals, activities = seed_crm.generate_crm_records(customers, rep_ids, dept_ids["Sales"])
        _insert(conn, "crm_accounts", accounts)
        _insert(conn, "crm_contacts", contacts)
        _insert(conn, "crm_deals", deals)
        _insert(conn, "crm_activities", activities)

        if apply_upgrade:
            conn.execute(_read_sql("2026_11_upgrade.sql"))
            if os.path.exists(os.path.join(ROOT, "sql", "2026_11_api_keys.sql")):
                conn.execute(_read_sql("2026_11_api_keys.sql"))
        # Local stand-in for a grant the hosted service_role may have: lets the
        # tests model the worst case, where a bypass could reach login data.
        conn.execute("grant select on auth.users to service_role")

    return {"people": ids, "departments": dept_ids}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    info = build(sys.argv[1])
    print(f"Local database ready: {len(info['people'])} employees, {len(info['departments'])} departments.")
