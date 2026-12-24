"""
Forecast trust tests: the backtest must never let the model see the future,
and every summary figure must match a hand calculation.
"""

import pandas as pd
import pytest

import forecast_trust as ft
from analytics import RevenueForecaster
from conftest import bearer


def finance_frame(revenues, start="2024-01-01"):
    months = pd.date_range(start, periods=len(revenues), freq="MS")
    revenue = pd.Series(revenues, dtype=float)
    return pd.DataFrame({"month": months, "revenue": revenue, "cogs": revenue * 0.4,
                         "marketing_spend": revenue * 0.1, "other_opex": revenue * 0.2})


class SpyModel:
    """Forecasts a constant and records the last month it was allowed to see."""
    seen = []

    def fit(self, train):
        SpyModel.seen.append(train["month"].max())
        self.last_month = train["month"].max()
        return self

    def forecast(self, periods):
        months = pd.date_range(self.last_month, periods=periods + 1, freq="MS")[1:]
        return pd.DataFrame({"month": months, "forecast_revenue": [100.0] * periods})


def perfect_model(truth):
    """A model that 'forecasts' the real values, to check the scoring maths."""
    class Perfect:
        def fit(self, train):
            self.n = len(train)
            return self

        def forecast(self, periods):
            return pd.DataFrame({"month": truth["month"].iloc[self.n:self.n + periods].values,
                                 "forecast_revenue": truth["revenue"].iloc[self.n:self.n + periods].values})
    return Perfect


# ------------------------------------------------------------------
# The backtest itself
# ------------------------------------------------------------------
def test_the_model_never_sees_the_month_it_is_scored_on():
    SpyModel.seen = []
    rows = ft.rolling_origin_backtest(finance_frame(range(100, 120)), make_model=SpyModel)
    assert rows
    for row in rows:
        assert row["origin"] < row["month"]                      # trained strictly before the target
        gap = (row["month"].to_period("M") - row["origin"].to_period("M")).n
        assert gap == row["horizon"]                             # horizon h = h months after the origin
    assert max(SpyModel.seen) < finance_frame(range(100, 120))["month"].max()


def test_counts_per_horizon_and_naive_baseline():
    frame = finance_frame(range(100, 124))                       # 24 months
    rows = ft.rolling_origin_backtest(frame, make_model=SpyModel)
    counts = {h: sum(r["horizon"] == h for r in rows) for h in range(1, 7)}
    assert counts == {1: 12, 2: 11, 3: 10, 4: 9, 5: 8, 6: 7}     # later horizons run out of actuals
    by_month = dict(zip(frame["month"], frame["revenue"]))
    for row in rows:
        assert row["naive"] == by_month[row["origin"]]           # naive = the last month seen
        assert row["actual"] == by_month[row["month"]]


def test_too_little_history_gives_no_rows_rather_than_an_error():
    assert ft.rolling_origin_backtest(finance_frame(range(100, 112)), make_model=SpyModel) == []
    assert ft.summarise([]) == []


def test_a_perfect_model_scores_zero_error_and_full_coverage():
    frame = finance_frame([100 + 7 * i + (i % 3) * 20 for i in range(24)])
    summary = ft.summarise(ft.rolling_origin_backtest(frame, make_model=perfect_model(frame)))
    for h in summary:
        assert h["mae_model"] == 0 and h["band"] == 0 and h["coverage_pct"] == 100.0
        assert h["skill_pct"] == 100.0


# ------------------------------------------------------------------
# Summary figures against hand calculations
# ------------------------------------------------------------------
def rows_from(errors_model, errors_naive, actual=1000.0):
    return [{"origin": None, "month": None, "horizon": 1, "actual": actual,
             "model": actual + m, "naive": actual - n} for m, n in zip(errors_model, errors_naive)]


def test_summary_matches_hand_calculation():
    # Model misses by 10..100; naive always misses by 200.
    model = [10, 20, 30, 40, 50, 60, 70, 80, 90, 100]
    (h,) = ft.summarise(rows_from(model, [200] * 10))
    assert h["forecasts"] == 10
    assert h["mae_model"] == 55.0 and h["mae_naive"] == 200.0
    assert h["mape_model"] == 5.5 and h["mape_naive"] == 20.0
    assert h["skill_pct"] == 72.5                                # 1 - 55/200
    assert h["model_wins"] == 10 and h["verdict"] == "lower error"
    assert h["sign_test_p"] == round(2 / 2 ** 10, 3)
    # Band: rank ceil(11 * 0.8) = 9 -> the 9th smallest error.
    assert h["band"] == 90
    # Leave-one-out with 9 errors: rank ceil(10 * 0.8) = 8. Only the two largest
    # errors (90, 100) fall outside the band built from the other nine.
    assert h["coverage_judged"] == 10 and h["coverage_pct"] == 80.0


def test_a_near_tie_is_not_reported_as_a_win():
    (h,) = ft.summarise(rows_from([100] * 10, [102] * 10))       # 2% apart
    assert h["verdict"] == "about the same"


def test_a_worse_model_is_reported_as_worse():
    (h,) = ft.summarise(rows_from([300] * 10, [100] * 10))
    assert h["verdict"] == "higher error" and h["skill_pct"] == -200.0


def test_few_forecasts_give_no_verdict():
    (h,) = ft.summarise(rows_from([1] * 7, [500] * 7))
    assert h["verdict"] == "too few forecasts"


def test_band_rank_rule():
    assert ft._band([5, 1, 3, 2]) == 5          # n=4: rank ceil(5 * 0.8) = 4 -> the largest
    assert ft._band([1, 2, 3]) is None          # n=3: rank 4 does not exist -> no band
    assert ft._band([]) is None


def test_sign_test_values():
    assert ft.sign_test_p(5, 5) == 1.0
    assert ft.sign_test_p(0, 0) == 1.0
    assert ft.sign_test_p(10, 0) == 2 / 1024
    assert ft.sign_test_p(7, 3) == pytest.approx(2 * (120 + 45 + 10 + 1) / 1024)
    assert ft.sign_test_p(3, 7) == ft.sign_test_p(7, 3)          # two-sided


def test_cost_ratios_match_hand_calculation():
    costs = ft.measured_cost_ratios(finance_frame([100.0] * 14))
    assert costs["months"] == 12
    assert costs["ratios"]["cogs"] == {"mean_pct": 40.0, "min_pct": 40.0, "max_pct": 40.0}
    assert costs["ratios"]["marketing_spend"]["mean_pct"] == 10.0
    assert costs["ratios"]["other_opex"]["mean_pct"] == 20.0


# ------------------------------------------------------------------
# With the real forecaster (fewer trees, to keep the test quick)
# ------------------------------------------------------------------
def small_forest():
    return RevenueForecaster(n_estimators=20)


def test_report_with_the_real_forecaster_is_consistent_and_repeatable(bundle):
    finance = bundle["finance"]
    first = ft.trust_report(finance, bundle["forecaster"], make_model=small_forest)
    again = ft.trust_report(finance, bundle["forecaster"], make_model=small_forest)
    assert first == again                                        # fixed seed: same data, same numbers

    assert first["method"]["origins"] == len(finance) - ft.MIN_TRAIN_MONTHS
    for h in first["horizons"]:
        rows = [r for r in first["backtest"] if r["horizon"] == h["horizon"]]
        assert len(rows) == h["forecasts"]
        # Recompute the model's mean absolute error independently of summarise().
        assert h["mae_model"] == pytest.approx(sum(abs(r["model"] - r["actual"]) for r in rows) / len(rows), abs=0.02)
        assert h["coverage_pct"] is None or 0 <= h["coverage_pct"] <= 100
    for point in first["forecast"]:
        if point["low"] is not None:
            assert 0 <= point["low"] <= point["forecast"] <= point["high"]


# ------------------------------------------------------------------
# HTTP
# ------------------------------------------------------------------
def test_trust_endpoint_is_cached_per_data_load(client, bundle, monkeypatch):
    from conftest import api_module
    calls = []
    real = ft.trust_report
    monkeypatch.setattr(ft, "trust_report", lambda finance, forecaster: calls.append(1) or real(finance, forecaster, make_model=small_forest))
    fresh = api_module.Bundle({k: v for k, v in bundle.items() if k != "trust"})
    monkeypatch.setattr(api_module, "get_data", lambda: fresh)

    first = client.get("/api/forecast/trust", headers=bearer("user-finance"))
    second = client.get("/api/forecast/trust", headers=bearer("user-admin"))
    assert first.status_code == second.status_code == 200
    assert len(calls) == 1                                       # the second request reused the result
    body = first.json()
    assert set(body) >= {"method", "horizons", "backtest", "history", "forecast", "costs"}
    assert isinstance(body["forecast"][0]["month"], str)         # dates are JSON-safe strings
