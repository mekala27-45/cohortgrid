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
        return { index, from, to, status, retained, rate: retained === null ? null : retained / size };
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

  const api = { snapshot, addDays, interval, csv };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else window.CohortReplay = api;
})();
