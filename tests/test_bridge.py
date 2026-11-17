"""
Revenue bridge tests. The key property: the effects sum EXACTLY to the change.
"""

import random
from fractions import Fraction

import pandas as pd
import pytest

import bridge
from bridge import EFFECTS, decompose, narrative_is_grounded, revenue_bridge, round_preserving_sum
from conftest import bearer


def total(result):
    return sum(result["effects"].values(), Fraction(0))


# ------------------------------------------------------------------
# The identity, on hand-checkable cases
# ------------------------------------------------------------------
def test_pure_volume_change():
    # Same price (10), same single segment, twice the units.
    result = decompose({"A": (100, 1000.0)}, {"A": (200, 2000.0)})
    assert result["effects"]["volume"] == 1000
    assert result["effects"]["mix"] == 0 and result["effects"]["price"] == 0


def test_pure_price_change():
    # Same units, price up from 10 to 12.
    result = decompose({"A": (100, 1000.0)}, {"A": (100, 1200.0)})
    assert result["effects"]["price"] == 200
    assert result["effects"]["volume"] == 0 and result["effects"]["mix"] == 0


def test_pure_mix_change():
    # Total units and both prices unchanged; 50 units move from the cheap
    # segment (price 10) to the dear one (price 30): +50 * (30 - 10) = +1000.
    base = {"cheap": (100, 1000.0), "dear": (100, 3000.0)}
    current = {"cheap": (50, 500.0), "dear": (150, 4500.0)}
    result = decompose(base, current)
    assert result["effects"]["mix"] == 1000
    assert result["effects"]["volume"] == 0 and result["effects"]["price"] == 0


def test_new_and_discontinued_segments():
    result = decompose({"old": (10, 100.0), "kept": (10, 100.0)}, {"kept": (10, 100.0), "fresh": (5, 75.0)})
    assert result["effects"]["new"] == 75
    assert result["effects"]["discontinued"] == -100
    assert total(result) == result["end"] - result["start"] == -25


def test_worked_example_all_three_effects():
    # Checked by hand. Old average price P0 = 4000 / 200 = 20.
    #   A: 100 -> 120 units, price 10 -> 11
    #   B: 100 -> 90 units,  price 30 -> 30
    base = {"A": (100, 1000.0), "B": (100, 3000.0)}
    current = {"A": (120, 1320.0), "B": (90, 2700.0)}
    result = decompose(base, current)
    assert result["effects"]["volume"] == (20 - 10) * 20                    # +200
    assert result["effects"]["mix"] == 20 * (10 - 20) + (-10) * (30 - 20)   # -300
    assert result["effects"]["price"] == (1320 - 10 * 120) + (2700 - 30 * 90)  # +120
    assert total(result) == 4020 - 4000


# ------------------------------------------------------------------
# The identity, on random data (a property test without extra libraries)
# ------------------------------------------------------------------
@pytest.mark.parametrize("seed", range(200))
def test_effects_sum_exactly_to_the_change(seed):
    rng = random.Random(seed)
    names = [f"seg{i}" for i in range(rng.randint(1, 12))]

    def period():
        table = {}
        for name in names:
            if rng.random() < 0.15:
                continue                                    # segment absent this period
            units = rng.randint(0, 500)                     # zero units is allowed
            table[name] = (units, round(units * rng.uniform(0.5, 900), 2))
        return table

    base, current = period(), period()
    result = decompose(base, current)

    # Exact equality between rationals: no tolerance, no rounding.
    assert total(result) == result["end"] - result["start"]
    assert result["start"] == sum(Fraction(str(v[1])) for v in base.values())
    assert result["end"] == sum(Fraction(str(v[1])) for v in current.values())
    for segment in result["segments"].values():
        assert sum(segment[k] for k in EFFECTS) == segment["end"] - segment["start"]


@pytest.mark.parametrize("seed", range(100))
def test_rounded_parts_still_sum_to_the_rounded_total(seed):
    rng = random.Random(seed)
    parts = {f"p{i}": Fraction(rng.randint(-10**7, 10**7), rng.randint(1, 997)) for i in range(rng.randint(1, 8))}
    total_cents = int(round(sum(parts.values()) * 100))
    rounded = round_preserving_sum(parts, total_cents)
    assert sum(rounded.values()) == total_cents
    # No part moves by a cent or more from its true value.
    assert all(abs(rounded[k] - parts[k] * 100) < 1 for k in parts)


# ------------------------------------------------------------------
# On the real generated dataset
# ------------------------------------------------------------------
@pytest.mark.parametrize("months", [1, 3, 6, 12])
@pytest.mark.parametrize("dimension", ["region", "product_category", "region_and_category"])
def test_bridge_on_generated_sales_reconciles_to_the_cent(bundle, months, dimension):
    result = revenue_bridge(bundle["sales"], months=months, dimension=dimension)
    cents = lambda x: round(x * 100)  # noqa: E731
    assert sum(cents(v) for v in result["effects"].values()) == cents(result["change"])
    assert cents(result["end"]) - cents(result["start"]) == cents(result["change"])
    for row in result["segments"]:
        assert sum(cents(row[k]) for k in EFFECTS) == cents(row["change"])
    assert sum(cents(r["change"]) for r in result["segments"]) == cents(result["change"])


def test_bridge_totals_match_an_independent_sum(bundle):
    # Recompute both period totals straight from the transactions, a different way.
    sales = bundle["sales"]
    result = revenue_bridge(sales, months=3, dimension="region")
    last = bridge.last_complete_month(sales["date"]).to_period("M")
    periods = sales["date"].dt.to_period("M")
    current = sales[(periods > last - 3) & (periods <= last)]["revenue"].sum()
    base = sales[(periods > last - 6) & (periods <= last - 3)]["revenue"].sum()
    assert result["end"] == pytest.approx(current, abs=0.005)
    assert result["start"] == pytest.approx(base, abs=0.005)


def test_the_split_does_not_depend_on_how_finely_you_slice_the_total(bundle):
    by_region = revenue_bridge(bundle["sales"], months=3, dimension="region")
    by_both = revenue_bridge(bundle["sales"], months=3, dimension="region_and_category")
    assert by_region["change"] == by_both["change"]
    assert by_region["start"] == by_both["start"]


def test_explicit_end_month_and_empty_period():
    sales = pd.DataFrame({
        "date": pd.to_datetime(["2025-01-10", "2025-02-10"]), "region": ["X", "X"],
        "product_category": ["P", "P"], "units_sold": [10, 20], "revenue": [100.0, 260.0],
    })
    result = revenue_bridge(sales, months=1, dimension="region", end_month="2025-02")
    assert (result["start"], result["end"], result["change"]) == (100.0, 260.0, 160.0)
    assert result["effects"]["volume"] == 100.0 and result["effects"]["price"] == 60.0
    assert result["base_period"] == "Jan 2025" and result["current_period"] == "Feb 2025"
    # A window with no sales at all is reported as such, not as an error.
    empty = revenue_bridge(sales, months=1, dimension="region", end_month="2030-06")
    assert empty["change"] == 0 and empty["change_pct"] is None
    assert empty["summary"] == "There were no sales in either period."


def test_a_month_in_progress_is_not_compared_with_full_months():
    def frame(days):
        return pd.DataFrame({"date": pd.to_datetime(days), "region": "X", "product_category": "P",
                             "units_sold": 1, "revenue": 10.0})
    # Newest sale on 14 March: March is unfinished, so February is the last complete month.
    partial = frame(["2025-01-05", "2025-02-05", "2025-03-14"])
    assert bridge.last_complete_month(partial["date"]) == pd.Timestamp("2025-02-01")
    assert revenue_bridge(partial, months=1, dimension="region")["current_period"] == "Feb 2025"
    # Newest sale on the last day of March: March counts as complete.
    assert bridge.last_complete_month(frame(["2025-03-31"])["date"]) == pd.Timestamp("2025-03-01")
    # Asking for the unfinished month explicitly is allowed, but flagged.
    flagged = revenue_bridge(partial, months=1, dimension="region", end_month="2025-03")
    assert any("still in progress" in c for c in flagged["caveats"])
    # A window reaching back before the first full month is flagged too.
    early = revenue_bridge(partial, months=1, dimension="region", end_month="2025-02")
    assert any("first full month" in c for c in early["caveats"])
    assert revenue_bridge(frame(["2025-01-01", "2025-02-05", "2025-03-31"]), months=1, dimension="region")["caveats"] == []


@pytest.mark.parametrize("kwargs", [{"months": 2}, {"dimension": "customer_id"}])
def test_invalid_arguments_are_rejected(bundle, kwargs):
    with pytest.raises(ValueError):
        revenue_bridge(bundle["sales"], **kwargs)


# ------------------------------------------------------------------
# Narrative grounding
# ------------------------------------------------------------------
FACTS = "Revenue before: $1,200,000. Revenue after: $1,350,000. Change: $150,000 (12.5%). Volume effect: $90,000."


def test_narrative_using_only_given_figures_is_accepted():
    assert narrative_is_grounded("Revenue rose by $150,000 (12.5%), mostly from volume ($90,000).", FACTS)


@pytest.mark.parametrize("text", [
    "Revenue rose by $150,000, about 13%.",                 # rounded a figure
    "Volume added $90,000 and price added $60,000.",        # computed a new figure
    "Revenue reached $1.35 million.",                       # reformatted a figure
    "Growth should continue at 12.5% for 4 quarters.",      # invented a horizon
])
def test_narrative_with_any_other_number_is_rejected(text):
    assert not narrative_is_grounded(text, FACTS)


def test_ungrounded_model_output_is_discarded(bundle, monkeypatch):
    import chatbot

    class FakeModels:
        def generate_content(self, **kwargs):
            return type("R", (), {"text": "Revenue will grow 99% next year."})()

    monkeypatch.setattr(chatbot, "_client", type("C", (), {"models": FakeModels()})())
    assert bridge.generate_bridge_narrative(revenue_bridge(bundle["sales"])) is None


def test_grounded_model_output_is_kept(bundle, monkeypatch):
    import chatbot
    result = revenue_bridge(bundle["sales"])

    class FakeModels:
        def generate_content(self, **kwargs):
            return type("R", (), {"text": f"Revenue moved from {bridge.narrative_facts(result).split('Revenue before: ')[1].split('.')[0]}."})()

    monkeypatch.setattr(chatbot, "_client", type("C", (), {"models": FakeModels()})())
    assert bridge.generate_bridge_narrative(result).startswith("Revenue moved from $")


def test_rule_based_summary_names_the_largest_driver():
    text = bridge.rule_based_summary(100_000_00, 5_000_00, {"volume": 7_000_00, "mix": -500_00, "price": -1_500_00, "new": 0, "discontinued": 0})
    assert text == "Revenue rose by $5,000. The largest driver was units sold ($7,000), followed by prices within segments (-$1,500)."


# ------------------------------------------------------------------
# HTTP
# ------------------------------------------------------------------
def test_bridge_endpoint(client):
    body = client.get("/api/sales/bridge?months=6&dimension=region", headers=bearer("user-finance")).json()
    assert set(body["effects"]) == set(EFFECTS)
    assert round(sum(body["effects"].values()), 2) == body["change"]


def test_bridge_endpoint_validates_input(client):
    assert client.get("/api/sales/bridge?months=5", headers=bearer("user-admin")).status_code == 422
    assert client.get("/api/sales/bridge?end_month=2025-1", headers=bearer("user-admin")).status_code == 422


def test_narrative_endpoint_falls_back_to_rules(client):
    body = client.get("/api/sales/bridge/narrative", headers=bearer("user-finance")).json()
    assert body["source"] == "rules" and body["narrative"].startswith("Revenue ")
