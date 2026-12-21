"use strict";
const $ = (id) => document.getElementById(id);
const base = "/api/matches/demo";
const dialog = document.querySelector("dialog");
let session = JSON.parse(sessionStorage.getItem("session"));
let data = JSON.parse(localStorage.getItem("snapshot"));
let picks = [],
  signup = false,
  socket,
  retry = 500,
  reconnectTimer = null,
  next;
const latest = () => data?.balls.at(-1);
const text = (id, value) => ($(id).textContent = value);
function node(tag, value) {
  const el = document.createElement(tag);
  el.textContent = value;
  return el;
}
async function api(path, body, auth = false) {
  const headers = { "Content-Type": "application/json" };
  if (auth && session) headers.Authorization = "Bearer " + session.token;
  const r = await fetch(path, {
    headers,
    method: body ? "POST" : "GET",
    body: body ? JSON.stringify(body) : undefined,
    cache: "no-store",
  });
  if (auth && r.status === 401) setUser(null);
  const json = await r.json();
  if (!r.ok)
    throw Error(
      typeof json.detail === "string"
        ? json.detail
        : "Check your input and try again.",
    );
  return json;
}
function chip(code) {
  const el = node("i", code === "blank" ? "" : code);
  el.dataset.code = code;
  el.setAttribute(
    "aria-label",
    { W: "Wicket", Nb: "No ball", Wd: "Wide", blank: "Pending" }[code] ||
      code + " runs",
  );
  return el;
}
function table(id, rows) {
  const t = document.createElement("table");
  rows.forEach((row, i) => {
    const tr = t.insertRow();
    for (const value of row) tr.append(node(i ? "td" : "th", value));
  });
  $(id).replaceChildren(t);
}
function renderFeed() {
  const rows = data.balls
    .slice()
    .reverse()
    .map((b) => {
      const row = node("div", "");
      row.className = "entry";
      row.append(
        node("small", b.over - 1 + "." + b.ball),
        chip(b.code),
        node("span", b.commentary),
      );
      return row;
    });
  $("feed").replaceChildren(...rows);
}
function score() {
  const b = latest();
  text("team", b.team + " · " + (b.innings % 2 ? "1st" : "2nd") + " innings");
  text("score", b.total + "/" + b.wickets);
  text("overs", b.overs + " / 10 ov");
  let info = b.target
    ? "Need " +
      Math.max(0, b.target - b.total) +
      " from " +
      (60 - b.legalBalls) +
      " balls"
    : "Batting first";
  if (b.ended)
    info = !b.target
      ? "Target " + (b.total + 1)
      : b.total >= b.target
        ? "Chennai win"
        : b.total === b.target - 1
          ? "Tie"
          : "Mumbai win";
  text("situation", "CRR " + b.runRate.toFixed(2) + "  ·  " + info);
  const over = data.balls.filter((x) => x.over === b.over);
  const chips = over.map((x) => chip(x.code));
  for (let i = over.filter((x) => x.legal).length; i < 6; i++)
    chips.push(chip("blank"));
  $("recent").replaceChildren(...chips);
  text("sum", b.overRuns + " runs");
  const batters = new Map();
  for (const x of data.balls) {
    const row = batters.get(x.batter) || [x.batter, 0, 0, 0, 0];
    row[1] += x.bat;
    row[2] += Number(x.legal);
    row[3] += Number(x.bat === 4);
    row[4] += Number(x.bat === 6);
    if (x.wicket) row[0] += " (out)";
    batters.set(x.batter, row);
  }
  table("card", [
    ["Batter", "R", "B", "4s", "6s"],
    ...batters.values(),
    ["Extras", b.extras],
    ["Total", b.total + "/" + b.wickets],
  ]);
  renderFeed();
  next =
    b.ended || b.over === 10
      ? { innings: b.innings + 1, over: 1 }
      : { innings: b.innings, over: b.over + 1 };
  renderPicks();
}
function renderPicks() {
  if (!next) return;
  text(
    "next",
    (next.over === 1 ? "Next innings · " : "") + "Over " + next.over,
  );
  const pick = picks.find(
    (p) => p.innings === next.innings && p.over === next.over,
  );
  for (const btn of $("choices").children) {
    btn.disabled = Boolean(pick);
    btn.classList.toggle("chosen", pick?.bucket === btn.textContent);
  }
  const prev = picks.find((p) => p.points !== null);
  text(
    "result",
    [
      pick ? "Locked in · " + pick.bucket + " runs" : "",
      prev ? "Last result +" + prev.points + " pts" : "",
    ]
      .filter(Boolean)
      .join(" · "),
  );
}
function sidebar() {
  const msgs = $("messages");
  const atBottom = msgs.scrollTop + msgs.clientHeight >= msgs.scrollHeight - 30;
  msgs.replaceChildren(
    ...data.chat.map((m) => {
      const row = node("div", "");
      row.append(node("b", m.name), m.text);
      return row;
    }),
  );
  if (!data.chat.length)
    msgs.append(node("p", "No messages yet. Start the conversation."));
  if (atBottom) msgs.scrollTop = msgs.scrollHeight;
  table("ranks", [
    ["Rank", "Fan", "Pts"],
    ...data.leaderboard.map((u, i) => [i + 1, u.name, u.points]),
  ]);
  if (!data.leaderboard.length)
    text("ranks", "Scores appear after the first predicted over.");
  $("highlights").hidden = !data.summary.length;
  $("highlights")
    .querySelector("div")
    .replaceChildren(...data.summary.map((s) => node("p", s)));
  text(
    "mode",
    data.configured
      ? "AI enabled · Current innings"
      : "Local answers · Current innings",
  );
}
function save() {
  try {
    localStorage.setItem(
      "snapshot",
      JSON.stringify({ ...data, chat: [], leaderboard: [] }),
    );
  } catch {}
}
function receive(e) {
  if (e.type === "ball") {
    if (e.seq <= latest().seq) return;
    if (e.seq !== latest().seq + 1) return socket.close();
    if (e.innings !== latest().innings) {
      data.balls = [];
      text("answer", "");
    }
    data.balls.push(e);
    score();
    save();
    if (e.overEnded) loadPicks();
  } else if (e.type === "commentary") {
    const b = data.balls.find((x) => x.seq === e.seq);
    if (b) {
      b.commentary = e.commentary;
      renderFeed();
    }
  } else {
    if (e.type === "chat" && !data.chat.some((m) => m.id === e.id))
      data.chat = [...data.chat, e].slice(-50);
    if (e.type === "summary") data.summary = e.lines;
    if (e.type === "leaderboard") {
      data.leaderboard = e.leaderboard;
      loadPicks();
    }
    sidebar();
  }
}
async function connect() {
  try {
    if (!data || !socket) {
      data = await api(base + "/snapshot");
      score();
      sidebar();
      save();
    }
    const url = new URL("/ws", location.href);
    url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
    url.search = "matchId=demo&since=" + latest().seq;
    const ws = (socket = new WebSocket(url));
    ws.onmessage = (event) => receive(JSON.parse(event.data));
    ws.onopen = async () => {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
      retry = 500;
      text("status", "Live");
      $("status").className = "live";
      loadPicks();
      // Refresh non-ball events missed between snapshot and subscription.
      try {
        const fresh = await api(base + "/snapshot");
        if (ws !== socket) return;
        const chats = new Map(
          [...fresh.chat, ...data.chat].map((m) => [m.id, m]),
        );
        data.chat = [...chats.values()].sort((a, b) => a.id - b.id).slice(-50);
        data.leaderboard = fresh.leaderboard;
        data.summary = fresh.summary;
        sidebar();
      } catch {}
    };
    ws.onclose = (e) => {
      if (e.code === 1008) socket = null;
      reconnect();
    };
  } catch {
    reconnect();
  }
}
function reconnect() {
  $("status").className = "";
  text("status", latest() ? "Offline · Saved score" : "Retrying…");
  clearTimeout(reconnectTimer);
  reconnectTimer = setTimeout(connect, retry);
  retry = Math.min(8000, retry * 2);
}
function setUser(value) {
  session = value;
  sessionStorage.setItem("session", JSON.stringify(value));
  text("account", value ? "Sign out" : "Sign in");
  picks = [];
  renderPicks();
  if (value) loadPicks();
}
async function loadPicks() {
  const current = session;
  if (!current) return;
  try {
    const rows = await api(base + "/predictions", null, true);
    if (session === current) {
      picks = rows;
      renderPicks();
    }
  } catch (e) {
    text("result", e.message);
  }
}
$("account").onclick = async () => {
  if (!session) return dialog.showModal();
  try {
    await api("/api/auth/logout", {}, true);
  } finally {
    setUser(null);
  }
};
$("switch").onclick = () => {
  signup = !signup;
  $("auth").elements.name.parentElement.hidden = !signup;
  $("auth").elements.name.required = signup;
  $("auth").elements.password.autocomplete = signup
    ? "new-password"
    : "current-password";
  text("title", signup ? "Create account" : "Sign in");
  text("submit", $("title").textContent);
  text(
    "switch",
    signup ? "Already registered? Sign in" : "New here? Create account",
  );
  text("err", "");
};
$("close").onclick = () => dialog.close();
$("auth").onsubmit = async (e) => {
  e.preventDefault();
  $("submit").disabled = true;
  try {
    setUser(
      await api(
        "/api/auth/" + (signup ? "signup" : "login"),
        Object.fromEntries(new FormData(e.target)),
      ),
    );
    dialog.close();
    e.target.reset();
    text("err", "");
  } catch (err) {
    text("err", err.message);
  } finally {
    $("submit").disabled = false;
  }
};
for (const button of $("choices").children)
  button.onclick = async () => {
    if (!session) return dialog.showModal();
    try {
      await api(
        base + "/predictions",
        { ...next, bucket: button.textContent },
        true,
      );
      await loadPicks();
    } catch (e) {
      text("result", e.message);
    }
  };
$("chat").onsubmit = async (e) => {
  e.preventDefault();
  if (!session) return dialog.showModal();
  const box = e.target.elements[0];
  try {
    text("notice", "Sending…");
    receive(await api(base + "/chat", { text: box.value }, true));
    box.value = "";
    text("notice", "");
  } catch (err) {
    text("notice", err.message);
  }
};
$("question").onsubmit = async (e) => {
  e.preventDefault();
  const field = e.target.elements[0];
  text("answer", "Checking the scorecard…");
  try {
    const result = await api(base + "/ask", { question: field.value });
    text("answer", result.answer + " · #" + result.seq);
    field.value = "";
  } catch (err) {
    text("answer", err.message);
  }
};
function ask(question) {
  $("question").elements[0].value = question;
  $("question").requestSubmit();
}
for (const btn of $("suggest").children)
  btn.onclick = () => ask(btn.textContent);
const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
if (Speech) {
  $("voice").hidden = false;
  $("voice").onclick = () => {
    const mic = new Speech();
    mic.lang = "en-IN";
    mic.onresult = (e) => ask(e.results[0][0].transcript);
    mic.onerror = () =>
      text("answer", "Voice unavailable. Type your question instead.");
    mic.onnomatch = mic.onerror;
    mic.start();
    text("answer", "Listening…");
  };
}
const tabs = document.querySelectorAll("nav button");
tabs.forEach(
  (btn, i) =>
    (btn.onclick = () =>
      tabs.forEach((tab, j) => {
        tab.setAttribute("aria-pressed", i === j);
        $(["feed", "card", "ranks"][j]).hidden = i !== j;
      })),
);
if (data) {
  score();
  sidebar();
  text("status", "Saved score");
}
setUser(session);
connect();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js");
