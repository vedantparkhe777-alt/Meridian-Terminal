# Meridian Terminal

[![Live Demo](https://img.shields.io/badge/Live%20Demo-Render-46E3B7?style=flat-square)](https://meridian-terminal-gala.onrender.com/)

**Live Terminal:** [https://meridian-terminal-gala.onrender.com/](https://meridian-terminal-gala.onrender.com/)

A high-speed, zero-dependency multi-asset and global equities terminal powered by a Python 3 standard-library HTTP server and a lightweight vanilla JavaScript frontend.

Meridian Terminal aggregates live multi-asset news feeds, global equity fundamentals across 49,000+ primary listed companies, worldwide market indices, multi-timeframe interactive charts, and official SEC EDGAR XBRL financial statements without requiring any third-party Python packages or API keys.

---

## Key Features

- **Zero-Dependency Backend:** Built entirely on the Python 3 standard library (`http.server`, `urllib.request`, `concurrent.futures`, `xml.etree.ElementTree`) with thread-safe TTL caching and background cache warming on startup.
- **Global Equity Screener & Search:** Screen and search 49,000+ primary listed companies worldwide across the US, India, Europe, UK, Japan, China, South Korea, Canada, Latin America, and MENA with fundamental ratios (P/E, EV/EBITDA, ROE, ROIC, margins, FCF, debt-to-equity, and analyst ratings).
- **Worldwide Market Indices:** Live tracking across Americas, Europe, Asia-Pacific, Middle East & Africa, and global volatility benchmarks (`VIX`, `MOVE`, `SKEW`, `DXY`) with earnings yield and equity risk premium (ERP) calculations.
- **Official SEC EDGAR XBRL Financials:** Automated CIK lookup and quarterly/annual GAAP financial statement extraction (revenue, operating income, net income, margins, and diluted EPS) for US equities.
- **Multi-Timeframe Charts & Ticker News:** Interactive price charts (`1D`, `1M`, `3M`, `1Y`, `5Y`) and real-time per-symbol news feeds.
- **Concurrent Multi-Asset News Aggregator:** Live RSS ingestion across equities, macroeconomics, central banks/bonds, commodities, crypto, and real estate with automated category routing, impact tagging, ticker extraction, and sentiment scoring.

---

## Project Structure

```text
meridian-terminal/
├── server.py           # Multi-threaded Python 3 backend & JSON API router
├── requirements.txt    # Empty dependency manifest for cloud platforms
├── README.md
└── static/
    ├── index.html      # Terminal layout & views
    ├── styles.css      # Terminal UI styling
    ├── app.js          # Client-side state, routing, & API integration
    ├── charts.js       # Multi-timeframe price & sparkline rendering
    └── data.js         # Reference datasets & market metadata
```

---

## Quick Start (Local)

**Prerequisites:** Python 3
