# XTB Portfolio Tracker `v2.0.0`

[![CI](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Oliwciu123/XTB_Portfolio_Tracker?color=10b981&label=Release)](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/releases/latest)
[![AI Powered](https://img.shields.io/badge/AI%20Advisor-Google%20Gemini%20API%20(BYOK)-7c3aed?logo=googlegemini&logoColor=white)](#whats-new-in-v200--ai-financial-advisor-via-api)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Platforms](https://img.shields.io/badge/Platforms-Windows%20%7C%20macOS%20%7C%20Linux-6366f1)](#quick-start)
[![License: MIT](https://img.shields.io/badge/License-MIT-22c55e.svg)](LICENSE)

**Local-first portfolio analytics, AI Financial Advisor via Google Gemini API, live Yahoo Finance + Finnhub Earnings Radar, FX attribution, benchmark replay, and Polish PIT-38 tax estimation for XTB account exports.**

Turn one or more XTB Excel/CSV exports into a fast, interactive, self-contained HTML dashboard — via the standalone PyWebView desktop app or Python CLI — with zero cloud uploads of brokerage files, no backend server, and no database.

> **Portable desktop downloads (no Python required):**
> [Download for Windows (`XTBPortfolioAnalyzer-Windows.zip`)](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/releases/latest/download/XTBPortfolioAnalyzer-Windows.zip) ·
> [Download for macOS (`XTBPortfolioAnalyzer-macOS.zip`)](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/releases/latest/download/XTBPortfolioAnalyzer-macOS.zip) ·
> [Release Notes (`v2.0.0`)](docs/RELEASE_NOTES_v2.0.0.md)

![Portfolio overview: vibrant light theme, centered interactive navigation with hover previews, hero KPIs, and deposit-aware NAV curve](docs/images/dashboard.png)

*All screenshots use the deterministic seeded demo (**January 2021 – November 2026**, 15 instruments, 284 cash operations). Every account, trade, quote, and FX path is fictional and includes drawdowns and losses.*

---

## What's New in v2.0.0 — AI Financial Advisor via API

Version **2.0.0** elevates XTB Portfolio Tracker from a quantitative reporting engine into an **AI-augmented portfolio intelligence workstation** with production-grade API integration and strict privacy guarantees:

- **Direct Google Gemini API Integration (`gemini-4-hydrogen` default):** Native REST client with token-efficient JSON context compression, `LOW` thinking-budget tuning, exact-model fidelity (no silent model downgrades), and free-tier rate-limit guardrails (RPM/TPM/20 RPD awareness, 3-second cooldown, single-retry 503 resilience, and zero retries on 429).
- **Candid Financial Advisor Persona:** Interactive **Portfolio AI Insights** chat studio that evaluates portfolio strengths, exposes concentration and drawdown risks, and proactively suggests concrete strategic adjustments to consider — while enforcing a strict anti-hallucination rule whenever external facts are unavailable.
- **Multi-Source Live Market Enrichment Pipeline (`Yahoo Finance` + `Finnhub API`):** Parallel `ThreadPoolExecutor` fetcher with 12-hour per-ticker disk caching collecting analyst price targets, 30-day EPS revisions, 90-day EPS trends, upcoming earnings calendars, earnings surprises, broker upgrades/downgrades, and recent company news — rendered inside **Holdings** and injected live into AI conversations.
- **Privacy-First BYOK Security Architecture:** Zero API keys are ever hardcoded, committed, bundled in PyInstaller archives, or written into HTML exports. Users supply their own free Google AI Studio key (and optional Finnhub key) via local `.env` or per-user OS storage, and account identifiers are stripped from every AI prompt.
- **Polished Interactive UX:** Centered, enlarged navigation bar with live floating section-preview cards on hover, a redesigned **Holdings** workspace pairing exact currency amounts with `%` weights, and a clean animated writing indicator in the AI chat.

---

## Key Capabilities

| Area | What you get |
| --- | --- |
| **Portfolio AI Insights (Gemini API · BYOK)** | Interactive **AI Financial Advisor Chat** powered by **Google Gemini API** (`gemini-4-hydrogen`, `gemini-3.8-flash`, `gemma-4-31b-it`), 6 one-click starter prompts (English & Polski), animated writing avatar, Markdown responses, and free-tier quota guardrails. |
| **Holdings & Earnings Radar** | Exact-amount (`PLN`/`USD`/`EUR`) + `%` breakdown across open holdings, sectors, regions, and cash reserve; live **Yahoo Finance + Finnhub Earnings & Revisions Radar** (price target range bars, consensus, 30d EPS revisions, surprises, headlines); and ranked Company P&L ledger. |
| **Overview & Hero KPIs** | Tiered headline metrics (**Portfolio NAV**, **Profit / Loss**, **ROI**) paired with **Gross Contributions**, **MWR (XIRR)**, and **TWR** across combined PLN, USD, and EUR accounts. |
| **Risk & Quant Metrics** | Core risk highlights (**Max Drawdown**, **Sharpe**, **Annualized Volatility**, **Win Rate / Alpha**) upfront, with Sortino, Calmar, Profit Factor, Beta, VaR (95%), and Expectancy inside an expandable deep-dive drawer. |
| **Deposit Analytics** | Automatically separates external deposits and withdrawals from internal account transfers, with year/month/grouping filters, a monthly funding histogram, and a Top 10 deposit months leaderboard. |
| **Benchmarks & Returns** | Replays your exact external cash flows into S&P 500, NASDAQ-100, MSCI World, WIG20, or custom Yahoo Finance tickers, alongside a tiled monthly TWR heatmap. |
| **FX Attribution & Costs** | Isolates pure price return from FX impact across multi-currency accounts, tracks estimated 0.5% FX conversion costs, and summarizes dividends & interest. |
| **Polish PIT-38 Estimate** | `Decimal`-exact per-account FIFO lot matching, NBP Table A previous-business-day (`D-1`) FX conversion, foreign dividend withholding tax credit (capped at 19% per payment), year filters, and CSV export. |
| **Offline Indicator Guides** | Every metric card opens a concise definition popover and a full offline guide featuring typeset MathJax SVG equations, worked steps ending on your own portfolio figure, and reference bands. |

---

## Quick Start

### Option 1: Portable Desktop App (Windows & macOS)

1. Download the archive from the [Latest GitHub Release](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/releases/latest):
   - Windows: `XTBPortfolioAnalyzer-Windows.zip`
   - macOS: `XTBPortfolioAnalyzer-macOS.zip`
2. Extract the **entire** archive and keep the `_internal` folder beside the executable.
3. Run `XTBPortfolioAnalyzer.exe` (Windows) or `XTBPortfolioAnalyzer.app` (macOS), then drag and drop your XTB `.xlsx` / `.csv` exports onto the start screen (or pass `--demo` to inspect the offline example).

> On Windows, building locally with `build_windows.bat` also installs an **XTB Portfolio Tracker** shortcut directly on your Desktop. See [docs/USER_GUIDE.md](docs/USER_GUIDE.md) for full desktop and BYOK setup instructions.

### Option 2: CLI & Python Workflow (`uv`)

Install [uv](https://docs.astral.sh/uv/getting-started/installation/), then run the offline demo in under a minute:

```sh
git clone https://github.com/Oliwciu123/XTB_Portfolio_Tracker.git
cd XTB_Portfolio_Tracker
uv sync --locked
uv run xtb-analyzer --demo
```

Open `output/report.html` in any browser. No brokerage account, API key, or network connection is needed after setup.

- **Launch the desktop window from source:**
  ```sh
  uv run --extra desktop xtb-analyzer-desktop --demo
  ```
- **Analyze your own XTB exports** (keep personal files in `data/`, which is gitignored):
  ```sh
  uv run xtb-analyzer --data-dir data --currency pln
  ```
  *Yahoo Finance and NBP APIs provide market prices and FX rates; pass `--no-live` to skip current live quote fetches, or `--ai` to pre-seed an opening AI advisor review using your local `GOOGLE_API_KEY` (see [`.env.example`](.env.example)).*

---

## Visual Tour

### Portfolio AI Insights — AI Financial Advisor Chat (Google Gemini API · BYOK)
Distraction-free chat studio with 6 ready-to-click strategy & news prompts (English and Polski), an animated writing indicator, free-tier quota counter, and grounded advisor commentary backed by your portfolio metrics and live market radar.

![Portfolio AI Insights chat studio with starter prompts, candid financial advisor response, and BYOK controls](docs/images/ai-insights.png)

### Holdings — Portfolio Structure (Amounts & %) & Earnings / Revisions Radar
Every open holding, sector, geographic region, and cash reserve shown with **both exact currency amounts and `%` weights**, paired directly with the live **Yahoo Finance + Finnhub Earnings & Revisions Radar** (analyst target range bars, consensus ratings, 30-day EPS revisions, surprises, and headlines).

![Holdings tab showing Portfolio Structure with exact amounts and percentage weights](docs/images/report-holdings.png)

![Earnings & Revisions Radar inside Holdings with analyst target range bars, consensus ratings, and 30-day EPS revisions](docs/images/ai-radar.png)

### Exact Single-Card Chart Hover
Every chart renders one clean floating readout aligned directly to the plotted trading day and series values, suppressing cluttered overlapping Plotly tooltips.

![Exact single hover readout card on the Portfolio NAV chart](docs/images/hover-readout.png)

### Deposit Analytics
Isolates genuine external contributions from internal account transfers, with interactive year/month filters, granularity toggles, and a top-months summary.

![Deposit analytics with KPI highlights, monthly histogram, and top deposit months](docs/images/deposits.png)

### Polish PIT-38 Tax Summary
Focused tax overview highlighting total estimated PIT-38 liability, Section C capital gains/costs, foreign dividends & WHT credit, year selectors, and one-click CSV export.

![Polish PIT-38 estimate summary with year filters and CSV export](docs/images/pit38.png)

### Offline Typeset Indicator Guides
Click any metric's info button for an instant summary, or open its full offline guide with typeset formulas, worked calculations using your real figures, and benchmark bands.

![Offline Sharpe ratio indicator guide with typeset MathJax formula](docs/images/indicator-guide.png)

### Native Desktop Start Screen
Drag-and-drop multi-currency XTB export picker built into a bright, vibrant desktop window.

![Native desktop start screen with drag-and-drop XTB export loader](docs/images/desktop-start.png)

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

- **Daily Valuation (NAV):** Cash plus shares multiplied by unadjusted market price, converted into the chosen report currency (`PLN`, `USD`, or `EUR`).
- **Return & Risk Metrics:**
  - `ROI = (NAV + Withdrawals − Gross Contributions) / Gross Contributions`
  - **MWR (XIRR):** Solves `Σ CFᵢ / (1 + r)^(daysᵢ / 365.25) = 0` across external flows.
  - **Daily TWR:** `NAVₜ / (NAVₜ₋₁ + External Flowₜ) − 1`, chained geometrically for volatility, Sharpe, Sortino, Max Drawdown, Calmar, and historical 95% VaR (`r_f = 0%`).
- **AI & Enrichment Layer:** `ai_advisor.py` + `enrichment.py` orchestrate anonymized portfolio serialization, 12-hour cached parallel Yahoo Finance + Finnhub fetching, and quota-aware Google Gemini REST calls exposed over the PyWebView JS bridge.
- **PIT-38 Engine:** Exact `Decimal` arithmetic with per-account FIFO lot matching and official NBP Table A (`D-1`) exchange rates.

Full specifications and audit cases live in [docs/METHODOLOGY.md](docs/METHODOLOGY.md), [docs/AUDIT.md](docs/AUDIT.md), and [docs/USER_GUIDE.md](docs/USER_GUIDE.md).

```text
src/xtb_analyzer/   Parser, portfolio engine, PIT-38 calculator, AI advisor, market radar, HTML report & desktop shell
tests/              115+ unit, financial regression, AI/enrichment mock, and Playwright E2E UI tests
examples/           Deterministic fictional XTB exports and synthetic market data
scripts/            Demo data generator, screenshot automation, Windows shortcut installer
packaging/          PyInstaller spec and portable Windows/macOS release builder
docs/               Methodology, audit report, user guide, release notes, and screenshots
```

---

## Quality, Testing & Releases

```sh
uv run ruff format --check .
uv run ruff check .
uv run pytest
uv run xtb-analyzer --demo
```

- **CI Matrix:** GitHub Actions runs `ruff`, `pytest` (including Playwright E2E UI, hover-accuracy, and nav-preview checks), and `--demo` generation on **Ubuntu, Windows, and macOS** across Python 3.10 and 3.13.
- **Automated Releases:** Pushing a `v*` tag triggers [`.github/workflows/release.yml`](.github/workflows/release.yml), which builds, smoke-tests (`--check-install`), and publishes portable Windows and macOS ZIP archives alongside release notes.
- **Reproducible Demo Data:** Regenerate fictional fixtures deterministically with `scripts/generate_demo_data.py --seed 42 --end-date 2026-11-07`.

---

## Limitations & Disclaimer

- Daily TWR treats external flows as occurring at the start of the trading day; XIRR may not converge for degenerate cash-flow schedules.
- External market data from Yahoo Finance, Finnhub, or NBP can occasionally be delayed, revised, or missing for delisted tickers.
- Benchmark replays omit brokerage commissions, spreads, and dividend withholding taxes.
- The **PIT-38** and **Portfolio AI Insights** sections provide informational analysis only — not official tax or licensed personal investment advice.
- Portable desktop binaries are unsigned PyInstaller builds (Windows SmartScreen or macOS Gatekeeper may ask for confirmation on first launch).
- Supported report currencies are **PLN**, **USD**, and **EUR**.

---

## License

Released under the [MIT License](LICENSE).
