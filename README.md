# ≋ Fog Mode

**Two trains home, and the first one is running late in the fog. Will you make the connection?**

Enter both legs of your journey. Fog Mode watches the first train's running status. It works out
the chance you will miss the connection, and alerts you **only when it is worth it**: early enough to act,
not on every flicker of a patchy feed. Every alert explains why it was sent and lists the next trains you
could take instead.

Built for **WeMakeDevs Winter Hacks** (AWS Builder Center) on the *Fog Mode* project idea.

> **Sample data.** The trains and timetables in this repo are invented for the demo. They are not real
> Indian Railways schedules. Live train-status reports come from a simulator (demo mode) or from
> `POST /api/status` (live mode: a feed adapter or a manual / crowd report).

---

## The hard part, and how Fog Mode handles it

> *Deciding when to send an alert when train updates are patchy and the time it takes to change platforms varies.*

| Problem | What Fog Mode does |
|---|---|
| **Updates go quiet in fog** | Every minute without news widens the uncertainty. After 20 silent minutes it assumes fog keeps adding delay (a "fog prior"), instead of trusting the last number. |
| **The delay keeps growing** | It fits a trend over the recent, consistent reports and projects part of it forward. This gives a heads-up *before* the buffer is gone. |
| **A sudden jump** | A single report that disagrees with the previous one is treated as unconfirmed. The next report that agrees confirms it. A confirmed jump starts a new trend, so it is not mistaken for a steep slope. |
| **Sources disagree** | It uses the midpoint, widens the uncertainty, and **holds the alert** until two reports agree. |
| **The train is overdue** | If the train is past its due time with no arrival report, it is at least that late. |
| **Platform change time varies** | Each station has a min / typical / max change time. Same platform means the minimum. A known platform change means typical. Platforms not announced means it leans slow, with a wider spread. A mobility profile adds time: heavy luggage ×1.3, assisted ×1.6. |
| **The connection is late too** | It counts only half of a fresh leg-2 delay. Betting on the second train being late is risky. |

Those estimates combine into one number:

```
slack   = connection departure − estimated arrival − change time
P(miss) = Φ(−slack / σ)        σ combines arrival and change-time uncertainty
```

### When to alert: the state machine

```
ON_TRACK ──P≥35%──► WATCH ──P≥60% & confident──► AT_RISK ──P≥90%──► LIKELY_MISSED
    ▲                 │                              │
    └──P<20%──────────┴─────────P<40%────────────────┘          (+ MISSED / CONNECTED at the end)
```

- **Hysteresis.** Each state has a higher threshold to enter than to leave, so a jittery feed doesn't make it flap.
- **Confidence gate.** It escalates to an alert only on fresh data (< 15 min old) or two reports that agree.
- **Decision deadline.** Within 60 minutes of the connection it alerts even on patchy data, at 45% instead of 60%, and says that the data is uncertain.
- **Cooldown and idempotency.** At most one alert of each kind every 20 minutes. A duplicate event never sends a duplicate alert.
- **Alerts only on transitions.** It sends AT_RISK, LIKELY_MISSED, one ALL_CLEAR if things recover, and MISSED (with alternatives) or CONNECTED at the end.

### What the six demo scenarios show (`python -m fogmode.replay --all`)

Each scenario's delays scale with the buffer of the connection you choose, so it tells the same story on any route.

| Scenario | What happens | Alerts |
|---|---|---|
| Clear night | Small delays, regular updates | none |
| Creeping fog delay | The delay grows with every update | AT_RISK **2 h 15 min before** the connection, then LIKELY_MISSED, MISSED |
| Status blackout | Three updates, then silence | risk climbs but is **held** (stale data); AT_RISK once the 60-minute decision window opens |
| Sudden stop | On time, then a +72 min jump | nothing on the unconfirmed jump; LIKELY_MISSED on the confirming report |
| Conflicting reports | Station board vs crowd reports | nothing while sources disagree; alert as soon as two agree |
| Fog lifts | The delay builds, then recovers | AT_RISK, then one ALL_CLEAR |

These behaviours are pinned down by tests in `tests/test_scenarios.py`.

---

## Run it locally

Needs Python 3.12+.

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m fogmode.devserver
```

Then open http://127.0.0.1:8000.

1. Leave the defaults: New Delhi → Lucknow → Gorakhpur, the 22:15 *Fogline Express*, connecting into the
   07:15 *Purvanchal Intercity*, with the *Creeping fog delay* scenario. Click **Watch this connection**.
2. Use **Fog controls** to play the night forward: **+10 min**, **Play**, or **To the end**.
3. Switch scenarios with **Restart with this scenario**.

Other commands:

```powershell
.venv\Scripts\python -m pytest
```

```powershell
.venv\Scripts\python -m fogmode.replay blackout
```

```powershell
.venv\Scripts\ruff check src tests scripts
```

Local data is stored in `.fogmode/local-db.json`. Delete that file to start fresh.

**Live mode** uses the real clock. A background ticker checks live trips every 60 s (`FOGMODE_TICK_SECONDS`).
Running status for a live trip arrives through `POST /api/status`, or through the report form on the trip page.

---

## Architecture

Built "cloud-shaped" from the start. The business logic depends only on four small **ports**.
Today each port has a local adapter. The cloud adapters slot in without touching the engine, the handlers or the UI.

```
 web/ (static UI) ──HTTP──► handlers/api.py ──► service.py ──► Repository ──► Table port
                                  │                 │
                                  │                 └─► EventBus port ── TrainStatusUpdated / TripCheckDue
                                  │                                           │
             handlers/feed_simulator.py (demo)                                ▼
                                                     handlers/risk_evaluator.py ──► engine/ (pure)
                                                                      │ ConnectionRiskChanged (transitions only)
                                                                      ▼
                                                     handlers/notifier.py ──► Notifier port
 Scheduler port ── TripCheckDue every minute for live trips ──► risk_evaluator
```

| Port | Local adapter (now) | Planned cloud adapter |
|---|---|---|
| `Table` (single table, one GSI) | `LocalTable`: in-memory + JSON file | DynamoDB |
| `EventBus` | `LocalEventBus`: in-process, EventBridge-shaped events | EventBridge custom bus and rules |
| `Scheduler` | `LocalScheduler`, plus the dev server ticker | EventBridge Scheduler |
| `Notifier` | `LocalInboxNotifier`: shown in the UI | SNS (email / SMS) |

- **Handlers** are Lambda-shaped: `handler(event, context)` takes API Gateway proxy events or EventBridge events.
  The local dev server and local bus call exactly those functions.
- **Contract tests** (`tests/test_contracts.py`) define what every adapter must do. A cloud adapter is added
  to the same parametrised lists.
- The **core package has no runtime dependencies**. FastAPI and uvicorn are only for the local dev server.

### Data model (single table)

| PK | SK | What |
|---|---|---|
| `TRIP#<id>` | `META` | trip state, last alerts (GSI1: `TRIPS#<mode>`) |
| `TRIP#<id>` | `LEG#1`, `LEG#2` | legs (GSI1: `FEED#<train>#<date>`, used to fan a status update out to every trip on that train) |
| `TRIP#<id>` | `RISK#<time>` | one risk snapshot per evaluation |
| `TRIP#<id>` | `ALERT#<time>#<kind>` | alert log (conditional put, so alerts are idempotent) |
| `TRIP#<id>` | `INBOX#…`, `SIM` | delivered notifications (local), demo simulator state |
| `TRAIN#<train>#<date>` | `STATUS#<time>#…` | running-status reports |

Demo trips use a private feed key (`…#SIM#<trip id>`), so simulated reports never mix with live ones.

### HTTP API

| Method | Path | |
|---|---|---|
| GET | `/api/catalog` | stations, corridors, scenarios |
| GET | `/api/trains?from=&via=&date=` | first-leg options |
| GET | `/api/connections?from=&via=&to=&date=&leg1_train=` | feasible connections with gap and buffer |
| GET / POST | `/api/trips` | list / create (`mode`: `demo` or `live`) |
| GET / DELETE | `/api/trips/{id}` | full view (risk, explanation, alternatives, history, updates, alerts) / stop watching |
| POST | `/api/trips/{id}/sim` | demo controls: `{"action": "step" \| "run" \| "reset", "steps", "scenario"}` |
| POST | `/api/status` | running-status report: `{"train_no", "date", "delay_min", "source", "arrived"}` |

## Project layout

```
src/fogmode/
  engine/            core.py (estimates), states.py (alert state machine), evaluate.py (explain + alternatives)
  handlers/          api, risk_evaluator, notifier, feed_simulator   (Lambda-shaped)
  adapters/local.py  local table, event bus, scheduler, notifier
  ports.py           the four infrastructure interfaces
  repository.py      single-table key design
  service.py         use-cases (create trip, evaluate, simulate, ingest status)
  scenarios.py       demo fog scenarios
  timetable.py       timetable lookups;  data/timetable.json (sample data)
  devserver.py       local FastAPI server (dev only)
  replay.py          CLI: python -m fogmode.replay <scenario>
web/                 index.html, app.js, style.css (no framework, no build step)
scripts/             make_sample_timetable.py
tests/               engine, scenarios, contracts, API, timetable
```

## Status

- [x] Phases 0–5: skeleton, models and sample data, risk engine, local adapters, handlers, simulator, dev server, web UI
- [x] Phase 7: edge cases (overnight rollover, overdue train, departed connection, impossible connection), README
- [ ] Phase 6: cloud deployment (DynamoDB, EventBridge, EventBridge Scheduler, SNS, Lambda, API Gateway). See `PLAN.md`.

## AI tools used

This project was built with help from **Claude Code** (Anthropic) for planning, code, tests and docs.

## License

MIT
