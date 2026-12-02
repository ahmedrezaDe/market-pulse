"""A short PowerPoint summary: KPIs, top changes, charts, implications, method."""
from __future__ import annotations

import tempfile
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.util import Inches, Pt

from .charts import expectation_chart
from .compare import Result
from .config import Config
from .narrative import describe, headline

NAVY = RGBColor(0x1F, 0x38, 0x64)
DARK = RGBColor(0x22, 0x22, 0x22)
GREY = RGBColor(0x6E, 0x6E, 0x6E)
LIGHT = RGBColor(0xF2, 0xF4, 0xF8)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
RED = RGBColor(0xC0, 0x00, 0x00)
GREEN = RGBColor(0x37, 0x86, 0x3C)

W, H = Inches(13.333), Inches(7.5)


def _text(slide, text, left, top, width, height, size=14, bold=False, colour=DARK, align=PP_ALIGN.LEFT):
    tf = slide.shapes.add_textbox(left, top, width, height).text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.text, p.alignment = text, align
    p.font.size, p.font.bold, p.font.color.rgb = Pt(size), bold, colour
    return tf


def _rect(slide, left, top, width, height, fill):
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, left, top, width, height)
    shape.fill.solid()
    shape.fill.fore_color.rgb = fill
    shape.line.fill.background()
    return shape


def _frame(slide, title: str, sub: str, footer: str) -> None:
    _rect(slide, Inches(0.5), Inches(0.45), Inches(0.08), Inches(0.75), NAVY)
    _text(slide, title, Inches(0.75), Inches(0.35), Inches(12), Inches(0.6), size=26, bold=True, colour=NAVY)
    _text(slide, sub, Inches(0.75), Inches(0.92), Inches(12), Inches(0.4), size=13, colour=GREY)
    _text(slide, footer, Inches(0.5), Inches(7.0), Inches(12.3), Inches(0.3), size=9, colour=GREY)


def _kpi(slide, left, value, label, colour):
    _rect(slide, left, Inches(3.6), Inches(3.8), Inches(1.9), LIGHT)
    _text(slide, value, left, Inches(3.75), Inches(3.8), Inches(0.9), size=40, bold=True, colour=colour,
          align=PP_ALIGN.CENTER)
    _text(slide, label, left + Inches(0.2), Inches(4.7), Inches(3.4), Inches(0.7), size=13, colour=GREY,
          align=PP_ALIGN.CENTER)


def write_slides(path: Path, result: Result, cfg: Config, title: str, subtitle: str) -> Path:
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    blank = prs.slide_layouts[6]
    sources = sorted({s for s in result.data["source"] if s})
    footer = "Source: " + ("; ".join(sources) if sources else "see Excel tracker")

    s_df, r_df = result.surprises, result.revisions
    above = int((s_df.get("status") == "Above expectation").sum()) if not s_df.empty else 0
    below = int((s_df.get("status") == "Below expectation").sum()) if not s_df.empty else 0
    revised = int(r_df["material"].sum()) if not r_df.empty else 0

    # 1. Title + KPIs
    s = prs.slides.add_slide(blank)
    _rect(s, 0, 0, W, Inches(2.9), NAVY)
    _text(s, title, Inches(0.7), Inches(0.8), Inches(12), Inches(0.9), size=34, bold=True, colour=WHITE)
    _text(s, subtitle, Inches(0.7), Inches(1.75), Inches(12), Inches(0.5), size=16, colour=WHITE)
    _kpi(s, Inches(0.7), str(below), "new data points meaningfully BELOW expectation", RED)
    _kpi(s, Inches(4.75), str(above), "new data points meaningfully ABOVE expectation", GREEN)
    _kpi(s, Inches(8.8), str(revised), "forecast values materially revised", NAVY)
    _text(s, headline(s_df, r_df), Inches(0.7), Inches(6.0), Inches(12), Inches(0.6), size=13, colour=GREY)
    _text(s, footer, Inches(0.7), Inches(7.0), Inches(12), Inches(0.3), size=9, colour=GREY)

    # 2. What changed (table)
    s = prs.slides.add_slide(blank)
    _frame(s, "What changed vs. our expectations",
           "Ranked by materiality = deviation ÷ threshold × importance", footer)
    rows = result.top.head(7)
    if rows.empty:
        _text(s, "No meaningful changes since the baseline.", Inches(0.75), Inches(1.8), Inches(12), Inches(1))
    else:
        shape = s.shapes.add_table(len(rows) + 1, 4, Inches(0.5), Inches(1.55), Inches(12.3), Inches(0.5))
        table = shape.table
        for i, w in enumerate([0.55, 1.4, 3.1, 7.25]):
            table.columns[i].width = Inches(w)
        for j, h in enumerate(["", "Type", "Market", "What changed"]):
            cell = table.cell(0, j)
            cell.text = h
            cell.fill.solid()
            cell.fill.fore_color.rgb = NAVY
            cell.text_frame.paragraphs[0].font.color.rgb = WHITE
            cell.text_frame.paragraphs[0].font.size = Pt(12)
            cell.text_frame.paragraphs[0].font.bold = True
        for i, (_, row) in enumerate(rows.iterrows(), 1):
            up = row["delta"] > 0
            values = ["▲" if up else "▼", row["change_type"], f"{row['region']} · {row['indicator']}",
                      describe(row).split(": ", 1)[1]]
            for j, v in enumerate(values):
                cell = table.cell(i, j)
                cell.text = v
                cell.fill.solid()
                cell.fill.fore_color.rgb = WHITE if i % 2 else LIGHT
                para = cell.text_frame.paragraphs[0]
                para.font.size = Pt(12)
                para.font.color.rgb = (GREEN if up else RED) if j == 0 else DARK

    # 3. Charts for the two most material indicators
    s = prs.slides.add_slide(blank)
    _frame(s, "Where the gap is largest", "Actual vs. earlier and updated expectations", footer)
    tmp = Path(tempfile.mkdtemp())
    seen: list[tuple[str, str]] = []
    for _, row in result.top.iterrows():
        key = (row["indicator"], row["region"])
        if key not in seen:
            seen.append(key)
        if len(seen) == 2:
            break
    for i, (indicator, region) in enumerate(seen):
        img = expectation_chart(result.data, indicator, region, tmp / f"chart{i}.png")
        s.shapes.add_picture(str(img), Inches(0.4 + i * 6.4), Inches(1.7), width=Inches(6.25))
        match = result.top[(result.top["indicator"] == indicator) & (result.top["region"] == region)]
        _text(s, describe(match.iloc[0]), Inches(0.5 + i * 6.4), Inches(5.3), Inches(6.0), Inches(1.4),
              size=12, colour=DARK)

    # 4. Implications
    s = prs.slides.add_slide(blank)
    _frame(s, f"Possible implications for {cfg.company}", "Hypotheses to discuss, not conclusions", footer)
    used, y = set(), 1.65
    for _, row in result.top.iterrows():
        text = cfg.get(row["indicator"]).implication
        if not text or row["indicator"] in used:
            continue
        used.add(row["indicator"])
        _rect(s, Inches(0.5), Inches(y), Inches(12.3), Inches(1.05), LIGHT)
        _text(s, row["indicator"], Inches(0.7), Inches(y + 0.08), Inches(11.9), Inches(0.4), size=14,
              bold=True, colour=NAVY)
        _text(s, text, Inches(0.7), Inches(y + 0.45), Inches(11.9), Inches(0.6), size=13)
        y += 1.25
        if len(used) == 4:
            break

    # 5. Method
    s = prs.slides.add_slide(blank)
    _frame(s, "Method", "How the numbers on the previous slides are calculated", footer)
    method = [
        "Surprise: a new actual value compared with what the baseline snapshot expected for the same period.",
        "Revision: the new expectation for future periods compared with the baseline expectation "
        "(average over the overlapping horizon).",
        "Meaningful: deviation ≥ the indicator's threshold (% for levels, percentage points for growth rates).",
        "Direction flip: expected and actual year-on-year growth have opposite signs.",
        "Full detail, thresholds and the underlying data are in the Excel tracker.",
    ]
    tf = _text(s, "▪ " + method[0], Inches(0.75), Inches(1.7), Inches(12), Inches(4.5), size=15)
    for line in method[1:]:
        p = tf.add_paragraph()
        p.text = "▪ " + line
        p.font.size, p.font.color.rgb = Pt(15), DARK
        p.space_before = Pt(10)

    prs.save(path)
    return path
