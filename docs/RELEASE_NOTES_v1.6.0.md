# XTB Portfolio Tracker v1.6.0

## Highlights

- **Redesigned Single-Column AI Portfolio Summary** — Replaced the cramped two-column layout in **AI Insights** with a focused, magazine-grade single-column reading flow:
  - Prominent **"Create your portfolio summary"** header with compact Model, Output Language (`English` / `Polski`), and discreet **API Keys** drawer.
  - Removed the unwanted **GPW / WIG** correlation and **Foreign currency share** cards so the analysis stays tightly centered on your actual holdings, risks, and catalysts.
  - **100% Pure Polish Localization** — Selecting **Polski** now translates every rendered section heading (*Podsumowanie wykonawcze*, *Struktura portfela*, *Mocne strony*, *Słabe strony i ryzyka*, *Wyniki, prognozy analityków i newsy*, *Na co zwrócić uwagę*) as well as all AI prose cleanly with zero English insertions.
  - **Exact Model Fidelity & Faster `gemini-4-hydrogen`** — Removed silent model downgrades to Flash-Lite. Transient `503` overload spikes retry your exact selected model with short backoff, and optimized `LOW` thinking + compact context deliver full `gemini-4-hydrogen` summaries in ~13 seconds.
- **Earnings & Revisions Radar (Yahoo Finance + Optional Finnhub)** — Automatically enriches open holdings (cached locally for 12 hours) with:
  - Analyst price targets (`Low — Current — Mean — High` visual range bar and upside/downside %)
  - Analyst consensus rating & coverage count
  - 30-day EPS forecast revisions (`+up / -down`) and 90-day EPS trend %
  - Upcoming earnings calendar dates, last reported earnings surprise % (`Beat` / `Miss`), recent analyst upgrades/downgrades, and recent company news headlines
  - Works free out-of-the-box with **Yahoo Finance**; adding an optional free **Finnhub** API key (`FINNHUB_API_KEY` or `api_key_finnhub`) unlocks US earnings surprises, enhanced consensus, and company news. All radar data flows directly into Gemini's context.
- **Interactive What-If Stress Test** — Real-time client-side scenario simulator running directly on your live holdings and multi-currency cash:
  - 5 one-click shock presets (*Market Correction −15%*, *Tech / AI Sell-off −30%*, *Severe Bear Market −35%*, *Strong PLN FX −10%*, and *Top Holding Crash −40%*) plus 5 live sliders (Global equities, Tech & growth extra, Top holding extra, USD/PLN %, EUR/PLN %).
  - Instant Projected NAV, Estimated P&L Impact, Most Affected Holding, full per-position impact breakdown table, and a one-click **"Ask AI to evaluate scenario"** button.
- **Honest, Markdown-Formatted Detailed Q&A** — Bottom chat panel for deep, specific portfolio questions with clean formatted bullets & bold headings and a strict anti-hallucination rule: if requested data is not present in your portfolio or live radar snapshot, the model explicitly tells you instead of guessing.

## Downloads

- **Windows (portable ZIP):** `XTBPortfolioAnalyzer-Windows.zip` — extract the whole folder (keeping `_internal` beside `XTBPortfolioAnalyzer.exe`) and launch.
- **macOS (portable ZIP):** `XTBPortfolioAnalyzer-macOS.zip` — extract and open `XTBPortfolioAnalyzer.app`.

*Financial definitions, FIFO PIT-38 calculations, and TWR/XIRR formulas are unchanged.*
