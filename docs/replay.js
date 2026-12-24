/* UTC calendar arithmetic keeps the displayed day independent of local time. */
(function () {
  "use strict";

  const day = iso => new Date(iso + "T00:00:00Z");
  const isoDay = date => date.toISOString().slice(0, 10);

  function addDays(iso, n) {
    const d = day(iso);
    d.setUTCDate(d.getUTCDate() + n);
    return isoDay(d);
  }

  function boundary(start, grain, i) {
    if (grain === "weekly") return addDays(start, 7 * i);
    const d = day(start);
    d.setUTCMonth(d.getUTCMonth() + i, 1);
    return isoDay(d);
  }

  function snapshot(data, grain, segment, cutoff) {
    if (!["weekly", "monthly"].includes(grain) || !["all", "free", "pro"].includes(segment)) {
      throw new RangeError("Unknown view");
    }
    if (cutoff < data.start || cutoff > data.end || isoDay(day(cutoff)) !== cutoff) {
      throw new RangeError("Select a date within the sample");
    }

    const width = grain === "weekly" ? 6 : 2;
    const totals = Array.from({ length: width }, (_, index) => ({
      index, eligible: 0, retained: 0, cohorts: 0, rate: null
    }));
    const rows = [];
    let users = 0;
    for (const source of data.grids[grain][segment]) {
      const { start, counts } = source;
      const next = boundary(start, grain, 1);
      // A monthly cohort can still be enrolling new users on the selected day.
      const size = data.signups
        .filter(s => s.day >= start && s.day < next && s.day <= cutoff &&
          (segment === "all" || segment === s.segment))
        .reduce((sum, s) => sum + s.users, 0);
      if (!size) continue;
      users += size;
      const cells = totals.map((total, index) => {
        const from = boundary(start, grain, index);
        const to = addDays(boundary(start, grain, index + 1), -1);
        const status = cutoff < from ? "future" : cutoff < to ? "open" : "complete";
        const retained = status === "complete" ? counts[index] : null;
        if (status === "complete") {
          if (!Number.isInteger(retained) || retained < 0 || retained > size || size !== source.size) {
            throw new Error("Invalid aggregate for " + start);
          }
          total.retained += retained;
          total.eligible += size;
          total.cohorts++;
          total.rate = total.retained / total.eligible;
        }
        const overlap = status === "complete" && index ? source.overlaps?.[index] : undefined;
        return { index, from, to, status, retained, overlap,
          rate: retained === null ? null : retained / size };
      });
      rows.push({ start, size, cells });
    }
    return { rows, totals, users };
  }

  // Two-sided 95% Wilson score interval for a single binomial proportion.
  function interval(k, n) {
    if (!n) return null;
    const z = 1.959963984540054;
    const p = k / n;
    const center = k + z * z / 2;
    const half = z * Math.sqrt(n * p * (1 - p) + z * z / 4);
    return [Math.max(0, (center - half) / (n + z * z)),
      Math.min(1, (center + half) / (n + z * z))];
  }

  // All fields come from the fixed sample, validated view names and ISO dates.
  function csv(data, grain, segment, cutoff) {
    const { rows, totals } = snapshot(data, grain, segment, cutoff);
    const lines = [
      "cutoff,grain,segment,cohort,cohort_size,period,from,to,status,retained,eligible,rate"
    ];
    const append = fields => lines.push([cutoff, grain, segment, ...fields].join(","));
    for (const row of rows) {
      for (const c of row.cells) {
        append([row.start, row.size, c.index, c.from, c.to, c.status,
          c.retained, c.rate === null ? null : row.size, c.rate]);
      }
    }
    for (const t of totals) {
      append(["weighted", null, t.index, null, null, t.eligible ? "complete" : "unavailable",
        t.eligible ? t.retained : null, t.eligible, t.rate]);
    }
    return lines.join("\r\n") + "\r\n";
  }

  // A cohort that completed the later period has also completed the earlier one.
  // Subtract counts before division to keep exact drops consistent with paired counts.
  function comparePeriods(view, baseline, target) {
    if (!Number.isInteger(baseline) || !Number.isInteger(target) || baseline < 0 || baseline >= target) {
      throw new RangeError("Select an earlier baseline and a later target");
    }
    const later = view.totals[target];
    if (!later?.eligible) return null;
    const earlier = view.totals[baseline];
    const matched = view.rows.filter(row => row.cells[target].status === "complete");
    const previous = matched.reduce((sum, row) => sum + row.cells[baseline].retained, 0);
    const changeFromBaseline = retained =>
      (retained * earlier.eligible - earlier.retained * later.eligible) /
      (later.eligible * earlier.eligible);
    return {
      baseline, target,
      baseline_eligible: earlier.eligible, baseline_retained: earlier.retained,
      matched_eligible: later.eligible, matched_baseline_retained: previous,
      target_retained: later.retained, matched_cohorts: matched.length,
      weighted_change: changeFromBaseline(later.retained),
      mix_change: changeFromBaseline(previous),
      within_change: (later.retained - previous) / later.eligible
    };
  }

  // The two marginal counts alone cannot tell us which users were active twice.
  function periodTransitions(view, baseline, target) {
    const pair = comparePeriods(view, baseline, target);
    if (!pair) return null;
    let both = 0;
    for (const row of view.rows) {
      const later = row.cells[target];
      if (later.status !== "complete") continue;
      const earlier = row.cells[baseline].retained;
      const count = later.overlap?.[baseline];
      if (!Number.isInteger(count) || count < Math.max(0, earlier + later.retained - row.size) ||
          count > Math.min(earlier, later.retained)) {
        throw new Error("Invalid activity overlap for " + row.start);
      }
      both += count;
    }
    const earlier_only = pair.matched_baseline_retained - both;
    const later_only = pair.target_retained - both;
    return {
      baseline, target, matched_eligible: pair.matched_eligible, both, earlier_only, later_only,
      neither: pair.matched_eligible - both - earlier_only - later_only
    };
  }

  // Match intervals.py. Each of four one-sided bounds gets 1.25% error.
  function changeBounds(count, n) {
    const budget = Math.log(4 / (1 - 0.95)) / n;
    if (count === 0) return [0, -Math.expm1(-budget)];
    if (count === n) return [1 + Math.expm1(-budget), 1];
    const p = count / n;
    function endpoint(outside) {
      let inside = p;
      for (let i = 0; i < 60; i++) {
        const q = (inside + outside) / 2;
        if (q === inside || q === outside) break;
        const divergence = p * Math.log1p((p - q) / q) +
          (1 - p) * Math.log1p((q - p) / (1 - q));
        if (divergence > budget) outside = q;
        else inside = q;
      }
      return outside;
    }
    return [endpoint(0), endpoint(1)];
  }

  function pairedChange(view, baseline, target) {
    const counts = periodTransitions(view, baseline, target);
    if (!counts) return null;
    const { earlier_only: lost, later_only: gained, matched_eligible: n } = counts;
    const [lostLow, lostHigh] = changeBounds(lost, n);
    const [gainedLow, gainedHigh] = changeBounds(gained, n);
    return { ...counts, within_change: (gained - lost) / n,
      lower_95: gainedLow - lostHigh, upper_95: gainedHigh - lostLow };
  }

  function pairsCsv(data, grain, segment, cutoff, compare, columns) {
    const current = snapshot(data, grain, segment, cutoff);
    const lines = [["cutoff", "grain", ...columns].join(",")];
    for (const { index } of current.totals) {
      for (let earlier = 0; earlier < index; earlier++) {
        const change = compare(current, earlier, index);
        if (change) lines.push([cutoff, grain, ...columns.map(key => change[key])].join(","));
      }
    }
    return lines.join("\r\n") + "\r\n";
  }

  // Downloads follow the column order of the corresponding Python exports.
  function changesCsv(data, grain, segment, cutoff) {
    return pairsCsv(data, grain, segment, cutoff, comparePeriods, [
      "baseline", "target", "baseline_eligible", "baseline_retained", "matched_eligible",
      "matched_baseline_retained", "target_retained", "matched_cohorts",
      "weighted_change", "mix_change", "within_change"
    ]);
  }

  const countColumns = [
    "baseline", "target", "matched_eligible", "both", "earlier_only", "later_only", "neither"
  ];

  function transitionsCsv(data, grain, segment, cutoff) {
    return pairsCsv(data, grain, segment, cutoff, periodTransitions, countColumns);
  }

  function pairedCsv(data, grain, segment, cutoff) {
    return pairsCsv(data, grain, segment, cutoff, pairedChange, [
      ...countColumns, "within_change", "lower_95", "upper_95"
    ]);
  }

  const api = { snapshot, addDays, interval, csv, comparePeriods, changesCsv,
    periodTransitions, transitionsCsv, pairedChange, pairedCsv };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else window.CohortReplay = api;
})();
