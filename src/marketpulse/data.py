"""Load snapshot files into one tidy table.

Every snapshot is a CSV in long format:

    indicator, region, period, value, unit, kind, source

`kind` is `actual` (reported data) or `expected` (a forecast or plan figure).
`period` can be a year (2026), a quarter (2026Q3) or a month (2026-09).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

REQUIRED = ["indicator", "region", "period", "value", "kind"]
OPTIONAL = {"unit": "", "source": ""}
KINDS = {"actual", "expected"}
KEY = ["indicator", "region", "period"]


class DataError(ValueError):
    pass


def to_period(label) -> pd.Period:
    text = str(label).strip().upper().replace(" ", "")
    try:
        if "Q" in text:
            return pd.Period(text, freq="Q")
        if len(text) == 4 and text.isdigit():
            return pd.Period(text, freq="Y")
        return pd.Period(text, freq="M")
    except ValueError as exc:
        raise DataError(f"Unrecognised period '{label}' (use 2026, 2026Q3 or 2026-09)") from exc


def load_snapshot(paths: str | Path | list) -> pd.DataFrame:
    """Read one or more CSV files and validate them."""
    if isinstance(paths, (str, Path)):
        paths = [paths]
    frames = []
    for path in paths:
        # keep_default_na=False: "NA" (North America) must stay a region, not become NaN
        df = pd.read_csv(path, keep_default_na=False, na_values={"value": ["", ".", "NaN"]})
        df.columns = [c.strip().lower() for c in df.columns]
        missing = [c for c in REQUIRED if c not in df.columns]
        if missing:
            raise DataError(f"{path}: missing columns {missing}")
        for col, default in OPTIONAL.items():
            if col not in df.columns:
                df[col] = default
        df["file"] = Path(path).name
        frames.append(df)
    df = pd.concat(frames, ignore_index=True)
    return clean(df)


def clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["kind"] = df["kind"].str.strip().str.lower()
    bad = set(df["kind"]) - KINDS
    if bad:
        raise DataError(f"kind must be 'actual' or 'expected', found {sorted(bad)}")
    for col in ["indicator", "region", "unit", "source"]:
        df[col] = df[col].fillna("").astype(str).str.strip()
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df = df.dropna(subset=["value"])
    df["period_obj"] = df["period"].map(to_period)
    df["period"] = df["period_obj"].astype(str)
    dupes = df.duplicated(subset=KEY + ["kind"], keep="last")
    if dupes.any():
        # the later file wins - lets you patch a snapshot with a small correction file
        df = df[~dupes]
    return df.sort_values(KEY + ["kind"]).reset_index(drop=True)
