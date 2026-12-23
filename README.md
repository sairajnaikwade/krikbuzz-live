# Krikbuzz Live

[![Krikbuzz CI](https://github.com/sairajnaikwade/krikbuzz-live/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/sairajnaikwade/krikbuzz-live/actions/workflows/ci.yml)

A mobile-first T10 match centre for the India AI Open Full Stack Developer Build track. Mumbai bat first and Chennai chase. The players and match are simulated. A delivery is scheduled every 2.5 seconds while the service is running. Render Free can sleep when idle.

[Deployment and verification](DEPLOY.md) · [Architecture](ARCHITECTURE.md)

## [Open the live match](https://krikbuzz-live-qgou.onrender.com)

Start as a guest. Sign up to predict the next over or join chat. Render Free may pause the simulator while idle. The public deployment uses a single worker and external PostgreSQL. Redis fan-out has been tested locally with two processes.

### Verification on 22 December 2026

| Check | Observed result |
| --- | --- |
| Public WebSockets | 50 clients × 3 live balls, 150 received. Maximum 330.3 ms, p95 299.3 ms in one warm run. Two missed deliveries replayed in order before the next live ball. |
| Predictions | Duplicate and late entries returned 409. A 10-run over yielded 10 points, matching history and both HTTP and socket standings. |
| AI and chat | Live commentary and model-assisted top-scorer answer. Friendly chat delivered, model-blocked message returned 422, rate limit returned 429. |
| Browser checks | Developer reported successful wicket notifications, offline scorecard reload and voice input on the public site. Browser permissions and speech support vary. |
| Storage | Developer confirmed mixed legacy and compact records in Aiven. Local tests passed 34/34 with each write mode. |

These results are samples. They do not establish continuous uptime or sustained peak capacity.

## Run locally

Use Python 3.12 and one Uvicorn worker. From Windows PowerShell in the repository root run

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn server:app --host 127.0.0.1 --port 8000
```

On Linux or macOS run

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn server:app
```

Open http://127.0.0.1:8000. The app creates match.sqlite on first start. For AI and admin access, set environment variables before starting. [.env.example](.env.example) lists them. The app reads the environment directly and does not auto-load .env. A local option is to install python-dotenv, copy .env.example to .env, fill it privately and append `--env-file .env` to the Uvicorn command.

## Test logins

- Guests can view the stream, scorecard and leaderboard and ask questions without an account.
- Fan test login is self-service. Use Sign in → Create account with a unique address such as fan-12345@example.test, display name and a fresh 8–128 character password. Sign out and sign in again. No email verification or predefined shared password. Use a different address for each evaluator.
- Admin login uses ADMIN_EMAIL and ADMIN_PASSWORD set privately on the host. Choose an unused email and a long, unique password. Public signups always create fans, even if a role is supplied. The contract test provisions an isolated admin and verifies 401, 403 and success. Never publish admin credentials.
- Login allows ten attempts per normalized email and client IP per rolling minute. A successful login clears that pair’s counter. The broader IP limit still applies. These limits are process-local. Authentication validation errors omit submitted values and successful token responses use Cache-Control: no-store.

## Feature status

| Area | Implementation |
| --- | --- |
| M1 | Salted scrypt passwords, opaque bearer sessions with seven-day expiry, logout and server-side roles |
| M2 | Append-only sequence, legal ball count, extras, strike, wickets, chase and scorecard |
| M3 | Ordered WebSocket replay, bounded client queues, reconnect backoff and HTTP history |
| M4 | One upcoming over, server lock, 10/3/0 points and live cumulative top 100 |
| M5 | Match chat, five attempts per rolling ten seconds per user, abuse rules plus optional model |
| M6 | Model-generated commentary templates, constrained question classification, database facts and refusals. Requires working provider for AI credit |
| M7 | Responsive views, semantic controls, keyboard focus, connection states and status regions |
| G2 | Three highlights after each innings. Model selects a third fact when available |
| Bonus | Service worker and saved scorecard after an online visit. Voice input where browser speech recognition and microphone access work. Opt-in wicket Web Push when configured and the browser has permission |
| Optional G1 | Two socket hubs via Redis Pub/Sub (local setup below) |
| Outside this build | Multiple simultaneous matches |

## Contract

Only demo exists. GET /api/health returns `{"status":"ok"}` while the simulator is healthy. POST /api/auth/signup takes email, password and name. POST /api/auth/login takes email and password. Both return token and user. Use `Authorization: Bearer <token>` for protected calls. GET /api/matches returns a matches array inside an object. Use its first item's nextPrediction to obtain the current one-based innings and over.

| Under /api/matches/demo | Method | Details |
| --- | --- | --- |
| /balls?since=42 | GET | Object with balls strictly after 42, ascending |
| /snapshot | GET | Current innings, recent chat, summary, leaderboard and configuration flag |
| /predictions | POST | Signed in. Example `{"innings":1,"over":2,"bucket":"6-10"}`. Buckets 0-5, 6-10, 11+. Locked or duplicate returns 409 |
| /predictions | GET | Signed-in user's last five picks |
| /leaderboard | GET | Public standings under leaderboard |
| /chat | POST | Signed in. Body with text. Blocked 422, limited 429, moderation outage 503 |
| /ask | POST | Body with question. Returns answer and source seq |
| /simulate | POST | Admin only. Add a delivery immediately |

Connect to `/ws?matchId=demo&since=42`. Only type ball advances the cursor. Commentary edits refer to the same seq. Other messages include chat, leaderboard and summary. For a fresh screen start at the snapshot's last sequence. A zero cursor requests the entire history, which grows continuously.

## Tests

GitHub Actions runs Ruff, the regression suite in both write formats, a PostgreSQL contract test, a Redis subscription check, two-hub replay and a 50-client loopback test on pushes and pull requests. The job uses disposable local services and no production secrets. Run it manually under Actions → Krikbuzz CI. Render deployment is independent of the test result.

Never run the tests with production database, Redis, push or AI credentials in the environment. The PostgreSQL contract requires a fresh database.


Run with the virtual environment's Python. On Windows replace python with .\.venv\Scripts\python.exe if the environment is inactive.

```sh
python -m unittest -v
python -m pip install playwright
python -m playwright install chromium
python ui_test.py
# With the server running on port 8000
python load_test.py
```

Unit and contract tests use a disposable database and mock provider responses. The browser test starts its own local server on 8031. The load test opens 50 real WebSockets, checks three common live balls per fan, then reconnects after a gap. Synchronize clocks for remote latency checks. Public deployment performance must be measured separately.

### Extended deployment checks

Run these on a deployment you control with Python 3.12 and synchronized clocks. They need no local secrets. The second command makes eight Ask requests that can consume the deployment's inference quota.

```sh
python verify_extended.py https://krikbuzz-live-qgou.onrender.com
python verify_grounding.py https://krikbuzz-live-qgou.onrender.com
```

On 23 December 2026, one warm Render run from a single client machine recorded all 1,500 receipts across 50 WebSockets for sequences 4542–4571. Raw p95 was 336.7 ms and maximum was 377.5 ms. Clock calibration put the maximum between 263.4 and 457.0 ms. The longest gap between server delivery timestamps was 2,505 ms. Reconnecting from 4571 returned 4572–4579 in order. These measurements exclude initial startup and do not establish continuous uptime.

All eight Ask responses used model classification. The script checks top scorer, sixes, score and run rate against stored data at each response sequence. It also expects refusals for attendance, a winner prediction, a fabricated score instruction and a mixed score/prediction question. All eight passed in this sample.

## AI usage log

23 December 2026 · Codex assisted with health probes, authentication regression tests, the automated CI workflow, extended live delivery measurements and AI grounding tests.

22 December 2026 · Codex assisted with the PostgreSQL adapter, Redis fan-out, clock diagnostics, prediction checks, compact storage and verification notes. The developer configured Render and Aiven and ran the public checks. Antigravity assisted with regression tests and the interface. NVIDIA Nemotron via a coding assistant helped review architecture and potential issues.

21 December 2026 · OpenAI Codex assisted with implementation of the simulator, API, interface, constrained AI adapter, testing, debugging and documentation. Browser testing identified a GET request body bug during prediction refresh. Contract tests exposed a connection lifecycle issue and an incorrect expectation about strike rotation. These were corrected and retested. Production model calls require operator credentials.

Runtime AI uses an OpenAI-compatible chat completions API. Only outcome context, question text, chat text or generated cricket facts are sent as needed. Never enter secrets or private information into chat or questions. The browser's speech service may process microphone audio. With no credentials, the app uses local commentary, question patterns, a word filter and deterministic highlights. This fallback does not demonstrate live LLM operation.

21 December 2026 · Codex assisted with socket shutdown regression coverage and NVIDIA compatibility; the provider was tested subsequently.

### Local checks (21 December 2026)

After Antigravity-assisted frontend and backend improvements and the Codex fixes above, the local suite passed 26/26 unit and integration tests. Browser smoke testing passed signup, prediction, chat, Ask, scorecard and offline reload. The native WebSocket load test passed 150/150 deliveries to 50 local fans with maximum 8.0 ms and p95 7.9 ms, followed by ordered replay of two missed deliveries and the next live ball. These are loopback measurements, and provider tests use mocked HTTP responses.

If the provider returns HTTP 410, stop the application and run `python probe_ai.py` from the virtual environment (with python-dotenv installed). This sends only a small test prompt to the configured provider, checks alternative NVIDIA models when applicable and prints the first one that returns the expected short label. Update AI_MODEL locally and restart. The adapter pauses for five minutes after HTTP 401, 403 or 410 to avoid repeated requests; restarting after correcting configuration clears the pause. Provider credentials stay in .env.

### Live AI verification (21 December 2026)

The developer's Windows local run verified the NVIDIA model `nvidia/nemotron-3.5-super-vl-120b-a12b`. `verify_live.py` reported a newly generated commentary line and returned the top-scorer answer with `source: model` and sequence 1641. The Nano model had returned HTTP 410. Actual live moderation can be checked separately using `python verify_moderation.py http://127.0.0.1:8000`. It creates a QA fan and sends one harmless chat message; the account and message remain in the database after logout. Run only on a deployment you control. The script verifies model-origin approvals and rejections, WebSocket chat reception, HTTP 429 rate limiting, and absence of blocked content from stored chat.


### Wicket notifications (bonus)

Install the updated requirements. Run `python setup_push.py` and supply a real contact email; the script generates a VAPID private key in the ignored `.env` without displaying it. Start with `python -m uvicorn server:app --env-file .env`. The Wicket alerts panel is shown on supported secure origins (HTTPS or localhost). Enable alerts, approve the browser prompt, leave the simulator running, and close the page tab. Keep the browser running for the test. A real wicket triggers encrypted Web Push via a bounded background queue. The server logs push-service acceptance; the browser/OS controls delivery and display. Opt out via the same panel. Persist the same PUSH_PRIVATE_KEY and PUSH_SUBJECT in hosting secrets; rotating the key requires fresh device subscriptions. No service credentials are committed.

Tests cover VAPID encryption with a mocked service, endpoint validation, opt-in, opt-out, wicket dispatch and expired subscription cleanup. Actual external browser push must be verified separately. This is best-effort delivery: stale notifications are skipped, queues are bounded, and unsupported browsers do not show the feature.

Developer's local live moderation run passed model-origin approval, model-origin rejection (422), 429 rate limiting, WebSocket reception and blocked-content absence. Codex assisted with the push implementation and automated tests; the developer later verified browser delivery.

## Render Free deployment

See [DEPLOY.md](DEPLOY.md) for external PostgreSQL setup and cold-start limitations. Local development uses SQLite by default. Codex assisted with the PostgreSQL adapter and free Blueprint.

## Optional two-hub demo (G1)

Use two separate processes, a dedicated Redis broker and a shared database. Start on a disposable local database, never a production database for tests. Install dependencies in the active virtual environment:

```sh
python -m pip install -r requirements.txt -r requirements-redis.txt
```

In both PowerShell terminals set `$env:KRIK_REDIS_URL="redis://127.0.0.1:6379/0"` for a running local Redis. Use the same working directory and DB_PATH for local SQLite or the same KRIK_POSTGRES_URL for PostgreSQL. For hosted Redis use a private, authenticated TLS connection (rediss://). Use a dedicated broker because Pub/Sub channels span Redis database numbers.

1. Start the only producer with `python -m uvicorn server:app --port 8000 --workers 1`.
2. After the first delivery, start the secondary with `python -m uvicorn hub:app --port 8001 --workers 1`. This instance serves only /ws and /api/health.
3. In another terminal run `python verify_hubs.py http://127.0.0.1:8000 http://127.0.0.1:8001`. It compares replay and four new deliveries on both sockets. Run load_test.py separately for latency.

The default Render Blueprint still runs one process. To enable two hubs, install the optional dependencies on both, configure both URLs privately, and route only WebSocket traffic to both hubs. Keep HTTP writes on the primary. No extra cloud resources are provisioned by this change.
