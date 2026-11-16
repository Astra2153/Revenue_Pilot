"""
Public /v1 API: key lifecycle, scopes, rate limiting and usage logging.
"""

import hashlib

import pytest

import apikeys
import ratelimit
from api import api as api_module
from conftest import bearer
from ratelimit import RateLimiter


def make_key(client, scopes=("read:kpi",), division="finance", limit=60, name="Test key"):
    response = client.post("/api/admin/api-keys", headers=bearer("user-admin"),
                           json={"name": name, "scopes": list(scopes), "division": division,
                                 "rate_limit_per_minute": limit})
    assert response.status_code == 200, response.text
    return response.json()


def with_key(key: str) -> dict:
    return {"X-API-Key": key}


# ------------------------------------------------------------------
# Rate limiter on its own (time is passed in, so nothing has to sleep)
# ------------------------------------------------------------------
def test_limiter_allows_up_to_the_limit_then_refuses():
    limiter = RateLimiter(window_seconds=60)
    results = [limiter.check("k", limit=3, now=100.0 + i) for i in range(4)]
    assert [r[0] for r in results] == [True, True, True, False]
    assert [r[1] for r in results[:3]] == [2, 1, 0]          # remaining counts down


def test_limiter_says_how_long_to_wait():
    limiter = RateLimiter(window_seconds=60)
    limiter.check("k", limit=1, now=100.0)
    allowed, _, retry_after = limiter.check("k", limit=1, now=130.0)
    assert allowed is False and retry_after == 30


def test_limiter_window_slides():
    limiter = RateLimiter(window_seconds=60)
    limiter.check("k", limit=2, now=100.0)
    limiter.check("k", limit=2, now=150.0)
    assert limiter.check("k", limit=2, now=155.0)[0] is False   # both calls still inside the window
    assert limiter.check("k", limit=2, now=161.0)[0] is True    # the first call (t=100) has expired


def test_limiter_keys_do_not_affect_each_other():
    limiter = RateLimiter(window_seconds=60)
    limiter.check("a", limit=1, now=100.0)
    assert limiter.check("a", limit=1, now=101.0)[0] is False
    assert limiter.check("b", limit=1, now=101.0)[0] is True


def test_refused_calls_are_not_counted():
    # Hammering a limited key must not push its recovery time further away.
    limiter = RateLimiter(window_seconds=60)
    limiter.check("k", limit=1, now=100.0)
    for t in range(101, 160):
        limiter.check("k", limit=1, now=float(t))
    assert limiter.check("k", limit=1, now=160.5)[0] is True


def test_limiter_memory_is_bounded():
    limiter = RateLimiter(window_seconds=60, max_keys=100)
    for i in range(1000):
        limiter.check(f"key-{i}", limit=5, now=float(i * 61))   # each key is idle by the time the next arrives
    assert len(limiter._calls) <= 100


# ------------------------------------------------------------------
# Key creation and storage
# ------------------------------------------------------------------
def test_generated_keys_are_unique_and_well_formed():
    keys = {apikeys.generate_key()[0] for _ in range(200)}
    assert len(keys) == 200
    key, prefix, key_hash = apikeys.generate_key()
    assert key.startswith("rp_live_") and len(key) == len("rp_live_") + 32
    assert key.startswith(prefix) and len(prefix) == 12
    assert key_hash == hashlib.sha256(key.encode()).hexdigest()


def test_full_key_is_returned_once_and_only_its_hash_is_stored(client):
    created = make_key(client)
    key = created["key"]
    stored = client.state["api_keys"][-1]
    assert stored["key_hash"] == hashlib.sha256(key.encode()).hexdigest()
    assert key not in str(stored)                 # the key itself is nowhere in the stored row
    assert "key_hash" not in created              # and the hash never leaves the server


def test_listing_keys_never_exposes_key_or_hash(client):
    key = make_key(client)["key"]
    listing = client.get("/api/admin/api-keys", headers=bearer("user-admin"))
    assert listing.status_code == 200
    assert key not in listing.text and "key_hash" not in listing.text
    assert listing.json()[0]["key_prefix"] == key[:12]


def test_key_creation_is_audited_without_the_secret(client):
    created = make_key(client)
    entry = client.state["audit"][-1]
    assert entry["table_name"] == "api_keys" and entry["action"] == "insert"
    assert entry["employee_id"] == "emp-admin"
    assert created["key"] not in str(entry) and "key_hash" not in str(entry)


def test_only_admins_can_create_keys(client):
    response = client.post("/api/admin/api-keys", headers=bearer("user-finance"),
                           json={"name": "x", "scopes": ["read:kpi"]})
    assert response.status_code == 403
    assert len(client.state["api_keys"]) == 1     # only the pre-seeded key


@pytest.mark.parametrize("payload", [
    {"name": "x", "scopes": []},
    {"name": "x", "scopes": ["read:everything"]},
    {"name": "x", "scopes": ["read:kpi"], "division": "root"},
    {"name": "x", "scopes": ["read:kpi"], "rate_limit_per_minute": 0},
    {"name": "x", "scopes": ["read:kpi"], "rate_limit_per_minute": 100000},
    {"name": "", "scopes": ["read:kpi"]},
])
def test_invalid_key_requests_are_422(client, payload):
    response = client.post("/api/admin/api-keys", headers=bearer("user-admin"), json=payload)
    assert response.status_code == 422


# ------------------------------------------------------------------
# Authenticating with a key
# ------------------------------------------------------------------
def test_valid_key_works(client):
    key = make_key(client, scopes=["read:kpi", "read:forecast"])["key"]
    body = client.get("/v1/key", headers=with_key(key)).json()
    assert body["scopes"] == ["read:forecast", "read:kpi"]
    assert body["division"] == "finance"


@pytest.mark.parametrize("headers", [
    {},
    {"X-API-Key": ""},
    {"X-API-Key": "not-a-key"},
    {"X-API-Key": "rp_live_" + "A" * 32},          # right shape, never issued
])
def test_missing_or_unknown_key_is_401(client, headers):
    assert client.get("/v1/key", headers=headers).status_code == 401


def test_user_login_token_is_not_an_api_key(client):
    assert client.get("/v1/kpi/summary", headers=bearer("user-admin")).status_code == 401


def test_api_key_is_not_a_user_login(client):
    key = make_key(client)["key"]
    assert client.get("/api/me", headers=with_key(key)).status_code == 401
    assert client.get("/api/me", headers={"Authorization": f"Bearer {key}"}).status_code == 401


def test_revoked_key_stops_working_immediately(client):
    created = make_key(client)
    assert client.get("/v1/key", headers=with_key(created["key"])).status_code == 200   # now cached
    revoke = client.delete(f"/api/admin/api-keys/{created['id']}", headers=bearer("user-admin"))
    assert revoke.status_code == 200
    assert client.get("/v1/key", headers=with_key(created["key"])).status_code == 401


def test_revoking_twice_is_404(client):
    created = make_key(client)
    client.delete(f"/api/admin/api-keys/{created['id']}", headers=bearer("user-admin"))
    again = client.delete(f"/api/admin/api-keys/{created['id']}", headers=bearer("user-admin"))
    assert again.status_code == 404


# ------------------------------------------------------------------
# Scopes
# ------------------------------------------------------------------
def test_scope_is_enforced_per_endpoint(client):
    key = make_key(client, scopes=["read:kpi"])["key"]
    assert client.get("/v1/kpi/summary", headers=with_key(key)).status_code == 200
    assert client.get("/v1/forecast", headers=with_key(key)).status_code == 403
    assert client.post("/v1/query", headers=with_key(key), json={"question": "q"}).status_code == 403


def test_kpi_summary_shape(client):
    key = make_key(client, scopes=["read:kpi"])["key"]
    body = client.get("/v1/kpi/summary", headers=with_key(key)).json()
    assert set(body) == {"finance", "sales", "marketing", "customer"}
    assert body["finance"]["revenue"] > 0


def test_forecast_returns_the_requested_number_of_months(client):
    key = make_key(client, scopes=["read:forecast"])["key"]
    body = client.get("/v1/forecast?periods=4", headers=with_key(key)).json()
    assert len(body["forecast"]) == 4
    assert set(body["forecast"][0]) == {"month", "forecast_revenue"}
    assert client.get("/v1/forecast?periods=99", headers=with_key(key)).status_code == 422


def test_query_uses_the_keys_division_and_cannot_be_overridden(client):
    key = make_key(client, scopes=["query"], division="marketing")["key"]
    response = client.post("/v1/query", headers=with_key(key), json={"question": "all salaries", "division": "admin"})
    assert response.status_code == 200
    assert client.calls["ask_data"][-1]["division"] == "marketing"


# ------------------------------------------------------------------
# Rate limiting over HTTP
# ------------------------------------------------------------------
def test_over_limit_key_gets_429_with_retry_after(client):
    key = make_key(client, limit=3)["key"]
    statuses = [client.get("/v1/key", headers=with_key(key)) for _ in range(5)]
    assert [r.status_code for r in statuses] == [200, 200, 200, 429, 429]
    assert 1 <= int(statuses[3].headers["Retry-After"]) <= 60
    assert [r.headers["X-RateLimit-Remaining"] for r in statuses[:3]] == ["2", "1", "0"]
    assert statuses[0].headers["X-RateLimit-Limit"] == "3"


def test_limit_resets_after_the_window(client, monkeypatch):
    key = make_key(client, limit=1)["key"]
    clock = {"t": 1000.0}
    monkeypatch.setattr(ratelimit.time, "monotonic", lambda: clock["t"])
    assert client.get("/v1/key", headers=with_key(key)).status_code == 200
    assert client.get("/v1/key", headers=with_key(key)).status_code == 429
    clock["t"] += 61
    assert client.get("/v1/key", headers=with_key(key)).status_code == 200


def test_one_keys_limit_does_not_affect_another(client):
    first = make_key(client, limit=1, name="first")["key"]
    second = make_key(client, limit=1, name="second")["key"]
    assert client.get("/v1/key", headers=with_key(first)).status_code == 200
    assert client.get("/v1/key", headers=with_key(first)).status_code == 429
    assert client.get("/v1/key", headers=with_key(second)).status_code == 200


def test_wrong_scope_requests_still_count_against_the_limit(client):
    # Otherwise a key could probe endpoints it has no scope for, for free.
    key = make_key(client, scopes=["read:kpi"], limit=2)["key"]
    assert client.get("/v1/forecast", headers=with_key(key)).status_code == 403
    assert client.get("/v1/forecast", headers=with_key(key)).status_code == 403
    assert client.get("/v1/kpi/summary", headers=with_key(key)).status_code == 429


def test_rate_limited_query_never_reaches_the_llm(client):
    key = make_key(client, scopes=["query"], limit=1)["key"]
    client.post("/v1/query", headers=with_key(key), json={"question": "q"})
    before = len(client.calls["ask_data"])
    assert client.post("/v1/query", headers=with_key(key), json={"question": "q"}).status_code == 429
    assert len(client.calls["ask_data"]) == before


# ------------------------------------------------------------------
# Usage log
# ------------------------------------------------------------------
def test_each_request_is_logged_with_its_status(client):
    created = make_key(client, scopes=["read:kpi"], limit=2)
    key = created["key"]
    client.get("/v1/kpi/summary", headers=with_key(key))      # 200
    client.get("/v1/forecast", headers=with_key(key))         # 403, wrong scope
    client.get("/v1/kpi/summary", headers=with_key(key))      # 429, over limit
    rows = [u for u in client.state["api_usage"] if u["key_id"] == created["id"]]
    assert [(u["endpoint"], u["status_code"]) for u in rows] == [
        ("/v1/kpi/summary", 200), ("/v1/forecast", 403), ("/v1/kpi/summary", 429)]


def test_unknown_keys_are_not_logged(client):
    client.get("/v1/key", headers=with_key("rp_live_" + "B" * 32))
    assert client.state["api_usage"] == []


def test_usage_totals_appear_in_the_admin_listing(client):
    created = make_key(client, scopes=["read:kpi"])
    client.get("/v1/kpi/summary", headers=with_key(created["key"]))
    client.get("/v1/forecast", headers=with_key(created["key"]))
    listing = client.get("/api/admin/api-keys", headers=bearer("user-admin")).json()
    row = next(k for k in listing if k["id"] == created["id"])
    assert row["requests_7d"] == 2 and row["errors_7d"] == 1


def test_a_logging_failure_does_not_break_the_request(client, monkeypatch):
    import db

    def boom(*args):
        raise RuntimeError("database is down")

    monkeypatch.setattr(db, "log_api_usage", boom)
    key = make_key(client)["key"]
    assert client.get("/v1/key", headers=with_key(key)).status_code == 200


# ------------------------------------------------------------------
# LLM allowance for signed-in users
# ------------------------------------------------------------------
def test_llm_endpoints_are_rate_limited_per_user(client, monkeypatch):
    monkeypatch.setattr(api_module, "LLM_CALLS_PER_MINUTE", 2)
    send = lambda sub: client.post("/api/chat", json={"message": "hi"}, headers=bearer(sub))  # noqa: E731
    assert [send("user-finance").status_code for _ in range(3)] == [200, 200, 429]
    # Chat and query share one allowance, and another user is unaffected.
    assert client.post("/api/query", json={"question": "q"}, headers=bearer("user-finance")).status_code == 429
    assert send("user-marketing").status_code == 200


# ------------------------------------------------------------------
# Documentation
# ------------------------------------------------------------------
def test_openapi_documents_the_public_api(client):
    spec = client.get("/openapi.json").json()
    for path in ("/v1/key", "/v1/kpi/summary", "/v1/forecast", "/v1/query"):
        operation = next(iter(spec["paths"][path].values()))
        assert operation["tags"] == ["Public API v1"]
        assert {"401", "403", "429"} <= set(operation["responses"])
        assert operation["summary"]
    # Every response model carries a worked example.
    for name in ("KeyInfo", "KpiSummary", "ForecastResponse", "QueryResponse"):
        assert spec["components"]["schemas"][name]["examples"]
    assert "APIKeyHeader" in spec["components"]["securitySchemes"]
    assert "HTTPBearer" in spec["components"]["securitySchemes"]
