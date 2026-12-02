"""Turn rows of numbers into short sentences a manager can read in seconds."""
from __future__ import annotations

import math

import pandas as pd


def _num(x: float) -> str:
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "n/a"
    return f"{x:,.1f}" if abs(x) < 1000 else f"{x:,.0f}"


def _size(x: float, suffix: str) -> str:
    """Magnitude only - the sentence already says up/down or above/below."""
    return f"{abs(x):.1f}{' ' if suffix == 'pp' else ''}{suffix}"


def describe(row: pd.Series) -> str:
    label = f"{row['region']} · {row['indicator']}"
    unit = f" {row['unit']}" if row.get("unit") else ""
    dev = _size(row["deviation"], row["unit_label"])
    if row.get("change_type") == "Revision" or ("new_expected" in row and not pd.isna(row.get("new_expected"))):
        direction = "up" if row["delta"] > 0 else "down"
        span = "on average over " if "-" in str(row["period"]) and "Q" in str(row["period"]) else "for "
        return (f"{label}: outlook {span}{row['period']} revised {direction} {dev} "
                f"({_num(row['old_expected'])} → {_num(row['new_expected'])}{unit}).")

    word = "above" if row["delta"] > 0 else "below"
    text = (f"{label}: {row['period']} came in {dev} {word} expectation "
            f"({_num(row['actual'])} vs. {_num(row['expected'])}{unit}).")
    extras = []
    if row.get("direction_flip"):
        eg, ag = row["expected_growth"], row["actual_growth"]
        extras.append(f"growth turned {'positive' if ag > 0 else 'negative'} "
                      f"(expected {eg:+.1f}%, actual {ag:+.1f}% YoY)")
    if row.get("streak", 0) >= 2:
        extras.append(f"{int(row['streak'])} periods in a row {word} plan")
    if extras:
        text = text[:-1] + "; " + "; ".join(extras) + "."
    return text


def headline(surprises: pd.DataFrame, revisions: pd.DataFrame) -> str:
    n_s = int(surprises["material"].sum()) if not surprises.empty else 0
    n_r = int(revisions["material"].sum()) if not revisions.empty else 0
    up = int((surprises.get("status", pd.Series(dtype=str)) == "Above expectation").sum())
    down = int((surprises.get("status", pd.Series(dtype=str)) == "Below expectation").sum())
    total = len(surprises)
    return (f"{n_s} of {total} new data points differ meaningfully from expectations "
            f"({up} above, {down} below); {n_r} forecast values were materially revised.")
