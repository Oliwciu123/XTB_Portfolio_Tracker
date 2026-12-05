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

## AI Portfolio Insights (optional, Bring Your Own Key)

The **AI Insights** tab generates a structured review of your portfolio's
composition, strengths, weaknesses, and allocation relative to Poland's broad
**WIG** index, plus an interactive Q&A box (English or Polish).

- **No shared API key is shipped** in the repository or packaged desktop builds.
- To enable live AI analysis for free, create a Google AI Studio key at
  `aistudio.google.com/apikey` (free tier supports **Gemini 4 Hydrogen**).
- Configure your key in either of two private ways:
  1. **Desktop UI:** open **AI Insights → API Key Settings**, paste your key,
     and click **Save Key** (stored locally in your user app-data directory,
     never written into HTML reports).
  2. **Environment / `.env`:** copy `.env.example` to `.env` (gitignored) and
     set `GOOGLE_API_KEY=...`.
- For CLI reports, pass `--ai` (`uv run xtb-analyzer --data-dir data --ai`) to
  embed the generated review text into `output/report.html` (your API key is
  never written to the file). In `--demo` mode, an offline structural preview is
  rendered with zero network calls.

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
