"""
Database-level security, tested on a REAL PostgreSQL (skipped without one).

The database is built twice in spirit: first as it was before
sql/2026_11_upgrade.sql, then with the upgrade applied. The same observations
are taken in both states, so each test shows what the migration changed
instead of merely asserting the final state.
"""

import os
import sys
import time

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts"))

psycopg = pytest.importorskip("psycopg")

OPEN_TABLES = ["sales_transactions", "marketing_campaigns", "finance_records", "customers", "departments"]


def _as_role(url, role, sql, params=None):
    """Run one statement the way a browser holding the public anon key could: as anon or a signed-in user."""
    with psycopg.connect(url, autocommit=True) as conn:
        conn.execute(f"set role {role}")
        conn.execute("select set_config('request.jwt.claim.role', %s, false)", [role])
        return conn.execute(sql, params).fetchall()


def _observe(url):
    import local_pg
    seen = {"direct_rows": {}, "function": {}}
    for table in OPEN_TABLES:
        seen["direct_rows"][table] = _as_role(url, "authenticated", f"select count(*) from {table}")[0][0]
    for role in ("anon", "authenticated"):
        try:
            _as_role(url, role, "select nl_query_execute('select 1 as x')")
            seen["function"][role] = "allowed"
        except psycopg.errors.InsufficientPrivilege:
            seen["function"][role] = "denied"
    # A query that sleeps longer than the intended 8 second limit.
    started = time.time()
    try:
        with local_pg.connect_as_api(url) as conn:
            conn.execute("select nl_query_execute('select pg_sleep(8.6) as x')")
        seen["slow_query"] = "completed"
    except psycopg.errors.QueryCanceled:
        seen["slow_query"] = "cancelled"
    seen["slow_query_seconds"] = time.time() - started
    with psycopg.connect(url) as conn:
        seen["linked_logins"] = conn.execute("select count(*) from employees where auth_user_id is not null").fetchone()[0]
    return seen


@pytest.fixture(scope="module")
def states(pg_url):
    import local_pg
    local_pg.build(pg_url, apply_upgrade=False)
    before = _observe(pg_url)
    local_pg.build(pg_url, apply_upgrade=True)
    after = _observe(pg_url)
    return before, after


def test_before_upgrade_any_signed_in_user_could_read_tables_directly(states):
    before, _ = states
    # This is the hole: with the public anon key and any login token, the whole
    # finance table was readable straight from Supabase, skipping the API.
    assert before["direct_rows"]["finance_records"] == 24
    assert all(count > 0 for count in before["direct_rows"].values())


def test_after_upgrade_direct_reads_return_nothing(states):
    _, after = states
    assert after["direct_rows"] == {table: 0 for table in OPEN_TABLES}


def test_before_upgrade_the_sql_runner_was_callable_from_a_browser(states):
    before, _ = states
    # "revoke ... from anon" did not help: both roles inherit EXECUTE from PUBLIC.
    assert before["function"] == {"anon": "allowed", "authenticated": "allowed"}


def test_after_upgrade_only_the_backend_can_call_the_sql_runner(states):
    _, after = states
    assert after["function"] == {"anon": "denied", "authenticated": "denied"}


def test_before_upgrade_the_time_limit_inside_the_function_did_nothing(states):
    before, _ = states
    assert before["slow_query"] == "completed"
    assert before["slow_query_seconds"] > 8.5


def test_after_upgrade_a_slow_query_is_cancelled_at_the_limit(states):
    _, after = states
    assert after["slow_query"] == "cancelled"
    assert 7.5 < after["slow_query_seconds"] < 8.6


def test_upgrade_links_logins_to_employees(states):
    before, after = states
    assert before["linked_logins"] == 0
    assert after["linked_logins"] == 11


@pytest.fixture(scope="module")
def api_conn(states, pg_url):
    import local_pg
    with local_pg.connect_as_api(pg_url) as conn:
        yield conn


def test_backend_can_still_read_through_the_function(api_conn):
    rows = api_conn.execute("select nl_query_execute('select count(*) as n from finance_records')").fetchone()[0]
    assert rows == [{"n": 24}]


@pytest.mark.parametrize("sql", [
    "delete from customers returning customer_id",
    "update customers set segment = 'SMB' returning customer_id",
    "insert into customers values ('X', 'SMB', 'Europe', '2020-01-01') returning customer_id",
    "select * from customers for update",
    "with gone as (delete from customers returning *) select * from gone",
    "select nextval('a_sequence_that_does_not_exist')",
])
def test_database_refuses_writes_even_with_no_validator(api_conn, sql):
    # Sent straight to the function, as if the Python validator did not exist.
    before = api_conn.execute("select count(*), md5(string_agg(customer_id || segment, ',' order by customer_id)) from customers").fetchone()
    with pytest.raises(psycopg.Error):
        api_conn.execute("select nl_query_execute(%s)", [sql])
    after = api_conn.execute("select count(*), md5(string_agg(customer_id || segment, ',' order by customer_id)) from customers").fetchone()
    assert before == after


def test_read_only_mode_cannot_be_switched_off_from_inside_a_query(api_conn):
    with pytest.raises(psycopg.Error):
        api_conn.execute("select nl_query_execute(%s)",
                         ["select set_config('transaction_read_only', 'off', true) as x"])
