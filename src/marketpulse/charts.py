"""Matplotlib charts used in the PowerPoint summary."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

NAVY, RED, GREY = "#1F3864", "#C00000", "#8C8C8C"


def expectation_chart(data: pd.DataFrame, indicator: str, region: str, path: Path) -> Path:
    """Actuals (latest snapshot) vs. what the baseline expected vs. the updated outlook."""
    sel = data[(data["indicator"] == indicator) & (data["region"] == region)]
    actual = sel[(sel["kind"] == "actual")].drop_duplicates("period", keep="last").sort_values("period_obj")
    base_exp = sel[(sel["kind"] == "expected") & (sel["snapshot"] == "baseline")].sort_values("period_obj")
    new_exp = sel[(sel["kind"] == "expected") & (sel["snapshot"] == "update")].sort_values("period_obj")

    fig, ax = plt.subplots(figsize=(6.4, 3.4), dpi=150)
    ax.plot(actual["period"], actual["value"], color=NAVY, lw=2.2, marker="o", ms=3, label="Actual")
    ax.plot(base_exp["period"], base_exp["value"], color=GREY, lw=1.6, ls="--", label="Earlier expectation")
    if not new_exp.empty:
        ax.plot(new_exp["period"], new_exp["value"], color=RED, lw=1.6, ls=":", label="Updated expectation")
    unit = sel["unit"].iloc[0] if len(sel) else ""
    ax.set_title(f"{region} · {indicator}", fontsize=10, loc="left", color="#222222")
    ax.set_ylabel(unit, fontsize=8)
    ax.tick_params(labelsize=7)
    labels = sorted(set(actual["period"]) | set(base_exp["period"]) | set(new_exp["period"]),
                    key=lambda p: pd.Period(p))
    step = max(1, len(labels) // 8)
    ax.set_xticks(labels[::step])
    for spine in ("top", "right"):
        ax.spines[spine].set_visible(False)
    ax.grid(axis="y", alpha=0.25)
    ax.legend(fontsize=7, frameon=False, loc="best")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)
    return path
