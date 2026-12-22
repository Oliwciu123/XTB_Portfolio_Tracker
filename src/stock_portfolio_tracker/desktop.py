"""Desktop window: choose an account history ZIP (currently XTB) and show the interactive report.

Windows (portable): build once with ``build_windows.bat``, then double-click
``StockPortfolioTracker.exe`` in the copied folder.
Development: ``python -m stock_portfolio_tracker.desktop``.
The report opens in the application window, not in a browser. Live quotes
are always fetched.
"""

from __future__ import annotations

import argparse
import html as html_lib
import json
import re
import sys
import threading
import uuid
from pathlib import Path

from stock_portfolio_tracker.i18n import (
    clear_last_zip,
    get_valid_last_zip,
    i18n_bundle,
    load_ui_prefs,
    normalize_language,
    normalize_theme,
    record_last_zip,
    save_ui_prefs,
)
from stock_portfolio_tracker.paths import (
    app_writable_root,
    asset_path,
    ensure_app_cwd,
    is_frozen,
    resource_root,
)
from stock_portfolio_tracker.session import report_from_zip_path
from stock_portfolio_tracker.zip_import import ZipImportError

# Warm Cream, Champagne Sand & Espresso Ink palette matching the report UI
BG = "#F5EFE4"
SURFACE = "#ECE3D2"
CARD = "#FAF6EE"
CARD_HOVER = "#EFE4D0"
BORDER = "#E2D8C6"
FG = "#1B1F24"
MUTED = "#6B6153"
ACCENT = "#A6824B"
ACCENT_SOFT = "#D6BE96"
ACCENT_ACTIVE = "#8B6A37"
ACCENT_HOVER = "#2F7D57"
DROP_BG = "#FAF6EE"
DROP_BORDER = "#D0C2A8"
DROP_HOVER_BG = "#EFE4D0"
DROP_HOVER_BORDER = "#A6824B"

_BRACED_PATH = re.compile(r"\{([^{}]+)\}")
_QUOTED_OR_TOKEN = re.compile(r'"[^"]+"|\S+')


def parse_dropped_paths(data: str) -> list[str]:
    """File paths from a Windows or Linux drag-and-drop payload."""
    text = str(data or "").strip()
    if not text:
        return []
    braced = [match.strip().strip('"') for match in _BRACED_PATH.findall(text)]
    if braced:
        candidates = braced
    else:
        candidates = [match.strip().strip('"') for match in _QUOTED_OR_TOKEN.findall(text)]
    return [path for path in candidates if path.lower().endswith(".zip")]


def apply_window_icon(root) -> None:
    """Title-bar icon. Windows uses the .ico; other systems use the PNG."""
    ico = asset_path("assets", "app.ico")
    png = asset_path("assets", "app.png")
    if sys.platform == "win32" and ico.is_file():
        try:
            root.iconbitmap(default=str(ico))
            return
        except Exception:
            pass
    if not png.is_file():
        return
    try:
        import tkinter as tk

        image = tk.PhotoImage(file=str(png))
        root.iconphoto(True, image)
        root._xtb_icon = image  # keep a reference; Tk drops the image otherwise
    except Exception:
        return


def _prepare_webview():
    """Let pywebview select the native backend for the current platform."""
    import webview

    return webview, None


_DESKTOP_START_HTML = """<!DOCTYPE html>
<html lang="__INIT_LANG__" data-theme="__INIT_THEME__">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Stock Portfolio Tracker</title>
<style>
  :root {
    --st-bg: #F5EFE4;
    --st-fg: #1B1F24;
    --st-muted: #6B6153;
    --st-card: #FAF6EE;
    --st-card-hover: #EFE4D0;
    --st-card-border: #E2D8C6;
    --st-dash: rgba(166, 130, 75, 0.45);
    --st-chip-bg: #FAF6EE;
    --st-chip-border: #E2D8C6;
    --st-icon-bg: #ECE3D2;
    --st-ctrl-bg: #FAF6EE;
    --st-dot: rgba(166, 130, 75, 0.16);
    --st-recent-bg: #FAF6EE;
    --st-accent: #A6824B;
    --st-gold: #C6A470;
  }
  html[data-theme="dark"] {
    --st-bg: #171411;
    --st-fg: #F4EDE1;
    --st-muted: #B3A795;
    --st-card: #26211B;
    --st-card-hover: #2E271F;
    --st-card-border: #3B342A;
    --st-dash: rgba(212, 178, 122, 0.44);
    --st-chip-bg: #201C17;
    --st-chip-border: #3B342A;
    --st-icon-bg: #201C17;
    --st-ctrl-bg: #26211B;
    --st-dot: rgba(212, 178, 122, 0.13);
    --st-recent-bg: #26211B;
    --st-accent: #D4B27A;
    --st-gold: #DFC086;
  }
  * { box-sizing: border-box; }
  html, body {
    margin: 0;
    padding: 0;
    width: 100%;
    height: 100%;
    overflow: hidden;
    background: var(--st-bg);
    color: var(--st-fg);
    font-family: 'Inter', 'Segoe UI Variable', 'Segoe UI', -apple-system, BlinkMacSystemFont, sans-serif;
    -webkit-font-smoothing: antialiased;
    user-select: none;
    transition: background-color 0.2s ease, color 0.2s ease;
  }

  /* Restrained Editorial Paper Ambient Stage */
  .bg-stage {
    position: fixed;
    inset: 0;
    z-index: 0;
    overflow: hidden;
    pointer-events: none;
    background:
      radial-gradient(circle 540px at 14% 12%, rgba(212, 178, 122, 0.18) 0%, transparent 72%),
      radial-gradient(circle 520px at 88% 18%, rgba(212, 135, 76, 0.10) 0%, transparent 72%),
      var(--st-bg);
  }
  html[data-theme="dark"] .bg-stage {
    background:
      radial-gradient(circle 540px at 14% 12%, rgba(212, 178, 122, 0.08) 0%, transparent 72%),
      radial-gradient(circle 520px at 88% 18%, rgba(212, 135, 76, 0.06) 0%, transparent 72%),
      #171411;
  }
  .bg-grid {
    position: absolute;
    inset: 0;
    background-image: radial-gradient(var(--st-dot) 1px, transparent 1px);
    background-size: 28px 28px;
  }

  /* Pure translate3d drifting marquee lanes (zero backdrop-filter cost) */
  .bg-marquee-layer {
    position: absolute;
    inset: 0;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    padding: 96px 0 30px;
    pointer-events: none;
  }
  .marquee-lane {
    display: flex;
    width: max-content;
    gap: 14px;
    will-change: transform;
  }
  .marquee-lane.is-top { animation: marqueeLeft 42s linear infinite; opacity: 0.82; }
  .marquee-lane.is-bot { animation: marqueeRight 38s linear infinite; opacity: 0.85; }
  @keyframes marqueeLeft {
    from { transform: translate3d(0, 0, 0); }
    to { transform: translate3d(-50%, 0, 0); }
  }
  @keyframes marqueeRight {
    from { transform: translate3d(-50%, 0, 0); }
    to { transform: translate3d(0, 0, 0); }
  }
  .float-chip {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 7px 16px;
    border-radius: 999px;
    font-size: 12px;
    font-weight: 700;
    background: var(--st-chip-bg);
    border: 1px solid var(--st-chip-border);
    box-shadow: 0 4px 12px -8px rgba(15, 23, 42, 0.14);
    white-space: nowrap;
  }
  .float-chip::before {
    content: "";
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: currentColor;
  }
  .fc-indigo { color: #1D2631; }
  .fc-emerald { color: #2F7D57; }
  .fc-rose { color: #C25648; }
  .fc-violet { color: #526477; }
  .fc-sky { color: #3A6B5C; }
  .fc-amber { color: #A6824B; }
  .fc-pink { color: #D4874C; }
  html[data-theme="dark"] .fc-indigo { color: #E5CFA8; }
  html[data-theme="dark"] .fc-emerald { color: #6EC494; }
  html[data-theme="dark"] .fc-rose { color: #E07B6D; }
  html[data-theme="dark"] .fc-violet { color: #8FA5BC; }
  html[data-theme="dark"] .fc-sky { color: #7EB5A2; }
  html[data-theme="dark"] .fc-amber { color: #D4B27A; }
  html[data-theme="dark"] .fc-pink { color: #E0965C; }

  /* Sleek Frameless Custom Window Bar */
  .win-chrome-bar {
    position: fixed;
    top: 0;
    left: 0;
    right: 0;
    height: 36px;
    z-index: 999;
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 0 8px 0 14px;
    background: transparent;
    user-select: none;
  }
  .win-chrome-drag {
    flex: 1 1 auto;
    height: 100%;
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 11.5px;
    font-weight: 700;
    letter-spacing: -0.01em;
    color: var(--st-muted);
    cursor: default;
  }
  .win-chrome-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--st-accent);
    flex-shrink: 0;
  }
  .win-chrome-controls {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    flex-shrink: 0;
  }
  .win-ctrl-btn {
    appearance: none;
    border: none;
    background: transparent;
    color: var(--st-muted);
    width: 30px;
    height: 26px;
    border-radius: 7px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    cursor: pointer;
    transition: background-color 0.13s ease, color 0.13s ease;
  }
  .win-ctrl-btn:hover { background: rgba(100, 116, 139, 0.16); color: var(--st-fg); }
  .win-ctrl-btn.is-close:hover { background: #e11d48; color: #ffffff; }

  /* Top-right Language & Theme Controls */
  .start-topbar {
    position: fixed;
    top: 46px;
    right: 22px;
    z-index: 5;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .start-seg {
    display: inline-flex;
    align-items: center;
    background: var(--st-ctrl-bg);
    border: 1px solid var(--st-card-border);
    border-radius: 11px;
    padding: 3px;
    gap: 2px;
    box-shadow: 0 4px 14px -8px rgba(15, 23, 42, 0.18);
  }
  .start-seg-btn {
    appearance: none;
    border: none;
    background: transparent;
    color: var(--st-muted);
    font-family: inherit;
    font-size: 12px;
    font-weight: 750;
    padding: 5px 11px;
    border-radius: 8px;
    cursor: pointer;
    transition: background-color 0.15s ease, color 0.15s ease;
  }
  .start-seg-btn:hover { color: var(--st-fg); }
  .start-seg-btn.active {
    background: var(--st-fg);
    color: var(--st-card);
  }
  html[data-theme="dark"] .start-seg-btn.active {
    background: var(--st-accent);
    color: #171411;
  }
  .start-theme-btn {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: var(--st-ctrl-bg);
    border: 1px solid var(--st-card-border);
    color: var(--st-fg);
    border-radius: 11px;
    padding: 7px 12px;
    font-size: 12px;
    font-weight: 700;
    font-family: inherit;
    cursor: pointer;
    box-shadow: 0 4px 14px -8px rgba(74, 56, 30, 0.18);
    transition: transform 0.15s ease, border-color 0.15s ease;
  }
  .start-theme-btn:hover { transform: translateY(-1px); border-color: var(--st-accent); }

  .start-screen {
    position: relative;
    z-index: 2;
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 32px 24px;
  }
  .upload-card {
    width: 100%;
    max-width: 520px;
    text-align: center;
    display: flex;
    flex-direction: column;
    align-items: center;
  }
  .brand-badge {
    width: 54px;
    height: 54px;
    border-radius: 12px;
    background: var(--st-fg);
    box-shadow: 0 8px 20px -10px rgba(37, 40, 32, 0.35);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    color: var(--st-card);
    margin-bottom: 16px;
  }
  html[data-theme="dark"] .brand-badge {
    background: var(--st-accent);
    color: #171411;
  }
  .upload-title {
    margin: 0 0 24px;
    font-family: 'Newsreader', 'Lora', 'Georgia', 'Cambria', serif;
    font-size: 32px;
    font-weight: 600;
    letter-spacing: -0.02em;
    color: var(--st-fg);
  }
  .dropzone {
    width: 100%;
    background: var(--st-card);
    border: 1px solid var(--st-card-border);
    outline: 1.5px dashed var(--st-dash);
    outline-offset: -10px;
    border-radius: 14px;
    padding: 44px 28px 40px;
    cursor: pointer;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    box-shadow: 0 10px 28px -18px rgba(37, 40, 32, 0.22);
    transition: transform 0.2s cubic-bezier(0.22, 1, 0.36, 1), outline-color 0.16s ease, background-color 0.16s ease;
  }
  .dropzone:hover,
  .dropzone.drag-active {
    outline-color: var(--st-accent);
    background: var(--st-card-hover);
    transform: translateY(-2px);
  }
  .dropzone-icon-wrap {
    width: 56px;
    height: 56px;
    border-radius: 12px;
    background: var(--st-icon-bg);
    border: 1px solid var(--st-card-border);
    display: flex;
    align-items: center;
    justify-content: center;
    margin-bottom: 16px;
  }
  .dropzone-icon { width: 26px; height: 26px; color: var(--st-accent); }
  .dropzone-heading {
    margin: 0 0 20px;
    font-size: 18px;
    font-weight: 600;
    letter-spacing: -0.015em;
    color: var(--st-fg);
  }
  .dropzone-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    background: var(--st-fg);
    color: var(--st-card);
    border: 1px solid var(--st-fg);
    border-radius: 8px;
    padding: 10px 26px;
    font-size: 13.5px;
    font-weight: 600;
    font-family: inherit;
    cursor: pointer;
    box-shadow: none;
    transition: transform 0.15s ease, opacity 0.15s ease;
  }
  html[data-theme="dark"] .dropzone-btn {
    background: var(--st-accent);
    border-color: var(--st-accent);
    color: #171411;
  }
  .dropzone-btn:hover { opacity: 0.9; transform: translateY(-1px); }

  /* Recent ZIP Quick-Open Card */
  .recent-file-bar {
    width: 100%;
    margin-top: 16px;
    padding: 11px 14px;
    border-radius: 10px;
    background: var(--st-recent-bg);
    border: 1px solid var(--st-card-border);
    box-shadow: 0 4px 16px -12px rgba(37, 40, 32, 0.16);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    text-align: left;
  }
  .recent-file-bar[hidden] { display: none !important; }
  .recent-file-info {
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
    flex: 1;
  }
  .recent-file-badge {
    width: 34px;
    height: 34px;
    border-radius: 8px;
    background: rgba(166, 130, 75, 0.16);
    color: var(--st-accent);
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
  }
  .recent-file-meta { min-width: 0; }
  .recent-file-kicker {
    font-size: 10.5px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--st-muted);
  }
  .recent-file-name {
    font-size: 13.5px;
    font-weight: 600;
    color: var(--st-fg);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .recent-file-actions { display: inline-flex; align-items: center; gap: 6px; flex-shrink: 0; }
  .recent-open-btn {
    border: 1px solid var(--st-accent);
    border-radius: 7px;
    padding: 6px 14px;
    font-size: 12.5px;
    font-weight: 600;
    font-family: inherit;
    background: var(--st-accent);
    color: #FFFEFA;
    cursor: pointer;
    transition: transform 0.15s ease, opacity 0.15s ease;
  }
  html[data-theme="dark"] .recent-open-btn { color: #171411; }
  .recent-open-btn:hover { opacity: 0.9; transform: translateY(-1px); }
  .recent-clear-btn {
    border: 1px solid var(--st-card-border);
    background: transparent;
    color: var(--st-muted);
    width: 28px;
    height: 28px;
    border-radius: 7px;
    font-size: 15px;
    line-height: 1;
    cursor: pointer;
  }
  .recent-clear-btn:hover { color: #C45D55; border-color: rgba(196, 93, 85, 0.38); }

  .progress-wrap {
    width: 100%;
    margin-top: 18px;
    display: none;
    flex-direction: column;
    align-items: center;
    gap: 10px;
  }
  .progress-wrap.active { display: flex; }
  .progress-track {
    width: 100%;
    height: 5px;
    background: var(--st-card-border);
    border-radius: 999px;
    overflow: hidden;
  }
  .progress-bar {
    width: 12%;
    height: 100%;
    background: var(--st-accent);
    border-radius: 999px;
    transition: width 0.22s ease;
  }
  .status-text {
    font-size: 13px;
    color: var(--st-muted);
    font-weight: 600;
    margin: 0;
  }
  .status-text.error { color: #e11d48; }
  @media (prefers-reduced-motion: reduce) {
    .marquee-lane { animation: none !important; }
  }
</style>
</head>
<body>
  <div class="bg-stage" aria-hidden="true">
    <div class="bg-grid"></div>
    <div class="bg-marquee-layer">
      <div class="marquee-lane is-top">
        <span class="float-chip fc-indigo">PLN · USD · EUR</span>
        <span class="float-chip fc-emerald">TWR &amp; XIRR</span>
        <span class="float-chip fc-rose">PIT-38 FIFO</span>
        <span class="float-chip fc-sky">Intrinsic Value DCF</span>
        <span class="float-chip fc-pink">Soft Analysis 25</span>
        <span class="float-chip fc-violet">Portfolio AI Insights</span>
        <span class="float-chip fc-amber">Monte Carlo 5K</span>
        <span class="float-chip fc-emerald">Local &amp; private</span>
        <span class="float-chip fc-indigo">PLN · USD · EUR</span>
        <span class="float-chip fc-emerald">TWR &amp; XIRR</span>
        <span class="float-chip fc-rose">PIT-38 FIFO</span>
        <span class="float-chip fc-sky">Intrinsic Value DCF</span>
        <span class="float-chip fc-pink">Soft Analysis 25</span>
        <span class="float-chip fc-violet">Portfolio AI Insights</span>
        <span class="float-chip fc-amber">Monte Carlo 5K</span>
        <span class="float-chip fc-emerald">Local &amp; private</span>
      </div>
      <div class="marquee-lane is-bot">
        <span class="float-chip fc-violet">Portfolio AI Insights</span>
        <span class="float-chip fc-emerald">Local &amp; private</span>
        <span class="float-chip fc-indigo">PLN · USD · EUR</span>
        <span class="float-chip fc-pink">Soft Analysis 25</span>
        <span class="float-chip fc-sky">Intrinsic Value DCF</span>
        <span class="float-chip fc-rose">PIT-38 FIFO</span>
        <span class="float-chip fc-emerald">TWR &amp; XIRR</span>
        <span class="float-chip fc-amber">Monte Carlo 5K</span>
        <span class="float-chip fc-violet">Portfolio AI Insights</span>
        <span class="float-chip fc-emerald">Local &amp; private</span>
        <span class="float-chip fc-indigo">PLN · USD · EUR</span>
        <span class="float-chip fc-pink">Soft Analysis 25</span>
        <span class="float-chip fc-sky">Intrinsic Value DCF</span>
        <span class="float-chip fc-rose">PIT-38 FIFO</span>
        <span class="float-chip fc-emerald">TWR &amp; XIRR</span>
        <span class="float-chip fc-amber">Monte Carlo 5K</span>
      </div>
    </div>
  </div>

  <div class="win-chrome-bar" id="win-chrome-bar">
    <div class="win-chrome-drag pywebview-drag-region" id="win-chrome-drag">
      <span class="win-chrome-dot" aria-hidden="true"></span>
      <span>Stock Portfolio Tracker</span>
    </div>
    <div class="win-chrome-controls">
      <button type="button" class="win-ctrl-btn" id="win-btn-min" aria-label="Minimize">
        <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><line x1="2" y1="6" x2="10" y2="6"/></svg>
      </button>
      <button type="button" class="win-ctrl-btn" id="win-btn-max" aria-label="Maximize">
        <svg width="11" height="11" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linejoin="round"><rect x="2" y="2" width="8" height="8" rx="1.5"/></svg>
      </button>
      <button type="button" class="win-ctrl-btn is-close" id="win-btn-close" aria-label="Close">
        <svg width="12" height="12" viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><line x1="2.5" y1="2.5" x2="9.5" y2="9.5"/><line x1="9.5" y1="2.5" x2="2.5" y2="9.5"/></svg>
      </button>
    </div>
  </div>

  <div class="start-topbar">
    <div class="start-seg" role="group" aria-label="Language">
      <button type="button" class="start-seg-btn" id="start-lang-en" data-start-lang="en">EN</button>
      <button type="button" class="start-seg-btn" id="start-lang-pl" data-start-lang="pl">PL</button>
    </div>
    <button type="button" class="start-theme-btn" id="start-theme-btn" aria-label="Toggle dark mode">
      <span id="start-theme-icon">🌙</span>
      <span id="start-theme-label">Dark</span>
    </button>
  </div>

  <div class="start-screen">
    <div class="upload-card">
      <div class="brand-badge" aria-hidden="true">
        <svg width="28" height="28" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
          <polyline points="3 17 9 11 13 15 21 7"/>
          <polyline points="15 7 21 7 21 13"/>
        </svg>
      </div>
      <h1 class="upload-title">Stock Portfolio Tracker</h1>

      <input id="file-input" type="file" accept=".zip" style="display:none">
      <div id="dropzone" class="dropzone" role="button" tabindex="0">
        <div class="dropzone-icon-wrap">
          <svg class="dropzone-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
            <path d="M4 14.899A7 7 0 1 1 15.71 8h1.79a4.5 4.5 0 0 1 2.5 8.242"/>
            <path d="M12 12v9"/>
            <path d="m16 16-4-4-4 4"/>
          </svg>
        </div>
        <div id="dropzone-heading" class="dropzone-heading">Drop your history ZIP here</div>
        <span id="dropzone-btn" class="dropzone-btn">Choose file</span>
      </div>

      <div id="recent-file-bar" class="recent-file-bar" __RECENT_HIDDEN__>
        <div class="recent-file-info">
          <span class="recent-file-badge" aria-hidden="true">
            <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>
          </span>
          <div class="recent-file-meta">
            <div class="recent-file-kicker" id="recent-file-kicker">Last opened</div>
            <div class="recent-file-name" id="recent-file-name">__RECENT_NAME__</div>
          </div>
        </div>
        <div class="recent-file-actions">
          <button type="button" id="recent-open-btn" class="recent-open-btn">Open</button>
          <button type="button" id="recent-clear-btn" class="recent-clear-btn" title="Remove recent file">×</button>
        </div>
      </div>

      <div id="progress-wrap" class="progress-wrap">
        <div class="progress-track">
          <div id="progress-bar" class="progress-bar"></div>
        </div>
        <p id="status-text" class="status-text"></p>
      </div>
    </div>
  </div>
<script>
(function() {
  const I18N = __START_I18N_JSON__;
  const dropzone = document.getElementById('dropzone');
  const heading = document.getElementById('dropzone-heading');
  const chooseBtn = document.getElementById('dropzone-btn');
  const fileInput = document.getElementById('file-input');
  const progressWrap = document.getElementById('progress-wrap');
  const progressBar = document.getElementById('progress-bar');
  const statusText = document.getElementById('status-text');
  const recentBar = document.getElementById('recent-file-bar');
  const recentKicker = document.getElementById('recent-file-kicker');
  const recentNameEl = document.getElementById('recent-file-name');
  const recentOpenBtn = document.getElementById('recent-open-btn');
  const recentClearBtn = document.getElementById('recent-clear-btn');
  const themeBtn = document.getElementById('start-theme-btn');
  const themeIcon = document.getElementById('start-theme-icon');
  const themeLabel = document.getElementById('start-theme-label');
  let curLang = document.documentElement.getAttribute('lang') === 'pl' ? 'pl' : 'en';
  let curTheme = document.documentElement.getAttribute('data-theme') === 'dark' ? 'dark' : 'light';
  let busy = false;
  let pollTimer = null;

  function t(key) {
    return (I18N[curLang] && I18N[curLang][key]) || (I18N.en && I18N.en[key]) || key;
  }

  function applyStartUi() {
    document.documentElement.setAttribute('lang', curLang);
    document.documentElement.setAttribute('data-theme', curTheme);
    document.querySelectorAll('[data-start-lang]').forEach(function(b) {
      b.classList.toggle('active', b.getAttribute('data-start-lang') === curLang);
    });
    if (!busy && heading) heading.textContent = t('start_drop_heading');
    if (chooseBtn) chooseBtn.textContent = t('start_choose_btn');
    if (recentKicker) recentKicker.textContent = t('start_recent_label');
    if (recentOpenBtn) recentOpenBtn.textContent = t('start_recent_open');
    if (recentClearBtn) recentClearBtn.title = t('start_recent_clear');
    if (themeIcon) themeIcon.textContent = curTheme === 'dark' ? '☀️' : '🌙';
    if (themeLabel) themeLabel.textContent = curTheme === 'dark' ? t('theme_light') : t('theme_dark');
  }

  function persistPrefs() {
    if (window.pywebview && window.pywebview.api && window.pywebview.api.set_ui_prefs) {
      window.pywebview.api.set_ui_prefs(curLang, curTheme);
    }
  }

  document.querySelectorAll('[data-start-lang]').forEach(function(btn) {
    btn.addEventListener('click', function() {
      curLang = btn.getAttribute('data-start-lang') === 'pl' ? 'pl' : 'en';
      applyStartUi();
      persistPrefs();
    });
  });

  if (themeBtn) {
    themeBtn.addEventListener('click', function() {
      curTheme = curTheme === 'dark' ? 'light' : 'dark';
      applyStartUi();
      persistPrefs();
    });
  }

  const winChromeBar = document.getElementById('win-chrome-bar');
  if (winChromeBar && /Mac|iPhone|iPad|iPod/i.test(navigator.platform || navigator.userAgent || '')) {
    winChromeBar.style.display = 'none';
    const topBar = document.querySelector('.start-topbar');
    if (topBar) topBar.style.top = '18px';
  }
  const winMin = document.getElementById('win-btn-min');
  const winMax = document.getElementById('win-btn-max');
  const winClose = document.getElementById('win-btn-close');
  const winDrag = document.getElementById('win-chrome-drag');
  if (winMin) winMin.addEventListener('click', function() { if (window.pywebview && window.pywebview.api && window.pywebview.api.window_minimize) window.pywebview.api.window_minimize(); });
  if (winMax) winMax.addEventListener('click', function() { if (window.pywebview && window.pywebview.api && window.pywebview.api.window_toggle_maximize) window.pywebview.api.window_toggle_maximize(); });
  if (winClose) winClose.addEventListener('click', function() { if (window.pywebview && window.pywebview.api && window.pywebview.api.window_close) window.pywebview.api.window_close(); });
  if (winDrag) winDrag.addEventListener('dblclick', function() { if (window.pywebview && window.pywebview.api && window.pywebview.api.window_toggle_maximize) window.pywebview.api.window_toggle_maximize(); });

  function showStatus(pct, message, isError) {
    progressWrap.classList.add('active');
    progressBar.style.width = Math.max(6, Math.min(100, pct)) + '%';
    statusText.textContent = message || '';
    statusText.classList.toggle('error', !!isError);
  }

  function startPolling() {
    if (pollTimer) clearInterval(pollTimer);
    pollTimer = setInterval(async function() {
      if (!window.pywebview || !window.pywebview.api || !window.pywebview.api.get_build_status) return;
      try {
        const st = await window.pywebview.api.get_build_status();
        if (!st) return;
        if (st.state === 'running') {
          showStatus(st.progress || 15, st.message || t('start_generating'), false);
        } else if (st.state === 'error') {
          clearInterval(pollTimer);
          pollTimer = null;
          busy = false;
          showStatus(0, st.message || t('start_fail'), true);
        } else if (st.state === 'done' && st.report_url) {
          clearInterval(pollTimer);
          pollTimer = null;
          showStatus(100, t('start_opening'), false);
          window.location.replace(st.report_url);
        }
      } catch (e) {}
    }, 220);
  }

  function handleFileObject(file) {
    if (!file || busy) return;
    if (!file.name.toLowerCase().endsWith('.zip')) {
      showStatus(0, t('start_zip_error'), true);
      return;
    }
    busy = true;
    heading.textContent = file.name;
    showStatus(10, t('start_loading') + ' ' + file.name + '…', false);
    const reader = new FileReader();
    reader.onload = async function(ev) {
      const result = String(ev.target.result || '');
      const b64 = result.includes(',') ? result.split(',')[1] : result;
      if (window.pywebview && window.pywebview.api && window.pywebview.api.start_zip_base64) {
        await window.pywebview.api.start_zip_base64(file.name, b64);
        startPolling();
      }
    };
    reader.readAsDataURL(file);
  }

  if (recentOpenBtn) {
    recentOpenBtn.addEventListener('click', async function() {
      if (busy) return;
      if (window.pywebview && window.pywebview.api && window.pywebview.api.open_last_zip) {
        const res = await window.pywebview.api.open_last_zip();
        if (res && res.started) {
          busy = true;
          if (res.filename) heading.textContent = res.filename;
          showStatus(10, t('start_generating'), false);
          startPolling();
        } else if (res && res.error) {
          showStatus(0, res.error, true);
          if (recentBar) recentBar.hidden = true;
        }
      }
    });
  }

  if (recentClearBtn) {
    recentClearBtn.addEventListener('click', async function() {
      if (recentBar) recentBar.hidden = true;
      if (window.pywebview && window.pywebview.api && window.pywebview.api.clear_last_zip) {
        await window.pywebview.api.clear_last_zip();
      }
    });
  }

  dropzone.addEventListener('click', async function() {
    if (busy) return;
    if (window.pywebview && window.pywebview.api && window.pywebview.api.browse_zip_dialog) {
      const res = await window.pywebview.api.browse_zip_dialog();
      if (res && res.started) {
        busy = true;
        if (res.filename) heading.textContent = res.filename;
        showStatus(8, t('start_generating'), false);
        startPolling();
        return;
      }
      if (res && res.cancelled) return;
    }
    fileInput.click();
  });

  fileInput.addEventListener('change', function() {
    if (fileInput.files && fileInput.files.length > 0) {
      handleFileObject(fileInput.files[0]);
    }
  });

  window.addEventListener('dragenter', function(e) {
    e.preventDefault();
    dropzone.classList.add('drag-active');
  });
  window.addEventListener('dragover', function(e) {
    e.preventDefault();
    dropzone.classList.add('drag-active');
  });
  window.addEventListener('dragleave', function(e) {
    if (e.relatedTarget === null) dropzone.classList.remove('drag-active');
  });
  window.addEventListener('drop', function(e) {
    e.preventDefault();
    dropzone.classList.remove('drag-active');
    if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
      handleFileObject(e.dataTransfer.files[0]);
    }
  });

  applyStartUi();
})();
</script>
</body>
</html>"""


def render_start_screen_html(
    *,
    language: str | None = None,
    theme: str | None = None,
    last_zip: dict[str, str] | None = None,
) -> str:
    """Render the desktop start screen pre-populated with saved language, theme, and recent ZIP."""
    prefs = load_ui_prefs()
    lang = normalize_language(language if language is not None else prefs.get("language"))
    thm = normalize_theme(theme if theme is not None else prefs.get("theme"))
    recent = last_zip if last_zip is not None else get_valid_last_zip()
    recent_label = ""
    if recent:
        recent_label = recent.get("name", "")
        if recent.get("updated"):
            recent_label = f"{recent_label} · {recent['updated']}"
    return (
        _DESKTOP_START_HTML.replace("__INIT_LANG__", lang)
        .replace("__INIT_THEME__", thm)
        .replace("__RECENT_HIDDEN__", "" if recent else "hidden")
        .replace("__RECENT_NAME__", html_lib.escape(recent_label))
        .replace("__START_I18N_JSON__", json.dumps(i18n_bundle()).replace("<", "\\u003c"))
    )


class _LiveReportBridge:
    """Expose start-screen ZIP loading, live statistics refresh, benchmark simulation, and currency switch to pywebview."""

    def __init__(self, html_path: Path | None = None, currency: str = "pln"):
        prefs = load_ui_prefs()
        self._html_path: Path | None = Path(html_path).resolve() if html_path else None
        self._currency = (currency or "pln").lower()
        self._language = normalize_language(prefs.get("language"))
        self._theme = normalize_theme(prefs.get("theme"))
        self._window = None
        self._is_maximized = False
        self._build_state = "idle"
        self._build_progress = 0
        self._build_message = ""
        self._report_url = ""
        self._custom_tickers: set[str] = set()
        self._last_data = None
        self._last_radar: dict[str, object] | None = None
        self._cached_accounts_key: tuple | None = None
        self._cached_accounts: list | None = None
        self._live_lock = threading.Lock()

    def get_start_prefs(self) -> dict[str, object]:
        prefs = load_ui_prefs()
        return {
            "language": prefs["language"],
            "theme": prefs["theme"],
            "last_zip": get_valid_last_zip(),
        }

    def set_ui_prefs(
        self, language: str | None = None, theme: str | None = None
    ) -> dict[str, object]:
        saved = save_ui_prefs(language=language, theme=theme)
        self._language = saved["language"]
        self._theme = saved["theme"]
        return {"ok": True, "language": self._language, "theme": self._theme}

    def clear_last_zip(self) -> dict[str, object]:
        clear_last_zip()
        return {"ok": True}

    def open_last_zip(self) -> dict[str, object]:
        recent = get_valid_last_zip()
        if not recent:
            clear_last_zip()
            return {"started": False, "error": "Saved file is no longer available."}
        return self.start_zip_path(recent["path"], display_name=recent["name"])

    def set_window(self, window) -> None:
        self._window = window

    def window_minimize(self) -> dict[str, object]:
        if self._window is not None:
            try:
                self._window.minimize()
            except Exception:
                pass
        return {"ok": True}

    def window_toggle_maximize(self) -> dict[str, object]:
        if self._window is not None:
            try:
                if self._is_maximized:
                    self._window.restore()
                    self._is_maximized = False
                else:
                    self._window.maximize()
                    self._is_maximized = True
            except Exception:
                pass
        return {"ok": True, "maximized": self._is_maximized}

    def window_close(self) -> dict[str, object]:
        if self._window is not None:
            try:
                self._window.destroy()
            except Exception:
                pass
        return {"ok": True}

    def _data_dir(self) -> Path:
        if self._html_path is not None:
            candidate = self._html_path.parent.parent / "extracted"
            if candidate.is_dir():
                return candidate
        return app_writable_root() / "data"

    def get_build_status(self) -> dict[str, object]:
        return {
            "state": self._build_state,
            "progress": self._build_progress,
            "message": self._build_message,
            "report_url": self._report_url,
        }

    def browse_zip_dialog(self) -> dict[str, object]:
        """Open native file dialog in PyWebView and start building the report in a background thread."""
        if self._build_state == "running":
            return {"started": False, "cancelled": True}
        selected_path: str | None = None
        if self._window is not None:
            try:
                import webview

                file_types = ("ZIP archive (*.zip)", "All files (*.*)")
                file_dialog_enum = getattr(webview, "FileDialog", None)
                dialog_type = getattr(file_dialog_enum, "OPEN", None) or getattr(
                    webview, "OPEN_DIALOG", 10
                )
                result = self._window.create_file_dialog(
                    dialog_type, allow_multiple=False, file_types=file_types
                )
                if result:
                    selected_path = (
                        str(result[0]) if isinstance(result, (list, tuple)) else str(result)
                    )
            except Exception:
                selected_path = None
        if not selected_path:
            return {"started": False, "cancelled": True}
        self.start_zip_path(selected_path)
        return {"started": True, "filename": Path(selected_path).name}

    def start_zip_path(
        self, zip_path: str | Path, display_name: str | None = None
    ) -> dict[str, object]:
        path = Path(zip_path)
        shown_name = (display_name or path.name).strip() or path.name
        self._build_state = "running"
        self._build_progress = 8
        self._build_message = (
            "Obliczanie wskaźników i benchmarków..."
            if self._language == "pl"
            else "Calculating metrics and benchmark comparisons..."
        )

        def on_progress(fraction: float, message: str) -> None:
            self._build_progress = max(5, min(98, int(fraction * 100)))
            self._build_message = message

        def work() -> None:
            try:
                work_dir = app_writable_root() / "data" / "uploads" / uuid.uuid4().hex
                report = report_from_zip_path(
                    path,
                    work_dir,
                    currency=self._currency,
                    language=self._language,
                    theme=self._theme,
                    use_cache=True,
                    refresh_latest=True,
                    on_progress=on_progress,
                )
                try:
                    record_last_zip(path, display_name=shown_name)
                except OSError:
                    pass
                self._html_path = report.resolve()
                self._report_url = self._html_path.as_uri()
                self._build_progress = 100
                self._build_message = (
                    "Otwieranie raportu..." if self._language == "pl" else "Opening report..."
                )
                self._build_state = "done"
            except Exception as exc:
                self._build_message = str(exc).strip() or exc.__class__.__name__
                self._build_state = "error"

        threading.Thread(target=work, daemon=True).start()
        return {"started": True, "filename": shown_name}

    def start_zip_base64(self, filename: str, b64_payload: str) -> dict[str, object]:
        import base64

        from stock_portfolio_tracker.session import report_from_zip_bytes

        self._build_state = "running"
        self._build_progress = 8
        self._build_message = (
            "Obliczanie wskaźników i benchmarków..."
            if self._language == "pl"
            else "Calculating metrics and benchmark comparisons..."
        )

        def on_progress(fraction: float, message: str) -> None:
            self._build_progress = max(5, min(98, int(fraction * 100)))
            self._build_message = message

        def work() -> None:
            try:
                raw_bytes = base64.b64decode(b64_payload)
                work_dir = app_writable_root() / "data" / "uploads" / uuid.uuid4().hex
                report = report_from_zip_bytes(
                    raw_bytes,
                    work_dir,
                    currency=self._currency,
                    language=self._language,
                    theme=self._theme,
                    use_cache=True,
                    refresh_latest=True,
                    on_progress=on_progress,
                )
                try:
                    last_copy = app_writable_root() / "data" / "last_upload.zip"
                    last_copy.parent.mkdir(parents=True, exist_ok=True)
                    last_copy.write_bytes(raw_bytes)
                    record_last_zip(last_copy, display_name=filename)
                except OSError:
                    pass
                self._html_path = report.resolve()
                self._report_url = self._html_path.as_uri()
                self._build_progress = 100
                self._build_message = (
                    "Otwieranie raportu..." if self._language == "pl" else "Opening report..."
                )
                self._build_state = "done"
            except Exception as exc:
                self._build_message = str(exc).strip() or exc.__class__.__name__
                self._build_state = "error"

        threading.Thread(target=work, daemon=True).start()
        return {"started": True, "filename": filename}

    def _load_cached_accounts(self) -> list:
        from stock_portfolio_tracker.parser import discover_export_files, load_accounts

        data_dir = self._data_dir()
        csv_files = discover_export_files(data_dir)
        if not csv_files:
            return []
        key = (
            str(data_dir.resolve()),
            tuple((str(p), p.stat().st_mtime_ns, p.stat().st_size) for p in csv_files),
        )
        if self._cached_accounts_key != key or self._cached_accounts is None:
            self._cached_accounts = load_accounts(csv_files)
            self._cached_accounts_key = key
        return self._cached_accounts

    def get_live_update(self, currency: str = "pln") -> dict[str, object] | None:
        from stock_portfolio_tracker.report import build_live_payload, collect_report_data

        if not self._live_lock.acquire(blocking=False):
            return None
        try:
            accounts = self._load_cached_accounts()
            if not accounts:
                return None
            data = collect_report_data(
                accounts,
                currency=currency,
                use_cache=True,
                refresh_latest=True,
                fetch_radar=False,
            )
            data.radar = self._last_radar
            self._last_data = data
            return build_live_payload(data, sorted(self._custom_tickers), language=self._language)
        finally:
            self._live_lock.release()

    def switch_currency(self, currency: str = "pln") -> dict[str, object]:
        """Rebuild report in the selected currency (PLN/USD/EUR) and reload inside the desktop window."""
        from stock_portfolio_tracker.report import collect_report_data, render_html_report

        currency = (currency or "pln").lower()
        if currency not in ("pln", "usd", "eur"):
            currency = "pln"
        self._currency = currency
        with self._live_lock:
            try:
                accounts = self._load_cached_accounts()
                if not accounts:
                    return {"ok": False, "error": "No XTB account exports have been loaded."}
                data = collect_report_data(
                    accounts,
                    currency=currency,
                    use_cache=True,
                    refresh_latest=False,
                )
                self._last_data = data
                if data.radar is not None:
                    self._last_radar = data.radar
                if self._html_path is not None:
                    self._html_path.write_text(
                        render_html_report(data, language=self._language, theme=self._theme),
                        encoding="utf-8",
                    )
                return {"ok": True, "currency": currency}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

    def switch_language(self, language: str = "en") -> dict[str, object]:
        """Switch UI language (EN / PL), persist preference, and re-render report cleanly."""
        from stock_portfolio_tracker.report import render_html_report

        lang = normalize_language(language)
        self._language = lang
        save_ui_prefs(language=lang)
        with self._live_lock:
            try:
                if self._html_path is not None and self._last_data is not None:
                    self._html_path.write_text(
                        render_html_report(self._last_data, language=lang, theme=self._theme),
                        encoding="utf-8",
                    )
                    return {"ok": True, "language": lang, "reloaded": True}
                accounts = self._load_cached_accounts()
                if self._html_path is not None and accounts:
                    data = self._ensure_report_data(self._currency)
                    self._html_path.write_text(
                        render_html_report(data, language=lang, theme=self._theme),
                        encoding="utf-8",
                    )
                    return {"ok": True, "language": lang, "reloaded": True}
                return {"ok": True, "language": lang, "reloaded": False}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

    def get_custom_benchmark(self, ticker: str, currency: str = "pln") -> dict[str, object]:
        from stock_portfolio_tracker.flows import attach_deposits_to_nav
        from stock_portfolio_tracker.portfolio import build_nav_series
        from stock_portfolio_tracker.report import build_custom_benchmark_payload

        with self._live_lock:
            try:
                accounts = self._load_cached_accounts()
                if not accounts:
                    return {"error": "No XTB account exports have been loaded."}
                if self._last_data is not None and self._last_data.currency == currency:
                    nav = self._last_data.nav
                else:
                    nav, _, _ = build_nav_series(accounts, use_cache=True, live_prices=False)
                    nav = attach_deposits_to_nav(nav, accounts, use_cache=True)
                payload = build_custom_benchmark_payload(
                    accounts,
                    nav,
                    ticker,
                    currency=currency,
                    use_cache=True,
                    refresh_latest=True,
                )
                self._custom_tickers.add(ticker.strip().upper())
                return payload
            except Exception as exc:
                return {"error": str(exc)}

    def _ensure_report_data(self, currency: str = "pln"):
        from stock_portfolio_tracker.report import collect_report_data

        curr = (currency or self._currency or "pln").lower()
        if self._last_data is not None and self._last_data.currency == curr:
            return self._last_data
        accounts = self._load_cached_accounts()
        if not accounts:
            raise ValueError("No XTB account exports have been loaded.")
        data = collect_report_data(accounts, currency=curr, use_cache=True, refresh_latest=False)
        self._last_data = data
        if data.radar is not None:
            self._last_radar = data.radar
        return data

    def _current_ai_context(self, currency: str = "pln") -> dict[str, object]:
        from stock_portfolio_tracker.ai_advisor import build_portfolio_ai_context
        from stock_portfolio_tracker.enrichment import fetch_earnings_revisions_radar

        curr = (currency or self._currency or "pln").lower()
        data = self._ensure_report_data(curr)
        radar = self._last_radar or data.radar
        if radar is None and not data.is_demo and not data.positions.empty:
            try:
                radar = fetch_earnings_revisions_radar(
                    data.positions, currency=curr, use_cache=True, force_refresh=False
                )
                data.radar = radar
                self._last_radar = radar
            except Exception:
                radar = None
        return build_portfolio_ai_context(data, radar=radar)

    def get_ai_status(self) -> dict[str, object]:
        from stock_portfolio_tracker.ai_advisor import ai_config_status

        return {"ok": True, "status": ai_config_status()}

    def save_ai_config(
        self,
        api_key: str | None = None,
        model: str = "",
        finnhub_api_key: str | None = None,
        provider: str = "",
        agy_model: str = "",
    ) -> dict[str, object]:
        from stock_portfolio_tracker.ai_advisor import save_local_ai_config

        try:
            status = save_local_ai_config(
                api_key=api_key,
                model=model or None,
                finnhub_api_key=finnhub_api_key,
                provider=provider or None,
                agy_model=agy_model or None,
            )
            return {"ok": True, "status": status}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def clear_ai_config(self) -> dict[str, object]:
        from stock_portfolio_tracker.ai_advisor import clear_local_ai_config

        try:
            status = clear_local_ai_config()
            return {"ok": True, "status": status}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def refresh_ai_radar(self, currency: str = "pln") -> dict[str, object]:
        from stock_portfolio_tracker.enrichment import (
            fetch_earnings_revisions_radar,
            summarize_radar_for_ai,
        )

        with self._live_lock:
            try:
                curr = (currency or self._currency or "pln").lower()
                data = self._ensure_report_data(curr)
                radar = fetch_earnings_revisions_radar(
                    data.positions,
                    currency=curr,
                    use_cache=True,
                    force_refresh=True,
                )
                data.radar = radar
                self._last_radar = radar
                return {
                    "ok": True,
                    "radar": radar,
                    "external_enrichment": summarize_radar_for_ai(radar),
                }
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

    def generate_ai_analysis(
        self, model: str = "", language: str = "en", currency: str = "pln"
    ) -> dict[str, object]:
        from stock_portfolio_tracker.ai_advisor import generate_portfolio_ai_analysis

        with self._live_lock:
            try:
                context = self._current_ai_context(currency)
                analysis = generate_portfolio_ai_analysis(
                    context, model=model or None, language=language or "en"
                )
                return {"ok": True, "analysis": analysis}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

    def ask_ai_question(
        self,
        question: str,
        model: str = "",
        history: list[dict[str, str]] | None = None,
        currency: str = "pln",
        language: str = "en",
        provider: str = "",
    ) -> dict[str, object]:
        from stock_portfolio_tracker.ai_advisor import ask_portfolio_ai_question

        with self._live_lock:
            try:
                context = self._current_ai_context(currency)
                result = ask_portfolio_ai_question(
                    context,
                    question,
                    history=history,
                    model=model or None,
                    language=language or None,
                    provider=provider or None,
                )
                return {"ok": True, **result}
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

    def fetch_dcf_fundamentals(self, symbol: str, force_refresh: bool = False) -> dict[str, object]:
        from stock_portfolio_tracker.dcf import fetch_dcf_fundamentals

        try:
            result = fetch_dcf_fundamentals(
                symbol, use_cache=True, force_refresh=bool(force_refresh)
            )
            return {"ok": True, "data": result}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def generate_dcf_ai_scenarios(
        self,
        dcf_inputs: dict[str, object],
        model: str = "",
        language: str = "en",
        provider: str = "",
    ) -> dict[str, object]:
        from stock_portfolio_tracker.dcf import (
            generate_dcf_dual_ai,
            list_saved_dcf_archive,
            save_dcf_analysis,
        )

        with self._live_lock:
            try:
                radar_item = None
                inp_dict = dict(dcf_inputs or {})
                sym = str(inp_dict.get("symbol") or "").strip().upper()
                radar_src = self._last_radar or (
                    self._last_data.radar if self._last_data is not None else None
                )
                if sym and isinstance(radar_src, dict):
                    for item in radar_src.get("holdings") or []:
                        if isinstance(item, dict) and str(item.get("symbol", "")).upper() == sym:
                            radar_item = item
                            break
                result = generate_dcf_dual_ai(
                    inp_dict,
                    radar_item=radar_item,
                    language=language or self._language or "en",
                    provider=provider or None,
                )
                saved = (
                    save_dcf_analysis(
                        sym,
                        result,
                        company_name=str(inp_dict.get("company_name") or sym),
                        domain=str(inp_dict.get("domain") or ""),
                    )
                    if sym
                    else result
                )
                return {
                    "ok": True,
                    "result": saved,
                    "archive": list_saved_dcf_archive(),
                }
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

    def delete_dcf_analysis(self, symbol: str, entry_id: str = "") -> dict[str, object]:
        from stock_portfolio_tracker.dcf import delete_dcf_analysis

        try:
            archive = delete_dcf_analysis(symbol, entry_id or None)
            return {"ok": True, "archive": archive}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def save_dcf_manual(self, symbol: str, payload: dict[str, object]) -> dict[str, object]:
        from stock_portfolio_tracker.dcf import list_saved_dcf_archive, save_dcf_manual_snapshot

        try:
            saved = save_dcf_manual_snapshot(symbol, dict(payload or {}))
            return {"ok": True, "result": saved, "archive": list_saved_dcf_archive()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def search_companies(self, query: str, limit: int = 8) -> dict[str, object]:
        from stock_portfolio_tracker.company_search import search_companies

        try:
            results = search_companies(query, limit=limit)
            return {"ok": True, "results": results}
        except Exception as exc:
            return {"ok": False, "results": [], "error": str(exc)}

    def remove_monitored_company(self, symbol: str) -> dict[str, object]:
        from stock_portfolio_tracker.company_search import remove_watchlist_company
        from stock_portfolio_tracker.dcf import delete_dcf_analysis
        from stock_portfolio_tracker.qualitative import delete_qualitative_score

        try:
            sym = str(symbol or "").strip().upper()
            remove_watchlist_company(sym)
            dcf_arch = delete_dcf_analysis(sym, None)
            qual_arch = delete_qualitative_score(sym, None)
            return {"ok": True, "dcf_archive": dcf_arch, "qual_archive": qual_arch}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def fetch_qualitative_evidence(
        self, symbol: str, force_refresh: bool = False
    ) -> dict[str, object]:
        from stock_portfolio_tracker.qualitative import fetch_qualitative_evidence

        try:
            evidence = fetch_qualitative_evidence(
                symbol, use_cache=True, force_refresh=bool(force_refresh)
            )
            return {"ok": True, "evidence": evidence}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def evaluate_qualitative_ai(
        self,
        symbol: str,
        evidence: dict[str, object] | None = None,
        user_notes: str = "",
        model: str = "",
        language: str = "en",
        use_web_search: bool = True,
        provider: str = "",
    ) -> dict[str, object]:
        from stock_portfolio_tracker.qualitative import (
            evaluate_qualitative_dual_ai,
            list_saved_qualitative_archive,
            save_qualitative_score,
        )

        with self._live_lock:
            try:
                radar_item = None
                sym = str(symbol or "").strip().upper()
                ev_dict = dict(evidence) if isinstance(evidence, dict) else None
                radar_src = self._last_radar or (
                    self._last_data.radar if self._last_data is not None else None
                )
                if sym and isinstance(radar_src, dict):
                    for item in radar_src.get("holdings") or []:
                        if isinstance(item, dict) and str(item.get("symbol", "")).upper() == sym:
                            radar_item = item
                            break
                evaluation = evaluate_qualitative_dual_ai(
                    sym,
                    evidence=ev_dict,
                    user_notes=user_notes or "",
                    radar_item=radar_item,
                    language=language or self._language or "en",
                    provider=provider or None,
                )
                # Auto-save every completed company audit with timestamp & history
                saved = save_qualitative_score(sym, evaluation, append_history=True)
                return {
                    "ok": True,
                    "evaluation": saved,
                    "archive": list_saved_qualitative_archive(),
                }
            except Exception as exc:
                return {"ok": False, "error": str(exc)}

    def add_company_ticker(self, symbol: str, force_refresh: bool = False) -> dict[str, object]:
        """Auto-fetch Yahoo DCF fundamentals + qualitative evidence + logo domain for any added ticker."""
        from concurrent.futures import ThreadPoolExecutor

        from stock_portfolio_tracker.company_search import upsert_watchlist_company
        from stock_portfolio_tracker.dcf import (
            fetch_dcf_fundamentals,
            load_saved_dcf_analyses,
        )
        from stock_portfolio_tracker.qualitative import (
            fetch_qualitative_evidence,
            load_saved_qualitative_scores,
        )

        sym = str(symbol or "").strip().upper()
        if not sym:
            return {"ok": False, "error": "Ticker symbol is required."}
        dcf_res: dict[str, object] | None = None
        qual_res: dict[str, object] | None = None
        err_dcf = ""
        err_qual = ""
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_dcf = pool.submit(
                fetch_dcf_fundamentals, sym, use_cache=True, force_refresh=bool(force_refresh)
            )
            f_qual = pool.submit(
                fetch_qualitative_evidence, sym, use_cache=True, force_refresh=bool(force_refresh)
            )
            try:
                dcf_res = f_dcf.result()
            except Exception as exc:
                err_dcf = str(exc)
            try:
                qual_res = f_qual.result()
            except Exception as exc:
                err_qual = str(exc)
        if dcf_res is None and qual_res is None:
            return {"ok": False, "error": err_dcf or err_qual or f"Could not load data for {sym}."}
        # Persist added company in local watchlist for ongoing monitoring across restarts
        try:
            dcf_in = (dcf_res.get("inputs") or {}) if isinstance(dcf_res, dict) else {}
            cname = str(
                (qual_res or {}).get("company_name") or dcf_in.get("company_name") or sym
            ).strip()
            dom = str((qual_res or {}).get("domain") or (dcf_res or {}).get("domain") or "").strip()
            sec = str((qual_res or {}).get("sector") or dcf_in.get("sector") or "").strip()
            ind = str((qual_res or {}).get("industry") or "").strip()
            ccy = str(dcf_in.get("currency") or (qual_res or {}).get("currency") or "USD").upper()
            px = dcf_in.get("current_price")
            upsert_watchlist_company(
                sym,
                company_name=cname,
                domain=dom,
                sector=sec,
                industry=ind,
                currency=ccy,
                last_price=float(px) if px is not None else None,
            )
        except Exception:
            pass
        saved_dcf = load_saved_dcf_analyses().get(sym)
        saved_qual = load_saved_qualitative_scores().get(sym)
        return {
            "ok": True,
            "symbol": sym,
            "dcf": dcf_res,
            "evidence": qual_res,
            "saved_dcf": saved_dcf,
            "saved_qual": saved_qual,
            "dcf_error": err_dcf,
            "qual_error": err_qual,
        }

    def save_qualitative_score(self, symbol: str, record: dict[str, object]) -> dict[str, object]:
        from stock_portfolio_tracker.qualitative import (
            list_saved_qualitative_archive,
            save_qualitative_score,
        )

        try:
            saved = save_qualitative_score(symbol, dict(record or {}))
            return {"ok": True, "saved": saved, "archive": list_saved_qualitative_archive()}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    def delete_qualitative_score(self, symbol: str, entry_id: str = "") -> dict[str, object]:
        from stock_portfolio_tracker.qualitative import delete_qualitative_score

        try:
            archive = delete_qualitative_score(symbol, entry_id or None)
            return {"ok": True, "archive": archive}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}


def _capture_readiness(window, ready_file: Path | None, report: bool) -> None:
    """Signal actual WebView rendering to the optional native screenshot driver."""
    if ready_file is None:
        return

    def loaded() -> None:
        import json
        import os
        import time

        expression = (
            "document.querySelectorAll('.js-plotly-plot').length === 5 && "
            "Array.from(document.querySelectorAll('.js-plotly-plot')).every(p => p._fullLayout)"
            if report
            else "document.getElementById('dropzone-heading') !== null"
        )
        for _ in range(150):
            if window.evaluate_js(expression):
                ready_file.parent.mkdir(parents=True, exist_ok=True)
                ready_file.write_text(
                    json.dumps({"pid": os.getpid(), "rendered": True, "report": report}),
                    encoding="utf-8",
                )
                return
            time.sleep(0.2)

    window.events.loaded += loaded


def _apply_win11_frameless_polish(window) -> None:
    """Apply subtle Windows 11 rounded corners to frameless pywebview windows when available."""
    if sys.platform != "win32":
        return

    def _on_shown() -> None:
        try:
            import ctypes

            hwnd = None
            native = getattr(window, "native", None)
            if native is not None and hasattr(native, "Handle"):
                hwnd = int(native.Handle.ToInt64())
            if not hwnd:
                hwnd = ctypes.windll.user32.GetActiveWindow()
            if hwnd:
                pref = ctypes.c_int(2)  # DWMWCP_ROUND
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, 33, ctypes.byref(pref), ctypes.sizeof(pref)
                )
        except Exception:
            pass

    try:
        window.events.shown += _on_shown
    except Exception:
        pass


def open_report_window(
    html_path: Path,
    *,
    width: int = 1280,
    height: int = 860,
    capture_ready: Path | None = None,
) -> None:
    """Show ``html_path`` in a sleek frameless native window."""
    webview, gui = _prepare_webview()
    prefs = load_ui_prefs()
    bridge = _LiveReportBridge(html_path)
    window_bg = "#171411" if prefs["theme"] == "dark" else BG
    use_frameless = sys.platform != "darwin"
    window = webview.create_window(
        "Stock Portfolio Tracker",
        url=html_path.resolve().as_uri(),
        width=width,
        height=height,
        min_size=(900, 640),
        background_color=window_bg,
        frameless=use_frameless,
        easy_drag=False,
        shadow=True,
        resizable=True,
        js_api=bridge,
    )
    bridge.set_window(window)
    _apply_win11_frameless_polish(window)
    _capture_readiness(window, capture_ready, report=True)
    if gui:
        webview.start(gui=gui)
    else:
        webview.start()


def open_desktop_app(
    currency: str = "pln",
    initial_zip: str | None = None,
    *,
    width: int = 1120,
    height: int = 760,
    capture_ready: Path | None = None,
) -> None:
    """Open the modern HTML/CSS start screen in a sleek frameless PyWebView window."""
    webview, gui = _prepare_webview()
    prefs = load_ui_prefs()
    start_dir = app_writable_root() / "data"
    start_dir.mkdir(parents=True, exist_ok=True)
    start_file = start_dir / "start_screen.html"
    start_file.write_text(
        render_start_screen_html(language=prefs["language"], theme=prefs["theme"]),
        encoding="utf-8",
    )

    bridge = _LiveReportBridge(None, currency=currency)
    window_bg = "#171411" if prefs["theme"] == "dark" else BG
    use_frameless = sys.platform != "darwin"
    window = webview.create_window(
        "Stock Portfolio Tracker",
        url=start_file.resolve().as_uri(),
        width=width,
        height=height,
        min_size=(760, 560),
        background_color=window_bg,
        frameless=use_frameless,
        easy_drag=False,
        shadow=True,
        resizable=True,
        js_api=bridge,
    )
    bridge.set_window(window)
    _apply_win11_frameless_polish(window)
    _capture_readiness(window, capture_ready, report=False)
    if initial_zip:
        bridge.start_zip_path(initial_zip)
    if gui:
        webview.start(gui=gui)
    else:
        webview.start()


class AnalyzerApp:
    """Modern Fintech Dark Mode ZIP launcher window."""

    def __init__(self, root=None):
        import tkinter as tk
        from tkinter import ttk

        self._tk = tk
        self._ttk = ttk
        if root is None:
            root = self._make_root()
        self.root = root
        self.root.title("Stock Portfolio Tracker")
        self.root.configure(bg=BG)
        self.root.geometry("680x460")
        self.root.minsize(560, 410)
        self.currency = tk.StringVar(value="pln")
        self.zip_path = tk.StringVar(value="")
        self.status = tk.StringVar(value="")
        self.report_path: Path | None = None
        self._busy = False
        self.progress = None
        self._progress_visible = False
        self._hovered = False
        apply_window_icon(self.root)
        self._build()

    def _make_root(self):
        try:
            from tkinterdnd2 import TkinterDnD

            return TkinterDnD.Tk()
        except Exception:
            import tkinter as tk

            return tk.Tk()

    @staticmethod
    def _draw_rounded_rect(canvas, x1: int, y1: int, x2: int, y2: int, r: int, **kwargs) -> int:
        points = [
            x1 + r,
            y1,
            x2 - r,
            y1,
            x2,
            y1,
            x2,
            y1 + r,
            x2,
            y2 - r,
            x2,
            y2,
            x2 - r,
            y2,
            x1 + r,
            y2,
            x1,
            y2,
            x1,
            y2 - r,
            x1,
            y1 + r,
            x1,
            y1,
        ]
        return canvas.create_polygon(points, smooth=True, **kwargs)

    def _build(self) -> None:
        tk = self._tk
        outer = tk.Frame(self.root, bg=BG, padx=40, pady=32)
        outer.pack(fill="both", expand=True)
        self._outer = outer

        tk.Label(
            outer,
            text="Stock Portfolio Tracker",
            bg=BG,
            fg=FG,
            font=("Segoe UI", 22, "bold"),
        ).pack(anchor="center", pady=(0, 22))

        drop_canvas = tk.Canvas(
            outer,
            bg=BG,
            highlightthickness=0,
            bd=0,
            height=230,
            cursor="hand2",
        )
        drop_canvas.pack(fill="x", anchor="center")
        self._drop_canvas = drop_canvas

        drop_card = tk.Frame(drop_canvas, bg=DROP_BG, padx=24, pady=20, cursor="hand2")
        self._drop_card = drop_card
        self._card_window = drop_canvas.create_window(0, 0, window=drop_card, anchor="center")

        icon_canvas = tk.Canvas(
            drop_card,
            width=52,
            height=44,
            bg=DROP_BG,
            highlightthickness=0,
            bd=0,
            cursor="hand2",
        )
        icon_canvas.pack(anchor="center", pady=(0, 10))
        self._icon_canvas = icon_canvas
        self._draw_cloud_icon(icon_canvas)

        drop = tk.Label(
            drop_card,
            text="Drop your history ZIP here",
            bg=DROP_BG,
            fg=FG,
            font=("Segoe UI", 14, "bold"),
            cursor="hand2",
        )
        drop.pack(anchor="center", pady=(0, 16))
        self._drop_label = drop

        btn = tk.Button(
            drop_card,
            text="Choose file",
            command=self._browse,
            bg=ACCENT,
            fg="#FFFFFF",
            activebackground=ACCENT_HOVER,
            activeforeground="#FFFFFF",
            font=("Segoe UI", 10, "bold"),
            relief="flat",
            bd=0,
            padx=22,
            pady=9,
            cursor="hand2",
        )
        btn.pack(anchor="center")
        self._browse_btn = btn
        btn.bind("<Enter>", lambda _e: btn.configure(bg=ACCENT_HOVER))
        btn.bind("<Leave>", lambda _e: btn.configure(bg=ACCENT))

        drop_canvas.bind("<Configure>", self._redraw_dropzone)

        for widget in (drop_canvas, drop_card, icon_canvas, drop):
            widget.bind("<Button-1>", lambda _e: self._browse())
            widget.bind("<Enter>", lambda _e: self._set_hover(True))
            widget.bind("<Leave>", lambda _e: self._set_hover(False))
            self._enable_drop(widget)
        self._enable_drop(outer)
        self._enable_drop(self.root)

        style = self._ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(
            "Tracker.Horizontal.TProgressbar",
            troughcolor=SURFACE,
            background=ACCENT,
            bordercolor=DROP_BORDER,
            lightcolor=ACCENT,
            darkcolor=ACCENT,
            thickness=8,
        )
        self._progress_frame = tk.Frame(outer, bg=BG)
        self.progress = self._ttk.Progressbar(
            self._progress_frame,
            style="Tracker.Horizontal.TProgressbar",
            mode="determinate",
            maximum=100,
        )
        self.progress.pack(fill="x", pady=(18, 0))

        self._status_label = tk.Label(
            self._progress_frame,
            textvariable=self.status,
            bg=BG,
            fg=MUTED,
            wraplength=580,
            justify="center",
            font=("Segoe UI", 10),
        )
        self._status_label.pack(anchor="center", pady=(10, 0))

    @staticmethod
    def _draw_cloud_icon(canvas) -> None:
        canvas.delete("all")
        canvas.create_arc(
            10, 12, 32, 34, start=30, extent=170, style="arc", outline=ACCENT, width=2.4
        )
        canvas.create_arc(
            22, 8, 44, 30, start=0, extent=160, style="arc", outline=ACCENT, width=2.4
        )
        canvas.create_arc(
            6, 18, 22, 34, start=90, extent=180, style="arc", outline=ACCENT, width=2.4
        )
        canvas.create_arc(
            30, 16, 46, 34, start=-90, extent=180, style="arc", outline=ACCENT, width=2.4
        )
        canvas.create_line(14, 34, 21, 34, fill=ACCENT, width=2.4)
        canvas.create_line(31, 34, 38, 34, fill=ACCENT, width=2.4)
        canvas.create_line(26, 38, 26, 21, fill=ACCENT, width=2.6)
        canvas.create_line(20, 27, 26, 21, fill=ACCENT, width=2.6)
        canvas.create_line(32, 27, 26, 21, fill=ACCENT, width=2.6)

    def _redraw_dropzone(self, _event=None) -> None:
        if not hasattr(self, "_drop_canvas"):
            return
        c = self._drop_canvas
        w = max(c.winfo_width(), 420)
        h = max(c.winfo_height(), 220)
        c.delete("bg_rect")
        fill_color = DROP_HOVER_BG if self._hovered else DROP_BG
        border_color = DROP_HOVER_BORDER if self._hovered else DROP_BORDER
        rect_id = self._draw_rounded_rect(
            c,
            4,
            4,
            w - 4,
            h - 4,
            16,
            fill=fill_color,
            outline=border_color,
            width=2,
            dash=(7, 5),
        )
        c.itemconfig(rect_id, tags=("bg_rect",))
        c.tag_lower("bg_rect")
        c.coords(self._card_window, w // 2, h // 2)

    def _set_hover(self, hovered: bool) -> None:
        if self._hovered == hovered:
            return
        self._hovered = hovered
        bg_color = DROP_HOVER_BG if hovered else DROP_BG
        for w in (self._drop_card, self._icon_canvas, self._drop_label):
            try:
                w.configure(bg=bg_color)
            except Exception:
                pass
        self._redraw_dropzone()

    def _show_progress_area(self) -> None:
        if not self._progress_visible and hasattr(self, "_progress_frame"):
            self._progress_frame.pack(fill="x")
            self._progress_visible = True

    def _enable_drop(self, widget) -> None:
        try:
            from tkinterdnd2 import DND_FILES
        except Exception:
            return
        try:
            widget.drop_target_register(DND_FILES)
            widget.dnd_bind("<<Drop>>", self._on_drop)
        except Exception:
            return

    def _on_drop(self, event) -> None:
        raw = getattr(event, "data", "")
        try:
            listed = [str(path) for path in self.root.tk.splitlist(raw)]
        except Exception:
            listed = []
        files = parse_dropped_paths(raw)
        for path in listed:
            files.extend(parse_dropped_paths(path))
        seen: list[str] = []
        for path in files:
            if path not in seen:
                seen.append(path)
        if not seen:
            self._show_progress_area()
            self.status.set("Drop a ZIP containing your account history.")
            return
        self._choose(seen[0])

    def _browse(self) -> None:
        if self._busy:
            return
        from tkinter import filedialog

        path = filedialog.askopenfilename(
            title="Broker account history (XTB ZIP)",
            filetypes=[("ZIP archive", "*.zip"), ("All files", "*.*")],
        )
        if path:
            self._choose(path)

    def _choose(self, path: str) -> None:
        self.zip_path.set(str(path))
        self._drop_label.configure(text=Path(path).name)
        self._start(path)

    def _set_progress(self, fraction: float, message: str) -> None:
        self._show_progress_area()
        if self.progress is not None:
            self.progress["value"] = max(0, min(100, int(fraction * 100)))
        self.status.set(message)

    def _start(self, path: str) -> None:
        if self._busy:
            return
        self._busy = True
        self._show_progress_area()
        currency = self.currency.get()
        self._set_progress(0.02, "Calculating metrics and benchmark comparisons...")
        if self.progress is not None:
            self.progress.configure(mode="indeterminate")
            self.progress.start(12)

        def on_progress(fraction: float, message: str) -> None:
            def apply() -> None:
                if self.progress is not None and str(self.progress["mode"]) == "indeterminate":
                    self.progress.stop()
                    self.progress.configure(mode="determinate")
                self._set_progress(fraction, message)

            self.root.after(0, apply)

        def work() -> None:
            try:
                report = self.load_zip(
                    path,
                    currency=currency,
                    refresh_latest=True,
                    present=False,
                    on_progress=on_progress,
                )
            except Exception as exc:  # noqa: BLE001 — show the message in the window
                self.root.after(0, lambda error=exc: self._fail(error))
                return
            self.root.after(0, lambda: self._present(report))

        threading.Thread(target=work, daemon=True).start()

    def load_zip(
        self,
        path: str | Path,
        *,
        currency: str = "pln",
        use_cache: bool = True,
        refresh_latest: bool = True,
        present: bool = False,
        upload_root: Path | None = None,
        on_progress=None,
    ) -> Path:
        path = Path(path)
        if path.suffix.lower() != ".zip":
            raise ZipImportError("Select your account-history ZIP.")
        root = upload_root or (app_writable_root() / "data" / "uploads")
        work = root / uuid.uuid4().hex
        report = report_from_zip_path(
            path,
            work,
            currency=currency,
            use_cache=use_cache,
            refresh_latest=refresh_latest,
            on_progress=on_progress,
        )
        self.report_path = report
        if present:
            self._present(report)
        return report

    def _present(self, report: Path) -> None:
        self._busy = False
        self.report_path = report
        if self.progress is not None:
            try:
                self.progress.stop()
            except Exception:
                pass
            self.progress.configure(mode="determinate")
            self.progress["value"] = 100
        self.status.set("Opening report...")
        self.root.update_idletasks()
        try:
            self.root.withdraw()
            open_report_window(report)
        except Exception as exc:  # noqa: BLE001
            self.root.deiconify()
            self._fail(exc)
            return
        self.root.destroy()

    def _fail(self, exc: BaseException) -> None:
        self._busy = False
        if self.progress is not None:
            try:
                self.progress.stop()
            except Exception:
                pass
            self.progress.configure(mode="determinate")
            self.progress["value"] = 0
        message = str(exc).strip() or exc.__class__.__name__
        self._show_progress_area()
        self.status.set(message)
        try:
            from tkinter import messagebox

            messagebox.showerror("Report generation failed", message)
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="stock_portfolio_tracker.desktop",
        description="Import an XTB history ZIP and view your portfolio report.",
    )
    parser.add_argument("--currency", default="pln", choices=["pln", "usd", "eur"])
    parser.add_argument(
        "--zip", dest="zip_path", default=None, help="open this ZIP file on startup"
    )
    parser.add_argument(
        "--demo", action="store_true", help="Open the offline synthetic demo in the desktop window."
    )
    parser.add_argument("--check-install", metavar="JSON", help=argparse.SUPPRESS)
    parser.add_argument("--width", type=int, default=None, help="Initial window width.")
    parser.add_argument("--height", type=int, default=None, help="Initial window height.")
    parser.add_argument("--capture-ready", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.check_install:
        import io
        import json

        import pandas as pd
        import plotly
        import pyarrow
        from plotly.offline import get_plotlyjs

        _prepare_webview()
        payload = {"ok": False}
        try:
            buffer = io.BytesIO()
            pd.DataFrame({"value": [1.25]}).to_parquet(buffer)
            buffer.seek(0)
            assert pd.read_parquet(buffer).iloc[0, 0] == 1.25
            assert asset_path("assets", "app.ico").is_file()
            from datetime import datetime
            from zoneinfo import ZoneInfo

            assert datetime.now(ZoneInfo("Europe/Warsaw")).tzname() in {"CET", "CEST"}
            if is_frozen():
                from stock_portfolio_tracker.market_data import MarketData
                from stock_portfolio_tracker.parser import discover_export_files, load_accounts

                sample_dir = resource_root() / "examples"
                assert len(load_accounts(discover_export_files(sample_dir))) == 2
                assert not MarketData.from_examples(sample_dir).prices.empty
            assert len(get_plotlyjs()) > 100000
            if sys.platform == "win32":
                import webview.platforms.edgechromium  # noqa: F401
            elif sys.platform == "darwin":
                import webview.platforms.cocoa  # noqa: F401
            payload = {
                "ok": True,
                "python": sys.version,
                "plotly": plotly.__version__,
                "pyarrow": pyarrow.__version__,
            }
        except Exception as exc:
            payload["error"] = str(exc)
        Path(args.check_install).write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return 0 if payload["ok"] else 1

    ensure_app_cwd()

    if args.demo:
        from stock_portfolio_tracker.market_data import MarketData
        from stock_portfolio_tracker.report import generate_report

        sample_dir = resource_root() / "examples" if is_frozen() else Path("examples")
        report = generate_report(
            data_dir=sample_dir,
            output_dir="output/demo",
            currency=args.currency,
            market_data=MarketData.from_examples(sample_dir),
            refresh_latest=False,
        )
        open_report_window(
            report,
            width=args.width or 1280,
            height=args.height or 860,
            capture_ready=args.capture_ready,
        )
        return 0

    try:
        open_desktop_app(
            currency=args.currency,
            initial_zip=args.zip_path,
            width=args.width or 1120,
            height=args.height or 760,
            capture_ready=args.capture_ready,
        )
        return 0
    except Exception:
        app = AnalyzerApp()
        app.currency.set(args.currency)
        if args.zip_path:
            app.root.after(200, lambda: app._start(args.zip_path))
        app.root.mainloop()
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
