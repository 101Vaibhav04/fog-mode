/* "How it compares": scoreboard vs a naive alerter, calibration, and cost per journey. */
"use strict";

const API = (window.FOGMODE_API || "") + "/api";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmt = (v, suffix = "") => (v == null ? "–" : `${v}${suffix}`);

async function load() {
  $("random-note").textContent = "Simulating… (a few seconds the first time)";
  const sb = await (await fetch(`${API}/scoreboard`)).json();
  renderScenarios(sb.scenarios);
  renderTiles(sb.random, sb.definitions);
  renderCalibration(sb.calibration);
  renderForecast(sb.forecast_effect);
  renderReal(await (await fetch(`${API}/outcomes?mode=live`)).json().catch(() => null));
  try {
    const cost = await fetch(`${API}/cost`);
    if (cost.ok) renderCost(await cost.json());
  } catch (_) { /* cost panel is optional */ }
}

function renderScenarios(rows) {
  const cell = (r, other, key, better) => {
    const v = r[key], o = other[key];
    const win = v != null && o != null && v !== o && (better === "lower" ? v < o : v > o);
    return `<td class="${win ? "win" : ""}">${fmt(v, key === "lead_min" ? " min" : "")}</td>`;
  };
  $("scenario-table").innerHTML = `
    <thead><tr><th>Scenario</th><th>Outcome</th><th>Rule</th><th>Messages</th><th>Flip-flops</th><th>Warning</th><th>Verdict</th></tr></thead>
    <tbody>${rows.map((s) => ["naive", "fogmode"].map((pol, i) => {
      const r = s[pol], o = s[pol === "naive" ? "fogmode" : "naive"];
      return `<tr class="${i ? "fm-row" : "naive-row"}">
        ${i ? "" : `<td rowspan="2"><strong>${esc(s.title)}</strong></td><td rowspan="2">${s.missed ? "missed" : "made it"}</td>`}
        <td>${pol === "naive" ? "Naive rule" : "<strong>Fog Mode</strong>"}</td>
        ${cell(r, o, "messages", "lower")}${cell(r, o, "flip_flops", "lower")}
        <td>${r.lead_min == null ? (s.missed ? "<span class='bad'>none ✕</span>" : "–") : `${r.lead_min} min`}</td>
        <td>${verdict(s, r)}</td></tr>`;
    }).join("")).join("")}</tbody>`;
}

function verdict(s, r) {
  if (s.missed && !r.warned) return "<span class='bad'>✕ no useful warning</span>";
  if (!s.missed && r.false_alarm) return "<span class='warnish'>⚠ false alarm</span>";
  if (r.flip_flops) return `<span class='warnish'>⚠ changed its mind ${r.flip_flops}×</span>`;
  return s.missed ? "<span class='good'>✓ warned in time</span>" : "<span class='good'>✓ stayed quiet</span>";
}

function renderTiles(rand, defs) {
  $("random-title").textContent = `${rand.nights} random fog nights`;
  $("random-note").textContent = `${rand.fogmode.missed_trips} of ${rand.nights} connections were missed · seed ${rand.seed}`;
  const tiles = [
    ["warned_in_time_pct", "Missed connections warned in time", "%", "higher"],
    ["false_alarm_pct", "False alarms", "%", "lower"],
    ["flip_flops_per_trip", "Flip-flops per trip", "", "lower"],
    ["messages_per_trip", "Messages per trip", "", "lower"],
    ["median_lead_min", "Median warning before departure", " min", "higher"],
  ];
  $("tiles").innerHTML = tiles.map(([k, label, unit, better]) => {
    const f = rand.fogmode[k], n = rand.naive[k];
    const win = f != null && n != null && f !== n && (better === "lower" ? f < n : f > n);
    return `<div class="tile" title="${esc(defs[k] || "")}">
      <div class="tile-label">${esc(label)}</div>
      <div class="tile-main">${fmt(f, unit)} <span class="tile-tag ${win ? "good" : ""}">${win ? "✓ better" : f === n ? "same" : "naive ahead"}</span></div>
      <div class="tile-sub">Fog Mode · naive rule: ${fmt(n, unit)}</div>
    </div>`;
  }).join("");
  $("definitions").textContent = "Hover a tile for its definition.";
}

function renderForecast(fe) {
  if (!fe) return;
  const rows = [
    ["Brier score (lower is better)", "brier", ""],
    ["False alarms", "false_alarm_pct", "%"],
    ["Missed connections warned in time", "warned_in_time_pct", "%"],
    ["Messages per trip", "messages_per_trip", ""],
  ];
  $("forecast-table").innerHTML = `<thead><tr><th></th><th>Without forecast</th><th>With fog forecast</th></tr></thead><tbody>${
    rows.map(([label, k, u]) => `<tr><td>${esc(label)}</td><td>${fmt(fe.without[k], u)}</td><td><strong>${fmt(fe.with[k], u)}</strong></td></tr>`).join("")
  }</tbody>`;
  $("forecast-card").hidden = false;
}

function renderCalibration(cal) {
  $("cal-summary").textContent = `${cal.predictions.toLocaleString()} predictions · average gap ${cal.mean_abs_gap_pct} points · Brier ${cal.brier} vs ${cal.brier_baseline} for always guessing the average (${cal.skill_pct}% better)`;
  $("cal-table").innerHTML = `<thead><tr><th>Fog Mode said</th><th>Predictions</th><th>Avg said</th><th>Really missed</th></tr></thead>
    <tbody>${cal.bins.map((b) => `<tr><td>${esc(b.bin)}</td><td>${b.count}</td><td>${fmt(b.predicted_pct, "%")}</td><td>${fmt(b.observed_pct, "%")}</td></tr>`).join("")}</tbody>`;

  const el = $("cal-chart");
  const W = 360, H = 320, m = { l: 44, r: 14, t: 14, b: 40 };
  const x = (v) => m.l + (v / 100) * (W - m.l - m.r);
  const y = (v) => m.t + (1 - v / 100) * (H - m.t - m.b);
  const pts = cal.bins.filter((b) => b.count);
  const ticks = [0, 25, 50, 75, 100];
  el.innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Calibration: predicted vs observed miss rate" style="height:${H}px">
    <g class="grid">${ticks.map((t) => `<line x1="${m.l}" x2="${W - m.r}" y1="${y(t)}" y2="${y(t)}"/>`).join("")}</g>
    <g class="axis">
      ${ticks.map((t) => `<text x="${m.l - 6}" y="${y(t) + 4}" text-anchor="end">${t}%</text>`).join("")}
      ${ticks.map((t) => `<text x="${x(t)}" y="${H - m.b + 16}" text-anchor="middle">${t}%</text>`).join("")}
      <text x="${(m.l + W - m.r) / 2}" y="${H - 4}" text-anchor="middle">Fog Mode said</text>
      <text x="12" y="${(m.t + H - m.b) / 2}" text-anchor="middle" transform="rotate(-90 12 ${(m.t + H - m.b) / 2})">Really missed</text>
    </g>
    <g class="ref"><line x1="${x(0)}" y1="${y(0)}" x2="${x(100)}" y2="${y(100)}"/></g>
    <path class="series" d="${pts.map((b, i) => `${i ? "L" : "M"}${x(b.predicted_pct)},${y(b.observed_pct)}`).join("")}"/>
    ${pts.map((b, i) => `<circle class="cal-dot" data-i="${i}" cx="${x(b.predicted_pct)}" cy="${y(b.observed_pct)}" r="5"/>
      <circle class="cal-hit" data-i="${i}" cx="${x(b.predicted_pct)}" cy="${y(b.observed_pct)}" r="14" fill="transparent"/>`).join("")}
  </svg>`;
  const tip = $("tooltip");
  el.querySelectorAll(".cal-hit").forEach((c) => {
    c.addEventListener("mousemove", (ev) => {
      const b = pts[Number(c.dataset.i)];
      tip.hidden = false;
      tip.innerHTML = `<div>Said <strong>${esc(b.bin)}</strong> (avg ${b.predicted_pct}%)</div><div>Really missed <strong>${b.observed_pct}%</strong></div><div class="muted">${b.count.toLocaleString()} predictions</div>`;
      tip.style.left = `${ev.clientX + 14}px`; tip.style.top = `${ev.clientY + 14}px`;
    });
    c.addEventListener("mouseleave", () => { tip.hidden = true; });
  });
}

function renderReal(r) {
  if (!r) { $("real-summary").textContent = "Not available right now."; return; }
  const plural = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;
  $("real-summary").textContent = `${plural(r.answers, "answer")} so far · ${plural(r.missed, "missed connection")}`;
  if (!r.scored) {
    $("real-body").innerHTML = `<p class="notice">No real answers yet. The chart above is from simulated nights; this section fills in as travellers answer.</p>`;
    return;
  }
  const few = r.scored < 30;
  $("real-body").innerHTML = `
    <div class="table-scroll"><table class="table">
      <thead><tr><th>Fog Mode said, 1 h before</th><th>Journeys</th><th>Avg said</th><th>Really missed</th></tr></thead>
      <tbody>${r.bins.map((b) => `<tr><td>${esc(b.bin)}</td><td>${b.count}</td><td>${fmt(b.predicted_pct, "%")}</td><td>${fmt(b.observed_pct, "%")}</td></tr>`).join("")}</tbody>
    </table></div>
    <p class="muted small">Brier score ${r.brier} vs ${r.brier_baseline} for always guessing the average (lower is better).${few ? ` Only ${r.scored} scored ${r.scored === 1 ? "journey" : "journeys"}: too few to judge yet.` : ""}</p>`;
}

function renderCost(c) {
  $("cost-card").hidden = false;
  $("cost-note").textContent = c.note || "";
  const rows = c.items || [];
  $("cost").innerHTML = `
    <div class="tiles">${(c.headline || []).map((h) => `<div class="tile"><div class="tile-label">${esc(h.label)}</div><div class="tile-main">${esc(h.value)}</div><div class="tile-sub">${esc(h.sub || "")}</div></div>`).join("")}</div>
    <div class="table-scroll"><table class="table">
      <thead><tr><th>Service</th><th>What counts</th><th>Per journey</th><th>Assumed price</th><th>Cost (USD)</th></tr></thead>
      <tbody>${rows.map((r) => `<tr><td>${esc(r.service)}</td><td>${esc(r.unit)}</td><td>${esc(r.count)}</td><td>${esc(r.price)}</td><td>${esc(r.cost_usd)}</td></tr>`).join("")}</tbody>
    </table></div>
    <p class="muted small">${esc(c.assumptions || "")}</p>`;
}

load().catch((err) => {
  document.querySelector("main").insertAdjacentHTML("afterbegin", `<p class="form-error">Could not load the scoreboard: ${esc(err.message)}</p>`);
});

// Help menu in the header: close it when clicking elsewhere or pressing Escape.
document.addEventListener("click", (e) => {
  const m = document.getElementById("help-menu");
  if (m && m.open && !m.contains(e.target)) m.open = false;
});
document.addEventListener("keydown", (e) => {
  const m = document.getElementById("help-menu");
  if (e.key === "Escape" && m && m.open) { m.open = false; m.querySelector("summary").focus(); }
});
