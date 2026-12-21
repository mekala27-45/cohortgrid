from datetime import date, timedelta
from .models import Event


SAMPLE_END = date(2026, 2, 12)


def sample_events():
    events=[]; base=date(2026,1,5)
    plans=[(40,"free",[1,.72,.55,.44,.38,.34]),(30,"pro",[1,.88,.79,.72,.68,.64]),(24,"free",[1,.68,.5,.4,.35]),(18,"pro",[1,.9,.82,.75]),(14,"free",[1,.64,.46]),(10,"pro",[1,.9])]
    for ci,(size,seg,rates) in enumerate(plans):
        start=base+timedelta(days=7*ci)
        for u in range(size):
            user=f"u{ci}-{u}"; events.append(Event(user,start,"signup",seg))
            for p,rate in enumerate(rates):
                if u < round(size*rate): events.append(Event(user,start+timedelta(days=7*p+1),"active",seg))
    return events
