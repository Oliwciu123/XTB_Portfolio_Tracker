# XTB Portfolio Tracker v1.4.0

## What's new

- **Modern obsidian UI & clearer hierarchy:** redesigned the report and desktop start screen with a dark carbon palette, tabular geometric sans typography, a sleek icon-based section dock, and a two-tier Overview hero that highlights **Portfolio NAV**, **Profit / loss**, and **ROI** upfront.
- **Inspectable detail drawers:** primary risk highlights (`Maximum drawdown`, `Sharpe ratio`, `Annualized volatility`, `Win rate`) stay immediately visible while extended risk and trade ratios open on demand in an expandable drawer.
- **Exact chart start-date & hover alignment:** fixed the custom hover readout coordinate offset relative to the plot canvas (removing the left/top margin shift across all charts), normalized UTC date matching so the hover card snaps to the exact first deposit date and trading day, and aligned the NAV chart domain tightly from the first deposit to the latest valuation date.
- **Streamlined Deposits & PIT-38 views:** removed the verbose **Deposit operations** table from Deposits and removed the **FIFO lot-matching ledger** and **Foreign dividends & withholding tax credit** tables from PIT-38, keeping all summary cards, year filters, Top 10 deposit months, and full PIT-38 CSV export intact.
- **Polished documentation & screenshots:** refreshed the README and regenerated crisp screenshots without stray text selections.

## Download & run

Download the portable ZIP for Windows or macOS, extract the entire archive (keeping `_internal` beside `XTBPortfolioAnalyzer.exe` on Windows), and launch the app. Add `--demo` to inspect the offline synthetic portfolio. Real portfolios require internet access for Yahoo Finance and NBP data; Windows requires Microsoft Edge WebView2.
