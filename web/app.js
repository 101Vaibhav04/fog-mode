/* Fog Mode web UI: plain JS, talks to /api (local dev server today, API Gateway later). */
"use strict";

const API = (window.FOGMODE_API || "") + "/api";
const $ = (id) => document.getElementById(id);
const state = { catalog: null, tripId: null, view: null, playTimer: null, liveTimer: null };

const STATE_LABEL = {
  ON_TRACK: "ON TRACK", WATCH: "WATCHING", AT_RISK: "AT RISK",
  LIKELY_MISSED: "LIKELY MISSED", MISSED: "MISSED", CONNECTED: "CONNECTED",
};
const STATE_ICON = { ON_TRACK: "✓", WATCH: "◐", AT_RISK: "⚠", LIKELY_MISSED: "✕", MISSED: "✕", CONNECTED: "✓" };
const KIND_STATE = { AT_RISK: "AT_RISK", LIKELY_MISSED: "LIKELY_MISSED", ALL_CLEAR: "ON_TRACK", MISSED: "MISSED", CONNECTED: "CONNECTED", SWITCHED: "ON_TRACK" };

// ---- helpers --------------------------------------------------------------------------------

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
const hhmm = (iso) => (iso ? iso.slice(11, 16) : "–");
const pct = (p) => (p == null ? "–" : `${Math.round(p * 100)}`);
const minsBetween = (a, b) => (new Date(b) - new Date(a)) / 60000;

async function api(path, opts = {}) {
  const res = await fetch(API + path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
    body: opts.body ? JSON.stringify(opts.body) : undefined,
  });
  const data = res.status === 204 ? null : await res.json();
  if (!res.ok) throw new Error((data && data.error) || `HTTP ${res.status}`);
  if (!opts.method || opts.method === "GET") showOffline(res.headers.get("X-Fogmode-Offline"));
  return data;
}

// ---- offline (a train in fog rarely has signal) ------------------------------------------------

function showOffline(savedAt) {
  const el = $("offline-banner");
  if (!el) return;
  el.hidden = !savedAt && navigator.onLine;
  if (!el.hidden) {
    const when = savedAt && !Number.isNaN(Date.parse(savedAt)) ? new Date(savedAt).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : null;
    el.textContent = `No connection. Showing the last update saved on this phone${when ? ` (${when})` : ""}. It refreshes when you're back online.`;
  }
}

window.addEventListener("offline", () => showOffline(null));
window.addEventListener("online", () => { showOffline(null); if (state.tripId) openTrip(state.tripId); });
if ("serviceWorker" in navigator) {
  window.addEventListener("load", () => navigator.serviceWorker.register("sw.js").catch(() => undefined));
}

function badge(st) {
  return `<span class="badge st-${esc(st)}"><span class="dot"></span><span aria-hidden="true">${STATE_ICON[st] || ""}</span>${esc(STATE_LABEL[st] || st)}</span>`;
}

// ---- trip form ------------------------------------------------------------------------------

async function init() {
  state.catalog = await api("/catalog");
  $("data-note").textContent = state.catalog.data_note;
  $("f-corridor").innerHTML = state.catalog.corridors
    .map((c, i) => `<option value="${i}">${esc(c.label)}</option>`).join("");
  $("f-scenario").innerHTML = state.catalog.scenarios
    .map((s) => `<option value="${esc(s.key)}">${esc(s.title)}</option>`).join("");
  $("f-scenario").value = "creeping_delay";
  const lko = state.catalog.corridors.findIndex((c) => c.via === "LKO");
  if (lko >= 0) $("f-corridor").value = String(lko); // default demo: overnight Delhi → Lucknow → Gorakhpur
  const tomorrow = new Date(Date.now() + 86400000);
  $("f-date").value = tomorrow.toISOString().slice(0, 10);

  $("f-corridor").addEventListener("change", loadLeg1);
  $("f-date").addEventListener("change", loadLeg1);
  $("f-leg1").addEventListener("change", loadLeg2);
  $("f-scenario").addEventListener("change", showScenarioDesc);
  document.querySelectorAll("input[name=mode]").forEach((r) => r.addEventListener("change", onModeChange));
  $("trip-form").addEventListener("submit", onCreate);
  $("delete-trip").addEventListener("click", onDelete);
  $("hero").addEventListener("click", onHeroClick);
  $("hero").addEventListener("change", onHeroChange);
  $("alternatives").addEventListener("click", onSwitchClick);

  showScenarioDesc();
  await loadLeg1("92411");
  await refreshList();
  const first = (await api("/trips"))[0];
  if (first) openTrip(first.trip_id);
}

function corridor() {
  return state.catalog.corridors[Number($("f-corridor").value)];
}

async function loadLeg1(preferred) {
  const c = corridor();
  const trains = await api(`/trains?from=${c.from}&via=${c.via}&date=${$("f-date").value}`);
  $("f-leg1").innerHTML = trains.map((t) =>
    `<option value="${esc(t.train_no)}">${esc(t.train_no)} ${esc(t.train_name)}: ${hhmm(t.sched_dep)} → ${hhmm(t.sched_arr)}</option>`
  ).join("");
  if (typeof preferred === "string" && trains.some((t) => t.train_no === preferred)) $("f-leg1").value = preferred;
  await loadLeg2(typeof preferred === "string" ? "93505" : null);
}

async function loadLeg2(preferred) {
  const c = corridor();
  const leg1 = $("f-leg1").value;
  if (!leg1) { $("f-leg2").innerHTML = ""; return; }
  const opts = await api(`/connections?from=${c.from}&via=${c.via}&to=${c.to}&date=${$("f-date").value}&leg1_train=${leg1}`);
  $("f-leg2").innerHTML = opts.map((o) =>
    `<option value="${esc(o.train_no)}|${esc(o.date)}">${esc(o.train_no)} ${esc(o.train_name)}: ${hhmm(o.sched_dep)} (gap ${o.gap_min} min, buffer ${o.buffer_min})</option>`
  ).join("") || `<option value="">No connections within 12 h</option>`;
  if (typeof preferred === "string") {
    const match = opts.find((o) => o.train_no === preferred);
    if (match) $("f-leg2").value = `${match.train_no}|${match.date}`;
  }
}

function onModeChange() {
  const live = document.querySelector("input[name=mode]:checked").value === "live";
  $("f-scenario-wrap").hidden = live;
  $("f-scenario-desc").hidden = live;
}

function showScenarioDesc() {
  const s = state.catalog.scenarios.find((x) => x.key === $("f-scenario").value);
  $("f-scenario-desc").textContent = s ? `${s.description} Expect: ${s.expectation}` : "";
}

async function onCreate(e) {
  e.preventDefault();
  $("form-error").textContent = "";
  const c = corridor();
  const [leg2Train, leg2Date] = $("f-leg2").value.split("|");
  const mode = document.querySelector("input[name=mode]:checked").value;
  try {
    const view = await api("/trips", {
      method: "POST",
      body: {
        from: c.from, via: c.via, to: c.to, date: $("f-date").value,
        leg1_train: $("f-leg1").value, leg2_train: leg2Train, leg2_date: leg2Date,
        mobility: $("f-mobility").value, contact: $("f-contact").value.trim(), mode, sleep: $("f-sleep").checked,
        scenario: mode === "demo" ? $("f-scenario").value : null,
      },
    });
    await refreshList();
    showTrip(view);
  } catch (err) {
    $("form-error").textContent = err.message;
  }
}

// ---- trip list ------------------------------------------------------------------------------

async function refreshList() {
  const trips = await api("/trips");
  $("trip-list").innerHTML = trips.length ? trips.map((t) => `
    <li><button data-id="${esc(t.trip_id)}" class="${t.trip_id === state.tripId ? "active" : ""}">
      <span><strong>${esc(t.trains)}</strong><span class="sub">${esc(t.route)} · ${esc(t.date)} · ${t.mode === "demo" ? "demo" : "live"}</span></span>
      ${badge(t.state)}
    </button></li>`).join("") : `<li class="muted">No trips yet.</li>`;
  $("trip-list").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => openTrip(b.dataset.id)));
}

async function openTrip(id) {
  try {
    showTrip(await api(`/trips/${id}`));
  } catch (err) {
    state.tripId = null;
    $("trip-view").hidden = true;
    $("empty-state").hidden = false;
  }
  refreshList();
}

async function onDelete() {
  if (!state.tripId) return;
  if (!confirm("Stop watching this trip and delete its history?")) return;
  stopPlay();
  await api(`/trips/${state.tripId}`, { method: "DELETE" });
  state.tripId = null; state.view = null;
  $("trip-view").hidden = true;
  $("empty-state").hidden = false;
  refreshList();
}

// ---- trip view ------------------------------------------------------------------------------

function showTrip(view) {
  const changed = state.tripId !== view.trip.trip_id;
  state.view = view;
  state.tripId = view.trip.trip_id;
  if (changed) stopPlay();
  $("empty-state").hidden = true;
  $("trip-view").hidden = false;
  renderJourney(view);
  renderHero(view);
  renderControls(view, changed);
  renderWhy(view);
  renderChart(view);
  renderUpdates(view);
  renderInbox(view);
  renderLearned(view);
  clearInterval(state.liveTimer);
  if (view.trip.mode === "live") {
    state.liveTimer = setInterval(() => openTrip(view.trip.trip_id), 30000);
  }
}

function renderJourney(v) {
  const [l1, l2] = v.trip.legs;
  const x = v.interchange;
  const gap = Math.round(minsBetween(l1.sched_arr, l2.sched_dep));
  const leg = (l, label) => `
    <div class="leg">
      <div class="muted small">${label} · ${esc(l.date)}</div>
      <div class="train">${esc(l.train_no)} ${esc(l.train_name)}</div>
      <div class="times">
        <span>${esc(l.from_code)} <strong>${hhmm(l.sched_dep)}</strong>${l.dep_platform ? ` <span class="chip">pf ${esc(l.dep_platform)}</span>` : ""}</span>
        <span>${esc(l.to_code)} <strong>${hhmm(l.sched_arr)}</strong>${l.arr_platform ? ` <span class="chip">pf ${esc(l.arr_platform)}</span>` : ""}</span>
      </div>
    </div>`;
  $("journey").innerHTML = `${leg(l1, "First train")}
    <div class="change">
      <div class="muted small">change at</div>
      <div class="stn">${esc(x.name)}</div>
      <div class="gap">${gap} min scheduled gap</div>
      <div class="gap">platform change ${x.transfer_min}–${x.transfer_max} min</div>
    </div>
    ${leg(l2, "Connection")}`;
}

function renderHero(v) {
  const s = v.latest;
  if (!s) { $("hero").innerHTML = `<p class="muted">Waiting for the first check…</p>`; return; }
  const terminal = s.state === "MISSED" || s.state === "CONNECTED";
  const stale = s.staleness_min == null ? "no reports yet" : `last update ${Math.round(s.staleness_min)} min ago`;
  $("hero").innerHTML = `
    <div>
      <div class="label">${terminal ? "Outcome" : "Chance of missing"}</div>
      <div class="big">${terminal ? (s.state === "MISSED" ? "Missed" : "Made it") : `${pct(s.p_miss)}<small>%</small>`}</div>
    </div>
    <div>
      ${badge(s.state)}
      ${s.held ? ` <span class="chip warn" title="Risk is high but the data is too patchy to alert yet">alert on hold: patchy data</span>` : ""}
      ${!s.confident && !terminal ? ` <span class="chip warn">low confidence</span>` : ""}
      <div class="headline">${esc(s.headline)}</div>
      <div class="facts">
        <span>Est. arrival <strong>${hhmm(s.est_arrival)}</strong> (±${Math.round(s.arrival_sigma_min)} min)</span>
        <span>Buffer <strong>${Math.round(s.slack_min)} min</strong></span>
        <span>${esc(stale)}</span>
        ${s.destination_eta && s.state !== "MISSED" ? `<span>Reach ${esc(v.trip.legs[1].to_code)} <strong>${hhmm(s.destination_eta)}</strong></span>` : ""}
        ${v.trip.pending_alert ? `<span class="chip warn" title="Sleep mode is holding a ${esc(v.trip.pending_alert.kind)} alert">😴 alert held until ${hhmm(v.wake_at)}</span>` : ""}
        ${s.fog ? `<span class="chip fog" title="${esc(s.fog.source)}${s.fog.visibility_m != null ? `: visibility about ${s.fog.visibility_m} m` : ""}">🌫 ${esc(s.fog.label)}${s.fog.visibility_m != null ? ` · ${s.fog.visibility_m >= 1000 ? (s.fog.visibility_m / 1000).toFixed(1) + " km" : s.fog.visibility_m + " m"}` : ""}</span>` : ""}
      </div>
      <div class="hero-actions">
        ${v.trip.made_it
          ? `<span class="chip">✓ You told us you made it${v.trip.made_it.transfer_min ? ` (change took ${v.trip.made_it.transfer_min} min)` : ""}</span>`
          : terminal ? "" : `<button id="made-it">I made my connection</button>
             <input type="number" id="made-it-min" min="1" max="120" placeholder="change took (min)" aria-label="How many minutes the change took">`}
        <label class="radio check"><input type="checkbox" id="sleep-toggle" ${v.trip.sleep ? "checked" : ""}> Sleep mode${v.trip.sleep ? ` (wake ${hhmm(v.wake_at)})` : ""}</label>
        ${v.trip.share_token
          ? `<div class="share-box"><input type="text" readonly id="share-url" value="${esc(shareUrl(v.trip.share_token))}" aria-label="Share link">
               <button id="share-copy" class="small">Copy link</button><button id="share-off" class="small">Turn off</button></div>`
          : `<button id="share-on" class="small" title="A read-only page for family: the journey and the risk, never your contact details">Share with family</button>`}
      </div>
    </div>`;
}

function renderControls(v, changed) {
  const el = $("controls");
  if (v.trip.mode === "live") {
    const l1 = v.trip.legs[0];
    el.innerHTML = `
      <div class="controls">
        <h2>Live mode</h2>
        <p class="muted small">Checked every minute against the real clock. Running status comes from a feed adapter, or report it yourself:</p>
        <form id="report-form" class="live-form">
          <label>Delay (min)<input type="number" id="r-delay" min="-30" max="1440" required></label>
          <label>Source<select id="r-source"><option>manual report</option><option>station board</option><option>crowd report</option></select></label>
          <label class="radio"><input type="checkbox" id="r-arrived"> Arrived at ${esc(l1.to_code)}</label>
          <button type="submit">Report for ${esc(l1.train_no)}</button>
        </form>
        <p class="form-error" id="report-error"></p>
      </div>`;
    $("report-form").addEventListener("submit", async (e) => {
      e.preventDefault();
      try {
        await api("/status", { method: "POST", body: {
          train_no: l1.train_no, date: l1.date, delay_min: Number($("r-delay").value),
          source: $("r-source").value, arrived: $("r-arrived").checked, station: $("r-arrived").checked ? l1.to_code : null,
        } });
        openTrip(v.trip.trip_id);
      } catch (err) { $("report-error").textContent = err.message; }
    });
    return;
  }

  const sim = v.sim || {};
  const scen = v.scenario || {};
  const playing = !!state.playTimer;
  if (!changed && el.querySelector(".controls")) {
    // Update in place so the play loop does not rebuild the buttons under the user's cursor.
    $("sim-clock").textContent = hhmm(sim.now);
    $("sim-rel").textContent = relLabel(sim.t);
    ["sim-step", "sim-play", "sim-run"].forEach((id) => ($(id).disabled = sim.done));
    $("sim-play").textContent = playing ? "❚❚ Pause" : "▶ Play";
    if (sim.done) stopPlay();
    return;
  }
  el.innerHTML = `
    <div class="controls">
      <h2>Fog controls <span class="muted small">simulated feed</span></h2>
      <div class="clock" id="sim-clock">${hhmm(sim.now)}</div>
      <div class="muted small" id="sim-rel">${relLabel(sim.t)}</div>
      <div class="btn-row">
        <button id="sim-step" ${sim.done ? "disabled" : ""}>+10 min</button>
        <button id="sim-play" ${sim.done ? "disabled" : ""}>${playing ? "❚❚ Pause" : "▶ Play"}</button>
        <button id="sim-run" ${sim.done ? "disabled" : ""}>⏭ To the end</button>
      </div>
      <div class="row2">
        <label>Scenario
          <select id="sim-scenario">${state.catalog.scenarios.map((s) =>
            `<option value="${esc(s.key)}" ${s.key === scen.key ? "selected" : ""}>${esc(s.title)}</option>`).join("")}</select>
        </label>
        <label>Speed
          <select id="sim-speed"><option value="1500">Slow</option><option value="800" selected>Normal</option><option value="300">Fast</option></select>
        </label>
      </div>
      <button id="sim-reset">↺ Restart with this scenario</button>
      <p class="muted small">${esc(scen.description || "")}</p>
    </div>`;
  $("sim-step").addEventListener("click", () => simAction({ action: "step" }));
  $("sim-run").addEventListener("click", () => { stopPlay(); simAction({ action: "run" }); });
  $("sim-play").addEventListener("click", togglePlay);
  $("sim-speed").addEventListener("change", () => { if (state.playTimer) { stopPlay(); togglePlay(); } });
  $("sim-reset").addEventListener("click", () => {
    stopPlay();
    simAction({ action: "reset", scenario: $("sim-scenario").value }, true);
  });
}

function relLabel(t) {
  if (t == null) return "";
  if (t === 0) return "first train due now";
  return t < 0 ? `${-t} min before first train is due` : `${t} min after first train was due`;
}

async function simAction(body, rebuild = false) {
  const id = state.tripId;
  try {
    const view = await api(`/trips/${id}/sim`, { method: "POST", body });
    if (state.tripId !== id) return;
    if (rebuild) state.tripId = null; // force the controls to re-render
    showTrip(view);
    refreshList();
    return view;
  } catch (err) {
    stopPlay();
    alert(err.message);
  }
}

function togglePlay() {
  if (state.playTimer) { stopPlay(); renderControls(state.view, false); return; }
  const tick = async () => {
    const v = await simAction({ action: "step" });
    if (!v || v.sim.done) stopPlay();
  };
  state.playTimer = setInterval(tick, Number($("sim-speed").value));
  renderControls(state.view, false);
  tick();
}

function stopPlay() {
  clearInterval(state.playTimer);
  state.playTimer = null;
  const b = $("sim-play");
  if (b) b.textContent = "▶ Play";
}

async function tripAction(path, body) {
  try {
    const view = await api(`/trips/${state.tripId}/${path}`, { method: "POST", body });
    showTrip(view);
    refreshList();
  } catch (err) {
    alert(err.message);
  }
}

function shareUrl(token) {
  return new URL(`share.html#${token}`, location.href).href;
}

async function onHeroClick(e) {
  if (e.target.id === "share-on") return tripAction("share", {});
  if (e.target.id === "share-off") {
    await api(`/trips/${state.tripId}/share`, { method: "DELETE" });
    return openTrip(state.tripId);
  }
  if (e.target.id === "share-copy") {
    const url = $("share-url").value;
    try { await navigator.clipboard.writeText(url); e.target.textContent = "Copied ✓"; } catch (_) { $("share-url").select(); }
    return;
  }
  if (e.target.id !== "made-it") return;
  const min = $("made-it-min").value;
  tripAction("made-it", { transfer_min: min ? Number(min) : null });
}

function onHeroChange(e) {
  if (e.target.id === "sleep-toggle") tripAction("settings", { sleep: e.target.checked });
}

function onSwitchClick(e) {
  const btn = e.target.closest("[data-switch]");
  if (!btn) return;
  const [train_no, date] = btn.dataset.switch.split("|");
  tripAction("switch", { train_no, date });
}

function renderWhy(v) {
  const s = v.latest;
  $("why-asof").textContent = s ? `as of ${hhmm(s.at)}${v.trip.mode === "demo" ? " (simulated time)" : ""}` : "";
  $("why").innerHTML = s ? s.explanation.map((l) => `<li>${esc(l)}</li>`).join("") : "";
  if (s && s.fog && s.fog.source.startsWith("Open-Meteo")) {
    $("why").innerHTML += `<li class="muted small">Weather data by <a href="https://open-meteo.com/" target="_blank" rel="noopener">Open-Meteo.com</a> (CC BY 4.0)</li>`;
  }
  const alts = (s && s.alternatives) || [];
  $("alternatives").innerHTML = alts.length ? `
    <div class="alts">
      <h3>If you miss it: next trains to ${esc(alts[0].to_code)}</h3>
      <table class="table">
        <thead><tr><th>Train</th><th>Departs</th><th>Reaches ${esc(alts[0].to_code)}</th><th>Your buffer</th><th>Risk</th><th></th></tr></thead>
        <tbody>${alts.map((a) => `<tr>
          <td><strong>${esc(a.train_no)}</strong> ${esc(a.train_name)}</td>
          <td>${hhmm(a.sched_dep)}${a.dep_platform ? ` <span class="chip">pf ${esc(a.dep_platform)}</span>` : ""}</td>
          <td>${hhmm(a.sched_arr)} <span class="muted small">(+${a.later_by_min} min)</span></td><td>${a.buffer_min} min</td><td>${pct(a.p_miss)}%</td>
          <td>${v.trip.made_it ? "" : `<button class="small" data-switch="${esc(a.train_no)}|${esc(a.date)}">Switch to this train</button>`}</td></tr>`).join("")}</tbody>
      </table>
    </div>` : "";
}

function renderTimeline(v) {
  const rows = [...v.history].reverse();
  $("timeline").innerHTML = rows.length ? rows.map((h) => `
    <li class="${h.alert_kind ? "tl-alert" : h.held ? "tl-held" : ""}">
      <span class="tl-time">${hhmm(h.at)}</span>
      ${badge(h.state)}
      <span class="tl-text">${esc(h.decision || "")}</span>
    </li>`).join("") : `<li class="muted">No checks yet.</li>`;
}

function renderUpdates(v) {
  const now = v.latest ? v.latest.at : null;
  const rows = [...v.observations].reverse();
  $("updates").innerHTML = rows.length ? `
    <thead><tr><th>Reported</th><th>Delay</th><th>Source</th><th></th></tr></thead>
    <tbody>${rows.map((o, i) => {
      const age = now ? minsBetween(o.reported_at, now) : 0;
      const prev = rows[i + 1];
      const clash = prev && minsBetween(prev.reported_at, o.reported_at) <= 30 && Math.abs(prev.delay_min - o.delay_min) > 15;
      return `<tr class="${age > 30 ? "old" : ""}">
        <td>${hhmm(o.reported_at)}${now ? ` <span class="muted small">(${Math.round(age)} min ago)</span>` : ""}</td>
        <td><strong>${o.arrived ? "arrived " : ""}+${Math.round(o.delay_min)} min</strong></td>
        <td>${esc(o.source)}</td>
        <td>${clash ? `<span class="chip warn">disagrees with previous</span>` : ""}</td></tr>`;
    }).join("")}</tbody>` : `<tbody><tr><td class="muted">No running-status reports yet.</td></tr></tbody>`;
}

function renderLearned(v) {
  const L = v.learned;
  if (!L) return;
  $("learned-scope").textContent = L.scope === "demo" ? "from demo trips only (kept apart from live data)" : "from live trips";
  const tr = L.transfer;
  const transfer = tr
    ? `<p>Changing trains at <strong>${esc(tr.station)}</strong>: travellers reported <strong>${tr.mean_min} min</strong> on average (${tr.reports} report${tr.reports === 1 ? "" : "s"}, light-bag minutes). Fog Mode blends this with the timetable's typical change time.</p>`
    : `<p class="muted">No change times reported at ${esc(v.trip.legs[0].to_code)} yet. Tap "I made my connection" and say how long the change took: the next traveller gets a better estimate.</p>`;
  const rows = L.sources.map((s) => `<tr><td>${esc(s.source)}</td><td>${s.right} of ${s.reports}</td><td>${Math.round(s.trust * 100)}%</td></tr>`).join("");
  const sources = rows
    ? `<table class="table"><thead><tr><th>Source</th><th>Right when the train arrived</th><th>Trust</th></tr></thead><tbody>${rows}</tbody></table>
       <p class="muted small">When two reports disagree, Fog Mode leans towards the source that has been right more often. A report counts as right if it was within 10 min of the real delay, plus 1 min for every 10 min it was made before arrival.</p>`
    : `<p class="muted">No arrivals scored yet. Each time a train arrives, every report made about it in the last 3 hours is checked against the real delay.</p>`;
  $("learned").innerHTML = transfer + sources;
}

function renderInbox(v) {
  const contact = v.trip.contact;
  $("inbox-note").textContent = contact
    ? `Delivered to ${contact}. Locally they appear here; in the cloud they go out by email/SMS.`
    : "No contact given: alerts appear here only.";
  const msgs = [...v.inbox].reverse();
  $("inbox").innerHTML = msgs.length ? msgs.map((m, i) => `
    <div class="msg st-${esc(KIND_STATE[m.kind] || "")}">
      <div class="subj">${esc(m.subject)}</div>
      <div class="meta">${esc(m.kind)} · trip time ${hhmm(alertTime(v, m))}</div>
      ${m.sms ? `<div class="sms" title="What a phone number receives">📱 ${esc(m.sms)} <span class="muted small">(${m.sms.length}/160)</span></div>` : ""}
      <details ${i === 0 ? "open" : ""}><summary>Full message (email / app)</summary><pre>${esc(m.message)}</pre></details>
    </div>`).join("") : `<p class="muted">Nothing sent. Fog Mode stays quiet unless your connection is really at risk.</p>`;
}

function alertTime(v, m) {
  if (m.kind === "SWITCHED") {
    const sw = v.trip.switches.find((x) => m.subject.includes(`→ ${x.to_train} `));
    if (sw) return sw.at;
  }
  const a = v.alerts.find((x) => x.subject === m.subject && x.kind === m.kind);
  return a ? a.at : m.sent_at;
}

// ---- chart: P(miss) over time --------------------------------------------------------------------

function renderChart(v) {
  const el = $("chart");
  const pts = v.history;
  if (pts.length < 2) { el.innerHTML = `<p class="muted">The chart appears after a couple of checks.</p>`; return; }
  const W = Math.max(320, el.clientWidth || 700), H = 240;
  const m = { l: 40, r: 78, t: 16, b: 28 };
  const t0 = new Date(pts[0].at), t1 = new Date(pts[pts.length - 1].at);
  const span = Math.max(60 * 60000, t1 - t0);
  const x = (iso) => m.l + ((new Date(iso) - t0) / span) * (W - m.l - m.r);
  const y = (p) => m.t + (1 - p) * (H - m.t - m.b);

  const yTicks = [0, 0.25, 0.5, 0.75, 1];
  const xTicks = [];
  const step = span > 6 * 3600000 ? 60 : 30;
  const start = new Date(t0); start.setSeconds(0, 0);
  start.setMinutes(Math.ceil(start.getMinutes() / step) * step);
  for (let t = +start; t <= +t0 + span; t += step * 60000) xTicks.push(t);

  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(p.at).toFixed(1)},${y(p.p_miss).toFixed(1)}`).join("");
  const area = `${line}L${x(pts[pts.length - 1].at).toFixed(1)},${y(0)}L${x(pts[0].at).toFixed(1)},${y(0)}Z`;
  const refs = [[0.35, "Watch 35%"], [0.6, "At risk 60%"], [0.9, "Likely 90%"]];
  const alerts = pts.filter((p) => p.alert_kind);

  el.innerHTML = `
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Chance of missing the connection over time">
      <g class="grid">${yTicks.map((t) => `<line x1="${m.l}" x2="${W - m.r}" y1="${y(t)}" y2="${y(t)}"/>`).join("")}</g>
      <g class="axis">
        ${yTicks.map((t) => `<text x="${m.l - 6}" y="${y(t) + 4}" text-anchor="end">${t * 100}%</text>`).join("")}
        ${xTicks.map((t) => `<text x="${x(new Date(t).toISOString())}" y="${H - 8}" text-anchor="middle">${istLabel(t)}</text>`).join("")}
      </g>
      <g class="ref">${refs.map(([p, label]) => `<line x1="${m.l}" x2="${W - m.r}" y1="${y(p)}" y2="${y(p)}"/>
        <text x="${W - m.r + 6}" y="${y(p) + 4}">${label}</text>`).join("")}</g>
      <path class="area" d="${area}"/>
      <path class="series" d="${line}"/>
      ${alerts.map((p) => `<circle class="alert-mark st-${esc(KIND_STATE[p.alert_kind])}" style="fill: var(--c)" cx="${x(p.at)}" cy="${y(p.p_miss)}" r="5"/>
        <text class="alert-label" x="${x(p.at) > W - m.r - 50 ? x(p.at) - 8 : x(p.at)}" y="${Math.max(11, y(p.p_miss) - 10)}" text-anchor="${x(p.at) > W - m.r - 50 ? "end" : "middle"}">${esc(p.alert_kind.replace("_", " "))}</text>`).join("")}
      <line class="cross" id="cross" y1="${m.t}" y2="${H - m.b}" visibility="hidden"/>
      <circle class="hover-dot" id="hover-dot" r="4.5" visibility="hidden"/>
      <rect id="hit" x="${m.l}" y="0" width="${W - m.l - m.r}" height="${H}" fill="transparent"/>
    </svg>`;

  const svg = el.querySelector("svg");
  const tip = $("tooltip");
  const hit = $("hit");
  const move = (ev) => {
    const r = svg.getBoundingClientRect();
    const px = ((ev.clientX - r.left) / r.width) * W;
    let best = pts[0];
    for (const p of pts) if (Math.abs(x(p.at) - px) < Math.abs(x(best.at) - px)) best = p;
    const cx = x(best.at), cy = y(best.p_miss);
    $("cross").setAttribute("x1", cx); $("cross").setAttribute("x2", cx); $("cross").setAttribute("visibility", "visible");
    $("hover-dot").setAttribute("cx", cx); $("hover-dot").setAttribute("cy", cy); $("hover-dot").setAttribute("visibility", "visible");
    tip.hidden = false;
    tip.innerHTML = `<div>${hhmm(best.at)} · ${badge(best.state)}</div>
      <div>Chance of missing <strong>${pct(best.p_miss)}%</strong></div>
      <div>Est. delay <strong>${Math.round(best.delay_est_min)} min</strong> · buffer ${Math.round(best.slack_min)} min</div>
      <div class="muted">${best.confident ? "fresh data" : "patchy data"}${best.alert_kind ? ` · alert sent: ${esc(best.alert_kind)}` : ""}</div>`;
    tip.style.left = `${Math.min(window.innerWidth - 240, ev.clientX + 14)}px`;
    tip.style.top = `${ev.clientY + 14}px`;
  };
  const leave = () => {
    tip.hidden = true;
    $("cross").setAttribute("visibility", "hidden");
    $("hover-dot").setAttribute("visibility", "hidden");
  };
  hit.addEventListener("mousemove", move);
  hit.addEventListener("mouseleave", leave);
}

function istLabel(ms) {
  // Times are shown in IST regardless of the viewer's time zone.
  const d = new Date(ms + 330 * 60000);
  return d.toISOString().slice(11, 16);
}

window.addEventListener("resize", () => { if (state.view) renderChart(state.view); });
init().catch((err) => {
  document.body.insertAdjacentHTML("afterbegin", `<p class="form-error" style="padding:1rem">Could not reach the Fog Mode API: ${esc(err.message)}</p>`);
});
