"""The core analysis: what came in differently from what we expected?

Two kinds of change are tracked:

* **Surprises** - a new *actual* value compared with what the baseline
  snapshot *expected* for that same period.
* **Revisions** - a new *expectation* for a future period compared with the
  expectation in the baseline snapshot.

Each change is measured against the indicator's threshold (percent for level
data, percentage points for growth rates). The ratio |change| / threshold,
times the indicator's importance, is the materiality score used for ranking.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .config import Config
from .data import KEY

FLIP_MIN = 0.5  # ignore direction "flips" between tiny growth rates (in %)


@dataclass
class Result:
    surprises: pd.DataFrame
    revisions: pd.DataFrame
    top: pd.DataFrame
    data: pd.DataFrame          # combined history used for charts


def _deviation(new, old, measure):
    """Return (absolute change, relative change in %) - or pp twice for rates."""
    delta = new - old
    if measure == "rate":
        return delta, delta
    with np.errstate(divide="ignore", invalid="ignore"):
        rel = np.where(old != 0, delta / np.abs(old) * 100, np.nan)
    return delta, rel


def _apply_threshold(df: pd.DataFrame, cfg: Config, new_col: str, old_col: str) -> pd.DataFrame:
    if df.empty:
        return df.assign(delta=[], deviation=[], threshold=[], materiality=[], measure=[], unit_label=[])
    settings = df["indicator"].map(cfg.get)
    df = df.copy()
    df["measure"] = settings.map(lambda s: s.measure)
    df["threshold"] = settings.map(lambda s: s.threshold)
    importance = settings.map(lambda s: s.importance)
    rate = df["measure"].eq("rate").to_numpy()
    delta, pct = _deviation(df[new_col].to_numpy(dtype=float), df[old_col].to_numpy(dtype=float), "level")
    df["delta"] = delta
    df["deviation"] = np.where(rate, delta, pct)  # pp for rates, % for levels
    df["materiality"] = (df["deviation"].abs() / df["threshold"] * importance).round(2)
    df["unit_label"] = np.where(rate, "pp", "%")
    return df


def _growth(history: pd.DataFrame, row, value) -> float | None:
    """Year-on-year growth of `value` against the actual one year earlier."""
    period = row["period_obj"]
    steps = {"Q": 4, "M": 12}.get(period.freqstr[0], 1)
    prior = history[(history["indicator"] == row["indicator"]) & (history["region"] == row["region"])
                    & (history["period_obj"] == period - steps)]
    if prior.empty or prior["value"].iloc[0] == 0:
        return None
    return (value / prior["value"].iloc[0] - 1) * 100


def compute_surprises(baseline: pd.DataFrame, update: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    expected = baseline[baseline["kind"] == "expected"][KEY + ["value"]].rename(columns={"value": "expected"})
    actual = update[update["kind"] == "actual"][KEY + ["period_obj", "unit", "source", "value"]]
    actual = actual.rename(columns={"value": "actual"})
    df = actual.merge(expected, on=KEY, how="inner")
    df = _apply_threshold(df, cfg, "actual", "expected")
    if df.empty:
        return df

    history = pd.concat([baseline, update])
    history = history[history["kind"] == "actual"].drop_duplicates(KEY, keep="last")

    flips, exp_growth, act_growth = [], [], []
    for _, row in df.iterrows():
        if row["measure"] == "rate":
            eg, ag = row["expected"], row["actual"]
        else:
            eg, ag = _growth(history, row, row["expected"]), _growth(history, row, row["actual"])
        exp_growth.append(eg)
        act_growth.append(ag)
        flips.append(
            eg is not None and ag is not None and abs(eg) >= FLIP_MIN and abs(ag) >= FLIP_MIN
            and np.sign(eg) != np.sign(ag)
        )
    df["expected_growth"] = exp_growth
    df["actual_growth"] = act_growth
    df["direction_flip"] = flips
    df["material"] = df["deviation"].abs() >= df["threshold"]
    df["status"] = np.select(
        [df["material"] & (df["delta"] > 0), df["material"] & (df["delta"] < 0)],
        ["Above expectation", "Below expectation"], default="In line",
    )
    df["streak"] = _streaks(df)
    return df.sort_values(["materiality"], ascending=False).reset_index(drop=True)


def _streaks(df: pd.DataFrame) -> pd.Series:
    """How many consecutive periods (ending at this one) missed in the same direction."""
    streak = pd.Series(0, index=df.index)
    for _, group in df.sort_values("period_obj").groupby(["indicator", "region"]):
        run, last_sign = 0, 0
        for idx, row in group.iterrows():
            sign = int(np.sign(row["delta"])) if row["material"] else 0
            run = run + 1 if sign != 0 and sign == last_sign else (1 if sign else 0)
            last_sign = sign
            streak[idx] = run
    return streak


def compute_revisions(baseline: pd.DataFrame, update: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    old = baseline[baseline["kind"] == "expected"][KEY + ["value"]].rename(columns={"value": "old_expected"})
    new = update[update["kind"] == "expected"][KEY + ["period_obj", "unit", "source", "value"]]
    new = new.rename(columns={"value": "new_expected"})
    df = new.merge(old, on=KEY, how="inner")
    df = _apply_threshold(df, cfg, "new_expected", "old_expected")
    if df.empty:
        return df
    df["material"] = df["deviation"].abs() >= df["threshold"]
    df["status"] = np.select(
        [df["material"] & (df["delta"] > 0), df["material"] & (df["delta"] < 0)],
        ["Revised up", "Revised down"], default="Unchanged",
    )
    return df.sort_values("materiality", ascending=False).reset_index(drop=True)


def summarize_revisions(revisions: pd.DataFrame, cfg: Config) -> pd.DataFrame:
    """One row per indicator/region: the average revision across the overlapping
    forecast horizon. Far-out quarters compound small changes, so the average is
    a fairer headline than the single largest quarter."""
    if revisions.empty:
        return revisions
    rows = []
    for (ind, reg), g in revisions.sort_values("period_obj").groupby(["indicator", "region"]):
        rows.append({
            "indicator": ind, "region": reg, "unit": g["unit"].iloc[0], "source": g["source"].iloc[0],
            "period": f"{g['period'].iloc[0]}-{g['period'].iloc[-1]}" if len(g) > 1 else g["period"].iloc[0],
            "period_obj": g["period_obj"].iloc[0],
            "old_expected": g["old_expected"].mean(), "new_expected": g["new_expected"].mean(),
        })
    df = _apply_threshold(pd.DataFrame(rows), cfg, "new_expected", "old_expected")
    df["material"] = df["deviation"].abs() >= df["threshold"]
    return df


REVISION_WEIGHT = 0.8  # a reported miss counts a little more than a changed forecast


def top_changes(surprises: pd.DataFrame, revisions: pd.DataFrame, n: int, cfg: Config) -> pd.DataFrame:
    """The n most material changes: the latest material surprise per indicator/region,
    plus the average horizon revision per indicator/region."""
    parts = []
    if not surprises.empty:
        s = surprises[surprises["material"]].sort_values("period_obj")
        s = s.drop_duplicates(["indicator", "region"], keep="last").assign(change_type="Surprise")
        parts.append(s)
    summary = summarize_revisions(revisions, cfg)
    if not summary.empty:
        r = summary[summary["material"]].assign(change_type="Revision")
        r["materiality"] = (r["materiality"] * REVISION_WEIGHT).round(2)
        parts.append(r)
    if not parts:
        return pd.DataFrame()
    df = pd.concat(parts, ignore_index=True).sort_values("materiality", ascending=False)
    return df.head(n).reset_index(drop=True)


def run_comparison(baseline: pd.DataFrame, update: pd.DataFrame, cfg: Config) -> Result:
    surprises = compute_surprises(baseline, update, cfg)
    revisions = compute_revisions(baseline, update, cfg)
    top = top_changes(surprises, revisions, cfg.top_n, cfg)
    data = pd.concat([baseline.assign(snapshot="baseline"), update.assign(snapshot="update")], ignore_index=True)
    return Result(surprises, revisions, top, data)
