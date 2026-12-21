"use strict";
window.KrikbuzzStats = (() => {
  function el(tag, text, cls) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }

  function compute(balls) {
    const batters = new Map();
    const bowlers = new Map();
    let lastWicketIdx = -1;

    balls.forEach((x, idx) => {
      const batRow = batters.get(x.batter) || {
        name: x.batter,
        runs: 0,
        balls: 0,
        fours: 0,
        sixes: 0,
        out: false,
      };
      batRow.runs += x.bat;
      batRow.balls += Number(x.legal);
      batRow.fours += Number(x.bat === 4);
      batRow.sixes += Number(x.bat === 6);
      if (x.wicket) {
        batRow.out = true;
        lastWicketIdx = idx;
      }
      batters.set(x.batter, batRow);

      const bowlRow = bowlers.get(x.bowler) || {
        name: x.bowler,
        legal: 0,
        runs: 0,
        wickets: 0,
      };
      bowlRow.legal += Number(x.legal);
      bowlRow.runs += x.runs;
      bowlRow.wickets += Number(Boolean(x.wicket));
      bowlers.set(x.bowler, bowlRow);
    });

    // Partnership since last wicket
    const standBalls = balls.slice(lastWicketIdx + 1);
    const partnershipRuns = standBalls.reduce((s, x) => s + x.runs, 0);
    const partnershipLegal = standBalls.reduce((s, x) => s + Number(x.legal), 0);

    // Identify current striker only when determinable from recorded deliveries
    let striker = null;
    const last = balls[balls.length - 1];
    if (last && !last.ended && !last.wicket) {
      const active = [...batters.values()].filter((b) => !b.out).map((b) => b.name);
      const swapped = (last.bat % 2 === 1) !== Boolean(last.overEnded && last.legal);
      if (!swapped) {
        striker = last.batter;
      } else if (active.length === 2) {
        striker = active.find((n) => n !== last.batter) || null;
      }
    }

    return {
      batters: [...batters.values()],
      bowlers: [...bowlers.values()],
      striker,
      partnership: {
        runs: partnershipRuns,
        balls: partnershipLegal,
      },
      last,
    };
  }

  function render(container, balls) {
    if (!balls || !balls.length) {
      container.replaceChildren(
        el("div", "Scorecard will appear after the first delivery.", "empty-state"),
      );
      return;
    }

    const { batters, bowlers, striker, partnership, last } = compute(balls);
    const frag = document.createDocumentFragment();

    if (!last.ended) {
      const bar = el("div", null, "partnership-bar num");
      bar.append(
        el(
          "span",
          `Current partnership: ${partnership.runs} ${partnership.runs === 1 ? "run" : "runs"} (${partnership.balls} ${partnership.balls === 1 ? "ball" : "balls"})`,
        ),
        el("span", `Extras: ${last.extras} · Total: ${last.total}/${last.wickets}`),
      );
      frag.append(bar);
    }

    frag.append(el("div", "Batting", "card-section-title"));
    const batWrap = el("div", null, "table-wrap");
    const batTable = document.createElement("table");
    const batHead = batTable.insertRow();
    for (const h of ["Batter", "R", "B", "4s", "6s", "SR"]) {
      batHead.append(el("th", h));
    }
    for (const b of batters) {
      const tr = batTable.insertRow();
      const nameTd = document.createElement("td");
      nameTd.append(b.name);
      if (b.name === striker) {
        nameTd.append(el("span", "*", "striker-dot"));
      } else if (b.out) {
        nameTd.append(el("span", "out", "dismissal"));
      }
      const sr = b.balls ? ((b.runs * 100) / b.balls).toFixed(1) : "0.0";
      tr.append(
        nameTd,
        el("td", String(b.runs)),
        el("td", String(b.balls)),
        el("td", String(b.fours)),
        el("td", String(b.sixes)),
        el("td", sr),
      );
    }
    const extRow = batTable.insertRow();
    extRow.append(el("td", "Extras"), el("td", String(last.extras)));
    const totRow = batTable.insertRow();
    totRow.append(
      el("td", "Total"),
      el("td", `${last.total}/${last.wickets} (${last.overs} ov)`),
    );
    batWrap.append(batTable);
    frag.append(batWrap);

    frag.append(el("div", "Bowling", "card-section-title"));
    const bowlWrap = el("div", null, "table-wrap");
    const bowlTable = document.createElement("table");
    const bowlHead = bowlTable.insertRow();
    for (const h of ["Bowler", "O", "R", "W", "Econ"]) {
      bowlHead.append(el("th", h));
    }
    for (const bw of bowlers) {
      const tr = bowlTable.insertRow();
      const overs = `${Math.floor(bw.legal / 6)}.${bw.legal % 6}`;
      const econ = bw.legal ? ((bw.runs * 6) / bw.legal).toFixed(2) : "0.00";
      tr.append(
        el("td", bw.name),
        el("td", overs),
        el("td", String(bw.runs)),
        el("td", String(bw.wickets)),
        el("td", econ),
      );
    }
    bowlWrap.append(bowlTable);
    frag.append(bowlWrap);

    container.replaceChildren(frag);
  }

  return { compute, render };
})();
