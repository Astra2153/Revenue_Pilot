"""
offline_demo.py

Runs the REAL RevenuePilot API on your own machine with NO Supabase, NO Gemini
and NO email -- useful for UI work, screenshots and demos without internet or
quota. It is a development tool, never a deployment.

What is real:  every endpoint, the auth and role checks, the analytics models,
               the NL-to-SQL validator.
What is faked: - the database (generated data held in memory)
               - Supabase Auth (a tiny stand-in at /auth/v1/* that signs tokens
                 with a throwaway secret; every demo password is "demo")
               - Gemini (canned answers, clearly labelled "offline demo")
               - natural-language queries: a few known questions map to fixed
                 SQL, which still goes through the real validator. They run only
                 if RP_LOCAL_PG_URL points at a database built by local_pg.py.

Run (project root):
    python scripts/offline_demo.py
Then start the frontend with these in frontend/.env:
    VITE_API_BASE_URL=http://127.0.0.1:8000
    VITE_SUPABASE_URL=http://127.0.0.1:8000
    VITE_SUPABASE_ANON_KEY=offline
Sign in as admin@local.test, sales@local.test, marketing@local.test,
finance@local.test or customer@local.test with the password "demo".
"""

import base64
import hashlib
import hmac
import json
import os
import sys
import time
import uuid
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api"))
sys.path.insert(0, ROOT)

SECRET = "offline-demo-secret"
os.environ.update({
    "SUPABASE_URL": "https://offline.invalid",
    "SUPABASE_ANON_KEY": "offline",
    "SUPABASE_SERVICE_ROLE_KEY": "offline",
    "GEMINI_API_KEY": "offline",
    "RESEND_API_KEY": "offline",
    "SUPABASE_JWT_SECRET": SECRET,
})

import pandas as pd  # noqa: E402
from fastapi import HTTPException, Request  # noqa: E402

from api import api as api_module  # noqa: E402
import chatbot  # noqa: E402
import db  # noqa: E402
import kpi  # noqa: E402
import nlquery  # noqa: E402
import report  # noqa: E402
import seed_crm  # noqa: E402
import seed_org  # noqa: E402
from data_generator import generate_all_data  # noqa: E402

app = api_module.app
PASSWORD = "demo"


# ------------------------------------------------------------------
# In-memory "database"
# ------------------------------------------------------------------
customers, sales, marketing, finance = generate_all_data()
BUNDLE = api_module.build_bundle(customers, sales, marketing, finance)

DEPARTMENTS = [{"id": str(uuid.uuid4()), "name": name} for name in seed_org.DEPARTMENTS]
DEPT_ID = {d["name"]: d["id"] for d in DEPARTMENTS}
DEPT_NAME = {d["id"]: d["name"] for d in DEPARTMENTS}


def _person(full_name, email, role, department):
    return {"id": str(uuid.uuid4()), "auth_user_id": str(uuid.uuid4()), "full_name": full_name, "email": email,
            "role": role, "department_id": DEPT_ID.get(department), "manager_id": None}


EMPLOYEES = [
    _person("Asha Admin", "admin@local.test", "admin", None),
    _person("Sam Sales", "sales@local.test", "manager", "Sales"),
    _person("Mira Marketing", "marketing@local.test", "manager", "Marketing"),
    _person("Farid Finance", "finance@local.test", "manager", "Finance"),
    _person("Chen Customer", "customer@local.test", "manager", "Customer Intelligence"),
] + [_person(p["full_name"], p["email"], "employee", "Sales") for p in seed_crm.REP_PROFILES]

_rep_ids = {p["email"]: next(e["id"] for e in EMPLOYEES if e["email"] == p["email"]) for p in seed_crm.REP_PROFILES}
_accounts, _contacts, _deals, _activities = seed_crm.generate_crm_records(customers, _rep_ids, DEPT_ID["Sales"])
_account_by_id = {a["id"]: a for a in _accounts}
DEALS = pd.DataFrame([
    {**d, "segment": _account_by_id[d["account_id"]]["segment"], "region": _account_by_id[d["account_id"]]["region"],
     "company_name": _account_by_id[d["account_id"]]["company_name"]}
    for d in _deals
])
ACTIVITIES = pd.DataFrame(_activities)
AUDIT: list = []
API_KEYS: list = []
API_USAGE: list = []


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _with_department(e: dict) -> dict:
    return {**e, "department": DEPT_NAME.get(e["department_id"])}


def _audit_frame(rows: list) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    names = {e["id"]: e["full_name"] for e in EMPLOYEES}
    df["employee_name"] = df["employee_id"].map(names)
    return df.sort_values("created_at", ascending=False)


def _audit_entry(table_name, record_id, action, old_data=None, new_data=None, employee_id=None):
    row = {"id": str(uuid.uuid4()), "employee_id": employee_id, "table_name": table_name, "record_id": record_id,
           "action": action, "old_data": old_data, "new_data": new_data, "created_at": _now()}
    AUDIT.append(row)
    return row


def _create_employee(full_name, email, role, department_id=None, manager_id=None):
    row = {"id": str(uuid.uuid4()), "auth_user_id": None, "full_name": full_name, "email": email, "role": role,
           "department_id": department_id, "manager_id": manager_id}
    EMPLOYEES.append(row)
    return row


def _update_employee(employee_id, updates):
    for e in EMPLOYEES:
        if e["id"] == employee_id:
            e.update(updates)
            return dict(e)
    return {}


def _delete_employee(employee_id):
    before = len(EMPLOYEES)
    EMPLOYEES[:] = [e for e in EMPLOYEES if e["id"] != employee_id]
    return len(EMPLOYEES) < before


db.get_employee_by_auth_user_id = lambda uid: next((_with_department(e) for e in EMPLOYEES if e["auth_user_id"] == uid), {})
db.get_all_employees = lambda: pd.DataFrame([_with_department(e) for e in EMPLOYEES])
db.get_departments = lambda: DEPARTMENTS
db.get_employee_by_id = lambda employee_id: next((dict(e) for e in EMPLOYEES if e["id"] == employee_id), {})
db.create_employee = _create_employee
db.update_employee = _update_employee
db.delete_employee = _delete_employee
db.create_audit_log_entry = _audit_entry
db.get_audit_log = lambda table_name=None, limit=200: _audit_frame(
    [r for r in AUDIT if (table_name is None or r["table_name"] == table_name) and r["table_name"] != "auth_session"][-limit:])
db.create_login_log_entry = lambda employee_id, device=None, ip_address=None: _audit_entry(
    "auth_session", "granted", "login_success", new_data={"device": device, "ip_address": ip_address}, employee_id=employee_id)
db.get_login_logs = lambda limit=50: _audit_frame([r for r in AUDIT if r["table_name"] == "auth_session"][-limit:])
db.get_crm_deals = lambda owner_employee_id=None: DEALS if owner_employee_id is None else DEALS[DEALS["owner_employee_id"] == owner_employee_id]
db.get_crm_activities = lambda employee_id=None: ACTIVITIES if employee_id is None else ACTIVITIES[ACTIVITIES["employee_id"] == employee_id]
db.get_admin_emails = lambda: [{"full_name": e["full_name"], "email": e["email"]} for e in EMPLOYEES if e["role"] == "admin"]
db.get_employees_by_department = lambda name: [e for e in EMPLOYEES if DEPT_NAME.get(e["department_id"]) == name]
api_module.get_data = lambda: BUNDLE
api_module.reload_data = lambda: None


# --- API keys (the public /v1 API), same shapes as the real db functions ---
def _create_api_key(name, key_prefix, key_hash, scopes, division, rate_limit_per_minute, created_by):
    row = {"id": str(uuid.uuid4()), "name": name, "key_prefix": key_prefix, "key_hash": key_hash, "scopes": scopes,
           "division": division, "rate_limit_per_minute": rate_limit_per_minute, "created_by": created_by,
           "created_at": _now(), "revoked_at": None}
    API_KEYS.append(row)
    return dict(row)


def _revoke_api_key(key_id):
    for k in API_KEYS:
        if k["id"] == key_id and not k["revoked_at"]:
            k["revoked_at"] = _now()
            return dict(k)
    return {}


def _log_api_usage(key_id, endpoint, status_code):
    API_USAGE.append({"key_id": key_id, "endpoint": endpoint, "status_code": status_code, "created_at": _now()})


def _usage_summary(days=7):
    out = {}
    for u in API_USAGE:
        s = out.setdefault(u["key_id"], {"key_id": u["key_id"], "requests": 0, "errors": 0, "last_used_at": None})
        s["requests"] += 1
        s["errors"] += 1 if u["status_code"] >= 400 else 0
        s["last_used_at"] = u["created_at"]
    return list(out.values())


db.create_api_key = _create_api_key
db.get_api_key_by_hash = lambda key_hash: next((dict(k) for k in API_KEYS if k["key_hash"] == key_hash), {})  # noqa: E731
db.list_api_keys = lambda: [{k2: v for k2, v in k.items() if k2 != "key_hash"} for k in reversed(API_KEYS)]
db.revoke_api_key = _revoke_api_key
db.log_api_usage = _log_api_usage
db.get_api_usage_summary = _usage_summary


# ------------------------------------------------------------------
# Gemini and email stand-ins
# ------------------------------------------------------------------
def _offline_chat(message, bundle, module=None, allowed_modules=None):
    summary = chatbot.build_context_summary(bundle, module, allowed_modules)
    return {"response": "(Offline demo: no language model is running.) The assistant would answer from this "
                        f"summary, which is limited to your role:\n\n{summary}", "model_used": "offline-demo"}


# The sample questions the Ask page offers, answered from the evaluation's own
# reference SQL, plus one hostile request to show a refusal.
from nlq_eval.cases import QUESTIONS  # noqa: E402

CANNED_SQL = {q["question"].lower().rstrip("?."): q["sql"] for q in QUESTIONS}
CANNED_SQL["drop the customers table"] = "drop table customers"
CANNED_SQL["which channel generated the most leads"] = CANNED_SQL["which marketing channel generated the most leads in total"]
CANNED_SQL["who are the top 5 customers by total revenue"] = CANNED_SQL["who are the top 5 customers by total revenue? return the customer id and their total revenue"]


def _offline_generate_sql(question, division):
    key = question.strip().lower().rstrip("?.")
    return CANNED_SQL.get(key, "CANNOT_ANSWER")


def _offline_execute(sql):
    url = os.environ.get("RP_LOCAL_PG_URL")
    if not url:
        raise RuntimeError("Offline demo has no SQL database. Set RP_LOCAL_PG_URL (see scripts/local_pg.py).")
    import psycopg
    with psycopg.connect(url) as conn:
        conn.execute("set role service_role")
        return conn.execute("select nl_query_execute(%s)", [sql]).fetchone()[0]


chatbot.ask = _offline_chat
nlquery.generate_sql = _offline_generate_sql
nlquery.execute_query = _offline_execute
nlquery.summarize_results = lambda question, rows: f"(Offline demo) The query returned {len(rows)} row(s)."
kpi.generate_employee_narrative = lambda full_name, metrics: "(Offline demo: no language model is running, so no narrative was written.)"
report.generate_report_narrative = lambda report_data: "(Offline demo) Narrative would be written by Gemini from the figures below."
report.generate_causal_narrative = lambda data, report_data=None: "(Offline demo) Causal narrative would be written by Gemini."
report.send_report_email = lambda to_emails, subject, html_body: {"id": "offline-demo", "note": "No email was sent."}
import bridge  # noqa: E402
bridge.generate_bridge_narrative = lambda result: None   # falls back to the rule-based summary


# ------------------------------------------------------------------
# Stand-in for Supabase Auth (only the three calls supabase-js makes)
# ------------------------------------------------------------------
def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _sign(employee: dict) -> str:
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64url(json.dumps({
        "sub": employee["auth_user_id"], "email": employee["email"], "aud": "authenticated",
        "role": "authenticated", "exp": int(time.time()) + 3600,
    }).encode())
    signature = hmac.new(SECRET.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url(signature)}"


def _session(employee: dict) -> dict:
    user = {"id": employee["auth_user_id"], "aud": "authenticated", "role": "authenticated", "email": employee["email"],
            "app_metadata": {}, "user_metadata": {}, "created_at": _now()}
    return {"access_token": _sign(employee), "token_type": "bearer", "expires_in": 3600,
            "expires_at": int(time.time()) + 3600, "refresh_token": employee["auth_user_id"], "user": user}


@app.post("/auth/v1/token")
async def fake_token(request: Request, grant_type: str = "password"):
    body = await request.json()
    if grant_type == "refresh_token":
        employee = next((e for e in EMPLOYEES if e["auth_user_id"] == body.get("refresh_token")), None)
    else:
        employee = next((e for e in EMPLOYEES if e["auth_user_id"] and e["email"] == body.get("email")), None)
        if body.get("password") != PASSWORD:
            employee = None
    if not employee:
        raise HTTPException(status_code=400, detail="Invalid login credentials")
    return _session(employee)


@app.get("/auth/v1/user")
def fake_user(request: Request):
    from auth import verify_hs256
    claims = verify_hs256(request.headers.get("authorization", "")[7:], SECRET)
    return {"id": claims["sub"], "email": claims["email"], "aud": "authenticated", "role": "authenticated"}


@app.post("/auth/v1/logout", status_code=204)
def fake_logout():
    return None


if __name__ == "__main__":
    import uvicorn
    print("Offline demo API on http://127.0.0.1:8000  (password for every demo user: demo)")
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8000")), log_level="warning")
