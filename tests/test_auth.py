"""
Authentication and authorization tests.

Three groups:
  1. Token verification  -- is a forged / expired / wrong-kind token rejected?
  2. Role matrix         -- for every endpoint and every role, allowed or denied?
  3. Behaviour           -- division comes from the login, audit actor, lock-out guards.
"""

import pytest

import auth
import db
from api import api as api_module
from conftest import TEST_JWT_SECRET, bearer, make_token


# ------------------------------------------------------------------
# 1. Token verification (pure function, no HTTP)
# ------------------------------------------------------------------
def test_valid_token_returns_user_id():
    claims = auth.verify_hs256(make_token(sub="user-admin"), TEST_JWT_SECRET)
    assert claims["sub"] == "user-admin"


def test_expired_token_is_rejected():
    with pytest.raises(auth.AuthError, match="expired"):
        auth.verify_hs256(make_token(exp_in=-1), TEST_JWT_SECRET)


def test_token_signed_with_wrong_secret_is_rejected():
    forged = make_token(secret="attacker-guess")
    with pytest.raises(auth.AuthError, match="signature"):
        auth.verify_hs256(forged, TEST_JWT_SECRET)


def test_tampered_payload_is_rejected():
    # Take a genuine token for a low-privilege user and swap in the admin's
    # payload while keeping the original signature.
    low = make_token(sub="user-nodept").split(".")
    admin = make_token(sub="user-admin").split(".")
    tampered = ".".join([low[0], admin[1], low[2]])
    with pytest.raises(auth.AuthError, match="signature"):
        auth.verify_hs256(tampered, TEST_JWT_SECRET)


def test_alg_none_token_is_rejected():
    unsigned = make_token(alg="none").rsplit(".", 1)[0] + "."
    with pytest.raises(auth.AuthError, match="algorithm"):
        auth.verify_hs256(unsigned, TEST_JWT_SECRET)


@pytest.mark.parametrize("role", ["anon", "service_role"])
def test_supabase_api_keys_are_not_login_tokens(role):
    # The anon and service_role keys are JWTs signed with the SAME secret, with
    # no user id. They must never be accepted as a signed-in user.
    api_key = make_token(sub=None, role=role, aud=role)
    with pytest.raises(auth.AuthError, match="signed-in user"):
        auth.verify_hs256(api_key, TEST_JWT_SECRET)


def test_token_without_user_id_is_rejected():
    with pytest.raises(auth.AuthError, match="user id"):
        auth.verify_hs256(make_token(sub=None), TEST_JWT_SECRET)


@pytest.mark.parametrize("garbage", ["", "abc", "a.b", "a.b.c", "....", "not a token at all"])
def test_malformed_tokens_are_rejected(garbage):
    with pytest.raises(auth.AuthError):
        auth.verify_hs256(garbage, TEST_JWT_SECRET)


# ------------------------------------------------------------------
# 1b. Token verification over HTTP
# ------------------------------------------------------------------
def test_missing_token_is_401(client):
    assert client.get("/api/me").status_code == 401


@pytest.mark.parametrize("header", [
    {"Authorization": "Bearer garbage"},
    {"Authorization": "Basic dXNlcjpwYXNz"},
    {"Authorization": f"Bearer {make_token(exp_in=-60)}"},
    {"Authorization": f"Bearer {make_token(secret='attacker-guess')}"},
    {"Authorization": f"Bearer {make_token(sub=None, role='anon', aud='anon')}"},
])
def test_bad_tokens_are_401(client, header):
    assert client.get("/api/me", headers=header).status_code == 401


def test_valid_token_without_employee_record_is_403(client):
    # A genuine Supabase account that no employee row is linked to.
    response = client.get("/api/me", headers=bearer("user-stranger"))
    assert response.status_code == 403


def test_me_returns_role_and_areas_from_the_database(client):
    body = client.get("/api/me", headers=bearer("user-finance")).json()
    assert body["role"] == "manager"
    assert body["division"] == "finance"
    assert body["areas"] == ["finance", "sales"]
    assert body["is_admin"] is False


def test_non_hs256_token_is_checked_with_supabase(client, monkeypatch):
    # Newer Supabase projects sign with asymmetric keys. We cannot check those
    # locally, so the auth server is asked instead.
    asymmetric = make_token(alg="ES256")
    monkeypatch.setattr(db, "get_auth_user", lambda token: {"sub": "user-marketing", "email": "m@example.com"})
    body = client.get("/api/me", headers={"Authorization": f"Bearer {asymmetric}"}).json()
    assert body["division"] == "marketing"


def test_token_rejected_by_supabase_is_401(client, monkeypatch):
    def reject(token):
        raise RuntimeError("invalid JWT")
    monkeypatch.setattr(db, "get_auth_user", reject)
    asymmetric = make_token(alg="ES256")
    assert client.get("/api/me", headers={"Authorization": f"Bearer {asymmetric}"}).status_code == 401


def test_without_a_configured_secret_supabase_decides(client, monkeypatch):
    # No SUPABASE_JWT_SECRET: even a token that "looks" valid is only trusted
    # if Supabase confirms it.
    monkeypatch.delenv("SUPABASE_JWT_SECRET")
    assert client.get("/api/me", headers=bearer("user-admin")).status_code == 401


# ------------------------------------------------------------------
# 2. Role-by-endpoint matrix
# ------------------------------------------------------------------
ALL = {"admin", "sales-mgr", "sales-emp", "marketing", "finance", "customer", "nodept"}
ADMIN = {"admin"}

# (method, path, request body, roles that must be ALLOWED). Everyone else must get 403.
MATRIX = [
    ("GET", "/api/me", None, ALL),
    ("POST", "/api/auth/session", {"device": "pytest"}, ALL),
    ("GET", "/api/insights", None, ALL),
    ("GET", "/api/kpi/company", None, ALL),
    # finance area
    ("GET", "/api/forecast", None, {"admin", "finance"}),
    ("GET", "/api/forecast/trust", None, {"admin", "finance"}),
    ("GET", "/api/finance/raw", None, {"admin", "finance"}),
    ("GET", "/api/anomalies/finance", None, {"admin", "finance"}),
    # marketing area
    ("GET", "/api/marketing/roi", None, {"admin", "marketing"}),
    ("GET", "/api/marketing/raw", None, {"admin", "marketing"}),
    ("GET", "/api/anomalies/marketing", None, {"admin", "marketing"}),
    # sales area (anyone allowed to read sales_transactions)
    ("GET", "/api/sales/raw", None, {"admin", "sales-mgr", "sales-emp", "finance", "customer"}),
    ("GET", "/api/anomalies/sales", None, {"admin", "sales-mgr", "sales-emp", "finance", "customer"}),
    ("GET", "/api/sales/bridge", None, {"admin", "sales-mgr", "sales-emp", "finance", "customer"}),
    ("GET", "/api/sales/bridge/narrative", None, {"admin", "sales-mgr", "sales-emp", "finance", "customer"}),
    # customer area (needs customers AND sales_transactions)
    ("GET", "/api/segments", None, {"admin", "sales-mgr", "sales-emp", "customer"}),
    ("GET", "/api/segments/summary", None, {"admin", "sales-mgr", "sales-emp", "customer"}),
    ("GET", "/api/churn", None, {"admin", "sales-mgr", "sales-emp", "customer"}),
    ("GET", "/api/cohorts", None, {"admin", "sales-mgr", "sales-emp", "customer"}),
    ("GET", "/api/cohorts/matrix", None, {"admin", "sales-mgr", "sales-emp", "customer"}),
    # LLM features
    ("POST", "/api/chat", {"message": "hi"}, ALL - {"nodept"}),
    ("POST", "/api/query", {"question": "total revenue?"}, ALL - {"nodept"}),
    ("GET", "/api/query/schema", None, ALL - {"nodept"}),
    # team performance: admins and sales managers
    ("GET", "/api/kpi/leaderboard", None, {"admin", "sales-mgr"}),
    ("GET", "/api/kpi/fairness-audit", None, {"admin", "sales-mgr"}),
    ("GET", "/api/kpi/employee/emp-sales-emp", None, {"admin", "sales-mgr", "sales-emp"}),  # sales-emp = own record
    # admin only
    ("POST", "/api/refresh", None, ADMIN),
    ("GET", "/api/departments", None, ADMIN),
    ("GET", "/api/employees", None, ADMIN),
    ("POST", "/api/employees", {"full_name": "New Person", "email": "n@example.com", "role": "employee"}, ADMIN),
    ("PUT", "/api/employees/emp-nodept", {"full_name": "Renamed"}, ADMIN),
    ("DELETE", "/api/employees/emp-customer", None, ADMIN),
    ("GET", "/api/audit-log", None, ADMIN),
    ("GET", "/api/admin/sessions", None, ADMIN),
    ("GET", "/api/admin/api-keys", None, ADMIN),
    ("GET", "/api/admin/api-keys/scopes", None, ADMIN),
    ("POST", "/api/admin/api-keys", {"name": "CI key", "scopes": ["read:kpi"]}, ADMIN),
    ("DELETE", "/api/admin/api-keys/key-1", None, ADMIN),
    ("GET", "/api/reports/monthly/preview", None, ADMIN),
    ("POST", "/api/reports/monthly/send", {"to_emails": ["a@example.com"]}, ADMIN),
    ("POST", "/api/reports/monthly/send-all", None, ADMIN),
]

MATRIX_CASES = [
    (method, path, body, role, role in allowed)
    for method, path, body, allowed in MATRIX
    for role in sorted(ALL)
]


@pytest.mark.parametrize("method,path,body,role,allowed", MATRIX_CASES,
                         ids=[f"{m} {p} as {r}" for m, p, _, r, _ in MATRIX_CASES])
def test_role_matrix(client, method, path, body, role, allowed):
    response = client.request(method, path, json=body, headers=bearer(f"user-{role}"))
    if allowed:
        assert response.status_code == 200, response.text
    else:
        assert response.status_code == 403, response.text


@pytest.mark.parametrize("method,path,body", [(m, p, b) for m, p, b, _ in MATRIX],
                         ids=[f"{m} {p}" for m, p, _, _ in MATRIX])
def test_every_matrix_endpoint_rejects_anonymous_callers(client, method, path, body):
    assert client.request(method, path, json=body).status_code == 401


def test_no_api_route_is_left_unprotected(client):
    """
    Safety net for the future: every /api/ route except the health check must
    reject a caller with no token. A new endpoint added without a dependency
    fails this test.
    """
    public = {"/api/health"}
    unprotected = []
    for route in api_module.app.routes:
        path = getattr(route, "path", "")
        if not path.startswith("/api/") or path in public:
            continue
        url = path.replace("{employee_id}", "x").replace("{key_id}", "x")
        for method in route.methods - {"HEAD", "OPTIONS"}:
            if client.request(method, url, json={}).status_code != 401:
                unprotected.append(f"{method} {path}")
    assert unprotected == []


def test_matrix_covers_every_api_route():
    """If a route exists that the matrix does not mention, the matrix is out of date."""
    def normalise(path):
        return "/".join("{}" if part.startswith(("{", "emp-", "key-")) else part for part in path.split("/"))

    in_matrix = {(m, normalise(p)) for m, p, _, _ in MATRIX}
    missing = []
    for route in api_module.app.routes:
        path = getattr(route, "path", "")
        if not path.startswith("/api/") or path == "/api/health":
            continue
        for method in route.methods - {"HEAD", "OPTIONS"}:
            if (method, normalise(path)) not in in_matrix:
                missing.append(f"{method} {path}")
    assert missing == []


def test_health_check_stays_public(client):
    assert client.get("/api/health").status_code == 200


def test_shared_passkey_endpoint_is_gone(client):
    response = client.post("/api/admin/login", json={"passkey": "1234"}, headers=bearer("user-admin"))
    assert response.status_code in (404, 405)


# ------------------------------------------------------------------
# 3. Behaviour
# ------------------------------------------------------------------
def test_division_in_request_body_is_ignored_for_non_admins(client):
    # The old hole: send {"division": "admin"} and read every table.
    client.post("/api/query", json={"question": "show salaries", "division": "admin"},
                headers=bearer("user-marketing"))
    assert client.calls["ask_data"][-1]["division"] == "marketing"


def test_division_query_param_is_ignored_for_non_admins(client):
    body = client.get("/api/query/schema?division=admin", headers=bearer("user-marketing")).json()
    assert body["division"] == "marketing"
    assert set(body["tables"]) == {"marketing_campaigns", "customers"}


def test_admin_defaults_to_admin_division(client):
    client.post("/api/query", json={"question": "q"}, headers=bearer("user-admin"))
    assert client.calls["ask_data"][-1]["division"] == "admin"


def test_admin_can_preview_a_division(client):
    client.post("/api/query", json={"question": "q", "division": "finance"}, headers=bearer("user-admin"))
    assert client.calls["ask_data"][-1]["division"] == "finance"


def test_admin_preview_of_unknown_division_is_422(client):
    response = client.post("/api/query", json={"question": "q", "division": "root"}, headers=bearer("user-admin"))
    assert response.status_code == 422


def test_company_kpis_only_include_the_callers_areas(client):
    finance_view = client.get("/api/kpi/company", headers=bearer("user-finance")).json()
    assert "finance" in finance_view and "sales" in finance_view
    assert "marketing" not in finance_view and "customer" not in finance_view and "crm" not in finance_view

    marketing_view = client.get("/api/kpi/company", headers=bearer("user-marketing")).json()
    assert "marketing" in marketing_view
    assert "finance" not in marketing_view and "finance_anomalies_total" not in marketing_view

    admin_view = client.get("/api/kpi/company", headers=bearer("user-admin")).json()
    assert {"finance", "sales", "marketing", "customer", "crm"} <= set(admin_view)


def test_insights_only_include_the_callers_areas(client):
    assert set(client.get("/api/insights", headers=bearer("user-marketing")).json()) == {"marketing"}
    assert set(client.get("/api/insights", headers=bearer("user-nodept")).json()) == set()


def test_chat_cannot_be_pointed_at_another_divisions_module(client):
    response = client.post("/api/chat", json={"message": "hi", "module": "finance"}, headers=bearer("user-marketing"))
    assert response.status_code == 403


def test_chat_context_is_limited_to_the_callers_areas(client):
    client.post("/api/chat", json={"message": "hi"}, headers=bearer("user-marketing"))
    assert client.calls["chat"][-1]["allowed_modules"] == ["marketing"]


def test_chat_summary_really_omits_other_areas(bundle):
    import chatbot
    summary = chatbot.build_context_summary(bundle, module=None, allowed_modules=["marketing"])
    assert "MARKETING" in summary
    assert "FINANCE" not in summary and "SALES" not in summary and "CUSTOMER" not in summary
    # Asking for a module outside the allowed list yields nothing, not everything.
    assert chatbot.build_context_summary(bundle, module="finance", allowed_modules=["marketing"]) == ""


def test_audit_log_records_the_admin_who_made_the_change(client):
    payload = {"full_name": "New Person", "email": "n@example.com", "role": "employee"}
    client.post("/api/employees", json=payload, headers=bearer("user-admin"))
    entry = client.state["audit"][-1]
    assert entry["action"] == "insert"
    assert entry["employee_id"] == "emp-admin"


def test_non_admin_write_is_refused_and_nothing_is_written(client):
    payload = {"full_name": "Sneaky", "email": "s@example.com", "role": "admin"}
    response = client.post("/api/employees", json=payload, headers=bearer("user-sales-mgr"))
    assert response.status_code == 403
    assert client.state["created"] == [] and client.state["audit"] == []


def test_invalid_role_is_422(client):
    payload = {"full_name": "X", "email": "x@example.com", "role": "superuser"}
    assert client.post("/api/employees", json=payload, headers=bearer("user-admin")).status_code == 422


def test_admin_cannot_delete_their_own_account(client):
    assert client.delete("/api/employees/emp-admin", headers=bearer("user-admin")).status_code == 400


def test_admin_cannot_remove_their_own_admin_role(client):
    response = client.put("/api/employees/emp-admin", json={"role": "employee"}, headers=bearer("user-admin"))
    assert response.status_code == 400


def test_role_change_applies_immediately(client):
    # Finance manager can read finance data...
    assert client.get("/api/finance/raw", headers=bearer("user-finance")).status_code == 200
    # ...until an admin moves them to Marketing. The cached identity must be dropped.
    client.state["employees"]["user-finance"]["department"] = "Marketing"
    client.put("/api/employees/emp-finance", json={"full_name": "Finn Moved"}, headers=bearer("user-admin"))
    assert client.get("/api/finance/raw", headers=bearer("user-finance")).status_code == 403


def test_deleted_employee_loses_access_immediately(client):
    assert client.get("/api/me", headers=bearer("user-customer")).status_code == 200
    client.delete("/api/employees/emp-customer", headers=bearer("user-admin"))
    assert client.get("/api/me", headers=bearer("user-customer")).status_code == 403


def test_sign_in_is_logged_against_the_real_user(client):
    client.post("/api/auth/session", json={"device": "Chrome on Windows"}, headers=bearer("user-finance"))
    entry = client.state["sessions"][-1]
    assert entry["employee_id"] == "emp-finance"
    assert entry["device"] == "Chrome on Windows"


@pytest.mark.parametrize("role,department,expected", [
    ("admin", None, ["crm", "customer", "finance", "marketing", "sales"]),
    ("manager", "Sales", ["crm", "customer", "sales"]),
    ("manager", "Marketing", ["marketing"]),
    ("manager", "Finance", ["finance", "sales"]),
    ("employee", "Customer Intelligence", ["customer", "sales"]),
    ("employee", None, []),
    ("employee", "Unknown Department", []),
])
def test_areas_follow_the_nl_query_allowlist(role, department, expected):
    assert auth.areas_for(auth.division_for(role, department)) == expected
