from __future__ import annotations

import argparse
from datetime import date
from pathlib import Path

from .compare import run_comparison
from .config import load_config
from .data import load_snapshot
from .excel import write_excel
from .narrative import describe, headline
from .slides import write_slides


def cmd_compare(args) -> int:
    cfg = load_config(args.config)
    if args.top:
        cfg.top_n = args.top
    baseline = load_snapshot(args.baseline)
    update = load_snapshot(args.update)
    result = run_comparison(baseline, update, cfg)

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    title = args.title or "Market pulse: expectations vs. new data"
    subtitle = f"{cfg.company} · update of {args.date or date.today().isoformat()}"

    xlsx = write_excel(out / "market_pulse.xlsx", result, cfg, title)
    pptx = write_slides(out / "market_pulse_summary.pptx", result, cfg, title, subtitle)
    md = out / "summary.md"
    lines = [f"# {title}", "", f"_{subtitle}_", "", headline(result.surprises, result.revisions), "",
             "## Top changes", ""]
    lines += [f"{i}. {describe(r)}" for i, (_, r) in enumerate(result.top.iterrows(), 1)]
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(headline(result.surprises, result.revisions))
    for path in (xlsx, pptx, md):
        print(f"  wrote {path}")
    return 0


def cmd_fred(args) -> int:
    from .fred import download, to_snapshot

    text = Path(args.from_file).read_text() if args.from_file else download(args.series)
    df = to_snapshot(text, args.series, args.indicator, args.region, args.unit, args.freq, args.start)
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(args.out, index=False)
    print(f"wrote {len(df)} rows ({df['period'].iloc[0]}..{df['period'].iloc[-1]}) to {args.out}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="mpulse")
    sub = parser.add_subparsers(dest="command", required=True)

    c = sub.add_parser("compare", help="compare an update snapshot with a baseline snapshot")
    c.add_argument("--baseline", "-b", nargs="+", required=True, help="earlier snapshot CSV(s)")
    c.add_argument("--update", "-u", nargs="+", required=True, help="new snapshot CSV(s)")
    c.add_argument("--config", "-c", help="indicator settings (.toml)")
    c.add_argument("--out", "-o", default="out")
    c.add_argument("--title")
    c.add_argument("--date")
    c.add_argument("--top", type=int)
    c.set_defaults(func=cmd_compare)

    f = sub.add_parser("fred", help="download a FRED series as snapshot rows")
    f.add_argument("--series", required=True, help="e.g. IPG3331S")
    f.add_argument("--indicator", required=True)
    f.add_argument("--region", default="US")
    f.add_argument("--unit", default="index")
    f.add_argument("--freq", default="Q", choices=["M", "Q", "Y"])
    f.add_argument("--start", help="first period to keep, e.g. 2022Q1")
    f.add_argument("--out", required=True)
    f.add_argument("--from-file", help="use a downloaded FRED CSV instead of the internet")
    f.set_defaults(func=cmd_fred)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
