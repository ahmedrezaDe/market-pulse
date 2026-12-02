"""Per-indicator settings: what counts as a meaningful change, and why it matters."""
from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

if sys.version_info >= (3, 11):
    import tomllib
else:  # pragma: no cover
    import tomli as tomllib


@dataclass
class IndicatorConfig:
    name: str
    measure: str = "level"        # "level" (index, units, EUR) or "rate" (growth in %)
    threshold: float = 5.0        # % deviation for levels, percentage points for rates
    importance: float = 1.0       # weight when ranking changes
    implication: str = ""         # why a change here matters for the business

    def describe_threshold(self) -> str:
        return f"{self.threshold:g} pp" if self.measure == "rate" else f"{self.threshold:g}%"


@dataclass
class Config:
    company: str
    indicators: dict[str, IndicatorConfig]
    default: IndicatorConfig
    top_n: int = 8

    def get(self, name: str) -> IndicatorConfig:
        if name in self.indicators:
            return self.indicators[name]
        return IndicatorConfig(name=name, measure=self.default.measure, threshold=self.default.threshold,
                               importance=self.default.importance)


def load_config(path: str | Path | None) -> Config:
    data = tomllib.loads(Path(path).read_text(encoding="utf-8")) if path else {}
    d = data.get("defaults", {})
    default = IndicatorConfig("default", d.get("measure", "level"), float(d.get("threshold", 5.0)),
                              float(d.get("importance", 1.0)))
    indicators = {}
    for item in data.get("indicators", []):
        indicators[item["name"]] = IndicatorConfig(
            name=item["name"],
            measure=item.get("measure", default.measure),
            threshold=float(item.get("threshold", default.threshold)),
            importance=float(item.get("importance", default.importance)),
            implication=item.get("implication", ""),
        )
    return Config(
        company=data.get("company", {}).get("name", "the business"),
        indicators=indicators,
        default=default,
        top_n=int(data.get("report", {}).get("top_n", 8)),
    )
