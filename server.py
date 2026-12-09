"""Meridian Terminal - High-speed multi-asset & global equities backend.

Zero-dependency Python 3 standard library HTTP server that:
1. Serves static terminal files with cache headers.
2. Aggregates live multi-asset RSS news feeds (Stocks, Macro, Commodities, Crypto,
   Bonds/Fed, Housing/RE) concurrently with TTL caching.
3. Queries global equity fundamentals across ~49,000+ primary listed companies
   worldwide (US, India, Europe, UK, Japan, China, Korea, Canada, LatAm, etc.),
   supports real-time global ticker/company search, multi-timeframe OHLC charts,
   ticker-specific news, and official SEC EDGAR XBRL financial statements.
"""

from __future__ import annotations

import concurrent.futures
from email.utils import parsedate_to_datetime
import html
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import threading
import time
from typing import Any
from urllib.parse import parse_qs, quote, urlparse
import urllib.request
import xml.etree.ElementTree as ET

ROOT_DIR = Path(__file__).resolve().parent
STATIC_DIR = ROOT_DIR / "static"

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
)
SEC_USER_AGENT = "MeridianTerminal research@meridian-terminal.local"

RSS_FEEDS: list[dict[str, str]] = [
    {
        "source": "CNBC Markets",
        "category": "stocks",
        "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114",
    },
    {
        "source": "CNBC Economy",
        "category": "macro",
        "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258",
    },
    {
        "source": "CNBC Real Estate",
        "category": "housing",
        "url": "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000115",
    },
    {
        "source": "MarketWatch Top",
        "category": "stocks",
        "url": "https://feeds.content.dowjones.io/public/rss/mw_topstories",
    },
    {
        "source": "MarketWatch Real Estate",
        "category": "housing",
        "url": "https://feeds.content.dowjones.io/public/rss/mw_realestate",
    },
    {
        "source": "CoinDesk",
        "category": "crypto",
        "url": "https://www.coindesk.com/arc/outboundfeeds/rss/",
    },
    {
        "source": "Federal Reserve",
        "category": "bonds",
        "url": "https://www.federalreserve.gov/feeds/press_all.xml",
    },
    {
        "source": "OilPrice / Energy",
        "category": "commodities",
        "url": "https://oilprice.com/rss/main",
    },
    {
        "source": "Kitco Metals",
        "category": "commodities",
        "url": "https://www.kitco.com/rss/category/commodities/",
    },
    {
        "source": "Calculated Risk",
        "category": "housing",
        "url": "https://www.calculatedriskblog.com/feeds/posts/default?alt=rss",
    },
]

YAHOO_SYMBOLS: dict[str, str] = {
    "SPY": "SPY",
    "QQQ": "QQQ",
    "AAPL": "AAPL",
    "NVDA": "NVDA",
    "MSFT": "MSFT",
    "JPM": "JPM",
    "XOM": "XOM",
    "CL=F": "CL=F",
    "BZ=F": "BZ=F",
    "GC=F": "GC=F",
    "SI=F": "SI=F",
    "HG=F": "HG=F",
    "NG=F": "NG=F",
    "^TNX": "^TNX",
    "^FVX": "^FVX",
    "^TYX": "^TYX",
    "^IRX": "^IRX",
    "DX-Y.NYB": "DX-Y.NYB",
    "VNQ": "VNQ",
}

COINGECKO_IDS = "bitcoin,ethereum,solana,binancecoin,ripple,chainlink"

# TradingView global scanner columns for full Bloomberg-style fundamental coverage
TV_SCAN_URL = "https://scanner.tradingview.com/global/scan"
TV_COLUMNS = [
    "name",                          # 0
    "description",                   # 1
    "exchange",                      # 2
    "sector",                        # 3
    "industry",                      # 4
    "country",                       # 5
    "currency",                      # 6
    "close",                         # 7
    "change",                        # 8
    "volume",                        # 9
    "market_cap_basic",              # 10
    "enterprise_value_fq",           # 11
    "price_earnings_ttm",            # 12
    "price_sales_ratio",             # 13
    "price_book_fq",                 # 14
    "enterprise_value_ebitda_ttm",   # 15
    "price_earnings_growth_ttm",     # 16
    "earnings_per_share_basic_ttm",  # 17
    "total_revenue_ttm",             # 18
    "total_revenue_yoy_growth_ttm",  # 19
    "gross_margin_ttm",              # 20
    "operating_margin_ttm",          # 21
    "net_margin_ttm",                # 22
    "ebitda_ttm",                    # 23
    "net_income_ttm",                # 24
    "total_debt_fq",                 # 25
    "cash_n_short_term_invest_fq",   # 26
    "total_assets_fq",               # 27
    "return_on_equity",              # 28
    "return_on_assets",              # 29
    "return_on_invested_capital",    # 30
    "debt_to_equity_fq",             # 31
    "current_ratio_fq",              # 32
    "free_cash_flow_ttm",            # 33
    "dividends_yield_current",       # 34
    "dps_common_stock_prim_issue_fy",# 35
    "price_52_week_high",            # 36
    "price_52_week_low",             # 37
    "beta_1_year",                   # 38
    "Recommend.All",                 # 39
    "number_of_employees",           # 40
    "float_shares_outstanding",      # 41
    "total_shares_outstanding_fundamental", # 42
]

EXCHANGE_TO_YAHOO_SUFFIX: dict[str, str] = {
    "NASDAQ": "",
    "NYSE": "",
    "AMEX": "",
    "NYSE ARCA": "",
    "OTC": "",
    "NSE": ".NS",
    "BSE": ".BO",
    "LSE": ".L",
    "LSIN": ".L",
    "TSE": ".T",
    "XETR": ".DE",
    "FWB": ".F",
    "SWB": ".SG",
    "EURONEXT": ".PA",
    "MIL": ".MI",
    "BME": ".MC",
    "SIX": ".SW",
    "OMXSTO": ".ST",
    "OMXCOP": ".CO",
    "OMXHEX": ".HE",
    "OSL": ".OL",
    "TSX": ".TO",
    "TSXV": ".V",
    "ASX": ".AX",
    "HKEX": ".HK",
    "TWSE": ".TW",
    "TPEX": ".TWO",
    "KRX": ".KS",
    "KOSDAQ": ".KQ",
    "SSE": ".SS",
    "SZSE": ".SZ",
    "SGX": ".SI",
    "BMFBOVESPA": ".SA",
    "BMV": ".MX",
    "TADAWUL": ".SR",
    "JSE": ".JO",
    "NZX": ".NZ",
    "TASE": ".TA",
    "BIST": ".IS",
    "IDX": ".JK",
    "MYX": ".KL",
    "SET": ".BK",
}

POSITIVE_WORDS = (
    "surge", "rally", "beat", "beats", "growth", "record", "gain", "gains",
    "upgrade", "bullish", "boom", "expand", "expansion", "strong", "higher",
    "soar", "approval", "inflow", "inflows", "easing", "cut", "rebound",
)
NEGATIVE_WORDS = (
    "drop", "drops", "fall", "falls", "plunge", "miss", "misses", "slump",
    "recession", "inflation", "hawkish", "downgrade", "bearish", "default",
    "layoff", "layoffs", "decline", "weak", "outflow", "outflows", "hike",
    "crash", "warn", "warning", "deficit", "crisis", "delinquency",
)

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")


def _clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    stripped = TAG_RE.sub(" ", unescaped)
    return WS_RE.sub(" ", stripped).strip()


def _infer_sentiment(text: str) -> str:
    lower = text.lower()
    pos = sum(1 for w in POSITIVE_WORDS if re.search(rf"\b{w}\b", lower))
    neg = sum(1 for w in NEGATIVE_WORDS if re.search(rf"\b{w}\b", lower))
    if pos > neg:
        return "BULLISH"
    if neg > pos:
        return "BEARISH"
    return "NEUTRAL"


def _infer_category(text: str, default_cat: str) -> str:
    lower = text.lower()
    if any(k in lower for k in ("bitcoin", "ethereum", "crypto", "etf inflow", "stablecoin", "solana", "defi", "sec crypto")):
        return "crypto"
    if any(k in lower for k in ("mortgage", "housing", "home sales", "rent", "reit", "building permits", "case-shiller", "real estate", "homebuilder")):
        return "housing"
    if any(k in lower for k in ("treasury", "yield", "bond", "fomc", "fed ", "federal reserve", "credit spread", "ecb", "boj", "rate cut", "rate hike")):
        return "bonds"
    if any(k in lower for k in ("oil", "crude", "opec", "gold", "silver", "copper", "natural gas", "wheat", "commodity", "lithium", "uranium")):
        return "commodities"
    if any(k in lower for k in ("cpi", "inflation", "payroll", "gdp", "pmi", "unemployment", "retail sales", "pce")):
        return "macro"
    return default_cat


def _infer_impact(text: str, source: str) -> str:
    lower = text.lower()
    if "federal reserve" in source.lower() or any(
        k in lower
        for k in ("fomc", "cpi", "payroll", "rate decision", "emergency", "opec", "earnings beat", "guidance", "treasury")
    ):
        return "HIGH"
    return "MED"


def _extract_tickers(text: str) -> list[str]:
    candidates = re.findall(r"\b(AAPL|NVDA|MSFT|AMZN|GOOGL|META|TSLA|JPM|GS|XOM|CVX|BTC|ETH|SOL|WTI|GOLD|DXY|US10Y|VNQ)\b", text)
    seen: list[str] = []
    for c in candidates:
        if c not in seen:
            seen.append(c)
    return seen[:4]


def _parse_pub_date(raw: str | None) -> float:
    if not raw:
        return time.time()
    try:
        dt = parsedate_to_datetime(raw.strip())
        return dt.timestamp()
    except Exception:
        return time.time()


def _http_get(url: str, timeout: float = 5.0, headers: dict[str, str] | None = None) -> bytes:
    hdrs = {
        "User-Agent": USER_AGENT,
        "Accept": "application/rss+xml, application/xml, application/json, text/xml, */*",
    }
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _http_post_json(url: str, payload: dict[str, Any], timeout: float = 6.0) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "User-Agent": USER_AGENT,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


# ======================== RSS & SPOT QUOTES ========================
def _fetch_single_rss(feed: dict[str, str]) -> tuple[list[dict[str, Any]], bool]:
    items: list[dict[str, Any]] = []
    try:
        raw = _http_get(feed["url"], timeout=4.5)
        root = ET.fromstring(raw)
        rss_items = root.findall(".//item")
        if rss_items:
            for node in rss_items[:12]:
                title = _clean_text(node.findtext("title"))
                link = _clean_text(node.findtext("link"))
                desc = _clean_text(node.findtext("description"))
                pub = node.findtext("pubDate") or node.findtext("{http://purl.org/dc/elements/1.1/}date")
                if not title:
                    continue
                combined = f"{title} {desc}"
                cat = _infer_category(combined, feed["category"])
                ts = _parse_pub_date(pub)
                items.append({
                    "id": f"live-{abs(hash((feed['source'], title))) % 10_000_000}",
                    "title": title,
                    "summary": desc[:260] + ("..." if len(desc) > 260 else ""),
                    "url": link,
                    "source": feed["source"],
                    "category": cat,
                    "sentiment": _infer_sentiment(combined),
                    "impact": _infer_impact(combined, feed["source"]),
                    "tickers": _extract_tickers(combined),
                    "timestamp": ts,
                    "live": True,
                })
        else:
            ns = {"atom": "http://www.w3.org/2005/Atom"}
            for entry in root.findall(".//atom:entry", ns)[:12]:
                title = _clean_text(entry.findtext("atom:title", namespaces=ns))
                link_el = entry.find("atom:link", ns)
                link = link_el.attrib.get("href", "") if link_el is not None else ""
                desc = _clean_text(entry.findtext("atom:summary", namespaces=ns) or entry.findtext("atom:content", namespaces=ns))
                pub = entry.findtext("atom:updated", namespaces=ns) or entry.findtext("atom:published", namespaces=ns)
                if not title:
                    continue
                combined = f"{title} {desc}"
                cat = _infer_category(combined, feed["category"])
                items.append({
                    "id": f"live-{abs(hash((feed['source'], title))) % 10_000_000}",
                    "title": title,
                    "summary": desc[:260] + ("..." if len(desc) > 260 else ""),
                    "url": link,
                    "source": feed["source"],
                    "category": cat,
                    "sentiment": _infer_sentiment(combined),
                    "impact": _infer_impact(combined, feed["source"]),
                    "tickers": _extract_tickers(combined),
                    "timestamp": _parse_pub_date(pub),
                    "live": True,
                })
        return items, True
    except Exception:
        return [], False


def _fetch_live_crypto() -> dict[str, dict[str, float]]:
    url = (
        "https://api.coingecko.com/api/v3/simple/price"
        f"?ids={COINGECKO_IDS}&vs_currencies=usd&include_24hr_change=true&include_market_cap=true&include_24hr_vol=true"
    )
    try:
        data = json.loads(_http_get(url, timeout=4.0).decode("utf-8"))
        mapping = {
            "bitcoin": "BTC",
            "ethereum": "ETH",
            "solana": "SOL",
            "binancecoin": "BNB",
            "ripple": "XRP",
            "chainlink": "LINK",
        }
        out: dict[str, dict[str, float]] = {}
        for cg_id, sym in mapping.items():
            if cg_id in data:
                entry = data[cg_id]
                out[sym] = {
                    "price": float(entry.get("usd", 0)),
                    "changePct": float(entry.get("usd_24h_change", 0)),
                    "marketCap": float(entry.get("usd_market_cap", 0)),
                    "volume24h": float(entry.get("usd_24h_vol", 0)),
                }
        return out
    except Exception:
        return {}


def _fetch_yahoo_chart_raw(sym: str, rng: str = "1mo", interval: str = "1d") -> dict[str, Any] | None:
    safe_sym = quote(sym, safe="=^.-")
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{safe_sym}?range={rng}&interval={interval}"
    try:
        payload = json.loads(_http_get(url, timeout=4.5).decode("utf-8"))
        result = payload["chart"]["result"][0]
        meta = result["meta"]
        price = float(meta.get("regularMarketPrice", 0) or 0)
        timestamps = result.get("timestamp", []) or []
        closes_raw = result.get("indicators", {}).get("quote", [{}])[0].get("close", []) or []
        points: list[dict[str, Any]] = []
        for ts, cl in zip(timestamps, closes_raw):
            if cl is not None:
                points.append({"t": int(ts), "c": round(float(cl), 4)})
        if price > 0 and points:
            points[-1]["c"] = round(price, 4)

        raw_prev = meta.get("previousClose")
        if raw_prev is not None:
            prev = float(raw_prev)
        elif interval == "1d" and len(points) >= 2:
            prev = float(points[-2]["c"])
        elif rng == "1d":
            prev = float(meta.get("chartPreviousClose") or price)
        else:
            prev = float(meta.get("chartPreviousClose") or (points[-2]["c"] if len(points) >= 2 else price))

        chg_pct = ((price - prev) / prev * 100.0) if prev else 0.0
        first_close = float(points[0]["c"]) if points else prev
        period_chg_pct = ((price - first_close) / first_close * 100.0) if first_close else 0.0
        return {
            "symbol": meta.get("symbol", sym),
            "currency": meta.get("currency", "USD"),
            "exchangeName": meta.get("fullExchangeName") or meta.get("exchangeName", ""),
            "price": price,
            "prevClose": prev,
            "changePct": round(chg_pct, 2),
            "periodChangePct": round(period_chg_pct, 2),
            "high52w": meta.get("fiftyTwoWeekHigh"),
            "low52w": meta.get("fiftyTwoWeekLow"),
            "spark": [p["c"] for p in points[-10:]],
            "points": points,
        }
    except Exception:
        return None


def _fetch_yahoo_quote(sym: str) -> tuple[str, dict[str, Any] | None]:
    res = _fetch_yahoo_chart_raw(sym, rng="1mo", interval="1d")
    if not res:
        return sym, None
    return sym, {
        "price": res["price"],
        "changePct": res["changePct"],
        "prevClose": res["prevClose"],
        "spark": res["spark"],
    }


# ======================== GLOBAL EQUITIES & SEC EDGAR ========================
def _tv_row_to_stock(row: dict[str, Any]) -> dict[str, Any]:
    full_sym = row.get("s", "")
    d = row.get("d", [])
    vals = dict(zip(TV_COLUMNS, d))
    exchange = vals.get("exchange") or (full_sym.split(":")[0] if ":" in full_sym else "")
    symbol = vals.get("name") or (full_sym.split(":")[-1] if ":" in full_sym else full_sym)

    rec_score = vals.get("Recommend.All")
    if rec_score is None:
        rating = "N/A"
    elif rec_score >= 0.35:
        rating = "STRONG BUY"
    elif rec_score >= 0.1:
        rating = "BUY"
    elif rec_score <= -0.35:
        rating = "STRONG SELL"
    elif rec_score <= -0.1:
        rating = "SELL"
    else:
        rating = "HOLD"

    return {
        "fullSymbol": full_sym,
        "symbol": symbol,
        "name": vals.get("description") or symbol,
        "exchange": exchange,
        "country": vals.get("country") or "",
        "currency": vals.get("currency") or "USD",
        "sector": vals.get("sector") or "Equities",
        "industry": vals.get("industry") or "",
        "category": "stocks",
        "price": float(vals.get("close") or 0),
        "changePct": round(float(vals.get("change") or 0), 2),
        "volume": vals.get("volume"),
        "marketCapUsd": vals.get("market_cap_basic"),
        "evUsd": vals.get("enterprise_value_fq"),
        "pe": vals.get("price_earnings_ttm"),
        "ps": vals.get("price_sales_ratio"),
        "pb": vals.get("price_book_fq"),
        "evEbitda": vals.get("enterprise_value_ebitda_ttm"),
        "peg": vals.get("price_earnings_growth_ttm"),
        "eps": vals.get("earnings_per_share_basic_ttm"),
        "revenueUsd": vals.get("total_revenue_ttm"),
        "revGrowthYoY": vals.get("total_revenue_yoy_growth_ttm"),
        "grossMargin": vals.get("gross_margin_ttm"),
        "opMargin": vals.get("operating_margin_ttm"),
        "netMargin": vals.get("net_margin_ttm"),
        "ebitdaUsd": vals.get("ebitda_ttm"),
        "netIncomeUsd": vals.get("net_income_ttm"),
        "totalDebtUsd": vals.get("total_debt_fq"),
        "cashUsd": vals.get("cash_n_short_term_invest_fq"),
        "totalAssetsUsd": vals.get("total_assets_fq"),
        "roe": vals.get("return_on_equity"),
        "roa": vals.get("return_on_assets"),
        "roic": vals.get("return_on_invested_capital"),
        "debtToEquity": vals.get("debt_to_equity_fq"),
        "currentRatio": vals.get("current_ratio_fq"),
        "fcfUsd": vals.get("free_cash_flow_ttm"),
        "divYield": vals.get("dividends_yield_current"),
        "dps": vals.get("dps_common_stock_prim_issue_fy"),
        "high52w": vals.get("price_52_week_high"),
        "low52w": vals.get("price_52_week_low"),
        "beta": vals.get("beta_1_year"),
        "rating": rating,
        "employees": vals.get("number_of_employees"),
        "floatShares": vals.get("float_shares_outstanding"),
        "totalShares": vals.get("total_shares_outstanding_fundamental"),
    }


def _resolve_yahoo_symbol(symbol: str, exchange: str = "") -> str:
    ex = exchange.upper().strip()
    sym = symbol.upper().strip()
    if ":" in sym:
        ex, sym = sym.split(":", 1)
    if ex in EXCHANGE_TO_YAHOO_SUFFIX:
        suffix = EXCHANGE_TO_YAHOO_SUFFIX[ex]
        # HKEX tickers in TV can be 4 digits (0700) or 3-4 digits; Yahoo expects 0700.HK
        if ex == "HKEX" and sym.isdigit() and len(sym) < 4:
            sym = sym.zfill(4)
        # TradingView uses "." in BRK.B while Yahoo uses BRK-B for US stocks
        if suffix == "" and "." in sym:
            sym = sym.replace(".", "-")
        return f"{sym}{suffix}"
    return sym


def _fetch_ticker_news(yahoo_sym: str, display_sym: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    # 1. Yahoo Finance per-symbol RSS
    try:
        rss_url = f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={quote(yahoo_sym)}&region=US&lang=en-US"
        raw = _http_get(rss_url, timeout=4.0)
        root = ET.fromstring(raw)
        for node in root.findall(".//item")[:10]:
            title = _clean_text(node.findtext("title"))
            link = _clean_text(node.findtext("link"))
            desc = _clean_text(node.findtext("description"))
            pub = node.findtext("pubDate")
            if not title:
                continue
            combined = f"{title} {desc}"
            items.append({
                "id": f"sym-{abs(hash((display_sym, title))) % 10_000_000}",
                "title": title,
                "summary": desc[:240] + ("..." if len(desc) > 240 else ""),
                "url": link,
                "source": "Yahoo Finance",
                "category": "stocks",
                "sentiment": _infer_sentiment(combined),
                "impact": _infer_impact(combined, "Yahoo Finance"),
                "tickers": [display_sym],
                "timestamp": _parse_pub_date(pub),
                "live": True,
            })
    except Exception:
        pass

    # 2. Supplement via Yahoo Search news if RSS had few items
    if len(items) < 5:
        try:
            s_url = f"https://query2.finance.yahoo.com/v1/finance/search?q={quote(yahoo_sym)}&quotesCount=1&newsCount=8"
            data = json.loads(_http_get(s_url, timeout=4.0).decode("utf-8"))
            seen = {i["title"].lower()[:60] for i in items}
            for n in data.get("news", []):
                title = _clean_text(n.get("title"))
                if not title or title.lower()[:60] in seen:
                    continue
                seen.add(title.lower()[:60])
                items.append({
                    "id": f"yn-{abs(hash((display_sym, title))) % 10_000_000}",
                    "title": title,
                    "summary": "",
                    "url": n.get("link", ""),
                    "source": n.get("publisher", "Yahoo News"),
                    "category": "stocks",
                    "sentiment": _infer_sentiment(title),
                    "impact": _infer_impact(title, n.get("publisher", "")),
                    "tickers": [display_sym],
                    "timestamp": float(n.get("providerPublishTime") or time.time()),
                    "live": True,
                })
        except Exception:
            pass
    items.sort(key=lambda x: x["timestamp"], reverse=True)
    return items[:12]


class GlobalEquityService:
    """Cached global equity screener, search, chart, and SEC EDGAR XBRL service."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._universe_cache: dict[tuple, tuple[float, dict[str, Any]]] = {}
        self._search_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
        self._detail_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._chart_cache: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
        self._sec_tickers: dict[str, int] = {}
        self._sec_loaded_at = 0.0
        self._sec_facts_cache: dict[str, tuple[float, dict[str, Any]]] = {}

    def get_universe(
        self,
        country: str = "ALL",
        sector: str = "ALL",
        sort_by: str = "market_cap_basic",
        sort_order: str = "desc",
        offset: int = 0,
        limit: int = 100,
        instrument: str = "stock",
    ) -> dict[str, Any]:
        allowed_sorts = {
            "market_cap_basic", "change", "price_earnings_ttm", "return_on_equity",
            "total_revenue_yoy_growth_ttm", "dividends_yield_current", "volume",
        }
        if sort_by not in allowed_sorts:
            sort_by = "market_cap_basic"
        sort_order = "asc" if sort_order.lower() == "asc" else "desc"
        limit = max(10, min(200, limit))
        offset = max(0, offset)

        cache_key = (country, sector, sort_by, sort_order, offset, limit, instrument)
        now = time.time()
        with self._lock:
            cached = self._universe_cache.get(cache_key)
            if cached and (now - cached[0]) < 120:
                return cached[1]

        if instrument == "all_eq":
            filters: list[dict[str, Any]] = [
                {"left": "type", "operation": "in_range", "right": ["stock", "dr"]},
            ]
        elif instrument == "fund":
            filters = [
                {"left": "type", "operation": "equal", "right": "fund"},
            ]
        elif instrument == "all":
            filters = [
                {"left": "type", "operation": "in_range", "right": ["stock", "dr", "fund"]},
            ]
        else:
            filters = [
                {"left": "type", "operation": "equal", "right": "stock"},
                {"left": "is_primary", "operation": "equal", "right": True},
            ]
        if country and country != "ALL":
            filters.append({"left": "country", "operation": "equal", "right": country})
        if sector and sector != "ALL":
            filters.append({"left": "sector", "operation": "equal", "right": sector})
        if sort_by == "price_earnings_ttm" and sort_order == "asc":
            filters.append({"left": "price_earnings_ttm", "operation": "greater", "right": 0.5})
        if sort_by in ("return_on_equity", "total_revenue_yoy_growth_ttm", "dividends_yield_current"):
            filters.append({"left": "market_cap_basic", "operation": "greater", "right": 500_000_000})

        t0 = time.perf_counter()
        payload = {
            "columns": TV_COLUMNS,
            "filter": filters,
            "sort": {"sortBy": sort_by, "sortOrder": sort_order},
            "range": [offset, offset + limit],
        }
        try:
            raw = _http_post_json(TV_SCAN_URL, payload, timeout=6.5)
            stocks = [_tv_row_to_stock(r) for r in raw.get("data", [])]
            result = {
                "totalCount": int(raw.get("totalCount", len(stocks))),
                "offset": offset,
                "limit": limit,
                "items": stocks,
                "fetchMs": int((time.perf_counter() - t0) * 1000),
                "live": True,
            }
            with self._lock:
                self._universe_cache[cache_key] = (now, result)
            return result
        except Exception as exc:
            return {
                "totalCount": 0,
                "offset": offset,
                "limit": limit,
                "items": [],
                "fetchMs": int((time.perf_counter() - t0) * 1000),
                "live": False,
                "error": str(exc),
            }

    def search_stocks(self, query: str, limit: int = 25) -> dict[str, Any]:
        q = query.strip()
        if not q:
            return {"items": [], "totalCount": 0, "fetchMs": 0}
        cache_key = q.lower()
        now = time.time()
        with self._lock:
            cached = self._search_cache.get(cache_key)
            if cached and (now - cached[0]) < 120:
                return {"items": cached[1][:limit], "totalCount": len(cached[1]), "fetchMs": 0}

        t0 = time.perf_counter()
        # Query primary stocks, DRs, and ETFs/funds matching ticker or company name worldwide
        payload = {
            "columns": TV_COLUMNS,
            "filter": [
                {"left": "type", "operation": "in_range", "right": ["stock", "dr", "fund"]},
                {"left": "is_primary", "operation": "equal", "right": True},
                {"left": "name,description", "operation": "match", "right": q},
            ],
            "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"},
            "range": [0, max(limit, 30)],
        }
        items: list[dict[str, Any]] = []
        total = 0
        try:
            raw = _http_post_json(TV_SCAN_URL, payload, timeout=5.5)
            total = int(raw.get("totalCount", 0))
            items = [_tv_row_to_stock(r) for r in raw.get("data", [])]
            if len(items) < 5:
                # Retry without is_primary constraint to catch ADRs (TSM, BABA, ASML, etc.) & ETFs
                payload_all = {
                    "columns": TV_COLUMNS,
                    "filter": [
                        {"left": "type", "operation": "in_range", "right": ["stock", "dr", "fund"]},
                        {"left": "name,description", "operation": "match", "right": q},
                    ],
                    "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"},
                    "range": [0, max(limit, 30)],
                }
                raw2 = _http_post_json(TV_SCAN_URL, payload_all, timeout=5.0)
                seen = {x["fullSymbol"] for x in items}
                for r in raw2.get("data", []):
                    st = _tv_row_to_stock(r)
                    if st["fullSymbol"] not in seen:
                        seen.add(st["fullSymbol"])
                        items.append(st)
                total = max(total, int(raw2.get("totalCount", 0)))
            # Rank exact symbol match first
            uq = q.upper()
            items.sort(
                key=lambda s: (
                    0 if s["symbol"].upper() == uq else 1,
                    0 if s["symbol"].upper().startswith(uq) else 1,
                    -(s["marketCapUsd"] or 0),
                )
            )
        except Exception:
            pass

        # If query has exchange suffix like RELIANCE.NS or 7203.T and TV returned empty,
        # retry matching base symbol
        if not items and "." in q:
            base = q.split(".")[0]
            try:
                payload["filter"][2]["right"] = base
                raw = _http_post_json(TV_SCAN_URL, payload, timeout=5.0)
                total = int(raw.get("totalCount", 0))
                items = [_tv_row_to_stock(r) for r in raw.get("data", [])]
            except Exception:
                pass

        with self._lock:
            self._search_cache[cache_key] = (now, items)
        return {
            "items": items[:limit],
            "totalCount": total or len(items),
            "fetchMs": int((time.perf_counter() - t0) * 1000),
        }

    def lookup_stock(self, full_or_short: str) -> dict[str, Any] | None:
        token = full_or_short.strip().upper()
        if ":" in token:
            payload = {"columns": TV_COLUMNS, "symbols": {"tickers": [token]}}
            try:
                raw = _http_post_json(TV_SCAN_URL, payload, timeout=5.0)
                data = raw.get("data", [])
                if data:
                    return _tv_row_to_stock(data[0])
            except Exception:
                pass
        res = self.search_stocks(token, limit=8)
        items = res.get("items", [])
        for it in items:
            if it["symbol"].upper() == token or it["fullSymbol"].upper() == token:
                return it
        return items[0] if items else None

    def get_chart(self, symbol: str, exchange: str = "", rng: str = "1y") -> dict[str, Any]:
        rng_map = {
            "1d": ("1d", "15m"),
            "1mo": ("1mo", "1d"),
            "3mo": ("3mo", "1d"),
            "1y": ("1y", "1wk"),
            "5y": ("5y", "1mo"),
        }
        r_val, interval = rng_map.get(rng.lower(), ("1y", "1wk"))
        ys = _resolve_yahoo_symbol(symbol, exchange)
        cache_key = (ys, r_val)
        now = time.time()
        with self._lock:
            cached = self._chart_cache.get(cache_key)
            if cached and (now - cached[0]) < 120:
                return cached[1]

        chart = _fetch_yahoo_chart_raw(ys, rng=r_val, interval=interval)
        # Fallback: search Yahoo for exact symbol if suffix guess failed
        if not chart and exchange:
            try:
                s_url = f"https://query2.finance.yahoo.com/v1/finance/search?q={quote(symbol)}&quotesCount=5&newsCount=0"
                s_data = json.loads(_http_get(s_url, timeout=4.0).decode("utf-8"))
                for q in s_data.get("quotes", []):
                    if q.get("quoteType") == "EQUITY" and q.get("symbol"):
                        chart = _fetch_yahoo_chart_raw(q["symbol"], rng=r_val, interval=interval)
                        if chart:
                            break
            except Exception:
                pass

        res = chart or {"symbol": ys, "points": [], "spark": []}
        with self._lock:
            self._chart_cache[cache_key] = (now, res)
        return res

    def _ensure_sec_tickers(self) -> None:
        now = time.time()
        with self._lock:
            if self._sec_tickers and (now - self._sec_loaded_at) < 86_400:
                return
        try:
            raw = json.loads(
                _http_get(
                    "https://www.sec.gov/files/company_tickers.json",
                    timeout=5.0,
                    headers={"User-Agent": SEC_USER_AGENT},
                ).decode("utf-8")
            )
            mapping = {
                str(v["ticker"]).upper(): int(v["cik_str"])
                for v in raw.values()
                if "ticker" in v and "cik_str" in v
            }
            with self._lock:
                self._sec_tickers = mapping
                self._sec_loaded_at = now
        except Exception:
            pass

    def get_sec_financials(self, ticker: str) -> dict[str, Any] | None:
        sym = ticker.split(":")[-1].upper().replace(".", "-")
        now = time.time()
        with self._lock:
            cached = self._sec_facts_cache.get(sym)
            if cached and (now - cached[0]) < 3600:
                return cached[1]

        self._ensure_sec_tickers()
        cik = self._sec_tickers.get(sym)
        if not cik:
            return None

        cik_padded = str(cik).zfill(10)
        url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik_padded}.json"
        try:
            data = json.loads(_http_get(url, timeout=6.0, headers={"User-Agent": SEC_USER_AGENT}).decode("utf-8"))
            gaap = data.get("facts", {}).get("us-gaap", {})

            def pick_series(tags: list[str], unit: str = "USD", quarterly: bool = True) -> dict[str, float]:
                out: dict[str, float] = {}
                pattern = re.compile(r"^CY\d{4}Q[1-4]$" if quarterly else r"^CY\d{4}$")
                for tag in tags:
                    entries = gaap.get(tag, {}).get("units", {}).get(unit, [])
                    for e in entries:
                        frame = e.get("frame", "")
                        if frame and pattern.match(frame) and frame not in out:
                            out[frame] = float(e["val"])
                return out

            rev_q = pick_series([
                "RevenueFromContractWithCustomerExcludingAssessedTax",
                "Revenues",
                "SalesRevenueNet",
                "RevenueFromContractWithCustomerIncludingAssessedTax",
                "InterestAndDividendIncomeOperating",
            ], "USD", True)
            ni_q = pick_series(["NetIncomeLoss", "ProfitLoss"], "USD", True)
            op_q = pick_series(["OperatingIncomeLoss"], "USD", True)
            gp_q = pick_series(["GrossProfit"], "USD", True)
            eps_q = pick_series(["EarningsPerShareDiluted", "EarningsPerShareBasic"], "USD/shares", True)

            rev_a = pick_series([
                "RevenueFromContractWithCustomerExcludingAssessedTax",
                "Revenues",
                "SalesRevenueNet",
                "RevenueFromContractWithCustomerIncludingAssessedTax",
                "InterestAndDividendIncomeOperating",
            ], "USD", False)
            ni_a = pick_series(["NetIncomeLoss", "ProfitLoss"], "USD", False)
            op_a = pick_series(["OperatingIncomeLoss"], "USD", False)

            q_frames = sorted(set(rev_q.keys()) | set(ni_q.keys()))[-6:]
            quarterly_rows = []
            for f in q_frames:
                r_val = rev_q.get(f)
                n_val = ni_q.get(f)
                o_val = op_q.get(f)
                g_val = gp_q.get(f)
                margin = round((g_val / r_val * 100.0), 1) if (g_val and r_val) else (
                    round((o_val / r_val * 100.0), 1) if (o_val and r_val) else None
                )
                quarterly_rows.append({
                    "period": f.replace("CY", ""),
                    "revenue": r_val,
                    "opIncome": o_val,
                    "netIncome": n_val,
                    "marginPct": margin,
                    "eps": round(eps_q[f], 2) if f in eps_q else None,
                })

            a_frames = sorted(set(rev_a.keys()) | set(ni_a.keys()))[-4:]
            annual_rows = [
                {
                    "period": f.replace("CY", "FY"),
                    "revenue": rev_a.get(f),
                    "opIncome": op_a.get(f),
                    "netIncome": ni_a.get(f),
                }
                for f in a_frames
            ]

            res = {
                "cik": cik_padded,
                "entityName": data.get("entityName", sym),
                "quarterly": quarterly_rows,
                "annual": annual_rows,
            }
            with self._lock:
                self._sec_facts_cache[sym] = (now, res)
            return res
        except Exception:
            return None

    def get_stock_detail(self, sym: str) -> dict[str, Any]:
        token = sym.strip().upper()
        now = time.time()
        with self._lock:
            cached = self._detail_cache.get(token)
            if cached and (now - cached[0]) < 90:
                return cached[1]

        t0 = time.perf_counter()
        stock = self.lookup_stock(token)
        if not stock:
            return {"found": False, "query": token}

        ys = _resolve_yahoo_symbol(stock["symbol"], stock["exchange"])
        is_us = stock["country"] == "United States" or stock["exchange"] in ("NASDAQ", "NYSE", "AMEX")

        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            chart_fut = pool.submit(self.get_chart, stock["symbol"], stock["exchange"], "1y")
            news_fut = pool.submit(_fetch_ticker_news, ys, stock["symbol"])
            sec_fut = pool.submit(self.get_sec_financials, stock["symbol"]) if is_us else None

            chart = chart_fut.result()
            news = news_fut.result()
            sec = sec_fut.result() if sec_fut else None

        res = {
            "found": True,
            "stock": stock,
            "yahooSymbol": chart.get("symbol") or ys,
            "chart": chart,
            "news": news,
            "sec": sec,
            "fetchMs": int((time.perf_counter() - t0) * 1000),
        }
        with self._lock:
            self._detail_cache[token] = (now, res)
            self._detail_cache[stock["fullSymbol"].upper()] = (now, res)
        return res


class LiveFeedCache:
    """Thread-safe TTL cache for live RSS news and market spot quotes."""

    def __init__(self, ttl_seconds: int = 90) -> None:
        self.ttl_seconds = ttl_seconds
        self._lock = threading.Lock()
        self._news_cache: dict[str, Any] = {
            "updatedAt": 0.0,
            "items": [],
            "liveSources": 0,
            "totalSources": len(RSS_FEEDS),
            "fetchMs": 0,
        }
        self._quotes_cache: dict[str, Any] = {
            "updatedAt": 0.0,
            "quotes": {},
            "crypto": {},
            "live": False,
            "fetchMs": 0,
        }
        self._refreshing_news = False
        self._refreshing_quotes = False

    def get_news(self, force: bool = False) -> dict[str, Any]:
        now = time.time()
        with self._lock:
            expired = (now - self._news_cache["updatedAt"]) > self.ttl_seconds
            snapshot = dict(self._news_cache)
        if force or (expired and not self._refreshing_news):
            if force:
                return self._refresh_news()
            threading.Thread(target=self._refresh_news, daemon=True).start()
        return snapshot

    def _refresh_news(self) -> dict[str, Any]:
        with self._lock:
            if self._refreshing_news:
                return dict(self._news_cache)
            self._refreshing_news = True

        t0 = time.perf_counter()
        all_items: list[dict[str, Any]] = []
        live_sources = 0
        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(_fetch_single_rss, RSS_FEEDS))
            for items, ok in results:
                if ok:
                    live_sources += 1
                all_items.extend(items)
            all_items.sort(key=lambda x: x["timestamp"], reverse=True)
            seen_titles: set[str] = set()
            deduped: list[dict[str, Any]] = []
            for item in all_items:
                key = item["title"].lower()[:70]
                if key not in seen_titles:
                    seen_titles.add(key)
                    deduped.append(item)
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            payload = {
                "updatedAt": time.time(),
                "items": deduped[:90],
                "liveSources": live_sources,
                "totalSources": len(RSS_FEEDS),
                "fetchMs": elapsed_ms,
            }
            with self._lock:
                if deduped or self._news_cache["updatedAt"] == 0.0:
                    self._news_cache = payload
                return dict(self._news_cache)
        finally:
            with self._lock:
                self._refreshing_news = False

    def get_quotes(self, force: bool = False) -> dict[str, Any]:
        now = time.time()
        with self._lock:
            expired = (now - self._quotes_cache["updatedAt"]) > self.ttl_seconds
            snapshot = dict(self._quotes_cache)
        if force or (expired and not self._refreshing_quotes):
            if force:
                return self._refresh_quotes()
            threading.Thread(target=self._refresh_quotes, daemon=True).start()
        return snapshot

    def _refresh_quotes(self) -> dict[str, Any]:
        with self._lock:
            if self._refreshing_quotes:
                return dict(self._quotes_cache)
            self._refreshing_quotes = True

        t0 = time.perf_counter()
        try:
            quotes: dict[str, dict[str, Any]] = {}
            crypto: dict[str, dict[str, float]] = {}
            with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
                crypto_fut = pool.submit(_fetch_live_crypto)
                yahoo_futs = [pool.submit(_fetch_yahoo_quote, s) for s in YAHOO_SYMBOLS]
                crypto = crypto_fut.result()
                for fut in yahoo_futs:
                    sym, data = fut.result()
                    if data:
                        quotes[sym] = data

            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            payload = {
                "updatedAt": time.time(),
                "quotes": quotes,
                "crypto": crypto,
                "live": bool(quotes or crypto),
                "fetchMs": elapsed_ms,
            }
            with self._lock:
                self._quotes_cache = payload
                return dict(self._quotes_cache)
        finally:
            with self._lock:
                self._refreshing_quotes = False


GLOBAL_INDICES: list[dict[str, Any]] = [
    # ======================== AMERICAS ========================
    {"symbol": "SPX", "yahoo": "^GSPC", "tv": "SP:SPX", "name": "S&P 500 Index", "region": "Americas", "country": "United States", "currency": "USD", "pe": 25.4, "fwdPe": 21.8, "pb": 4.9, "divYield": 1.24, "bond10y": 4.21, "constituents": 503, "topSectors": "Tech 32%, Fin 13%, Health 11%", "thesis": "Broad US large-cap benchmark driven by hyperscaler AI earnings concentration; 12M forward multiple sits above 10Y average (18.2x) on ROE expansion."},
    {"symbol": "NDX", "yahoo": "^NDX", "name": "NASDAQ 100 Index", "region": "Americas", "country": "United States", "currency": "USD", "pe": 32.8, "fwdPe": 27.1, "pb": 7.4, "divYield": 0.56, "bond10y": 4.21, "constituents": 101, "topSectors": "Tech 59%, Comm 16%, Cons 13%", "thesis": "Flagship 100 non-financial NASDAQ growth benchmark; concentrated hyperscaler, cloud, and AI semiconductor bellwether."},
    {"symbol": "IXIC", "yahoo": "^IXIC", "tv": "TVC:IXIC", "name": "NASDAQ Composite", "region": "Americas", "country": "United States", "currency": "USD", "pe": 32.1, "fwdPe": 26.4, "pb": 6.8, "divYield": 0.68, "bond10y": 4.21, "constituents": 3300, "topSectors": "Tech 51%, Comm 15%, Cons 13%", "thesis": "Broad US technology, biotech, and growth composite; sensitive to real 10Y TIPS yields and hyperscaler capex monetization."},
    {"symbol": "DJI", "yahoo": "^DJI", "tv": "DJ:DJI", "name": "Dow Jones Industrial 30", "region": "Americas", "country": "United States", "currency": "USD", "pe": 22.8, "fwdPe": 19.6, "pb": 5.1, "divYield": 1.65, "bond10y": 4.21, "constituents": 30, "topSectors": "Fin 24%, Tech 19%, Health 17%", "thesis": "Price-weighted US blue-chip benchmark with heavier financials, industrials, and healthcare tilt than SPX."},
    {"symbol": "DJT", "yahoo": "^DJT", "name": "Dow Jones Transportation Avg", "region": "Americas", "country": "United States", "currency": "USD", "pe": 19.2, "fwdPe": 16.4, "pb": 3.4, "divYield": 1.42, "bond10y": 4.21, "constituents": 20, "topSectors": "Railroads, Airlines, Freight Logistics", "thesis": "Classic Dow Theory cyclical freight & travel barometer; confirms industrial breadth alongside DJI."},
    {"symbol": "DJU", "yahoo": "^DJU", "name": "Dow Jones Utility Avg", "region": "Americas", "country": "United States", "currency": "USD", "pe": 18.6, "fwdPe": 16.9, "pb": 2.1, "divYield": 3.35, "bond10y": 4.21, "constituents": 15, "topSectors": "Electric Power, Gas, AI Data-Center Grid", "thesis": "Rate-sensitive regulated utility benchmark increasingly re-rated as a secular AI data-center power-demand beneficiary."},
    {"symbol": "RUT", "yahoo": "^RUT", "tv": "TVC:RUT", "name": "Russell 2000 Small Cap", "region": "Americas", "country": "United States", "currency": "USD", "pe": 28.4, "fwdPe": 22.1, "pb": 2.0, "divYield": 1.38, "bond10y": 4.21, "constituents": 1978, "topSectors": "Fin 18%, Ind 17%, Health 16%", "thesis": "Domestic US cyclical & regional bank proxy; ~40% of debt is floating rate, making Russell 2000 highly elastic to Fed easing and M&A."},
    {"symbol": "RUI", "yahoo": "^RUI", "tv": "TVC:RUI", "name": "Russell 1000 Large Cap", "region": "Americas", "country": "United States", "currency": "USD", "pe": 25.1, "fwdPe": 21.4, "pb": 4.5, "divYield": 1.26, "bond10y": 4.21, "constituents": 1000, "topSectors": "Tech 31%, Fin 14%, Health 11%", "thesis": "Institutional US large/mid-cap benchmark covering ~93% of US investable equity market capitalization."},
    {"symbol": "RUA", "yahoo": "^RUA", "tv": "TVC:RUA", "name": "Russell 3000 Total Market", "region": "Americas", "country": "United States", "currency": "USD", "pe": 25.3, "fwdPe": 21.5, "pb": 4.2, "divYield": 1.27, "bond10y": 4.21, "constituents": 3000, "topSectors": "Tech 29%, Fin 14%, Ind 10%", "thesis": "Total US investable equity market benchmark combining Russell 1000 and Russell 2000."},
    {"symbol": "MID", "yahoo": "^MID", "name": "S&P 400 MidCap Index", "region": "Americas", "country": "United States", "currency": "USD", "pe": 19.4, "fwdPe": 16.8, "pb": 2.6, "divYield": 1.54, "bond10y": 4.21, "constituents": 400, "topSectors": "Ind 22%, Fin 16%, Cons Disc 15%", "thesis": "Profitable US domestic mid-cap industrial & reshoring benchmark trading at a ~23% discount to SPX."},
    {"symbol": "SP600", "yahoo": "^SP600", "name": "S&P 600 SmallCap Index", "region": "Americas", "country": "United States", "currency": "USD", "pe": 17.8, "fwdPe": 15.4, "pb": 1.9, "divYield": 1.62, "bond10y": 4.21, "constituents": 600, "topSectors": "Fin 19%, Ind 18%, Tech 13%", "thesis": "Profitability-screened US small-cap index with higher quality balance sheets than Russell 2000."},
    {"symbol": "OEX", "yahoo": "^OEX", "name": "S&P 100 Mega-Cap Index", "region": "Americas", "country": "United States", "currency": "USD", "pe": 27.2, "fwdPe": 23.1, "pb": 5.8, "divYield": 1.15, "bond10y": 4.21, "constituents": 100, "topSectors": "Tech 38%, Comm 12%, Fin 12%", "thesis": "Top 100 US blue-chip mega-caps with listed options liquidity; captures Mag-7 concentration."},
    {"symbol": "NYA", "yahoo": "^NYA", "tv": "TVC:NYA", "name": "NYSE Composite Index", "region": "Americas", "country": "United States", "currency": "USD", "pe": 19.8, "fwdPe": 17.1, "pb": 2.7, "divYield": 2.15, "bond10y": 4.21, "constituents": 2000, "topSectors": "Fin, Ind, Energy, Global ADRs", "thesis": "Value-oriented breadth benchmark covering all NYSE-listed common stocks, ADRs, and REITs."},
    {"symbol": "SOX", "yahoo": "^SOX", "tv": "TVC:SOX", "name": "PHLX Semiconductor Index", "region": "Americas", "country": "United States", "currency": "USD", "pe": 34.5, "fwdPe": 25.8, "pb": 7.9, "divYield": 0.72, "bond10y": 4.21, "constituents": 30, "topSectors": "AI GPUs, Foundry, Fab Equip, Analog", "thesis": "Global semiconductor cycle & AI compute capex bellwether (NVDA, AVGO, TSMC, ASML, AMD)."},
    {"symbol": "HGX", "yahoo": "ITB", "tv": "TVC:HGX", "name": "PHLX Housing Sector Index", "region": "Americas", "country": "United States", "currency": "USD", "pe": 13.4, "fwdPe": 12.1, "pb": 2.3, "divYield": 0.88, "bond10y": 4.21, "constituents": 19, "topSectors": "Homebuilders, Building Products", "thesis": "Tracks US homebuilders and mortgage-sensitive residential construction equities."},
    {"symbol": "OSX", "yahoo": "OIH", "tv": "TVC:OSX", "name": "PHLX Oil Service Sector", "region": "Americas", "country": "United States", "currency": "USD", "pe": 13.8, "fwdPe": 11.4, "pb": 1.6, "divYield": 1.95, "bond10y": 4.21, "constituents": 15, "topSectors": "Oilfield Services & Offshore Drilling", "thesis": "Offshore & international upstream capex cycle proxy led by SLB, HAL, and BKR."},
    {"symbol": "XAU", "yahoo": "^XAU", "tv": "TVC:XAU", "name": "PHLX Gold/Silver Miners", "region": "Americas", "country": "United States", "currency": "USD", "pe": 17.5, "fwdPe": 13.2, "pb": 1.8, "divYield": 1.48, "bond10y": 4.21, "constituents": 30, "topSectors": "Precious Metals Mining", "thesis": "Operating leverage to spot gold and silver minus energy/AISC mining cost inflation."},
    {"symbol": "TSX", "yahoo": "^GSPTSE", "tv": "TSX:TSX", "name": "S&P/TSX Composite", "region": "Americas", "country": "Canada", "currency": "CAD", "pe": 17.6, "fwdPe": 15.2, "pb": 2.1, "divYield": 2.95, "bond10y": 3.12, "constituents": 226, "topSectors": "Fin 31%, Energy 17%, Mat 12%", "thesis": "Resource-and-bank heavy Canadian benchmark trading at a persistent valuation discount to SPX with ~3% dividend support."},
    {"symbol": "TSX60", "yahoo": "XIU.TO", "name": "S&P/TSX 60 Large Cap", "region": "Americas", "country": "Canada", "currency": "CAD", "pe": 17.2, "fwdPe": 14.9, "pb": 2.2, "divYield": 3.05, "bond10y": 3.12, "constituents": 60, "topSectors": "Big-6 Banks, Energy, Rail, Shopify", "thesis": "Institutional Canadian mega-cap index via iShares XIU benchmark."},
    {"symbol": "MXX", "yahoo": "^MXX", "tv": "BMV:ME", "name": "S&P/BMV IPC Index (Mexico)", "region": "Americas", "country": "Mexico", "currency": "MXN", "pe": 13.1, "fwdPe": 11.4, "pb": 1.9, "divYield": 3.65, "bond10y": 9.85, "constituents": 35, "topSectors": "Staples 31%, Fin 19%, Mat 17%", "thesis": "Nearshoring & domestic consumption benchmark sensitive to USMCA trade policy and Banxico real rates."},
    {"symbol": "IBOV", "yahoo": "^BVSP", "tv": "BMFBOVESPA:IBOV", "name": "Bovespa Index (Brazil)", "region": "Americas", "country": "Brazil", "currency": "BRL", "pe": 8.9, "fwdPe": 8.1, "pb": 1.4, "divYield": 6.45, "bond10y": 13.4, "constituents": 86, "topSectors": "Fin 24%, Mat 18%, Energy 16%", "thesis": "Deep value commodity & banking index constrained by high domestic Selic rates and fiscal deficit risk premia."},
    {"symbol": "IPSA", "yahoo": "ECH", "tv": "BCS:MXIPSAGC", "name": "S&P IPSA Index (Chile)", "region": "Americas", "country": "Chile", "currency": "CLP", "pe": 12.2, "fwdPe": 10.8, "pb": 1.35, "divYield": 4.40, "bond10y": 5.65, "constituents": 29, "topSectors": "Fin 28%, Mat/Lithium 22%, Util 18%", "thesis": "Andean copper/lithium and banking benchmark closely linked to global electrification metals."},
    {"symbol": "MERV", "yahoo": "^768692-ARS-GRTR", "name": "S&P Merval (Argentina)", "region": "Americas", "country": "Argentina", "currency": "ARS", "pe": 11.8, "fwdPe": 9.5, "pb": 1.85, "divYield": 1.80, "bond10y": 12.5, "constituents": 22, "topSectors": "Energy/YPF 34%, Fin 29%, Util 18%", "thesis": "High-beta macro reform & Vaca Muerta shale energy re-rating play."},
    {"symbol": "COLCAP", "yahoo": "^737809-COP-STRD", "tv": "BVC:ICAP", "name": "MSCI COLCAP (Colombia)", "region": "Americas", "country": "Colombia", "currency": "COP", "pe": 7.8, "fwdPe": 7.2, "pb": 0.92, "divYield": 7.10, "bond10y": 10.4, "constituents": 23, "topSectors": "Fin 42%, Energy/Ecopetrol 24%, Util 16%", "thesis": "Deep-discount Andean value market led by Bancolombia and Ecopetrol."},
    {"symbol": "BVL", "yahoo": "EPU", "tv": "BVL:MXNUAMPEGEN", "name": "S&P/BVL Peru General", "region": "Americas", "country": "Peru", "currency": "PEN", "pe": 12.6, "fwdPe": 11.1, "pb": 1.75, "divYield": 4.15, "bond10y": 6.65, "constituents": 30, "topSectors": "Copper/Precious Mining 52%, Fin 28%", "thesis": "High-grade copper & gold mining proxy anchored by Southern Copper and Credicorp."},

    # ======================== EUROPE & UK ========================
    {"symbol": "UKX", "yahoo": "^FTSE", "tv": "TVC:UKX", "name": "FTSE 100 (London)", "region": "Europe", "country": "United Kingdom", "currency": "GBP", "pe": 13.8, "fwdPe": 12.1, "pb": 1.85, "divYield": 3.88, "bond10y": 4.28, "constituents": 100, "topSectors": "Fin 20%, Energy 13%, Staples 16%, Health 12%", "thesis": "Global-revenue defensive value index (~75% non-UK earnings) offering ~3.9% dividend yield plus robust share buybacks across energy and banks."},
    {"symbol": "FTMC", "yahoo": "^FTMC", "name": "FTSE 250 Mid Cap (UK)", "region": "Europe", "country": "United Kingdom", "currency": "GBP", "pe": 14.4, "fwdPe": 12.5, "pb": 1.48, "divYield": 3.45, "bond10y": 4.28, "constituents": 250, "topSectors": "Fin/Inv Trusts 28%, Ind 19%, Cons 17%", "thesis": "Domestic UK economic & GBP sensitivity barometer trading at a discount to historical P/B."},
    {"symbol": "SX5E", "yahoo": "^STOXX50E", "tv": "STOXX:SX5E", "name": "EuroStoxx 50", "region": "Europe", "country": "Eurozone", "currency": "EUR", "pe": 14.9, "fwdPe": 13.2, "pb": 1.98, "divYield": 3.18, "bond10y": 2.11, "constituents": 50, "topSectors": "Tech/ASML 16%, Fin 19%, Ind 17%, Lux 14%", "thesis": "Core Eurozone blue-chip index trading at a ~39% P/E discount to S&P 500, supported by ECB rate-cut cycle and ASML/SAP leadership."},
    {"symbol": "SXXP", "yahoo": "^STOXX", "tv": "STOXX:SXXP", "name": "STOXX Europe 600", "region": "Europe", "country": "Europe", "currency": "EUR", "pe": 15.2, "fwdPe": 13.4, "pb": 1.92, "divYield": 3.28, "bond10y": 2.11, "constituents": 600, "topSectors": "Health 16%, Fin 18%, Ind 16%, Staples 11%", "thesis": "Pan-European institutional benchmark spanning 17 developed European markets including UK and Switzerland."},
    {"symbol": "SX7E", "yahoo": "EUFN", "tv": "STOXX:SX7E", "name": "EuroStoxx Banks Index", "region": "Europe", "country": "Eurozone", "currency": "EUR", "pe": 8.4, "fwdPe": 7.9, "pb": 0.88, "divYield": 6.10, "bond10y": 2.11, "constituents": 26, "topSectors": "Eurozone Commercial & Retail Banks", "thesis": "High capital-return European banking benchmark (dividends + buybacks >10% total yield)."},
    {"symbol": "N100", "yahoo": "^N100", "tv": "EURONEXT:N100", "name": "Euronext 100 Index", "region": "Europe", "country": "Eurozone", "currency": "EUR", "pe": 15.3, "fwdPe": 13.6, "pb": 1.95, "divYield": 3.10, "bond10y": 2.45, "constituents": 100, "topSectors": "Luxury, Energy, Tech/ASML, Fin", "thesis": "Blue-chip benchmark across Paris, Amsterdam, Brussels, Milan, Dublin, Lisbon, and Oslo."},
    {"symbol": "DAX", "yahoo": "^GDAXI", "tv": "XETR:DAX", "name": "DAX 40 (Frankfurt)", "region": "Europe", "country": "Germany", "currency": "EUR", "pe": 15.6, "fwdPe": 13.4, "pb": 1.72, "divYield": 2.94, "bond10y": 2.11, "constituents": 40, "topSectors": "Ind 24%, Tech/SAP 16%, Fin 18%, Auto 9%", "thesis": "Total-return industrial & enterprise software benchmark (SAP, Siemens, Allianz, Airbus) decoupled from sluggish domestic German GDP via global export exposure."},
    {"symbol": "MDAX", "yahoo": "^MDAXI", "name": "MDAX Mid Cap (Germany)", "region": "Europe", "country": "Germany", "currency": "EUR", "pe": 16.8, "fwdPe": 13.9, "pb": 1.52, "divYield": 2.40, "bond10y": 2.11, "constituents": 50, "topSectors": "Ind 32%, Defense, Chem, Tech", "thesis": "German Mittelstand & defense/industrial exporters; sensitive to European fiscal/defense spending."},
    {"symbol": "SDAX", "yahoo": "^SDAXI", "name": "SDAX Small Cap (Germany)", "region": "Europe", "country": "Germany", "currency": "EUR", "pe": 15.9, "fwdPe": 13.1, "pb": 1.38, "divYield": 2.25, "bond10y": 2.11, "constituents": 70, "topSectors": "Industrial Eng, Renewables, Software", "thesis": "German small-cap industrial & domestic growth gauge."},
    {"symbol": "TECDAX", "yahoo": "^TECDAX", "name": "TecDAX Technology (Germany)", "region": "Europe", "country": "Germany", "currency": "EUR", "pe": 24.5, "fwdPe": 20.1, "pb": 3.40, "divYield": 1.45, "bond10y": 2.11, "constituents": 30, "topSectors": "Software/SAP, Semis/Infineon, MedTech", "thesis": "Tracks Germany's 30 largest technology & life-science innovators."},
    {"symbol": "CAC", "yahoo": "^FCHI", "tv": "EURONEXT:PX1", "name": "CAC 40 (Paris)", "region": "Europe", "country": "France", "currency": "EUR", "pe": 15.1, "fwdPe": 13.5, "pb": 1.88, "divYield": 3.12, "bond10y": 2.89, "constituents": 40, "topSectors": "Luxury/Cons 28%, Ind 22%, Energy 10%", "thesis": "European luxury, aerospace, and energy champion index (LVMH, Hermes, L'Oreal, Schneider, TotalEnergies) sensitive to Chinese consumer demand and OAT spreads."},
    {"symbol": "AEX", "yahoo": "^AEX", "tv": "EURONEXT:AEX", "name": "AEX Index (Amsterdam)", "region": "Europe", "country": "Netherlands", "currency": "EUR", "pe": 21.4, "fwdPe": 18.2, "pb": 3.10, "divYield": 2.35, "bond10y": 2.42, "constituents": 25, "topSectors": "Tech/ASML 28%, Energy/Shell, Fin, Staples", "thesis": "Semiconductor lithography (ASML) + multinational staples/energy hub."},
    {"symbol": "BEL20", "yahoo": "^BFX", "tv": "EURONEXT:BEL20", "name": "BEL 20 (Brussels)", "region": "Europe", "country": "Belgium", "currency": "EUR", "pe": 14.2, "fwdPe": 12.6, "pb": 1.55, "divYield": 3.45, "bond10y": 2.75, "constituents": 20, "topSectors": "Pharma/UCB, Fin/KBC, Staples/ABI", "thesis": "Defensive Belgian blue-chip benchmark led by biotech, banking, and global brewing."},
    {"symbol": "IBEX", "yahoo": "^IBEX", "tv": "BME:IBC", "name": "IBEX 35 (Madrid)", "region": "Europe", "country": "Spain", "currency": "EUR", "pe": 11.9, "fwdPe": 10.8, "pb": 1.48, "divYield": 4.35, "bond10y": 2.95, "constituents": 35, "topSectors": "Fin 32%, Util 22%, Retail/Inditex 15%", "thesis": "High-dividend Spanish banking, regulated utilities, and Inditex/LatAm exposure benchmark."},
    {"symbol": "FTSEMIB", "yahoo": "FTSEMIB.MI", "tv": "INDEX:FTSEMIB", "name": "FTSE MIB (Milan)", "region": "Europe", "country": "Italy", "currency": "EUR", "pe": 10.6, "fwdPe": 9.8, "pb": 1.32, "divYield": 4.65, "bond10y": 3.27, "constituents": 40, "topSectors": "Fin 36%, Energy/Eni 14%, Auto/Ferrari 14%", "thesis": "Value-tilted Italian benchmark buoyed by UniCredit/Intesa profitability and Ferrari luxury moat."},
    {"symbol": "SMI", "yahoo": "^SSMI", "tv": "SIX:SMI", "name": "Swiss Market Index (SMI)", "region": "Europe", "country": "Switzerland", "currency": "CHF", "pe": 18.7, "fwdPe": 16.4, "pb": 3.25, "divYield": 2.98, "bond10y": 0.35, "constituents": 20, "topSectors": "Health 36%, Staples 22%, Fin 19%", "thesis": "Global defensive quality compounder index led by Novartis, Roche, and Nestle with ultra-low Swiss sovereign yields."},
    {"symbol": "ATX", "yahoo": "^ATX", "name": "ATX Vienna Index", "region": "Europe", "country": "Austria", "currency": "EUR", "pe": 9.2, "fwdPe": 8.4, "pb": 1.05, "divYield": 4.95, "bond10y": 2.65, "constituents": 20, "topSectors": "Fin/Erste 38%, Energy/OMV 19%, Ind 22%", "thesis": "Central/Eastern European banking and industrial value proxy."},
    {"symbol": "PSI20", "yahoo": "PSI20.LS", "name": "PSI 20 (Lisbon)", "region": "Europe", "country": "Portugal", "currency": "EUR", "pe": 13.5, "fwdPe": 12.1, "pb": 1.62, "divYield": 4.20, "bond10y": 2.68, "constituents": 16, "topSectors": "Renewables/EDP, Retail/JMT, Energy/Galp", "thesis": "Iberian clean-energy utility and food retail benchmark."},
    {"symbol": "ISEQ", "yahoo": "^ISEQ", "name": "ISEQ All-Share (Dublin)", "region": "Europe", "country": "Ireland", "currency": "EUR", "pe": 15.8, "fwdPe": 13.7, "pb": 1.85, "divYield": 2.15, "bond10y": 2.52, "constituents": 35, "topSectors": "Airlines/Ryanair, Fin, Food/Kerry", "thesis": "Irish domestic banking, aviation, and global food-ingredients index."},
    {"symbol": "OMXS30", "yahoo": "^OMX", "tv": "OMXSTO:OMXS30", "name": "OMX Stockholm 30", "region": "Europe", "country": "Sweden", "currency": "SEK", "pe": 17.2, "fwdPe": 15.4, "pb": 2.35, "divYield": 2.85, "bond10y": 2.12, "constituents": 30, "topSectors": "Ind 42%, Fin 23%, Tech/Ericsson 10%", "thesis": "Global industrial automation & Nordic banking benchmark (Atlas Copco, Volvo, ABB, Investor AB)."},
    {"symbol": "OMXC25", "yahoo": "^OMXC25", "tv": "OMXCOP:OMXC25", "name": "OMX Copenhagen 25", "region": "Europe", "country": "Denmark", "currency": "DKK", "pe": 22.8, "fwdPe": 19.2, "pb": 4.10, "divYield": 1.85, "bond10y": 2.15, "constituents": 25, "topSectors": "Health/Novo Nordisk 44%, Shipping/Maersk, Wind", "thesis": "GLP-1 pharmaceutical leadership (Novo Nordisk) combined with global container shipping and wind energy."},
    {"symbol": "OMXH25", "yahoo": "^OMXH25", "tv": "OMXHEX:OMXH25", "name": "OMX Helsinki 25", "region": "Europe", "country": "Finland", "currency": "EUR", "pe": 15.4, "fwdPe": 13.8, "pb": 1.82, "divYield": 3.95, "bond10y": 2.55, "constituents": 25, "topSectors": "Fin/Nordea, Ind/Kone, Forestry, Tech", "thesis": "Nordic industrial machinery, forestry/pulp, and high-dividend financial index."},
    {"symbol": "OSEBX", "yahoo": "OSEBX.OL", "name": "Oslo Bors Benchmark", "region": "Europe", "country": "Norway", "currency": "NOK", "pe": 12.1, "fwdPe": 10.9, "pb": 1.75, "divYield": 4.45, "bond10y": 3.55, "constituents": 65, "topSectors": "Energy/Equinor 28%, Fin/DNB, Seafood", "thesis": "European offshore oil/gas, aquaculture, and shipping benchmark."},
    {"symbol": "WIG20", "yahoo": "WIG20.WA", "tv": "GPW:WIG20", "name": "WIG20 (Warsaw)", "region": "Europe", "country": "Poland", "currency": "PLN", "pe": 10.2, "fwdPe": 9.1, "pb": 1.24, "divYield": 4.55, "bond10y": 5.65, "constituents": 20, "topSectors": "Fin/PKO 41%, Energy/Orlen, Retail/Dino, Copper", "thesis": "Emerging Europe's deepest equity market buoyed by EU recovery funds and robust domestic GDP growth."},
    {"symbol": "BUX", "yahoo": "", "tv": "BET:BUX", "name": "BUX Index (Budapest)", "region": "Europe", "country": "Hungary", "currency": "HUF", "pe": 8.1, "fwdPe": 7.5, "pb": 1.18, "divYield": 4.10, "bond10y": 6.45, "constituents": 16, "topSectors": "Fin/OTP Bank 41%, Energy/MOL 24%, Pharma/Richter", "thesis": "Central European banking, refining, and specialty pharma value index."},
    {"symbol": "BET", "yahoo": "", "tv": "BVB:BET", "name": "BET Bucharest Index", "region": "Europe", "country": "Romania", "currency": "RON", "pe": 9.6, "fwdPe": 8.9, "pb": 1.38, "divYield": 5.85, "bond10y": 6.80, "constituents": 20, "topSectors": "Energy/OMV Petrom, Hydro, Fin/Banca Transilvania", "thesis": "High-dividend Frontier/EM European energy & power-generation benchmark."},
    {"symbol": "ATHEX", "yahoo": "GREK", "tv": "ATHEX:GD", "name": "ATHEX Composite (Athens)", "region": "Europe", "country": "Greece", "currency": "EUR", "pe": 9.8, "fwdPe": 8.7, "pb": 1.15, "divYield": 4.20, "bond10y": 3.05, "constituents": 60, "topSectors": "Greek Banks 36%, Util, Gaming, Tourism", "thesis": "Post-investment-grade sovereign upgrade re-rating led by clean bank balance sheets and infrastructure."},
    {"symbol": "BELEX15", "yahoo": "", "tv": "BELEX:BELEX15", "name": "BELEX 15 (Belgrade)", "region": "Europe", "country": "Serbia", "currency": "RSD", "pe": 9.4, "fwdPe": 8.8, "pb": 0.95, "divYield": 4.50, "bond10y": 5.40, "constituents": 10, "topSectors": "Energy, Industrials, Insurance", "thesis": "Balkan blue-chip equity benchmark on the Belgrade Stock Exchange."},
    {"symbol": "OMXTGI", "yahoo": "", "tv": "OMXTSE:OMXTGI", "name": "OMX Tallinn Gross (Estonia)", "region": "Europe", "country": "Estonia", "currency": "EUR", "pe": 12.8, "fwdPe": 11.5, "pb": 1.35, "divYield": 4.10, "bond10y": 3.10, "constituents": 21, "topSectors": "Fin/LHV, Tallink, Energy/Enefit", "thesis": "Nasdaq Baltic flagship Estonian total-return equity benchmark."},
    {"symbol": "OMXRGI", "yahoo": "", "tv": "OMXRSE:OMXRGI", "name": "OMX Riga Gross (Latvia)", "region": "Europe", "country": "Latvia", "currency": "EUR", "pe": 11.9, "fwdPe": 10.8, "pb": 1.15, "divYield": 3.80, "bond10y": 3.20, "constituents": 12, "topSectors": "Pharma, Manufacturing, Telecom", "thesis": "Nasdaq Baltic Latvian total-return equity benchmark."},
    {"symbol": "XU100", "yahoo": "XU100.IS", "tv": "BIST:XU100", "name": "BIST 100 (Istanbul)", "region": "Europe", "country": "Turkey", "currency": "TRY", "pe": 7.6, "fwdPe": 6.4, "pb": 1.28, "divYield": 2.95, "bond10y": 27.5, "constituents": 100, "topSectors": "Banks 26%, Holdings, Aviation, Retail", "thesis": "Orthodox CBRT disinflation pivot & foreign portfolio inflow barometer."},

    # ======================== ASIA-PACIFIC ========================
    {"symbol": "NIFTY", "yahoo": "^NSEI", "tv": "NSE:NIFTY", "name": "NIFTY 50 (NSE India)", "region": "Asia-Pacific", "country": "India", "currency": "INR", "pe": 22.6, "fwdPe": 20.1, "pb": 3.6, "divYield": 1.28, "bond10y": 6.78, "constituents": 50, "topSectors": "Fin 34%, IT 14%, Oil&Gas 12%", "thesis": "Flagship Indian large-cap index supported by structural domestic SIP inflows, private bank credit growth, and capex cycle; trades at premium EM multiple."},
    {"symbol": "SENSEX", "yahoo": "^BSESN", "tv": "BSE:SENSEX", "name": "BSE SENSEX 30 (India)", "region": "Asia-Pacific", "country": "India", "currency": "INR", "pe": 23.1, "fwdPe": 20.5, "pb": 3.8, "divYield": 1.22, "bond10y": 6.78, "constituents": 30, "topSectors": "Fin 37%, IT 15%, Cons 11%", "thesis": "India's 30 largest bellwether corporations; highly concentrated in HDFC, Reliance, ICICI, Infosys, and L&T."},
    {"symbol": "BANKNIFTY", "yahoo": "^NSEBANK", "name": "NIFTY Bank Index (India)", "region": "Asia-Pacific", "country": "India", "currency": "INR", "pe": 15.8, "fwdPe": 14.2, "pb": 2.4, "divYield": 0.95, "bond10y": 6.78, "constituents": 12, "topSectors": "Private Banks 78%, PSU Banks 22%", "thesis": "Indian banking credit-cycle barometer; NIM compression vs healthy CASA and sub-1% net NPAs drive relative valuation re-rating."},
    {"symbol": "NIFTYMID", "yahoo": "NIFTY_MIDCAP_100.NS", "name": "NIFTY Midcap 100 (India)", "region": "Asia-Pacific", "country": "India", "currency": "INR", "pe": 31.4, "fwdPe": 25.8, "pb": 4.4, "divYield": 0.72, "bond10y": 6.78, "constituents": 100, "topSectors": "Cap Goods, Fin, Auto, Healthcare", "thesis": "Domestic Indian manufacturing, power-grid, and capex cycle proxy driven by retail mutual fund flows."},
    {"symbol": "CNXIT", "yahoo": "^CNXIT", "name": "NIFTY IT Index (India)", "region": "Asia-Pacific", "country": "India", "currency": "INR", "pe": 28.4, "fwdPe": 24.6, "pb": 7.6, "divYield": 2.15, "bond10y": 6.78, "constituents": 10, "topSectors": "TCS, Infosys, HCLTech, Wipro, LTIM", "thesis": "Global enterprise IT outsourcing & AI modernization bellwether tied to US BFSI discretionary tech budgets."},
    {"symbol": "CNXFIN", "yahoo": "^CNXFIN", "name": "NIFTY Financial Services", "region": "Asia-Pacific", "country": "India", "currency": "INR", "pe": 17.4, "fwdPe": 15.3, "pb": 2.7, "divYield": 0.92, "bond10y": 6.78, "constituents": 20, "topSectors": "Banks, NBFCs, Insurance, AMC", "thesis": "Broad Indian credit, wealth management, and insurance penetration index."},
    {"symbol": "CNXAUTO", "yahoo": "^CNXAUTO", "name": "NIFTY Auto Index (India)", "region": "Asia-Pacific", "country": "India", "currency": "INR", "pe": 24.1, "fwdPe": 20.8, "pb": 4.8, "divYield": 0.85, "bond10y": 6.78, "constituents": 15, "topSectors": "SUVs, Two-Wheelers, EVs, Tires", "thesis": "Indian middle-class discretionary mobility & SUV premiumization proxy."},
    {"symbol": "CNXPHARMA", "yahoo": "^CNXPHARMA", "name": "NIFTY Pharma Index (India)", "region": "Asia-Pacific", "country": "India", "currency": "INR", "pe": 31.8, "fwdPe": 26.2, "pb": 4.9, "divYield": 0.68, "bond10y": 6.78, "constituents": 20, "topSectors": "US Generics, Specialty, Domestic Formulations", "thesis": "Defensive healthcare & US specialty/API export compounders."},
    {"symbol": "N225", "yahoo": "^N225", "tv": "TVC:NI225", "name": "Nikkei 225 (Tokyo)", "region": "Asia-Pacific", "country": "Japan", "currency": "JPY", "pe": 21.2, "fwdPe": 18.8, "pb": 2.0, "divYield": 1.75, "bond10y": 1.06, "constituents": 225, "topSectors": "Tech/Elec 26%, Ind 21%, Cons 18%", "thesis": "Supported by TSE corporate governance reforms (share buybacks, unwinding cross-holdings) and wage-inflation exit from deflation; inverse sensitivity to rapid JPY appreciation."},
    {"symbol": "TOPIX", "yahoo": "1306.T", "name": "TOPIX Tokyo Stock Price Proxy", "region": "Asia-Pacific", "country": "Japan", "currency": "JPY", "pe": 16.1, "fwdPe": 14.8, "pb": 1.42, "divYield": 2.25, "bond10y": 1.06, "constituents": 2100, "topSectors": "Industrials, Banks, Autos, Tech", "thesis": "Cap-weighted broad Japanese market with heavier megabank and domestic value exposure than Nikkei 225."},
    {"symbol": "HSI", "yahoo": "^HSI", "tv": "HSI:HSI", "name": "Hang Seng Index (HK)", "region": "Asia-Pacific", "country": "Hong Kong", "currency": "HKD", "pe": 9.8, "fwdPe": 9.1, "pb": 1.05, "divYield": 3.92, "bond10y": 3.45, "constituents": 82, "topSectors": "Fin 33%, Tech/Internet 28%, Prop 6%", "thesis": "Trades near ~1.0x book and <10x P/E; upside hinges on China fiscal stimulus follow-through and southbound Connect inflows."},
    {"symbol": "HSCE", "yahoo": "^HSCE", "name": "Hang Seng China Enterprises", "region": "Asia-Pacific", "country": "Hong Kong", "currency": "HKD", "pe": 8.9, "fwdPe": 8.2, "pb": 0.96, "divYield": 4.10, "bond10y": 1.98, "constituents": 50, "topSectors": "China Tech, SOE Banks, Energy", "thesis": "Offshore H-share proxy for mainland Chinese state enterprises and internet platforms."},
    {"symbol": "HSTECH", "yahoo": "HSTECH.HK", "name": "Hang Seng TECH Index", "region": "Asia-Pacific", "country": "Hong Kong", "currency": "HKD", "pe": 19.4, "fwdPe": 15.8, "pb": 2.45, "divYield": 0.95, "bond10y": 3.45, "constituents": 30, "topSectors": "E-Commerce, Cloud, EVs, Semis", "thesis": "China offshore innovation & AI platform index (Tencent, Alibaba, Meituan, Xiaomi, BYD)."},
    {"symbol": "SSE", "yahoo": "000001.SS", "tv": "SSE:000001", "name": "SSE Composite (Shanghai)", "region": "Asia-Pacific", "country": "China", "currency": "CNY", "pe": 13.8, "fwdPe": 12.2, "pb": 1.35, "divYield": 2.95, "bond10y": 1.98, "constituents": 2200, "topSectors": "SOE Banks, Energy, Industrials, Tech", "thesis": "All-share Shanghai Stock Exchange benchmark anchored by state-owned banks and infrastructure giants."},
    {"symbol": "SZSE", "yahoo": "399001.SZ", "tv": "SZSE:399001", "name": "Shenzhen Component Index", "region": "Asia-Pacific", "country": "China", "currency": "CNY", "pe": 22.4, "fwdPe": 17.8, "pb": 2.35, "divYield": 1.55, "bond10y": 1.98, "constituents": 500, "topSectors": "EV Batteries/CATL, Consumer Elec, Hardware", "thesis": "Mainland China private-sector growth, clean-tech, and hardware manufacturing benchmark."},
    {"symbol": "CSI300", "yahoo": "000300.SS", "name": "CSI 300 (Mainland China)", "region": "Asia-Pacific", "country": "China", "currency": "CNY", "pe": 13.4, "fwdPe": 12.1, "pb": 1.45, "divYield": 2.85, "bond10y": 1.98, "constituents": 300, "topSectors": "Fin 23%, Ind 15%, Cons Stap 12%", "thesis": "Onshore A-share institutional benchmark; wide spread between CSI 300 dividend yield (2.85%) and 10Y CGB yield (1.98%) signals domestic equity yield support."},
    {"symbol": "KOSPI", "yahoo": "^KS11", "tv": "TVC:KOSPI", "name": "KOSPI Composite (Korea)", "region": "Asia-Pacific", "country": "South Korea", "currency": "KRW", "pe": 11.4, "fwdPe": 9.6, "pb": 0.94, "divYield": 2.15, "bond10y": 2.88, "constituents": 800, "topSectors": "Semis/Tech 34%, Auto/Ind 18%, Fin 11%", "thesis": "Global memory/HBM semiconductor bellwether (Samsung, SK hynix) trading below book value; watch Corporate Value-Up dividend/cancellation reforms."},
    {"symbol": "KOSDAQ", "yahoo": "^KQ11", "name": "KOSDAQ Composite (Korea)", "region": "Asia-Pacific", "country": "South Korea", "currency": "KRW", "pe": 26.5, "fwdPe": 19.8, "pb": 2.15, "divYield": 0.65, "bond10y": 2.88, "constituents": 1700, "topSectors": "Biotech, Secondary Battery Materials, Gaming", "thesis": "Korean retail growth, secondary-battery supply chain, and biotech venture board."},
    {"symbol": "TAIEX", "yahoo": "^TWII", "name": "TWSE TAIEX (Taiwan)", "region": "Asia-Pacific", "country": "Taiwan", "currency": "TWD", "pe": 22.1, "fwdPe": 18.4, "pb": 2.55, "divYield": 2.52, "bond10y": 1.58, "constituents": 980, "topSectors": "Semis & Foundry 44%, Hardware 24%", "thesis": "Pure-play global AI silicon & server supply-chain index anchored by TSMC (>33% weight), Foxconn, and MediaTek."},
    {"symbol": "ASX200", "yahoo": "^AXJO", "tv": "SP:XJO", "name": "S&P/ASX 200 (Australia)", "region": "Asia-Pacific", "country": "Australia", "currency": "AUD", "pe": 19.4, "fwdPe": 17.6, "pb": 2.25, "divYield": 3.74, "bond10y": 4.25, "constituents": 200, "topSectors": "Fin 32%, Materials 21%, Health 10%", "thesis": "High franked-dividend yield market led by Big-4 Australian banks and iron-ore/copper miners (BHP, Rio, FMG)."},
    {"symbol": "AORD", "yahoo": "^AORD", "name": "ASX All Ordinaries (Australia)", "region": "Asia-Pacific", "country": "Australia", "currency": "AUD", "pe": 19.6, "fwdPe": 17.8, "pb": 2.20, "divYield": 3.65, "bond10y": 4.25, "constituents": 500, "topSectors": "Fin, Iron Ore, Gold, Lithium, Health", "thesis": "Broadest Australian equity market gauge spanning 500 largest ASX listings."},
    {"symbol": "NZ50", "yahoo": "^NZ50", "tv": "NZX:NZ50G", "name": "S&P/NZX 50 Gross (New Zealand)", "region": "Asia-Pacific", "country": "New Zealand", "currency": "NZD", "pe": 24.2, "fwdPe": 20.5, "pb": 2.15, "divYield": 3.25, "bond10y": 4.45, "constituents": 50, "topSectors": "Health/F&P, Gentailers, Infra, Dairy", "thesis": "Defensive yield & healthcare benchmark led by Fisher & Paykel Healthcare and Auckland Airport."},
    {"symbol": "STI", "yahoo": "^STI", "tv": "TVC:STI", "name": "Straits Times Index (Singapore)", "region": "Asia-Pacific", "country": "Singapore", "currency": "SGD", "pe": 11.8, "fwdPe": 10.9, "pb": 1.24, "divYield": 5.10, "bond10y": 2.85, "constituents": 30, "topSectors": "ASEAN Banks/DBS/OCBC/UOB 50%, REITs 16%", "thesis": "High-yield ASEAN wealth hub led by Singaporean Big-3 banks and industrial/data-center REITs."},
    {"symbol": "JKSE", "yahoo": "^JKSE", "tv": "IDX:COMPOSITE", "name": "IDX Composite (Jakarta)", "region": "Asia-Pacific", "country": "Indonesia", "currency": "IDR", "pe": 13.6, "fwdPe": 11.8, "pb": 1.95, "divYield": 4.25, "bond10y": 6.95, "constituents": 900, "topSectors": "Banks/BBCA/BBRI 36%, Energy/Coal, Telco", "thesis": "Southeast Asia's largest domestic consumption & nickel/commodity growth market."},
    {"symbol": "IDX30", "yahoo": "^JKSE", "tv": "IDX:IDX30", "name": "IDX 30 Blue-Chip (Indonesia)", "region": "Asia-Pacific", "country": "Indonesia", "currency": "IDR", "pe": 12.4, "fwdPe": 11.1, "pb": 1.88, "divYield": 4.65, "bond10y": 6.95, "constituents": 30, "topSectors": "Major Indonesian Banks, Telkom, Astra", "thesis": "Most liquid institutional 30 stocks on the Indonesia Stock Exchange."},
    {"symbol": "KLCI", "yahoo": "^KLSE", "tv": "FTSEMYX:FBMKLCI", "name": "FTSE Bursa Malaysia KLCI", "region": "Asia-Pacific", "country": "Malaysia", "currency": "MYR", "pe": 14.5, "fwdPe": 13.1, "pb": 1.38, "divYield": 4.10, "bond10y": 3.82, "constituents": 30, "topSectors": "Banks 41%, Util/Data Ctrs 14%, Plantations", "thesis": "Defensive ASEAN market benefitting from Johor data-center power demand and semiconductor packaging."},
    {"symbol": "SET", "yahoo": "^SET.BK", "tv": "SET:SET", "name": "SET Index (Bangkok)", "region": "Asia-Pacific", "country": "Thailand", "currency": "THB", "pe": 15.2, "fwdPe": 13.6, "pb": 1.32, "divYield": 3.45, "bond10y": 2.38, "constituents": 650, "topSectors": "Energy/PTT, Commerce, Banking, Tourism", "thesis": "ASEAN tourism, petrochemical, and regional healthcare hub."},
    {"symbol": "PSEI", "yahoo": "PSEI.PS", "name": "PSEi Composite (Manila)", "region": "Asia-Pacific", "country": "Philippines", "currency": "PHP", "pe": 11.6, "fwdPe": 10.4, "pb": 1.48, "divYield": 2.85, "bond10y": 6.10, "constituents": 30, "topSectors": "Conglomerates 35%, Property, Banks 23%", "thesis": "High-growth BPO, remittance, and domestic retail conglomerate benchmark."},
    {"symbol": "VNI", "yahoo": "VNM", "name": "Vietnam Equity Proxy (VN-Index)", "region": "Asia-Pacific", "country": "Vietnam", "currency": "USD", "pe": 12.8, "fwdPe": 10.6, "pb": 1.65, "divYield": 1.95, "bond10y": 2.85, "constituents": 45, "topSectors": "Real Estate, Banks, Steel, Tech/FPT", "thesis": "China+1 electronics manufacturing hub awaiting FTSE Secondary EM upgrade."},

    # ======================== MIDDLE EAST & AFRICA ========================
    {"symbol": "TASI", "yahoo": "^TASI.SR", "name": "Tadawul All Share (Saudi Arabia)", "region": "Middle East & Africa", "country": "Saudi Arabia", "currency": "SAR", "pe": 19.2, "fwdPe": 16.8, "pb": 2.25, "divYield": 3.65, "bond10y": 5.05, "constituents": 240, "topSectors": "Banks/Al Rajhi 30%, Energy/Aramco, Materials", "thesis": "Vision 2030 non-oil infrastructure capex & MSCI EM heavyweight anchored by Aramco and Saudi banks."},
    {"symbol": "DFMGI", "yahoo": "DFMGI.AE", "tv": "DFM:DFMGI", "name": "DFM General Index (Dubai)", "region": "Middle East & Africa", "country": "UAE", "currency": "AED", "pe": 9.8, "fwdPe": 9.2, "pb": 1.45, "divYield": 4.95, "bond10y": 4.65, "constituents": 40, "topSectors": "Banks/ENBD 38%, Real Estate/Emaar 26%, Util", "thesis": "USD-pegged Gulf wealth, tourism, and luxury real-estate hub with strong IPO pipeline."},
    {"symbol": "QSI", "yahoo": "QAT", "tv": "QSE:GNRI", "name": "QE Index (Qatar)", "region": "Middle East & Africa", "country": "Qatar", "currency": "QAR", "pe": 11.4, "fwdPe": 10.6, "pb": 1.32, "divYield": 4.45, "bond10y": 4.55, "constituents": 20, "topSectors": "Banks/QNB 48%, Petrochem/Industries Qatar 24%", "thesis": "LNG North Field expansion beneficiary with USD-pegged currency stability and >4% dividend yield."},
    {"symbol": "TA35", "yahoo": "TA35.TA", "tv": "TASE:TA35", "name": "TA-35 Index (Tel Aviv)", "region": "Middle East & Africa", "country": "Israel", "currency": "ILS", "pe": 14.2, "fwdPe": 12.6, "pb": 1.65, "divYield": 2.65, "bond10y": 4.45, "constituents": 35, "topSectors": "Banks 32%, Tech/Nice/Elbit 28%, Real Estate", "thesis": "Israeli blue-chip banking, cybersecurity/defense, and global tech flagship index."},
    {"symbol": "TA125", "yahoo": "^TA125.TA", "name": "TA-125 Broad Index (Israel)", "region": "Middle East & Africa", "country": "Israel", "currency": "ILS", "pe": 14.8, "fwdPe": 13.0, "pb": 1.58, "divYield": 2.50, "bond10y": 4.45, "constituents": 125, "topSectors": "Fin, Tech, Real Estate, Defense", "thesis": "Broad Tel Aviv Stock Exchange benchmark across large and mid-cap listings."},
    {"symbol": "EGX30", "yahoo": "^CASE30", "tv": "EGX:EGX30", "name": "EGX 30 Index (Cairo)", "region": "Middle East & Africa", "country": "Egypt", "currency": "EGP", "pe": 7.4, "fwdPe": 6.2, "pb": 1.85, "divYield": 3.40, "bond10y": 24.5, "constituents": 30, "topSectors": "Banks/CIB 30%, Real Estate, Fertilizers", "thesis": "MENA frontier/EM market stabilized by IMF/UAE Ras El-Hekma FX inflows."},
    {"symbol": "SA40", "yahoo": "EZA", "tv": "TVC:SA40", "name": "FTSE/JSE Top 40 (South Africa)", "region": "Middle East & Africa", "country": "South Africa", "currency": "ZAR", "pe": 12.8, "fwdPe": 10.6, "pb": 1.72, "divYield": 3.85, "bond10y": 9.15, "constituents": 40, "topSectors": "Tech/Naspers 22%, Gold/PGM Miners 24%, Banks", "thesis": "African financial & precious-metals hub with Tencent exposure via Naspers/Prosus."},
    {"symbol": "J203", "yahoo": "^J203.JO", "name": "FTSE/JSE All Share (South Africa)", "region": "Middle East & Africa", "country": "South Africa", "currency": "ZAR", "pe": 13.1, "fwdPe": 10.9, "pb": 1.68, "divYield": 3.92, "bond10y": 9.15, "constituents": 135, "topSectors": "Resources, Financials, Consumer/Naspers", "thesis": "Comprehensive Johannesburg Stock Exchange institutional equity benchmark."},

    # ======================== VOL, GLOBAL & BENCHMARK ETFs ========================
    {"symbol": "MSCIW", "yahoo": "^990100-USD-STRD", "name": "MSCI World Developed Index", "region": "Vol & Global", "country": "Global", "currency": "USD", "pe": 22.1, "fwdPe": 19.2, "pb": 3.45, "divYield": 1.75, "bond10y": 4.21, "constituents": 1410, "topSectors": "US 72%, Japan 5%, UK 4%, Europe 13%", "thesis": "Primary global developed-market institutional equity benchmark across 23 DM countries."},
    {"symbol": "ACWI", "yahoo": "ACWI", "tv": "NASDAQ:ACWI", "name": "iShares MSCI ACWI (All-World)", "region": "Vol & Global", "country": "Global", "currency": "USD", "pe": 21.0, "fwdPe": 18.1, "pb": 3.12, "divYield": 1.82, "bond10y": 4.21, "constituents": 2300, "topSectors": "Developed 89%, Emerging Markets 11%", "thesis": "All-Country World benchmark combining 23 developed and 24 emerging equity markets."},
    {"symbol": "VT", "yahoo": "VT", "tv": "AMEX:VT", "name": "Vanguard Total World Stock", "region": "Vol & Global", "country": "Global", "currency": "USD", "pe": 20.4, "fwdPe": 17.6, "pb": 2.95, "divYield": 1.88, "bond10y": 4.21, "constituents": 9800, "topSectors": "Global All-Cap (Large, Mid, Small)", "thesis": "Virtually the entire investable global equity universe (~98% of world market cap)."},
    {"symbol": "EFA", "yahoo": "EFA", "tv": "AMEX:EFA", "name": "MSCI EAFE (Developed ex-US)", "region": "Vol & Global", "country": "Global ex-US", "currency": "USD", "pe": 15.2, "fwdPe": 13.8, "pb": 1.88, "divYield": 3.05, "bond10y": 2.65, "constituents": 730, "topSectors": "Japan, UK, France, Switzerland, Germany", "thesis": "International developed benchmark trading at a steep structural multiple discount to US equities."},
    {"symbol": "EEM", "yahoo": "EEM", "tv": "AMEX:EEM", "name": "MSCI Emerging Markets", "region": "Vol & Global", "country": "Emerging Mkts", "currency": "USD", "pe": 13.8, "fwdPe": 11.9, "pb": 1.72, "divYield": 2.68, "bond10y": 5.50, "constituents": 1280, "topSectors": "China 27%, India 19%, Taiwan 19%, Korea 10%", "thesis": "Broad EM benchmark driven by Asian AI hardware, Indian domestic growth, and USD/Fed cycle."},
    {"symbol": "VIX", "yahoo": "^VIX", "tv": "CBOE:VIX", "name": "CBOE Volatility Index", "region": "Vol & Global", "country": "United States", "currency": "USD", "pe": None, "fwdPe": None, "pb": None, "divYield": None, "bond10y": 4.21, "constituents": 0, "topSectors": "SPX 30D Implied Volatility", "thesis": "Measures 30-day implied volatility priced by S&P 500 options. Readings <15 signal complacency; >25 signal systematic de-risking."},
    {"symbol": "VXN", "yahoo": "^VXN", "name": "CBOE NASDAQ-100 Volatility", "region": "Vol & Global", "country": "United States", "currency": "USD", "pe": None, "fwdPe": None, "pb": None, "divYield": None, "bond10y": 4.21, "constituents": 0, "topSectors": "NDX 30D Implied Volatility", "thesis": "Tracks 30-day implied volatility on NASDAQ-100 mega-cap tech options."},
    {"symbol": "VVIX", "yahoo": "^VVIX", "name": "CBOE Vol-of-Vol Index", "region": "Vol & Global", "country": "United States", "currency": "USD", "pe": None, "fwdPe": None, "pb": None, "divYield": None, "bond10y": 4.21, "constituents": 0, "topSectors": "VIX Option Implied Volatility", "thesis": "Measures convexity & tail-hedging demand in VIX options; spikes above 115 warn of regime shifts."},
    {"symbol": "SKEW", "yahoo": "^SKEW", "name": "CBOE Tail-Risk SKEW Index", "region": "Vol & Global", "country": "United States", "currency": "USD", "pe": None, "fwdPe": None, "pb": None, "divYield": None, "bond10y": 4.21, "constituents": 0, "topSectors": "OTM SPX Put Skew (2-3 Sigma)", "thesis": "Quantifies perceived tail-risk pricing in out-of-the-money S&P 500 puts (baseline 100; >140 elevated)."},
    {"symbol": "MOVE", "yahoo": "^MOVE", "tv": "TVC:MOVE", "name": "ICE BofA MOVE Bond Vol", "region": "Vol & Global", "country": "United States", "currency": "USD", "pe": None, "fwdPe": None, "pb": None, "divYield": None, "bond10y": 4.21, "constituents": 0, "topSectors": "US Treasury 1M Option Vol (bps)", "thesis": "The 'VIX of the Bond Market'; tracks implied rate volatility across 2Y-30Y Treasury options."},
    {"symbol": "DXY", "yahoo": "DX-Y.NYB", "tv": "TVC:DXY", "name": "US Dollar Index (ICE)", "region": "Vol & Global", "country": "Global FX", "currency": "USD", "pe": None, "fwdPe": None, "pb": None, "divYield": None, "bond10y": 4.21, "constituents": 6, "topSectors": "EUR 57.6%, JPY 13.6%, GBP 11.9%, CAD 9.1%", "thesis": "Trade-weighted USD benchmark against G6 currencies; tighter DXY tightens global EM liquidity."},
    {"symbol": "CRB", "yahoo": "DBC", "tv": "TVC:TRJEFFCRB", "name": "CoreCommodity CRB Index", "region": "Vol & Global", "country": "Global", "currency": "USD", "pe": None, "fwdPe": None, "pb": None, "divYield": None, "bond10y": 4.21, "constituents": 19, "topSectors": "Energy 39%, Ags 41%, Metals 20%", "thesis": "Broad spot commodity basket tracking global inflation impulse across crude, metals, and grains."},
    {"symbol": "SPY", "yahoo": "SPY", "tv": "AMEX:SPY", "name": "SPDR S&P 500 ETF Trust", "region": "Vol & Global", "country": "United States", "currency": "USD", "pe": 25.4, "fwdPe": 21.8, "pb": 4.9, "divYield": 1.22, "bond10y": 4.21, "constituents": 503, "topSectors": "US Large Cap Core ETF", "thesis": "World's most liquid equity ETF ($600B+ AUM); institutional primary vehicle for S&P 500 beta and options hedging."},
    {"symbol": "QQQ", "yahoo": "QQQ", "tv": "NASDAQ:QQQ", "name": "Invesco QQQ (NASDAQ 100)", "region": "Vol & Global", "country": "United States", "currency": "USD", "pe": 32.8, "fwdPe": 27.1, "pb": 7.4, "divYield": 0.56, "bond10y": 4.21, "constituents": 101, "topSectors": "US Large Cap Growth / Tech", "thesis": "Tracks the 100 largest non-financial NASDAQ companies; concentrated AI/cloud/semiconductor bellwether."},
    {"symbol": "DIA", "yahoo": "DIA", "tv": "AMEX:DIA", "name": "SPDR Dow Jones Industrial ETF", "region": "Vol & Global", "country": "United States", "currency": "USD", "pe": 22.8, "fwdPe": 19.6, "pb": 5.1, "divYield": 1.64, "bond10y": 4.21, "constituents": 30, "topSectors": "US Blue-Chip Industrials & Financials", "thesis": "Liquid ETF tracking the 30 Dow Jones Industrial Average constituents."},
    {"symbol": "IWM", "yahoo": "IWM", "tv": "AMEX:IWM", "name": "iShares Russell 2000 ETF", "region": "Vol & Global", "country": "United States", "currency": "USD", "pe": 28.1, "fwdPe": 21.9, "pb": 2.0, "divYield": 1.32, "bond10y": 4.21, "constituents": 1978, "topSectors": "US Small Cap Core ETF", "thesis": "Primary liquid proxy for US domestic small-cap breadth, regional banks, and M&A recovery."},
    {"symbol": "VGK", "yahoo": "VGK", "tv": "AMEX:VGK", "name": "Vanguard FTSE Europe ETF", "region": "Vol & Global", "country": "Europe", "currency": "USD", "pe": 15.1, "fwdPe": 13.3, "pb": 1.9, "divYield": 3.25, "bond10y": 2.11, "constituents": 1290, "topSectors": "UK, Switzerland, France, Germany, NL", "thesis": "USD-denominated Developed Europe total-market benchmark."},
    {"symbol": "INDA", "yahoo": "INDA", "tv": "CBOE:INDA", "name": "iShares MSCI India ETF", "region": "Vol & Global", "country": "India", "currency": "USD", "pe": 23.4, "fwdPe": 20.4, "pb": 3.7, "divYield": 0.52, "bond10y": 6.78, "constituents": 146, "topSectors": "HDFC, Reliance, ICICI, Infosys, Bharti", "thesis": "Primary USD institutional ETF vehicle for Indian large- and mid-cap equity exposure."},
    {"symbol": "EWJ", "yahoo": "EWJ", "tv": "AMEX:EWJ", "name": "iShares MSCI Japan ETF", "region": "Vol & Global", "country": "Japan", "currency": "USD", "pe": 16.4, "fwdPe": 14.9, "pb": 1.48, "divYield": 1.85, "bond10y": 1.06, "constituents": 198, "topSectors": "Toyota, Sony, Mitsubishi UFJ, Keyence", "thesis": "USD-unhedged MSCI Japan institutional tracker capturing Nikkei/TOPIX plus JPY FX."},
    {"symbol": "FXI", "yahoo": "FXI", "tv": "AMEX:FXI", "name": "iShares China Large-Cap ETF", "region": "Vol & Global", "country": "China", "currency": "USD", "pe": 10.6, "fwdPe": 9.5, "pb": 1.12, "divYield": 2.75, "bond10y": 1.98, "constituents": 50, "topSectors": "Alibaba, Tencent, Meituan, CCB, JD", "thesis": "Most liquid US-listed China offshore large-cap proxy."},
    {"symbol": "EWZ", "yahoo": "EWZ", "tv": "AMEX:EWZ", "name": "iShares MSCI Brazil ETF", "region": "Vol & Global", "country": "Brazil", "currency": "USD", "pe": 8.7, "fwdPe": 7.9, "pb": 1.38, "divYield": 6.20, "bond10y": 13.4, "constituents": 49, "topSectors": "Petrobras, Vale, Itau, Nu Holdings", "thesis": "Primary USD proxy for Brazilian equities and BRL carry dynamics."},
]

# TradingView CFD/alias symbols already represented by primary entries above (skip duplicates)
TV_INDEX_SKIP_ALIASES = {
    "TVC:AEX", "TVC:CAC40", "TVC:DEU40", "TVC:FTMIB", "TVC:HSI", "TVC:IBEX35",
    "TVC:NZ50G", "TVC:SSMI", "TVC:SX5E", "TVC:SXXP", "TVC:VIX", "TVC:UKX",
    "TVC:NI225", "TVC:KOSPI", "TVC:RUA", "TVC:RUI", "TVC:RUT", "TVC:NYA",
    "TVC:IXIC", "TVC:DXY", "TVC:MOVE", "TVC:SOX", "TVC:HGX", "TVC:OSX", "TVC:XAU",
    "TVC:STI", "TVC:SA40", "TVC:TRJEFFCRB",
}

TV_EXCHANGE_REGION_COUNTRY: dict[str, tuple[str, str]] = {
    "SSE": ("Asia-Pacific", "China"),
    "SZSE": ("Asia-Pacific", "China"),
    "HSI": ("Asia-Pacific", "Hong Kong"),
    "NSE": ("Asia-Pacific", "India"),
    "BSE": ("Asia-Pacific", "India"),
    "IDX": ("Asia-Pacific", "Indonesia"),
    "FTSEMYX": ("Asia-Pacific", "Malaysia"),
    "SET": ("Asia-Pacific", "Thailand"),
    "NZX": ("Asia-Pacific", "New Zealand"),
    "EURONEXT": ("Europe", "Europe"),
    "STOXX": ("Europe", "Europe"),
    "XETR": ("Europe", "Germany"),
    "BME": ("Europe", "Spain"),
    "INDEX": ("Europe", "Italy"),
    "SIX": ("Europe", "Switzerland"),
    "OMXSTO": ("Europe", "Sweden"),
    "OMXCOP": ("Europe", "Denmark"),
    "OMXHEX": ("Europe", "Finland"),
    "OMXTSE": ("Europe", "Estonia"),
    "OMXRSE": ("Europe", "Latvia"),
    "GPW": ("Europe", "Poland"),
    "BET": ("Europe", "Hungary"),
    "BVB": ("Europe", "Romania"),
    "ATHEX": ("Europe", "Greece"),
    "BELEX": ("Europe", "Serbia"),
    "BIST": ("Europe", "Turkey"),
    "DFM": ("Middle East & Africa", "UAE"),
    "QSE": ("Middle East & Africa", "Qatar"),
    "EGX": ("Middle East & Africa", "Egypt"),
    "TASE": ("Middle East & Africa", "Israel"),
    "TADAWUL": ("Middle East & Africa", "Saudi Arabia"),
    "SP": ("Americas", "Global"),
    "DJ": ("Americas", "United States"),
    "CBOE": ("Vol & Global", "United States"),
    "TSX": ("Americas", "Canada"),
    "BMFBOVESPA": ("Americas", "Brazil"),
    "BMV": ("Americas", "Mexico"),
    "BCS": ("Americas", "Chile"),
    "BVC": ("Americas", "Colombia"),
    "BVL": ("Americas", "Peru"),
    "TVC": ("Vol & Global", "Global"),
}

TV_INDEX_COLUMNS = [
    "name",
    "description",
    "exchange",
    "country",
    "currency",
    "close",
    "change",
    "price_52_week_high",
    "price_52_week_low",
    "Perf.1M",
    "type",
    "subtype",
]


def _fetch_tv_indices() -> dict[str, dict[str, Any]]:
    """Fetch live quotes for all global indices and benchmark ETFs from TradingView scanner."""
    payload_idx = {
        "columns": TV_INDEX_COLUMNS,
        "filter": [{"left": "type", "operation": "equal", "right": "index"}],
        "sort": {"sortBy": "name", "sortOrder": "asc"},
        "range": [0, 800],
    }
    etf_tickers = [
        "NASDAQ:ACWI", "AMEX:VT", "AMEX:EFA", "AMEX:EEM", "AMEX:SPY", "NASDAQ:QQQ",
        "AMEX:DIA", "AMEX:IWM", "AMEX:VGK", "CBOE:INDA", "AMEX:EWJ", "AMEX:FXI", "AMEX:EWZ",
    ]
    payload_etf = {
        "columns": TV_INDEX_COLUMNS,
        "symbols": {"tickers": etf_tickers},
    }
    out: dict[str, dict[str, Any]] = {}
    etf_set = set(etf_tickers)
    try:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            f_idx = pool.submit(_http_post_json, TV_SCAN_URL, payload_idx, 6.5)
            f_etf = pool.submit(_http_post_json, TV_SCAN_URL, payload_etf, 5.0)
            rows = (f_idx.result().get("data", []) or []) + (f_etf.result().get("data", []) or [])
        for row in rows:
            full_sym = row.get("s", "")
            d = row.get("d", [])
            vals = dict(zip(TV_INDEX_COLUMNS, d))
            subtype = vals.get("subtype") or ""
            ex = vals.get("exchange") or (full_sym.split(":")[0] if ":" in full_sym else "")
            if full_sym not in etf_set and (subtype in ("crypto", "synthetic") or ex in ("CRYPTOCAP", "SPARKS", "OANDA")):
                continue
            price = vals.get("close")
            if price is None:
                continue
            out[full_sym] = {
                "tv": full_sym,
                "name": vals.get("name") or full_sym.split(":")[-1],
                "description": vals.get("description") or vals.get("name") or full_sym,
                "exchange": ex,
                "country": vals.get("country") or "",
                "currency": vals.get("currency") or "",
                "price": float(price),
                "changePct": round(float(vals.get("change") or 0.0), 2),
                "high52w": float(vals["price_52_week_high"]) if vals.get("price_52_week_high") is not None else None,
                "low52w": float(vals["price_52_week_low"]) if vals.get("price_52_week_low") is not None else None,
                "perf1mPct": round(float(vals.get("Perf.1M") or 0.0), 2),
                "subtype": subtype,
            }
    except Exception:
        pass
    return out


class GlobalIndexService:
    """Concurrent live quote, chart, and news service for ALL global market indices."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._list_cache: tuple[float, dict[str, Any]] | None = None
        self._detail_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._dynamic_metas: dict[str, dict[str, Any]] = {}

    def _enrich_meta(self, meta: dict[str, Any], tv_row: dict[str, Any] | None, chart: dict[str, Any] | None) -> dict[str, Any]:
        pe = meta.get("pe")
        ey = round(100.0 / pe, 2) if pe else None
        erp = round(ey - meta["bond10y"], 2) if (ey is not None and meta.get("bond10y") is not None) else None
        price = 0.0
        prev_close = 0.0
        change_pct = 0.0
        perf_1m = 0.0
        high_52w = None
        low_52w = None
        spark: list[float] = []

        if tv_row and tv_row.get("price"):
            price = tv_row["price"]
            change_pct = tv_row["changePct"]
            perf_1m = tv_row.get("perf1mPct", 0.0)
            high_52w = tv_row.get("high52w")
            low_52w = tv_row.get("low52w")
        if chart and chart.get("price"):
            if not price:
                price = chart["price"]
                change_pct = chart["changePct"]
                perf_1m = chart.get("periodChangePct", 0.0)
            prev_close = chart.get("prevClose", 0.0)
            high_52w = high_52w or chart.get("high52w")
            low_52w = low_52w or chart.get("low52w")
            spark = chart.get("spark", [])

        return {
            **meta,
            "category": "indices",
            "price": price,
            "prevClose": prev_close,
            "changePct": change_pct,
            "perf1mPct": perf_1m,
            "high52w": high_52w,
            "low52w": low_52w,
            "spark": spark,
            "earningsYield": ey,
            "erp": erp,
            "live": bool(price),
        }

    def get_all(self, region: str = "ALL", force: bool = False) -> dict[str, Any]:
        now = time.time()
        with self._lock:
            cached = self._list_cache
        if not force and cached and (now - cached[0]) < 60:
            items = cached[1]["items"]
            if region and region != "ALL":
                items = [i for i in items if i["region"] == region]
            return {**cached[1], "items": items}

        t0 = time.perf_counter()
        tv_map = _fetch_tv_indices()

        # Curated entries lacking a live TV match fetch from Yahoo Finance concurrently
        need_yahoo = [
            m for m in GLOBAL_INDICES
            if (not m.get("tv") or m["tv"] not in tv_map) and m.get("yahoo")
        ]
        yahoo_charts: dict[str, dict[str, Any] | None] = {}
        if need_yahoo:
            def fetch_y(m: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
                ch = _fetch_yahoo_chart_raw(m["yahoo"], rng="1mo", interval="1d")
                if not ch:
                    ch = _fetch_yahoo_chart_raw(m["yahoo"], rng="5d", interval="1d")
                return m["symbol"], ch

            with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
                for sym, ch in pool.map(fetch_y, need_yahoo):
                    yahoo_charts[sym] = ch

        items: list[dict[str, Any]] = []
        used_tv: set[str] = set()
        for meta in GLOBAL_INDICES:
            tv_key = meta.get("tv", "")
            tv_row = tv_map.get(tv_key) if tv_key else None
            if tv_row:
                used_tv.add(tv_key)
            chart = yahoo_charts.get(meta["symbol"])
            items.append(self._enrich_meta(meta, tv_row, chart))

        # Append any remaining live global indices discovered from TradingView
        extra_metas: dict[str, dict[str, Any]] = {}
        for tv_key, row in tv_map.items():
            if tv_key in used_tv or tv_key in TV_INDEX_SKIP_ALIASES:
                continue
            ex = row["exchange"]
            reg, ctry = TV_EXCHANGE_REGION_COUNTRY.get(ex, ("Vol & Global", row.get("country") or ex))
            sym = row["name"].upper()
            if any(i["symbol"].upper() == sym for i in items):
                sym = f"{ex}:{sym}"
            dyn_meta = {
                "symbol": sym,
                "yahoo": "",
                "tv": tv_key,
                "name": row["description"],
                "region": reg,
                "country": row.get("country") or ctry,
                "currency": row.get("currency") or "USD",
                "pe": None,
                "fwdPe": None,
                "pb": None,
                "divYield": None,
                "bond10y": None,
                "constituents": None,
                "topSectors": f"{ex} Global Index ({row.get('subtype', 'index')})",
                "thesis": f"Live market index tracked via {tv_key} ({ex}).",
            }
            extra_metas[sym.upper()] = dyn_meta
            extra_metas[tv_key.upper()] = dyn_meta
            items.append(self._enrich_meta(dyn_meta, row, None))

        payload = {
            "updatedAt": time.time(),
            "totalCount": len(items),
            "items": items,
            "fetchMs": int((time.perf_counter() - t0) * 1000),
            "live": any(i["live"] for i in items),
        }
        with self._lock:
            self._list_cache = (now, payload)
            if extra_metas:
                self._dynamic_metas = extra_metas

        if region and region != "ALL":
            return {**payload, "items": [i for i in items if i["region"] == region]}
        return payload

    def get_detail(self, symbol: str, rng: str = "1y") -> dict[str, Any]:
        sym = symbol.strip().upper()
        now = time.time()
        with self._lock:
            cached = self._detail_cache.get(f"{sym}:{rng}")
            if cached and (now - cached[0]) < 60:
                return cached[1]
            dyn = self._dynamic_metas.get(sym)

        meta = next(
            (
                x for x in GLOBAL_INDICES
                if x["symbol"].upper() == sym
                or x.get("yahoo", "").upper() == sym
                or x.get("tv", "").upper() == sym
            ),
            dyn,
        )
        if not meta:
            return {"found": False, "query": sym}

        rng_map = {
            "1d": ("1d", "15m"),
            "1mo": ("1mo", "1d"),
            "3mo": ("3mo", "1d"),
            "1y": ("1y", "1wk"),
            "5y": ("5y", "1mo"),
        }
        r_val, interval = rng_map.get(rng.lower(), ("1y", "1wk"))
        t0 = time.perf_counter()

        y_sym = meta.get("yahoo") or ""
        tv_sym = meta.get("tv") or ""

        def fetch_tv_single() -> dict[str, Any] | None:
            if not tv_sym:
                return None
            try:
                raw = _http_post_json(
                    TV_SCAN_URL,
                    {"columns": TV_INDEX_COLUMNS, "symbols": {"tickers": [tv_sym]}},
                    timeout=4.5,
                )
                rows = raw.get("data", [])
                if rows:
                    vals = dict(zip(TV_INDEX_COLUMNS, rows[0].get("d", [])))
                    if vals.get("close") is not None:
                        return {
                            "price": float(vals["close"]),
                            "changePct": round(float(vals.get("change") or 0.0), 2),
                            "high52w": float(vals["price_52_week_high"]) if vals.get("price_52_week_high") is not None else None,
                            "low52w": float(vals["price_52_week_low"]) if vals.get("price_52_week_low") is not None else None,
                            "perf1mPct": round(float(vals.get("Perf.1M") or 0.0), 2),
                        }
            except Exception:
                pass
            return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            chart_fut = pool.submit(_fetch_yahoo_chart_raw, y_sym, r_val, interval) if y_sym else None
            day_fut = pool.submit(_fetch_yahoo_chart_raw, y_sym, "5d", "1d") if y_sym else None
            news_fut = pool.submit(_fetch_ticker_news, y_sym or meta["symbol"], meta["symbol"])
            tv_fut = pool.submit(fetch_tv_single) if tv_sym else None

            chart = (chart_fut.result() if chart_fut else None) or {"points": [], "spark": []}
            day_chart = day_fut.result() if day_fut else None
            news = news_fut.result()
            tv_quote = tv_fut.result() if tv_fut else None

        pe = meta.get("pe")
        ey = round(100.0 / pe, 2) if pe else None
        erp = round(ey - meta["bond10y"], 2) if (ey is not None and meta.get("bond10y") is not None) else None

        price = (tv_quote or {}).get("price") or (day_chart or chart).get("price", 0.0)
        change_pct = (
            tv_quote["changePct"] if (tv_quote and tv_quote.get("price")) else (day_chart or chart).get("changePct", 0.0)
        )
        high_52w = (tv_quote or {}).get("high52w") or (day_chart or chart).get("high52w")
        low_52w = (tv_quote or {}).get("low52w") or (day_chart or chart).get("low52w")
        perf_1m = (tv_quote or {}).get("perf1mPct") if tv_quote else chart.get("periodChangePct")

        enriched = {
            **meta,
            "category": "indices",
            "price": price,
            "changePct": change_pct,
            "perf1mPct": perf_1m,
            "high52w": high_52w,
            "low52w": low_52w,
            "earningsYield": ey,
            "erp": erp,
        }
        res = {
            "found": True,
            "index": enriched,
            "chart": chart,
            "news": news,
            "fetchMs": int((time.perf_counter() - t0) * 1000),
        }
        with self._lock:
            self._detail_cache[f"{sym}:{rng}"] = (now, res)
        return res


FEED_CACHE = LiveFeedCache(ttl_seconds=90)
GLOBAL_EQUITIES = GlobalEquityService()
GLOBAL_INDEX_SERVICE = GlobalIndexService()


class TerminalHandler(SimpleHTTPRequestHandler):
    """Serves static terminal files and live JSON API endpoints."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(STATIC_DIR), **kwargs)

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self) -> None:
        if self.path.startswith("/static/") or self.path.endswith((".js", ".css", ".html")):
            self.send_header("Cache-Control", "no-cache")
        super().end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)

        if parsed.path == "/api/health":
            self._send_json({"status": "ok", "ts": time.time()})
            return

        if parsed.path == "/api/news":
            force = qs.get("force", ["0"])[0] == "1"
            cat = qs.get("category", ["all"])[0].lower()
            data = FEED_CACHE.get_news(force=force)
            items = data["items"]
            if cat and cat != "all":
                items = [i for i in items if i["category"] == cat]
            self._send_json({
                "items": items,
                "updatedAt": data["updatedAt"],
                "liveSources": data["liveSources"],
                "totalSources": data["totalSources"],
                "fetchMs": data["fetchMs"],
            })
            return

        if parsed.path == "/api/quotes":
            force = qs.get("force", ["0"])[0] == "1"
            self._send_json(FEED_CACHE.get_quotes(force=force))
            return

        if parsed.path == "/api/stocks/universe":
            country = qs.get("country", ["ALL"])[0]
            sector = qs.get("sector", ["ALL"])[0]
            sort_by = qs.get("sort", ["market_cap_basic"])[0]
            order = qs.get("order", ["desc"])[0]
            offset = int(qs.get("offset", ["0"])[0])
            limit = int(qs.get("limit", ["100"])[0])
            instrument = qs.get("instrument", ["stock"])[0]
            self._send_json(GLOBAL_EQUITIES.get_universe(country, sector, sort_by, order, offset, limit, instrument))
            return

        if parsed.path == "/api/indices":
            region = qs.get("region", ["ALL"])[0]
            force = qs.get("force", ["0"])[0] == "1"
            self._send_json(GLOBAL_INDEX_SERVICE.get_all(region=region, force=force))
            return

        if parsed.path == "/api/index/detail":
            sym = qs.get("sym", [""])[0]
            rng = qs.get("range", ["1y"])[0]
            self._send_json(GLOBAL_INDEX_SERVICE.get_detail(sym, rng))
            return

        if parsed.path == "/api/stocks/search":
            q = qs.get("q", [""])[0]
            limit = int(qs.get("limit", ["25"])[0])
            self._send_json(GLOBAL_EQUITIES.search_stocks(q, limit))
            return

        if parsed.path == "/api/stock/detail":
            sym = qs.get("sym", [""])[0]
            self._send_json(GLOBAL_EQUITIES.get_stock_detail(sym))
            return

        if parsed.path == "/api/stock/chart":
            sym = qs.get("sym", [""])[0]
            ex = qs.get("exchange", [""])[0]
            rng = qs.get("range", ["1y"])[0]
            self._send_json(GLOBAL_EQUITIES.get_chart(sym, ex, rng))
            return

        if parsed.path == "/":
            self.path = "/index.html"
        super().do_GET()

def main() -> None:
    port = int(os.environ.get("PORT") or os.environ.get("MERIDIAN_PORT") or "7860")
    # Warm caches asynchronously on boot so first load is instant
    threading.Thread(target=FEED_CACHE.get_news, kwargs={"force": True}, daemon=True).start()
    threading.Thread(target=FEED_CACHE.get_quotes, kwargs={"force": True}, daemon=True).start()
    threading.Thread(target=GLOBAL_EQUITIES.get_universe, daemon=True).start()
    threading.Thread(target=GLOBAL_INDEX_SERVICE.get_all, daemon=True).start()
    threading.Thread(target=GLOBAL_EQUITIES._ensure_sec_tickers, daemon=True).start()

    server = ThreadingHTTPServer(("0.0.0.0", port), TerminalHandler)
    print(f"MERIDIAN TERMINAL running at http://0.0.0.0:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()

if __name__ == "__main__":
    main()
