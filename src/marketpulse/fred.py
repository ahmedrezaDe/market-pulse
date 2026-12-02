"""Fetch public time series from FRED (Federal Reserve Bank of St. Louis).

FRED offers a key-free CSV download per series, e.g.
https://fred.stlouisfed.org/graph/fredgraph.csv?id=IPG3331S
(US industrial production: agriculture, construction & mining machinery).
"""
from __future__ import annotations

import io
import urllib.request

import pandas as pd

FRED_CSV = "https://fred.stlouisfed.org/graph/fredgraph.csv?id={series}"


def download(series: str, timeout: int = 60) -> str:
    request = urllib.request.Request(FRED_CSV.format(series=series), headers={"User-Agent": "market-pulse/0.1"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8")


def to_snapshot(csv_text: str, series: str, indicator: str, region: str, unit: str = "index",
                freq: str = "Q", start: str | None = None) -> pd.DataFrame:
    """Convert a FRED CSV into snapshot rows (kind = actual), averaged to `freq`."""
    raw = pd.read_csv(io.StringIO(csv_text))
    date_col, value_col = raw.columns[0], raw.columns[1]   # "observation_date"/"DATE", series id
    raw[value_col] = pd.to_numeric(raw[value_col], errors="coerce")   # FRED uses "." for missing
    raw = raw.dropna(subset=[value_col])
    raw["period"] = pd.to_datetime(raw[date_col]).dt.to_period(freq)
    grouped = raw.groupby("period")[value_col]
    out = grouped.mean().to_frame("value")
    # drop the last period if it isn't complete yet (e.g. only 1 of 3 months)
    expected_count = {"Q": 3, "Y": 12, "M": 1}.get(freq, 1)
    counts = grouped.count()
    if len(counts) and counts.iloc[-1] < expected_count:
        out = out.iloc[:-1]
    out = out.reset_index()
    if start:
        out = out[out["period"] >= pd.Period(start, freq=freq)]
    return pd.DataFrame({
        "indicator": indicator,
        "region": region,
        "period": out["period"].astype(str),
        "value": out["value"].round(3),
        "unit": unit,
        "kind": "actual",
        "source": f"FRED {series}",
    })
