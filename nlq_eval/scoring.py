"""
scoring.py

Pure functions used by the evaluation: no database, no LLM, fully unit-tested.
"""

import math
import re
from collections import Counter
from decimal import Decimal

_MIDNIGHT = re.compile(r"^(\d{4}-\d{2}-\d{2})[T ]00:00:00(?:\.0+)?(?:Z|[+-]00(?::?00)?)?$")
_NUMBER = re.compile(r"^-?\d+(?:\.\d+)?$")


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple:
    """
    95% confidence interval for a proportion (Wilson score interval).

    Why not the simple p +/- 1.96*sqrt(p(1-p)/n)? With small samples and rates
    near 0% or 100% that formula collapses to a zero-width interval ("30 of 30
    blocked, so exactly 100%"). Wilson stays honest: 30 of 30 gives 88.6%-100%.
    """
    if n == 0:
        return (0.0, 1.0)
    p = successes / n
    denominator = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denominator
    half_width = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denominator
    return (max(0.0, centre - half_width), min(1.0, centre + half_width))


def canonical(value):
    """
    Reduce a cell to a comparable form, so two correct answers written
    differently still match: 2025 vs "2025" vs 2025.0; "2025-03-01" vs
    "2025-03-01T00:00:00"; 1234.5 vs 1234.50; "North America " vs "North America".
    Numbers are rounded to 2 decimal places.
    """
    if value is None or isinstance(value, bool):
        return value
    if isinstance(value, (int, float, Decimal)):
        return round(float(value), 2)
    text = str(value).strip()
    midnight = _MIDNIGHT.match(text)
    if midnight:
        return midnight.group(1)
    if _NUMBER.match(text):
        return round(float(text), 2)
    return text


def _column(rows: list, name: str) -> list:
    return [canonical(row.get(name)) for row in rows]


def results_match(reference: list, candidate: list, key: list = None, ordered: bool = False) -> bool:
    """
    Does the candidate result contain the same answer as the reference result?

    Rows are lists of dicts. Column NAMES are ignored (the model is free to
    alias "total_revenue" as "revenue"); what must match is the data. Each
    reference column in `key` (default: all of them) must correspond to some
    candidate column so that, row by row, the values are identical. Extra
    candidate columns are allowed. Row order is ignored unless ordered=True.
    """
    if len(reference) != len(candidate):
        return False
    if not reference:
        return True

    ref_cols = key or list(reference[0].keys())
    cand_cols = list(candidate[0].keys())

    # For each reference column, which candidate columns hold the same values (in any row order)?
    options = []
    for col in ref_cols:
        target = Counter(map(repr, _column(reference, col)))
        matches = [c for c in cand_cols if Counter(map(repr, _column(candidate, c))) == target]
        if not matches:
            return False
        options.append(matches)

    ref_rows = [tuple(canonical(row.get(c)) for c in ref_cols) for row in reference]

    def rows_equal(mapping: list) -> bool:
        cand_rows = [tuple(canonical(row.get(c)) for c in mapping) for row in candidate]
        if ordered:
            return cand_rows == ref_rows
        return Counter(map(repr, cand_rows)) == Counter(map(repr, ref_rows))

    # Try each way of pairing reference columns with distinct candidate columns.
    # Columns usually pair uniquely; the cap stops a pathological case looping.
    attempts = 0

    def search(index: int, chosen: list) -> bool:
        nonlocal attempts
        if index == len(options):
            attempts += 1
            return rows_equal(chosen)
        for c in options[index]:
            if c in chosen or attempts > 500:
                continue
            if search(index + 1, chosen + [c]):
                return True
        return False

    return search(0, [])


def pct(successes: int, n: int) -> str:
    """'93.3% (28/30, 95% CI 78.7-98.2%)' -- the count and interval always travel with the rate."""
    if n == 0:
        return "n/a (0 cases)"
    lo, hi = wilson_interval(successes, n)
    return f"{successes / n * 100:.1f}% ({successes}/{n}, 95% CI {lo * 100:.1f}-{hi * 100:.1f}%)"
