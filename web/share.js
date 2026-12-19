/* Read-only shared journey (for family, or whoever is picking the traveller up). */
"use strict";

const API = (window.FOGMODE_API || "") + "/api";
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const hhmm = (iso) => (iso ? iso.slice(11, 16) : "–");
const LABEL = { ON_TRACK: "On track", WATCH: "Watching a delay", AT_RISK: "Connection at risk", LIKELY_MISSED: "Probably missing the connection", MISSED: "Connection missed", CONNECTED: "Connection made" };
const ICON = { ON_TRACK: "check-circle", WATCH: "eye", AT_RISK: "alert", LIKELY_MISSED: "x-circle", MISSED: "x-circle", CONNECTED: "check-circle" };
const icon = (n) => `<svg class="icon" aria-hidden="true"><use href="icons.svg#${n}"/></svg>`;
const token = location.hash.slice(1);

async function load() {
  if (!token) { $("share-status").innerHTML = `<p>This link is incomplete.</p>`; return; }
  let res;
  try {
    res = await fetch(`${API}/share/${encodeURIComponent(token)}`);
  } catch (_) {
    $("offline-banner").hidden = false;
    $("offline-banner").textContent = "No connection. Trying again shortly.";
    return;
  }
  const data = await res.json();
  if (!res.ok) { $("share-status").innerHTML = `<p>${esc(data.error || "This link is not available.")}</p>`; return; }
  const saved = res.headers.get("X-Fogmode-Offline");
  $("offline-banner").hidden = !saved;
  if (saved) $("offline-banner").textContent = "No connection. Showing the last update saved on this device.";
  render(data);
}

function render(d) {
  const [l1, l2] = d.legs;
  const s = d.latest || {};
  const terminal = d.state === "MISSED" || d.state === "CONNECTED";
  const alt = (s.alternatives || [])[0];
  const arrive = d.made_it || d.state === "CONNECTED" ? s.destination_eta || l2.sched_arr
    : d.state === "MISSED" && alt ? alt.sched_arr : s.destination_eta || l2.sched_arr;
  $("share-status").innerHTML = `
    <div class="share-head">
      <span class="badge st-${esc(d.state)}">${icon(ICON[d.state] || "info")}${esc(LABEL[d.state] || d.state)}</span>
      ${d.mode === "demo" ? `<span class="chip">${icon("sparkles")}Demo trip (simulated)</span>` : ""}
    </div>
    <p class="share-big">Expected at <strong>${esc(d.stations[l2.to_code] || l2.to_code)}</strong> around <strong>${hhmm(arrive)}</strong>${d.state === "MISSED" && alt ? ` on train ${esc(alt.train_no)}` : ""}</p>
    <div class="facts">
      <span>${esc(l1.train_no)} ${esc(l1.train_name)}: ${esc(l1.from_code)} ${hhmm(l1.sched_dep)} → ${esc(l1.to_code)} ${hhmm(l1.sched_arr)}${s.est_arrival && !terminal ? ` (now expected ${hhmm(s.est_arrival)})` : ""}</span>
      <span>then ${esc(l2.train_no)} ${esc(l2.train_name)} at ${hhmm(l2.sched_dep)} → ${esc(l2.to_code)} ${hhmm(l2.sched_arr)}</span>
      ${!terminal && s.p_miss != null ? `<span>Chance of missing the change: <strong>${Math.round(s.p_miss * 100)}%</strong></span>` : ""}
      ${s.at ? `<span class="muted">checked at ${hhmm(s.at)}${d.mode === "demo" ? " (simulated time)" : ""}</span>` : ""}
    </div>`;
  $("share-lines").innerHTML = (s.explanation || []).map((l) => `<li>${esc(l)}</li>`).join("");
  $("share-why").hidden = !(s.explanation || []).length;
}

load();
setInterval(load, 30000);
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => undefined);
