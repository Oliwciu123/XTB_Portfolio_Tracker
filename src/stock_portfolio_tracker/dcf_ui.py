"""Dual-Model Simple DCF Intrinsic Value Workbench (Gemini 4 Neon XHigh vs Claude Opus 5.5 High).

Visual hierarchy optimized for maximum clarity:
1. Topbar + Company selector chips (logos/tickers + "+ Add") + Centered active company banner + saved date pill.
2. 4 Ultra-clean Hero KPI cards (Intrinsic Value, Upside vs Market, WACC, Enterprise Value).
3. Dual-Model AI Research Comparison:
   - Visual "Football Field" Valuation Range Chart (Current Price vs Neon XHigh & Opus 5.5 Bear/Neutral/Bull).
   - Today's Data Discrepancies panel for human verification (1-click pick Neon / Opus / Yahoo value).
   - 2 Side-by-Side Independent Model Columns (Neon XHigh vs Opus 5.5 High):
     * 3 argued scenarios (Bearish / Neutral / Bullish) with FREE-CHOICE Terminal Year (3..15y) & historical rationale.
     * Compact 3x3 Sensitivity Matrix (WACC +/- 1% vs Terminal g +/- 0.5%) per model + verified sources.
4. Clean 2-Section Interactive Calculator:
   - Section 1 ("Today's Data"): Price, Market Cap, Debt, Cash, Current EBIT, Effective Tax, Beta, Rf, Damodaran ERP,
     Credit Rating -> Spread -> Kd, and live WACC/NOPAT chips.
   - Section 2 ("Forecasts"): Free Terminal Year input (3..15y), Y1/Y2/Y3..N EBIT growth, Reinvestment % NOPAT,
     Terminal g %, live FCFF conversion bar, and live 3x3 Sensitivity Matrix.
5. 5-step Valuation Bridge (EV -> Equity -> Share Price) + Step-by-step FCFF Table (Years 1..N + Terminal).
"""

from __future__ import annotations

import html as html_lib
from typing import Any

from stock_portfolio_tracker.i18n import normalize_language

DCF_CSS = """
/* Intrinsic Value (Dual-Model Simple DCF Workbench) */
.nav-pill-tag.is-dcf { background: #cffafe; color: #0e7490; }

.dcf-studio-panel {
  background:
    radial-gradient(ellipse 62% 45% at 0% 0%, rgba(8, 145, 178, 0.08) 0%, transparent 56%),
    radial-gradient(ellipse 56% 40% at 100% 0%, rgba(79, 70, 229, 0.07) 0%, transparent 54%),
    #ffffff;
  border-color: rgba(8, 145, 178, 0.22);
}
.dcf-topbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 14px;
  padding-bottom: 12px;
  margin-bottom: 12px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.08);
}
.dcf-topbar-left, .dcf-topbar-right {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.dcf-badge {
  display: inline-flex;
  align-items: center;
  padding: 5px 12px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 800;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: #ffffff;
  background: linear-gradient(135deg, #0891b2 0%, #4f46e5 100%);
  box-shadow: 0 6px 14px -6px rgba(8, 145, 178, 0.55);
}
.dcf-ai-btn {
  appearance: none;
  border: none;
  background: linear-gradient(135deg, #4f46e5 0%, #7c3aed 55%, #db2777 100%);
  color: #ffffff;
  border-radius: 10px;
  padding: 8px 15px;
  font-size: 12.5px;
  font-weight: 750;
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
  box-shadow: 0 8px 18px -8px rgba(124, 58, 237, 0.6);
  transition: transform 0.14s ease, filter 0.14s ease;
}
.dcf-ai-btn:hover:not(:disabled) { transform: translateY(-1px); filter: brightness(1.06); }
.dcf-ai-btn:disabled { opacity: 0.65; cursor: wait; }

.dcf-status-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  margin-bottom: 12px;
  font-size: 12px;
  min-height: 4px;
}
.dcf-pill-info {
  background: #e0f2fe;
  color: #0369a1;
  border: 1px solid #bae6fd;
  padding: 4px 11px;
  border-radius: 999px;
  font-weight: 700;
}
.dcf-pill-warn {
  background: #fef3c7;
  color: #92400e;
  border: 1px solid #fde68a;
  padding: 4px 11px;
  border-radius: 999px;
  font-weight: 650;
}
.dcf-pill-err {
  background: #ffe4e6;
  color: #be123c;
  border: 1px solid #fecdd3;
  padding: 4px 11px;
  border-radius: 999px;
  font-weight: 700;
}

/* 4 Ultra-Clean Hero KPI Cards (label + value only) */
.dcf-hero-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}
.dcf-hero-card {
  position: relative;
  overflow: hidden;
  border-radius: 15px;
  padding: 16px 18px;
  background: #ffffff;
  border: 1.5px solid var(--border);
  box-shadow: 0 10px 24px -18px rgba(15, 23, 42, 0.25);
  display: flex;
  flex-direction: column;
  gap: 6px;
}
.dcf-hero-card::before {
  content: "";
  position: absolute;
  top: 0; left: 0; right: 0;
  height: 3.5px;
  background: var(--dh-accent, linear-gradient(90deg, #0891b2, #4f46e5));
}
.dcf-hero-card.is-iv { --dh-accent: linear-gradient(90deg, #059669, #0891b2); border-color: rgba(5, 150, 105, 0.26); }
.dcf-hero-card.is-upside-pos { --dh-accent: linear-gradient(90deg, #059669, #10b981); border-color: rgba(5, 150, 105, 0.28); }
.dcf-hero-card.is-upside-neg { --dh-accent: linear-gradient(90deg, #e11d48, #f43f5e); border-color: rgba(225, 29, 72, 0.26); }
.dcf-hero-card.is-wacc { --dh-accent: linear-gradient(90deg, #4f46e5, #7c3aed); border-color: rgba(79, 70, 229, 0.24); }
.dcf-hero-card.is-ev { --dh-accent: linear-gradient(90deg, #0284c7, #0891b2); border-color: rgba(2, 132, 199, 0.24); }

.dcf-hero-lbl {
  font-size: 11px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: #64748b;
}
.dcf-hero-val {
  font-size: clamp(22px, 2vw, 27px);
  font-weight: 800;
  letter-spacing: -0.025em;
  color: #0f172a;
  line-height: 1.15;
}
.dcf-hero-val.is-pos { color: #059669; }
.dcf-hero-val.is-neg { color: #e11d48; }

/* Visual Football Field Valuation Range */
.dcf-ff-card {
  border-radius: 16px;
  padding: 15px 18px 16px;
  margin-bottom: 14px;
  background: #ffffff;
  border: 1.5px solid rgba(79, 70, 229, 0.16);
}
.dcf-ff-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 12px;
}
.dcf-ff-head h3 { margin: 0; font-size: 14.5px; font-weight: 800; color: #0f172a; }
.dcf-ff-legend {
  display: inline-flex;
  align-items: center;
  gap: 12px;
  font-size: 11.5px;
  font-weight: 700;
  color: #475569;
}
.dcf-ff-rows { display: flex; flex-direction: column; gap: 12px; }
.dcf-ff-row {
  display: grid;
  grid-template-columns: 185px minmax(0, 1fr) 150px;
  align-items: center;
  gap: 12px;
}
.dcf-ff-model-lbl { font-size: 12.2px; font-weight: 800; color: #0f172a; }
.dcf-ff-track {
  position: relative;
  height: 26px;
  border-radius: 999px;
  background: #f1f5f9;
  border: 1px solid rgba(15, 23, 42, 0.08);
}
.dcf-ff-bar {
  position: absolute;
  top: 4px;
  bottom: 4px;
  border-radius: 999px;
  opacity: 0.92;
}
.dcf-ff-bar.is-neon { background: linear-gradient(90deg, #0284c7, #4f46e5); }
.dcf-ff-bar.is-opus { background: linear-gradient(90deg, #9333ea, #db2777); }
.dcf-ff-dot {
  position: absolute;
  top: 50%;
  width: 12px;
  height: 12px;
  border-radius: 50%;
  background: #ffffff;
  border: 3px solid #0f172a;
  transform: translate(-50%, -50%);
  z-index: 2;
}
.dcf-ff-price-line {
  position: absolute;
  top: -4px;
  bottom: -4px;
  width: 2px;
  background: #0f172a;
  z-index: 3;
}
.dcf-ff-range-txt {
  font-size: 11.6px;
  font-weight: 750;
  color: #334155;
  text-align: right;
  white-space: nowrap;
}

/* Today's Data Discrepancies Box */
.dcf-diff-panel {
  border-radius: 15px;
  padding: 13px 16px;
  margin-bottom: 14px;
  background: linear-gradient(155deg, #fffbeb 0%, #ffffff 72%, #fff1f2 100%);
  border: 1.5px solid #fcd34d;
}
.dcf-diff-panel.is-agreed {
  background: linear-gradient(155deg, #ecfdf5 0%, #ffffff 78%);
  border-color: #6ee7b7;
  padding: 10px 15px;
}
.dcf-diff-title {
  margin: 0 0 10px;
  font-size: 13.6px;
  font-weight: 800;
  color: #92400e;
}
.dcf-diff-panel.is-agreed .dcf-diff-title { margin: 0; color: #065f46; }
.dcf-diff-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(290px, 1fr));
  gap: 10px;
}
.dcf-diff-card {
  background: #ffffff;
  border: 1px solid rgba(217, 119, 6, 0.28);
  border-radius: 12px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.dcf-diff-field { font-size: 12.6px; font-weight: 800; color: #0f172a; }
.dcf-diff-picks {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.dcf-diff-btn {
  appearance: none;
  border: 1px solid rgba(15, 23, 42, 0.14);
  background: #f8fafc;
  color: #1e293b;
  border-radius: 8px;
  padding: 4px 9px;
  font-size: 11.4px;
  font-weight: 750;
  font-family: inherit;
  cursor: pointer;
  transition: all 0.13s ease;
}
.dcf-diff-btn.is-neon { border-color: #7dd3fc; background: #e0f2fe; color: #0369a1; }
.dcf-diff-btn.is-opus { border-color: #c4b5fd; background: #ede9fe; color: #5b21b6; }
.dcf-diff-btn.is-yahoo { border-color: #cbd5e1; background: #f1f5f9; color: #334155; }
.dcf-diff-btn:hover { filter: brightness(0.96); transform: translateY(-1px); }
.dcf-diff-btn.active { box-shadow: 0 0 0 2px #059669; }

/* 2 Side-by-Side Independent Model Comparison Columns */
.dcf-models-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  margin-bottom: 16px;
  align-items: stretch;
}
.dcf-model-col {
  border-radius: 16px;
  padding: 15px 16px;
  background: #f8fafd;
  border: 1.5px solid var(--dm-border, #c7d2fe);
  display: flex;
  flex-direction: column;
  gap: 11px;
}
.dcf-model-col.is-neon { --dm-border: #7dd3fc; --dm-head-bg: #e0f2fe; --dm-head-fg: #0369a1; }
.dcf-model-col.is-opus { --dm-border: #d8b4fe; --dm-head-bg: #f3e8ff; --dm-head-fg: #6b21a8; }

.dcf-model-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-bottom: 9px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.08);
}
.dcf-model-title {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  font-size: 14px;
  font-weight: 850;
  color: var(--dm-head-fg);
}
.dcf-model-wacc {
  font-size: 11.4px;
  font-weight: 800;
  padding: 3px 9px;
  border-radius: 999px;
  background: var(--dm-head-bg);
  color: var(--dm-head-fg);
}
.dcf-model-load-btn {
  appearance: none;
  border: 1px solid var(--dm-border);
  background: #ffffff;
  color: var(--dm-head-fg);
  border-radius: 8px;
  padding: 4px 10px;
  font-size: 11.2px;
  font-weight: 750;
  font-family: inherit;
  cursor: pointer;
}
.dcf-model-load-btn:hover { background: var(--dm-head-bg); }

.dcf-model-scenarios {
  display: flex;
  flex-direction: column;
  gap: 9px;
}
.dcf-sc-card {
  display: flex;
  flex-direction: column;
  gap: 7px;
  padding: 11px 13px;
  border-radius: 13px;
  background: #ffffff;
  border: 1.5px solid var(--sc-b, #e2e8f0);
}
.dcf-sc-card.is-bear { --sc-b: #fecdd3; --sc-bg: #ffe4e6; --sc-fg: #9f1239; }
.dcf-sc-card.is-neutral { --sc-b: #c7d2fe; --sc-bg: #e0e7ff; --sc-fg: #3730a3; }
.dcf-sc-card.is-bull { --sc-b: #a7f3d0; --sc-bg: #d1fae5; --sc-fg: #065f46; }

.dcf-sc-top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.dcf-sc-left {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  flex-wrap: wrap;
}
.dcf-sc-pill {
  font-size: 10.8px;
  font-weight: 850;
  padding: 2px 9px;
  border-radius: 999px;
  background: var(--sc-bg);
  color: var(--sc-fg);
  text-transform: uppercase;
  letter-spacing: 0.03em;
}
.dcf-sc-iv {
  font-size: 16px;
  font-weight: 850;
  color: #0f172a;
}
.dcf-sc-up {
  font-size: 12px;
  font-weight: 800;
}
.dcf-sc-up.is-pos { color: #059669; }
.dcf-sc-up.is-neg { color: #e11d48; }
.dcf-sc-apply {
  appearance: none;
  border: 1px solid var(--sc-b);
  background: var(--sc-bg);
  color: var(--sc-fg);
  border-radius: 8px;
  padding: 3px 10px;
  font-size: 11.2px;
  font-weight: 750;
  font-family: inherit;
  cursor: pointer;
}
.dcf-sc-apply:hover { filter: brightness(0.95); }

.dcf-sc-metrics {
  display: flex;
  flex-wrap: wrap;
  gap: 5px;
}
.dcf-sc-chip {
  font-size: 11px;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 7px;
  background: #f1f5f9;
  color: #334155;
}
.dcf-sc-chip.is-term {
  background: var(--sc-bg);
  color: var(--sc-fg);
  font-weight: 800;
}
.dcf-sc-arg {
  font-size: 11.8px;
  line-height: 1.44;
  color: #334155;
  padding-left: 9px;
  border-left: 2.5px solid var(--sc-b);
  display: flex;
  flex-direction: column;
  gap: 3px;
}
.dcf-sc-arg strong { color: #0f172a; font-weight: 750; }

/* Compact 3x3 Sensitivity Table */
.dcf-sens-box {
  background: #ffffff;
  border: 1px solid var(--border);
  border-radius: 12px;
  padding: 10px 11px;
}
.dcf-sens-title {
  font-size: 11px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: #64748b;
  margin-bottom: 7px;
}
.dcf-sens-table {
  width: 100%;
  border-collapse: separate;
  border-spacing: 4px;
  font-size: 11.4px;
  text-align: center;
}
.dcf-sens-table th {
  padding: 4px 6px;
  border-radius: 6px;
  background: #f1f5f9;
  color: #475569;
  font-weight: 800;
  font-size: 10.6px;
}
.dcf-sens-cell {
  padding: 6px 5px;
  border-radius: 7px;
  font-weight: 800;
  line-height: 1.25;
}
.dcf-sens-cell span { display: block; font-size: 10.2px; font-weight: 700; opacity: 0.88; }
.dcf-sens-cell.is-strong-pos { background: #a7f3d0; color: #065f46; }
.dcf-sens-cell.is-pos { background: #ecfdf5; color: #047857; }
.dcf-sens-cell.is-flat { background: #f1f5f9; color: #334155; }
.dcf-sens-cell.is-neg { background: #fff1f2; color: #be123c; }
.dcf-sens-cell.is-strong-neg { background: #fecdd3; color: #9f1239; }
.dcf-sens-cell.is-center { box-shadow: inset 0 0 0 2px #4f46e5; }

/* 2-Section Interactive Calculator Grid: Today's Data | Forecasts */
.dcf-two-col {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
  gap: 16px;
  margin-bottom: 16px;
  align-items: stretch;
}
.dcf-card {
  border-radius: 16px;
  padding: 17px 19px;
  background: #f8fafd;
  border: 1.5px solid var(--dc-border, var(--border));
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
}
.dcf-card.is-now { --dc-border: #c7d2fe; background: linear-gradient(180deg, #f8faff 0%, #f4f7fd 100%); }
.dcf-card.is-forecast { --dc-border: #a7f3d0; background: linear-gradient(180deg, #f4fdf9 0%, #f6faf8 100%); }

.dcf-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-bottom: 9px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.07);
}
.dcf-card-head h3 { margin: 0; font-size: 15px; font-weight: 800; color: #0f172a; }
.dcf-card-tag {
  font-size: 10.5px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  padding: 2px 9px;
  border-radius: 999px;
  background: #e0e7ff;
  color: #3730a3;
}
.dcf-card.is-forecast .dcf-card-tag { background: #d1fae5; color: #065f46; }

.dcf-fields {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px 12px;
}
.dcf-fields.cols-2 { grid-template-columns: repeat(2, minmax(0, 1fr)); }
.dcf-field { display: flex; flex-direction: column; gap: 4px; min-width: 0; }
.dcf-field label {
  font-size: 11.4px;
  font-weight: 700;
  color: #475569;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
}
.dcf-field-hint { font-size: 10.4px; font-weight: 700; color: #0891b2; white-space: nowrap; }
.dcf-field input, .dcf-field select {
  width: 100%;
  padding: 7px 10px;
  border-radius: 9px;
  border: 1px solid rgba(15, 23, 42, 0.14);
  background: #ffffff;
  color: #0f172a;
  font-family: inherit;
  font-size: 13px;
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  outline: none;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
.dcf-field input:focus, .dcf-field select:focus {
  border-color: #4f46e5;
  box-shadow: 0 0 0 2.5px rgba(79, 70, 229, 0.14);
}
.dcf-subbox {
  padding: 11px 13px;
  border-radius: 12px;
  background: #ffffff;
  border: 1px solid rgba(79, 70, 229, 0.18);
}
.dcf-subbox-title {
  font-size: 11px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: #4338ca;
  margin-bottom: 9px;
}
.dcf-wacc-strip { display: flex; flex-wrap: wrap; gap: 7px; padding-top: 2px; }
.dcf-mini-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border-radius: 999px;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.1);
  font-size: 11.6px;
  font-weight: 650;
  color: #334155;
}
.dcf-mini-pill strong { color: #0f172a; font-weight: 800; }
.dcf-mini-pill.is-accent { background: #eef2ff; border-color: #c7d2fe; color: #3730a3; }
.dcf-mini-pill.is-accent strong { color: #312e81; }

.dcf-fcff-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 9px 12px;
  border-radius: 11px;
  background: #ffffff;
  border: 1px solid rgba(5, 150, 105, 0.24);
  font-size: 12px;
  font-weight: 650;
  color: #065f46;
}

/* Valuation Bridge & Cash Flow Table */
.dcf-viz-card {
  background: #ffffff;
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 16px 18px;
  margin-bottom: 14px;
}
.dcf-viz-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 12px;
}
.dcf-viz-head h3 { margin: 0; font-size: 14.5px; font-weight: 800; color: #0f172a; }
.dcf-bridge-grid {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 10px;
}
.dcf-bridge-step {
  padding: 11px 12px;
  border-radius: 12px;
  background: #f8fafd;
  border: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.dcf-bridge-step.is-eq {
  background: linear-gradient(135deg, #ecfdf5 0%, #eef2ff 100%);
  border-color: #6ee7b7;
}
.dcf-bridge-k { font-size: 10.6px; font-weight: 750; color: #64748b; text-transform: uppercase; letter-spacing: 0.04em; }
.dcf-bridge-v { font-size: 15px; font-weight: 850; color: #0f172a; }
.dcf-bridge-step.is-eq .dcf-bridge-v { color: #065f46; }
.dcf-terminal-row { background: #f0f4ff !important; font-weight: 750; }

@media (max-width: 1180px) {
  .dcf-models-grid, .dcf-two-col { grid-template-columns: 1fr; }
  .dcf-hero-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .dcf-bridge-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .dcf-ff-row { grid-template-columns: 1fr; gap: 5px; }
  .dcf-ff-range-txt { text-align: left; }
}
@media (max-width: 720px) {
  .dcf-fields, .dcf-fields.cols-2 { grid-template-columns: 1fr; }
  .dcf-hero-grid, .dcf-bridge-grid { grid-template-columns: 1fr; }
}
"""


def render_dcf_section_html(dcf_catalog: dict[str, Any], *, language: str = "en") -> str:
    """Render the Dual-Model Simple DCF valuation workbench."""
    lang = normalize_language(language)
    is_pl = lang == "pl"

    rating_spreads = list(dcf_catalog.get("rating_spreads") or [])
    rating_options = "".join(
        f"<option value='{html_lib.escape(str(item.get('rating', 'A')))}'>"
        f"{html_lib.escape(str(item.get('rating', 'A')))} (+{float(item.get('spread_pct', 1.07)):.2f}%)</option>"
        for item in rating_spreads
    )
    if not rating_options:
        rating_options = (
            "<option value='AAA'>AAA (+0.59%)</option>"
            "<option value='AA'>AA (+0.70%)</option>"
            "<option value='A'>A (+1.07%)</option>"
            "<option value='BBB'>BBB (+1.47%)</option>"
            "<option value='BB'>BB (+2.21%)</option>"
        )

    badge_lbl = "WARTOŚĆ WEWNĘTRZNA · DUAL-AI DCF" if is_pl else "INTRINSIC VALUE · DUAL-AI DCF"
    ai_lbl = (
        "Audyt DCF: Gemini 4 Neon XHigh + Opus 5.5"
        if is_pl
        else "DCF Audit: Gemini 4 Neon XHigh + Opus 5.5"
    )
    save_lbl = "Zapisz DCF" if is_pl else "Save DCF"

    return (
        "<div id='dcf' class='ca-subpanel' hidden>"
        "<div class='panel-block dcf-studio-panel' id='dcf-studio-panel'>"
        "<div class='dcf-topbar'>"
        "<div class='dcf-topbar-left'>"
        f"<span class='dcf-badge'>{html_lib.escape(badge_lbl)}</span>"
        "</div>"
        "<div class='dcf-topbar-right'>"
        f"<button type='button' id='dcf-ai-btn' class='dcf-ai-btn'>{html_lib.escape(ai_lbl)}</button>"
        f"<button type='button' id='dcf-save-btn' class='qual-save-btn'>{html_lib.escape(save_lbl)}</button>"
        "</div>"
        "</div>"
        "<div id='dcf-status-bar' class='dcf-status-bar' role='status' aria-live='polite'></div>"
        "<div id='dcf-hero-kpis' class='dcf-hero-grid'></div>"
        # Dual-Model AI Comparison: Football Field + Today's Discrepancies + 2 Model Columns
        "<div id='dcf-dual-wrap'></div>"
        # 2 Clear Interactive Sections: Today's Data | Forecasts
        "<div class='dcf-two-col'>"
        # Section 1: Today's Data
        "<div class='dcf-card is-now' id='dcf-section-now'>"
        "<div class='dcf-card-head'>"
        f"<h3>{html_lib.escape('1. Dane z dzisiaj (to, co wiemy teraz)' if is_pl else '1. Today’s Data (Known Now)')}</h3>"
        "<span class='dcf-card-tag' id='dcf-ccy-tag'>USD · M</span>"
        "</div>"
        "<div class='dcf-fields'>"
        f"<div class='dcf-field'><label for='dcf-price'>{'Cena bieżąca' if is_pl else 'Current Price'}</label><input type='number' step='0.01' id='dcf-price'></div>"
        f"<div class='dcf-field'><label for='dcf-mcap'>{'Kapitalizacja E (M)' if is_pl else 'Market Cap E (M)'}</label><input type='number' step='10' id='dcf-mcap'></div>"
        f"<div class='dcf-field'><label for='dcf-debt'>{'Dług spółki D (M)' if is_pl else 'Total Debt D (M)'}</label><input type='number' step='10' id='dcf-debt'></div>"
        f"<div class='dcf-field'><label for='dcf-cash'>{'Gotówka (M)' if is_pl else 'Cash (M)'}</label><input type='number' step='10' id='dcf-cash'></div>"
        f"<div class='dcf-field'><label for='dcf-ebit'>{'Dzisiejszy EBIT (M)' if is_pl else 'Current EBIT (M)'}</label><input type='number' step='10' id='dcf-ebit'></div>"
        f"<div class='dcf-field'><label for='dcf-tax-eff'>{'Efektywny podatek %' if is_pl else 'Effective Tax %'}</label><input type='number' step='0.5' id='dcf-tax-eff'></div>"
        "</div>"
        "<div class='dcf-subbox'>"
        f"<div class='dcf-subbox-title'><span>{'Parametry WACC (Damodaran + rynek)' if is_pl else 'WACC Inputs (Damodaran + Market)'}</span></div>"
        "<div class='dcf-fields'>"
        "<div class='dcf-field'><label for='dcf-beta'>Levered Beta</label><input type='number' step='0.05' id='dcf-beta'></div>"
        "<div class='dcf-field'><label for='dcf-rf'>Risk-Free Rf %</label><input type='number' step='0.05' id='dcf-rf'></div>"
        "<div class='dcf-field'><label for='dcf-erp'>ERP Damodaran %</label><input type='number' step='0.05' id='dcf-erp'></div>"
        f"<div class='dcf-field'><label for='dcf-rating'>{'Rating długu' if is_pl else 'Credit Rating'}</label><select id='dcf-rating'>{rating_options}</select></div>"
        f"<div class='dcf-field'><label for='dcf-spread'>{'Spread długu %' if is_pl else 'Credit Spread %'}</label><input type='number' step='0.05' id='dcf-spread'></div>"
        f"<div class='dcf-field'><label for='dcf-kd-view'>{'Koszt długu Kd %' if is_pl else 'Cost of Debt Kd %'}</label><input type='number' step='0.05' id='dcf-kd-view' readonly></div>"
        "</div>"
        "</div>"
        "<div id='dcf-wacc-strip' class='dcf-wacc-strip'></div>"
        "</div>"
        # Section 2: Forecasts (Free Terminal Year 3..15 + Live 3x3 Sensitivity)
        "<div class='dcf-card is-forecast' id='dcf-section-forecast'>"
        "<div class='dcf-card-head'>"
        f"<h3>{html_lib.escape('2. Prognozy (założenia na przyszłość)' if is_pl else '2. Forecasts (Future Assumptions)')}</h3>"
        f"<span class='dcf-card-tag'>{'FCFF z NOPAT' if is_pl else 'FCFF from NOPAT'}</span>"
        "</div>"
        "<div class='dcf-fields cols-2'>"
        f"<div class='dcf-field'><label for='dcf-horizon'><span>{'Rok terminalny (lata)' if is_pl else 'Terminal Year (years)'}</span><span class='dcf-field-hint'>3–15</span></label><input type='number' step='1' min='3' max='15' id='dcf-horizon'></div>"
        f"<div class='dcf-field'><label for='dcf-term-g'>{'Wzrost wieczysty g (%)' if is_pl else 'Terminal Growth g (%)'}</label><input type='number' step='0.1' id='dcf-term-g'></div>"
        f"<div class='dcf-field'><label for='dcf-y1-g'>{'Wzrost EBIT — Rok 1 (%)' if is_pl else 'EBIT Growth — Year 1 (%)'}</label><input type='number' step='0.5' id='dcf-y1-g'></div>"
        f"<div class='dcf-field'><label for='dcf-y2-g'>{'Wzrost EBIT — Rok 2 (%)' if is_pl else 'EBIT Growth — Year 2 (%)'}</label><input type='number' step='0.5' id='dcf-y2-g'></div>"
        f"<div class='dcf-field'><label for='dcf-y3-g'>{'Wzrost EBIT — Lata 3–N (%)' if is_pl else 'EBIT Growth — Years 3–N (%)'}</label><input type='number' step='0.5' id='dcf-y3-g'></div>"
        f"<div class='dcf-field'><label for='dcf-reinv'><span>{'Reinwestycje (% NOPAT)' if is_pl else 'Reinvestment (% NOPAT)'}</span><span class='dcf-field-hint' id='dcf-reinv-hist'></span></label><input type='number' step='1' min='0' max='95' id='dcf-reinv'></div>"
        "</div>"
        "<div id='dcf-fcff-bar' class='dcf-fcff-bar'></div>"
        "<div id='dcf-live-sens'></div>"
        "</div>"
        "</div>"
        # Valuation Bridge
        "<div class='dcf-viz-card'>"
        "<div class='dcf-viz-head'>"
        f"<h3>{html_lib.escape('Przejście z Enterprise Value do wartości 1 akcji' if is_pl else 'Valuation Bridge: Enterprise Value to Per-Share Value')}</h3>"
        "</div>"
        "<div id='dcf-bridge-grid' class='dcf-bridge-grid'></div>"
        "</div>"
        # Step-by-Step FCFF Table
        "<div class='dcf-viz-card' style='margin-bottom:0;'>"
        "<div class='dcf-viz-head'>"
        f"<h3>{html_lib.escape('Tabela przepływów FCFF (krok po kroku)' if is_pl else 'Step-by-Step FCFF Projection Table')}</h3>"
        "</div>"
        "<div class='table-wrap' data-no-collapse='1'>"
        "<table class='data' id='dcf-cashflow-table'>"
        f"<thead><tr><th>{'Rok' if is_pl else 'Year'}</th><th>{'Wzrost' if is_pl else 'Growth'}</th><th>EBIT</th><th>{'Podatek' if is_pl else 'Tax'}</th><th>NOPAT</th><th>{'Reinwestycje' if is_pl else 'Reinvestment'}</th><th>FCFF</th><th>{'Dyskonto' if is_pl else 'Discount'}</th><th>PV(FCFF)</th></tr></thead>"
        "<tbody></tbody>"
        "</table>"
        "</div>"
        "</div>"
        "</div>"
        "</div>"
    )


DCF_SCRIPT = r"""
    // Dual-Model Simple DCF Intrinsic Value Workbench (Gemini 4 Neon XHigh vs Claude Opus 5.5 High)
    (function initDcfStudio() {
      const studio = document.getElementById('dcf-studio-panel');
      if (!studio || !DCF_DATA) return;

      const ratingSpreads = Array.isArray(DCF_DATA.rating_spreads) ? DCF_DATA.rating_spreads : [];
      const ratingMap = new Map();
      ratingSpreads.forEach(function(item) {
        if (item && item.rating) ratingMap.set(String(item.rating), Number(item.spread_pct));
      });

      const catalogMap = new Map();
      const orderedSymbols = [];
      (DCF_DATA.items || []).forEach(function(item) {
        if (item && item.symbol) {
          const sym = String(item.symbol).toUpperCase();
          catalogMap.set(sym, item);
          orderedSymbols.push(sym);
        }
      });

      const stripEl = document.getElementById('dcf-company-strip');
      const bannerEl = document.getElementById('dcf-company-banner');
      const customInp = document.getElementById('dcf-custom-ticker');
      const addBtn = document.getElementById('dcf-add-btn');
      const aiBtn = document.getElementById('dcf-ai-btn');
      const saveBtn = document.getElementById('dcf-save-btn');
      const statusBar = document.getElementById('dcf-status-bar');
      const heroWrap = document.getElementById('dcf-hero-kpis');
      const dualWrap = document.getElementById('dcf-dual-wrap');
      const ccyTag = document.getElementById('dcf-ccy-tag');
      const waccStrip = document.getElementById('dcf-wacc-strip');
      const fcffBar = document.getElementById('dcf-fcff-bar');
      const liveSensWrap = document.getElementById('dcf-live-sens');
      const reinvHistEl = document.getElementById('dcf-reinv-hist');
      const bridgeGrid = document.getElementById('dcf-bridge-grid');
      const cfBody = document.querySelector('#dcf-cashflow-table tbody');

      const F = {
        price: document.getElementById('dcf-price'),
        mcap: document.getElementById('dcf-mcap'),
        debt: document.getElementById('dcf-debt'),
        cash: document.getElementById('dcf-cash'),
        ebit: document.getElementById('dcf-ebit'),
        tax_eff: document.getElementById('dcf-tax-eff'),
        beta: document.getElementById('dcf-beta'),
        rf: document.getElementById('dcf-rf'),
        erp: document.getElementById('dcf-erp'),
        rating: document.getElementById('dcf-rating'),
        spread: document.getElementById('dcf-spread'),
        kd_view: document.getElementById('dcf-kd-view'),
        horizon: document.getElementById('dcf-horizon'),
        y1_g: document.getElementById('dcf-y1-g'),
        y2_g: document.getElementById('dcf-y2-g'),
        y3_g: document.getElementById('dcf-y3-g'),
        reinv: document.getElementById('dcf-reinv'),
        term_g: document.getElementById('dcf-term-g'),
      };

      const FIELD_TO_INPUT = {
        current_price: 'price',
        market_cap_m: 'mcap',
        total_debt_m: 'debt',
        cash_m: 'cash',
        ebit_ttm_m: 'ebit',
        effective_tax_rate_pct: 'tax_eff',
        beta: 'beta',
        rf_pct: 'rf',
        erp_pct: 'erp',
        credit_rating: 'rating',
        credit_spread_pct: 'spread',
        reinvestment_rate_pct: 'reinv',
      };

      let activeSymbol = String(DCF_DATA.default_symbol || orderedSymbols[0] || '').toUpperCase();
      let activeCurrency = 'USD';
      let activeCompanyName = activeSymbol;
      let activeDomain = '';
      let activeSector = 'Technology';
      let activeCountry = 'US';
      let activeDualData = null;
      let lastComputedVal = null;
      let savedDcfArchive = Array.isArray(DCF_DATA.saved_archive) ? DCF_DATA.saved_archive.slice() : [];

      function upsertLocalDcfArchive(entry) {
        if (!entry || !entry.symbol) return;
        const symU = String(entry.symbol).toUpperCase();
        const eid = entry.entry_id || ('dcf_' + symU + '_' + Date.now());
        const copy = Object.assign({}, entry, { entry_id: eid, symbol: symU });
        savedDcfArchive = [copy].concat(savedDcfArchive.filter(function(e) { return e.entry_id !== eid; }));
      }

      function numVal(el, fallback) {
        if (!el) return fallback;
        const v = Number(el.value);
        return Number.isFinite(v) ? v : fallback;
      }

      function fmtCompactM(valM, ccy) {
        const n = Number(valM);
        if (!Number.isFinite(n)) return '—';
        if (Math.abs(n) >= 1000) return fmtNum(n / 1000, 2) + ' B ' + ccy;
        return fmtNum(n, 1) + ' M ' + ccy;
      }

      function fmtDiffVal(val, unit) {
        if (val == null) return '—';
        if (unit === 'M') return fmtNum(Number(val), 1) + ' M';
        if (unit === '%') return Number(val).toFixed(2) + '%';
        if (typeof val === 'number') return Number(val).toFixed(2);
        return String(val);
      }

      function sensClass(upPct) {
        if (upPct >= 20) return 'is-strong-pos';
        if (upPct >= 5) return 'is-pos';
        if (upPct <= -20) return 'is-strong-neg';
        if (upPct <= -5) return 'is-neg';
        return 'is-flat';
      }

      function buildSensitivityTableHtml(sens, title) {
        if (!sens || !Array.isArray(sens.wacc_values) || !Array.isArray(sens.g_values)) return '';
        const headCells = sens.g_values.map(function(gv) {
          return '<th>g ' + Number(gv).toFixed(2) + '%</th>';
        }).join('');
        const bodyRows = sens.wacc_values.map(function(wv, ri) {
          const rowCells = (sens.matrix[ri] || []).map(function(cell, ci) {
            const up = Number(cell.upside_pct || 0);
            const cls = sensClass(up) + ((ri === 1 && ci === 1) ? ' is-center' : '');
            return '<td class="dcf-sens-cell ' + cls + '">' + fmtNum(cell.iv, 2) + '<span>' + (up >= 0 ? '+' : '') + up.toFixed(1) + '%</span></td>';
          }).join('');
          return '<tr><th>WACC ' + Number(wv).toFixed(2) + '%</th>' + rowCells + '</tr>';
        }).join('');
        return (
          '<div class="dcf-sens-box">' +
            '<div class="dcf-sens-title">' + escHtml(title) + '</div>' +
            '<table class="dcf-sens-table"><thead><tr><th>WACC \\ g</th>' + headCells + '</tr></thead><tbody>' + bodyRows + '</tbody></table>' +
          '</div>'
        );
      }

      function renderCompanyStrip() {
        if (!stripEl) return;
        const isPl = REPORT_LANG === 'pl';
        stripEl.innerHTML = orderedSymbols.map(function(sym) {
          const rec = catalogMap.get(sym) || {};
          const inp = rec.inputs || {};
          const cname = (inp.company_name && inp.company_name !== sym) ? inp.company_name : '';
          const actCls = sym === activeSymbol ? ' active' : '';
          const stamp = rec.ai_scenarios && rec.ai_scenarios.saved_at;
          const dot = stamp ? '<span class="co-saved-dot" title="' + escHtml((isPl ? 'Zapisano: ' : 'Saved: ') + stamp) + '"></span>' : '';
          return (
            '<button type="button" class="co-chip' + actCls + '" data-dcf-sym="' + escHtml(sym) + '">' +
              buildCompanyLogoHtml(sym, rec.domain || '', false) +
              (cname ? '<span class="co-chip-name">' + escHtml(cname) + '</span>' : '') +
              '<span class="co-chip-sym">' + escHtml(sym) + '</span>' +
              dot +
            '</button>'
          );
        }).join('');
        stripEl.querySelectorAll('[data-dcf-sym]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            const sym = btn.getAttribute('data-dcf-sym');
            const rec = sym && catalogMap.get(sym);
            if (rec) {
              populateFromRecord(rec);
              if (!IS_DEMO && !rec.loaded && window.pywebview && window.pywebview.api && window.pywebview.api.fetch_dcf_fundamentals) {
                loadYahooSymbol(sym, false);
              }
            }
          });
        });
      }

      function renderCompanyBanner() {
        if (!bannerEl) return;
        const isPl = REPORT_LANG === 'pl';
        const metaParts = [activeSector && activeSector !== 'Unknown' ? activeSector : '', activeCurrency].filter(Boolean);
        const stamp = activeDualData && activeDualData.saved_at;
        const datePill = stamp
          ? '<span class="qual-date-pill" id="dcf-saved-date-pill">' + escHtml((isPl ? 'Zapisano AI: ' : 'AI Saved: ') + stamp) + '</span>'
          : '';
        bannerEl.innerHTML =
          '<div class="co-active-row">' +
            buildCompanyLogoHtml(activeSymbol, activeDomain, true) +
            '<h2 class="co-active-name">' + escHtml(activeCompanyName || activeSymbol) + '</h2>' +
            '<span class="co-active-ticker">' + escHtml(activeSymbol) + '</span>' +
            datePill +
          '</div>' +
          (metaParts.length ? '<div class="co-active-meta">' + escHtml(metaParts.join(' · ')) + '</div>' : '');
      }

      function applyTodayDataObject(td) {
        if (!td || typeof td !== 'object') return;
        if (td.current_price != null && F.price) F.price.value = Number(td.current_price).toFixed(2);
        if (td.market_cap_m != null && F.mcap) F.mcap.value = Number(td.market_cap_m).toFixed(1);
        if (td.total_debt_m != null && F.debt) F.debt.value = Number(td.total_debt_m).toFixed(1);
        if (td.cash_m != null && F.cash) F.cash.value = Number(td.cash_m).toFixed(1);
        if (td.ebit_ttm_m != null && F.ebit) F.ebit.value = Number(td.ebit_ttm_m).toFixed(1);
        if (td.effective_tax_rate_pct != null && F.tax_eff) F.tax_eff.value = Number(td.effective_tax_rate_pct).toFixed(1);
        if (td.beta != null && F.beta) F.beta.value = Number(td.beta).toFixed(2);
        if (td.rf_pct != null && F.rf) F.rf.value = Number(td.rf_pct).toFixed(2);
        if (td.erp_pct != null && F.erp) F.erp.value = Number(td.erp_pct).toFixed(2);
        if (td.credit_rating && F.rating && ratingMap.has(String(td.credit_rating))) F.rating.value = String(td.credit_rating);
        if (td.credit_spread_pct != null && F.spread) F.spread.value = Number(td.credit_spread_pct).toFixed(2);
        if (td.reinvestment_rate_pct != null && F.reinv) F.reinv.value = Number(td.reinvestment_rate_pct).toFixed(1);
      }

      function readSimpleInputs() {
        const price = Math.max(0.01, numVal(F.price, 100));
        const mcap = Math.max(0.01, numVal(F.mcap, 10000));
        const shares = mcap / price;
        const debt = Math.max(0, numVal(F.debt, 0));
        const cash = Math.max(0, numVal(F.cash, 0));
        const ebit = numVal(F.ebit, 500);
        const tax = Math.max(0, Math.min(60, numVal(F.tax_eff, 19)));
        const beta = Math.max(0.1, numVal(F.beta, 1.05));
        const rf = numVal(F.rf, 4.25);
        const erp = numVal(F.erp, Number(DCF_DATA.us_implied_erp || 4.23));
        const spread = Math.max(0, numVal(F.spread, 1.07));
        const horizon = Math.max(3, Math.min(15, Math.round(numVal(F.horizon, 6))));
        return {
          symbol: activeSymbol,
          company_name: activeCompanyName,
          currency: activeCurrency,
          country_code: activeCountry,
          sector: activeSector,
          current_price: price,
          market_cap_m: mcap,
          diluted_shares_m: shares,
          total_debt_m: debt,
          cash_m: cash,
          ebit_ttm_m: ebit,
          effective_tax_rate_pct: tax,
          beta: beta,
          rf_pct: rf,
          erp_pct: erp,
          credit_rating: (F.rating && F.rating.value) || 'A',
          spread_pct: spread,
          pretax_cost_of_debt_pct: rf + spread,
          horizon_years: horizon,
          y1_g: numVal(F.y1_g, 10),
          y2_g: numVal(F.y2_g, 8),
          y3_g: numVal(F.y3_g, 6),
          reinv_pct: Math.max(0, Math.min(95, numVal(F.reinv, 25))),
          term_g: numVal(F.term_g, 2.5),
        };
      }

      function computeSimpleDcf(inp, waccOverridePct, termGOverridePct) {
        const rf = inp.rf_pct / 100;
        const erp = inp.erp_pct / 100;
        const tax = inp.effective_tax_rate_pct / 100;
        const ke = rf + inp.beta * erp;
        const kdPre = inp.pretax_cost_of_debt_pct / 100;
        const kdAfter = kdPre * (1 - tax);

        const E = inp.market_cap_m;
        const D = inp.total_debt_m;
        const tot = E + D;
        const wE = tot > 0 ? E / tot : 1;
        const wD = tot > 0 ? D / tot : 0;
        const wacc = waccOverridePct != null
          ? Math.max(0.025, waccOverridePct / 100)
          : Math.max(0.025, wE * ke + wD * kdAfter);

        const rawG = termGOverridePct != null ? termGOverridePct : inp.term_g;
        const gTerm = Math.min(rawG / 100, wacc - 0.005);
        const reinvRate = inp.reinv_pct / 100;
        const n = inp.horizon_years;

        let ebitCur = inp.ebit_ttm_m;
        let pvExplicit = 0;
        const rows = [];

        for (let yr = 1; yr <= n; yr++) {
          const g = (yr === 1 ? inp.y1_g : (yr === 2 ? inp.y2_g : inp.y3_g)) / 100;
          ebitCur = ebitCur * (1 + g);
          const taxAmt = ebitCur > 0 ? ebitCur * tax : 0;
          const nopat = ebitCur - taxAmt;
          const reinv = nopat > 0 ? nopat * reinvRate : 0;
          const fcff = nopat - reinv;
          const df = 1 / Math.pow(1 + wacc, yr);
          const pv = fcff * df;
          pvExplicit += pv;
          rows.push({ year: yr, growthPct: g * 100, ebit: ebitCur, taxAmt: taxAmt, nopat: nopat, reinv: reinv, fcff: fcff, df: df, pv: pv });
        }

        const ebitTerm = ebitCur * (1 + gTerm);
        const taxTerm = ebitTerm > 0 ? ebitTerm * tax : 0;
        const nopatTerm = ebitTerm - taxTerm;
        const reinvTerm = nopatTerm > 0 ? nopatTerm * reinvRate : 0;
        const fcffTerm = nopatTerm - reinvTerm;
        const tv = fcffTerm / Math.max(0.005, wacc - gTerm);
        const dfTerm = 1 / Math.pow(1 + wacc, n);
        const pvTv = tv * dfTerm;

        const ev = pvExplicit + pvTv;
        const equityVal = Math.max(0, ev + inp.cash_m - inp.total_debt_m);
        const iv = equityVal / Math.max(0.0001, inp.diluted_shares_m);
        const upside = inp.current_price > 0 ? ((iv / inp.current_price) - 1) * 100 : null;

        return {
          kePct: ke * 100,
          kdPrePct: kdPre * 100,
          kdAfterPct: kdAfter * 100,
          wEPct: wE * 100,
          wDPct: wD * 100,
          waccPct: wacc * 100,
          nopatNow: inp.ebit_ttm_m * (1 - tax),
          rows: rows,
          termRow: { growthPct: gTerm * 100, ebit: ebitTerm, taxAmt: taxTerm, nopat: nopatTerm, reinv: reinvTerm, fcff: fcffTerm, tv: tv, df: dfTerm, pvTv: pvTv },
          pvExplicit: pvExplicit,
          pvTv: pvTv,
          ev: ev,
          equityVal: equityVal,
          iv: iv,
          upside: upside,
        };
      }

      function computeLiveSens(inp, baseRes) {
        const bw = baseRes.waccPct;
        const bg = Math.min(inp.term_g, bw - 0.5);
        const wVals = [Math.max(3.5, bw - 1.0), bw, bw + 1.0];
        const gVals = [Math.max(0.5, bg - 0.5), bg, bg + 0.5];
        const matrix = wVals.map(function(wv) {
          return gVals.map(function(gv) {
            const r = computeSimpleDcf(inp, wv, Math.min(gv, wv - 0.5));
            return { iv: r.iv, upside_pct: r.upside || 0 };
          });
        });
        return { wacc_values: wVals, g_values: gVals, matrix: matrix };
      }

      function renderDualModels() {
        if (!dualWrap) return;
        const isPl = REPORT_LANG === 'pl';
        const dual = activeDualData;
        if (!dual || !Array.isArray(dual.models) || !dual.models.length) {
          dualWrap.innerHTML = '';
          return;
        }
        const ccy = dual.currency || activeCurrency;
        const curPx = numVal(F.price, Number((dual.yahoo_today && dual.yahoo_today.current_price) || 100));

        // 1. Visual Football Field Valuation Range Bar
        const allVals = [curPx];
        dual.models.forEach(function(m) {
          const sc = m.scenarios || {};
          ['bear', 'neutral', 'bull'].forEach(function(k) {
            const iv = sc[k] && sc[k].valuation && Number(sc[k].valuation.intrinsic_value);
            if (Number.isFinite(iv) && iv > 0) allVals.push(iv);
          });
        });
        const minV = Math.max(0, Math.min.apply(null, allVals) * 0.85);
        const maxV = Math.max.apply(null, allVals) * 1.12;
        const span = Math.max(1, maxV - minV);
        const pctOf = function(v) { return Math.max(2, Math.min(98, ((v - minV) / span) * 100)); };
        const pxPct = pctOf(curPx);

        const ffRows = dual.models.map(function(m, idx) {
          const sc = m.scenarios || {};
          const bearIv = Number((sc.bear && sc.bear.valuation && sc.bear.valuation.intrinsic_value) || curPx);
          const neuIv = Number((sc.neutral && sc.neutral.valuation && sc.neutral.valuation.intrinsic_value) || curPx);
          const bullIv = Number((sc.bull && sc.bull.valuation && sc.bull.valuation.intrinsic_value) || curPx);
          const loP = pctOf(Math.min(bearIv, bullIv));
          const hiP = pctOf(Math.max(bearIv, bullIv));
          const neuP = pctOf(neuIv);
          const cls = idx === 0 ? 'is-neon' : 'is-opus';
          return (
            '<div class="dcf-ff-row">' +
              '<span class="dcf-ff-model-lbl">' + escHtml(m.label || m.id) + '</span>' +
              '<div class="dcf-ff-track" title="Bear: ' + fmtNum(bearIv, 2) + ' · Neutral: ' + fmtNum(neuIv, 2) + ' · Bull: ' + fmtNum(bullIv, 2) + '">' +
                '<div class="dcf-ff-bar ' + cls + '" style="left:' + loP.toFixed(1) + '%;width:' + Math.max(4, hiP - loP).toFixed(1) + '%;"></div>' +
                '<div class="dcf-ff-dot" style="left:' + neuP.toFixed(1) + '%;"></div>' +
                '<div class="dcf-ff-price-line" style="left:' + pxPct.toFixed(1) + '%;" title="' + (isPl ? 'Cena rynkowa' : 'Market Price') + ': ' + fmtNum(curPx, 2) + '"></div>' +
              '</div>' +
              '<span class="dcf-ff-range-txt">' + fmtNum(bearIv, 1) + ' – <strong>' + fmtNum(neuIv, 1) + '</strong> – ' + fmtNum(bullIv, 1) + ' ' + escHtml(ccy) + '</span>' +
            '</div>'
          );
        }).join('');

        const ffHtml =
          '<div class="dcf-ff-card" id="dcf-football-field">' +
            '<div class="dcf-ff-head">' +
              '<h3>' + (isPl ? 'Porównanie przedziałów wyceny (Bearish — Neutral — Bullish)' : 'Valuation Range Comparison (Bearish — Neutral — Bullish)') + '</h3>' +
              '<div class="dcf-ff-legend"><span>┃ ' + (isPl ? 'Cena rynkowa:' : 'Market Price:') + ' <strong>' + fmtNum(curPx, 2) + ' ' + escHtml(ccy) + '</strong></span><span>● Neutral</span></div>' +
            '</div>' +
            '<div class="dcf-ff-rows">' + ffRows + '</div>' +
          '</div>';

        // 2. Today's Data Discrepancies Box (only when 2 models ran)
        let diffHtml = '';
        if (dual.models.length >= 2) {
          const diffs = Array.isArray(dual.today_discrepancies) ? dual.today_discrepancies : [];
          if (!diffs.length) {
            diffHtml =
              '<div class="dcf-diff-panel is-agreed" id="dcf-discrepancies-box">' +
                '<div class="dcf-diff-title">' + (isPl ? '✓ Pełna zgodność obu modeli co do dzisiejszych danych finansowych spółki' : '✓ Full agreement between both models on Today’s financial data') + '</div>' +
              '</div>';
          } else {
            const dCards = diffs.map(function(d, di) {
              const lbl = isPl ? (d.label_pl || d.label_en) : (d.label_en || d.label_pl);
              const u = d.unit || '';
              return (
                '<div class="dcf-diff-card" data-dcf-diff-field="' + escHtml(d.field) + '">' +
                  '<div class="dcf-diff-field">' + escHtml(lbl) + '</div>' +
                  '<div class="dcf-diff-picks">' +
                    '<button type="button" class="dcf-diff-btn is-neon" data-pick-diff="' + di + '" data-pick-src="neon">Neon: ' + escHtml(fmtDiffVal(d.neon_val, u)) + '</button>' +
                    '<button type="button" class="dcf-diff-btn is-opus" data-pick-diff="' + di + '" data-pick-src="opus">Opus: ' + escHtml(fmtDiffVal(d.opus_val, u)) + '</button>' +
                    (d.yahoo_val != null ? '<button type="button" class="dcf-diff-btn is-yahoo" data-pick-diff="' + di + '" data-pick-src="yahoo">Yahoo: ' + escHtml(fmtDiffVal(d.yahoo_val, u)) + '</button>' : '') +
                  '</div>' +
                '</div>'
              );
            }).join('');
            diffHtml =
              '<div class="dcf-diff-panel" id="dcf-discrepancies-box">' +
                '<h3 class="dcf-diff-title">' + (isPl ? ('Rozbieżności w danych z dzisiaj do weryfikacji (' + diffs.length + ') — kliknij właściwą wartość') : ('Today’s Data discrepancies for human review (' + diffs.length + ') — click to apply')) + '</h3>' +
                '<div class="dcf-diff-grid">' + dCards + '</div>' +
              '</div>';
          }
        }

        // 3. Two Independent Side-by-Side Model Columns
        const colsHtml = dual.models.map(function(m, mi) {
          const cls = mi === 0 ? 'is-neon' : 'is-opus';
          const sc = m.scenarios || {};
          const scHtml = ['bear', 'neutral', 'bull'].map(function(sk) {
            const item = sc[sk];
            if (!item) return '';
            const val = item.valuation || {};
            const iv = val.intrinsic_value != null ? fmtNum(val.intrinsic_value, 2) + ' ' + ccy : '—';
            const up = Number(val.upside_pct || 0);
            const upCls = up >= 0 ? 'is-pos' : 'is-neg';
            const upTxt = (up >= 0 ? '+' : '') + up.toFixed(1) + '%';
            const hYrs = Number(item.horizon_years || 6);
            return (
              '<div class="dcf-sc-card is-' + sk + '">' +
                '<div class="dcf-sc-top">' +
                  '<div class="dcf-sc-left">' +
                    '<span class="dcf-sc-pill">' + escHtml(item.label || sk) + '</span>' +
                    '<span class="dcf-sc-iv">' + escHtml(iv) + '</span>' +
                    '<span class="dcf-sc-up ' + upCls + '">(' + upTxt + ')</span>' +
                  '</div>' +
                  '<button type="button" class="dcf-sc-apply" data-apply-model="' + mi + '" data-apply-sc="' + sk + '">' + (isPl ? 'Zastosuj' : 'Apply') + '</button>' +
                '</div>' +
                '<div class="dcf-sc-metrics">' +
                  '<span class="dcf-sc-chip is-term">' + (isPl ? 'Rok terminalny: ' : 'Terminal Year: ') + hYrs + '</span>' +
                  '<span class="dcf-sc-chip">' + (isPl ? 'R1 ' : 'Y1 ') + Number(item.y1_ebit_growth_pct).toFixed(1) + '%' + (isPl ? ' · R2 ' : ' · Y2 ') + Number(item.y2_ebit_growth_pct).toFixed(1) + '% · 3–' + hYrs + ' ' + Number(item.y3_to_n_ebit_growth_pct).toFixed(1) + '%</span>' +
                  '<span class="dcf-sc-chip">' + (isPl ? 'Reinw. ' : 'Reinv. ') + Number(item.reinvestment_rate_pct).toFixed(0) + '% · g ' + Number(item.terminal_growth_pct).toFixed(2) + '%</span>' +
                '</div>' +
                '<div class="dcf-sc-arg">' +
                  (item.horizon_rationale ? '<div><strong>' + (isPl ? 'Horyzont: ' : 'Terminal timing: ') + '</strong>' + escHtml(item.horizon_rationale) + '</div>' : '') +
                  (item.assumptions_rationale ? '<div><strong>' + (isPl ? 'Założenia: ' : 'Assumptions: ') + '</strong>' + escHtml(item.assumptions_rationale) + '</div>' : '') +
                '</div>' +
              '</div>'
            );
          }).join('');

          const sensHtml = buildSensitivityTableHtml(
            m.sensitivity,
            (isPl ? 'Analiza wrażliwości (Neutral): WACC × g — ' : 'Sensitivity Matrix (Neutral): WACC × g — ') + (m.label || '')
          );
          const sources = Array.isArray(m.sources) ? m.sources : [];
          const srcHtml = sources.length
            ? '<div class="qual-sources-bar" style="margin-top:0;padding-top:6px;"><span class="muted" style="font-size:10.8px;font-weight:700;">' + (isPl ? 'Źródła:' : 'Sources:') + '</span>' +
              sources.map(function(s) {
                return s.url
                  ? '<a class="qual-source-link" href="' + escHtml(s.url) + '" target="_blank" rel="noopener noreferrer">' + escHtml(s.title || s.url) + '</a>'
                  : '<span class="qual-source-link">' + escHtml(s.title || '') + '</span>';
              }).join('') + '</div>'
            : '';

          return (
            '<div class="dcf-model-col ' + cls + '" data-dcf-model-col="' + mi + '">' +
              '<div class="dcf-model-head">' +
                '<div class="dcf-model-title">' + escHtml(m.label || m.id) + ' <span class="dcf-model-wacc">WACC ' + Number(m.wacc_pct || 0).toFixed(2) + '%</span></div>' +
                '<button type="button" class="dcf-model-load-btn" data-load-today="' + mi + '">' + (isPl ? 'Wczytaj dane bieżące' : 'Load Today’s Data') + '</button>' +
              '</div>' +
              '<div class="dcf-model-scenarios">' + scHtml + '</div>' +
              sensHtml +
              srcHtml +
            '</div>'
          );
        }).join('');

        dualWrap.innerHTML = ffHtml + diffHtml + '<div class="dcf-models-grid">' + colsHtml + '</div>';

        // Bind discrepancy resolution buttons
        dualWrap.querySelectorAll('[data-pick-diff]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            const idx = Number(btn.getAttribute('data-pick-diff'));
            const src = btn.getAttribute('data-pick-src');
            const diffs = (activeDualData && activeDualData.today_discrepancies) || [];
            const d = diffs[idx];
            if (!d) return;
            const picked = src === 'neon' ? d.neon_val : (src === 'opus' ? d.opus_val : d.yahoo_val);
            const fKey = FIELD_TO_INPUT[d.field];
            if (fKey && F[fKey] && picked != null) {
              if (d.field === 'credit_rating') {
                F.rating.value = String(picked);
                const sp = ratingMap.get(String(picked));
                if (sp != null && F.spread) F.spread.value = sp.toFixed(2);
              } else {
                F[fKey].value = String(picked);
              }
            }
            const card = btn.closest('.dcf-diff-card');
            if (card) card.querySelectorAll('.dcf-diff-btn').forEach(function(b) { b.classList.toggle('active', b === btn); });
            renderAll();
          });
        });

        // Bind Load Model Today's Data
        dualWrap.querySelectorAll('[data-load-today]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            const mi = Number(btn.getAttribute('data-load-today'));
            const m = activeDualData && activeDualData.models && activeDualData.models[mi];
            if (m && m.today_data) {
              applyTodayDataObject(m.today_data);
              renderAll();
            }
          });
        });

        // Bind Apply Scenario (loads that model's Today's Data + exact free Terminal Year + assumptions!)
        dualWrap.querySelectorAll('[data-apply-model]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            const mi = Number(btn.getAttribute('data-apply-model'));
            const sk = btn.getAttribute('data-apply-sc');
            const m = activeDualData && activeDualData.models && activeDualData.models[mi];
            const item = m && m.scenarios && m.scenarios[sk];
            if (!m || !item) return;
            if (m.today_data) applyTodayDataObject(m.today_data);
            if (F.horizon) F.horizon.value = String(item.horizon_years || 6);
            if (F.y1_g) F.y1_g.value = Number(item.y1_ebit_growth_pct).toFixed(1);
            if (F.y2_g) F.y2_g.value = Number(item.y2_ebit_growth_pct).toFixed(1);
            if (F.y3_g) F.y3_g.value = Number(item.y3_to_n_ebit_growth_pct).toFixed(1);
            if (F.reinv) F.reinv.value = Number(item.reinvestment_rate_pct).toFixed(1);
            if (F.term_g) F.term_g.value = Number(item.terminal_growth_pct).toFixed(2);
            renderAll();
          });
        });
      }

      function renderAll() {
        const isPl = REPORT_LANG === 'pl';
        const inp = readSimpleInputs();
        if (F.kd_view) F.kd_view.value = inp.pretax_cost_of_debt_pct.toFixed(2);
        const res = computeSimpleDcf(inp);
        lastComputedVal = res;
        const ccy = inp.currency;
        if (ccyTag) ccyTag.textContent = ccy + ' · M';

        if (heroWrap) {
          const up = res.upside;
          const upCls = up == null ? '' : (up >= 0 ? 'is-upside-pos' : 'is-upside-neg');
          const upValCls = up == null ? '' : (up >= 0 ? 'is-pos' : 'is-neg');
          const upText = up == null ? '—' : ((up >= 0 ? '+' : '') + up.toFixed(1) + '%');
          heroWrap.innerHTML =
            '<div class="dcf-hero-card is-iv">' +
              '<div class="dcf-hero-lbl">' + (isPl ? 'Wartość wewnętrzna' : 'Intrinsic Value') + '</div>' +
              '<div class="dcf-hero-val" id="dcf-out-iv">' + fmtNum(res.iv, 2) + ' ' + escHtml(ccy) + '</div>' +
            '</div>' +
            '<div class="dcf-hero-card ' + upCls + '">' +
              '<div class="dcf-hero-lbl">' + (isPl ? 'Potencjał vs rynek' : 'Upside vs Market') + '</div>' +
              '<div class="dcf-hero-val ' + upValCls + '" id="dcf-out-upside">' + upText + '</div>' +
            '</div>' +
            '<div class="dcf-hero-card is-wacc">' +
              '<div class="dcf-hero-lbl">WACC</div>' +
              '<div class="dcf-hero-val" id="dcf-out-wacc">' + res.waccPct.toFixed(2) + '%</div>' +
            '</div>' +
            '<div class="dcf-hero-card is-ev">' +
              '<div class="dcf-hero-lbl">Enterprise Value</div>' +
              '<div class="dcf-hero-val" id="dcf-out-ev">' + escHtml(fmtCompactM(res.ev, ccy)) + '</div>' +
            '</div>';
        }

        if (waccStrip) {
          waccStrip.innerHTML =
            '<span class="dcf-mini-pill">Ke: <strong>' + res.kePct.toFixed(2) + '%</strong></span>' +
            '<span class="dcf-mini-pill">' + (isPl ? 'Kd po podatku:' : 'After-tax Kd:') + ' <strong>' + res.kdAfterPct.toFixed(2) + '%</strong></span>' +
            '<span class="dcf-mini-pill">' + (isPl ? 'Struktura E/D:' : 'Weights E/D:') + ' <strong>' + res.wEPct.toFixed(0) + '% / ' + res.wDPct.toFixed(0) + '%</strong></span>' +
            '<span class="dcf-mini-pill is-accent">' + (isPl ? 'Dzisiejszy NOPAT:' : 'Today NOPAT:') + ' <strong>' + escHtml(fmtCompactM(res.nopatNow, ccy)) + '</strong></span>';
        }

        if (fcffBar) {
          const keepPct = Math.max(0, 100 - inp.reinv_pct);
          fcffBar.innerHTML = isPl
            ? ('<span>FCFF = NOPAT − Reinwestycje</span><strong>' + keepPct.toFixed(0) + '% NOPAT zostaje jako wolna gotówka (FCFF)</strong>')
            : ('<span>FCFF = NOPAT − Reinvestment</span><strong>' + keepPct.toFixed(0) + '% of NOPAT becomes free cash flow (FCFF)</strong>');
        }

        if (liveSensWrap) {
          liveSensWrap.innerHTML = buildSensitivityTableHtml(
            computeLiveSens(inp, res),
            isPl ? 'Twoja analiza wrażliwości (na żywo): WACC × g' : 'Live Sensitivity Matrix: WACC × Terminal g'
          );
        }

        if (bridgeGrid) {
          bridgeGrid.innerHTML =
            '<div class="dcf-bridge-step"><span class="dcf-bridge-k">' + (isPl ? '1. PV(FCFF Lata 1–' + inp.horizon_years + ')' : '1. PV(FCFF Y1–' + inp.horizon_years + ')') + '</span><span class="dcf-bridge-v">' + escHtml(fmtCompactM(res.pvExplicit, ccy)) + '</span></div>' +
            '<div class="dcf-bridge-step"><span class="dcf-bridge-k">' + (isPl ? '2. + PV(Wartość rezydualna)' : '2. + PV(Terminal Value)') + '</span><span class="dcf-bridge-v">' + escHtml(fmtCompactM(res.pvTv, ccy)) + '</span></div>' +
            '<div class="dcf-bridge-step"><span class="dcf-bridge-k">3. = Enterprise Value</span><span class="dcf-bridge-v">' + escHtml(fmtCompactM(res.ev, ccy)) + '</span></div>' +
            '<div class="dcf-bridge-step"><span class="dcf-bridge-k">' + (isPl ? '4. + Gotówka − Dług = Equity' : '4. + Cash − Debt = Equity') + '</span><span class="dcf-bridge-v">' + escHtml(fmtCompactM(res.equityVal, ccy)) + '</span></div>' +
            '<div class="dcf-bridge-step is-eq"><span class="dcf-bridge-k">' + (isPl ? '5. ÷ Akcje (' + fmtNum(inp.diluted_shares_m, 1) + 'M)' : '5. ÷ Shares (' + fmtNum(inp.diluted_shares_m, 1) + 'M)') + '</span><span class="dcf-bridge-v">' + fmtNum(res.iv, 2) + ' ' + escHtml(ccy) + '</span></div>';
        }

        if (cfBody) {
          const rowsHtml = res.rows.map(function(r) {
            return (
              '<tr>' +
                '<td><strong>' + (isPl ? 'Rok ' : 'Year ') + r.year + '</strong></td>' +
                '<td>' + (r.growthPct >= 0 ? '+' : '') + r.growthPct.toFixed(1) + '%</td>' +
                '<td>' + fmtNum(r.ebit, 1) + '</td>' +
                '<td>−' + fmtNum(r.taxAmt, 1) + '</td>' +
                '<td>' + fmtNum(r.nopat, 1) + '</td>' +
                '<td>−' + fmtNum(r.reinv, 1) + '</td>' +
                '<td><strong>' + fmtNum(r.fcff, 1) + '</strong></td>' +
                '<td>' + r.df.toFixed(3) + '</td>' +
                '<td><strong>' + fmtNum(r.pv, 1) + '</strong></td>' +
              '</tr>'
            );
          }).join('');
          const trm = res.termRow;
          const termHtml =
            '<tr class="dcf-terminal-row">' +
              '<td>Terminal (TV)</td>' +
              '<td>+' + trm.growthPct.toFixed(2) + '%</td>' +
              '<td>' + fmtNum(trm.ebit, 1) + '</td>' +
              '<td>−' + fmtNum(trm.taxAmt, 1) + '</td>' +
              '<td>' + fmtNum(trm.nopat, 1) + '</td>' +
              '<td>−' + fmtNum(trm.reinv, 1) + '</td>' +
              '<td><strong>TV: ' + fmtNum(trm.tv, 0) + '</strong></td>' +
              '<td>' + trm.df.toFixed(3) + '</td>' +
              '<td><strong>' + fmtNum(trm.pvTv, 1) + '</strong></td>' +
            '</tr>';
          cfBody.innerHTML = rowsHtml + termHtml;
        }
      }

      function setStatusPills(meta) {
        if (!statusBar) return;
        const pills = [];
        (meta && meta.warnings || []).forEach(function(w) {
          pills.push('<span class="dcf-pill-warn">' + escHtml(w) + '</span>');
        });
        if (meta && meta.error) pills.push('<span class="dcf-pill-err">' + escHtml(meta.error) + '</span>');
        if (meta && meta.info) pills.push('<span class="dcf-pill-info">' + escHtml(meta.info) + '</span>');
        statusBar.innerHTML = pills.join('');
      }

      function populateFromRecord(rec) {
        if (!rec || !rec.inputs) return;
        const inp = rec.inputs;
        activeSymbol = String(inp.symbol || rec.symbol || '').toUpperCase();
        activeCurrency = String(inp.currency || 'USD').toUpperCase();
        activeCompanyName = String(inp.company_name || activeSymbol);
        activeDomain = String(rec.domain || '');
        activeSector = String(inp.sector || 'Technology');
        activeCountry = String(inp.country_code || 'US');
        activeDualData = rec.ai_scenarios || null;

        const price = Number(inp.current_price || 100);
        const mcap = rec.market_cap_m != null ? Number(rec.market_cap_m) : (price * Number(inp.diluted_shares_m || 100));
        const ebit = rec.ebit_ttm_m != null ? Number(rec.ebit_ttm_m) : (Number(inp.revenue_ttm_m || 1000) * Number(inp.ebit_margin_ttm_pct || 20) / 100);
        const spread = rec.credit_spread_pct != null ? Number(rec.credit_spread_pct) : Math.max(0.5, Number(inp.pretax_cost_of_debt_pct || 5.3) - Number(inp.rf_pct || 4.25));
        const rating = String(rec.synthetic_rating || 'A');
        const reinv = rec.reinvestment_rate_pct != null ? Number(rec.reinvestment_rate_pct) : 25.0;

        if (F.price) F.price.value = price.toFixed(2);
        if (F.mcap) F.mcap.value = mcap.toFixed(1);
        if (F.debt) F.debt.value = Number(inp.total_debt_m || 0).toFixed(1);
        if (F.cash) F.cash.value = Number(inp.cash_m || 0).toFixed(1);
        if (F.ebit) F.ebit.value = ebit.toFixed(1);
        if (F.tax_eff) F.tax_eff.value = Number(inp.effective_tax_rate_pct || 19).toFixed(1);
        if (F.beta) F.beta.value = Number(inp.beta || 1.05).toFixed(2);
        if (F.rf) F.rf.value = Number(inp.rf_pct || 4.25).toFixed(2);
        if (F.erp) F.erp.value = Number(inp.erp_pct || DCF_DATA.us_implied_erp || 4.23).toFixed(2);
        if (F.rating && ratingMap.has(rating)) F.rating.value = rating;
        if (F.spread) F.spread.value = spread.toFixed(2);
        if (F.horizon) F.horizon.value = String(Number(inp.horizon_years || 6));
        if (F.y1_g) F.y1_g.value = Number(inp.y1_rev_growth_pct || 10).toFixed(1);
        if (F.y2_g) F.y2_g.value = Number(inp.y2_rev_growth_pct || 8).toFixed(1);
        if (F.y3_g) F.y3_g.value = Number(inp.y3_rev_growth_pct || 6).toFixed(1);
        if (F.reinv) F.reinv.value = reinv.toFixed(1);
        if (F.term_g) F.term_g.value = Number(inp.terminal_growth_pct || 2.5).toFixed(2);
        if (reinvHistEl) reinvHistEl.textContent = 'hist. ' + reinv.toFixed(0) + '%';

        // If saved Dual-AI or manual snapshot exists, hydrate calculator cleanly
        if (activeDualData && activeDualData.manual_snapshot) {
          const ms = activeDualData.manual_snapshot;
          if (ms.today) applyTodayDataObject(ms.today);
          if (ms.scenario) {
            if (F.horizon && ms.scenario.horizon_years != null) F.horizon.value = String(ms.scenario.horizon_years);
            if (F.y1_g && ms.scenario.y1_ebit_growth_pct != null) F.y1_g.value = Number(ms.scenario.y1_ebit_growth_pct).toFixed(1);
            if (F.y2_g && ms.scenario.y2_ebit_growth_pct != null) F.y2_g.value = Number(ms.scenario.y2_ebit_growth_pct).toFixed(1);
            if (F.y3_g && ms.scenario.y3_to_n_ebit_growth_pct != null) F.y3_g.value = Number(ms.scenario.y3_to_n_ebit_growth_pct).toFixed(1);
            if (F.term_g && ms.scenario.terminal_growth_pct != null) F.term_g.value = Number(ms.scenario.terminal_growth_pct).toFixed(2);
          }
        } else if (activeDualData && Array.isArray(activeDualData.models) && activeDualData.models[0]) {
          const neu = activeDualData.models[0].scenarios && activeDualData.models[0].scenarios.neutral;
          if (neu && F.horizon) F.horizon.value = String(neu.horizon_years || 6);
        }

        renderCompanyStrip();
        renderCompanyBanner();
        setStatusPills({ warnings: rec.warnings || [] });
        renderDualModels();
        renderAll();
      }

      async function loadYahooSymbol(symbolToLoad, forceRefresh) {
        const sym = String(symbolToLoad || '').trim().toUpperCase();
        if (!sym) return;
        const isPl = REPORT_LANG === 'pl';
        if (IS_DEMO) {
          const existing = catalogMap.get(sym);
          if (existing) populateFromRecord(existing);
          else setStatusPills({ warnings: [isPl ? 'Dodawanie nowych spółek działa w aplikacji desktopowej.' : 'Adding custom tickers requires the Desktop app.'] });
          return;
        }
        if (!window.pywebview || !window.pywebview.api) return;
        if (addBtn) { addBtn.disabled = true; addBtn.textContent = '…'; }
        setStatusPills({ info: (isPl ? 'Pobieranie danych dla ' : 'Loading data for ') + sym + '…' });
        try {
          let dcfObj = null;
          let qualEv = null;
          if (!forceRefresh && window.pywebview.api.add_company_ticker) {
            const res = await window.pywebview.api.add_company_ticker(sym);
            if (!res || !res.ok || !res.dcf) throw new Error((res && (res.dcf_error || res.error)) || 'Load failed.');
            dcfObj = res.dcf;
            qualEv = res.evidence;
          } else if (window.pywebview.api.fetch_dcf_fundamentals) {
            const res = await window.pywebview.api.fetch_dcf_fundamentals(sym, Boolean(forceRefresh));
            if (!res || !res.ok || !res.data) throw new Error((res && res.error) || 'Load failed.');
            dcfObj = res.data;
          }
          if (!dcfObj) return;
          const prevRec = catalogMap.get(sym);
          const rec = Object.assign({ loaded: true, ai_scenarios: (prevRec && prevRec.ai_scenarios) || null }, dcfObj);
          catalogMap.set(sym, rec);
          if (orderedSymbols.indexOf(sym) === -1) orderedSymbols.push(sym);
          if (customInp) customInp.value = '';
          populateFromRecord(rec);
          if (qualEv && window.__sptRegisterQualItem) window.__sptRegisterQualItem(sym, qualEv);
        } catch (err) {
          setStatusPills({ error: err && err.message ? err.message : String(err) });
        } finally {
          if (addBtn) { addBtn.disabled = false; addBtn.textContent = isPl ? '+ Dodaj' : '+ Add'; }
        }
      }

      window.__sptRegisterDcfItem = function(sym, dcfData) {
        const key = String(sym || '').toUpperCase();
        if (!key || !dcfData) return;
        if (!catalogMap.has(key)) orderedSymbols.push(key);
        const prev = catalogMap.get(key);
        catalogMap.set(key, Object.assign({ loaded: true, ai_scenarios: (prev && prev.ai_scenarios) || null }, dcfData));
        renderCompanyStrip();
      };

      window.__sptOpenDcfFromArchive = function(sym, savedEntry) {
        const key = String(sym || '').toUpperCase();
        if (!key) return;
        const existing = catalogMap.get(key);
        if (existing) {
          existing.ai_scenarios = savedEntry || existing.ai_scenarios;
          populateFromRecord(existing);
        } else if (!IS_DEMO) {
          loadYahooSymbol(key, false).then(function() {
            const loadedRec = catalogMap.get(key);
            if (loadedRec && savedEntry) {
              loadedRec.ai_scenarios = savedEntry;
              populateFromRecord(loadedRec);
            }
          });
        }
      };

      Object.keys(F).forEach(function(k) {
        const el = F[k];
        if (!el || el === F.kd_view) return;
        const evName = el.tagName === 'SELECT' ? 'change' : 'input';
        el.addEventListener(evName, function() {
          if (el === F.rating) {
            const sp = ratingMap.get(String(F.rating.value));
            if (sp != null && F.spread) F.spread.value = sp.toFixed(2);
          }
          renderAll();
        });
      });

      if (addBtn) {
        addBtn.addEventListener('click', function() {
          if (customInp && customInp.value.trim()) loadYahooSymbol(customInp.value.trim().toUpperCase(), false);
        });
      }
      if (customInp) {
        customInp.addEventListener('keydown', function(e) {
          if (e.key === 'Enter') {
            e.preventDefault();
            if (customInp.value.trim()) loadYahooSymbol(customInp.value.trim().toUpperCase(), false);
          }
        });
      }

      if (aiBtn) {
        aiBtn.addEventListener('click', async function() {
          const inp = readSimpleInputs();
          const isPl = REPORT_LANG === 'pl';
          if (IS_DEMO) {
            setStatusPills({ info: isPl ? 'Podgląd demo — w aplikacji desktopowej oba modele (Gemini 4 Neon XHigh i Opus 5.5 High) niezależnie badają sieć i raporty spółki.' : 'Demo preview — in Desktop mode both Gemini 4 Neon XHigh & Opus 5.5 High independently audit filings & forecasts.' });
            return;
          }
          if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.generate_dcf_ai_scenarios) {
            setStatusPills({ warnings: [isPl ? 'Audyt DCF AI działa w aplikacji desktopowej.' : 'Live Dual-AI DCF requires the Desktop app.'] });
            return;
          }
          aiBtn.disabled = true;
          aiBtn.textContent = isPl ? 'Neon XHigh + Opus 5.5 analizują spółkę…' : 'Neon XHigh + Opus 5.5 researching…';
          setStatusPills({ info: isPl ? 'Oba modele niezależnie weryfikują dane bieżące i budują scenariusze Bearish / Neutral / Bullish…' : 'Both models are independently verifying current data & building Bearish / Neutral / Bullish models…' });
          try {
            const payloadInp = Object.assign({}, inp, { domain: activeDomain });
            const res = await window.pywebview.api.generate_dcf_ai_scenarios(payloadInp, '', REPORT_LANG, '');
            if (!res || !res.ok || !res.result) throw new Error((res && res.error) || 'Dual-AI DCF failed.');
            activeDualData = res.result;
            const rec = catalogMap.get(activeSymbol);
            if (rec) rec.ai_scenarios = activeDualData;
            if (activeDualData.consensus_today) applyTodayDataObject(activeDualData.consensus_today);
            if (Array.isArray(activeDualData.models) && activeDualData.models[0]) {
              const neu = activeDualData.models[0].scenarios && activeDualData.models[0].scenarios.neutral;
              if (neu) {
                if (F.horizon) F.horizon.value = String(neu.horizon_years || 6);
                if (F.y1_g) F.y1_g.value = Number(neu.y1_ebit_growth_pct).toFixed(1);
                if (F.y2_g) F.y2_g.value = Number(neu.y2_ebit_growth_pct).toFixed(1);
                if (F.y3_g) F.y3_g.value = Number(neu.y3_to_n_ebit_growth_pct).toFixed(1);
                if (F.reinv) F.reinv.value = Number(neu.reinvestment_rate_pct).toFixed(1);
                if (F.term_g) F.term_g.value = Number(neu.terminal_growth_pct).toFixed(2);
              }
            }
            if (Array.isArray(res.archive)) {
              savedDcfArchive = res.archive.slice();
            } else {
              upsertLocalDcfArchive(activeDualData);
            }
            if (Array.isArray(res.archive) && window.__sptSyncDcfArchive) {
              window.__sptSyncDcfArchive(res.archive);
            }
            renderCompanyStrip();
            renderCompanyBanner();
            renderDualModels();
            renderAll();
            if (window.__sptNotifyCompanyAnalysisChanged) {
              window.__sptNotifyCompanyAnalysisChanged({
                symbol: activeSymbol,
                company_name: activeCompanyName,
                domain: activeDomain,
                currency: activeCurrency
              });
            }
            const warnList = Array.isArray(activeDualData.warnings) ? activeDualData.warnings : [];
            const stampTxt = activeDualData.saved_at
              ? ((isPl ? 'Automatycznie zapisano: ' : 'Auto-saved: ') + activeDualData.saved_at)
              : '';
            setStatusPills({ info: stampTxt, warnings: warnList });
          } catch (err) {
            setStatusPills({ error: err && err.message ? err.message : String(err) });
          } finally {
            aiBtn.disabled = false;
            aiBtn.textContent = isPl ? 'Audyt DCF: Gemini 4 Neon XHigh + Opus 5.5' : 'DCF Audit: Gemini 4 Neon XHigh + Opus 5.5';
          }
        });
      }

      if (saveBtn) {
        saveBtn.addEventListener('click', async function() {
          const isPl = REPORT_LANG === 'pl';
          const inp = readSimpleInputs();
          const val = computeSimpleDcf(inp);
          const payload = Object.assign({}, inp, {
            domain: activeDomain,
            currency: activeCurrency,
            company_name: activeCompanyName
          });
          if (!IS_DEMO && window.pywebview && window.pywebview.api && window.pywebview.api.save_dcf_manual) {
            saveBtn.disabled = true;
            try {
              const res = await window.pywebview.api.save_dcf_manual(activeSymbol, payload);
              if (res && res.ok && res.result) {
                activeDualData = res.result;
                const rec = catalogMap.get(activeSymbol);
                if (rec) rec.ai_scenarios = activeDualData;
                if (Array.isArray(res.archive)) savedDcfArchive = res.archive.slice();
                else upsertLocalDcfArchive(activeDualData);
                if (window.__sptNotifyCompanyAnalysisChanged) window.__sptNotifyCompanyAnalysisChanged();
                setStatusPills({ info: (isPl ? 'Zapisano model DCF: ' : 'Saved DCF snapshot: ') + (activeDualData.saved_at || '') });
                return;
              }
              throw new Error((res && res.error) || 'Save failed');
            } catch (err) {
              setStatusPills({ error: err && err.message ? err.message : String(err) });
              return;
            } finally {
              saveBtn.disabled = false;
            }
          }
          const nowIso = new Date().toISOString().slice(0, 16).replace('T', ' ');
          const snap = Object.assign({}, activeDualData || {}, {
            entry_id: 'dcf_' + activeSymbol + '_' + Date.now(),
            symbol: activeSymbol,
            company_name: activeCompanyName,
            domain: activeDomain,
            currency: activeCurrency,
            saved_at: nowIso,
            manual_snapshot: {
              today: {
                current_price: inp.current_price,
                market_cap_m: inp.market_cap_m,
                total_debt_m: inp.total_debt_m,
                cash_m: inp.cash_m,
                ebit_ttm_m: inp.ebit_ttm_m,
                effective_tax_rate_pct: inp.effective_tax_rate_pct,
                beta: inp.beta,
                rf_pct: inp.rf_pct,
                erp_pct: inp.erp_pct,
                credit_rating: inp.credit_rating,
                credit_spread_pct: inp.spread_pct,
                reinvestment_rate_pct: inp.reinv_pct
              },
              scenario: {
                horizon_years: inp.horizon_years,
                y1_ebit_growth_pct: inp.y1_g,
                y2_ebit_growth_pct: inp.y2_g,
                y3_to_n_ebit_growth_pct: inp.y3_g,
                terminal_growth_pct: inp.term_g
              },
              valuation: {
                intrinsic_value: val.iv,
                wacc_pct: val.waccPct,
                upside_pct: val.upside
              }
            }
          });
          activeDualData = snap;
          const rec = catalogMap.get(activeSymbol);
          if (rec) rec.ai_scenarios = snap;
          upsertLocalDcfArchive(snap);
          if (window.__sptNotifyCompanyAnalysisChanged) window.__sptNotifyCompanyAnalysisChanged();
          setStatusPills({ info: (isPl ? 'Zapisano model DCF: ' : 'Saved DCF snapshot: ') + nowIso });
        });
      }

      // Unified Company Analysis Hub Bridge API
      window.__sptDcf = {
        selectCompany: function(sym, savedOverride) {
          const key = String(sym || '').trim().toUpperCase();
          if (!key) return;
          const existing = catalogMap.get(key);
          if (existing) {
            if (savedOverride) existing.ai_scenarios = savedOverride;
            populateFromRecord(existing);
            if (!IS_DEMO && !existing.loaded && window.pywebview && window.pywebview.api && window.pywebview.api.fetch_dcf_fundamentals) {
              loadYahooSymbol(key, false);
            }
          }
        },
        registerCompany: function(sym, dcfData, savedOverride) {
          const key = String(sym || '').trim().toUpperCase();
          if (!key || !dcfData) return;
          if (!catalogMap.has(key)) orderedSymbols.push(key);
          const prev = catalogMap.get(key);
          const rec = Object.assign(
            { loaded: true, ai_scenarios: savedOverride || (prev && prev.ai_scenarios) || null },
            dcfData
          );
          catalogMap.set(key, rec);
          if (key === activeSymbol) populateFromRecord(rec);
        },
        getSummary: function(sym) {
          const key = String(sym || '').trim().toUpperCase();
          const rec = catalogMap.get(key);
          if (!rec) return null;
          const inp = rec.inputs || {};
          const sc = (key === activeSymbol ? activeDualData : rec.ai_scenarios) || null;
          const ccy = (sc && sc.currency) || inp.currency || 'USD';
          const px = Number(inp.current_price || 0);
          let iv = null;
          let upside = null;
          let savedAt = (sc && sc.saved_at) || '';
          if (key === activeSymbol && lastComputedVal && Number.isFinite(lastComputedVal.iv)) {
            iv = lastComputedVal.iv;
            upside = lastComputedVal.upside;
          } else if (sc && sc.manual_snapshot && sc.manual_snapshot.valuation) {
            iv = sc.manual_snapshot.valuation.intrinsic_value;
            upside = sc.manual_snapshot.valuation.upside_pct;
          } else if (sc && Array.isArray(sc.models) && sc.models[0] && sc.models[0].scenarios && sc.models[0].scenarios.neutral && sc.models[0].scenarios.neutral.valuation) {
            iv = sc.models[0].scenarios.neutral.valuation.intrinsic_value;
            upside = sc.models[0].scenarios.neutral.valuation.upside_pct;
          }
          return {
            saved: Boolean(savedAt),
            iv: iv,
            price: px,
            upsidePct: upside,
            currency: ccy,
            savedAt: savedAt
          };
        },
        getArchive: function() { return savedDcfArchive.slice(); },
        setArchive: function(arr) {
          if (Array.isArray(arr)) savedDcfArchive = arr.slice();
        },
        deleteLocalBySymbol: function(sym) {
          const key = String(sym || '').trim().toUpperCase();
          savedDcfArchive = savedDcfArchive.filter(function(e) { return String(e.symbol || '').toUpperCase() !== key; });
          const rec = catalogMap.get(key);
          if (rec) rec.ai_scenarios = null;
          if (key === activeSymbol) {
            activeDualData = null;
            renderDualModels();
          }
        }
      };

      const initialRec = catalogMap.get(activeSymbol) || (DCF_DATA.items && DCF_DATA.items[0]);
      if (initialRec) populateFromRecord(initialRec);
    })();
"""
