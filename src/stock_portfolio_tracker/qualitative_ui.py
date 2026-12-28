"""Interactive 25-Point Soft Analysis (Qualitative Moat) tab HTML, CSS, and client script.

Features:
- 3-column side-by-side layout (Company / Product / Environment) with bottom sum per column.
- Company selector strip with logos, tickers, and names + instant "+ Add" ticker lookup.
- Always dual-model AI audit (Gemini 4 Neon Extra High + Claude Opus 5.5 High in parallel)
  with live web research and a dedicated Human Review panel for any model disagreements.
- Uses strictly the single global app language (REPORT_LANG) — no duplicate language dropdowns.
"""

from __future__ import annotations

import html as html_lib
from typing import Any

from stock_portfolio_tracker.i18n import normalize_language, tr

QUAL_CSS = """
/* Soft Analysis (25-Point Qualitative Moat Scorecard — 3-Column Dual-Model Studio) */
.nav-pill-tag.is-qual { background: #fce7f3; color: #be185d; }

.qual-studio-panel {
  background:
    radial-gradient(ellipse 60% 42% at 0% 0%, rgba(219, 39, 119, 0.07) 0%, transparent 55%),
    radial-gradient(ellipse 55% 38% at 100% 0%, rgba(79, 70, 229, 0.07) 0%, transparent 54%),
    #ffffff;
  border-color: rgba(219, 39, 119, 0.22);
}
.qual-badge {
  display: inline-flex;
  align-items: center;
  padding: 5px 12px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 800;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: #ffffff;
  background: linear-gradient(135deg, #db2777 0%, #7c3aed 100%);
  box-shadow: 0 6px 14px -6px rgba(219, 39, 119, 0.55);
}
.qual-save-btn {
  appearance: none;
  border: 1.5px solid #6ee7b7;
  background: linear-gradient(135deg, #ecfdf5 0%, #d1fae5 100%);
  color: #065f46;
  border-radius: 10px;
  padding: 7px 14px;
  font-size: 12.5px;
  font-weight: 750;
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
  transition: transform 0.14s ease, filter 0.14s ease;
}
.qual-save-btn:hover { transform: translateY(-1px); filter: brightness(0.97); }

/* Sub-tab switcher: Scorecard | Saved Analyses */
.qual-view-tabs {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  padding: 3px;
  border-radius: 11px;
  background: #f1f5f9;
  border: 1px solid rgba(15, 23, 42, 0.08);
}
.qual-view-tab {
  appearance: none;
  border: none;
  background: transparent;
  color: #475569;
  font-family: inherit;
  font-size: 12.2px;
  font-weight: 750;
  padding: 6px 13px;
  border-radius: 8px;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  transition: background-color 0.14s ease, color 0.14s ease;
}
.qual-view-tab:hover { color: #0f172a; background: rgba(255, 255, 255, 0.75); }
.qual-view-tab.active {
  background: #ffffff;
  color: #0f172a;
  box-shadow: 0 2px 8px -4px rgba(15, 23, 42, 0.25);
}
.qual-tab-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 19px;
  padding: 0 6px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 800;
  background: #fce7f3;
  color: #be185d;
}
.qual-view-tab.active .qual-tab-count {
  background: linear-gradient(135deg, #db2777, #7c3aed);
  color: #ffffff;
}
.co-saved-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: #10b981;
  box-shadow: 0 0 0 2px rgba(16, 185, 129, 0.2);
  flex-shrink: 0;
}
.qual-date-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 11.2px;
  font-weight: 750;
  background: #ecfdf5;
  color: #047857;
  border: 1px solid #a7f3d0;
  white-space: nowrap;
}

/* Saved Analyses Archive Grid */
.qual-archive-section { margin-bottom: 18px; }
.qual-archive-section-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 12px;
}
.qual-archive-section-head h3 {
  margin: 0;
  font-size: 15px;
  font-weight: 800;
  color: #0f172a;
}
.qual-archive-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.qual-archive-card {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
  padding: 15px 16px;
  border-radius: 16px;
  background: #ffffff;
  border: 1.5px solid var(--border);
  box-shadow: 0 8px 22px -18px rgba(15, 23, 42, 0.25);
  transition: transform 0.14s ease, border-color 0.14s ease;
}
.qual-archive-card:hover {
  transform: translateY(-1px);
  border-color: rgba(124, 58, 237, 0.35);
}
.qual-archive-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  flex-wrap: wrap;
}
.qual-archive-id {
  display: inline-flex;
  align-items: center;
  gap: 9px;
  min-width: 0;
}
.qual-archive-name {
  font-size: 14.5px;
  font-weight: 800;
  color: #0f172a;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.qual-archive-score-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.qual-archive-big {
  font-size: 20px;
  font-weight: 850;
  color: #0f172a;
  letter-spacing: -0.02em;
}
.qual-archive-pillars {
  font-size: 11.8px;
  font-weight: 700;
  color: #475569;
}
.qual-archive-sum {
  font-size: 12.2px;
  line-height: 1.45;
  color: #475569;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.qual-archive-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px solid rgba(15, 23, 42, 0.07);
}
.qual-archive-open-btn {
  appearance: none;
  border: 1px solid #4f46e5;
  background: linear-gradient(135deg, #4f46e5, #7c3aed);
  color: #ffffff;
  border-radius: 9px;
  padding: 6px 13px;
  font-size: 12px;
  font-weight: 750;
  font-family: inherit;
  cursor: pointer;
}
.qual-archive-open-btn:hover { filter: brightness(1.06); }
.qual-archive-del-btn {
  appearance: none;
  border: 1px solid rgba(225, 29, 72, 0.28);
  background: #fff1f2;
  color: #be123c;
  border-radius: 9px;
  padding: 5px 11px;
  font-size: 11.8px;
  font-weight: 700;
  font-family: inherit;
  cursor: pointer;
}
.qual-archive-del-btn:hover { background: #ffe4e6; }
.qual-archive-empty {
  padding: 28px 20px;
  text-align: center;
  border-radius: 14px;
  background: #f8fafd;
  border: 1px dashed rgba(15, 23, 42, 0.16);
  color: #64748b;
  font-size: 13px;
  font-weight: 600;
}

/* Shared Company Selector Strip with Logos + Active Centered Company Identity Banner */
.co-picker-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 14px;
  margin-bottom: 14px;
  padding: 10px 12px;
  border-radius: 14px;
  background: #f8fafd;
  border: 1px solid var(--border);
}
.co-chip-strip {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 7px;
  flex: 1 1 380px;
}
.co-chip {
  appearance: none;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 5px 11px 5px 6px;
  border-radius: 999px;
  background: #ffffff;
  border: 1.5px solid rgba(15, 23, 42, 0.1);
  color: #1e293b;
  font-family: inherit;
  font-size: 12.2px;
  font-weight: 700;
  cursor: pointer;
  transition: transform 0.14s ease, border-color 0.14s ease, background 0.14s ease;
}
.co-chip:hover {
  transform: translateY(-1px);
  border-color: #818cf8;
  background: #f5f7ff;
}
.co-chip.active {
  background: #eef2ff;
  border-color: #4f46e5;
  color: #312e81;
  box-shadow: 0 4px 12px -6px rgba(79, 70, 229, 0.45);
}
.co-logo {
  position: relative;
  width: 24px;
  height: 24px;
  border-radius: 7px;
  overflow: hidden;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  font-size: 10px;
  font-weight: 850;
  letter-spacing: -0.02em;
  color: #ffffff;
  flex-shrink: 0;
}
.co-logo.is-lg {
  width: 44px;
  height: 44px;
  border-radius: 13px;
  font-size: 15px;
  box-shadow: 0 8px 18px -8px rgba(15, 23, 42, 0.35);
}
.co-logo img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: contain;
  background: #ffffff;
  padding: 3px;
}
.co-chip-name {
  max-width: 130px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.co-chip-sym {
  font-size: 11px;
  font-weight: 800;
  color: #64748b;
  padding: 1px 6px;
  border-radius: 6px;
  background: #f1f5f9;
}
.co-chip.active .co-chip-sym {
  background: #4f46e5;
  color: #ffffff;
}
.co-add-form {
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.co-add-input {
  width: 188px;
  min-width: 168px !important;
  padding: 6px 10px !important;
  font-size: 12px !important;
  font-weight: 650;
}
.co-add-btn {
  appearance: none;
  border: 1px solid #4f46e5;
  background: linear-gradient(135deg, #4f46e5, #6366f1);
  color: #ffffff;
  border-radius: 8px;
  padding: 6px 11px;
  font-size: 12px;
  font-weight: 750;
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
}
.co-add-btn:disabled { opacity: 0.6; cursor: wait; }

.co-active-banner {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 6px;
  padding: 14px 18px 16px;
  margin-bottom: 14px;
  border-radius: 16px;
  background: linear-gradient(155deg, #f8faff 0%, #ffffff 55%, #fdf2f8 100%);
  border: 1px solid rgba(79, 70, 229, 0.14);
}
.co-active-row {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 12px;
  flex-wrap: wrap;
}
.co-active-name {
  margin: 0;
  font-size: clamp(20px, 2vw, 26px);
  font-weight: 850;
  letter-spacing: -0.03em;
  color: #0f172a;
}
.co-active-ticker {
  display: inline-flex;
  align-items: center;
  padding: 4px 11px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 800;
  letter-spacing: 0.04em;
  background: #eef2ff;
  color: #4338ca;
  border: 1px solid #c7d2fe;
}
.co-active-meta {
  font-size: 12px;
  font-weight: 600;
  color: #64748b;
}

.qual-hero-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 1.15fr) minmax(220px, 0.78fr);
  gap: 14px;
  margin-bottom: 14px;
  align-items: stretch;
}
.qual-score-card {
  position: relative;
  overflow: hidden;
  border-radius: 16px;
  padding: 18px 20px;
  background: linear-gradient(155deg, #fdf2f8 0%, #ffffff 60%, #eef2ff 100%);
  border: 1.5px solid rgba(219, 39, 119, 0.25);
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 10px;
}
.qual-score-card::before {
  content: "";
  position: absolute;
  top: 0; left: 0; right: 0;
  height: 4px;
  background: linear-gradient(90deg, #db2777, #7c3aed, #059669);
}
.qual-score-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.qual-score-big {
  font-size: clamp(28px, 2.5vw, 36px);
  font-weight: 850;
  letter-spacing: -0.03em;
  color: #0f172a;
  line-height: 1.1;
}
.qual-score-big span { font-size: 17px; font-weight: 700; color: #64748b; }
.qual-tier-pill {
  font-size: 11.5px;
  font-weight: 800;
  padding: 3px 10px;
  border-radius: 999px;
  white-space: nowrap;
}
.qual-tier-pill.is-elite { background: #d1fae5; color: #065f46; border: 1px solid #6ee7b7; }
.qual-tier-pill.is-strong { background: #e0f2fe; color: #075985; border: 1px solid #7dd3fc; }
.qual-tier-pill.is-moderate { background: #fef3c7; color: #92400e; border: 1px solid #fcd34d; }
.qual-tier-pill.is-caution { background: #ffe4e6; color: #9f1239; border: 1px solid #fda4af; }

.qual-dual-scores {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.qual-model-chip {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 750;
  white-space: nowrap;
  flex-shrink: 0;
}
.qual-model-chip.is-neon { background: #e0f2fe; color: #0369a1; border: 1px solid #7dd3fc; }
.qual-model-chip.is-opus { background: #ede9fe; color: #5b21b6; border: 1px solid #c4b5fd; }

.qual-pillars-card {
  border-radius: 16px;
  padding: 16px 18px;
  background: #ffffff;
  border: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 13px;
}
.qual-pillar-bar-row { display: flex; flex-direction: column; gap: 5px; }
.qual-pillar-bar-head {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  font-size: 13px;
  font-weight: 750;
  color: #0f172a;
}
.qual-pillar-bar-head span:last-child { font-size: 12.5px; color: #475569; }
.qual-bar-track {
  width: 100%;
  height: 8px;
  border-radius: 999px;
  background: #e2e8f0;
  overflow: hidden;
}
.qual-bar-fill { height: 100%; border-radius: 999px; transition: width 0.2s ease; }

.qual-radar-card {
  border-radius: 16px;
  padding: 10px 12px;
  background: #ffffff;
  border: 1px solid var(--border);
  display: flex;
  align-items: center;
  justify-content: center;
}
.qual-radar-svg { width: 100%; max-width: 280px; height: auto; display: block; overflow: visible; }

.qual-evidence-strip {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding: 10px 14px;
  border-radius: 13px;
  background: #f8fafd;
  border: 1px solid var(--border);
  margin-bottom: 12px;
  align-items: center;
}
.qual-ev-chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 4px 10px;
  border-radius: 999px;
  font-size: 11.8px;
  font-weight: 650;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.1);
  color: #1e293b;
}
.qual-ev-chip strong { color: #0f172a; font-weight: 800; }
.qual-ev-chip.is-pos { background: #ecfdf5; border-color: #a7f3d0; color: #065f46; }
.qual-ev-chip.is-neg { background: #fff1f2; border-color: #fecdd3; color: #9f1239; }

.qual-summary-box {
  padding: 12px 15px;
  border-radius: 13px;
  background: linear-gradient(135deg, #f5f7ff 0%, #ffffff 100%);
  border: 1px solid #c7d2fe;
  border-left: 4px solid #4f46e5;
  margin-bottom: 12px;
  font-size: 13px;
  line-height: 1.55;
  color: #1e293b;
  white-space: pre-line;
}
.qual-sources-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  margin-top: 8px;
  padding-top: 8px;
  border-top: 1px solid rgba(15, 23, 42, 0.07);
}
.qual-source-link {
  display: inline-block;
  font-size: 11px;
  font-weight: 700;
  padding: 2px 10px;
  border-radius: 999px;
  background: #e0f2fe;
  color: #0369a1;
  border: 1px solid #bae6fd;
  text-decoration: none;
  max-width: 340px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: middle;
}
a.qual-source-link:hover { background: #bae6fd; text-decoration: underline; }

/* Human Verification Disagreements Panel */
.qual-disagree-panel {
  border-radius: 15px;
  padding: 14px 16px;
  margin-bottom: 14px;
  background: linear-gradient(155deg, #fffbeb 0%, #ffffff 70%, #fff1f2 100%);
  border: 1.5px solid #fcd34d;
}
.qual-disagree-panel.is-agreed {
  background: linear-gradient(155deg, #ecfdf5 0%, #ffffff 75%);
  border-color: #6ee7b7;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 11px 16px;
}
.qual-disagree-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}
.qual-disagree-title {
  margin: 0;
  font-size: 13.8px;
  font-weight: 800;
  color: #92400e;
}
.qual-disagree-panel.is-agreed .qual-disagree-title { color: #065f46; }
.qual-disagree-list {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(310px, 1fr));
  gap: 10px;
}
.qual-disagree-card {
  background: #ffffff;
  border: 1px solid rgba(217, 119, 6, 0.28);
  border-radius: 12px;
  padding: 11px 13px;
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.qual-disagree-q {
  font-size: 12.8px;
  font-weight: 750;
  color: #0f172a;
  line-height: 1.35;
}
.qual-disagree-models {
  display: flex;
  flex-direction: column;
  gap: 5px;
  font-size: 11.8px;
  color: #475569;
  line-height: 1.38;
}
.qual-disagree-mline {
  display: flex;
  align-items: baseline;
  gap: 6px;
}
.qual-disagree-foot {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 6px;
  border-top: 1px solid rgba(15, 23, 42, 0.06);
  font-size: 11.5px;
  font-weight: 700;
  color: #475569;
}

/* 3 Side-by-Side Columns with Bottom Column Sum Footers */
.qual-pillars-stack {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  align-items: stretch;
}
.qual-pillar-section {
  display: flex;
  flex-direction: column;
  border-radius: 16px;
  padding: 14px 14px 12px;
  background: #f8fafd;
  border: 1.5px solid var(--qp-border, #c7d2fe);
}
.qual-pillar-section.is-company { --qp-border: #c7d2fe; --qp-bg: #eef2ff; --qp-fg: #3730a3; }
.qual-pillar-section.is-product { --qp-border: #a7f3d0; --qp-bg: #ecfdf5; --qp-fg: #065f46; }
.qual-pillar-section.is-environment { --qp-border: #fbcfe8; --qp-bg: #fdf2f8; --qp-fg: #9d174d; }
.qual-pillar-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
  padding-bottom: 8px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.08);
}
.qual-pillar-head h3 { margin: 0; font-size: 14.5px; font-weight: 800; color: #0f172a; }
.qual-pillar-badge {
  font-size: 11.5px;
  font-weight: 800;
  padding: 2px 9px;
  border-radius: 999px;
  background: var(--qp-bg);
  color: var(--qp-fg);
}
.qual-crit-list {
  display: flex;
  flex-direction: column;
  gap: 7px;
  flex: 1 1 auto;
}
.qual-crit-row {
  display: flex;
  flex-direction: column;
  gap: 6px;
  padding: 9px 10px;
  border-radius: 11px;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.07);
}
.qual-crit-row.is-disagreed {
  border-color: #f59e0b;
  box-shadow: 0 0 0 1px rgba(245, 158, 11, 0.25);
}
.qual-crit-top {
  display: flex;
  align-items: flex-start;
  gap: 7px;
}
.qual-crit-num {
  font-size: 10.5px;
  font-weight: 800;
  color: var(--qp-fg);
  background: var(--qp-bg);
  width: 24px;
  height: 21px;
  border-radius: 6px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  margin-top: 1px;
}
.qual-crit-main { min-width: 0; flex: 1 1 auto; }
.qual-crit-q { font-size: 12.6px; font-weight: 700; color: #0f172a; line-height: 1.32; }
.qual-crit-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
  margin-top: 3px;
  font-size: 11.4px;
  color: #475569;
  line-height: 1.35;
}
.qual-crit-bottom {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  padding-top: 4px;
}
.qual-diff-mini {
  font-size: 10.5px;
  font-weight: 800;
  padding: 2px 7px;
  border-radius: 999px;
  background: #fef3c7;
  color: #92400e;
  border: 1px solid #fcd34d;
}
.qual-src-tag {
  font-size: 9.5px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  padding: 1px 5px;
  border-radius: 5px;
  flex-shrink: 0;
}
.qual-src-tag.is-data { background: #e0f2fe; color: #0369a1; }
.qual-src-tag.is-web { background: #d1fae5; color: #047857; }
.qual-src-tag.is-ai { background: #ede9fe; color: #6d28d9; }
.qual-src-tag.is-manual { background: #fef3c7; color: #b45309; }

.qual-score-btns {
  display: inline-flex;
  gap: 3px;
  background: #f1f5f9;
  padding: 2.5px;
  border-radius: 8px;
  margin-left: auto;
}
.qual-sbtn {
  appearance: none;
  border: 1px solid transparent;
  background: transparent;
  color: #475569;
  font-family: inherit;
  font-size: 11.5px;
  font-weight: 800;
  min-width: 30px;
  padding: 3px 7px;
  border-radius: 6px;
  cursor: pointer;
  transition: all 0.12s ease;
}
.qual-sbtn:hover { background: #ffffff; color: #0f172a; }
.qual-sbtn.active.v-0 { background: #e11d48; color: #ffffff; }
.qual-sbtn.active.v-05 { background: #d97706; color: #ffffff; }
.qual-sbtn.active.v-1 { background: #059669; color: #ffffff; }

.qual-pillar-footer {
  margin-top: 12px;
  padding: 10px 12px;
  border-radius: 11px;
  background: var(--qp-bg);
  border: 1px solid var(--qp-border);
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.qual-pillar-footer-lbl {
  font-size: 12px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--qp-fg);
}
.qual-pillar-footer-val {
  font-size: 17px;
  font-weight: 850;
  letter-spacing: -0.02em;
  color: var(--qp-fg);
}

@media (max-width: 1120px) {
  .qual-pillars-stack { grid-template-columns: 1fr; }
  .qual-hero-grid { grid-template-columns: 1fr; }
  .qual-archive-grid { grid-template-columns: 1fr; }
}
"""


def render_qualitative_section_html(qual_catalog: dict[str, Any], *, language: str = "en") -> str:
    """Render the interactive 25-point Soft Analysis subpanel inside Company Analysis."""
    lang = normalize_language(language)
    is_pl = lang == "pl"
    t = lambda key: html_lib.escape(tr(lang, key))  # noqa: E731
    ai_btn_lbl = (
        "Audyt AI: Gemini 4 Neon XHigh + Opus 5.5"
        if is_pl
        else "AI Audit: Gemini 4 Neon XHigh + Opus 5.5"
    )
    rat_btn_lbl = "Pokaż uzasadnienie" if is_pl else "Show rationale"
    del_btn_lbl = "Usuń analizę" if is_pl else "Delete analysis"

    return (
        "<div id='qual' class='ca-subpanel' hidden>"
        "<div class='panel-block qual-studio-panel' id='qual-studio-panel'>"
        "<div class='dcf-topbar'>"
        "<div class='dcf-topbar-left'>"
        f"<span class='qual-badge'>{t('qual_badge')}</span>"
        "<span class='qual-date-pill' id='qual-saved-date-pill' hidden></span>"
        "</div>"
        "<div class='dcf-topbar-right'>"
        f"<button type='button' id='qual-rationale-toggle' class='rationale-toggle-btn' aria-expanded='false' hidden>{html_lib.escape(rat_btn_lbl)}</button>"
        f"<button type='button' id='qual-ai-btn' class='dcf-ai-btn'>{html_lib.escape(ai_btn_lbl)}</button>"
        f"<button type='button' id='qual-save-btn' class='qual-save-btn'>{t('qual_save')}</button>"
        f"<button type='button' id='qual-delete-btn' class='ca-mon-btn is-del' hidden>{html_lib.escape(del_btn_lbl)}</button>"
        "</div>"
        "</div>"
        "<div id='qual-status-bar' class='dcf-status-bar' role='status' aria-live='polite'></div>"
        "<div id='qual-empty-state' class='dcf-empty-state is-qual' hidden></div>"
        "<div id='qual-content-body'>"
        "<div class='qual-hero-grid'>"
        "<div id='qual-score-card' class='qual-score-card'></div>"
        "<div id='qual-pillars-card' class='qual-pillars-card'></div>"
        "<div class='qual-radar-card'>"
        "<svg id='qual-radar-svg' class='qual-radar-svg' viewBox='0 0 280 212' role='img' aria-label='Qualitative 3-pillar moat radar'></svg>"
        "</div>"
        "</div>"
        "<div id='qual-evidence-strip' class='qual-evidence-strip'></div>"
        "<div id='qual-summary-wrap'></div>"
        "<div id='qual-disagreements-wrap'></div>"
        "<div id='qual-criteria-wrap' class='qual-pillars-stack'></div>"
        "</div>"
        "</div>"
        "</div>"
    )


QUAL_SCRIPT = r"""
    // Shared Company Logo Badge Helper (Clearbit HD logo -> Google Favicon -> Editorial monochrome monogram)
    function buildCompanyLogoHtml(sym, domain, large) {
      const root = String(sym || '?').split('.')[0].replace(/[^A-Z0-9]/gi, '').slice(0, 4) || '?';
      const palette = [
        '#1D2631',
        '#8E6D3B',
        '#3A6B5C',
        '#6E6150',
        '#9A5A46',
        '#4C5E70'
      ];
      let h = 0;
      for (let i = 0; i < root.length; i++) h = (h * 31 + root.charCodeAt(i)) % 997;
      const bg = palette[h % palette.length];
      const sizeCls = large ? ' is-lg' : '';
      let imgTag = '';
      if (!IS_DEMO && domain) {
        const enc = encodeURIComponent(domain);
        const cbUrl = 'https://logo.clearbit.com/' + enc + '?size=128';
        const gUrl = 'https://www.google.com/s2/favicons?domain=' + enc + '&sz=128';
        imgTag =
          '<img src="' + cbUrl + '" alt="" loading="lazy" ' +
          'onload="this.classList.add(\'is-loaded\')" ' +
          'onerror="if(!this.dataset.fb){this.dataset.fb=\'1\';this.src=\'' + gUrl + '\';}else{this.style.display=\'none\';}">';
      }
      return '<span class="co-logo' + sizeCls + '" style="background:' + bg + ';">' + escHtml(root.slice(0, 3)) + imgTag + '</span>';
    }

    // Soft Analysis (25-Point 3-Column Scorecard + Dual-Model Neon XHigh & Opus 5.5 Audit)
    (function initQualitativeStudio() {
      const studio = document.getElementById('qual-studio-panel');
      if (!studio || !QUAL_DATA) return;

      const CRITERIA = QUAL_DATA.criteria || [];
      const PILLARS = QUAL_DATA.pillars || {
        company: { en: 'Company', pl: 'Spółka', max: 10 },
        product: { en: 'Product', pl: 'Produkt', max: 6 },
        environment: { en: 'Environment', pl: 'Otoczenie', max: 9 }
      };
      const catalogMap = new Map();
      const orderedSymbols = [];
      (QUAL_DATA.items || []).forEach(function(it) {
        if (it && it.symbol) {
          const sym = String(it.symbol).toUpperCase();
          catalogMap.set(sym, it);
          orderedSymbols.push(sym);
        }
      });

      const stripEl = document.getElementById('qual-company-strip');
      const bannerEl = document.getElementById('qual-company-banner');
      const customInp = document.getElementById('qual-custom-ticker');
      const addBtn = document.getElementById('qual-add-btn');
      const aiBtn = document.getElementById('qual-ai-btn');
      const ratToggleBtn = document.getElementById('qual-rationale-toggle');
      const saveBtn = document.getElementById('qual-save-btn');
      const deleteBtn = document.getElementById('qual-delete-btn');
      const statusBar = document.getElementById('qual-status-bar');
      const savedDatePill = document.getElementById('qual-saved-date-pill');
      const contentBody = document.getElementById('qual-content-body');
      const emptyStateEl = document.getElementById('qual-empty-state');
      const scoreCard = document.getElementById('qual-score-card');
      const pillarsCard = document.getElementById('qual-pillars-card');
      const radarSvg = document.getElementById('qual-radar-svg');
      const evStrip = document.getElementById('qual-evidence-strip');
      const sumWrap = document.getElementById('qual-summary-wrap');
      const disagreeWrap = document.getElementById('qual-disagreements-wrap');
      const critWrap = document.getElementById('qual-criteria-wrap');
      const viewScorecard = document.getElementById('qual-view-scorecard');
      const viewArchive = document.getElementById('qual-view-archive');
      const archiveWrap = document.getElementById('qual-archive-wrap');
      const archiveCountEl = document.getElementById('qual-archive-count');
      const tabScoreBtn = document.getElementById('qual-tab-scorecard');
      const tabArchBtn = document.getElementById('qual-tab-archive');

      let activeSymbol = String(QUAL_DATA.default_symbol || orderedSymbols[0] || '').toUpperCase();
      let activeEvidence = {};
      let activeEval = null;
      let manualQualOpen = false;
      let qualShowRationale = false;
      const openCritRationales = new Set();
      let activeQualView = 'scorecard';
      let savedQualArchive = Array.isArray(QUAL_DATA.saved_archive) ? QUAL_DATA.saved_archive.slice() : [];
      let savedDcfArchive = (typeof DCF_DATA !== 'undefined' && DCF_DATA && Array.isArray(DCF_DATA.saved_archive))
        ? DCF_DATA.saved_archive.slice()
        : [];

      function hasSavedQual(sym, evalObj) {
        if (!evalObj || typeof evalObj !== 'object') return false;
        if (evalObj.saved_at || evalObj.updated_at) return true;
        if (Array.isArray(evalObj.dual_models) && evalObj.dual_models.length > 0) return true;
        if (evalObj.model && evalObj.model !== 'manual') return true;
        const key = String(sym || '').trim().toUpperCase();
        if (key && savedQualArchive.some(function(a) { return a && String(a.symbol || '').toUpperCase() === key; })) return true;
        return false;
      }

      function syncQualVisibility() {
        const isPl = currentLang() === 'pl';
        const hasAnalysis = hasSavedQual(activeSymbol, activeEval);
        const showContent = hasAnalysis || manualQualOpen;
        if (contentBody) contentBody.hidden = !showContent;
        if (emptyStateEl) emptyStateEl.hidden = showContent;
        if (saveBtn) saveBtn.hidden = !showContent;
        if (deleteBtn) deleteBtn.hidden = !hasAnalysis;
        if (ratToggleBtn) {
          ratToggleBtn.hidden = !showContent;
          ratToggleBtn.setAttribute('aria-expanded', qualShowRationale ? 'true' : 'false');
          ratToggleBtn.classList.toggle('is-open', qualShowRationale);
          ratToggleBtn.textContent = qualShowRationale
            ? (isPl ? 'Ukryj uzasadnienie' : 'Hide rationale')
            : (isPl ? 'Pokaż uzasadnienie' : 'Show rationale');
        }
        if (savedDatePill) {
          const stamp = activeEval && (activeEval.saved_at || activeEval.updated_at);
          if (hasAnalysis && stamp) {
            savedDatePill.textContent = (isPl ? 'Zapisano: ' : 'Saved: ') + stamp;
            savedDatePill.hidden = false;
          } else {
            savedDatePill.textContent = '';
            savedDatePill.hidden = true;
          }
        }
        if (!showContent) {
          if (scoreCard) scoreCard.innerHTML = '';
          if (pillarsCard) pillarsCard.innerHTML = '';
          if (radarSvg) radarSvg.innerHTML = '';
          if (evStrip) { evStrip.innerHTML = ''; evStrip.style.display = 'none'; }
          if (sumWrap) sumWrap.innerHTML = '';
          if (disagreeWrap) disagreeWrap.innerHTML = '';
          if (critWrap) critWrap.innerHTML = '';
          if (emptyStateEl) {
            const dispName = (activeEvidence && activeEvidence.company_name) || activeSymbol;
            emptyStateEl.innerHTML =
              '<div class="dcf-empty-icon">' +
                '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' +
                  '<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>' +
                '</svg>' +
              '</div>' +
              '<h3>' + escHtml(isPl ? ('Brak analizy miękkiej dla ' + dispName) : ('No soft analysis for ' + dispName)) + '</h3>' +
              '<p>' + escHtml(isPl ? 'Dla tej spółki nie przeprowadzono jeszcze 25-punktowego audytu jakościowego. Uruchom audyt AI, aby modele Neon XHigh i Opus 5.5 oceniły spółkę, produkt i otoczenie rynkowe.' : 'No 25-point qualitative audit has been run for this company yet. Run the AI audit so Neon XHigh and Opus 5.5 evaluate the company, product, and competitive moat.') + '</p>' +
              '<div class="dcf-empty-actions">' +
                '<button type="button" class="dcf-ai-btn" id="qual-empty-run-ai">' + escHtml(isPl ? 'Uruchom analizę miękką (Neon XHigh + Opus 5.5)' : 'Run Soft Analysis (Neon XHigh + Opus 5.5)') + '</button>' +
                '<button type="button" class="dcf-empty-manual-btn" id="qual-empty-manual">' + escHtml(isPl ? 'Oceń ręcznie (25 pytań)' : 'Score manually (25 criteria)') + '</button>' +
              '</div>';
            const runBtn = document.getElementById('qual-empty-run-ai');
            if (runBtn && aiBtn) runBtn.addEventListener('click', function() { aiBtn.click(); });
            const manBtn = document.getElementById('qual-empty-manual');
            if (manBtn) {
              manBtn.addEventListener('click', function() {
                manualQualOpen = true;
                activeEval = blankEvaluation(activeSymbol);
                syncQualVisibility();
                renderHeaderAndEvidence();
                renderDisagreements();
                renderCriteria();
              });
            }
          }
        }
      }

      function currentLang() {
        return REPORT_LANG === 'pl' ? 'pl' : 'en';
      }

      function blankEvaluation(sym) {
        const items = {};
        CRITERIA.forEach(function(c) {
          items[c.id] = { score: 0.5, reason: '', source_type: 'manual' };
        });
        return {
          symbol: sym,
          model: 'manual',
          language: currentLang(),
          web_grounded: false,
          dual_models: [],
          disagreements: [],
          sources: [],
          summary: '',
          items: items
        };
      }

      function loadLocalFallback(sym) {
        try {
          const raw = window.localStorage.getItem('spt_qual_' + sym);
          return raw ? JSON.parse(raw) : null;
        } catch (e) { return null; }
      }

      function saveLocalFallback(sym, evalObj) {
        try { window.localStorage.setItem('spt_qual_' + sym, JSON.stringify(evalObj)); } catch (e) {}
      }

      function computeTotals(evalObj) {
        const totals = { company: 0, product: 0, environment: 0 };
        const items = (evalObj && evalObj.items) || {};
        CRITERIA.forEach(function(c) {
          const v = items[c.id] ? Number(items[c.id].score) : 0;
          const snapped = v >= 0.75 ? 1 : (v >= 0.25 ? 0.5 : 0);
          totals[c.pillar] += snapped;
        });
        const total = Number((totals.company + totals.product + totals.environment).toFixed(1));
        const pct = Number(((total / 25) * 100).toFixed(1));
        const isPl = currentLang() === 'pl';
        let tier = isPl ? 'Słaby profil jakościowy' : 'Weak Qualitative Profile', tone = 'caution';
        if (total >= 21.0) {
          tier = isPl ? 'Szeroka fosa (Compounder)' : 'Wide-Moat Compounder'; tone = 'elite';
        } else if (total >= 17.5) {
          tier = isPl ? 'Spółka wysokiej jakości' : 'High-Quality Business'; tone = 'strong';
        } else if (total >= 13.5) {
          tier = isPl ? 'Umiarkowana fosa' : 'Selective / Moderate Moat'; tone = 'moderate';
        }
        return { total: total, pct: pct, tier: tier, tone: tone, pillars: totals };
      }

      function renderCompanyStrip() {
        if (!stripEl) return;
        const isPl = currentLang() === 'pl';
        stripEl.innerHTML = orderedSymbols.map(function(sym) {
          const rec = catalogMap.get(sym) || {};
          const ev = rec.evidence || {};
          const evalObj = rec.evaluation;
          const savedStamp = evalObj && (evalObj.saved_at || evalObj.updated_at);
          const cname = (ev.company_name && ev.company_name !== sym) ? ev.company_name : '';
          const actCls = sym === activeSymbol ? ' active' : '';
          const dotHtml = savedStamp
            ? '<span class="co-saved-dot" title="' + escHtml((isPl ? 'Zapisano: ' : 'Saved: ') + savedStamp) + '"></span>'
            : '';
          return (
            '<button type="button" class="co-chip' + actCls + '" data-qual-sym="' + escHtml(sym) + '">' +
              buildCompanyLogoHtml(sym, ev.domain || '', false) +
              (cname ? '<span class="co-chip-name">' + escHtml(cname) + '</span>' : '') +
              '<span class="co-chip-sym">' + escHtml(sym) + '</span>' +
              dotHtml +
            '</button>'
          );
        }).join('');
        stripEl.querySelectorAll('[data-qual-sym]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            const sym = btn.getAttribute('data-qual-sym');
            if (sym) openRecord(sym);
          });
        });
      }

      function renderCompanyBanner() {
        if (!bannerEl) return;
        const isPl = currentLang() === 'pl';
        const ev = activeEvidence || {};
        const cname = ev.company_name || (activeEval && activeEval.company_name) || activeSymbol;
        const metaParts = [ev.sector && ev.sector !== 'Unknown' ? ev.sector : '', ev.industry && ev.industry !== 'Unknown' && ev.industry !== '—' ? ev.industry : ''].filter(Boolean);
        const stamp = activeEval && (activeEval.saved_at || activeEval.updated_at);
        const datePill = stamp
          ? '<span class="qual-date-pill" id="qual-saved-date-pill">' + escHtml((isPl ? 'Zapisano: ' : 'Saved: ') + stamp) + '</span>'
          : '';
        bannerEl.innerHTML =
          '<div class="co-active-row">' +
            buildCompanyLogoHtml(activeSymbol, ev.domain || (activeEval && activeEval.domain) || '', true) +
            '<h2 class="co-active-name">' + escHtml(cname) + '</h2>' +
            '<span class="co-active-ticker">' + escHtml(activeSymbol) + '</span>' +
            datePill +
          '</div>' +
          (metaParts.length ? '<div class="co-active-meta">' + escHtml(metaParts.join(' · ')) + '</div>' : '');
      }

      function setQualView(viewName) {
        activeQualView = viewName === 'archive' ? 'archive' : 'scorecard';
        const isArch = activeQualView === 'archive';
        if (viewScorecard) viewScorecard.hidden = isArch;
        if (viewArchive) viewArchive.hidden = !isArch;
        if (tabScoreBtn) {
          tabScoreBtn.classList.toggle('active', !isArch);
          tabScoreBtn.setAttribute('aria-selected', isArch ? 'false' : 'true');
        }
        if (tabArchBtn) {
          tabArchBtn.classList.toggle('active', isArch);
          tabArchBtn.setAttribute('aria-selected', isArch ? 'true' : 'false');
        }
        if (isArch) renderArchive();
      }

      function upsertLocalQualArchive(entry) {
        if (!entry || !entry.symbol) return;
        const eid = entry.entry_id || (entry.symbol + '_' + Date.now());
        const copy = Object.assign({}, entry, { entry_id: eid });
        savedQualArchive = [copy].concat(
          savedQualArchive.filter(function(item) { return item && item.entry_id !== eid; })
        );
        updateArchiveBadge();
        if (activeQualView === 'archive') renderArchive();
      }

      function updateArchiveBadge() {
        if (!archiveCountEl) return;
        const total = savedQualArchive.length + savedDcfArchive.length;
        archiveCountEl.textContent = String(total);
      }

      function renderArchive() {
        updateArchiveBadge();
        if (!archiveWrap) return;
        const lang = currentLang();
        const isPl = lang === 'pl';

        let qualSection = '';
        if (savedQualArchive.length) {
          const cards = savedQualArchive.map(function(entry, idx) {
            const sym = String(entry.symbol || '').toUpperCase();
            const cname = entry.company_name || sym;
            const stamp = entry.saved_at || entry.updated_at || (isPl ? 'Brak daty' : 'No date');
            const totals = computeTotals(entry);
            const dual = Array.isArray(entry.dual_models) ? entry.dual_models : [];
            const dualHtml = dual.map(function(m, mi) {
              const cls = mi === 0 ? 'is-neon' : 'is-opus';
              return '<span class="qual-model-chip ' + cls + '">' + escHtml(m.label || m.id) + ': ' + Number(m.total || 0).toFixed(1) + '/25</span>';
            }).join('');
            const diffCnt = Array.isArray(entry.disagreements) ? entry.disagreements.length : 0;
            const diffHtml = diffCnt > 0
              ? '<span class="qual-diff-mini">' + (isPl ? ('Rozbieżności: ' + diffCnt) : ('Disagreements: ' + diffCnt)) + '</span>'
              : '';
            const sumTxt = (isPl && entry.summary_pl) ? entry.summary_pl : (entry.summary || '');
            const pilTxt =
              (PILLARS.company[lang] || 'Company') + ' ' + totals.pillars.company.toFixed(1) + '/10 · ' +
              (PILLARS.product[lang] || 'Product') + ' ' + totals.pillars.product.toFixed(1) + '/6 · ' +
              (PILLARS.environment[lang] || 'Environment') + ' ' + totals.pillars.environment.toFixed(1) + '/9';
            return (
              '<div class="qual-archive-card" data-arch-idx="' + idx + '">' +
                '<div class="qual-archive-top">' +
                  '<div class="qual-archive-id">' +
                    buildCompanyLogoHtml(sym, entry.domain || '', false) +
                    '<span class="qual-archive-name">' + escHtml(cname) + '</span>' +
                    '<span class="co-chip-sym">' + escHtml(sym) + '</span>' +
                  '</div>' +
                  '<span class="qual-date-pill">' + escHtml(stamp) + '</span>' +
                '</div>' +
                '<div class="qual-archive-score-row">' +
                  '<span class="qual-archive-big">' + totals.total.toFixed(1) + ' / 25</span>' +
                  '<span class="qual-tier-pill is-' + totals.tone + '">' + escHtml(totals.tier) + '</span>' +
                  dualHtml +
                  diffHtml +
                '</div>' +
                '<div class="qual-archive-pillars">' + escHtml(pilTxt) + '</div>' +
                (sumTxt ? '<div class="qual-archive-sum">' + escHtml(sumTxt) + '</div>' : '') +
                '<div class="qual-archive-foot">' +
                  '<button type="button" class="qual-archive-open-btn" data-arch-open="' + idx + '">' + (isPl ? 'Otwórz analizę' : 'Open analysis') + '</button>' +
                  '<button type="button" class="qual-archive-del-btn" data-arch-del="' + idx + '">' + (isPl ? 'Usuń' : 'Delete') + '</button>' +
                '</div>' +
              '</div>'
            );
          }).join('');
          qualSection =
            '<div class="qual-archive-section">' +
              '<div class="qual-archive-section-head"><h3>' + (isPl ? 'Zapisane analizy miękkie (25 pkt)' : 'Saved Soft Analysis Audits (25 pts)') + ' (' + savedQualArchive.length + ')</h3></div>' +
              '<div class="qual-archive-grid">' + cards + '</div>' +
            '</div>';
        } else {
          qualSection =
            '<div class="qual-archive-section">' +
              '<div class="qual-archive-section-head"><h3>' + (isPl ? 'Zapisane analizy miękkie (25 pkt)' : 'Saved Soft Analysis Audits (25 pts)') + '</h3></div>' +
              '<div class="qual-archive-empty">' + (isPl ? 'Brak zapisanych analiz. Uruchom audyt AI dla dowolnej spółki — wynik zapisze się automatycznie z datą.' : 'No saved audits yet. Run an AI audit on any company and it will auto-save here with its timestamp.') + '</div>' +
            '</div>';
        }

        let dcfSection = '';
        if (savedDcfArchive.length) {
          const dcfCards = savedDcfArchive.map(function(entry, idx) {
            const sym = String(entry.symbol || '').toUpperCase();
            const cname = entry.company_name || sym;
            const ccy = entry.currency || 'USD';
            const stamp = entry.saved_at || (isPl ? 'Brak daty' : 'No date');
            let bodyHtml = '';
            if (Array.isArray(entry.models) && entry.models.length) {
              const chips = entry.models.map(function(m, mi) {
                const cls = mi === 0 ? 'is-neon' : 'is-opus';
                const neu = (m.scenarios && m.scenarios.neutral) || {};
                const val = neu.valuation || {};
                const ivTxt = val.intrinsic_value != null ? (fmtNum(val.intrinsic_value, 2) + ' ' + ccy) : '—';
                return '<span class="qual-model-chip ' + cls + '">' + escHtml(m.label || m.id) + ': ' + escHtml(ivTxt) + '</span>';
              }).join('');
              const diffCnt = Array.isArray(entry.today_discrepancies) ? entry.today_discrepancies.length : 0;
              const diffHtml = diffCnt > 0
                ? '<span class="qual-diff-mini">' + (isPl ? ('Rozbieżności danych: ' + diffCnt) : ('Data diffs: ' + diffCnt)) + '</span>'
                : '';
              const firstNeu = (entry.models[0].scenarios && entry.models[0].scenarios.neutral) || {};
              bodyHtml =
                '<div class="qual-archive-score-row">' + chips + diffHtml + '</div>' +
                (firstNeu.horizon_rationale ? '<div class="qual-archive-sum">' + escHtml(firstNeu.horizon_rationale) + '</div>' : '');
            } else {
              const sc = entry.scenarios || {};
              const base = sc.base || {};
              const bear = sc.bear || {};
              const bull = sc.bull || {};
              const horizon = entry.recommended_horizon_years || 7;
              const metaLine =
                (isPl ? 'Horyzont: ' : 'Horizon: ') + horizon + (isPl ? ' lat' : 'y') +
                ' · Bear ' + (bear.y3_rev_growth_pct != null ? bear.y3_rev_growth_pct + '%' : '—') +
                ' · Base ' + (base.y3_rev_growth_pct != null ? base.y3_rev_growth_pct + '%' : '—') +
                ' · Bull ' + (bull.y3_rev_growth_pct != null ? bull.y3_rev_growth_pct + '%' : '—');
              bodyHtml =
                '<div class="qual-archive-pillars">' + escHtml(metaLine) + '</div>' +
                (entry.horizon_rationale ? '<div class="qual-archive-sum">' + escHtml(entry.horizon_rationale) + '</div>' : '');
            }
            return (
              '<div class="qual-archive-card" data-dcf-arch-idx="' + idx + '">' +
                '<div class="qual-archive-top">' +
                  '<div class="qual-archive-id">' +
                    buildCompanyLogoHtml(sym, entry.domain || '', false) +
                    '<span class="qual-archive-name">' + escHtml(cname) + '</span>' +
                    '<span class="co-chip-sym">' + escHtml(sym) + '</span>' +
                  '</div>' +
                  '<span class="qual-date-pill">' + escHtml(stamp) + '</span>' +
                '</div>' +
                bodyHtml +
                '<div class="qual-archive-foot">' +
                  '<button type="button" class="qual-archive-open-btn" data-dcf-arch-open="' + idx + '">' + (isPl ? 'Otwórz w DCF' : 'Open in DCF') + '</button>' +
                  '<button type="button" class="qual-archive-del-btn" data-dcf-arch-del="' + idx + '">' + (isPl ? 'Usuń' : 'Delete') + '</button>' +
                '</div>' +
              '</div>'
            );
          }).join('');
          dcfSection =
            '<div class="qual-archive-section">' +
              '<div class="qual-archive-section-head"><h3>' + (isPl ? 'Zapisane analizy DCF AI' : 'Saved DCF AI Audits') + ' (' + savedDcfArchive.length + ')</h3></div>' +
              '<div class="qual-archive-grid">' + dcfCards + '</div>' +
            '</div>';
        }

        archiveWrap.innerHTML = qualSection + dcfSection;

        archiveWrap.querySelectorAll('[data-arch-open]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            const idx = Number(btn.getAttribute('data-arch-open'));
            const entry = savedQualArchive[idx];
            if (!entry) return;
            const sym = String(entry.symbol || '').toUpperCase();
            if (!catalogMap.has(sym)) {
              orderedSymbols.push(sym);
              catalogMap.set(sym, {
                symbol: sym,
                evidence: { symbol: sym, company_name: entry.company_name || sym, domain: entry.domain || '' },
                evaluation: entry
              });
            }
            activeSymbol = sym;
            activeEvidence = (catalogMap.get(sym) && catalogMap.get(sym).evidence) || { symbol: sym, company_name: entry.company_name || sym, domain: entry.domain || '' };
            activeEval = JSON.parse(JSON.stringify(entry));
            manualQualOpen = false;
            setQualView('scorecard');
            renderCompanyStrip();
            renderCompanyBanner();
            syncQualVisibility();
            renderHeaderAndEvidence();
            renderDisagreements();
            renderCriteria();
          });
        });

        archiveWrap.querySelectorAll('[data-arch-del]').forEach(function(btn) {
          btn.addEventListener('click', async function() {
            const idx = Number(btn.getAttribute('data-arch-del'));
            const entry = savedQualArchive[idx];
            if (!entry) return;
            if (!IS_DEMO && window.pywebview && window.pywebview.api && window.pywebview.api.delete_qualitative_score) {
              const res = await window.pywebview.api.delete_qualitative_score(entry.symbol, entry.entry_id || '');
              if (res && res.ok && Array.isArray(res.archive)) {
                savedQualArchive = res.archive;
                renderArchive();
                return;
              }
            }
            savedQualArchive.splice(idx, 1);
            renderArchive();
          });
        });

        archiveWrap.querySelectorAll('[data-dcf-arch-open]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            const idx = Number(btn.getAttribute('data-dcf-arch-open'));
            const entry = savedDcfArchive[idx];
            if (!entry) return;
            const dcfTabBtn = document.querySelector('.nav-cloud[data-target="dcf"]');
            if (dcfTabBtn) dcfTabBtn.click();
            if (window.__sptOpenDcfFromArchive) window.__sptOpenDcfFromArchive(entry.symbol, entry);
          });
        });

        archiveWrap.querySelectorAll('[data-dcf-arch-del]').forEach(function(btn) {
          btn.addEventListener('click', async function() {
            const idx = Number(btn.getAttribute('data-dcf-arch-del'));
            const entry = savedDcfArchive[idx];
            if (!entry) return;
            if (!IS_DEMO && window.pywebview && window.pywebview.api && window.pywebview.api.delete_dcf_analysis) {
              const res = await window.pywebview.api.delete_dcf_analysis(entry.symbol, entry.entry_id || '');
              if (res && res.ok && Array.isArray(res.archive)) {
                savedDcfArchive = res.archive;
                renderArchive();
                return;
              }
            }
            savedDcfArchive.splice(idx, 1);
            renderArchive();
          });
        });
      }

      window.__sptSyncDcfArchive = function(nextArchive) {
        if (Array.isArray(nextArchive)) {
          savedDcfArchive = nextArchive.slice();
          updateArchiveBadge();
          if (activeQualView === 'archive') renderArchive();
        }
      };

      if (tabScoreBtn) tabScoreBtn.addEventListener('click', function() { setQualView('scorecard'); });
      if (tabArchBtn) tabArchBtn.addEventListener('click', function() { setQualView('archive'); });

      function renderRadarSvg(totals, lang) {
        if (!radarSvg) return;
        const cx = 140, cy = 112, R = 64;
        const axes = [
          { key: 'company', label: PILLARS.company[lang] || 'Company', ratio: totals.pillars.company / 10, ang: -Math.PI / 2, lx: cx, ly: cy - R - 16, anchor: 'middle' },
          { key: 'product', label: PILLARS.product[lang] || 'Product', ratio: totals.pillars.product / 6, ang: Math.PI / 6, lx: cx + R * 0.87 + 10, ly: cy + R * 0.5 + 22, anchor: 'middle' },
          { key: 'environment', label: PILLARS.environment[lang] || 'Environment', ratio: totals.pillars.environment / 9, ang: (5 * Math.PI) / 6, lx: cx - R * 0.87 - 10, ly: cy + R * 0.5 + 22, anchor: 'middle' }
        ];
        function pt(ang, r) { return [cx + Math.cos(ang) * r, cy + Math.sin(ang) * r]; }
        let svg = '';
        [0.33, 0.66, 1.0].forEach(function(lvl) {
          const pts = axes.map(function(a) { return pt(a.ang, R * lvl).map(function(n) { return n.toFixed(1); }).join(','); }).join(' ');
          svg += '<polygon class="qual-radar-grid" points="' + pts + '" fill="none" stroke="#cbd5e1" stroke-width="1" stroke-dasharray="' + (lvl < 1 ? '3 3' : '0') + '"/>';
        });
        axes.forEach(function(a) {
          const end = pt(a.ang, R);
          svg += '<line class="qual-radar-grid" x1="' + cx + '" y1="' + cy + '" x2="' + end[0].toFixed(1) + '" y2="' + end[1].toFixed(1) + '" stroke="#cbd5e1" stroke-width="1"/>';
        });
        const polyPts = axes.map(function(a) {
          return pt(a.ang, R * Math.max(0.08, Math.min(1, a.ratio))).map(function(n) { return n.toFixed(1); }).join(',');
        }).join(' ');
        svg += '<polygon class="qual-radar-poly" points="' + polyPts + '" fill="rgba(166,130,75,0.22)" stroke="#A6824B" stroke-width="2.2" stroke-linejoin="round"/>';
        axes.forEach(function(a) {
          const p = pt(a.ang, R * Math.max(0.08, Math.min(1, a.ratio)));
          svg += '<circle class="qual-radar-dot" cx="' + p[0].toFixed(1) + '" cy="' + p[1].toFixed(1) + '" r="4" fill="#A6824B" stroke="#FAF6EE" stroke-width="1.5"/>';
          svg += '<text class="qual-radar-label" x="' + a.lx.toFixed(1) + '" y="' + a.ly.toFixed(1) + '" text-anchor="' + a.anchor + '" font-size="11.5" font-weight="700" fill="#1B1F24">' + escHtml(a.label) + '</text>';
        });
        radarSvg.innerHTML = svg;
      }

      function applyScoreChange(cid, val) {
        if (!activeEval) activeEval = blankEvaluation(activeSymbol);
        if (!activeEval.items) activeEval.items = {};
        const prev = activeEval.items[cid] || { reason: '' };
        activeEval.items[cid] = Object.assign({}, prev, {
          score: val,
          source_type: 'manual'
        });
        if (Array.isArray(activeEval.disagreements)) {
          activeEval.disagreements.forEach(function(d) {
            if (d && d.id === cid) d.resolved_score = val;
          });
        }
        saveLocalFallback(activeSymbol, activeEval);
        renderHeaderAndEvidence();
        renderDisagreements();
        renderCriteria();
        if (window.__sptNotifyCompanyAnalysisChanged) window.__sptNotifyCompanyAnalysisChanged();
      }

      function renderDisagreements() {
        if (!disagreeWrap) return;
        const lang = currentLang();
        const isPl = lang === 'pl';
        const dual = (activeEval && Array.isArray(activeEval.dual_models)) ? activeEval.dual_models : [];
        const diffs = (activeEval && Array.isArray(activeEval.disagreements)) ? activeEval.disagreements : [];
        if (dual.length < 2) {
          disagreeWrap.innerHTML = '';
          return;
        }
        if (!diffs.length) {
          disagreeWrap.innerHTML =
            '<div class="qual-disagree-panel is-agreed" id="qual-disagreements-box">' +
              '<span class="qual-disagree-title">' + (isPl ? '✓ Pełna zgodność obu modeli (Neon Extra High i Opus 5.5 High): 25/25 pytań' : '✓ Full agreement between Neon Extra High & Opus 5.5 High (25/25 criteria)') + '</span>' +
            '</div>';
          return;
        }
        const items = (activeEval && activeEval.items) || {};
        const cardsHtml = diffs.map(function(d) {
          const qTxt = isPl ? (d.question_pl || d.question_en) : (d.question_en || d.question_pl);
          const curVal = items[d.id] ? Number(items[d.id].score) : Number(d.resolved_score || 0.5);
          const isOpen = qualShowRationale || openCritRationales.has('diff_' + d.id);
          const hasArgs = Boolean(d.neon_reason || d.opus_reason);
          const ratBtn = hasArgs
            ? '<button type="button" class="rationale-mini-btn' + (isOpen ? ' is-open' : '') + '" data-diff-rat="' + escHtml(d.id) + '" aria-expanded="' + (isOpen ? 'true' : 'false') + '">' + (isOpen ? (isPl ? 'Ukryj uzasadnienie' : 'Hide rationale') : (isPl ? 'Pokaż uzasadnienie' : 'Show rationale')) + '</button>'
            : '';
          const argsHtml = hasArgs
            ? '<div class="qual-disagree-args"' + (isOpen ? '' : ' hidden') + '>' +
                (d.neon_reason ? '<div class="qual-disagree-arg-line"><strong>Neon:</strong> ' + escHtml(d.neon_reason) + '</div>' : '') +
                (d.opus_reason ? '<div class="qual-disagree-arg-line"><strong>Opus:</strong> ' + escHtml(d.opus_reason) + '</div>' : '') +
              '</div>'
            : '';
          return (
            '<div class="qual-disagree-card" data-diff-id="' + escHtml(d.id) + '">' +
              '<div class="qual-disagree-q">' + escHtml(qTxt) + '</div>' +
              '<div class="qual-disagree-scores-row">' +
                '<span class="qual-model-chip is-neon">Neon XHigh: ' + d.neon_score + '</span>' +
                '<span class="qual-model-chip is-opus">Opus 5.5: ' + d.opus_score + '</span>' +
                ratBtn +
              '</div>' +
              argsHtml +
              '<div class="qual-disagree-foot">' +
                '<span>' + (isPl ? 'Twoja decyzja:' : 'Your decision:') + '</span>' +
                '<div class="qual-score-btns">' +
                  '<button type="button" class="qual-sbtn v-0' + (curVal < 0.25 ? ' active' : '') + '" data-diff-pick="' + escHtml(d.id) + '" data-diff-val="0">0</button>' +
                  '<button type="button" class="qual-sbtn v-05' + (curVal >= 0.25 && curVal < 0.75 ? ' active' : '') + '" data-diff-pick="' + escHtml(d.id) + '" data-diff-val="0.5">0.5</button>' +
                  '<button type="button" class="qual-sbtn v-1' + (curVal >= 0.75 ? ' active' : '') + '" data-diff-pick="' + escHtml(d.id) + '" data-diff-val="1">1</button>' +
                '</div>' +
              '</div>' +
            '</div>'
          );
        }).join('');
        const title = isPl
          ? ('Rozbieżności modeli do weryfikacji (' + diffs.length + ') — Neon Extra High vs Opus 5.5 High')
          : ('Model disagreements for human review (' + diffs.length + ') — Neon Extra High vs Opus 5.5 High');
        disagreeWrap.innerHTML =
          '<div class="qual-disagree-panel" id="qual-disagreements-box">' +
            '<div class="qual-disagree-head"><h3 class="qual-disagree-title">' + escHtml(title) + '</h3></div>' +
            '<div class="qual-disagree-list">' + cardsHtml + '</div>' +
          '</div>';
        disagreeWrap.querySelectorAll('[data-diff-pick]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            applyScoreChange(btn.getAttribute('data-diff-pick'), Number(btn.getAttribute('data-diff-val')));
          });
        });
        disagreeWrap.querySelectorAll('[data-diff-rat]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            const key = 'diff_' + btn.getAttribute('data-diff-rat');
            if (openCritRationales.has(key)) openCritRationales.delete(key);
            else openCritRationales.add(key);
            renderDisagreements();
          });
        });
      }

      function renderHeaderAndEvidence() {
        const lang = currentLang();
        const isPl = lang === 'pl';
        const totals = computeTotals(activeEval);
        const dual = (activeEval && Array.isArray(activeEval.dual_models)) ? activeEval.dual_models : [];

        if (scoreCard) {
          const dualChips = dual.map(function(m, idx) {
            const cls = idx === 0 ? 'is-neon' : 'is-opus';
            return '<span class="qual-model-chip ' + cls + '">' + escHtml(m.label || m.id) + ': ' + Number(m.total || 0).toFixed(1) + '/25</span>';
          }).join('');
          scoreCard.innerHTML =
            '<div class="qual-score-top">' +
              '<span class="dcf-hero-lbl">' + (isPl ? 'Ocena jakościowa' : 'Qualitative Score') + '</span>' +
              '<span class="qual-tier-pill is-' + totals.tone + '" id="qual-tier-badge">' + escHtml(totals.tier) + '</span>' +
            '</div>' +
            '<div class="qual-score-big" id="qual-total-score">' + totals.total.toFixed(1) + ' <span>/ 25.0 (' + totals.pct.toFixed(0) + '%)</span></div>' +
            (dualChips ? '<div class="qual-dual-scores">' + dualChips + '</div>' : '');
        }

        if (pillarsCard) {
          const rows = [
            { k: 'company', max: 10, color: 'var(--ed-ink-navy, #1D2631)' },
            { k: 'product', max: 6, color: 'var(--ed-pos, #2F7D57)' },
            { k: 'environment', max: 9, color: 'var(--ed-accent, #A6824B)' }
          ];
          pillarsCard.innerHTML = rows.map(function(r) {
            const sc = totals.pillars[r.k];
            const pct = (sc / r.max) * 100;
            const title = PILLARS[r.k][lang] || r.k;
            return (
              '<div class="qual-pillar-bar-row">' +
                '<div class="qual-pillar-bar-head"><span>' + escHtml(title) + '</span><span>' + sc.toFixed(1) + ' / ' + r.max + ' (' + pct.toFixed(0) + '%)</span></div>' +
                '<div class="qual-bar-track"><div class="qual-bar-fill" style="width:' + pct.toFixed(1) + '%;background:' + r.color + ';"></div></div>' +
              '</div>'
            );
          }).join('');
        }

        renderRadarSvg(totals, lang);

        if (evStrip) {
          const ev = activeEvidence || {};
          const chips = [];
          if (ev.rd_trend_label) {
            const rdCls = ev.rd_rising === true ? ' is-pos' : (ev.rd_rising === false ? ' is-neg' : '');
            const rdPct = ev.rd_pct_of_rev != null ? (' · ' + ev.rd_pct_of_rev + '% rev') : '';
            chips.push('<span class="qual-ev-chip' + rdCls + '">R&amp;D (#5): <strong>' + escHtml(ev.rd_trend_label + rdPct) + '</strong></span>');
          }
          if (ev.gross_margin_pct != null) chips.push('<span class="qual-ev-chip">' + (isPl ? 'Marża brutto' : 'Gross Margin') + ': <strong>' + Number(ev.gross_margin_pct).toFixed(1) + '%</strong></span>');
          if (ev.operating_margin_pct != null) chips.push('<span class="qual-ev-chip">' + (isPl ? 'Marża EBIT' : 'EBIT Margin') + ': <strong>' + Number(ev.operating_margin_pct).toFixed(1) + '%</strong></span>');
          if (ev.revenue_cagr_pct != null) chips.push('<span class="qual-ev-chip">Rev CAGR: <strong>' + (ev.revenue_cagr_pct >= 0 ? '+' : '') + Number(ev.revenue_cagr_pct).toFixed(1) + '%</strong></span>');
          if (ev.intangibles_pct_assets != null) chips.push('<span class="qual-ev-chip">' + (isPl ? 'Wart. niematerialne (#2)' : 'Intangibles (#2)') + ': <strong>' + Number(ev.intangibles_pct_assets).toFixed(1) + '%</strong></span>');
          if (ev.capex_pct_rev != null) chips.push('<span class="qual-ev-chip">CapEx: <strong>' + Number(ev.capex_pct_rev).toFixed(1) + '%</strong></span>');
          evStrip.innerHTML = chips.join('');
          evStrip.style.display = chips.length ? '' : 'none';
        }

        if (sumWrap) {
          const sumTxt = (isPl && activeEval && activeEval.summary_pl) ? activeEval.summary_pl : (activeEval && activeEval.summary);
          const sources = (activeEval && Array.isArray(activeEval.sources)) ? activeEval.sources : [];
          if (sumTxt || sources.length) {
            const srcHtml = sources.length
              ? '<div class="qual-sources-bar"><span class="muted" style="font-size:11px;font-weight:700;">' + (isPl ? 'Źródła:' : 'Sources:') + '</span>' +
                sources.map(function(s) {
                  return s.url
                    ? '<a class="qual-source-link" href="' + escHtml(s.url) + '" target="_blank" rel="noopener noreferrer">' + escHtml(s.title || s.url) + '</a>'
                    : '<span class="qual-source-link">' + escHtml(s.title || '') + '</span>';
                }).join('') + '</div>'
              : '';
            sumWrap.innerHTML = '<div class="qual-summary-box" id="qual-summary-box"' + (qualShowRationale ? '' : ' hidden') + '><div>' + escHtml(sumTxt || '') + '</div>' + srcHtml + '</div>';
          } else {
            sumWrap.innerHTML = '';
          }
        }
      }

      function renderCriteria() {
        if (!critWrap) return;
        const lang = currentLang();
        const isPl = lang === 'pl';
        const items = (activeEval && activeEval.items) || {};
        const totals = computeTotals(activeEval);
        const order = ['company', 'product', 'environment'];
        let num = 0;

        critWrap.innerHTML = order.map(function(pk) {
          const list = CRITERIA.filter(function(c) { return c.pillar === pk; });
          const pTitle = PILLARS[pk][lang] || pk;
          const pMax = PILLARS[pk].max;
          const pScore = totals.pillars[pk];
          const rowsHtml = list.map(function(c) {
            num += 1;
            const entry = items[c.id] || { score: 0.5, reason: '', source_type: 'manual' };
            const sc = Number(entry.score);
            const srcType = entry.source_type || 'manual';
            const srcLabel = srcType === 'data' ? 'Data' : (srcType === 'web' ? 'Web' : (srcType === 'ai' ? 'AI' : 'Manual'));
            const hasReason = Boolean(entry.reason && String(entry.reason).trim());
            const isRatOpen = qualShowRationale || openCritRationales.has(c.id);
            const reasonHtml = hasReason
              ? '<div class="qual-crit-meta"' + (isRatOpen ? '' : ' hidden') + '><span class="qual-src-tag is-' + escHtml(srcType) + '">' + srcLabel + '</span><span>' + escHtml(entry.reason) + '</span></div>'
              : '';
            const ratMiniBtn = hasReason
              ? '<button type="button" class="rationale-mini-btn' + (isRatOpen ? ' is-open' : '') + '" data-crit-rat-toggle="' + escHtml(c.id) + '" aria-expanded="' + (isRatOpen ? 'true' : 'false') + '">' + (isRatOpen ? (isPl ? 'Ukryj uzasadnienie' : 'Hide rationale') : (isPl ? 'Pokaż uzasadnienie' : 'Show rationale')) + '</button>'
              : '';
            const diffBadge = entry.disagreed
              ? '<span class="qual-diff-mini">Neon ' + entry.neon_score + ' · Opus ' + entry.opus_score + '</span>'
              : '';
            return (
              '<div class="qual-crit-row' + (entry.disagreed ? ' is-disagreed' : '') + '" data-crit-id="' + escHtml(c.id) + '">' +
                '<div class="qual-crit-top">' +
                  '<span class="qual-crit-num">' + String(num).padStart(2, '0') + '</span>' +
                  '<div class="qual-crit-main">' +
                    '<div class="qual-crit-q">' + escHtml(c[lang] || c.en) + '</div>' +
                    reasonHtml +
                  '</div>' +
                '</div>' +
                '<div class="qual-crit-bottom">' +
                  '<div class="qual-crit-bottom-left">' + diffBadge + ratMiniBtn + '</div>' +
                  '<div class="qual-score-btns" role="group" aria-label="Score for ' + escHtml(c.id) + '">' +
                    '<button type="button" class="qual-sbtn v-0' + (sc < 0.25 ? ' active' : '') + '" data-q-id="' + escHtml(c.id) + '" data-q-val="0">0</button>' +
                    '<button type="button" class="qual-sbtn v-05' + (sc >= 0.25 && sc < 0.75 ? ' active' : '') + '" data-q-id="' + escHtml(c.id) + '" data-q-val="0.5">0.5</button>' +
                    '<button type="button" class="qual-sbtn v-1' + (sc >= 0.75 ? ' active' : '') + '" data-q-id="' + escHtml(c.id) + '" data-q-val="1">1</button>' +
                  '</div>' +
                '</div>' +
              '</div>'
            );
          }).join('');
          return (
            '<div class="qual-pillar-section is-' + pk + '" data-qual-col="' + pk + '">' +
              '<div class="qual-pillar-head">' +
                '<h3>' + escHtml(pTitle) + ' (' + list.length + ')</h3>' +
                '<span class="qual-pillar-badge">' + pScore.toFixed(1) + ' / ' + pMax + '</span>' +
              '</div>' +
              '<div class="qual-crit-list">' + rowsHtml + '</div>' +
              '<div class="qual-pillar-footer" data-qual-sum="' + pk + '">' +
                '<span class="qual-pillar-footer-lbl">' + (isPl ? 'Suma' : 'Sum') + ' · ' + escHtml(pTitle) + '</span>' +
                '<span class="qual-pillar-footer-val">' + pScore.toFixed(1) + ' / ' + pMax + '</span>' +
              '</div>' +
            '</div>'
          );
        }).join('');

        critWrap.querySelectorAll('[data-q-id]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            applyScoreChange(btn.getAttribute('data-q-id'), Number(btn.getAttribute('data-q-val')));
          });
        });
        critWrap.querySelectorAll('[data-crit-rat-toggle]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            const cid = btn.getAttribute('data-crit-rat-toggle');
            if (!cid) return;
            if (openCritRationales.has(cid)) openCritRationales.delete(cid);
            else openCritRationales.add(cid);
            renderCriteria();
          });
        });
      }

      if (ratToggleBtn) {
        ratToggleBtn.addEventListener('click', function() {
          qualShowRationale = !qualShowRationale;
          if (!qualShowRationale) openCritRationales.clear();
          syncQualVisibility();
          renderHeaderAndEvidence();
          renderDisagreements();
          renderCriteria();
        });
      }

      function setStatus(html) {
        if (statusBar) statusBar.innerHTML = html || '';
      }

      function openRecord(sym) {
        const key = String(sym || '').toUpperCase();
        const rec = catalogMap.get(key) || { symbol: key, evidence: { symbol: key, company_name: key, domain: '' }, evaluation: null };
        activeSymbol = key;
        activeEvidence = rec.evidence || { symbol: key, company_name: key, domain: '' };
        manualQualOpen = false;
        qualShowRationale = false;
        openCritRationales.clear();
        const candidateEval = rec.evaluation || loadLocalFallback(key);
        activeEval = hasSavedQual(key, candidateEval) ? candidateEval : null;
        setStatus('');
        renderCompanyStrip();
        renderCompanyBanner();
        syncQualVisibility();
        if (activeEval) {
          renderHeaderAndEvidence();
          renderDisagreements();
          renderCriteria();
        }
      }

      async function addCustomCompany(symToAdd) {
        const sym = String(symToAdd || '').trim().toUpperCase();
        if (!sym) return;
        const isPl = currentLang() === 'pl';
        if (catalogMap.has(sym)) {
          openRecord(sym);
          if (customInp) customInp.value = '';
          return;
        }
        if (IS_DEMO || !(window.pywebview && window.pywebview.api && window.pywebview.api.add_company_ticker)) {
          setStatus('<span class="dcf-pill-warn">' + (isPl ? 'Dodawanie własnych spółek działa w aplikacji desktopowej.' : 'Adding custom companies requires the Desktop app.') + '</span>');
          return;
        }
        if (addBtn) { addBtn.disabled = true; addBtn.textContent = '…'; }
        setStatus('<span class="dcf-pill-info">' + (isPl ? 'Pobieranie danych dla ' : 'Loading data for ') + escHtml(sym) + '…</span>');
        try {
          const res = await window.pywebview.api.add_company_ticker(sym);
          if (!res || !res.ok || !res.evidence) throw new Error((res && (res.qual_error || res.error)) || 'Failed to load company.');
          catalogMap.set(sym, { symbol: sym, evidence: res.evidence, evaluation: loadLocalFallback(sym) });
          if (orderedSymbols.indexOf(sym) === -1) orderedSymbols.push(sym);
          if (customInp) customInp.value = '';
          openRecord(sym);
          if (res.dcf && window.__sptRegisterDcfItem) window.__sptRegisterDcfItem(sym, res.dcf);
        } catch (err) {
          setStatus('<span class="dcf-pill-err">' + escHtml(err && err.message ? err.message : String(err)) + '</span>');
        } finally {
          if (addBtn) { addBtn.disabled = false; addBtn.textContent = isPl ? '+ Dodaj' : '+ Add'; }
        }
      }

      window.__sptRegisterQualItem = function(sym, ev) {
        const key = String(sym || '').toUpperCase();
        if (!key || !ev) return;
        if (!catalogMap.has(key)) orderedSymbols.push(key);
        const prev = catalogMap.get(key) || { symbol: key, evaluation: loadLocalFallback(key) };
        prev.evidence = ev;
        catalogMap.set(key, prev);
        renderCompanyStrip();
      };

      if (addBtn) {
        addBtn.addEventListener('click', function() {
          addCustomCompany(customInp ? customInp.value : '');
        });
      }
      if (customInp) {
        customInp.addEventListener('keydown', function(e) {
          if (e.key === 'Enter') {
            e.preventDefault();
            addCustomCompany(customInp.value);
          }
        });
      }

      if (aiBtn) {
        aiBtn.addEventListener('click', async function() {
          const lang = currentLang();
          const isPl = lang === 'pl';
          if (IS_DEMO) {
            setStatus('<span class="dcf-pill-info">' + (isPl ? 'Podgląd demo — w aplikacji desktopowej oba modele (Neon XHigh i Opus 5.5 High) badają sieć równolegle.' : 'Demo preview — in Desktop mode both Neon XHigh & Opus 5.5 High run live web audits in parallel.') + '</span>');
            return;
          }
          if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.evaluate_qualitative_ai) {
            setStatus('<span class="dcf-pill-warn">' + (isPl ? 'Audyt AI działa w aplikacji desktopowej.' : 'Live AI Audit requires the Desktop app.') + '</span>');
            return;
          }
          aiBtn.disabled = true;
          aiBtn.textContent = isPl ? 'Neon XHigh + Opus 5.5 analizują sieć…' : 'Neon XHigh + Opus 5.5 researching…';
          setStatus('<span class="dcf-pill-info">' + (isPl ? 'Równoległy audyt 25 pytań przez Neon Extra High oraz Opus 5.5 High…' : 'Running parallel 25-point web audit with Neon Extra High & Opus 5.5 High…') + '</span>');
          try {
            if ((!activeEvidence || activeEvidence.source === 'placeholder') && window.pywebview.api.fetch_qualitative_evidence) {
              const evRes = await window.pywebview.api.fetch_qualitative_evidence(activeSymbol, false);
              if (evRes && evRes.ok && evRes.evidence) {
                activeEvidence = evRes.evidence;
                const prev = catalogMap.get(activeSymbol) || { symbol: activeSymbol };
                prev.evidence = activeEvidence;
                catalogMap.set(activeSymbol, prev);
              }
            }
            const res = await window.pywebview.api.evaluate_qualitative_ai(
              activeSymbol, activeEvidence, '', '', lang, true, ''
            );
            if (!res || !res.ok || !res.evaluation) throw new Error((res && res.error) || 'AI qualitative evaluation failed.');
            activeEval = res.evaluation;
            const rec = catalogMap.get(activeSymbol) || { symbol: activeSymbol, evidence: activeEvidence };
            rec.evaluation = activeEval;
            catalogMap.set(activeSymbol, rec);
            saveLocalFallback(activeSymbol, activeEval);
            if (Array.isArray(res.archive)) {
              savedQualArchive = res.archive.slice();
              updateArchiveBadge();
            } else {
              upsertLocalQualArchive(activeEval);
            }
            renderCompanyStrip();
            renderCompanyBanner();
            syncQualVisibility();
            renderHeaderAndEvidence();
            renderDisagreements();
            renderCriteria();
            if (window.__sptNotifyCompanyAnalysisChanged) {
              window.__sptNotifyCompanyAnalysisChanged({
                symbol: activeSymbol,
                company_name: (activeEvidence && activeEvidence.company_name) || activeSymbol,
                domain: (activeEvidence && activeEvidence.domain) || ''
              });
            }
            const savedStamp = activeEval.saved_at || activeEval.updated_at || '';
            const savedBadge = savedStamp
              ? ('<span class="dcf-pill-info">' + escHtml((isPl ? 'Automatycznie zapisano: ' : 'Auto-saved: ') + savedStamp) + '</span>')
              : '';
            const warnTxt = Array.isArray(activeEval.warnings) && activeEval.warnings.length
              ? ('<span class="dcf-pill-warn">' + escHtml(activeEval.warnings[0]) + '</span>')
              : '';
            setStatus(savedBadge + warnTxt);
          } catch (err) {
            setStatus('<span class="dcf-pill-err">' + escHtml(err && err.message ? err.message : String(err)) + '</span>');
          } finally {
            aiBtn.disabled = false;
            aiBtn.textContent = isPl ? 'Audyt AI: Gemini 4 Neon XHigh + Opus 5.5' : 'AI Audit: Gemini 4 Neon XHigh + Opus 5.5';
          }
        });
      }

      if (saveBtn) {
        saveBtn.addEventListener('click', async function() {
          if (!activeEval) return;
          const isPl = currentLang() === 'pl';
          activeEval.company_name = (activeEvidence && activeEvidence.company_name) || activeEval.company_name || activeSymbol;
          activeEval.domain = (activeEvidence && activeEvidence.domain) || activeEval.domain || '';
          saveLocalFallback(activeSymbol, activeEval);
          if (window.pywebview && window.pywebview.api && window.pywebview.api.save_qualitative_score) {
            const res = await window.pywebview.api.save_qualitative_score(activeSymbol, activeEval);
            if (res && res.ok) {
              if (res.saved) activeEval = res.saved;
              const rec = catalogMap.get(activeSymbol);
              if (rec) rec.evaluation = activeEval;
              if (Array.isArray(res.archive)) {
                savedQualArchive = res.archive.slice();
                updateArchiveBadge();
              } else {
                upsertLocalQualArchive(activeEval);
              }
              renderCompanyStrip();
              renderCompanyBanner();
              syncQualVisibility();
              if (window.__sptNotifyCompanyAnalysisChanged) window.__sptNotifyCompanyAnalysisChanged();
              const stamp = (activeEval && activeEval.saved_at) ? (' (' + activeEval.saved_at + ')') : '';
              setStatus('<span class="dcf-pill-info">' + escHtml((isPl ? 'Zapisano w archiwum' : 'Saved to archive') + stamp) + '</span>');
              return;
            }
          }
          const nowIso = new Date().toISOString().slice(0, 16).replace('T', ' ');
          activeEval.saved_at = nowIso;
          activeEval.updated_at = nowIso;
          const recLocal = catalogMap.get(activeSymbol);
          if (recLocal) recLocal.evaluation = activeEval;
          upsertLocalQualArchive(activeEval);
          renderCompanyStrip();
          renderCompanyBanner();
          syncQualVisibility();
          if (window.__sptNotifyCompanyAnalysisChanged) window.__sptNotifyCompanyAnalysisChanged();
          setStatus('<span class="dcf-pill-info">' + escHtml((isPl ? 'Zapisano: ' : 'Saved: ') + nowIso) + '</span>');
        });
      }

      if (deleteBtn) {
        deleteBtn.addEventListener('click', async function() {
          const sym = activeSymbol;
          if (!sym) return;
          if (!IS_DEMO && window.pywebview && window.pywebview.api && window.pywebview.api.delete_qualitative_score) {
            const res = await window.pywebview.api.delete_qualitative_score(sym, '');
            if (res && res.ok && Array.isArray(res.archive)) savedQualArchive = res.archive.slice();
          }
          window.__sptQual.deleteLocalBySymbol(sym);
          if (window.__sptNotifyCompanyAnalysisChanged) window.__sptNotifyCompanyAnalysisChanged();
          setStatus('');
        });
      }

      // Unified Company Analysis Hub Bridge API
      window.__sptQual = {
        selectCompany: function(sym, evalOverride) {
          const key = String(sym || '').trim().toUpperCase();
          if (!key) return;
          if (!catalogMap.has(key)) {
            orderedSymbols.push(key);
            catalogMap.set(key, {
              symbol: key,
              evidence: { symbol: key, company_name: key, domain: '' },
              evaluation: evalOverride || loadLocalFallback(key)
            });
          } else if (evalOverride) {
            catalogMap.get(key).evaluation = evalOverride;
          }
          openRecord(key);
        },
        registerCompany: function(sym, ev, savedEval) {
          const key = String(sym || '').trim().toUpperCase();
          if (!key) return;
          if (!catalogMap.has(key)) orderedSymbols.push(key);
          const prev = catalogMap.get(key) || { symbol: key, evaluation: loadLocalFallback(key) };
          if (ev) prev.evidence = ev;
          if (savedEval) prev.evaluation = savedEval;
          catalogMap.set(key, prev);
          if (key === activeSymbol) openRecord(key);
        },
        getSummary: function(sym) {
          const key = String(sym || '').trim().toUpperCase();
          const rec = catalogMap.get(key);
          const evObj = (key === activeSymbol && activeEval) ? activeEval : (rec && rec.evaluation);
          if (!hasSavedQual(key, evObj)) {
            return { saved: false, total: 0, verdict: '', savedAt: '' };
          }
          const totals = computeTotals(evObj);
          return {
            saved: true,
            total: totals.total,
            verdict: totals.tier || '',
            savedAt: evObj.saved_at || evObj.updated_at || ''
          };
        },
        getArchive: function() { return savedQualArchive.slice(); },
        setArchive: function(arr) {
          if (Array.isArray(arr)) {
            savedQualArchive = arr.slice();
            updateArchiveBadge();
          }
        },
        deleteLocalBySymbol: function(sym) {
          const key = String(sym || '').trim().toUpperCase();
          try { window.localStorage.removeItem('spt_qual_' + key); } catch (e) {}
          savedQualArchive = savedQualArchive.filter(function(e) { return String(e.symbol || '').toUpperCase() !== key; });
          const rec = catalogMap.get(key);
          if (rec) rec.evaluation = null;
          if (key === activeSymbol) {
            activeEval = null;
            manualQualOpen = false;
            syncQualVisibility();
          }
          updateArchiveBadge();
        }
      };

      updateArchiveBadge();
      if (activeSymbol) openRecord(activeSymbol);
    })();
"""
