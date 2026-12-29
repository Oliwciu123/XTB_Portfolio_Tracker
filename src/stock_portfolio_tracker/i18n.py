"""Bilingual (English / Polish) UI strings and per-user UI preferences (theme, language, recent ZIP).

Default language is always English (``en``). Preferences are saved strictly under
``app_writable_root()`` (never committed or bundled into release archives).
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from stock_portfolio_tracker.paths import app_writable_root

SUPPORTED_LANGUAGES = ("en", "pl")
SUPPORTED_THEMES = ("light", "dark")


def normalize_language(lang: str | None) -> str:
    val = str(lang or "en").strip().lower()
    return "pl" if val.startswith("pl") else "en"


def normalize_theme(theme: str | None) -> str:
    val = str(theme or "light").strip().lower()
    return "dark" if val == "dark" else "light"


def _prefs_path() -> Path:
    return app_writable_root() / "ui_prefs.json"


def load_ui_prefs() -> dict[str, Any]:
    """Read local UI preferences (language, theme, last opened ZIP)."""
    defaults: dict[str, Any] = {
        "language": "en",
        "theme": "light",
        "last_zip_path": "",
        "last_zip_name": "",
        "last_zip_updated": "",
    }
    path = _prefs_path()
    if not path.is_file():
        return defaults
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            defaults["language"] = normalize_language(raw.get("language"))
            defaults["theme"] = normalize_theme(raw.get("theme"))
            defaults["last_zip_path"] = str(raw.get("last_zip_path") or "")
            defaults["last_zip_name"] = str(raw.get("last_zip_name") or "")
            defaults["last_zip_updated"] = str(raw.get("last_zip_updated") or "")
    except Exception:
        pass
    return defaults


def save_ui_prefs(
    *,
    language: str | None = None,
    theme: str | None = None,
    last_zip_path: str | None = None,
    last_zip_name: str | None = None,
    last_zip_updated: str | None = None,
) -> dict[str, Any]:
    """Update and persist local UI preferences."""
    prefs = load_ui_prefs()
    if language is not None:
        prefs["language"] = normalize_language(language)
    if theme is not None:
        prefs["theme"] = normalize_theme(theme)
    if last_zip_path is not None:
        prefs["last_zip_path"] = str(last_zip_path)
    if last_zip_name is not None:
        prefs["last_zip_name"] = str(last_zip_name)
    if last_zip_updated is not None:
        prefs["last_zip_updated"] = str(last_zip_updated)
    path = _prefs_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(prefs, indent=2, ensure_ascii=False), encoding="utf-8")
    return prefs


def record_last_zip(zip_path: str | Path, display_name: str | None = None) -> dict[str, Any]:
    """Remember the last successfully opened ZIP file locally."""
    resolved = Path(zip_path).resolve()
    name = (display_name or resolved.name).strip() or resolved.name
    return save_ui_prefs(
        last_zip_path=str(resolved),
        last_zip_name=name,
        last_zip_updated=time.strftime("%Y-%m-%d %H:%M"),
    )


def clear_last_zip() -> dict[str, Any]:
    return save_ui_prefs(last_zip_path="", last_zip_name="", last_zip_updated="")


def get_valid_last_zip() -> dict[str, str] | None:
    """Return last ZIP info only if the referenced archive still exists on disk."""
    prefs = load_ui_prefs()
    raw_path = prefs.get("last_zip_path") or ""
    if not raw_path:
        return None
    try:
        p = Path(raw_path)
        if not p.is_file():
            return None
    except OSError:
        return None
    return {
        "path": str(p),
        "name": str(prefs.get("last_zip_name") or p.name),
        "updated": str(prefs.get("last_zip_updated") or ""),
    }


# ---------------------------------------------------------------------------
# Full EN / PL UI Translation Dictionary
# ---------------------------------------------------------------------------

UI_STRINGS: dict[str, dict[str, str]] = {
    "en": {
        # Start screen
        "start_drop_heading": "Drop your history ZIP here",
        "start_choose_btn": "Choose file",
        "start_recent_label": "Last opened",
        "start_recent_open": "Open",
        "start_recent_clear": "Remove recent file",
        "start_loading": "Loading",
        "start_generating": "Generating report…",
        "start_opening": "Opening report…",
        "start_zip_error": "Select a .zip archive.",
        "start_fail": "Unable to generate the report.",
        # Header & navigation
        "accounts": "Accounts:",
        "as_of": "As of:",
        "period": "Period:",
        "days": "days",
        "currency": "Currency",
        "live_on": "Live updates: ON",
        "live_off": "Live updates: OFF",
        "about": "About",
        "hub": "Hub",
        "show_all": "Show all sections",
        "hide_all": "Single section",
        "theme_dark": "Dark",
        "theme_light": "Light",
        # 8 Hub / Dock modules
        "mod_overview": "Overview",
        "mod_deposits": "Deposits",
        "mod_benchmarks": "Benchmarks",
        "mod_holdings": "Positions",
        "mod_transactions": "Transactions",
        "mod_pit38": "PIT-38",
        "mod_analysis": "Stock Analysis",
        "mod_dcf": "Intrinsic Value",
        "mod_qual": "Soft Analysis",
        "mod_ai": "Portfolio AI Insights",
        # Sidebar & Editorial shell
        "sb_main_group": "Portfolio",
        "sb_tools_group": "Tools",
        "sb_settings": "Settings & Info",
        "sb_collapse": "Collapse sidebar",
        "sb_expand": "Expand sidebar",
        "sb_menu": "Menu",
        "ed_sub_overview": "Valuation, time-weighted performance, risk profile, and recent portfolio activity.",
        "ed_sub_holdings": "Open positions, allocation structure, analyst revisions, and company P&L.",
        "ed_sub_transactions": "Complete chronological statement of broker orders, cash flows, dividends, and taxes.",
        "ed_sub_deposits": "External capital inflows, monthly funding cadence, and peak contribution periods.",
        "ed_sub_benchmarks": "Portfolio return tracked against major equity indices and custom instruments.",
        "ed_sub_analysis": "25-point qualitative moat audit and dual-model intrinsic valuation (FCFF & Financial Equity).",
        "ed_sub_pit38": "Formal Polish PIT-38 estimate with FIFO cost basis, T+1/T+2 NBP rates, and UPO limits.",
        "ed_sub_ai": "Private financial research assistant grounded in your live holdings and risk profile.",
        "ed_daily_chg": "Daily change",
        "ed_summary_positions": "Open positions",
        "ed_summary_deposits": "Deposits recorded",
        "ed_summary_benchmarks": "Tracked benchmarks",
        "ed_alloc_title": "Asset allocation",
        "ed_alloc_tab_asset": "Assets",
        "ed_alloc_tab_sector": "Sectors",
        "ed_alloc_tab_region": "Regions",
        "ed_alloc_tab_currency": "Currency",
        "ed_recent_title": "Recent activity",
        "ed_view_all_tx": "All transactions →",
        "ed_no_tx": "No recorded transactions available.",
        "ed_pos_ledger": "Positions ledger",
        "ed_tx_title": "Transactions ledger",
        "ed_tx_search": "Search ticker, type, or comment...",
        "ed_tx_all_types": "All types",
        "ed_tx_buys": "Buy",
        "ed_tx_sells": "Sell",
        "ed_tx_deposits": "Deposit",
        "ed_tx_withdrawals": "Withdrawal",
        "ed_tx_dividends": "Dividend",
        "ed_tx_other": "Other",
        "ed_col_date": "Date",
        "ed_col_asset": "Asset",
        "ed_col_type": "Type",
        "ed_col_qty": "Qty",
        "ed_col_price": "Price",
        "ed_col_avg_cost": "Avg cost",
        "ed_col_cur_price": "Current price",
        "ed_col_mkt_val": "Market value",
        "ed_col_unr_pnl": "Unrealized P&L",
        "ed_col_ret": "Return",
        "ed_col_weight": "Weight",
        "ed_col_amount": "Amount",
        "ed_col_account": "Account",
        "ed_analyze_btn": "Analyze →",
        "ed_range_all": "ALL",
        # Overview
        "h_overview": "Portfolio Overview",
        "h_risk_monthly": "Risk & monthly returns",
        "kpi_nav": "Portfolio NAV",
        "kpi_pnl": "Profit / loss",
        "kpi_roi": "ROI",
        "kpi_contrib": "Gross contributions",
        "kpi_mwr": "MWR (XIRR)",
        "kpi_twr": "TWR",
        "kpi_fx_income": "FX & income",
        "risk_mdd": "Maximum drawdown",
        "risk_sharpe": "Sharpe ratio",
        "risk_vol": "Annualized volatility",
        "risk_alpha": "Annualized alpha",
        "risk_winrate": "Win rate",
        "risk_more": "More risk metrics",
        "risk_sortino": "Sortino ratio",
        "risk_beta": "Beta",
        "risk_calmar": "Calmar ratio",
        "risk_var95": "Daily VaR (95%)",
        "risk_pf": "Profit factor",
        "risk_best_m": "Best month",
        "risk_worst_m": "Worst month",
        # Deposits
        "h_deposits": "Deposits",
        "dep_in_scope": "Deposited in scope",
        "dep_avg_month": "Average active month",
        "dep_peak": "Highest deposit month",
        "dep_share": "Share of total history",
        "dep_years": "Years:",
        "dep_month": "Month:",
        "dep_all": "All",
        "dep_timeline": "Timeline",
        "dep_calendar": "By month",
        "dep_reset": "Reset",
        "h_dep_top10": "Top 10 deposit months",
        # Benchmarks
        "h_benchmarks": "Benchmarks",
        "bench_add": "+ Add",
        "export_csv": "Export CSV",
        "bench_placeholder": "Ticker (e.g. AAPL, SMH, XTB.WA)...",
        "bench_mode_roi": "ROI · Cash-flow",
        "bench_mode_twr": "TWR · Time-weighted",
        "bench_caption_roi": "Simulates investing your exact deposits and withdrawals into each benchmark (Return on contributed capital).",
        "bench_caption_twr": "Neutralizes deposit timing — compares pure portfolio Time-Weighted Return (TWR) against buy-and-hold benchmarks in the same currency.",
        # Holdings
        "h_allocation": "Portfolio allocation",
        "hold_invested": "Invested equities",
        "hold_cash": "Cash reserve",
        "hold_open": "Open holdings",
        "hold_sectors": "Sectors",
        "hold_regions": "Regions",
        "h_radar": "Earnings & Revisions Radar",
        "refresh": "Refresh",
        "h_company_pnl": "Company P&L",
        "filter_all": "All",
        "filter_gain": "Profitable",
        "filter_loss": "Loss",
        "filter_open": "Open",
        "filter_closed": "Closed",
        "search_ticker": "Search ticker...",
        # PIT-38
        "h_pit38": "PIT-38 estimate",
        "pit_year": "Year:",
        "pit_total": "Total PIT-38 tax payable",
        "pit_19": "19% tax due",
        "pit_div": "Dividend tax due",
        "pit_eq_sub": "Equity & CFD sales",
        "pit_div_sub": "Foreign dividends & UPO WHT",
        "pit_rounded": "rounded",
        "pit_exact": "exact",
        "pit_prior_loss": "prior loss",
        "pit_disclaimer": "Settlement T+1/T+2 · UPO 15% cap · IKE/IKZE & PL dividends excluded — verify with PIT-8C.",
        # DCF
        "dcf_badge": "Intrinsic Value · DCF",
        "dcf_holding": "Holding",
        "dcf_ticker_placeholder": "Ticker (e.g. GOOGL, XTB.WA)",
        "dcf_load": "Load Yahoo",
        "dcf_ai_btn": "AI Scenarios (Bear / Base / Bull)",
        "dcf_c1": "1. Company Financials & Years 1–2 Forecasts",
        "dcf_c2": "2. Years 3–N Fade & Terminal Value",
        "dcf_c3": "3. Cost of Capital (WACC) & Taxes",
        "dcf_c4": "4. Monte Carlo Uncertainty (Correlated 5,000 Paths)",
        "dcf_mc_title": "Monte Carlo Fair Value Distribution",
        "dcf_sens_title": "WACC × Terminal Growth Sensitivity",
        "dcf_bridge_title": "Enterprise Value → Equity Value Bridge",
        "dcf_cf_title": "Projected Free Cash Flow to Firm (FCFF)",
        # Soft Analysis
        "qual_badge": "Soft Analysis · 25 pts",
        "qual_load": "Load Data",
        "qual_load_data": "Load Data",
        "qual_questions": "Questions",
        "qual_web": "Web Search",
        "qual_web_search": "Web Search",
        "qual_ai_btn": "AI 25-Point Audit",
        "qual_ai_audit": "AI 25-Point Audit",
        "qual_save": "Save",
        "qual_notes": "Extra notes for AI (10-K / Scrab.com)",
        "qual_notes_title": "Extra notes for AI (10-K / Scrab.com)",
        "qual_notes_optional": "Optional",
        "qual_notes_placeholder": "Paste key notes, segment breakdown, or management commentary to include in the AI 25-point audit...",
        "qual_score_lbl": "Qualitative Moat Score",
        # AI Insights
        "ai_badge": "Portfolio AI Insights",
        "ai_engine": "Engine",
        "ai_model": "Model",
        "ai_lang": "Language",
        "ai_new_chat": "New chat",
        "ai_keys": "API Keys",
        "ai_send": "Send",
        "ai_placeholder": "Ask about your portfolio...",
        "ai_disclaimer": "Informational AI only — not financial or tax advice.",
        "save_png": "Save PNG",
        # Additional section labels
        "kpi_withdrawals": "withdrawals:",
        "kpi_annualized": "annualized:",
        "kpi_fee": "fee:",
        "kpi_inc": "inc:",
        "risk_vs": "vs",
        "risk_closed_lots": "closed lots",
        "dep_ops": "deposit operations",
        "dep_funded_months": "funded months",
        "dep_across": "across",
        "dep_lifetime": "lifetime:",
        "dep_no_ops": "No deposit operations available.",
        "dep_no_recorded": "no deposits recorded",
        "dep_rank": "Rank",
        "dep_month_col": "Month",
        "dep_deposits_col": "Deposits",
        "dep_total_col": "Total",
        "dep_share_col": "Share",
        "dep_scope": "Scope:",
        "dep_all_years": "All years",
        "dep_all_months": "All months",
        "dep_totaling": "totaling",
        "bench_choose": "Choose an index, ETF, or stock...",
        "bench_grp_portfolio": "Your portfolio",
        "bench_grp_indices": "Market indices",
        "bench_grp_etfs": "ETFs, bonds, commodities and crypto",
        "bench_grp_stocks": "Popular stocks (US / Europe / Warsaw)",
        "hold_of_portfolio": "of portfolio",
        "hold_open_short": "open",
        "hold_no_open": "No open equity holdings.",
        "hold_no_alloc": "No active allocation data.",
        "pit_all_years": "All years",
        "pit_ytd_est": "YTD estimate",
        "about_meta": "Report metadata",
        "about_generated": "Last generated (Poland)",
        "about_sources": "Data sources",
        "about_disclaimer_lbl": "Disclaimer",
        "about_disclaimer_txt": "For educational portfolio analysis only; not investment, legal, or tax advice.",
        "metric_eyebrow": "Indicator",
        "metric_this_portfolio": "This portfolio",
        "metric_learn_more": "Learn more",
        "guide_back": "← Back",
        "guide_prev": "Previous",
        "guide_next": "Next",
        "guide_kicker": "Indicator guide",
        "guide_measures": "What it measures",
        "guide_formula": "Formula",
        "guide_calc": "Calculation for this portfolio",
        "guide_example": "Simple example",
        "guide_ranges": "Reference ranges",
    },
    "pl": {
        # Start screen
        "start_drop_heading": "Upuść plik ZIP z historią tutaj",
        "start_choose_btn": "Wybierz plik",
        "start_recent_label": "Ostatni plik",
        "start_recent_open": "Otwórz",
        "start_recent_clear": "Usuń z ostatnich",
        "start_loading": "Wczytywanie",
        "start_generating": "Generowanie raportu…",
        "start_opening": "Otwieranie raportu…",
        "start_zip_error": "Wybierz archiwum .zip.",
        "start_fail": "Nie udało się wygenerować raportu.",
        # Header & navigation
        "accounts": "Konta:",
        "as_of": "Stan na:",
        "period": "Okres:",
        "days": "dni",
        "currency": "Waluta",
        "live_on": "Na żywo: WŁ.",
        "live_off": "Na żywo: WYŁ.",
        "about": "Info",
        "hub": "Start",
        "show_all": "Wszystkie sekcje",
        "hide_all": "Jedna sekcja",
        "theme_dark": "Ciemny",
        "theme_light": "Jasny",
        # 8 Hub / Dock modules
        "mod_overview": "Przegląd",
        "mod_deposits": "Wpłaty",
        "mod_benchmarks": "Benchmarki",
        "mod_holdings": "Pozycje",
        "mod_transactions": "Transakcje",
        "mod_pit38": "PIT-38",
        "mod_analysis": "Analiza spółek",
        "mod_dcf": "Wartość wewn.",
        "mod_qual": "Analiza miękka",
        "mod_ai": "Doradca AI",
        # Sidebar & Editorial shell
        "sb_main_group": "Portfel",
        "sb_tools_group": "Narzędzia",
        "sb_settings": "Ustawienia i info",
        "sb_collapse": "Zwiń panel boczny",
        "sb_expand": "Rozwiń panel boczny",
        "sb_menu": "Menu",
        "ed_sub_overview": "Wycena portfela, stopy zwrotu, profil ryzyka i ostatnia aktywność inwestycyjna.",
        "ed_sub_holdings": "Otwarte pozycje, struktura alokacji, rewizje analityków i wyniki spółek.",
        "ed_sub_transactions": "Pełny chronologiczny wyciąg operacji maklerskich, przepływów, dywidend i podatków.",
        "ed_sub_deposits": "Zewnętrzne wpłaty kapitału, rytm miesięczny oraz największe okresy zasilania.",
        "ed_sub_benchmarks": "Wynik portfela na tle głównych indeksów rynkowych i wybranych instrumentów.",
        "ed_sub_analysis": "25-punktowa analiza jakościowa oraz dwumodelowa wycena wewnętrzna (FCFF i Equity).",
        "ed_sub_pit38": "Formalny szacunek PIT-38 z kosztem FIFO, kursami NBP D−1 (T+1/T+2) i limitem UPO.",
        "ed_sub_ai": "Prywatny asystent analizy portfelowej oparty na Twoich bieżących pozycjach i ryzyku.",
        "ed_daily_chg": "Zmiana dzienna",
        "ed_summary_positions": "Otwarte pozycje",
        "ed_summary_deposits": "Liczba wpłat",
        "ed_summary_benchmarks": "Śledzone benchmarki",
        "ed_alloc_title": "Alokacja aktywów",
        "ed_alloc_tab_asset": "Spółki",
        "ed_alloc_tab_sector": "Sektory",
        "ed_alloc_tab_region": "Regiony",
        "ed_alloc_tab_currency": "Waluty",
        "ed_recent_title": "Ostatnia aktywność",
        "ed_view_all_tx": "Wszystkie transakcje →",
        "ed_no_tx": "Brak zarejestrowanych transakcji.",
        "ed_pos_ledger": "Zestawienie pozycji",
        "ed_tx_title": "Rejestr transakcji",
        "ed_tx_search": "Szukaj tickera, typu lub opisu...",
        "ed_tx_all_types": "Wszystkie typy",
        "ed_tx_buys": "Kupno",
        "ed_tx_sells": "Sprzedaż",
        "ed_tx_deposits": "Wpłata",
        "ed_tx_withdrawals": "Wypłata",
        "ed_tx_dividends": "Dywidenda",
        "ed_tx_other": "Inne",
        "ed_col_date": "Data",
        "ed_col_asset": "Aktywo",
        "ed_col_type": "Typ",
        "ed_col_qty": "Ilość",
        "ed_col_price": "Cena",
        "ed_col_avg_cost": "Śr. cena zakupu",
        "ed_col_cur_price": "Cena bieżąca",
        "ed_col_mkt_val": "Wartość rynkowa",
        "ed_col_unr_pnl": "Zysk/strata niezreal.",
        "ed_col_ret": "Zwrot",
        "ed_col_weight": "Udział",
        "ed_col_amount": "Kwota",
        "ed_col_account": "Konto",
        "ed_analyze_btn": "Analizuj →",
        "ed_range_all": "CAŁOŚĆ",
        # Overview
        "h_overview": "Przegląd portfela",
        "h_risk_monthly": "Ryzyko i miesięczne stopy zwrotu",
        "kpi_nav": "Wartość portfela",
        "kpi_pnl": "Zysk / strata",
        "kpi_roi": "ROI",
        "kpi_contrib": "Wpłaty brutto",
        "kpi_mwr": "MWR (XIRR)",
        "kpi_twr": "TWR",
        "kpi_fx_income": "FX i dywidendy",
        "risk_mdd": "Maks. obsunięcie",
        "risk_sharpe": "Wskaźnik Sharpe'a",
        "risk_vol": "Zmienność roczna",
        "risk_alpha": "Roczna alfa",
        "risk_winrate": "Skuteczność",
        "risk_more": "Więcej wskaźników ryzyka",
        "risk_sortino": "Wskaźnik Sortino",
        "risk_beta": "Beta",
        "risk_calmar": "Wskaźnik Calmara",
        "risk_var95": "Dzienny VaR (95%)",
        "risk_pf": "Profit factor",
        "risk_best_m": "Najlepszy miesiąc",
        "risk_worst_m": "Najgorszy miesiąc",
        # Deposits
        "h_deposits": "Wpłaty",
        "dep_in_scope": "Wpłacono w okresie",
        "dep_avg_month": "Średnio w miesiącu",
        "dep_peak": "Najwyższy miesiąc wpłat",
        "dep_share": "Udział w historii",
        "dep_years": "Lata:",
        "dep_month": "Miesiąc:",
        "dep_all": "Wszystkie",
        "dep_timeline": "Oś czasu",
        "dep_calendar": "Wg miesięcy",
        "dep_reset": "Reset",
        "h_dep_top10": "Top 10 miesięcy wpłat",
        # Benchmarks
        "h_benchmarks": "Benchmarki",
        "bench_add": "+ Dodaj",
        "export_csv": "Eksport CSV",
        "bench_placeholder": "Ticker (np. AAPL, SMH, XTB.WA)...",
        "bench_mode_roi": "ROI · Wpłaty",
        "bench_mode_twr": "TWR · Ważony czasem",
        "bench_caption_roi": "Symuluje inwestowanie Twoich rzeczywistych wpłat i wypłat w dany benchmark (zwrot od wpłaconego kapitału).",
        "bench_caption_twr": "Neutralizuje momenty wpłat — porównuje czysty zwrot ważony czasem (TWR) portfela z wynikami benchmarków w tej samej walucie.",
        # Holdings
        "h_allocation": "Alokacja portfela",
        "hold_invested": "Zainwestowane akcje",
        "hold_cash": "Gotówka",
        "hold_open": "Otwarte pozycje",
        "hold_sectors": "Sektory",
        "hold_regions": "Regiony",
        "h_radar": "Radar wyników i rewizji",
        "refresh": "Odśwież",
        "h_company_pnl": "Wynik wg spółek",
        "filter_all": "Wszystkie",
        "filter_gain": "Zysk",
        "filter_loss": "Strata",
        "filter_open": "Otwarte",
        "filter_closed": "Zamknięte",
        "search_ticker": "Szukaj tickera...",
        # PIT-38
        "h_pit38": "Szacunek PIT-38",
        "pit_year": "Rok:",
        "pit_total": "Łączny podatek PIT-38 do zapłaty",
        "pit_19": "Podatek 19% (akcje)",
        "pit_div": "Podatek od dywidend",
        "pit_eq_sub": "Sprzedaż akcji i CFD",
        "pit_div_sub": "Dywidendy zagr. (limit UPO 15%)",
        "pit_rounded": "po zaokrągleniu",
        "pit_exact": "dokładnie",
        "pit_prior_loss": "odl. strata",
        "pit_disclaimer": "Rozliczenie T+1/T+2 · limit UPO 15% · bez IKE/IKZE i polskich dywidend — zweryfikuj z PIT-8C.",
        # DCF
        "dcf_badge": "Wartość wewnętrzna · DCF",
        "dcf_holding": "Spółka",
        "dcf_ticker_placeholder": "Ticker (np. GOOGL, XTB.WA)",
        "dcf_load": "Pobierz Yahoo",
        "dcf_ai_btn": "Scenariusze AI (Bear / Base / Bull)",
        "dcf_c1": "1. Dane finansowe i prognozy (Lata 1–2)",
        "dcf_c2": "2. Wygaszanie (Lata 3–N) i wartość rezydualna",
        "dcf_c3": "3. Koszt kapitału (WACC) i podatki",
        "dcf_c4": "4. Symulacja Monte Carlo (5 000 ścieżek)",
        "dcf_mc_title": "Rozkład wartości wewnętrznej (Monte Carlo)",
        "dcf_sens_title": "Macierz wrażliwości WACC × Wzrost terminalny",
        "dcf_bridge_title": "Mostek Enterprise Value → Wartość dla akcjonariuszy",
        "dcf_cf_title": "Prognozowane wolne przepływy pieniężne (FCFF)",
        # Soft Analysis
        "qual_badge": "Analiza miękka · 25 pkt",
        "qual_load": "Pobierz dane",
        "qual_load_data": "Pobierz dane",
        "qual_questions": "Pytania",
        "qual_web": "Szukaj w sieci",
        "qual_web_search": "Szukaj w sieci",
        "qual_ai_btn": "Audyt AI (25 pkt)",
        "qual_ai_audit": "Audyt AI (25 pkt)",
        "qual_save": "Zapisz",
        "qual_notes": "Dodatkowe notatki dla AI (10-K / Scrab.com)",
        "qual_notes_title": "Dodatkowe notatki dla AI (10-K / Scrab.com)",
        "qual_notes_optional": "Opcjonalne",
        "qual_notes_placeholder": "Wklej notatki, podział segmentów lub komentarz zarządu, aby uwzględnić je w audycie 25 pkt...",
        "qual_score_lbl": "Ocena jakościowa (fosa)",
        # AI Insights
        "ai_badge": "Doradca AI portfela",
        "ai_engine": "Silnik",
        "ai_model": "Model",
        "ai_lang": "Język",
        "ai_new_chat": "Nowy czat",
        "ai_keys": "Klucze API",
        "ai_send": "Wyślij",
        "ai_placeholder": "Zapytaj o swój portfel...",
        "ai_disclaimer": "Analiza informacyjna AI — nie stanowi porady inwestycyjnej ani podatkowej.",
        "save_png": "Zapisz PNG",
        # Additional section labels
        "kpi_withdrawals": "wypłaty:",
        "kpi_annualized": "rocznie:",
        "kpi_fee": "prowizja:",
        "kpi_inc": "dyw.:",
        "risk_vs": "vs",
        "risk_closed_lots": "zamkniętych pozycji",
        "dep_ops": "operacji wpłat",
        "dep_funded_months": "aktywnych miesięcy",
        "dep_across": "w",
        "dep_lifetime": "łącznie:",
        "dep_no_ops": "Brak zarejestrowanych wpłat.",
        "dep_no_recorded": "brak wpłat",
        "dep_rank": "Poz.",
        "dep_month_col": "Miesiąc",
        "dep_deposits_col": "Wpłaty",
        "dep_total_col": "Suma",
        "dep_share_col": "Udział",
        "dep_scope": "Zakres:",
        "dep_all_years": "Wszystkie lata",
        "dep_all_months": "Wszystkie miesiące",
        "dep_totaling": "łącznie",
        "bench_choose": "Wybierz indeks, ETF lub spółkę...",
        "bench_grp_portfolio": "Twój portfel",
        "bench_grp_indices": "Indeksy rynkowe",
        "bench_grp_etfs": "ETF-y, obligacje, surowce i krypto",
        "bench_grp_stocks": "Popularne spółki (USA / Europa / GPW)",
        "hold_of_portfolio": "portfela",
        "hold_open_short": "otwarte",
        "hold_no_open": "Brak otwartych pozycji akcyjnych.",
        "hold_no_alloc": "Brak aktywnych danych o alokacji.",
        "pit_all_years": "Wszystkie lata",
        "pit_ytd_est": "szacunek YTD",
        "about_meta": "Metadane raportu",
        "about_generated": "Wygenerowano (Polska)",
        "about_sources": "Źródła danych",
        "about_disclaimer_lbl": "Zastrzeżenie",
        "about_disclaimer_txt": "Wyłącznie do edukacyjnej analizy portfela; nie stanowi porady inwestycyjnej, prawnej ani podatkowej.",
        "metric_eyebrow": "Wskaźnik",
        "metric_this_portfolio": "Ten portfel",
        "metric_learn_more": "Dowiedz się więcej",
        "guide_back": "← Powrót",
        "guide_prev": "Poprzedni",
        "guide_next": "Następny",
        "guide_kicker": "Przewodnik po wskaźniku",
        "guide_measures": "Co mierzy",
        "guide_formula": "Wzór",
        "guide_calc": "Obliczenie dla tego portfela",
        "guide_example": "Prosty przykład",
        "guide_ranges": "Zakresy referencyjne",
    },
}


def tr(lang: str, key: str) -> str:
    code = normalize_language(lang)
    table = UI_STRINGS.get(code, UI_STRINGS["en"])
    return table.get(key) or UI_STRINGS["en"].get(key, key)


def i18n_bundle() -> dict[str, dict[str, str]]:
    return UI_STRINGS
