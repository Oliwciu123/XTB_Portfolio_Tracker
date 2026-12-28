"""Unified Company Analysis ('Analiza spółek') hub: global search, 2 split tiles, & monitoring.

Structure inside ``<section class="tab-panel" id="analysis">``:
1. Unified Header: Global Company Autocomplete Search (name or ticker worldwide via Yahoo Search
   API + auto logo domain resolution) & Monitoring Dashboard toggle button.
2. Persistent Company Strip: All portfolio + searched/saved companies with auto logos & live
   saved badges (Soft Analysis score + DCF badge).
3. Centered Active Company Banner: Crisp logo, name, ticker, sector/price, & saved timestamps.
4. Two Interactive Split Tiles:
   - Tile 1: Soft Analysis / Analiza miękka (25 pts Dual-Model)
   - Tile 2: Intrinsic Value (DCF Dual-Model)
5. Active Sub-Module (``#qual`` or ``#dcf``) OR Unified Company Monitoring Dashboard
   (``#ca-monitor-view``) combining saved Soft Analysis + DCF snapshots with history & 1-click open.
"""

from __future__ import annotations

import html as html_lib

from stock_portfolio_tracker.i18n import normalize_language

COMPANY_ANALYSIS_CSS = """
/* Unified Company Analysis ('Analiza spółek') Hub */
.nav-pill-tag.is-analysis { background: linear-gradient(135deg, #fce7f3, #cffafe); color: #0e7490; }

.ca-shell-panel {
  background:
    radial-gradient(ellipse 55% 40% at 0% 0%, rgba(219, 39, 119, 0.06) 0%, transparent 56%),
    radial-gradient(ellipse 55% 40% at 100% 0%, rgba(8, 145, 178, 0.07) 0%, transparent 56%),
    #ffffff;
  border-color: rgba(79, 70, 229, 0.2);
}

.ca-topbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px 16px;
  padding-bottom: 14px;
  margin-bottom: 12px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.08);
}
.ca-topbar-left {
  display: flex;
  align-items: center;
  gap: 10px;
}
.ca-badge {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 13px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 850;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: #ffffff;
  background: linear-gradient(135deg, #4f46e5 0%, #db2777 52%, #0891b2 100%);
  box-shadow: 0 8px 18px -8px rgba(79, 70, 229, 0.55);
}

/* Global Autocomplete Company Search Bar */
.ca-search-wrap {
  position: relative;
  flex: 1 1 360px;
  max-width: 560px;
  display: flex;
  align-items: center;
  gap: 7px;
}
.ca-search-field {
  position: relative;
  flex: 1 1 auto;
  display: flex;
  align-items: center;
}
.ca-search-icon {
  position: absolute;
  left: 12px;
  width: 15px;
  height: 15px;
  color: #64748b;
  pointer-events: none;
}
.ca-search-input {
  width: 100%;
  padding: 9px 12px 9px 36px;
  border-radius: 12px;
  border: 1.5px solid rgba(79, 70, 229, 0.24);
  background: #f8fafd;
  color: #0f172a;
  font-family: inherit;
  font-size: 13px;
  font-weight: 600;
  outline: none;
  transition: border-color 0.15s ease, box-shadow 0.15s ease, background-color 0.15s ease;
}
.ca-search-input:focus {
  background: #ffffff;
  border-color: #4f46e5;
  box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.14);
}
.ca-add-btn {
  appearance: none;
  border: none;
  background: linear-gradient(135deg, #4f46e5, #0284c7);
  color: #ffffff;
  border-radius: 11px;
  padding: 9px 15px;
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 750;
  cursor: pointer;
  white-space: nowrap;
  box-shadow: 0 6px 14px -8px rgba(79, 70, 229, 0.65);
  transition: transform 0.14s ease, filter 0.14s ease;
}
.ca-add-btn:hover:not(:disabled) { transform: translateY(-1px); filter: brightness(1.06); }
.ca-add-btn:disabled { opacity: 0.65; cursor: wait; }

.ca-search-dropdown {
  position: absolute;
  top: calc(100% + 6px);
  left: 0;
  right: 0;
  z-index: 60;
  background: #ffffff;
  border: 1.5px solid rgba(79, 70, 229, 0.24);
  border-radius: 14px;
  box-shadow: 0 22px 44px -18px rgba(15, 23, 42, 0.34);
  padding: 6px;
  max-height: 360px;
  overflow-y: auto;
}
.ca-search-dropdown[hidden] { display: none !important; }
.ca-search-item {
  width: 100%;
  appearance: none;
  border: none;
  background: transparent;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 8px 10px;
  border-radius: 10px;
  text-align: left;
  cursor: pointer;
  font-family: inherit;
  transition: background-color 0.12s ease;
}
.ca-search-item:hover,
.ca-search-item.is-hi {
  background: #eef2ff;
}
.ca-search-item-left {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.ca-search-item-text {
  display: flex;
  flex-direction: column;
  gap: 1px;
  min-width: 0;
}
.ca-search-item-name {
  font-size: 13px;
  font-weight: 750;
  color: #0f172a;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ca-search-item-sub {
  font-size: 11px;
  font-weight: 600;
  color: #64748b;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ca-search-item-right {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  flex-shrink: 0;
}
.ca-exch-pill {
  font-size: 10px;
  font-weight: 750;
  padding: 2px 7px;
  border-radius: 6px;
  background: #f1f5f9;
  color: #475569;
}
.ca-search-empty {
  padding: 12px 14px;
  font-size: 12.2px;
  color: #64748b;
  text-align: center;
}

.ca-monitor-btn {
  appearance: none;
  border: 1.5px solid rgba(79, 70, 229, 0.24);
  background: #f8fafc;
  color: #312e81;
  border-radius: 11px;
  padding: 8px 14px;
  font-family: inherit;
  font-size: 12.4px;
  font-weight: 750;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  gap: 7px;
  white-space: nowrap;
  transition: all 0.14s ease;
}
.ca-monitor-btn:hover { background: #eef2ff; border-color: #6366f1; }
.ca-monitor-btn.active {
  background: linear-gradient(135deg, #4f46e5, #7c3aed);
  border-color: transparent;
  color: #ffffff;
  box-shadow: 0 8px 18px -8px rgba(79, 70, 229, 0.55);
}
.ca-monitor-count {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 20px;
  height: 19px;
  padding: 0 6px;
  border-radius: 999px;
  font-size: 10.8px;
  font-weight: 800;
  background: #e0e7ff;
  color: #3730a3;
}
.ca-monitor-btn.active .ca-monitor-count {
  background: rgba(255, 255, 255, 0.24);
  color: #ffffff;
}

/* Chip mini badges inside unified company strip */
.co-chip-badges {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  margin-left: 2px;
}
.co-mini-badge {
  font-size: 9.8px;
  font-weight: 800;
  padding: 1px 5px;
  border-radius: 999px;
  line-height: 1.3;
}
.co-mini-badge.is-qual { background: #fce7f3; color: #be185d; }
.co-mini-badge.is-dcf { background: #cffafe; color: #0e7490; }
.co-chip.active .co-mini-badge.is-qual { background: #fce7f3; color: #9d174d; border: 1px solid #f9a8d4; }
.co-chip.active .co-mini-badge.is-dcf { background: #cffafe; color: #155e75; border: 1px solid #67e8f9; }

/* Improved real logo image backing */
.co-logo img {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  object-fit: contain;
  background: #ffffff;
  padding: 2px;
  border-radius: inherit;
  opacity: 0;
  transition: opacity 0.16s ease;
}
.co-logo img.is-loaded { opacity: 1; }

/* Banner status pills row */
.ca-banner-pills {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 8px;
  margin-top: 6px;
}
.ca-refresh-mini {
  appearance: none;
  border: 1px solid rgba(15, 23, 42, 0.14);
  background: #ffffff;
  color: #334155;
  border-radius: 999px;
  padding: 3px 10px;
  font-family: inherit;
  font-size: 11px;
  font-weight: 700;
  cursor: pointer;
  transition: all 0.13s ease;
}
.ca-refresh-mini:hover { border-color: #4f46e5; color: #4f46e5; }
.ca-refresh-mini:disabled { opacity: 0.6; cursor: wait; }

/* TWO PROMINENT SPLIT TILES: Soft Analysis | Intrinsic Value (DCF) */
.ca-split-tiles[hidden],
.ca-monitor-panel[hidden],
.co-active-banner[hidden] { display: none !important; }
.ca-split-tiles {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  margin-top: 4px;
}
.ca-split-tile {
  appearance: none;
  position: relative;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  min-height: 132px;
  padding: 20px 24px;
  border-radius: 20px;
  text-align: left;
  font-family: inherit;
  cursor: pointer;
  background: linear-gradient(155deg, #ffffff 0%, #ffffff 52%, var(--ca-bg, #eef2ff) 100%);
  border: 2px solid var(--ca-border, #c7d2fe);
  box-shadow: 0 14px 30px -22px var(--ca-glow, rgba(79, 70, 229, 0.35));
  transition: transform 0.18s cubic-bezier(0.22, 1, 0.36, 1), border-color 0.15s ease, box-shadow 0.16s ease, padding 0.18s ease, min-height 0.18s ease;
}
.ca-split-tile::before {
  content: "";
  position: absolute;
  top: 0; left: 0; right: 0;
  height: 4px;
  background: var(--ca-bar, linear-gradient(90deg, #db2777, #7c3aed));
}
.ca-split-tile.is-qual {
  --ca-accent: #db2777;
  --ca-bg: #fdf2f8;
  --ca-border: #f9a8d4;
  --ca-ink: #9d174d;
  --ca-glow: rgba(219, 39, 119, 0.34);
  --ca-bar: linear-gradient(90deg, #db2777, #7c3aed);
}
.ca-split-tile.is-dcf {
  --ca-accent: #0891b2;
  --ca-bg: #ecfeff;
  --ca-border: #67e8f9;
  --ca-ink: #155e75;
  --ca-glow: rgba(8, 145, 178, 0.34);
  --ca-bar: linear-gradient(90deg, #0891b2, #4f46e5);
}
.ca-split-tile:hover {
  transform: translateY(-3px);
  border-color: var(--ca-accent);
  box-shadow: 0 20px 36px -20px var(--ca-glow);
}
.ca-split-tile.active {
  border-color: var(--ca-accent);
  box-shadow: 0 0 0 2px var(--ca-accent), 0 16px 32px -20px var(--ca-glow);
}
.ca-split-tiles.is-compact {
  gap: 12px;
  margin-bottom: 14px;
}
.ca-split-tiles.is-compact .ca-split-tile {
  min-height: 0;
  padding: 13px 18px;
  border-radius: 16px;
  flex-direction: row;
  align-items: center;
  gap: 14px;
}
.ca-split-tiles.is-compact .ca-tile-top { width: auto; margin: 0; }
.ca-split-tiles.is-compact .ca-tile-icon { width: 38px; height: 38px; border-radius: 12px; }
.ca-split-tiles.is-compact .ca-tile-icon svg { width: 19px; height: 19px; }
.ca-split-tiles.is-compact .ca-tile-body { flex: 1 1 auto; }
.ca-split-tiles.is-compact .ca-tile-title { font-size: 15.5px; }
.ca-split-tiles.is-compact .ca-tile-desc { display: none; }
.ca-split-tiles.is-compact .ca-tile-foot {
  width: auto;
  margin: 0;
  padding: 0;
  border: none;
  flex-direction: column;
  align-items: flex-end;
  gap: 2px;
}
.ca-split-tiles.is-compact .ca-tile-metric { font-size: 15px; }
.ca-split-tiles.is-compact .ca-tile-tag { display: none; }

.ca-tile-top {
  display: flex;
  align-items: center;
  justify-content: flex-start;
  width: 100%;
  gap: 14px;
}
.ca-tile-icon {
  width: 52px;
  height: 52px;
  border-radius: 16px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  background: var(--ca-bg);
  border: 1.5px solid var(--ca-border);
  color: var(--ca-accent);
  flex-shrink: 0;
}
.ca-tile-icon svg { width: 25px; height: 25px; }
.ca-tile-tag {
  font-size: 11px;
  font-weight: 850;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  padding: 4px 10px;
  border-radius: 999px;
  background: var(--ca-bg);
  color: var(--ca-ink);
  border: 1px solid var(--ca-border);
}
.ca-tile-body {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.ca-tile-title {
  font-size: 21px;
  font-weight: 850;
  letter-spacing: -0.025em;
  color: #0f172a;
}
.ca-tile-desc {
  font-size: 12.6px;
  line-height: 1.45;
  color: #475569;
  font-weight: 550;
}
.ca-tile-foot {
  width: 100%;
  padding-top: 12px;
  border-top: 1px solid rgba(15, 23, 42, 0.07);
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
}
.ca-tile-metric {
  font-size: 25px;
  font-weight: 900;
  letter-spacing: -0.025em;
  color: var(--ca-ink);
  font-variant-numeric: tabular-nums;
}
.ca-tile-metric.is-empty {
  font-size: 14px;
  font-weight: 650;
  color: #64748b;
}
.ca-mon-del-mini {
  appearance: none;
  border: 1px solid rgba(225, 29, 72, 0.28);
  background: rgba(255, 241, 242, 0.85);
  color: #be123c;
  border-radius: 7px;
  padding: 2px 8px;
  font-family: inherit;
  font-size: 10.4px;
  font-weight: 750;
  cursor: pointer;
  transition: background-color 0.12s ease, transform 0.12s ease;
}
.ca-mon-del-mini:hover { background: #ffe4e6; transform: translateY(-1px); }
.ca-tile-date {
  font-size: 11px;
  font-weight: 700;
  color: #64748b;
  white-space: nowrap;
}

.ca-subpanel {
  margin-top: 4px;
  animation: caFadeIn 0.2s ease both;
}
.ca-subpanel[hidden] { display: none !important; }
@keyframes caFadeIn {
  from { opacity: 0; transform: translateY(6px); }
  to { opacity: 1; transform: translateY(0); }
}

/* Unified Company Monitoring Dashboard */
.ca-monitor-panel {
  margin-top: 14px;
}
.ca-monitor-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 14px;
}
.ca-monitor-head h3 {
  margin: 0;
  font-size: 16.5px;
  font-weight: 850;
  color: #0f172a;
}
.ca-monitor-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
}
.ca-mon-card {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 12px;
  padding: 16px 18px;
  border-radius: 17px;
  background: #ffffff;
  border: 1.5px solid var(--border);
  box-shadow: 0 10px 24px -18px rgba(15, 23, 42, 0.25);
}
.ca-mon-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.ca-mon-id {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}
.ca-mon-name {
  font-size: 15px;
  font-weight: 850;
  color: #0f172a;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.ca-mon-cols {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.ca-mon-box {
  padding: 10px 12px;
  border-radius: 12px;
  background: #f8fafd;
  border: 1px solid rgba(15, 23, 42, 0.08);
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.ca-mon-box.is-qual { border-color: rgba(219, 39, 119, 0.22); background: #fdf7fa; }
.ca-mon-box.is-dcf { border-color: rgba(8, 145, 178, 0.22); background: #f4fbfd; }
.ca-mon-box-lbl {
  font-size: 10.2px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: #64748b;
  display: flex;
  justify-content: space-between;
  gap: 6px;
}
.ca-mon-box-val {
  font-size: 15.5px;
  font-weight: 850;
  color: #0f172a;
}
.ca-mon-box-meta {
  font-size: 11px;
  font-weight: 650;
  color: #475569;
  line-height: 1.35;
}
.ca-mon-foot {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px solid rgba(15, 23, 42, 0.06);
}
.ca-mon-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 7px;
}
.ca-mon-btn {
  appearance: none;
  border: none;
  border-radius: 9px;
  padding: 6px 12px;
  font-family: inherit;
  font-size: 11.6px;
  font-weight: 750;
  cursor: pointer;
  transition: filter 0.13s ease, transform 0.13s ease;
}
.ca-mon-btn:hover { filter: brightness(1.06); transform: translateY(-1px); }
.ca-mon-btn.is-qual { background: linear-gradient(135deg, #db2777, #7c3aed); color: #ffffff; }
.ca-mon-btn.is-dcf { background: linear-gradient(135deg, #0891b2, #4f46e5); color: #ffffff; }
.ca-mon-btn.is-del { background: #fff1f2; color: #be123c; border: 1px solid #fecdd3; }

@media (max-width: 980px) {
  .ca-split-tiles,
  .ca-monitor-grid { grid-template-columns: 1fr; }
}
@media (max-width: 640px) {
  .ca-mon-cols { grid-template-columns: 1fr; }
  .ca-split-tiles.is-compact .ca-split-tile { flex-direction: column; align-items: flex-start; }
}
"""


def build_company_analysis_panel(
    qual_subpanel_html: str,
    dcf_subpanel_html: str,
    *,
    language: str = "en",
) -> str:
    """Render the unified Company Analysis ('Analiza spółek') tab panel."""
    lang = normalize_language(language)
    is_pl = lang == "pl"

    # Always show clean company chips with Editorial warm styling and model-aware mini badges
    badge = "Analiza spółek" if is_pl else "Company Analysis"
    search_ph = (
        "Wyszukaj dowolną spółkę (nazwa lub ticker, np. Micron, Orlen, NVDA, ASML)…"
        if is_pl
        else "Search any company worldwide (name or ticker, e.g. Micron, Orlen, NVDA, ASML)…"
    )
    add_lbl = "+ Dodaj" if is_pl else "+ Add"
    monitor_lbl = "Monitoring i zapisane" if is_pl else "Saved & Monitor"

    t_qual_title = "Analiza miękka" if is_pl else "Soft Analysis"
    t_dcf_title = "Intrinsic Value (DCF)"

    return (
        '<section class="tab-panel" id="analysis" role="tabpanel">'
        '<div class="panel-block ca-shell-panel" id="ca-studio-panel">'
        # Topbar: Badge | Universal Search | Monitoring toggle
        '<div class="ca-topbar">'
        '<div class="ca-topbar-left">'
        f'<span class="ca-badge">{html_lib.escape(badge)}</span>'
        "</div>"
        '<div class="ca-search-wrap" id="ca-search-wrap">'
        '<div class="ca-search-field">'
        '<svg class="ca-search-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>'
        f'<input type="text" id="ca-search-input" class="ca-search-input" '
        f'autocomplete="off" spellcheck="false" placeholder="{html_lib.escape(search_ph)}">'
        "</div>"
        f'<button type="button" id="ca-add-btn" class="ca-add-btn">{html_lib.escape(add_lbl)}</button>'
        '<div id="ca-search-dropdown" class="ca-search-dropdown" hidden role="listbox"></div>'
        "</div>"
        '<button type="button" id="ca-monitor-btn" class="ca-monitor-btn">'
        f"<span>{html_lib.escape(monitor_lbl)}</span>"
        '<span class="ca-monitor-count" id="ca-monitor-count">0</span>'
        "</button>"
        "</div>"
        '<div class="dcf-status-bar" id="ca-status-bar"></div>'
        # Unified Persistent Company Strip (Portfolio + Searched/Saved Watchlist)
        '<div class="co-picker-bar">'
        '<div class="co-picker-chips" id="ca-company-strip"></div>'
        "</div>"
        # Centered Active Company Banner (Clean: Logo + Name + Ticker + Meta only)
        '<div class="co-active-banner" id="ca-company-banner"></div>'
        # Two Interactive Split Tiles: Soft Analysis | Intrinsic Value (DCF) — Result Only!
        '<div class="ca-split-tiles" id="ca-split-tiles">'
        '<button type="button" class="ca-split-tile is-qual" id="ca-tile-qual" data-ca-mode="qual">'
        '<div class="ca-tile-top">'
        '<span class="ca-tile-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<path d="M9 11l3 3L22 4"/><path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/></svg></span>'
        f'<span class="ca-tile-title">{html_lib.escape(t_qual_title)}</span>'
        "</div>"
        '<div class="ca-tile-foot">'
        '<span class="ca-tile-metric" id="ca-tile-qual-metric">—</span>'
        "</div>"
        "</button>"
        '<button type="button" class="ca-split-tile is-dcf" id="ca-tile-dcf" data-ca-mode="dcf">'
        '<div class="ca-tile-top">'
        '<span class="ca-tile-icon"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" '
        'stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<path d="M6 3h12l4 6-10 13L2 9z"/><path d="M11 3 8 9l4 13 4-13-3-6"/><path d="M2 9h20"/></svg></span>'
        f'<span class="ca-tile-title" id="ca-tile-dcf-title">{html_lib.escape(t_dcf_title)}</span>'
        "</div>"
        '<div class="ca-tile-foot">'
        '<span class="ca-tile-metric" id="ca-tile-dcf-metric">—</span>'
        "</div>"
        "</button>"
        "</div>"
        # Unified Saved & Monitoring Dashboard (hidden until toggled)
        '<div id="ca-monitor-view" class="ca-monitor-panel" hidden></div>'
        "</div>"
        # Embedded Sub-Modules (Soft Analysis & Intrinsic Value DCF)
        f"{qual_subpanel_html}"
        f"{dcf_subpanel_html}"
        "</section>"
    )


COMPANY_ANALYSIS_SCRIPT = r"""
    // Unified Company Analysis ('Analiza spółek') Coordinator: Global Search, 2 Split Tiles & Monitoring
    (function initCompanyAnalysisHub() {
      const shell = document.getElementById('ca-studio-panel');
      if (!shell) return;

      const isPl = REPORT_LANG === 'pl';
      const searchInp = document.getElementById('ca-search-input');
      const searchDrop = document.getElementById('ca-search-dropdown');
      const searchWrap = document.getElementById('ca-search-wrap');
      const addBtn = document.getElementById('ca-add-btn');
      const monitorBtn = document.getElementById('ca-monitor-btn');
      const monitorCountEl = document.getElementById('ca-monitor-count');
      const statusBar = document.getElementById('ca-status-bar');
      const stripEl = document.getElementById('ca-company-strip');
      const bannerEl = document.getElementById('ca-company-banner');
      const tilesWrap = document.getElementById('ca-split-tiles');
      const tileQual = document.getElementById('ca-tile-qual');
      const tileDcf = document.getElementById('ca-tile-dcf');
      const tileQualMetric = document.getElementById('ca-tile-qual-metric');
      const tileQualDate = document.getElementById('ca-tile-qual-date');
      const tileDcfTitle = document.getElementById('ca-tile-dcf-title');
      const tileDcfMetric = document.getElementById('ca-tile-dcf-metric');
      const tileDcfDate = document.getElementById('ca-tile-dcf-date');
      const monitorView = document.getElementById('ca-monitor-view');
      const qualSub = document.getElementById('qual');
      const dcfSub = document.getElementById('dcf');

      // Built-in offline suggestion pool for instant search in demo/offline mode
      const DEMO_SUGGESTIONS = [
        { symbol: 'MU', name: 'Micron Technology, Inc.', exchange: 'NASDAQ', sector: 'Technology', domain: 'micron.com' },
        { symbol: 'NVDA', name: 'NVIDIA Corporation', exchange: 'NASDAQ', sector: 'Technology', domain: 'nvidia.com' },
        { symbol: 'AAPL', name: 'Apple Inc.', exchange: 'NASDAQ', sector: 'Technology', domain: 'apple.com' },
        { symbol: 'MSFT', name: 'Microsoft Corporation', exchange: 'NASDAQ', sector: 'Technology', domain: 'microsoft.com' },
        { symbol: 'GOOGL', name: 'Alphabet Inc.', exchange: 'NASDAQ', sector: 'Communication Services', domain: 'abc.xyz' },
        { symbol: 'AMZN', name: 'Amazon.com, Inc.', exchange: 'NASDAQ', sector: 'Consumer Cyclical', domain: 'amazon.com' },
        { symbol: 'ASML.AS', name: 'ASML Holding N.V.', exchange: 'Euronext AMS', sector: 'Technology', domain: 'asml.com' },
        { symbol: 'PKN.WA', name: 'ORLEN S.A.', exchange: 'GPW Warsaw', sector: 'Energy', domain: 'orlen.pl' },
        { symbol: 'XTB.WA', name: 'XTB S.A.', exchange: 'GPW Warsaw', sector: 'Financial Services', domain: 'xtb.com' },
        { symbol: 'CDR.WA', name: 'CD PROJEKT S.A.', exchange: 'GPW Warsaw', sector: 'Communication Services', domain: 'cdprojekt.com' },
        { symbol: 'DNP.WA', name: 'Dino Polska S.A.', exchange: 'GPW Warsaw', sector: 'Consumer Defensive', domain: 'grupadino.pl' },
        { symbol: 'RACE', name: 'Ferrari N.V.', exchange: 'NYSE', sector: 'Consumer Cyclical', domain: 'ferrari.com' }
      ];

      // Build unified symbol list from BOTH QUAL_DATA and DCF_DATA
      const companyMeta = new Map();
      const orderedSymbols = [];

      function ensureCompanyMeta(sym, patch) {
        const key = String(sym || '').trim().toUpperCase();
        if (!key) return null;
        if (!companyMeta.has(key)) {
          orderedSymbols.push(key);
          companyMeta.set(key, { symbol: key, company_name: key, domain: '', sector: '', currency: 'USD', price: null, is_custom: false });
        }
        const cur = companyMeta.get(key);
        if (patch && typeof patch === 'object') {
          if (patch.company_name && (cur.company_name === key || patch.company_name !== key)) cur.company_name = patch.company_name;
          if (patch.domain) cur.domain = patch.domain;
          if (patch.sector && patch.sector !== 'Unknown') cur.sector = patch.sector;
          if (patch.currency) cur.currency = patch.currency;
          if (patch.price != null && Number(patch.price) > 0) cur.price = Number(patch.price);
          if (patch.is_custom) cur.is_custom = true;
        }
        return cur;
      }

      ((QUAL_DATA && QUAL_DATA.items) || []).forEach(function(it) {
        if (!it || !it.symbol) return;
        const ev = it.evidence || {};
        ensureCompanyMeta(it.symbol, {
          company_name: ev.company_name || (it.evaluation && it.evaluation.company_name) || it.symbol,
          domain: ev.domain || (it.evaluation && it.evaluation.domain) || '',
          sector: ev.sector || '',
          currency: ev.currency || '',
          is_custom: Boolean(it.is_custom)
        });
      });
      ((DCF_DATA && DCF_DATA.items) || []).forEach(function(it) {
        if (!it || !it.symbol) return;
        const inp = it.inputs || {};
        ensureCompanyMeta(it.symbol, {
          company_name: inp.company_name || it.symbol,
          domain: it.domain || '',
          sector: inp.sector || '',
          currency: inp.currency || 'USD',
          price: inp.current_price,
          is_custom: Boolean(it.is_custom)
        });
      });

      let activeSymbol = String(
        (QUAL_DATA && QUAL_DATA.default_symbol) ||
        (DCF_DATA && DCF_DATA.default_symbol) ||
        orderedSymbols[0] ||
        ''
      ).toUpperCase();
      let activeMode = 'none'; // 'none' (2 big tiles) | 'qual' | 'dcf' | 'monitor'
      let searchResults = [];
      let searchHiIdx = -1;
      let searchDebounce = null;
      let searchSeq = 0;

      function setCaStatus(opts) {
        if (!statusBar) return;
        const pills = [];
        if (opts && opts.info) pills.push('<span class="dcf-pill-info">' + escHtml(opts.info) + '</span>');
        if (opts && opts.warning) pills.push('<span class="dcf-pill-warn">' + escHtml(opts.warning) + '</span>');
        if (opts && opts.error) pills.push('<span class="dcf-pill-err">' + escHtml(opts.error) + '</span>');
        statusBar.innerHTML = pills.join('');
      }

      function getQualSummary(sym) {
        return (window.__sptQual && window.__sptQual.getSummary) ? window.__sptQual.getSummary(sym) : null;
      }
      function getDcfSummary(sym) {
        return (window.__sptDcf && window.__sptDcf.getSummary) ? window.__sptDcf.getSummary(sym) : null;
      }

      function renderCompanyStrip() {
        if (!stripEl) return;
        stripEl.innerHTML = orderedSymbols.map(function(sym) {
          const m = companyMeta.get(sym) || { symbol: sym, company_name: sym, domain: '' };
          const qs = getQualSummary(sym);
          const ds = getDcfSummary(sym);
          const isActive = sym === activeSymbol;
          const cleanName = String(m.company_name || sym).trim();
          const showSub = cleanName.toUpperCase() !== sym.toUpperCase() && cleanName.toUpperCase() !== sym.split('.')[0].toUpperCase();
          const badgeBits = [];
          if (qs && qs.saved) badgeBits.push('<span class="co-mini-badge is-qual">' + Number(qs.total).toFixed(1) + '/25</span>');
          if (ds && ds.saved) {
            const valTag = ds.approach === 'equity_only' ? 'EQUITY' : 'DCF';
            badgeBits.push('<span class="co-mini-badge is-dcf">' + valTag + '</span>');
          }
          const badgesHtml = badgeBits.length ? '<span class="co-chip-badges">' + badgeBits.join('') + '</span>' : '';
          return (
            '<button type="button" class="co-chip' + (isActive ? ' active' : '') + '" data-ca-sym="' + escHtml(sym) + '">' +
              buildCompanyLogoHtml(sym, m.domain || '', false) +
              '<span class="co-chip-name">' + escHtml(cleanName) + '</span>' +
              (showSub ? '<span class="co-chip-sym">' + escHtml(sym) + '</span>' : '') +
              badgesHtml +
            '</button>'
          );
        }).join('');
        stripEl.querySelectorAll('[data-ca-sym]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            const sym = btn.getAttribute('data-ca-sym');
            if (sym) selectCompany(sym, false);
          });
        });
      }

      function renderCompanyBanner() {
        if (!bannerEl) return;
        const m = companyMeta.get(activeSymbol) || { symbol: activeSymbol, company_name: activeSymbol, domain: '' };
        const ds = getDcfSummary(activeSymbol);
        const name = String(m.company_name || activeSymbol).trim();
        const showTicker = name.toUpperCase() !== activeSymbol.toUpperCase();
        const metaParts = [];
        if (m.sector && m.sector !== 'Unknown') metaParts.push(m.sector);
        if (m.currency) metaParts.push(m.currency);
        const px = (ds && ds.price != null && ds.price > 0) ? ds.price : m.price;
        if (px != null && px > 0) metaParts.push(fmtNum(px, 2) + ' ' + ((ds && ds.currency) || m.currency || 'USD'));

        bannerEl.innerHTML =
          '<div class="co-active-row">' +
            buildCompanyLogoHtml(activeSymbol, m.domain || '', true) +
            '<span class="co-active-name">' + escHtml(name) + '</span>' +
            (showTicker ? '<span class="co-active-ticker">' + escHtml(activeSymbol) + '</span>' : '') +
          '</div>' +
          (metaParts.length ? '<div class="co-active-meta">' + escHtml(metaParts.join(' · ')) + '</div>' : '');
      }

      function renderSplitTileStats() {
        const qs = getQualSummary(activeSymbol);
        const ds = getDcfSummary(activeSymbol);
        if (tileQualMetric) {
          if (qs && qs.saved) {
            tileQualMetric.textContent = Number(qs.total).toFixed(1) + ' / 25';
            tileQualMetric.classList.remove('is-empty');
          } else {
            tileQualMetric.textContent = isPl ? 'Brak analizy' : 'Not analyzed';
            tileQualMetric.classList.add('is-empty');
          }
        }
        if (tileDcfTitle) {
          if (ds && ds.approach === 'equity_only') {
            tileDcfTitle.textContent = isPl ? 'Wartość wewnętrzna (Equity)' : 'Intrinsic Value (Equity)';
          } else {
            tileDcfTitle.textContent = 'Intrinsic Value (DCF)';
          }
        }
        if (tileDcfMetric) {
          if (ds && ds.saved && ds.iv != null) {
            const up = Number(ds.upsidePct || 0);
            const upTxt = (up >= 0 ? '+' : '') + up.toFixed(1) + '%';
            tileDcfMetric.textContent = fmtNum(ds.iv, 2) + ' ' + (ds.currency || 'USD') + ' (' + upTxt + ')';
            tileDcfMetric.classList.remove('is-empty');
            tileDcfMetric.classList.toggle('is-pos', up >= 0);
            tileDcfMetric.classList.toggle('is-neg', up < 0);
          } else {
            tileDcfMetric.textContent = isPl ? 'Brak wyceny' : 'Not valued';
            tileDcfMetric.classList.add('is-empty');
            tileDcfMetric.classList.remove('is-pos', 'is-neg');
          }
        }
      }

      function collectMonitoredCompanies() {
        const qualArch = (window.__sptQual && window.__sptQual.getArchive) ? window.__sptQual.getArchive() : [];
        const dcfArch = (window.__sptDcf && window.__sptDcf.getArchive) ? window.__sptDcf.getArchive() : [];
        const bySym = new Map();

        function slot(sym, info) {
          const key = String(sym || '').trim().toUpperCase();
          if (!key) return null;
          if (!bySym.has(key)) {
            const meta = companyMeta.get(key) || {};
            bySym.set(key, {
              symbol: key,
              company_name: (info && info.company_name) || meta.company_name || key,
              domain: (info && info.domain) || meta.domain || '',
              currency: (info && info.currency) || meta.currency || 'USD',
              qual_runs: [],
              dcf_runs: [],
              latest_stamp: ''
            });
          }
          const rec = bySym.get(key);
          if (info && info.company_name && rec.company_name === key) rec.company_name = info.company_name;
          if (info && info.domain && !rec.domain) rec.domain = info.domain;
          if (info && info.currency) rec.currency = info.currency;
          return rec;
        }

        qualArch.forEach(function(e) {
          const rec = slot(e.symbol, e);
          if (!rec) return;
          rec.qual_runs.push(e);
          const st = String(e.saved_at || e.updated_at || '');
          if (st > rec.latest_stamp) rec.latest_stamp = st;
        });
        dcfArch.forEach(function(e) {
          const rec = slot(e.symbol, e);
          if (!rec) return;
          rec.dcf_runs.push(e);
          const st = String(e.saved_at || '');
          if (st > rec.latest_stamp) rec.latest_stamp = st;
        });

        const arr = Array.from(bySym.values());
        arr.sort(function(a, b) {
          return String(b.latest_stamp || '').localeCompare(String(a.latest_stamp || ''));
        });
        return arr;
      }

      function updateMonitorCount() {
        if (!monitorCountEl) return;
        const rows = collectMonitoredCompanies();
        monitorCountEl.textContent = String(rows.length);
      }

      function renderMonitorDashboard() {
        updateMonitorCount();
        if (!monitorView) return;
        const rows = collectMonitoredCompanies();
        if (!rows.length) {
          monitorView.innerHTML =
            '<div class="qual-archive-empty">' +
              (isPl
                ? 'Brak jeszcze zapisanych analiz spółek. Wyszukaj dowolną spółkę powyżej i uruchom Analizę miękką lub DCF — wyniki zapiszą się tutaj automatycznie z datą.'
                : 'No saved company analyses yet. Search any company above and run Soft Analysis or DCF — results auto-save here with timestamps.') +
            '</div>';
          return;
        }
        const cardsHtml = rows.map(function(row) {
          const sym = row.symbol;
          const qLatest = row.qual_runs[0] || null;
          const dLatest = row.dcf_runs[0] || null;

          let qualBox = '<div class="ca-mon-box is-qual"><div class="ca-mon-box-lbl"><span>' + (isPl ? 'Analiza miękka' : 'Soft Analysis') + '</span></div><div class="ca-mon-box-val" style="opacity:0.45;">—</div></div>';
          if (qLatest) {
            const tot = (qLatest.totals && qLatest.totals.total != null) ? Number(qLatest.totals.total) : 0;
            const dms = Array.isArray(qLatest.dual_models) ? qLatest.dual_models : [];
            const dmTxt = dms.length
              ? dms.map(function(m) { return (m.label.indexOf('Neon') !== -1 ? 'Neon' : 'Opus') + ': ' + Number(m.total).toFixed(1); }).join(' · ')
              : (qLatest.model || 'manual');
            const qDate = qLatest.saved_at || qLatest.updated_at || '';
            qualBox =
              '<div class="ca-mon-box is-qual">' +
                '<div class="ca-mon-box-lbl"><span>' + (isPl ? 'Analiza miękka' : 'Soft Analysis') + (qDate ? (' · ' + escHtml(qDate.slice(0, 10))) : '') + '</span><button type="button" class="ca-mon-del-mini" data-mon-del-qual="' + escHtml(sym) + '">' + (isPl ? 'Usuń' : 'Delete') + '</button></div>' +
                '<div class="ca-mon-box-val">' + tot.toFixed(1) + ' / 25</div>' +
                '<div class="ca-mon-box-meta">' + escHtml(dmTxt) + '</div>' +
              '</div>';
          }

          let dcfBox = '<div class="ca-mon-box is-dcf"><div class="ca-mon-box-lbl"><span>Intrinsic Value (DCF)</span></div><div class="ca-mon-box-val" style="opacity:0.45;">—</div></div>';
          if (dLatest) {
            const ccy = dLatest.currency || row.currency || 'USD';
            const dDate = dLatest.saved_at || '';
            const isFin = dLatest.valuation_approach === 'equity_only';
            let mainVal = '—';
            let subMeta = '';
            if (dLatest.manual_snapshot && dLatest.manual_snapshot.valuation) {
              const mv = dLatest.manual_snapshot.valuation;
              mainVal = fmtNum(mv.intrinsic_value, 2) + ' ' + ccy;
              subMeta = isFin
                ? ('k_e ' + Number(mv.ke_pct || 0).toFixed(2) + '%')
                : ('WACC ' + Number(mv.wacc_pct || 0).toFixed(2) + '%');
            }
            if (Array.isArray(dLatest.models) && dLatest.models.length) {
              const parts = dLatest.models.map(function(m) {
                const v = m.scenarios && m.scenarios.neutral && m.scenarios.neutral.valuation;
                const shortLbl = (m.label || '').indexOf('Neon') !== -1 ? 'Neon' : 'Opus';
                return shortLbl + ': ' + (v ? fmtNum(v.intrinsic_value, 2) + ' ' + ccy : '—');
              });
              const v0 = dLatest.models[0].scenarios && dLatest.models[0].scenarios.neutral && dLatest.models[0].scenarios.neutral.valuation;
              if (mainVal === '—' && v0) mainVal = fmtNum(v0.intrinsic_value, 2) + ' ' + ccy;
              subMeta = parts.join(' · ');
            }
            dcfBox =
              '<div class="ca-mon-box is-dcf">' +
                '<div class="ca-mon-box-lbl"><span>' + (isFin ? 'Equity' : 'DCF') + (dDate ? (' · ' + escHtml(dDate.slice(0, 10))) : '') + '</span><button type="button" class="ca-mon-del-mini" data-mon-del-dcf="' + escHtml(sym) + '">' + (isPl ? 'Usuń' : 'Delete') + '</button></div>' +
                '<div class="ca-mon-box-val">' + escHtml(mainVal) + '</div>' +
                '<div class="ca-mon-box-meta">' + escHtml(subMeta) + '</div>' +
              '</div>';
          }

          return (
            '<div class="ca-mon-card" data-mon-sym="' + escHtml(sym) + '">' +
              '<div class="ca-mon-head">' +
                '<div class="ca-mon-id">' +
                  buildCompanyLogoHtml(sym, row.domain || '', false) +
                  '<span class="ca-mon-name">' + escHtml(row.company_name) + '</span>' +
                  '<span class="co-chip-sym">' + escHtml(sym) + '</span>' +
                '</div>' +
              '</div>' +
              '<div class="ca-mon-cols">' + qualBox + dcfBox + '</div>' +
              '<div class="ca-mon-foot">' +
                '<div class="ca-mon-actions">' +
                  '<button type="button" class="ca-mon-btn is-qual" data-mon-open-qual="' + escHtml(sym) + '">' + (isPl ? 'Analiza miękka' : 'Soft Analysis') + '</button>' +
                  '<button type="button" class="ca-mon-btn is-dcf" data-mon-open-dcf="' + escHtml(sym) + '">' + ((dLatest && dLatest.valuation_approach === 'equity_only') ? (isPl ? 'Wycena Equity' : 'Open Equity') : (isPl ? 'Wycena DCF' : 'Open DCF')) + '</button>' +
                '</div>' +
                (qLatest && dLatest ? '<button type="button" class="ca-mon-btn is-del" data-mon-del="' + escHtml(sym) + '">' + (isPl ? 'Usuń oba' : 'Delete both') + '</button>' : '') +
              '</div>' +
            '</div>'
          );
        }).join('');

        monitorView.innerHTML =
          '<div class="ca-monitor-head">' +
            '<h3>' + (isPl ? 'Monitorowane i zapisane spółki' : 'Monitored & Saved Companies') + ' (' + rows.length + ')</h3>' +
          '</div>' +
          '<div class="ca-monitor-grid">' + cardsHtml + '</div>';

        monitorView.querySelectorAll('[data-mon-open-qual]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            const sym = btn.getAttribute('data-mon-open-qual');
            if (!sym) return;
            openSavedCompany(sym, 'qual');
          });
        });
        monitorView.querySelectorAll('[data-mon-open-dcf]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            const sym = btn.getAttribute('data-mon-open-dcf');
            if (!sym) return;
            openSavedCompany(sym, 'dcf');
          });
        });
        monitorView.querySelectorAll('[data-mon-del-qual]').forEach(function(btn) {
          btn.addEventListener('click', async function() {
            const sym = btn.getAttribute('data-mon-del-qual');
            if (!sym) return;
            if (!IS_DEMO && window.pywebview && window.pywebview.api && window.pywebview.api.delete_qualitative_score) {
              const res = await window.pywebview.api.delete_qualitative_score(sym, '');
              if (res && res.ok) {
                if (window.__sptQual && window.__sptQual.deleteLocalBySymbol) window.__sptQual.deleteLocalBySymbol(sym);
                if (window.__sptQual && window.__sptQual.setArchive && Array.isArray(res.archive)) window.__sptQual.setArchive(res.archive);
              }
            } else if (window.__sptQual && window.__sptQual.deleteLocalBySymbol) {
              window.__sptQual.deleteLocalBySymbol(sym);
            }
            refreshAllChrome();
          });
        });
        monitorView.querySelectorAll('[data-mon-del-dcf]').forEach(function(btn) {
          btn.addEventListener('click', async function() {
            const sym = btn.getAttribute('data-mon-del-dcf');
            if (!sym) return;
            if (!IS_DEMO && window.pywebview && window.pywebview.api && window.pywebview.api.delete_dcf_analysis) {
              const res = await window.pywebview.api.delete_dcf_analysis(sym, '');
              if (res && res.ok) {
                if (window.__sptDcf && window.__sptDcf.deleteLocalBySymbol) window.__sptDcf.deleteLocalBySymbol(sym);
                if (window.__sptDcf && window.__sptDcf.setArchive && Array.isArray(res.archive)) window.__sptDcf.setArchive(res.archive);
              }
            } else if (window.__sptDcf && window.__sptDcf.deleteLocalBySymbol) {
              window.__sptDcf.deleteLocalBySymbol(sym);
            }
            refreshAllChrome();
          });
        });
        monitorView.querySelectorAll('[data-mon-del]').forEach(function(btn) {
          btn.addEventListener('click', async function() {
            const sym = btn.getAttribute('data-mon-del');
            if (!sym) return;
            if (!IS_DEMO && window.pywebview && window.pywebview.api && window.pywebview.api.remove_monitored_company) {
              const res = await window.pywebview.api.remove_monitored_company(sym);
              if (res && res.ok) {
                if (window.__sptQual && window.__sptQual.deleteLocalBySymbol) window.__sptQual.deleteLocalBySymbol(sym);
                if (window.__sptDcf && window.__sptDcf.deleteLocalBySymbol) window.__sptDcf.deleteLocalBySymbol(sym);
                if (window.__sptQual && window.__sptQual.setArchive && Array.isArray(res.qual_archive)) window.__sptQual.setArchive(res.qual_archive);
                if (window.__sptDcf && window.__sptDcf.setArchive && Array.isArray(res.dcf_archive)) window.__sptDcf.setArchive(res.dcf_archive);
              }
            } else {
              if (window.__sptQual && window.__sptQual.deleteLocalBySymbol) window.__sptQual.deleteLocalBySymbol(sym);
              if (window.__sptDcf && window.__sptDcf.deleteLocalBySymbol) window.__sptDcf.deleteLocalBySymbol(sym);
            }
            refreshAllChrome();
          });
        });
      }

      function setMode(mode) {
        activeMode = mode;
        const isMonitor = mode === 'monitor';
        const isCompact = mode === 'qual' || mode === 'dcf';
        if (bannerEl) bannerEl.hidden = isMonitor;
        if (tilesWrap) {
          tilesWrap.hidden = isMonitor;
          tilesWrap.classList.toggle('is-compact', isCompact);
        }
        if (tileQual) tileQual.classList.toggle('active', mode === 'qual');
        if (tileDcf) tileDcf.classList.toggle('active', mode === 'dcf');
        if (monitorBtn) monitorBtn.classList.toggle('active', isMonitor);
        if (monitorView) {
          monitorView.hidden = !isMonitor;
          if (isMonitor) renderMonitorDashboard();
        }
        if (qualSub) qualSub.hidden = mode !== 'qual';
        if (dcfSub) dcfSub.hidden = mode !== 'dcf';
        if (mode === 'qual' && window.__sptQual && window.__sptQual.selectCompany) {
          window.__sptQual.selectCompany(activeSymbol);
        } else if (mode === 'dcf' && window.__sptDcf && window.__sptDcf.selectCompany) {
          window.__sptDcf.selectCompany(activeSymbol);
        }
      }

      function refreshAllChrome() {
        renderCompanyStrip();
        renderCompanyBanner();
        renderSplitTileStats();
        updateMonitorCount();
        if (activeMode === 'monitor') renderMonitorDashboard();
      }

      function selectCompany(sym, keepMode) {
        const clean = String(sym || '').trim().toUpperCase();
        if (!clean) return;
        activeSymbol = clean;
        if (window.__sptQual && window.__sptQual.selectCompany) window.__sptQual.selectCompany(clean);
        if (window.__sptDcf && window.__sptDcf.selectCompany) window.__sptDcf.selectCompany(clean);
        if (activeMode === 'monitor' && !keepMode) setMode('none');
        refreshAllChrome();
      }

      function openSavedCompany(sym, targetMode) {
        const clean = String(sym || '').trim().toUpperCase();
        if (!clean) return;
        if (!companyMeta.has(clean) && !IS_DEMO) {
          addOrLoadCompany(clean, false).then(function() {
            setMode(targetMode);
            refreshAllChrome();
          });
          return;
        }
        activeSymbol = clean;
        setMode(targetMode);
        refreshAllChrome();
      }

      async function addOrLoadCompany(rawSymbol, forceRefresh) {
        const sym = String(rawSymbol || '').trim().toUpperCase();
        if (!sym) return;
        closeDropdown();
        if (IS_DEMO) {
          if (companyMeta.has(sym)) {
            selectCompany(sym, false);
            if (searchInp) searchInp.value = '';
            setCaStatus({});
            return;
          }
          // Try matching by prefix in demo catalog (e.g. "KO" -> "KO.US", "AAPL" -> "AAPL.US")
          const prefixMatch = orderedSymbols.find(function(s) { return s.split('.')[0] === sym.split('.')[0]; });
          if (prefixMatch) {
            selectCompany(prefixMatch, false);
            if (searchInp) searchInp.value = '';
            setCaStatus({});
            return;
          }
          setCaStatus({
            warning: isPl
              ? 'Wyszukiwanie dowolnych spółek na żywo działa w aplikacji desktopowej (tryb offline demo zawiera spółki przykładowe).'
              : 'Adding custom companies worldwide requires the Desktop app (offline demo includes sample holdings).'
          });
          return;
        }
        if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.add_company_ticker) {
          setCaStatus({ warning: isPl ? 'Pobieranie danych wymaga aplikacji desktopowej.' : 'Live company lookup requires the Desktop app.' });
          return;
        }
        if (addBtn) { addBtn.disabled = true; addBtn.textContent = '…'; }
        setCaStatus({ info: (isPl ? 'Pobieranie danych finansowych i logo dla ' : 'Fetching financials & logo for ') + sym + '…' });
        try {
          const res = await window.pywebview.api.add_company_ticker(sym, Boolean(forceRefresh));
          if (!res || !res.ok) throw new Error((res && (res.error || res.dcf_error || res.qual_error)) || 'Lookup failed.');
          const ev = res.evidence || {};
          const dcfObj = res.dcf || null;
          const dcfIn = (dcfObj && dcfObj.inputs) || {};
          ensureCompanyMeta(sym, {
            company_name: ev.company_name || dcfIn.company_name || sym,
            domain: ev.domain || (dcfObj && dcfObj.domain) || '',
            sector: ev.sector || dcfIn.sector || '',
            currency: dcfIn.currency || ev.currency || 'USD',
            price: dcfIn.current_price,
            is_custom: true
          });
          if (ev && window.__sptQual && window.__sptQual.registerCompany) {
            window.__sptQual.registerCompany(sym, ev, res.saved_qual || null);
          }
          if (dcfObj && window.__sptDcf && window.__sptDcf.registerCompany) {
            window.__sptDcf.registerCompany(sym, dcfObj, res.saved_dcf || null);
          }
          if (searchInp) searchInp.value = '';
          selectCompany(sym, true);
          setCaStatus({ info: (isPl ? 'Załadowano i dodano do monitorowania: ' : 'Loaded & added to monitor: ') + sym });
        } catch (err) {
          setCaStatus({ error: err && err.message ? err.message : String(err) });
        } finally {
          if (addBtn) { addBtn.disabled = false; addBtn.textContent = isPl ? '+ Dodaj' : '+ Add'; }
        }
      }

      // Live Autocomplete Search Dropdown
      function closeDropdown() {
        if (searchDrop) searchDrop.hidden = true;
        searchHiIdx = -1;
      }

      function renderDropdown(items, loading) {
        if (!searchDrop) return;
        if (loading) {
          searchDrop.innerHTML = '<div class="ca-search-empty">' + (isPl ? 'Szukam spółek…' : 'Searching companies…') + '</div>';
          searchDrop.hidden = false;
          return;
        }
        searchResults = Array.isArray(items) ? items : [];
        searchHiIdx = searchResults.length ? 0 : -1;
        if (!searchResults.length) {
          searchDrop.innerHTML = '<div class="ca-search-empty">' + (isPl ? 'Brak wyników — wpisz dokładny ticker i kliknij + Dodaj.' : 'No matches — type an exact ticker and click + Add.') + '</div>';
          searchDrop.hidden = false;
          return;
        }
        searchDrop.innerHTML = searchResults.map(function(it, idx) {
          const sub = [it.sector, it.industry].filter(Boolean).join(' · ');
          return (
            '<button type="button" class="ca-search-item' + (idx === searchHiIdx ? ' is-hi' : '') + '" data-sr-idx="' + idx + '" role="option">' +
              '<div class="ca-search-item-left">' +
                buildCompanyLogoHtml(it.symbol, it.domain || '', false) +
                '<div class="ca-search-item-text">' +
                  '<span class="ca-search-item-name">' + escHtml(it.name || it.symbol) + '</span>' +
                  (sub ? '<span class="ca-search-item-sub">' + escHtml(sub) + '</span>' : '') +
                '</div>' +
              '</div>' +
              '<div class="ca-search-item-right">' +
                (it.exchange ? '<span class="ca-exch-pill">' + escHtml(it.exchange) + '</span>' : '') +
                '<span class="co-chip-sym">' + escHtml(it.symbol) + '</span>' +
              '</div>' +
            '</button>'
          );
        }).join('');
        searchDrop.hidden = false;
        searchDrop.querySelectorAll('[data-sr-idx]').forEach(function(btn) {
          btn.addEventListener('mousedown', function(e) {
            e.preventDefault();
            const item = searchResults[Number(btn.getAttribute('data-sr-idx'))];
            if (item && item.symbol) addOrLoadCompany(item.symbol, false);
          });
        });
      }

      function runLocalSearch(q) {
        const ql = q.toLowerCase();
        const hits = [];
        const seen = new Set();
        orderedSymbols.forEach(function(sym) {
          const m = companyMeta.get(sym) || {};
          const nm = String(m.company_name || sym);
          if (sym.toLowerCase().indexOf(ql) !== -1 || nm.toLowerCase().indexOf(ql) !== -1) {
            seen.add(sym);
            hits.push({ symbol: sym, name: nm, exchange: isPl ? 'Zapisane / Portfel' : 'Saved / Portfolio', sector: m.sector || '', domain: m.domain || '' });
          }
        });
        DEMO_SUGGESTIONS.forEach(function(s) {
          if (seen.has(s.symbol)) return;
          if (s.symbol.toLowerCase().indexOf(ql) !== -1 || s.name.toLowerCase().indexOf(ql) !== -1) {
            seen.add(s.symbol);
            hits.push(s);
          }
        });
        return hits.slice(0, 8);
      }

      function scheduleSearch(q) {
        clearTimeout(searchDebounce);
        const clean = String(q || '').trim();
        if (!clean) {
          closeDropdown();
          return;
        }
        if (IS_DEMO || !(window.pywebview && window.pywebview.api && window.pywebview.api.search_companies)) {
          renderDropdown(runLocalSearch(clean), false);
          return;
        }
        const mySeq = ++searchSeq;
        renderDropdown([], true);
        searchDebounce = setTimeout(async function() {
          try {
            const res = await window.pywebview.api.search_companies(clean, 8);
            if (mySeq !== searchSeq) return;
            const list = (res && res.ok && Array.isArray(res.results)) ? res.results : [];
            renderDropdown(list.length ? list : runLocalSearch(clean), false);
          } catch (e) {
            if (mySeq === searchSeq) renderDropdown(runLocalSearch(clean), false);
          }
        }, 230);
      }

      if (searchInp) {
        searchInp.addEventListener('input', function() { scheduleSearch(searchInp.value); });
        searchInp.addEventListener('focus', function() {
          if (searchInp.value.trim()) scheduleSearch(searchInp.value);
        });
        searchInp.addEventListener('keydown', function(e) {
          if (e.key === 'Escape') { closeDropdown(); return; }
          if (e.key === 'ArrowDown' && searchResults.length) {
            e.preventDefault();
            searchHiIdx = (searchHiIdx + 1) % searchResults.length;
            searchDrop.querySelectorAll('.ca-search-item').forEach(function(el, i) { el.classList.toggle('is-hi', i === searchHiIdx); });
          } else if (e.key === 'ArrowUp' && searchResults.length) {
            e.preventDefault();
            searchHiIdx = (searchHiIdx - 1 + searchResults.length) % searchResults.length;
            searchDrop.querySelectorAll('.ca-search-item').forEach(function(el, i) { el.classList.toggle('is-hi', i === searchHiIdx); });
          } else if (e.key === 'Enter') {
            e.preventDefault();
            if (!searchDrop.hidden && searchHiIdx >= 0 && searchResults[searchHiIdx]) {
              addOrLoadCompany(searchResults[searchHiIdx].symbol, false);
            } else if (searchInp.value.trim()) {
              addOrLoadCompany(searchInp.value.trim(), false);
            }
          }
        });
      }
      if (addBtn) {
        addBtn.addEventListener('click', function() {
          if (searchInp && searchInp.value.trim()) {
            const chosen = (!searchDrop.hidden && searchHiIdx >= 0 && searchResults[searchHiIdx])
              ? searchResults[searchHiIdx].symbol
              : searchInp.value.trim();
            addOrLoadCompany(chosen, false);
          }
        });
      }
      document.addEventListener('click', function(e) {
        if (searchWrap && !searchWrap.contains(e.target)) closeDropdown();
      });

      if (tileQual) {
        tileQual.addEventListener('click', function() {
          setMode('qual');
        });
      }
      if (tileDcf) {
        tileDcf.addEventListener('click', function() {
          setMode('dcf');
        });
      }
      if (monitorBtn) {
        monitorBtn.addEventListener('click', function() {
          setMode(activeMode === 'monitor' ? 'none' : 'monitor');
        });
      }

      // Cross-module hooks called by Soft Analysis & DCF whenever scores/valuations update
      window.__sptNotifyCompanyAnalysisChanged = function(metaPatch) {
        if (metaPatch && metaPatch.symbol) ensureCompanyMeta(metaPatch.symbol, metaPatch);
        refreshAllChrome();
      };
      window.__sptCompanyAnalysis = {
        setMode: setMode,
        selectCompany: selectCompany,
        openSavedCompany: openSavedCompany,
        refresh: refreshAllChrome
      };

      // Initial render (starts cleanly on the 2-tile split!)
      setMode('none');
      refreshAllChrome();
    })();
"""
