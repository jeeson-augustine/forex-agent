"""Command-line entry point.

    python -m forex_agent run --session auto      # run only if a briefing is due now (for cron)
    python -m forex_agent run --session europe    # force the European pre-open briefing
    python -m forex_agent run --session newyork   # force the New York pre-open briefing
    python -m forex_agent schedule --year 2027    # print the UTC briefing times through the year
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

from .sessions import SESSIONS, briefing_slot, due_session, london_ny_gap_hours

log = logging.getLogger("forex_agent")
ROOT = Path(__file__).resolve().parent.parent


def load_config(path: str | None) -> dict:
    with open(path or ROOT / "config.yaml", encoding="utf-8") as fh:
        return yaml.safe_load(fh)


def cmd_run(args, cfg) -> int:
    from .agent import write_briefing
    from .news import collect_headlines
    from .quant import snapshot

    lead = cfg.get("lead_minutes", 60)
    now = datetime.now(timezone.utc)
    key = args.session
    if key == "auto":
        key = due_session(now, lead_minutes=lead)
        if key is None:
            log.info("No briefing due at %s UTC; exiting.", now.strftime("%H:%M"))
            return 0
    day = date.fromisoformat(args.date) if args.date else now.date()
    slot = briefing_slot(key, day, lead)
    log.info("Preparing %s\n%s", slot.session.name, slot.header())

    headlines = collect_headlines(cfg.get("feeds", []), cfg.get("keywords", []), cfg.get("lookback_hours", 18))
    log.info("Collected %d headlines", len(headlines))
    quant = snapshot(cfg["pairs"])
    log.info("Quant snapshot for %d pairs (%d errors)", len(quant["pairs"]), len(quant["errors"]))

    text = write_briefing(slot, headlines, quant, cfg)
    out_dir = ROOT / cfg.get("output_dir", "briefings") / day.strftime("%Y") / day.strftime("%m")
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"{day.isoformat()}_{key}.md"
    out.write_text(text + "\n", encoding="utf-8")
    log.info("Wrote %s", out)
    if args.print:
        print(text)
    return 0


def cmd_schedule(args, cfg) -> int:
    lead = cfg.get("lead_minutes", 60)
    d = date(args.year, 1, 1)
    prev = None
    print("Dates where a session's UTC open time changes (daylight saving):")
    while d.year == args.year:
        row = tuple(briefing_slot(k, d, lead).open_utc.strftime("%H:%M") for k in SESSIONS)
        if row != prev:
            eu, ny = (briefing_slot(k, d, lead) for k in SESSIONS)
            print(f"  from {d}: Europe open {eu.open_utc:%H:%M} UTC (brief {eu.publish_utc:%H:%M}), "
                  f"New York open {ny.open_utc:%H:%M} UTC (brief {ny.publish_utc:%H:%M}), "
                  f"gap {london_ny_gap_hours(d):g}h")
            prev = row
        d += timedelta(days=1)
    return 0


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s", stream=sys.stderr)
    p = argparse.ArgumentParser(prog="forex_agent", description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--config", help="path to config.yaml")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run", help="write a briefing")
    r.add_argument("--session", choices=["auto", *SESSIONS], default="auto")
    r.add_argument("--date", help="YYYY-MM-DD (default: today, UTC)")
    r.add_argument("--print", action="store_true", help="also print the briefing")
    s = sub.add_parser("schedule", help="show DST-adjusted UTC times for a year")
    s.add_argument("--year", type=int, default=datetime.now(timezone.utc).year)
    args = p.parse_args(argv)
    cfg = load_config(args.config)
    return {"run": cmd_run, "schedule": cmd_schedule}[args.cmd](args, cfg)
