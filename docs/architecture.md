# Architecture

Events flow through validation and dedupe into cohort assignment. Each user joins the cohort of the signup event when present, otherwise the first observed activity. Activity is bucketed into period indexes relative to the cohort start. A cell is mature when the full period ends on or before the observation end. Immature cells stay visible in the matrix with no rate and stay out of weighted retention and segment curves.

Weighted retention sums retained users over cohort sizes for mature cells at each period index. Segment curves repeat the same calculation inside each segment. Churn flags mark sharp period to period drops and low mature retention for cohorts with at least five users.

The run store keeps a SHA-256 hash of normalized input plus aggregate metrics in DuckDB, with sqlite fallback when DuckDB is unavailable. Raw user ids never persist.
