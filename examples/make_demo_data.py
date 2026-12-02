"""Generate the SYNTHETIC demo snapshots in examples/demo/.

The numbers are invented: they follow simple storylines so that the demo
shows every feature (misses, beats, direction flips, streaks, revisions).
They are not market data.

    python examples/make_demo_data.py
"""
from __future__ import annotations

import csv
import random
from pathlib import Path

import pandas as pd

OUT = Path(__file__).parent / "demo"
SOURCE = "Synthetic demo data"
PERIODS = [str(p) for p in pd.period_range("2024Q1", "2027Q4", freq="Q")]
BASELINE_LAST_ACTUAL = "2026Q1"   # snapshot taken in May 2026
UPDATE_LAST_ACTUAL = "2026Q3"     # snapshot taken in November 2026

# indicator, region, unit, start value, quarterly drift, and how reality differs
# from the baseline plan after 2026Q1 (per-quarter drift in the "true" path).
SERIES = [
    ("Agricultural tractor production", "EU", "index", 100, -0.030, -0.040, "ag_eu"),
    ("Agricultural tractor production", "NA", "index", 100, -0.025, -0.032, "ag_na"),
    ("Construction equipment production", "NA", "index", 100, -0.004, 0.028, "con_na"),
    ("Construction equipment production", "EU", "index", 100, -0.010, -0.006, "con_eu"),
    ("Construction equipment production", "China", "index", 100, -0.020, 0.034, "con_cn"),
    ("Mining equipment orders", "Global", "index", 100, 0.010, 0.016, "min"),
    ("Data center capex", "NA", "USD bn", 45, 0.045, 0.090, "dc"),
]
# baseline plan after 2026Q1: drift used for the expected path
PLAN = {"ag_eu": 0.012, "ag_na": 0.0, "con_na": 0.008, "con_eu": -0.004, "con_cn": -0.012,
        "min": 0.015, "dc": 0.045}
# updated outlook after 2026Q3
NEW_PLAN = {"ag_eu": -0.010, "ag_na": -0.008, "con_na": 0.020, "con_eu": -0.002, "con_cn": 0.010,
            "min": 0.015, "dc": 0.080}


def path(start, drift_before, drift_after, cut, rng):
    values, v = [], start
    for p in PERIODS:
        drift = drift_before if p <= cut else drift_after
        v = v * (1 + drift + rng.gauss(0, 0.004))
        values.append(round(v, 1))
    return dict(zip(PERIODS, values))


def build():
    rng = random.Random(7)
    base_rows, upd_rows = [], []
    for name, region, unit, start, before, after, key in SERIES:
        truth = path(start, before, after, BASELINE_LAST_ACTUAL, rng)
        anchor = truth[BASELINE_LAST_ACTUAL]
        plan, v = {}, anchor
        for p in PERIODS:
            if p > BASELINE_LAST_ACTUAL:
                v = v * (1 + PLAN[key])
                plan[p] = round(v, 1)
        new_plan, v = {}, truth[UPDATE_LAST_ACTUAL]
        for p in PERIODS:
            if p > UPDATE_LAST_ACTUAL:
                v = v * (1 + NEW_PLAN[key])
                new_plan[p] = round(v, 1)
        for p in PERIODS:
            if p <= BASELINE_LAST_ACTUAL:
                base_rows.append([name, region, p, truth[p], unit, "actual", SOURCE])
            else:
                base_rows.append([name, region, p, plan[p], unit, "expected", SOURCE])
            if p <= UPDATE_LAST_ACTUAL:
                upd_rows.append([name, region, p, truth[p], unit, "actual", SOURCE])
            else:
                upd_rows.append([name, region, p, new_plan[p], unit, "expected", SOURCE])

    # a growth-rate indicator (percentage points)
    rate_name = ("Machinery production growth", "DE", "% YoY")
    actual_rate = {"2025Q1": -4.1, "2025Q2": -3.6, "2025Q3": -2.9, "2025Q4": -2.2, "2026Q1": -1.6,
                   "2026Q2": -2.4, "2026Q3": -3.3}
    plan_rate = {"2026Q2": -1.0, "2026Q3": -0.2, "2026Q4": 0.6, "2027Q1": 1.0, "2027Q2": 1.4}
    new_rate = {"2026Q4": -2.0, "2027Q1": -0.8, "2027Q2": 0.3}
    for p, v in actual_rate.items():
        if p <= BASELINE_LAST_ACTUAL:
            base_rows.append([*rate_name[:2], p, v, rate_name[2], "actual", SOURCE])
        upd_rows.append([*rate_name[:2], p, v, rate_name[2], "actual", SOURCE])
    for p, v in plan_rate.items():
        base_rows.append([*rate_name[:2], p, v, rate_name[2], "expected", SOURCE])
    for p, v in new_rate.items():
        upd_rows.append([*rate_name[:2], p, v, rate_name[2], "expected", SOURCE])

    OUT.mkdir(exist_ok=True)
    header = ["indicator", "region", "period", "value", "unit", "kind", "source"]
    for fname, rows in [("baseline_2026-05.csv", base_rows), ("update_2026-11.csv", upd_rows)]:
        with open(OUT / fname, "w", newline="") as fh:
            writer = csv.writer(fh)
            writer.writerow(header)
            writer.writerows(rows)
        print(f"wrote {OUT / fname} ({len(rows)} rows)")


if __name__ == "__main__":
    build()
