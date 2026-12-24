"""The API must start fast: heavy libraries load on first use, and each part of the bundle is worked out once."""

import json
import subprocess
import sys
import threading
import time

import pytest

from api import api as api_module
from conftest import ROOT, bearer
import db


def test_starting_the_server_imports_no_heavy_library():
    code = ("import sys; sys.path[:0] = ['.', 'api']; import importlib; importlib.import_module('api.api');"
            "print([m for m in ('pandas', 'numpy', 'sklearn', 'supabase', 'google.genai', 'resend') if m in sys.modules])")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True)
    assert out.stdout.strip() == "[]"


def test_a_part_is_worked_out_once_even_when_many_ask_together(monkeypatch):
    calls = []
    monkeypatch.setitem(api_module.PARTS, "finance", lambda b: calls.append(1) or time.sleep(0.05) or "table")
    bundle = api_module.Bundle()
    threads = [threading.Thread(target=lambda: bundle["finance"]) for _ in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert calls == [1] and bundle["finance"] == "table"


def test_a_failed_part_is_tried_again(monkeypatch):
    answers = [ValueError("database away"), "table"]

    def load(_):
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    monkeypatch.setitem(api_module.PARTS, "finance", load)
    bundle = api_module.Bundle()
    with pytest.raises(ValueError):
        bundle["finance"]
    assert bundle["finance"] == "table"


def test_old_data_is_served_while_new_data_loads(monkeypatch):
    old, reloads = api_module.Bundle(), []
    monkeypatch.setattr(api_module, "reload_data", lambda: reloads.append(1))
    monkeypatch.setattr(api_module, "_cache", {"data": old, "loaded_at": time.monotonic() - 10_000})
    assert api_module.get_data() is old
    assert api_module.get_data() is old
    time.sleep(0.05)
    assert reloads == [1]


def test_backtest_shortcut_gives_the_same_forecasts(bundle):
    import analytics
    full = analytics.RevenueForecaster(n_estimators=30).fit(bundle["finance"]).forecast(6)
    quick = analytics.RevenueForecaster(n_estimators=30, score_holdout=False).fit(bundle["finance"]).forecast(6)
    assert full.equals(quick)


def test_health_needs_no_login_and_large_answers_are_compressed(client):
    assert client.get("/health").json() == {"status": "ok"}
    r = client.get("/api/segments", headers={**bearer("user-admin"), "Accept-Encoding": "gzip"})
    assert r.headers["content-encoding"] == "gzip"


# ------------------------------------------------------------------
# Saved results: reused only for exactly the same data
# ------------------------------------------------------------------
TABLES = ("customers", "sales", "marketing", "finance")


def copy_of(bundle, **changes):
    """A bundle as it is just after a wake-up: tables loaded, nothing worked out."""
    return api_module.Bundle({**{t: bundle[t] for t in TABLES}, **changes})


def test_saved_results_match_fresh_ones_and_skip_the_models(bundle, monkeypatch):
    store = {}
    monkeypatch.setattr(db, "load_snapshot", lambda fingerprint: store.get(fingerprint, {}))
    monkeypatch.setattr(db, "save_snapshot", lambda fingerprint, payload: store.update({fingerprint: json.loads(json.dumps(payload))}))

    first = copy_of(bundle).warm()
    second = copy_of(bundle)
    for name in api_module.SAVED:
        assert second[name] == json.loads(json.dumps(first[name]))
    assert "forecaster" not in second and "segments" not in second


def test_changed_data_or_a_new_version_does_not_reuse_saved_results(bundle, monkeypatch):
    before = copy_of(bundle)["fingerprint"]
    finance = bundle["finance"].copy()
    finance.loc[0, "revenue"] += 1
    assert copy_of(bundle, finance=finance)["fingerprint"] != before
    monkeypatch.setenv("RENDER_GIT_COMMIT", "another-version")
    assert copy_of(bundle)["fingerprint"] != before


def test_the_api_works_without_the_snapshot_table(monkeypatch):
    def broken(use_service_role=False):
        raise RuntimeError("relation does not exist")

    monkeypatch.setattr(db, "get_client", broken)
    assert db.load_snapshot("x") == {}
    db.save_snapshot("x", {})
