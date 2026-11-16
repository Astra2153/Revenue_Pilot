"""
public_api.py

Two routers:

  v1      The public, versioned API for other programs. Authenticated with an
          API key in the X-API-Key header (not a user login). Every route
          declares the scope it needs.

  admin   Key management for the Admin page. Authenticated with an admin's
          login token, like the rest of /api.

WHY "/v1" IN THE PATH
Once another program depends on a response shape, changing it breaks them. A
version in the path lets a future /v2 change shapes while /v1 keeps working.

This module never imports the main app (that would be a circular import).
The one thing it needs from it -- the analytics bundle -- arrives through the
get_bundle dependency, which api.py overrides with its real loader.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

import apikeys
import db
import nlquery
import report
from apikeys import ApiKey, require_scope
from auth import CurrentUser, require_admin
from serialize import df_to_records


def get_bundle() -> dict:
    """Replaced by api.py (app.dependency_overrides) with the cached analytics bundle."""
    raise NotImplementedError("api.py must override public_api.get_bundle")


# ------------------------------------------------------------------
# Response models. Besides validation, these give /docs a concrete
# example for every endpoint.
# ------------------------------------------------------------------
class ErrorResponse(BaseModel):
    detail: str = Field(examples=["Unknown or revoked API key."])


class KeyInfo(BaseModel):
    name: str
    scopes: list[str]
    division: str
    rate_limit_per_minute: int
    remaining_this_minute: int

    model_config = {"json_schema_extra": {"examples": [{
        "name": "Finance BI dashboard", "scopes": ["read:kpi", "read:forecast"], "division": "finance",
        "rate_limit_per_minute": 60, "remaining_this_minute": 59,
    }]}}


class KpiSummary(BaseModel):
    finance: dict
    sales: dict
    marketing: dict
    customer: dict

    model_config = {"json_schema_extra": {"examples": [{
        "finance": {"period": "2026-10", "revenue": 1843210.55, "revenue_mom_pct": 3.4, "gross_margin_pct": 61.2},
        "sales": {"top_region": "North America", "top_category": "Hardware"},
        "marketing": {"best_channel": "Referral Program", "best_channel_roi": 40.4},
        "customer": {"total_customers": 400, "high_risk_churn_pct": 21.5},
    }]}}


class ForecastPoint(BaseModel):
    month: str
    forecast_revenue: float


class ForecastResponse(BaseModel):
    metrics: dict
    forecast: list[ForecastPoint]

    model_config = {"json_schema_extra": {"examples": [{
        "metrics": {"mae": 98211.4, "r2": 0.71, "test_size": 5},
        "forecast": [{"month": "2026-12-01", "forecast_revenue": 1902331.2},
                     {"month": "2027-01-01", "forecast_revenue": 1764020.9}],
    }]}}


class QueryRequest(BaseModel):
    question: str = Field(min_length=1, max_length=500, examples=["What is the total revenue for each region?"])
    explain: bool = Field(default=False, description="Also write a one-sentence summary (one extra LLM call).")


class QueryResponse(BaseModel):
    status: str
    question: str
    division: str | None = None
    generated_sql: str | None = None
    row_count: int | None = None
    rows: list[dict] | None = None
    truncated: bool | None = None
    answer: str | None = None
    reason: str | None = None
    error: str | None = None

    model_config = {"json_schema_extra": {"examples": [{
        "status": "ok", "question": "What is the total revenue for each region?", "division": "finance",
        "generated_sql": "select region, sum(revenue) as total_revenue from sales_transactions group by region",
        "row_count": 2, "rows": [{"region": "North America", "total_revenue": 11092993.03},
                                 {"region": "Europe", "total_revenue": 6632520.02}],
        "truncated": False,
    }]}}


# The same error responses apply to every /v1 route; listing them puts them in /docs.
V1_ERRORS = {
    401: {"model": ErrorResponse, "description": "Missing, unknown or revoked API key"},
    403: {"model": ErrorResponse, "description": "The key lacks the scope this endpoint needs"},
    429: {"model": ErrorResponse, "description": "Rate limit exceeded; see the Retry-After header"},
}

v1 = APIRouter(prefix="/v1", tags=["Public API v1"], responses=V1_ERRORS)


@v1.get("/key", response_model=KeyInfo, summary="Describe the key you are using")
def describe_key(request: Request, key: ApiKey = Depends(require_scope(None))):
    """Needs no scope. Useful as a first call to check that a key works."""
    _, remaining = request.state.rate_limit  # set by require_scope for this very request
    return KeyInfo(name=key.name, scopes=key.scopes, division=key.division,
                   rate_limit_per_minute=key.rate_limit_per_minute, remaining_this_minute=remaining)


@v1.get("/kpi/summary", response_model=KpiSummary, summary="Headline KPIs for the latest month")
def kpi_summary(key: ApiKey = Depends(require_scope("read:kpi")), bundle: dict = Depends(get_bundle)):
    """This month against last month for finance, sales, marketing and customers. Scope: `read:kpi`."""
    data = report.gather_monthly_report_data(bundle)
    return {area: data[area] for area in ("finance", "sales", "marketing", "customer")}


@v1.get("/forecast", response_model=ForecastResponse, summary="Revenue forecast")
def forecast(periods: int = Query(6, ge=1, le=24, description="Months ahead"),
             key: ApiKey = Depends(require_scope("read:forecast")), bundle: dict = Depends(get_bundle)):
    """Monthly revenue forecast with the model's hold-out error metrics. Scope: `read:forecast`."""
    forecaster = bundle["forecaster"]
    return {"metrics": forecaster.metrics_, "forecast": df_to_records(forecaster.forecast(periods=periods))}


@v1.post("/query", response_model=QueryResponse, response_model_exclude_none=True,
         summary="Ask a question in plain English")
def query(req: QueryRequest, key: ApiKey = Depends(require_scope("query"))):
    """
    The question is turned into SQL by an LLM, validated, and run read-only.
    The tables it may touch are fixed by the key's `division`, chosen when the
    key was created; the request cannot change it. Scope: `query`.
    """
    return nlquery.ask_data(req.question, division=key.division, explain=req.explain)


# ------------------------------------------------------------------
# Key management (admin login required)
# ------------------------------------------------------------------
admin = APIRouter(prefix="/api/admin/api-keys", tags=["API key management"])


class CreateKeyRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80, examples=["Finance BI dashboard"])
    scopes: list[str] = Field(examples=[["read:kpi", "read:forecast"]])
    division: str = Field(default="admin", description="Table allowlist used by the 'query' scope")
    rate_limit_per_minute: int = Field(default=60, ge=1, le=600)


@admin.get("/scopes")
def list_scopes(user: CurrentUser = Depends(require_admin)):
    return {"scopes": apikeys.SCOPES, "divisions": sorted(nlquery.ALLOWED_TABLES)}


@admin.get("")
def list_keys(user: CurrentUser = Depends(require_admin)):
    """Every key with its last 7 days of usage. Hashes and full keys are never returned."""
    usage = {row["key_id"]: row for row in db.get_api_usage_summary(days=7)}
    keys = []
    for key in db.list_api_keys():
        stats = usage.get(key["id"], {})
        keys.append({**key, "requests_7d": stats.get("requests", 0), "errors_7d": stats.get("errors", 0),
                     "last_used_at": stats.get("last_used_at")})
    return keys


@admin.post("")
def create_key(req: CreateKeyRequest, user: CurrentUser = Depends(require_admin)):
    """Creates a key. The full key is in this response ONLY; it cannot be shown again."""
    try:
        apikeys.validate_new_key(req.scopes, req.division, req.rate_limit_per_minute)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))

    key, prefix, key_hash = apikeys.generate_key()
    row = db.create_api_key(
        name=req.name.strip(), key_prefix=prefix, key_hash=key_hash, scopes=sorted(set(req.scopes)),
        division=req.division, rate_limit_per_minute=req.rate_limit_per_minute, created_by=user.employee_id,
    )
    if not row:
        raise HTTPException(status_code=400, detail="The key could not be created.")
    # The audit entry records WHO created WHICH key -- never the key or its hash.
    db.create_audit_log_entry(
        table_name="api_keys", record_id=row["id"], action="insert", employee_id=user.employee_id,
        new_data={"name": row["name"], "key_prefix": prefix, "scopes": row["scopes"], "division": row["division"]},
    )
    public = {k: v for k, v in row.items() if k != "key_hash"}
    return {**public, "key": key}


@admin.delete("/{key_id}")
def revoke_key(key_id: str, user: CurrentUser = Depends(require_admin)):
    """Revokes a key. It stops working immediately and cannot be restored."""
    row = db.revoke_api_key(key_id)
    if not row:
        raise HTTPException(status_code=404, detail="No active key with that id.")
    apikeys.clear_cache()  # do not let a cached copy keep the key alive
    db.create_audit_log_entry(
        table_name="api_keys", record_id=key_id, action="delete", employee_id=user.employee_id,
        old_data={"name": row.get("name"), "key_prefix": row.get("key_prefix")},
    )
    return {"revoked": True, "key_id": key_id}
