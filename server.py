import asyncio
from collections import deque
from contextlib import asynccontextmanager, closing, suppress
import hashlib
import json
import os
import secrets
import sqlite3
import storage
import ball_store
import time
from pathlib import Path
from typing import Literal
from fastapi import (
    FastAPI,
    Depends,
    HTTPException,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    Query,
)
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.security import HTTPBearer
from pydantic import BaseModel, Field, ConfigDict
import ai
import push_alerts
from cricket import start, deliver, points as points_for_bucket, BUCKETS, TEAMS, OVERS


def open_db():
    global db
    db = storage.connect()
    db.executescript("""
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY,email TEXT UNIQUE,name TEXT,salt TEXT,pw TEXT,role TEXT);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,uid INTEGER REFERENCES users,expiry INTEGER);
CREATE TABLE IF NOT EXISTS balls(seq INTEGER PRIMARY KEY,innings INTEGER,event TEXT,state TEXT);
CREATE INDEX IF NOT EXISTS by_innings ON balls(innings,seq);
CREATE TABLE IF NOT EXISTS picks(uid INTEGER REFERENCES users,innings INTEGER,over INTEGER,bucket TEXT,points INTEGER,PRIMARY KEY(uid,innings,over));
CREATE INDEX IF NOT EXISTS by_over ON picks(innings,over);
CREATE TABLE IF NOT EXISTS chat(id INTEGER PRIMARY KEY,uid INTEGER REFERENCES users,text TEXT,ts REAL);
CREATE TABLE IF NOT EXISTS push_subscriptions(endpoint TEXT PRIMARY KEY,p256dh TEXT NOT NULL,auth TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS highlights(innings INTEGER PRIMARY KEY,lines TEXT);
""")


relay_queue = None
clients = {}
# Single producer, contiguous committed events only. Older replay uses SQL.
recent_events = deque(maxlen=256)
tasks = set()
push_queue = None
limits: dict[tuple, deque] = {}
limit_windows: dict[tuple, float] = {}
_last_limit_prune = 0.0


def spawn(coro):
    t = asyncio.create_task(coro)
    tasks.add(t)
    t.add_done_callback(tasks.discard)
    return t


def one(sql, *args):
    return db.execute(sql, args).fetchone()


def latest():
    row = one("SELECT * FROM balls ORDER BY seq DESC LIMIT 1")
    return (row["seq"], ball_store.state(row["state"])) if row else (0, start())


def history(innings):
    return [
        ball_store.event(r[0])
        for r in db.execute(
            "SELECT event FROM balls WHERE innings=? ORDER BY seq", (innings,)
        )
    ]


async def close_ws(ws, code=1000):
    with suppress(WebSocketDisconnect, RuntimeError, OSError):
        await ws.close(code=code)


def broadcast(event):
    if relay_queue is not None and not relay_queue.full():
        relay_queue.put_nowait(event)
    for ws, queue in list(clients.items()):
        if queue.full():
            clients.pop(ws, None)
            spawn(close_ws(ws, code=1013))
        else:
            queue.put_nowait(event)


def leaders():
    return [dict(r) for r in db.execute("""SELECT u.id,u.name,sum(p.points) points
        FROM picks p JOIN users u ON u.id=p.uid WHERE points IS NOT NULL
        GROUP BY u.id ORDER BY points DESC,u.id LIMIT 100""")]


async def enrich(b):
    # An unavailable provider must never delay the next delivery. A later
    # attempt can reuse a validated template obtained for another delivery.
    for delay in (0, 12, 55, 250):
        if delay:
            await asyncio.sleep(delay)
        line, used = await ai.commentary(b)
        if not used:
            continue
        updated = dict(b, commentary=line, ai=True)
        with db:
            db.execute(
                "UPDATE balls SET event=? WHERE seq=?", (ball_store.save_event(updated), b["seq"])
            )
        for event in reversed(recent_events):
            if event["seq"] == b["seq"]:
                event.update(updated)
                break
        broadcast(dict(type="commentary", seq=b["seq"], commentary=line))
        return


async def summarize(innings):
    balls = history(innings)
    f = ai.facts(balls)
    label = await ai.choose(
        "Pick the most interesting third highlight for this innings.",
        f,
        ["extras", "sixes", "fours", "rate"],
        background=True,
    )
    lines = [f["score"], f["top"], f[label or "sixes"]]
    with db:
        db.execute(
            "INSERT INTO highlights VALUES (?,?) ON CONFLICT(innings) DO UPDATE SET lines=excluded.lines",
            (innings, json.dumps(lines)),
        )
    broadcast(dict(type="summary", innings=innings, lines=lines))


async def wicket_worker():
    """Deliver notifications off the simulation path with bounded concurrency."""
    while True:
        ball = await push_queue.get()
        payload = {
            "seq": ball["seq"],
            "title": "Wicket! " + ball["team"],
            "body": f"{ball['batter']} out. {ball['team']} {ball['total']}/{ball['wickets']} ({ball['overs']} ov)",
        }
        rows = db.execute(
            "SELECT endpoint, p256dh, auth FROM push_subscriptions"
        ).fetchall()
        for offset in range(0, len(rows), 8):
            if time.time() * 1000 - ball["ts"] > 45000:
                break
            batch = rows[offset : offset + 8]
            results = await asyncio.gather(
                *(
                    asyncio.to_thread(
                        push_alerts.send,
                        {
                            "endpoint": row["endpoint"],
                            "keys": {"p256dh": row["p256dh"], "auth": row["auth"]},
                        },
                        payload,
                    )
                    for row in batch
                )
            )
            with db:
                for row, expired in zip(batch, results):
                    if expired:
                        db.execute(
                            "DELETE FROM push_subscriptions WHERE endpoint=? AND auth=?",
                            (row["endpoint"], row["auth"]),
                        )


def tick():
    # No await from reading state through commit and fan-out. One event loop owns all writes.
    seq, old = latest()
    state, b = deliver(old, seq + 1)
    b.update(
        ts=int(time.time() * 1000),
        commentary=list(ai.lines(b).values())[seq % 3],
        ai=False,
    )
    cached = ai.cached_commentary(b)
    if cached:
        b.update(commentary=cached, ai=True)
    with db:
        db.execute(
            "INSERT INTO balls VALUES (?,?,?,?)",
            (seq + 1, b["innings"], ball_store.save_event(b), ball_store.save_state(state)),
        )
        if b["overEnded"]:
            # One SQL round trip regardless of fan count.
            scores = [points_for_bucket(choice, b["overRuns"]) for choice in BUCKETS]
            db.execute(
                """UPDATE picks SET points=CASE bucket
                   WHEN '0-5' THEN ? WHEN '6-10' THEN ? ELSE ? END
                   WHERE innings=? AND over=? AND points IS NULL""",
                (*scores, b["innings"], b["over"]),
            )
        if b["ended"]:
            # A successful chase or all-out can cancel a future over.
            db.execute(
                "DELETE FROM picks WHERE innings=? AND over>? AND points IS NULL",
                (b["innings"], b["over"]),
            )
    recent_events.append(b.copy())
    broadcast(b)
    if b["wicket"] and push_queue is not None and not push_queue.full():
        push_queue.put_nowait(b)
    if b["overEnded"]:
        broadcast(dict(type="leaderboard", leaderboard=leaders()))
    if b["ended"]:
        spawn(summarize(b["innings"]))
    if not cached and ai.KEY and ai.MODEL:
        spawn(enrich(b))
    return b


async def simulate():
    # Measure from tick start, so SQL time does not accumulate every over.
    clock = asyncio.get_running_loop().time
    deadline = clock() + 2.5
    while True:
        await asyncio.sleep(max(0, deadline - clock()))
        deadline = clock() + 2.5
        tick()


def digest(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=bytes.fromhex(salt), n=2**15, r=8, p=2, maxmem=67108864
    ).hex()


@asynccontextmanager
async def lifespan(app):
    global push_queue, relay_queue
    open_db()
    recent_events.clear()
    push_queue = None
    if os.getenv("ADMIN_PASSWORD") and os.getenv("ADMIN_EMAIL"):
        email = os.environ["ADMIN_EMAIL"].lower()
        salt = secrets.token_hex(16)
        pw = await asyncio.to_thread(digest, os.environ["ADMIN_PASSWORD"], salt)
        with db:
            db.execute(
                """INSERT INTO users(email,name,salt,pw,role) VALUES (?,'Admin',?,?,'admin')
                ON CONFLICT(email) DO UPDATE SET salt=excluded.salt,pw=excluded.pw WHERE users.role='admin'""",
                (email, salt, pw),
            )
        if one("SELECT role FROM users WHERE email=?", email)[0] != "admin":
            raise RuntimeError("Choose an unused admin email")
    if push_alerts.public_key():
        push_queue = asyncio.Queue(maxsize=32)
        spawn(wicket_worker())
    if os.getenv("KRIK_REDIS_URL"):
        import relay
        relay_queue = asyncio.Queue(256)
        spawn(relay.publish(relay_queue))
    tick()
    spawn(simulate())
    try:
        yield
    finally:
        # Stop writers and simulator before sending close frames or closing SQLite.
        sockets = list(clients)
        clients.clear()
        running = list(tasks)
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)
        # Do not put these close tasks in the cancelled task set.
        if sockets:
            with suppress(TimeoutError):
                async with asyncio.timeout(3):
                    await asyncio.gather(
                        *(close_ws(ws, code=1001) for ws in sockets),
                        return_exceptions=True,
                    )
        relay_queue = None
        push_queue = None
        limits.clear()
        limit_windows.clear()
        db.close()


app = FastAPI(lifespan=lifespan)
bearer = HTTPBearer(auto_error=False)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    # Default validation details can include the submitted password or whole body.
    if request.url.path.startswith("/api/auth/"):
        return JSONResponse(
            {"detail": "Check email, name and password length (8–128 characters)."},
            status_code=422,
            headers={"Cache-Control": "no-store"},
        )
    return await request_validation_exception_handler(request, exc)


class Login(BaseModel):
    email: str = Field(max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)


class Signup(Login):
    name: str = Field(min_length=1, max_length=36, pattern=r"\S")


class Pick(BaseModel):
    innings: int = Field(ge=1, le=10**9)
    over: int = Field(ge=1, le=OVERS)
    bucket: Literal["0-5", "6-10", "11+"]


class Chat(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    text: str = Field(min_length=1, max_length=280)


class Ask(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    question: str = Field(min_length=1, max_length=200)


def prune_limits(now=None):
    global _last_limit_prune
    if now is None:
        now = time.monotonic()
    for key in list(limits):
        q = limits[key]
        window = limit_windows[key]
        while q and now - q[0] >= window:
            q.popleft()
        if not q:
            limits.pop(key, None)
            limit_windows.pop(key, None)
    _last_limit_prune = now


def limit(key, n, window):
    now = time.monotonic()
    if now - _last_limit_prune >= 60 or len(limits) > 1000:
        prune_limits(now)
    q = limits.get(key)
    if q is not None:
        while q and now - q[0] >= window:
            q.popleft()
        if not q:
            limits.pop(key, None)
            limit_windows.pop(key, None)
            q = None
    if q is not None and len(q) >= n:
        raise HTTPException(429, "Slow down and try again shortly.")
    if q is None:
        q = limits[key] = deque()
    limit_windows[key] = window
    q.append(now)


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


async def user(auth=Depends(bearer)):
    row = auth and one(
        """SELECT id,name,email,role FROM sessions JOIN users ON users.id=uid
        WHERE token=? AND expiry>?""",
        token_hash(auth.credentials),
        time.time(),
    )
    if not row:
        raise HTTPException(401, "Please sign in again.")
    return dict(row)


def session(email):
    u = dict(one("SELECT id,name,email,role FROM users WHERE email=?", email))
    token = secrets.token_urlsafe(32)
    with db:
        db.execute("DELETE FROM sessions WHERE expiry<?", (time.time(),))
        db.execute(
            "INSERT INTO sessions VALUES (?,?,?)",
            (token_hash(token), u["id"], time.time() + 604800),
        )
    return dict(token=token, user=u)


password_slots = asyncio.Semaphore(3)


@app.post("/api/auth/signup")
async def signup(body: Signup, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    limit(("auth", request.client.host), 100, 60)
    email, salt = body.email.lower(), secrets.token_hex(16)
    async with password_slots:
        pw = await asyncio.to_thread(digest, body.password, salt)
    try:
        with db:
            db.execute(
                "INSERT INTO users(email,name,salt,pw,role) VALUES (?,?,?,?,'fan')",
                (email, body.name.strip(), salt, pw),
            )
    except (sqlite3.IntegrityError, storage.psycopg.errors.UniqueViolation):
        raise HTTPException(409, "Email already registered.")
    return session(email)


@app.post("/api/auth/login")
async def login(body: Login, request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    limit(("auth", request.client.host), 100, 60)
    email = body.email.lower()
    # Reserve an attempt before scrypt so parallel requests share the limit.
    attempt_key = ("login", request.client.host, email)
    limit(attempt_key, 10, 60)
    row = one("SELECT * FROM users WHERE email=?", email)
    async with password_slots:
        pw = await asyncio.to_thread(
            digest, body.password, row["salt"] if row else "00" * 16
        )
    if not row or not secrets.compare_digest(pw, row["pw"]):
        raise HTTPException(401, "Invalid email or password.")
    limits.pop(attempt_key, None)
    limit_windows.pop(attempt_key, None)
    return session(email)


@app.post("/api/auth/logout")
async def logout(auth=Depends(bearer), u=Depends(user)):
    with db:
        db.execute(
            "DELETE FROM sessions WHERE token=?", (token_hash(auth.credentials),)
        )
    return {"ok": True}


@app.get("/api/time")
async def clock():
    return JSONResponse({"ms": time.time_ns() / 1e6}, headers={"Cache-Control": "no-store"})


@app.head("/api/health", include_in_schema=False)
@app.get("/api/health")
async def health():
    last = one("SELECT event FROM balls ORDER BY seq DESC LIMIT 1")
    if not last or time.time() * 1000 - ball_store.event(last[0])["ts"] > 12000:
        raise HTTPException(503, "Simulator stalled")
    return {"status": "ok"}


def next_pick(b):
    return dict(
        innings=b["innings"] + int(b["ended"] or b["over"] == OVERS),
        over=1 if b["ended"] or b["over"] == OVERS else b["over"] + 1,
    )


@app.get("/api/matches")
async def matches():
    seq, s = latest()
    b = ball_store.event(one("SELECT event FROM balls WHERE seq=?", seq)[0])
    return {
        "matches": [
            dict(
                id="demo",
                teams=TEAMS,
                status="live",
                score=b,
                nextPrediction=next_pick(b),
            )
        ]
    }


base = "/api/matches/demo"


@app.get(base + "/snapshot")
async def snapshot():
    seq, s = latest()
    summary = one("SELECT * FROM highlights ORDER BY innings DESC LIMIT 1")
    chat = [
        dict(r)
        for r in db.execute(
            "SELECT c.id,u.name,c.text FROM chat c JOIN users u ON u.id=c.uid ORDER BY c.id DESC LIMIT 50"
        )
    ]
    return dict(
        balls=history(s["innings"]),
        leaderboard=leaders(),
        chat=chat[::-1],
        summary=json.loads(summary["lines"]) if summary else [],
        configured=bool(ai.KEY and ai.MODEL),
    )


@app.get(base + "/balls")
async def balls(since: int = Query(0, ge=0, le=2**63 - 1)):
    from fastapi.responses import StreamingResponse

    end = latest()[0]

    def stream():
        # Separate read connection for large catch-ups.
        with closing(storage.connect()) as reader:
            yield '{"balls":['
            first = True
            cursor = since
            while cursor < end:
                batch = reader.execute(
                    "SELECT seq,event FROM balls WHERE seq>? AND seq<=? ORDER BY seq LIMIT 256",
                    (cursor, end),
                ).fetchall()
                if not batch:
                    break
                yield ("" if first else ",") + ",".join(json.dumps(ball_store.event(r[1])) for r in batch)
                cursor = batch[-1][0]
                first = False
            yield "]}"

    return StreamingResponse(stream(), media_type="application/json")


@app.post(base + "/simulate")
async def manual(u=Depends(user)):
    if u["role"] != "admin":
        raise HTTPException(403, "Admin only.")
    limit(("admin", u["id"]), 5, 10)
    return tick()


@app.post(base + "/predictions")
async def predict(p: Pick, u=Depends(user)):
    b = ball_store.event(one("SELECT event FROM balls ORDER BY seq DESC LIMIT 1")[0])
    if next_pick(b) != dict(innings=p.innings, over=p.over):
        raise HTTPException(409, "Over locked. Pick the upcoming over.")
    try:
        with db:
            db.execute(
                "INSERT INTO picks VALUES (?,?,?,?,NULL)",
                (u["id"], p.innings, p.over, p.bucket),
            )
    except (sqlite3.IntegrityError, storage.psycopg.errors.UniqueViolation):
        raise HTTPException(409, "You already picked this over.")
    return p


@app.get(base + "/predictions")
async def mine(u=Depends(user)):
    return [
        dict(r)
        for r in db.execute(
            "SELECT innings,over,bucket,points FROM picks WHERE uid=? ORDER BY innings DESC,over DESC LIMIT 5",
            (u["id"],),
        )
    ]


@app.get(base + "/leaderboard")
async def leaderboard():
    return {"leaderboard": leaders()}


@app.get(base + "/push/config")
async def push_config():
    key = push_alerts.public_key()
    return {"enabled": bool(key), "publicKey": key}


@app.post(base + "/push/subscribe")
async def push_subscribe(body: push_alerts.Subscription, request: Request):
    limit(("push", request.client.host), 20, 60)
    if not push_alerts.public_key():
        raise HTTPException(503, "Wicket alerts are not configured.")
    with db:
        if not one("SELECT 1 FROM push_subscriptions WHERE endpoint=?", body.endpoint):
            count = one("SELECT count(*) FROM push_subscriptions")[0]
            if count >= 250:
                raise HTTPException(503, "Alerts capacity reached.")
        db.execute(
            """INSERT INTO push_subscriptions VALUES (?,?,?)
               ON CONFLICT(endpoint) DO UPDATE SET p256dh=excluded.p256dh, auth=excluded.auth""",
            (body.endpoint, body.keys.p256dh, body.keys.auth),
        )
    return {"ok": True}


@app.post(base + "/push/unsubscribe")
async def push_unsubscribe(body: push_alerts.Subscription, request: Request):
    limit(("push", request.client.host), 20, 60)
    with db:
        db.execute(
            "DELETE FROM push_subscriptions WHERE endpoint=? AND auth=?",
            (body.endpoint, body.keys.auth),
        )
    return {"ok": True}


@app.post(base + "/chat")
async def chat(body: Chat, u=Depends(user)):
    limit(("chat", u["id"]), 5, 10)
    allowed, source = await ai.moderate_details(body.text)
    if allowed is None:
        raise HTTPException(503, "Moderation unavailable. Please retry.")
    if not allowed:
        raise HTTPException(
            422, "Please keep chat respectful.", headers={"X-Moderation-Source": source}
        )
    with db:
        key = db.execute(
            "INSERT INTO chat(uid,text,ts) VALUES (?,?,?) RETURNING id",
            (u["id"], body.text, time.time()),
        ).fetchone()[0]
    event = dict(
        type="chat", name=u["name"], text=body.text, id=key, moderationSource=source
    )
    broadcast(event)
    return event


@app.post(base + "/ask")
async def ask(body: Ask, request: Request):
    limit(("ask", request.client.host), 30, 60)
    innings = latest()[1]["innings"]
    data = history(innings)
    answer, source = await ai.answer_details(body.question, data)
    return dict(answer=answer, seq=data[-1]["seq"], source=source)


@app.websocket("/ws")
async def socket(
    ws: WebSocket, matchId: str, since: int = Query(0, ge=0, le=2**63 - 1)
):
    await ws.accept()
    end = recent_events[-1]["seq"] if recent_events else latest()[0]
    if since > end and recent_events:
        # A secondary can lag the HTTP snapshot by one Redis message.
        end = latest()[0]
    if matchId != "demo" or since > end:
        return await close_ws(ws, code=1008)
    queue = clients[ws] = asyncio.Queue(512)

    # Capture a stable slice before any await, so simultaneous reconnects
    # do not each block the event loop on a remote PostgreSQL query.
    cached = ()
    if since < end and recent_events and end == recent_events[-1]["seq"] and since >= recent_events[0]["seq"] - 1:
        cached = tuple(e for e in recent_events if e["seq"] > since)

    async def sender():
        cursor = since
        try:
            for event in cached:
                await ws.send_json(event)
                cursor = event["seq"]
            while cursor < end:
                rows = db.execute(
                    "SELECT seq,event FROM balls WHERE seq>? AND seq<=? ORDER BY seq LIMIT 128",
                    (cursor, end),
                ).fetchall()
                if not rows:
                    break
                for cursor, event in rows:
                    await ws.send_json(ball_store.event(event))
                await asyncio.sleep(0)
            while True:
                item = await queue.get()
                if item["type"] == "ball" and item["seq"] <= end:
                    continue
                await ws.send_json(item)
        except (WebSocketDisconnect, RuntimeError, OSError):
            clients.pop(ws, None)
            await close_ws(ws, code=1001)

    writer = spawn(sender())
    try:
        while True:
            await ws.receive_text()
    except (WebSocketDisconnect, RuntimeError, OSError):
        pass
    finally:
        clients.pop(ws, None)
        writer.cancel()
        with suppress(asyncio.CancelledError):
            await writer


app.mount("/", StaticFiles(directory=Path(__file__).parent / "web", html=True))
