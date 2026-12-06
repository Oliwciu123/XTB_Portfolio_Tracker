# User guide

## Try the demo

Install uv and download or clone the project. From its root run:

```sh
uv sync
uv run xtb-analyzer --demo --open
```

All data is fictional. To open the same demo in a native desktop window:

```sh
uv run --extra desktop xtb-analyzer-desktop --demo
```

## Analyze an account

Export the full account history from xStation, including cash operations and all
funding before the first purchase. Keep complete PLN/USD/EUR accounts together
so internal transfers are recognized. Do not upload exports to GitHub.

Run `uv run --extra desktop xtb-analyzer-desktop`, then drop or choose the ZIP.
Generation shows progress; the report opens in the desktop window. Choose report
currency, inspect Overview, Benchmarks, Holdings and Costs, and use the benchmark
symbol field to download a supported Yahoo Finance instrument. The saved HTML
snapshot also opens in an ordinary browser; live controls need the desktop bridge.

For CLI usage, extract workbooks into `data/`, retaining currency labels in names:

```sh
uv run xtb-analyzer --data-dir data --output-dir output --currency pln --open
```

`--currency usd` and `--currency eur` are also supported. `--no-live` skips current
quotes; historical prices may still be downloaded. `--no-cache` disables disk cache.
If valuation fails, check history coverage, symbol mapping and the network message.

## Charts and tables

NAV and return charts have day/week/month/year ranges and PNG export. Click a
chart to enable wheel zoom, then click outside or press `Escape` to exit zoom
mode. Double-click outside the plot to restore the visible charts to their
default ranges for the current filters.
Headline metrics (Portfolio NAV, Profit / loss, and ROI) sit prominently at the
top of the Overview, while extended risk and trade ratios live in an expandable
drawer right beneath the primary risk highlights. The company P&L table shows a
concise preview with an expand/collapse toggle and row count while search and
filters cover every row. Chart hover uses one readout card aligned directly to
the plot canvas and exact trading date.
Each indicator button gives a short summary; **Learn more** opens that indicator's
guide in the same report, with the formula and a calculation from this portfolio.
In **PIT-38**, use the year selector to inspect Section C and dividend tax
summaries or export the full FIFO and dividend breakdown to CSV.
Report metadata, data-source notes and the non-advice disclaimer live in the
header **About** popover.

## Holdings & Earnings / Revisions Radar

The **Holdings** tab brings everything about your active stocks into one clean workspace:

1. **Portfolio structure & open holdings** — Displays both exact currency amounts
   (`PLN`, `USD`, or `EUR`) and `%` weights for every open position, sector,
   geographic region, and equity-vs-cash liquidity split, alongside concentration
   metrics (Top-3 weight, HHI, and effective holdings).
2. **Earnings & Revisions Radar** — Fetches per-holding analyst price targets
   (with a visual range bar and upside/downside %), analyst consensus, 30-day
   EPS revisions (`+up / −down`), 90-day EPS trend, upcoming earnings dates,
   recent analyst upgrades/downgrades, and recent company news headlines (cached
   locally for 12 hours and fed directly into **Portfolio AI Insights**).
   **Yahoo Finance** works free with no key; adding an optional free **Finnhub**
   API key enhances US earnings surprises, consensus, and news.
3. **Company Profit & Loss** — Ranked chart and searchable open/closed ledger.

## Portfolio AI Insights (optional BYOK · Google Gemini API)

The **Portfolio AI Insights** tab is a focused **AI Financial Advisor Chat**
powered directly by the **Google Gemini API** (default: **Gemini 4 Hydrogen**
free tier).

- **Candid advisor persona:** Highlights strengths, weaknesses, and risks openly
  and suggests concrete adjustments or rebalancing ideas worth considering,
  grounded strictly in your portfolio snapshot and live market radar.
- **Starter prompt cards:** Six ready-to-click questions in **English** or
  **Polski** (portfolio summary from news, latest news digest, strengths & ideas
  to consider, EPS revisions & price targets, concentration risk, and upcoming
  earnings).
- **Rate-limit friendly:** Keeps prompts compact, limits history to the last 4
  turns, tracks daily session requests (`0 / 20 today` on Hydrogen), enforces a
  3-second cooldown between messages, and never silently switches models.
- **No shared API keys are shipped** in the repository or packaged desktop builds.
  Create a free Google AI Studio key at `aistudio.google.com/apikey` (and
  optionally a free Finnhub key at `finnhub.io`), then configure them via
  **Portfolio AI Insights → API Keys** or a gitignored `.env` file
  (`GOOGLE_API_KEY=...`, optional `FINNHUB_API_KEY=...` / `api_key_finnhub=...`).
- For CLI reports, pass `--ai` (`uv run xtb-analyzer --data-dir data --ai`) to
  pre-populate an opening advisor review in `output/report.html` (your API keys
  are never written to the file). In `--demo` mode, an offline deterministic
  sample conversation renders with zero network calls.

## Share a Windows desktop build

On Windows, install uv, then run `build_windows.bat`. It builds a PyInstaller
application, writes `dist/XTBPortfolioAnalyzer-Windows.zip` with a SHA-256 checksum,
and creates or refreshes an **XTB Portfolio Tracker** shortcut (with the app icon)
on your Windows Desktop pointing at `dist\XTBPortfolioAnalyzer\XTBPortfolioAnalyzer.exe`.
You can also create or refresh the Desktop shortcut on its own from the repository root:

```powershell
uv run python scripts/create_desktop_shortcut.py --build-if-missing
```

Share `dist/XTBPortfolioAnalyzer-Windows.zip`, not your repository's `data/` or
`output/` directories. The builder includes application binaries and this guide,
not user histories, caches or local `.lnk` shortcuts.

The recipient extracts the entire ZIP and opens `XTBPortfolioAnalyzer.exe` inside
the application folder. Keep `_internal` beside the executable. Windows may ask
about an unsigned app; signed distribution is a roadmap item. Microsoft Edge
WebView2 must be available for the native report window. No Python installation
is needed for the packaged build. Market-data access still needs internet.

Starting the executable with `--demo` opens the bundled fictional example offline.

On macOS, extract `XTBPortfolioAnalyzer-macOS.zip` and open `XTBPortfolioAnalyzer.app`
(right-click and select **Open** on first launch, as the app bundle is unsigned). Native
webview rendering uses macOS WebKit; source runs via `uv` are also supported.

## Local files

Source runs use ignored `data/` for imports/cache and `output/` for reports.
Packaged runs use the operating system's per-user application-data directory.
Exports and reports contain financial information. Share only the synthetic
examples and screenshots included in the repository.
