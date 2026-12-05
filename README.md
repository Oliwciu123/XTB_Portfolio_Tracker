# XTB Portfolio Tracker

[![CI](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/Oliwciu123/XTB_Portfolio_Tracker?color=10b981&label=Release)](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/releases/latest)
[![Python](https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Platforms](https://img.shields.io/badge/Platforms-Windows%20%7C%20macOS%20%7C%20Linux-6366f1)](#quick-start)
[![License: MIT](https://img.shields.io/badge/License-MIT-22c55e.svg)](LICENSE)

**Local-first portfolio analytics, FX attribution, benchmark replay, and Polish PIT-38 tax estimation for XTB account exports.**

Turn one or more XTB Excel/CSV exports into a fast, interactive, self-contained HTML dashboard — via the standalone desktop app or Python CLI — with zero cloud uploads, no server, and no database.

> **Portable desktop downloads (no Python required):**
> [Download for Windows (`XTBPortfolioAnalyzer-Windows.zip`)](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/releases/latest/download/XTBPortfolioAnalyzer-Windows.zip) ·
> [Download for macOS (`XTBPortfolioAnalyzer-macOS.zip`)](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/releases/latest/download/XTBPortfolioAnalyzer-macOS.zip) ·
> [Release Notes (v1.6.0)](docs/RELEASE_NOTES_v1.6.0.md)

![Portfolio overview: vibrant light theme, hero KPIs, deposit-aware NAV curve, and color-coded navigation](docs/images/dashboard.png)

*All screenshots use the deterministic seeded demo (**January 2021 – November 2026**, 15 instruments, 284 cash operations). Every account, trade, quote, and FX path is fictional and includes drawdowns and losses.*

---

## Key Capabilities

| Area | What you get |
| --- | --- |
| **Overview & Hero KPIs** | Tiered executive headline metrics (**Portfolio NAV**, **Profit / Loss**, **ROI**) paired with **Gross Contributions**, **MWR (XIRR)**, and **TWR** across combined PLN, USD, and EUR accounts. |
| **Risk & Quant Metrics** | Core risk highlights (**Max Drawdown**, **Sharpe**, **Annualized Volatility**, **Win Rate / Alpha**) upfront, with Sortino, Calmar, Profit Factor, Beta, VaR (95%), and Expectancy organized inside an expandable deep-dive drawer. |
| **Deposit Analytics** | Automatically separates external deposits and withdrawals from internal transfers between your own accounts, with year/month/grouping filters, a monthly funding histogram, and a Top 10 deposit months leaderboard. |
| **Benchmarks & Returns** | Replays your exact external cash flows into S&P 500, NASDAQ-100, MSCI World, WIG20, or custom Yahoo Finance tickers, alongside a tiled monthly TWR heatmap. |
| **Holdings & FX Attribution** | Instrument, currency, and sector allocation donuts, company P&L breakdown, filterable holdings ledger, and a clean split between pure price return and FX impact. |
| **Polish PIT-38 Estimate** | `Decimal`-exact per-account FIFO lot matching, NBP Table A previous-business-day (`D-1`) FX conversion, foreign dividend withholding tax credit (capped at 19% per payment), year filters, and CSV export. |
| **AI Insights & Market Radar (BYOK)** | Optional **Gemini 4 Hydrogen** single-column portfolio summary (English or pure Polish), **Yahoo Finance + Finnhub Earnings & Revisions Radar** (price targets, 30d EPS revisions, surprises, news), **What-If Stress Test**, and honest data-grounded Q&A using your own private API keys. |
| **Offline Indicator Guides** | Every metric card opens a concise definition popover and a full offline guide featuring typeset MathJax SVG equations, worked steps ending on your own portfolio figure, and reference interpretation bands. |
| **100% Local & Single-File** | Plotly.js and MathJax SVG fonts are embedded directly inside one standalone `report.html` file — no external CDN requests, no telemetry, and full offline readability. |

---

## Quick Start

### Option 1: Portable Desktop App (Windows & macOS)

1. Download the archive from the [Latest GitHub Release](https://github.com/Oliwciu123/XTB_Portfolio_Tracker/releases/latest):
   - Windows: `XTBPortfolioAnalyzer-Windows.zip`
   - macOS: `XTBPortfolioAnalyzer-macOS.zip`
2. Extract the **entire** archive and keep the `_internal` folder beside the executable.
3. Run `XTBPortfolioAnalyzer.exe` (Windows) or `XTBPortfolioAnalyzer.app` (macOS), then drag and drop your XTB `.xlsx` / `.csv` exports onto the start screen (or pass `--demo` to inspect the offline example).

> On Windows, building locally with `build_windows.bat` also installs an **XTB Portfolio Tracker** shortcut directly on your Desktop. See [docs/USER_GUIDE.md](docs/USER_GUIDE.md) for full desktop instructions.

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
  *Yahoo Finance and NBP APIs are used for market prices and FX rates; pass `--no-live` to skip current live quote fetches only, or `--ai` to include an AI portfolio review using your local `GOOGLE_API_KEY` (see [`.env.example`](.env.example)).*

---

## Visual Tour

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

### AI Portfolio Summary, Earnings Radar & What-If Stress Test (BYOK)
One-click single-column portfolio brief powered by **Gemini 4 Hydrogen** (English or pure Polish), enriched with a live **Earnings & Revisions Radar** (Yahoo Finance analyst targets, 30-day EPS revisions, upcoming earnings, plus optional Finnhub surprises & company news), an interactive **What-If Stress Test** simulator, and honest data-grounded Q&A. No API keys are bundled — connect your own free keys in **API Keys** or `.env`.

![AI Portfolio Summary in clean single-column editorial layout](docs/images/ai-insights.png)

![Earnings & Revisions Radar with analyst price target range bars, consensus ratings, and 30-day EPS revisions](docs/images/ai-radar.png)

![Interactive What-If Stress Test with shock presets, live sliders, and per-position impact breakdown](docs/images/ai-stress.png)

### Native Desktop Start Screen
Drag-and-drop multi-currency XTB export picker built into a bright, vibrant desktop window.

![Native desktop start screen with drag-and-drop XTB export loader](docs/images/desktop-start.png)

<details>
<summary><strong>Explore more views (Benchmarks, Risk Drawer, Monthly Heatmap, FX Attribution, Holdings & Metric Popover)</strong></summary>

#### Benchmarks & Cash-Flow Replay
![Returns and benchmark comparison](docs/images/returns-benchmarks.png)

#### Risk Profile & Expandable Detailed Metrics
![Risk metrics and drawdown curve](docs/images/report-risk.png)

#### Monthly TWR Heatmap
![Monthly TWR heatmap](docs/images/monthly-pnl.png)

#### Investment vs. FX Attribution
![Investment and FX attribution table](docs/images/fx-attribution.png)

#### Holdings, Allocation & Company P&L
![Holdings overview and allocation charts](docs/images/report-holdings.png)

#### Quick Metric Popover
![Quick metric definition popover](docs/images/indicator-popover.png)

</details>

---

## Methodology & Architecture

All financial formulas are transparent, documented, and locked down by regression tests:

- **Daily Valuation (NAV):** Cash plus shares multiplied by unadjusted market price, converted into the chosen report currency (`PLN`, `USD`, or `EUR`).
- **Return Metrics:**
  - `ROI = (NAV + Withdrawals − Gross Contributions) / Gross Contributions`
  - **MWR (XIRR):** Solves `Σ CFᵢ / (1 + r)^(daysᵢ / 365.25) = 0` across external flows.
  - **Daily TWR:** `NAVₜ / (NAVₜ₋₁ + External Flowₜ) − 1`, chained geometrically for volatility, Sharpe, Sortino, Max Drawdown, Calmar, and historical 95% VaR (`r_f = 0%`).
- **Benchmarks & FX Attribution:** Benchmarks replay your identical external cash flows; FX attribution isolates underlying asset price moves from exchange-rate effects.
- **PIT-38 Engine:** Exact `Decimal` arithmetic with per-account FIFO lot matching and official NBP Table A (`D-1`) exchange rates.

Full specifications and audit cases live in [docs/METHODOLOGY.md](docs/METHODOLOGY.md), [docs/AUDIT.md](docs/AUDIT.md), and [docs/USER_GUIDE.md](docs/USER_GUIDE.md).

```text
src/xtb_analyzer/   Parser, portfolio engine, PIT-38 calculator, HTML report builder, desktop shell
tests/              Unit tests, financial regression suite, and Playwright UI verification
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

- **CI Matrix:** GitHub Actions runs `ruff`, `pytest` (including Playwright UI & hover-accuracy checks), and `--demo` generation on **Ubuntu, Windows, and macOS** across Python 3.10 and 3.13, plus automated screenshot rendering.
- **Automated Releases:** Pushing a `v*` tag triggers [`.github/workflows/release.yml`](.github/workflows/release.yml), which builds, smoke-tests (`--check-install`), and publishes portable Windows and macOS ZIP archives alongside release notes.
- **Reproducible Demo Data:** Regenerate fictional fixtures deterministically with `scripts/generate_demo_data.py --seed 42 --end-date 2026-11-07`.

---

## Limitations & Disclaimer

- Daily TWR treats external flows as occurring at the start of the trading day; XIRR may not converge for degenerate cash-flow schedules.
- External market data from Yahoo Finance or NBP can occasionally be delayed, revised, or missing for delisted tickers.
- Benchmark replays omit brokerage commissions, spreads, and dividend withholding taxes.
- The **PIT-38 section is an informational estimate**, not official tax advice or a substitute for XTB's PIT-8C and your own verification.
- Portable desktop binaries are unsigned PyInstaller builds (Windows SmartScreen or macOS Gatekeeper may ask for confirmation on first launch).
- Supported report currencies are **PLN**, **USD**, and **EUR**.

---

## License

Released under the [MIT License](LICENSE).
