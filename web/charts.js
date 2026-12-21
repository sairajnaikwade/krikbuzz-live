"use strict";
window.KrikbuzzCharts = (() => {
  const NS = "http://www.w3.org/2000/svg";

  function svgEl(tag, attrs = {}) {
    const n = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
    return n;
  }

  function htmlEl(tag, text, cls) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined && text !== null) n.textContent = text;
    return n;
  }

  function render(container, balls) {
    if (!balls || !balls.length) {
      container.replaceChildren(
        htmlEl("div", "Match analytics will appear once deliveries begin.", "empty-state"),
      );
      return;
    }

    const last = balls[balls.length - 1];
    const fours = balls.filter((b) => b.bat === 4).length;
    const sixes = balls.filter((b) => b.bat === 6).length;
    const dots = balls.filter((b) => b.legal && b.runs === 0 && !b.wicket).length;
    const wickets = balls.filter((b) => b.wicket).length;
    const extras = last.extras;
    const others = Math.max(0, balls.length - fours - sixes - dots - wickets - balls.filter((b) => !b.legal).length);
    const illegalCount = balls.filter((b) => !b.legal).length;

    const frag = document.createDocumentFragment();

    // KPI strip
    const kpis = htmlEl("div", null, "kpi-grid num");
    for (const [label, val] of [
      ["Boundaries", `${fours}x4 · ${sixes}x6`],
      ["Dot balls", String(dots)],
      ["Extras", String(extras)],
      ["Run rate", last.runRate.toFixed(2)],
    ]) {
      const c = htmlEl("div", null, "kpi-card");
      c.append(htmlEl("span", label), htmlEl("strong", val));
      kpis.append(c);
    }
    frag.append(kpis);

    // Group by over
    const overMap = new Map();
    for (const b of balls) {
      const entry = overMap.get(b.over) || { over: b.over, runs: 0, wickets: 0, total: b.total };
      entry.runs += b.runs;
      entry.wickets += Number(Boolean(b.wicket));
      entry.total = b.total;
      overMap.set(b.over, entry);
    }
    const overs = [...overMap.values()];

    // Runs per over SVG
    const rpoCard = htmlEl("div", null, "chart-card");
    rpoCard.append(htmlEl("div", "Runs per over", "chart-title"));
    const W = 460;
    const H = 150;
    const padL = 28;
    const padR = 12;
    const padT = 18;
    const padB = 24;
    const maxOverRuns = Math.max(10, ...overs.map((o) => o.runs));
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const slotW = plotW / 10;
    const barW = Math.max(12, slotW - 10);

    const svg1 = svgEl("svg", {
      viewBox: `0 0 ${W} ${H}`,
      class: "chart-svg",
      role: "img",
      "aria-label": "Runs scored per over",
    });
    svg1.append(
      svgEl("line", {
        x1: padL,
        y1: padT + plotH,
        x2: W - padR,
        y2: padT + plotH,
        stroke: "var(--border-strong)",
        "stroke-width": 1,
      }),
    );
    const yLabelTop = svgEl("text", {
      x: 4,
      y: padT + 6,
      fill: "var(--text-2)",
      "font-size": 10,
    });
    yLabelTop.textContent = String(maxOverRuns);
    svg1.append(yLabelTop);

    for (let ov = 1; ov <= 10; ov++) {
      const data = overMap.get(ov);
      const x = padL + (ov - 1) * slotW + (slotW - barW) / 2;
      const lbl = svgEl("text", {
        x: x + barW / 2,
        y: H - 6,
        "text-anchor": "middle",
        fill: "var(--text-2)",
        "font-size": 10,
      });
      lbl.textContent = String(ov);
      svg1.append(lbl);

      if (data) {
        const bh = Math.max(2, (data.runs / maxOverRuns) * plotH);
        const y = padT + plotH - bh;
        svg1.append(
          svgEl("rect", {
            x,
            y,
            width: barW,
            height: bh,
            rx: 4,
            fill: data.over === last.over && !last.ended ? "var(--accent-2)" : "var(--accent)",
          }),
        );
        const valText = svgEl("text", {
          x: x + barW / 2,
          y: y - 4,
          "text-anchor": "middle",
          fill: "var(--text)",
          "font-size": 9.5,
        });
        valText.textContent = String(data.runs);
        svg1.append(valText);
        if (data.wickets > 0) {
          svg1.append(
            svgEl("circle", {
              cx: x + barW / 2,
              cy: Math.max(6, y - 13),
              r: 3.5,
              fill: "var(--wicket)",
            }),
          );
        }
      }
    }
    rpoCard.append(svg1);
    frag.append(rpoCard);

    // Cumulative runs progression SVG
    const progCard = htmlEl("div", null, "chart-card");
    progCard.append(htmlEl("div", "Cumulative runs & wickets", "chart-title"));
    const maxTotal = Math.max(12, last.total, last.target || 0);
    const svg2 = svgEl("svg", {
      viewBox: `0 0 ${W} ${H}`,
      class: "chart-svg",
      role: "img",
      "aria-label": "Cumulative runs progression",
    });
    svg2.append(
      svgEl("line", {
        x1: padL,
        y1: padT + plotH,
        x2: W - padR,
        y2: padT + plotH,
        stroke: "var(--border-strong)",
        "stroke-width": 1,
      }),
    );
    const topLbl2 = svgEl("text", {
      x: 4,
      y: padT + 6,
      fill: "var(--text-2)",
      "font-size": 10,
    });
    topLbl2.textContent = String(maxTotal);
    svg2.append(topLbl2);

    if (last.target) {
      const ty = padT + plotH - (last.target / maxTotal) * plotH;
      svg2.append(
        svgEl("line", {
          x1: padL,
          y1: ty,
          x2: W - padR,
          y2: ty,
          stroke: "var(--warning)",
          "stroke-dasharray": "4 3",
          "stroke-width": 1.2,
        }),
      );
    }

    const pts = [`${padL},${padT + plotH}`];
    balls.forEach((b, idx) => {
      const x = padL + ((idx + 1) / Math.max(1, balls.length)) * plotW;
      const y = padT + plotH - (b.total / maxTotal) * plotH;
      pts.push(`${x.toFixed(1)},${y.toFixed(1)}`);
    });
    svg2.append(
      svgEl("polyline", {
        points: pts.join(" "),
        fill: "none",
        stroke: "var(--accent-2)",
        "stroke-width": 2.2,
        "stroke-linejoin": "round",
        "stroke-linecap": "round",
      }),
    );
    balls.forEach((b, idx) => {
      if (b.wicket) {
        const x = padL + ((idx + 1) / Math.max(1, balls.length)) * plotW;
        const y = padT + plotH - (b.total / maxTotal) * plotH;
        svg2.append(
          svgEl("circle", {
            cx: x.toFixed(1),
            cy: y.toFixed(1),
            r: 4,
            fill: "var(--wicket)",
            stroke: "var(--bg)",
            "stroke-width": 1.5,
          }),
        );
      }
    });
    progCard.append(svg2);
    frag.append(progCard);

    // Outcome distribution
    const distCard = htmlEl("div", null, "chart-card");
    distCard.append(htmlEl("div", "Delivery outcomes", "chart-title"));
    const bar = htmlEl("div", null, "dist-bar");
    const legend = htmlEl("div", null, "dist-legend num");
    const segments = [
      ["Dots", dots, "#64748b"],
      ["1/2/3s", others, "var(--accent-2)"],
      ["4s", fours, "var(--accent)"],
      ["6s", sixes, "var(--six)"],
      ["Extras", illegalCount, "var(--warning)"],
      ["Wickets", wickets, "var(--wicket)"],
    ];
    for (const [label, count, color] of segments) {
      if (count > 0) {
        const seg = document.createElement("div");
        seg.style.width = `${(count / balls.length) * 100}%`;
        seg.style.background = color;
        seg.title = `${label}: ${count}`;
        bar.append(seg);
      }
      const item = document.createElement("span");
      const dot = htmlEl("i", "", "dist-dot");
      dot.style.background = color;
      item.append(dot, `${label} (${count})`);
      legend.append(item);
    }
    distCard.append(bar, legend);
    frag.append(distCard);

    container.replaceChildren(frag);
  }

  return { render };
})();
