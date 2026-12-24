"""serialize.py -- turning pandas results into JSON-safe Python."""

from __future__ import annotations

import json

from lazy import lazy_module

pd = lazy_module("pandas")


def df_to_records(df: pd.DataFrame) -> list:
    """
    JSON-safe conversion: datetimes -> ISO strings, NaN/NaT -> null.

    Round-trips through pandas' own to_json() rather than plain
    to_dict("records") -- pandas sometimes stores a missing value as a float
    NaN even in an object-dtype (string) column (e.g. an admin employee's
    department_id, which is genuinely absent, not a string). Python's
    json.dumps refuses to encode NaN at all (ValueError: "Out of range float
    values are not JSON compliant"), which crashed /api/employees in
    testing. pandas.to_json() correctly emits NaN as JSON null, so this
    guards every endpoint that uses this helper, not just employees.
    """
    out = df.copy()
    for col in out.columns:
        if pd.api.types.is_datetime64_any_dtype(out[col]):
            out[col] = out[col].dt.strftime("%Y-%m-%d")
    return json.loads(out.to_json(orient="records"))
