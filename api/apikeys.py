"""
apikeys.py

API keys for the public /v1 API: creating them, checking them, limiting them.

HOW A KEY IS STORED
A key looks like `rp_live_<32 random characters>`. It is shown to the admin
exactly once. The database keeps only its SHA-256 hash, so a leaked database
(or a curious admin) cannot recover a working key.

WHY SHA-256 AND NOT A SLOW PASSWORD HASH (bcrypt, argon2)
Slow hashes exist because passwords are guessable. A key here is 24 random
bytes (192 bits): there is nothing to guess, so slowness buys nothing. A
plain hash also lets the database find the row with one indexed lookup.
"""

import hashlib
import secrets
import threading
import time
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from fastapi.security import APIKeyHeader

import db
import nlquery
from ratelimit import RateLimiter

KEY_PREFIX = "rp_live_"
PREFIX_LENGTH = len(KEY_PREFIX) + 4   # how much of a key is kept in clear, for display only

# scope -> what it allows (shown on the admin and developer pages)
SCOPES = {
    "read:kpi": "Read the headline KPI summary",
    "read:forecast": "Read the revenue forecast",
    "query": "Ask natural-language questions (uses the LLM)",
}

KEY_CACHE_TTL_SECONDS = 30
_key_cache: dict = {}
_key_cache_lock = threading.Lock()

limiter = RateLimiter(window_seconds=60)


@dataclass
class ApiKey:
    id: str
    name: str
    scopes: list
    division: str
    rate_limit_per_minute: int


def generate_key() -> tuple:
    """Returns (full key, display prefix, hash). Only the last two are stored."""
    # secrets (not random): keys must be unpredictable, so use the OS's secure generator.
    key = KEY_PREFIX + secrets.token_urlsafe(24)
    return key, key[:PREFIX_LENGTH], hash_key(key)


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def validate_new_key(scopes: list, division: str, rate_limit_per_minute: int) -> None:
    """Raises ValueError with a readable message if the request is not valid."""
    if not scopes:
        raise ValueError("Choose at least one scope.")
    unknown = sorted(set(scopes) - set(SCOPES))
    if unknown:
        raise ValueError(f"Unknown scope(s): {unknown}. Valid scopes: {sorted(SCOPES)}")
    if division not in nlquery.ALLOWED_TABLES:
        raise ValueError(f"division must be one of {sorted(nlquery.ALLOWED_TABLES)}")
    if not 1 <= rate_limit_per_minute <= 600:
        raise ValueError("rate_limit_per_minute must be between 1 and 600.")


def clear_cache() -> None:
    with _key_cache_lock:
        _key_cache.clear()


def _lookup(key_hash: str) -> dict:
    """The key's row (or {}), cached briefly so each request is not a database round trip."""
    with _key_cache_lock:
        hit = _key_cache.get(key_hash)
        if hit and hit[0] > time.time():
            return hit[1]
    row = db.get_api_key_by_hash(key_hash)
    with _key_cache_lock:
        if len(_key_cache) > 1000:
            _key_cache.clear()
        _key_cache[key_hash] = (time.time() + KEY_CACHE_TTL_SECONDS, row)
    return row


# Reads the "X-API-Key" header and adds an Authorize button for it in /docs.
_header = APIKeyHeader(name="X-API-Key", auto_error=False, description="A RevenuePilot API key (rp_live_...)")


def require_scope(scope: str | None):
    """
    Dependency factory for /v1 endpoints. In order:
      401  no key, unknown key, or revoked key
      429  the key has used up this minute's allowance
      403  the key is valid but does not have the needed scope
    The rate limit is checked BEFORE the scope, so a key cannot probe for free.
    """
    def dependency(request: Request, presented: str | None = Depends(_header)) -> ApiKey:
        if not presented or not presented.startswith(KEY_PREFIX):
            raise HTTPException(status_code=401, detail="Missing or malformed API key. Send it in the X-API-Key header.")
        row = _lookup(hash_key(presented))
        if not row or row.get("revoked_at"):
            raise HTTPException(status_code=401, detail="Unknown or revoked API key.")

        key = ApiKey(id=row["id"], name=row["name"], scopes=list(row["scopes"]), division=row["division"],
                     rate_limit_per_minute=row["rate_limit_per_minute"])
        # Remember which key this was, so the usage logger can record the request.
        request.state.api_key_id = key.id

        allowed, remaining, retry_after = limiter.check(key.id, key.rate_limit_per_minute)
        request.state.rate_limit = (key.rate_limit_per_minute, remaining)
        if not allowed:
            raise HTTPException(
                status_code=429,
                detail=f"Rate limit of {key.rate_limit_per_minute} requests per minute exceeded.",
                headers={"Retry-After": str(retry_after)},
            )
        if scope is not None and scope not in key.scopes:
            raise HTTPException(status_code=403, detail=f"This key does not have the '{scope}' scope.")
        return key

    return dependency
