# Stock Portfolio Tracker v2.1.0

A complete rebrand to **Stock Portfolio Tracker** alongside a comprehensive UI decluttering pass: compact circular tab hover previews, a concrete, distraction-free **Holdings** allocation view, color-framed controls and color-coded responses in **Portfolio AI Insights**, and whole-app deduplication across every tab.

## Highlights

- **Rebranded Everywhere to Stock Portfolio Tracker:**
  - Renamed the Python package (`stock_portfolio_tracker`), CLI entrypoints (`stock-portfolio-tracker`, `stock-portfolio-tracker-desktop`), PyInstaller builds (`StockPortfolioTracker.exe` / `StockPortfolioTracker.app`), portable archives (`StockPortfolioTracker-Windows.zip` / `StockPortfolioTracker-macOS.zip`), Desktop shortcut (`Stock Portfolio Tracker.lnk`), and report/window headers.
  - Seamlessly migrates existing user-local `ai_config.json` from the previous per-user folder and cleans up legacy Desktop shortcuts automatically.
  - Clearly documents that the ingestion layer is currently configured for **XTB** exports while remaining modular for additional brokers.
- **Compact Circular Navigation Hover Previews:**
  - Hovering over any top navigation tab now reveals a compact circular medallion (`border-radius: 50%`) with the tab icon, headline count/tag, and a 2-line keyword hint instead of a verbose 3-bullet tooltip card.
- **Streamlined, Concrete Holdings Tab:**
  - Removed noisy or obscure metrics (`HHI`, `eff. holdings`, `Top-3 concentration`, duplicate Total NAV, duplicate Equities/Cash bar, and redundant per-row sector/currency/P&L tags).
  - Keeps two clean headline cards (**Invested equities** and **Cash reserve**), crisp `Amount · %` rows for Open Holdings, Sectors, and Regions, the live **Earnings & Revisions Radar**, and **Company P&L**.
- **Colorful, Minimal-Text Portfolio AI Insights:**
  - Removed the inaccurate client-side `0 / 20` quota pill and stripped verbose subtitles and starter-card descriptions.
  - Framed `Model`, `Language`, `New chat`, and `API Keys` in distinct color-bordered controls and transformed the 6 starter prompts into compact colorful tiles.
  - Upgraded AI assistant output with a top gradient accent bar and automatically color-coded section blocks (*Diagnosis*, *Strengths*, *Risks*, *Ideas*, *News*) in both English and Polish.
- **Whole-App Deduplication:**
  - Removed redundant helper subtitles from KPI and risk cards (every metric retains its `(i)` indicator guide) and removed the duplicate `Total gain` card from **FX, costs & income** (leaving the clean 2-card split: **Investment gain** + **FX gain**).

## Portable Downloads

- **Windows (`StockPortfolioTracker-Windows.zip`):** Extract the full archive (keeping `_internal` beside `StockPortfolioTracker.exe`) and launch `StockPortfolioTracker.exe`.
- **macOS (`StockPortfolioTracker-macOS.zip`):** Extract the archive and open `StockPortfolioTracker.app` (right-click → *Open* on first launch, as the app bundle is unsigned).
- **Offline synthetic demo:** Run `StockPortfolioTracker.exe --demo` (or `uv run stock-portfolio-tracker --demo`).
