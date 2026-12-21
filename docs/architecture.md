# Architecture

Events flow through validation and dedupe into cohort assignment. Each user joins the cohort of the signup event when present, otherwise the first observed activity. Activity is bucketed into period indexes relative to the cohort start. A cell is mature when the full period ends on or before the observation end. Immature cells stay visible in the matrix with no rate and stay out of weighted retention and segment curves.

Weighted retention divides total retained users by total eligible users at each period index. The same mature cells feed the segment curves. Each cohort stores its user count by original segment. In each mature cell, those counts supply the denominators and each distinct active user contributes once to their original segment. This avoids scanning the entire user list for every segment. A segment with no mature periods keeps an empty curve.

To check the effect of segment count, run `PYTHONPATH=src python benchmarks/segments.py` from the project root. It builds weekly reports for 6,000 synthetic users with three events each, split across 2, 100 or 6,000 segments. The script takes the median of seven runs per case and checks the rates outside the timed section. The last case tests the cost of assigning a unique segment to every user. It is a stress test, and timings depend on the machine.

Churn flags mark sharp period to period drops and low mature retention for cohorts with at least five users.

The run store keeps a SHA-256 hash of normalized input plus aggregate metrics in DuckDB, with sqlite fallback when DuckDB is unavailable. Raw user ids never persist.
