<p align="center">
  <img src="web/icon.svg" width="64" height="64" alt="">
</p>

<h1 align="center">Krikbuzz Live</h1>

<p align="center">
  A mobile-first cricket match centre with ball-by-ball replay, over predictions and AI commentary.
</p>

<p align="center">
  <a href="https://krikbuzz-live-qgou.onrender.com/"><strong>Watch the live match</strong></a> ·
  <a href="https://krikbuzz-live-qgou.onrender.com/docs">API explorer</a> ·
  <a href="ARCHITECTURE.md">Architecture</a> ·
  <a href="DEPLOY.md">Deployment</a>
</p>

<p align="center">
  <a href="https://github.com/sairajnaikwade/krikbuzz-live/actions/workflows/ci.yml"><img src="https://github.com/sairajnaikwade/krikbuzz-live/actions/workflows/ci.yml/badge.svg?branch=main" alt="Krikbuzz CI"></a>
</p>

Mumbai bat first. Chennai chase. When the chase ends, a new T10 match starts with the next sequence number. The `demo` simulator schedules a delivery every 2.5 seconds while the server is running. All players and results are simulated.

**Try it as a guest.** Open the [match centre](https://krikbuzz-live-qgou.onrender.com/), ask “Who is the top scorer?” and compare the answer with the scorecard. Switch to the live feed, disconnect briefly and reconnect to watch missed deliveries arrive in order.

> The public demo runs on Render Free with Aiven PostgreSQL. The service can sleep when idle, which pauses the simulator and may delay the first request.

## What fans can do

| Feature | Behaviour |
| --- | --- |
| Follow the match | Track runs, wickets, legal overs, run rate and chase requirements. Filter the feed by wickets or boundaries and inspect batting, bowling and over-by-over charts. |
| Predict the next over | Pick `0-5`, `6-10` or `11+` once before the first delivery, including a wide or no-ball. An exact pick earns 10 points, an adjacent pick earns 3 and a miss earns 0. The top 100 update live. |
| Join the chat | Signed-in fans get five attempts per rolling ten seconds. Blocked messages stay out of chat history. |
| Ask the match | Ask about the current innings by text or voice. Each answer includes the delivery sequence used to calculate it. |
| Catch up | Read three highlights at innings end, enable wicket alerts or reopen the saved scorecard offline after an online visit. |

## Quick start

Use **Python 3.12**. The default setup creates `match.sqlite` on first launch. It runs without API keys, Redis or a frontend build step.

```sh
git clone https://github.com/sairajnaikwade/krikbuzz-live.git
cd krikbuzz-live
```

**Windows PowerShell**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn server:app --workers 1
```

**macOS or Linux**

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn server:app --workers 1
```

Open the [local match](http://127.0.0.1:8000/) or [interactive API docs](http://127.0.0.1:8000/docs). Keep one worker because each application process starts its own simulator.

### Test logins

| Role | How to try it |
| --- | --- |
| Guest | Open the match directly. Scores, history, standings and Ask are public. |
| Fan | Choose **Sign in → Create account**. Use a display name, a unique email such as `fan-48291@example.test` and a fresh password of 8–128 characters. Sign out and back in to test login. |
| Admin | Set `ADMIN_EMAIL` to an unused address and `ADMIN_PASSWORD` to a strong private password before startup. Sign in with those credentials to test manual delivery. |

Public signup always creates a fan. The server checks roles, hashes passwords with scrypt and issues opaque bearer tokens that expire after seven days. Logout revokes the current session.

### Configuration

Copy [.env.example](.env.example) to `.env` for optional features. Keep it private. Append `--env-file .env` to the startup command to load it explicitly.

| Variables | Purpose |
| --- | --- |
| `DB_PATH`, `KRIK_POSTGRES_URL` | Use local SQLite or supply a PostgreSQL connection URI. Set `REQUIRE_POSTGRES=1` on Render to prevent accidental SQLite fallback. |
| `KRIK_COMPACT=1` | Write compact delivery records. The reader supports both storage formats. |
| `AI_URL`, `AI_MODEL`, `AI_KEY`, `AI_MAX_RPM` | Configure an OpenAI-compatible chat completions endpoint and request budget. The example uses NVIDIA Nemotron. |
| `PUSH_PRIVATE_KEY`, `PUSH_SUBJECT` | Run `python setup_push.py` to configure VAPID locally. Preserve the same key across deployments. |
| `KRIK_REDIS_URL` | Enable Redis Pub/Sub for the optional second WebSocket hub. |

Wicket alerts require HTTPS or localhost and notification permission. Voice input depends on browser speech recognition and microphone access. The browser's speech service may process audio.

## How a delivery reaches the browser

1. [cricket.py](cricket.py) advances the innings. Every delivery gets a sequence number, but only legal deliveries advance the over.
2. [server.py](server.py) persists the delivery, settles eligible predictions and queues events for connected fans. [storage.py](storage.py) handles SQLite and PostgreSQL.
3. [web/app.js](web/app.js) renders the score immediately. Commentary runs in the background and updates the existing delivery by `seq`.

**Reconnect example.** A fan disconnects after sequence 42. When they reconnect, the server is at 45. The hub registers a queue and captures the replay boundary before yielding. It sends 43, 44 and 45 from recent events or storage, then drains queued live deliveries starting at 46. Each socket has a 512-message queue. A slow consumer that fills it reconnects from its last processed sequence.

### How AI uses match data

[ai.py](ai.py) separates wording and intent from score calculations.

- **Commentary** uses validated, reusable phrases. Names, outcomes and numbers come from the delivery.
- **Ask** lets the model select a supported intent. Python calculates the answer from stored deliveries at the returned `seq`. Unknown intents receive a refusal. For a top-score tie, the answer includes every tied batter.
- **Moderation** applies local rules and, when configured, requires model approval. If the configured moderator is unavailable, chat returns `503`.
- **Innings wrap** shows the score and top scorer, then lets the model choose a third recorded statistic.

Without credentials the app uses local phrases, question patterns, a word filter and deterministic highlights. Configured providers may receive question text, chat messages or cricket facts. Avoid sending private information. If a configured model returns `410`, run `python probe_ai.py` to test provider availability before changing `AI_MODEL`.

## API reference

The only match ID is `demo`. Send JSON request bodies and use `Authorization: Bearer <token>` for protected routes.

| Method | Path | Request or result |
| --- | --- | --- |
| GET | `/api/health` | `{"status":"ok"}` when healthy. Returns `503` if the latest delivery is missing or over 12 seconds old. |
| POST | `/api/auth/signup` | Send `email`, `password`, `name`. Returns `token` and `user`. |
| POST | `/api/auth/login` | Send `email` and `password`. Returns `token` and `user`. |
| POST | `/api/auth/logout` | Revoke the supplied bearer token. |
| GET | `/api/matches` | Read `matches[0].nextPrediction` for the upcoming innings and over. |

The following paths are relative to `/api/matches/demo`.

| Method | Path | Request or result |
| --- | --- | --- |
| GET | `/snapshot` | Current innings, recent chat, leaderboard, highlights and AI configuration flag |
| GET | `/balls?since=42` | All deliveries after sequence 42 in ascending order, under `balls` |
| POST | `/predictions` | Signed in. Example body `{"innings":1,"over":2,"bucket":"6-10"}`. Duplicate or locked picks return `409`. |
| GET | `/predictions` | Signed-in user's five most recent picks |
| GET | `/leaderboard` | Public standings under `leaderboard` |
| POST | `/chat` | Signed in. Send `{"text":"Great over!"}`. Blocked messages return `422` and rate limits return `429`. |
| POST | `/ask` | Send `{"question":"Who is the top scorer?"}`. Returns `answer`, `seq` and `source`. |
| POST | `/simulate` | Admin only. Generate one delivery immediately. |

**WebSocket** · Connect to `/ws?matchId=demo&since=42`. On first load use the last ball's `seq` from the snapshot. Only `type: "ball"` advances the cursor. A zero cursor requests the entire history.

## Verification

### Public deployment · 23 December 2026

One warm run from a single client machine measured 30 consecutive deliveries across 50 WebSockets.

| Measurement | Observed result |
| --- | --- |
| Received | **1,500 / 1,500** across sequences 4542–4571 |
| Raw latency | p50 247.5 ms · p95 336.7 ms · p99 376.6 ms · max 377.5 ms |
| Estimated maximum after clock calibration | 263.4–457.0 ms |
| Longest interval between deliveries | 2,505 ms |
| Reconnect from 4571 | 4572–4579 received in order |
| Ask | 4 recorded-stat answers and 4 refusals passed with model classification |

These measurements exclude cold starts. They describe one run and do not establish sustained capacity or uptime. Earlier live checks also verified prediction locking and settlement, chat delivery, moderation and rate limits.

### Run the tests

Use the virtual environment's Python. Keep production credentials out of the test environment. The browser test starts its own local server on port 8031.

```sh
python -m unittest discover -v
python -m pip install playwright
python -m playwright install chromium
python ui_test.py
```

[GitHub Actions](.github/workflows/ci.yml) runs Ruff, both SQLite write formats, a PostgreSQL contract test, Redis fan-out across two hubs and a 50-client loopback test. It uses disposable services. Render deploys independently.

<details>
<summary><strong>Repeat the live checks</strong></summary>

Run against a deployment you control with synchronized clocks. Substitute your own origin as needed. The grounding check sends eight questions and may consume inference quota.

```sh
python verify_extended.py https://krikbuzz-live-qgou.onrender.com
python verify_grounding.py https://krikbuzz-live-qgou.onrender.com
python verify_live.py https://krikbuzz-live-qgou.onrender.com
```

For a shorter local run, start the app on port 8000 and run `python load_test.py`. The following checks create QA accounts and leave chat or prediction records. Use a disposable instance with model access for moderation.

```sh
python verify_moderation.py http://127.0.0.1:8000
python verify_predictions.py http://127.0.0.1:8000
```

</details>

<details>
<summary><strong>Run two WebSocket hubs with Redis</strong></summary>

The public Blueprint runs one worker. To reproduce the two-hub setup locally, install `python -m pip install -r requirements-redis.txt` alongside the standard dependencies. Start a dedicated Redis instance and set `KRIK_REDIS_URL=redis://127.0.0.1:6379/0` in both server environments. Use the same database and working directory.

1. Start the sole simulator and HTTP API with `python -m uvicorn server:app --port 8000 --workers 1`.
2. After the first delivery, run `python -m uvicorn hub:app --port 8001 --workers 1` in another terminal.
3. Run `python verify_hubs.py http://127.0.0.1:8000 http://127.0.0.1:8001` to compare replay and four new deliveries.

The secondary serves only WebSockets and health checks. Keep HTTP writes on the primary. See [Architecture](ARCHITECTURE.md) for the data model and trade-offs.

</details>

<details>
<summary>Development notes</summary>

**AI usage log**

| Date | Development assistance |
| --- | --- |
| 21 Dec 2026 | OpenAI Codex assisted with the simulator, API, browser client, provider adapter, push notifications, tests and documentation. Browser testing exposed a GET request body bug during prediction refresh. |
| 22 Dec 2026 | Codex assisted with PostgreSQL, Redis, compact storage, deployment and live checks. Antigravity assisted with UI and regression tests. NVIDIA Nemotron helped review the architecture. The developer configured Render and Aiven and verified browser features. |
| 23 Dec 2026 | Codex assisted with authentication tests, health checks, CI, extended WebSocket measurements, Ask verification and this README. |
| 24 Dec 2026 | Codex assisted with mobile keyboard navigation, contrast, accessible delivery labels and browser regression checks. |
| 25 Dec 2026 | Codex assisted with release verification and the deployment troubleshooting guide. |

</details>

Built for the India AI Open · Full Stack Developer Build track.
