# cohortgrid

Live demo: https://mekala27-45.github.io/cohortgrid/

Cohort retention analysis in Python with DuckDB run history. Cohortgrid turns user activity events into weekly or monthly cohort matrices, retention curves, segment splits, and churn flags, with explicit handling for immature cells that have not had a full period to mature.

## Why

Retention tables often mix mature and immature cohorts, which makes recent cohorts look artificially weak. Cohortgrid marks every cell mature or immature against an observation end date, excludes immature cells from weighted retention, and keeps the calculation reproducible from raw events.

## Features

- CSV and JSON ingestion with validation and exact duplicate removal.
- Cohort assignment from signup event when present, otherwise first observed activity.
- Weekly and monthly cohort matrices with retained counts and rates.
- Censoring aware immature cells with no invented retention rate.
- Weighted retention by period across mature cohorts.
- Segment retention curves, for example free against pro.
- Sharp drop and low retention churn flags with minimum cohort size guard.
- Markdown, HTML, and JSON export with escaped HTML output.
- DuckDB run store with sqlite fallback. Only an input hash and aggregate metrics persist, never raw user ids.
- Labeled evaluation covering exact matrix values, censoring, dedupe, weighted retention, and segment splits.
- Beautiful self contained live demo with heatmap, retention curve, and segment toggle.

## Quick start

```bash
pip install duckdb
PYTHONPATH=src python -m cohortgrid demo
PYTHONPATH=src python -m cohortgrid analyze examples/events.csv --grain weekly --format markdown
PYTHONPATH=src python -m cohortgrid analyze examples/events.csv --format json --store runs.duckdb
PYTHONPATH=src python -m cohortgrid evaluate
PYTHONPATH=src python -m unittest discover -s tests -v
```

Use `--observation-end YYYY-MM-DD` for a historical snapshot. The cutoff includes the entire date. Later events cannot change cohort assignments, segment curves or user counts. The input hash and duplicate count still describe the source file. A cutoff before the first event produces an empty report.

With `--store`, the run receipt goes to standard error so that you can redirect standard output to a JSON, HTML or Markdown file.

## Input format

Use the CSV header `user_id,date,event_type,segment` or supply a JSON list of objects.
A JSON object with an `events` list also works. Segment and event type are optional.

- Each user ID must be a nonblank string or a finite number. Numeric `0` and text `"0"` refer to the same user. A JSON null is invalid.
- Supply an ISO date or timestamp. Cohortgrid checks the full timestamp and keeps the calendar date in the original offset.
- Invalid rows stop the analysis before it writes a report or opens the run store. The CLI prints up to ten row errors on standard error and exits with code 2.

## Reading churn flags

Flags apply to cohorts of at least five users. A drop of 25 percentage points or more between consecutive mature periods triggers `sharp_drop`. In a cohort of 12, a change from eight active users to five qualifies exactly. The comparison uses counts before rounding. A `low_retention` flag means the latest mature period is P2 or later and fewer than 15% of the cohort were active.

## Architecture

- `ingest.py` validates rows, parses dates, and removes exact duplicates.
- `cohorts.py` assigns cohorts, builds the matrix, applies censoring, computes weighted and segment retention, and raises churn flags.
- `store.py` records hash only run history in DuckDB with sqlite fallback.
- `export.py` renders Markdown, HTML, and JSON from one report model.
- `evaluate.py` checks labeled cases with hand worked expected values.
- `sample.py` builds deterministic sample data for the demo and tests.
- `cli.py` exposes demo, analyze, and evaluate commands.

## Design decisions

- A cell is mature only when its full period ends on or before the observation end.
- Immature cells carry no rate. Showing a partial rate would bias recent cohorts downward.
- Weighted retention weights by cohort size, so small cohorts do not dominate the curve.
- Segment is taken from the earliest event for each user, which keeps segment assignment stable.
- Run history stores a SHA-256 input hash and aggregates only.

## Limits

- Retention means any activity in the period. Revenue retention and resurrection analysis are out of scope.
- One segment per user. Segment changes over time are not modeled.
- Flags are descriptive thresholds, not statistical significance tests.
- Time zones are date based. Event timestamps are reduced to dates.

## Roadmap

- Revenue and expansion retention beside user retention.
- Confidence intervals for small cohorts.
- Cohort comparison against a baseline period with significance checks.
- Scheduled snapshot comparison across observation dates.

## License

MIT. See LICENSE.
