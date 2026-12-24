"use strict";
const $ = (id) => document.getElementById(id);
const base = "/api/matches/demo";
const dialog = document.querySelector("dialog");
let session = JSON.parse(sessionStorage.getItem("session"));
let data = JSON.parse(localStorage.getItem("snapshot"));
let picks = [],
  signup = false,
  socket = null,
  retry = 500,
  reconnectTimer = null,
  next = null,
  feedFilter = "all",
  predictPending = false,
  bannerTimer = null,
  lastAnimatedSeq = 0;

const latest = () => data?.balls?.at(-1);
const text = (id, value) => ($(id).textContent = value);

function node(tag, value, cls) {
  const el = document.createElement(tag);
  if (cls) el.className = cls;
  if (value !== undefined && value !== null) el.textContent = value;
  return el;
}

function initials(name) {
  const parts = String(name || "?").trim().split(/\s+/);
  return (parts[0][0] + (parts[1]?.[0] || "")).toUpperCase();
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
  if (!r.ok) {
    throw Error(
      typeof json.detail === "string"
        ? json.detail
        : "Check your input and try again.",
    );
  }
  return json;
}

function chip(code) {
  const el = node("i", code === "blank" ? "" : code, "chip");
  el.dataset.code = code;
  if (code === "blank") {
    el.setAttribute("aria-hidden", "true");
    return el;
  }
  el.setAttribute("role", "img");
  el.setAttribute(
    "aria-label",
    { W: "Wicket", Nb: "No ball", Wd: "Wide", "1": "1 run" }[code] ||
      code + " runs",
  );
  return el;
}

function triggerDeliveryFeedback(b) {
  if (!b || b.seq <= lastAnimatedSeq) return;
  lastAnimatedSeq = b.seq;
  const banner = $("eventBanner");
  const hero = $("hero");
  hero.classList.remove("pulse-4", "pulse-6", "pulse-W");

  let label = "";
  let kind = b.code;
  if (b.ended) {
    label = "Innings complete";
  } else if (b.wicket) {
    label = "Wicket";
    hero.classList.add("pulse-W");
  } else if (b.bat === 6) {
    label = "Six";
    hero.classList.add("pulse-6");
  } else if (b.bat === 4) {
    label = "Four";
    hero.classList.add("pulse-4");
  } else if (b.code === "Wd") {
    label = "Wide";
  } else if (b.code === "Nb") {
    label = "No ball";
  } else if (b.overEnded) {
    label = `End of over ${b.over}`;
  }

  if (!label) {
    banner.hidden = true;
    return;
  }
  banner.textContent = label;
  banner.dataset.kind = kind;
  banner.hidden = false;
  clearTimeout(bannerTimer);
  bannerTimer = setTimeout(() => {
    banner.hidden = true;
    hero.classList.remove("pulse-4", "pulse-6", "pulse-W");
  }, 1900);
}

function renderFeed() {
  const feedEl = $("feed");
  const prevScrollTop = feedEl.scrollTop;
  const prevScrollHeight = feedEl.scrollHeight;
  const allBalls = data?.balls || [];

  const filtered = allBalls.filter((b) => {
    if (feedFilter === "boundaries") return b.bat === 4 || b.bat === 6;
    if (feedFilter === "wickets") return Boolean(b.wicket);
    return true;
  });

  text(
    "feedCount",
    filtered.length
      ? `${filtered.length} ${filtered.length === 1 ? "ball" : "balls"}`
      : "",
  );

  if (!filtered.length) {
    const msg =
      allBalls.length === 0
        ? "Waiting for the first delivery…"
        : `No ${feedFilter} recorded in this innings yet.`;
    feedEl.replaceChildren(node("div", msg, "empty-state"));
    return;
  }

  const frag = document.createDocumentFragment();
  const rev = filtered.slice().reverse();
  let currentOver = null;
  const newestSeq = allBalls[allBalls.length - 1]?.seq;

  for (const b of rev) {
    if (b.over !== currentOver) {
      currentOver = b.over;
      frag.append(node("div", `Over ${b.over}`, "over-sep num"));
    }
    const row = node("div", null, "entry");
    if (b.seq === newestSeq) row.classList.add("latest-ball");
    if (b.bat === 4 || b.bat === 6) row.classList.add("is-boundary");
    if (b.wicket) row.classList.add("is-wicket");

    const body = node("div", null, "entry-body");
    body.append(
      node("div", b.commentary, "entry-text"),
      node("div", `${b.bowler} to ${b.batter} · ${b.total}/${b.wickets}`, "entry-meta num"),
    );

    row.append(
      node("span", `${b.over - 1}.${b.ball}`, "entry-ball num"),
      chip(b.code),
      body,
    );
    frag.append(row);
  }

  feedEl.replaceChildren(frag);
  if (prevScrollTop > 24) {
    const delta = feedEl.scrollHeight - prevScrollHeight;
    feedEl.scrollTop = Math.max(0, prevScrollTop + delta);
  }
}

function score() {
  const b = latest();
  if (!b) return;
  const isFirst = b.innings % 2 === 1;
  text("team", `${b.team} · ${isFirst ? "1st" : "2nd"} innings`);
  text("score", `${b.total}/${b.wickets}`);
  text("overs", `${b.overs} / 10 ov`);
  text("inningsBadge", `Innings ${isFirst ? "1" : "2"} · T10`);

  $("pillMum").classList.toggle("batting", b.team === "Mumbai");
  $("pillChe").classList.toggle("batting", b.team === "Chennai");

  text("miniTeam", `${b.team} (${isFirst ? "1st" : "2nd"})`);
  text("miniRuns", `${b.total}/${b.wickets}`);
  text("miniOvers", `${b.overs} ov`);

  const ballsLeft = Math.max(0, 60 - b.legalBalls);
  const runsNeeded = b.target ? Math.max(0, b.target - b.total) : 0;
  let info = b.target
    ? `Need ${runsNeeded} ${runsNeeded === 1 ? "run" : "runs"} from ${ballsLeft} ${ballsLeft === 1 ? "ball" : "balls"}`
    : "Mumbai batting first";
  if (b.ended) {
    info = !b.target
      ? `Innings complete · Target ${b.total + 1}`
      : b.total >= b.target
        ? "Match complete · Chennai win"
        : b.total === b.target - 1
          ? "Match complete · Tied"
          : "Match complete · Mumbai win";
  }
  text("situation", info);

  text("metricCrr", b.runRate.toFixed(2));
  if (b.target) {
    const needed = Math.max(0, b.target - b.total);
    const rrr = ballsLeft > 0 ? ((needed * 6) / ballsLeft).toFixed(2) : needed === 0 ? "0.00" : "–";
    text("metricSecondLabel", "RRR");
    text("metricSecondVal", rrr);
    $("metricThirdBox").hidden = false;
    text("metricThirdLabel", "Target (1st)");
    text("metricThirdVal", `${b.target} (${b.target - 1})`);
  } else {
    text("metricSecondLabel", "Proj. (est.)");
    text("metricSecondVal", b.legalBalls > 0 ? String(Math.round(b.runRate * 10)) : "–");
    $("metricThirdBox").hidden = true;
  }

  const over = data.balls.filter((x) => x.over === b.over);
  const chips = over.map((x) => chip(x.code));
  for (let i = over.filter((x) => x.legal).length; i < 6; i++) {
    chips.push(chip("blank"));
  }
  $("recent").replaceChildren(...chips);
  text("sum", `${b.overRuns} ${b.overRuns === 1 ? "run" : "runs"}`);

  if (window.KrikbuzzStats) window.KrikbuzzStats.render($("card"), data.balls);
  if (window.KrikbuzzCharts) window.KrikbuzzCharts.render($("analytics"), data.balls);
  renderFeed();

  next =
    b.ended || b.over === 10
      ? { innings: b.innings + 1, over: 1 }
      : { innings: b.innings, over: b.over + 1 };
  renderPicks();
}

function renderPicks() {
  if (!next) return;
  text("next", `${next.over === 1 ? "Next innings · " : ""}Over ${next.over}`);
  const pick = picks.find((p) => p.innings === next.innings && p.over === next.over);
  for (const btn of $("choices").children) {
    btn.disabled = Boolean(pick) || predictPending;
    btn.classList.toggle("chosen", pick?.bucket === btn.textContent);
  }
  const prev = picks.find((p) => p.points !== null);
  text(
    "result",
    [
      pick ? `Locked in · ${pick.bucket} runs` : "",
      prev ? `Last settled: +${prev.points} pts (Over ${prev.over})` : "",
    ]
      .filter(Boolean)
      .join(" · "),
  );

  $("guestPredictHint").hidden = Boolean(session);
  const recentEl = $("recentPicks");
  if (session && picks.length) {
    recentEl.hidden = false;
    recentEl.replaceChildren(
      ...picks.map((p) => {
        const pill = node("span", null, "pick-pill num");
        const pts = p.points === null ? "Pending" : `+${p.points} pts`;
        pill.append(`Ov ${p.over}: `, node("strong", p.bucket), ` · ${pts}`);
        return pill;
      }),
    );
  } else {
    recentEl.hidden = true;
  }
}

function renderLeaderboard() {
  const container = $("ranks");
  const rows = data?.leaderboard || [];
  if (!rows.length) {
    container.replaceChildren(
      node("div", "Standings appear after the first predicted over settles.", "empty-state"),
    );
    return;
  }

  const frag = document.createDocumentFragment();
  if (rows.length >= 3) {
    const podium = node("div", null, "podium");
    rows.slice(0, 3).forEach((u, i) => {
      const card = node("div", null, `podium-card rank-${i + 1}`);
      card.append(
        node("div", `#${i + 1}`, "podium-rank num"),
        node("div", u.name, "podium-name"),
        node("div", `${u.points} pts`, "podium-pts num"),
      );
      podium.append(card);
    });
    frag.append(podium);
  }

  const wrap = node("div", null, "table-wrap");
  const t = document.createElement("table");
  const head = t.insertRow();
  for (const h of ["Rank", "Fan", "Pts"]) head.append(node("th", h));
  const myId = session?.user?.id;
  rows.forEach((u, i) => {
    const tr = t.insertRow();
    if (myId && u.id === myId) tr.className = "me-row";
    tr.append(node("td", String(i + 1)), node("td", u.name), node("td", String(u.points)));
  });
  wrap.append(t);
  frag.append(wrap);
  container.replaceChildren(frag);
}

function sidebar() {
  const msgs = $("messages");
  const atBottom = msgs.scrollTop + msgs.clientHeight >= msgs.scrollHeight - 30;
  const myName = session?.user?.name;
  if (!data?.chat?.length) {
    msgs.replaceChildren(
      node("div", "No messages yet. Start the conversation.", "empty-state"),
    );
  } else {
    msgs.replaceChildren(
      ...data.chat.map((m) => {
        const row = node("div", null, "chat-msg");
        if (myName && m.name === myName) row.classList.add("mine");
        const body = node("div", null, "chat-body");
        body.append(node("b", m.name), document.createTextNode(m.text));
        row.append(node("span", initials(m.name), "chat-avatar"), body);
        return row;
      }),
    );
  }
  if (atBottom) msgs.scrollTop = msgs.scrollHeight;

  renderLeaderboard();

  $("highlights").hidden = !data?.summary?.length;
  $("highlights")
    .querySelector(".highlights-list")
    .replaceChildren(...(data?.summary || []).map((s) => node("p", s)));

  text(
    "mode",
    data?.configured
      ? "AI configured · Current innings"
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

function receive(e, isLiveEvent = true) {
  if (e.type === "ball") {
    const cur = latest();
    if (cur && e.seq <= cur.seq) return;
    if (cur && e.seq !== cur.seq + 1) return socket?.close();
    if (cur && e.innings !== cur.innings) {
      data.balls = [];
      text("answer", "");
    }
    data.balls.push(e);
    score();
    save();
    if (isLiveEvent) triggerDeliveryFeedback(e);
    if (e.overEnded) loadPicks();
  } else if (e.type === "commentary") {
    const b = data.balls.find((x) => x.seq === e.seq);
    if (b) {
      b.commentary = e.commentary;
      renderFeed();
    }
  } else {
    if (e.type === "chat" && !data.chat.some((m) => m.id === e.id)) {
      data.chat = [...data.chat, e].slice(-50);
    }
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
    let initialEnd = latest()?.seq || 0;
    if (!data || !socket) {
      data = await api(base + "/snapshot");
      initialEnd = latest()?.seq || 0;
      lastAnimatedSeq = initialEnd;
      score();
      sidebar();
      save();
    }
    const url = new URL("/ws", location.href);
    url.protocol = location.protocol === "https:" ? "wss:" : "ws:";
    url.search = "matchId=demo&since=" + (latest()?.seq || 0);
    const ws = (socket = new WebSocket(url));
    ws.onmessage = (event) => {
      const msg = JSON.parse(event.data);
      const isLive = msg.type === "ball" ? msg.seq > initialEnd : true;
      receive(msg, isLive);
    };
    ws.onopen = async () => {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
      retry = 500;
      text("status", "Live");
      $("status").className = "live";
      loadPicks();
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
  if (value?.user) {
    $("profileChip").hidden = false;
    text("profileInitials", initials(value.user.name));
    text("profileName", value.user.name);
  } else {
    $("profileChip").hidden = true;
  }
  picks = [];
  renderPicks();
  if (data) sidebar();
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

// Theme toggle
$("themeToggle").onclick = () => {
  const cur = document.documentElement.dataset.theme === "light" ? "light" : "dark";
  const nextTheme = cur === "light" ? "dark" : "light";
  document.documentElement.dataset.theme = nextTheme;
  localStorage.setItem("theme", nextTheme);
};

// Sticky mini-score on scroll
if ("IntersectionObserver" in window) {
  const io = new IntersectionObserver(
    ([entry]) => {
      $("miniScore").hidden = entry.isIntersecting;
    },
    { threshold: 0.05 },
  );
  io.observe($("hero"));
}

// Auth dialog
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

$("togglePw").onclick = () => {
  const pw = $("auth").elements.password;
  const show = pw.type === "password";
  pw.type = show ? "text" : "password";
  text("togglePw", show ? "Hide" : "Show");
  $("togglePw").setAttribute("aria-label", show ? "Hide password" : "Show password");
};

$("close").onclick = () => dialog.close();

$("auth").onsubmit = async (e) => {
  e.preventDefault();
  $("submit").disabled = true;
  text("err", "");
  try {
    setUser(
      await api(
        "/api/auth/" + (signup ? "signup" : "login"),
        Object.fromEntries(new FormData(e.target)),
      ),
    );
    dialog.close();
    e.target.reset();
  } catch (err) {
    text("err", err.message);
  } finally {
    $("submit").disabled = false;
  }
};

// Predictions
for (const button of $("choices").children) {
  button.onclick = async () => {
    if (!session) return dialog.showModal();
    if (predictPending) return;
    predictPending = true;
    renderPicks();
    try {
      await api(
        base + "/predictions",
        { ...next, bucket: button.textContent },
        true,
      );
      await loadPicks();
    } catch (e) {
      text("result", e.message);
    } finally {
      predictPending = false;
      renderPicks();
    }
  };
}

// Feed filters
for (const btn of document.querySelectorAll(".filter-btn")) {
  btn.setAttribute("aria-pressed", String(btn.dataset.filter === feedFilter));
  btn.onclick = () => {
    feedFilter = btn.dataset.filter;
    for (const b of document.querySelectorAll(".filter-btn")) {
      b.classList.toggle("active", b === btn);
      b.setAttribute("aria-pressed", String(b === btn));
    }
    renderFeed();
  };
}

// Chat
const chatInput = $("chat").elements[0];
chatInput.oninput = () => text("chatCount", `${chatInput.value.length}/280`);

$("chat").onsubmit = async (e) => {
  e.preventDefault();
  if (!session) return dialog.showModal();
  const submitBtn = e.target.querySelector('button[type="submit"]');
  submitBtn.disabled = true;
  try {
    text("notice", "Sending…");
    receive(await api(base + "/chat", { text: chatInput.value }, true), true);
    chatInput.value = "";
    text("chatCount", "0/280");
    text("notice", "");
  } catch (err) {
    text("notice", err.message);
  } finally {
    submitBtn.disabled = false;
  }
};

// Ask the Match
$("question").onsubmit = async (e) => {
  e.preventDefault();
  const field = e.target.elements[0];
  const submitBtn = e.target.querySelector('button[type="submit"]');
  submitBtn.disabled = true;
  text("answer", "Checking the scorecard…");
  try {
    const result = await api(base + "/ask", { question: field.value });
    text("answer", `${result.answer} · #${result.seq} · ${result.source === "model" ? "AI-assisted" : "Local facts"}`);
    field.value = "";
  } catch (err) {
    text("answer", err.message);
  } finally {
    submitBtn.disabled = false;
  }
};

function ask(question) {
  $("question").elements[0].value = question;
  $("question").requestSubmit();
}

for (const btn of $("suggest").children) {
  btn.onclick = () => ask(btn.textContent);
}

const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
if (Speech) {
  $("voice").hidden = false;
  $("voice").onclick = () => {
    const mic = new Speech();
    mic.lang = "en-IN";
    mic.onresult = (e) => ask(e.results[0][0].transcript);
    const errors = {
      "not-allowed": "Allow microphone access in site settings and Windows, then retry.",
      "service-not-allowed": "Browser blocked speech recognition. Try another browser profile or type.",
      "audio-capture": "Cannot access your mic. Check the input device in Windows Sound settings.",
      "network": "Speech service unreachable. Check your connection or use Win + H in the question box on Windows.",
      "no-speech": "No speech detected. Try again after Listening appears.",
      "language-not-supported": "English (India) unavailable. Try typing your question.",
      "aborted": "Listening stopped. Tap the mic to retry.",
    };
    mic.onerror = (e) => text("answer", errors[e.error] || "Voice failed (" + e.error + "). Try typing.");
    mic.onnomatch = () => text("answer", "Could not understand that. Please repeat your question.");
    mic.onend = () => { $("voice").disabled = false; };
    $("voice").disabled = true;
    text("answer", "Listening…");
    try {
      mic.start();
    } catch (error) {
      $("voice").disabled = false;
      text("answer", "Microphone could not start (" + error.name + "). Try typing.");
    }
  };
}

// Tabs & Bottom Navigation
const tabs = document.querySelectorAll("nav.tab-nav button");
function selectTab(targetId) {
  markJump(targetId);
  tabs.forEach((tab) => {
    const active = tab.dataset.tab === targetId;
    tab.setAttribute("aria-pressed", String(active));
    $(tab.dataset.tab).hidden = !active;
  });
}

tabs.forEach((btn) => {
  btn.onclick = () => selectTab(btn.dataset.tab);
});

const bottomBtns = document.querySelectorAll(".bottom-nav button");
function markJump(target) {
  for (const button of bottomBtns) {
    const current = button.dataset.jump === target;
    button.classList.toggle("active", current);
    if (current) button.setAttribute("aria-current", "location");
    else button.removeAttribute("aria-current");
  }
}

markJump("feedSection");
bottomBtns.forEach((btn) => {
  btn.onclick = () => {
    const target = btn.dataset.jump;
    const tab = Array.from(tabs).find((item) => item.dataset.tab === target);
    if (tab) selectTab(target);
    else markJump(target);

    const panel = tab ? $("matchTabsPanel") : $(target);
    const destination = tab || panel.querySelector("h2");
    destination.focus({ preventScroll: true });
    const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)").matches;
    panel.scrollIntoView({ behavior: reduceMotion ? "instant" : "smooth", block: "start" });
  };
});

// Init
if (session?.user) {
  $("profileChip").hidden = false;
  text("profileInitials", initials(session.user.name));
  text("profileName", session.user.name);
  text("account", "Sign out");
}
if (data) {
  lastAnimatedSeq = latest()?.seq || 0;
  score();
  sidebar();
  text("status", "Saved score");
}
connect();
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js");
