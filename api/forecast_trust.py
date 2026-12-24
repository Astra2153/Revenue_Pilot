"""
forecast_trust.py

"How far should I trust the revenue forecast?" -- answered by measuring it.

ROLLING-ORIGIN BACKTEST
Pretend it is an earlier month (the "origin"). Fit the forecaster on the
months up to then ONLY, forecast the next few months, and compare with what
actually happened. Move the origin forward one month and repeat. Every
forecast scored this way was made without seeing its answer, which is the
only honest way to test a forecast.

NAIVE BASELINE
"Next months will equal the last month we saw." A model that cannot beat
this is not adding anything, however sophisticated it is.

INTERVAL
The band around a forecast is built from the backtest itself: for each
horizon, the size of miss that 80% of past forecasts stayed within. Its
coverage is then checked leave-one-out (each forecast is judged against a
band built from the OTHER forecasts), so the band is never scored on the
errors that made it.

Everything here is deterministic given the data: the forecaster uses a fixed
random seed. Nothing in this file calls an LLM.
"""

from __future__ import annotations

import math

from lazy import lazy_module

np = lazy_module("numpy")
pd = lazy_module("pandas")
analytics = lazy_module("analytics")

MAX_HORIZON = 6        # months ahead that are scored
MIN_TRAIN_MONTHS = 12  # the earliest origin still leaves the model a year of history
NOMINAL_COVERAGE = 0.80
MIN_FORECASTS_TO_JUDGE = 8   # below this, no verdict is given
SAME_WITHIN_PCT = 5.0        # errors within 5% of each other are called "about the same"


def _backtest_model():
    """The real forecaster, minus its own hold-out score, which the backtest never reads."""
    return analytics.RevenueForecaster(score_holdout=False)


def rolling_origin_backtest(finance: pd.DataFrame, max_horizon: int = MAX_HORIZON,
                            min_train: int = MIN_TRAIN_MONTHS, make_model=_backtest_model) -> list:
    """
    One row per (origin, horizon): what the model forecast, what the naive
    baseline forecast, and what really happened.
    """
    history = finance[["month", "revenue"]].sort_values("month").reset_index(drop=True)
    rows = []
    for cut in range(min_train, len(history)):
        train = history.iloc[:cut]                       # everything BEFORE the first forecast month
        steps = min(max_horizon, len(history) - cut)
        predicted = make_model().fit(train).forecast(periods=steps)["forecast_revenue"].tolist()
        last_seen = float(train["revenue"].iloc[-1])     # the naive forecast for every horizon
        for h in range(1, steps + 1):
            target = history.iloc[cut + h - 1]
            rows.append({
                "origin": train["month"].iloc[-1], "month": target["month"], "horizon": h,
                "actual": float(target["revenue"]), "model": float(predicted[h - 1]), "naive": last_seen,
            })
    return rows


def _band(abs_errors: list, coverage: float = NOMINAL_COVERAGE):
    """
    The miss that `coverage` of these errors stayed within. Uses the
    "ceil((n+1) x coverage)-th smallest" rule, which is slightly wider than a
    plain percentile to allow for the error list being a small sample.
    Returns None when there are too few errors for that rank to exist.
    """
    n = len(abs_errors)
    rank = math.ceil((n + 1) * coverage)
    return sorted(abs_errors)[rank - 1] if 1 <= rank <= n else None


def sign_test_p(wins: int, losses: int) -> float:
    """
    Two-sided sign test. If the model and the baseline were equally good, each
    forecast would be a coin flip. This is the chance of a split at least this
    lopsided from fair coin flips; a small value (say under 0.05) is evidence
    of a real difference, a large one means the data cannot tell them apart.
    """
    n = wins + losses
    if n == 0:
        return 1.0
    k = max(wins, losses)
    tail = sum(math.comb(n, i) for i in range(k, n + 1)) / 2 ** n
    return min(1.0, 2 * tail)


def summarise(rows: list) -> list:
    """Error per horizon for the model and the baseline, plus measured interval coverage."""
    out = []
    for h in sorted({r["horizon"] for r in rows}):
        group = [r for r in rows if r["horizon"] == h]
        n = len(group)
        model_err = [abs(r["model"] - r["actual"]) for r in group]
        naive_err = [abs(r["naive"] - r["actual"]) for r in group]
        mae_model, mae_naive = float(np.mean(model_err)), float(np.mean(naive_err))

        # Leave-one-out coverage: was each actual inside a band built WITHOUT its own error?
        inside = judged = 0
        for i, err in enumerate(model_err):
            width = _band(model_err[:i] + model_err[i + 1:])
            if width is not None:
                judged += 1
                inside += err <= width

        skill = (1 - mae_model / mae_naive) * 100 if mae_naive else None
        wins = sum(m < v for m, v in zip(model_err, naive_err))
        losses = sum(m > v for m, v in zip(model_err, naive_err))
        if n < MIN_FORECASTS_TO_JUDGE or skill is None:
            verdict = "too few forecasts"
        elif abs(skill) < SAME_WITHIN_PCT:
            verdict = "about the same"                   # a near-tie is not reported as a win
        else:
            verdict = "lower error" if skill > 0 else "higher error"

        out.append({
            "horizon": h, "forecasts": n,
            "mae_model": round(mae_model, 2), "mae_naive": round(mae_naive, 2),
            "mape_model": round(float(np.mean([e / r["actual"] for e, r in zip(model_err, group)])) * 100, 1),
            "mape_naive": round(float(np.mean([e / r["actual"] for e, r in zip(naive_err, group)])) * 100, 1),
            # Share of the naive error the model removes. Negative = the model is worse.
            "skill_pct": None if skill is None else round(skill, 1),
            "model_wins": wins,
            "sign_test_p": round(sign_test_p(wins, losses), 3),
            "verdict": verdict,
            "band": None if _band(model_err) is None else round(_band(model_err), 2),
            "coverage_judged": judged, "coverage_inside": int(inside),
            "coverage_pct": round(inside / judged * 100, 1) if judged else None,
        })
    return out


def measured_cost_ratios(finance: pd.DataFrame, months: int = 12) -> dict:
    """
    Each cost line as a share of revenue over the latest `months`, with the
    lowest and highest month. These are the only relationships the what-if
    panel uses; anything the user moves away from them is their assumption.
    """
    recent = finance.sort_values("month").tail(months)
    ratios = {}
    for column in ("cogs", "marketing_spend", "other_opex"):
        share = recent[column] / recent["revenue"] * 100
        ratios[column] = {"mean_pct": round(float(recent[column].sum() / recent["revenue"].sum() * 100), 1),
                          "min_pct": round(float(share.min()), 1), "max_pct": round(float(share.max()), 1)}
    return {"months": len(recent), "ratios": ratios}


def trust_report(finance: pd.DataFrame, forecaster, make_model=_backtest_model) -> dict:
    """Everything the Forecast trust page shows. Expensive: callers must cache it."""
    rows = rolling_origin_backtest(finance, make_model=make_model)
    horizons = summarise(rows)
    band_by_horizon = {h["horizon"]: h["band"] for h in horizons}

    forecast = []
    for h, row in enumerate(forecaster.forecast(periods=MAX_HORIZON).to_dict("records"), start=1):
        band = band_by_horizon.get(h)
        point = float(row["forecast_revenue"])
        forecast.append({
            "month": row["month"], "horizon": h, "forecast": round(point, 2),
            "low": None if band is None else round(max(0.0, point - band), 2),
            "high": None if band is None else round(point + band, 2),
        })

    history = finance.sort_values("month")
    return {
        "method": {
            "max_horizon": MAX_HORIZON, "min_train_months": MIN_TRAIN_MONTHS,
            "nominal_coverage_pct": NOMINAL_COVERAGE * 100, "months_of_history": len(history),
            "origins": len({r["origin"] for r in rows}), "min_forecasts_to_judge": MIN_FORECASTS_TO_JUDGE,
            "same_within_pct": SAME_WITHIN_PCT,
        },
        "horizons": horizons,
        "backtest": [{**r, "actual": round(r["actual"], 2), "model": round(r["model"], 2), "naive": round(r["naive"], 2)}
                     for r in rows],
        "history": [{"month": r["month"], "revenue": float(r["revenue"])} for r in history.tail(12).to_dict("records")],
        "forecast": forecast,
        "costs": measured_cost_ratios(finance),
    }
