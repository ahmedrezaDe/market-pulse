from pathlib import Path

import pandas as pd
import pytest
from openpyxl import load_workbook
from pptx import Presentation

from marketpulse.cli import main
from marketpulse.compare import compute_revisions, compute_surprises, run_comparison, summarize_revisions
from marketpulse.config import Config, IndicatorConfig, load_config
from marketpulse.data import DataError, clean, load_snapshot, to_period
from marketpulse.fred import to_snapshot
from marketpulse.narrative import describe

ROOT = Path(__file__).resolve().parents[1]
DEMO = ROOT / "examples" / "demo"
CONFIG = ROOT / "config" / "offhighway.toml"


def frame(rows):
    df = pd.DataFrame(rows, columns=["indicator", "region", "period", "value", "kind"])
    df["unit"], df["source"], df["file"] = "index", "test", "t.csv"
    return clean(df)


def cfg(measure="level", threshold=5.0):
    return Config("Co", {"X": IndicatorConfig("X", measure, threshold, 1.0, "why it matters")},
                  IndicatorConfig("default"), top_n=5)


# ---------- data loading ----------

def test_period_parsing():
    assert str(to_period("2026q3")) == "2026Q3"
    assert str(to_period(2026)) == "2026"
    assert str(to_period("2026-09")) == "2026-09"
    with pytest.raises(DataError):
        to_period("Q3 of next year")


def test_na_region_is_not_treated_as_missing(tmp_path):
    p = tmp_path / "s.csv"
    p.write_text("indicator,region,period,value,kind\nX,NA,2026Q1,100,actual\nX,EU,2026Q1,.,actual\n")
    df = load_snapshot(p)
    assert list(df["region"]) == ["NA"]           # "." value row dropped, NA kept


def test_invalid_kind_rejected():
    with pytest.raises(DataError):
        frame([["X", "EU", "2026Q1", 1, "guess"]])


def test_later_file_wins_on_duplicates(tmp_path):
    a, b = tmp_path / "a.csv", tmp_path / "b.csv"
    a.write_text("indicator,region,period,value,kind\nX,EU,2026Q1,100,actual\n")
    b.write_text("indicator,region,period,value,kind\nX,EU,2026Q1,101,actual\n")
    assert load_snapshot([a, b])["value"].tolist() == [101]


# ---------- surprises ----------

BASE = [
    ["X", "EU", "2025Q1", 100, "actual"], ["X", "EU", "2025Q2", 100, "actual"],
    ["X", "EU", "2026Q1", 102, "expected"], ["X", "EU", "2026Q2", 104, "expected"],
    ["X", "EU", "2026Q3", 106, "expected"],
]
UPDATE = [
    ["X", "EU", "2025Q1", 100, "actual"], ["X", "EU", "2025Q2", 100, "actual"],
    ["X", "EU", "2026Q1", 96, "actual"], ["X", "EU", "2026Q2", 97, "actual"],
    ["X", "EU", "2026Q3", 100, "expected"],
]


def test_surprise_deviation_flip_and_streak():
    s = compute_surprises(frame(BASE), frame(UPDATE), cfg())
    q1 = s[s["period"] == "2026Q1"].iloc[0]
    assert q1["deviation"] == pytest.approx(-5.882, abs=1e-3)       # (96-102)/102
    assert q1["status"] == "Below expectation"
    assert bool(q1["direction_flip"])                              # expected +2% YoY, actual -4%
    q2 = s[s["period"] == "2026Q2"].iloc[0]
    assert q2["streak"] == 2                                       # second miss in a row


def test_small_deviation_is_in_line():
    upd = [r[:] for r in UPDATE]
    upd[2][3] = 101   # 2026Q1 actual 101 vs 102 expected = -1%
    s = compute_surprises(frame(BASE), frame(upd), cfg())
    assert s[s["period"] == "2026Q1"].iloc[0]["status"] == "In line"


def test_rate_indicator_uses_percentage_points():
    base = frame([["X", "DE", "2026Q1", -1.0, "expected"]])
    upd = frame([["X", "DE", "2026Q1", -3.0, "actual"]])
    s = compute_surprises(base, upd, cfg(measure="rate", threshold=1.5))
    row = s.iloc[0]
    assert row["deviation"] == pytest.approx(-2.0) and row["unit_label"] == "pp" and row["material"]


# ---------- revisions ----------

def test_revisions_and_horizon_average():
    r = compute_revisions(frame(BASE), frame(UPDATE), cfg())
    assert r.iloc[0]["status"] == "Revised down"                   # 106 -> 100
    summary = summarize_revisions(r, cfg())
    assert summary.iloc[0]["deviation"] == pytest.approx((100 - 106) / 106 * 100)


def test_narrative_sentences():
    result = run_comparison(frame(BASE), frame(UPDATE), cfg())
    texts = [describe(row) for _, row in result.top.iterrows()]
    assert any("below expectation" in t and "growth turned negative" in t for t in texts)
    assert any("revised down" in t for t in texts)


# ---------- FRED ----------

FRED_CSV = """observation_date,IPG3331S
2025-10-01,95.0
2025-11-01,96.0
2025-12-01,97.0
2026-01-01,98.0
2026-02-01,.
2026-03-01,100.0
2026-04-01,101.0
"""


def test_fred_to_quarterly_snapshot():
    df = to_snapshot(FRED_CSV, "IPG3331S", "US machinery output", "US", freq="Q")
    assert df["period"].tolist() == ["2025Q4", "2026Q1"]           # 2026Q2 incomplete -> dropped
    assert df["value"].tolist() == [96.0, 99.0]                    # "." ignored in the average
    assert set(df["kind"]) == {"actual"} and df["source"].iloc[0] == "FRED IPG3331S"


# ---------- end to end ----------

def test_cli_demo_end_to_end(tmp_path):
    code = main(["compare", "-b", str(DEMO / "baseline_2026-05.csv"), "-u", str(DEMO / "update_2026-11.csv"),
                 "-c", str(CONFIG), "-o", str(tmp_path), "--date", "2026-11-30"])
    assert code == 0
    wb = load_workbook(tmp_path / "market_pulse.xlsx")
    assert wb.sheetnames == ["Summary", "Actual vs expected", "Revisions", "Charts", "Data", "Method"]
    assert wb["Charts"]._charts, "expected native Excel charts"
    assert len(Presentation(tmp_path / "market_pulse_summary.pptx").slides) == 5
    summary = (tmp_path / "summary.md").read_text()
    assert "Agricultural tractor production" in summary


def test_config_loads():
    c = load_config(CONFIG)
    assert c.get("Machinery production growth").measure == "rate"
    assert c.get("Unknown indicator").threshold == 5.0
