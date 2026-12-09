// Lightweight, zero-dependency SVG chart renderers (<0.5ms per render)

export function renderPriceChartSVG(values, changePct, unit = "$", suffix = "") {
  if (!values || values.length < 2) {
    return `<div style="padding:22px;text-align:center;color:var(--text-muted);font-family:var(--font-mono);font-size:11px;">Historical price series unavailable for this symbol.</div>`;
  }
  const W = 420;
  const H = 132;
  const padX = 8;
  const padY = 16;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  const color = changePct >= 0 ? "#00d395" : "#ff4d4f";
  const gradId = changePct >= 0 ? "gradPos" : "gradNeg";

  const pts = values.map((v, i) => {
    const x = padX + (i / (values.length - 1)) * (W - padX * 2);
    const y = padY + (1 - (v - min) / span) * (H - padY * 2);
    return [x, y];
  });

  const linePath = pts.map((p, i) => `${i === 0 ? "M" : "L"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");
  const areaPath = `${linePath} L${pts[pts.length - 1][0].toFixed(1)},${H - 4} L${pts[0][0].toFixed(1)},${H - 4} Z`;
  const last = pts[pts.length - 1];

  const fmt = (n) => {
    if (Math.abs(n) >= 1000) return `${unit}${n.toLocaleString(undefined, { maximumFractionDigits: 0 })}${suffix}`;
    return `${unit}${n.toFixed(2)}${suffix}`;
  };

  return `
    <svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}" style="display:block">
      <defs>
        <linearGradient id="${gradId}" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0%" stop-color="${color}" stop-opacity="0.28"/>
          <stop offset="100%" stop-color="${color}" stop-opacity="0.01"/>
        </linearGradient>
      </defs>
      <line x1="${padX}" y1="${padY}" x2="${W - padX}" y2="${padY}" stroke="#1e2736" stroke-dasharray="3 3"/>
      <line x1="${padX}" y1="${H / 2}" x2="${W - padX}" y2="${H / 2}" stroke="#1e2736" stroke-dasharray="3 3"/>
      <line x1="${padX}" y1="${H - padY}" x2="${W - padX}" y2="${H - padY}" stroke="#1e2736" stroke-dasharray="3 3"/>
      <path d="${areaPath}" fill="url(#${gradId})"/>
      <path d="${linePath}" fill="none" stroke="${color}" stroke-width="1.9" stroke-linejoin="round"/>
      <circle cx="${last[0].toFixed(1)}" cy="${last[1].toFixed(1)}" r="3.5" fill="${color}" stroke="#05070a" stroke-width="1.5"/>
      <text x="${padX}" y="11" fill="#8b9bb4" font-family="Consolas,monospace" font-size="9.5">HIGH ${fmt(max)}</text>
      <text x="${padX}" y="${H - 3}" fill="#8b9bb4" font-family="Consolas,monospace" font-size="9.5">LOW ${fmt(min)}</text>
    </svg>
  `;
}

export function renderQuarterlyBarsSVG(quarterly) {
  if (!quarterly || !quarterly.length) return "";
  const W = 420;
  const H = 110;
  const maxRev = Math.max(...quarterly.map((q) => q.rev)) || 1;
  const barW = Math.min(54, Math.floor((W - 40) / quarterly.length) - 10);
  const gap = (W - 40 - quarterly.length * barW) / Math.max(1, quarterly.length - 1);

  const bars = quarterly.map((q, idx) => {
    const x = 20 + idx * (barW + gap);
    const barH = Math.max(8, (q.rev / maxRev) * 62);
    const y = 78 - barH;
    const revLbl = q.rev >= 1 ? `$${q.rev.toFixed(1)}B` : `$${(q.rev * 1000).toFixed(0)}M`;
    return `
      <rect x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW}" height="${barH.toFixed(1)}" rx="2" fill="#ff9500" fill-opacity="0.82"/>
      <text x="${(x + barW / 2).toFixed(1)}" y="${(y - 4).toFixed(1)}" text-anchor="middle" fill="#e6edf5" font-family="Consolas,monospace" font-size="9">${revLbl}</text>
      <text x="${(x + barW / 2).toFixed(1)}" y="93" text-anchor="middle" fill="#8b9bb4" font-family="Consolas,monospace" font-size="9">${q.q}</text>
      <text x="${(x + barW / 2).toFixed(1)}" y="105" text-anchor="middle" fill="#38bdf8" font-family="Consolas,monospace" font-size="8.5">${q.margin != null ? `M:${q.margin}%` : ""}</text>
    `;
  }).join("");

  return `<svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}" style="display:block">${bars}</svg>`;
}

export function renderYieldCurveSVG(curve) {
  const W = 420;
  const H = 175;
  const padL = 34;
  const padR = 14;
  const padT = 18;
  const padB = 26;

  const allVals = [...curve.today, ...curve.oneMonthAgo, ...curve.oneYearAgo];
  const min = Math.floor((Math.min(...allVals) - 0.15) * 10) / 10;
  const max = Math.ceil((Math.max(...allVals) + 0.15) * 10) / 10;
  const span = max - min || 1;

  const toXY = (arr) =>
    arr.map((v, i) => {
      const x = padL + (i / (curve.tenors.length - 1)) * (W - padL - padR);
      const y = padT + (1 - (v - min) / span) * (H - padT - padB);
      return [x, y];
    });

  const pathOf = (pts) => pts.map((p, i) => `${i === 0 ? "M" : "L"}${p[0].toFixed(1)},${p[1].toFixed(1)}`).join(" ");

  const ptsToday = toXY(curve.today);
  const pts1M = toXY(curve.oneMonthAgo);
  const pts1Y = toXY(curve.oneYearAgo);

  const gridLines = [0, 0.5, 1].map((t) => {
    const val = min + t * span;
    const y = padT + (1 - t) * (H - padT - padB);
    return `
      <line x1="${padL}" y1="${y.toFixed(1)}" x2="${W - padR}" y2="${y.toFixed(1)}" stroke="#1e2736" stroke-dasharray="2 3"/>
      <text x="${padL - 5}" y="${(y + 3).toFixed(1)}" text-anchor="end" fill="#5b6b84" font-family="Consolas,monospace" font-size="9">${val.toFixed(1)}%</text>
    `;
  }).join("");

  const xLabels = curve.tenors.map((t, i) => {
    const x = padL + (i / (curve.tenors.length - 1)) * (W - padL - padR);
    return `<text x="${x.toFixed(1)}" y="${H - 7}" text-anchor="middle" fill="#8b9bb4" font-family="Consolas,monospace" font-size="9">${t}</text>`;
  }).join("");

  const dots = ptsToday.map((p, i) =>
    `<circle cx="${p[0].toFixed(1)}" cy="${p[1].toFixed(1)}" r="2.8" fill="#ff9500"><title>${curve.tenors[i]}: ${curve.today[i]}%</title></circle>`
  ).join("");

  return `
    <svg viewBox="0 0 ${W} ${H}" width="100%" height="${H}" style="display:block">
      ${gridLines}
      <path d="${pathOf(pts1Y)}" fill="none" stroke="#5b6b84" stroke-width="1.4" stroke-dasharray="4 3"/>
      <path d="${pathOf(pts1M)}" fill="none" stroke="#38bdf8" stroke-width="1.6" stroke-dasharray="2 2"/>
      <path d="${pathOf(ptsToday)}" fill="none" stroke="#ff9500" stroke-width="2.2"/>
      ${dots}
      ${xLabels}
    </svg>
  `;
}

export function render52WeekRangeBar(low, high, current, unit = "") {
  if (low == null || high == null || high <= low || current == null) return "";
  const pct = Math.max(0, Math.min(100, ((current - low) / (high - low)) * 100));
  const fmt = (v) => (v >= 1000 ? `${unit}${v.toLocaleString(undefined, { maximumFractionDigits: 0 })}` : `${unit}${v.toFixed(2)}`);
  return `
    <div class="range52-wrap">
      <div class="range52-labels">
        <span>52W LOW: <strong>${fmt(low)}</strong></span>
        <span style="color:var(--amber)">POS: ${pct.toFixed(0)}%</span>
        <span>52W HIGH: <strong>${fmt(high)}</strong></span>
      </div>
      <div class="range52-track">
        <div class="range52-fill" style="width:${pct.toFixed(1)}%"></div>
        <div class="range52-dot" style="left:${pct.toFixed(1)}%"></div>
      </div>
    </div>
  `;
}
