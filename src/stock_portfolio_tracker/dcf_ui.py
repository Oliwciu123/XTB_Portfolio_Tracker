"""Dual-Model Intrinsic Value Workbench (Operating FCFF DCF & Financial Institution Equity Valuation).

Visual hierarchy optimized for results-first clarity (all detailed arguments tucked behind
"Show rationale" / "Pokaż uzasadnienie" progressive disclosure controls):
1. Topbar + Saved date pill + Global "Show rationale" toggle + Dual-AI Audit / Save / Delete.
2. 4 Ultra-clean Hero KPI cards:
   - Operating companies: Intrinsic Value, Upside vs Market, WACC, Enterprise Value.
   - Financial institutions (equity-only): Intrinsic Value, Upside vs Market, Cost of Equity (k_e),
     Fair P/B vs Market P/B (zero EV/WACC/ROIC/FCFF).
3. Dual-Model AI Research Comparison (Gemini 4 Neon Extra High vs Claude Opus 5.5 High):
   - Classification Gate / Lifecycle Stage badge strip + Agreement pill.
   - Financial Market Cross-Check Strip (P/B vs Fair P/B, Implied ROE/k_e, Buyback Test, Capital Ratio).
   - Visual "Football Field" Valuation Range Chart + Consensus Averages & Probability Verdict.
   - Today's Data Discrepancies panel for 1-click human verification.
   - 2 Side-by-Side Independent Model Columns with Bearish / Neutral / Bullish results & Sensitivity
     Matrices (3x3 WACC x g for corporate; 5x5 k_e x ROE_term for financial institutions).
4. Clean 2-Section Interactive Calculator (auto-switched between Operating FCFF and Financial Equity)
   + Valuation Equation Bridge + Year-by-Year Projection Table.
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
  justify-content: flex-start;
  gap: 14px;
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
.dcf-wacc-strip { display: flex; flex-wrap: wrap; gap: 7px; padding-top: 4px; margin-top: auto; }
#dcf-live-sens { margin-top: auto; }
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

/* Valuation Bridge -> Single Big Visual Equation */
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
  margin-bottom: 14px;
}
.dcf-viz-head h3 { margin: 0; font-size: 14.5px; font-weight: 800; color: #0f172a; }
.dcf-eq-stage {
  display: flex;
  flex-wrap: wrap;
  align-items: stretch;
  justify-content: center;
  gap: 10px 8px;
  padding: 14px 14px;
  border-radius: 16px;
  background: linear-gradient(160deg, #f8fafd 0%, #ffffff 55%, #f0fdf9 100%);
  border: 1.5px solid rgba(15, 23, 42, 0.08);
}
.dcf-eq-numerator {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 8px;
  padding: 10px 12px;
  border-radius: 14px;
  background: #ffffff;
  border: 1.5px dashed rgba(79, 70, 229, 0.26);
  flex: 1 1 480px;
}
.dcf-eq-num-terms {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 6px;
}
.dcf-eq-num-sub {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 8px 16px;
  padding-top: 6px;
  border-top: 1px solid rgba(15, 23, 42, 0.07);
  font-size: 11.4px;
  font-weight: 700;
  color: #475569;
  font-variant-numeric: tabular-nums;
}
.dcf-eq-num-sub strong { color: #0f172a; font-weight: 850; }
.dcf-eq-term {
  padding: 8px 11px;
  border-radius: 11px;
  background: #f8fafd;
  border: 1px solid rgba(15, 23, 42, 0.09);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 2px;
  min-width: 96px;
  text-align: center;
}
.dcf-eq-term.is-shares {
  background: #ffffff;
  border-color: rgba(79, 70, 229, 0.24);
  padding: 10px 14px;
  min-width: 112px;
}
.dcf-eq-k {
  font-size: 10px;
  font-weight: 800;
  color: #64748b;
  text-transform: uppercase;
  letter-spacing: 0.04em;
}
.dcf-eq-v {
  font-size: 14.5px;
  font-weight: 850;
  color: #0f172a;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.dcf-eq-op {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 20px;
  font-weight: 900;
  color: #6366f1;
  padding: 0 2px;
  user-select: none;
}
.dcf-eq-op.is-big {
  font-size: 26px;
  color: #059669;
  padding: 0 4px;
}
.dcf-eq-result {
  position: relative;
  overflow: hidden;
  padding: 14px 22px;
  border-radius: 16px;
  background: linear-gradient(135deg, #ecfdf5 0%, #e0f2fe 56%, #eef2ff 100%);
  border: 2px solid #10b981;
  box-shadow: 0 14px 30px -14px rgba(5, 150, 105, 0.45);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 4px;
  min-width: 210px;
  text-align: center;
}
.dcf-eq-result.is-neg {
  background: linear-gradient(135deg, #fff1f2 0%, #fef2f2 56%, #eef2ff 100%);
  border-color: #f43f5e;
  box-shadow: 0 14px 30px -14px rgba(225, 29, 72, 0.36);
}
.dcf-eq-res-lbl {
  font-size: 10.5px;
  font-weight: 850;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: #047857;
}
.dcf-eq-result.is-neg .dcf-eq-res-lbl { color: #be123c; }
.dcf-eq-res-val {
  font-size: clamp(25px, 2.4vw, 32px);
  font-weight: 900;
  letter-spacing: -0.03em;
  line-height: 1.08;
  color: #064e3b;
  font-variant-numeric: tabular-nums;
  white-space: nowrap;
}
.dcf-eq-result.is-neg .dcf-eq-res-val { color: #9f1239; }
.dcf-eq-res-up {
  font-size: 12px;
  font-weight: 800;
  padding: 2px 10px;
  border-radius: 999px;
  background: rgba(5, 150, 105, 0.14);
  color: #047857;
  font-variant-numeric: tabular-nums;
}
.dcf-eq-result.is-neg .dcf-eq-res-up {
  background: rgba(225, 29, 72, 0.14);
  color: #be123c;
}
.dcf-terminal-row { background: #f0f4ff !important; font-weight: 750; }

/* AI-Declared Lifecycle Stage & Model Agreement Strip */
.dcf-ai-stage-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 14px;
  padding: 11px 16px;
  margin-bottom: 14px;
  border-radius: 14px;
  background: linear-gradient(145deg, #f8faff 0%, #f0fdf9 100%);
  border: 1.5px solid rgba(5, 150, 105, 0.28);
}
.dcf-ai-stage-bar.is-disagreed {
  background: linear-gradient(145deg, #fffbeb 0%, #fff1f2 100%);
  border-color: rgba(245, 158, 11, 0.45);
}
.dcf-ai-stage-left {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.dcf-ai-stage-k {
  font-size: 11px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: #475569;
}
.dcf-ai-stage-pill {
  display: inline-flex;
  align-items: center;
  padding: 4px 12px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 850;
  letter-spacing: 0.02em;
  color: #ffffff;
  background: linear-gradient(135deg, #4f46e5, #0284c7);
}
.dcf-ai-stage-pill.is-startup { background: linear-gradient(135deg, #db2777, #9333ea); }
.dcf-ai-stage-pill.is-growth { background: linear-gradient(135deg, #4f46e5, #0284c7); }
.dcf-ai-stage-pill.is-mature { background: linear-gradient(135deg, #059669, #0891b2); }
.dcf-ai-stage-pill.is-decline { background: linear-gradient(135deg, #d97706, #e11d48); }
.dcf-ai-stage-pill.is-neon { background: linear-gradient(135deg, #0284c7, #0891b2); }
.dcf-ai-stage-pill.is-opus { background: linear-gradient(135deg, #7c3aed, #db2777); }
.dcf-ai-stage-vs { font-size: 11.5px; font-weight: 800; color: #64748b; }
.dcf-ai-stage-consensus {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 11px;
  border-radius: 999px;
  font-size: 11.8px;
  font-weight: 800;
}
.dcf-ai-stage-consensus.is-agreed {
  background: #ecfdf5;
  color: #047857;
  border: 1px solid #a7f3d0;
}
.dcf-ai-stage-consensus.is-disagreed {
  background: #fef3c7;
  color: #92400e;
  border: 1px solid #fcd34d;
}

/* Clean Empty State for Unanalyzed Companies */
.dcf-empty-state[hidden],
.qual-date-pill[hidden],
.ca-mon-btn[hidden],
.qual-save-btn[hidden] {
  display: none !important;
}
.dcf-empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 10px;
  padding: 44px 24px;
  border-radius: 18px;
  background: linear-gradient(160deg, #f8fafd 0%, #ffffff 56%, #f0f9ff 100%);
  border: 1.5px dashed rgba(79, 70, 229, 0.28);
}
.dcf-empty-state.is-qual {
  background: linear-gradient(160deg, #fdf2f8 0%, #ffffff 56%, #f5f3ff 100%);
  border-color: rgba(219, 39, 119, 0.28);
}
.dcf-empty-icon {
  width: 52px;
  height: 52px;
  border-radius: 16px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: linear-gradient(135deg, rgba(8, 145, 178, 0.14), rgba(79, 70, 229, 0.14));
  color: #4f46e5;
}
.dcf-empty-state.is-qual .dcf-empty-icon {
  background: linear-gradient(135deg, rgba(219, 39, 119, 0.14), rgba(124, 58, 237, 0.14));
  color: #db2777;
}
.dcf-empty-icon svg { width: 26px; height: 26px; }
.dcf-empty-state h3 {
  margin: 2px 0 0;
  font-size: 17px;
  font-weight: 850;
  color: #0f172a;
}
.dcf-empty-state p {
  margin: 0;
  max-width: 520px;
  font-size: 13px;
  line-height: 1.5;
  color: #64748b;
}
.dcf-empty-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 10px;
  margin-top: 6px;
}
.dcf-empty-manual-btn {
  appearance: none;
  border: 1px solid rgba(15, 23, 42, 0.14);
  background: #ffffff;
  color: #475569;
  border-radius: 10px;
  padding: 8px 14px;
  font-family: inherit;
  font-size: 12.2px;
  font-weight: 700;
  cursor: pointer;
  transition: border-color 0.14s ease, color 0.14s ease;
}
.dcf-empty-manual-btn:hover { border-color: #4f46e5; color: #312e81; }

.dcf-model-lc-pill {
  font-size: 10.4px;
  font-weight: 800;
  padding: 2px 8px;
  border-radius: 999px;
  background: #eef2ff;
  color: #3730a3;
  text-transform: uppercase;
  letter-spacing: 0.03em;
}
.dcf-model-lc-note {
  font-size: 11.4px;
  line-height: 1.4;
  color: #475569;
  padding: 6px 9px;
  border-radius: 9px;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.07);
}
.dcf-sc-prob {
  font-size: 10.8px;
  font-weight: 800;
  padding: 2px 7px;
  border-radius: 999px;
  background: #f1f5f9;
  color: #475569;
  font-variant-numeric: tabular-nums;
}
#dcf-cashflow-table td.dcf-tax-climb { color: #0284c7; font-weight: 750; }
#dcf-cashflow-table td.dcf-tax-shield { color: #059669; font-weight: 750; }

/* Dual-AI Consensus Averages & Probability Verdict Panel */
.dcf-consensus-card {
  border-radius: 16px;
  padding: 16px 18px;
  margin-bottom: 16px;
  background: linear-gradient(155deg, #f8faff 0%, #ffffff 55%, #f3fdf9 100%);
  border: 1.5px solid rgba(79, 70, 229, 0.24);
  display: flex;
  flex-direction: column;
  gap: 13px;
}
.dcf-cons-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 14px;
}
.dcf-cons-title-wrap {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.dcf-cons-title {
  margin: 0;
  font-size: 14.5px;
  font-weight: 850;
  color: #0f172a;
}
.dcf-cons-verdict-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 11px;
  border-radius: 999px;
  font-size: 11.6px;
  font-weight: 800;
  background: #eef2ff;
  color: #3730a3;
  border: 1px solid #c7d2fe;
}
.dcf-cons-verdict-badge.is-bear { background: #fff1f2; color: #be123c; border-color: #fecdd3; }
.dcf-cons-verdict-badge.is-neutral { background: #eef2ff; color: #3730a3; border-color: #c7d2fe; }
.dcf-cons-verdict-badge.is-bull { background: #ecfdf5; color: #047857; border-color: #a7f3d0; }
.dcf-cons-expected {
  display: inline-flex;
  align-items: baseline;
  gap: 8px;
  padding: 6px 13px;
  border-radius: 12px;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.1);
}
.dcf-cons-exp-lbl {
  font-size: 11px;
  font-weight: 750;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: #64748b;
}
.dcf-cons-exp-val {
  font-size: 16px;
  font-weight: 900;
  color: #0f172a;
  font-variant-numeric: tabular-nums;
}
.dcf-cons-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}
.dcf-cons-sc-card {
  background: #ffffff;
  border: 1.5px solid rgba(15, 23, 42, 0.09);
  border-radius: 13px;
  padding: 12px 14px;
  display: flex;
  flex-direction: column;
  gap: 7px;
}
.dcf-cons-sc-card.is-top-prob {
  border-color: #4f46e5;
  box-shadow: 0 8px 20px -14px rgba(79, 70, 229, 0.45);
}
.dcf-cons-sc-card.is-top-prob.is-bull { border-color: #059669; box-shadow: 0 8px 20px -14px rgba(5, 150, 105, 0.4); }
.dcf-cons-sc-card.is-top-prob.is-bear { border-color: #e11d48; box-shadow: 0 8px 20px -14px rgba(225, 29, 72, 0.4); }
.dcf-cons-sc-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.dcf-cons-sc-prob {
  font-size: 13px;
  font-weight: 850;
  color: #0f172a;
  font-variant-numeric: tabular-nums;
}
.dcf-cons-sc-iv-row {
  display: flex;
  align-items: baseline;
  gap: 8px;
}
.dcf-cons-sc-iv {
  font-size: 19px;
  font-weight: 900;
  color: #0f172a;
  font-variant-numeric: tabular-nums;
}
.dcf-cons-prob-track {
  width: 100%;
  height: 5px;
  border-radius: 999px;
  background: #e2e8f0;
  overflow: hidden;
}
.dcf-cons-prob-fill {
  height: 100%;
  border-radius: 999px;
  background: linear-gradient(90deg, #4f46e5, #06b6d4);
}
.dcf-cons-sc-card.is-bear .dcf-cons-prob-fill { background: linear-gradient(90deg, #f43f5e, #fb7185); }
.dcf-cons-sc-card.is-bull .dcf-cons-prob-fill { background: linear-gradient(90deg, #059669, #10b981); }
.dcf-cons-sc-split {
  font-size: 11.4px;
  font-weight: 600;
  color: #64748b;
  font-variant-numeric: tabular-nums;
}
.dcf-cons-reasons {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.dcf-cons-reason-box {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.08);
  border-radius: 11px;
  padding: 10px 12px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.dcf-cons-reason-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  font-size: 11.6px;
  font-weight: 800;
  color: #1e293b;
}
.dcf-cons-reason-txt {
  font-size: 12px;
  line-height: 1.45;
  color: #475569;
}

@media (max-width: 1180px) {
  .dcf-models-grid, .dcf-two-col, .dcf-cons-grid, .dcf-cons-reasons { grid-template-columns: 1fr; }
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
        "Audyt wyceny: Gemini 4 Neon XHigh + Opus 5.5"
        if is_pl
        else "Valuation Audit: Gemini 4 Neon XHigh + Opus 5.5"
    )
    rat_lbl = "Pokaż uzasadnienie" if is_pl else "Show rationale"
    save_lbl = "Zapisz" if is_pl else "Save"
    del_lbl = "Usuń wycenę" if is_pl else "Delete valuation"

    fin_model_options = (
        "<option value='excess_return'>Excess Return (Residual Income)</option>"
        f"<option value='ddm'>{'DDM (Dywidendy + Skupy)' if is_pl else 'Total Payout DDM'}</option>"
        f"<option value='reg_fcfe'>{'Regulacyjny FCFE' if is_pl else 'Regulatory FCFE'}</option>"
        f"<option value='multistage_fintech'>{'Wieloetapowy Equity (5–10 lat)' if is_pl else 'Multi-Stage Equity (5–10y)'}</option>"
    )

    return (
        "<div id='dcf' class='ca-subpanel' hidden>"
        "<div class='panel-block dcf-studio-panel' id='dcf-studio-panel'>"
        "<div class='dcf-topbar'>"
        "<div class='dcf-topbar-left'>"
        f"<span class='dcf-badge' id='dcf-mode-badge'>{html_lib.escape(badge_lbl)}</span>"
        "<span class='qual-date-pill' id='dcf-saved-date-pill' hidden></span>"
        "</div>"
        "<div class='dcf-topbar-right'>"
        f"<button type='button' id='dcf-rationale-toggle' class='rationale-toggle-btn' aria-expanded='false' hidden>{html_lib.escape(rat_lbl)}</button>"
        f"<button type='button' id='dcf-ai-btn' class='dcf-ai-btn'>{html_lib.escape(ai_lbl)}</button>"
        f"<button type='button' id='dcf-save-btn' class='qual-save-btn'>{html_lib.escape(save_lbl)}</button>"
        f"<button type='button' id='dcf-delete-btn' class='ca-mon-btn is-del' hidden>{html_lib.escape(del_lbl)}</button>"
        "</div>"
        "</div>"
        "<div id='dcf-status-bar' class='dcf-status-bar' role='status' aria-live='polite'></div>"
        "<div id='dcf-empty-state' class='dcf-empty-state' hidden></div>"
        "<div id='dcf-content-body'>"
        "<div id='dcf-hero-kpis' class='dcf-hero-grid'></div>"
        "<div id='dcf-fin-crosscheck' class='dcf-fin-cc-wrap' hidden></div>"
        # Dual-Model AI Comparison: Stage/Classification + Football Field + Consensus + Discrepancies + 2 Models
        "<div id='dcf-dual-wrap'></div>"
        # Operating Company Interactive Calculator (FCFF)
        "<div class='dcf-two-col' id='dcf-corp-calc'>"
        # Section 1: Baseline Inputs
        "<div class='dcf-card is-now' id='dcf-section-now'>"
        "<div class='dcf-card-head'>"
        f"<h3>{html_lib.escape('Dane bazowe' if is_pl else 'Baseline Inputs')}</h3>"
        "<span class='dcf-card-tag' id='dcf-ccy-tag'>USD · M</span>"
        "</div>"
        "<div class='dcf-fields'>"
        f"<div class='dcf-field'><label for='dcf-price'>{'Cena bieżąca' if is_pl else 'Current Price'}</label><input type='number' step='0.01' id='dcf-price'></div>"
        f"<div class='dcf-field'><label for='dcf-mcap'>{'Kapitalizacja (M)' if is_pl else 'Market Cap (M)'}</label><input type='number' step='10' id='dcf-mcap'></div>"
        f"<div class='dcf-field'><label for='dcf-debt'>{'Dług (M)' if is_pl else 'Total Debt (M)'}</label><input type='number' step='10' id='dcf-debt'></div>"
        f"<div class='dcf-field'><label for='dcf-cash'>{'Gotówka (M)' if is_pl else 'Cash (M)'}</label><input type='number' step='10' id='dcf-cash'></div>"
        f"<div class='dcf-field'><label for='dcf-rev'>{'Przychody TTM (M)' if is_pl else 'Revenue TTM (M)'}</label><input type='number' step='10' id='dcf-rev'></div>"
        f"<div class='dcf-field'><label for='dcf-margin-now'>{'Marża EBIT %' if is_pl else 'EBIT Margin %'}</label><input type='number' step='0.5' id='dcf-margin-now'></div>"
        f"<div class='dcf-field'><label for='dcf-tax-eff'>{'Podatek efektywny %' if is_pl else 'Effective Tax %'}</label><input type='number' step='0.1' id='dcf-tax-eff'></div>"
        f"<div class='dcf-field'><label for='dcf-tax-marg'>{'Podatek docelowy (peers) %' if is_pl else 'Target Tax (Peers) %'}</label><input type='number' step='0.5' id='dcf-tax-marg'></div>"
        f"<div class='dcf-field'><label for='dcf-nol'>{'Strata NOL (M)' if is_pl else 'NOL Carryforward (M)'}</label><input type='number' step='10' min='0' id='dcf-nol'></div>"
        "</div>"
        "<div class='dcf-subbox'>"
        f"<div class='dcf-subbox-title'><span>{'WACC i struktura kapitału' if is_pl else 'WACC & Capital Structure'}</span></div>"
        "<div class='dcf-fields'>"
        "<div class='dcf-field'><label for='dcf-beta'>Levered Beta</label><input type='number' step='0.05' id='dcf-beta'></div>"
        "<div class='dcf-field'><label for='dcf-rf'>Risk-Free Rf %</label><input type='number' step='0.05' id='dcf-rf'></div>"
        "<div class='dcf-field'><label for='dcf-erp'>ERP %</label><input type='number' step='0.05' id='dcf-erp'></div>"
        f"<div class='dcf-field'><label for='dcf-rating'>{'Rating długu' if is_pl else 'Credit Rating'}</label><select id='dcf-rating'>{rating_options}</select></div>"
        f"<div class='dcf-field'><label for='dcf-spread'>{'Spread %' if is_pl else 'Credit Spread %'}</label><input type='number' step='0.05' id='dcf-spread'></div>"
        f"<div class='dcf-field'><label for='dcf-kd-view'>{'Koszt długu Kd %' if is_pl else 'Cost of Debt Kd %'}</label><input type='number' step='0.05' id='dcf-kd-view' readonly></div>"
        "</div>"
        "</div>"
        "</div>"
        # Section 2: Forecast Assumptions
        "<div class='dcf-card is-forecast' id='dcf-section-forecast'>"
        "<div class='dcf-card-head'>"
        f"<h3>{html_lib.escape('Założenia prognozy' if is_pl else 'Forecast Assumptions')}</h3>"
        "</div>"
        "<div class='dcf-fields cols-2'>"
        f"<div class='dcf-field'><label for='dcf-horizon'>{'Rok terminalny (lata)' if is_pl else 'Terminal Year (years)'}</label><input type='number' step='1' min='3' max='15' id='dcf-horizon'></div>"
        f"<div class='dcf-field'><label for='dcf-term-g'>{'Wzrost wieczysty g (%)' if is_pl else 'Terminal Growth g (%)'}</label><input type='number' step='0.1' id='dcf-term-g'></div>"
        f"<div class='dcf-field'><label for='dcf-y1-g'>{'Wzrost przych. R1 (%)' if is_pl else 'Revenue Growth Y1 (%)'}</label><input type='number' step='0.5' id='dcf-y1-g'></div>"
        f"<div class='dcf-field'><label for='dcf-y2-g'>{'Wzrost przych. R2 (%)' if is_pl else 'Revenue Growth Y2 (%)'}</label><input type='number' step='0.5' id='dcf-y2-g'></div>"
        f"<div class='dcf-field'><label for='dcf-y3-g'>{'Wzrost przych. R3 (%)' if is_pl else 'Revenue Growth Y3 (%)'}</label><input type='number' step='0.5' id='dcf-y3-g'></div>"
        f"<div class='dcf-field'><label for='dcf-target-margin'>{'Docelowa marża EBIT (%)' if is_pl else 'Target EBIT Margin (%)'}</label><input type='number' step='0.5' id='dcf-target-margin'></div>"
        "<div class='dcf-field'><label for='dcf-stc'>Sales / Capital</label><input type='number' step='0.1' min='0.35' max='10' id='dcf-stc'></div>"
        f"<div class='dcf-field'><label for='dcf-term-roic'>{'Terminalny ROIC (%)' if is_pl else 'Terminal ROIC (%)'}</label><input type='number' step='0.5' min='3' max='50' id='dcf-term-roic'></div>"
        "</div>"
        "<div id='dcf-live-sens'></div>"
        "</div>"
        "</div>"
        # Financial Institution Interactive Calculator (Equity-Only — ZERO EV/WACC/ROIC/FCFF)
        "<div class='dcf-two-col' id='dcf-fin-calc' hidden>"
        "<div class='dcf-card is-now' id='dcf-fin-section-now'>"
        "<div class='dcf-card-head'>"
        f"<h3>{html_lib.escape('Kapitał i regulacje (Equity)' if is_pl else 'Capital & Regulatory Inputs (Equity)')}</h3>"
        "<span class='dcf-card-tag' id='fin-ccy-tag'>USD · M</span>"
        "</div>"
        "<div class='dcf-fields'>"
        f"<div class='dcf-field'><label for='fin-price'>{'Cena bieżąca' if is_pl else 'Current Price'}</label><input type='number' step='0.01' id='fin-price'></div>"
        f"<div class='dcf-field'><label for='fin-mcap'>{'Kapitalizacja (M)' if is_pl else 'Market Cap (M)'}</label><input type='number' step='10' id='fin-mcap'></div>"
        f"<div class='dcf-field'><label for='fin-bv'>{'Wartość księg. BV (M)' if is_pl else 'Book Value BV (M)'}</label><input type='number' step='10' id='fin-bv'></div>"
        f"<div class='dcf-field'><label for='fin-tbv'>{'Tangible BV (M)' if is_pl else 'Tangible BV (M)'}</label><input type='number' step='10' id='fin-tbv'></div>"
        f"<div class='dcf-field'><label for='fin-roe-norm'>{'Znorm. ROE %' if is_pl else 'Normalized ROE %'}</label><input type='number' step='0.2' id='fin-roe-norm'></div>"
        f"<div class='dcf-field'><label for='fin-payout-now'>{'Wypłaty (Dyw+Skup) %' if is_pl else 'Total Payout %'}</label><input type='number' step='1' min='0' max='95' id='fin-payout-now'></div>"
        f"<div class='dcf-field'><label for='fin-cap-cur'>{'CET1 / Solvency %' if is_pl else 'Capital Ratio %'}</label><input type='number' step='0.1' id='fin-cap-cur'></div>"
        f"<div class='dcf-field'><label for='fin-cap-tgt'>{'Cel kapitałowy %' if is_pl else 'Target Ratio %'}</label><input type='number' step='0.1' id='fin-cap-tgt'></div>"
        f"<div class='dcf-field'><label for='fin-exc-cap'>{'Nadwyżka/Niedobór (M)' if is_pl else 'Excess/Shortfall (M)'}</label><input type='number' step='10' id='fin-exc-cap'></div>"
        "</div>"
        "<div class='dcf-subbox'>"
        f"<div class='dcf-subbox-title'><span>{'Koszt kapitału własnego k_e (bezpośrednia β_E)' if is_pl else 'Cost of Equity k_e (Direct β_E CAPM)'}</span></div>"
        "<div class='dcf-fields'>"
        f"<div class='dcf-field'><label for='fin-beta'>{'Beta kapitału β_E' if is_pl else 'Direct Equity β_E'}</label><input type='number' step='0.05' id='fin-beta'></div>"
        "<div class='dcf-field'><label for='fin-rf'>Risk-Free Rf %</label><input type='number' step='0.05' id='fin-rf'></div>"
        "<div class='dcf-field'><label for='fin-erp'>ERP %</label><input type='number' step='0.05' id='fin-erp'></div>"
        "<div class='dcf-field'><label for='fin-crp'>CRP %</label><input type='number' step='0.05' min='0' id='fin-crp'></div>"
        f"<div class='dcf-field'><label for='fin-model'>{'Model Equity' if is_pl else 'Equity Model'}</label><select id='fin-model'>{fin_model_options}</select></div>"
        f"<div class='dcf-field'><label for='fin-ke-view'>{'Koszt kapitału k_e %' if is_pl else 'Cost of Equity k_e %'}</label><input type='number' step='0.05' id='fin-ke-view' readonly></div>"
        "</div>"
        "</div>"
        "</div>"
        "<div class='dcf-card is-forecast' id='dcf-fin-section-forecast'>"
        "<div class='dcf-card-head'>"
        f"<h3>{html_lib.escape('Założenia prognozy Equity' if is_pl else 'Equity Forecast Assumptions')}</h3>"
        "</div>"
        "<div class='dcf-fields cols-3'>"
        f"<div class='dcf-field'><label for='fin-horizon'>{'Horyzont (lata)' if is_pl else 'Horizon (years)'}</label><input type='number' step='1' min='3' max='15' id='fin-horizon'></div>"
        f"<div class='dcf-field'><label for='fin-term-g'>{'Wzrost wieczysty g (%)' if is_pl else 'Terminal g (%)'}</label><input type='number' step='0.1' id='fin-term-g'></div>"
        f"<div class='dcf-field'><label for='fin-exp-payout'>{'Payout w prognozie %' if is_pl else 'Explicit Payout %'}</label><input type='number' step='1' min='0' max='95' id='fin-exp-payout'></div>"
        f"<div class='dcf-field'><label for='fin-y1-roe'>{'ROE Rok 1 (%)' if is_pl else 'ROE Year 1 (%)'}</label><input type='number' step='0.2' id='fin-y1-roe'></div>"
        f"<div class='dcf-field'><label for='fin-y2-roe'>{'ROE Rok 2 (%)' if is_pl else 'ROE Year 2 (%)'}</label><input type='number' step='0.2' id='fin-y2-roe'></div>"
        f"<div class='dcf-field'><label for='fin-y3-roe'>{'ROE Rok 3 (%)' if is_pl else 'ROE Year 3 (%)'}</label><input type='number' step='0.2' id='fin-y3-roe'></div>"
        f"<div class='dcf-field'><label for='fin-term-roe'>{'ROE terminalne (%)' if is_pl else 'Terminal ROE (%)'}</label><input type='number' step='0.2' id='fin-term-roe'></div>"
        f"<div class='dcf-field'><label for='fin-lockout'>{'Blokada wypłat (lata)' if is_pl else 'Shortfall Lockout (y)'}</label><input type='number' step='1' min='0' max='6' id='fin-lockout'></div>"
        f"<div class='dcf-field'><label for='fin-dilution'>{'Rozwodnienie akcji %' if is_pl else 'Share Dilution %'}</label><input type='number' step='0.5' min='0' max='40' id='fin-dilution'></div>"
        "</div>"
        "<div id='fin-live-sens'></div>"
        "</div>"
        "</div>"
        # Valuation Bridge -> Single Big Equation
        "<div class='dcf-viz-card'>"
        "<div class='dcf-viz-head'>"
        f"<h3 id='dcf-bridge-heading'>{html_lib.escape('Wartość przedsiębiorstwa i akcji' if is_pl else 'Enterprise to Per-Share Value')}</h3>"
        "</div>"
        "<div id='dcf-bridge-grid' class='dcf-eq-stage'></div>"
        "</div>"
        # Projection Table (adapts columns for Corporate FCFF vs Financial Equity)
        "<div class='dcf-viz-card' style='margin-bottom:0;'>"
        "<div class='dcf-viz-head'>"
        f"<h3 id='dcf-table-heading'>{html_lib.escape('Projekcja FCFF' if is_pl else 'FCFF Projection')}</h3>"
        "</div>"
        "<div class='table-wrap' data-no-collapse='1'>"
        "<table class='data' id='dcf-cashflow-table'>"
        f"<thead id='dcf-cashflow-head'><tr><th>{'Rok' if is_pl else 'Year'}</th><th>{'Przychody' if is_pl else 'Revenue'}</th><th>{'Wzrost' if is_pl else 'Growth'}</th><th>{'Marża EBIT' if is_pl else 'EBIT %'}</th><th>EBIT</th><th>{'Podatek %' if is_pl else 'Tax %'}</th><th>NOPAT</th><th>{'Reinwestycje' if is_pl else 'Reinv.'}</th><th>FCFF</th><th>WACC</th><th>PV(FCFF)</th></tr></thead>"
        "<tbody></tbody>"
        "</table>"
        "</div>"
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
      const modeBadgeEl = document.getElementById('dcf-mode-badge');
      const ratToggleBtn = document.getElementById('dcf-rationale-toggle');
      const aiBtn = document.getElementById('dcf-ai-btn');
      const saveBtn = document.getElementById('dcf-save-btn');
      const deleteBtn = document.getElementById('dcf-delete-btn');
      const statusBar = document.getElementById('dcf-status-bar');
      const savedDatePill = document.getElementById('dcf-saved-date-pill');
      const contentBody = document.getElementById('dcf-content-body');
      const emptyStateEl = document.getElementById('dcf-empty-state');
      const heroWrap = document.getElementById('dcf-hero-kpis');
      const finCrossWrap = document.getElementById('dcf-fin-crosscheck');
      const dualWrap = document.getElementById('dcf-dual-wrap');
      const corpCalcWrap = document.getElementById('dcf-corp-calc');
      const finCalcWrap = document.getElementById('dcf-fin-calc');
      const ccyTag = document.getElementById('dcf-ccy-tag');
      const finCcyTag = document.getElementById('fin-ccy-tag');
      const liveSensWrap = document.getElementById('dcf-live-sens');
      const finLiveSensWrap = document.getElementById('fin-live-sens');
      const bridgeHeading = document.getElementById('dcf-bridge-heading');
      const bridgeGrid = document.getElementById('dcf-bridge-grid');
      const tableHeading = document.getElementById('dcf-table-heading');
      const cfHead = document.getElementById('dcf-cashflow-head');
      const cfBody = document.querySelector('#dcf-cashflow-table tbody');

      const LIFECYCLE_META = DCF_DATA.lifecycle_stages || {
        startup: { en: 'Startup', pl: 'Startup', default_horizon: 10, margin_conv_ratio: 0.75, fade_beta: true, target_beta: 1.10, target_spread_pct: 1.21, target_debt_weight_pct: 15.0, roic_spread_pct: 1.5 },
        growth: { en: 'Growth', pl: 'Growth', default_horizon: 8, margin_conv_ratio: 0.65, fade_beta: true, target_beta: 1.05, target_spread_pct: 0.92, target_debt_weight_pct: 12.0, roic_spread_pct: 3.0 },
        mature: { en: 'Mature', pl: 'Mature', default_horizon: 6, margin_conv_ratio: 0.50, fade_beta: false, target_beta: 1.00, target_spread_pct: 0.92, target_debt_weight_pct: 0.0, roic_spread_pct: 2.5 },
        decline: { en: 'Decline', pl: 'Decline', default_horizon: 4, margin_conv_ratio: 0.50, fade_beta: false, target_beta: 1.00, target_spread_pct: 1.47, target_debt_weight_pct: 0.0, roic_spread_pct: 0.0 }
      };
      const FIN_ENTITY_META = DCF_DATA.financial_entity_types || {
        commercial_bank: { en: 'Commercial / Retail Bank', pl: 'Bank komercyjny / detaliczny' },
        insurer: { en: 'Insurer / Reinsurer', pl: 'Ubezpieczyciel / Reasekurator' },
        investment_bank_broker: { en: 'Investment Bank / Broker', pl: 'Bank inwestycyjny / Broker' },
        balance_sheet_fintech: { en: 'Credit Fintech / Neobank', pl: 'Fintech kredytowy / Neobank' },
        conglomerate_sotp: { en: 'Financial Conglomerate (SOTP)', pl: 'Konglomerat finansowy (SOTP)' }
      };
      const FIN_MODEL_META = DCF_DATA.financial_models || {
        excess_return: { en: 'Excess Return (Residual Income)', pl: 'Excess Return (Residual Income)' },
        ddm: { en: 'Total Payout DDM', pl: 'DDM (Dywidendy + Skupy)' },
        reg_fcfe: { en: 'Regulatory FCFE', pl: 'Regulacyjny FCFE' },
        multistage_fintech: { en: 'Multi-Stage Equity (5–10y)', pl: 'Wieloetapowy Equity (5–10 lat)' }
      };

      const F = {
        price: document.getElementById('dcf-price'),
        mcap: document.getElementById('dcf-mcap'),
        debt: document.getElementById('dcf-debt'),
        cash: document.getElementById('dcf-cash'),
        rev: document.getElementById('dcf-rev'),
        margin_now: document.getElementById('dcf-margin-now'),
        tax_eff: document.getElementById('dcf-tax-eff'),
        tax_marg: document.getElementById('dcf-tax-marg'),
        nol: document.getElementById('dcf-nol'),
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
        target_margin: document.getElementById('dcf-target-margin'),
        stc: document.getElementById('dcf-stc'),
        term_roic: document.getElementById('dcf-term-roic'),
        term_g: document.getElementById('dcf-term-g'),
      };

      const FF = {
        price: document.getElementById('fin-price'),
        mcap: document.getElementById('fin-mcap'),
        bv: document.getElementById('fin-bv'),
        tbv: document.getElementById('fin-tbv'),
        roe_norm: document.getElementById('fin-roe-norm'),
        payout_now: document.getElementById('fin-payout-now'),
        cap_cur: document.getElementById('fin-cap-cur'),
        cap_tgt: document.getElementById('fin-cap-tgt'),
        exc_cap: document.getElementById('fin-exc-cap'),
        beta_e: document.getElementById('fin-beta'),
        rf: document.getElementById('fin-rf'),
        erp: document.getElementById('fin-erp'),
        crp: document.getElementById('fin-crp'),
        model: document.getElementById('fin-model'),
        ke_view: document.getElementById('fin-ke-view'),
        horizon: document.getElementById('fin-horizon'),
        term_g: document.getElementById('fin-term-g'),
        exp_payout: document.getElementById('fin-exp-payout'),
        y1_roe: document.getElementById('fin-y1-roe'),
        y2_roe: document.getElementById('fin-y2-roe'),
        y3_roe: document.getElementById('fin-y3-roe'),
        term_roe: document.getElementById('fin-term-roe'),
        lockout: document.getElementById('fin-lockout'),
        dilution: document.getElementById('fin-dilution'),
      };

      const FIN_FIELD_TO_INPUT = {
        current_price: 'price',
        market_cap_m: 'mcap',
        book_value_m: 'bv',
        tangible_book_value_m: 'tbv',
        normalized_roe_pct: 'roe_norm',
        total_payout_ratio_pct: 'payout_now',
        current_capital_ratio_pct: 'cap_cur',
        target_capital_ratio_pct: 'cap_tgt',
        excess_capital_m: 'exc_cap',
        beta_e: 'beta_e',
        rf_pct: 'rf',
        erp_pct: 'erp',
        crp_pct: 'crp',
        valuation_model: 'model',
      };

      const FIELD_TO_INPUT = {
        current_price: 'price',
        market_cap_m: 'mcap',
        total_debt_m: 'debt',
        cash_m: 'cash',
        revenue_ttm_m: 'rev',
        ebit_margin_ttm_pct: 'margin_now',
        effective_tax_rate_pct: 'tax_eff',
        marginal_tax_rate_pct: 'tax_marg',
        nol_carryforward_m: 'nol',
        beta: 'beta',
        rf_pct: 'rf',
        erp_pct: 'erp',
        credit_rating: 'rating',
        credit_spread_pct: 'spread',
        sales_to_capital: 'stc',
      };

      let activeSymbol = String(DCF_DATA.default_symbol || orderedSymbols[0] || '').toUpperCase();
      let activeCurrency = 'USD';
      let activeCompanyName = activeSymbol;
      let activeDomain = '';
      let activeSector = 'Technology';
      let activeIndustry = '';
      let activeCountry = 'US';
      let activeApproach = 'corporate_fcff'; // 'corporate_fcff' | 'equity_only'
      let activeEntityType = 'non_financial';
      let activeFinModel = 'excess_return';
      let activeCapMetricName = 'CET1';
      let activeDivYieldPct = 2.0;
      let activeStressBetaAdj = 0.0;
      let activeLifecycle = 'mature';
      let activeFadeWacc = false;
      let activeTermBeta = 1.05;
      let activeTermSpread = 0.92;
      let activeTermDw = 0.0;
      let activeDualData = null;
      let manualEntryOpen = false;
      let dcfShowRationale = false;
      const openDcfRationales = new Set();
      let lastComputedVal = null;
      let savedDcfArchive = Array.isArray(DCF_DATA.saved_archive) ? DCF_DATA.saved_archive.slice() : [];

      function isFinancialMode() {
        return activeApproach === 'equity_only';
      }

      function entityLabel(code) {
        const isPl = REPORT_LANG === 'pl';
        const m = FIN_ENTITY_META[code];
        return m ? (isPl ? m.pl : m.en) : String(code || '');
      }

      function finModelLabel(code) {
        const isPl = REPORT_LANG === 'pl';
        const m = FIN_MODEL_META[code];
        return m ? (isPl ? m.pl : m.en) : String(code || '');
      }

      function hasSavedDcf(sc) {
        if (!sc || typeof sc !== 'object') return false;
        if (Array.isArray(sc.models) && sc.models.length > 0) return true;
        if (sc.manual_snapshot && sc.manual_snapshot.valuation) return true;
        return false;
      }

      function normalizeStage(s) {
        const v = String(s || '').toLowerCase().trim();
        if (LIFECYCLE_META[v]) return v;
        if (v.indexOf('start') !== -1 || v.indexOf('early') !== -1) return 'startup';
        if (v.indexOf('grow') !== -1 || v.indexOf('wzrost') !== -1) return 'growth';
        if (v.indexOf('declin') !== -1 || v.indexOf('schy') !== -1) return 'decline';
        return 'mature';
      }

      function setLifecycleStage(stage, applyDefaults) {
        activeLifecycle = normalizeStage(stage);
        const meta = LIFECYCLE_META[activeLifecycle] || LIFECYCLE_META.mature;
        if (applyDefaults) {
          const curBeta = numVal(F.beta, 1.05);
          const curSpread = numVal(F.spread, 1.07);
          const curE = Math.max(0.01, numVal(F.mcap, 10000));
          const curD = Math.max(0, numVal(F.debt, 0));
          const curDw = (curD / (curE + curD)) * 100;
          const doFade = Boolean(meta.fade_beta);
          activeFadeWacc = doFade;
          activeTermBeta = doFade ? Math.min(curBeta, Number(meta.target_beta || 1.05)) : curBeta;
          activeTermSpread = doFade ? Math.min(curSpread, Number(meta.target_spread_pct || 0.92)) : curSpread;
          activeTermDw = doFade ? Math.min(45, Math.max(curDw, Number(meta.target_debt_weight_pct || 12))) : curDw;
          if (activeLifecycle === 'decline' && F.term_g && numVal(F.term_g, 2.5) > 1.5) F.term_g.value = '1.00';
        }
      }

      function syncDcfVisibility() {
        const isPl = REPORT_LANG === 'pl';
        const isFin = isFinancialMode();
        const hasAnalysis = hasSavedDcf(activeDualData);
        const showContent = hasAnalysis || manualEntryOpen;
        if (modeBadgeEl) {
          modeBadgeEl.textContent = isFin
            ? (isPl ? 'WYCENA EQUITY · INSTYTUCJA FINANSOWA' : 'EQUITY VALUATION · FINANCIAL INSTITUTION')
            : (isPl ? 'WARTOŚĆ WEWNĘTRZNA · DUAL-AI DCF' : 'INTRINSIC VALUE · DUAL-AI DCF');
        }
        if (corpCalcWrap) corpCalcWrap.hidden = isFin;
        if (finCalcWrap) finCalcWrap.hidden = !isFin;
        if (finCrossWrap) finCrossWrap.hidden = !isFin || !showContent;
        if (contentBody) contentBody.hidden = !showContent;
        if (emptyStateEl) emptyStateEl.hidden = showContent;
        if (saveBtn) saveBtn.hidden = !showContent;
        if (deleteBtn) deleteBtn.hidden = !hasAnalysis;
        if (ratToggleBtn) {
          ratToggleBtn.hidden = !hasAnalysis;
          ratToggleBtn.setAttribute('aria-expanded', dcfShowRationale ? 'true' : 'false');
          ratToggleBtn.classList.toggle('is-open', dcfShowRationale);
          ratToggleBtn.textContent = dcfShowRationale
            ? (isPl ? 'Ukryj uzasadnienie' : 'Hide rationale')
            : (isPl ? 'Pokaż uzasadnienie' : 'Show rationale');
        }
        if (savedDatePill) {
          const stamp = (activeDualData && activeDualData.saved_at) || '';
          if (hasAnalysis && stamp) {
            savedDatePill.textContent = (isPl ? 'Zapisano: ' : 'Saved: ') + stamp;
            savedDatePill.hidden = false;
          } else {
            savedDatePill.textContent = '';
            savedDatePill.hidden = true;
          }
        }
        if (!showContent) {
          lastComputedVal = null;
          if (heroWrap) heroWrap.innerHTML = '';
          if (finCrossWrap) { finCrossWrap.innerHTML = ''; finCrossWrap.hidden = true; }
          if (dualWrap) dualWrap.innerHTML = '';
          if (liveSensWrap) liveSensWrap.innerHTML = '';
          if (finLiveSensWrap) finLiveSensWrap.innerHTML = '';
          if (bridgeGrid) bridgeGrid.innerHTML = '';
          if (cfBody) cfBody.innerHTML = '';
          if (emptyStateEl) {
            const dispName = activeCompanyName || activeSymbol;
            const kindLbl = isFin
              ? (isPl ? 'wyceny Equity (instytucja finansowa)' : 'Financial Equity valuation')
              : (isPl ? 'wyceny DCF' : 'DCF valuation');
            emptyStateEl.innerHTML =
              '<div class="dcf-empty-icon">' +
                '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' +
                  '<path d="M6 3h12l4 6-10 13L2 9z"/><path d="M11 3 8 9l4 13 4-13-3-6"/><path d="M2 9h20"/>' +
                '</svg>' +
              '</div>' +
              '<h3>' + escHtml(isPl ? ('Brak ' + kindLbl + ' dla ' + dispName) : ('No ' + kindLbl + ' for ' + dispName)) + '</h3>' +
              '<p>' + escHtml(
                isFin
                  ? (isPl ? 'Spółka została zaklasyfikowana jako instytucja finansowa (model Equity bez EV/WACC/ROIC). Uruchom audyt Dual-AI, aby oba modele niezależnie zweryfikowały kapitał regulacyjny, ROE i wartość wewnętrzną.' : 'Classified as a financial institution (Equity-only valuation, zero EV/WACC/ROIC). Run the Dual-AI audit so both models independently verify regulatory capital, normalized ROE, and intrinsic value.')
                  : (isPl ? 'Dla tej spółki nie przeprowadzono jeszcze analizy wyceny. Uruchom audyt Dual-AI, aby oba modele niezależnie oceniły fazę cyklu życia, dane bazowe i wyznaczyły wartość wewnętrzną.' : 'No valuation has been run for this company yet. Run the Dual-AI audit so both models independently determine the lifecycle stage, baseline data, and intrinsic value.')
              ) + '</p>' +
              '<div class="dcf-empty-actions">' +
                '<button type="button" class="dcf-ai-btn" id="dcf-empty-run-ai">' + escHtml(isPl ? 'Uruchom audyt wyceny (Neon XHigh + Opus 5.5)' : 'Run Valuation Audit (Neon XHigh + Opus 5.5)') + '</button>' +
                '<button type="button" class="dcf-empty-manual-btn" id="dcf-empty-manual">' + escHtml(isPl ? 'Wprowadź dane ręcznie' : 'Enter inputs manually') + '</button>' +
              '</div>';
            const runBtn = document.getElementById('dcf-empty-run-ai');
            if (runBtn && aiBtn) runBtn.addEventListener('click', function() { aiBtn.click(); });
            const manBtn = document.getElementById('dcf-empty-manual');
            if (manBtn) {
              manBtn.addEventListener('click', function() {
                manualEntryOpen = true;
                syncDcfVisibility();
                renderAll();
              });
            }
          }
        }
      }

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
        if (unit === 'x') return Number(val).toFixed(2) + 'x';
        if (typeof val === 'number') return Number(val).toFixed(2);
        const s = String(val);
        if (LIFECYCLE_META[s]) return REPORT_LANG === 'pl' ? (LIFECYCLE_META[s].pl || s) : (LIFECYCLE_META[s].en || s);
        if (FIN_ENTITY_META[s]) return entityLabel(s);
        if (FIN_MODEL_META[s]) return finModelLabel(s);
        return s;
      }

      function sensClass(upPct) {
        if (upPct >= 20) return 'is-strong-pos';
        if (upPct >= 5) return 'is-pos';
        if (upPct <= -20) return 'is-strong-neg';
        if (upPct <= -5) return 'is-neg';
        return 'is-flat';
      }

      function buildSensitivityTableHtml(sens, title) {
        if (!sens) return '';
        // Financial Institutions 5x5 Sensitivity: k_e (rows) vs Terminal ROE (cols)
        if (Array.isArray(sens.ke_values) && Array.isArray(sens.roe_values)) {
          const midR = Math.floor(sens.ke_values.length / 2);
          const midC = Math.floor(sens.roe_values.length / 2);
          const headCells = sens.roe_values.map(function(rv) {
            return '<th>ROE ' + Number(rv).toFixed(1) + '%</th>';
          }).join('');
          const bodyRows = sens.ke_values.map(function(kv, ri) {
            const rowCells = (sens.matrix[ri] || []).map(function(cell, ci) {
              const up = Number(cell.upside_pct || 0);
              const cls = sensClass(up) + ((ri === midR && ci === midC) ? ' is-center' : '');
              return '<td class="dcf-sens-cell ' + cls + '">' + fmtNum(cell.iv, 2) + '<span>' + (up >= 0 ? '+' : '') + up.toFixed(1) + '%</span></td>';
            }).join('');
            return '<tr><th>k_e ' + Number(kv).toFixed(2) + '%</th>' + rowCells + '</tr>';
          }).join('');
          return (
            '<div class="dcf-sens-box">' +
              '<div class="dcf-sens-title">' + escHtml(title) + '</div>' +
              '<div class="dcf-sens-scroll"><table class="dcf-sens-table is-5x5"><thead><tr><th>k_e \\ ROE</th>' + headCells + '</tr></thead><tbody>' + bodyRows + '</tbody></table></div>' +
            '</div>'
          );
        }
        // Corporate Operating Company 3x3 Sensitivity: WACC vs Terminal g
        if (!Array.isArray(sens.wacc_values) || !Array.isArray(sens.g_values)) return '';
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
        if (isFinancialMode() || td.valuation_approach === 'equity_only') {
          if (td.entity_type) activeEntityType = String(td.entity_type);
          if (td.valuation_model) {
            activeFinModel = String(td.valuation_model);
            if (FF.model) FF.model.value = activeFinModel;
          }
          if (td.capital_metric_name) activeCapMetricName = String(td.capital_metric_name);
          if (td.dividend_yield_pct != null) activeDivYieldPct = Number(td.dividend_yield_pct);
          if (td.current_price != null && FF.price) FF.price.value = Number(td.current_price).toFixed(2);
          if (td.market_cap_m != null && FF.mcap) FF.mcap.value = Number(td.market_cap_m).toFixed(1);
          if (td.book_value_m != null && FF.bv) FF.bv.value = Number(td.book_value_m).toFixed(1);
          if (td.tangible_book_value_m != null && FF.tbv) FF.tbv.value = Number(td.tangible_book_value_m).toFixed(1);
          if (td.normalized_roe_pct != null && FF.roe_norm) FF.roe_norm.value = Number(td.normalized_roe_pct).toFixed(2);
          if (td.total_payout_ratio_pct != null && FF.payout_now) FF.payout_now.value = Number(td.total_payout_ratio_pct).toFixed(1);
          if (td.current_capital_ratio_pct != null && FF.cap_cur) FF.cap_cur.value = Number(td.current_capital_ratio_pct).toFixed(2);
          if (td.target_capital_ratio_pct != null && FF.cap_tgt) FF.cap_tgt.value = Number(td.target_capital_ratio_pct).toFixed(2);
          if (td.excess_capital_m != null && FF.exc_cap) FF.exc_cap.value = Number(td.excess_capital_m).toFixed(1);
          if ((td.beta_e != null || td.beta != null) && FF.beta_e) FF.beta_e.value = Number(td.beta_e != null ? td.beta_e : td.beta).toFixed(2);
          if (td.rf_pct != null && FF.rf) FF.rf.value = Number(td.rf_pct).toFixed(2);
          if (td.erp_pct != null && FF.erp) FF.erp.value = Number(td.erp_pct).toFixed(2);
          if (td.crp_pct != null && FF.crp) FF.crp.value = Number(td.crp_pct).toFixed(2);
          return;
        }
        if (td.lifecycle_stage) setLifecycleStage(td.lifecycle_stage, false);
        if (td.current_price != null && F.price) F.price.value = Number(td.current_price).toFixed(2);
        if (td.market_cap_m != null && F.mcap) F.mcap.value = Number(td.market_cap_m).toFixed(1);
        if (td.total_debt_m != null && F.debt) F.debt.value = Number(td.total_debt_m).toFixed(1);
        if (td.cash_m != null && F.cash) F.cash.value = Number(td.cash_m).toFixed(1);
        if (td.revenue_ttm_m != null && F.rev) F.rev.value = Number(td.revenue_ttm_m).toFixed(1);
        if (td.ebit_margin_ttm_pct != null && F.margin_now) {
          F.margin_now.value = Number(td.ebit_margin_ttm_pct).toFixed(2);
        } else if (td.ebit_ttm_m != null && F.margin_now) {
          const curRev = Math.max(1, numVal(F.rev, 1000));
          F.margin_now.value = ((Number(td.ebit_ttm_m) / curRev) * 100).toFixed(2);
        }
        if (td.effective_tax_rate_pct != null && F.tax_eff) F.tax_eff.value = Number(td.effective_tax_rate_pct).toFixed(2);
        if (td.marginal_tax_rate_pct != null && F.tax_marg) F.tax_marg.value = Number(td.marginal_tax_rate_pct).toFixed(1);
        if (td.nol_carryforward_m != null && F.nol) F.nol.value = Number(td.nol_carryforward_m).toFixed(1);
        if (td.beta != null && F.beta) F.beta.value = Number(td.beta).toFixed(2);
        if (td.rf_pct != null && F.rf) F.rf.value = Number(td.rf_pct).toFixed(2);
        if (td.erp_pct != null && F.erp) F.erp.value = Number(td.erp_pct).toFixed(2);
        if (td.credit_rating && F.rating && ratingMap.has(String(td.credit_rating))) F.rating.value = String(td.credit_rating);
        if (td.credit_spread_pct != null && F.spread) F.spread.value = Number(td.credit_spread_pct).toFixed(2);
        if (td.sales_to_capital != null && F.stc) F.stc.value = Number(td.sales_to_capital).toFixed(2);
      }

      function readFinancialInputs() {
        const price = Math.max(0.01, numVal(FF.price, 100));
        const mcap = Math.max(1, numVal(FF.mcap, price * 100));
        const shares = mcap / price;
        const bv0 = Math.max(1, numVal(FF.bv, mcap * 0.72));
        const tbv0 = Math.max(1, numVal(FF.tbv, bv0 * 0.85));
        const normRoe = Math.max(-35, Math.min(55, numVal(FF.roe_norm, 13.5)));
        const payoutNow = Math.max(0, Math.min(95, numVal(FF.payout_now, 55)));
        const capCur = FF.cap_cur && FF.cap_cur.value !== '' ? Number(FF.cap_cur.value) : null;
        const capTgt = FF.cap_tgt && FF.cap_tgt.value !== '' ? Number(FF.cap_tgt.value) : null;
        const excCap = numVal(FF.exc_cap, 0);
        const betaE = Math.max(0.35, Math.min(2.8, numVal(FF.beta_e, 1.10)));
        const rf = Math.max(0.2, Math.min(15, numVal(FF.rf, 4.25)));
        const erp = Math.max(2, Math.min(10, numVal(FF.erp, Number(DCF_DATA.us_implied_erp || 4.23))));
        const crp = Math.max(0, Math.min(10, numVal(FF.crp, 0)));
        const modelType = (FF.model && FF.model.value) || activeFinModel || 'excess_return';
        const horizon = Math.max(3, Math.min(15, Math.round(numVal(FF.horizon, 5))));
        const termG = numVal(FF.term_g, 2.6);
        const expPayout = Math.max(0, Math.min(95, numVal(FF.exp_payout, payoutNow)));
        const y1Roe = numVal(FF.y1_roe, normRoe);
        const y2Roe = numVal(FF.y2_roe, normRoe);
        const y3Roe = numVal(FF.y3_roe, normRoe);
        const termRoe = Math.max(2, Math.min(45, numVal(FF.term_roe, normRoe)));
        const lockout = Math.max(0, Math.min(6, Math.round(numVal(FF.lockout, 0))));
        const dilution = Math.max(0, Math.min(40, numVal(FF.dilution, 0)));
        return {
          symbol: activeSymbol,
          company_name: activeCompanyName,
          currency: activeCurrency,
          country_code: activeCountry,
          sector: activeSector,
          industry: activeIndustry,
          valuation_approach: 'equity_only',
          entity_type: activeEntityType,
          valuation_model: modelType,
          capital_metric_name: activeCapMetricName,
          dividend_yield_pct: activeDivYieldPct,
          current_price: price,
          market_cap_m: mcap,
          diluted_shares_m: shares,
          book_value_m: bv0,
          tangible_book_value_m: tbv0,
          net_income_ttm_m: bv0 * normRoe / 100,
          normalized_roe_pct: normRoe,
          total_payout_ratio_pct: payoutNow,
          current_capital_ratio_pct: Number.isFinite(capCur) ? capCur : null,
          target_capital_ratio_pct: Number.isFinite(capTgt) ? capTgt : null,
          excess_capital_m: excCap,
          beta_e: betaE,
          stress_beta_adj: activeStressBetaAdj,
          rf_pct: rf,
          erp_pct: erp,
          crp_pct: crp,
          horizon_years: horizon,
          terminal_growth_pct: termG,
          explicit_payout_ratio_pct: expPayout,
          y1_roe_pct: y1Roe,
          y2_roe_pct: y2Roe,
          y3_roe_pct: y3Roe,
          terminal_roe_pct: termRoe,
          shortfall_lockout_years: lockout,
          share_dilution_pct: dilution,
        };
      }

      function computeFinancialEquity(inp, keOverridePct, termRoeOverridePct) {
        const effBeta = inp.beta_e + (inp.stress_beta_adj || 0);
        const keBasePct = Math.max(4.0, inp.rf_pct + effBeta * inp.erp_pct + inp.crp_pct);
        const kePct = keOverridePct != null ? Math.max(4.0, keOverridePct) : keBasePct;
        const ke = kePct / 100;
        const rf = inp.rf_pct / 100;

        const termRoePct = termRoeOverridePct != null ? Math.max(2, Math.min(45, termRoeOverridePct)) : inp.terminal_roe_pct;
        const termRoe = termRoePct / 100;
        const gTerm = Math.max(0, Math.min(inp.terminal_growth_pct / 100, rf, ke - 0.005));
        const gTermPct = gTerm * 100;

        const termRet = Math.max(0, Math.min(0.92, gTerm / Math.max(0.01, termRoe)));
        const termPay = 1 - termRet;
        const expPay = Math.max(0, Math.min(0.95, inp.explicit_payout_ratio_pct / 100));

        const n = inp.horizon_years;
        const capAdj = (inp.excess_capital_m < 0 && inp.shortfall_lockout_years > 0) ? 0 : inp.excess_capital_m;
        const effShares = Math.max(0.0001, inp.diluted_shares_m * (1 + inp.share_dilution_pct / 100));

        let bvCur = inp.book_value_m;
        let cumDf = 1.0;
        let pvErSum = 0;
        let pvPaySum = 0;
        const rows = [];

        for (let yr = 1; yr <= n; yr++) {
          let roeT;
          if (yr === 1) roeT = inp.y1_roe_pct / 100;
          else if (yr === 2) roeT = inp.y2_roe_pct / 100;
          else if (yr === 3) roeT = inp.y3_roe_pct / 100;
          else {
            const frac = (yr - 3) / Math.max(1, (n + 1) - 3);
            roeT = (inp.y3_roe_pct / 100) + frac * (termRoe - (inp.y3_roe_pct / 100));
          }
          const bvStart = bvCur;
          const niT = bvStart * roeT;
          let payRatioT = 0;
          if (roeT > 0 && yr > inp.shortfall_lockout_years) {
            if (yr <= 2) payRatioT = expPay;
            else {
              const fracP = (yr - 2) / Math.max(1, (n + 1) - 2);
              payRatioT = expPay + fracP * (termPay - expPay);
            }
            payRatioT = Math.max(0, Math.min(0.95, payRatioT));
          }
          const retT = 1 - payRatioT;
          const reinvT = niT * retT;
          const payT = niT - reinvT;
          const bvEnd = Math.max(1, bvStart + reinvT);
          const gT = (bvEnd / bvStart) - 1;
          const erT = (roeT - ke) * bvStart;
          cumDf = cumDf / (1 + ke);
          const pvErT = erT * cumDf;
          const pvPayT = payT * cumDf;
          pvErSum += pvErT;
          pvPaySum += pvPayT;
          bvCur = bvEnd;
          rows.push({
            year: yr,
            bvStart: bvStart,
            roePct: roeT * 100,
            ni: niT,
            payoutRatioPct: payRatioT * 100,
            reinv: reinvT,
            payout: payT,
            bvGrowthPct: gT * 100,
            er: erT,
            kePct: kePct,
            pvEr: pvErT,
            pvPay: pvPayT
          });
        }

        const bvN = bvCur;
        const niTerm = bvN * termRoe;
        const reinvTerm = niTerm * termRet;
        const payTerm = niTerm * termPay;
        const erTerm = (termRoe - ke) * bvN;
        const tvEr = erTerm / Math.max(0.005, ke - gTerm);
        const pvTvEr = tvEr * cumDf;
        const tvPay = payTerm / Math.max(0.005, ke - gTerm);
        const pvTvPay = tvPay * cumDf;

        const eqEr = Math.max(0, inp.book_value_m + pvErSum + pvTvEr + capAdj);
        const eqPay = Math.max(0, pvPaySum + pvTvPay + capAdj);
        const isErPrimary = inp.valuation_model === 'excess_return';
        const primaryEq = isErPrimary ? eqEr : eqPay;
        const auxEq = isErPrimary ? eqPay : eqEr;
        const auxModel = isErPrimary ? 'reg_fcfe' : 'excess_return';

        const iv = primaryEq / effShares;
        const auxIv = auxEq / effShares;
        const upside = inp.current_price > 0 ? ((iv / inp.current_price) - 1) * 100 : null;

        const curPb = inp.market_cap_m / inp.book_value_m;
        const curPtbv = inp.tangible_book_value_m > 0 ? (inp.market_cap_m / inp.tangible_book_value_m) : null;
        const curPe = inp.net_income_ttm_m > 0 ? (inp.market_cap_m / inp.net_income_ttm_m) : null;
        const fairPb = (termRoe - gTerm) / Math.max(0.005, ke - gTerm);
        const fairPe = (termPay * (1 + gTerm)) / Math.max(0.005, ke - gTerm);
        const buybackYield = curPb > 0.05 ? (inp.normalized_roe_pct / curPb) : 0;
        const impliedRoe = (curPb * (ke - gTerm) + gTerm) * 100;
        const impliedKe = (((termRoe - gTerm) / Math.max(0.05, curPb)) + gTerm) * 100;

        return {
          valuationApproach: 'equity_only',
          modelType: inp.valuation_model,
          auxModel: auxModel,
          kePct: kePct,
          betaE: effBeta,
          termRoePct: termRoePct,
          termGPct: gTermPct,
          termPayoutPct: termPay * 100,
          bv0: inp.book_value_m,
          capAdj: capAdj,
          pvErSum: pvErSum,
          pvTvEr: pvTvEr,
          pvPaySum: pvPaySum,
          pvTvPay: pvTvPay,
          equityVal: primaryEq,
          auxEquityVal: auxEq,
          effShares: effShares,
          iv: iv,
          auxIv: auxIv,
          upside: upside,
          crossCheck: {
            curPb: curPb,
            curPtbv: curPtbv,
            fairPb: fairPb,
            curPe: curPe,
            fairPe: fairPe,
            divYieldPct: inp.dividend_yield_pct || 0,
            buybackYieldPct: buybackYield,
            buybackAccretive: buybackYield > kePct,
            belowBook: curPb < 1.0,
            impliedRoePct: impliedRoe,
            impliedKePct: impliedKe
          },
          rows: rows,
          termRow: {
            bvStart: bvN,
            roePct: termRoePct,
            ni: niTerm,
            payoutRatioPct: termPay * 100,
            reinv: reinvTerm,
            payout: payTerm,
            bvGrowthPct: gTermPct,
            er: erTerm,
            tvEr: tvEr,
            tvPay: tvPay,
            kePct: kePct,
            pvEr: pvTvEr,
            pvPay: pvTvPay
          }
        };
      }

      function computeFinSens5x5(inp, baseRes) {
        const bKe = baseRes.kePct;
        const bRoe = baseRes.termRoePct;
        const keVals = [-1.0, -0.5, 0, 0.5, 1.0].map(function(d) { return Math.max(4.5, bKe + d); });
        const roeVals = [-2.0, -1.0, 0, 1.0, 2.0].map(function(d) { return Math.max(3.0, bRoe + d); });
        const matrix = keVals.map(function(kv) {
          return roeVals.map(function(rv) {
            const r = computeFinancialEquity(inp, kv, rv);
            return { iv: r.iv, upside_pct: r.upside || 0 };
          });
        });
        return { kind: 'ke_vs_roe', ke_values: keVals, roe_values: roeVals, matrix: matrix };
      }

      function readSimpleInputs() {
        const price = Math.max(0.01, numVal(F.price, 100));
        const mcap = Math.max(0.01, numVal(F.mcap, 10000));
        const shares = mcap / price;
        const debt = Math.max(0, numVal(F.debt, 0));
        const cash = Math.max(0, numVal(F.cash, 0));
        const rev = Math.max(1, numVal(F.rev, 1000));
        const marginNow = Math.max(-80, Math.min(80, numVal(F.margin_now, 20)));
        const ebit = rev * marginNow / 100;
        const taxEff = Math.max(0, Math.min(60, numVal(F.tax_eff, 19)));
        const taxMarg = Math.max(5, Math.min(60, numVal(F.tax_marg, 25)));
        const nol = Math.max(0, numVal(F.nol, 0));
        const beta = Math.max(0.25, numVal(F.beta, 1.05));
        const rf = numVal(F.rf, 4.25);
        const erp = numVal(F.erp, Number(DCF_DATA.us_implied_erp || 4.23));
        const spread = Math.max(0, numVal(F.spread, 1.07));
        const horizon = Math.max(3, Math.min(15, Math.round(numVal(F.horizon, 6))));
        const stc = Math.max(0.35, Math.min(10, numVal(F.stc, 2.2)));
        const termRoic = Math.max(2, Math.min(60, numVal(F.term_roic, 12)));
        const fadeBeta = Boolean(activeFadeWacc);
        const curDwPct = (mcap + debt) > 0 ? (debt / (mcap + debt)) * 100 : 0;
        const termBeta = Math.max(0.5, Math.min(2.0, Number.isFinite(activeTermBeta) ? activeTermBeta : Math.min(beta, 1.05)));
        const termSpread = Math.max(0.0, Math.min(15.0, Number.isFinite(activeTermSpread) ? activeTermSpread : Math.min(spread, 0.92)));
        const termDw = Math.max(0.0, Math.min(60.0, Number.isFinite(activeTermDw) ? activeTermDw : (fadeBeta ? Math.min(45, Math.max(curDwPct, 12)) : curDwPct)));
        return {
          symbol: activeSymbol,
          company_name: activeCompanyName,
          currency: activeCurrency,
          country_code: activeCountry,
          sector: activeSector,
          lifecycle_stage: activeLifecycle,
          current_price: price,
          market_cap_m: mcap,
          diluted_shares_m: shares,
          total_debt_m: debt,
          cash_m: cash,
          revenue_ttm_m: rev,
          ebit_margin_ttm_pct: marginNow,
          ebit_ttm_m: ebit,
          effective_tax_rate_pct: taxEff,
          marginal_tax_rate_pct: taxMarg,
          nol_carryforward_m: nol,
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
          target_ebit_margin_pct: Math.max(-20, Math.min(75, numVal(F.target_margin, marginNow))),
          sales_to_capital: stc,
          terminal_roic_pct: termRoic,
          term_g: numVal(F.term_g, 2.5),
          fade_beta: fadeBeta,
          fade_wacc: fadeBeta,
          terminal_beta: termBeta,
          terminal_spread_pct: termSpread,
          terminal_debt_weight_pct: termDw,
        };
      }

      function taxHoldYears(stage, n) {
        if (stage === 'startup' || stage === 'growth') {
          if (n <= 4) return 1;
          if (n <= 6) return 2;
          if (n <= 9) return 3;
          return Math.min(n - 2, 4);
        }
        return 1;
      }

      function computeSimpleDcf(inp, waccOverridePct, termGOverridePct) {
        const stage = normalizeStage(inp.lifecycle_stage);
        const sMeta = LIFECYCLE_META[stage] || LIFECYCLE_META.mature;
        const rf = inp.rf_pct / 100;
        const erp = inp.erp_pct / 100;
        const tEff = inp.effective_tax_rate_pct / 100;
        const tMarg = inp.marginal_tax_rate_pct / 100;

        const ke0 = rf + inp.beta * erp;
        const spread0 = Math.max(0, inp.spread_pct / 100);
        const kdPre = rf + spread0;
        const kdAfter = kdPre * (1 - tMarg); // Marginal statutory tax shield on debt

        const E = inp.market_cap_m;
        const D = inp.total_debt_m;
        const tot = E + D;
        const wE = tot > 0 ? E / tot : 1;
        const wD = tot > 0 ? D / tot : 0;
        const wacc0Base = Math.max(0.03, wE * ke0 + wD * kdAfter);

        const fadeWacc = Boolean(inp.fade_beta);
        const betaTerm = fadeWacc ? Math.max(0.5, Math.min(2.0, inp.terminal_beta)) : inp.beta;
        const spreadTerm = fadeWacc ? Math.max(0.0, Math.min(0.15, inp.terminal_spread_pct / 100)) : spread0;
        const wDTerm = fadeWacc ? Math.max(0.0, Math.min(0.60, inp.terminal_debt_weight_pct / 100)) : wD;
        const wETerm = 1 - wDTerm;
        const keTerm = rf + betaTerm * erp;
        const kdAfterTerm = (rf + spreadTerm) * (1 - tMarg);
        const waccTermBase = Math.max(0.03, wETerm * keTerm + wDTerm * kdAfterTerm);

        let deltaW = 0;
        let wacc0 = wacc0Base;
        let waccTerm = waccTermBase;
        if (waccOverridePct != null) {
          const wOv = Math.max(0.03, waccOverridePct / 100);
          deltaW = wOv - wacc0Base;
          wacc0 = wOv;
          waccTerm = Math.max(0.03, waccTermBase + deltaW);
        }

        const rawG = termGOverridePct != null ? termGOverridePct : inp.term_g;
        const gTerm = Math.max(-0.02, Math.min(rawG / 100, rf, waccTerm - 0.005));
        const n = inp.horizon_years;
        const g1 = inp.y1_g / 100;
        const g2 = inp.y2_g / 100;
        const g3 = inp.y3_g / 100;
        const m0 = inp.ebit_margin_ttm_pct / 100;
        const mTarget = inp.target_ebit_margin_pct / 100;
        const stc = Math.max(0.35, inp.sales_to_capital);
        const roicTerm = Math.max(0.02, inp.terminal_roic_pct / 100);

        const holdY = taxHoldYears(stage, n);
        const convYr = Math.max(2, Math.min(n, Math.round(n * Number(sMeta.margin_conv_ratio || 0.5))));
        const halfY = Math.max(1, Math.floor(n / 2));

        let revCur = inp.revenue_ttm_m;
        let nolRem = Math.max(0, inp.nol_carryforward_m || 0);
        let cumDf = 1.0;
        let pvExplicit = 0;
        const rows = [];

        for (let yr = 1; yr <= n; yr++) {
          let gT;
          if (yr === 1) gT = g1;
          else if (yr === 2) gT = g2;
          else if (yr === 3) gT = g3;
          else {
            const fracG = (yr - 3) / Math.max(1, (n + 1) - 3);
            gT = g3 + fracG * (gTerm - g3);
          }

          const prevRev = revCur;
          revCur = Math.max(1, revCur * (1 + gT));
          const dRev = revCur - prevRev;

          const mT = yr <= convYr ? (m0 + (yr / convYr) * (mTarget - m0)) : mTarget;
          const ebitT = revCur * mT;

          let baseTaxT = tEff;
          if (yr > holdY) {
            const fracT = (yr - holdY) / Math.max(1, n - holdY);
            baseTaxT = tEff + fracT * (tMarg - tEff);
          }

          let taxAmt = 0;
          let appliedTaxPct = 0;
          let shielded = false;
          if (ebitT <= 0) {
            nolRem += Math.abs(ebitT);
            taxAmt = 0;
            appliedTaxPct = 0;
            shielded = true;
          } else {
            const shield = Math.min(ebitT, nolRem);
            if (shield > 0.01) shielded = true;
            nolRem -= shield;
            const taxable = ebitT - shield;
            taxAmt = taxable * baseTaxT;
            appliedTaxPct = (taxAmt / ebitT) * 100;
          }

          const nopatT = ebitT - taxAmt;
          const reinvT = Math.max(0, dRev) / stc;
          const fcffT = nopatT - reinvT;

          let waccT = wacc0;
          if (yr > halfY && fadeWacc) {
            const fracW = (yr - halfY) / Math.max(1, n - halfY);
            const betaT = inp.beta + fracW * (betaTerm - inp.beta);
            const spreadT = spread0 + fracW * (spreadTerm - spread0);
            const wDT = wD + fracW * (wDTerm - wD);
            const keT = rf + betaT * erp;
            const kdAfterT = (rf + spreadT) * (1 - tMarg);
            waccT = Math.max(0.03, (1 - wDT) * keT + wDT * kdAfterT + deltaW);
          }
          cumDf = cumDf / (1 + waccT);
          const pvT = fcffT * cumDf;
          pvExplicit += pvT;

          rows.push({
            year: yr,
            rev: revCur,
            growthPct: gT * 100,
            marginPct: mT * 100,
            ebit: ebitT,
            taxRatePct: appliedTaxPct,
            taxAmt: taxAmt,
            shielded: shielded,
            nopat: nopatT,
            reinv: reinvT,
            fcff: fcffT,
            waccPct: waccT * 100,
            df: cumDf,
            pv: pvT
          });
        }

        const revTerm = revCur * (1 + gTerm);
        const ebitTerm = revTerm * mTarget;
        const taxTerm = Math.max(0, ebitTerm) * tMarg;
        const nopatTerm = ebitTerm - taxTerm;
        const termReinvRate = Math.max(0, Math.min(0.90, Math.max(0, gTerm) / roicTerm));
        const reinvTerm = Math.max(0, nopatTerm) * termReinvRate;
        const fcffTerm = nopatTerm - reinvTerm;
        const tv = fcffTerm / Math.max(0.005, waccTerm - gTerm);
        const pvTv = tv * cumDf;

        const ev = pvExplicit + pvTv;
        const equityVal = Math.max(0, ev + inp.cash_m - inp.total_debt_m);
        const iv = equityVal / Math.max(0.0001, inp.diluted_shares_m);
        const upside = inp.current_price > 0 ? ((iv / inp.current_price) - 1) * 100 : null;

        return {
          lifecycleStage: stage,
          kePct: ke0 * 100,
          keTermPct: keTerm * 100,
          kdPrePct: kdPre * 100,
          kdAfterPct: kdAfter * 100,
          kdAfterTermPct: kdAfterTerm * 100,
          wEPct: wE * 100,
          wDPct: wD * 100,
          wDTermPct: wDTerm * 100,
          waccPct: wacc0 * 100,
          waccTermPct: waccTerm * 100,
          termReinvRatePct: termReinvRate * 100,
          nopatNow: inp.ebit_ttm_m > 0 ? inp.ebit_ttm_m * (1 - tEff) : inp.ebit_ttm_m,
          rows: rows,
          termRow: {
            rev: revTerm,
            growthPct: gTerm * 100,
            marginPct: mTarget * 100,
            ebit: ebitTerm,
            taxRatePct: tMarg * 100,
            taxAmt: taxTerm,
            nopat: nopatTerm,
            reinv: reinvTerm,
            fcff: fcffTerm,
            tv: tv,
            waccPct: waccTerm * 100,
            df: cumDf,
            pvTv: pvTv
          },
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
        const bg = Math.min(inp.term_g, baseRes.waccTermPct - 0.5);
        const wVals = [Math.max(3.5, bw - 1.0), bw, bw + 1.0];
        const gVals = [Math.max(0.0, bg - 0.5), bg, bg + 0.5];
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
        const isFin = isFinancialMode();
        const dual = activeDualData;
        if (!dual || !Array.isArray(dual.models) || !dual.models.length) {
          dualWrap.innerHTML = '';
          return;
        }
        const ccy = dual.currency || activeCurrency;
        const curPx = isFin
          ? numVal(FF.price, Number((dual.yahoo_today && dual.yahoo_today.current_price) || 100))
          : numVal(F.price, Number((dual.yahoo_today && dual.yahoo_today.current_price) || 100));

        // 0. Classification / Lifecycle Stage & Cross-Model Agreement Strip (Clean results-first!)
        let aiStageHtml = '';
        if (isFin) {
          const entList = dual.models.map(function(m) {
            const et = m.entity_type || activeEntityType || 'commercial_bank';
            const vm = m.valuation_model || activeFinModel || 'excess_return';
            return { entity: et, entityLbl: entityLabel(et), model: vm, modelLbl: finModelLabel(vm), modelLabel: m.label || m.id || '' };
          });
          const agreeEnt = entList.length <= 1 || entList.every(function(s) { return s.entity === entList[0].entity; });
          const gate0 = dual.models[0].classification_gate || {};
          const gateOpen = dcfShowRationale || openDcfRationales.has('fin_gate');
          const gateBtn =
            '<button type="button" class="rationale-mini-btn' + (gateOpen ? ' is-open' : '') + '" data-dcf-rat="fin_gate" aria-expanded="' + (gateOpen ? 'true' : 'false') + '">' +
              (gateOpen ? (isPl ? 'Ukryj uzasadnienie' : 'Hide rationale') : (isPl ? 'Pokaż uzasadnienie' : 'Show rationale')) +
            '</button>';
          const critRow = function(ok, enTxt, plTxt) {
            return '<span class="dcf-gate-crit ' + (ok ? 'is-yes' : 'is-no') + '">' + (ok ? '✓ ' : '✕ ') + escHtml(isPl ? plTxt : enTxt) + '</span>';
          };
          const gateDrawer =
            '<div class="dcf-rationale-drawer" id="dcf-gate-rationale"' + (gateOpen ? '' : ' hidden') + '>' +
              '<div class="dcf-gate-crits">' +
                critRow(gate0.debt_is_raw_material !== false, 'Debt = operational raw material', 'Dług = surowiec operacyjny') +
                critRow(gate0.financial_assets_mtm !== false, 'Mark-to-market / financial balance sheet', 'Aktywa i pasywa finansowe (MTM)') +
                critRow(gate0.capital_regulated !== false, 'Capital regulated (CET1 / Solvency II)', 'Regulacje kapitałowe (CET1 / Solvency II)') +
                critRow(gate0.capex_wc_ebit_meaningless !== false, 'No EV / WACC / ROIC / FCFF / Hamada', 'Wyłączono EV / WACC / ROIC / FCFF / Hamadę') +
              '</div>' +
              (gate0.classification_rationale ? '<div class="dcf-rat-line"><strong>' + (isPl ? 'Klasyfikacja: ' : 'Classification: ') + '</strong>' + escHtml(gate0.classification_rationale) + '</div>' : '') +
              (gate0.model_rationale ? '<div class="dcf-rat-line"><strong>' + (isPl ? 'Dobór modelu: ' : 'Model choice: ') + '</strong>' + escHtml(gate0.model_rationale) + '</div>' : '') +
            '</div>';
          aiStageHtml =
            '<div class="dcf-ai-stage-bar ' + (agreeEnt ? 'is-agreed' : 'is-disagreed') + '" id="dcf-ai-stage-bar">' +
              '<div class="dcf-ai-stage-left">' +
                '<span class="dcf-ai-stage-k">' + (isPl ? 'Instytucja finansowa · Equity' : 'Financial Institution · Equity') + '</span>' +
                '<span class="dcf-ai-stage-pill is-mature">' + escHtml(entList[0].entityLbl) + '</span>' +
                '<span class="dcf-model-lc-pill">' + escHtml(entList[0].modelLbl) + '</span>' +
              '</div>' +
              '<div class="dcf-ai-stage-right">' +
                '<span class="dcf-ai-stage-consensus ' + (agreeEnt ? 'is-agreed' : 'is-disagreed') + '" id="dcf-ai-stage-consensus">' +
                  (agreeEnt ? (isPl ? '✓ Zgodność obu modeli (bez EV/WACC/ROIC)' : '✓ Both models agree (Equity-only, no EV/WACC)') : (isPl ? '⚠ Rozbieżność klasyfikacji' : '⚠ Classification mismatch')) +
                '</span>' +
                gateBtn +
              '</div>' +
            '</div>' + gateDrawer;
        } else {
          const stageList = dual.models.map(function(m) {
            const st = normalizeStage(m.lifecycle_stage || (m.today_data && m.today_data.lifecycle_stage));
            const lbl = LIFECYCLE_META[st] ? (isPl ? LIFECYCLE_META[st].pl : LIFECYCLE_META[st].en) : st;
            return { stage: st, label: lbl, modelLabel: m.label || m.id || '' };
          });
          const stagesAgree = stageList.length <= 1 || stageList.every(function(s) { return s.stage === stageList[0].stage; });
          if (stageList.length) {
            if (stagesAgree) {
              const st0 = stageList[0];
              const agreeTxt = stageList.length >= 2
                ? (isPl ? '✓ Zgodność obu modeli (Neon XHigh & Opus 5.5)' : '✓ Both models agree (Neon XHigh & Opus 5.5)')
                : escHtml(st0.modelLabel);
              aiStageHtml =
                '<div class="dcf-ai-stage-bar is-agreed" id="dcf-ai-stage-bar">' +
                  '<div class="dcf-ai-stage-left">' +
                    '<span class="dcf-ai-stage-k">' + (isPl ? 'Faza cyklu życia' : 'Lifecycle Stage') + '</span>' +
                    '<span class="dcf-ai-stage-pill is-' + escHtml(st0.stage) + '">' + escHtml(st0.label) + '</span>' +
                  '</div>' +
                  '<span class="dcf-ai-stage-consensus is-agreed" id="dcf-ai-stage-consensus">' + agreeTxt + '</span>' +
                '</div>';
            } else {
              aiStageHtml =
                '<div class="dcf-ai-stage-bar is-disagreed" id="dcf-ai-stage-bar">' +
                  '<div class="dcf-ai-stage-left">' +
                    '<span class="dcf-ai-stage-k">' + (isPl ? 'Faza cyklu życia' : 'Lifecycle Stage') + '</span>' +
                    '<span class="dcf-ai-stage-pill is-neon">Neon: ' + escHtml(stageList[0].label) + '</span>' +
                    '<span class="dcf-ai-stage-vs">vs</span>' +
                    '<span class="dcf-ai-stage-pill is-opus">Opus: ' + escHtml(stageList[1].label) + '</span>' +
                  '</div>' +
                  '<span class="dcf-ai-stage-consensus is-disagreed" id="dcf-ai-stage-consensus">' + (isPl ? '⚠ Rozbieżność modeli — zweryfikuj poniżej' : '⚠ Model disagreement — review below') + '</span>' +
                '</div>';
            }
          }
        }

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
                '<h3 class="dcf-diff-title">' + (isPl ? ('Rozbieżności w danych bazowych do weryfikacji (' + diffs.length + ') — kliknij właściwą wartość') : ('Baseline data discrepancies for human review (' + diffs.length + ') — click to apply')) + '</h3>' +
                '<div class="dcf-diff-grid">' + dCards + '</div>' +
              '</div>';
          }
        }

        // 3. Two Independent Side-by-Side Model Columns (Results-First! All text rationales tucked behind "Pokaż uzasadnienie")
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
            const hYrs = Number(item.horizon_years || (isFin ? 5 : 6));
            const probDisp = item.probability_pct != null ? Number(item.probability_pct).toFixed(0) + '%' : '';

            let metricsHtml = '';
            if (isFin) {
              const roe1 = item.y1_roe_pct != null ? Number(item.y1_roe_pct).toFixed(1) + '%' : '—';
              const roeT = item.terminal_roe_pct != null ? Number(item.terminal_roe_pct).toFixed(1) + '%' : '—';
              const payP = item.explicit_payout_ratio_pct != null ? Number(item.explicit_payout_ratio_pct).toFixed(0) + '%' : '—';
              const gT = item.terminal_growth_pct != null ? Number(item.terminal_growth_pct).toFixed(2) + '%' : '—';
              const fpb = val.cross_check && val.cross_check.fair_pb != null ? Number(val.cross_check.fair_pb).toFixed(2) + 'x' : '—';
              metricsHtml =
                '<span class="dcf-sc-chip is-term">' + hYrs + (isPl ? ' lat' : 'y') + '</span>' +
                '<span class="dcf-sc-chip">ROE ' + roe1 + ' → ' + roeT + '</span>' +
                '<span class="dcf-sc-chip">Payout ' + payP + ' · g ' + gT + ' · Fair P/B ' + fpb + '</span>';
            } else {
              const g1Disp = item.y1_rev_growth_pct != null ? item.y1_rev_growth_pct : item.y1_ebit_growth_pct;
              const g2Disp = item.y2_rev_growth_pct != null ? item.y2_rev_growth_pct : item.y2_ebit_growth_pct;
              const g3Disp = item.y3_rev_growth_pct != null ? item.y3_rev_growth_pct : item.y3_to_n_ebit_growth_pct;
              const tmDisp = item.target_ebit_margin_pct != null ? Number(item.target_ebit_margin_pct).toFixed(1) + '%' : '—';
              const roicDisp = item.terminal_roic_pct != null ? Number(item.terminal_roic_pct).toFixed(1) + '%' : '—';
              const taxDisp = item.terminal_tax_rate_pct != null ? (' · ' + (isPl ? 'Pod. ' : 'Tax ') + Number(item.terminal_tax_rate_pct).toFixed(1) + '%') : '';
              metricsHtml =
                '<span class="dcf-sc-chip is-term">' + hYrs + (isPl ? ' lat' : 'y') + '</span>' +
                '<span class="dcf-sc-chip">' + Number(g1Disp).toFixed(1) + '% / ' + Number(g2Disp).toFixed(1) + '% / ' + Number(g3Disp).toFixed(1) + '% · g ' + Number(item.terminal_growth_pct).toFixed(2) + '%</span>' +
                '<span class="dcf-sc-chip">EBIT ' + tmDisp + ' · ROIC ' + roicDisp + taxDisp + '</span>';
            }

            const ratKey = 'sc_' + mi + '_' + sk;
            const hasScRat = Boolean(item.horizon_rationale || item.assumptions_rationale || (Array.isArray(item.key_drivers) && item.key_drivers.length));
            const isScOpen = dcfShowRationale || openDcfRationales.has(ratKey);
            const ratBtn = hasScRat
              ? '<button type="button" class="rationale-mini-btn' + (isScOpen ? ' is-open' : '') + '" data-dcf-rat="' + ratKey + '" aria-expanded="' + (isScOpen ? 'true' : 'false') + '">' +
                  (isScOpen ? (isPl ? 'Ukryj uzasadnienie' : 'Hide rationale') : (isPl ? 'Pokaż uzasadnienie' : 'Show rationale')) +
                '</button>'
              : '';
            const driversHtml = (Array.isArray(item.key_drivers) && item.key_drivers.length)
              ? '<div><strong>' + (isPl ? 'Kluczowe czynniki: ' : 'Key drivers: ') + '</strong>' + escHtml(item.key_drivers.join(' · ')) + '</div>'
              : '';
            const argHtml = hasScRat
              ? '<div class="dcf-sc-arg"' + (isScOpen ? '' : ' hidden') + '>' +
                  (item.horizon_rationale ? '<div><strong>' + (isPl ? 'Horyzont: ' : 'Horizon: ') + '</strong>' + escHtml(item.horizon_rationale) + '</div>' : '') +
                  (item.assumptions_rationale ? '<div><strong>' + (isPl ? 'Założenia: ' : 'Assumptions: ') + '</strong>' + escHtml(item.assumptions_rationale) + '</div>' : '') +
                  driversHtml +
                '</div>'
              : '';

            return (
              '<div class="dcf-sc-card is-' + sk + '">' +
                '<div class="dcf-sc-top">' +
                  '<div class="dcf-sc-left">' +
                    '<span class="dcf-sc-pill">' + escHtml(item.label || sk) + '</span>' +
                    (probDisp ? '<span class="dcf-sc-prob">' + escHtml(probDisp) + '</span>' : '') +
                    '<span class="dcf-sc-iv">' + escHtml(iv) + '</span>' +
                    '<span class="dcf-sc-up ' + upCls + '">(' + upTxt + ')</span>' +
                  '</div>' +
                  '<div class="dcf-sc-actions">' +
                    ratBtn +
                    '<button type="button" class="dcf-sc-apply" data-apply-model="' + mi + '" data-apply-sc="' + sk + '">' + (isPl ? 'Zastosuj' : 'Apply') + '</button>' +
                  '</div>' +
                '</div>' +
                '<div class="dcf-sc-metrics">' + metricsHtml + '</div>' +
                argHtml +
              '</div>'
            );
          }).join('');

          const sensHtml = buildSensitivityTableHtml(
            m.sensitivity,
            isFin
              ? ((isPl ? 'Wrażliwość 5×5 (k_e × ROE) — ' : '5×5 Sensitivity (k_e × ROE) — ') + (m.label || ''))
              : ((isPl ? 'Analiza wrażliwości (Neutral) — ' : 'Sensitivity Matrix (Neutral) — ') + (m.label || ''))
          );

          // Model-level rationale drawer (hidden by default behind "Pokaż uzasadnienie")
          const mRatKey = 'mod_' + mi;
          const sources = Array.isArray(m.sources) ? m.sources : [];
          const tdM = m.today_data || {};
          const risksList = Array.isArray(m.key_risks) ? m.key_risks : [];
          const watchList = Array.isArray(m.quarterly_watch_metrics) ? m.quarterly_watch_metrics : [];
          const hasModRat = Boolean(
            m.lifecycle_rationale || tdM.data_notes || tdM.balance_sheet_risks_note ||
            m.market_gap_explanation || risksList.length || watchList.length || sources.length
          );
          const isModOpen = dcfShowRationale || openDcfRationales.has(mRatKey);
          const srcHtml = sources.length
            ? '<div class="qual-sources-bar" style="margin-top:4px;padding-top:6px;"><span class="muted" style="font-size:10.8px;font-weight:700;">' + (isPl ? 'Źródła:' : 'Sources:') + '</span>' +
              sources.map(function(s) {
                return s.url
                  ? '<a class="qual-source-link" href="' + escHtml(s.url) + '" target="_blank" rel="noopener noreferrer">' + escHtml(s.title || s.url) + '</a>'
                  : '<span class="qual-source-link">' + escHtml(s.title || '') + '</span>';
              }).join('') + '</div>'
            : '';

          let finExtraRat = '';
          if (isFin) {
            const opBits = [];
            if (tdM.nim_pct != null) opBits.push('NIM ' + Number(tdM.nim_pct).toFixed(2) + '%');
            if (tdM.cost_of_risk_pct != null) opBits.push('LLP ' + Number(tdM.cost_of_risk_pct).toFixed(2) + '%');
            if (tdM.npl_ratio_pct != null) opBits.push('NPL ' + Number(tdM.npl_ratio_pct).toFixed(2) + '%');
            if (tdM.efficiency_ratio_pct != null) opBits.push('Eff. ' + Number(tdM.efficiency_ratio_pct).toFixed(1) + '%');
            if (tdM.combined_ratio_pct != null) opBits.push('Combined ' + Number(tdM.combined_ratio_pct).toFixed(1) + '%');
            if (tdM.fee_income_share_pct != null) opBits.push((isPl ? 'Prowizje ' : 'Fees ') + Number(tdM.fee_income_share_pct).toFixed(0) + '%');
            finExtraRat =
              (opBits.length ? '<div class="dcf-rat-line"><strong>' + (isPl ? 'Jakość operacyjna: ' : 'Operating quality: ') + '</strong>' + escHtml(opBits.join(' · ')) + '</div>' : '') +
              (tdM.balance_sheet_risks_note ? '<div class="dcf-rat-line"><strong>' + (isPl ? 'Ryzyka bilansowe: ' : 'Balance-sheet risks: ') + '</strong>' + escHtml(tdM.balance_sheet_risks_note) + '</div>' : '') +
              (m.market_gap_explanation ? '<div class="dcf-rat-line"><strong>' + (isPl ? 'Różnica vs rynek: ' : 'Market gap: ') + '</strong>' + escHtml(m.market_gap_explanation) + '</div>' : '') +
              (risksList.length ? '<div class="dcf-rat-line"><strong>' + (isPl ? 'Główne ryzyka: ' : 'Key risks: ') + '</strong>' + escHtml(risksList.join(' · ')) + '</div>' : '') +
              (watchList.length ? '<div class="dcf-rat-line"><strong>' + (isPl ? 'Metryki kwartalne: ' : 'Quarterly watch: ') + '</strong>' + escHtml(watchList.join(' · ')) + '</div>' : '');
          }
          const modRatHtml = hasModRat
            ? '<div class="dcf-mod-rat-bar">' +
                '<button type="button" class="rationale-mini-btn' + (isModOpen ? ' is-open' : '') + '" data-dcf-rat="' + mRatKey + '" aria-expanded="' + (isModOpen ? 'true' : 'false') + '">' +
                  (isModOpen ? (isPl ? 'Ukryj uzasadnienie modelu i źródła' : 'Hide model rationale & sources') : (isPl ? 'Pokaż uzasadnienie modelu i źródła' : 'Show model rationale & sources')) +
                '</button>' +
              '</div>' +
              '<div class="dcf-model-lc-note"' + (isModOpen ? '' : ' hidden') + '>' +
                (m.lifecycle_rationale ? '<div class="dcf-rat-line"><strong>' + (isPl ? 'Cykl życia: ' : 'Lifecycle: ') + '</strong>' + escHtml(m.lifecycle_rationale) + '</div>' : '') +
                (tdM.data_notes ? '<div class="dcf-rat-line"><strong>' + (isPl ? 'Normalizacja danych: ' : 'Data notes: ') + '</strong>' + escHtml(tdM.data_notes) + '</div>' : '') +
                finExtraRat +
                srcHtml +
              '</div>'
            : '';

          let headPill = '';
          let ratePill = '';
          if (isFin) {
            headPill = finModelLabel(m.valuation_model || activeFinModel);
            ratePill = 'k_e ' + Number(m.ke_pct || 0).toFixed(2) + '%';
          } else {
            const mStage = normalizeStage(m.lifecycle_stage || (m.today_data && m.today_data.lifecycle_stage));
            headPill = LIFECYCLE_META[mStage] ? (isPl ? LIFECYCLE_META[mStage].pl : LIFECYCLE_META[mStage].en) : mStage;
            const wStart = Number(m.wacc_pct || 0);
            const wTerm = Number(m.wacc_terminal_pct || wStart);
            ratePill = Math.abs(wStart - wTerm) > 0.08
              ? ('WACC ' + wStart.toFixed(2) + '% → ' + wTerm.toFixed(2) + '%')
              : ('WACC ' + wStart.toFixed(2) + '%');
          }

          return (
            '<div class="dcf-model-col ' + cls + '" data-dcf-model-col="' + mi + '">' +
              '<div class="dcf-model-head">' +
                '<div class="dcf-model-title">' + escHtml(m.label || m.id) + ' <span class="dcf-model-lc-pill">' + escHtml(headPill) + '</span> <span class="dcf-model-wacc">' + escHtml(ratePill) + '</span></div>' +
                '<button type="button" class="dcf-model-load-btn" data-load-today="' + mi + '">' + (isPl ? 'Wczytaj dane bazowe' : 'Load Baseline') + '</button>' +
              '</div>' +
              '<div class="dcf-model-scenarios">' + scHtml + '</div>' +
              sensHtml +
              modRatHtml +
            '</div>'
          );
        }).join('');

        // 4. Cross-Model Scenario Averages & Most-Likely Probability Verdict Panel
        function buildConsensusObject() {
          if (dual.consensus_summary && dual.consensus_summary.scenarios) {
            return dual.consensus_summary;
          }
          const scOut = {};
          ['bear', 'neutral', 'bull'].forEach(function(sk) {
            const ivs = [];
            const probs = [];
            dual.models.forEach(function(m) {
              const scObj = m.scenarios && m.scenarios[sk];
              const v = scObj && scObj.valuation && Number(scObj.valuation.intrinsic_value);
              if (Number.isFinite(v)) ivs.push(v);
              const pr = scObj && scObj.probability_pct != null ? Number(scObj.probability_pct) : null;
              if (pr != null && Number.isFinite(pr)) probs.push(pr);
            });
            const avgIv = ivs.length ? ivs.reduce(function(a, b) { return a + b; }, 0) / ivs.length : 0;
            const avgPr = probs.length ? probs.reduce(function(a, b) { return a + b; }, 0) / probs.length : (sk === 'neutral' ? 50 : 25);
            scOut[sk] = {
              avg_iv: avgIv,
              avg_upside_pct: curPx > 0 ? ((avgIv / curPx) - 1) * 100 : 0,
              avg_probability_pct: avgPr,
              model_ivs: ivs,
              model_probs: probs
            };
          });
          let topSc = 'neutral';
          ['bear', 'neutral', 'bull'].forEach(function(sk) {
            if (scOut[sk].avg_probability_pct > scOut[topSc].avg_probability_pct) topSc = sk;
          });
          const expIv = ['bear', 'neutral', 'bull'].reduce(function(acc, sk) {
            return acc + (scOut[sk].avg_probability_pct / 100) * scOut[sk].avg_iv;
          }, 0);
          const picks = dual.models.map(function(m) {
            const scM = m.scenarios || {};
            let ml = m.most_likely_scenario || 'neutral';
            if (!scM[ml]) ml = 'neutral';
            return {
              id: m.id || '',
              label: m.label || m.id || '',
              most_likely: ml,
              probability_pct: Number((scM[ml] && scM[ml].probability_pct) || 50),
              rationale: m.probability_rationale || ''
            };
          });
          const agree = picks.length <= 1 || picks.every(function(p) { return p.most_likely === picks[0].most_likely; });
          return {
            scenarios: scOut,
            expected_iv: expIv,
            expected_upside_pct: curPx > 0 ? ((expIv / curPx) - 1) * 100 : 0,
            most_likely_scenario: topSc,
            most_likely_probability_pct: scOut[topSc].avg_probability_pct,
            models_agree_on_most_likely: agree,
            model_picks: picks
          };
        }

        const scNames = { bear: 'Bearish', neutral: 'Neutral', bull: 'Bullish' };
        const cons = buildConsensusObject();
        const topKey = cons.most_likely_scenario || 'neutral';
        const topName = scNames[topKey] || topKey;
        const topProb = Number(cons.most_likely_probability_pct || 0).toFixed(1) + '%';
        const expUp = Number(cons.expected_upside_pct || 0);
        const expUpCls = expUp >= 0 ? 'is-pos' : 'is-neg';
        const expUpTxt = (expUp >= 0 ? '+' : '') + expUp.toFixed(1) + '%';
        const picksList = Array.isArray(cons.model_picks) ? cons.model_picks : [];
        let verdictTxt = '';
        if (cons.models_agree_on_most_likely && picksList.length >= 2) {
          verdictTxt = isPl
            ? ('Oba modele stawiają na: ' + topName + ' (' + topProb + ')')
            : ('Both models favor: ' + topName + ' (' + topProb + ')');
        } else if (picksList.length >= 2) {
          verdictTxt = isPl
            ? ('Najwyższa średnia: ' + topName + ' (' + topProb + ') · Neon: ' + (scNames[picksList[0].most_likely] || picksList[0].most_likely) + ' vs Opus: ' + (scNames[picksList[1].most_likely] || picksList[1].most_likely))
            : ('Highest avg: ' + topName + ' (' + topProb + ') · Neon: ' + (scNames[picksList[0].most_likely] || picksList[0].most_likely) + ' vs Opus: ' + (scNames[picksList[1].most_likely] || picksList[1].most_likely));
        } else {
          verdictTxt = (isPl ? 'Najbardziej prawdopodobny: ' : 'Most likely: ') + topName + ' (' + topProb + ')';
        }

        const consCardsHtml = ['bear', 'neutral', 'bull'].map(function(sk) {
          const sObj = (cons.scenarios && cons.scenarios[sk]) || {};
          const avgIv = Number(sObj.avg_iv || 0);
          const avgUp = Number(sObj.avg_upside_pct || 0);
          const avgPr = Number(sObj.avg_probability_pct || 0);
          const uCls = avgUp >= 0 ? 'is-pos' : 'is-neg';
          const uTxt = (avgUp >= 0 ? '+' : '') + avgUp.toFixed(1) + '%';
          const isTop = sk === topKey;
          const mIvs = Array.isArray(sObj.model_ivs) ? sObj.model_ivs : [];
          const mPrs = Array.isArray(sObj.model_probs) ? sObj.model_probs : [];
          const splitParts = [];
          dual.models.forEach(function(m, idx) {
            const shortLbl = idx === 0 ? 'Neon' : 'Opus';
            const ivStr = mIvs[idx] != null ? fmtNum(mIvs[idx], 2) : '—';
            const prStr = mPrs[idx] != null ? (' (' + Number(mPrs[idx]).toFixed(0) + '%)') : '';
            splitParts.push(shortLbl + ': ' + ivStr + prStr);
          });
          return (
            '<div class="dcf-cons-sc-card is-' + sk + (isTop ? ' is-top-prob' : '') + '" data-dcf-cons-sc="' + sk + '">' +
              '<div class="dcf-cons-sc-top">' +
                '<span class="dcf-sc-pill">' + escHtml(scNames[sk]) + (isPl ? ' · średnia' : ' · avg') + '</span>' +
                '<span class="dcf-cons-sc-prob">' + avgPr.toFixed(1) + '%</span>' +
              '</div>' +
              '<div class="dcf-cons-sc-iv-row">' +
                '<span class="dcf-cons-sc-iv">' + fmtNum(avgIv, 2) + ' ' + escHtml(ccy) + '</span>' +
                '<span class="dcf-sc-up ' + uCls + '">(' + uTxt + ')</span>' +
              '</div>' +
              '<div class="dcf-cons-prob-track"><div class="dcf-cons-prob-fill" style="width:' + Math.max(2, Math.min(100, avgPr)).toFixed(1) + '%;"></div></div>' +
              '<div class="dcf-cons-sc-split">' + escHtml(splitParts.join('  ·  ')) + '</div>' +
            '</div>'
          );
        }).join('');

        const reasonBoxesHtml = picksList.filter(function(p) { return p.rationale; }).map(function(p) {
          const pScName = scNames[p.most_likely] || p.most_likely;
          return (
            '<div class="dcf-cons-reason-box">' +
              '<div class="dcf-cons-reason-head">' +
                '<span>' + escHtml(p.label) + '</span>' +
                '<span class="dcf-cons-verdict-badge is-' + escHtml(p.most_likely) + '">' + escHtml(pScName) + ' · ' + Number(p.probability_pct || 0).toFixed(0) + '%</span>' +
              '</div>' +
              '<div class="dcf-cons-reason-txt">' + escHtml(p.rationale) + '</div>' +
            '</div>'
          );
        }).join('');
        const isConsOpen = dcfShowRationale || openDcfRationales.has('cons');
        const consRatBtn = reasonBoxesHtml
          ? '<button type="button" class="rationale-mini-btn' + (isConsOpen ? ' is-open' : '') + '" data-dcf-rat="cons" aria-expanded="' + (isConsOpen ? 'true' : 'false') + '">' +
              (isConsOpen ? (isPl ? 'Ukryj uzasadnienie' : 'Hide rationale') : (isPl ? 'Pokaż uzasadnienie' : 'Show rationale')) +
            '</button>'
          : '';

        const consHtml =
          '<div class="dcf-consensus-card" id="dcf-consensus-panel">' +
            '<div class="dcf-cons-head">' +
              '<div class="dcf-cons-title-wrap">' +
                '<h3 class="dcf-cons-title">' + (isPl ? 'Konsensus modeli i najbardziej prawdopodobny scenariusz' : 'Model Consensus & Most Likely Scenario') + '</h3>' +
                '<span class="dcf-cons-verdict-badge is-' + escHtml(topKey) + '" id="dcf-consensus-verdict">' + escHtml(verdictTxt) + '</span>' +
                consRatBtn +
              '</div>' +
              '<div class="dcf-cons-expected">' +
                '<span class="dcf-cons-exp-lbl">' + (isPl ? 'Wartość ważona prawd.' : 'Probability-Weighted') + '</span>' +
                '<span class="dcf-cons-exp-val" id="dcf-consensus-expected">' + fmtNum(cons.expected_iv, 2) + ' ' + escHtml(ccy) + '</span>' +
                '<span class="dcf-sc-up ' + expUpCls + '">(' + expUpTxt + ')</span>' +
              '</div>' +
            '</div>' +
            '<div class="dcf-cons-grid">' + consCardsHtml + '</div>' +
            (reasonBoxesHtml ? '<div class="dcf-cons-reasons" id="dcf-cons-reasons"' + (isConsOpen ? '' : ' hidden') + '>' + reasonBoxesHtml + '</div>' : '') +
          '</div>';

        dualWrap.innerHTML = aiStageHtml + ffHtml + diffHtml + '<div class="dcf-models-grid">' + colsHtml + '</div>' + consHtml;

        // Bind rationale toggles inside dualWrap
        dualWrap.querySelectorAll('[data-dcf-rat]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            const key = btn.getAttribute('data-dcf-rat');
            if (!key) return;
            if (openDcfRationales.has(key)) openDcfRationales.delete(key);
            else openDcfRationales.add(key);
            renderDualModels();
          });
        });

        // Bind discrepancy resolution buttons (supports both corporate & financial fields)
        dualWrap.querySelectorAll('[data-pick-diff]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            const idx = Number(btn.getAttribute('data-pick-diff'));
            const src = btn.getAttribute('data-pick-src');
            const diffs = (activeDualData && activeDualData.today_discrepancies) || [];
            const d = diffs[idx];
            if (!d) return;
            const picked = src === 'neon' ? d.neon_val : (src === 'opus' ? d.opus_val : d.yahoo_val);
            if (isFin) {
              if (d.field === 'entity_type' && picked != null) {
                activeEntityType = String(picked);
              } else {
                const ffKey = FIN_FIELD_TO_INPUT[d.field];
                if (ffKey && FF[ffKey] && picked != null) {
                  FF[ffKey].value = String(picked);
                  if (d.field === 'valuation_model') activeFinModel = String(picked);
                }
              }
            } else if (d.field === 'lifecycle_stage' && picked != null) {
              setLifecycleStage(String(picked), true);
            } else if (d.field === 'ebit_ttm_m' && picked != null && F.margin_now) {
              const curRev = Math.max(1, numVal(F.rev, 1000));
              F.margin_now.value = ((Number(picked) / curRev) * 100).toFixed(2);
            } else {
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

        // Bind Apply Scenario (Corporate FCFF or Financial Equity)
        dualWrap.querySelectorAll('[data-apply-model]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            const mi = Number(btn.getAttribute('data-apply-model'));
            const sk = btn.getAttribute('data-apply-sc');
            const m = activeDualData && activeDualData.models && activeDualData.models[mi];
            const item = m && m.scenarios && m.scenarios[sk];
            if (!m || !item) return;
            if (m.today_data) applyTodayDataObject(m.today_data);
            if (isFin) {
              if (item.valuation_model && FF.model) {
                activeFinModel = String(item.valuation_model);
                FF.model.value = activeFinModel;
              }
              if (FF.horizon && item.horizon_years != null) FF.horizon.value = String(item.horizon_years);
              if (FF.y1_roe && item.y1_roe_pct != null) FF.y1_roe.value = Number(item.y1_roe_pct).toFixed(2);
              if (FF.y2_roe && item.y2_roe_pct != null) FF.y2_roe.value = Number(item.y2_roe_pct).toFixed(2);
              if (FF.y3_roe && item.y3_roe_pct != null) FF.y3_roe.value = Number(item.y3_roe_pct).toFixed(2);
              if (FF.term_roe && item.terminal_roe_pct != null) FF.term_roe.value = Number(item.terminal_roe_pct).toFixed(2);
              if (FF.exp_payout && item.explicit_payout_ratio_pct != null) FF.exp_payout.value = Number(item.explicit_payout_ratio_pct).toFixed(1);
              if (FF.term_g && item.terminal_growth_pct != null) FF.term_g.value = Number(item.terminal_growth_pct).toFixed(2);
              if (FF.lockout) FF.lockout.value = String(item.shortfall_lockout_years || 0);
              if (FF.dilution) FF.dilution.value = Number(item.share_dilution_pct || 0).toFixed(1);
              activeStressBetaAdj = Number(item.stress_beta_adj || 0);
              renderAll();
              return;
            }
            if (item.lifecycle_stage || m.lifecycle_stage) setLifecycleStage(item.lifecycle_stage || m.lifecycle_stage, false);
            if (F.horizon) F.horizon.value = String(item.horizon_years || 6);
            const g1 = item.y1_rev_growth_pct != null ? item.y1_rev_growth_pct : item.y1_ebit_growth_pct;
            const g2 = item.y2_rev_growth_pct != null ? item.y2_rev_growth_pct : item.y2_ebit_growth_pct;
            const g3 = item.y3_rev_growth_pct != null ? item.y3_rev_growth_pct : item.y3_to_n_ebit_growth_pct;
            if (F.y1_g && g1 != null) F.y1_g.value = Number(g1).toFixed(1);
            if (F.y2_g && g2 != null) F.y2_g.value = Number(g2).toFixed(1);
            if (F.y3_g && g3 != null) F.y3_g.value = Number(g3).toFixed(1);
            if (F.target_margin && item.target_ebit_margin_pct != null) F.target_margin.value = Number(item.target_ebit_margin_pct).toFixed(1);
            if (F.stc && item.sales_to_capital != null) F.stc.value = Number(item.sales_to_capital).toFixed(2);
            if (F.term_roic && item.terminal_roic_pct != null) F.term_roic.value = Number(item.terminal_roic_pct).toFixed(1);
            if (F.tax_marg && item.terminal_tax_rate_pct != null) F.tax_marg.value = Number(item.terminal_tax_rate_pct).toFixed(1);
            if (F.term_g && item.terminal_growth_pct != null) F.term_g.value = Number(item.terminal_growth_pct).toFixed(2);
            if (item.fade_beta != null) activeFadeWacc = Boolean(item.fade_beta);
            if (item.terminal_beta != null) activeTermBeta = Number(item.terminal_beta);
            if (item.terminal_spread_pct != null) activeTermSpread = Number(item.terminal_spread_pct);
            if (item.terminal_debt_weight_pct != null) activeTermDw = Number(item.terminal_debt_weight_pct);
            renderAll();
          });
        });
      }

      function renderFinancialAll() {
        const isPl = REPORT_LANG === 'pl';
        const inp = readFinancialInputs();
        const res = computeFinancialEquity(inp);
        lastComputedVal = res;
        const ccy = inp.currency;
        if (FF.ke_view) FF.ke_view.value = res.kePct.toFixed(2);
        if (finCcyTag) finCcyTag.textContent = ccy + ' · M';

        const cc = res.crossCheck;
        if (heroWrap) {
          const up = res.upside;
          const upCls = up == null ? '' : (up >= 0 ? 'is-upside-pos' : 'is-upside-neg');
          const upValCls = up == null ? '' : (up >= 0 ? 'is-pos' : 'is-neg');
          const upText = up == null ? '—' : ((up >= 0 ? '+' : '') + up.toFixed(1) + '%');
          heroWrap.innerHTML =
            '<div class="dcf-hero-card is-iv">' +
              '<div class="dcf-hero-lbl">' + (isPl ? 'Wartość wewnętrzna (Equity)' : 'Intrinsic Value (Equity)') + '</div>' +
              '<div class="dcf-hero-val" id="dcf-out-iv">' + fmtNum(res.iv, 2) + ' ' + escHtml(ccy) + '</div>' +
            '</div>' +
            '<div class="dcf-hero-card ' + upCls + '">' +
              '<div class="dcf-hero-lbl">' + (isPl ? 'Potencjał vs rynek' : 'Upside vs Market') + '</div>' +
              '<div class="dcf-hero-val ' + upValCls + '" id="dcf-out-upside">' + upText + '</div>' +
            '</div>' +
            '<div class="dcf-hero-card is-wacc">' +
              '<div class="dcf-hero-lbl">' + (isPl ? 'Koszt kapitału (k_e)' : 'Cost of Equity (k_e)') + '</div>' +
              '<div class="dcf-hero-val" id="dcf-out-ke">' + res.kePct.toFixed(2) + '%</div>' +
            '</div>' +
            '<div class="dcf-hero-card is-ev">' +
              '<div class="dcf-hero-lbl">' + (isPl ? 'Fair P/B vs rynek' : 'Fair P/B vs Market') + '</div>' +
              '<div class="dcf-hero-val" id="dcf-out-pb">' + cc.fairPb.toFixed(2) + 'x / ' + cc.curPb.toFixed(2) + 'x</div>' +
            '</div>';
        }

        if (finCrossWrap) {
          finCrossWrap.hidden = false;
          const capDisp = (inp.current_capital_ratio_pct != null && inp.target_capital_ratio_pct != null)
            ? (escHtml(inp.capital_metric_name) + ' ' + inp.current_capital_ratio_pct.toFixed(1) + '% vs ' + inp.target_capital_ratio_pct.toFixed(1) + '%')
            : (isPl ? 'Bufor kapitałowy' : 'Capital Buffer');
          const excSign = inp.excess_capital_m > 0 ? '+' : '';
          const bbTone = cc.buybackAccretive ? 'is-pos' : 'is-neg';
          const bbStatus = cc.buybackAccretive
            ? (isPl ? 'Tworzy wartość (> k_e)' : 'Accretive (> k_e)')
            : (isPl ? 'Poniżej k_e' : 'Below k_e');
          const auxLbl = finModelLabel(res.auxModel);
          finCrossWrap.innerHTML =
            '<div class="dcf-fin-cc-grid">' +
              '<div class="dcf-fin-cc-item"><span class="dcf-fin-cc-k">P/B · P/TBV</span><strong class="dcf-fin-cc-v">' + cc.curPb.toFixed(2) + 'x · ' + (cc.curPtbv != null ? cc.curPtbv.toFixed(2) + 'x' : '—') + '</strong><span class="dcf-fin-cc-s">Fair P/B: ' + cc.fairPb.toFixed(2) + 'x</span></div>' +
              '<div class="dcf-fin-cc-item"><span class="dcf-fin-cc-k">' + (isPl ? 'Implikowane ROE (rynek)' : 'Market-Implied ROE') + '</span><strong class="dcf-fin-cc-v">' + cc.impliedRoePct.toFixed(1) + '%</strong><span class="dcf-fin-cc-s">Model ROE: ' + res.termRoePct.toFixed(1) + '%</span></div>' +
              '<div class="dcf-fin-cc-item"><span class="dcf-fin-cc-k">' + (isPl ? 'Implikowane k_e' : 'Market-Implied k_e') + '</span><strong class="dcf-fin-cc-v">' + cc.impliedKePct.toFixed(2) + '%</strong><span class="dcf-fin-cc-s">CAPM k_e: ' + res.kePct.toFixed(2) + '%</span></div>' +
              '<div class="dcf-fin-cc-item"><span class="dcf-fin-cc-k">' + (isPl ? 'Test skupu (ROE / P/B)' : 'Buyback Test (ROE / P/B)') + '</span><strong class="dcf-fin-cc-v ' + bbTone + '">' + cc.buybackYieldPct.toFixed(1) + '%</strong><span class="dcf-fin-cc-s">' + escHtml(bbStatus) + '</span></div>' +
              '<div class="dcf-fin-cc-item"><span class="dcf-fin-cc-k">' + capDisp + '</span><strong class="dcf-fin-cc-v ' + (inp.excess_capital_m >= 0 ? 'is-pos' : 'is-neg') + '">' + excSign + escHtml(fmtCompactM(inp.excess_capital_m, ccy)) + '</strong><span class="dcf-fin-cc-s">' + (isPl ? 'P/E: ' : 'P/E: ') + (cc.curPe != null ? cc.curPe.toFixed(1) + 'x' : '—') + ' · Fair ' + cc.fairPe.toFixed(1) + 'x</span></div>' +
              '<div class="dcf-fin-cc-item"><span class="dcf-fin-cc-k">' + (isPl ? 'Cross-check: ' : 'Cross-check: ') + escHtml(auxLbl) + '</span><strong class="dcf-fin-cc-v">' + fmtNum(res.auxIv, 2) + ' ' + escHtml(ccy) + '</strong><span class="dcf-fin-cc-s">' + (isPl ? 'Dywidenda: ' : 'Div Yield: ') + cc.divYieldPct.toFixed(2) + '%</span></div>' +
            '</div>';
        }

        if (finLiveSensWrap) {
          finLiveSensWrap.innerHTML = buildSensitivityTableHtml(
            computeFinSens5x5(inp, res),
            isPl ? 'Analiza wrażliwości 5×5: k_e × ROE terminalne' : '5×5 Sensitivity Matrix: k_e × Terminal ROE'
          );
        }

        if (bridgeHeading) {
          bridgeHeading.textContent = isPl ? 'Wartość kapitału własnego (Equity) i akcji' : 'Equity Value to Per-Share Intrinsic Value';
        }
        if (bridgeGrid) {
          const sharesDisp = res.effShares >= 1000
            ? (fmtNum(res.effShares / 1000, 2) + ' B')
            : (fmtNum(res.effShares, 1) + ' M');
          const eqNeg = res.upside != null && res.upside < 0;
          const upDisp = res.upside != null
            ? ((res.upside >= 0 ? '+' : '') + res.upside.toFixed(1) + '% vs ' + fmtNum(inp.current_price, 2) + ' ' + ccy)
            : '';
          const isEr = res.modelType === 'excess_return';
          const capOp = res.capAdj >= 0 ? '+' : '−';
          const numTerms = isEr
            ? (
              '<div class="dcf-eq-term"><span class="dcf-eq-k">Book Value BV₀</span><span class="dcf-eq-v">' + escHtml(fmtCompactM(res.bv0, ccy)) + '</span></div>' +
              '<span class="dcf-eq-op">+</span>' +
              '<div class="dcf-eq-term"><span class="dcf-eq-k">' + (isPl ? 'PV(Excess Ret. 1–' + inp.horizon_years + ')' : 'PV(Excess Ret. Y1–' + inp.horizon_years + ')') + '</span><span class="dcf-eq-v">' + escHtml(fmtCompactM(res.pvErSum, ccy)) + '</span></div>' +
              '<span class="dcf-eq-op">+</span>' +
              '<div class="dcf-eq-term"><span class="dcf-eq-k">PV(Terminal ER)</span><span class="dcf-eq-v">' + escHtml(fmtCompactM(res.pvTvEr, ccy)) + '</span></div>' +
              (Math.abs(res.capAdj) > 0.5 ? ('<span class="dcf-eq-op">' + capOp + '</span><div class="dcf-eq-term"><span class="dcf-eq-k">' + (isPl ? 'Korekta kapitału' : 'Capital Adj.') + '</span><span class="dcf-eq-v">' + escHtml(fmtCompactM(Math.abs(res.capAdj), ccy)) + '</span></div>') : '')
            )
            : (
              '<div class="dcf-eq-term"><span class="dcf-eq-k">' + (isPl ? 'PV(Wypłaty/FCFE 1–' + inp.horizon_years + ')' : 'PV(Payout/FCFE Y1–' + inp.horizon_years + ')') + '</span><span class="dcf-eq-v">' + escHtml(fmtCompactM(res.pvPaySum, ccy)) + '</span></div>' +
              '<span class="dcf-eq-op">+</span>' +
              '<div class="dcf-eq-term"><span class="dcf-eq-k">PV(Terminal)</span><span class="dcf-eq-v">' + escHtml(fmtCompactM(res.pvTvPay, ccy)) + '</span></div>' +
              (Math.abs(res.capAdj) > 0.5 ? ('<span class="dcf-eq-op">' + capOp + '</span><div class="dcf-eq-term"><span class="dcf-eq-k">' + (isPl ? 'Korekta kapitału' : 'Capital Adj.') + '</span><span class="dcf-eq-v">' + escHtml(fmtCompactM(Math.abs(res.capAdj), ccy)) + '</span></div>') : '')
            );
          bridgeGrid.innerHTML =
            '<div class="dcf-eq-numerator">' +
              '<div class="dcf-eq-num-terms">' + numTerms + '</div>' +
              '<div class="dcf-eq-num-sub">' +
                '<span>Equity Value = <strong>' + escHtml(fmtCompactM(res.equityVal, ccy)) + '</strong></span>' +
                '<span>·</span>' +
                '<span>' + escHtml(finModelLabel(res.auxModel)) + ' = <strong>' + fmtNum(res.auxIv, 2) + ' ' + escHtml(ccy) + '</strong></span>' +
              '</div>' +
            '</div>' +
            '<span class="dcf-eq-op is-big">÷</span>' +
            '<div class="dcf-eq-term is-shares">' +
              '<span class="dcf-eq-k">' + (isPl ? 'Akcje rozwodnione' : 'Diluted Shares') + '</span>' +
              '<span class="dcf-eq-v">' + escHtml(sharesDisp) + '</span>' +
            '</div>' +
            '<span class="dcf-eq-op is-big">=</span>' +
            '<div class="dcf-eq-result' + (eqNeg ? ' is-neg' : '') + '" id="dcf-eq-share-result">' +
              '<span class="dcf-eq-res-lbl">' + (isPl ? 'Wartość na 1 akcję' : 'Intrinsic Value / Share') + '</span>' +
              '<span class="dcf-eq-res-val">' + fmtNum(res.iv, 2) + ' ' + escHtml(ccy) + '</span>' +
              (upDisp ? '<span class="dcf-eq-res-up">' + escHtml(upDisp) + '</span>' : '') +
            '</div>';
        }

        if (tableHeading) {
          tableHeading.textContent = isPl ? 'Projekcja Equity (ROE, Kapitał i Excess Return)' : 'Equity Projection (ROE, Book Value & Excess Return)';
        }
        if (cfHead) {
          cfHead.innerHTML =
            '<tr><th>' + (isPl ? 'Rok' : 'Year') + '</th><th>BV₀</th><th>ROE %</th><th>' + (isPl ? 'Zysk netto' : 'Net Income') + '</th><th>Payout %</th><th>' + (isPl ? 'Retencja kap.' : 'Cap. Ret.') + '</th><th>' + (isPl ? 'Wypłata/FCFE' : 'Payout/FCFE') + '</th><th>' + (isPl ? 'Wzrost BV' : 'BV Growth') + '</th><th>Excess Ret.</th><th>k_e</th><th>PV</th></tr>';
        }
        if (cfBody) {
          const isEr = res.modelType === 'excess_return';
          const rowsHtml = res.rows.map(function(r) {
            return (
              '<tr>' +
                '<td><strong>' + (isPl ? 'Rok ' : 'Year ') + r.year + '</strong></td>' +
                '<td>' + fmtNum(r.bvStart, 1) + '</td>' +
                '<td>' + r.roePct.toFixed(1) + '%</td>' +
                '<td>' + fmtNum(r.ni, 1) + '</td>' +
                '<td>' + r.payoutRatioPct.toFixed(0) + '%</td>' +
                '<td>' + fmtNum(r.reinv, 1) + '</td>' +
                '<td><strong>' + fmtNum(r.payout, 1) + '</strong></td>' +
                '<td>' + (r.bvGrowthPct >= 0 ? '+' : '') + r.bvGrowthPct.toFixed(1) + '%</td>' +
                '<td>' + fmtNum(r.er, 1) + '</td>' +
                '<td>' + r.kePct.toFixed(2) + '%</td>' +
                '<td><strong>' + fmtNum(isEr ? r.pvEr : r.pvPay, 1) + '</strong></td>' +
              '</tr>'
            );
          }).join('');
          const trm = res.termRow;
          const termHtml =
            '<tr class="dcf-terminal-row">' +
              '<td>Terminal (TV)</td>' +
              '<td>' + fmtNum(trm.bvStart, 1) + '</td>' +
              '<td>' + trm.roePct.toFixed(1) + '%</td>' +
              '<td>' + fmtNum(trm.ni, 1) + '</td>' +
              '<td>' + trm.payoutRatioPct.toFixed(0) + '%</td>' +
              '<td>' + fmtNum(trm.reinv, 1) + '</td>' +
              '<td><strong>TV: ' + fmtNum(isEr ? trm.tvEr : trm.tvPay, 0) + '</strong></td>' +
              '<td>+' + trm.bvGrowthPct.toFixed(2) + '%</td>' +
              '<td>' + fmtNum(trm.er, 1) + '</td>' +
              '<td>' + trm.kePct.toFixed(2) + '%</td>' +
              '<td><strong>' + fmtNum(isEr ? trm.pvEr : trm.pvPay, 1) + '</strong></td>' +
            '</tr>';
          cfBody.innerHTML = rowsHtml + termHtml;
        }
      }

      function renderAll() {
        const isPl = REPORT_LANG === 'pl';
        if (!hasSavedDcf(activeDualData) && !manualEntryOpen) {
          syncDcfVisibility();
          return;
        }
        if (isFinancialMode()) {
          renderFinancialAll();
          return;
        }
        if (finCrossWrap) { finCrossWrap.innerHTML = ''; finCrossWrap.hidden = true; }
        if (bridgeHeading) {
          bridgeHeading.textContent = isPl ? 'Wartość przedsiębiorstwa i akcji' : 'Enterprise to Per-Share Value';
        }
        if (tableHeading) {
          tableHeading.textContent = isPl ? 'Projekcja FCFF' : 'FCFF Projection';
        }
        if (cfHead) {
          cfHead.innerHTML =
            '<tr><th>' + (isPl ? 'Rok' : 'Year') + '</th><th>' + (isPl ? 'Przychody' : 'Revenue') + '</th><th>' + (isPl ? 'Wzrost' : 'Growth') + '</th><th>' + (isPl ? 'Marża EBIT' : 'EBIT %') + '</th><th>EBIT</th><th>' + (isPl ? 'Podatek %' : 'Tax %') + '</th><th>NOPAT</th><th>' + (isPl ? 'Reinwestycje' : 'Reinv.') + '</th><th>FCFF</th><th>WACC</th><th>PV(FCFF)</th></tr>';
        }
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
          const waccHero = Math.abs(res.waccPct - res.waccTermPct) > 0.08
            ? (res.waccPct.toFixed(2) + '% → ' + res.waccTermPct.toFixed(2) + '%')
            : (res.waccPct.toFixed(2) + '%');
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
              '<div class="dcf-hero-val" id="dcf-out-wacc">' + waccHero + '</div>' +
            '</div>' +
            '<div class="dcf-hero-card is-ev">' +
              '<div class="dcf-hero-lbl">Enterprise Value</div>' +
              '<div class="dcf-hero-val" id="dcf-out-ev">' + escHtml(fmtCompactM(res.ev, ccy)) + '</div>' +
            '</div>';
        }

        if (liveSensWrap) {
          liveSensWrap.innerHTML = buildSensitivityTableHtml(
            computeLiveSens(inp, res),
            isPl ? 'Analiza wrażliwości: WACC × g' : 'Sensitivity Matrix: WACC × g'
          );
        }

        if (bridgeGrid) {
          const sharesDisp = inp.diluted_shares_m >= 1000
            ? (fmtNum(inp.diluted_shares_m / 1000, 2) + ' B')
            : (fmtNum(inp.diluted_shares_m, 1) + ' M');
          const eqNeg = res.upside != null && res.upside < 0;
          const upDisp = res.upside != null
            ? ((res.upside >= 0 ? '+' : '') + res.upside.toFixed(1) + '% vs ' + fmtNum(inp.current_price, 2) + ' ' + ccy)
            : '';
          bridgeGrid.innerHTML =
            '<div class="dcf-eq-numerator">' +
              '<div class="dcf-eq-num-terms">' +
                '<div class="dcf-eq-term"><span class="dcf-eq-k">' + (isPl ? 'PV(FCFF 1–' + inp.horizon_years + ')' : 'PV(FCFF Y1–' + inp.horizon_years + ')') + '</span><span class="dcf-eq-v">' + escHtml(fmtCompactM(res.pvExplicit, ccy)) + '</span></div>' +
                '<span class="dcf-eq-op">+</span>' +
                '<div class="dcf-eq-term"><span class="dcf-eq-k">PV(Terminal)</span><span class="dcf-eq-v">' + escHtml(fmtCompactM(res.pvTv, ccy)) + '</span></div>' +
                '<span class="dcf-eq-op">+</span>' +
                '<div class="dcf-eq-term"><span class="dcf-eq-k">' + (isPl ? 'Gotówka' : 'Cash') + '</span><span class="dcf-eq-v">' + escHtml(fmtCompactM(inp.cash_m, ccy)) + '</span></div>' +
                '<span class="dcf-eq-op">−</span>' +
                '<div class="dcf-eq-term"><span class="dcf-eq-k">' + (isPl ? 'Dług' : 'Debt') + '</span><span class="dcf-eq-v">' + escHtml(fmtCompactM(inp.total_debt_m, ccy)) + '</span></div>' +
              '</div>' +
              '<div class="dcf-eq-num-sub">' +
                '<span>Enterprise Value = <strong>' + escHtml(fmtCompactM(res.ev, ccy)) + '</strong></span>' +
                '<span>·</span>' +
                '<span>Equity Value = <strong>' + escHtml(fmtCompactM(res.equityVal, ccy)) + '</strong></span>' +
              '</div>' +
            '</div>' +
            '<span class="dcf-eq-op is-big">÷</span>' +
            '<div class="dcf-eq-term is-shares">' +
              '<span class="dcf-eq-k">' + (isPl ? 'Liczba akcji' : 'Diluted Shares') + '</span>' +
              '<span class="dcf-eq-v">' + escHtml(sharesDisp) + '</span>' +
            '</div>' +
            '<span class="dcf-eq-op is-big">=</span>' +
            '<div class="dcf-eq-result' + (eqNeg ? ' is-neg' : '') + '" id="dcf-eq-share-result">' +
              '<span class="dcf-eq-res-lbl">' + (isPl ? 'Wartość na 1 akcję' : 'Intrinsic Value / Share') + '</span>' +
              '<span class="dcf-eq-res-val">' + fmtNum(res.iv, 2) + ' ' + escHtml(ccy) + '</span>' +
              (upDisp ? '<span class="dcf-eq-res-up">' + escHtml(upDisp) + '</span>' : '') +
            '</div>';
        }

        if (cfBody) {
          const rowsHtml = res.rows.map(function(r) {
            const taxCls = r.shielded ? 'dcf-tax-shield' : (Math.abs(r.taxRatePct - inp.effective_tax_rate_pct) > 0.5 ? 'dcf-tax-climb' : '');
            return (
              '<tr>' +
                '<td><strong>' + (isPl ? 'Rok ' : 'Year ') + r.year + '</strong></td>' +
                '<td>' + fmtNum(r.rev, 1) + '</td>' +
                '<td>' + (r.growthPct >= 0 ? '+' : '') + r.growthPct.toFixed(1) + '%</td>' +
                '<td>' + r.marginPct.toFixed(1) + '%</td>' +
                '<td>' + fmtNum(r.ebit, 1) + '</td>' +
                '<td class="' + taxCls + '">' + r.taxRatePct.toFixed(1) + '%' + (r.shielded ? ' (NOL)' : '') + '</td>' +
                '<td>' + fmtNum(r.nopat, 1) + '</td>' +
                '<td>−' + fmtNum(r.reinv, 1) + '</td>' +
                '<td><strong>' + fmtNum(r.fcff, 1) + '</strong></td>' +
                '<td>' + r.waccPct.toFixed(2) + '%</td>' +
                '<td><strong>' + fmtNum(r.pv, 1) + '</strong></td>' +
              '</tr>'
            );
          }).join('');
          const trm = res.termRow;
          const termHtml =
            '<tr class="dcf-terminal-row">' +
              '<td>Terminal (TV)</td>' +
              '<td>' + fmtNum(trm.rev, 1) + '</td>' +
              '<td>' + (trm.growthPct >= 0 ? '+' : '') + trm.growthPct.toFixed(2) + '%</td>' +
              '<td>' + trm.marginPct.toFixed(1) + '%</td>' +
              '<td>' + fmtNum(trm.ebit, 1) + '</td>' +
              '<td class="dcf-tax-climb">' + trm.taxRatePct.toFixed(1) + '%</td>' +
              '<td>' + fmtNum(trm.nopat, 1) + '</td>' +
              '<td>−' + fmtNum(trm.reinv, 1) + '</td>' +
              '<td><strong>TV: ' + fmtNum(trm.tv, 0) + '</strong></td>' +
              '<td>' + trm.waccPct.toFixed(2) + '%</td>' +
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
        activeIndustry = String(rec.industry || '');
        activeCountry = String(inp.country_code || 'US');
        activeDualData = rec.ai_scenarios || null;
        manualEntryOpen = false;
        dcfShowRationale = false;
        openDcfRationales.clear();
        activeStressBetaAdj = 0.0;

        const savedApproach = activeDualData && activeDualData.valuation_approach;
        activeApproach = (savedApproach === 'equity_only' || rec.valuation_approach === 'equity_only')
          ? 'equity_only'
          : 'corporate_fcff';
        activeEntityType = String(
          (activeDualData && activeDualData.entity_type) || rec.entity_type || (activeApproach === 'equity_only' ? 'commercial_bank' : 'non_financial')
        );
        activeFinModel = String(
          (activeDualData && activeDualData.valuation_model) || rec.valuation_model || 'excess_return'
        );

        if (activeApproach === 'equity_only') {
          const baseFin = Object.assign(
            {},
            rec.financial_today || {},
            (activeDualData && activeDualData.yahoo_today) || {},
            (activeDualData && activeDualData.consensus_today) || {}
          );
          const pxF = Number(baseFin.current_price || inp.current_price || 100);
          const mcapF = Number(baseFin.market_cap_m || rec.market_cap_m || pxF * Number(inp.diluted_shares_m || 100));
          const bvF = Number(baseFin.book_value_m || mcapF * 0.72);
          const tbvF = Number(baseFin.tangible_book_value_m || bvF * 0.85);
          const roeF = Number(baseFin.normalized_roe_pct != null ? baseFin.normalized_roe_pct : 13.5);
          const payF = Number(baseFin.total_payout_ratio_pct != null ? baseFin.total_payout_ratio_pct : 55);
          activeCapMetricName = String(baseFin.capital_metric_name || (activeEntityType === 'insurer' ? 'Solvency II' : 'CET1'));
          activeDivYieldPct = Number(baseFin.dividend_yield_pct != null ? baseFin.dividend_yield_pct : 2.2);

          if (FF.price) FF.price.value = pxF.toFixed(2);
          if (FF.mcap) FF.mcap.value = mcapF.toFixed(1);
          if (FF.bv) FF.bv.value = bvF.toFixed(1);
          if (FF.tbv) FF.tbv.value = tbvF.toFixed(1);
          if (FF.roe_norm) FF.roe_norm.value = roeF.toFixed(2);
          if (FF.payout_now) FF.payout_now.value = payF.toFixed(1);
          if (FF.cap_cur) FF.cap_cur.value = baseFin.current_capital_ratio_pct != null ? Number(baseFin.current_capital_ratio_pct).toFixed(2) : '';
          if (FF.cap_tgt) FF.cap_tgt.value = baseFin.target_capital_ratio_pct != null ? Number(baseFin.target_capital_ratio_pct).toFixed(2) : '';
          if (FF.exc_cap) FF.exc_cap.value = Number(baseFin.excess_capital_m || 0).toFixed(1);
          if (FF.beta_e) FF.beta_e.value = Number(baseFin.beta_e || inp.beta || 1.10).toFixed(2);
          if (FF.rf) FF.rf.value = Number(baseFin.rf_pct || inp.rf_pct || 4.25).toFixed(2);
          if (FF.erp) FF.erp.value = Number(baseFin.erp_pct || inp.erp_pct || DCF_DATA.us_implied_erp || 4.23).toFixed(2);
          if (FF.crp) FF.crp.value = Number(baseFin.crp_pct || inp.crp_pct || 0).toFixed(2);
          if (FF.model) FF.model.value = activeFinModel;
          if (FF.horizon) FF.horizon.value = String(activeFinModel === 'multistage_fintech' ? 8 : 5);
          if (FF.term_g) FF.term_g.value = Number(Math.min(2.8, Number(baseFin.rf_pct || 4.25) - 1.0)).toFixed(2);
          if (FF.exp_payout) FF.exp_payout.value = payF.toFixed(1);
          if (FF.y1_roe) FF.y1_roe.value = roeF.toFixed(2);
          if (FF.y2_roe) FF.y2_roe.value = roeF.toFixed(2);
          if (FF.y3_roe) FF.y3_roe.value = roeF.toFixed(2);
          if (FF.term_roe) FF.term_roe.value = Math.max(9.0, roeF * 0.92).toFixed(2);
          if (FF.lockout) FF.lockout.value = '0';
          if (FF.dilution) FF.dilution.value = '0.0';

          if (activeDualData && activeDualData.manual_snapshot && activeDualData.manual_snapshot.valuation_approach === 'equity_only') {
            const ms = activeDualData.manual_snapshot;
            if (ms.today) applyTodayDataObject(ms.today);
            if (ms.scenario) {
              const sc = ms.scenario;
              if (FF.horizon && sc.horizon_years != null) FF.horizon.value = String(sc.horizon_years);
              if (FF.y1_roe && sc.y1_roe_pct != null) FF.y1_roe.value = Number(sc.y1_roe_pct).toFixed(2);
              if (FF.y2_roe && sc.y2_roe_pct != null) FF.y2_roe.value = Number(sc.y2_roe_pct).toFixed(2);
              if (FF.y3_roe && sc.y3_roe_pct != null) FF.y3_roe.value = Number(sc.y3_roe_pct).toFixed(2);
              if (FF.term_roe && sc.terminal_roe_pct != null) FF.term_roe.value = Number(sc.terminal_roe_pct).toFixed(2);
              if (FF.exp_payout && sc.explicit_payout_ratio_pct != null) FF.exp_payout.value = Number(sc.explicit_payout_ratio_pct).toFixed(1);
              if (FF.term_g && sc.terminal_growth_pct != null) FF.term_g.value = Number(sc.terminal_growth_pct).toFixed(2);
              if (FF.lockout && sc.shortfall_lockout_years != null) FF.lockout.value = String(sc.shortfall_lockout_years);
              if (FF.dilution && sc.share_dilution_pct != null) FF.dilution.value = Number(sc.share_dilution_pct).toFixed(1);
            }
          } else if (activeDualData && Array.isArray(activeDualData.models) && activeDualData.models[0]) {
            const m0 = activeDualData.models[0];
            if (m0.today_data) applyTodayDataObject(m0.today_data);
            const neu = m0.scenarios && m0.scenarios.neutral;
            if (neu) {
              if (FF.horizon && neu.horizon_years != null) FF.horizon.value = String(neu.horizon_years);
              if (FF.y1_roe && neu.y1_roe_pct != null) FF.y1_roe.value = Number(neu.y1_roe_pct).toFixed(2);
              if (FF.y2_roe && neu.y2_roe_pct != null) FF.y2_roe.value = Number(neu.y2_roe_pct).toFixed(2);
              if (FF.y3_roe && neu.y3_roe_pct != null) FF.y3_roe.value = Number(neu.y3_roe_pct).toFixed(2);
              if (FF.term_roe && neu.terminal_roe_pct != null) FF.term_roe.value = Number(neu.terminal_roe_pct).toFixed(2);
              if (FF.exp_payout && neu.explicit_payout_ratio_pct != null) FF.exp_payout.value = Number(neu.explicit_payout_ratio_pct).toFixed(1);
              if (FF.term_g && neu.terminal_growth_pct != null) FF.term_g.value = Number(neu.terminal_growth_pct).toFixed(2);
              if (FF.lockout) FF.lockout.value = String(neu.shortfall_lockout_years || 0);
              if (FF.dilution) FF.dilution.value = Number(neu.share_dilution_pct || 0).toFixed(1);
            }
          }

          renderCompanyStrip();
          renderCompanyBanner();
          setStatusPills({ warnings: rec.warnings || [] });
          syncDcfVisibility();
          if (hasSavedDcf(activeDualData)) {
            renderDualModels();
            renderAll();
          }
          return;
        }

        const price = Number(inp.current_price || 100);
        const mcap = rec.market_cap_m != null ? Number(rec.market_cap_m) : (price * Number(inp.diluted_shares_m || 100));
        const rev = Number(inp.revenue_ttm_m || 1000);
        const mNow = Number(inp.ebit_margin_ttm_pct != null ? inp.ebit_margin_ttm_pct : 20);
        const spread = rec.credit_spread_pct != null ? Number(rec.credit_spread_pct) : Math.max(0.5, Number(inp.pretax_cost_of_debt_pct || 5.3) - Number(inp.rf_pct || 4.25));
        const rating = String(rec.synthetic_rating || 'A');
        const stc = Number(inp.sales_to_capital || 2.2);
        const effTax = Number(inp.effective_tax_rate_pct != null ? inp.effective_tax_rate_pct : 19);
        const margTax = Number(inp.marginal_tax_rate_pct != null ? inp.marginal_tax_rate_pct : 25);
        const nol = Number(rec.nol_carryforward_m || 0);
        const betaVal = Number(inp.beta || 1.05);
        const stageInit = normalizeStage(
          rec.lifecycle_stage ||
          (activeDualData && activeDualData.models && activeDualData.models[0] && activeDualData.models[0].lifecycle_stage) ||
          (mNow <= 0 ? 'startup' : (Number(inp.y1_rev_growth_pct || 8) >= 12 ? 'growth' : 'mature'))
        );

        setLifecycleStage(stageInit, false);
        if (F.price) F.price.value = price.toFixed(2);
        if (F.mcap) F.mcap.value = mcap.toFixed(1);
        if (F.debt) F.debt.value = Number(inp.total_debt_m || 0).toFixed(1);
        if (F.cash) F.cash.value = Number(inp.cash_m || 0).toFixed(1);
        if (F.rev) F.rev.value = rev.toFixed(1);
        if (F.margin_now) F.margin_now.value = mNow.toFixed(2);
        if (F.tax_eff) F.tax_eff.value = effTax.toFixed(2);
        if (F.tax_marg) F.tax_marg.value = margTax.toFixed(1);
        if (F.nol) F.nol.value = nol.toFixed(1);
        if (F.beta) F.beta.value = betaVal.toFixed(2);
        if (F.rf) F.rf.value = Number(inp.rf_pct || 4.25).toFixed(2);
        if (F.erp) F.erp.value = Number(inp.erp_pct || DCF_DATA.us_implied_erp || 4.23).toFixed(2);
        if (F.rating && ratingMap.has(rating)) F.rating.value = rating;
        if (F.spread) F.spread.value = spread.toFixed(2);
        if (F.horizon) F.horizon.value = String(Number(inp.horizon_years || 6));
        if (F.y1_g) F.y1_g.value = Number(inp.y1_rev_growth_pct || 10).toFixed(1);
        if (F.y2_g) F.y2_g.value = Number(inp.y2_rev_growth_pct || 8).toFixed(1);
        if (F.y3_g) F.y3_g.value = Number(inp.y3_rev_growth_pct || 6).toFixed(1);
        if (F.target_margin) F.target_margin.value = Number(inp.target_ebit_margin_pct != null ? inp.target_ebit_margin_pct : mNow).toFixed(1);
        if (F.stc) F.stc.value = stc.toFixed(2);
        if (F.term_roic) F.term_roic.value = Number(inp.terminal_roic_pct || 12).toFixed(1);
        if (F.term_g) F.term_g.value = Number(inp.terminal_growth_pct || 2.5).toFixed(2);
        const doFadeInit = (stageInit === 'startup' || stageInit === 'growth');
        const stMetaInit = LIFECYCLE_META[stageInit] || LIFECYCLE_META.mature;
        const debtVal = Number(inp.total_debt_m || 0);
        const curDwInit = (mcap + debtVal) > 0 ? (debtVal / (mcap + debtVal)) * 100 : 0;
        activeFadeWacc = doFadeInit;
        activeTermBeta = doFadeInit ? Math.min(betaVal, Number(stMetaInit.target_beta || 1.05)) : betaVal;
        activeTermSpread = doFadeInit ? Math.min(spread, Number(stMetaInit.target_spread_pct || 0.92)) : spread;
        activeTermDw = doFadeInit ? Math.min(45, Math.max(curDwInit, Number(stMetaInit.target_debt_weight_pct || 12))) : curDwInit;

        // If saved Dual-AI or manual snapshot exists, hydrate calculator cleanly
        if (activeDualData && activeDualData.manual_snapshot) {
          const ms = activeDualData.manual_snapshot;
          if (ms.today) applyTodayDataObject(ms.today);
          if (ms.scenario) {
            const sc = ms.scenario;
            if (F.horizon && sc.horizon_years != null) F.horizon.value = String(sc.horizon_years);
            const g1 = sc.y1_rev_growth_pct != null ? sc.y1_rev_growth_pct : sc.y1_ebit_growth_pct;
            const g2 = sc.y2_rev_growth_pct != null ? sc.y2_rev_growth_pct : sc.y2_ebit_growth_pct;
            const g3 = sc.y3_rev_growth_pct != null ? sc.y3_rev_growth_pct : sc.y3_to_n_ebit_growth_pct;
            if (F.y1_g && g1 != null) F.y1_g.value = Number(g1).toFixed(1);
            if (F.y2_g && g2 != null) F.y2_g.value = Number(g2).toFixed(1);
            if (F.y3_g && g3 != null) F.y3_g.value = Number(g3).toFixed(1);
            if (F.target_margin && sc.target_ebit_margin_pct != null) F.target_margin.value = Number(sc.target_ebit_margin_pct).toFixed(1);
            if (F.stc && sc.sales_to_capital != null) F.stc.value = Number(sc.sales_to_capital).toFixed(2);
            if (F.term_roic && sc.terminal_roic_pct != null) F.term_roic.value = Number(sc.terminal_roic_pct).toFixed(1);
            if (F.term_g && sc.terminal_growth_pct != null) F.term_g.value = Number(sc.terminal_growth_pct).toFixed(2);
            if (sc.fade_wacc != null || sc.fade_beta != null) activeFadeWacc = Boolean(sc.fade_wacc != null ? sc.fade_wacc : sc.fade_beta);
            if (sc.terminal_beta != null) activeTermBeta = Number(sc.terminal_beta);
            if (sc.terminal_spread_pct != null) activeTermSpread = Number(sc.terminal_spread_pct);
            if (sc.terminal_debt_weight_pct != null) activeTermDw = Number(sc.terminal_debt_weight_pct);
          }
        } else if (activeDualData && Array.isArray(activeDualData.models) && activeDualData.models[0]) {
          const neu = activeDualData.models[0].scenarios && activeDualData.models[0].scenarios.neutral;
          if (neu && F.horizon) F.horizon.value = String(neu.horizon_years || 6);
          if (neu && neu.fade_beta != null) activeFadeWacc = Boolean(neu.fade_beta);
          if (neu && neu.terminal_beta != null) activeTermBeta = Number(neu.terminal_beta);
          if (neu && neu.terminal_spread_pct != null) activeTermSpread = Number(neu.terminal_spread_pct);
          if (neu && neu.terminal_debt_weight_pct != null) activeTermDw = Number(neu.terminal_debt_weight_pct);
          if (neu && F.tax_marg && neu.terminal_tax_rate_pct != null) F.tax_marg.value = Number(neu.terminal_tax_rate_pct).toFixed(1);
        }

        renderCompanyStrip();
        renderCompanyBanner();
        setStatusPills({ warnings: rec.warnings || [] });
        syncDcfVisibility();
        if (hasSavedDcf(activeDualData)) {
          renderDualModels();
          renderAll();
        }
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
        const evName = (el.tagName === 'SELECT' || el.type === 'checkbox') ? 'change' : 'input';
        el.addEventListener(evName, function() {
          if (el === F.rating) {
            const sp = ratingMap.get(String(F.rating.value));
            if (sp != null && F.spread) F.spread.value = sp.toFixed(2);
          }
          renderAll();
        });
      });

      Object.keys(FF).forEach(function(k) {
        const el = FF[k];
        if (!el || el === FF.ke_view) return;
        const evName = (el.tagName === 'SELECT' || el.type === 'checkbox') ? 'change' : 'input';
        el.addEventListener(evName, function() {
          if (el === FF.model) activeFinModel = String(FF.model.value || 'excess_return');
          renderAll();
        });
      });

      if (ratToggleBtn) {
        ratToggleBtn.addEventListener('click', function() {
          dcfShowRationale = !dcfShowRationale;
          if (!dcfShowRationale) openDcfRationales.clear();
          syncDcfVisibility();
          renderDualModels();
        });
      }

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
          const isFin = isFinancialMode();
          const inp = isFin ? readFinancialInputs() : readSimpleInputs();
          const isPl = REPORT_LANG === 'pl';
          if (IS_DEMO) {
            setStatusPills({ info: isPl ? 'Podgląd demo — w aplikacji desktopowej oba modele (Gemini 4 Neon XHigh i Opus 5.5 High) niezależnie badają sieć i raporty spółki.' : 'Demo preview — in Desktop mode both Gemini 4 Neon XHigh & Opus 5.5 High independently audit filings & forecasts.' });
            return;
          }
          if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.generate_dcf_ai_scenarios) {
            setStatusPills({ warnings: [isPl ? 'Audyt wyceny AI działa w aplikacji desktopowej.' : 'Live Dual-AI valuation requires the Desktop app.'] });
            return;
          }
          aiBtn.disabled = true;
          aiBtn.textContent = isPl ? 'Neon XHigh + Opus 5.5 analizują spółkę…' : 'Neon XHigh + Opus 5.5 researching…';
          setStatusPills({ info: isPl ? 'Oba modele niezależnie weryfikują dane bieżące i budują scenariusze Bearish / Neutral / Bullish…' : 'Both models are independently verifying current data & building Bearish / Neutral / Bullish models…' });
          try {
            const payloadInp = Object.assign({}, inp, { domain: activeDomain, industry: activeIndustry });
            const res = await window.pywebview.api.generate_dcf_ai_scenarios(payloadInp, '', REPORT_LANG, '');
            if (!res || !res.ok || !res.result) throw new Error((res && res.error) || 'Dual-AI valuation failed.');
            activeDualData = res.result;
            const rec = catalogMap.get(activeSymbol);
            if (rec) rec.ai_scenarios = activeDualData;
            if (activeDualData.valuation_approach === 'equity_only') {
              activeApproach = 'equity_only';
              if (activeDualData.entity_type) activeEntityType = String(activeDualData.entity_type);
              if (activeDualData.valuation_model) activeFinModel = String(activeDualData.valuation_model);
              if (rec) {
                rec.valuation_approach = 'equity_only';
                rec.entity_type = activeEntityType;
                rec.valuation_model = activeFinModel;
              }
            }
            if (activeDualData.consensus_today) applyTodayDataObject(activeDualData.consensus_today);
            if (Array.isArray(activeDualData.models) && activeDualData.models[0]) {
              const m0 = activeDualData.models[0];
              const neu = m0.scenarios && m0.scenarios.neutral;
              if (isFinancialMode()) {
                if (neu) {
                  if (FF.horizon && neu.horizon_years != null) FF.horizon.value = String(neu.horizon_years);
                  if (FF.y1_roe && neu.y1_roe_pct != null) FF.y1_roe.value = Number(neu.y1_roe_pct).toFixed(2);
                  if (FF.y2_roe && neu.y2_roe_pct != null) FF.y2_roe.value = Number(neu.y2_roe_pct).toFixed(2);
                  if (FF.y3_roe && neu.y3_roe_pct != null) FF.y3_roe.value = Number(neu.y3_roe_pct).toFixed(2);
                  if (FF.term_roe && neu.terminal_roe_pct != null) FF.term_roe.value = Number(neu.terminal_roe_pct).toFixed(2);
                  if (FF.exp_payout && neu.explicit_payout_ratio_pct != null) FF.exp_payout.value = Number(neu.explicit_payout_ratio_pct).toFixed(1);
                  if (FF.term_g && neu.terminal_growth_pct != null) FF.term_g.value = Number(neu.terminal_growth_pct).toFixed(2);
                }
              } else {
                if (m0.lifecycle_stage) setLifecycleStage(m0.lifecycle_stage, false);
                if (neu) {
                  if (F.horizon) F.horizon.value = String(neu.horizon_years || 6);
                  const g1 = neu.y1_rev_growth_pct != null ? neu.y1_rev_growth_pct : neu.y1_ebit_growth_pct;
                  const g2 = neu.y2_rev_growth_pct != null ? neu.y2_rev_growth_pct : neu.y2_ebit_growth_pct;
                  const g3 = neu.y3_rev_growth_pct != null ? neu.y3_rev_growth_pct : neu.y3_to_n_ebit_growth_pct;
                  if (F.y1_g && g1 != null) F.y1_g.value = Number(g1).toFixed(1);
                  if (F.y2_g && g2 != null) F.y2_g.value = Number(g2).toFixed(1);
                  if (F.y3_g && g3 != null) F.y3_g.value = Number(g3).toFixed(1);
                  if (F.target_margin && neu.target_ebit_margin_pct != null) F.target_margin.value = Number(neu.target_ebit_margin_pct).toFixed(1);
                  if (F.stc && neu.sales_to_capital != null) F.stc.value = Number(neu.sales_to_capital).toFixed(2);
                  if (F.term_roic && neu.terminal_roic_pct != null) F.term_roic.value = Number(neu.terminal_roic_pct).toFixed(1);
                  if (F.tax_marg && neu.terminal_tax_rate_pct != null) F.tax_marg.value = Number(neu.terminal_tax_rate_pct).toFixed(1);
                  if (F.term_g && neu.terminal_growth_pct != null) F.term_g.value = Number(neu.terminal_growth_pct).toFixed(2);
                  if (neu.fade_beta != null) activeFadeWacc = Boolean(neu.fade_beta);
                  if (neu.terminal_beta != null) activeTermBeta = Number(neu.terminal_beta);
                  if (neu.terminal_spread_pct != null) activeTermSpread = Number(neu.terminal_spread_pct);
                  if (neu.terminal_debt_weight_pct != null) activeTermDw = Number(neu.terminal_debt_weight_pct);
                }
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
            syncDcfVisibility();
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
            aiBtn.textContent = isPl ? 'Audyt wyceny: Gemini 4 Neon XHigh + Opus 5.5' : 'Valuation Audit: Gemini 4 Neon XHigh + Opus 5.5';
          }
        });
      }

      if (saveBtn) {
        saveBtn.addEventListener('click', async function() {
          const isPl = REPORT_LANG === 'pl';
          const isFin = isFinancialMode();
          const inp = isFin ? readFinancialInputs() : readSimpleInputs();
          const val = isFin ? computeFinancialEquity(inp) : computeSimpleDcf(inp);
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
                syncDcfVisibility();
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
            valuation_approach: isFin ? 'equity_only' : 'corporate_fcff',
            entity_type: isFin ? activeEntityType : 'non_financial',
            valuation_model: isFin ? inp.valuation_model : 'fcff',
            saved_at: nowIso,
            manual_snapshot: isFin ? {
              valuation_approach: 'equity_only',
              today: inp,
              scenario: inp,
              valuation: {
                intrinsic_value: val.iv,
                ke_pct: val.kePct,
                upside_pct: val.upside
              }
            } : {
              today: {
                lifecycle_stage: inp.lifecycle_stage,
                current_price: inp.current_price,
                market_cap_m: inp.market_cap_m,
                total_debt_m: inp.total_debt_m,
                cash_m: inp.cash_m,
                revenue_ttm_m: inp.revenue_ttm_m,
                ebit_margin_ttm_pct: inp.ebit_margin_ttm_pct,
                ebit_ttm_m: inp.ebit_ttm_m,
                effective_tax_rate_pct: inp.effective_tax_rate_pct,
                marginal_tax_rate_pct: inp.marginal_tax_rate_pct,
                nol_carryforward_m: inp.nol_carryforward_m,
                beta: inp.beta,
                rf_pct: inp.rf_pct,
                erp_pct: inp.erp_pct,
                credit_rating: inp.credit_rating,
                credit_spread_pct: inp.spread_pct,
                sales_to_capital: inp.sales_to_capital
              },
              scenario: {
                horizon_years: inp.horizon_years,
                y1_rev_growth_pct: inp.y1_g,
                y2_rev_growth_pct: inp.y2_g,
                y3_rev_growth_pct: inp.y3_g,
                target_ebit_margin_pct: inp.target_ebit_margin_pct,
                sales_to_capital: inp.sales_to_capital,
                terminal_growth_pct: inp.term_g,
                terminal_roic_pct: inp.terminal_roic_pct,
                fade_beta: inp.fade_beta,
                fade_wacc: inp.fade_wacc,
                terminal_beta: inp.terminal_beta,
                terminal_spread_pct: inp.terminal_spread_pct,
                terminal_debt_weight_pct: inp.terminal_debt_weight_pct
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
          syncDcfVisibility();
          if (window.__sptNotifyCompanyAnalysisChanged) window.__sptNotifyCompanyAnalysisChanged();
          setStatusPills({ info: (isPl ? 'Zapisano model DCF: ' : 'Saved DCF snapshot: ') + nowIso });
        });
      }

      if (deleteBtn) {
        deleteBtn.addEventListener('click', async function() {
          const sym = activeSymbol;
          if (!sym) return;
          if (!IS_DEMO && window.pywebview && window.pywebview.api && window.pywebview.api.delete_dcf_analysis) {
            const res = await window.pywebview.api.delete_dcf_analysis(sym, '');
            if (res && res.ok && Array.isArray(res.archive)) savedDcfArchive = res.archive.slice();
          }
          window.__sptDcf.deleteLocalBySymbol(sym);
          if (window.__sptNotifyCompanyAnalysisChanged) window.__sptNotifyCompanyAnalysisChanged();
          setStatusPills({});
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
          const approach = (sc && sc.valuation_approach) || rec.valuation_approach || 'corporate_fcff';
          const saved = hasSavedDcf(sc);
          if (!saved) {
            return {
              saved: false,
              approach: approach,
              iv: null,
              price: px,
              upsidePct: null,
              currency: ccy,
              savedAt: ''
            };
          }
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
            saved: true,
            approach: approach,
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
            manualEntryOpen = false;
            lastComputedVal = null;
            syncDcfVisibility();
          }
        }
      };

      const initialRec = catalogMap.get(activeSymbol) || (DCF_DATA.items && DCF_DATA.items[0]);
      if (initialRec) populateFromRecord(initialRec);
    })();
"""
