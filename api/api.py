"""
api.py

FastAPI service that wraps the existing analytics.py engine
(RevenueForecaster, CustomerSegmenter, ChurnScorer, compute_marketing_roi,
generate_insights) and serves it over HTTP, reading live data from
Supabase via db.py instead of an in-memory DataFrame.

Run locally:
    uvicorn api.api:app --reload --port 8000

Then visit http://localhost:8000/docs for interactive API docs.
"""

from __future__ import annotations

import os
import sys
import threading
import time
from contextlib import asynccontextmanager

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root (for analytics.py, data_generator.py)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # api/ folder itself (for db.py)

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from starlette.background import BackgroundTask
from pydantic import BaseModel

import db
import chatbot
import report
import nlquery
import kpi
import auth
import public_api
import bridge
import forecast_trust
from ratelimit import RateLimiter
from serialize import df_to_records
from auth import CurrentUser, get_current_user, require_admin, require_area, require_team_lead
from lazy import lazy_module

pd = lazy_module("pandas")
analytics = lazy_module("analytics")


@asynccontextmanager
async def lifespan(_: FastAPI):
    # A background thread, so the server answers straight away while it warms up.
    threading.Thread(target=warm_up, daemon=True).start()
    yield


app = FastAPI(
    lifespan=lifespan,
    title="RevenuePilot API",
    version="1.0.0",
    description=(
        "Two ways in:\n\n"
        "- **/api/...** is used by the RevenuePilot web app. Send a signed-in user's token: "
        "`Authorization: Bearer <token>`. What a user may read depends on their role and department.\n"
        "- **/v1/...** is the public API for other programs. Send an API key: `X-API-Key: rp_live_...`. "
        "Keys are created by an admin, carry scopes, and are rate limited.\n\n"
        "Use the **Authorize** button to try either from this page."
    ),
)

# CORS: which websites' JavaScript may call this API from a browser.
# Set CORS_ORIGINS on Render to a comma-separated list (your Vercel URL and
# http://localhost:5173) to lock it down; unset means any origin. Every data
# endpoint also needs a valid login token, so CORS is a second layer, not the lock.
_cors_origins = [o.strip() for o in os.getenv("CORS_ORIGINS", "*").split(",") if o.strip()]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_methods=["*"],
    allow_headers=["*"],
    max_age=7200,  # browsers may reuse a permission check for 2 hours instead of asking before each call
)
app.add_middleware(GZipMiddleware, minimum_size=1000, compresslevel=5)

# ------------------------------------------------------------------
# The analytics bundle: every table and every fitted model, each worked out
# the first time something asks for it and then kept.
#
# So the revenue chart waits for one small table, not for eight models it does
# not use. Each part has its own lock: if several requests want the same part
# at once, one of them does the work and the rest wait for that result. (Doing
# it once each is what used to spike the memory on Render.)
# ------------------------------------------------------------------
def _table(load, required=False):
    df = load()
    if required and df.empty:
        raise HTTPException(status_code=503, detail="No data found -- has seed_data.py been run yet?")
    return df


def _fit_segments(b):
    segmenter = analytics.CustomerSegmenter(n_clusters=4)
    return segmenter, segmenter.fit_predict(b["sales"], b["customers"])


def _fit_churn(b):
    scorer = analytics.ChurnScorer()
    return scorer, scorer.fit_predict(b["rfm_result"])


def _anomalies():
    return analytics.AnomalyDetector(contamination=0.08)


TABLES = {
    "customers": lambda b: _table(db.load_customers),
    "sales": lambda b: _table(db.load_sales, required=True),
    "marketing": lambda b: _table(db.load_marketing),
    "finance": lambda b: _table(db.load_finance, required=True),
}


def _fingerprint(b) -> str:
    """Changes when any value in any table changes, or when a new version is deployed."""
    sums = [int(pd.util.hash_pandas_object(b[t], index=False).sum()) for t in TABLES]
    return "-".join(map(str, [os.getenv("RENDER_GIT_COMMIT", "dev"), *sums]))


def _saved(name, compute):
    """A part whose JSON result is reused from the last run if the data is exactly the same."""
    return lambda b: b["snapshot"][name] if name in b["snapshot"] else compute(b)


def _trust(b) -> dict:
    result = forecast_trust.trust_report(b["finance"], b["forecaster"])
    return {**result, **{k: df_to_records(pd.DataFrame(result[k])) for k in ("backtest", "history", "forecast")}}


SAVED = {
    "roi_records": lambda b: df_to_records(b["roi_summary"]),
    "monthly": lambda b: report.gather_monthly_report_data(b),
    "insights": lambda b: analytics.generate_insights(
        b["sales"], b["marketing"], b["finance"], b["rfm_result"], b["churn_result"], b["roi_summary"],
        b["forecaster"].forecast(periods=6)),
    "trust": _trust,
}
PARTS = {
    **TABLES,
    "fingerprint": _fingerprint,
    "snapshot": lambda b: db.load_snapshot(b["fingerprint"]),
    **{name: _saved(name, compute) for name, compute in SAVED.items()},
    "segments": _fit_segments,
    "segmenter": lambda b: b["segments"][0],
    "rfm_result": lambda b: b["segments"][1],
    "roi_summary": lambda b: analytics.compute_marketing_roi(b["marketing"], b["rfm_result"]["monetary"].median()),
    "forecaster": lambda b: analytics.RevenueForecaster().fit(b["finance"]),
    "churn": _fit_churn,
    "churn_scorer": lambda b: b["churn"][0],
    "churn_result": lambda b: b["churn"][1],
    "finance_anomalies": lambda b: _anomalies().detect_finance(b["finance"]),
    "marketing_anomalies": lambda b: _anomalies().detect_marketing(b["marketing"]),
    "sales_anomalies": lambda b: _anomalies().detect_sales(b["sales"], b["customers"], top_n=100),
    "cohort_table": lambda b: analytics.CohortAnalyzer().build_cohort_table(b["sales"], b["customers"]),
    "cohort_matrix": lambda b: analytics.CohortAnalyzer().retention_matrix(b["cohort_table"]),
}


class Bundle(dict):
    """A dict that works out a missing part on first use, once."""

    def __init__(self, known=()):
        super().__init__(known)
        self._locks = {part: threading.Lock() for part in PARTS}

    def __missing__(self, part):
        with self._locks[part]:  # KeyError here = no such part
            if part not in self:
                self[part] = PARTS[part](self)
            return self[part]

    def load_tables(self) -> None:
        db.in_parallel(*(lambda t=t: self[t] for t in TABLES))

    def warm(self) -> Bundle:
        """Work out every part now, dashboard results first, and save those for next time."""
        self.load_tables()
        for part in PARTS:
            self[part]
        if set(self["snapshot"]) != set(SAVED):
            db.save_snapshot(self["fingerprint"], {name: self[name] for name in SAVED})
        return self


def build_bundle(customers, sales, marketing, finance) -> Bundle:
    """A bundle from data already in memory, so tests need no database."""
    return Bundle({"customers": customers, "sales": sales, "marketing": marketing, "finance": finance, "snapshot": {}})


# This demo's data does not change minute to minute, so it is reloaded at most
# every 30 minutes. When it is due, the old bundle keeps being served while the
# new one is built in the background: nobody waits for a reload.
CACHE_TTL_SECONDS = 1800
_cache = {"loaded_at": 0.0, "data": None}
_cache_lock = threading.Lock()
_reload_lock = threading.Lock()


def get_data() -> Bundle:
    with _cache_lock:
        if _cache["data"] is None:
            _cache.update(data=Bundle(), loaded_at=time.monotonic())
        elif time.monotonic() - _cache["loaded_at"] > CACHE_TTL_SECONDS:
            _cache["loaded_at"] = time.monotonic()  # so only this request starts a reload
            threading.Thread(target=_try, args=(reload_data,), daemon=True).start()
        return _cache["data"]


def reload_data() -> None:
    with _reload_lock:
        fresh = Bundle().warm()
        with _cache_lock:
            _cache.update(data=fresh, loaded_at=time.monotonic())


def _try(task) -> None:
    """Background work must never take the server down; the next request simply tries again."""
    try:
        task()
    except Exception as e:
        print(f"Background task {task.__name__} failed: {type(e).__name__}", flush=True)


def warm_up() -> None:
    """Runs once after start-up, in the order a visitor needs things: sign-in, dashboard, the rest."""
    started = time.monotonic()
    _try(connect_database)
    _try(load_dashboard)
    print(f"Warm-up: dashboard ready after {time.monotonic() - started:.1f}s", flush=True)
    _try(load_models)
    print(f"Warm-up: everything ready after {time.monotonic() - started:.1f}s", flush=True)


def connect_database() -> None:
    db.get_client()
    db.get_client(use_service_role=True)


def load_dashboard() -> None:
    data = get_data()
    data.load_tables()
    data["roi_records"], data["insights"]
    get_scorecard()


def load_models() -> None:
    get_data().warm()


# ------------------------------------------------------------------
# Public API (/v1) and API-key management
# ------------------------------------------------------------------
app.include_router(public_api.v1)
app.include_router(public_api.admin)
# The /v1 router asks for "the analytics bundle" without knowing where it comes
# from; this line plugs in the cached loader above. The lambda looks get_data
# up at call time, so tests that replace get_data are honoured.
app.dependency_overrides[public_api.get_bundle] = lambda: get_data()


@app.middleware("http")
async def record_api_key_usage(request: Request, call_next):
    """
    For /v1 requests made with a recognised key: add rate-limit headers and
    write one usage row. The row is written AFTER the response has been sent
    (a background task), so logging adds no latency and a logging failure can
    never break a request.
    """
    response = await call_next(request)
    if request.url.path.startswith("/v1/"):
        limit = getattr(request.state, "rate_limit", None)
        if limit:
            response.headers["X-RateLimit-Limit"] = str(limit[0])
            response.headers["X-RateLimit-Remaining"] = str(limit[1])
        key_id = getattr(request.state, "api_key_id", None)
        if key_id:
            response.background = BackgroundTask(_log_usage, key_id, request.url.path, response.status_code)
    return response


def _log_usage(key_id: str, endpoint: str, status_code: int) -> None:
    try:
        db.log_api_usage(key_id, endpoint, status_code)
    except Exception:
        pass  # usage logging is best effort


# The two LLM endpoints spend Gemini quota, so each signed-in user gets a
# per-minute allowance. One runaway browser tab cannot drain the quota for everyone.
LLM_CALLS_PER_MINUTE = int(os.getenv("LLM_CALLS_PER_MINUTE", "20"))
_llm_limiter = RateLimiter(window_seconds=60)


def limit_llm_use(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    allowed, _, retry_after = _llm_limiter.check(user.employee_id, LLM_CALLS_PER_MINUTE)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail=f"Too many AI requests. Try again in {retry_after} seconds.",
            headers={"Retry-After": str(retry_after)},
        )
    return user


# ------------------------------------------------------------------
# Endpoints
# ------------------------------------------------------------------
@app.get("/health", include_in_schema=False)
@app.get("/api/health")
async def health():
    """Touches no data and waits for no worker thread, so it answers even while the server warms up."""
    return {"status": "ok"}


@app.get("/api/me")
def me(user: CurrentUser = Depends(get_current_user)):
    """Who the signed-in user is and which areas of the app they may open."""
    return {
        "employee_id": user.employee_id,
        "full_name": user.full_name,
        "email": user.email,
        "role": user.role,
        "department": user.department,
        "division": user.division,
        "areas": user.areas,
        "is_admin": user.is_admin,
        "is_team_lead": user.is_admin or (user.role == "manager" and "crm" in user.areas),
    }


class SessionLogRequest(BaseModel):
    device: str | None = None


@app.post("/api/auth/session")
def log_session(req: SessionLogRequest, request: Request, user: CurrentUser = Depends(get_current_user)):
    """Called once by the frontend right after sign-in, to record it in the sign-in log."""
    client_ip = request.client.host if request.client else None
    try:
        db.create_login_log_entry(employee_id=user.employee_id, device=req.device, ip_address=client_ip)
    except Exception:
        # A logging failure must never block a legitimate sign-in.
        return {"logged": False}
    return {"logged": True}


@app.post("/api/refresh", dependencies=[Depends(require_admin)])
def refresh_cache():
    """Forces an immediate reload from Supabase + model refit, bypassing the cache TTL."""
    reload_data()
    return {"status": "refreshed"}


@app.get("/api/forecast", dependencies=[Depends(require_area("finance"))])
def forecast(periods: int = Query(6, ge=1, le=24)):
    data = get_data()
    fc = data["forecaster"].forecast(periods=periods)
    return {
        "metrics": data["forecaster"].metrics_,
        "forecast": df_to_records(fc),
        "feature_importances": df_to_records(data["forecaster"].feature_importances()),
    }


@app.get("/api/forecast/trust", dependencies=[Depends(require_area("finance"))])
def forecast_trust_report():
    """
    A rolling-origin backtest of the revenue forecast against a naive baseline:
    error per horizon, measured interval coverage, and the cost ratios the
    what-if panel uses. All computed from the data; no LLM.
    """
    return get_data()["trust"]


@app.get("/api/segments", dependencies=[Depends(require_area("customer"))])
def segments():
    data = get_data()
    return {"customers": df_to_records(data["rfm_result"])}


@app.get("/api/segments/summary", dependencies=[Depends(require_area("customer"))])
def segments_summary():
    data = get_data()
    summary = data["segmenter"].segment_summary(data["rfm_result"])
    return {"summary": df_to_records(summary)}


@app.get("/api/churn", dependencies=[Depends(require_area("customer"))])
def churn():
    data = get_data()
    return {
        "metrics": data["churn_scorer"].metrics_,
        "customers": df_to_records(data["churn_result"]),
        "feature_importances": df_to_records(data["churn_scorer"].feature_importances()),
    }


@app.get("/api/marketing/roi", dependencies=[Depends(require_area("marketing"))])
def marketing_roi():
    data = get_data()
    return {"channels": data["roi_records"]}


def _visible_blocks(blocks: dict, user: CurrentUser) -> dict:
    """
    Company-wide summaries are dicts keyed by area (sales/marketing/finance/
    customer/crm, plus a few "<area>_something" extras). Drop the areas this
    user may not see; keep keys that belong to no area.
    """
    def area_of(key: str):
        # "finance" -> finance; "finance_anomalies_total" -> finance; "period" -> None
        prefix = key.split("_")[0]
        return prefix if prefix in auth.AREA_TABLES else None

    return {k: v for k, v in blocks.items() if area_of(k) is None or area_of(k) in user.areas}


@app.get("/api/insights")
def insights(user: CurrentUser = Depends(get_current_user)):
    return _visible_blocks(get_data()["insights"], user)


@app.get("/api/sales/raw", dependencies=[Depends(require_area("sales"))])
def sales_raw(limit: int = Query(500, ge=1, le=5000)):
    data = get_data()
    return {"rows": df_to_records(data["sales"].head(limit))}


@app.get("/api/finance/raw", dependencies=[Depends(require_area("finance"))])
def finance_raw():
    data = get_data()
    return {"rows": df_to_records(data["finance"])}


@app.get("/api/marketing/raw", dependencies=[Depends(require_area("marketing"))])
def marketing_raw():
    data = get_data()
    return {"rows": df_to_records(data["marketing"])}


@app.get("/api/anomalies/finance", dependencies=[Depends(require_area("finance"))])
def anomalies_finance():
    data = get_data()
    df = data["finance_anomalies"]
    return {
        "rows": df_to_records(df),
        "flagged_count": int(df["is_anomaly"].sum()),
    }


@app.get("/api/anomalies/marketing", dependencies=[Depends(require_area("marketing"))])
def anomalies_marketing():
    data = get_data()
    df = data["marketing_anomalies"]
    return {
        "rows": df_to_records(df),
        "flagged_count": int(df["is_anomaly"].sum()),
    }


@app.get("/api/sales/bridge", dependencies=[Depends(require_area("sales"))])
def sales_bridge(
    months: int = Query(3, description="Length of each period in months: 1, 3, 6 or 12"),
    dimension: str = Query("region_and_category"),
    end_month: str = Query(None, pattern=r"^\d{4}-\d{2}$", description="Last month of the later period, YYYY-MM"),
):
    """
    Why revenue changed between two periods, split into volume, mix and price
    effects that sum to the change exactly. Deterministic: no LLM involved.
    """
    try:
        return bridge.revenue_bridge(get_data()["sales"], months=months, dimension=dimension, end_month=end_month)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))


@app.get("/api/sales/bridge/narrative", dependencies=[Depends(require_area("sales"))])
def sales_bridge_narrative(
    months: int = Query(3), dimension: str = Query("region_and_category"),
    end_month: str = Query(None, pattern=r"^\d{4}-\d{2}$"),
    user: CurrentUser = Depends(limit_llm_use),
):
    """
    An LLM explanation of the bridge, written only from the computed figures.
    If the model uses any number it was not given, its text is thrown away
    and the rule-based summary is returned instead (source: "rules").
    """
    try:
        result = bridge.revenue_bridge(get_data()["sales"], months=months, dimension=dimension, end_month=end_month)
    except ValueError as e:
        raise HTTPException(status_code=422, detail=str(e))
    text = bridge.generate_bridge_narrative(result)
    return {"narrative": text or result["summary"], "source": "llm" if text else "rules"}


@app.get("/api/anomalies/sales", dependencies=[Depends(require_area("sales"))])
def anomalies_sales():
    data = get_data()
    df = data["sales_anomalies"]
    return {
        "rows": df_to_records(df),
        "flagged_count": int(df["is_anomaly"].sum()),
    }


@app.get("/api/cohorts", dependencies=[Depends(require_area("customer"))])
def cohorts():
    """Long-format cohort table: one row per (cohort_month, period_number)."""
    data = get_data()
    return {"rows": df_to_records(data["cohort_table"])}


@app.get("/api/cohorts/matrix", dependencies=[Depends(require_area("customer"))])
def cohorts_matrix():
    """
    Wide cohort x period retention matrix, shaped for a heatmap chart.
    Each row is one signup cohort; each key under 'periods' is the number
    of months since that cohort signed up, mapped to its retention rate
    (0.0-1.0, or null where that cohort hasn't reached that period yet).
    """
    data = get_data()
    matrix = data["cohort_matrix"].reset_index()
    matrix["cohort_month"] = pd.to_datetime(matrix["cohort_month"]).dt.strftime("%Y-%m")
    period_cols = [c for c in matrix.columns if c != "cohort_month"]

    rows = []
    for _, row in matrix.iterrows():
        periods = {}
        for col in period_cols:
            val = row[col]
            periods[str(col)] = None if pd.isna(val) else float(val)
        rows.append({"cohort_month": row["cohort_month"], "periods": periods})

    return {"rows": rows}


class ChatRequest(BaseModel):
    message: str
    module: str | None = None  # "sales" | "marketing" | "finance" | "customer" | None (all)


@app.post("/api/chat")
def chat(req: ChatRequest, user: CurrentUser = Depends(limit_llm_use)):
    if req.module and req.module not in chatbot.MODULES:
        raise HTTPException(status_code=422, detail=f"module must be one of {sorted(chatbot.MODULES)} or omitted")
    # The chatbot is grounded in a data summary. Build that summary only from
    # the areas this user may see, so it cannot leak another division's numbers.
    allowed_modules = [m for m in sorted(chatbot.MODULES) if m in user.areas]
    if not allowed_modules:
        raise HTTPException(status_code=403, detail="Your role does not include any analytics area.")
    if req.module and req.module not in allowed_modules:
        raise HTTPException(status_code=403, detail=f"Your role does not include the {req.module} area.")
    data = get_data()
    result = chatbot.ask(req.message, data, module=req.module, allowed_modules=allowed_modules)
    return result


@app.get("/api/reports/monthly/preview", dependencies=[Depends(require_admin)])
def report_preview():
    """Builds the report data + both narratives WITHOUT sending an email -- use this to check content first."""
    data = get_data()
    report_data = report.gather_monthly_report_data(data)
    narrative = report.generate_report_narrative(report_data)
    causal_narrative = report.generate_causal_narrative(data, report_data)
    html = report.render_report_html(report_data, narrative, causal_narrative)
    return {"report_data": report_data, "narrative": narrative, "causal_narrative": causal_narrative, "html": html}


class SendReportRequest(BaseModel):
    to_emails: list[str]


@app.post("/api/reports/monthly/send", dependencies=[Depends(require_admin)])
def report_send(req: SendReportRequest):
    if not req.to_emails:
        raise HTTPException(status_code=422, detail="to_emails must contain at least one address")
    data = get_data()
    result = report.build_and_send_monthly_report(data, req.to_emails)
    return {
        "narrative": result["narrative"],
        "send_result": result["send_result"],
    }


class NLQueryRequest(BaseModel):
    question: str
    # Honoured ONLY for admins, to preview what a division can see ("view as").
    # For everyone else it is ignored: their division comes from their login.
    division: str | None = None
    explain: bool = True


def _query_division(user: CurrentUser, requested: str | None) -> str:
    """
    Which division's table allowlist applies to this caller.

    The division is derived on the server from the signed-in user's department.
    It is never taken from the request for a non-admin -- otherwise anyone could
    send {"division": "admin"} and read every table.
    """
    if user.division is None:
        raise HTTPException(status_code=403, detail="Your account has no department, so it cannot query data.")
    if user.is_admin and requested:
        if requested not in nlquery.ALLOWED_TABLES:
            raise HTTPException(
                status_code=422,
                detail=f"division must be one of {sorted(nlquery.ALLOWED_TABLES)}",
            )
        return requested
    return user.division


@app.post("/api/query")
def natural_language_query(req: NLQueryRequest, user: CurrentUser = Depends(limit_llm_use)):
    """
    Ask a question in plain English; get back the generated SQL, the rows, and a
    one-line summary.

    Which tables the query may touch depends on the signed-in user's division
    (see nlquery.ALLOWED_TABLES). Generated SQL is validated before execution and
    run read-only -- a query that fails validation returns status 'refused' with
    the reason, and is never executed.
    """
    if not req.question.strip():
        raise HTTPException(status_code=422, detail="question must not be empty")
    division = _query_division(user, req.division)
    return nlquery.ask_data(req.question, division=division, explain=req.explain)


@app.get("/api/query/schema")
def query_schema(division: str | None = Query(None), user: CurrentUser = Depends(get_current_user)):
    """Which tables and columns the signed-in user can query. Useful for the UI's help text."""
    division = _query_division(user, division)
    allowed = sorted(nlquery.ALLOWED_TABLES[division])
    return {
        "division": division,
        "tables": {t: nlquery.TABLE_SCHEMAS[t] for t in allowed if t in nlquery.TABLE_SCHEMAS},
        "max_rows": nlquery.MAX_ROWS,
    }


# The scorecard adds two CRM queries to the bundle, so it is kept for a few minutes.
SCORECARD_TTL_SECONDS = 300
_scorecard = {"bundle": None, "at": 0.0, "blocks": None}
_scorecard_lock = threading.Lock()


def get_scorecard() -> dict:
    data = get_data()
    with _scorecard_lock:
        if _scorecard["bundle"] is not data or time.monotonic() - _scorecard["at"] > SCORECARD_TTL_SECONDS:
            _scorecard.update(blocks=kpi.gather_company_kpis(data), bundle=data, at=time.monotonic())
        return _scorecard["blocks"]


@app.get("/api/kpi/company")
def kpi_company(user: CurrentUser = Depends(get_current_user)):
    """
    Scorecard: finance/sales/marketing/customer blocks plus company-wide CRM
    stats. Admins get every block; other roles get only their own areas.
    """
    return _visible_blocks(get_scorecard(), user)


@app.get("/api/kpi/leaderboard", dependencies=[Depends(require_team_lead)])
def kpi_leaderboard():
    """
    Every sales employee's RAW and difficulty-adjusted NORMALIZED metrics,
    side by side, sorted by the normalized figure. Also returns the
    data-driven difficulty weights themselves, so the adjustment is always
    visible and auditable rather than a hidden black box.
    """
    return kpi.build_leaderboard()


@app.get("/api/kpi/employee/{employee_id}")
def kpi_employee(employee_id: str, user: CurrentUser = Depends(get_current_user)):
    """One employee's raw + normalized metrics plus a strictly evidence-grounded narrative."""
    # You may always see your own numbers; seeing a colleague's needs a team lead.
    if employee_id != user.employee_id:
        require_team_lead(user)
    result = kpi.get_employee_kpi(employee_id)
    if "error" in result:
        raise HTTPException(status_code=404, detail=result["error"])
    return result


@app.get("/api/kpi/fairness-audit", dependencies=[Depends(require_team_lead)])
def kpi_fairness_audit():
    """
    Deterministic statistical check: does the NORMALIZED score still show a
    systematic gap across segment-focus groups after difficulty-weighting?
    Not an LLM judgment call -- a factual computation over the same data
    the leaderboard uses.
    """
    return kpi.run_fairness_audit()


# ------------------------------------------------------------------
# Employee & department management (Admin Portal)
#
# ACCESS CONTROL: every endpoint in this section requires an admin
# (Depends(require_admin)). The admin is identified from their verified login
# token, and that identity is written to the audit log as the actor.
# ------------------------------------------------------------------
VALID_ROLES = {"admin", "manager", "employee"}


class EmployeeCreateRequest(BaseModel):
    full_name: str
    email: str
    role: str  # "admin" | "manager" | "employee"
    department_id: str | None = None
    manager_id: str | None = None


class EmployeeUpdateRequest(BaseModel):
    full_name: str | None = None
    email: str | None = None
    role: str | None = None
    department_id: str | None = None
    manager_id: str | None = None


def _check_role(role: str | None) -> None:
    if role is not None and role not in VALID_ROLES:
        raise HTTPException(status_code=422, detail=f"role must be one of {sorted(VALID_ROLES)}")


@app.get("/api/departments", dependencies=[Depends(require_admin)])
def list_departments():
    return db.get_departments()


@app.get("/api/employees", dependencies=[Depends(require_admin)])
def list_employees():
    df = db.get_all_employees()
    if df.empty:
        return []
    return df_to_records(df)


@app.post("/api/employees")
def create_employee(req: EmployeeCreateRequest, admin: CurrentUser = Depends(require_admin)):
    _check_role(req.role)
    result = db.create_employee(
        full_name=req.full_name,
        email=req.email,
        role=req.role,
        department_id=req.department_id,
        manager_id=req.manager_id,
    )
    if not result:
        raise HTTPException(status_code=400, detail="Employee could not be created.")
    db.create_audit_log_entry(
        table_name="employees", record_id=result["id"], action="insert",
        new_data=result, employee_id=admin.employee_id,
    )
    return result


@app.put("/api/employees/{employee_id}")
def update_employee(employee_id: str, req: EmployeeUpdateRequest, admin: CurrentUser = Depends(require_admin)):
    updates = {k: v for k, v in req.model_dump().items() if v is not None}
    if not updates:
        raise HTTPException(status_code=400, detail="No fields provided to update.")
    _check_role(req.role)
    # Stop an admin locking themselves out by removing their own admin role.
    if employee_id == admin.employee_id and req.role is not None and req.role != "admin":
        raise HTTPException(status_code=400, detail="You cannot remove your own admin role.")
    old_data = db.get_employee_by_id(employee_id)
    result = db.update_employee(employee_id, updates)
    if not result:
        raise HTTPException(status_code=404, detail=f"No employee found with id {employee_id}")
    db.create_audit_log_entry(
        table_name="employees", record_id=employee_id, action="update",
        old_data=old_data or None, new_data=result, employee_id=admin.employee_id,
    )
    auth.clear_cache()  # a role or department change must apply immediately
    return result


@app.delete("/api/employees/{employee_id}")
def delete_employee(employee_id: str, admin: CurrentUser = Depends(require_admin)):
    if employee_id == admin.employee_id:
        raise HTTPException(status_code=400, detail="You cannot delete your own account.")
    old_data = db.get_employee_by_id(employee_id)
    deleted = db.delete_employee(employee_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"No employee found with id {employee_id}")
    db.create_audit_log_entry(
        table_name="employees", record_id=employee_id, action="delete",
        old_data=old_data or None, employee_id=admin.employee_id,
    )
    auth.clear_cache()  # a deleted employee must lose access immediately
    return {"deleted": True, "employee_id": employee_id}


@app.get("/api/audit-log", dependencies=[Depends(require_admin)])
def audit_log(table_name: str = Query(None), limit: int = Query(200, ge=1, le=1000)):
    df = db.get_audit_log(table_name=table_name, limit=limit)
    if df.empty:
        return []
    return df_to_records(df)


@app.get("/api/admin/sessions", dependencies=[Depends(require_admin)])
def admin_sessions(limit: int = Query(50, ge=1, le=500)):
    """Recent sign-ins to the app, newest first."""
    df = db.get_login_logs(limit=limit)
    if df.empty:
        return []
    return df_to_records(df)


@app.post("/api/reports/monthly/send-all", dependencies=[Depends(require_admin)])
def report_send_all():
    """
    Sends the full combined monthly report to every admin employee --
    recipients pulled live from Supabase (employees table where
    role='admin'), not typed by hand. Run api/seed_org.py first if no
    admin employees have been seeded yet.
    """
    data = get_data()
    result = report.send_all_reports(data)
    return result
