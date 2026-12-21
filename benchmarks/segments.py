"""Time the same 18,000 synthetic events at three levels of segmentation.

Run from the repository root with PYTHONPATH=src python benchmarks/segments.py.
Use the same interpreter and machine when comparing two revisions.
"""

from datetime import date, timedelta
from statistics import median
from time import perf_counter

from cohortgrid.cohorts import build
from cohortgrid.models import Event


def measure(segment_count):
    start = date(2024, 1, 1)
    events = [
        Event(str(user), start + timedelta(weeks=week), segment=str(user % segment_count))
        for user in range(6000)
        for week in (0, 2, 4)
    ]
    cutoff = start + timedelta(weeks=12)
    expected = {period: float(period in (0, 2, 4)) for period in range(12)}
    times = []
    for _ in range(7):
        before = perf_counter()
        report = build(events, observation_end=cutoff)
        times.append(perf_counter() - before)
        if (report.weighted != expected or len(report.segments) != segment_count
                or any(curve != expected for curve in report.segments.values())):
            raise AssertionError("Unexpected segment or overall retention")
    return median(times)


if __name__ == "__main__":
    for count in (2, 100, 6000):
        print(f"{count:4} segments  {measure(count) * 1000:8.2f} ms median")
