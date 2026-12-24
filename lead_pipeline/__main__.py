"""CLI.

    python -m lead_pipeline demo-server
    python -m lead_pipeline run --source demo --city austin,dallas --industry dentist,plumber,hvac,accountant
    python -m lead_pipeline cost
    python -m lead_pipeline ui                 # results explorer on http://localhost:8600
"""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from .cost import cost_table_md


def main() -> None:
    ap = argparse.ArgumentParser(prog="lead_pipeline")
    sub = ap.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="collect, clean, dedupe, enrich, verify, store")
    r.add_argument("--source", default="demo", help="a section name in sources.toml")
    r.add_argument("--city", required=True, help="comma-separated, e.g. austin,dallas")
    r.add_argument("--industry", required=True, help="comma-separated, e.g. dentist,plumber")
    r.add_argument("--max", type=int, default=200, help="max listings per city+industry search")
    r.add_argument("--out", default="output", help="folder for leads.csv, failures.csv, run_report.md")
    r.add_argument("--db", default="data/leads.sqlite")
    r.add_argument("--headed", action="store_true", help="show the browser (good for the Loom)")

    c = sub.add_parser("cost", help="print the cost table using the last run's measurements")
    c.add_argument("--summary", default="output/run_summary.json")

    u = sub.add_parser("ui", help="open the results explorer (funnel, leads with sources, failures, cost)")
    u.add_argument("--db", default="data/leads.sqlite")
    u.add_argument("--port", type=int, default=8600)

    d = sub.add_parser("demo-server", help="start the bundled demo directory on :8099")
    d.add_argument("--port", type=int, default=8099)

    args = ap.parse_args()
    if args.cmd == "run":
        from .pipeline import run

        summary = asyncio.run(run(args.source, _split(args.city), _split(args.industry), args.max,
                                  Path(args.out), Path(args.db), headless=not args.headed))
        print(json.dumps({k: v for k, v in summary.items() if k != "stage_seconds"}, indent=2))
        print(f"\nCSV: {args.out}/leads.csv · report: {args.out}/run_report.md")
    elif args.cmd == "cost":
        p = Path(args.summary)
        measured = json.loads(p.read_text()) if p.exists() else {}
        print(cost_table_md(measured))
    elif args.cmd == "ui":
        from .ui import main as ui_main

        ui_main(args.db, args.port)
    elif args.cmd == "demo-server":
        import sys

        from demo_site import server

        sys.argv = ["server", "--port", str(args.port)]
        server.main()


def _split(text: str) -> list[str]:
    return [t.strip() for t in text.split(",") if t.strip()]


if __name__ == "__main__":
    main()
