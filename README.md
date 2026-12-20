# ≋ Fog Mode

[![tests](https://github.com/101Vaibhav04/fog-mode/actions/workflows/tests.yml/badge.svg)](https://github.com/101Vaibhav04/fog-mode/actions/workflows/tests.yml)

**Two trains home, and the first one is running late in the fog. Will you make the connection?**

Enter both legs of your journey. Fog Mode watches the first train's running status. It works out
the chance you will miss the connection, and alerts you **only when it is worth it**: early enough to act,
not on every flicker of a patchy feed. Every alert explains why it was sent and lists the next trains you
could take instead.

Built for **WeMakeDevs Winter Hacks** (AWS Builder Center) on the *Fog Mode* project idea.

**Try it live on AWS:** <https://3a73fqmslh.execute-api.ap-south-1.amazonaws.com> (Mumbai region; start with *Try a foggy night*).

> **Sample data.** The trains and timetables in this repo are invented for the demo. They are not real
> Indian Railways schedules. Live train-status reports come from a simulator (demo mode) or from
> `POST /api/status` (live mode: a feed adapter or a manual / crowd report). Real trains are optional:
> see [Real trains](#real-trains-optional) below.

## Does it work? Measured on 400 simulated fog nights

The same patchy reports, two ways of deciding when to alert. "Naive" is the obvious rule: alert when the
reported delay eats the buffer. Run `python -m fogmode.evaluation`, or open **How it compares** in the app.

| | Naive alerter | Fog Mode |
|---|---|---|
| Missed connections warned in time | 95.0% | **99.3%** |
| False alarms (warned, then made it) | 21.5% | **16.9%** |
| Messages per trip | 1.27 | **0.95** |
| Alert flip-flops per trip | 0.46 | **0.08** |

When Fog Mode says 30%, about 30% of those connections are missed: Brier score 0.092 over 10,820
predictions, 60% better than always guessing the average. The nights are simulated (drifting fog delays,
sudden stops, blackouts, wrong crowd reports), not observed journeys.

## Features

| | Feature | What it does |
|---|---|---|
| 1 | **Alert scoreboard** | Fog Mode vs a naive alerter on the demo scenarios and 400 random nights |
| 2 | **Calibration** | Checks the percentages are honest: predicted vs observed, Brier score |
| 3 | **Fog forecast** | Real journeys: live hourly visibility near the change station from Open-Meteo (free, no key), for the hour the first train is due there (demo nights use scripted fog). Dense fog means delays tend to keep growing |
| 4 | **Sleep mode** | No messages before 90 min ahead of the connection unless it's urgent; one wake-up summary |
| 5 | **Actionable alerts** | Each alert lists the next trains; one tap switches to the backup connection |
| 6 | **Real trains (optional)** | Schedules and running status from RailRadar, off until you add a key |
| 7 | **Learned change times** | "I made it, the change took 12 min" reports teach each station's real platform-change time |
| 8 | **Source trust** | Learns which report sources turned out right, and weights them when they disagree |
| 9 | **SMS-length alerts, offline app** | Every alert has a 160-character version; the app installs and works offline with the last known state |
| 10 | **Family share link** | A read-only page with the journey and the risk, never your contact details; revocable |
| 11 | **Decision timeline** | Chart of the miss chance over the night, with alert thresholds and every alert marked |
| 12 | **Hindi** | Whole app, alerts and SMS in Hindi or English |
| 13 | **Assisted travel** | Earlier alerts, more change time, and station access notes (lifts, ramps, Rail Madad 139) |
| 14 | **Cost per journey** | Counts every AWS operation one journey needs, priced from list prices: an estimate |

### Sample demo or real journey: where the data comes from

| | Sample demo ("Try a foggy night") | Real journey |
|---|---|---|
| Trains and timetable | Invented, labelled sample data | RailRadar (crowdsourced, unofficial) |
| Running status | Scripted by the story you pick | RailRadar running status, plus reports from the trip page |
| Fog | Scripted: "Tonight's fog" picks the story and its visibility, so the night plays out the same way every time | **Live hourly visibility from Open-Meteo** at the change station, for the hour the first train is due there |
| Check a connection | n/a | Odds from 4,000 simulated winter nights, not tonight's forecast (the page says so) |

### Before you travel

| Page | What it does |
|---|---|
| **Check a connection** | Before you book: how often each second train is missed on a foggy night (and a clear one), the minimum safe gap at the change station, and the safest pick. Estimated from 4,000 simulated winter nights, and labelled as such |
| **Fog tonight** | Real Open-Meteo visibility forecast, 18:00 to 10:00, at every station Fog Mode covers, thickest fog first; stations on your journeys are marked |
| **Stations** | Find any of India's ~9,800 stations by name or code (English or Hindi). Platform counts where a public source has one, with the source shown ("About 18 platforms · source: Wikidata"); nothing is guessed. The demo junctions also show change times (light bag, heavy luggage, assistance), help for assisted travel, where to wait, and their trains (sample info) |
| **If you miss a train** | Step-by-step help, your backup trains, and links to IRCTC, Rail Madad (139) and NTES. General guidance, not railway rules |
| **Profile** | Language, alert contact, luggage or assistance, and sleep mode, saved on the device and used for every new journey |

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

### Real trains (optional)

Fog Mode can use real schedules and running status from [RailRadar](https://railradar.in), a free
third-party API. Its data is crowdsourced and **unofficial**; the app labels it that way.

1. Sign up at RailRadar and get a free API key.
2. Copy `.env.example` to `.env` and set `RAILRADAR_API_KEY=...`. `.env` is git-ignored: never commit the key.
3. Restart the dev server. In **Live** mode, tick **Real trains** and enter station codes (e.g. NDLS, LKO, GKP).

The free tier allows 450 requests a month. Fog Mode caches schedules for 7 days and running status for
10 minutes, and polls a watched train every 15 minutes only while the trip is underway. The form shows the
requests left this month. Set `FOGMODE_RAILRADAR=off` to switch it off.

Other optional settings: `FOGMODE_WEATHER=off` skips the Open-Meteo forecast (offline demos).

---

## Architecture

Built "cloud-shaped" from the start. The business logic depends only on four small **ports**.
Each port has a local adapter (laptop) and an AWS adapter (`src/fogmode/adapters/aws.py`); `FOGMODE_ENV=aws`
picks the AWS ones. The engine, the handlers and the UI are the same code in both places.

### On AWS

Deployed as one CloudFormation stack (`infra/template.yaml`) in `ap-south-1` (Mumbai). Each box is one of the
Lambda-shaped handlers in `src/fogmode/handlers/`, or the AWS service behind a port.

```mermaid
flowchart LR
    user(["Traveller<br/>phone or laptop"]) -->|"HTTPS"| apigw["API Gateway HTTP API<br/>throttled"]
    apigw -->|"web app"| web["Lambda: fogmode-web<br/>files + security headers"]
    apigw -->|"/api/*"| api["Lambda: fogmode-api"]
    api --> ddb[("DynamoDB<br/>single table + GSI")]
    api -->|"live journey:<br/>TripCheckDue, TrainStatusUpdated"| bus{{"EventBridge bus: fogmode"}}
    api -->|"one schedule per live journey,<br/>ends when the connection leaves"| sched["EventBridge Scheduler<br/>every 5 min"]
    sched -->|"TripCheckDue"| bus
    poller["Lambda: fogmode-feed-poller<br/>every 5 min"] -->|"running status"| rr["RailRadar API<br/>unofficial"]
    poller --> bus
    bus -->|"rule"| risk["Lambda: fogmode-risk-evaluator<br/>engine: P(miss), state machine"]
    risk --> ddb
    risk -.->|"fog forecast"| om["Open-Meteo"]
    risk -->|"ConnectionRiskChanged<br/>transitions only"| bus
    bus -->|"rule"| notify["Lambda: fogmode-notifier"]
    notify --> ddb
    notify -.->|"optional"| ses["Amazon SES email"]
    ssm["SSM Parameter Store<br/>RailRadar key, encrypted"] -.-> poller
```

- **Demo journeys** replay a whole fog night in seconds, and every step reads what the last one wrote, so the
  API Lambda handles their events in order, in-process. **Live journeys** go through EventBridge: rules invoke
  the evaluator and notifier Lambdas, with retries and a dead-letter queue (SQS) for events that keep failing.
- **Alerts** land in the journey's in-app inbox (DynamoDB). Email through Amazon SES turns on with
  `--email-from` once a sender is verified. Text messages are not sent: Indian SMS needs a registered (DLT) sender.
- **Secrets:** the RailRadar key lives in SSM Parameter Store as a SecureString, never in the code or the repo.
- **The web app** is served by a small Lambda on the same API Gateway, so the site and the API share one
  HTTPS origin. The stack can serve it from S3 through CloudFront instead (`--cloudfront`), but new AWS
  accounts must be verified by AWS Support before they can create CloudFront distributions.

### Deploy it

Needs the AWS CLI with a profile (`aws configure --profile fogmode`), Python 3.12 and `pip install -e ".[dev]"`.

```
python scripts/deploy_aws.py                    # build, deploy the stack, upload web/, print the URL
python scripts/deploy_aws.py --railradar-key    # also copy RAILRADAR_API_KEY from .env into SSM
python scripts/deploy_aws.py --cloudfront       # serve web/ from S3 + CloudFront (verified accounts only)
python scripts/deploy_aws.py --destroy          # remove everything it created
```

The first deploy takes about 3 minutes (10 with CloudFront). It uses `aws cloudformation package/deploy`, so
the SAM CLI is not needed.

### Ports and local adapters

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

| Port | Local adapter | AWS adapter (`adapters/aws.py`) |
|---|---|---|
| `Table` (single table, one GSI) | `LocalTable`: in-memory + JSON file | `DynamoTable`: DynamoDB, strongly consistent reads |
| `EventBus` | `LocalEventBus`: in-process, EventBridge-shaped events | `EventBridgeBus`: the `fogmode` bus (demo journeys stay in-process) |
| `Scheduler` | `LocalScheduler`, plus the dev server ticker | `EventBridgeScheduler`: one self-deleting schedule per live journey |
| `Notifier` | `LocalInboxNotifier`: shown in the UI | `CloudNotifier`: in-app inbox, optional SES email |

- **Handlers** are Lambda-shaped: `handler(event, context)` takes API Gateway proxy events or EventBridge events.
  The local dev server and local bus call exactly those functions.
- **Contract tests** (`tests/test_contracts.py`) define what every adapter must do; the DynamoDB adapter runs
  them too, against moto. `tests/test_aws.py` runs a demo and a live journey with `FOGMODE_ENV=aws` on moto's
  DynamoDB, EventBridge and Scheduler.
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
| GET / POST | `/api/trips` | list your journeys (`X-Trip-Keys: id:key,...`) / create (`mode`: `demo` or `live`; returns `owner_key` once) |
| GET / DELETE | `/api/trips/{id}` | full view (risk, explanation, alternatives, history, updates, alerts) / stop watching. Every `/api/trips/{id}...` call needs `X-Trip-Key` |
| POST | `/api/trips/{id}/sim` | demo controls: `{"action": "step" \| "run" \| "reset", "steps", "scenario"}` |
| POST | `/api/status` | running-status report: `{"train_no", "date", "delay_min", "source", "arrived"}` |
| POST | `/api/trips/{id}/settings` | sleep mode, language |
| POST | `/api/trips/{id}/switch` | move to a backup connection |
| POST | `/api/trips/{id}/made-it` | "I made it", with how long the change took |
| POST / DELETE | `/api/trips/{id}/share` | create / revoke the family link |
| GET | `/api/share/{token}` | the read-only family view |
| GET | `/api/scoreboard` | Fog Mode vs naive, calibration, forecast effect |
| GET | `/api/cost` | estimated AWS cost of one journey |
| GET | `/api/check?from=&via=&to=&date=&leg1_train=&mobility=` | how often each connection is missed in fog, safe gap, safest pick |
| GET | `/api/fog` | tonight's visibility forecast at every station |
| GET | `/api/stations?q=` | find any Indian station by code or name (English or Hindi) |
| GET | `/api/stations/{code}` | station guide: change times, help, facilities, trains; for stations off the demo routes, names, location and platforms |
| GET | `/api/railradar` | real trains on or off, requests left this month |

`/api/trains` and `/api/connections` take `&source=railradar` for real trains.

## Security

Fog Mode has no accounts or passwords, so login attacks (replay, brute force, user enumeration, session
time-outs, password reset) don't apply. What it does protect:

| Risk | What Fog Mode does |
|---|---|
| Someone else opening or changing your journey | Journey IDs are 128-bit random. Creating a journey returns a secret key once; the browser keeps it and sends it as `X-Trip-Key`. The server stores only its SHA-256 hash. A wrong or missing key gets the same 404 as a journey that doesn't exist. |
| Harvesting travellers' emails and phone numbers | `GET /api/trips` lists only the journeys whose keys the browser sends (`X-Trip-Keys`). Contacts are masked in every response (`s***@gmail.com`, `******3210`); only the notifier sees the full address. |
| Bad input | Station codes (1–6 letters), train numbers, dates and report times are checked; report times can't be in the future or over 2 days old. Bodies over 16 KB and long query values are refused. Values sent on to RailRadar are URL-escaped. |
| Cross-site calls | No `Access-Control-Allow-Origin` by default (same origin only). Set `FOGMODE_ALLOWED_ORIGINS` to allow a separate front-end origin. |
| Caching, sniffing, framing, leaks | API: `Cache-Control: no-store`, `nosniff`, `Referrer-Policy: no-referrer`. Web pages: a strict Content-Security-Policy (scripts from the site only), `X-Frame-Options: DENY`, and a Permissions-Policy that also blocks clipboard reading. Share tokens sit after the `#`, so they are never sent as a Referer. |
| Fingerprinting and Host-header tricks | The local server hides its name, has no `/docs` or `/openapi.json`, and only answers to `FOGMODE_ALLOWED_HOSTS` (default `localhost,127.0.0.1`). |
| Flooding | The local server limits each client to 600 reads and 300 changes a minute (429 with `Retry-After`). |

**On AWS** (`infra/template.yaml`): the web Lambda sends the same page headers, plus
`Strict-Transport-Security`, and serves only files that exist in `web/` (no paths built from the request).
API Gateway is HTTPS-only and throttles everything (50 requests a second, bursts of 100). The web app and API
share one origin, so no CORS is needed. With `--cloudfront`, a response headers policy sends the same
headers and the S3 bucket is private, readable only by the distribution. Each Lambda gets only the
permissions it uses; the scheduler's role can only put events on the `fogmode` bus. A WAF rate rule would add
per-client limits, but it costs money, so it is not deployed.

## Project layout

```
src/fogmode/
  engine/            core.py (estimates), states.py (alert state machine), evaluate.py (explain + alternatives)
  handlers/          api, risk_evaluator, notifier, feed_simulator, feed_poller   (Lambda-shaped)
  adapters/local.py  local table, event bus, scheduler, notifier
  adapters/aws.py    DynamoDB, EventBridge, EventBridge Scheduler, notifier (in-app inbox, optional SES)
  ports.py           the four infrastructure interfaces
  repository.py      single-table key design
  service.py         use-cases (create trip, evaluate, simulate, ingest status)
  scenarios.py       demo fog scenarios
  timetable.py       timetable lookups;  data/timetable.json (sample data)
  railradar.py       optional real trains (RailRadar client, cache, request budget)
  weather.py         Open-Meteo visibility forecast
  planner.py         before you travel: connection check, fog tonight
  directory.py       all-India station directory (names en/hi, location, sourced platform counts)
  i18n.py            English and Hindi messages, SMS length limits
  evaluation.py      scoreboard and calibration:  python -m fogmode.evaluation
  cost.py            AWS cost estimate:           python -m fogmode.cost
  devserver.py       local FastAPI server (dev only)
  replay.py          CLI: python -m fogmode.replay <scenario>
web/                 app, compare and share pages, service worker (no framework, no build step)
infra/template.yaml  the AWS stack (CloudFormation with the SAM transform)
scripts/             deploy_aws.py, make_station_directory.py, make_sample_timetable.py, make_icons.py
tests/               engine, scenarios, contracts, API, learning, weather, i18n, RailRadar, cost, planner
```

## Status

- [x] Phases 0–5: skeleton, models and sample data, risk engine, local adapters, handlers, simulator, dev server, web UI
- [x] Phase 7: edge cases (overnight rollover, overdue train, departed connection, impossible connection), README
- [x] Features 1–14 above (RailRadar is built but off until a key is set)
- [x] Phase 6: live on AWS (API Gateway, Lambda, DynamoDB, EventBridge, EventBridge Scheduler, SQS, SSM; CloudFront + S3 ready once the account is verified)

## AI tools used

This project was built with help from **Claude Code** (Anthropic) for planning, code, tests and docs.

Free data services used at run time: Open-Meteo (visibility forecast) and, optionally, RailRadar
(crowdsourced train status, unofficial).

Bundled station directory (`src/fogmode/data/stations.json`, rebuilt with
`python scripts/make_station_directory.py`): station list from
[datameet/railways](https://github.com/datameet/railways) (CC0) and [Wikidata](https://www.wikidata.org) (CC0);
platform counts from Wikidata or, for a few big stations, Wikipedia (CC BY-SA). The real-train
risk estimate uses each train's own platform from RailRadar when it is known.

## License

MIT
