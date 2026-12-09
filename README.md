# Meridian Terminal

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

**Prerequisites:** Python 3.10+

1. **Clone the repository:**
   ```bash
   git clone [https://github.com/](https://github.com/)<your-username>/meridian-terminal.git
   cd meridian-terminal
   ```

2. **Start the server:**
   ```bash
   python server.py
   ```

3. **Open the terminal:**
   Navigate to `http://127.0.0.1:8765` (or the port configured via `PORT` / `MERIDIAN_PORT`).

---

## Deployment (Render)

1. Push the repository to GitHub.
2. Create a new **Web Service** on [Render](https://render.com) connected to your repository.
3. Configure the service:
   - **Runtime:** Python 3
   - **Build Command:** `pip install -r requirements.txt`
   - **Start Command:** `python server.py`
4. Deploy and verify health at `/api/health`.

---

## API Endpoints

| Endpoint | Method | Description |
| :--- | :--- | :--- |
| `/api/health` | `GET` | Service health check and server timestamp |
| `/api/news` | `GET` | Aggregated multi-asset news feed (`?category=all\|stocks\|macro\|bonds\|commodities\|crypto\|housing`) |
| `/api/quotes` | `GET` | Live spot quotes for core benchmarks, commodities, yields, and crypto |
| `/api/stocks/universe` | `GET` | Global equity screener (`?country=&sector=&sort=&order=&offset=&limit=`) |
| `/api/stocks/search` | `GET` | Worldwide ticker and company search (`?q=&limit=`) |
| `/api/stock/detail` | `GET` | Full equity fundamentals, 1Y chart, news, and SEC EDGAR financials (`?sym=`) |
| `/api/stock/chart` | `GET` | Multi-timeframe OHLC/close series (`?sym=&exchange=&range=1d\|1mo\|3mo\|1y\|5y`) |
| `/api/indices` | `GET` | Global market indices and valuation metrics (`?region=ALL`) |
| `/api/index/detail` | `GET` | Index valuation breakdown, chart, and headlines (`?sym=&range=`) |

---

## Disclaimer

This software is provided for informational and educational research purposes only and does not constitute financial or investment advice. Market data is sourced from public feeds and may be delayed.
````[cite: 1, 2]
