"""
Shared test setup.

Nothing here talks to Supabase, Gemini or Resend. Dummy credentials are set
BEFORE the app modules are imported (they read the environment at import time),
and every database / LLM function a test touches is replaced with a fake.
"""

import base64
import hashlib
import hmac
import json
import os
import sys
import time

import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "api"))  # db.py, auth.py, nlquery.py ... import each other by bare name
sys.path.insert(0, ROOT)                       # analytics.py, data_generator.py

TEST_JWT_SECRET = "test-secret-not-a-real-one"
os.environ["SUPABASE_URL"] = "https://test.supabase.co"
os.environ["SUPABASE_ANON_KEY"] = "dummy"
os.environ["SUPABASE_SERVICE_ROLE_KEY"] = "dummy"
os.environ["GEMINI_API_KEY"] = "dummy"
os.environ["RESEND_API_KEY"] = "dummy"
os.environ["SUPABASE_JWT_SECRET"] = TEST_JWT_SECRET

from fastapi.testclient import TestClient  # noqa: E402

from api import api as api_module  # noqa: E402
import auth  # noqa: E402
import db  # noqa: E402
from data_generator import generate_all_data  # noqa: E402


def _b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def make_token(sub="user-admin", secret=TEST_JWT_SECRET, exp_in=3600, alg="HS256",
               role="authenticated", aud="authenticated", extra=None) -> str:
    """Build a JWT by hand, the same way Supabase does, so tests can also build BAD ones."""
    header = {"alg": alg, "typ": "JWT"}
    payload = {"aud": aud, "role": role, "exp": int(time.time()) + exp_in, "email": f"{sub}@example.com"}
    if sub is not None:
        payload["sub"] = sub
    payload.update(extra or {})
    signing_input = f"{_b64url(json.dumps(header).encode())}.{_b64url(json.dumps(payload).encode())}"
    signature = hmac.new(secret.encode(), signing_input.encode(), hashlib.sha256).digest()
    return f"{signing_input}.{_b64url(signature)}"


def bearer(sub: str) -> dict:
    return {"Authorization": f"Bearer {make_token(sub=sub)}"}


# One fake employee per role we want to test. Key = Supabase auth user id.
EMPLOYEES = {
    "user-admin": {"id": "emp-admin", "full_name": "Ada Admin", "email": "ada@example.com", "role": "admin", "department": None},
    "user-sales-mgr": {"id": "emp-sales-mgr", "full_name": "Sam Sales", "email": "sam@example.com", "role": "manager", "department": "Sales"},
    "user-sales-emp": {"id": "emp-sales-emp", "full_name": "Sia Seller", "email": "sia@example.com", "role": "employee", "department": "Sales"},
    "user-marketing": {"id": "emp-marketing", "full_name": "Mia Marketing", "email": "mia@example.com", "role": "manager", "department": "Marketing"},
    "user-finance": {"id": "emp-finance", "full_name": "Finn Finance", "email": "finn@example.com", "role": "manager", "department": "Finance"},
    "user-customer": {"id": "emp-customer", "full_name": "Cara Customer", "email": "cara@example.com", "role": "manager", "department": "Customer Intelligence"},
    "user-nodept": {"id": "emp-nodept", "full_name": "Noel Nodept", "email": "noel@example.com", "role": "employee", "department": None},
}


@pytest.fixture(scope="session")
def bundle():
    """The real analytics bundle, fitted once on generated data (no database)."""
    customers, sales, marketing, finance = generate_all_data()
    return api_module.build_bundle(customers, sales, marketing, finance)


@pytest.fixture
def fake_db(monkeypatch):
    """Replace every db function the API calls with an in-memory fake. Returns the fake state."""
    state = {
        "employees": {k: dict(v) for k, v in EMPLOYEES.items()},
        "audit": [],
        "sessions": [],
        "created": [],
        # One existing API key, so "revoke" has something to act on.
        "api_keys": [{"id": "key-1", "name": "Existing key", "key_prefix": "rp_live_abcd", "key_hash": "not-a-real-hash",
                      "scopes": ["read:kpi"], "division": "admin", "rate_limit_per_minute": 60,
                      "created_by": "emp-admin", "created_at": "2026-01-01T00:00:00+00:00", "revoked_at": None}],
        "api_usage": [],
    }

    def employees_frame():
        rows = [{**e, "department_id": None, "manager_id": None} for e in state["employees"].values()]
        return pd.DataFrame(rows)

    def get_employee_by_id(employee_id):
        return next((dict(e) for e in state["employees"].values() if e["id"] == employee_id), {})

    def create_employee(**fields):
        row = {"id": "emp-new", **fields}
        state["created"].append(row)
        return row

    def update_employee(employee_id, updates):
        for e in state["employees"].values():
            if e["id"] == employee_id:
                e.update(updates)
                return dict(e)
        return {}

    def delete_employee(employee_id):
        for key, e in list(state["employees"].items()):
            if e["id"] == employee_id:
                del state["employees"][key]
                return True
        return False

    def create_audit_log_entry(**entry):
        state["audit"].append(entry)
        return entry

    def create_login_log_entry(**entry):
        state["sessions"].append(entry)
        return entry

    def create_api_key(**fields):
        row = {"id": f"key-{len(state['api_keys']) + 1}", "created_at": "2026-01-02T00:00:00+00:00", "revoked_at": None, **fields}
        state["api_keys"].append(row)
        return dict(row)

    def public(row):
        return {k: v for k, v in row.items() if k != "key_hash"}

    def revoke_api_key(key_id):
        for row in state["api_keys"]:
            if row["id"] == key_id and not row["revoked_at"]:
                row["revoked_at"] = "2026-01-03T00:00:00+00:00"
                return public(row)
        return {}

    def usage_summary(days=7):
        summary = {}
        for u in state["api_usage"]:
            row = summary.setdefault(u["key_id"], {"key_id": u["key_id"], "requests": 0, "errors": 0, "last_used_at": "now"})
            row["requests"] += 1
            row["errors"] += 1 if u["status_code"] >= 400 else 0
        return list(summary.values())

    monkeypatch.setattr(db, "create_api_key", create_api_key)
    monkeypatch.setattr(db, "get_api_key_by_hash",
                        lambda h: next((public(r) for r in state["api_keys"] if r["key_hash"] == h), {}))
    monkeypatch.setattr(db, "list_api_keys", lambda: [public(r) for r in reversed(state["api_keys"])])
    monkeypatch.setattr(db, "revoke_api_key", revoke_api_key)
    monkeypatch.setattr(db, "log_api_usage", lambda key_id, endpoint, status_code: state["api_usage"].append(
        {"key_id": key_id, "endpoint": endpoint, "status_code": status_code}))
    monkeypatch.setattr(db, "get_api_usage_summary", usage_summary)
    monkeypatch.setattr(db, "get_employee_by_auth_user_id", lambda uid: dict(state["employees"].get(uid, {})))
    monkeypatch.setattr(db, "get_auth_user", lambda token: None)
    monkeypatch.setattr(db, "get_all_employees", employees_frame)
    monkeypatch.setattr(db, "get_departments", lambda: [{"id": "d1", "name": "Sales"}])
    monkeypatch.setattr(db, "get_employee_by_id", get_employee_by_id)
    monkeypatch.setattr(db, "create_employee", create_employee)
    monkeypatch.setattr(db, "update_employee", update_employee)
    monkeypatch.setattr(db, "delete_employee", delete_employee)
    monkeypatch.setattr(db, "create_audit_log_entry", create_audit_log_entry)
    monkeypatch.setattr(db, "create_login_log_entry", create_login_log_entry)
    monkeypatch.setattr(db, "get_audit_log", lambda table_name=None, limit=200: pd.DataFrame())
    monkeypatch.setattr(db, "get_login_logs", lambda limit=50: pd.DataFrame())
    monkeypatch.setattr(db, "get_crm_deals", lambda owner_employee_id=None: pd.DataFrame())
    monkeypatch.setattr(db, "get_crm_activities", lambda employee_id=None: pd.DataFrame())
    return state


@pytest.fixture
def client(fake_db, bundle, monkeypatch):
    """A test client with fake data, a fake database and no LLM or email calls."""
    import chatbot, kpi, nlquery, report

    calls = {"ask_data": [], "chat": []}

    def fake_ask_data(question, division="admin", explain=True):
        calls["ask_data"].append({"question": question, "division": division})
        return {"status": "ok", "question": question, "division": division, "rows": []}

    def fake_chat(message, data, module=None, allowed_modules=None):
        calls["chat"].append({"module": module, "allowed_modules": allowed_modules})
        return {"response": "ok", "model_used": "fake"}

    monkeypatch.setattr(api_module, "get_data", lambda: bundle)
    monkeypatch.setattr(api_module, "reload_data", lambda: None)
    monkeypatch.setattr(nlquery, "ask_data", fake_ask_data)
    monkeypatch.setattr(chatbot, "ask", fake_chat)
    import bridge
    monkeypatch.setattr(bridge, "generate_bridge_narrative", lambda result: None)
    monkeypatch.setattr(kpi, "build_leaderboard", lambda bundle=None: {"employees": []})
    monkeypatch.setattr(kpi, "run_fairness_audit", lambda bundle=None: {"status": "inconclusive"})
    monkeypatch.setattr(kpi, "get_employee_kpi", lambda employee_id: {"employee_id": employee_id})
    monkeypatch.setattr(report, "generate_report_narrative", lambda report_data: "narrative")
    monkeypatch.setattr(report, "generate_causal_narrative", lambda data, report_data=None: "causal")
    monkeypatch.setattr(report, "build_and_send_monthly_report", lambda data, to: {"narrative": "n", "send_result": {}})
    monkeypatch.setattr(report, "send_all_reports", lambda data: {"sent": 0})

    import apikeys
    auth.clear_cache()
    apikeys.clear_cache()
    apikeys.limiter.reset()
    api_module._llm_limiter.reset()
    test_client = TestClient(api_module.app)
    test_client.calls = calls
    test_client.state = fake_db
    yield test_client
    auth.clear_cache()


# ------------------------------------------------------------------
# Optional: tests against a real local PostgreSQL.
# They run only when RP_TEST_PG_URL is set, e.g.
#     $env:RP_TEST_PG_URL = "postgresql://user:password@127.0.0.1:5432/rp_test"
# The target database's public and auth schemas are WIPED. Never use Supabase.
# ------------------------------------------------------------------
@pytest.fixture(scope="session")
def pg_url():
    url = os.environ.get("RP_TEST_PG_URL")
    if not url:
        pytest.skip("RP_TEST_PG_URL not set: skipping tests that need a local PostgreSQL")
    return url
