# Stock Portfolio Tracker `v2.1.0`

[![CI](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Oliwciu123/XTB_Portfolio_Tracker?color=10b981&label=Release)](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/releases/latest)
[![AI Powered](https://img.shields.io/badge/AI%20Advisor-Google%20Gemini%20API%20(BYOK)-7c3aed?logo=googlegemini&logoColor=white)](#ai-financial-advisor--market-intelligence)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Platforms](https://img.shields.io/badge/Platforms-Windows%20%7C%20macOS%20%7C%20Linux-6366f1)](#quick-start)
[![License: MIT](https://img.shields.io/badge/License-MIT-22c55e.svg)](LICENSE)

**Local-first stock portfolio analytics workstation combining multi-currency accounting, live market intelligence (Yahoo Finance + Finnhub), an AI Financial Advisor via Google Gemini API (BYOK), benchmark cash-flow replay, FX attribution, and Polish PIT-38 tax estimation.**

Turn brokerage account exports into a clean, self-contained interactive dashboard — via the standalone PyWebView desktop app or Python CLI — with zero cloud uploads of financial files, no backend server, and no database.

> **Current broker support:** Currently configured for **XTB** multi-currency exports (`.xlsx` / `.csv` / `.zip`), designed around a modular ingestion layer ready to extend to additional brokers.

> **Portable desktop downloads (no Python required):**
> [Download for Windows (`StockPortfolioTracker-Windows.zip`)](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/releases/latest/download/StockPortfolioTracker-Windows.zip) ·
> [Download for macOS (`StockPortfolioTracker-macOS.zip`)](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/releases/latest/download/StockPortfolioTracker-macOS.zip) ·
> [Release Notes (`v2.1.0`)](docs/RELEASE_NOTES_v2.1.0.md)

![Stock Portfolio Tracker overview: Editorial Finance warm cream and champagne-sand interface, persistent sidebar, hero NAV card with sparkline, and deposit-aware NAV curve](docs/images/dashboard.png)

*All screenshots use the deterministic seeded demo (**January 2021 – November 2026**, 15 instruments, 284 cash operations). Every account, trade, quote, and FX path is fictional and includes drawdowns and losses.*

---

## AI Financial Advisor & Market Intelligence

Built for production-minded engineering and strict financial privacy:

- **Direct Google Gemini API Integration (`gemini-4-hydrogen` default):** Native REST client with compact JSON context serialization, `LOW` thinking-budget tuning, exact-model fidelity (no silent downgrades), and rate-limit guardrails (3-second cooldown, single-retry 503 resilience, zero retries on 429, and 4-turn context windowing).
- **Color-Structured Advisor Output:** Interactive **Portfolio AI Insights** chat studio featuring color-framed controls (`Model`, `Language`, `New chat`, `API Keys`), 6 one-click starter tiles (English & Polski), animated writing character, and automatically color-coded response blocks (*Diagnosis*, *Strengths*, *Risks*, *Ideas*, *News*) with a strict anti-hallucination rule whenever external facts are missing.
- **Multi-Source Live Market Enrichment (`Yahoo Finance` + `Finnhub API`):** Parallel `ThreadPoolExecutor` pipeline with 12-hour per-ticker disk caching collecting analyst price targets, 30-day EPS revisions, 90-day EPS trends, upcoming earnings dates, surprises, analyst actions, and company headlines — displayed inside **Holdings** and streamed live into AI conversations.
- **Privacy-First BYOK Security Architecture:** Zero API keys are hardcoded, committed, bundled in PyInstaller archives, or written into generated HTML. Users supply their own free Google AI Studio key (and optional Finnhub key) via `.env` or per-user OS storage, and account identifiers are stripped from every AI prompt.
- **Zero-Clutter Interactive UI (`v2.1.0`):** Compact circular hover previews on every navigation tab, deduplicated KPI cards across all tabs, and a streamlined **Holdings** view focused strictly on concrete currency amounts, `%` weights, live market radar, and company P&L.

---

## Key Capabilities

| Area | What you get |
| --- | --- |
| **Portfolio AI Insights (Gemini API · BYOK)** | Interactive **AI Financial Advisor Chat** powered by **Google Gemini API** (`gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-3.5-flash-lite`, `gemma-4-31b-it`), color-framed controls, 6 starter prompts (English & Polski), animated writing avatar, and color-coded structured responses. |
| **Holdings & Earnings Radar** | Clean exact-amount (`PLN`/`USD`/`EUR`) + `%` allocation across open holdings, sectors, regions, and cash reserve; live **Yahoo Finance + Finnhub Earnings & Revisions Radar** (target range bars, consensus, 30d EPS revisions, surprises, headlines); and filterable Company P&L. |
| **Overview & Hero KPIs** | Tiered headline metrics (**Portfolio NAV**, **Profit / Loss**, **ROI**) paired with **Gross Contributions**, **MWR (XIRR)**, and **TWR** across combined PLN, USD, and EUR accounts. |
| **Risk & Quant Metrics** | Core risk highlights (**Max Drawdown**, **Sharpe**, **Annualized Volatility**, **Win Rate / Alpha**) upfront, with Sortino, Calmar, Profit Factor, Beta, VaR (95%), and monthly extremes inside an expandable drawer. |
| **Deposits** | Separates external deposits and withdrawals from internal transfers, with interactive year/month/grouping filters, monthly histogram, and Top 10 deposit months. |
| **Benchmarks** | Replays exact external cash flows into S&P 500, NASDAQ-100, MSCI World, WIG20, or any custom Yahoo Finance ticker, with one-click CSV export. |
| **FX, Costs & Income** | Isolates pure investment gain from FX impact across multi-currency accounts, tracks estimated 0.5% FX conversion costs, and summarizes dividends & interest. |
| **Polish PIT-38 Estimate** | `Decimal`-exact per-account FIFO lot matching, NBP Table A previous-business-day (`D-1`) FX conversion, foreign dividend withholding tax credit (capped at 19% per payment), year filters, and CSV export. |
| **Offline Indicator Guides** | Every metric card opens a concise definition popover and a full offline guide featuring typeset MathJax SVG equations, worked steps ending on your own portfolio figure, and reference bands. |

---

## Quick Start

### Option 1: Portable Desktop App (Windows & macOS)

1. Download the archive from the [Latest GitHub Release](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/releases/latest):
   - Windows: `StockPortfolioTracker-Windows.zip`
   - macOS: `StockPortfolioTracker-macOS.zip`
2. Extract the **entire** archive and keep the `_internal` folder beside the executable.
3. Run `StockPortfolioTracker.exe` (Windows) or `StockPortfolioTracker.app` (macOS), then drag and drop your XTB `.zip` export archive onto the start screen (or pass `--demo` to inspect the offline example).

> On Windows, building locally with `build_windows.bat` also installs a **Stock Portfolio Tracker** shortcut directly on your Desktop. See [docs/USER_GUIDE.md](docs/USER_GUIDE.md) for full desktop and BYOK setup instructions.

### Option 2: CLI & Desktop from Source (`uv` — Windows, macOS & Linux)

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run the offline demo or launch the native desktop app (WKWebView on macOS, Edge WebView2 on Windows) in under a minute:

```sh
git clone https://github.com/Oliwciu123/XTB_Portfolio_Tracker.git
cd XTB_Portfolio_Tracker
uv sync --locked --extra desktop
uv run --extra desktop stock-portfolio-tracker-desktop
```

Or generate a standalone HTML report via CLI (`output/report.html`):

```sh
uv sync --locked
uv run stock-portfolio-tracker --demo
```

- **Launch the desktop window in offline demo mode:**
  ```sh
  uv run --extra desktop stock-portfolio-tracker-desktop --demo
  ```
- **Analyze your own XTB exports** (keep personal files in `data/`, which is gitignored):
  ```sh
  uv run stock-portfolio-tracker --data-dir data --currency pln
  ```
  *Yahoo Finance and NBP APIs provide market prices and FX rates; pass `--no-live` to skip current live quote fetches, or `--ai` to pre-seed an opening AI advisor review using your local Antigravity CLI (`agy`) or `GOOGLE_API_KEY` (see [`.env.example`](.env.example)).*

---

## Visual Tour

### Portfolio AI Insights — Colorful AI Financial Advisor Chat (Google Gemini API · BYOK)
Streamlined chat studio with color-framed model/language controls, 6 vibrant starter tiles (English & Polski), animated writing character, and color-coded structured advisor blocks grounded in your holdings and market radar.

![Portfolio AI Insights chat studio with color-framed controls, starter tiles, and color-coded financial advisor response](docs/images/ai-insights.png)

### Holdings — Allocation (Amounts & %) & Earnings / Revisions Radar
Focused allocation workspace pairing exact currency amounts and `%` weights across open positions, sectors, regions, and cash reserve — followed directly by the live **Yahoo Finance + Finnhub Earnings & Revisions Radar**.

![Holdings tab showing clean portfolio allocation with exact amounts and percentage weights](docs/images/report-holdings.png)

![Earnings & Revisions Radar inside Holdings with analyst target range bars, consensus ratings, and 30-day EPS revisions](docs/images/ai-radar.png)

### Exact Single-Card Chart Hover
Every chart renders one clean floating readout aligned directly to the plotted trading day and series values, suppressing cluttered overlapping Plotly tooltips.

![Exact single hover readout card on the Portfolio NAV chart](docs/images/hover-readout.png)

### Deposits
Isolates genuine external contributions from internal account transfers, with interactive year/month filters, granularity toggles, and a top-months leaderboard.

![Deposits tab with KPI highlights, monthly histogram, and top deposit months](docs/images/deposits.png)

### Polish PIT-38 Tax Summary
Focused tax overview highlighting total estimated PIT-38 liability, Section C capital gains/costs, foreign dividends & WHT credit, year selectors, and one-click CSV export.

![Polish PIT-38 estimate summary with year filters and CSV export](docs/images/pit38.png)

### Offline Typeset Indicator Guides
Click any metric's info button for an instant summary, or open its full offline guide with typeset formulas, worked calculations using your real figures, and benchmark bands.

![Offline Sharpe ratio indicator guide with typeset MathJax formula](docs/images/indicator-guide.png)

### Native Desktop Start Screen
Drag-and-drop multi-currency export picker (currently configured for XTB archives) built into a bright, vibrant desktop window.

![Native desktop start screen with drag-and-drop export loader](docs/images/desktop-start.png)

<details>
<summary><strong>Explore more views (Benchmarks, Risk Drawer, Monthly Heatmap, FX Attribution & Metric Popover)</strong></summary>

#### Benchmarks & Cash-Flow Replay
![Returns and benchmark comparison](docs/images/returns-benchmarks.png)

#### Risk Profile & Expandable Detailed Metrics
![Risk metrics and drawdown curve](docs/images/report-risk.png)

#### Monthly TWR Heatmap
![Monthly TWR heatmap](docs/images/monthly-pnl.png)

#### Investment vs. FX Attribution
![Investment and FX attribution table](docs/images/fx-attribution.png)

#### Quick Metric Popover
![Quick metric definition popover](docs/images/indicator-popover.png)

</details>

---

## Architecture & Engineering Highlights

All financial formulas are transparent, documented, and locked down by regression tests:

- **Broker Ingestion Layer:** Currently configured for **XTB** multi-currency exports (`.xlsx` / `.csv` / `.zip`, handling localized Polish/English column aliases and internal currency conversions), cleanly decoupled from the portfolio accounting engine so additional broker parsers can plug in directly.
- **Daily Valuation (NAV):** Cash plus shares multiplied by unadjusted market price, converted into the chosen report currency (`PLN`, `USD`, or `EUR`).
- **Return & Risk Metrics:**
  - `ROI = (NAV + Withdrawals − Gross Contributions) / Gross Contributions`
  - **MWR (XIRR):** Solves `Σ CFᵢ / (1 + r)^(daysᵢ / 365.25) = 0` across external flows.
  - **Daily TWR:** `NAVₜ / (NAVₜ₋₁ + External Flowₜ) − 1`, chained geometrically for volatility, Sharpe, Sortino, CAPM Jensen's Alpha, Max Drawdown, Calmar, and historical 95% VaR using a currency-aware risk-free rate (`PLN` 3.75% NBP, `USD` live 13-week T-Bill `^IRX` / 4.35%, `EUR` 2.75% ECB).
- **AI & Stock Analysis Layer:** `ai_advisor.py`, `agy_bridge.py`, `dcf.py`, `qualitative.py`, and `enrichment.py` orchestrate anonymized portfolio serialization, 12-hour cached parallel Yahoo Finance + Finnhub fetching, dual-AI 25-point Soft Analysis and dynamic-WACC DCF valuation, and quota-aware AI chat exposed over the PyWebView JS bridge.
- **PIT-38 Engine:** Exact `Decimal` arithmetic with per-account FIFO lot matching, T+1/T+2 settlement-year attribution (with `D-1` NBP Table A FX rates), Polish-dividend & IKE/IKZE exemptions, UPO 15% WHT credit cap, and Ordynacja Podatkowa integer-PLN rounding.

Full specifications and audit cases live in [docs/METHODOLOGY.md](docs/METHODOLOGY.md), [docs/AUDIT.md](docs/AUDIT.md), and [docs/USER_GUIDE.md](docs/USER_GUIDE.md).

```text
src/stock_portfolio_tracker/   Parser (XTB), portfolio engine, PIT-38 calculator, DCF & 25-pt stock analysis, AI advisor, Editorial Finance HTML report & desktop shell
tests/                         156+ unit, financial regression, tax, DCF/qualitative, AI/enrichment mock, and Playwright E2E UI tests
examples/                      Deterministic fictional broker exports and synthetic market data
scripts/                       Demo data generator, screenshot automation, Windows shortcut installer
packaging/                     PyInstaller spec and portable Windows/macOS release builder
docs/                          Methodology, audit report, user guide, release notes, and screenshots
```

---

## Quality, Testing & Releases

```sh
uv run ruff format --check .
uv run ruff check .
uv run pytest
uv run stock-portfolio-tracker --demo
```

- **CI Matrix:** GitHub Actions runs `ruff`, `pytest` (including Playwright E2E UI, hover-accuracy, and circular nav-preview checks), and `--demo` generation on **Ubuntu, Windows, and macOS** across Python 3.10 and 3.13.
- **Automated Releases:** Pushing a `v*` tag triggers [`.github/workflows/release.yml`](.github/workflows/release.yml), which builds, smoke-tests (`--check-install`), and publishes portable Windows and macOS ZIP archives alongside release notes.
- **Reproducible Demo Data:** Regenerate fictional fixtures deterministically with `scripts/generate_demo_data.py --seed 42 --end-date 2026-11-07`.

---

## Limitations & Disclaimer

- Currently configured for **XTB** account export formats; additional broker adapters are planned.
- Daily TWR treats external flows as occurring at the start of the trading day; XIRR may not converge for degenerate cash-flow schedules.
- External market data from Yahoo Finance, Finnhub, or NBP can occasionally be delayed, revised, or missing for delisted tickers.
- Benchmark replays omit brokerage commissions, spreads, and dividend withholding taxes.
- The **PIT-38** and **Portfolio AI Insights** sections provide informational analysis only — not official tax or licensed personal investment advice.
- Portable desktop binaries are unsigned PyInstaller builds (Windows SmartScreen or macOS Gatekeeper may ask for confirmation on first launch).
- Supported report currencies are **PLN**, **USD**, and **EUR**.

---

## License

Released under the [MIT License](LICENSE).
