import argparse
import json
import sys
from contextlib import closing
from datetime import date, timedelta

from .cohorts import build
from .compare import compare
from .comparison_report import render_comparison
from .evaluate import run_evaluation
from .export import to_html,to_json,to_markdown
from .ingest import IngestError, load
from .period_changes import changes_csv, paired_csv, transitions_csv
from .sample import SAMPLE_END, sample_events
from .store import RunStore, StoreError


def _date(value):
    try:
        parsed = date.fromisoformat(value)
    except ValueError:
        parsed = None
    if parsed is None or parsed.isoformat() != value:
        raise argparse.ArgumentTypeError("use YYYY-MM-DD")
    return parsed


def _save(parser, path, write, events, result):
    if path is None:
        return
    try:
        with closing(RunStore(path)) as store:
            run_hash = write(store, events, result)
    except StoreError as exc:
        parser.error(f"--store: {exc}")
    print(f"run_hash={run_hash} backend={store.backend}", file=sys.stderr)


def main(argv=None):
    parser = argparse.ArgumentParser(prog="cohortgrid")
    sub = parser.add_subparsers(dest="cmd", required=True)
    demo = sub.add_parser("demo")
    analyze = sub.add_parser("analyze")
    analyze.add_argument("path")
    analyze.add_argument("--observation-end")
    analyze.add_argument("--store", metavar="PATH", help="Append run history to a database.")
    comparison = sub.add_parser("compare", help="Explain retention changes between two dates.")
    source = comparison.add_mutually_exclusive_group(required=True)
    source.add_argument("path", nargs="?", help="One event file for both snapshots.")
    source.add_argument("--demo", action="store_true", help=f"Use the sample through {SAMPLE_END}.")
    start = comparison.add_mutually_exclusive_group(required=True)
    start.add_argument("--before", type=_date, metavar="YYYY-MM-DD")
    start.add_argument("--lookback-days", type=int, metavar="N",
                       help="Use the date N calendar days before --after.")
    comparison.add_argument("--after", required=True, type=_date, metavar="YYYY-MM-DD")
    comparison.add_argument("--store", metavar="PATH", help="Append aggregate comparison history.")
    for command in (demo, analyze, comparison):
        command.add_argument("--grain", default="weekly", choices=["weekly", "monthly"])
    comparison.add_argument("--format", default="markdown", choices=["markdown", "html", "json"])
    for command in (demo, analyze):
        command.add_argument(
            "--format", default="markdown",
            choices=["markdown", "html", "json", "changes-csv", "transitions-csv", "paired-csv"],
            help="Use changes-csv for rates, transitions-csv for activity counts, "
                 "or paired-csv for matched changes with conservative 95%% bounds.",
        )
        command.add_argument(
            "--intervals", action="store_true",
            help="Show 95%% Wilson intervals and eligible user counts for completed periods.",
        )
    sub.add_parser("evaluate")
    args = parser.parse_args(argv)
    if args.cmd == "compare":
        if args.lookback_days is not None:
            if not 0 < args.lookback_days < args.after.toordinal():
                comparison.error("--lookback-days must be positive and leave a valid start date")
            args.before = args.after - timedelta(days=args.lookback_days)
        if args.before >= args.after:
            comparison.error("--before must be earlier than --after")
        if args.demo and args.after > SAMPLE_END:
            comparison.error(f"with --demo, set --after to {SAMPLE_END} or earlier, or supply a file")
        try:
            events = sample_events() if args.demo else load(args.path)[0]
            result = compare(events, args.before, args.after, grain=args.grain)
        except (OSError, ValueError, OverflowError) as exc:
            comparison.error(str(exc))
        _save(comparison, args.store, RunStore.record_comparison, events, result)
        print(render_comparison(result, args.format), end="")
        return 0
    if args.cmd == "evaluate":
        result = run_evaluation()
        print(json.dumps(result, indent=2, sort_keys=True))
        return 0 if result["passed"] else 1
    if args.format.endswith("-csv") and args.intervals:
        parser.error(f"--intervals cannot be combined with --format {args.format}")
    transitions = args.format in {"transitions-csv", "paired-csv"}
    if args.cmd == "demo":
        events = sample_events()
        report = build(events, 0, args.grain, SAMPLE_END, 6, intervals=args.intervals,
                       transitions=transitions)
    else:
        try:
            events, dup = load(args.path)
        except (IngestError, OSError, UnicodeError) as exc:
            analyze.error(str(exc))
        try:
            obs = date.fromisoformat(args.observation_end) if args.observation_end is not None else None
        except ValueError:
            analyze.error("--observation-end must be a valid ISO date")
        report = build(events, dup, args.grain, obs, 12, intervals=args.intervals,
                       transitions=transitions)
        _save(analyze, args.store, RunStore.record, events, report)
    exporters = {
        "markdown": to_markdown, "html": to_html, "json": to_json, "changes-csv": changes_csv,
        "transitions-csv": transitions_csv, "paired-csv": paired_csv,
    }
    print(exporters[args.format](report), end="")
    return 0
if __name__=="__main__": raise SystemExit(main())
