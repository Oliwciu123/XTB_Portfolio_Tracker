# XTB Portfolio Tracker v1.5.0

## Highlights

- **Vibrant Light Theme & Expanded Color Palette** — Redesigned the entire report dashboard, all 8 Plotly charts, hover readout cards, offline MathJax indicator guides, and the native desktop start screen into a bright, crisp light fintech theme with a richer multi-hue palette (indigo, emerald, sky, amber, teal, rose, and violet-magenta) and color-coded navigation tabs.
- **AI Portfolio Insights (BYOK · Google Gemini 4 Hydrogen)** — Added a dedicated **AI Insights** tab that generates structured commentary on your anonymized portfolio metrics:
  - Executive summary, portfolio archetype, and risk profile label
  - Portfolio structure breakdown (Top-1 / Top-3 / Top-5 concentration, HHI, effective holdings, sector & currency mix)
  - Key strengths and risk blind spots grounded in your real portfolio figures
  - Dedicated allocation comparison against Poland's broad **WIG** index (GPW equity overlap, PLN vs. foreign FX tilt, and sector divergence)
  - Interactive Q&A chat bar supporting English and Polish follow-up questions with quick-prompt chips
- **GitHub-Safe Bring Your Own Key (BYOK) Security** — No API key is hardcoded, committed, or written into generated HTML reports. Users can supply their own free Google AI Studio key via `.env` (see `.env.example`), environment variables (`GOOGLE_API_KEY` / `GEMINI_API_KEY`), or the built-in **API Key Settings** drawer (stored locally on the user's computer in desktop mode, or session-only memory in standalone HTML).
- **Automatic Free-Tier Model Resilience** — Defaults to `gemini-4-hydrogen` with selector support for `gemini-3.8-flash`, `gemini-3.5-flash-lite`, and `gemma-4-31b-it`, automatically falling back on transient `503` overload responses.
- **CLI `--ai` Flag** — Run `uv run xtb-analyzer --data-dir data --ai` to pre-generate the AI portfolio review into a standalone HTML snapshot (embedding only the generated analysis text, never your API key).

## Downloads

- **Windows (portable ZIP):** `XTBPortfolioAnalyzer-Windows.zip` — extract the whole folder (keeping `_internal` beside `XTBPortfolioAnalyzer.exe`) and launch.
- **macOS (portable ZIP):** `XTBPortfolioAnalyzer-macOS.zip` — extract and open `XTBPortfolioAnalyzer.app`.

*Financial definitions, FIFO PIT-38 calculations, and TWR/XIRR formulas are unchanged.*
