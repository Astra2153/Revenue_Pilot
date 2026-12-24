"""
bridge.py

"Why did revenue change?" -- a price / volume / mix bridge between two periods.

THE IDEA
Revenue is price x units. Between two periods, revenue can change because
  - VOLUME: we sold more or fewer units overall,
  - MIX:    the units shifted towards dearer or cheaper segments,
  - PRICE:  the average price inside a segment changed,
  - NEW / DISCONTINUED: a segment sold in only one of the two periods.

A "segment" is a region, a product category, or a region+category pair.
For a segment i that sold in both periods, with units u and revenue r,
p0_i = r0_i / u0_i is its old price and P0 = R0 / U0 the old average price:

    volume_i = (u1_i - u0_i) * P0
    mix_i    = (u1_i - u0_i) * (p0_i - P0)
    price_i  = r1_i - p0_i * u1_i

Add the three and everything cancels except r1_i - r0_i, so the effects
always sum to the revenue change. That is an identity, not an estimate.

WHY FRACTIONS
Prices are divisions, and floats cannot hold most divisions exactly, so
float effects would sum to the total "give or take a few millionths".
Python's Fraction keeps exact ratios, which makes the identity exact in
code as well as on paper. Figures are rounded to cents only at the end,
by a method that keeps the rounded parts summing to the rounded total.
"""

from __future__ import annotations

import re
from decimal import Decimal
from fractions import Fraction

from lazy import lazy_module

pd = lazy_module("pandas")

DIMENSIONS = {
    "region": ["region"],
    "product_category": ["product_category"],
    "region_and_category": ["region", "product_category"],
}
EFFECTS = ["volume", "mix", "price", "new", "discontinued"]
ALLOWED_SPANS = (1, 3, 6, 12)


def _money(value) -> Fraction:
    """A revenue figure as an exact number of cents."""
    return Fraction(Decimal(str(round(float(value), 2))))


def _cents(value: Fraction) -> int:
    return int(round(value * 100))


def decompose(base: dict, current: dict) -> dict:
    """
    The exact bridge. `base` and `current` map a segment name to
    (units, revenue) for the earlier and the later period.
    Returns Fractions: {"start", "end", "effects": {...}, "segments": {...}}.
    """
    continuing = [k for k in base if k in current and base[k][0] > 0 and current[k][0] > 0]
    new = [k for k in current if k not in continuing]
    gone = [k for k in base if k not in continuing]

    units0 = sum(Fraction(base[k][0]) for k in continuing)
    revenue0 = sum(_money(base[k][1]) for k in continuing)
    average_price0 = revenue0 / units0 if units0 else Fraction(0)

    segments = {}
    for k in continuing:
        u0, r0 = Fraction(base[k][0]), _money(base[k][1])
        u1, r1 = Fraction(current[k][0]), _money(current[k][1])
        price0 = r0 / u0
        segments[k] = {
            "volume": (u1 - u0) * average_price0,
            "mix": (u1 - u0) * (price0 - average_price0),
            "price": r1 - price0 * u1,
            "new": Fraction(0), "discontinued": Fraction(0),
            "start": r0, "end": r1,
        }
    for k in new:
        r1 = _money(current[k][1])
        r0 = _money(base[k][1]) if k in base else Fraction(0)   # revenue with zero units, if any
        segments[k] = {"volume": Fraction(0), "mix": Fraction(0), "price": Fraction(0),
                       "new": r1 - r0, "discontinued": Fraction(0), "start": r0, "end": r1}
    for k in gone:
        if k in segments:
            continue
        r0 = _money(base[k][1])
        r1 = _money(current[k][1]) if k in current else Fraction(0)
        segments[k] = {"volume": Fraction(0), "mix": Fraction(0), "price": Fraction(0),
                       "new": Fraction(0), "discontinued": r1 - r0, "start": r0, "end": r1}

    effects = {name: sum((s[name] for s in segments.values()), Fraction(0)) for name in EFFECTS}
    return {
        "start": sum((s["start"] for s in segments.values()), Fraction(0)),
        "end": sum((s["end"] for s in segments.values()), Fraction(0)),
        "effects": effects,
        "segments": segments,
    }


def round_preserving_sum(parts: dict, total_cents: int) -> dict:
    """
    Round each part to whole cents so the rounded parts still add up to
    `total_cents` (largest-remainder method). Plain rounding can leave the
    parts a cent or two away from the total; this hands those cents to the
    parts that were rounded down the furthest.
    """
    scaled = {k: v * 100 for k, v in parts.items()}
    floors = {k: int(v // 1) for k, v in scaled.items()}
    shortfall = total_cents - sum(floors.values())
    by_remainder = sorted(scaled, key=lambda k: (scaled[k] - floors[k], k), reverse=True)
    for k in by_remainder[:shortfall]:
        floors[k] += 1
    return floors


def _period_table(sales: pd.DataFrame, start: pd.Timestamp, end: pd.Timestamp, columns: list) -> dict:
    """{segment name: (units, revenue)} for transactions dated in [start, end)."""
    window = sales[(sales["date"] >= start) & (sales["date"] < end)]
    grouped = window.groupby(columns).agg(units=("units_sold", "sum"), revenue=("revenue", "sum"))
    return {
        " / ".join(map(str, key if isinstance(key, tuple) else (key,))): (int(row.units), float(row.revenue))
        for key, row in grouped.iterrows()
    }


def last_complete_month(dates: pd.Series) -> pd.Timestamp:
    """
    The latest month we can treat as finished. The month holding the newest
    transaction is usually still in progress, and comparing a part-month with
    full months would show a fall that is not real. So unless the newest
    transaction is dated on the last day of its month, step back one month.
    """
    newest = dates.max()
    month = newest.to_period("M")
    return (month if newest.day == month.days_in_month else month - 1).to_timestamp()


def revenue_bridge(sales: pd.DataFrame, months: int = 3, dimension: str = "region_and_category",
                   end_month: str = None) -> dict:
    """
    Compare the `months` ending at `end_month` (default: the latest complete
    month) with the same number of months before it. All money is returned
    in dollars with 2 decimals; the effects sum to `change` to the cent.
    """
    if dimension not in DIMENSIONS:
        raise ValueError(f"dimension must be one of {sorted(DIMENSIONS)}")
    if months not in ALLOWED_SPANS:
        raise ValueError(f"months must be one of {list(ALLOWED_SPANS)}")

    dates = pd.to_datetime(sales["date"])
    sales = sales.assign(date=dates)
    if sales.empty:
        raise ValueError("there are no sales to compare")
    last_month = pd.Timestamp(end_month + "-01") if end_month else last_complete_month(dates)
    current_end = last_month + pd.DateOffset(months=1)
    current_start = current_end - pd.DateOffset(months=months)
    base_start = current_start - pd.DateOffset(months=months)

    # Honest warnings about the windows, shown on the page next to the chart.
    caveats = []
    first_full_month = dates.min().to_period("M").to_timestamp()
    if dates.min().day != 1:
        first_full_month += pd.DateOffset(months=1)
    if base_start < first_full_month:
        caveats.append(f"The earlier period starts before {first_full_month:%b %Y}, the first full month of data, "
                       "so it is understated and the change is overstated.")
    if current_end > last_complete_month(dates) + pd.DateOffset(months=1):
        caveats.append("The later period includes a month that is still in progress or has no data yet.")

    columns = DIMENSIONS[dimension]
    result = decompose(_period_table(sales, base_start, current_start, columns),
                       _period_table(sales, current_start, current_end, columns))

    start_c, end_c = _cents(result["start"]), _cents(result["end"])
    change_c = end_c - start_c
    effects_c = round_preserving_sum(result["effects"], change_c)

    segments = []
    for name, s in result["segments"].items():
        row_change = _cents(s["end"]) - _cents(s["start"])
        parts = round_preserving_sum({k: s[k] for k in EFFECTS}, row_change)
        segments.append({"segment": name, "start": _cents(s["start"]) / 100, "end": _cents(s["end"]) / 100,
                         "change": row_change / 100, **{k: v / 100 for k, v in parts.items()}})
    segments.sort(key=lambda r: abs(r["change"]), reverse=True)

    label = lambda a, b: f"{a:%b %Y}" if months == 1 else f"{a:%b %Y} to {b - pd.DateOffset(days=1):%b %Y}"  # noqa: E731
    return {
        "dimension": dimension,
        "months": months,
        "base_period": label(base_start, current_start),
        "current_period": label(current_start, current_end),
        "start": start_c / 100,
        "end": end_c / 100,
        "change": change_c / 100,
        "change_pct": round(change_c / start_c * 100, 1) if start_c else None,
        "effects": {k: v / 100 for k, v in effects_c.items()},
        "segments": segments,
        "caveats": caveats,
        "summary": rule_based_summary(start_c, change_c, effects_c),
    }


def _dollars(cents: int) -> str:
    return f"{'-' if cents < 0 else ''}${abs(cents) / 100:,.0f}"


def rule_based_summary(start_c: int, change_c: int, effects_c: dict) -> str:
    """One plain sentence built by code from the computed figures. No LLM."""
    if start_c == 0 and change_c == 0:
        return "There were no sales in either period."
    direction = "rose" if change_c > 0 else "fell" if change_c < 0 else "was flat"
    drivers = sorted(((k, v) for k, v in effects_c.items() if v != 0), key=lambda kv: abs(kv[1]), reverse=True)
    if not drivers:
        return f"Revenue {direction}."
    biggest, amount = drivers[0]
    words = {"volume": "units sold", "mix": "the mix of what was sold", "price": "prices within segments",
             "new": "segments that sold only in the later period", "discontinued": "segments that stopped selling"}
    sentence = f"Revenue {direction} by {_dollars(abs(change_c))}. The largest driver was {words[biggest]} ({_dollars(amount)})"
    if len(drivers) > 1:
        second, second_amount = drivers[1]
        sentence += f", followed by {words[second]} ({_dollars(second_amount)})"
    return sentence + "."


# ------------------------------------------------------------------
# Optional LLM narrative, checked against the computed figures
# ------------------------------------------------------------------
def narrative_facts(bridge: dict) -> str:
    """The ONLY information the model is given: figures already computed above."""
    lines = [
        f"Comparing {bridge['current_period']} with {bridge['base_period']}.",
        f"Revenue before: {_dollars(_cents(Fraction(str(bridge['start']))))}. "
        f"Revenue after: {_dollars(_cents(Fraction(str(bridge['end']))))}. "
        f"Change: {_dollars(_cents(Fraction(str(bridge['change']))))}"
        + (f" ({bridge['change_pct']}%)." if bridge["change_pct"] is not None else "."),
    ]
    for name in EFFECTS:
        lines.append(f"{name.capitalize()} effect: {_dollars(_cents(Fraction(str(bridge['effects'][name]))))}.")
    for row in bridge["segments"][:5]:
        lines.append(f"Segment {row['segment']}: change {_dollars(_cents(Fraction(str(row['change']))))}.")
    return "\n".join(lines)


_NUMBER = re.compile(r"\d[\d,]*(?:\.\d+)?")


def numbers_in(text: str) -> set:
    return {n.replace(",", "").rstrip(".") for n in _NUMBER.findall(text)}


def narrative_is_grounded(narrative: str, facts: str) -> bool:
    """
    True only if every number in the model's text also appears in the facts
    it was given. A model that invents or recalculates a figure fails this
    check and its text is discarded.
    """
    return numbers_in(narrative) <= numbers_in(facts)


def generate_bridge_narrative(bridge: dict):
    """
    Ask the LLM for two or three sentences explaining the bridge. Returns the
    text, or None if the model is unavailable or used a number it was not given
    (the caller then shows the rule-based summary instead).
    """
    import chatbot
    from google.genai import types

    facts = narrative_facts(bridge)
    instruction = (
        "You explain a revenue bridge to a business reader in two or three plain sentences. "
        "Use ONLY the figures in the FACTS. Quote figures exactly as written. Do not calculate, "
        "round, add, estimate or introduce any other number. Do not speculate about causes "
        "outside the facts."
    )
    for model_name in (chatbot.PRIMARY_MODEL, chatbot.FALLBACK_MODEL):
        try:
            response = chatbot._client.models.generate_content(
                model=model_name, contents=f"FACTS:\n{facts}\n\nExplanation:",
                config=types.GenerateContentConfig(
                    system_instruction=instruction, temperature=0.2, max_output_tokens=250,
                    thinking_config=chatbot.thinking_config_for(model_name)),
            )
            text = (response.text or "").strip()
            return text if text and narrative_is_grounded(text, facts) else None
        except Exception:
            continue
    return None
