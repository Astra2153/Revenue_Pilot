"""
auth.py

Authentication (who are you?) and authorization (what may you see?) for the API.

HOW A REQUEST IS AUTHENTICATED
1. The React app signs the user in with Supabase Auth and gets an access token
   (a JWT). It sends that token on every request: `Authorization: Bearer <jwt>`.
2. verify_token() proves the token is genuine and not expired.
3. The token's `sub` (the Supabase auth user id) is looked up in the employees
   table (employees.auth_user_id). The employee row -- NOT the token and NOT
   the request body -- decides the role and the department.

WHY THE ROLE COMES FROM THE DATABASE, NOT THE TOKEN
Anything the browser sends can be edited by the user. The only thing we trust
from the browser is a signed token that says "this is auth user X". Everything
else about X is read on the server.

AUTHORIZATION MODEL
- role `admin`           -> everything.
- everyone else          -> a "division" derived from their department.
- A division may open an "area" (finance, marketing, sales, customer, crm) only
  if nlquery.ALLOWED_TABLES lets that division read every table the area is
  built from. So ONE allowlist governs both the natural-language SQL engine and
  the REST endpoints -- they cannot drift apart.
"""

import base64
import hashlib
import hmac
import json
import os
import threading
import time
from dataclasses import dataclass, field

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

import db
import nlquery

# Department name (as stored in the departments table) -> division key used by
# nlquery.ALLOWED_TABLES.
DEPARTMENT_TO_DIVISION = {
    "Sales": "sales",
    "Marketing": "marketing",
    "Finance": "finance",
    "Customer Intelligence": "customer",
}

# Which tables each area of the app is built from.
AREA_TABLES = {
    "finance": {"finance_records"},
    "marketing": {"marketing_campaigns"},
    "sales": {"sales_transactions"},
    "customer": {"customers", "sales_transactions"},  # RFM + churn need both
    "crm": {"crm_deals"},
}

CACHE_TTL_SECONDS = 60   # how long a verified token / employee row is reused
CACHE_MAX_ENTRIES = 500  # hard cap so the cache can never grow without bound


class AuthError(Exception):
    """The token is missing, malformed, forged or expired."""


@dataclass
class CurrentUser:
    employee_id: str
    full_name: str
    email: str
    role: str                 # "admin" | "manager" | "employee"
    department: str | None    # e.g. "Finance"
    division: str | None      # e.g. "finance"; "admin" for admins; None if no department
    areas: list = field(default_factory=list)

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


# ------------------------------------------------------------------
# Small TTL cache (token -> claims, auth user id -> employee row).
# Without it every API call would make one or two extra round trips to
# Supabase. The trade-off: a role change can take up to CACHE_TTL_SECONDS
# to apply -- except changes made through this API, which call clear_cache().
# ------------------------------------------------------------------
_cache: dict = {}
_cache_lock = threading.Lock()


def _cache_get(key: str):
    with _cache_lock:
        hit = _cache.get(key)
        if hit and hit[0] > time.time():
            return hit[1]
        return None


def _cache_put(key: str, value) -> None:
    with _cache_lock:
        if len(_cache) >= CACHE_MAX_ENTRIES:
            _cache.clear()  # simple and safe: worst case is a few extra lookups
        _cache[key] = (time.time() + CACHE_TTL_SECONDS, value)


def clear_cache() -> None:
    with _cache_lock:
        _cache.clear()


# ------------------------------------------------------------------
# Token verification
# ------------------------------------------------------------------
def _b64url_decode(part: str) -> bytes:
    # JWTs drop the base64 "=" padding; put it back before decoding.
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def verify_hs256(token: str, secret: str, now: float | None = None) -> dict:
    """
    Verify a Supabase HS256 access token locally and return its claims.

    A JWT is three base64url parts: header.payload.signature. The signature is
    HMAC-SHA256(secret, "header.payload"). Only someone holding the secret can
    produce a matching signature, so recomputing it proves the payload was not
    edited.
    """
    try:
        header_b64, payload_b64, signature_b64 = token.split(".")
        header = json.loads(_b64url_decode(header_b64))
        payload = json.loads(_b64url_decode(payload_b64))
        signature = _b64url_decode(signature_b64)
    except Exception:
        raise AuthError("Malformed token.")

    # Pin the algorithm. Trusting the header's own "alg" is the classic JWT
    # hole: an attacker sets alg to "none" and sends no signature at all.
    if header.get("alg") != "HS256":
        raise AuthError("Unexpected token algorithm.")

    expected = hmac.new(secret.encode(), f"{header_b64}.{payload_b64}".encode(), hashlib.sha256).digest()
    # compare_digest takes the same time whether the first or last byte is wrong.
    if not hmac.compare_digest(signature, expected):
        raise AuthError("Token signature is not valid.")

    now = time.time() if now is None else now
    if not isinstance(payload.get("exp"), (int, float)) or payload["exp"] <= now:
        raise AuthError("Token has expired.")

    # Supabase's anon and service_role API keys are ALSO JWTs signed with this
    # same secret. They carry role "anon"/"service_role" and no user id, so
    # these two checks stop anyone using the public anon key as a login token.
    if payload.get("role") != "authenticated" or payload.get("aud") != "authenticated":
        raise AuthError("Token is not a signed-in user's token.")
    if not payload.get("sub"):
        raise AuthError("Token has no user id.")

    return {"sub": payload["sub"], "email": payload.get("email")}


def _token_algorithm(token: str) -> str | None:
    try:
        return json.loads(_b64url_decode(token.split(".")[0])).get("alg")
    except Exception:
        return None


def verify_token(token: str) -> dict:
    """
    Returns {"sub": <auth user id>, "email": ...} or raises AuthError.

    Two ways to verify, because Supabase projects sign tokens in two ways:
    - HS256 with a shared secret (SUPABASE_JWT_SECRET set): checked locally,
      no network call.
    - Anything else (newer projects use asymmetric keys), or no secret
      configured: we ask Supabase Auth itself whether the token is valid.
      Slower, so the answer is cached for CACHE_TTL_SECONDS.
    """
    secret = os.environ.get("SUPABASE_JWT_SECRET")
    if secret and _token_algorithm(token) == "HS256":
        return verify_hs256(token, secret)

    cache_key = "tok:" + hashlib.sha256(token.encode()).hexdigest()
    cached = _cache_get(cache_key)
    if cached:
        return cached
    try:
        claims = db.get_auth_user(token)
    except Exception:
        raise AuthError("Token was rejected by the auth server.")
    if not claims or not claims.get("sub"):
        raise AuthError("Token was rejected by the auth server.")
    _cache_put(cache_key, claims)
    return claims


# ------------------------------------------------------------------
# Authorization helpers
# ------------------------------------------------------------------
def division_for(role: str, department: str | None) -> str | None:
    if role == "admin":
        return "admin"
    return DEPARTMENT_TO_DIVISION.get(department or "")


def areas_for(division: str | None) -> list:
    """Areas this division may open: every table the area needs must be allowed."""
    if division not in nlquery.ALLOWED_TABLES:
        return []
    allowed = nlquery.ALLOWED_TABLES[division]
    return sorted(area for area, tables in AREA_TABLES.items() if tables <= allowed)


def _load_user(auth_user_id: str) -> CurrentUser | None:
    cache_key = "emp:" + auth_user_id
    cached = _cache_get(cache_key)
    if cached:
        return cached
    row = db.get_employee_by_auth_user_id(auth_user_id)
    if not row:
        return None
    division = division_for(row["role"], row.get("department"))
    user = CurrentUser(
        employee_id=row["id"],
        full_name=row["full_name"],
        email=row["email"],
        role=row["role"],
        department=row.get("department"),
        division=division,
        areas=areas_for(division),
    )
    _cache_put(cache_key, user)
    return user


# ------------------------------------------------------------------
# FastAPI dependencies -- add `user = Depends(...)` to an endpoint to protect it
# ------------------------------------------------------------------
# HTTPBearer reads the "Authorization: Bearer <token>" header, and also adds an
# "Authorize" button to the Swagger page at /docs. auto_error=False lets us
# return our own 401 message instead of FastAPI's default.
_bearer = HTTPBearer(auto_error=False)


def get_current_user(credentials: HTTPAuthorizationCredentials | None = Depends(_bearer)) -> CurrentUser:
    """401 = we do not know who you are. 403 = we know, and you may not."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(status_code=401, detail="Sign in required.")
    try:
        claims = verify_token(credentials.credentials)
    except AuthError as e:
        raise HTTPException(status_code=401, detail=str(e))

    user = _load_user(claims["sub"])
    if user is None:
        # A real Supabase account that is not linked to any employee row.
        raise HTTPException(status_code=403, detail="Your account is not linked to an employee record.")
    return user


def require_admin(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    if not user.is_admin:
        raise HTTPException(status_code=403, detail="Admin access required.")
    return user


def require_area(area: str):
    """Dependency factory: require_area("finance") -> a dependency for finance endpoints."""
    def dependency(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
        if area not in user.areas:
            raise HTTPException(status_code=403, detail=f"Your role does not include the {area} area.")
        return user
    return dependency


def require_team_lead(user: CurrentUser = Depends(get_current_user)) -> CurrentUser:
    """People-performance data (leaderboard, fairness audit): admins and CRM-area managers only."""
    if user.is_admin or (user.role == "manager" and "crm" in user.areas):
        return user
    raise HTTPException(status_code=403, detail="Only admins and sales managers can view team performance.")
