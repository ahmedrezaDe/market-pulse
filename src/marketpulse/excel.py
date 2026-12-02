"""Excel tracker: summary, detail tables with conditional formatting, and native charts."""
from __future__ import annotations

from pathlib import Path

import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import LineChart, Reference
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .compare import Result
from .config import Config
from .narrative import describe, headline

NAVY = "1F3864"
GREEN, RED, AMBER = "C6EFCE", "FFC7CE", "FFEB9C"


def _header(ws, row: int = 1) -> None:
    for cell in ws[row]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=NAVY)
        cell.alignment = Alignment(wrap_text=True, vertical="center")


def _widths(ws, widths) -> None:
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def _table(ws, df: pd.DataFrame, columns: dict[str, str], widths, start_row: int = 1) -> None:
    ws.append(list(columns.values()))
    _header(ws, start_row)
    for _, row in df.iterrows():
        values = []
        for col in columns:
            v = row.get(col)
            if isinstance(v, float):
                v = None if pd.isna(v) else round(v, 2)
            elif hasattr(v, "item"):
                v = v.item()
            values.append(v)
        ws.append(values)
    _widths(ws, widths)
    ws.freeze_panes = ws.cell(row=start_row + 1, column=1)
    ws.auto_filter.ref = f"A{start_row}:{get_column_letter(len(columns))}{ws.max_row}"


def _status_colours(ws, col_letter: str, last_row: int) -> None:
    rng = f"{col_letter}2:{col_letter}{max(last_row, 2)}"
    for text, colour in [("Above expectation", GREEN), ("Revised up", GREEN),
                         ("Below expectation", RED), ("Revised down", RED)]:
        ws.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{text}"'],
                                                      fill=PatternFill("solid", fgColor=colour)))


def write_excel(path: Path, result: Result, cfg: Config, title: str) -> Path:
    wb = Workbook()

    # --- Summary ---
    ws = wb.active
    ws.title = "Summary"
    ws["A1"] = title
    ws["A1"].font = Font(bold=True, size=14, color=NAVY)
    ws["A2"] = headline(result.surprises, result.revisions)
    ws["A2"].alignment = Alignment(wrap_text=True)
    ws.merge_cells("A2:F2")
    ws.row_dimensions[2].height = 32
    ws.append([])
    ws.append(["#", "Type", "Region", "Indicator", "What changed", "Materiality"])
    _header(ws, 4)
    for i, (_, row) in enumerate(result.top.iterrows(), 1):
        ws.append([i, row["change_type"], row["region"], row["indicator"], describe(row), row["materiality"]])
    for r in ws.iter_rows(min_row=5):
        for c in r:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    _widths(ws, [4, 11, 10, 34, 90, 12])

    # --- Actual vs expected ---
    ws = wb.create_sheet("Actual vs expected")
    cols = {"indicator": "Indicator", "region": "Region", "period": "Period", "unit": "Unit",
            "expected": "Expected (baseline)", "actual": "Actual", "delta": "Change",
            "deviation": "Deviation", "unit_label": "% / pp", "threshold": "Threshold",
            "status": "Status", "direction_flip": "Direction flip", "streak": "Streak",
            "materiality": "Materiality", "source": "Source"}
    _table(ws, result.surprises, cols, [34, 10, 9, 10, 12, 10, 10, 10, 7, 10, 18, 9, 7, 11, 22])
    _status_colours(ws, "K", ws.max_row)

    # --- Revisions ---
    ws = wb.create_sheet("Revisions")
    cols = {"indicator": "Indicator", "region": "Region", "period": "Period", "unit": "Unit",
            "old_expected": "Earlier expectation", "new_expected": "New expectation",
            "delta": "Change", "deviation": "Deviation", "unit_label": "% / pp",
            "threshold": "Threshold", "status": "Status", "materiality": "Materiality", "source": "Source"}
    _table(ws, result.revisions, cols, [34, 10, 9, 10, 12, 12, 10, 10, 7, 10, 14, 11, 22])
    _status_colours(ws, "K", ws.max_row)

    # --- Charts (native Excel line charts for the top indicators) ---
    ws = wb.create_sheet("Charts")
    row_cursor = 1
    seen = set()
    for _, top in result.top.iterrows():
        key = (top["indicator"], top["region"])
        if key in seen:
            continue
        seen.add(key)
        row_cursor = _chart_block(ws, result.data, *key, row_cursor)
        if len(seen) == 4:
            break

    # --- Data + method ---
    ws = wb.create_sheet("Data")
    cols = {"snapshot": "Snapshot", "indicator": "Indicator", "region": "Region", "period": "Period",
            "kind": "Kind", "value": "Value", "unit": "Unit", "source": "Source", "file": "File"}
    _table(ws, result.data, cols, [10, 34, 10, 9, 10, 10, 10, 26, 24])

    ws = wb.create_sheet("Method")
    lines = [
        "How to read this workbook",
        "Surprise = new actual value vs. what the baseline snapshot expected for the same period.",
        "Revision = new expectation for a future period vs. the baseline expectation.",
        "Deviation is in % for level data (index, units, EUR) and in percentage points for growth rates.",
        "A change is 'meaningful' when |deviation| >= the indicator's threshold.",
        "Materiality = |deviation| / threshold x importance (used for ranking).",
        "Direction flip = expected YoY growth and actual YoY growth have opposite signs (both >= 0.5%).",
        "Streak = consecutive periods with a meaningful miss in the same direction.",
        "",
        "Thresholds and importance by indicator:",
    ]
    for line in lines:
        ws.append([line])
    ws["A1"].font = Font(bold=True, size=12, color=NAVY)
    for ind in sorted(set(result.data["indicator"])):
        s = cfg.get(ind)
        ws.append([f"  {ind}: {s.measure}, threshold {s.describe_threshold()}, importance {s.importance:g}"])
    ws.column_dimensions["A"].width = 110

    wb.save(path)
    return path


def _chart_block(ws, data: pd.DataFrame, indicator: str, region: str, start: int) -> int:
    sel = data[(data["indicator"] == indicator) & (data["region"] == region)]
    actual = sel[sel["kind"] == "actual"].drop_duplicates("period", keep="last").set_index("period")["value"]
    base = sel[(sel["kind"] == "expected") & (sel["snapshot"] == "baseline")].set_index("period")["value"]
    new = sel[(sel["kind"] == "expected") & (sel["snapshot"] == "update")].set_index("period")["value"]
    periods = sorted(set(actual.index) | set(base.index) | set(new.index), key=pd.Period)

    ws.cell(row=start, column=1, value=f"{region} · {indicator}").font = Font(bold=True, color=NAVY)
    header_row = start + 1
    for j, h in enumerate(["Period", "Actual", "Earlier expectation", "Updated expectation"], 1):
        ws.cell(row=header_row, column=j, value=h).font = Font(bold=True)
    for i, p in enumerate(periods, 1):
        ws.cell(row=header_row + i, column=1, value=p)
        for j, series in enumerate([actual, base, new], 2):
            if p in series.index:
                ws.cell(row=header_row + i, column=j, value=float(series[p]))
    last = header_row + len(periods)

    chart = LineChart()
    chart.title = f"{region} · {indicator}"
    chart.height, chart.width = 7, 16
    chart.add_data(Reference(ws, min_col=2, max_col=4, min_row=header_row, max_row=last), titles_from_data=True)
    chart.set_categories(Reference(ws, min_col=1, min_row=header_row + 1, max_row=last))
    ws.add_chart(chart, f"F{start}")
    for col, w in zip("ABCD", [10, 10, 18, 18]):
        ws.column_dimensions[col].width = w
    return max(last, start + 15) + 2
