"""
db.py

Supabase data-access layer. Reads from the tables created in
revenuepilot_schema.sql and returns pandas DataFrames shaped exactly
like the ones data_generator.py used to produce in-memory -- so
analytics.py (RevenueForecaster, CustomerSegmenter, ChurnScorer,
compute_marketing_roi, generate_insights) needs ZERO changes.

Also handles writing data (used by seed_data.py to load the synthetic
dataset into Supabase once).

Requires a .env file at the project root with:
    SUPABASE_URL=https://xxxxxxxxxxxx.supabase.co
    SUPABASE_ANON_KEY=...
    SUPABASE_SERVICE_ROLE_KEY=...   (only needed for seeding/writes)
"""

from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor

from dotenv import load_dotenv

from lazy import lazy_module

pd = lazy_module("pandas")

load_dotenv()

SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_ANON_KEY = os.environ.get("SUPABASE_ANON_KEY")
SUPABASE_SERVICE_ROLE_KEY = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")

if not SUPABASE_URL or not SUPABASE_ANON_KEY:
    raise RuntimeError(
        "Missing SUPABASE_URL or SUPABASE_ANON_KEY. Check your .env file at the project root."
    )


def get_client(use_service_role: bool = False) -> Client:
    """
    Returns a Supabase client. Use the anon key for normal reads (the API
    server acts as an authenticated/service context in practice, but for
    local dev the anon key + permissive read policies are enough).
    Use the service_role key only for the one-off seed script, since RLS
    would otherwise block bulk inserts from an unauthenticated context.
    """
    key = SUPABASE_SERVICE_ROLE_KEY if use_service_role else SUPABASE_ANON_KEY
    if use_service_role and not key:
        raise RuntimeError("SUPABASE_SERVICE_ROLE_KEY not set -- required for seeding data.")
    with _clients_lock:
        if key not in _clients:
            _clients[key] = _new_client(key)
        return _clients[key]


# One client per key, kept for the life of the process. Building a client and
# opening a new HTTPS connection for every query cost more than the query. The
# two keys never share a client, so their headers cannot mix.
_clients: dict = {}
_clients_lock = threading.Lock()


def _new_client(key: str) -> Client:
    import httpx
    from supabase import ClientOptions, create_client

    # Requests run on several threads. HTTP/1.1 gives each its own pooled
    # connection; the library's default (HTTP/2) shares one, which is not
    # reliable across threads.
    http = httpx.Client(http2=False, timeout=60, follow_redirects=True,
                        limits=httpx.Limits(keepalive_expiry=30))
    return create_client(SUPABASE_URL, key, options=ClientOptions(httpx_client=http))


def in_parallel(*loaders) -> list:
    """Run independent queries at the same time; results come back in the order given."""
    with ThreadPoolExecutor(len(loaders)) as pool:
        return list(pool.map(lambda load: load(), loaders))


PAGE_SIZE = 1000  # Supabase default row cap per request; loaders page through this


def _fetch_all(client: Client, table: str, order_col: str = None) -> list:
    """Pages through a table so datasets larger than one page still load fully."""
    rows = []
    start = 0
    while True:
        q = client.table(table).select("*").range(start, start + PAGE_SIZE - 1)
        if order_col:
            q = q.order(order_col)
        res = q.execute()
        batch = res.data
        rows.extend(batch)
        if len(batch) < PAGE_SIZE:
            break
        start += PAGE_SIZE
    return rows


# ------------------------------------------------------------------
# Readers -- return DataFrames shaped like data_generator.py's output
#
# NOTE: these use the service_role key, not the anon key. RLS exists to
# protect DIRECT browser/client access to Supabase; this API server is a
# trusted backend process, so it reads with elevated access and enforces
# its own authorization (role/department checks) in the API layer itself
# in later steps -- rather than relying on RLS's auth.role()='authenticated'
# check, which only applies to a logged-in end-user's own Supabase session,
# not to server-to-server calls like this one.
# ------------------------------------------------------------------
def load_customers() -> pd.DataFrame:
    client = get_client(use_service_role=True)
    rows = _fetch_all(client, "customers")
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["signup_date"] = pd.to_datetime(df["signup_date"])
    return df[["customer_id", "segment", "region", "signup_date"]]


def load_sales() -> pd.DataFrame:
    client = get_client(use_service_role=True)
    rows = _fetch_all(client, "sales_transactions")
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["date"] = pd.to_datetime(df["date"])
    df["revenue"] = df["revenue"].astype(float)
    df["units_sold"] = df["units_sold"].astype(int)
    return df[[
        "transaction_id", "customer_id", "region", "date",
        "product_category", "sales_channel", "revenue", "units_sold",
    ]].assign(segment=None)  # segment gets merged back in via customers if needed downstream


def load_marketing() -> pd.DataFrame:
    client = get_client(use_service_role=True)
    rows = _fetch_all(client, "marketing_campaigns")
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["month"] = pd.to_datetime(df["month"])
    for col in ["spend", "impressions", "clicks", "leads_generated", "conversions"]:
        df[col] = df[col].astype(float if col == "spend" else int)
    return df[["month", "channel", "spend", "impressions", "clicks", "leads_generated", "conversions"]]


def load_finance() -> pd.DataFrame:
    client = get_client(use_service_role=True)
    rows = _fetch_all(client, "finance_records")
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    df["month"] = pd.to_datetime(df["month"])
    numeric_cols = [
        "revenue", "marketing_spend", "cogs", "gross_profit",
        "other_opex", "operating_profit", "cash_flow",
    ]
    for col in numeric_cols:
        df[col] = df[col].astype(float)
    return df.sort_values("month").reset_index(drop=True)


# ------------------------------------------------------------------
# Saved dashboard results (sql/2026_12_snapshot.sql). Both functions treat a
# missing table or a failed call as "nothing saved": it is only a shortcut.
# ------------------------------------------------------------------
def load_snapshot(fingerprint: str) -> dict:
    """The results saved for exactly this data, or {}."""
    try:
        rows = (get_client(use_service_role=True).table("analytics_snapshot").select("payload")
                .eq("id", "latest").eq("fingerprint", fingerprint).execute().data)
        return rows[0]["payload"] if rows else {}
    except Exception:
        return {}


def save_snapshot(fingerprint: str, payload: dict) -> None:
    try:
        get_client(use_service_role=True).table("analytics_snapshot").upsert(
            {"id": "latest", "fingerprint": fingerprint, "payload": payload}).execute()
    except Exception:
        pass


# ------------------------------------------------------------------
# Writers -- used only by seed_data.py (requires service_role key)
# ------------------------------------------------------------------
def _chunked(records: list, size: int = 500):
    for i in range(0, len(records), size):
        yield records[i:i + size]


def insert_customers(df: pd.DataFrame):
    client = get_client(use_service_role=True)
    records = df.assign(signup_date=df["signup_date"].dt.strftime("%Y-%m-%d")).to_dict("records")
    for chunk in _chunked(records):
        client.table("customers").insert(chunk).execute()


def insert_sales(df: pd.DataFrame):
    client = get_client(use_service_role=True)
    keep_cols = ["transaction_id", "customer_id", "region", "date", "product_category", "sales_channel", "revenue", "units_sold"]
    records = df[keep_cols].assign(date=df["date"].dt.strftime("%Y-%m-%d")).to_dict("records")
    for chunk in _chunked(records):
        client.table("sales_transactions").insert(chunk).execute()


def insert_marketing(df: pd.DataFrame):
    client = get_client(use_service_role=True)
    records = df.assign(month=df["month"].dt.strftime("%Y-%m-%d")).to_dict("records")
    for chunk in _chunked(records):
        client.table("marketing_campaigns").insert(chunk).execute()


def insert_finance(df: pd.DataFrame):
    client = get_client(use_service_role=True)
    records = df.assign(month=df["month"].dt.strftime("%Y-%m-%d")).to_dict("records")
    for chunk in _chunked(records):
        client.table("finance_records").insert(chunk).execute()


# ------------------------------------------------------------------
# Org readers -- used by report.py for department-scoped report recipients
# ------------------------------------------------------------------
def get_employees_by_department(department_name: str) -> list:
    """Returns [{full_name, email, role}, ...] for everyone in one department."""
    client = get_client(use_service_role=True)
    dept = client.table("departments").select("id").eq("name", department_name).execute().data
    if not dept:
        return []
    dept_id = dept[0]["id"]
    rows = client.table("employees").select("full_name, email, role").eq("department_id", dept_id).execute().data
    return rows


def get_admin_emails() -> list:
    """Returns [{full_name, email}, ...] for everyone with the admin role."""
    client = get_client(use_service_role=True)
    rows = client.table("employees").select("full_name, email").eq("role", "admin").execute().data
    return rows


# ------------------------------------------------------------------
# CRM readers -- used by kpi.py for company-wide and per-employee performance
# ------------------------------------------------------------------
def get_all_employees() -> pd.DataFrame:
    """All employees with their department name, for the KPI leaderboard."""
    client = get_client(use_service_role=True)
    rows = client.table("employees").select("id, full_name, email, role, department_id, manager_id").execute().data
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    dept_rows = client.table("departments").select("id, name").execute().data
    dept_name_by_id = {d["id"]: d["name"] for d in dept_rows}
    df["department"] = df["department_id"].map(dept_name_by_id)
    return df


def get_crm_deals(owner_employee_id: str = None) -> pd.DataFrame:
    """All CRM deals, optionally filtered to one owner. Joined with account segment."""
    client = get_client(use_service_role=True)
    query = client.table("crm_deals").select("*, crm_accounts(segment, region, company_name)")
    if owner_employee_id:
        query = query.eq("owner_employee_id", owner_employee_id)
    rows = query.execute().data
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    # Flatten the joined account fields out of the nested dict Supabase returns.
    account_info = df.pop("crm_accounts").apply(pd.Series)
    df["segment"] = account_info.get("segment")
    df["region"] = account_info.get("region")
    df["company_name"] = account_info.get("company_name")
    return df


def get_crm_activities(employee_id: str = None) -> pd.DataFrame:
    """All CRM activities, optionally filtered to one employee."""
    client = get_client(use_service_role=True)
    query = client.table("crm_activities").select("*")
    if employee_id:
        query = query.eq("employee_id", employee_id)
    rows = query.execute().data
    return pd.DataFrame(rows)


# ------------------------------------------------------------------
# Employee & department management -- used by the Admin Portal (step 11)
# to add/edit/remove employees and view departments. Writes use the
# service_role client (bypasses RLS by design; RBAC is enforced at the
# API layer, same as the rest of this project).
# ------------------------------------------------------------------
def get_departments() -> list:
    """Returns [{id, name}, ...] for every department."""
    client = get_client(use_service_role=True)
    return client.table("departments").select("id, name").execute().data


def create_employee(full_name: str, email: str, role: str, department_id: str = None, manager_id: str = None) -> dict:
    """Inserts a new employee row and returns it (including its generated id)."""
    client = get_client(use_service_role=True)
    row = {
        "full_name": full_name,
        "email": email,
        "role": role,
        "department_id": department_id,
        "manager_id": manager_id,
    }
    result = client.table("employees").insert(row).execute()
    return result.data[0] if result.data else {}


def update_employee(employee_id: str, updates: dict) -> dict:
    """
    Updates only the fields present in `updates` (a partial update -- fields
    not included are left untouched). Returns the updated row, or {} if no
    employee with that id was found.
    """
    client = get_client(use_service_role=True)
    result = client.table("employees").update(updates).eq("id", employee_id).execute()
    return result.data[0] if result.data else {}


def delete_employee(employee_id: str) -> bool:
    """Deletes an employee by id. Returns True if a row was actually deleted."""
    client = get_client(use_service_role=True)
    result = client.table("employees").delete().eq("id", employee_id).execute()
    return len(result.data) > 0


# ------------------------------------------------------------------
# Audit log (step 15) -- reads/writes audit_log, the table already defined
# in revenuepilot_schema.sql. A Postgres trigger auto-logs crm_deals
# changes; employee changes (create/update/delete via the Admin Portal)
# are logged explicitly from api.py, since there's no equivalent
# trigger on the employees table. employee_id on those entries is the
# signed-in admin who made the change (taken from their verified token).
# ------------------------------------------------------------------
def get_employee_by_id(employee_id: str) -> dict:
    """Returns a single employee row (or {} if not found) -- used to capture
    the 'before' state for audit logging on update/delete."""
    client = get_client(use_service_role=True)
    result = client.table("employees").select("*").eq("id", employee_id).execute()
    return result.data[0] if result.data else {}


def create_audit_log_entry(table_name: str, record_id: str, action: str, old_data: dict = None, new_data: dict = None, employee_id: str = None) -> dict:
    """Inserts one audit_log row. action is 'insert' | 'update' | 'delete'."""
    client = get_client(use_service_role=True)
    row = {
        "employee_id": employee_id,
        "table_name": table_name,
        "record_id": record_id,
        "action": action,
        "old_data": old_data,
        "new_data": new_data,
    }
    result = client.table("audit_log").insert(row).execute()
    return result.data[0] if result.data else {}


def get_audit_log(table_name: str = None, limit: int = 200) -> pd.DataFrame:
    """
    Most recent audit_log rows, newest first, optionally filtered to one
    table_name (e.g. 'employees' or 'crm_deals'). Joined with the acting
    employee's name where known (many rows will have employee_id=null --
    see module note above).
    """
    client = get_client(use_service_role=True)
    query = client.table("audit_log").select("*").order("created_at", desc=True).limit(limit)
    if table_name:
        query = query.eq("table_name", table_name)
    rows = query.execute().data
    df = pd.DataFrame(rows)
    if df.empty:
        return df

    all_employees = get_all_employees()
    if not all_employees.empty:
        name_by_id = dict(zip(all_employees["id"], all_employees["full_name"]))
        df["employee_name"] = df["employee_id"].map(name_by_id)
    else:
        df["employee_name"] = None
    return df


# ------------------------------------------------------------------
# Auth lookups -- used by auth.py
# ------------------------------------------------------------------
def get_auth_user(token: str) -> dict | None:
    """
    Asks Supabase Auth whether an access token is valid. Returns
    {"sub": auth user id, "email": ...} or None. Supabase raises if the token
    is expired, forged or revoked; auth.py turns that into a 401.
    """
    client = get_client()
    response = client.auth.get_user(token)
    user = getattr(response, "user", None)
    if not user:
        return None
    return {"sub": user.id, "email": user.email}


def get_employee_by_auth_user_id(auth_user_id: str) -> dict:
    """
    The employee row linked to a Supabase auth user, with its department name
    flattened in. Returns {} when no employee is linked to that login.
    """
    client = get_client(use_service_role=True)
    rows = (
        client.table("employees")
        .select("id, full_name, email, role, department_id, departments(name)")
        .eq("auth_user_id", auth_user_id)
        .execute()
        .data
    )
    if not rows:
        return {}
    row = rows[0]
    department = row.pop("departments", None) or {}
    row["department"] = department.get("name")
    return row


# ------------------------------------------------------------------
# Sign-in log -- one audit_log row each time someone signs in to the app,
# so an admin can see who has been getting in and from what device.
#
# This reuses the existing audit_log table (table_name='auth_session') rather
# than adding a new table, so no schema migration is needed.
#
# HONEST SCOPE NOTE: only SUCCESSFUL sign-ins are recorded. A failed password
# attempt is rejected by Supabase Auth and never reaches this API; failed
# attempts are visible in the Supabase dashboard's auth logs instead. Rows
# with table_name='admin_session' are from the old shared-passkey gate and
# are still shown for history.
# ------------------------------------------------------------------
SESSION_LOG_TABLES = ["auth_session", "admin_session"]


def create_login_log_entry(employee_id: str, device: str = None, ip_address: str = None) -> dict:
    client = get_client(use_service_role=True)
    row = {
        "employee_id": employee_id,
        "table_name": "auth_session",
        "record_id": "granted",
        "action": "login_success",
        "old_data": None,
        "new_data": {"device": device, "ip_address": ip_address},
    }
    result = client.table("audit_log").insert(row).execute()
    return result.data[0] if result.data else {}


def get_login_logs(limit: int = 50) -> pd.DataFrame:
    """Most recent sign-ins, newest first, with the employee's name where known."""
    client = get_client(use_service_role=True)
    rows = (
        client.table("audit_log")
        .select("*")
        .in_("table_name", SESSION_LOG_TABLES)
        .order("created_at", desc=True)
        .limit(limit)
        .execute()
        .data
    )
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    all_employees = get_all_employees()
    name_by_id = dict(zip(all_employees["id"], all_employees["full_name"])) if not all_employees.empty else {}
    df["employee_name"] = df["employee_id"].map(name_by_id)
    return df


# ------------------------------------------------------------------
# API keys for the public /v1 API (see apikeys.py and sql/2026_11_api_keys.sql)
# ------------------------------------------------------------------
API_KEY_PUBLIC_COLUMNS = "id, name, key_prefix, scopes, division, rate_limit_per_minute, created_by, created_at, revoked_at"


def create_api_key(name: str, key_prefix: str, key_hash: str, scopes: list, division: str,
                   rate_limit_per_minute: int, created_by: str) -> dict:
    client = get_client(use_service_role=True)
    row = {
        "name": name, "key_prefix": key_prefix, "key_hash": key_hash, "scopes": scopes,
        "division": division, "rate_limit_per_minute": rate_limit_per_minute, "created_by": created_by,
    }
    result = client.table("api_keys").insert(row).execute()
    return result.data[0] if result.data else {}


def get_api_key_by_hash(key_hash: str) -> dict:
    """The key row for a presented key's hash, or {} if there is none."""
    client = get_client(use_service_role=True)
    rows = client.table("api_keys").select(API_KEY_PUBLIC_COLUMNS).eq("key_hash", key_hash).execute().data
    return rows[0] if rows else {}


def list_api_keys() -> list:
    """Every key, newest first. The hash column is deliberately not selected."""
    client = get_client(use_service_role=True)
    return client.table("api_keys").select(API_KEY_PUBLIC_COLUMNS).order("created_at", desc=True).execute().data


def revoke_api_key(key_id: str) -> dict:
    """Marks a key revoked. Returns the row, or {} if it did not exist or was already revoked."""
    from datetime import datetime, timezone
    client = get_client(use_service_role=True)
    result = (
        client.table("api_keys")
        .update({"revoked_at": datetime.now(timezone.utc).isoformat()})
        .eq("id", key_id)
        .is_("revoked_at", "null")
        .execute()
    )
    return result.data[0] if result.data else {}


def log_api_usage(key_id: str, endpoint: str, status_code: int) -> None:
    client = get_client(use_service_role=True)
    client.table("api_usage").insert({"key_id": key_id, "endpoint": endpoint, "status_code": status_code}).execute()


def get_api_usage_summary(days: int = 7) -> list:
    """[{key_id, requests, errors, last_used_at}], aggregated in the database."""
    client = get_client(use_service_role=True)
    return client.rpc("api_usage_summary", {"days": days}).execute().data or []
