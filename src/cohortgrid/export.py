import html, json
from dataclasses import asdict

def to_dict(r):
    return {"grain":r.grain,"observation_end":r.observation_end.isoformat(),"users":r.users,"events":r.events,"duplicates_removed":r.duplicates_removed,"cohort_sizes":r.cohort_sizes,"weighted_retention":{str(k):round(v,4) for k,v in r.weighted.items()},"segments":{s:{str(k):round(v,4) for k,v in vals.items()} for s,vals in r.segments.items()},"flags":r.flags,"cells":[{**asdict(c),"cohort_start":c.cohort_start.isoformat()} for c in r.cells]}
def to_json(r): return json.dumps(to_dict(r),indent=2,sort_keys=True)
def pct(v): return "immature" if v is None else f"{v:.1%}"
def to_markdown(r):
    periods=sorted({c.period_index for c in r.cells}); cohorts=sorted({c.cohort for c in r.cells})
    lines=[f"# Cohort retention ({r.grain})","",f"Users: {r.users}. Events: {r.events}. Observation end: {r.observation_end}.","","| Cohort | Size | "+" | ".join(f"P{p}" for p in periods)+" |","|---|---:|"+"---:|"*len(periods)]
    lookup={(c.cohort,c.period_index):c for c in r.cells}
    for cohort in cohorts:
        size=r.cohort_sizes[cohort]; vals=[pct(lookup[(cohort,p)].rate) if (cohort,p) in lookup else "" for p in periods]
        lines.append(f"| {cohort} | {size} | "+" | ".join(vals)+" |")
    lines += ["","## Weighted retention",""]+[f"- Period {k}: {v:.1%}" for k,v in sorted(r.weighted.items())]
    lines += ["","## Flags",""]+([f"- {f['cohort']} period {f['period_index']}: {f['kind']}" for f in r.flags] or ["- None"])
    return "\n".join(lines)+"\n"
def to_html(r):
    rows=""
    for c in r.cells:
        rows+=f"<tr><td>{html.escape(c.cohort)}</td><td>{c.size}</td><td>{c.period_index}</td><td>{pct(c.rate)}</td><td>{'mature' if c.mature else 'immature'}</td></tr>"
    return f"<!doctype html><html><head><meta charset='utf-8'><title>Cohort retention</title></head><body><h1>Cohort retention ({html.escape(r.grain)})</h1><p>{r.users} users, {r.events} events.</p><table><thead><tr><th>Cohort</th><th>Size</th><th>Period</th><th>Retention</th><th>State</th></tr></thead><tbody>{rows}</tbody></table></body></html>\n"
