# Fog Mode — Phasewise Implementation Plan (local-first)

> WeMakeDevs **Winter Hacks** (AWS Builder Center). Project idea: **Fog Mode**.
> **Deadline: Sun 20 Dec 2026, midnight IST.** That leaves about 30 working hours, so every phase below has a time box.
> What to submit: a **public repo**, a **YouTube demo under 3 minutes** (public or unlisted) that **shows AWS in use**, and a **short writeup** (problem, build, where AWS fits, AI tools used).
> Judging: Idea & impact · Built on AWS · Design & usability · Execution ("one feature that runs beats five that almost do") · Demo video.

**Progress (19 Dec):** Phases 0–5 and 7 are built and tested locally (60 tests). Phase 6 (AWS) is still to do; see README.md.

**Strategy:** build and run the whole product **on the laptop first**, then move it onto AWS in Phase 6. The code is written "AWS-shaped" from day one, so that move is wiring, not a rewrite.
**Hard rule:** AWS is mandatory to win, and the video must show it. **Phase 6 starts by 12:00 noon on 20 Dec at the latest**, whatever state Phase 5 is in.

---

## 1. Product in one paragraph

A traveller going home through North-Indian winter fog has two trains, for example **Leg 1: New Delhi → Lucknow** and **Leg 2: Lucknow → Gorakhpur**. They enter both legs once. Fog Mode watches Leg 1's running status. It works out how likely the connection is to fail, given **patchy updates** and a **platform-change time that varies**. It sends an alert **only when that is worth doing**, and the alert includes **the next train they could take**. When the risk clears, it sends an "all clear".

## 2. Scope guardrails (to stay on the hackathon idea)

**In scope:** two-leg trip entry, delay ingestion, risk engine, alert decision logic, alternatives, notifications, a simple web UI, a demo simulator.
**Out of scope:** booking or payments, login systems, mobile apps, ML training, scraping NTES or IRCTC.

**Data honesty:** India has no free official live train-status API. A **Train Feed Simulator** sends realistic *patchy* updates (gaps, stale points, sudden jumps, conflicting reports) through the same event interface a real feed would use. Timetables are a small hand-built **demo corridor**, labelled as sample data.

## 3. Local-first design: ports and adapters

The business code never imports `boto3`. It talks to four small interfaces ("ports"). Each has a local adapter now and an AWS adapter in Phase 6.

| Port | Local adapter (Phases 0–5) | AWS adapter (Phase 6) |
|---|---|---|
| `Store` (trips, legs, status, risk, alerts, timetable) | in-memory + JSON file (or SQLite) | **DynamoDB** single table |
| `EventBus` (`TrainStatusUpdated`, `TripCheckDue`, `ConnectionRiskChanged`) | in-process dispatcher | **EventBridge** custom bus and rules |
| `Scheduler` (periodic trip checks) | background ticker thread | **EventBridge Scheduler** |
| `Notifier` | console + "inbox" shown in the UI | **SNS** (email; SMS optional) |

Every function is a **Lambda-shaped handler** (`handler(event, context)`). Locally, a small dev server (FastAPI) and the in-process bus call those same handlers. On AWS, API Gateway and EventBridge call them. The adapter is picked by an env var, `FOGMODE_ENV=local|aws`.

```
 Web UI ──REST──► trips_api.handler ──► Store
                        │ schedules checks via Scheduler
 Scheduler tick ──► EventBus ◄── feed_simulator.handler (scenarios)
                        │ TrainStatusUpdated / TripCheckDue
                        ▼
                risk_evaluator.handler ──► engine (pure Python)
                        │ ConnectionRiskChanged (only on transitions)
                        ▼
                  notifier.handler ──► Notifier
```

### Data model (built for DynamoDB from the start; the local store uses the same keys)

| Item | PK | SK | Key attributes |
|---|---|---|---|
| Trip | `TRIP#<id>` | `META` | contact, mobility profile, state, createdAt, TTL |
| Leg | `TRIP#<id>` | `LEG#1` / `LEG#2` | trainNo, date, from, to, schedDep, schedArr, platform (optional) |
| Risk snapshot | `TRIP#<id>` | `RISK#<ts>` | pMiss, slackMin, confidence, state, reason |
| Alert log | `TRIP#<id>` | `ALERT#<ts>` | type, message, channel |
| Train status | `TRAIN#<no>#<date>` | `STATUS#<ts>` | station, delayMin, source, reportedAt |
| Timetable | `ROUTE#<from>#<to>` | `DEP#<HH:MM>#<trainNo>` | arr time, days of run |
| Station | `STATION#<code>` | `META` | transfer min / typical / max, platform count |

GSI1 is `TRAIN#<no>#<date>` → trips that use that train, so one status update fans out to every affected trip.

## 4. The hard part: the alert decision engine

1. **Leg 1 arrival estimate with uncertainty:** last delay + drift trend. σ grows with minutes since the last update and with conflicting reports. During a long blackout, a "fog prior" assumes the delay keeps growing.
2. **Transfer time:** per-station min / typical / max. Wider when the platform is unknown, minimum when it's the same platform. Mobility multiplier: luggage ×1.3, assisted ×1.6.
3. **Leg 2 departure:** usually the scheduled time. A reported Leg 2 delay gets only partial credit.
4. **Probability:** `slack = dep2_est − arr1_est − transfer_typical`; `P(miss) = Φ(−slack / σ_total)`.
5. **State machine with hysteresis:** ON_TRACK → WATCH (>0.35) → AT_RISK (>0.6 and confident) → LIKELY_MISSED (>0.9 or slack < 0). The trip returns to ON_TRACK, with one "all clear", when P drops below 0.2–0.3.
   - **Confidence gate:** escalate to AT_RISK only with a fresh update (< 15 min) or two updates that agree, unless the **decision deadline** is close.
   - **Cooldown:** at most one alert per state per 20 min.
   - Alerts go out only on transitions, and every alert explains why it was sent.
6. **Alternatives:** departures from the interchange after `arr1_est + transfer_max`, ranked by arrival time, top 2–3, each with its own risk.

The engine is pure Python and unit-tested against six scenarios: on-time, slowly creeping delay, update blackout, sudden jump, conflicting reports, and recovery.

## 5. Phases

### Phase 0: Project skeleton (≈45 min, local only)
- [ ] Git repo, MIT licence, Python 3.12 venv, `pyproject.toml`, pytest, ruff
- [ ] Folder layout:
  ```
  fog-mode/
    src/fogmode/
      engine/        # pure risk logic (no I/O)
      ports.py       # Store, EventBus, Scheduler, Notifier interfaces
      adapters/local/   # in-memory store, in-process bus, ticker, console/inbox notifier
      adapters/aws/     # (Phase 6) dynamodb, eventbridge, scheduler, sns
      handlers/      # trips_api, feed_simulator, risk_evaluator, notifier (Lambda-shaped)
      config.py      # picks adapters by FOGMODE_ENV
    devserver/       # FastAPI app that wraps the handlers locally
    data/            # stations.json, timetable.json
    web/             # static UI
    tests/
    infra/           # (Phase 6) SAM template.yaml
  ```
- **Done when:** `pytest` runs (empty) and `uvicorn devserver.app:app` serves `/health`.

### Phase 1: Domain models and sample data (≈1.5 h)
- [ ] Dataclasses: `Station`, `TimetableEntry`, `Leg`, `Trip`, `StatusUpdate`, `RiskSnapshot`, `Alert`
- [ ] Demo corridors: NDLS → LKO → GKP and NDLS → CNB → PRYJ, about 15 trains per segment, with station transfer ranges
- [ ] Timetable lookup helpers: trains between two stations, and validating that a connection is possible
- **Done when:** tests can load the data and list the valid Leg 2 options for a given Leg 1.

### Phase 2: Risk engine (≈4 h, the most important phase)
- [ ] `estimate_arrival`, `estimate_transfer`, `p_miss`, `next_state`, `find_alternatives`, `explain`
- [ ] pytest for the six scenarios, with assertions on *when* alerts fire and when they don't
- [ ] CLI replay: `python -m fogmode.replay creeping_delay` prints the timeline of state changes
- **Done when:** all scenario tests pass and the replay output reads sensibly.

### Phase 3: Ports and local adapters (≈1.5 h)
- [ ] `ports.py` interfaces
- [ ] Local adapters: in-memory store with optional JSON persistence, in-process event bus, ticker scheduler, inbox notifier
- [ ] Shared contract tests, which the AWS adapters will also have to pass later
- **Done when:** the contract tests pass for the local adapters.

### Phase 4: Handlers and dev server (≈3 h)
- [ ] `trips_api`: create (validates both legs) / get (legs, risk, history, alternatives) / delete
- [ ] `feed_simulator`: scenario playback with gaps and noise, and speed control
- [ ] `risk_evaluator`: fans out by train through GSI1-style lookup, runs the engine, stores snapshots, emits events only on transitions, idempotent
- [ ] `notifier`: formats the alert text and sends it through the `Notifier` port
- [ ] FastAPI dev server wraps the handlers with Lambda-style event dicts, so they behave the same as they will on AWS
- **Done when:** a trip created with curl, plus the "creeping delay" scenario, produces exactly one AT_RISK alert (with an alternative) in the inbox.

### Phase 5: Web UI (≈3 h)
- [ ] Plain HTML and JS (no framework)
- [ ] Trip form: station and train pickers from the timetable, email, mobility profile
- [ ] Dashboard: risk gauge, update timeline with stale updates greyed out, the "why" text, alternatives, alert history
- [ ] **Fog controls** demo panel: choose a scenario, then play, step or speed it up
- **Done when:** someone else can use it end to end without help.

### Phase 6: Move to AWS (≈4 h; start by 12:00 noon on 20 Dec)
- [ ] AWS account, budget alarm, `ap-south-1`, SAM CLI, student verification on Builder Center
- [ ] `infra/template.yaml`: DynamoDB table and GSI1, EventBridge bus and rules, Lambdas, API Gateway, SNS topic, S3 site for `web/`
- [ ] AWS adapters: DynamoDB store, EventBridge bus, EventBridge Scheduler (one schedule per trip, ending at Leg 2 departure), SNS notifier with a `tripId` filter policy
- [ ] Run the same contract tests against AWS; seed the timetable; `sam deploy`
- [ ] Least-privilege IAM, a DLQ on the evaluator, DynamoDB TTL
- **Done when:** the deployed URL, plus a scenario, delivers a real email alert, and the console shows the events, items and logs.

### Phase 6b: Real train data via RailRadar (BUILT, off until the key is set)
Why: no free official source exists. RailRadar's free plan (500 requests/month, 30/min, non-commercial use, showing data in your own app allowed) is the best fit. Its live positions are crowdsourced GPS, so the app must label the data "unofficial", never "official". RailCore is the fallback: free plan for personal projects, plus a free 6-month upgrade for students and open-source projects on request.
- [ ] You: sign up for a free RailRadar key; put `RAILRADAR_API_KEY` in a local `.env` (git-ignored, never committed: the repo is public)
- [x] RailRadar data source: `GET /v1/trains/between/{from}/{to}`, `GET /v1/trains/{number}` (schedule and platforms), `GET /v1/trains/{number}/live?date=` (delay at each stop) → existing `TrainStatusUpdated` events
- [x] Live mode: any station pair, real first trains and connections, real platforms; demo mode keeps the sample data and fog simulator
- [x] Stay inside the free quota: check every 15 min only while a trip is in progress (≈40 requests per overnight trip); a request counter stops at 450/month and the UI shows what's left
- [x] Fetch on demand with a short, git-ignored local cache; no bulk download, nothing committed (provider terms)
- [x] Platform-change times stay as labelled estimates (no source publishes them)
- [x] Tests run on saved sample responses in RailRadar's documented format
- [ ] Check against the real API once the key is set (field names may differ; the parsers are tolerant)
- **Done when:** a live trip on real trains shows real running status from RailRadar, marked as unofficial, without exceeding the free quota.

### Phase 7: Hardening and README (≈1.5 h)
- [ ] Edge cases: Leg 1 already arrived, Leg 2 already departed, impossible connection at entry, overnight date rollover
- [ ] README: architecture diagram, local run steps, AWS deploy steps, an explanation of the engine, the data disclaimer

### Phase 8: Demo and submission (≈3 h; start no later than 4 PM on 20 Dec)
- [ ] 3-minute video:
  - 0:00 the problem
  - 0:25 entering a trip
  - 0:50 fog controls: blackout, then a jump
  - 1:30 the email alert with the alternative
  - 2:00 the AWS console: EventBridge, DynamoDB, Lambda logs, SNS
  - 2:40 the decision logic in one slide
- [ ] YouTube (unlisted); test the link in a signed-out browser
- [ ] Writeup: problem, build, AWS role, **AI tools used**, data disclaimer
- [ ] Submit **before 11 PM IST**

## 6. Stretch features (only once Phase 8 is safe)
1. Fog-hours prior (22:00–09:00, Dec–Jan) for delay growth.
2. "Leave now" nudge at the decision deadline.
3. Learned transfer times from "made it in X min" reports.
4. Real feed adapter that maps a licensed API to `TrainStatusUpdated`.
5. Hindi alert text.

## 7. Risks and mitigations
| Risk | Mitigation |
|---|---|
| AWS phase squeezed out | Hard start time of noon on 20 Dec; ports keep the migration mechanical |
| Local and AWS behave differently | Lambda-shaped handlers and shared contract tests |
| SNS SMS sandbox | Use email |
| Judges question the simulated data | Say so openly; the interface is feed-agnostic |
