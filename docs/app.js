"use strict";

const data = window.COHORT_DATA;
const { snapshot, interval, csv, addDays, comparePeriods, changesCsv,
  pairedChange, pairedCsv, transitionsCsv } = window.CohortReplay;
const get = id => document.getElementById(id);
const slider = get("cutoff");
const grid = get("grid");
const labels = { all: "All users", free: "Free", pro: "Pro" };
const format = (iso, options = { month: "short", day: "numeric" }) =>
  new Date(iso + "T00:00:00Z").toLocaleDateString("en-US", { timeZone: "UTC", ...options });
const percent = rate => rate === null ? "N/A" : (rate * 100).toFixed(1).replace(/\.0$/, "") + "%";
const plural = (n, word) => n + " " + word + (n === 1 ? "" : "s");
let grain = "weekly";
let segment = "all";
let cutoff = data.end;
let selected = { start: "weighted", index: 1 };
let baseline = 0;
let view;

const period = i => (grain === "weekly" ? "Week " : "Month ") + i;
const cohort = iso => grain === "weekly" ? format(iso) : format(iso, { month: "long" });
const range = c => format(c.from) + " to " + format(c.to);

function cellButton(row, cell) {
  const weighted = !row;
  const start = weighted ? "weighted" : row.start;
  const name = weighted ? "Weighted" : cohort(start);
  const status = weighted ? (cell.eligible ? "complete" : "unavailable") : cell.status;
  const label = { open: "In progress", future: "Future", unavailable: "No eligible users" }[status]
    || percent(cell.rate);
  const body = { open: "Open", future: "·", unavailable: "N/A" }[status] || label;
  const shade = cell.rate === null ? 97 : 97 - 66 * cell.rate ** 1.18;
  const style = !weighted && status === "complete"
    ? '--shade:hsl(263 50% ' + shade + '%);--label:' + (shade < 59 ? 'white' : '#211238') : '';
  return `<td><button data-start="${start}" data-index="${cell.index}" class="${status}"
    aria-label="${name} ${period(cell.index)}, ${label}" style="${style}">${body}</button></td>`;
}

function renderGrid() {
  const headings = view.totals.map(t => '<th scope="col">' + period(t.index) + '</th>').join("");
  const rows = view.rows.map(row => `<tr><th scope="row">${cohort(row.start)}</th><td>${row.size}</td>
    ${row.cells.map(c => cellButton(row, c)).join("")}</tr>`).join("");
  const empty = `<tr><td class="empty" colspan="${2 + view.totals.length}">No ${labels[segment]} signups by ${format(cutoff)}. Move the date forward.</td></tr>`;
  grid.className = grain;
  grid.innerHTML = `<caption>${labels[segment]} retention through ${format(cutoff)}</caption>
    <thead><tr><th scope="col">Signup</th><th scope="col">Size</th>${headings}</tr></thead>
    <tbody>${rows || empty}</tbody>
    <tfoot><tr><th scope="row">Weighted</th><td aria-label="Varies by period"></td>
    ${view.totals.map(t => cellButton(null, t)).join("")}</tr></tfoot>`;
}

function renderDetail() {
  const { start, index } = selected;
  grid.querySelectorAll("button").forEach(b => {
    const active = b.dataset.start === start && +b.dataset.index === index;
    b.setAttribute("aria-pressed", active);
    b.tabIndex = active ? 0 : -1;
  });
  const row = view.rows.find(r => r.start === start);
  const total = view.totals[index];
  const cell = row ? row.cells[index] : total;
  const n = row ? row.size : total.eligible;
  const name = row ? cohort(start) + " cohort" : "Weighted retention";
  let left = `<div class="eyebrow">${labels[segment]} · ${period(index)}</div><h2>${name}</h2>`;
  let right;
  if (cell.rate === null) {
    const future = cell.status === "future";
    const state = !row ? "No rate yet" : future ? "Upcoming" : "In progress";
    left += `<div class="value wait">${state}</div>`;
    const next = view.rows.map(r => r.cells[index]).find(c => c.status !== "complete");
    const end = row ? cell.to : next?.to;
    right = row
      ? `<strong>${range(cell)}</strong><p>This period ${future ? "starts on " + format(cell.from) : "is still open"}. It counts toward weighted retention once it closes on ${format(end)}.</p>`
      : "<strong>No completed cohorts</strong><p>Only full periods count. An empty rate does not mean zero retention.</p>";
    if (end && end > data.end) right += "<p>The sample ends before that period closes.</p>";
    else if (!row && end) right += "<p>The first result appears on " + format(end) + ".</p>";
  } else {
    const k = cell.retained;
    const [lo, hi] = interval(k, n);
    const action = index === 0 ? "were active in their signup period" : "returned";
    left += `<div class="value">${percent(cell.rate)}</div>
      <strong>${k} of ${n} users ${action}</strong>`;
    left += row ? "<p>" + range(cell) + "</p>" : "<p>Across " + plural(total.cohorts, "completed cohort") + "</p>";
    right = `<div class="range"><strong>95% Wilson interval</strong>
      <div class="track" aria-hidden="true">
        <div style="left:${lo * 100}%;width:${(hi - lo) * 100}%"></div>
        <i style="left:${cell.rate * 100}%"></i>
      </div>
      <strong>${percent(lo)} to ${percent(hi)}</strong>
      <p>Assumes independent users with the same chance of activity.</p></div>`;
    if (row) {
      right += `<p>Weighted ${period(index).toLowerCase()} retention is ${percent(total.rate)} across ${total.eligible} users, including this cohort.</p>`;
    } else {
      const excluded = view.users - n;
      right += excluded
        ? `<p>${plural(excluded, "user")} excluded because their ${period(index).toLowerCase()} has not ended.</p>`
        : "<p>Every observed cohort has completed this period.</p>";
    }
  }
  get("detail").innerHTML = "<div>" + left + "</div><div>" + right + "</div>";
  renderChange();
}

function points(delta) {
  const amount = (delta * 100).toFixed(2);
  return (+amount > 0 ? "+" : "") + (+amount === 0 ? "0.00" : amount) + " pp";
}

function activityBreakdown(target) {
  const counts = pairedChange(view, baseline, target);
  const groups = [
    ["Both periods", counts.both, "both"],
    [period(baseline) + " only", counts.earlier_only, "earlier"],
    [period(target) + " only", counts.later_only, "later"],
    ["Neither period", counts.neither, "neither"]
  ];
  const segments = groups.map(([, n, type]) =>
    `<i class="${type}" style="width:${100 * n / counts.matched_eligible}%"></i>`);
  const labels = groups.map(([name, n, type]) =>
    `<div class="${type}"><dt>${name}</dt><dd>${n}</dd></div>`);
  return `<div class="activity">
    <div><h3>Activity across both periods</h3>
    <button id="export-transitions" aria-label="Download activity counts for all completed pairs as CSV">Transitions CSV ↓</button></div>
    <div class="activity-bar" aria-hidden="true">${segments.join("")}</div>
    <dl>${labels.join("")}</dl>
    <p>Each of the ${counts.matched_eligible} matched users counts once.
      Activity in one period alone does not establish permanent churn.</p>
    <div class="paired">
      <div>
        <h3>Change for the same users</h3>
        <strong>${points(counts.within_change)}</strong>
        <span>95% interval from ${points(counts.lower_95)} to ${points(counts.upper_95)}</span>
      </div>
      <button id="export-paired" aria-label="Download paired changes with 95% intervals as CSV">Paired CSV ↓</button>
      <p>These conservative bounds apply to one comparison chosen in advance.
        They assume independent users with the same probabilities for the four activity groups.</p>
    </div>
  </div>`;
}

function renderChange() {
  const target = selected.index;
  const choices = view.totals.map(t => `<option value="${t.index}">${period(t.index)}</option>`);
  get("target").innerHTML = choices.join("");
  get("target").value = target;
  get("baseline").innerHTML = target ? choices.slice(0, target).join("") : '<option>None</option>';
  get("baseline").disabled = !target;
  if (target) get("baseline").value = baseline;
  get("change-group").textContent = labels[segment] + " · Weighted across cohorts";
  get("export-changes").disabled = !view.totals[1].eligible;
  const box = get("change-body");
  const pair = target ? comparePeriods(view, baseline, target) : null;
  if (!pair) {
    box.textContent = !target
      ? "Signup is the first period. Select a later period to measure a change."
      : "No cohort has completed " + period(target) + " yet. Only completed periods can be compared.";
    return;
  }
  const bar = (name, count, size) => `
    <div class="rate-row">
      <span>${name}</span><span class="rate-track" aria-hidden="true"><i style="width:${100 * count / size}%"></i></span>
      <span>${count} / ${size}</span><strong>${percent(count / size)}</strong>
    </div>`;
  const removed = pair.baseline_eligible - pair.matched_eligible;
  const scope = removed
    ? plural(removed, "user") + " from the earlier total " + (removed === 1 ? "has" : "have") +
      " yet to finish " + period(target) + "."
    : "Both periods cover the same users.";
  box.innerHTML = `
    <div class="breakdown">
      <div class="steps">
        ${bar(period(baseline) + " · All eligible", pair.baseline_retained, pair.baseline_eligible)}
        ${bar(period(baseline) + " · Matched", pair.matched_baseline_retained, pair.matched_eligible)}
        ${bar(period(target) + " · Matched", pair.target_retained, pair.matched_eligible)}
        <p>${scope} The matched rows use the same ${plural(pair.matched_eligible, "user")} from
          ${plural(pair.matched_cohorts, "signup cohort")}.</p>
      </div>
      <div class="effects">
        <div>Weighted change <strong>${points(pair.weighted_change)}</strong></div>
        <div>Change in cohort mix <strong>${points(pair.mix_change)}</strong></div>
        <div>Within matched cohorts <strong>${points(pair.within_change)}</strong></div>
        <p>pp = percentage points. Values round independently.</p>
      </div>
    </div>
    ${activityBreakdown(target)}`;
  get("export-transitions").onclick = () =>
    download("cohortgrid-transitions", transitionsCsv(data, grain, segment, cutoff));
  get("export-paired").onclick = () =>
    download("cohortgrid-paired", pairedCsv(data, grain, segment, cutoff));
}

function renderComparison() {
  const series = [
    ["all", "#51328d", ""], ["free", "#ba421e", "8 5"], ["pro", "#147063", "2 5"]
  ].map(([plan, color, dash]) => ({
    plan, color, dash, ...snapshot(data, grain, plan, cutoff)
  }));
  const i = selected.index;
  const [, free, pro] = series.map(s => s.totals[i]);
  const describe = t => t.eligible ? percent(t.rate) + " (" + t.retained + "/" + t.eligible + ")" : "no rate yet";
  const eligibleStarts = s => s.rows.filter(r => r.cells[i].status === "complete").map(r => r.start);
  const proStarts = new Set(eligibleStarts(series[2]));
  const shared = eligibleStarts(series[1]).filter(start => proStarts.has(start)).length;
  let note = "Compare plans once each has a completed period.";
  if (free.eligible && pro.eligible) {
    const unit = grain === "weekly" ? "signup week" : "signup month";
    note = shared ? "The plans share " + plural(shared, unit) + "."
      : "The plans have no " + unit + "s in common.";
    note += " These rates alone cannot show the effect of a plan.";
  }
  get("comparison").textContent = period(i) + " across completed cohorts. Free " +
    describe(free) + " · Pro " + describe(pro) + ". " + note;

  if (!series[0].totals[0].eligible) {
    get("chart").innerHTML = "<p>The curves appear when the first signup period ends.</p>";
    return;
  }
  const count = view.totals.length;
  const width = Math.max(288, get("chart").clientWidth);
  const x = index => 44 + (width - 72) * index / (count - 1);
  const y = rate => 152 - 134 * rate;
  const ticks = [0, 0.5, 1].map(rate =>
    `<path d="M44 ${y(rate)}H${width - 22}" stroke="#dedbe2"/>
    <text x="36" y="${y(rate) + 4}" text-anchor="end">${percent(rate)}</text>`).join("");
  const axis = view.totals.map(t =>
    `<text text-anchor="middle" x="${x(t.index)}" y="175">${period(t.index).replace("Week ", "W").replace("Month ", "M")}</text>`).join("");
  const paths = series.map(({ totals, plan, color, dash }, j) => {
    const points = totals.filter(t => t.eligible);
    const line = points.map(t => x(t.index) + "," + y(t.rate)).join(" ");
    const dots = points.map(t => `<circle cx="${x(t.index)}" cy="${y(t.rate)}" r="${5.7 - j * 1.6}" fill="${color}">
      <title>${labels[plan]} · ${period(t.index)} · ${describe(t)}</title></circle>`).join("");
    return `<polyline points="${line}" stroke="${color}" stroke-dasharray="${dash || "none"}"
      fill="none" stroke-width="${segment === plan ? 3 : 2}" stroke-linecap="round"/>${dots}`;
  }).join("");
  const alt = series.map(s => labels[s.plan] + " " + s.totals.map(t =>
    period(t.index) + " " + percent(t.rate)).join(", ")).join(". ");
  get("chart").innerHTML = `<svg viewBox="0 0 ${width} 185" role="img" aria-label="${alt}" font-size="12" fill="#635c6f">
    ${ticks}<path d="M${x(i)} 10V152" stroke="#c34419" stroke-dasharray="3 4"/>${axis}${paths}</svg>`;
}

function render() {
  cutoff = addDays(data.start, +slider.value);
  view = snapshot(data, grain, segment, cutoff);
  if (!view.rows.some(r => r.start === selected.start)) selected.start = "weighted";
  const date = format(cutoff, { month: "short", day: "numeric", year: "numeric" });
  get("date").textContent = date;
  slider.setAttribute("aria-valuetext", date);
  get("prev").disabled = cutoff === data.start;
  get("next").disabled = cutoff === data.end;
  get("summary").textContent = plural(view.users, "user") + " · " + plural(view.rows.length, "cohort");
  document.querySelectorAll("[data-segment]").forEach(b => b.setAttribute("aria-pressed", b.dataset.segment === segment));
  document.querySelectorAll("[data-grain]").forEach(b => b.setAttribute("aria-pressed", b.dataset.grain === grain));
  get("method").textContent = "Synthetic sample · " + period(0) + " includes signup. Any activity counts. " +
    (grain === "weekly" ? "Weeks run Monday through Sunday." : "Months follow the calendar.");
  renderGrid();
  renderDetail();
  renderComparison();
}

get("first").textContent = format(data.start);
get("last").textContent = format(data.end);
slider.max = (Date.parse(data.end) - Date.parse(data.start)) / 86400000;
slider.value = slider.max;
slider.oninput = render;
get("prev").onclick = () => { slider.stepDown(); render(); };
get("next").onclick = () => { slider.stepUp(); render(); };
get("reset").onclick = () => {
  segment = "all";
  grain = "weekly";
  slider.value = slider.max;
  selected = { start: "weighted", index: 1 };
  baseline = 0;
  render();
  grid.parentElement.scrollLeft = 0;
};
document.querySelectorAll("[data-segment]").forEach(b => {
  b.onclick = () => { segment = b.dataset.segment; render(); };
});
document.querySelectorAll("[data-grain]").forEach(b => {
  b.onclick = () => {
    if (grain === b.dataset.grain) return;
    grain = b.dataset.grain;
    selected = { start: "weighted", index: grain === "monthly" ? 0 : 1 };
    baseline = 0;
    render();
    grid.parentElement.scrollLeft = 0;
  };
});
grid.onclick = event => {
  const button = event.target.closest("button");
  if (!button) return;
  const index = +button.dataset.index;
  if (index !== selected.index) baseline = Math.max(0, index - 1);
  selected = { start: button.dataset.start, index };
  renderDetail();
  renderComparison();
};
// The active cell is the table's single tab stop. Arrow keys move through
// the actual rows, including the weighted totals and the empty-plan view.
grid.onkeydown = event => {
  if (event.altKey || event.metaKey || event.ctrlKey || event.shiftKey) return;
  const button = event.target.closest("button");
  if (!button) return;
  const row = button.closest("tr");
  const rows = [...grid.rows].filter(r => r.querySelector("button"));
  const r = rows.indexOf(row);
  const c = +button.dataset.index;
  const last = view.totals.length - 1;
  const moves = {
    ArrowLeft: [r, c - 1], ArrowRight: [r, c + 1],
    ArrowUp: [r - 1, c], ArrowDown: [r + 1, c],
    Home: [r, 0], End: [r, last]
  };
  if (!Object.hasOwn(moves, event.key)) return;
  event.preventDefault();
  const [y, x] = moves[event.key];
  const next = rows[y]?.querySelector('[data-index="' + x + '"]');
  if (next) {
    next.click();
    next.focus();
    next.scrollIntoView({ block: "nearest", inline: "nearest" });
  }
};
get("baseline").onchange = event => {
  baseline = +event.target.value;
  renderChange();
};
get("target").onchange = event => {
  const index = +event.target.value;
  grid.querySelector(`[data-start="weighted"][data-index="${index}"]`).click();
};
function download(name, contents) {
  const blob = new Blob([contents], { type: "text/csv;charset=utf-8" });
  const link = document.createElement("a");
  link.download = [name, grain, segment, cutoff].join("-") + ".csv";
  link.href = URL.createObjectURL(blob);
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
get("export").onclick = () => download("cohortgrid", csv(data, grain, segment, cutoff));
get("export-changes").onclick = () => download("cohortgrid-changes", changesCsv(data, grain, segment, cutoff));
window.addEventListener("resize", renderComparison);
render();
