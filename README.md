# CohortGrid

[Explore the live retention dashboard](https://mekala27-45.github.io/cohortgrid/) · [Open the weekly sample report](https://mekala27-45.github.io/cohortgrid/report.html)

Cohort retention analysis in Python with DuckDB run history. Cohortgrid turns user activity events into weekly or monthly cohort matrices, retention curves, segment splits, and churn flags, with explicit handling for immature cells that have not had a full period to mature.

## Why

Retention tables often mix mature and immature cohorts, which makes recent cohorts look artificially weak. Cohortgrid marks every cell mature or immature against an observation end date, excludes immature cells from weighted retention, and keeps the calculation reproducible from raw events.

## Features

- CSV and JSON ingestion with validation and exact duplicate removal.
- Cohort assignment from signup event when present, otherwise first observed activity.
- Weekly and monthly cohort matrices with retained counts and rates.
- Censoring aware immature cells with no invented retention rate.
- Weighted retention by period across mature cohorts.
- Comparisons between any two completed periods, with separate contributions from the changing cohort mix and activity within the same cohorts.
- Optional 95% Wilson intervals with returning and eligible counts in all three report formats.
- Segment retention curves, for example free against pro.
- Sharp drop and low retention churn flags with minimum cohort size guard.
- Markdown, HTML, and JSON export with escaped HTML output.
- DuckDB run store with sqlite fallback. Only an input hash and aggregate metrics persist, never raw user ids.
- Repeatable comparisons with a fixed lookback and optional history in the same database.
- Labeled evaluation covering exact matrix values, censoring, dedupe, weighted retention, and segment splits.
- Interactive sample with daily replay, cohort details, plan comparisons and aggregate CSV export.

## Explore the sample

On February 12, 2026, 136 users have signed up. Only 112 have finished their first week after signup. Of those, 87 returned, giving **77.7%** weighted Week 1 retention. Counting all 136 would penalize the two newest cohorts.

1. Select the January 5 cohort in Week 1. The denominator changes to 40 users and 29 returned.
2. Move the date back to January 17. That week is still open. Advance one day to see it enter the weighted result.
3. Switch to monthly cohorts. The January cohort grows as people sign up, but its first rate appears only on January 31.
4. Export the current view. The CSV includes period boundaries, status, counts, rates as fractions and weighted totals. Incomplete cells have blank counts and rates.

The sample is synthetic. Each user signs up once and keeps one plan. The dashboard uses aggregate signup counts and completed period counts, with no individual events or identifiers. The 95% Wilson intervals describe a binomial model with independent users and a common activity probability. Different signup schedules and changing denominators limit comparisons between plans and periods.

Run `PYTHONPATH=src python scripts/build_demo.py` to regenerate `docs/data.js` and `docs/report.html`. Open `docs/index.html` in a browser. The page needs no build or network connection. With Node.js installed, the test suite compares the JavaScript replay with Python at all 39 dates, both time intervals and all three plan selections. It also checks the CSV and interval bounds. Chrome or Chromium on the path enables an additional browser test at four viewport widths. Use Tab to focus the selected cell, the arrow keys to move through the matrix, and Home or End to jump across a row.

## Compare two periods at one observation date

In the [retention dashboard](https://mekala27-45.github.io/cohortgrid/#changes), select **All users** and compare **Week 1** with **Week 2** on February 12. The weighted rate falls from 77.7% to 61.7%. Eighteen of the 112 users in the first calculation have yet to finish Week 2.

| Step | Active / eligible | Rate | Change |
| --- | ---: | ---: | ---: |
| Week 1, all completed cohorts | 87 / 112 | 77.7% | |
| Week 1, only cohorts that finished Week 2 | 71 / 94 | 75.5% | −2.15 percentage points |
| Week 2, those same cohorts | 58 / 94 | 61.7% | −13.83 percentage points |

The first change comes from counting a different mix of cohorts. The second compares the same 94 users at two ages. Both changes together explain the 15.98 percentage point decline. The counts cannot tell which individuals stopped returning or why.

Choose **Changes CSV** to download all completed period pairs for the selected plan, grain and cutoff. The filename includes the plan. The original **Export CSV** button still downloads the matrix. For your own data, run the same calculation on all users in the input file.

```bash
PYTHONPATH=src python -m cohortgrid demo --format changes-csv
PYTHONPATH=src python -m cohortgrid analyze examples/events.csv --observation-end 2026-02-12 --format changes-csv > changes.csv
```

The CSV stores changes as fractions. Multiply by 100 for percentage points. Each row satisfies `weighted_change = mix_change + within_change` before rounding. Both the dashboard and the CLI subtract counts on a common denominator before dividing. A drop from 8 of 12 to 5 of 12 exports as `-0.25`, so filtering for a drop of at least 25 percentage points agrees with the churn flag. If no cohort has completed both periods, the pair is omitted. A measured zero is included. The `--intervals` option covers individual rates and does not apply to these paired differences.

### Who was active in both periods?

If two of four users return each week, retention stays at 50% whether the same two return or one replaces another. The dashboard counts the overlap directly from activity events. In the example above, the 94 users who finished both weeks break down as follows.

| Both weeks | Week 1 only | Week 2 only | Neither week |
| ---: | ---: | ---: | ---: |
| 58 | 13 | 0 | 23 |

Each user counts once per pair. The four counts sum to `matched_eligible`. A zero means nobody in that group was observed. A pair with no completed cohorts is omitted. Missing one week does not imply permanent churn.

Choose **Transitions CSV** below the comparison to export all completed pairs for the current selection. The command line produces the same counts.

```bash
PYTHONPATH=src python -m cohortgrid demo --format transitions-csv
PYTHONPATH=src python -m cohortgrid analyze examples/events.csv --observation-end 2026-02-12 --format transitions-csv > transitions.csv
```

In Python, pass `transitions=True` to `cohortgrid.cohorts.build`, then call `cohortgrid.period_changes.transitions_csv(report)`. This optional calculation keeps aggregate overlap counts in the report. Neither the report nor the CSV contains user identifiers. The original changes CSV keeps its existing columns.

### How uncertain is the change for the same users?

On the [dashboard](https://mekala27-45.github.io/cohortgrid/#changes), choose **Week 1** and **Week 2** under **Retention change**. The interval appears below the four activity counts. **Paired CSV** downloads every completed comparison for the selected plan, grain and date. The following commands export the demo and a smaller example file.

```bash
PYTHONPATH=src python -m cohortgrid demo --format paired-csv
PYTHONPATH=src python -m cohortgrid analyze examples/events.csv --observation-end 2026-02-12 --format paired-csv
```

The paired export keeps the transition counts and adds `within_change`, `lower_95` and `upper_95` as fractions. Multiply by 100 for percentage points. The demo's Week 1 to Week 2 change is (0 − 13) / 94, a decline of 13.83 percentage points. The conservative 95% interval runs from −26.42 to −1.03 percentage points. Users active in both weeks and those active in neither stay in the denominator. Unfinished pairs are omitted.

The smaller file has 19 matched users and no switches between Weeks 1 and 2. The observed change is zero, but the interval still spans −20.60 to +20.60 percentage points.

In Python, use `paired_csv(report)` from `cohortgrid.period_changes` after building with `transitions=True`. For aggregate counts, call `cohortgrid.intervals.paired_interval(earlier_only=13, later_only=0, matched_eligible=94)`.

Each user contributes one paired observation. The calculation assumes independent, identically distributed users and allows dependence between their two periods. It bounds the probabilities of activity only in the earlier period and only in the later period, then subtracts opposite endpoints. Each of four [one-sided Chernoff bounds](https://page.mi.fu-berlin.de/mulzer/notes/misc/chernoff.pdf) uses a tail budget of 0.0125. The union bound limits the total error for one fixed pair to 0.05. This can give wide intervals, especially for small groups. The bounds do not cover a whole table simultaneously, account for clustering across users, or establish causation.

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

Omit `--store` to skip run history. A blank path, for example from an empty shell variable, exits with status 2. Use `:memory:` for an explicitly temporary database.

In Python, `build` and `compare` accept `grain="weekly"` or `grain="monthly"` and a positive integer `max_periods`. A limit of 1 keeps only the signup period. Both functions validate these settings before consuming the event stream, even for an empty snapshot.

New paths use DuckDB when installed and SQLite otherwise. An existing SQLite database keeps using SQLite regardless of its filename. An empty file starts a SQLite database. A failed DuckDB connection never triggers a retry with SQLite.

The `runs` table can list `run_hash`, `grain`, `users`, `events` and `summary` in any order. Additional columns must allow nulls or supply defaults. Multiple snapshots of the same input share a hash, so keep `run_hash` non-unique. SQLite inserts abort on constraint conflicts even if the table specifies `REPLACE` or `IGNORE`.

If the store cannot be opened or written, `analyze` exits with status 2 and prints no report or success receipt. Cohortgrid leaves historical rows as recorded.

## Compare two observation dates

[Open the sample comparison](https://mekala27-45.github.io/cohortgrid/changes.html)

Week 1 retention rose from 71 of 94 users on February 1 to 87 of 112 on February 12.
All **+2.15 percentage points** came from the January 26 cohort completing Week 1.
Sixteen of its 18 users returned. The earlier cohorts kept the same counts.

```bash
PYTHONPATH=src python -m cohortgrid compare --demo --before 2026-02-01 --after 2026-02-12 --format html > changes.html
PYTHONPATH=src python -m cohortgrid compare examples/events.csv --before 2026-01-18 --after 2026-02-01 --format json
```

Supply one event file or use `--demo` for the full dashboard sample.
Both dates are inclusive. The command rebuilds each snapshot independently.
It compares up to 12 periods, weekly by default or monthly with `--grain monthly`.
The sample ends on February 12, 2026. With `--demo`, use an `--after` date
on or before that day. For your own file, choose dates covered by the source.
An event log alone cannot tell a quiet period from a gap in collection.
Markdown is the default output. The offline HTML and JSON reports also use
only aggregate counts and cohort dates.

Each period separates newly completed cohorts from revisions to earlier cohorts.
A later signup can move a user previously grouped by first activity. An earlier
cohort can even disappear. A flat overall rate can hide offsetting changes.
If either date lacks eligible users, the JSON rate for that date and the
percentage-point changes are `null`. A completed period with no returns has rate zero.

Expand **Which cohorts changed?** to see each cohort's counts on both dates
and its contribution to the overall change. For example, suppose one of two
eligible users returned. Two more cohorts then complete the period, one with
one return out of one user and one with zero out of one. The overall rate
stays at 50% (2/4), but the two contributions are +12.50 and −12.50 points.

In JSON, each period's `cohort_changes` lists only changed cohorts, ordered
by date. Each row supplies `before` and `after` counts and rates, a
`contribution_pp`, and a `kind` of `new`, `revised` or `removed`. A removed
cohort has no eligible users on the later date. Its rate is `null`.

For each cohort or group, the contribution in percentage points is
`100 × (change in returning users − earlier rate × change in eligible users) / later eligible users`.
The earlier rate is a fraction. The contributions add to the change in the
pooled rate before rounding. This describes a change in the observed counts.
It cannot distinguish delayed ingestion from activity using only event dates.

### Keep a comparison history

For a weekly job, pass the last date covered by your event feed as `--after`.
Use `--lookback-days 7` to compare that date with the same weekday one week
earlier. For example, February 12 gives February 5 as the earlier cutoff.
Both snapshots include their cutoff day. The lookback uses calendar days
even with `--grain monthly`. Choose either `--before` or `--lookback-days`.

```bash
PYTHONPATH=src python -m cohortgrid compare --demo --after 2026-02-12 --lookback-days 7 --store runs.duckdb --format html > weekly-change.html
```

Each successful `--store` call appends one row to `comparisons`, including
reruns and dates with no completed periods. The `runs` table still holds
individual analyses. The receipt on standard error identifies the same
normalized input as `analyze`, including events after the cutoff. Only
events through each cutoff affect that snapshot.

```sql
SELECT before_date, after_date, grain, recorded_at, run_hash, summary
FROM comparisons
ORDER BY recorded_at DESC
LIMIT 5
```

`recorded_at` is the UTC time of the save. The `summary` column contains
the aggregate JSON report, including cohort dates and counts, regardless
of the output format. User IDs, segment names and file paths stay out of
the table. A failed write exits with code 2 and prints no report or receipt.
Your scheduler supplies the cutoff and decides when to run the command.

## Confidence intervals

Use `--intervals` with `demo` or `analyze` to see the counts behind each estimate.

```bash
PYTHONPATH=src python -m cohortgrid demo --intervals
PYTHONPATH=src python -m cohortgrid analyze examples/events.csv --intervals --format json
```

The sample has 87 returning users out of 112 eligible in Week 1. The estimate is 77.7%, with a 95% Wilson interval of 69.1% to 84.4%. The other 24 users have not completed Week 1. Weighted and segment estimates pool counts from completed periods. A completed period with no returns has an interval starting at zero. An unfinished period has no interval.

Markdown adds a table. The HTML report plots weighted rates and lets you expand each segment or cohort. JSON adds an `intervals` object with `cohorts`, `weighted` and `segments` keyed by period within each group. For example, `intervals.weighted["1"]` contains integer `retained` and `eligible` counts and fractional `lower` and `upper` bounds. Omitting the flag keeps the existing export format. Stored run summaries stay the same.

If two segment names would look identical after whitespace collapses, the Markdown and HTML interval reports show quoted labels with visible escapes. For example, `"Team North"` and `"Team\nNorth"` identify separate groups. JSON keeps the original segment keys.

Each interval describes one proportion under the dashboard's binomial assumptions. Comparing the bounds alone cannot establish that one plan improves retention.

## Save a report for offline review

```bash
PYTHONPATH=src python -m cohortgrid demo --format html --intervals > weekly.html
PYTHONPATH=src python -m cohortgrid analyze examples/events.csv --grain weekly --observation-end 2026-02-12 --format html --intervals > snapshot.html
```

Open the saved file in a browser. The report contains its own styles, needs no JavaScript and makes no network requests. The dot shows the rate and the bar spans the 95% Wilson interval on a common scale from 0% to 100%. Narrow screens show the same values as text. Expand a cohort to see its open periods alongside the completed ones.

The report contains aggregate counts and the segment labels you supplied. Check the labels and small groups before sharing it. The command does not include individual event rows or user IDs.

## Input format

Use the CSV header `user_id,date,event_type,segment` or supply a JSON list of objects.
A JSON object with an `events` list also works. Segment and event type are optional.

- CSV files can use UTF-8 with or without a byte order mark. Quote fields that contain commas or newlines and double any quote inside a quoted field. Duplicate column names, extra fields beyond the header and unterminated quotes stop the import.
- Each user ID must be a nonblank string or a finite number. Numeric `0` and text `"0"` refer to the same user. A JSON null is invalid.
- The JSON reader preserves distinct decimal labels before removing duplicates. For example, `9007199254740992.0` and `9007199254740993.0` identify two users. Equivalent decimals such as `1.50` and `1.5` share a label. Quote IDs when the original spelling matters or when another program might round them before export.
- JSON keys must be unique within each object, including the outer `events` wrapper.
- Use text or a finite number for `segment` and `event_type`. Missing, null or blank fields default to segment `all` and event type `active`. Zero stays `"0"`. Objects, arrays and booleans are rejected before their contents can appear as labels.
- Supply an ISO date or timestamp. Cohortgrid keeps the calendar date in the original offset. Offset minutes and seconds must each be below 60. An offset such as `+00:90` stops the import.
- Invalid rows stop the analysis before it writes a report or opens the run store. The CLI prints up to ten row errors on standard error and exits with code 2.

## Reading churn flags

Flags apply to cohorts of at least five users. A drop of 25 percentage points or more between consecutive mature periods triggers `sharp_drop`. In a cohort of 12, a change from eight active users to five qualifies exactly. The comparison uses counts before rounding. A `low_retention` flag means the latest mature period is P2 or later and fewer than 15% of the cohort were active.

## Architecture

- `ingest.py` validates rows, parses dates, and removes exact duplicates.
- `cohorts.py` assigns cohorts, builds the matrix, applies censoring, computes weighted and segment retention, and raises churn flags.
- `period_changes.py` compares two cohort ages with `compare_periods(report, baseline, target)` and exports changes, transition counts and paired bounds for completed periods.
- `store.py` records hash only run history in DuckDB with sqlite fallback.
- `export.py` renders Markdown, HTML, and JSON from one report model.
- `evaluate.py` checks labeled cases with hand worked expected values.
- `sample.py` builds deterministic sample data for the demo and tests.
- `compare.py` attributes changes in completed periods to new and revised cohorts.
- `cli.py` exposes demo, analyze, compare, and evaluate commands.

## Design decisions

- A cell is mature only when its full period ends on or before the observation end.
- Immature cells carry no rate. Showing a partial rate would bias recent cohorts downward.
- Weighted retention weights by cohort size, so small cohorts do not dominate the curve.
- Segment comes from the first observed day. If signup and other activity fall on that day, signup takes priority. Ties within the same priority use the first segment name in case-sensitive alphabetical order. Timestamps are reduced to dates, so this rule makes reports reproducible without inferring the order of events within a day.
- Run history stores a SHA-256 input hash and aggregates only. Reordering the same events leaves the hash unchanged. Fields containing a pipe (`|`) or a line feed keep their boundaries in new receipts. Older receipts for those inputs, unsorted events or same-day ties may differ. Existing history is untouched.

## Limits

- Retention means any activity in the period. Revenue retention and resurrection analysis are out of scope.
- One segment per user. Segment changes over time are not modeled.
- Flags are descriptive thresholds, not statistical significance tests.
- Time zones are date based. Event timestamps are reduced to dates.

## Roadmap

- Revenue and expansion retention beside user retention.
- Schedule recurring comparisons when a new batch completes.

## License

MIT. See LICENSE.
