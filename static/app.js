import {
  ASSETS,
  BASELINE_NEWS,
  CENTRAL_BANKS,
  DESKS,
  HOUSING_METROS,
  MACRO_CALENDAR,
  YIELD_CURVE,
} from "./data.js";
import {
  render52WeekRangeBar,
  renderPriceChartSVG,
  renderQuarterlyBarsSVG,
  renderYieldCurveSVG,
} from "./charts.js";

const CURRENCY_SYM = {
  USD: "$",
  INR: "₹",
  EUR: "€",
  GBP: "£",
  JPY: "¥",
  CNY: "¥",
  HKD: "HK$",
  TWD: "NT$",
  KRW: "₩",
  CAD: "C$",
  AUD: "A$",
  BRL: "R$",
  CHF: "CHF ",
  SAR: "SAR ",
};

const state = {
  desk: "all",
  selectedSymbol: "NVDA",
  selectedType: "global_stock", // "local_asset" | "global_stock" | "global_index"
  selectedNewsId: null,
  inspectorView: "asset", // asset | curve | housing | calendar
  chartRange: "1y", // 1d | 1mo | 3mo | 1y | 5y
  searchQuery: "",
  sentimentFilter: "ALL",
  impactFilter: null,
  liveNews: [],
  liveNewsMeta: { liveSources: 0, totalSources: 10, fetchMs: 0, updatedAt: 0 },
  liveQuotesMeta: { live: false, fetchMs: 0 },
  assets: structuredClone(ASSETS),
  // Global market indices (IDX)
  idx: {
    region: "ALL",
    items: [],
    loading: false,
  },
  // Global stock screener (EQS)
  eqs: {
    instrument: "stock",
    country: "ALL",
    sector: "ALL",
    sortBy: "market_cap_basic",
    sortOrder: "desc",
    offset: 0,
    totalCount: 0,
    items: [],
    loading: false,
  },
  globalSearchResults: [],
  globalSearchLoading: false,
  cmdGlobalMatches: [],
  cmdHighlight: -1,
  activeGlobalStock: null,
  activeGlobalIndex: null,
  activeDetail: null,
  detailLoading: false,
};

const detailCache = new Map();
const indexDetailCache = new Map();
const chartCache = new Map();
let searchTimer = null;
let cmdSearchTimer = null;

const dom = {
  liveDot: document.getElementById("liveDot"),
  feedStatus: document.getElementById("feedStatus"),
  clocks: document.getElementById("clocks"),
  cmdInput: document.getElementById("cmdInput"),
  cmdGoBtn: document.getElementById("cmdGoBtn"),
  cmdDropdown: document.getElementById("cmdDropdown"),
  tapeBar: document.getElementById("tapeBar"),
  deskTabs: document.getElementById("deskTabs"),
  wireSearch: document.getElementById("wireSearch"),
  sentimentFilters: document.getElementById("sentimentFilters"),
  leftPaneTitle: document.getElementById("leftPaneTitle"),
  assetCountBadge: document.getElementById("assetCountBadge"),
  idxBar: document.getElementById("idxBar"),
  eqsBar: document.getElementById("eqsBar"),
  eqsInstrument: document.getElementById("eqsInstrument"),
  eqsCountry: document.getElementById("eqsCountry"),
  eqsSort: document.getElementById("eqsSort"),
  eqsSector: document.getElementById("eqsSector"),
  assetMatrix: document.getElementById("assetMatrix"),
  wireCountBadge: document.getElementById("wireCountBadge"),
  newsWire: document.getElementById("newsWire"),
  inspectorTitle: document.getElementById("inspectorTitle"),
  inspectorTabs: document.getElementById("inspectorTabs"),
  inspectorBody: document.getElementById("inspectorBody"),
  statusDesk: document.getElementById("statusDesk"),
  statusAsset: document.getElementById("statusAsset"),
  statusUniverse: document.getElementById("statusUniverse"),
  statusLatency: document.getElementById("statusLatency"),
  refreshBtn: document.getElementById("refreshBtn"),
  helpBtn: document.getElementById("helpBtn"),
  helpModal: document.getElementById("helpModal"),
  closeHelpBtn: document.getElementById("closeHelpBtn"),
};

function escapeHtml(str) {
  return String(str ?? "")
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function currencyPrefix(code) {
  if (!code) return "$";
  if (code === "GBX") return "p";
  return CURRENCY_SYM[code] || `${code} `;
}

function fmtMoney(val, currency = "USD") {
  if (val == null || Number.isNaN(val)) return "—";
  const p = Number(val);
  const pre = currencyPrefix(currency);
  if (currency === "GBX") return `${p.toFixed(1)}p`;
  if (Math.abs(p) >= 1000) return `${pre}${p.toLocaleString(undefined, { maximumFractionDigits: 0 })}`;
  return `${pre}${p.toFixed(2)}`;
}

function fmtUsdCompact(val) {
  if (val == null || Number.isNaN(val)) return "—";
  const n = Number(val);
  const abs = Math.abs(n);
  const sign = n < 0 ? "-" : "";
  if (abs >= 1e12) return `${sign}$${(abs / 1e12).toFixed(2)}T`;
  if (abs >= 1e9) return `${sign}$${(abs / 1e9).toFixed(2)}B`;
  if (abs >= 1e6) return `${sign}$${(abs / 1e6).toFixed(1)}M`;
  return `${sign}$${abs.toLocaleString(undefined, { maximumFractionDigits: 0 })}`;
}

function fmtRatio(val, suffix = "x", dec = 1) {
  if (val == null || Number.isNaN(val)) return "—";
  return `${Number(val).toFixed(dec)}${suffix}`;
}

function fmtPct(val, showPlus = false) {
  if (val == null || Number.isNaN(val)) return "—";
  const n = Number(val);
  const sign = showPlus && n > 0 ? "+" : "";
  return `${sign}${n.toFixed(1)}%`;
}

function fmtCount(val) {
  if (val == null || Number.isNaN(val)) return "—";
  const n = Number(val);
  if (n >= 1e9) return `${(n / 1e9).toFixed(2)}B`;
  if (n >= 1e6) return `${(n / 1e6).toFixed(1)}M`;
  if (n >= 1e3) return `${(n / 1e3).toFixed(1)}K`;
  return n.toLocaleString();
}

function formatLocalAssetPrice(asset) {
  const p = asset.price;
  const u = asset.unit || "";
  const s = asset.suffix || "";
  if (p >= 1000) return `${u}${p.toLocaleString(undefined, { maximumFractionDigits: 0 })}${s}`;
  return `${u}${p.toFixed(2)}${s}`;
}

function formatRelativeTime(item) {
  if (item.timestamp) {
    const mins = Math.max(1, Math.round((Date.now() / 1000 - item.timestamp) / 60));
    if (mins < 60) return `${mins}m ago`;
    const hrs = Math.round(mins / 60);
    if (hrs < 48) return `${hrs}h ago`;
    return `${Math.round(hrs / 24)}d ago`;
  }
  const mins = item.minutesAgo ?? 10;
  if (mins < 60) return `${mins}m ago`;
  return `${Math.round(mins / 60)}h ago`;
}

function getMergedNews() {
  const nowSec = Date.now() / 1000;
  const baseWithTs = BASELINE_NEWS.map((n) => ({
    ...n,
    timestamp: nowSec - (n.minutesAgo || 15) * 60,
  }));
  const combined = [...state.liveNews, ...baseWithTs];
  combined.sort((a, b) => (b.timestamp || 0) - (a.timestamp || 0));
  return combined;
}

function getFilteredLocalAssets() {
  const q = state.searchQuery.trim().toLowerCase();
  return state.assets.filter((a) => {
    if (state.desk !== "all" && a.category !== state.desk) return false;
    if (!q) return true;
    return (
      a.symbol.toLowerCase().includes(q) ||
      a.name.toLowerCase().includes(q) ||
      a.sector.toLowerCase().includes(q) ||
      a.thesis.toLowerCase().includes(q)
    );
  });
}

function getFilteredNews() {
  const q = state.searchQuery.trim().toLowerCase();
  return getMergedNews().filter((n) => {
    if (state.desk !== "all" && n.category !== state.desk) return false;
    if (state.sentimentFilter !== "ALL" && n.sentiment !== state.sentimentFilter) return false;
    if (state.impactFilter === "HIGH" && n.impact !== "HIGH") return false;
    if (!q) return true;
    return (
      n.title.toLowerCase().includes(q) ||
      (n.summary && n.summary.toLowerCase().includes(q)) ||
      (n.source && n.source.toLowerCase().includes(q)) ||
      (n.tickers && n.tickers.some((t) => t.toLowerCase().includes(q)))
    );
  });
}

// ======================== RENDERERS ========================
function renderTape() {
  const idxMap = new Map(state.idx.items.map((i) => [i.symbol, i]));
  const assetMap = new Map(state.assets.map((a) => [a.symbol, a]));
  const tapeOrder = [
    "SPX", "NDX", "DJI", "UKX", "DAX", "N225", "NIFTY", "HSI", "VIX",
    "NVDA", "AAPL", "US10Y", "MTG30", "WTI", "GOLD", "BTC", "DXY",
  ];

  dom.tapeBar.innerHTML = tapeOrder
    .map((sym) => {
      const idx = idxMap.get(sym);
      if (idx && idx.price > 0) {
        const cls = idx.changePct >= 0 ? "pos" : "neg";
        const sign = idx.changePct >= 0 ? "+" : "";
        const px = idx.price >= 1000 ? idx.price.toLocaleString(undefined, { maximumFractionDigits: 0 }) : idx.price.toFixed(2);
        return `
          <div class="tape-item" data-idx-sym="${idx.symbol}">
            <span class="tape-sym">${idx.symbol}</span>
            <span class="tape-px">${px}</span>
            <span class="${cls}">${sign}${idx.changePct.toFixed(2)}%</span>
          </div>
        `;
      }
      const a = assetMap.get(sym);
      if (!a) return "";
      const cls = a.changePct >= 0 ? "pos" : "neg";
      const sign = a.changePct >= 0 ? "+" : "";
      return `
        <div class="tape-item" data-sym="${a.symbol}" data-cat="${a.category}">
          <span class="tape-sym">${a.symbol}</span>
          <span class="tape-px">${formatLocalAssetPrice(a)}</span>
          <span class="${cls}">${sign}${a.changePct.toFixed(2)}%</span>
        </div>
      `;
    })
    .join("");
}

function renderDeskTabs() {
  dom.deskTabs.innerHTML = DESKS.map((d) => {
    const active = state.desk === d.id ? "active" : "";
    return `
      <button class="desk-tab ${active}" data-desk="${d.id}" title="${d.desc}">
        <span class="desk-key">${d.key}</span>
        <span>${d.code}</span>
        <span>${d.label}</span>
      </button>
    `;
  }).join("");
  const currentDesk = DESKS.find((d) => d.id === state.desk);
  dom.statusDesk.textContent = currentDesk ? currentDesk.label : "ALL";
}

function renderGlobalStockRow(s) {
  const active =
    state.selectedType === "global_stock" &&
    (state.selectedSymbol === s.fullSymbol || state.selectedSymbol === s.symbol)
      ? "active"
      : "";
  const cls = s.changePct >= 0 ? "pos" : "neg";
  const sign = s.changePct >= 0 ? "+" : "";
  const peText = s.pe != null && s.pe > 0 ? `P/E ${s.pe.toFixed(1)}x` : s.sector.slice(0, 12);
  return `
    <div class="asset-row ${active}" data-fullsym="${escapeHtml(s.fullSymbol)}" data-sym="${escapeHtml(s.symbol)}">
      <div>
        <div class="asset-sym-line">
          <span class="asset-sym">${escapeHtml(s.symbol)}</span>
          <span class="cat-badge">${escapeHtml(s.exchange)}</span>
        </div>
        <div class="asset-name">${escapeHtml(s.name)}</div>
      </div>
      <div class="asset-price">${fmtMoney(s.price, s.currency)}</div>
      <div class="asset-chg ${cls}">${sign}${s.changePct.toFixed(2)}%</div>
      <div class="asset-driver">
        <span class="driver-val">${fmtUsdCompact(s.marketCapUsd)}</span>
        <span class="driver-lbl">${escapeHtml(peText)}</span>
      </div>
    </div>
  `;
}

function renderLocalAssetRow(a) {
  const active =
    state.selectedType === "local_asset" && a.symbol === state.selectedSymbol
      ? "active"
      : (state.selectedType === "global_stock" && state.selectedSymbol === a.symbol ? "active" : "");
  const cls = a.changePct >= 0 ? "pos" : "neg";
  const sign = a.changePct >= 0 ? "+" : "";
  return `
    <div class="asset-row ${active}" data-local-sym="${escapeHtml(a.symbol)}" data-cat="${escapeHtml(a.category)}">
      <div>
        <div class="asset-sym-line">
          <span class="asset-sym">${escapeHtml(a.symbol)}</span>
          <span class="cat-badge">${escapeHtml(a.category.slice(0, 5))}</span>
        </div>
        <div class="asset-name">${escapeHtml(a.name)}</div>
      </div>
      <div class="asset-price">${formatLocalAssetPrice(a)}</div>
      <div class="asset-chg ${cls}">${sign}${a.changePct.toFixed(2)}%</div>
      <div class="asset-driver">
        <span class="driver-val">${escapeHtml(a.headlineMetric.value)}</span>
        <span class="driver-lbl">${escapeHtml(a.headlineMetric.label)}</span>
      </div>
    </div>
  `;
}

function renderGlobalIndexRow(idx) {
  const active =
    state.selectedType === "global_index" && state.selectedSymbol === idx.symbol
      ? "active"
      : "";
  const cls = idx.changePct >= 0 ? "pos" : "neg";
  const sign = idx.changePct >= 0 ? "+" : "";
  const pxText = idx.price > 0
    ? (idx.price >= 1000 ? idx.price.toLocaleString(undefined, { maximumFractionDigits: 0 }) : idx.price.toFixed(2))
    : "—";
  const peText = idx.pe != null ? `P/E ${idx.pe.toFixed(1)}x` : "VOLATILITY";
  const erpText = idx.erp != null ? `ERP ${idx.erp >= 0 ? "+" : ""}${idx.erp.toFixed(1)}%` : idx.region;
  return `
    <div class="asset-row ${active}" data-idx-sym="${escapeHtml(idx.symbol)}">
      <div>
        <div class="asset-sym-line">
          <span class="asset-sym">${escapeHtml(idx.symbol)}</span>
          <span class="cat-badge">${escapeHtml(idx.country)}</span>
        </div>
        <div class="asset-name">${escapeHtml(idx.name)}</div>
      </div>
      <div class="asset-price">${pxText}</div>
      <div class="asset-chg ${cls}">${sign}${idx.changePct.toFixed(2)}%</div>
      <div class="asset-driver">
        <span class="driver-val">${escapeHtml(peText)}</span>
        <span class="driver-lbl">${escapeHtml(erpText)}</span>
      </div>
    </div>
  `;
}

function renderAssetMatrix() {
  const isEqDesk = state.desk === "stocks";
  const isIdxDesk = state.desk === "indices";
  dom.eqsBar.classList.toggle("hidden", !isEqDesk);
  dom.idxBar.classList.toggle("hidden", !isIdxDesk);

  if (isIdxDesk) {
    dom.leftPaneTitle.textContent = "GLOBAL MARKET INDICES (WEI)";
    const q = state.searchQuery.trim().toLowerCase();
    const list = state.idx.items.filter((i) => {
      if (state.idx.region !== "ALL" && i.region !== state.idx.region) return false;
      if (!q) return true;
      return (
        i.symbol.toLowerCase().includes(q) ||
        i.name.toLowerCase().includes(q) ||
        i.country.toLowerCase().includes(q) ||
        (i.region && i.region.toLowerCase().includes(q)) ||
        (i.topSectors && i.topSectors.toLowerCase().includes(q))
      );
    });
    dom.assetCountBadge.textContent = state.idx.loading && !state.idx.items.length
      ? "LOADING INDICES..."
      : `${list.length} BENCHMARKS`;
    if (state.idx.loading && !state.idx.items.length) {
      dom.assetMatrix.innerHTML = `<div style="padding:16px;color:var(--amber);font-family:var(--font-mono);">Loading live global market indices...</div>`;
      return;
    }
    if (!list.length) {
      dom.assetMatrix.innerHTML = `<div style="padding:16px;color:var(--text-muted);font-family:var(--font-mono);">No indices match current filter.</div>`;
      return;
    }
    dom.assetMatrix.innerHTML = list.map(renderGlobalIndexRow).join("");
    return;
  }

  if (isEqDesk) {
    dom.leftPaneTitle.textContent = "WORLD EQUITY SCREENER (EQS)";
    const q = state.searchQuery.trim();
    if (q) {
      const items = state.globalSearchResults;
      dom.assetCountBadge.textContent = state.globalSearchLoading
        ? "SEARCHING WORLD..."
        : `${items.length} WORLD MATCHES`;
      if (state.globalSearchLoading && !items.length) {
        dom.assetMatrix.innerHTML = `<div style="padding:16px;color:var(--amber);font-family:var(--font-mono);">Querying global exchanges for "${escapeHtml(q)}"...</div>`;
        return;
      }
      if (!items.length) {
        dom.assetMatrix.innerHTML = `<div style="padding:16px;color:var(--text-muted);font-family:var(--font-mono);">No stocks or ETFs found matching "${escapeHtml(q)}".</div>`;
        return;
      }
      dom.assetMatrix.innerHTML = items.map(renderGlobalStockRow).join("");
      return;
    }

    const total = state.eqs.totalCount || state.eqs.items.length;
    dom.assetCountBadge.textContent = state.eqs.loading && !state.eqs.items.length
      ? "LOADING WORLD..."
      : `${total.toLocaleString()} LISTINGS • ${state.eqs.items.length} SHOWN`;

    if (state.eqs.loading && !state.eqs.items.length) {
      dom.assetMatrix.innerHTML = `<div style="padding:16px;color:var(--amber);font-family:var(--font-mono);">Loading live global equities universe...</div>`;
      return;
    }
    if (!state.eqs.items.length) {
      const fallback = state.assets.filter((a) => a.category === "stocks");
      dom.assetMatrix.innerHTML = fallback.map(renderLocalAssetRow).join("");
      return;
    }

    const canLoadMore = state.eqs.items.length < state.eqs.totalCount;
    const loadMoreHtml = canLoadMore
      ? `<div class="load-more-wrap"><button id="loadMoreStocksBtn" class="load-more-btn">${
          state.eqs.loading
            ? "LOADING NEXT 100..."
            : `LOAD NEXT 100 LISTINGS (${state.eqs.items.length} / ${state.eqs.totalCount.toLocaleString()})`
        }</button></div>`
      : "";
    dom.assetMatrix.innerHTML = state.eqs.items.map(renderGlobalStockRow).join("") + loadMoreHtml;
    return;
  }

  // Non-EQ/IDX desks (ALL ASSETS / Commodities / Crypto / Bonds / Housing / Macro)
  dom.leftPaneTitle.textContent = "CROSS-ASSET MATRIX";
  const localList = getFilteredLocalAssets();
  const q = state.searchQuery.trim();
  const matchingIndices = state.desk === "all" && q
    ? state.idx.items.filter(
        (i) =>
          i.symbol.toLowerCase().includes(q.toLowerCase()) ||
          i.name.toLowerCase().includes(q.toLowerCase()) ||
          i.country.toLowerCase().includes(q.toLowerCase())
      )
    : [];
  const extraWorld = state.desk === "all" && q ? state.globalSearchResults.slice(0, 12) : [];

  dom.assetCountBadge.textContent =
    state.desk === "all"
      ? `${localList.length} BENCHMARKS + ${state.idx.items.length} IDX`
      : `${localList.length} ASSETS`;

  const bannerHtml =
    state.desk === "all" && !q
      ? `<div class="eqs-banner">
          <span>WORLD: <strong style="color:var(--amber)">${(state.eqs.totalCount || 49295).toLocaleString()}+ STOCKS</strong> &bull; <strong style="color:var(--cyan)">${state.idx.items.length || 100}+ INDICES</strong></span>
          <div style="display:flex;gap:4px;">
            <button id="openIdxBtn" class="eqs-cta" style="background:var(--cyan);">INDICES</button>
            <button id="openEqsBtn" class="eqs-cta">WORLD EQS &rarr;</button>
          </div>
        </div>`
      : "";

  const idxPreviewHtml =
    state.desk === "all" && !q && state.idx.items.length
      ? `<div class="cmd-section-lbl">GLOBAL EQUITY INDICES (LIVE)</div>${state.idx.items.slice(0, 6).map(renderGlobalIndexRow).join("")}`
      : "";

  const idxSearchHtml = matchingIndices.length
    ? `<div class="cmd-section-lbl">GLOBAL INDICES (${matchingIndices.length})</div>${matchingIndices.map(renderGlobalIndexRow).join("")}`
    : "";

  const worldSection = extraWorld.length
    ? `<div class="cmd-section-lbl">GLOBAL EQUITY MATCHES (${extraWorld.length})</div>${extraWorld.map(renderGlobalStockRow).join("")}`
    : "";

  if (!localList.length && !extraWorld.length && !matchingIndices.length) {
    dom.assetMatrix.innerHTML = `${bannerHtml}<div style="padding:16px;color:var(--text-muted);font-family:var(--font-mono);">No matching assets. Press / to search all 147,000+ global equities &amp; indices.</div>`;
    return;
  }

  dom.assetMatrix.innerHTML =
    bannerHtml +
    idxSearchHtml +
    worldSection +
    idxPreviewHtml +
    `<div class="cmd-section-lbl">MULTI-ASSET BENCHMARKS</div>` +
    localList.map(renderLocalAssetRow).join("");
}

function renderNewsWire() {
  const list = getFilteredNews();
  dom.wireCountBadge.textContent = list.length;
  if (!list.length) {
    dom.newsWire.innerHTML = `<div style="padding:16px;color:var(--text-muted);font-family:var(--font-mono);">No wire stories match current filter. Press ESC to clear.</div>`;
    return;
  }
  if (!state.selectedNewsId || !list.some((i) => i.id === state.selectedNewsId)) {
    state.selectedNewsId = list[0].id;
  }

  dom.newsWire.innerHTML = list
    .map((item) => {
      const isActive = item.id === state.selectedNewsId;
      const tickersHtml = (item.tickers || [])
        .map((t) => `<span class="ticker-chip" data-ticker="${escapeHtml(t)}">${escapeHtml(t)}</span>`)
        .join("");
      const extLink = item.url
        ? `<a class="news-ext-link" href="${escapeHtml(item.url)}" target="_blank" rel="noopener noreferrer">SOURCE &#x2197;</a>`
        : "";
      return `
        <article class="news-item ${isActive ? "active" : ""}" data-id="${escapeHtml(item.id)}">
          <div class="news-meta">
            <span class="news-time">${formatRelativeTime(item)}</span>
            <span class="news-source">${escapeHtml(item.source)}</span>
            <span class="cat-badge">${escapeHtml(item.category)}</span>
            <span class="tag-sent ${item.sentiment}">${item.sentiment}</span>
            ${item.impact === "HIGH" ? `<span class="tag-impact-HIGH">HIGH</span>` : ""}
            ${item.live ? `<span class="tag-live">&bull; LIVE</span>` : ""}
          </div>
          <div class="news-title">${escapeHtml(item.title)}</div>
          ${isActive && item.summary ? `<div class="news-summary">${escapeHtml(item.summary)}</div>` : ""}
          ${(tickersHtml || extLink) ? `<div class="news-tickers">${tickersHtml}${extLink}</div>` : ""}
        </article>
      `;
    })
    .join("");
}

function renderInspectorTabs() {
  const buttons = dom.inspectorTabs.querySelectorAll(".subtab");
  buttons.forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.view === state.inspectorView);
  });
}

function renderGlobalStockDeepDive(stock, detail) {
  const cls = stock.changePct >= 0 ? "pos" : "neg";
  const sign = stock.changePct >= 0 ? "+" : "";
  const ratingCls = stock.rating?.includes("BUY") ? "BUY" : stock.rating?.includes("SELL") ? "SELL" : "HOLD";
  const curPre = currencyPrefix(stock.currency);

  const netCash =
    stock.cashUsd != null && stock.totalDebtUsd != null
      ? stock.cashUsd - stock.totalDebtUsd
      : null;
  const fcfYield =
    stock.fcfUsd != null && stock.marketCapUsd
      ? (stock.fcfUsd / stock.marketCapUsd) * 100
      : null;

  // Chart points from detail (or current range cache)
  const chartKey = `${stock.fullSymbol}:${state.chartRange}`;
  const chartObj = chartCache.get(chartKey) || detail?.chart;
  const points = (chartObj?.points || []).map((p) => p.c);
  const localBaseline = state.assets.find((a) => a.symbol === stock.symbol);
  const spark = points.length >= 2 ? points : localBaseline?.spark || [];

  const rangeButtons = ["1d", "1mo", "3mo", "1y", "5y"]
    .map((r) => `<button class="tf-btn ${state.chartRange === r ? "active" : ""}" data-range="${r}">${r.toUpperCase()}</button>`)
    .join("");

  // SEC EDGAR or local quarterly fallback
  const sec = detail?.sec;
  let secHtml = "";
  if (sec && sec.quarterly && sec.quarterly.length) {
    const qBars = sec.quarterly.slice(-4).map((q) => ({
      q: q.period,
      rev: q.revenue ? Number((q.revenue / 1e9).toFixed(2)) : 0,
      margin: q.marginPct,
      eps: q.eps ?? "—",
    }));
    secHtml = `
      <div class="chart-box">
        <div class="chart-head">
          <span>SEC EDGAR 10-Q/10-K FILINGS (CIK ${escapeHtml(sec.cik)})</span>
          <span>${escapeHtml(sec.entityName)}</span>
        </div>
        ${renderQuarterlyBarsSVG(qBars)}
        <table class="mini-table" style="margin-top:6px;">
          <thead>
            <tr><th>PERIOD</th><th class="r">REVENUE</th><th class="r">OP INC</th><th class="r">NET INC</th><th class="r">EPS</th></tr>
          </thead>
          <tbody>
            ${sec.quarterly
              .slice(-4)
              .reverse()
              .map(
                (q) => `
              <tr>
                <td>${escapeHtml(q.period)}</td>
                <td class="r">${fmtUsdCompact(q.revenue)}</td>
                <td class="r">${fmtUsdCompact(q.opIncome)}</td>
                <td class="r">${fmtUsdCompact(q.netIncome)}</td>
                <td class="r">${q.eps != null ? `$${q.eps.toFixed(2)}` : "—"}</td>
              </tr>`
              )
              .join("")}
          </tbody>
        </table>
      </div>`;
  } else if (localBaseline?.quarterly) {
    secHtml = `
      <div class="chart-box">
        <div class="chart-head">
          <span>QUARTERLY REVENUE ($B) &amp; MARGIN %</span>
          <span>LATEST EPS: $${localBaseline.quarterly[localBaseline.quarterly.length - 1].eps}</span>
        </div>
        ${renderQuarterlyBarsSVG(localBaseline.quarterly)}
      </div>`;
  }

  // Ticker-specific live news (CN)
  const tickerNews = detail?.news || [];
  const newsHtml = state.detailLoading && !detail
    ? `<div style="color:var(--text-muted);font-family:var(--font-mono);font-size:11px;">Loading live headlines for ${escapeHtml(stock.symbol)}...</div>`
    : tickerNews.length
    ? tickerNews
        .slice(0, 6)
        .map(
          (n) => `
        <div class="cn-item">
          <div class="cn-meta">
            <span style="color:var(--cyan)">${escapeHtml(n.source)}</span>
            <span>${formatRelativeTime(n)}</span>
            <span class="tag-sent ${n.sentiment}">${n.sentiment}</span>
          </div>
          <a class="cn-link" href="${escapeHtml(n.url || "#")}" target="_blank" rel="noopener noreferrer">${escapeHtml(n.title)}</a>
        </div>`
        )
        .join("")
    : `<div style="color:var(--text-muted);font-family:var(--font-mono);font-size:11px;">No recent ticker-specific headlines returned.</div>`;

  const thesisHtml = localBaseline
    ? `<div class="block-section">
        <div class="block-title">INSTITUTIONAL THESIS &amp; CATALYSTS</div>
        <p class="thesis-text">${escapeHtml(localBaseline.thesis)}</p>
        <ul class="catalyst-list" style="margin-top:6px;">
          ${(localBaseline.catalysts || []).map((c) => `<li>${escapeHtml(c)}</li>`).join("")}
        </ul>
      </div>`
    : "";

  return `
    <div class="inspector-pad">
      <div class="hero-card">
        <div>
          <div class="hero-sym">
            ${escapeHtml(stock.exchange)}:${escapeHtml(stock.symbol)}
            <span class="cat-badge">${escapeHtml(stock.country || "GLOBAL")}</span>
            <span class="rating-badge ${ratingCls}">${escapeHtml(stock.rating || "N/A")}</span>
          </div>
          <div class="hero-name">${escapeHtml(stock.name)}</div>
          <div class="hero-sector">
            ${escapeHtml(stock.sector)}${stock.industry ? ` &bull; ${escapeHtml(stock.industry)}` : ""}
            ${stock.employees ? ` &bull; ${fmtCount(stock.employees)} Emp` : ""}
          </div>
        </div>
        <div class="hero-right">
          <div class="hero-price">${fmtMoney(stock.price, stock.currency)}</div>
          <div class="hero-chg ${cls}">${sign}${stock.changePct.toFixed(2)}% (24H)</div>
        </div>
      </div>

      ${render52WeekRangeBar(stock.low52w, stock.high52w, stock.price, curPre)}

      <div class="chart-box">
        <div class="chart-head">
          <span>PRICE HISTORY (${state.chartRange.toUpperCase()}) ${state.detailLoading && !points.length ? "• LOADING..." : ""}</span>
          <div class="tf-group">${rangeButtons}</div>
        </div>
        ${renderPriceChartSVG(spark, stock.changePct, curPre, "")}
      </div>

      <div>
        <div class="fa-section-title">VALUATION &amp; MULTIPLES (FA)</div>
        <div class="kpi-grid">
          <div class="kpi-cell"><div class="kpi-lbl">MKT CAP (USD)</div><div class="kpi-val">${fmtUsdCompact(stock.marketCapUsd)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">ENTERPRISE VAL</div><div class="kpi-val">${fmtUsdCompact(stock.evUsd)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">P/E (TTM)</div><div class="kpi-val">${fmtRatio(stock.pe)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">EV / EBITDA</div><div class="kpi-val">${fmtRatio(stock.evEbitda)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">PRICE / SALES</div><div class="kpi-val">${fmtRatio(stock.ps)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">PRICE / BOOK</div><div class="kpi-val">${fmtRatio(stock.pb)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">PEG RATIO</div><div class="kpi-val">${fmtRatio(stock.peg, "", 2)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">BETA (1Y)</div><div class="kpi-val">${fmtRatio(stock.beta, "", 2)}</div></div>
        </div>
      </div>

      <div>
        <div class="fa-section-title">INCOME STATEMENT &amp; MARGINS (TTM)</div>
        <div class="kpi-grid">
          <div class="kpi-cell"><div class="kpi-lbl">REVENUE</div><div class="kpi-val">${fmtUsdCompact(stock.revenueUsd)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">REV GROWTH</div><div class="kpi-val ${stock.revGrowthYoY >= 0 ? "pos" : "neg"}">${fmtPct(stock.revGrowthYoY, true)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">GROSS MARGIN</div><div class="kpi-val">${fmtPct(stock.grossMargin)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">OP MARGIN</div><div class="kpi-val">${fmtPct(stock.opMargin)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">NET MARGIN</div><div class="kpi-val">${fmtPct(stock.netMargin)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">EBITDA</div><div class="kpi-val">${fmtUsdCompact(stock.ebitdaUsd)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">NET INCOME</div><div class="kpi-val">${fmtUsdCompact(stock.netIncomeUsd)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">EPS (TTM)</div><div class="kpi-val">${stock.eps != null ? fmtMoney(stock.eps, stock.currency) : "—"}</div></div>
        </div>
      </div>

      <div>
        <div class="fa-section-title">BALANCE SHEET, CASH FLOW &amp; RETURNS</div>
        <div class="kpi-grid">
          <div class="kpi-cell"><div class="kpi-lbl">CASH &amp; ST INV</div><div class="kpi-val">${fmtUsdCompact(stock.cashUsd)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">TOTAL DEBT</div><div class="kpi-val">${fmtUsdCompact(stock.totalDebtUsd)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">NET CASH/(DEBT)</div><div class="kpi-val ${netCash >= 0 ? "pos" : "neg"}">${fmtUsdCompact(netCash)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">DEBT / EQUITY</div><div class="kpi-val">${fmtRatio(stock.debtToEquity, "x", 2)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">ROE</div><div class="kpi-val">${fmtPct(stock.roe)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">ROIC</div><div class="kpi-val">${fmtPct(stock.roic)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">FREE CASH FLOW</div><div class="kpi-val">${fmtUsdCompact(stock.fcfUsd)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">FCF YIELD / DIV</div><div class="kpi-val">${fmtPct(fcfYield)} / ${fmtPct(stock.divYield)}</div></div>
        </div>
      </div>

      <div>
        <div class="fa-section-title">SHARE STRUCTURE &amp; LIQUIDITY</div>
        <div class="kpi-grid">
          <div class="kpi-cell"><div class="kpi-lbl">SHARES OUT</div><div class="kpi-val">${fmtCount(stock.totalShares)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">FLOAT SHARES</div><div class="kpi-val">${fmtCount(stock.floatShares)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">DAY VOLUME</div><div class="kpi-val">${fmtCount(stock.volume)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">CURRENT RATIO</div><div class="kpi-val">${fmtRatio(stock.currentRatio, "x", 2)}</div></div>
        </div>
      </div>

      ${secHtml}
      ${thesisHtml}

      <div class="block-section">
        <div class="block-title">COMPANY NEWS WIRE (CN) — ${escapeHtml(stock.symbol)}</div>
        ${newsHtml}
      </div>
    </div>
  `;
}

function renderGlobalIndexDeepDive(idx, detail) {
  const cls = idx.changePct >= 0 ? "pos" : "neg";
  const sign = idx.changePct >= 0 ? "+" : "";
  const pxText = idx.price > 0
    ? (idx.price >= 1000 ? idx.price.toLocaleString(undefined, { maximumFractionDigits: 2 }) : idx.price.toFixed(2))
    : "—";

  const chartKey = `IDX:${idx.symbol}:${state.chartRange}`;
  const chartObj = chartCache.get(chartKey) || detail?.chart;
  const points = (chartObj?.points || []).map((p) => p.c);
  const spark = points.length >= 2 ? points : (idx.spark || []);

  const rangeButtons = ["1d", "1mo", "3mo", "1y", "5y"]
    .map((r) => `<button class="tf-btn ${state.chartRange === r ? "active" : ""}" data-range="${r}">${r.toUpperCase()}</button>`)
    .join("");

  const indexNews = detail?.news || [];
  const newsHtml = state.detailLoading && !detail
    ? `<div style="color:var(--text-muted);font-family:var(--font-mono);font-size:11px;">Loading live headlines for ${escapeHtml(idx.symbol)}...</div>`
    : indexNews.length
    ? indexNews
        .slice(0, 6)
        .map(
          (n) => `
        <div class="cn-item">
          <div class="cn-meta">
            <span style="color:var(--cyan)">${escapeHtml(n.source)}</span>
            <span>${formatRelativeTime(n)}</span>
            <span class="tag-sent ${n.sentiment}">${n.sentiment}</span>
          </div>
          <a class="cn-link" href="${escapeHtml(n.url || "#")}" target="_blank" rel="noopener noreferrer">${escapeHtml(n.title)}</a>
        </div>`
        )
        .join("")
    : `<div style="color:var(--text-muted);font-family:var(--font-mono);font-size:11px;">No recent index-specific headlines returned.</div>`;

  const erpCls = idx.erp != null ? (idx.erp >= 0 ? "pos" : "neg") : "";
  const perf1mCls = idx.perf1mPct != null ? (idx.perf1mPct >= 0 ? "pos" : "neg") : "";

  return `
    <div class="inspector-pad">
      <div class="hero-card">
        <div>
          <div class="hero-sym">
            ${escapeHtml(idx.symbol)}
            <span class="cat-badge">${escapeHtml(idx.country || "GLOBAL")}</span>
            <span class="cat-badge" style="color:var(--cyan);border-color:rgba(56,189,248,0.4);">${escapeHtml(idx.region || "INDEX")}</span>
          </div>
          <div class="hero-name">${escapeHtml(idx.name)}</div>
          <div class="hero-sector">
            ${idx.constituents ? `${idx.constituents.toLocaleString()} Constituents &bull; ` : ""}${escapeHtml(idx.topSectors || "Benchmark Index")}
          </div>
        </div>
        <div class="hero-right">
          <div class="hero-price">${pxText} <span style="font-size:11px;color:var(--text-dim);">${escapeHtml(idx.currency || "")}</span></div>
          <div class="hero-chg ${cls}">${sign}${idx.changePct.toFixed(2)}% (24H)</div>
        </div>
      </div>

      ${render52WeekRangeBar(idx.low52w, idx.high52w, idx.price, "")}

      <div class="chart-box">
        <div class="chart-head">
          <span>INDEX HISTORY (${state.chartRange.toUpperCase()}) ${state.detailLoading && !points.length ? "• LOADING..." : ""}</span>
          <div class="tf-group">${rangeButtons}</div>
        </div>
        ${renderPriceChartSVG(spark, idx.changePct, "", "")}
      </div>

      <div>
        <div class="fa-section-title">INDEX VALUATION &amp; EQUITY RISK PREMIUM (ERP)</div>
        <div class="kpi-grid">
          <div class="kpi-cell"><div class="kpi-lbl">P/E (TTM)</div><div class="kpi-val">${fmtRatio(idx.pe)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">FWD P/E</div><div class="kpi-val">${fmtRatio(idx.fwdPe)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">PRICE / BOOK</div><div class="kpi-val">${fmtRatio(idx.pb, "x", 2)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">DIV YIELD</div><div class="kpi-val">${fmtPct(idx.divYield)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">EARNINGS YIELD</div><div class="kpi-val">${fmtPct(idx.earningsYield)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">10Y GOVT YIELD</div><div class="kpi-val">${fmtPct(idx.bond10y)}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">EQUITY RISK PREM</div><div class="kpi-val ${erpCls}">${idx.erp != null ? fmtPct(idx.erp, true) : "—"}</div></div>
          <div class="kpi-cell"><div class="kpi-lbl">1M PERF</div><div class="kpi-val ${perf1mCls}">${idx.perf1mPct != null ? fmtPct(idx.perf1mPct, true) : "—"}</div></div>
        </div>
      </div>

      <div class="block-section">
        <div class="block-title">INDEX COMPOSITION &amp; INSTITUTIONAL THESIS</div>
        <p class="thesis-text">${escapeHtml(idx.thesis || "Global market benchmark index.")}</p>
      </div>

      <div class="block-section">
        <div class="block-title">INDEX &amp; MACRO NEWS WIRE — ${escapeHtml(idx.symbol)}</div>
        ${newsHtml}
      </div>
    </div>
  `;
}

function renderLocalAssetDeepDive(asset) {
  const cls = asset.changePct >= 0 ? "pos" : "neg";
  const sign = asset.changePct >= 0 ? "+" : "";
  const kpisHtml = asset.metrics
    .map(
      (m) => `
      <div class="kpi-cell">
        <div class="kpi-lbl">${escapeHtml(m.label)}</div>
        <div class="kpi-val">${escapeHtml(m.value)}</div>
      </div>`
    )
    .join("");

  const supplyHtml = asset.supplyDemand
    ? `
      <div class="block-section">
        <div class="block-title">SUPPLY / DEMAND BALANCE</div>
        <div class="kpi-grid" style="grid-template-columns:repeat(3,1fr);">
          ${asset.supplyDemand
            .map(
              (s) => `
            <div class="kpi-cell">
              <div class="kpi-lbl">${escapeHtml(s.label)}</div>
              <div class="kpi-val">${escapeHtml(s.value)}</div>
            </div>`
            )
            .join("")}
        </div>
      </div>`
    : "";

  const catalystsHtml = (asset.catalysts || [])
    .map((c) => `<li>${escapeHtml(c)}</li>`)
    .join("");

  return `
    <div class="inspector-pad">
      <div class="hero-card">
        <div>
          <div class="hero-sym">${escapeHtml(asset.symbol)} <span class="cat-badge">${escapeHtml(asset.category)}</span></div>
          <div class="hero-name">${escapeHtml(asset.name)}</div>
          <div class="hero-sector">${escapeHtml(asset.sector)} &bull; ${escapeHtml(asset.mktCap)}</div>
        </div>
        <div class="hero-right">
          <div class="hero-price">${formatLocalAssetPrice(asset)}</div>
          <div class="hero-chg ${cls}">${sign}${asset.changePct.toFixed(2)}% (24H)</div>
        </div>
      </div>

      <div class="chart-box">
        <div class="chart-head">
          <span>10-SESSION FUNDAMENTAL TRAJECTORY</span>
          <span>${escapeHtml(asset.headlineMetric.label)}: ${escapeHtml(asset.headlineMetric.value)}</span>
        </div>
        ${renderPriceChartSVG(asset.spark, asset.changePct, asset.unit || "", asset.suffix || "")}
      </div>

      <div class="kpi-grid">${kpisHtml}</div>
      ${supplyHtml}

      <div class="block-section">
        <div class="block-title">INSTITUTIONAL FUNDAMENTAL THESIS</div>
        <p class="thesis-text">${escapeHtml(asset.thesis)}</p>
      </div>

      <div class="block-section">
        <div class="block-title">KEY CATALYSTS &amp; RISK MONITORS</div>
        <ul class="catalyst-list">${catalystsHtml}</ul>
      </div>
    </div>
  `;
}

function renderYieldCurveView() {
  const spread2s10s = Math.round((YIELD_CURVE.today[8] - YIELD_CURVE.today[4]) * 100);
  return `
    <div class="inspector-pad">
      <div class="chart-box">
        <div class="chart-head">
          <span>US TREASURY YIELD CURVE (TODAY vs 1M vs 1Y)</span>
          <span style="color:var(--amber)">2s10s: ${spread2s10s >= 0 ? "+" : ""}${spread2s10s} bps</span>
        </div>
        ${renderYieldCurveSVG(YIELD_CURVE)}
        <div style="display:flex;gap:14px;font-family:var(--font-mono);font-size:10px;margin-top:4px;color:var(--text-dim);">
          <span><span style="color:#ff9500">&mdash;</span> TODAY</span>
          <span><span style="color:#38bdf8">--</span> 1M AGO</span>
          <span><span style="color:#5b6b84">--</span> 1Y AGO</span>
        </div>
      </div>

      <div class="block-section">
        <div class="block-title">CENTRAL BANK POLICY &amp; IMPLIED PATH</div>
        <table class="mini-table">
          <thead>
            <tr>
              <th>CENTRAL BANK</th>
              <th class="r">RATE</th>
              <th>BIAS</th>
              <th class="r">NEXT PRICING</th>
            </tr>
          </thead>
          <tbody>
            ${CENTRAL_BANKS.map(
              (cb) => `
              <tr>
                <td>${escapeHtml(cb.bank)}</td>
                <td class="r">${escapeHtml(cb.rate)}</td>
                <td style="color:var(--cyan)">${escapeHtml(cb.bias)}</td>
                <td class="r">${escapeHtml(cb.impliedMove)}</td>
              </tr>`
            ).join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

function renderHousingView() {
  return `
    <div class="inspector-pad">
      <div class="kpi-grid">
        <div class="kpi-cell"><div class="kpi-lbl">30Y FIXED</div><div class="kpi-val">6.69%</div></div>
        <div class="kpi-cell"><div class="kpi-lbl">LOCK-IN GAP</div><div class="kpi-val" style="color:var(--amber)">277 bps</div></div>
        <div class="kpi-cell"><div class="kpi-lbl">MONTHS SUPPLY</div><div class="kpi-val">4.2 mos</div></div>
        <div class="kpi-cell"><div class="kpi-lbl">OFFICE CMBS DEL</div><div class="kpi-val neg">9.38%</div></div>
      </div>

      <div class="block-section">
        <div class="block-title">US METRO HOUSING FUNDAMENTALS &amp; INVENTORY</div>
        <table class="mini-table">
          <thead>
            <tr>
              <th>METRO</th>
              <th class="r">PRICE YoY</th>
              <th class="r">INV YoY</th>
              <th class="r">MEDIAN</th>
              <th class="r">STATUS</th>
            </tr>
          </thead>
          <tbody>
            ${HOUSING_METROS.map((m) => {
              const cls = m.priceYoY.startsWith("-") ? "neg" : "pos";
              return `
                <tr>
                  <td>${escapeHtml(m.metro)}</td>
                  <td class="r ${cls}">${escapeHtml(m.priceYoY)}</td>
                  <td class="r">${escapeHtml(m.invYoY)}</td>
                  <td class="r">${escapeHtml(m.median)}</td>
                  <td class="r" style="color:var(--amber)">${escapeHtml(m.status)}</td>
                </tr>`;
            }).join("")}
          </tbody>
        </table>
      </div>

      <div class="block-section">
        <div class="block-title">STRUCTURAL HOUSING DRIVERS</div>
        <ul class="catalyst-list">
          <li>78% of US mortgaged homeowners hold rates below 5.0%, suppressing existing turnover.</li>
          <li>Multifamily completions at 50-year highs are actively cooling Sunbelt asking rents and CPI Shelter.</li>
          <li>Public homebuilders capture ~31% of single-family inventory using 4.99% mortgage rate buydowns.</li>
        </ul>
      </div>
    </div>
  `;
}

function renderMacroCalendarView() {
  return `
    <div class="inspector-pad">
      <div class="block-section">
        <div class="block-title">GLOBAL ECONOMIC &amp; FUNDAMENTALS CALENDAR</div>
        <table class="mini-table">
          <thead>
            <tr>
              <th>TIME</th>
              <th>EVENT</th>
              <th class="r">ACT</th>
              <th class="r">CONS</th>
              <th class="r">PRIOR</th>
              <th class="r">SURPRISE</th>
            </tr>
          </thead>
          <tbody>
            ${MACRO_CALENDAR.map((e) => {
              const supCls = e.surprise.includes("+") || e.surprise === "BULLISH" ? "pos" : "neu";
              return `
                <tr>
                  <td style="color:var(--text-muted)">${escapeHtml(e.region)} ${escapeHtml(e.time.replace(" EST", ""))}</td>
                  <td>${escapeHtml(e.event)}</td>
                  <td class="r" style="font-weight:700">${escapeHtml(e.actual)}</td>
                  <td class="r">${escapeHtml(e.consensus)}</td>
                  <td class="r">${escapeHtml(e.prior)}</td>
                  <td class="r ${supCls}">${escapeHtml(e.surprise)}</td>
                </tr>`;
            }).join("")}
          </tbody>
        </table>
      </div>
    </div>
  `;
}

function renderInspector() {
  renderInspectorTabs();
  if (state.inspectorView === "curve") {
    dom.inspectorTitle.textContent = "YIELD CURVE & CENTRAL BANKS";
    dom.inspectorBody.innerHTML = renderYieldCurveView();
    return;
  }
  if (state.inspectorView === "housing") {
    dom.inspectorTitle.textContent = "HOUSING & CRE FUNDAMENTALS";
    dom.inspectorBody.innerHTML = renderHousingView();
    return;
  }
  if (state.inspectorView === "calendar") {
    dom.inspectorTitle.textContent = "ECONOMIC RELEASE CALENDAR";
    dom.inspectorBody.innerHTML = renderMacroCalendarView();
    return;
  }

  if (state.selectedType === "global_index" && state.activeGlobalIndex) {
    const idx = state.activeGlobalIndex;
    dom.statusAsset.textContent = `${idx.symbol} (${idx.country})`;
    dom.inspectorTitle.textContent = `${idx.symbol} // INDEX DES & ERP`;
    dom.inspectorBody.innerHTML = renderGlobalIndexDeepDive(idx, state.activeDetail);
    return;
  }

  if (state.selectedType === "global_stock" && state.activeGlobalStock) {
    const s = state.activeGlobalStock;
    dom.statusAsset.textContent = `${s.exchange}:${s.symbol}`;
    dom.inspectorTitle.textContent = `${s.exchange}:${s.symbol} // DES & FA`;
    dom.inspectorBody.innerHTML = renderGlobalStockDeepDive(s, state.activeDetail);
    return;
  }

  const asset = state.assets.find((a) => a.symbol === state.selectedSymbol) || state.assets[0];
  dom.statusAsset.textContent = asset.symbol;
  dom.inspectorTitle.textContent = `${asset.symbol} // FUNDAMENTAL SHEET`;
  dom.inspectorBody.innerHTML = renderLocalAssetDeepDive(asset);
}

function renderAll() {
  const t0 = performance.now();
  renderTape();
  renderDeskTabs();
  renderAssetMatrix();
  renderNewsWire();
  renderInspector();
  const dt = Math.max(0.1, performance.now() - t0).toFixed(1);
  dom.statusLatency.textContent = `RENDER ${dt}ms`;
}

// ======================== SELECTION & GLOBAL DATA LOADERS ========================
async function loadGlobalIndices(force = false) {
  state.idx.loading = true;
  if (state.desk === "indices") renderAssetMatrix();
  try {
    const qs = force ? "?force=1" : "";
    const res = await fetch(`/api/indices${qs}`);
    if (res.ok) {
      const data = await res.json();
      state.idx.items = data.items || [];
      if (state.eqs.totalCount > 0) {
        dom.statusUniverse.textContent = `${state.eqs.totalCount.toLocaleString()} STOCKS + ${state.idx.items.length} INDICES`;
      }
      if (state.selectedType === "global_index" && state.activeGlobalIndex) {
        const updated = state.idx.items.find((x) => x.symbol === state.activeGlobalIndex.symbol);
        if (updated) state.activeGlobalIndex = { ...state.activeGlobalIndex, ...updated };
      }
    }
  } catch {
    // Ignore transient network error
  } finally {
    state.idx.loading = false;
    renderTape();
    renderAssetMatrix();
    if (state.selectedType === "global_index") renderInspector();
  }
}

async function selectGlobalIndex(idxObjOrSym, switchInspector = true, rangeOverride = null) {
  let idx = typeof idxObjOrSym === "object" ? idxObjOrSym : null;
  const lookupKey = idx ? idx.symbol : String(idxObjOrSym).trim().toUpperCase();
  if (!idx) {
    idx = state.idx.items.find(
      (x) =>
        x.symbol.toUpperCase() === lookupKey ||
        (x.yahoo && x.yahoo.toUpperCase() === lookupKey) ||
        (x.tv && x.tv.toUpperCase() === lookupKey)
    );
  }
  if (rangeOverride) state.chartRange = rangeOverride;

  state.selectedType = "global_index";
  state.selectedSymbol = idx ? idx.symbol : lookupKey;
  if (switchInspector) state.inspectorView = "asset";

  const detailKey = `${state.selectedSymbol}:${state.chartRange}`;
  if (idx) {
    state.activeGlobalIndex = idx;
    state.activeDetail = indexDetailCache.get(detailKey) || null;
    state.detailLoading = !state.activeDetail;
    renderAll();
  } else {
    state.detailLoading = true;
    dom.inspectorTitle.textContent = `${lookupKey} // LOADING INDEX DATA...`;
    dom.inspectorBody.innerHTML = `<div style="padding:24px;color:var(--amber);font-family:var(--font-mono);">Loading live global index data for ${escapeHtml(lookupKey)}...</div>`;
  }

  const hit = indexDetailCache.get(detailKey);
  if (hit) {
    state.activeGlobalIndex = hit.index;
    state.activeDetail = hit;
    state.detailLoading = false;
    if (hit.chart?.points?.length) {
      chartCache.set(`IDX:${hit.index.symbol}:${state.chartRange}`, hit.chart);
    }
    renderAll();
    return;
  }

  try {
    const res = await fetch(
      `/api/index/detail?sym=${encodeURIComponent(lookupKey)}&range=${encodeURIComponent(state.chartRange)}`
    );
    if (res.ok) {
      const detail = await res.json();
      if (detail.found && detail.index) {
        const resolvedKey = `${detail.index.symbol}:${state.chartRange}`;
        indexDetailCache.set(detailKey, detail);
        indexDetailCache.set(resolvedKey, detail);
        if (detail.chart?.points?.length) {
          chartCache.set(`IDX:${detail.index.symbol}:${state.chartRange}`, detail.chart);
        }
        if (state.selectedType === "global_index" && (state.selectedSymbol === lookupKey || state.selectedSymbol === detail.index.symbol)) {
          state.activeGlobalIndex = detail.index;
          state.activeDetail = detail;
          state.selectedSymbol = detail.index.symbol;
        }
      }
    }
  } finally {
    state.detailLoading = false;
    renderAll();
  }
}

async function loadGlobalUniverse(append = false) {
  if (!append) {
    state.eqs.offset = 0;
    state.eqs.items = [];
  }
  state.eqs.loading = true;
  if (state.desk === "stocks") renderAssetMatrix();

  const qs = new URLSearchParams({
    instrument: state.eqs.instrument,
    country: state.eqs.country,
    sector: state.eqs.sector,
    sort: state.eqs.sortBy,
    order: state.eqs.sortOrder,
    offset: String(state.eqs.offset),
    limit: "100",
  });
  try {
    const res = await fetch(`/api/stocks/universe?${qs}`);
    if (res.ok) {
      const data = await res.json();
      state.eqs.totalCount = data.totalCount || 0;
      if (append) {
        const existing = new Set(state.eqs.items.map((x) => x.fullSymbol));
        const added = (data.items || []).filter((x) => !existing.has(x.fullSymbol));
        state.eqs.items = [...state.eqs.items, ...added];
      } else {
        state.eqs.items = data.items || [];
      }
      state.eqs.offset = state.eqs.items.length;
      if (state.eqs.totalCount > 0) {
        dom.statusUniverse.textContent = `${state.eqs.totalCount.toLocaleString()} STOCKS + ${state.idx.items.length || 100}+ INDICES`;
      }
      // If active stock is default NVDA without global fundamentals yet, hydrate it
      if (state.selectedType === "global_stock" && !state.activeGlobalStock && state.eqs.items.length) {
        const match = state.eqs.items.find((x) => x.symbol === state.selectedSymbol);
        if (match) {
          selectGlobalStock(match, false);
        }
      }
    }
  } catch {
    // Keep local fallback gracefully
  } finally {
    state.eqs.loading = false;
    renderAssetMatrix();
  }
}

async function selectGlobalStock(stockObjOrSym, switchInspector = true) {
  let stock = typeof stockObjOrSym === "object" ? stockObjOrSym : null;
  const lookupKey = stock ? stock.fullSymbol : String(stockObjOrSym).toUpperCase();

  if (!stock) {
    stock =
      state.eqs.items.find(
        (x) => x.fullSymbol.toUpperCase() === lookupKey || x.symbol.toUpperCase() === lookupKey
      ) ||
      state.globalSearchResults.find(
        (x) => x.fullSymbol.toUpperCase() === lookupKey || x.symbol.toUpperCase() === lookupKey
      );
  }

  state.selectedType = "global_stock";
  state.selectedSymbol = stock ? stock.fullSymbol : lookupKey;
  if (switchInspector) state.inspectorView = "asset";

  if (stock) {
    state.activeGlobalStock = stock;
    state.activeDetail = detailCache.get(stock.fullSymbol) || detailCache.get(stock.symbol) || null;
    state.detailLoading = !state.activeDetail;
    renderAll();
  } else {
    state.detailLoading = true;
    dom.inspectorTitle.textContent = `${lookupKey} // LOADING WORLD DATA...`;
    dom.inspectorBody.innerHTML = `<div style="padding:24px;color:var(--amber);font-family:var(--font-mono);">Querying global exchanges &amp; SEC EDGAR for ${escapeHtml(lookupKey)}...</div>`;
  }

  const cacheHit = detailCache.get(lookupKey);
  if (cacheHit) {
    state.activeGlobalStock = cacheHit.stock;
    state.activeDetail = cacheHit;
    state.detailLoading = false;
    if (cacheHit.chart?.points?.length) {
      chartCache.set(`${cacheHit.stock.fullSymbol}:1y`, cacheHit.chart);
    }
    renderAll();
    return;
  }

  try {
    const res = await fetch(`/api/stock/detail?sym=${encodeURIComponent(lookupKey)}`);
    if (res.ok) {
      const detail = await res.json();
      if (detail.found && detail.stock) {
        detailCache.set(lookupKey, detail);
        detailCache.set(detail.stock.fullSymbol, detail);
        detailCache.set(detail.stock.symbol, detail);
        if (detail.chart?.points?.length) {
          chartCache.set(`${detail.stock.fullSymbol}:1y`, detail.chart);
        }
        // Only apply if user hasn't clicked away
        if (state.selectedSymbol === lookupKey || state.selectedSymbol === detail.stock.fullSymbol) {
          state.activeGlobalStock = detail.stock;
          state.activeDetail = detail;
          state.selectedSymbol = detail.stock.fullSymbol;
          if (state.chartRange !== "1y") {
            loadStockChartRange(detail.stock, state.chartRange);
          }
        }
      }
    }
  } finally {
    state.detailLoading = false;
    renderAll();
  }
}

async function loadStockChartRange(stock, range) {
  state.chartRange = range;
  const key = `${stock.fullSymbol}:${range}`;
  if (chartCache.has(key)) {
    renderInspector();
    return;
  }
  renderInspector();
  try {
    const res = await fetch(
      `/api/stock/chart?sym=${encodeURIComponent(stock.symbol)}&exchange=${encodeURIComponent(stock.exchange)}&range=${encodeURIComponent(range)}`
    );
    if (res.ok) {
      const data = await res.json();
      chartCache.set(key, data);
      renderInspector();
    }
  } catch {
    // Ignore transient chart error
  }
}

function selectDesk(deskId, autoView = true) {
  state.desk = deskId;
  if (autoView) {
    if (deskId === "bonds") state.inspectorView = "curve";
    else if (deskId === "housing") state.inspectorView = "housing";
    else if (deskId === "macro") state.inspectorView = "calendar";
    else state.inspectorView = "asset";
  }

  if (deskId === "indices") {
    if (!state.idx.items.length && !state.idx.loading) {
      loadGlobalIndices(false);
    } else if (state.idx.items.length && state.selectedType !== "global_index") {
      selectGlobalIndex(state.idx.items[0], false);
    }
  } else if (deskId === "stocks") {
    if (!state.eqs.items.length && !state.eqs.loading) {
      loadGlobalUniverse(false);
    } else if (state.eqs.items.length && state.selectedType !== "global_stock") {
      selectGlobalStock(state.eqs.items[0], false);
    }
  } else if (deskId !== "all") {
    const visible = getFilteredLocalAssets();
    if (visible.length) {
      state.selectedType = "local_asset";
      state.selectedSymbol = visible[0].symbol;
    }
  }
  renderAll();
}

function selectAsset(symbolOrFull) {
  const upper = symbolOrFull.trim().toUpperCase();
  // Check non-equity local assets first (Commodities, Crypto, Bonds, Housing, Macro)
  const localNonEq = state.assets.find(
    (a) => a.category !== "stocks" && a.symbol.toUpperCase() === upper
  );
  if (localNonEq) {
    state.selectedType = "local_asset";
    state.selectedSymbol = localNonEq.symbol;
    state.inspectorView = "asset";
    if (state.desk !== "all" && state.desk !== localNonEq.category) {
      state.desk = "all";
    }
    renderAll();
    return true;
  }

  // Check global market indices (SPX, NIFTY, DAX, N225, TASI, VIX, etc.)
  const idxMatch = state.idx.items.find(
    (i) =>
      i.symbol.toUpperCase() === upper ||
      (i.yahoo && i.yahoo.toUpperCase() === upper) ||
      (i.tv && i.tv.toUpperCase() === upper)
  );
  if (idxMatch) {
    selectGlobalIndex(idxMatch);
    return true;
  }

  // Otherwise route equities (including AAPL, NVDA, RELIANCE, 7203, SAP, TSLA, etc.) through global engine
  const eqMatch =
    state.eqs.items.find((x) => x.fullSymbol.toUpperCase() === upper || x.symbol.toUpperCase() === upper) ||
    state.globalSearchResults.find((x) => x.fullSymbol.toUpperCase() === upper || x.symbol.toUpperCase() === upper);

  if (eqMatch) {
    selectGlobalStock(eqMatch);
    return true;
  }

  // Local equity fallback immediately + hydrate live global fundamentals
  const localEq = state.assets.find((a) => a.category === "stocks" && a.symbol.toUpperCase() === upper);
  if (localEq) {
    state.selectedType = "local_asset";
    state.selectedSymbol = localEq.symbol;
    state.inspectorView = "asset";
    renderAll();
    selectGlobalStock(localEq.symbol);
    return true;
  }
  return false;
}

// ======================== COMMAND BAR ENGINE ========================
const COMMANDS = [
  { cmd: "IDX", desc: "All Global Market Indices (WEI & ERP)", run: () => selectDesk("indices") },
  { cmd: "EQ", desc: "World Equity Screener (49,000+ Stocks)", run: () => selectDesk("stocks") },
  { cmd: "TOP", desc: "All-Asset Executive Desk", run: () => selectDesk("all") },
  { cmd: "CMDTY", desc: "Commodities & Supply Balances", run: () => selectDesk("commodities") },
  { cmd: "CRYP", desc: "Crypto & On-Chain Desk", run: () => selectDesk("crypto") },
  { cmd: "FI", desc: "Bonds, Credit & Yield Curve", run: () => selectDesk("bonds") },
  { cmd: "HOUSING", desc: "Housing, Mortgages & CRE", run: () => selectDesk("housing") },
  { cmd: "ECO", desc: "Macro Calendar & G10 FX", run: () => selectDesk("macro") },
  { cmd: "CURVE", desc: "US Treasury Yield Curve", run: () => { state.inspectorView = "curve"; renderInspector(); } },
  { cmd: "CAL", desc: "Economic Release Calendar", run: () => { state.inspectorView = "calendar"; renderInspector(); } },
  { cmd: "SYNC", desc: "Force Live RSS & Quote Sync", run: () => syncLiveFeeds(true) },
  { cmd: "HELP", desc: "Show Keyboard Shortcuts", run: () => toggleHelp(true) },
];

function getCommandSuggestions(raw) {
  const q = raw.trim().toUpperCase();
  const idxMatches = state.idx.items
    .filter(
      (i) =>
        !q ||
        i.symbol.toUpperCase().includes(q) ||
        i.name.toUpperCase().includes(q) ||
        i.country.toUpperCase().includes(q)
    )
    .slice(0, 5)
    .map((i) => ({
      section: "WORLD INDICES",
      cmd: i.symbol,
      badge: `${i.country} • IDX`,
      desc: `${i.name} — ${i.price > 0 ? i.price.toLocaleString(undefined, { maximumFractionDigits: 2 }) : "—"}`,
      run: () => selectGlobalIndex(i),
    }));

  const localMatches = state.assets
    .filter((a) => !q || a.symbol.includes(q) || a.name.toUpperCase().includes(q))
    .slice(0, 4)
    .map((a) => ({
      section: "BENCHMARKS",
      cmd: a.symbol,
      badge: a.category.toUpperCase(),
      desc: `${a.name} — ${formatLocalAssetPrice(a)}`,
      run: () => selectAsset(a.symbol),
    }));

  const globalMatches = (q ? state.cmdGlobalMatches : state.eqs.items.slice(0, 4))
    .slice(0, 6)
    .map((s) => ({
      section: "WORLD EQUITIES",
      cmd: s.symbol,
      badge: `${s.exchange} • ${s.country}`,
      desc: `${s.name} — ${fmtMoney(s.price, s.currency)} (${fmtUsdCompact(s.marketCapUsd)})`,
      run: () => selectGlobalStock(s),
    }));

  const cmdMatches = COMMANDS
    .filter((c) => !q || c.cmd.includes(q) || c.desc.toUpperCase().includes(q))
    .slice(0, 4)
    .map((c) => ({
      section: "COMMANDS",
      cmd: c.cmd,
      badge: "CMD",
      desc: c.desc,
      run: c.run,
    }));

  // Deduplicate symbols favoring world indices & equities
  const seen = new Set();
  const merged = [];
  for (const it of [...idxMatches, ...globalMatches, ...localMatches, ...cmdMatches]) {
    const key = `${it.cmd}:${it.badge}`;
    if (!seen.has(key)) {
      seen.add(key);
      merged.push(it);
    }
  }
  return merged.slice(0, 12);
}

function renderCmdDropdown() {
  if (document.activeElement !== dom.cmdInput) {
    dom.cmdDropdown.classList.add("hidden");
    return;
  }
  const items = getCommandSuggestions(dom.cmdInput.value);
  if (!items.length) {
    dom.cmdDropdown.classList.add("hidden");
    return;
  }
  if (state.cmdHighlight >= items.length) state.cmdHighlight = 0;

  dom.cmdDropdown.classList.remove("hidden");
  dom.cmdDropdown.innerHTML = items
    .map(
      (it, idx) => `
      <div class="cmd-item ${idx === state.cmdHighlight ? "active" : ""}" data-idx="${idx}">
        <span class="cmd-item-left">
          <strong>${escapeHtml(it.cmd)}</strong>
          <span class="cat-badge">${escapeHtml(it.badge)}</span>
        </span>
        <span class="cmd-item-sub">${escapeHtml(it.desc)}</span>
      </div>`
    )
    .join("");

  dom.cmdDropdown.querySelectorAll(".cmd-item").forEach((el) => {
    el.addEventListener("mousedown", (e) => {
      e.preventDefault();
      const idx = Number(el.dataset.idx);
      items[idx]?.run();
      dom.cmdInput.value = "";
      dom.cmdInput.blur();
      dom.cmdDropdown.classList.add("hidden");
    });
  });
}

async function executeCommand(raw) {
  const token = raw.trim().toUpperCase();
  if (!token) return;

  const aliasMap = {
    ALL: "all", TOP: "all",
    IDX: "indices", WEI: "indices", INDICES: "indices", INDEX: "indices",
    STOCKS: "stocks", EQ: "stocks", EQS: "stocks",
    COMMODITIES: "commodities", CMDTY: "commodities",
    CRYPTO: "crypto", CRYP: "crypto",
    BONDS: "bonds", FI: "bonds", RATES: "bonds",
    HOUSING: "housing", RE: "housing", REALESTATE: "housing",
    MACRO: "macro", ECO: "macro", FX: "macro",
  };
  if (aliasMap[token]) {
    selectDesk(aliasMap[token]);
    return;
  }
  const exact = COMMANDS.find((c) => c.cmd === token);
  if (exact) {
    exact.run();
    return;
  }

  const parts = token.split(/\s+/);
  const last = parts[parts.length - 1];
  if (selectAsset(last) || selectAsset(token)) {
    return;
  }

  // Query ANY stock worldwide via backend lookup (e.g., TSLA, RELIANCE, 7203, SAP, ASML)
  await selectGlobalStock(raw.trim());
}

// ======================== LIVE BACKEND SYNC ========================
async function syncLiveFeeds(force = false) {
  const qs = force ? "?force=1" : "";
  dom.feedStatus.textContent = "SYNCING...";
  try {
    const [newsRes, quotesRes] = await Promise.all([
      fetch(`/api/news${qs}`),
      fetch(`/api/quotes${qs}`),
    ]);
    if (force) {
      loadGlobalIndices(true);
    }
    if (newsRes.ok) {
      const newsData = await newsRes.json();
      if (Array.isArray(newsData.items) && newsData.items.length) {
        state.liveNews = newsData.items;
      }
      state.liveNewsMeta = newsData;
    }
    if (quotesRes.ok) {
      const qData = await quotesRes.json();
      state.liveQuotesMeta = qData;
      applyLiveQuotes(qData);
    }

    const liveFeeds = state.liveNewsMeta.liveSources || 0;
    const totalFeeds = state.liveNewsMeta.totalSources || 10;
    if (liveFeeds > 0 || state.liveQuotesMeta.live) {
      dom.liveDot.classList.add("live");
      dom.feedStatus.textContent = `LIVE RSS ${liveFeeds}/${totalFeeds} • ${state.liveNewsMeta.fetchMs || 0}ms`;
    } else {
      dom.liveDot.classList.remove("live");
      dom.feedStatus.textContent = "CURATED DESK MODE";
    }
    renderAll();
  } catch {
    dom.liveDot.classList.remove("live");
    dom.feedStatus.textContent = "LOCAL DESK MODE";
  }
}

function rescaleSpark(spark, targetLast) {
  if (!Array.isArray(spark) || !spark.length || !targetLast) return spark;
  const last = spark[spark.length - 1];
  if (!last) return spark;
  const ratio = targetLast / last;
  return spark.map((v) => Number((v * ratio).toFixed(4)));
}

function applyLiveQuotes(qData) {
  const yahoo = qData.quotes || {};
  const crypto = qData.crypto || {};
  state.assets.forEach((asset) => {
    if (asset.yahooSym && yahoo[asset.yahooSym]) {
      const q = yahoo[asset.yahooSym];
      if (q.price > 0) {
        asset.price = q.price;
        asset.changePct = q.changePct;
        asset.spark = Array.isArray(q.spark) && q.spark.length >= 2
          ? q.spark
          : rescaleSpark(asset.spark, q.price);
      }
    }
    if (crypto[asset.symbol]) {
      const c = crypto[asset.symbol];
      if (c.price > 0) {
        asset.price = c.price;
        asset.changePct = Number(c.changePct.toFixed(2));
        asset.spark = rescaleSpark(asset.spark, c.price);
      }
      if (c.marketCap > 0) {
        const mc = c.marketCap >= 1e12
          ? `$${(c.marketCap / 1e12).toFixed(2)}T`
          : `$${(c.marketCap / 1e9).toFixed(1)}B`;
        asset.mktCap = mc;
        const mCapMetric = asset.metrics.find((m) => m.label === "Market Cap");
        if (mCapMetric) mCapMetric.value = mc;
      }
      if (c.volume24h > 0) {
        const volStr = `$${(c.volume24h / 1e9).toFixed(1)}B`;
        const volMetric = asset.metrics.find((m) => m.label === "24h Spot Vol");
        if (volMetric) volMetric.value = volStr;
      }
    }
  });
}

function toggleHelp(show) {
  dom.helpModal.classList.toggle(
    "hidden",
    show !== undefined ? !show : !dom.helpModal.classList.contains("hidden")
  );
}

function updateClocks() {
  const now = new Date();
  const fmt = (tz) => now.toLocaleTimeString("en-GB", { timeZone: tz, hour12: false });
  dom.clocks.textContent = `NY ${fmt("America/New_York")} | LDN ${fmt("Europe/London")} | TYO ${fmt("Asia/Tokyo")}`;
}

// ======================== EVENT WIRING ========================
function initEvents() {
  dom.deskTabs.addEventListener("click", (e) => {
    const btn = e.target.closest(".desk-tab");
    if (btn) selectDesk(btn.dataset.desk);
  });

  dom.tapeBar.addEventListener("click", (e) => {
    const item = e.target.closest(".tape-item");
    if (!item) return;
    if (item.dataset.idxSym) {
      selectGlobalIndex(item.dataset.idxSym);
    } else if (item.dataset.sym) {
      selectAsset(item.dataset.sym);
    }
  });

  dom.idxBar.addEventListener("click", (e) => {
    const btn = e.target.closest(".pill");
    if (!btn || !btn.dataset.region) return;
    state.idx.region = btn.dataset.region;
    dom.idxBar.querySelectorAll(".pill").forEach((p) => {
      p.classList.toggle("active", p.dataset.region === state.idx.region);
    });
    renderAssetMatrix();
  });

  dom.assetMatrix.addEventListener("click", (e) => {
    if (e.target.closest("#openIdxBtn")) {
      selectDesk("indices");
      return;
    }
    if (e.target.closest("#openEqsBtn")) {
      selectDesk("stocks");
      return;
    }
    if (e.target.closest("#loadMoreStocksBtn")) {
      loadGlobalUniverse(true);
      return;
    }
    const row = e.target.closest(".asset-row");
    if (!row) return;
    if (row.dataset.idxSym) {
      selectGlobalIndex(row.dataset.idxSym);
    } else if (row.dataset.fullsym) {
      selectGlobalStock(row.dataset.fullsym);
    } else if (row.dataset.localSym) {
      selectAsset(row.dataset.localSym);
    }
  });

  dom.eqsInstrument.addEventListener("change", () => {
    state.eqs.instrument = dom.eqsInstrument.value;
    loadGlobalUniverse(false);
  });
  dom.eqsCountry.addEventListener("change", () => {
    state.eqs.country = dom.eqsCountry.value;
    loadGlobalUniverse(false);
  });
  dom.eqsSector.addEventListener("change", () => {
    state.eqs.sector = dom.eqsSector.value;
    loadGlobalUniverse(false);
  });
  dom.eqsSort.addEventListener("change", () => {
    const [sortBy, sortOrder] = dom.eqsSort.value.split(":");
    state.eqs.sortBy = sortBy;
    state.eqs.sortOrder = sortOrder;
    loadGlobalUniverse(false);
  });

  dom.newsWire.addEventListener("click", (e) => {
    const chip = e.target.closest(".ticker-chip");
    if (chip) {
      e.stopPropagation();
      selectAsset(chip.dataset.ticker);
      return;
    }
    if (e.target.closest(".news-ext-link")) return;
    const item = e.target.closest(".news-item");
    if (item) {
      state.selectedNewsId = item.dataset.id;
      renderNewsWire();
    }
  });

  dom.inspectorTabs.addEventListener("click", (e) => {
    const btn = e.target.closest(".subtab");
    if (btn) {
      state.inspectorView = btn.dataset.view;
      renderInspector();
    }
  });

  dom.inspectorBody.addEventListener("click", (e) => {
    const tf = e.target.closest(".tf-btn");
    if (!tf) return;
    if (state.selectedType === "global_index" && state.activeGlobalIndex) {
      selectGlobalIndex(state.activeGlobalIndex, false, tf.dataset.range);
    } else if (state.activeGlobalStock) {
      loadStockChartRange(state.activeGlobalStock, tf.dataset.range);
    }
  });

  dom.wireSearch.addEventListener("input", () => {
    state.searchQuery = dom.wireSearch.value;
    const q = state.searchQuery.trim();
    clearTimeout(searchTimer);
    if (!q) {
      state.globalSearchResults = [];
      state.globalSearchLoading = false;
      renderAll();
      return;
    }
    state.globalSearchLoading = true;
    renderAll();
    searchTimer = setTimeout(async () => {
      try {
        const res = await fetch(`/api/stocks/search?q=${encodeURIComponent(q)}&limit=35`);
        if (res.ok && dom.wireSearch.value.trim() === q) {
          const data = await res.json();
          state.globalSearchResults = data.items || [];
        }
      } finally {
        state.globalSearchLoading = false;
        renderAssetMatrix();
      }
    }, 180);
  });

  dom.sentimentFilters.addEventListener("click", (e) => {
    const btn = e.target.closest(".pill");
    if (!btn) return;
    if (btn.dataset.impact === "HIGH") {
      state.impactFilter = state.impactFilter === "HIGH" ? null : "HIGH";
      btn.classList.toggle("active", state.impactFilter === "HIGH");
    } else if (btn.dataset.sentiment) {
      state.sentimentFilter = btn.dataset.sentiment;
      dom.sentimentFilters.querySelectorAll("[data-sentiment]").forEach((p) => {
        p.classList.toggle("active", p.dataset.sentiment === state.sentimentFilter);
      });
    }
    renderNewsWire();
  });

  dom.cmdInput.addEventListener("focus", () => {
    state.cmdHighlight = -1;
    renderCmdDropdown();
  });
  dom.cmdInput.addEventListener("input", () => {
    state.cmdHighlight = -1;
    const q = dom.cmdInput.value.trim();
    renderCmdDropdown();
    clearTimeout(cmdSearchTimer);
    if (!q) {
      state.cmdGlobalMatches = [];
      return;
    }
    cmdSearchTimer = setTimeout(async () => {
      try {
        const res = await fetch(`/api/stocks/search?q=${encodeURIComponent(q)}&limit=10`);
        if (res.ok && dom.cmdInput.value.trim() === q) {
          const data = await res.json();
          state.cmdGlobalMatches = data.items || [];
          renderCmdDropdown();
        }
      } catch {
        // ignore
      }
    }, 150);
  });
  dom.cmdInput.addEventListener("blur", () => {
    setTimeout(() => dom.cmdDropdown.classList.add("hidden"), 130);
  });
  dom.cmdInput.addEventListener("keydown", (e) => {
    const items = getCommandSuggestions(dom.cmdInput.value);
    if (e.key === "ArrowDown") {
      e.preventDefault();
      e.stopPropagation();
      state.cmdHighlight = (state.cmdHighlight + 1) % Math.max(1, items.length);
      renderCmdDropdown();
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      e.stopPropagation();
      state.cmdHighlight =
        (state.cmdHighlight <= 0 ? items.length : state.cmdHighlight) - 1;
      renderCmdDropdown();
    } else if (e.key === "Enter") {
      e.preventDefault();
      e.stopPropagation();
      if (state.cmdHighlight >= 0 && items[state.cmdHighlight]) {
        items[state.cmdHighlight].run();
      } else if (dom.cmdInput.value.trim()) {
        executeCommand(dom.cmdInput.value);
      } else if (items[0]) {
        items[0].run();
      }
      dom.cmdInput.value = "";
      dom.cmdInput.blur();
      dom.cmdDropdown.classList.add("hidden");
    } else if (e.key === "Escape") {
      e.stopPropagation();
      dom.cmdInput.value = "";
      dom.cmdInput.blur();
      dom.cmdDropdown.classList.add("hidden");
    }
  });

  dom.cmdGoBtn.addEventListener("click", () => {
    if (dom.cmdInput.value.trim()) {
      executeCommand(dom.cmdInput.value);
      dom.cmdInput.value = "";
      dom.cmdInput.blur();
      dom.cmdDropdown.classList.add("hidden");
    }
  });

  dom.refreshBtn.addEventListener("click", () => syncLiveFeeds(true));
  dom.helpBtn.addEventListener("click", () => toggleHelp(true));
  dom.closeHelpBtn.addEventListener("click", () => toggleHelp(false));
  dom.helpModal.addEventListener("click", (e) => {
    if (e.target === dom.helpModal) toggleHelp(false);
  });

  window.addEventListener("keydown", (e) => {
    const inInput = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName);
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      dom.cmdInput.focus();
      return;
    }
    if (e.key === "Escape") {
      if (!dom.helpModal.classList.contains("hidden")) {
        toggleHelp(false);
      } else if (state.searchQuery) {
        state.searchQuery = "";
        state.globalSearchResults = [];
        dom.wireSearch.value = "";
        renderAll();
      }
      return;
    }
    if (inInput) return;

    if (e.key === "/") {
      e.preventDefault();
      dom.cmdInput.focus();
    } else if (e.key === "?") {
      e.preventDefault();
      toggleHelp();
    } else if (e.key.toLowerCase() === "r") {
      e.preventDefault();
      syncLiveFeeds(true);
    } else if (e.key >= "1" && e.key <= "8") {
      const desk = DESKS[Number(e.key) - 1];
      if (desk) selectDesk(desk.id);
    } else if (e.key.toLowerCase() === "j" || e.key.toLowerCase() === "k") {
      const list = getFilteredNews();
      if (!list.length) return;
      const idx = list.findIndex((n) => n.id === state.selectedNewsId);
      const nextIdx =
        e.key.toLowerCase() === "j"
          ? Math.min(list.length - 1, idx + 1)
          : Math.max(0, idx - 1);
      state.selectedNewsId = list[nextIdx].id;
      renderNewsWire();
      const activeEl = dom.newsWire.querySelector(".news-item.active");
      activeEl?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") {
      const list = getFilteredNews();
      const current = list.find((n) => n.id === state.selectedNewsId);
      if (current?.tickers?.length) {
        selectAsset(current.tickers[0]);
      }
    }
  });
}

// ======================== BOOT ========================
initEvents();
renderAll();
updateClocks();
setInterval(updateClocks, 1000);
setTimeout(() => {
  syncLiveFeeds(false);
  loadGlobalIndices(false);
  loadGlobalUniverse(false);
  selectGlobalStock("NVDA", false);
}, 120);
setInterval(() => syncLiveFeeds(false), 90_000);
