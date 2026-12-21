import argparse, json
from datetime import date
import sys
from .cohorts import build
from .evaluate import run_evaluation
from .export import to_html,to_json,to_markdown
from .ingest import IngestError, load
from .sample import sample_events
from .store import RunStore

def main(argv=None):
    p=argparse.ArgumentParser(prog="cohortgrid"); sub=p.add_subparsers(dest="cmd",required=True)
    d=sub.add_parser("demo"); d.add_argument("--grain",default="weekly",choices=["weekly","monthly"]); d.add_argument("--format",default="markdown",choices=["markdown","html","json"])
    a=sub.add_parser("analyze"); a.add_argument("path"); a.add_argument("--grain",default="weekly",choices=["weekly","monthly"]); a.add_argument("--format",default="markdown",choices=["markdown","html","json"]); a.add_argument("--observation-end"); a.add_argument("--store")
    sub.add_parser("evaluate")
    args=p.parse_args(argv)
    if args.cmd=="evaluate":
        result=run_evaluation(); print(json.dumps(result,indent=2,sort_keys=True)); return 0 if result["passed"] else 1
    if args.cmd=="demo":
        events=sample_events(); report=build(events,0,args.grain,date(2026,2,12),6)
    else:
        try:
            events, dup = load(args.path)
        except (IngestError, OSError, UnicodeError) as exc:
            a.error(str(exc))
        try:
            obs = date.fromisoformat(args.observation_end) if args.observation_end is not None else None
        except ValueError:
            a.error("--observation-end must be a valid ISO date")
        report=build(events,dup,args.grain,obs,12)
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
