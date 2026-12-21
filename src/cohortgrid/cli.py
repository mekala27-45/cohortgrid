import argparse
import json
import sys
from datetime import date

from .cohorts import build
from .evaluate import run_evaluation
from .export import to_html,to_json,to_markdown
from .ingest import IngestError, load
from .sample import sample_events
from .store import RunStore


def main(argv=None):
    parser = argparse.ArgumentParser(prog="cohortgrid")
    sub = parser.add_subparsers(dest="cmd", required=True)
    demo = sub.add_parser("demo")
    analyze = sub.add_parser("analyze")
    analyze.add_argument("path")
    analyze.add_argument("--observation-end")
    analyze.add_argument("--store")
    for command in (demo, analyze):
        command.add_argument("--grain", default="weekly", choices=["weekly", "monthly"])
        command.add_argument("--format", default="markdown", choices=["markdown", "html", "json"])
        command.add_argument(
            "--intervals", action="store_true",
            help="Show 95%% Wilson intervals and eligible user counts for completed periods.",
        )
    sub.add_parser("evaluate")
    args = parser.parse_args(argv)
    if args.cmd == "evaluate":
        result = run_evaluation()
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result["passed"] else 1
    if args.cmd == "demo":
        events = sample_events()
        report = build(events, 0, args.grain, date(2026, 2, 12), 6, intervals=args.intervals)
    else:
        try:
            events, dup = load(args.path)
        except (IngestError, OSError, UnicodeError) as exc:
            analyze.error(str(exc))
        try:
            obs = date.fromisoformat(args.observation_end) if args.observation_end is not None else None
        except ValueError:
            analyze.error("--observation-end must be a valid ISO date")
        report = build(events, dup, args.grain, obs, 12, intervals=args.intervals)
        if args.store:
            store = RunStore(args.store)
            try:
                run_hash = store.record(events, report)
                print(f"run_hash={run_hash} backend={store.backend}", file=sys.stderr)
            finally:
                store.close()
    print({"markdown":to_markdown,"html":to_html,"json":to_json}[args.format](report),end="")
    return 0
if __name__=="__main__": raise SystemExit(main())
