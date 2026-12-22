# Architecture

```mermaid
flowchart TD
  C[Mobile browser] -->|HTTP| A[FastAPI routes]
  C -->|last seq| H[WebSocket hub]
  T[2.5 second timer] --> E[Cricket engine]
  A -->|admin only| E
  E --> D[(SQLite WAL or PostgreSQL)]
  A <--> D
  D -->|committed events and replay| H
  H -->|ordered queue per socket| C
  H -->|optional publish| R[Redis Pub/Sub]
  R --> S[Secondary WebSocket hub]
  D -->|gap recovery| S
  S --> C
  E -->|background task| L[AI adapter]
  A -->|ask and moderate| L
  L -->|validated commentary| D
  L <--> M[Model provider]
```

## Data model

One logical match, demo. Users have unique normalized emails, salted password hashes and roles. Sessions store a token digest, user ID and expiry. Balls use a monotonic integer primary key, an innings index, public event JSON and private post-delivery state. Saving the pair of batters, target, legal count and over subtotal lets a restart continue without replaying months of history. Chat rows have an ID, author, text and timestamp. Picks are keyed by (user, innings, over). A null score means pending. Highlights store three strings per completed innings.

## Delivery and replay

One process owns the simulator and writes. No coroutine yields between reading the prior state, committing the ball and points, and enqueueing fan events. Auth hashing runs in bounded background threads. A slow reader gets a bounded backlog of 512 messages and a 1013 close on overflow.

For example, a phone saw 91 and the server has 96. The socket records 96 and registers its live queue without an intervening await. Its sender reads 92 through 96 from the database in order. If 97 arrives during those sends it waits in the queue. The same writer then drains live events. The client ignores repeated seq and reconnects on a gap. Chat and standings refresh separately. A commentary edit never advances the ball cursor. This provides ordered catch-up with client deduplication. On a full page load the app requests a current-innings snapshot.

## Cricket and predictions

Each six legal balls advances the over. A wide or simplified no-ball adds one extra and no legal ball. Runs off the bat exclude extras. Odd batting runs swap strike and a completed over swaps it again. Run rate is runs × 6 / legal balls, displayed as zero before the first legal ball. Only simple dismissals are simulated. Free hits, byes and run-outs are outside the simulator.

Odd innings start a new game. Even innings chase the previous total plus one. The innings counter stays unique across loops. The display maps it to first or second innings. The first delivery, even an extra, locks the current over. During over 10, picks target over 1 of the next innings. An early finish voids unplayed overs and settles a started partial over. Points use distance between bucket indices. Leaderboard totals accumulate across loops. Only the server computes scores.

## AI boundaries

On a cache miss, the ball commits with a factual local line. An asynchronous task asks for a template containing EVENT and one or more of DUEL, SCORE and OVER. Whitelisted words and slot names prevent the model introducing player names and numeric totals. Valid wording is cached for one hour by outcome and innings-end flag. Code inserts only that ball's values, saves the line and sends a commentary edit. Invalid responses leave the original line. A template may still be awkward. A model request never holds up the simulator. A per-process rolling request budget leaves headroom for interactive requests. The NVIDIA Nemotron adapter disables thinking for short responses. Ask reports its actual source along with the event sequence.

Ask snapshots one innings before calling the model. The model can select an intent, including unknown. The application generates every answer from stored batting runs and delivery facts. A model can misclassify a question, but its prose and numbers never enter an answer. Explicit abuse is rejected locally. The configured moderator must return allow before anything else is published. An outage returns 503 for unchecked messages. Without configuration the weaker local filter runs alone.

## Capacity and failure modes

At 100,000 fans a single worker's socket memory, network egress and JSON encoding are likely bottlenecks. At 500 bytes per ball the raw payload alone is about 50 MB per broadcast before TLS and commentary. A second worker today would create two timers and split the fan queues and rate limits.

To scale, use a fenced single producer, partitioned PostgreSQL events and a transactional outbox, Redis pub/sub for live distribution, shared limits, and multiple stateless socket hubs. Subscribe before reading the replay watermark and discard duplicate seq. Recover pub/sub gaps from durable storage. Serialize each ball once per hub, isolate slow sockets, batch leaderboard writes and load-test reconnection storms. The outbox, fencing, partitioning and shared limits remain proposed changes.

SQLite on a local disk keeps the demo simple. Synchronous writes can stall the event loop under disk pressure. At 2.5 seconds per ball there are 34,560 rows per day. Monitor disk growth, provider quota and simulator health, keep backups, and avoid repeatedly loading from seq 0. The in-memory limits reset on restart. Session storage is accessible to same-origin scripts, so user-provided strings render as text and no remote scripts are loaded.


## Wicket Web Push

Subscription endpoints accept only HTTPS URLs for recognized browser push services and validate the encryption keys. The subscription data stays in the database and is excluded from match APIs and WebSocket broadcasts. A bounded queue receives wicket events after the ball is committed. One background worker sends encrypted VAPID-authenticated messages in batches of eight via the browser push service; invalid or expired endpoints are removed, and old events are skipped after 45 seconds. The service worker displays the notification and focuses or opens the match on click. Delivery is best effort and depends on permission, the browser and OS, an available push service, and stable hosting secrets.

## Render Free storage

The single worker uses storage.py to select external PostgreSQL via KRIK_POSTGRES_URL. Writes use explicit transactions and replay uses bounded batches. Synchronous database calls can delay fan-out over a slow network. Keep the database close to the service and measure latency on the public URL. Render sleep pauses the simulator. Restart resumes from the last committed delivery. This design still requires one active producer.

## Two-process WebSocket mode

The primary commits and queues locally before an independent publisher sends events to Redis. The secondary subscribes before reading the SQL watermark. It ignores duplicate balls, reads gaps in batches of 256 and checks SQL on a stale feed or broker reconnect. Each hub performs its own ordered per-socket replay. Only the primary runs the simulator, account routes, chat moderation, prediction settlement and push worker.

The publisher queue is bounded. On overflow or broker loss, secondary delivery can lag. Durable ball history allows catch-up. Transient chat, commentary and leaderboard updates may require a snapshot refresh. This is horizontal socket fan-out, with no automatic producer failover. Keep the primary at one worker. The default deployment leaves Redis off.

## Storage budget and compatibility

Every delivery retains its sequence, innings, event and engine state. Version 1 stores JSON arrays with fixed field order to avoid repeating keys. Unknown field sets use full JSON objects. HTTP, WebSocket and Redis messages still use named fields. No retention cutoff or bulk rewrite is required.

Deploy compatible readers to every process first. Then set KRIK_COMPACT=1 on the primary to enable compact writes. Unset it to resume legacy writes. Keep the compatible readers even after disabling compact writes. Older releases cannot decode arrays.

A local PostgreSQL 16 sample of 20,000 generated deliveries with initial commentary used 14,704,640 bytes with legacy encoding and 6,316,032 bytes with compact encoding, including both indexes. Actual use varies with updates, vacuum, other tables and provider overhead. Monitor Aiven storage. Inspect without exposing rows using:

```sql
SELECT pg_size_pretty(pg_database_size(current_database())) AS database_size,
       pg_size_pretty(pg_total_relation_size('balls')) AS balls_with_indexes;
```

### Timing and commentary recovery

The simulator schedules each next tick from the previous tick start on a monotonic clock. A 400 ms database operation leaves approximately 2.1 seconds to wait. Settlement uses one SQL UPDATE for all three buckets per over. Scheduling cannot prevent pauses during hosting sleep, restart or long synchronous database operations.

A fresh, validated model template is filled with the current ball's facts before the initial broadcast. A cache miss sends a factual fallback immediately and starts generation outside the scoring path. After unsuccessful attempts, retries wait 12, 55 and 250 seconds under the existing provider budget. A successful edit keeps the same sequence. Retries are in memory, so a restart or prolonged outage can leave the fallback in history.
