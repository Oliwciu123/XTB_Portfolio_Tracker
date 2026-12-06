# XTB Portfolio Tracker v2.0.0

## Major Release Highlights — AI Financial Advisor via API & Streamlined UX

- **Portfolio AI Insights (Google Gemini API · BYOK)** — Dedicated, distraction-free **AI Financial Advisor Chat Studio** powered by **Google Gemini API** (default: `gemini-4-hydrogen` free tier, plus `gemini-3.8-flash`, `gemini-3.5-flash-lite`, and `gemma-4-31b-it`):
  - **Candid Financial Advisor Persona:** Evaluates strengths, weaknesses, and hidden risks openly and proactively suggests concrete strategic adjustments and rebalancing ideas to consider, grounded strictly in your portfolio numbers and live market radar.
  - **6 One-Click Starter Prompts (English & Polski):** Portfolio summary from latest news, company news & analyst digest, strengths/weaknesses & concrete ideas, 30-day EPS revisions & price targets, concentration & downside risk audit, and upcoming earnings watchlist.
  - **Animated Writing Indicator:** Friendly custom SVG advisor character with an animated writing pen and live typing dots while Gemini prepares your response.
  - **Free-Tier Quota Guardrails:** Built-in RPM/TPM/RPD protection — compact JSON context serialization, 4-turn history window, 3-second cooldown guard, max 1 retry on transient `503` (zero retries on `429`), exact-model fidelity (never silently downgrades), and a local daily request counter (`0 / 20 today` on Hydrogen).
  - **Zero-Secret BYOK Security:** No API keys are ever hardcoded, committed, or written into HTML reports or release archives.
- **Centered, Enlarged Interactive Navigation Bar** — Prominent centered navigation dock with enlarged tactile tab buttons and live floating hover preview cards showing exactly what lives inside each section before you click.
- **Redesigned Holdings Workspace (Amounts + % & Market Radar)** — Replaced the static Asset Allocation pie/bar charts with a crisp, scannable **Portfolio Structure & Open Holdings** panel showing **both exact currency amounts (`PLN`/`USD`/`EUR`) and `%` weights** across individual holdings, sectors, regions, and cash vs. equities. Moved the live **Yahoo Finance + Finnhub Earnings & Revisions Radar** directly into **Holdings**, right next to your open positions and Company P&L ledger.
- **Simplified, High-Focus Interface** — Removed the What-If Stress Test simulator to keep every tab razor-sharp and clutter-free.

## Downloads

- **Windows (portable ZIP):** `XTBPortfolioAnalyzer-Windows.zip` — extract the whole folder (keeping `_internal` beside `XTBPortfolioAnalyzer.exe`) and launch.
- **macOS (portable ZIP):** `XTBPortfolioAnalyzer-macOS.zip` — extract and open `XTBPortfolioAnalyzer.app`.

*Financial accounting definitions, FIFO PIT-38 tax calculations, and TWR/XIRR formulas are unchanged.*
