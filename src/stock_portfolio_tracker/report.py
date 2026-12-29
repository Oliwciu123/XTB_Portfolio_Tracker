"""Professional interactive HTML report for the XTB portfolio.

``generate_report()`` is the single entry point: it loads XLSX/CSV exports,
computes every metric and renders a self-contained ``report.html`` with
interactive Plotly charts with Plotly.js embedded for offline viewing.
"""

from __future__ import annotations

import html as html_lib
import json
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs

from stock_portfolio_tracker import __version__
from stock_portfolio_tracker.agy_bridge import DEFAULT_AGY_MODEL, FALLBACK_AGY_MODELS
from stock_portfolio_tracker.ai_advisor import (
    ADVISOR_SYSTEM_PROMPT,
    AVAILABLE_GEMINI_MODELS,
    DEFAULT_GEMINI_MODEL,
    ai_config_status,
    ask_portfolio_ai_question,
    build_demo_chat_sample,
    build_holdings_structure_data,
    build_portfolio_ai_context,
)
from stock_portfolio_tracker.attribution import FxAttribution, compute_fx_attribution
from stock_portfolio_tracker.benchmark import (
    BENCHMARK_TICKERS,
    benchmark_in_currency,
    build_benchmark_suite,
    build_deposit_benchmark,
    instrument_currency,
)
from stock_portfolio_tracker.cash import income_by_currency
from stock_portfolio_tracker.charts import (
    BENCHMARK_META,
    MONTH_LABELS,
    PLOTLY_SHOW_CONFIG,
    _format_decimal,
    build_return_comparison_figure,
    build_twr_comparison_figure,
    plot_company_pnl,
    plot_monthly_deposits,
    plot_monthly_returns_heatmap,
    plot_nav_with_deposits,
    prepare_return_comparison_data,
    prepare_twr_comparison_data,
)
from stock_portfolio_tracker.company_analysis_ui import (
    COMPANY_ANALYSIS_CSS,
    COMPANY_ANALYSIS_SCRIPT,
    build_company_analysis_panel,
)
from stock_portfolio_tracker.dcf import build_initial_dcf_catalog, fetch_dcf_fundamentals
from stock_portfolio_tracker.dcf_ui import DCF_CSS, DCF_SCRIPT, render_dcf_section_html
from stock_portfolio_tracker.definitions import METRIC_DEFINITIONS, definitions_json_map
from stock_portfolio_tracker.editorial_theme import (
    EDITORIAL_CSS,
    EDITORIAL_PALETTE,
    EDITORIAL_SCRIPT,
    build_nav_sparkline_svg,
    build_overview_alloc_and_activity_html,
    build_overview_summary_strip_html,
    build_positions_ledger_html,
    build_section_meta_json,
    build_transactions_section_html,
)
from stock_portfolio_tracker.enrichment import build_demo_radar, fetch_earnings_revisions_radar
from stock_portfolio_tracker.flows import (
    analyze_conversion_losses,
    attach_deposits_to_nav,
    conversion_summary,
    extract_deposit_operations,
    top_deposit_months,
)
from stock_portfolio_tracker.fx import fetch_fx_rates
from stock_portfolio_tracker.i18n import (
    i18n_bundle,
    normalize_language,
    normalize_theme,
    tr,
)
from stock_portfolio_tracker.indicator_guides import build_indicator_guides
from stock_portfolio_tracker.market_data import MarketData
from stock_portfolio_tracker.metrics import company_pnl_summary, format_company_pnl_table
from stock_portfolio_tracker.models import Account
from stock_portfolio_tracker.parser import discover_export_files, load_accounts
from stock_portfolio_tracker.paths import asset_path
from stock_portfolio_tracker.portfolio import build_nav_series
from stock_portfolio_tracker.prices import fetch_benchmarks, xtb_to_yahoo
from stock_portfolio_tracker.qualitative import (
    build_initial_qualitative_catalog,
    fetch_qualitative_evidence,
)
from stock_portfolio_tracker.qualitative_ui import (
    QUAL_CSS,
    QUAL_SCRIPT,
    render_qualitative_section_html,
)
from stock_portfolio_tracker.returns import (
    ReturnMeasures,
    compute_return_measures,
    twr_daily_returns,
)
from stock_portfolio_tracker.risk import RiskStats, compute_risk_stats, resolve_risk_free_rate
from stock_portfolio_tracker.sectors import enrich_positions_with_sectors, sector_allocation
from stock_portfolio_tracker.tax import Pit38Report, compute_pit38_report, compute_trade_stats


@lru_cache(maxsize=1)
def _plotly_bundle() -> str:
    return get_plotlyjs()


@dataclass
class ReportData:
    accounts: list[Account]
    nav: pd.DataFrame
    positions: pd.DataFrame
    sector_alloc: pd.DataFrame
    measures: ReturnMeasures
    risk: RiskStats
    attribution: FxAttribution
    twr_returns: pd.Series
    benchmarks: dict[str, pd.Series]
    conversion_losses: pd.DataFrame
    conversion_stats: dict[str, float]
    income: pd.DataFrame
    currency: str
    benchmark_levels: dict[str, pd.Series] = field(default_factory=dict)
    company_pnl: pd.DataFrame = field(default_factory=pd.DataFrame)
    deposit_ops: pd.DataFrame = field(default_factory=pd.DataFrame)
    pit38: Pit38Report | None = None
    trade_stats: dict[str, object] = field(default_factory=dict)
    custom_benchmarks: dict[str, dict[str, object]] = field(default_factory=dict)
    is_demo: bool = False
    ai_analysis: dict[str, object] | None = None
    radar: dict[str, object] | None = None
    dcf_fundamentals: dict[str, dict[str, object]] = field(default_factory=dict)
    qual_evidence: dict[str, dict[str, object]] = field(default_factory=dict)


def build_custom_benchmark_payload(
    accounts: list[Account],
    nav: pd.DataFrame,
    ticker_input: str,
    currency: str = "pln",
    use_cache: bool = True,
    refresh_latest: bool = True,
    index_series: pd.Series | None = None,
) -> dict[str, object]:
    """Simulate a deposit-matched benchmark for any Yahoo Finance / XTB ticker and format for Plotly."""
    raw = (ticker_input or "").strip().upper()
    if not raw:
        raise ValueError("Enter an instrument symbol, such as AAPL, NVDA, or BTC-USD.")
    import re

    if not re.fullmatch(r"[A-Z0-9^][A-Z0-9.^=_-]{0,39}", raw):
        raise ValueError("Invalid ticker. Use a Yahoo Finance symbol, such as XTB.WA or BTC-USD.")

    yf_ticker = xtb_to_yahoo(raw)
    if index_series is None:
        start = (nav.index[0] - pd.Timedelta(days=7)).date().isoformat()
        end = (nav.index[-1] + pd.Timedelta(days=1)).date().isoformat()
        fetched = fetch_benchmarks(
            [yf_ticker],
            start=start,
            end=end,
            use_cache=use_cache,
            refresh_latest=refresh_latest,
        )
        index_series = fetched.get(yf_ticker, pd.Series(dtype=float))

    if index_series is None or index_series.dropna().empty:
        raise ValueError(f"No historical data found for symbol '{raw}' ({yf_ticker}).")

    key = f"custom_{yf_ticker.lower().replace('^', '').replace('-', '_').replace('.', '_')}"
    quote_ccy = instrument_currency(yf_ticker)
    fx_start = (nav.index[0] - pd.Timedelta(days=7)).date().isoformat()
    fx_end = (nav.index[-1] + pd.Timedelta(days=1)).date().isoformat()
    fx = fetch_fx_rates(start=fx_start, end=fx_end, use_cache=use_cache)
    sim_series = build_deposit_benchmark(
        accounts,
        nav.index,
        currency=currency,
        ticker=yf_ticker,
        series_name=key,
        use_cache=use_cache,
        refresh_latest=refresh_latest,
        index_series=index_series,
        fx=fx,
        quote_currency=quote_ccy,
    )
    if sim_series.dropna().empty:
        raise ValueError(
            f"History for '{raw}' does not cover the full portfolio period, or FX rates are missing."
        )

    comp = prepare_return_comparison_data(nav, {key: sim_series}, currency=currency)
    monthly = comp.benchmarks_monthly[key]
    final_ret = float(comp.final_returns[key])
    levels_ccy = benchmark_in_currency(index_series, quote_ccy, currency, fx)
    twr_comp = prepare_twr_comparison_data(
        nav, twr_daily_returns(nav, currency), {key: levels_ccy}, currency=currency
    )
    twr_series = twr_comp.benchmarks_monthly[key]
    twr_final = float(twr_comp.final_returns[key])
    label = raw if raw == yf_ticker else f"{raw} ({yf_ticker})"

    return {
        "key": key,
        "ticker": raw,
        "yf_ticker": yf_ticker,
        "label": label,
        "x": [pd.Timestamp(ts).strftime("%Y-%m-%d") for ts in monthly.index],
        "y": [round(float(v), 2) for v in monthly.tolist()],
        "final_return": round(final_ret, 2),
        "trace_name": f"{label} ({_format_decimal(final_ret)}%)",
        "twr_x": [pd.Timestamp(ts).strftime("%Y-%m-%d") for ts in twr_series.index],
        "twr_y": [round(float(v), 2) if pd.notna(v) else None for v in twr_series.tolist()],
        "twr_final_return": round(twr_final, 2) if pd.notna(twr_final) else None,
        "twr_trace_name": f"{label} ({_format_decimal(twr_final)}%)",
    }


# ---------------------------------------------------------------------------
# Data collection
# ---------------------------------------------------------------------------


def collect_report_data(
    accounts: list[Account],
    currency: str = "pln",
    use_cache: bool = True,
    refresh_latest: bool = True,
    on_progress: Callable[[float, str], None] | None = None,
    market_data: MarketData | None = None,
    fetch_radar: bool = True,
) -> ReportData:
    currency = currency.lower()

    def progress(fraction: float, message: str) -> None:
        if on_progress is not None:
            on_progress(fraction, message)

    progress(0.35, "Fetching prices and exchange rates...")
    dates = [tx.timestamp for account in accounts for tx in account.transactions]
    if not dates:
        raise ValueError("No transactions found. Import the complete XTB cash-operation history.")
    fx = (
        market_data.fx
        if market_data is not None
        else fetch_fx_rates(
            start=(pd.Timestamp(min(dates)) - pd.Timedelta(days=7)).date().isoformat(),
            use_cache=use_cache,
            refresh_latest=refresh_latest,
        )
    )
    nav_kwargs = (
        {"prices": market_data.prices, "quote_currencies": market_data.quote_currencies}
        if market_data is not None
        else {}
    )
    nav, _, positions = build_nav_series(
        accounts, use_cache=use_cache, live_prices=refresh_latest, fx=fx, **nav_kwargs
    )
    progress(0.55, "Calculating cash flows and returns...")
    nav = attach_deposits_to_nav(nav, accounts, use_cache=use_cache, fx=fx)
    if market_data is None:
        positions = enrich_positions_with_sectors(positions)
    elif not positions.empty:
        positions = positions.assign(
            sector=positions["symbol"].map(market_data.sectors).fillna("Unknown")
        )

    measures = compute_return_measures(accounts, nav, currency, fx=fx, use_cache=use_cache)
    twr_returns = twr_daily_returns(nav, currency)
    attribution = compute_fx_attribution(accounts, nav, fx=fx, use_cache=use_cache)

    progress(0.68, "Comparing benchmarks...")
    start = (
        ((twr_returns.index[0] if not twr_returns.empty else nav.index[0]) - pd.Timedelta(days=7))
        .date()
        .isoformat()
    )
    end = (nav.index[-1] + pd.Timedelta(days=1)).date().isoformat()
    index_levels = (
        market_data.benchmarks
        if market_data is not None
        else fetch_benchmarks(
            list(BENCHMARK_TICKERS.values()),
            start=start,
            end=end,
            use_cache=use_cache,
            refresh_latest=refresh_latest,
        )
    )
    benchmark_specs = (
        {key: key for key in index_levels} if market_data is not None else BENCHMARK_TICKERS
    )
    rf_annual, rf_source = resolve_risk_free_rate(
        currency,
        use_live=(market_data is None and refresh_latest),
        use_cache=use_cache,
    )
    benchmark_levels = {
        key: benchmark_in_currency(
            index_levels.get(ticker, pd.Series(dtype=float)),
            market_data.benchmark_currencies.get(key, "USD") if market_data else "USD",
            currency,
            fx,
        )
        for key, ticker in benchmark_specs.items()
    }
    risk = compute_risk_stats(
        twr_returns,
        benchmarks={BENCHMARK_META[key][0]: levels for key, levels in benchmark_levels.items()},
        risk_free_annual=rf_annual,
        risk_free_source=rf_source,
    )

    benchmarks = (
        {
            key: build_deposit_benchmark(
                accounts,
                nav.index,
                currency,
                index_series=levels,
                fx=fx,
                series_name=key,
                quote_currency=market_data.benchmark_currencies.get(key, "USD"),
            )
            for key, levels in index_levels.items()
        }
        if market_data is not None
        else build_benchmark_suite(
            accounts,
            nav.index,
            currency=currency,
            use_cache=use_cache,
            refresh_latest=refresh_latest,
            fx=fx,
            indices=index_levels,
        )
    )

    conversion_losses = analyze_conversion_losses(accounts, fx=fx)
    company_pnl = company_pnl_summary(
        accounts, positions, currency=currency, fx_row=fx.iloc[-1], use_cache=use_cache
    )
    deposit_ops = extract_deposit_operations(
        accounts, currency=currency, fx=fx, use_cache=use_cache
    )
    pit38 = compute_pit38_report(
        accounts,
        fx=fx,
        splits=nav.attrs.get("splits"),
        use_cache=use_cache,
        allow_boundary_fallback=True,
        last_date=nav.index[-1] if not nav.empty else None,
    )
    trade_stats = compute_trade_stats(pit38)

    custom_benchmarks: dict[str, dict[str, object]] = {}
    is_demo = market_data.synthetic if market_data is not None else False
    radar: dict[str, object] | None = None
    dcf_fundamentals: dict[str, dict[str, object]] = {}
    qual_evidence: dict[str, dict[str, object]] = {}
    if market_data is not None:
        radar = build_demo_radar(positions, currency=currency)
    elif fetch_radar and not positions.empty:
        progress(0.80, "Refreshing market radar & company fundamentals...")
        try:
            radar = fetch_earnings_revisions_radar(
                positions,
                currency=currency,
                use_cache=use_cache,
                force_refresh=bool(refresh_latest),
            )
        except Exception:
            radar = None

        # Pre-load DCF fundamentals & Soft Analysis evidence (names, logos, R&D, margins, 2Y estimates)
        # automatically on startup so DCF and Soft Analysis open immediately with live company data.
        equity_syms: list[str] = []
        try:
            grouped_pos = (
                positions.groupby("symbol", as_index=False)
                .agg(
                    sector=("sector", "first")
                    if "sector" in positions.columns
                    else ("currency", lambda _: "Unknown"),
                    market_value=("market_value", "sum"),
                )
                .sort_values("market_value", ascending=False)
            )
            for _, r in grouped_pos.iterrows():
                sym = str(r["symbol"]).strip().upper()
                sec = str(r["sector"] or "Unknown")
                if sym and "etf" not in sec.lower() and sym not in equity_syms:
                    equity_syms.append(sym)
                if len(equity_syms) >= 12:
                    break
        except Exception:
            equity_syms = []

        if equity_syms:

            def _preload_one(
                sym: str,
            ) -> tuple[str, dict[str, object] | None, dict[str, object] | None]:
                d_res: dict[str, object] | None = None
                q_res: dict[str, object] | None = None
                try:
                    d_res = fetch_dcf_fundamentals(sym, use_cache=use_cache, force_refresh=False)
                except Exception:
                    d_res = None
                try:
                    q_res = fetch_qualitative_evidence(
                        sym, use_cache=use_cache, force_refresh=False
                    )
                except Exception:
                    q_res = None
                return sym, d_res, q_res

            with ThreadPoolExecutor(max_workers=4) as pool:
                for sym, d_res, q_res in pool.map(_preload_one, equity_syms):
                    if isinstance(d_res, dict):
                        dcf_fundamentals[sym] = d_res
                    if isinstance(q_res, dict):
                        qual_evidence[sym] = q_res

    progress(0.88, "Building the report...")

    return ReportData(
        accounts=accounts,
        nav=nav,
        positions=positions,
        sector_alloc=sector_allocation(positions),
        measures=measures,
        risk=risk,
        attribution=attribution,
        twr_returns=twr_returns,
        benchmarks=benchmarks,
        benchmark_levels=benchmark_levels,
        conversion_losses=conversion_losses,
        conversion_stats=conversion_summary(conversion_losses),
        income=income_by_currency(accounts),
        currency=currency,
        company_pnl=company_pnl,
        deposit_ops=deposit_ops,
        pit38=pit38,
        trade_stats=trade_stats,
        custom_benchmarks=custom_benchmarks,
        is_demo=is_demo,
        radar=radar,
        dcf_fundamentals=dcf_fundamentals,
        qual_evidence=qual_evidence,
    )


# ---------------------------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------------------------


def _fmt_num(value: float | None, decimals: int = 2) -> str:
    if value is None or pd.isna(value):
        return "—"
    return f"{value:,.{decimals}f}"


def _fmt_pct(value: float | None, decimals: int = 2, sign: bool = True) -> str:
    if value is None or pd.isna(value):
        return "—"
    pattern = f"{{:+.{decimals}f}}%" if sign else f"{{:.{decimals}f}}%"
    return pattern.format(value * 100)


_FIXED_CHARTS = {"chart-monthly", "chart-pnl", "chart-deposits"}
_HOVER_KIND = {
    "chart-nav": "money-time",
    "chart-benchmark": "pct-time",
    "chart-deposits": "money-category",
    "chart-monthly": "heatmap-pct",
    "chart-pnl": "money-hbar",
}


def _silence_native_hover(fig: go.Figure) -> go.Figure:
    """Drop Plotly's own hover label. The report draws one custom card instead."""
    if fig.data:
        fig.update_traces(hoverinfo="none")
    return fig


def _report_figure(fig: go.Figure, plot_id: str | None = None) -> go.Figure:
    fig = go.Figure(fig)
    fig.update_layout(width=None, autosize=True, title_text="", margin_t=24)
    fig.update_xaxes(showgrid=False)
    fig.update_yaxes(showgrid=False)
    _silence_native_hover(fig)
    if plot_id in _FIXED_CHARTS:
        fig.update_layout(dragmode=False)
        fig.update_xaxes(fixedrange=True)
        fig.update_yaxes(fixedrange=True)
    return fig


_CHART_TITLE_PL: dict[str, str] = {
    "Portfolio NAV and contributions": "Wartość portfela i wpłaty",
    "Monthly deposits": "Wpłaty miesięczne",
    "Monthly returns": "Miesięczne stopy zwrotu",
    "Return on contributed capital": "Zwrot od wpłaconego kapitału (ROI)",
    "Time-Weighted Return (TWR) vs benchmarks": "Zwrot ważony czasem (TWR) vs benchmarki",
    "Return comparison": "Porównanie stóp zwrotu",
    "Portfolio vs benchmarks": "Portfel vs benchmarki",
    "Company P&L": "Wynik wg spółek",
}


def _chart_heading(fig: go.Figure, lang: str = "en") -> str:
    import re

    raw = re.split(r"<br\s*/?>", fig.layout.title.text or "", maxsplit=1)[0]
    plain = html_lib.unescape(re.sub(r"<[^>]+>", "", raw))
    if normalize_language(lang) == "pl":
        for en_prefix, pl_prefix in _CHART_TITLE_PL.items():
            if plain.startswith(en_prefix):
                plain = pl_prefix + plain[len(en_prefix) :]
                break
    title = html_lib.escape(plain)
    return f"<div class='chart-heading'><h3>{title}</h3></div>"


def _fig_html(fig: go.Figure, plot_id: str | None = None) -> str:
    fig = _report_figure(fig, plot_id)
    config = dict(PLOTLY_SHOW_CONFIG)
    if plot_id in _FIXED_CHARTS:
        config.update(scrollZoom=False, doubleClick=False)
    html = fig.to_html(full_html=False, include_plotlyjs=False, config=config, div_id=plot_id)
    kind = _HOVER_KIND.get(plot_id or "", "auto")
    if plot_id:
        html = html.replace(
            f'id="{plot_id}"',
            f'id="{plot_id}" data-hover-kind="{kind}"',
            1,
        )
    return html


def _mathjax_bundle() -> str:
    return asset_path("assets", "mathjax", "tex-svg.js").read_text(encoding="utf-8")


def _chart(
    fig: go.Figure, extra_class: str = "", plot_id: str | None = None, lang: str = "en"
) -> str:
    lang = normalize_language(lang)
    cls = f"chart {extra_class}".strip()
    controls = ""
    if plot_id:
        if plot_id in ("chart-nav", "chart-benchmark"):
            all_lbl = tr(lang, "dep_all")
            controls += (
                "<div class='chart-ranges' role='group' aria-label='Time range'>"
                + "".join(
                    f"<button type='button' class='{'active' if period == 'all' else ''}' data-chart-range='{period}'>{label}</button>"
                    for period, label in (
                        ("1d", "1D"),
                        ("1w", "1W"),
                        ("1m", "1M"),
                        ("3m", "3M"),
                        ("6m", "6M"),
                        ("ytd", "YTD"),
                        ("1y", "1Y"),
                        ("3y", "3Y"),
                        ("5y", "5Y"),
                        ("all", all_lbl),
                    )
                )
                + "</div>"
            )
        controls += "<div class='chart-actions'>"
        controls += (
            f"<button type='button' data-chart-export>{html_lib.escape(tr(lang, 'save_png'))}</button>"
            "</div>"
        )
        controls = f"<div class='chart-controls' data-chart-target='{plot_id}'>{controls}</div>"
    header = f"<div class='chart-header'>{_chart_heading(fig, lang=lang)}{controls}</div>"
    return f"<div class='{cls}' data-chart-box='{plot_id or ''}'>{header}{_fig_html(fig, plot_id)}</div>"


def _table_html(
    frame: pd.DataFrame,
    float_decimals: int = 2,
    table_id: str = "",
    preview_limit: int = 10,
) -> str:
    if frame.empty:
        return "<p class='muted'>No data available.</p>"
    formatted = frame.copy()
    for column in formatted.columns:
        if pd.api.types.is_float_dtype(formatted[column]):
            formatted[column] = formatted[column].map(lambda v: _fmt_num(v, float_decimals))
    id_attr = f" id='{table_id}'" if table_id else ""
    table = formatted.to_html(index=False, classes="data", border=0, escape=True, na_rep="—")
    if id_attr:
        table = table.replace("<table ", f"<table{id_attr} ", 1)
    limit_attr = (
        f" data-preview-limit='{preview_limit}'" if preview_limit > 0 else " data-no-collapse='1'"
    )
    return f"<div class='table-wrap'{limit_attr}>{table}</div>"


def _tone(value: float | None) -> str:
    if value is None:
        return "neutral"
    return "pos" if value >= 0 else "neg"


def _stat_card(
    label: str,
    value: str,
    sub: str = "",
    tone: str = "neutral",
    big: bool = False,
    metric_key: str | None = None,
    card_id: str = "",
    extra_cls: str = "",
    extra_html: str = "",
) -> str:
    size = " stat-big" if big else ""
    cls_tail = f" {extra_cls}" if extra_cls else ""
    id_attr = f" id='{html_lib.escape(card_id)}'" if card_id else ""
    sub_html = f"<div class='stat-sub'>{html_lib.escape(sub)}</div>" if sub else ""
    if metric_key and metric_key in METRIC_DEFINITIONS:
        esc_label = html_lib.escape(label)
        esc_key = html_lib.escape(metric_key)
        label_html = (
            f"<div class='stat-label-row'>"
            f"<span class='stat-label'>{esc_label}</span>"
            f"<button type='button' class='metric-info-btn' data-metric-key='{esc_key}' "
            f"aria-label='Explain {esc_label}' aria-haspopup='dialog' aria-expanded='false'>i</button>"
            f"</div>"
        )
    else:
        label_html = f"<div class='stat-label'>{html_lib.escape(label)}</div>"
    return (
        f"<div{id_attr} class='stat{size} stat-{tone}{cls_tail}'>"
        f"{label_html}"
        f"<div class='stat-value'>{html_lib.escape(value)}</div>"
        f"{sub_html}"
        f"{extra_html}"
        f"</div>"
    )


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------


def _fx_income_kpi_card(data: ReportData, lang: str = "en") -> str:
    """Single concise Overview stat summarizing FX gain, conversion fees, and net dividends/interest."""
    lang = normalize_language(lang)
    fx_gain = float(data.attribution.fx_gain_pln or 0.0)
    fx_fee = float(data.conversion_stats.get("total_loss_pln", 0.0) or 0.0)
    inc_parts: list[str] = []
    if data.income is not None and not data.income.empty:
        for _, row in data.income.iterrows():
            net_val = float(row.get("net_income", 0.0) or 0.0)
            if abs(net_val) >= 0.01:
                ccy = str(row.get("currency", "")).upper()
                inc_parts.append(f"{_fmt_num(net_val, 0)} {ccy}")
    inc_text = ", ".join(inc_parts[:2]) if inc_parts else "0"
    sub = f"{tr(lang, 'kpi_fee')} {_fmt_num(fx_fee)} PLN · {tr(lang, 'kpi_inc')} {inc_text}"
    return _stat_card(
        tr(lang, "kpi_fx_income"),
        f"{_fmt_num(fx_gain)} PLN",
        sub,
        _tone(fx_gain),
        metric_key="fx_gain",
        card_id="kpi-fx-income",
        extra_cls="kpi-secondary kpi-fx-income",
    )


def _kpi_section(data: ReportData, lang: str = "en") -> str:
    lang = normalize_language(lang)
    measures = data.measures
    currency = measures.currency
    nav_spark = build_nav_sparkline_svg(data)
    hero_cards = [
        _stat_card(
            tr(lang, "kpi_nav"),
            f"{_fmt_num(measures.final_value)} {currency}",
            "",
            big=True,
            metric_key="nav",
            extra_cls="kpi-hero kpi-nav",
            extra_html=nav_spark,
        ),
        _stat_card(
            tr(lang, "kpi_pnl"),
            f"{_fmt_num(measures.gain)} {currency}",
            "",
            _tone(measures.gain),
            big=True,
            metric_key="profit_loss",
            extra_cls="kpi-hero kpi-pnl",
        ),
        _stat_card(
            tr(lang, "kpi_roi"),
            _fmt_pct(measures.roi),
            "",
            _tone(measures.roi),
            big=True,
            metric_key="roi",
            extra_cls="kpi-hero kpi-roi",
        ),
    ]
    secondary_cards = [
        _stat_card(
            tr(lang, "kpi_contrib"),
            f"{_fmt_num(measures.invested)} {currency}",
            f"{tr(lang, 'kpi_withdrawals')} {_fmt_num(measures.withdrawn)} {currency}",
            metric_key="contributions",
            extra_cls="kpi-secondary",
        ),
        _stat_card(
            tr(lang, "kpi_mwr"),
            _fmt_pct(measures.mwr),
            f"{tr(lang, 'kpi_annualized')} {_fmt_pct(measures.xirr)}",
            _tone(measures.mwr),
            metric_key="mwr_xirr",
            extra_cls="kpi-secondary",
        ),
        _stat_card(
            tr(lang, "kpi_twr"),
            _fmt_pct(measures.twr),
            f"{tr(lang, 'kpi_annualized')} {_fmt_pct(measures.twr_annualized)}",
            _tone(measures.twr),
            metric_key="twr",
            extra_cls="kpi-secondary",
        ),
        _fx_income_kpi_card(data, lang=lang),
    ]
    return (
        "<div class='kpi-stack'>"
        "<div class='stat-grid kpi kpi-hero-row'>"
        + "".join(hero_cards)
        + "</div>"
        + "<div class='stat-grid kpi kpi-secondary-row'>"
        + "".join(secondary_cards)
        + "</div>"
        + "</div>"
    )


def _risk_cards_html(
    risk: RiskStats, trade_stats: dict[str, object] | None = None, lang: str = "en"
) -> str:
    lang = normalize_language(lang)
    drawdown_period = (
        f"{risk.max_drawdown_start} → {risk.max_drawdown_end}"
        if risk.max_drawdown_start and risk.max_drawdown_end
        else ""
    )
    primary_bench = next(
        (b for b in risk.benchmarks if b.beta is not None or b.alpha_annual is not None),
        risk.benchmarks[0] if risk.benchmarks else None,
    )
    alpha_val = primary_bench.alpha_annual if primary_bench else None
    beta_val = primary_bench.beta if primary_bench else None
    bench_name = primary_bench.name if primary_bench else "S&P 500 TR"
    has_closed_lots = bool(trade_stats and int(trade_stats.get("closed_lots", 0) or 0) > 0)

    mdd_card = _stat_card(
        tr(lang, "risk_mdd"),
        _fmt_pct(risk.max_drawdown),
        drawdown_period,
        _tone(risk.max_drawdown),
        metric_key="max_drawdown",
        extra_cls="risk-key",
    )
    rf_sub = f"rf {risk.risk_free_annual * 100:.2f}%" if risk.risk_free_annual else ""
    sharpe_card = _stat_card(
        tr(lang, "risk_sharpe"),
        _fmt_num(risk.sharpe),
        rf_sub,
        metric_key="sharpe",
        extra_cls="risk-key",
    )
    vol_card = _stat_card(
        tr(lang, "risk_vol"),
        _fmt_pct(risk.volatility_annual, sign=False),
        "",
        metric_key="volatility",
        extra_cls="risk-key",
    )
    alpha_card = _stat_card(
        tr(lang, "risk_alpha"),
        _fmt_pct(alpha_val),
        f"{tr(lang, 'risk_vs')} {bench_name}",
        _tone(alpha_val),
        metric_key="alpha",
    )

    primary_cards = [mdd_card, sharpe_card, vol_card]
    detail_cards = [
        _stat_card(
            tr(lang, "risk_sortino"),
            _fmt_num(risk.sortino),
            rf_sub,
            metric_key="sortino",
        ),
        _stat_card(
            tr(lang, "risk_beta"),
            _fmt_num(beta_val),
            f"{tr(lang, 'risk_vs')} {bench_name}",
            metric_key="beta",
        ),
        _stat_card(
            tr(lang, "risk_calmar"),
            _fmt_num(risk.calmar),
            "",
            metric_key="calmar",
        ),
        _stat_card(
            tr(lang, "risk_var95"),
            _fmt_pct(risk.var_95_daily),
            "",
            _tone(risk.var_95_daily),
            metric_key="var_95",
        ),
    ]

    if has_closed_lots and trade_stats:
        win_rate = trade_stats.get("win_rate")
        profit_factor = trade_stats.get("profit_factor")
        closed_cnt = int(trade_stats.get("closed_lots", 0) or 0)
        win_cnt = int(trade_stats.get("winning_lots", 0) or 0)
        primary_cards.append(
            _stat_card(
                tr(lang, "risk_winrate"),
                _fmt_pct(float(win_rate), sign=False) if win_rate is not None else "—",
                f"{win_cnt}/{closed_cnt} {tr(lang, 'risk_closed_lots')}",
                "pos" if win_rate is not None and float(win_rate) >= 0.5 else "neutral",
                metric_key="win_rate",
                extra_cls="risk-key",
            )
        )
        detail_cards.insert(0, alpha_card)
        detail_cards.append(
            _stat_card(
                tr(lang, "risk_pf"),
                _fmt_num(float(profit_factor)) if profit_factor is not None else "—",
                "",
                "pos" if profit_factor is not None and float(profit_factor) >= 1.0 else "neg",
                metric_key="profit_factor",
            )
        )
    else:
        primary_cards.append(
            _stat_card(
                tr(lang, "risk_alpha"),
                _fmt_pct(alpha_val),
                f"{tr(lang, 'risk_vs')} {bench_name}",
                _tone(alpha_val),
                metric_key="alpha",
                extra_cls="risk-key",
            )
        )

    detail_cards.extend(
        [
            _stat_card(
                tr(lang, "risk_best_m"),
                _fmt_pct(risk.best_month),
                tone="pos",
                metric_key="best_month",
            ),
            _stat_card(
                tr(lang, "risk_worst_m"),
                _fmt_pct(risk.worst_month),
                tone="neg",
                metric_key="worst_month",
            ),
        ]
    )

    return (
        "<div class='stat-grid risk-primary'>"
        + "".join(primary_cards)
        + "</div>"
        + "<details class='details-drawer' id='risk-details-drawer'>"
        + "<summary class='details-drawer-summary'>"
        + f"<span class='drawer-title'>{html_lib.escape(tr(lang, 'risk_more'))}</span>"
        + f"<span class='drawer-meta'><span class='drawer-count'>{len(detail_cards)}</span>"
        + "<span class='drawer-chevron' aria-hidden='true'>▾</span></span>"
        + "</summary>"
        + "<div class='details-drawer-body'><div class='stat-grid risk-secondary'>"
        + "".join(detail_cards)
        + "</div></div></details>"
    )


def _conversion_summary_section(stats: dict[str, float], losses: pd.DataFrame) -> str:
    total_loss = float(stats.get("total_loss_pln", 0.0) or 0.0)
    total_converted = float(stats.get("total_pln_converted", 0.0) or 0.0)
    ops_count = len(losses) if losses is not None else 0

    cards = [
        _stat_card(
            "Est. FX fee (0.5%)",
            f"{_fmt_num(total_loss)} PLN",
            f"{ops_count} conversions",
            "neg" if total_loss > 0 else "neutral",
            big=True,
            metric_key="fx_conversion_cost",
        ),
        _stat_card(
            "Converted capital",
            f"{_fmt_num(total_converted)} PLN",
            "",
            "neutral",
            big=True,
        ),
    ]
    return "<div class='stat-grid attribution'>" + "".join(cards) + "</div>"


def _attribution_section(attribution: FxAttribution) -> str:
    total = attribution.total_gain_pln
    inv_share = attribution.investment_gain_pln / total if total else None
    fx_share = attribution.fx_gain_pln / total if total else None

    cards = [
        _stat_card(
            "Investment gain",
            f"{_fmt_num(attribution.investment_gain_pln)} PLN",
            f"{_fmt_pct(inv_share, 0, sign=False)} share" if inv_share is not None else "",
            _tone(attribution.investment_gain_pln),
            big=True,
            metric_key="investment_gain",
        ),
        _stat_card(
            "FX gain",
            f"{_fmt_num(attribution.fx_gain_pln)} PLN",
            f"{_fmt_pct(fx_share, 0, sign=False)} share" if fx_share is not None else "",
            _tone(attribution.fx_gain_pln),
            big=True,
            metric_key="fx_gain",
        ),
    ]
    grid = "<div class='stat-grid attribution'>" + "".join(cards) + "</div>"

    if attribution.by_currency.empty:
        return grid

    frame = attribution.by_currency.copy()
    frame["fx_change"] = frame.apply(
        lambda row: (
            row["current_rate"] / row["avg_deposit_rate"] - 1 if row["avg_deposit_rate"] else None
        ),
        axis=1,
    )
    display = pd.DataFrame(
        {
            "Currency": frame["currency"],
            "PLN capital cost": frame["pln_spent"].map(_fmt_num),
            "Received": frame.apply(
                lambda r: f"{_fmt_num(r['units_received'])} {r['currency']}", axis=1
            ),
            "Average contribution FX": frame["avg_deposit_rate"].map(lambda v: _fmt_num(v, 4)),
            "Current FX": frame["current_rate"].map(lambda v: _fmt_num(v, 4)),
            "FX change": frame["fx_change"].map(_fmt_pct),
            "Investment gain": frame["investment_gain_pln"].map(lambda v: f"{_fmt_num(v)} PLN"),
            "FX gain": frame["fx_gain_pln"].map(lambda v: f"{_fmt_num(v)} PLN"),
            "Total": frame["total_gain_pln"].map(lambda v: f"{_fmt_num(v)} PLN"),
        }
    )
    return grid + _table_html(display)


def _income_table(income: pd.DataFrame) -> str:
    if income.empty:
        return "<p class='muted'>No dividends or interest in this period.</p>"
    frame = income.rename(
        columns={
            "currency": "Currency",
            "dividends": "Dividends",
            "interest": "Interest",
            "taxes": "Withholding taxes",
            "net_income": "Net income",
        }
    )
    return _table_html(frame)


def _ensure_deposit_ops(data: ReportData) -> pd.DataFrame:
    if data.deposit_ops is not None and (
        not data.deposit_ops.empty or len(data.deposit_ops.columns) > 0
    ):
        return data.deposit_ops
    return extract_deposit_operations(data.accounts, currency=data.currency)


def _deposits_payload(data: ReportData) -> dict[str, object]:
    ops = _ensure_deposit_ops(data)
    curr = data.currency.upper()
    if ops.empty:
        return {
            "currency": curr,
            "years": [],
            "lifetime_total": 0.0,
            "operations": [],
        }
    years = sorted({int(y) for y in ops["year"].tolist()})
    records = [
        {
            "tx_id": str(r["tx_id"]),
            "date": str(r["date"]),
            "timestamp": pd.Timestamp(r["timestamp"]).strftime("%Y-%m-%d %H:%M"),
            "year": int(r["year"]),
            "month": int(r["month"]),
            "month_name": str(r["month_name"]),
            "year_month": str(r["year_month"]),
            "account_id": str(r["account_id"]),
            "account_currency": str(r["currency"]),
            "amount_foreign": round(float(r["amount_foreign"]), 2),
            "amount": round(float(r["amount"]), 2),
            "xtb_rate": round(float(r["xtb_rate"]), 6),
        }
        for _, r in ops.iterrows()
    ]
    return {
        "currency": curr,
        "years": years,
        "lifetime_total": round(float(ops["amount"].sum()), 2),
        "operations": records,
    }


_MONTH_LABELS_PL = (
    "Sty",
    "Lut",
    "Mar",
    "Kwi",
    "Maj",
    "Cze",
    "Lip",
    "Sie",
    "Wrz",
    "Paź",
    "Lis",
    "Gru",
)


def _deposits_section_html(data: ReportData, lang: str = "en") -> str:
    lang = normalize_language(lang)
    t = lambda k: html_lib.escape(tr(lang, k))  # noqa: E731
    ops = _ensure_deposit_ops(data)
    curr = data.currency.upper()
    total_amt = float(ops["amount"].sum()) if not ops.empty else 0.0
    ops_count = len(ops)
    active_months = int(ops["year_month"].nunique()) if not ops.empty else 0
    avg_month = total_amt / active_months if active_months > 0 else 0.0
    top10 = top_deposit_months(ops, limit=10)
    if not top10.empty:
        peak_row = top10.iloc[0]
        peak_val = f"{_fmt_num(float(peak_row['total_amount']))} {curr}"
        peak_sub = f"{peak_row['label']} ({int(peak_row['deposit_count'])} ops)"
    else:
        peak_val = f"0.00 {curr}"
        peak_sub = tr(lang, "dep_no_recorded")

    kpis = (
        "<div class='stat-grid deposits-kpis-grid' id='deposits-kpis'>"
        + _stat_card(
            tr(lang, "dep_in_scope"),
            f"{_fmt_num(total_amt)} {curr}",
            f"{ops_count} {tr(lang, 'dep_ops')}",
            tone="pos" if total_amt > 0 else "neutral",
            big=True,
            card_id="dep-stat-total",
            extra_cls="stat-featured",
        )
        + _stat_card(
            tr(lang, "dep_avg_month"),
            f"{_fmt_num(avg_month)} {curr}",
            f"{tr(lang, 'dep_across')} {active_months} {tr(lang, 'dep_funded_months')}",
            big=True,
            card_id="dep-stat-avg",
        )
        + _stat_card(
            tr(lang, "dep_peak"),
            peak_val,
            peak_sub,
            tone="pos" if total_amt > 0 else "neutral",
            big=True,
            card_id="dep-stat-peak",
        )
        + _stat_card(
            tr(lang, "dep_share"),
            "100.00%" if total_amt > 0 else "0.00%",
            f"{tr(lang, 'dep_lifetime')} {_fmt_num(total_amt)} {curr}",
            big=True,
            card_id="dep-stat-share",
        )
        + "</div>"
    )

    years = sorted({int(y) for y in ops["year"].tolist()}) if not ops.empty else []
    year_btns = "".join(
        f"<button type='button' class='filter-btn' data-dep-year='{yr}'>{yr}</button>"
        for yr in years
    )
    m_labels = _MONTH_LABELS_PL if lang == "pl" else MONTH_LABELS
    month_btns = "".join(
        f"<button type='button' class='filter-btn' data-dep-month='{idx}'>{lbl}</button>"
        for idx, lbl in enumerate(m_labels, start=1)
    )

    top10_rows_html = ""
    if top10.empty:
        top10_html = f"<p class='muted'>{t('dep_no_ops')}</p>"
    else:
        for _, r in top10.iterrows():
            ym = html_lib.escape(str(r["year_month"]))
            lbl = html_lib.escape(str(r["label"]))
            cnt = int(r["deposit_count"])
            amt = _fmt_num(float(r["total_amount"]))
            shr = _fmt_pct(float(r["share_pct"]), sign=False)
            rk = int(r["rank"])
            top10_rows_html += (
                f"<tr class='clickable-row' data-inspect-ym='{ym}' title='{lbl}'>"
                f"<td><b>#{rk}</b></td>"
                f"<td>{lbl} <span class='muted'>({ym})</span></td>"
                f"<td>{cnt}</td>"
                f"<td><b>{amt} {curr}</b></td>"
                f"<td>{shr}</td>"
                f"</tr>"
            )
        top10_html = (
            "<div class='table-wrap' data-no-collapse='1'><table class='data' id='deposits-top10-table'>"
            f"<thead><tr><th>{t('dep_rank')}</th><th>{t('dep_month_col')}</th><th>{t('dep_deposits_col')}</th>"
            f"<th>{t('dep_total_col')} ({curr})</th><th>{t('dep_share_col')}</th></tr></thead>"
            f"<tbody>{top10_rows_html}</tbody></table></div>"
        )

    return (
        "<section id='deposits' class='tab-panel' role='tabpanel'>"
        "<div class='panel-block' id='deposits-overview'>"
        f"<h2>{t('h_deposits')}</h2>"
        f"{kpis}"
        "<div class='interactive-toolbar deposits-toolbar'>"
        "<div class='toolbar-row'>"
        f"<span class='toolbar-label'>{t('dep_years')}</span>"
        "<div class='filter-group' id='dep-year-group'>"
        f"<button type='button' class='filter-btn active' data-dep-year='all'>{t('dep_all')}</button>"
        f"{year_btns}"
        "</div>"
        "<div class='filter-group dep-mode-group'>"
        f"<button type='button' class='filter-btn active' data-dep-grouping='timeline'>{t('dep_timeline')}</button>"
        f"<button type='button' class='filter-btn' data-dep-grouping='calendar'>{t('dep_calendar')}</button>"
        "</div>"
        "</div>"
        "<div class='toolbar-row'>"
        f"<span class='toolbar-label'>{t('dep_month')}</span>"
        "<div class='filter-group' id='dep-month-group'>"
        f"<button type='button' class='filter-btn active' data-dep-month='all'>{t('dep_all')}</button>"
        f"{month_btns}"
        "</div>"
        f"<button type='button' class='filter-btn dep-reset-btn' id='dep-reset-filters'>{t('dep_reset')}</button>"
        "</div>"
        "<div class='dep-scope-banner' id='dep-scope-banner' role='status' aria-live='polite'>"
        f"{t('dep_scope')} <b>{t('dep_all_years')}</b> · <b>{t('dep_all_months')}</b> — {ops_count} {t('dep_ops')} {t('dep_totaling')} <b>{_fmt_num(total_amt)} {curr}</b>"
        "</div>"
        "</div>"
        f"<div id='deposits-chart-box'>{_chart(plot_monthly_deposits(ops, data.currency), plot_id='chart-deposits', lang=lang)}</div>"
        "</div>"
        "<div class='panel-block' id='deposits-top10-panel'>"
        f"<h2 id='dep-top10-heading'>{t('h_dep_top10')}</h2>"
        f"<div id='deposits-top10-wrap'>{top10_html}</div>"
        "</div>"
        "</section>"
    )


def _ensure_pit38(data: ReportData) -> Pit38Report:
    if data.pit38 is not None:
        return data.pit38
    return compute_pit38_report(
        data.accounts,
        allow_boundary_fallback=True,
        last_date=data.nav.index[-1] if not data.nav.empty else None,
    )


def _pit38_cards_for_summary(
    summary_dict: dict[str, object], scope_label: str, lang: str = "en"
) -> str:
    lang = normalize_language(lang)
    sec_c_tax = float(summary_dict.get("section_c_tax_pln", 0.0) or 0.0)
    sec_c_tax_rnd = int(summary_dict.get("section_c_tax_rounded_pln", 0) or 0)
    div_due = float(summary_dict.get("dividends_tax_due_pln", 0.0) or 0.0)
    div_due_rnd = int(summary_dict.get("dividends_tax_due_rounded_pln", 0) or 0)
    tot_tax = float(summary_dict.get("total_tax_due_pln", 0.0) or 0.0)
    tot_tax_rnd = int(summary_dict.get("total_tax_due_rounded_pln", 0) or 0)
    prior_loss = float(summary_dict.get("prior_loss_deducted_pln", 0.0) or 0.0)
    exact_lbl = tr(lang, "pit_exact")
    eq_sub = f"{tr(lang, 'pit_eq_sub')} · {exact_lbl}: {_fmt_num(sec_c_tax)} PLN"
    if prior_loss > 0:
        eq_sub += f" · {tr(lang, 'pit_prior_loss')}: −{_fmt_num(prior_loss)} PLN"

    denom = max(0.0, sec_c_tax) + max(0.0, div_due)
    if denom > 0:
        eq_pct = max(0.0, sec_c_tax) / denom * 100.0
        div_pct = max(0.0, div_due) / denom * 100.0
    else:
        eq_pct = 0.0
        div_pct = 0.0
    ratio_bar_html = (
        "<div class='pit38-ratio-wrap'>"
        "<div class='pit38-ratio-track' aria-hidden='true'>"
        + (
            f"<span class='pit38-ratio-seg is-eq' style='width:{eq_pct:.2f}%;'></span>"
            if eq_pct > 0
            else ""
        )
        + (
            f"<span class='pit38-ratio-seg is-div' style='width:{div_pct:.2f}%;'></span>"
            if div_pct > 0
            else ""
        )
        + "</div>"
        "<div class='pit38-ratio-legend'>"
        f"<span><i class='pit38-dot is-eq'></i>{html_lib.escape(tr(lang, 'pit_19'))}: <b>{eq_pct:.1f}%</b></span>"
        f"<span><i class='pit38-dot is-div'></i>{html_lib.escape(tr(lang, 'pit_div'))}: <b>{div_pct:.1f}%</b></span>"
        "</div>"
        "</div>"
    )

    hero_block = (
        "<div class='pit38-hero-grid'>"
        + _stat_card(
            f"{tr(lang, 'pit_total')} ({scope_label})",
            f"{tot_tax_rnd:,} PLN",
            f"{exact_lbl}: {_fmt_num(tot_tax)} PLN",
            "neg" if tot_tax_rnd > 0 else "pos",
            big=True,
            metric_key="pit38_total_tax",
            extra_cls="pit38-total-card",
            extra_html=ratio_bar_html,
        )
        + "</div>"
    )

    split_row = (
        "<div class='pit38-split-grid'>"
        + _stat_card(
            tr(lang, "pit_19"),
            f"{sec_c_tax_rnd:,} PLN",
            eq_sub,
            "neg" if sec_c_tax_rnd > 0 else "pos",
            big=True,
            extra_cls="pit38-split-card pit38-split-left",
        )
        + _stat_card(
            tr(lang, "pit_div"),
            f"{div_due_rnd:,} PLN",
            f"{tr(lang, 'pit_div_sub')} · {exact_lbl}: {_fmt_num(div_due)} PLN",
            "neg" if div_due_rnd > 0 else "pos",
            big=True,
            extra_cls="pit38-split-card pit38-split-right",
        )
        + "</div>"
    )
    return f"<div class='pit38-statement-grid'>{hero_block}{split_row}</div>"


def _pit38_section_html(data: ReportData, lang: str = "en") -> str:
    lang = normalize_language(lang)
    t = lambda k: html_lib.escape(tr(lang, k))  # noqa: E731
    pit = _ensure_pit38(data)
    payload = pit.to_payload()
    default_yr = pit.latest_year
    if default_yr is not None and str(default_yr) in payload["by_year"]:
        init_sum = payload["by_year"][str(default_yr)]
        init_label = (
            f"{default_yr} {tr(lang, 'pit_ytd_est')}" if init_sum.get("is_ytd") else str(default_yr)
        )
    else:
        init_sum = payload["all_years_summary"]
        init_label = tr(lang, "pit_all_years")

    year_btns = []
    for yr in pit.available_years:
        yr_info = pit.by_year[yr]
        lbl = f"{yr} (YTD)" if yr_info.is_ytd else str(yr)
        active_cls = " active" if yr == default_yr else ""
        year_btns.append(
            f"<button type='button' class='ed-seg-tab{active_cls}' data-pit-year='{yr}'>{lbl}</button>"
        )
    all_active = " active" if default_yr is None else ""
    year_btns.append(
        f"<button type='button' class='ed-seg-tab{all_active}' data-pit-year='all'>{t('dep_all')}</button>"
    )

    cards_html = _pit38_cards_for_summary(init_sum, init_label, lang=lang)

    return (
        "<section id='pit38' class='tab-panel' role='tabpanel'>"
        "<div class='panel-block' id='pit38-summary-panel'>"
        "<div class='ed-card-head pit38-head'>"
        f"<h2>{t('h_pit38')}</h2>"
        "<div class='ed-seg-tabs pit38-year-tabs' id='pit38-year-group' role='group' aria-label='Tax year'>"
        f"{''.join(year_btns)}"
        "</div>"
        "</div>"
        f"<div id='pit38-cards-wrap'>{cards_html}</div>"
        f"<p class='pit38-disclaimer'>{t('pit_disclaimer')}</p>"
        "</div>"
        "</section>"
    )


_ALLOC_PALETTE = EDITORIAL_PALETTE


def _holdings_structure_html(struct: dict[str, object], lang: str = "en") -> str:
    """Render concise portfolio allocation with exact currency amounts and % weights."""
    lang = normalize_language(lang)
    t = lambda k: html_lib.escape(tr(lang, k))  # noqa: E731
    cur = str(struct.get("currency") or "PLN")
    invested_val = float(struct.get("invested_value") or 0.0)
    invested_pct = float(struct.get("invested_pct") or 0.0)
    cash_val = float(struct.get("cash_value") or 0.0)
    cash_pct = float(struct.get("cash_pct") or 0.0)
    open_cnt = int(struct.get("open_positions_count") or 0)
    holdings = list(struct.get("holdings") or [])
    sectors = list(struct.get("sectors") or [])
    regions = list(struct.get("regions") or [])

    kpi_html = (
        "<div class='stat-grid holdings-kpi-grid'>"
        + _stat_card(
            tr(lang, "hold_invested"),
            f"{_fmt_num(invested_val, 2)} {cur}",
            f"{invested_pct:.1f}% {tr(lang, 'hold_of_portfolio')} · {open_cnt} {tr(lang, 'hold_open_short')}",
            "neutral",
            big=True,
            extra_cls="holdings-kpi-indigo",
        )
        + _stat_card(
            tr(lang, "hold_cash"),
            f"{_fmt_num(cash_val, 2)} {cur}",
            f"{cash_pct:.1f}% {tr(lang, 'hold_of_portfolio')}",
            "neutral",
            big=True,
            extra_cls="holdings-kpi-emerald",
        )
        + "</div>"
    )

    if holdings:
        max_w = max(float(h.get("weight_of_equities_pct") or 0.0) for h in holdings) or 1.0
        holding_rows = []
        for idx, h in enumerate(holdings):
            color = _ALLOC_PALETTE[idx % len(_ALLOC_PALETTE)]
            sym = html_lib.escape(str(h.get("symbol") or ""))
            mv = float(h.get("market_value") or 0.0)
            w_eq = float(h.get("weight_of_equities_pct") or 0.0)
            bar_pct = min(100.0, max(3.0, w_eq / max_w * 100.0))
            holding_rows.append(
                "<div class='alloc-row'>"
                "<div class='alloc-row-top'>"
                "<div class='alloc-row-left'>"
                f"<span class='alloc-dot' style='background:{color};'></span>"
                f"<strong class='alloc-sym'>{sym}</strong>"
                "</div>"
                "<div class='alloc-row-right'>"
                f"<span class='alloc-amount'>{_fmt_num(mv, 2)} {cur}</span>"
                f"<span class='alloc-pct'>{w_eq:.1f}%</span>"
                "</div>"
                "</div>"
                "<div class='alloc-bar-track'>"
                f"<div class='alloc-bar-fill' style='width:{bar_pct:.1f}%;background:{color};'></div>"
                "</div>"
                "</div>"
            )
        holdings_list_html = "".join(holding_rows)
    else:
        holdings_list_html = f"<p class='muted'>{t('hold_no_open')}</p>"

    def _group_rows(items: list[dict[str, object]], offset: int = 0) -> str:
        if not items:
            return f"<p class='muted'>{t('hold_no_alloc')}</p>"
        max_p = max(float(it.get("pct_equities") or 0.0) for it in items) or 1.0
        out = []
        for idx, it in enumerate(items):
            color = _ALLOC_PALETTE[(idx + offset) % len(_ALLOC_PALETTE)]
            name = html_lib.escape(str(it.get("name") or "Unknown"))
            amt = float(it.get("amount") or 0.0)
            pct_eq = float(it.get("pct_equities") or 0.0)
            bar_w = min(100.0, max(3.0, pct_eq / max_p * 100.0))
            out.append(
                "<div class='alloc-row alloc-row-compact'>"
                "<div class='alloc-row-top'>"
                "<div class='alloc-row-left'>"
                f"<span class='alloc-dot' style='background:{color};'></span>"
                f"<span class='alloc-group-name'>{name}</span>"
                "</div>"
                "<div class='alloc-row-right'>"
                f"<span class='alloc-amount'>{_fmt_num(amt, 2)} {cur}</span>"
                f"<span class='alloc-pct'>{pct_eq:.1f}%</span>"
                "</div>"
                "</div>"
                "<div class='alloc-bar-track'>"
                f"<div class='alloc-bar-fill' style='width:{bar_w:.1f}%;background:{color};'></div>"
                "</div>"
                "</div>"
            )
        return "".join(out)

    return (
        kpi_html
        + "<div class='holdings-alloc-grid'>"
        + "<div class='alloc-card'>"
        + "<div class='alloc-card-head'>"
        + f"<h3>{t('hold_open')}</h3>"
        + f"<span class='alloc-card-tag'>{open_cnt} {t('hold_open_short')}</span>"
        + "</div>"
        + f"<div class='alloc-list'>{holdings_list_html}</div>"
        + "</div>"
        + "<div class='alloc-side-stack'>"
        + "<div class='alloc-card'>"
        + "<div class='alloc-card-head'>"
        + f"<h3>{t('hold_sectors')}</h3>"
        + "</div>"
        + f"<div class='alloc-list'>{_group_rows(sectors, offset=0)}</div>"
        + "</div>"
        + "<div class='alloc-card'>"
        + "<div class='alloc-card-head'>"
        + f"<h3>{t('hold_regions')}</h3>"
        + "</div>"
        + f"<div class='alloc-list'>{_group_rows(regions, offset=3)}</div>"
        + "</div>"
        + "</div>"
        + "</div>"
    )


def _holdings_radar_panel_html(lang: str = "en") -> str:
    lang = normalize_language(lang)
    t = lambda k: html_lib.escape(tr(lang, k))  # noqa: E731
    return (
        "<div class='panel-block ai-radar-panel' id='holdings-radar-panel'>"
        "<div class='radar-header'>"
        "<div class='radar-title-row'>"
        f"<h2>{t('h_radar')}</h2>"
        "<div id='radar-source-pills' class='radar-source-pills'></div>"
        "</div>"
        "</div>"
        "<div id='radar-kpi-row' class='radar-kpi-grid'></div>"
        "<div id='radar-table-wrap' class='table-wrap' data-no-collapse='1'></div>"
        "</div>"
    )


def _ai_section_html(
    data: ReportData,
    ai_status: dict[str, object],
    lang: str = "en",
) -> str:
    lang = normalize_language(lang)
    t = lambda k: html_lib.escape(tr(lang, k))  # noqa: E731
    agy_available = bool(ai_status.get("agy_available"))
    active_provider = str(ai_status.get("provider") or ("agy" if agy_available else "gemini_api"))
    if active_provider == "agy" and not agy_available and not data.is_demo:
        active_provider = "gemini_api"
    gemini_models = list(ai_status.get("models") or AVAILABLE_GEMINI_MODELS)
    agy_models = list(ai_status.get("agy_models") or [])
    if agy_models and (active_provider == "agy" or data.is_demo):
        active_models = agy_models
        current_model = str(ai_status.get("agy_model") or DEFAULT_AGY_MODEL)
    else:
        active_models = gemini_models
        current_model = str(ai_status.get("model", DEFAULT_GEMINI_MODEL))

    model_options = "".join(
        f"<option value='{html_lib.escape(m['id'])}' {'selected' if m['id'] == current_model else ''}>"
        f"{html_lib.escape(m['label'])} · {html_lib.escape(m['badge'])}</option>"
        for m in active_models
    )

    return (
        "<section id='ai' class='tab-panel' role='tabpanel'>"
        "<div class='panel-block ai-chat-studio' id='ai-chat-panel'>"
        "<div class='ai-studio-header'>"
        "<div class='ai-title-stack'>"
        "<div class='ai-eyebrow-row'>"
        f"<span class='ai-badge-spark'>{t('ai_badge')}</span>"
        "</div>"
        "</div>"
        "<div class='ai-controls-bar'>"
        "<label class='ai-ctrl-frame is-model'>"
        f"<span class='ai-ctrl-tag'>{t('ai_model')}</span>"
        f"<select id='ai-model-select' class='ai-ctrl-select'>{model_options}</select>"
        "</label>"
        "</div>"
        "</div>"
        "<div id='ai-starter-prompts' class='ai-starter-grid' aria-label='Suggested questions'></div>"
        "<div id='ai-chat-thread' class='ai-chat-thread' aria-live='polite'></div>"
        "<form id='ai-chat-form' class='ai-chat-composer'>"
        "<input type='text' id='ai-chat-input' class='search-input ai-chat-input' "
        f"placeholder='{t('ai_placeholder')}'>"
        f"<button type='submit' id='ai-chat-send-btn' class='ai-primary-btn ai-send-btn'>{t('ai_send')}</button>"
        "</form>"
        f"<p class='pit38-disclaimer'>{t('ai_disclaimer')}</p>"
        "</div>"
        "</section>"
    )


def _metric_popover_html(generated: str, data_notice: str, lang: str = "en") -> str:
    lang = normalize_language(lang)
    t = lambda k: html_lib.escape(tr(lang, k))  # noqa: E731
    return (
        "<div id='metric-backdrop' class='metric-backdrop' hidden></div>"
        "<div id='metric-popover' class='metric-popover metric-popover-short' role='dialog' "
        "aria-modal='false' aria-labelledby='metric-popover-title' tabindex='-1' hidden>"
        "<div class='metric-popover-header'>"
        "<div>"
        f"<div class='metric-popover-eyebrow'>{t('metric_eyebrow')}</div>"
        "<h4 id='metric-popover-title' class='metric-popover-title'></h4>"
        "</div>"
        "<button type='button' id='metric-popover-close' class='metric-popover-close' "
        "aria-label='Close indicator summary'>×</button>"
        "</div>"
        "<p id='metric-popover-summary' class='metric-popover-summary'></p>"
        "<div class='metric-popover-current'>"
        f"<span class='metric-popover-kicker'>{t('metric_this_portfolio')}</span>"
        "<strong id='metric-popover-value'></strong>"
        "</div>"
        f"<button type='button' id='metric-popover-learn' class='metric-learn-btn'>{t('metric_learn_more')}</button>"
        "</div>"
        "<div id='indicator-guide' class='indicator-guide' hidden>"
        "<div class='guide-topbar'>"
        f"<button type='button' id='guide-back' class='guide-back'>{t('guide_back')}</button>"
        "<div class='guide-nav'>"
        f"<button type='button' id='guide-prev' class='guide-nav-btn'>{t('guide_prev')}</button>"
        f"<label class='guide-jump-label'>{t('metric_eyebrow')}"
        "<select id='guide-jump'></select>"
        "</label>"
        f"<button type='button' id='guide-next' class='guide-nav-btn'>{t('guide_next')}</button>"
        "</div>"
        "</div>"
        "<article class='guide-article'>"
        f"<p class='guide-kicker'>{t('guide_kicker')}</p>"
        "<h2 id='guide-title'></h2>"
        "<p id='guide-summary' class='guide-summary'></p>"
        f"<div class='guide-current'><span>{t('metric_this_portfolio')}</span><strong id='guide-value'></strong></div>"
        f"<section><h3>{t('guide_measures')}</h3><p id='guide-explanation'></p></section>"
        f"<section><h3>{t('guide_formula')}</h3><div id='guide-formula' class='guide-formula'></div>"
        "<div id='guide-visual' class='guide-visual' hidden></div></section>"
        f"<section><h3>{t('guide_calc')}</h3><ol id='guide-steps' class='guide-steps'></ol></section>"
        f"<section><h3>{t('guide_example')}</h3><p id='guide-example'></p></section>"
        f"<section><h3>{t('guide_ranges')}</h3><p id='guide-range-note' class='guide-range-note'></p>"
        "<div id='guide-ranges' class='metric-ranges-list'></div></section>"
        "</article>"
        "</div>"
        "<div id='about-popover' class='metric-popover about-popover' role='dialog' "
        "aria-modal='false' aria-labelledby='about-popover-title' tabindex='-1' hidden>"
        "<div class='metric-popover-header'>"
        "<div>"
        f"<div class='metric-popover-eyebrow'>{t('about_meta')}</div>"
        f"<h4 id='about-popover-title' class='metric-popover-title'>Stock Portfolio Tracker v{__version__}</h4>"
        "</div>"
        "<button type='button' id='about-popover-close' class='metric-popover-close' "
        "aria-label='Close about dialog'>×</button>"
        "</div>"
        "<div class='metric-popover-section'>"
        f"<div class='metric-popover-kicker'>{t('about_generated')}</div>"
        f"<p id='live-generated'>{html_lib.escape(generated)}</p>"
        "</div>"
        "<div class='metric-popover-section'>"
        f"<div class='metric-popover-kicker'>{t('about_sources')}</div>"
        f"<p id='about-data-notice'>{html_lib.escape(data_notice)}</p>"
        "</div>"
        "<div class='metric-popover-section metric-popover-example-box'>"
        f"<div class='metric-popover-kicker'>{t('about_disclaimer_lbl')}</div>"
        f"<p>{t('about_disclaimer_txt')}</p>"
        "</div>"
        "</div>"
        "<div id='chart-hover-card' class='chart-hover-card' hidden aria-hidden='true'></div>"
    )


_DESIGN_CSS = """
:root {
  --bg: #f4f7fc;
  --surface: #ffffff;
  --card: #ffffff;
  --card-hover: #f8fafc;
  --card-inner: #f8fafd;
  --border: rgba(15, 23, 42, 0.09);
  --border-strong: rgba(15, 23, 42, 0.16);
  --accent: #4f46e5;
  --accent-light: #6366f1;
  --emerald: #059669;
  --rose: #e11d48;
  --sky: #0284c7;
  --amber: #d97706;
  --teal: #0d9488;
  --violet: #7c3aed;
  --pink: #db2777;
  --font-sans: 'Segoe UI Variable Display', 'Segoe UI Variable', 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  --font-mono: 'Cascadia Mono', 'SFMono-Regular', Consolas, ui-monospace, monospace;
}
body {
  min-height: 100vh;
  background:
    radial-gradient(ellipse 68% 42% at 6% -6%, rgba(99, 102, 241, 0.13) 0%, transparent 56%),
    radial-gradient(ellipse 62% 38% at 94% -4%, rgba(16, 185, 129, 0.12) 0%, transparent 54%),
    radial-gradient(ellipse 52% 32% at 52% 0%, rgba(236, 72, 153, 0.07) 0%, transparent 52%),
    var(--bg);
  background-repeat: no-repeat;
}
.hero-title-group h1 { letter-spacing: -0.03em; }
.panel-block {
  background: rgba(255, 255, 255, 0.94);
  border: 1px solid var(--border);
  border-radius: 20px;
  padding: 22px 24px;
  margin-top: 18px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04), 0 14px 32px -18px rgba(15, 23, 42, 0.12);
}
.panel-block h2 {
  color: #0f172a;
  letter-spacing: -0.025em;
  text-align: left;
  font-size: 16.5px;
  font-weight: 700;
  margin: 0 0 14px;
}
.stat {
  border-radius: 16px;
  border: 1px solid var(--border);
  background: #ffffff;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04), 0 8px 20px -14px rgba(15, 23, 42, 0.12);
}
.kpi-stack {
  display: flex;
  flex-direction: column;
  gap: 12px;
}
.stat-grid.kpi-hero-row {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 14px;
  margin: 0;
}
.stat-grid.kpi-secondary-row {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin: 0;
}
.stat-grid.kpi-hero-row .stat,
.stat-grid.kpi-secondary-row .stat {
  max-width: none;
  min-width: 0;
  width: 100%;
  text-align: left;
  align-items: flex-start;
  justify-content: space-between;
}
.stat.kpi-hero {
  position: relative;
  overflow: hidden;
  padding: 20px 22px;
  border-radius: 18px;
  border-color: rgba(15, 23, 42, 0.1);
  background: #ffffff;
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.05), 0 16px 32px -20px rgba(79, 70, 229, 0.18);
}
.stat.kpi-hero::before {
  content: "";
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 4px;
  background: linear-gradient(90deg, #4f46e5, #06b6d4);
}
.stat.kpi-hero.kpi-nav {
  background: linear-gradient(155deg, #ecfdf5 0%, #ffffff 58%, #eef2ff 100%);
  border-color: rgba(5, 150, 105, 0.28);
}
.stat.kpi-hero.kpi-nav::before {
  background: linear-gradient(90deg, #059669, #0d9488, #0284c7);
}
.stat.kpi-hero.stat-pos {
  background: linear-gradient(155deg, #ecfdf5 0%, #ffffff 64%);
  border-color: rgba(5, 150, 105, 0.28);
}
.stat.kpi-hero.stat-pos::before {
  background: linear-gradient(90deg, #10b981, #059669);
}
.stat.kpi-hero.stat-neg {
  background: linear-gradient(155deg, #fff1f2 0%, #ffffff 64%);
  border-color: rgba(225, 29, 72, 0.25);
}
.stat.kpi-hero.stat-neg::before {
  background: linear-gradient(90deg, #f43f5e, #e11d48);
}
.stat.kpi-hero .stat-label-row {
  width: 100%;
  justify-content: space-between;
}
.stat.kpi-hero .stat-label {
  font-size: 11.5px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: #475569;
}
.stat.kpi-hero .stat-value {
  font-size: clamp(24px, 2.25vw, 33px);
  font-weight: 750;
  letter-spacing: -0.03em;
  line-height: 1.16;
  margin: 10px 0 6px;
}
.stat.kpi-hero .stat-sub {
  font-size: 12.5px;
  color: #64748b;
}
.stat.kpi-secondary {
  padding: 14px 18px;
  border-radius: 14px;
  background: #f8fafd;
  border-color: rgba(79, 70, 229, 0.12);
  box-shadow: none;
}
.stat.kpi-secondary:nth-child(1) { border-left: 3px solid #4f46e5; }
.stat.kpi-secondary:nth-child(2) { border-left: 3px solid #0284c7; }
.stat.kpi-secondary:nth-child(3) { border-left: 3px solid #7c3aed; }
.stat.kpi-secondary:nth-child(4) { border-left: 3px solid #0d9488; }
.stat.kpi-secondary .stat-label-row {
  width: 100%;
  justify-content: space-between;
}
.stat.kpi-secondary .stat-label {
  font-size: 12px;
  color: #475569;
}
.stat.kpi-secondary .stat-value {
  font-size: 19px;
  font-weight: 700;
  margin: 6px 0 3px;
}
.stat.kpi-secondary .stat-sub {
  font-size: 12px;
  color: #64748b;
}
.stat-grid.risk-primary,
.stat-grid.risk-secondary,
.stat-grid.deposits-kpis-grid,
.stat-grid.pit38-grid,
.stat-grid.ai-snapshot-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin: 0;
}
.stat-grid.risk-primary .stat,
.stat-grid.risk-secondary .stat,
.stat-grid.deposits-kpis-grid .stat,
.stat-grid.pit38-grid .stat,
.stat-grid.attribution .stat,
.stat-grid.ai-snapshot-grid .stat {
  max-width: none;
  min-width: 0;
  width: 100%;
  text-align: left;
  align-items: flex-start;
  padding: 16px 18px;
}
.stat-grid.risk-primary .stat:nth-child(1) { border-top: 3px solid #e11d48; }
.stat-grid.risk-primary .stat:nth-child(2) { border-top: 3px solid #4f46e5; }
.stat-grid.risk-primary .stat:nth-child(3) { border-top: 3px solid #f59e0b; }
.stat-grid.risk-primary .stat:nth-child(4) { border-top: 3px solid #059669; }
.stat-grid.attribution {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin: 0 0 16px;
}
.stat-grid.attribution .stat:nth-child(1) { border-top: 3px solid #0284c7; }
.stat-grid.attribution .stat:nth-child(2) { border-top: 3px solid #d97706; }
.stat-grid.risk-primary .stat-label-row,
.stat-grid.risk-secondary .stat-label-row,
.stat-grid.pit38-grid .stat-label-row,
.stat-grid.attribution .stat-label-row {
  width: 100%;
  justify-content: space-between;
}
.stat.stat-featured {
  background: linear-gradient(150deg, #ecfdf5 0%, #ffffff 68%);
  border-color: rgba(5, 150, 105, 0.3);
  border-top: 3px solid #059669;
}
.details-drawer {
  margin-top: 14px;
  border: 1px solid rgba(79, 70, 229, 0.16);
  border-radius: 14px;
  background: #f8fafd;
  overflow: hidden;
  transition: border-color 0.18s ease, background 0.18s ease;
}
.details-drawer:hover {
  border-color: rgba(79, 70, 229, 0.32);
}
.details-drawer[open] {
  border-color: rgba(79, 70, 229, 0.34);
  background: #f5f7ff;
}
.details-drawer-summary {
  list-style: none;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 18px;
  cursor: pointer;
  user-select: none;
  color: #334155;
  font-size: 13px;
  font-weight: 600;
}
.details-drawer-summary::-webkit-details-marker { display: none; }
.details-drawer-summary:hover { color: #0f172a; }
.drawer-meta {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.drawer-count {
  font-size: 11.5px;
  font-weight: 600;
  color: #4f46e5;
  background: rgba(79, 70, 229, 0.1);
  border: 1px solid rgba(79, 70, 229, 0.18);
  border-radius: 999px;
  padding: 2px 9px;
}
.drawer-chevron {
  font-size: 12px;
  color: #64748b;
  transition: transform 0.2s ease, color 0.15s ease;
}
.details-drawer[open] .drawer-chevron {
  transform: rotate(180deg);
  color: #4f46e5;
}
.details-drawer-body {
  padding: 2px 14px 14px;
}
.details-drawer-body .stat {
  background: #ffffff;
  padding: 14px 16px;
}
.details-drawer-body .stat .stat-value {
  font-size: 18px;
}
.chart {
  position: relative;
  border-radius: 16px;
  background: #ffffff;
  border: 1px solid var(--border);
  padding: 16px 16px 10px;
  margin: 14px 0 0;
  box-shadow: 0 2px 8px -4px rgba(15, 23, 42, 0.06);
  transition: border-color 0.2s ease, box-shadow 0.2s ease;
}
.chart.is-zoom-active {
  border-color: rgba(79, 70, 229, 0.65);
  box-shadow: 0 0 0 2px rgba(79, 70, 229, 0.18), 0 16px 32px -16px rgba(79, 70, 229, 0.24);
}
.chart-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 16px;
  padding: 2px 8px 12px;
  margin-bottom: 4px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.07);
}
.chart-heading {
  padding: 0;
  text-align: left;
}
.chart-heading h3 {
  margin: 0;
  font-size: 15.5px;
  font-weight: 700;
  letter-spacing: -0.015em;
  line-height: 1.35;
  color: #0f172a;
  text-align: left;
}
.chart-controls {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 0;
}
.chart-ranges {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 2px;
  background: #f1f5f9;
  border: 1px solid var(--border);
  border-radius: 9px;
  padding: 3px;
}
.chart-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.chart-controls button {
  font: inherit;
  font-size: 11.5px;
  font-weight: 600;
  cursor: pointer;
  border: 1px solid transparent;
  border-radius: 6px;
  padding: 5px 9px;
  background: transparent;
  color: #475569;
  transition: background 0.15s ease, color 0.15s ease, border-color 0.15s ease;
}
.chart-actions button {
  background: #f8fafc;
  border-color: var(--border);
  color: #334155;
  border-radius: 8px;
  padding: 5px 11px;
}
.chart-controls button:hover {
  background: #e2e8f0;
  color: #0f172a;
}
.chart-controls button.active {
  background: #4f46e5;
  color: #ffffff;
  border-color: #4f46e5;
  box-shadow: 0 2px 8px -2px rgba(79, 70, 229, 0.45);
}
.search-input:focus { outline: 2px solid var(--accent-light); outline-offset: 2px; }
button:focus-visible, a:focus-visible, summary:focus-visible { outline: 2px solid var(--accent-light); outline-offset: 2px; }
.bench-feedback { min-height: 20px; color: #7c3aed; font-weight: 600; }
.js-plotly-plot .plotly .modebar { display: none !important; }
.status-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 650;
  letter-spacing: 0.01em;
}
.status-pill.is-open {
  background: #d1fae5;
  color: #047857;
  border: 1px solid #6ee7b7;
}
.status-pill.is-partial {
  background: #fef3c7;
  color: #b45309;
  border: 1px solid #fcd34d;
}
.status-pill.is-closed {
  background: #f1f5f9;
  color: #475569;
  border: 1px solid #cbd5e1;
}

/* Holdings Structure Breakdown (Amounts + Percentages) */
.holdings-structure-panel {
  border-color: rgba(79, 70, 229, 0.16);
  background:
    radial-gradient(ellipse 60% 45% at 0% 0%, rgba(79, 70, 229, 0.06) 0%, transparent 55%),
    #ffffff;
}
.holdings-panel-head {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px 14px;
  margin-bottom: 14px;
}
.holdings-panel-head h2 { margin: 0; }
.holdings-kpi-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 14px;
  margin: 0 0 16px;
}
.holdings-kpi-grid .stat {
  max-width: none;
  min-width: 0;
  width: 100%;
  padding: 16px 20px;
}
.holdings-kpi-indigo {
  border-top: 3px solid #4f46e5;
  background: linear-gradient(155deg, #eef2ff 0%, #ffffff 65%);
}
.holdings-kpi-emerald {
  border-top: 3px solid #059669;
  background: linear-gradient(155deg, #ecfdf5 0%, #ffffff 65%);
}
.holdings-alloc-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.25fr) minmax(0, 1fr);
  gap: 16px;
  align-items: start;
}
.alloc-side-stack {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.alloc-card {
  background: #f8fafd;
  border: 1px solid var(--border);
  border-radius: 16px;
  padding: 16px 18px;
}
.alloc-card-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  margin-bottom: 12px;
  padding-bottom: 10px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.07);
}
.alloc-card-head h3 {
  margin: 0;
  font-size: 14.5px;
  font-weight: 750;
  color: #0f172a;
}
.alloc-card-tag {
  font-size: 11px;
  font-weight: 700;
  padding: 2px 9px;
  border-radius: 999px;
  background: #eef2ff;
  color: #4338ca;
}
.alloc-list {
  display: flex;
  flex-direction: column;
  gap: 11px;
}
.alloc-row {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.alloc-row-compact { gap: 4px; }
.alloc-row-top {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px 12px;
}
.alloc-row-left {
  display: inline-flex;
  align-items: center;
  gap: 7px;
  min-width: 0;
}
.alloc-dot {
  width: 9px;
  height: 9px;
  border-radius: 50%;
  flex-shrink: 0;
  display: inline-block;
}
.alloc-sym {
  font-size: 13.5px;
  font-weight: 750;
  color: #0f172a;
}
.alloc-group-name {
  font-size: 13px;
  font-weight: 650;
  color: #1e293b;
}
.alloc-meta-pill {
  font-size: 11px;
  font-weight: 600;
  color: #475569;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.08);
  padding: 1px 7px;
  border-radius: 999px;
  white-space: nowrap;
}
.alloc-ccy-pill {
  font-size: 10.5px;
  font-weight: 700;
  color: #64748b;
}
.alloc-row-right {
  display: inline-flex;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
  justify-content: flex-end;
}
.alloc-amount {
  font-size: 13px;
  font-weight: 750;
  color: #0f172a;
}
.alloc-pct {
  font-size: 12px;
  font-weight: 700;
  color: #4338ca;
  background: #eef2ff;
  padding: 1px 8px;
  border-radius: 999px;
  min-width: 48px;
  text-align: center;
}
.alloc-bar-track {
  width: 100%;
  height: 6px;
  border-radius: 999px;
  background: #e2e8f0;
  overflow: hidden;
}
.alloc-bar-fill {
  height: 100%;
  border-radius: 999px;
  opacity: 0.9;
}

/* Earnings & Revisions Radar */
.ai-radar-panel {
  border-color: rgba(2, 132, 199, 0.18);
  background:
    radial-gradient(ellipse 55% 45% at 100% 0%, rgba(14, 165, 233, 0.08) 0%, transparent 55%),
    #ffffff;
}
.radar-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px 16px;
  margin-bottom: 14px;
}
.radar-title-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.radar-title-row h2 { margin: 0; }
.radar-badge {
  display: inline-flex;
  align-items: center;
  padding: 3px 10px;
  border-radius: 999px;
  font-size: 11px;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: #ffffff;
  background: linear-gradient(135deg, #0284c7 0%, #0d9488 100%);
}
.radar-source-pills {
  display: inline-flex;
  flex-wrap: wrap;
  gap: 6px;
}
.radar-src-pill {
  font-size: 11px;
  font-weight: 700;
  padding: 2px 9px;
  border-radius: 999px;
  background: #e0f2fe;
  color: #0369a1;
  border: 1px solid #bae6fd;
}
.radar-src-pill.is-fh { background: #d1fae5; color: #047857; border-color: #a7f3d0; }
.radar-src-pill.is-demo { background: #ede9fe; color: #6d28d9; border-color: #c4b5fd; }
.radar-kpi-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 16px;
}
.radar-kpi-grid .stat {
  max-width: none;
  min-width: 0;
  width: 100%;
  padding: 15px 18px;
}
.radar-kpi-grid .stat:nth-child(1) { border-top: 3px solid #0284c7; }
.radar-kpi-grid .stat:nth-child(2) { border-top: 3px solid #059669; }
.radar-kpi-grid .stat:nth-child(3) { border-top: 3px solid #7c3aed; }
.radar-sym-cell { display: flex; flex-direction: column; gap: 3px; }
.radar-sym-main { font-weight: 750; color: #0f172a; font-size: 13.5px; }
.radar-sym-sub { font-size: 11.5px; color: #64748b; }
.radar-target-wrap { display: flex; flex-direction: column; gap: 5px; min-width: 175px; }
.radar-target-nums { display: flex; align-items: baseline; gap: 7px; flex-wrap: wrap; font-size: 13px; }
.radar-upside-pill {
  font-size: 11.5px;
  font-weight: 750;
  padding: 1px 7px;
  border-radius: 999px;
}
.radar-upside-pill.is-pos { background: #d1fae5; color: #047857; }
.radar-upside-pill.is-neg { background: #ffe4e6; color: #be123c; }
.radar-upside-pill.is-flat { background: #f1f5f9; color: #475569; }
.radar-range-bar {
  position: relative;
  height: 7px;
  border-radius: 999px;
  background: #e2e8f0;
  overflow: visible;
}
.radar-range-fill {
  position: absolute;
  top: 0;
  bottom: 0;
  border-radius: 999px;
  background: linear-gradient(90deg, #6366f1, #0ea5e9);
  opacity: 0.35;
}
.radar-range-cur {
  position: absolute;
  top: -3px;
  width: 13px;
  height: 13px;
  margin-left: -6.5px;
  border-radius: 50%;
  background: #0f172a;
  border: 2px solid #ffffff;
  box-shadow: 0 1px 4px rgba(15, 23, 42, 0.35);
}
.radar-range-mean {
  position: absolute;
  top: -2px;
  width: 3px;
  height: 11px;
  margin-left: -1.5px;
  border-radius: 2px;
  background: #059669;
}
.radar-range-bounds {
  display: flex;
  justify-content: space-between;
  font-size: 10.5px;
  color: #64748b;
}
.radar-cons-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 3px 9px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 700;
  white-space: nowrap;
}
.radar-cons-buy { background: #d1fae5; color: #047857; }
.radar-cons-hold { background: #fef3c7; color: #b45309; }
.radar-cons-sell { background: #ffe4e6; color: #be123c; }
.radar-cons-neutral { background: #f1f5f9; color: #475569; }
.radar-rev-pair { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; }
.radar-rev-up { font-weight: 750; color: #047857; background: #ecfdf5; padding: 1px 7px; border-radius: 6px; font-size: 12px; }
.radar-rev-dn { font-weight: 750; color: #be123c; background: #fff1f2; padding: 1px 7px; border-radius: 6px; font-size: 12px; }
.radar-rev-trend { font-size: 11.5px; color: #475569; margin-top: 3px; }
.radar-action-text { font-size: 12.5px; color: #334155; line-height: 1.4; }
.radar-action-date { font-size: 11px; color: #64748b; }
.radar-news-wrap { margin-top: 16px; }
.radar-news-title {
  margin: 0 0 10px;
  font-size: 13.5px;
  font-weight: 750;
  color: #0f172a;
}
.radar-news-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.radar-news-item {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 8px 10px;
  padding: 10px 14px;
  border-radius: 12px;
  background: #f8fafd;
  border: 1px solid var(--border);
  font-size: 13px;
}
.radar-news-sym {
  font-size: 11px;
  font-weight: 750;
  padding: 2px 8px;
  border-radius: 999px;
  background: #eef2ff;
  color: #3730a3;
  flex-shrink: 0;
}
.radar-news-headline {
  flex: 1 1 320px;
  color: #0f172a;
  font-weight: 600;
  text-decoration: none;
}
a.radar-news-headline:hover { color: #4f46e5; text-decoration: underline; }
.radar-news-meta { font-size: 11.5px; color: #64748b; white-space: nowrap; }

/* Portfolio AI Insights — Colorful, Streamlined Financial Advisor Chat Studio */
.ai-chat-studio {
  background:
    radial-gradient(ellipse 60% 45% at 0% 0%, rgba(124, 58, 237, 0.1) 0%, transparent 56%),
    radial-gradient(ellipse 55% 40% at 100% 0%, rgba(14, 165, 233, 0.08) 0%, transparent 52%),
    radial-gradient(ellipse 50% 40% at 50% 100%, rgba(236, 72, 153, 0.07) 0%, transparent 54%),
    #ffffff;
  border-color: rgba(124, 58, 237, 0.22);
}
.ai-studio-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px 16px;
  margin-bottom: 14px;
  padding-bottom: 14px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.08);
}
.ai-title-stack { display: flex; align-items: center; }
.ai-eyebrow-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.ai-badge-spark {
  display: inline-flex;
  align-items: center;
  padding: 5px 13px;
  border-radius: 999px;
  font-size: 12px;
  font-weight: 800;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: #ffffff;
  background: linear-gradient(135deg, #4f46e5 0%, #7c3aed 55%, #db2777 100%);
  box-shadow: 0 6px 14px -6px rgba(124, 58, 237, 0.55);
}
.ai-status-pill {
  display: inline-flex;
  align-items: center;
  padding: 4px 11px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 700;
}
.ai-status-pill.is-ready { background: #d1fae5; color: #047857; border: 1.5px solid #6ee7b7; }
.ai-status-pill.is-demo { background: #ede9fe; color: #6d28d9; border: 1.5px solid #c4b5fd; }
.ai-status-pill.is-setup { background: #fef3c7; color: #b45309; border: 1.5px solid #fcd34d; }
.ai-controls-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.ai-ctrl-frame {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 5px 10px 5px 11px;
  border-radius: 12px;
  border: 1.5px solid rgba(79, 70, 229, 0.28);
  background: #eef2ff;
  box-shadow: 0 4px 12px -8px rgba(79, 70, 229, 0.35);
  transition: border-color 0.16s ease, box-shadow 0.16s ease;
}
.ai-ctrl-frame.is-engine {
  background: linear-gradient(135deg, #ecfdf5 0%, #f0fdf4 100%);
  border-color: #6ee7b7;
}
.ai-ctrl-frame.is-engine .ai-ctrl-tag { color: #047857; }
.ai-ctrl-frame.is-model {
  background: linear-gradient(135deg, #eef2ff 0%, #f5f3ff 100%);
  border-color: #a5b4fc;
}
.ai-ctrl-frame.is-model .ai-ctrl-tag { color: #4338ca; }
.ai-ctrl-frame.is-lang {
  background: linear-gradient(135deg, #e0f2fe 0%, #ecfeff 100%);
  border-color: #7dd3fc;
}
.ai-ctrl-frame.is-lang .ai-ctrl-tag { color: #0369a1; }
.ai-ctrl-frame:focus-within {
  box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.18);
}
.ai-ctrl-tag {
  font-size: 10.5px;
  font-weight: 800;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  white-space: nowrap;
}
.ai-ctrl-select {
  appearance: auto;
  border: 1px solid rgba(15, 23, 42, 0.1);
  background: #ffffff;
  color: #0f172a;
  font-family: inherit;
  font-size: 12.5px;
  font-weight: 650;
  border-radius: 8px;
  padding: 5px 9px;
  outline: none;
  cursor: pointer;
}
.ai-btn-group {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}
.ai-ctrl-btn {
  appearance: none;
  border-radius: 11px;
  padding: 8px 14px;
  font-size: 12.5px;
  font-weight: 750;
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
  transition: transform 0.15s ease, filter 0.15s ease, box-shadow 0.15s ease;
}
.ai-ctrl-btn:hover { transform: translateY(-1px); filter: brightness(0.97); }
.ai-ctrl-btn.is-new {
  background: linear-gradient(135deg, #ecfdf5 0%, #d1fae5 100%);
  border: 1.5px solid #6ee7b7;
  color: #065f46;
}
.ai-ctrl-btn.is-keys {
  background: linear-gradient(135deg, #fef3c7 0%, #ffedd5 100%);
  border: 1.5px solid #fcd34d;
  color: #92400e;
}
.ai-primary-btn {
  appearance: none;
  border: none;
  border-radius: 11px;
  padding: 11px 22px;
  font-size: 13.5px;
  font-weight: 700;
  font-family: inherit;
  color: #ffffff;
  background: linear-gradient(135deg, #4f46e5 0%, #7c3aed 60%, #db2777 100%);
  box-shadow: 0 8px 18px -8px rgba(124, 58, 237, 0.65);
  cursor: pointer;
  white-space: nowrap;
  transition: transform 0.15s ease, filter 0.15s ease, opacity 0.15s ease;
}
.ai-primary-btn:hover:not(:disabled) { transform: translateY(-1px); filter: brightness(1.06); }
.ai-primary-btn:disabled { opacity: 0.6; cursor: wait; }
.ai-settings-drawer {
  margin: 0 0 16px;
  padding: 16px 18px;
  border-radius: 14px;
  background: #f5f3ff;
  border: 1px solid rgba(124, 58, 237, 0.24);
}
.ai-settings-head strong { display: block; color: #3b0764; font-size: 13.5px; margin-bottom: 4px; }
.ai-settings-head p { margin: 0 0 12px; color: #475569; font-size: 12.5px; line-height: 1.5; }
.ai-settings-head code {
  background: rgba(79, 70, 229, 0.1);
  color: #4338ca;
  padding: 1px 5px;
  border-radius: 5px;
  font-family: var(--font-mono);
  font-size: 11.5px;
}
.ai-keys-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
  margin-bottom: 12px;
}
.ai-key-field { display: flex; flex-direction: column; gap: 6px; }
.ai-key-label-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 6px;
  font-size: 12px;
  font-weight: 650;
  color: #1e293b;
}
.ai-key-state {
  font-size: 11px;
  font-weight: 700;
  padding: 2px 8px;
  border-radius: 999px;
}
.ai-key-state.is-on { background: #d1fae5; color: #047857; }
.ai-key-state.is-off { background: #fef3c7; color: #b45309; }
.ai-key-state.is-opt { background: #e0f2fe; color: #0369a1; }
.ai-key-input { width: 100%; min-width: 0; }
.ai-settings-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.ai-inline-feedback { margin-top: 8px; font-size: 12.5px; font-weight: 600; color: #047857; min-height: 18px; }
.ai-inline-feedback.is-error { color: #be123c; }

.ai-starter-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10px;
  margin-bottom: 16px;
}
.ai-starter-card {
  appearance: none;
  text-align: left;
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 11px 14px;
  border-radius: 13px;
  background: var(--st-bg, #eef2ff);
  border: 1.5px solid var(--st-border, #c7d2fe);
  cursor: pointer;
  font-family: inherit;
  transition: transform 0.16s ease, box-shadow 0.16s ease, filter 0.16s ease;
}
.ai-starter-card:hover:not(:disabled) {
  transform: translateY(-2px);
  filter: brightness(0.98);
  box-shadow: 0 10px 20px -14px rgba(15, 23, 42, 0.35);
}
.ai-starter-card:disabled { opacity: 0.55; cursor: not-allowed; }
.ai-starter-dot {
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--st-accent, #4f46e5);
  box-shadow: 0 0 0 3px rgba(255, 255, 255, 0.85);
  flex-shrink: 0;
}
.ai-starter-title {
  font-size: 13px;
  font-weight: 750;
  color: var(--st-text, #1e293b);
  line-height: 1.3;
}
.ai-starter-card:nth-child(1) { --st-bg: #eef2ff; --st-border: #c7d2fe; --st-accent: #4f46e5; --st-text: #312e81; }
.ai-starter-card:nth-child(2) { --st-bg: #e0f2fe; --st-border: #bae6fd; --st-accent: #0284c7; --st-text: #0c4a6e; }
.ai-starter-card:nth-child(3) { --st-bg: #ecfdf5; --st-border: #a7f3d0; --st-accent: #059669; --st-text: #064e3b; }
.ai-starter-card:nth-child(4) { --st-bg: #fef3c7; --st-border: #fde68a; --st-accent: #d97706; --st-text: #78350f; }
.ai-starter-card:nth-child(5) { --st-bg: #ffe4e6; --st-border: #fecdd3; --st-accent: #e11d48; --st-text: #881337; }
.ai-starter-card:nth-child(6) { --st-bg: #f5f3ff; --st-border: #ddd6fe; --st-accent: #7c3aed; --st-text: #4c1d95; }
.ai-chat-thread {
  display: flex;
  flex-direction: column;
  gap: 14px;
  min-height: 220px;
  padding: 16px;
  margin-bottom: 14px;
  border-radius: 16px;
  background: linear-gradient(180deg, #f8fafd 0%, #f4f7ff 100%);
  border: 1px solid rgba(79, 70, 229, 0.12);
}
.ai-chat-empty {
  margin: auto;
  text-align: center;
  padding: 24px 14px;
  color: #475569;
  font-size: 14px;
}
.ai-chat-empty strong { display: block; color: #0f172a; font-size: 15px; }
.ai-chat-row {
  display: flex;
  align-items: flex-start;
  gap: 11px;
}
.ai-chat-row.is-user-row { justify-content: flex-end; }
.ai-advisor-avatar {
  width: 36px;
  height: 36px;
  border-radius: 12px;
  background: linear-gradient(135deg, #4f46e5 0%, #0284c7 50%, #db2777 100%);
  color: #ffffff;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
  box-shadow: 0 6px 14px -6px rgba(124, 58, 237, 0.55);
}
.ai-chat-msg {
  padding: 15px 18px;
  border-radius: 16px;
  font-size: 14.2px;
  line-height: 1.65;
}
.ai-chat-msg.is-user {
  max-width: 78%;
  background: linear-gradient(135deg, #4f46e5 0%, #7c3aed 100%);
  color: #ffffff;
  font-weight: 550;
  white-space: pre-wrap;
  border-bottom-right-radius: 5px;
  box-shadow: 0 8px 18px -10px rgba(79, 70, 229, 0.55);
}
.ai-chat-msg.is-assistant {
  position: relative;
  overflow: hidden;
  flex: 1 1 auto;
  background: #ffffff;
  border: 1.5px solid rgba(99, 102, 241, 0.22);
  color: #1e293b;
  border-top-left-radius: 6px;
  padding-top: 18px;
  box-shadow: 0 8px 24px -16px rgba(79, 70, 229, 0.26);
}
.ai-chat-msg.is-assistant::before {
  content: "";
  position: absolute;
  top: 0;
  left: 0;
  right: 0;
  height: 4px;
  background: linear-gradient(90deg, #4f46e5 0%, #0284c7 28%, #059669 55%, #d97706 80%, #db2777 100%);
}
.ai-sec-block {
  margin: 0 0 12px;
  padding: 12px 14px;
  border-radius: 12px;
  border: 1px solid var(--sec-border, rgba(79, 70, 229, 0.16));
  border-left: 4px solid var(--sec-accent, #4f46e5);
  background: var(--sec-bg, #f8fafd);
}
.ai-sec-block:last-of-type { margin-bottom: 0; }
.ai-sec-block.ai-sec-main { --sec-accent: #4f46e5; --sec-bg: #f5f7ff; --sec-border: #c7d2fe; --sec-pill-bg: #e0e7ff; --sec-pill-fg: #3730a3; }
.ai-sec-block.ai-sec-pos { --sec-accent: #059669; --sec-bg: #f0fdf4; --sec-border: #a7f3d0; --sec-pill-bg: #d1fae5; --sec-pill-fg: #065f46; }
.ai-sec-block.ai-sec-risk { --sec-accent: #e11d48; --sec-bg: #fff1f2; --sec-border: #fecdd3; --sec-pill-bg: #ffe4e6; --sec-pill-fg: #9f1239; }
.ai-sec-block.ai-sec-idea { --sec-accent: #d97706; --sec-bg: #fffbeb; --sec-border: #fde68a; --sec-pill-bg: #fef3c7; --sec-pill-fg: #92400e; }
.ai-sec-block.ai-sec-news { --sec-accent: #0284c7; --sec-bg: #f0f9ff; --sec-border: #bae6fd; --sec-pill-bg: #e0f2fe; --sec-pill-fg: #075985; }
.ai-chat-msg.is-assistant h3 {
  display: inline-flex;
  align-items: center;
  margin: 0 0 8px;
  padding: 3px 11px;
  border-radius: 999px;
  font-size: 12.5px;
  font-weight: 800;
  letter-spacing: 0.01em;
  background: var(--sec-pill-bg, #eef2ff);
  color: var(--sec-pill-fg, #3730a3);
}
.ai-chat-msg.is-assistant p { margin: 0 0 8px; }
.ai-chat-msg.is-assistant p:last-child { margin-bottom: 0; }
.ai-chat-msg.is-assistant ul { margin: 4px 0 6px; padding-left: 0; list-style: none; }
.ai-chat-msg.is-assistant li {
  position: relative;
  padding-left: 16px;
  margin-bottom: 6px;
}
.ai-chat-msg.is-assistant li:last-child { margin-bottom: 0; }
.ai-chat-msg.is-assistant li::before {
  content: "";
  position: absolute;
  left: 0;
  top: 9px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--sec-accent, #4f46e5);
}
.ai-chat-msg.is-assistant strong { color: #0f172a; }
.ai-chat-msg.is-assistant code {
  background: #e0e7ff;
  color: #3730a3;
  padding: 1px 6px;
  border-radius: 5px;
  font-family: var(--font-mono);
  font-size: 12.5px;
  font-weight: 700;
}
.ai-chat-model-tag {
  margin-top: 10px;
  padding-top: 8px;
  border-top: 1px solid rgba(15, 23, 42, 0.07);
  font-size: 11px;
  font-weight: 700;
  color: #6366f1;
}
.ai-chat-msg.is-error {
  flex: 1 1 auto;
  background: #fff1f2;
  border: 1px solid #fda4af;
  color: #be123c;
  white-space: pre-wrap;
}

/* Animated little advisor writing indicator */
.ai-typing-bubble {
  display: inline-flex;
  align-items: center;
  gap: 14px;
  padding: 13px 18px;
  border-radius: 16px;
  border-top-left-radius: 6px;
  background: linear-gradient(135deg, #eef2ff 0%, #ffffff 60%, #fdf2f8 100%);
  border: 1px solid rgba(99, 102, 241, 0.28);
  box-shadow: 0 8px 20px -12px rgba(79, 70, 229, 0.35);
}
.ai-writer-figure {
  width: 46px;
  height: 46px;
  flex-shrink: 0;
}
.ai-writer-head {
  transform-origin: 22px 15px;
  animation: advisorBob 1.5s ease-in-out infinite;
}
.ai-writer-arm {
  transform-origin: 26px 27px;
  animation: penWrite 0.72s ease-in-out infinite;
}
.ai-writer-line {
  animation: linePulse 1.4s ease-in-out infinite;
}
@keyframes advisorBob {
  0%, 100% { transform: translateY(0) rotate(0deg); }
  50% { transform: translateY(1.2px) rotate(-3deg); }
}
@keyframes penWrite {
  0%, 100% { transform: rotate(0deg) translate(0, 0); }
  25% { transform: rotate(-10deg) translate(1.8px, -1px); }
  50% { transform: rotate(4deg) translate(3px, 0.6px); }
  75% { transform: rotate(-7deg) translate(1px, -0.6px); }
}
@keyframes linePulse {
  0%, 100% { opacity: 0.35; }
  50% { opacity: 1; }
}
.ai-typing-copy {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.ai-typing-title {
  font-size: 13.5px;
  font-weight: 700;
  color: #3730a3;
  display: inline-flex;
  align-items: center;
  gap: 6px;
}
.ai-typing-sub {
  font-size: 11.8px;
  color: #64748b;
}
.ai-typing-dots {
  display: inline-flex;
  gap: 3px;
  align-items: center;
}
.ai-typing-dots span {
  width: 5px;
  height: 5px;
  border-radius: 50%;
  background: #7c3aed;
  animation: dotBounce 1.1s infinite ease-in-out;
}
.ai-typing-dots span:nth-child(2) { animation-delay: 0.18s; }
.ai-typing-dots span:nth-child(3) { animation-delay: 0.36s; }
@keyframes dotBounce {
  0%, 80%, 100% { transform: translateY(0); opacity: 0.4; }
  40% { transform: translateY(-4px); opacity: 1; }
}

.ai-chat-composer {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
  align-items: center;
  padding: 10px 12px;
  border-radius: 15px;
  background: #ffffff;
  border: 1.5px solid rgba(79, 70, 229, 0.22);
  box-shadow: 0 6px 18px -12px rgba(79, 70, 229, 0.28);
}
.ai-chat-composer:focus-within {
  border-color: #4f46e5;
  box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.14);
}
.ai-chat-input {
  flex: 1 1 320px;
  min-width: 220px;
  border: none !important;
  background: transparent !important;
  padding: 6px 8px;
  font-size: 14px;
  outline: none !important;
}

@media (max-width: 1020px) {
  .stat-grid.kpi-hero-row,
  .stat-grid.kpi-secondary-row,
  .stat-grid.attribution,
  .radar-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .stat-grid.risk-primary,
  .stat-grid.risk-secondary,
  .stat-grid.deposits-kpis-grid,
  .stat-grid.pit38-grid,
  .holdings-kpi-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .holdings-alloc-grid,
  .ai-keys-grid { grid-template-columns: 1fr; }
  .ai-starter-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 700px) {
  .stat-grid.kpi-hero-row,
  .stat-grid.kpi-secondary-row,
  .stat-grid.risk-primary,
  .stat-grid.risk-secondary,
  .stat-grid.deposits-kpis-grid,
  .stat-grid.pit38-grid,
  .stat-grid.attribution,
  .holdings-kpi-grid,
  .radar-kpi-grid,
  .ai-starter-grid { grid-template-columns: 1fr; }
  .panel-block { padding: 14px; border-radius: 16px; }
  .container { padding: 0 12px 32px; }
  .chart { padding: 12px 10px 8px; }
  .chart-header { padding: 0 2px 10px; }
}
@media (prefers-reduced-motion: reduce) {
  *, *::before, *::after { animation: none !important; transition: none !important; scroll-behavior: auto !important; }
}
@media (min-width: 1100px) {
  .container { max-width: 1440px; padding: 0 32px 56px; }
  header.hero { flex-direction: row; justify-content: space-between; text-align: left; padding: 18px 0 16px; gap: 16px; }
  .hero-title-group { align-items: flex-start; }
  .hero-title-group h1 { font-size: 24px; text-align: left; margin-bottom: 3px; }
  .hero-meta { font-size: 12.5px; justify-content: flex-start; }
  .section-switcher-wrap { margin: 14px 0 16px; }
  .panel-block { padding: 20px 22px; margin: 14px 0; }
}
"""

_CSS = """
:root {
  --bg: #f4f7fc;
  --surface: #ffffff;
  --card: #ffffff;
  --card-hover: #f8fafc;
  --card-inner: #f8fafd;
  --border: rgba(15, 23, 42, 0.09);
  --border-strong: rgba(15, 23, 42, 0.16);
  --text: #0f172a;
  --muted: #64748b;
  --pos: #059669;
  --pos-bg: #d1fae5;
  --neg: #e11d48;
  --neg-bg: #ffe4e6;
  --accent: #4f46e5;
  --accent-light: #6366f1;
  --accent-glow: rgba(79, 70, 229, 0.14);
  --font-sans: 'Segoe UI Variable Display', 'Segoe UI Variable', 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  --font-mono: 'Cascadia Mono', 'SFMono-Regular', Consolas, ui-monospace, monospace;
}
* { box-sizing: border-box; }
html { scroll-behavior: smooth; }
body {
  margin: 0;
  background: var(--bg);
  color: var(--text);
  font-family: var(--font-sans);
  line-height: 1.55;
  font-variant-numeric: tabular-nums lining-nums;
  font-feature-settings: "tnum" 1;
  -webkit-font-smoothing: antialiased;
}
.container {
  max-width: 1320px;
  margin: 0 auto;
  padding: 0 28px 68px;
}
header.hero {
  padding: 24px 0 18px;
  border-bottom: 1px solid var(--border);
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  gap: 14px;
}
.hero-title-group {
  display: flex;
  flex-direction: column;
  align-items: center;
}
.hero-brand-row {
  display: inline-flex;
  align-items: center;
  gap: 10px;
}
.hero-brand-mark {
  width: 30px;
  height: 30px;
  border-radius: 9px;
  background: linear-gradient(135deg, #4f46e5 0%, #0284c7 52%, #059669 100%);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #ffffff;
  box-shadow: 0 6px 14px -6px rgba(79, 70, 229, 0.55);
  flex-shrink: 0;
}
.hero-title-group h1 {
  margin: 0;
  font-size: clamp(22px, 2.4vw, 26px);
  font-weight: 750;
  letter-spacing: -0.03em;
  color: var(--text);
  text-wrap: balance;
}
.hero-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 6px 10px;
  color: var(--muted);
  font-size: 12.5px;
  margin-top: 4px;
}
.hero-meta b {
  color: #1e293b;
  font-weight: 650;
  font-family: var(--font-sans);
  font-variant-numeric: tabular-nums;
}
.meta-sep {
  color: rgba(15, 23, 42, 0.22);
  user-select: none;
}
.hero-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 8px;
}
.currency-switcher {
  display: inline-flex;
  align-items: center;
  background: #ffffff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 3px;
  gap: 2px;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
}
.currency-switch-label {
  color: var(--muted);
  font-size: 11.5px;
  font-weight: 600;
  padding: 0 7px 0 9px;
}
.currency-btn {
  appearance: none;
  background: transparent;
  border: none;
  color: #475569;
  font-family: var(--font-sans);
  font-size: 11.5px;
  font-weight: 650;
  padding: 5px 10px;
  border-radius: 7px;
  cursor: pointer;
  transition: all 0.15s ease;
  text-decoration: none;
}
.currency-btn:hover { color: #0f172a; background: #f1f5f9; }
.currency-btn.active {
  background: linear-gradient(135deg, #4f46e5, #6366f1);
  color: #ffffff;
  box-shadow: 0 3px 8px -3px rgba(79, 70, 229, 0.55);
}

/* Live Stats Toggle Button */
.live-trigger {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  background: #ffffff;
  border: 1px solid var(--border);
  color: #1e293b;
  border-radius: 10px;
  padding: 7px 13px;
  font-size: 12px;
  font-weight: 650;
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
  transition: border-color 0.15s ease, background 0.15s ease, transform 0.15s ease;
}
.live-trigger.is-on {
  border-color: rgba(5, 150, 105, 0.34);
  background: #ecfdf5;
  color: #065f46;
}
.live-trigger.is-off {
  border-color: rgba(225, 29, 72, 0.3);
  background: #fff1f2;
  color: #9f1239;
}
.live-trigger:hover:not(:disabled) { transform: translateY(-1px); }
.live-trigger:disabled { cursor: default; opacity: 0.92; }
.live-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  display: inline-block;
  flex-shrink: 0;
  background: #94a3b8;
  transition: background 0.15s ease, box-shadow 0.15s ease;
}
.live-dot.on {
  background: #10b981;
  box-shadow: 0 0 8px rgba(16, 185, 129, 0.7);
}
.live-dot.off {
  background: #e11d48;
  box-shadow: 0 0 8px rgba(225, 29, 72, 0.6);
}

/* Spatial 8-Tile Bento Hub -> Minimized Interactive Dock + Fast GPU Transitions */
body.hub-mode {
  min-height: 100vh;
  display: flex;
  flex-direction: column;
}
body.hub-mode .container {
  width: 100%;
  max-width: none !important;
  min-height: 100vh;
  flex: 1 1 auto;
  display: flex;
  flex-direction: column;
  padding: 0 32px 24px !important;
}
.section-switcher-wrap {
  position: relative;
  margin: 14px 0 18px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 8px;
}
body.hub-mode .section-switcher-wrap {
  flex: 1 1 auto;
  width: 100%;
  flex-direction: column;
  align-items: stretch;
  justify-content: stretch;
  margin: 18px 0 8px !important;
  gap: 14px;
}
.hub-home-btn {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  background: #ffffff;
  border: 1px solid rgba(79, 70, 229, 0.22);
  color: #3730a3;
  border-radius: 12px;
  padding: 9px 12px;
  font-size: 12.5px;
  font-weight: 750;
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
  box-shadow: 0 4px 12px -6px rgba(79, 70, 229, 0.25);
  transition: transform 0.14s ease, background 0.14s ease, border-color 0.14s ease;
}
.hub-home-btn:hover {
  background: #eef2ff;
  border-color: #818cf8;
  transform: translateY(-1px);
}
body.hub-mode .hub-home-btn { display: none; }

.nav-clouds {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: 5px;
  padding: 6px 8px;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.1);
  border-radius: 18px;
  box-shadow: 0 6px 18px -10px rgba(15, 23, 42, 0.14), 0 1px 3px rgba(15, 23, 42, 0.05);
}
body.hub-mode .nav-clouds {
  flex: 1 1 auto;
  display: grid;
  grid-template-columns: repeat(12, minmax(0, 1fr));
  grid-template-rows: repeat(2, minmax(0, 1fr));
  gap: 18px;
  width: 100%;
  max-width: none;
  min-height: calc(100vh - 188px);
  padding: 0;
  background: transparent;
  border: none;
  border-radius: 0;
  box-shadow: none;
}
body.hub-mode .nav-cloud { grid-column: span 3; }
body.hub-mode .nav-cloud:nth-child(n+5) { grid-column: span 4; }
body.hub-mode .view-mode-btn {
  align-self: center;
  margin-top: 2px;
}

.nav-cloud {
  appearance: none;
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 12px;
  padding: 9px 11px;
  color: #334155;
  font-family: inherit;
  font-size: 13px;
  font-weight: 700;
  cursor: pointer;
  white-space: nowrap;
  transition: transform 0.16s cubic-bezier(0.22, 1, 0.36, 1), background 0.14s ease, color 0.14s ease, border-color 0.14s ease;
}
.nav-cloud .tile-head { display: contents; }
.nav-cloud .tile-icon-box {
  display: inline-flex;
  align-items: center;
  justify-content: center;
}
.nav-cloud .tile-footer { display: none; }

/* Per-tile vibrant fintech identity variables */
.nav-cloud[data-target="overview"]   { --t-accent: #4f46e5; --t-bg: #eef2ff; --t-border: #c7d2fe; --t-ink: #3730a3; --t-glow: rgba(79, 70, 229, 0.24); }
.nav-cloud[data-target="deposits"]   { --t-accent: #059669; --t-bg: #ecfdf5; --t-border: #a7f3d0; --t-ink: #065f46; --t-glow: rgba(5, 150, 105, 0.22); }
.nav-cloud[data-target="benchmarks"] { --t-accent: #0284c7; --t-bg: #e0f2fe; --t-border: #bae6fd; --t-ink: #075985; --t-glow: rgba(2, 132, 199, 0.22); }
.nav-cloud[data-target="holdings"]   { --t-accent: #d97706; --t-bg: #fef3c7; --t-border: #fde68a; --t-ink: #92400e; --t-glow: rgba(217, 119, 6, 0.22); }
.nav-cloud[data-target="pit38"]      { --t-accent: #e11d48; --t-bg: #ffe4e6; --t-border: #fecdd3; --t-ink: #9f1239; --t-glow: rgba(225, 29, 72, 0.22); }
.nav-cloud[data-target="analysis"]   { --t-accent: #0891b2; --t-bg: #ecfeff; --t-border: #a5f3fc; --t-ink: #155e75; --t-glow: rgba(8, 145, 178, 0.26); }
.nav-cloud[data-target="dcf"]        { --t-accent: #0891b2; --t-bg: #ecfeff; --t-border: #a5f3fc; --t-ink: #155e75; --t-glow: rgba(8, 145, 178, 0.24); }
.nav-cloud[data-target="qual"]       { --t-accent: #db2777; --t-bg: #fdf2f8; --t-border: #fbcfe8; --t-ink: #9d174d; --t-glow: rgba(219, 39, 119, 0.24); }
.nav-cloud[data-target="ai"]         { --t-accent: #7c3aed; --t-bg: #f5f3ff; --t-border: #ddd6fe; --t-ink: #5b21b6; --t-glow: rgba(124, 58, 237, 0.28); }

.nav-cloud .nav-icon { color: var(--t-accent, #4f46e5); }
.nav-cloud:hover {
  color: var(--t-ink, #0f172a);
  background: var(--t-bg, #f1f5f9);
  border-color: var(--t-border, transparent);
  transform: translateY(-2px);
}
.nav-cloud.active {
  background: var(--t-bg, #eef2ff);
  color: var(--t-ink, #3730a3);
  border-color: var(--t-border, #a5b4fc);
  box-shadow: 0 4px 10px -6px var(--t-glow, rgba(79, 70, 229, 0.4));
}
.nav-cloud[data-target="ai"].active,
.nav-cloud[data-target="ai"].active:hover {
  background: linear-gradient(135deg, #4f46e5 0%, #7c3aed 58%, #db2777 100%);
  color: #ffffff;
  border-color: transparent;
  box-shadow: 0 8px 18px -8px rgba(124, 58, 237, 0.6);
}
.nav-cloud[data-target="ai"].active .nav-icon { color: #ffffff; }

/* Hub Mode — Full-Viewport Minimalist 4x2 Bento Launch Tiles */
body.hub-mode .nav-cloud {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: space-between;
  text-align: left;
  height: 100%;
  min-height: 210px;
  padding: clamp(22px, 2.4vw, 32px);
  border-radius: 24px;
  white-space: normal;
  overflow: hidden;
  background: linear-gradient(155deg, #ffffff 0%, #ffffff 55%, var(--t-bg, #eef2ff) 100%);
  border: 1.5px solid var(--t-border, rgba(15, 23, 42, 0.1));
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.04), 0 16px 32px -20px var(--t-glow, rgba(15, 23, 42, 0.2));
  animation: hubTileIn 0.26s cubic-bezier(0.22, 1, 0.36, 1) calc(var(--tile-idx, 0) * 22ms) both;
}
@keyframes hubTileIn {
  from { opacity: 0; transform: translate3d(0, 12px, 0) scale(0.98); }
  to { opacity: 1; transform: translate3d(0, 0, 0) scale(1); }
}
body.hub-mode .nav-cloud::before {
  content: "";
  position: absolute;
  top: 0; left: 0; right: 0;
  height: 4px;
  background: linear-gradient(90deg, var(--t-accent, #4f46e5), transparent 90%);
  opacity: 0.9;
}
body.hub-mode .nav-cloud:hover {
  transform: translate3d(0, -4px, 0);
  border-color: var(--t-accent, #4f46e5);
  box-shadow: 0 20px 36px -18px var(--t-glow, rgba(79, 70, 229, 0.32)), 0 0 0 1px var(--t-border, #c7d2fe);
}
body.hub-mode .nav-cloud .tile-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  width: 100%;
  margin-bottom: 14px;
}
body.hub-mode .nav-cloud .tile-icon-box {
  width: 52px;
  height: 52px;
  border-radius: 16px;
  background: var(--t-bg, #eef2ff);
  border: 1px solid var(--t-border, #c7d2fe);
  transition: transform 0.18s cubic-bezier(0.22, 1, 0.36, 1);
}
body.hub-mode .nav-cloud:hover .tile-icon-box { transform: scale(1.06); }
body.hub-mode .nav-cloud .nav-icon { width: 25px; height: 25px; }
body.hub-mode .nav-cloud .cloud-title {
  font-size: clamp(19px, 1.55vw, 23px);
  font-weight: 800;
  letter-spacing: -0.025em;
  color: #0f172a;
  margin-bottom: auto;
}
body.hub-mode .nav-cloud .tile-footer {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  margin-top: 18px;
  width: 100%;
  padding-top: 14px;
  border-top: 1px solid rgba(15, 23, 42, 0.06);
}
body.hub-mode .nav-cloud .tile-stat {
  font-size: clamp(22px, 1.9vw, 28px);
  font-weight: 850;
  letter-spacing: -0.03em;
  color: var(--t-ink, #0f172a);
  line-height: 1.1;
}
body.hub-mode .nav-cloud[data-target="ai"] {
  background: linear-gradient(145deg, #4f46e5 0%, #7c3aed 56%, #db2777 100%);
  border-color: transparent;
  color: #ffffff;
  box-shadow: 0 20px 38px -18px rgba(124, 58, 237, 0.55);
}
body.hub-mode .nav-cloud[data-target="ai"]::before { display: none; }
body.hub-mode .nav-cloud[data-target="ai"] .tile-icon-box {
  background: rgba(255, 255, 255, 0.2);
  border-color: rgba(255, 255, 255, 0.3);
}
body.hub-mode .nav-cloud[data-target="ai"] .nav-icon,
body.hub-mode .nav-cloud[data-target="ai"] .cloud-title,
body.hub-mode .nav-cloud[data-target="ai"] .tile-stat { color: #ffffff; }
body.hub-mode .nav-cloud[data-target="ai"] .tile-footer { border-top-color: rgba(255, 255, 255, 0.2); }
body.hub-mode .nav-cloud[data-target="ai"] .nav-pill-tag { background: rgba(255, 255, 255, 0.24); color: #ffffff; }

.nav-pill-tag {
  order: 3;
  font-size: 10px;
  font-weight: 800;
  letter-spacing: 0.05em;
  padding: 2px 7px;
  border-radius: 999px;
  background: #ede9fe;
  color: #6d28d9;
}
body.hub-mode .nav-pill-tag { order: 0; }
.nav-cloud[data-target="ai"].active .nav-pill-tag {
  background: rgba(255, 255, 255, 0.22);
  color: #ffffff;
}
.nav-icon {
  width: 16px;
  height: 16px;
  flex-shrink: 0;
  opacity: 0.92;
  transition: opacity 0.14s ease, transform 0.16s ease;
}
.nav-cloud:hover .nav-icon { opacity: 1; transform: scale(1.06); }
.nav-cloud.active .nav-icon { opacity: 1; }
.cloud-title {
  font-size: 13px;
  font-weight: 700;
  letter-spacing: -0.012em;
}
.view-mode-btn {
  background: #ffffff;
  border: 1px solid var(--border);
  color: #475569;
  border-radius: 12px;
  padding: 9px 12px;
  font-size: 12px;
  font-weight: 650;
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
  box-shadow: 0 2px 8px -4px rgba(15, 23, 42, 0.08);
  transition: color 0.14s ease, border-color 0.14s ease, background 0.14s ease, transform 0.14s ease;
}
.view-mode-btn:hover, .view-mode-btn.active {
  color: #3730a3;
  border-color: #a5b4fc;
  background: #eef2ff;
  transform: translateY(-1px);
}
.nav-hover-preview {
  position: fixed;
  z-index: 80;
  width: 112px;
  height: 112px;
  border-radius: 50%;
  pointer-events: none;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  text-align: center;
  gap: 3px;
  padding: 10px;
  background: radial-gradient(circle at 30% 25%, #ffffff 0%, var(--nhp-bg, #eef2ff) 100%);
  border: 2.5px solid var(--nhp-accent, #4f46e5);
  box-shadow: 0 14px 28px -12px rgba(15, 23, 42, 0.24), 0 0 0 3px rgba(255, 255, 255, 0.9);
  animation: navCircleIn 0.14s cubic-bezier(0.22, 1, 0.36, 1);
}
.nav-hover-preview[hidden] { display: none !important; }
@keyframes navCircleIn {
  from { opacity: 0; transform: translate3d(0, 5px, 0) scale(0.9); }
  to { opacity: 1; transform: translate3d(0, 0, 0) scale(1); }
}
.nhp-icon {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--nhp-accent, #4f46e5);
}
.nhp-icon svg { width: 18px; height: 18px; }
.nhp-stat {
  font-size: 13px;
  font-weight: 800;
  letter-spacing: -0.02em;
  color: var(--nhp-accent, #4f46e5);
  line-height: 1.1;
}
.nhp-hint {
  font-size: 10px;
  font-weight: 650;
  line-height: 1.25;
  color: #334155;
  white-space: pre-line;
}
@media (max-width: 1080px) {
  body.hub-mode .nav-clouds {
    grid-template-columns: repeat(2, minmax(0, 1fr));
    grid-template-rows: auto;
    min-height: 0;
  }
  body.hub-mode .nav-cloud,
  body.hub-mode .nav-cloud:nth-child(n+5) { grid-column: auto; }
}
@media (max-width: 820px) {
  .nav-clouds { width: 100%; }
  .nav-cloud { flex: 1 1 auto; justify-content: center; padding: 9px 11px; }
  .nav-hover-preview { display: none !important; }
}
@media (max-width: 580px) {
  body.hub-mode .nav-clouds { grid-template-columns: 1fr; }
}

/* Tab Panels with Pure GPU Zoom Transitions & Smooth Scroll-Reveal */
.tab-panel {
  display: none;
  transform-origin: var(--zoom-ox, 50%) 0%;
}
.tab-panel.active, body.show-all-sections .tab-panel { display: block; }
body.show-all-sections .ca-subpanel[hidden] { display: block !important; }
.tab-panel.is-zooming-in {
  animation: panelZoomIn 0.21s cubic-bezier(0.22, 1, 0.36, 1) both;
}
body.show-all-sections .tab-panel {
  margin-bottom: 42px;
  padding-bottom: 28px;
  border-bottom: 1px solid var(--border);
}
@keyframes panelZoomIn {
  from { opacity: 0; transform: scale(0.985) translate3d(0, 8px, 0); }
  to { opacity: 1; transform: scale(1) translate3d(0, 0, 0); }
}

.reveal-item {
  opacity: 0;
  transform: translate3d(0, 14px, 0);
  transition:
    opacity 0.28s cubic-bezier(0.22, 1, 0.36, 1) var(--reveal-delay, 0ms),
    transform 0.28s cubic-bezier(0.22, 1, 0.36, 1) var(--reveal-delay, 0ms);
}
.reveal-item.is-revealed {
  opacity: 1;
  transform: translate3d(0, 0, 0);
}
.panel-block { margin: 20px 0; }
.panel-block:first-child { margin-top: 4px; }
h2 {
  font-size: 17px;
  font-weight: 700;
  margin: 0 0 12px;
  letter-spacing: -0.02em;
  text-wrap: balance;
}
h3 {
  font-size: 14.5px;
  font-weight: 650;
  margin: 22px 0 8px;
  color: #334155;
}
.muted { color: var(--muted); font-size: 13.5px; }

/* Stat Cards */
.stat-grid {
  display: flex;
  flex-wrap: wrap;
  justify-content: center;
  gap: 12px;
  margin: 14px auto;
}
.stat-grid .stat {
  flex: 1 1 220px;
  max-width: 300px;
  min-width: 190px;
}
.stat {
  background: var(--card);
  border: 1px solid var(--border);
  border-radius: 14px;
  padding: 16px 18px;
  text-align: left;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  justify-content: center;
  transition: transform 0.16s ease, border-color 0.16s ease, box-shadow 0.16s ease;
}
.stat:hover {
  transform: translateY(-1px);
  border-color: var(--border-strong);
  box-shadow: 0 8px 20px -12px rgba(15, 23, 42, 0.15);
}
.stat-label {
  color: #475569;
  font-size: 12px;
  font-weight: 650;
}
.stat-value {
  font-family: var(--font-sans);
  font-variant-numeric: tabular-nums lining-nums;
  font-size: 20px;
  font-weight: 750;
  margin: 6px 0 3px;
  letter-spacing: -0.025em;
  color: #0f172a;
}
.stat-big .stat-value { font-size: 23px; }
.stat-sub { color: #64748b; font-size: 12px; line-height: 1.35; }
.stat-pos .stat-value { color: #047857; }
.stat-neg .stat-value { color: #be123c; }

/* Interactive Controls Bar */
.interactive-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 14px;
  margin: 14px 0 12px;
  padding: 10px 14px;
  background: #f8fafd;
  border: 1px solid var(--border);
  border-radius: 12px;
}
.filter-group {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
}
.filter-btn {
  background: #ffffff;
  border: 1px solid var(--border);
  color: #475569;
  border-radius: 8px;
  padding: 6px 11px;
  font-size: 12px;
  font-weight: 650;
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
  transition: all 0.15s ease;
}
.filter-btn:hover {
  color: #0f172a;
  border-color: var(--border-strong);
  background: #f1f5f9;
}
.filter-btn.active {
  background: linear-gradient(135deg, #4f46e5, #6366f1);
  border-color: #4f46e5;
  color: #ffffff;
  box-shadow: 0 4px 12px -4px rgba(79, 70, 229, 0.5);
}
.search-input {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.14);
  color: var(--text);
  border-radius: 8px;
  padding: 7px 12px;
  font-size: 12.5px;
  font-family: inherit;
  min-width: 220px;
  outline: none;
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}
.search-input::placeholder { color: #94a3b8; }
.search-input:focus { border-color: var(--accent); box-shadow: 0 0 0 3px rgba(79, 70, 229, 0.12); }
.custom-bench-form {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.preset-select {
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.14);
  color: var(--text);
  border-radius: 8px;
  padding: 7px 11px;
  font-size: 12.5px;
  font-family: inherit;
  outline: none;
  cursor: pointer;
}
.preset-select:focus { border-color: var(--accent); }
.bench-add-btn {
  background: linear-gradient(135deg, #4f46e5, #6366f1);
  border: 1px solid #4f46e5;
  color: #ffffff;
  border-radius: 8px;
  padding: 7px 13px;
  font-size: 12.5px;
  font-weight: 650;
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
  transition: filter 0.15s ease, transform 0.15s ease;
}
.bench-add-btn:hover { filter: brightness(1.06); transform: translateY(-1px); }
.bench-add-btn:disabled { opacity: 0.6; cursor: wait; }
.bench-feedback { font-size: 12px; color: var(--neg); margin-left: 4px; }

/* Charts */
.js-plotly-plot .plotly .modebar-logo { display: none !important; }
.chart-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  margin-top: 14px;
}
.chart-grid .chart { margin: 0; }
@media (max-width: 860px) {
  .chart-grid { grid-template-columns: 1fr; }
}

/* Data Tables */
.table-wrap {
  border: 1px solid var(--border);
  border-radius: 14px;
  overflow: auto;
  margin: 12px 0 4px;
  background: #ffffff;
}
table.data {
  width: 100%;
  border-collapse: collapse;
  font-size: 13px;
  font-variant-numeric: tabular-nums;
}
table.data th, table.data td {
  padding: 11px 15px;
  text-align: left;
  white-space: nowrap;
}
table.data td:last-child, table.data th:last-child { white-space: normal; }
table.data th {
  background: #f8fafd;
  color: #475569;
  font-weight: 700;
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.045em;
  border-bottom: 1px solid var(--border);
  cursor: pointer;
  user-select: none;
  transition: color 0.15s ease;
}
table.data th:hover { color: #0f172a; }
table.data td {
  border-bottom: 1px solid rgba(15, 23, 42, 0.06);
  color: #1e293b;
}
table.data tr:last-child td { border-bottom: none; }
table.data tbody tr { transition: background 0.12s ease; }
table.data tbody tr:hover { background: #f8fafc; }
table.data td.val-pos { color: #047857; font-weight: 650; font-family: var(--font-sans); font-variant-numeric: tabular-nums; }
table.data td.val-neg { color: #be123c; font-weight: 650; font-family: var(--font-sans); font-variant-numeric: tabular-nums; }

@keyframes statFlash {
  0% { background-color: #eef2ff; border-color: #818cf8; }
  100% { background-color: var(--card); border-color: var(--border); }
}
@keyframes cellFlash {
  0% { background-color: #eef2ff; }
  100% { background-color: transparent; }
}
.stat.live-updated { animation: statFlash 1.1s ease-out; }
td.live-updated { animation: cellFlash 1.1s ease-out; }

/* Interactive Metric Info Buttons & Accessible Popover */
.stat-label-row {
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  max-width: 100%;
  width: 100%;
}
.metric-info-btn {
  appearance: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 18px;
  height: 18px;
  border-radius: 50%;
  border: 1px solid rgba(79, 70, 229, 0.24);
  background: #eef2ff;
  color: #4f46e5;
  font-family: var(--font-sans);
  font-size: 10.5px;
  font-weight: 700;
  line-height: 1;
  padding: 0;
  flex-shrink: 0;
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease, border-color 0.15s ease, transform 0.15s ease;
}
.metric-info-btn:hover,
.metric-info-btn:focus-visible,
.metric-info-btn[aria-expanded="true"] {
  background: var(--accent);
  border-color: var(--accent);
  color: #ffffff;
  transform: scale(1.06);
}
.metric-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(15, 23, 42, 0.44);
  z-index: 1190;
}
.metric-popover {
  position: fixed;
  z-index: 1200;
  width: min(420px, calc(100vw - 28px));
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.12);
  border-radius: 16px;
  padding: 18px 20px;
  box-shadow: 0 24px 48px -12px rgba(15, 23, 42, 0.22);
  text-align: left;
  color: var(--text);
}
.metric-popover.is-pinned { border-color: rgba(79, 70, 229, 0.45); }
.metric-popover-header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}
.metric-popover-eyebrow {
  font-size: 10.5px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  color: #4f46e5;
  margin-bottom: 2px;
}
.metric-popover-title {
  margin: 0;
  font-size: 15.5px;
  font-weight: 700;
  color: #0f172a;
  line-height: 1.3;
}
.metric-popover-close {
  appearance: none;
  background: #f1f5f9;
  border: 1px solid var(--border);
  color: #475569;
  width: 28px;
  height: 28px;
  border-radius: 8px;
  font-size: 17px;
  line-height: 1;
  cursor: pointer;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex-shrink: 0;
}
.metric-popover-close:hover { background: #e2e8f0; color: #0f172a; }

/* About Button, Hover Card, Popover, Indicator Guide, Collapsible Table Bar */
.about-trigger {
  appearance: none;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  background: #ffffff;
  border: 1px solid var(--border);
  color: #475569;
  border-radius: 10px;
  padding: 7px 12px;
  font-size: 12px;
  font-weight: 650;
  font-family: inherit;
  cursor: pointer;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
  transition: color 0.15s ease, border-color 0.15s ease, background 0.15s ease;
}
.about-trigger:hover,
.about-trigger[aria-expanded="true"] {
  color: #0f172a;
  border-color: var(--border-strong);
  background: #f8fafc;
}
.js-plotly-plot .hoverlayer .hovertext,
.js-plotly-plot .hoverlayer .legend {
  display: none !important;
  visibility: hidden !important;
  pointer-events: none !important;
}
.chart-hover-card {
  position: fixed;
  z-index: 1160;
  pointer-events: none;
  min-width: 248px;
  max-width: 344px;
  background: #ffffff;
  border: 1px solid rgba(15, 23, 42, 0.14);
  border-radius: 13px;
  padding: 11px 14px;
  box-shadow: 0 16px 34px -10px rgba(15, 23, 42, 0.22);
  color: #0f172a;
}
.chc-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-bottom: 7px;
  margin-bottom: 7px;
  border-bottom: 1px solid rgba(15, 23, 42, 0.08);
}
.chc-date {
  font-family: var(--font-sans);
  font-variant-numeric: tabular-nums;
  font-size: 12.5px;
  font-weight: 750;
  color: #0f172a;
}
.chc-badge {
  font-size: 10px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: #4f46e5;
}
.chc-rows {
  display: flex;
  flex-direction: column;
  gap: 5px;
}
.chc-row {
  display: grid;
  grid-template-columns: 9px minmax(0, 1fr) auto;
  align-items: center;
  gap: 9px;
  font-size: 12.5px;
  line-height: 1.35;
}
.chc-row.is-portfolio {
  background: #ecfdf5;
  margin: 0 -6px;
  padding: 3px 6px;
  border-radius: 6px;
}
.chc-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  flex-shrink: 0;
}
.chc-name {
  color: #334155;
  font-weight: 550;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.chc-row.is-portfolio .chc-name {
  color: #065f46;
  font-weight: 700;
}
.chc-val {
  font-family: var(--font-sans);
  font-size: 12.5px;
  font-weight: 750;
  text-align: right;
  font-variant-numeric: tabular-nums;
  color: #0f172a;
}
.chc-val.is-pos { color: #047857; }
.chc-val.is-neg { color: #be123c; }
.metric-popover-short { width: min(356px, calc(100vw - 28px)); }
.metric-popover-summary {
  margin: 0 0 12px;
  color: #334155;
  font-size: 13.5px;
  line-height: 1.48;
}
.metric-popover-current, .guide-current {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 12px;
  padding: 10px 13px;
  border-radius: 10px;
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
  margin-bottom: 12px;
}
.metric-popover-current strong, .guide-current strong {
  font-family: var(--font-sans);
  font-variant-numeric: tabular-nums;
  font-size: 16px;
  font-weight: 750;
  color: #065f46;
}
.metric-learn-btn, .guide-nav-btn, .guide-back {
  appearance: none;
  border-radius: 10px;
  font-family: inherit;
  font-weight: 650;
  cursor: pointer;
}
.metric-learn-btn {
  width: 100%;
  border: 1px solid #4f46e5;
  background: linear-gradient(135deg, #4f46e5, #6366f1);
  color: #ffffff;
  padding: 9px 12px;
  font-size: 13px;
  transition: filter 0.15s ease;
}
.metric-learn-btn:hover { filter: brightness(1.06); }
.indicator-guide {
  position: fixed;
  inset: 0;
  z-index: 1400;
  overflow: auto;
  background:
    radial-gradient(ellipse 65% 36% at 15% 0%, rgba(79, 70, 229, 0.08) 0%, transparent 55%),
    radial-gradient(ellipse 55% 32% at 88% 0%, rgba(16, 185, 129, 0.08) 0%, transparent 52%),
    #f4f7fc;
  color: var(--text);
}
.guide-topbar {
  position: sticky;
  top: 0;
  z-index: 2;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 12px 20px;
  background: #ffffff;
  border-bottom: 1px solid var(--border);
}
.guide-back, .guide-nav-btn {
  border: 1px solid var(--border);
  background: #ffffff;
  color: #1e293b;
  padding: 7px 13px;
  font-size: 13px;
}
.guide-back:hover, .guide-nav-btn:hover { border-color: var(--border-strong); background: #f1f5f9; }
.guide-nav { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.guide-jump-label { display: flex; flex-direction: column; gap: 3px; font-size: 11px; color: var(--muted); }
.guide-jump-label select {
  min-width: 220px;
  background: #ffffff;
  color: var(--text);
  border: 1px solid var(--border);
  border-radius: 8px;
  padding: 7px 10px;
  font: inherit;
}
.guide-article { max-width: 820px; margin: 0 auto; padding: 26px 20px 68px; }
.guide-kicker {
  margin: 0 0 6px;
  text-transform: uppercase;
  letter-spacing: 0.08em;
  font-size: 11px;
  color: #4f46e5;
  font-weight: 750;
}
.guide-article h2 { margin: 0 0 8px; font-size: 28px; letter-spacing: -0.03em; text-align: left; color: #0f172a; }
.guide-summary { margin: 0 0 18px; font-size: 15.5px; line-height: 1.5; color: #475569; }
.guide-article h3 { margin: 24px 0 8px; font-size: 14.5px; color: #0f172a; text-align: left; }
.guide-article section p { margin: 0; line-height: 1.6; color: #334155; }
.guide-formula {
  overflow-x: auto;
  overflow-y: visible;
  text-align: center;
  padding: 20px 14px;
  border-radius: 14px;
  background: #ffffff;
  border: 1px solid rgba(79, 70, 229, 0.16);
  box-shadow: 0 4px 16px -8px rgba(15, 23, 42, 0.08);
  font-size: 20px;
}
.guide-formula mjx-container, .guide-formula svg {
  color: #0f172a !important;
  overflow: visible !important;
  max-width: none;
}
.guide-visual {
  margin-top: 12px;
  padding: 12px 14px 8px;
  border-radius: 14px;
  background: #f8fafc;
  border: 1px solid rgba(15, 23, 42, 0.08);
  --gv-card: #ffffff;
  --gv-ink: #0f172a;
  --gv-muted: #64748b;
  --gv-grid: #cbd5e1;
  --gv-muted-bar: #94a3b8;
  --gv-muted-stroke: #64748b;
  --gv-accent: #4f46e5;
  --gv-pos: #10b981;
  --gv-neg: #ef4444;
  --gv-warn: #d97706;
}
.guide-visual .gv-svg {
  display: block;
  width: 100%;
  max-width: 620px;
  height: auto;
  margin: 0 auto;
  font-family: var(--font-sans);
}
.guide-visual .gv-lbl { fill: var(--gv-ink); font-size: 11.5px; font-weight: 600; }
.guide-visual .gv-val { fill: var(--gv-ink); font-size: 12px; font-weight: 750; }
.guide-visual .gv-tick { fill: var(--gv-muted); font-size: 10.5px; font-weight: 500; }
.guide-visual .gv-onbar { fill: #ffffff; font-size: 11px; font-weight: 750; }
.guide-visual .gv-tag-pos { fill: var(--gv-pos); font-size: 11px; font-weight: 700; }
.guide-visual .gv-tag-neg { fill: var(--gv-neg); font-size: 11px; font-weight: 700; }
.guide-visual .gv-tag-warn { fill: var(--gv-warn); font-size: 11px; font-weight: 700; }
.guide-article mjx-container:not([display="true"]),
.ai-chat-msg mjx-container:not([display="true"]) {
  display: inline-block;
  vertical-align: -0.1em;
  color: inherit !important;
}
.guide-article mjx-container svg,
.ai-chat-msg mjx-container svg {
  color: inherit !important;
  overflow: visible !important;
}
.ai-chat-msg mjx-container[display="true"] {
  display: block;
  overflow-x: auto;
  padding: 6px 0;
  text-align: center;
}
.guide-steps { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.guide-step {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 6px 16px;
  padding: 12px 14px;
  border-radius: 12px;
  background: #ffffff;
  border: 1px solid var(--border);
}
.guide-step.is-result {
  border-color: #6ee7b7;
  background: #ecfdf5;
}
.guide-step b { display: block; color: #0f172a; }
.guide-step span { color: #64748b; font-size: 13px; line-height: 1.4; }
.guide-step em {
  font-style: normal;
  font-family: var(--font-sans);
  font-variant-numeric: tabular-nums;
  font-weight: 700;
  color: #0f172a;
  white-space: nowrap;
}
.guide-range-note { margin: 0 0 8px !important; color: #64748b !important; font-size: 13px; }
.metric-range-item.is-active {
  outline: 1.5px solid #10b981;
  background: #ecfdf5;
}
.metric-range-you {
  display: inline-block;
  margin-left: 8px;
  padding: 1px 7px;
  border-radius: 999px;
  background: #d1fae5;
  color: #065f46;
  font-size: 11px;
  font-weight: 700;
}
body.formula-review-mobile .guide-formula { font-size: 16px; }
@media (max-width: 700px) {
  .guide-article h2 { font-size: 22px; }
  .guide-formula { font-size: 16px; padding: 14px 8px; }
  .guide-step { grid-template-columns: 1fr; }
  .guide-jump-label select { min-width: 0; width: 100%; }
}
.table-collapse-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding: 10px 16px;
  background: #f8fafd;
  border-top: 1px solid var(--border);
  font-size: 12.5px;
  color: var(--muted);
}
.table-row-count b { color: var(--text); font-variant-numeric: tabular-nums; }
.table-expand-btn {
  appearance: none;
  background: #ffffff;
  border: 1px solid var(--border-strong);
  color: #334155;
  border-radius: 8px;
  padding: 5px 12px;
  font-size: 12px;
  font-weight: 650;
  font-family: inherit;
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease, border-color 0.15s ease;
}
.table-expand-btn:hover { background: #eef2ff; color: #3730a3; border-color: #a5b4fc; }
table.data th[data-sort-dir="asc"]::after { content: " ↑"; color: var(--accent); }
table.data th[data-sort-dir="desc"]::after { content: " ↓"; color: var(--accent); }
.metric-popover-section { margin-top: 10px; }
.metric-popover-section p { margin: 4px 0 0; font-size: 13px; line-height: 1.55; color: #334155; }
.metric-popover-kicker {
  font-size: 10.5px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: #64748b;
}
.metric-popover-example-box {
  background: #f8fafd;
  border-left: 3px solid var(--accent);
  border-radius: 6px 10px 10px 6px;
  padding: 8px 12px;
}
.metric-popover-example-box p { color: #334155; font-size: 12.5px; }
.metric-ranges-list { display: flex; flex-direction: column; gap: 6px; margin-top: 6px; }
.metric-range-item {
  display: flex;
  align-items: baseline;
  gap: 10px;
  font-size: 12.5px;
  padding: 7px 10px;
  border-radius: 8px;
  background: #ffffff;
  border: 1px solid var(--border);
}
.metric-range-band {
  font-family: var(--font-sans);
  font-variant-numeric: tabular-nums;
  font-weight: 700;
  font-size: 12px;
  min-width: 118px;
  flex-shrink: 0;
}
.metric-range-pos .metric-range-band { color: #047857; }
.metric-range-neutral .metric-range-band { color: #b45309; }
.metric-range-neg .metric-range-band { color: #be123c; }
.metric-range-meaning { color: #334155; line-height: 1.4; }
@media (max-width: 680px) {
  .metric-popover {
    left: 12px !important;
    right: 12px !important;
    top: auto !important;
    bottom: 12px !important;
    width: auto !important;
    max-width: calc(100vw - 24px) !important;
    max-height: 82vh;
    overflow-y: auto;
  }
}

/* Deposit Analytics & PIT-38 Layouts */
.deposits-toolbar {
  flex-direction: column;
  align-items: stretch;
  gap: 10px;
}
.toolbar-row {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px 12px;
}
.toolbar-label {
  color: #475569;
  font-size: 12px;
  font-weight: 650;
  white-space: nowrap;
}
.dep-scope-banner {
  text-align: left;
  font-size: 12.5px;
  color: #065f46;
  background: #ecfdf5;
  border: 1px solid #a7f3d0;
  border-radius: 9px;
  padding: 7px 12px;
}
tr.clickable-row { cursor: pointer; }
tr.clickable-row.is-selected { background: #eef2ff !important; }
.pit38-toolbar { justify-content: space-between; }
.pit38-hero-grid {
  display: flex;
  justify-content: center;
  width: 100%;
  margin: 18px auto 0;
}
.pit38-total-card {
  min-width: min(440px, 100%);
  max-width: 520px;
  align-items: center !important;
  text-align: center !important;
  padding: 26px 34px !important;
  border-radius: 20px !important;
  background: linear-gradient(155deg, #fff5f6 0%, #ffffff 62%, #f5f7ff 100%) !important;
  border: 1px solid rgba(225, 29, 72, 0.24) !important;
  border-top: 3.5px solid #e11d48 !important;
  box-shadow: 0 14px 32px -20px rgba(225, 29, 72, 0.24) !important;
}
.pit38-total-card .stat-label-row { justify-content: center; }
.pit38-total-card .stat-value { font-size: clamp(30px, 2.7vw, 40px); margin: 10px 0 4px; }
.pit38-hairline {
  position: relative;
  width: min(360px, 60%);
  height: 28px;
  margin: 0 auto;
}
.pit38-stem {
  position: absolute;
  left: 50%;
  top: 0;
  width: 1.5px;
  height: 15px;
  background: rgba(100, 116, 139, 0.34);
  transform: translateX(-50%);
}
.pit38-bar {
  position: absolute;
  left: 0;
  right: 0;
  top: 14px;
  height: 14px;
  border-top: 1.5px solid rgba(100, 116, 139, 0.34);
  border-left: 1.5px solid rgba(100, 116, 139, 0.34);
  border-right: 1.5px solid rgba(100, 116, 139, 0.34);
  border-radius: 8px 8px 0 0;
}
.pit38-split-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 16px;
  max-width: 720px;
  margin: 0 auto 10px;
}
.pit38-split-card {
  max-width: none !important;
  min-width: 0 !important;
  width: 100%;
  align-items: center !important;
  text-align: center !important;
  padding: 22px 26px !important;
  border-radius: 18px !important;
}
.pit38-split-card .stat-label-row { justify-content: center; }
.pit38-split-card .stat-value { font-size: clamp(22px, 2vw, 28px); }
.pit38-split-left {
  border-top: 3px solid #e11d48 !important;
  background: linear-gradient(160deg, #fff5f6 0%, #ffffff 72%) !important;
}
.pit38-split-right {
  border-top: 3px solid #7c3aed !important;
  background: linear-gradient(160deg, #f7f5ff 0%, #ffffff 72%) !important;
}
.pit38-disclaimer {
  color: #94a3b8;
  font-size: 11.5px;
  line-height: 1.5;
  text-align: center;
  margin: 16px 0 0;
}
@media (max-width: 680px) {
  .pit38-split-grid { grid-template-columns: 1fr; }
  .pit38-hairline { display: none; }
  .pit38-split-grid { margin-top: 14px; }
}
.theme-toggle-btn {
  appearance: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  background: #ffffff;
  border: 1px solid var(--border);
  color: #334155;
  border-radius: 10px;
  font-size: 14px;
  cursor: pointer;
  box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
  transition: background 0.14s ease, border-color 0.14s ease, transform 0.14s ease;
}
.theme-toggle-btn:hover {
  background: #f1f5f9;
  border-color: var(--border-strong);
  transform: translateY(-1px);
}
.win-chrome-bar[hidden] { display: none !important; }
.win-chrome-bar {
  position: fixed;
  top: 0;
  left: 0;
  right: 0;
  height: 34px;
  z-index: 9999;
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 0 8px 0 14px;
  background: rgba(244, 247, 252, 0.94);
  border-bottom: 1px solid rgba(15, 23, 42, 0.06);
  user-select: none;
}
body.is-desktop-frameless { padding-top: 34px; }
.win-chrome-drag {
  flex: 1 1 auto;
  height: 100%;
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 11.4px;
  font-weight: 700;
  color: #64748b;
  cursor: default;
}
.win-chrome-dot {
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: linear-gradient(135deg, #4f46e5, #06b6d4);
}
.win-chrome-controls {
  display: inline-flex;
  align-items: center;
  gap: 4px;
}
.win-ctrl-btn {
  appearance: none;
  border: none;
  background: transparent;
  color: #64748b;
  width: 30px;
  height: 24px;
  border-radius: 7px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  cursor: pointer;
  transition: background-color 0.12s ease, color 0.12s ease;
}
.win-ctrl-btn:hover { background: rgba(15, 23, 42, 0.08); color: #0f172a; }
.win-ctrl-btn.is-close:hover { background: #e11d48; color: #ffffff; }
"""

_DARK_CSS = """
html[data-theme="dark"] .win-chrome-bar {
  background: rgba(11, 17, 32, 0.95);
  border-bottom-color: rgba(148, 163, 184, 0.12);
}
html[data-theme="dark"] .win-chrome-drag { color: #94a3b8; }
html[data-theme="dark"] .win-ctrl-btn { color: #94a3b8; }
html[data-theme="dark"] .win-ctrl-btn:hover { background: rgba(148, 163, 184, 0.16); color: #f8fafc; }
html[data-theme="dark"] .win-ctrl-btn.is-close:hover { background: #e11d48; color: #ffffff; }
html[data-theme="dark"] {
  --bg: #0b1120;
  --surface: #111827;
  --card: #111827;
  --card-hover: #1e293b;
  --card-inner: #162033;
  --border: rgba(148, 163, 184, 0.14);
  --border-strong: rgba(148, 163, 184, 0.28);
  --text: #f1f5f9;
  --muted: #94a3b8;
  --pos: #34d399;
  --pos-bg: rgba(16, 185, 129, 0.16);
  --neg: #fb7185;
  --neg-bg: rgba(244, 63, 94, 0.16);
  --accent: #818cf8;
  --accent-light: #a5b4fc;
}
html[data-theme="dark"] body {
  background:
    radial-gradient(ellipse 68% 42% at 6% -6%, rgba(99, 102, 241, 0.16) 0%, transparent 56%),
    radial-gradient(ellipse 62% 38% at 94% -4%, rgba(16, 185, 129, 0.12) 0%, transparent 54%),
    radial-gradient(ellipse 52% 32% at 52% 0%, rgba(219, 39, 119, 0.09) 0%, transparent 52%),
    #0b1120;
  background-repeat: no-repeat;
  color: #f1f5f9;
}
html[data-theme="dark"] .hero-meta b { color: #e2e8f0; }
html[data-theme="dark"] .meta-sep { color: rgba(148, 163, 184, 0.35); }
html[data-theme="dark"] .currency-switcher,
html[data-theme="dark"] .about-trigger,
html[data-theme="dark"] .theme-toggle-btn,
html[data-theme="dark"] .view-mode-btn,
html[data-theme="dark"] .hub-home-btn,
html[data-theme="dark"] .nav-clouds {
  background: #111827;
  border-color: rgba(148, 163, 184, 0.18);
  color: #e2e8f0;
  box-shadow: 0 4px 16px -8px rgba(0, 0, 0, 0.55);
}
html[data-theme="dark"] .currency-btn { color: #94a3b8; }
html[data-theme="dark"] .currency-btn:hover { color: #f8fafc; background: #1e293b; }
html[data-theme="dark"] .currency-btn.active { color: #ffffff; }
html[data-theme="dark"] .about-trigger:hover,
html[data-theme="dark"] .theme-toggle-btn:hover,
html[data-theme="dark"] .view-mode-btn:hover,
html[data-theme="dark"] .view-mode-btn.active,
html[data-theme="dark"] .hub-home-btn:hover {
  background: #1e293b;
  color: #f8fafc;
  border-color: rgba(129, 140, 248, 0.5);
}
html[data-theme="dark"] .live-trigger { background: #111827; color: #e2e8f0; border-color: rgba(148, 163, 184, 0.18); }
html[data-theme="dark"] .live-trigger.is-on { background: rgba(16, 185, 129, 0.14); color: #6ee7b7; border-color: rgba(16, 185, 129, 0.36); }
html[data-theme="dark"] .live-trigger.is-off { background: rgba(244, 63, 94, 0.14); color: #fda4af; border-color: rgba(244, 63, 94, 0.36); }

/* Dark Mode 8-Tile Hub & Minimized Dock */
html[data-theme="dark"] .nav-cloud[data-target="overview"]   { --t-accent: #818cf8; --t-bg: rgba(99, 102, 241, 0.14); --t-border: rgba(129, 140, 248, 0.34); --t-ink: #c7d2fe; --t-glow: rgba(99, 102, 241, 0.28); }
html[data-theme="dark"] .nav-cloud[data-target="deposits"]   { --t-accent: #34d399; --t-bg: rgba(16, 185, 129, 0.13); --t-border: rgba(52, 211, 153, 0.32); --t-ink: #a7f3d0; --t-glow: rgba(16, 185, 129, 0.24); }
html[data-theme="dark"] .nav-cloud[data-target="benchmarks"] { --t-accent: #38bdf8; --t-bg: rgba(14, 165, 233, 0.13); --t-border: rgba(56, 189, 248, 0.32); --t-ink: #bae6fd; --t-glow: rgba(14, 165, 233, 0.24); }
html[data-theme="dark"] .nav-cloud[data-target="holdings"]   { --t-accent: #fbbf24; --t-bg: rgba(245, 158, 11, 0.13); --t-border: rgba(251, 191, 36, 0.32); --t-ink: #fde68a; --t-glow: rgba(245, 158, 11, 0.22); }
html[data-theme="dark"] .nav-cloud[data-target="pit38"]      { --t-accent: #fb7185; --t-bg: rgba(244, 63, 94, 0.13); --t-border: rgba(251, 113, 133, 0.32); --t-ink: #fecdd3; --t-glow: rgba(244, 63, 94, 0.24); }
html[data-theme="dark"] .nav-cloud[data-target="analysis"]   { --t-accent: #22d3ee; --t-bg: rgba(6, 182, 212, 0.14); --t-border: rgba(34, 211, 238, 0.34); --t-ink: #a5f3fc; --t-glow: rgba(6, 182, 212, 0.26); }
html[data-theme="dark"] .nav-cloud[data-target="dcf"]        { --t-accent: #22d3ee; --t-bg: rgba(6, 182, 212, 0.13); --t-border: rgba(34, 211, 238, 0.32); --t-ink: #a5f3fc; --t-glow: rgba(6, 182, 212, 0.24); }
html[data-theme="dark"] .nav-cloud[data-target="qual"]       { --t-accent: #f472b6; --t-bg: rgba(236, 72, 153, 0.13); --t-border: rgba(244, 114, 182, 0.32); --t-ink: #fbcfe8; --t-glow: rgba(236, 72, 153, 0.24); }
html[data-theme="dark"] .nav-cloud[data-target="ai"]         { --t-accent: #c084fc; --t-bg: rgba(139, 92, 246, 0.16); --t-border: rgba(167, 139, 250, 0.36); --t-ink: #e9d5ff; --t-glow: rgba(139, 92, 246, 0.34); }
html[data-theme="dark"] .nav-cloud { color: #cbd5e1; }
html[data-theme="dark"] body.hub-mode .nav-cloud {
  background: linear-gradient(155deg, #131c31 0%, #111827 58%, var(--t-bg) 100%);
  border-color: var(--t-border);
  box-shadow: 0 12px 28px -18px rgba(0, 0, 0, 0.7);
}
html[data-theme="dark"] body.hub-mode .nav-cloud .cloud-title { color: #f8fafc; }
html[data-theme="dark"] body.hub-mode .nav-cloud .tile-footer { border-top-color: rgba(148, 163, 184, 0.14); }
html[data-theme="dark"] body.hub-mode .nav-cloud .tile-stat { color: var(--t-ink); }
html[data-theme="dark"] body.hub-mode .nav-cloud[data-target="ai"] {
  background: linear-gradient(145deg, #4338ca 0%, #6d28d9 56%, #be185d 100%);
  border-color: rgba(196, 181, 253, 0.35);
}
html[data-theme="dark"] .nav-pill-tag { background: rgba(139, 92, 246, 0.22); color: #ddd6fe; }
html[data-theme="dark"] .nav-pill-tag.is-analysis { background: linear-gradient(135deg, rgba(236, 72, 153, 0.26), rgba(6, 182, 212, 0.26)); color: #a5f3fc; }
html[data-theme="dark"] .nav-pill-tag.is-dcf { background: rgba(6, 182, 212, 0.22); color: #67e8f9; }
html[data-theme="dark"] .nav-pill-tag.is-qual { background: rgba(236, 72, 153, 0.22); color: #f9a8d4; }
html[data-theme="dark"] .nav-hover-preview {
  background: radial-gradient(circle at 30% 25%, #1e293b 0%, #0f172a 100%);
  box-shadow: 0 16px 32px -10px rgba(0, 0, 0, 0.72), 0 0 0 2px rgba(15, 23, 42, 0.9);
}
html[data-theme="dark"] .nhp-hint { color: #cbd5e1; }

/* Dark Mode Panels, Cards, Drawers, Charts, Tables */
html[data-theme="dark"] .panel-block {
  background: #111827;
  border-color: rgba(148, 163, 184, 0.14);
  box-shadow: 0 12px 30px -18px rgba(0, 0, 0, 0.7);
}
html[data-theme="dark"] .panel-block h2,
html[data-theme="dark"] h2,
html[data-theme="dark"] h3,
html[data-theme="dark"] .chart-heading h3,
html[data-theme="dark"] .stat-value { color: #f8fafc; }
html[data-theme="dark"] .stat {
  background: #162033;
  border-color: rgba(148, 163, 184, 0.14);
  box-shadow: none;
}
html[data-theme="dark"] .stat-label { color: #94a3b8; }
html[data-theme="dark"] .stat-sub { color: #94a3b8; }
html[data-theme="dark"] .stat-pos .stat-value { color: #34d399; }
html[data-theme="dark"] .stat-neg .stat-value { color: #fb7185; }
html[data-theme="dark"] .stat.kpi-hero {
  background: #162033;
  border-color: rgba(148, 163, 184, 0.18);
  box-shadow: 0 12px 26px -18px rgba(0, 0, 0, 0.65);
}
html[data-theme="dark"] .stat.kpi-hero.kpi-nav { background: linear-gradient(155deg, rgba(16, 185, 129, 0.14) 0%, #162033 62%, rgba(99, 102, 241, 0.14) 100%); border-color: rgba(52, 211, 153, 0.3); }
html[data-theme="dark"] .stat.kpi-hero.stat-pos { background: linear-gradient(155deg, rgba(16, 185, 129, 0.14) 0%, #162033 68%); border-color: rgba(52, 211, 153, 0.28); }
html[data-theme="dark"] .stat.kpi-hero.stat-neg { background: linear-gradient(155deg, rgba(244, 63, 94, 0.14) 0%, #162033 68%); border-color: rgba(251, 113, 133, 0.28); }
html[data-theme="dark"] .stat.kpi-hero .stat-label { color: #cbd5e1; }
html[data-theme="dark"] .stat.kpi-secondary { background: #131c2e; border-color: rgba(148, 163, 184, 0.14); }
html[data-theme="dark"] .stat.stat-featured { background: linear-gradient(150deg, rgba(16, 185, 129, 0.15) 0%, #162033 70%); border-color: rgba(52, 211, 153, 0.32); }
html[data-theme="dark"] .details-drawer { background: #131c2e; border-color: rgba(129, 140, 248, 0.24); }
html[data-theme="dark"] .details-drawer[open] { background: #162033; border-color: rgba(129, 140, 248, 0.4); }
html[data-theme="dark"] .details-drawer-summary { color: #e2e8f0; }
html[data-theme="dark"] .details-drawer-summary:hover { color: #ffffff; }
html[data-theme="dark"] .details-drawer-body .stat { background: #0f172a; }
html[data-theme="dark"] .drawer-count { color: #c7d2fe; background: rgba(99, 102, 241, 0.2); border-color: rgba(129, 140, 248, 0.34); }
html[data-theme="dark"] .chart { background: #0f172a; border-color: rgba(148, 163, 184, 0.15); box-shadow: none; }
html[data-theme="dark"] .chart-header { border-bottom-color: rgba(148, 163, 184, 0.14); }
html[data-theme="dark"] .chart-ranges { background: #1e293b; border-color: rgba(148, 163, 184, 0.18); }
html[data-theme="dark"] .chart-controls button { color: #cbd5e1; }
html[data-theme="dark"] .chart-controls button:hover { background: #334155; color: #f8fafc; }
html[data-theme="dark"] .chart-controls button.active { background: #4f46e5; color: #ffffff; }
html[data-theme="dark"] .chart-actions button { background: #1e293b; border-color: rgba(148, 163, 184, 0.22); color: #e2e8f0; }
html[data-theme="dark"] .chart-hover-card { background: #0f172a; border-color: rgba(148, 163, 184, 0.25); color: #f1f5f9; box-shadow: 0 18px 36px -8px rgba(0, 0, 0, 0.72); }
html[data-theme="dark"] .chc-header { border-bottom-color: rgba(148, 163, 184, 0.16); }
html[data-theme="dark"] .chc-date,
html[data-theme="dark"] .chc-val { color: #f8fafc; }
html[data-theme="dark"] .chc-name { color: #cbd5e1; }
html[data-theme="dark"] .chc-row.is-portfolio { background: rgba(16, 185, 129, 0.16); }
html[data-theme="dark"] .chc-row.is-portfolio .chc-name { color: #6ee7b7; }
html[data-theme="dark"] .chc-val.is-pos { color: #34d399; }
html[data-theme="dark"] .chc-val.is-neg { color: #fb7185; }

html[data-theme="dark"] .interactive-toolbar { background: #131c2e; border-color: rgba(148, 163, 184, 0.14); }
html[data-theme="dark"] .toolbar-label { color: #94a3b8; }
html[data-theme="dark"] .filter-btn { background: #1e293b; border-color: rgba(148, 163, 184, 0.2); color: #cbd5e1; }
html[data-theme="dark"] .filter-btn:hover { background: #334155; color: #f8fafc; }
html[data-theme="dark"] .filter-btn.active { color: #ffffff; }
html[data-theme="dark"] .search-input,
html[data-theme="dark"] .preset-select { background: #0f172a; border-color: rgba(148, 163, 184, 0.24); color: #f1f5f9; }
html[data-theme="dark"] .dep-scope-banner { background: rgba(16, 185, 129, 0.14); border-color: rgba(52, 211, 153, 0.3); color: #a7f3d0; }

html[data-theme="dark"] .table-wrap { background: #0f172a; border-color: rgba(148, 163, 184, 0.16); }
html[data-theme="dark"] table.data th { background: #162033; color: #94a3b8; border-bottom-color: rgba(148, 163, 184, 0.16); }
html[data-theme="dark"] table.data th:hover { color: #f8fafc; }
html[data-theme="dark"] table.data td { color: #e2e8f0; border-bottom-color: rgba(148, 163, 184, 0.08); }
html[data-theme="dark"] table.data tbody tr:hover { background: #1e293b; }
html[data-theme="dark"] tr.clickable-row.is-selected { background: rgba(99, 102, 241, 0.22) !important; }
html[data-theme="dark"] table.data td.val-pos { color: #34d399; }
html[data-theme="dark"] table.data td.val-neg { color: #fb7185; }
html[data-theme="dark"] .table-collapse-bar { background: #162033; border-top-color: rgba(148, 163, 184, 0.14); }
html[data-theme="dark"] .table-expand-btn { background: #1e293b; border-color: rgba(148, 163, 184, 0.24); color: #e2e8f0; }
html[data-theme="dark"] .table-expand-btn:hover { background: #334155; color: #ffffff; }
html[data-theme="dark"] .status-pill.is-open { background: rgba(16, 185, 129, 0.18); color: #6ee7b7; border-color: rgba(52, 211, 153, 0.36); }
html[data-theme="dark"] .status-pill.is-partial { background: rgba(245, 158, 11, 0.18); color: #fcd34d; border-color: rgba(251, 191, 36, 0.36); }
html[data-theme="dark"] .status-pill.is-closed { background: #1e293b; color: #94a3b8; border-color: rgba(148, 163, 184, 0.24); }

/* Dark Mode Popovers, Indicator Guide & MathJax */
html[data-theme="dark"] .metric-info-btn { background: rgba(99, 102, 241, 0.2); border-color: rgba(129, 140, 248, 0.4); color: #c7d2fe; }
html[data-theme="dark"] .metric-popover { background: #111827; border-color: rgba(148, 163, 184, 0.22); color: #e2e8f0; box-shadow: 0 24px 48px -12px rgba(0, 0, 0, 0.72); }
html[data-theme="dark"] .metric-popover-title,
html[data-theme="dark"] .guide-article h2,
html[data-theme="dark"] .guide-article h3,
html[data-theme="dark"] .guide-step b,
html[data-theme="dark"] .guide-step em { color: #f8fafc; }
html[data-theme="dark"] .metric-popover-summary,
html[data-theme="dark"] .metric-popover-section p,
html[data-theme="dark"] .guide-article section p,
html[data-theme="dark"] .metric-range-meaning { color: #cbd5e1; }
html[data-theme="dark"] .metric-popover-close { background: #1e293b; color: #cbd5e1; }
html[data-theme="dark"] .metric-popover-current,
html[data-theme="dark"] .guide-current { background: rgba(16, 185, 129, 0.14); border-color: rgba(52, 211, 153, 0.34); }
html[data-theme="dark"] .metric-popover-current strong,
html[data-theme="dark"] .guide-current strong { color: #6ee7b7; }
html[data-theme="dark"] .metric-popover-example-box { background: #162033; }
html[data-theme="dark"] .indicator-guide { background: #0b1120; color: #f1f5f9; }
html[data-theme="dark"] .guide-topbar { background: #111827; border-bottom-color: rgba(148, 163, 184, 0.16); }
html[data-theme="dark"] .guide-back,
html[data-theme="dark"] .guide-nav-btn,
html[data-theme="dark"] .guide-jump-label select { background: #1e293b; color: #f1f5f9; border-color: rgba(148, 163, 184, 0.24); }
html[data-theme="dark"] .guide-formula { background: #111827; border-color: rgba(129, 140, 248, 0.3); }
html[data-theme="dark"] .guide-visual {
  background: #0f172a;
  border-color: rgba(148, 163, 184, 0.18);
  --gv-card: #0f172a;
  --gv-ink: #f1f5f9;
  --gv-muted: #94a3b8;
  --gv-grid: rgba(148, 163, 184, 0.28);
  --gv-muted-bar: #475569;
  --gv-muted-stroke: #94a3b8;
  --gv-accent: #818cf8;
  --gv-pos: #34d399;
  --gv-neg: #fb7185;
  --gv-warn: #fbbf24;
}
html[data-theme="dark"] .guide-formula mjx-container,
html[data-theme="dark"] .guide-formula svg { color: #f1f5f9 !important; }
html[data-theme="dark"] .guide-step span mjx-container,
html[data-theme="dark"] .guide-step span svg { color: #cbd5e1 !important; }
html[data-theme="dark"] .guide-article section p mjx-container,
html[data-theme="dark"] .guide-article section p svg { color: #e2e8f0 !important; }
html[data-theme="dark"] .guide-step,
html[data-theme="dark"] .metric-range-item { background: #162033; border-color: rgba(148, 163, 184, 0.16); }
html[data-theme="dark"] .guide-step.is-result,
html[data-theme="dark"] .metric-range-item.is-active { background: rgba(16, 185, 129, 0.15); border-color: rgba(52, 211, 153, 0.42); }
html[data-theme="dark"] .metric-range-pos .metric-range-band { color: #34d399; }
html[data-theme="dark"] .metric-range-neutral .metric-range-band { color: #fbbf24; }
html[data-theme="dark"] .metric-range-neg .metric-range-band { color: #fb7185; }
html[data-theme="dark"] .metric-range-you { background: rgba(16, 185, 129, 0.24); color: #6ee7b7; }

/* Dark Mode Holdings, Radar & PIT-38 */
html[data-theme="dark"] .holdings-structure-panel { background: #111827; border-color: rgba(129, 140, 248, 0.22); }
html[data-theme="dark"] .holdings-kpi-indigo { background: linear-gradient(155deg, rgba(99, 102, 241, 0.16) 0%, #162033 70%); }
html[data-theme="dark"] .holdings-kpi-emerald { background: linear-gradient(155deg, rgba(16, 185, 129, 0.16) 0%, #162033 70%); }
html[data-theme="dark"] .alloc-card { background: #162033; border-color: rgba(148, 163, 184, 0.15); }
html[data-theme="dark"] .alloc-card-head { border-bottom-color: rgba(148, 163, 184, 0.14); }
html[data-theme="dark"] .alloc-card-head h3,
html[data-theme="dark"] .alloc-sym,
html[data-theme="dark"] .alloc-amount,
html[data-theme="dark"] .radar-sym-main,
html[data-theme="dark"] .radar-news-title,
html[data-theme="dark"] .radar-news-headline { color: #f8fafc; }
html[data-theme="dark"] .alloc-group-name,
html[data-theme="dark"] .radar-action-text,
html[data-theme="dark"] .radar-rev-trend { color: #cbd5e1; }
html[data-theme="dark"] .alloc-card-tag,
html[data-theme="dark"] .alloc-pct,
html[data-theme="dark"] .radar-news-sym { background: rgba(99, 102, 241, 0.22); color: #c7d2fe; }
html[data-theme="dark"] .alloc-bar-track,
html[data-theme="dark"] .radar-range-bar { background: #1e293b; }
html[data-theme="dark"] .ai-radar-panel { background: #111827; border-color: rgba(56, 189, 248, 0.22); }
html[data-theme="dark"] .radar-news-item { background: #162033; border-color: rgba(148, 163, 184, 0.14); }
html[data-theme="dark"] .radar-range-cur { background: #f8fafc; border-color: #0f172a; }
html[data-theme="dark"] .radar-src-pill { background: rgba(14, 165, 233, 0.18); color: #7dd3fc; border-color: rgba(56, 189, 248, 0.34); }
html[data-theme="dark"] .radar-src-pill.is-fh { background: rgba(16, 185, 129, 0.18); color: #6ee7b7; border-color: rgba(52, 211, 153, 0.34); }
html[data-theme="dark"] .radar-src-pill.is-demo { background: rgba(139, 92, 246, 0.2); color: #ddd6fe; border-color: rgba(167, 139, 250, 0.36); }
html[data-theme="dark"] .radar-upside-pill.is-pos,
html[data-theme="dark"] .radar-cons-buy,
html[data-theme="dark"] .radar-rev-up { background: rgba(16, 185, 129, 0.18); color: #6ee7b7; }
html[data-theme="dark"] .radar-upside-pill.is-neg,
html[data-theme="dark"] .radar-cons-sell,
html[data-theme="dark"] .radar-rev-dn { background: rgba(244, 63, 94, 0.18); color: #fda4af; }
html[data-theme="dark"] .radar-cons-hold { background: rgba(245, 158, 11, 0.18); color: #fcd34d; }
html[data-theme="dark"] .radar-upside-pill.is-flat,
html[data-theme="dark"] .radar-cons-neutral { background: #1e293b; color: #cbd5e1; }
html[data-theme="dark"] .pit38-total-card {
  background: linear-gradient(155deg, rgba(225, 29, 72, 0.15) 0%, #162033 65%, rgba(99, 102, 241, 0.14) 100%) !important;
  border-color: rgba(251, 113, 133, 0.32) !important;
  box-shadow: 0 14px 32px -20px rgba(0, 0, 0, 0.7) !important;
}
html[data-theme="dark"] .pit38-split-left {
  background: linear-gradient(160deg, rgba(225, 29, 72, 0.13) 0%, #162033 74%) !important;
}
html[data-theme="dark"] .pit38-split-right {
  background: linear-gradient(160deg, rgba(124, 58, 237, 0.14) 0%, #162033 74%) !important;
}
html[data-theme="dark"] .pit38-stem { background: rgba(148, 163, 184, 0.35); }
html[data-theme="dark"] .pit38-bar { border-color: rgba(148, 163, 184, 0.35); }

/* Dark Mode DCF Workbench */
html[data-theme="dark"] .dcf-studio-panel,
html[data-theme="dark"] .qual-studio-panel,
html[data-theme="dark"] .ai-chat-studio {
  background: #111827;
  border-color: rgba(148, 163, 184, 0.18);
}
html[data-theme="dark"] .dcf-topbar,
html[data-theme="dark"] .ai-studio-header { border-bottom-color: rgba(148, 163, 184, 0.14); }
html[data-theme="dark"] .dcf-load-btn { background: #1e293b; color: #67e8f9; border-color: rgba(34, 211, 238, 0.36); }
html[data-theme="dark"] .dcf-hero-card,
html[data-theme="dark"] .dcf-card,
html[data-theme="dark"] .dcf-viz-card,
html[data-theme="dark"] .dcf-method-item,
html[data-theme="dark"] .dcf-q-box,
html[data-theme="dark"] .dcf-bridge-step {
  background: #162033;
  border-color: rgba(148, 163, 184, 0.16);
  color: #e2e8f0;
}
html[data-theme="dark"] .dcf-hero-val,
html[data-theme="dark"] .dcf-card-head h3,
html[data-theme="dark"] .dcf-viz-head h3,
html[data-theme="dark"] .dcf-q-val,
html[data-theme="dark"] .dcf-bridge-v,
html[data-theme="dark"] .dcf-method-item strong,
html[data-theme="dark"] .dcf-formula-strip strong { color: #f8fafc; }
html[data-theme="dark"] .dcf-hero-val.is-pos { color: #34d399; }
html[data-theme="dark"] .dcf-hero-val.is-neg { color: #fb7185; }
html[data-theme="dark"] .dcf-hero-lbl,
html[data-theme="dark"] .dcf-hero-sub,
html[data-theme="dark"] .dcf-field label,
html[data-theme="dark"] .dcf-q-lbl,
html[data-theme="dark"] .dcf-bridge-k { color: #94a3b8; }
html[data-theme="dark"] .dcf-subbox-title { color: #a5b4fc; }
html[data-theme="dark"] .dcf-check-label,
html[data-theme="dark"] .dcf-status-bar { color: #cbd5e1; }
html[data-theme="dark"] .dcf-status-bar strong { color: #f8fafc; }
html[data-theme="dark"] .dcf-field input,
html[data-theme="dark"] .dcf-field select,
html[data-theme="dark"] .dcf-subbox,
html[data-theme="dark"] .dcf-pill-group,
html[data-theme="dark"] .dcf-formula-strip,
html[data-theme="dark"] .dcf-sc-rationale {
  background: #0f172a;
  border-color: rgba(148, 163, 184, 0.22);
  color: #f1f5f9;
}
html[data-theme="dark"] .dcf-pill-btn { color: #cbd5e1; }
html[data-theme="dark"] .dcf-pill-btn.active { color: #ffffff; }
html[data-theme="dark"] .dcf-card-tag,
html[data-theme="dark"] .dcf-pill-info { background: rgba(14, 165, 233, 0.2); color: #7dd3fc; }
html[data-theme="dark"] .dcf-pill-warn { background: rgba(245, 158, 11, 0.2); color: #fcd34d; }
html[data-theme="dark"] .dcf-pill-err { background: rgba(244, 63, 94, 0.2); color: #fda4af; }
html[data-theme="dark"] .dcf-q-box.is-med { background: rgba(99, 102, 241, 0.22); border-color: rgba(129, 140, 248, 0.45); }
html[data-theme="dark"] .dcf-q-box.is-med .dcf-q-val { color: #c7d2fe; }
html[data-theme="dark"] .dcf-bridge-step.is-eq { background: rgba(16, 185, 129, 0.16); border-color: rgba(52, 211, 153, 0.36); }
html[data-theme="dark"] .dcf-bridge-step.is-eq .dcf-bridge-v { color: #6ee7b7; }
html[data-theme="dark"] .dcf-sens-table th { background: #1e293b; color: #cbd5e1; border-color: rgba(148, 163, 184, 0.16); }
html[data-theme="dark"] .dcf-sens-table td { border-color: rgba(148, 163, 184, 0.14); }
html[data-theme="dark"] .dcf-sens-cell.is-strong-pos { background: rgba(16, 185, 129, 0.28); color: #a7f3d0; }
html[data-theme="dark"] .dcf-sens-cell.is-pos { background: rgba(16, 185, 129, 0.15); color: #6ee7b7; }
html[data-theme="dark"] .dcf-sens-cell.is-flat { background: #1e293b; color: #cbd5e1; }
html[data-theme="dark"] .dcf-sens-cell.is-neg { background: rgba(244, 63, 94, 0.15); color: #fda4af; }
html[data-theme="dark"] .dcf-sens-cell.is-strong-neg { background: rgba(244, 63, 94, 0.28); color: #fecdd3; }
html[data-theme="dark"] .dcf-sc-card.is-bear { background: rgba(244, 63, 94, 0.12); border-color: rgba(251, 113, 133, 0.3); }
html[data-theme="dark"] .dcf-sc-card.is-base { background: rgba(99, 102, 241, 0.14); border-color: rgba(129, 140, 248, 0.32); }
html[data-theme="dark"] .dcf-sc-card.is-bull { background: rgba(16, 185, 129, 0.12); border-color: rgba(52, 211, 153, 0.3); }
html[data-theme="dark"] .dcf-sc-nums,
html[data-theme="dark"] .dcf-sc-thesis { color: #e2e8f0; }
html[data-theme="dark"] .dcf-sc-apply { background: #1e293b; color: #f8fafc; border-color: rgba(148, 163, 184, 0.28); }
html[data-theme="dark"] .dcf-mc-axis { stroke: #334155; }
html[data-theme="dark"] .dcf-mc-tick { fill: #94a3b8; }
html[data-theme="dark"] .dcf-mc-price-line { stroke: #f8fafc; }
html[data-theme="dark"] .dcf-mc-price-lbl { fill: #f8fafc; }
html[data-theme="dark"] .dcf-mc-p50-line { stroke: #818cf8; }
html[data-theme="dark"] .dcf-mc-p50-lbl { fill: #a5b4fc; }
html[data-theme="dark"] .dcf-terminal-row { background: rgba(99, 102, 241, 0.16) !important; }
html[data-theme="dark"] .dcf-card.is-now { background: linear-gradient(180deg, rgba(99, 102, 241, 0.12) 0%, #162033 100%); border-color: rgba(129, 140, 248, 0.3); }
html[data-theme="dark"] .dcf-card.is-forecast { background: linear-gradient(180deg, rgba(16, 185, 129, 0.11) 0%, #162033 100%); border-color: rgba(52, 211, 153, 0.3); }
html[data-theme="dark"] .dcf-card.is-forecast .dcf-card-tag { background: rgba(16, 185, 129, 0.22); color: #6ee7b7; }
html[data-theme="dark"] .dcf-field-hint { color: #67e8f9; }
html[data-theme="dark"] .dcf-mini-pill { background: #0f172a; border-color: rgba(148, 163, 184, 0.2); color: #cbd5e1; }
html[data-theme="dark"] .dcf-mini-pill strong { color: #f8fafc; }
html[data-theme="dark"] .dcf-mini-pill.is-accent { background: rgba(99, 102, 241, 0.2); border-color: rgba(129, 140, 248, 0.38); color: #c7d2fe; }
html[data-theme="dark"] .dcf-mini-pill.is-accent strong { color: #ffffff; }
html[data-theme="dark"] .dcf-fcff-bar { background: #0f172a; border-color: rgba(52, 211, 153, 0.34); color: #6ee7b7; }
html[data-theme="dark"] .dcf-horizon-row > span { color: #cbd5e1 !important; }
html[data-theme="dark"] #dcf-kd-view[readonly] { background: #1e293b; color: #94a3b8; }

/* Dark Mode Dual-Model DCF Football Field, Discrepancies & Model Comparison */
html[data-theme="dark"] .dcf-ff-card { background: #162033; border-color: rgba(129, 140, 248, 0.28); }
html[data-theme="dark"] .dcf-ff-head h3,
html[data-theme="dark"] .dcf-ff-model-lbl { color: #f8fafc; }
html[data-theme="dark"] .dcf-ff-legend { color: #94a3b8; }
html[data-theme="dark"] .dcf-ff-track { background: #0f172a; border-color: rgba(148, 163, 184, 0.22); }
html[data-theme="dark"] .dcf-ff-dot { background: #0f172a; border-color: #f8fafc; }
html[data-theme="dark"] .dcf-ff-price-line { background: #f8fafc; }
html[data-theme="dark"] .dcf-ff-range-txt { color: #e2e8f0; }

html[data-theme="dark"] .dcf-diff-panel { background: linear-gradient(155deg, rgba(245, 158, 11, 0.14) 0%, #162033 72%, rgba(244, 63, 94, 0.12) 100%); border-color: rgba(251, 191, 36, 0.4); }
html[data-theme="dark"] .dcf-diff-panel.is-agreed { background: linear-gradient(155deg, rgba(16, 185, 129, 0.15) 0%, #162033 80%); border-color: rgba(52, 211, 153, 0.36); }
html[data-theme="dark"] .dcf-diff-title { color: #fcd34d; }
html[data-theme="dark"] .dcf-diff-panel.is-agreed .dcf-diff-title { color: #6ee7b7; }
html[data-theme="dark"] .dcf-diff-card { background: #0f172a; border-color: rgba(251, 191, 36, 0.28); }
html[data-theme="dark"] .dcf-diff-field { color: #f8fafc; }
html[data-theme="dark"] .dcf-diff-btn { background: #1e293b; border-color: rgba(148, 163, 184, 0.26); color: #e2e8f0; }
html[data-theme="dark"] .dcf-diff-btn.is-neon { background: rgba(14, 165, 233, 0.2); border-color: rgba(56, 189, 248, 0.42); color: #7dd3fc; }
html[data-theme="dark"] .dcf-diff-btn.is-opus { background: rgba(168, 85, 247, 0.2); border-color: rgba(192, 132, 252, 0.42); color: #e9d5ff; }
html[data-theme="dark"] .dcf-diff-btn.is-yahoo { background: #1e293b; border-color: rgba(148, 163, 184, 0.32); color: #cbd5e1; }
html[data-theme="dark"] .dcf-diff-btn.active { box-shadow: 0 0 0 2px #34d399; }

html[data-theme="dark"] .dcf-model-col { background: #131c2e; border-color: var(--dm-border, rgba(148, 163, 184, 0.24)); }
html[data-theme="dark"] .dcf-model-col.is-neon { --dm-border: rgba(56, 189, 248, 0.36); --dm-head-bg: rgba(14, 165, 233, 0.2); --dm-head-fg: #7dd3fc; }
html[data-theme="dark"] .dcf-model-col.is-opus { --dm-border: rgba(192, 132, 252, 0.36); --dm-head-bg: rgba(168, 85, 247, 0.2); --dm-head-fg: #e9d5ff; }
html[data-theme="dark"] .dcf-model-head { border-bottom-color: rgba(148, 163, 184, 0.16); }
html[data-theme="dark"] .dcf-model-load-btn { background: #0f172a; border-color: var(--dm-border); color: var(--dm-head-fg); }
html[data-theme="dark"] .dcf-model-load-btn:hover { background: var(--dm-head-bg); color: #ffffff; }

html[data-theme="dark"] .dcf-sc-card { background: #0f172a; border-color: var(--sc-b, rgba(148, 163, 184, 0.22)); }
html[data-theme="dark"] .dcf-sc-card.is-bear { --sc-b: rgba(251, 113, 133, 0.36); --sc-bg: rgba(244, 63, 94, 0.22); --sc-fg: #fda4af; background: rgba(244, 63, 94, 0.08); }
html[data-theme="dark"] .dcf-sc-card.is-neutral { --sc-b: rgba(129, 140, 248, 0.38); --sc-bg: rgba(99, 102, 241, 0.22); --sc-fg: #c7d2fe; background: rgba(99, 102, 241, 0.09); }
html[data-theme="dark"] .dcf-sc-card.is-bull { --sc-b: rgba(52, 211, 153, 0.36); --sc-bg: rgba(16, 185, 129, 0.22); --sc-fg: #6ee7b7; background: rgba(16, 185, 129, 0.08); }
html[data-theme="dark"] .dcf-sc-iv { color: #f8fafc; }
html[data-theme="dark"] .dcf-sc-up.is-pos { color: #34d399; }
html[data-theme="dark"] .dcf-sc-up.is-neg { color: #fb7185; }
html[data-theme="dark"] .dcf-sc-apply { background: var(--sc-bg); border-color: var(--sc-b); color: var(--sc-fg); }
html[data-theme="dark"] .dcf-sc-chip { background: #1e293b; color: #cbd5e1; }
html[data-theme="dark"] .dcf-sc-chip.is-term { background: var(--sc-bg); color: var(--sc-fg); }
html[data-theme="dark"] .dcf-sc-arg { color: #cbd5e1; }
html[data-theme="dark"] .dcf-sc-arg strong { color: #f8fafc; }

html[data-theme="dark"] .dcf-sens-box { background: #0f172a; border-color: rgba(148, 163, 184, 0.18); }
html[data-theme="dark"] .dcf-sens-title { color: #94a3b8; }
html[data-theme="dark"] .dcf-sens-cell.is-center { box-shadow: inset 0 0 0 2px #818cf8; }
html[data-theme="dark"] .dcf-ai-stage-bar { background: linear-gradient(145deg, rgba(16, 185, 129, 0.1) 0%, #131c2e 100%); border-color: rgba(52, 211, 153, 0.34); }
html[data-theme="dark"] .dcf-ai-stage-bar.is-disagreed { background: linear-gradient(145deg, rgba(245, 158, 11, 0.14) 0%, #131c2e 100%); border-color: rgba(251, 191, 36, 0.42); }
html[data-theme="dark"] .dcf-ai-stage-k,
html[data-theme="dark"] .dcf-ai-stage-vs { color: #94a3b8; }
html[data-theme="dark"] .dcf-ai-stage-consensus.is-agreed { background: rgba(16, 185, 129, 0.18); color: #6ee7b7; border-color: rgba(52, 211, 153, 0.36); }
html[data-theme="dark"] .dcf-ai-stage-consensus.is-disagreed { background: rgba(245, 158, 11, 0.2); color: #fcd34d; border-color: rgba(251, 191, 36, 0.4); }
html[data-theme="dark"] .dcf-empty-state { background: linear-gradient(160deg, #131c2e 0%, #0f172a 60%, rgba(6, 182, 212, 0.08) 100%); border-color: rgba(129, 140, 248, 0.34); }
html[data-theme="dark"] .dcf-empty-state.is-qual { background: linear-gradient(160deg, rgba(236, 72, 153, 0.09) 0%, #0f172a 60%, rgba(139, 92, 246, 0.09) 100%); border-color: rgba(244, 114, 182, 0.34); }
html[data-theme="dark"] .dcf-empty-state h3 { color: #f8fafc; }
html[data-theme="dark"] .dcf-empty-state p { color: #94a3b8; }
html[data-theme="dark"] .dcf-empty-manual-btn { background: #162033; border-color: rgba(148, 163, 184, 0.26); color: #cbd5e1; }
html[data-theme="dark"] .dcf-empty-manual-btn:hover { border-color: #818cf8; color: #ffffff; }
html[data-theme="dark"] .dcf-eq-stage { background: linear-gradient(160deg, #131c2e 0%, #0f172a 60%, rgba(16, 185, 129, 0.08) 100%); border-color: rgba(148, 163, 184, 0.2); }
html[data-theme="dark"] .dcf-eq-numerator { background: #162033; border-color: rgba(129, 140, 248, 0.34); }
html[data-theme="dark"] .dcf-eq-num-sub { border-top-color: rgba(148, 163, 184, 0.16); color: #94a3b8; }
html[data-theme="dark"] .dcf-eq-num-sub strong { color: #f8fafc; }
html[data-theme="dark"] .dcf-eq-term { background: #0f172a; border-color: rgba(148, 163, 184, 0.18); }
html[data-theme="dark"] .dcf-eq-term.is-shares { background: #162033; border-color: rgba(129, 140, 248, 0.32); }
html[data-theme="dark"] .dcf-eq-k { color: #94a3b8; }
html[data-theme="dark"] .dcf-eq-v { color: #f8fafc; }
html[data-theme="dark"] .dcf-eq-op { color: #818cf8; }
html[data-theme="dark"] .dcf-eq-op.is-big { color: #34d399; }
html[data-theme="dark"] .dcf-eq-result { background: linear-gradient(135deg, rgba(16, 185, 129, 0.22) 0%, rgba(14, 165, 233, 0.18) 58%, rgba(99, 102, 241, 0.2) 100%); border-color: #34d399; box-shadow: 0 14px 30px -14px rgba(16, 185, 129, 0.45); }
html[data-theme="dark"] .dcf-eq-result.is-neg { background: linear-gradient(135deg, rgba(244, 63, 94, 0.22) 0%, rgba(225, 29, 72, 0.14) 60%, rgba(99, 102, 241, 0.16) 100%); border-color: #fb7185; box-shadow: 0 14px 30px -14px rgba(244, 63, 94, 0.4); }
html[data-theme="dark"] .dcf-eq-res-lbl { color: #6ee7b7; }
html[data-theme="dark"] .dcf-eq-result.is-neg .dcf-eq-res-lbl { color: #fda4af; }
html[data-theme="dark"] .dcf-eq-res-val { color: #ecfdf5; }
html[data-theme="dark"] .dcf-eq-result.is-neg .dcf-eq-res-val { color: #ffe4e6; }
html[data-theme="dark"] .dcf-eq-res-up { background: rgba(16, 185, 129, 0.24); color: #a7f3d0; }
html[data-theme="dark"] .dcf-eq-result.is-neg .dcf-eq-res-up { background: rgba(244, 63, 94, 0.24); color: #fecdd3; }
html[data-theme="dark"] .dcf-model-lc-pill { background: rgba(99, 102, 241, 0.24); color: #c7d2fe; }
html[data-theme="dark"] .dcf-model-lc-note { background: #0f172a; border-color: rgba(148, 163, 184, 0.16); color: #cbd5e1; }
html[data-theme="dark"] .dcf-sc-prob { background: rgba(148, 163, 184, 0.16); color: #e2e8f0; }
html[data-theme="dark"] .dcf-consensus-card { background: linear-gradient(155deg, rgba(79, 70, 229, 0.12) 0%, #162033 55%, rgba(16, 185, 129, 0.1) 100%); border-color: rgba(129, 140, 248, 0.34); }
html[data-theme="dark"] .dcf-cons-title,
html[data-theme="dark"] .dcf-cons-exp-val,
html[data-theme="dark"] .dcf-cons-sc-prob,
html[data-theme="dark"] .dcf-cons-sc-iv,
html[data-theme="dark"] .dcf-cons-reason-head { color: #f8fafc; }
html[data-theme="dark"] .dcf-cons-expected,
html[data-theme="dark"] .dcf-cons-sc-card,
html[data-theme="dark"] .dcf-cons-reason-box { background: #0f172a; border-color: rgba(148, 163, 184, 0.18); }
html[data-theme="dark"] .dcf-cons-sc-card.is-top-prob { border-color: #818cf8; box-shadow: 0 8px 22px -12px rgba(99, 102, 241, 0.55); }
html[data-theme="dark"] .dcf-cons-sc-card.is-top-prob.is-bull { border-color: #34d399; }
html[data-theme="dark"] .dcf-cons-sc-card.is-top-prob.is-bear { border-color: #fb7185; }
html[data-theme="dark"] .dcf-cons-exp-lbl,
html[data-theme="dark"] .dcf-cons-sc-split { color: #94a3b8; }
html[data-theme="dark"] .dcf-cons-reason-txt { color: #cbd5e1; }
html[data-theme="dark"] .dcf-cons-prob-track { background: #1e293b; }
html[data-theme="dark"] .dcf-cons-verdict-badge.is-neutral { background: rgba(99, 102, 241, 0.22); color: #c7d2fe; border-color: rgba(129, 140, 248, 0.4); }
html[data-theme="dark"] .dcf-cons-verdict-badge.is-bull { background: rgba(16, 185, 129, 0.2); color: #6ee7b7; border-color: rgba(52, 211, 153, 0.4); }
html[data-theme="dark"] .dcf-cons-verdict-badge.is-bear { background: rgba(244, 63, 94, 0.2); color: #fda4af; border-color: rgba(251, 113, 133, 0.4); }
html[data-theme="dark"] #dcf-cashflow-table td.dcf-tax-climb { color: #38bdf8; }
html[data-theme="dark"] #dcf-cashflow-table td.dcf-tax-shield { color: #34d399; }

/* Dark Mode Soft Analysis */
html[data-theme="dark"] .qual-score-card { background: linear-gradient(155deg, rgba(219, 39, 119, 0.15) 0%, #162033 65%, rgba(99, 102, 241, 0.15) 100%); border-color: rgba(244, 114, 182, 0.3); }
html[data-theme="dark"] .qual-score-big { color: #f8fafc; }
html[data-theme="dark"] .qual-dcf-hint { background: rgba(15, 23, 42, 0.72); border-color: rgba(148, 163, 184, 0.18); color: #cbd5e1; }
html[data-theme="dark"] .qual-pillars-card,
html[data-theme="dark"] .qual-radar-card,
html[data-theme="dark"] .qual-evidence-strip,
html[data-theme="dark"] .qual-pillar-section { background: #162033; border-color: rgba(148, 163, 184, 0.16); }
html[data-theme="dark"] .qual-pillar-bar-head,
html[data-theme="dark"] .qual-pillar-head h3,
html[data-theme="dark"] .qual-crit-q,
html[data-theme="dark"] .qual-ev-chip strong { color: #f8fafc; }
html[data-theme="dark"] .qual-pillar-bar-head span:last-child,
html[data-theme="dark"] .qual-crit-meta { color: #94a3b8; }
html[data-theme="dark"] .qual-bar-track,
html[data-theme="dark"] .qual-score-btns { background: #0f172a; }
html[data-theme="dark"] .qual-crit-row,
html[data-theme="dark"] .qual-ev-chip,
html[data-theme="dark"] .qual-notes-textarea { background: #0f172a; border-color: rgba(148, 163, 184, 0.18); color: #e2e8f0; }
html[data-theme="dark"] .qual-ev-chip.is-pos { background: rgba(16, 185, 129, 0.18); color: #6ee7b7; border-color: rgba(52, 211, 153, 0.34); }
html[data-theme="dark"] .qual-ev-chip.is-neg { background: rgba(244, 63, 94, 0.18); color: #fda4af; border-color: rgba(251, 113, 133, 0.34); }
html[data-theme="dark"] .qual-summary-box { background: #162033; border-color: rgba(129, 140, 248, 0.32); color: #e2e8f0; }
html[data-theme="dark"] .qual-source-link { background: rgba(14, 165, 233, 0.18); color: #7dd3fc; border-color: rgba(56, 189, 248, 0.32); }
html[data-theme="dark"] .qual-pillar-section.is-company { --qp-border: rgba(129, 140, 248, 0.32); --qp-bg: rgba(99, 102, 241, 0.22); --qp-fg: #c7d2fe; }
html[data-theme="dark"] .qual-pillar-section.is-product { --qp-border: rgba(52, 211, 153, 0.32); --qp-bg: rgba(16, 185, 129, 0.2); --qp-fg: #6ee7b7; }
html[data-theme="dark"] .qual-pillar-section.is-environment { --qp-border: rgba(244, 114, 182, 0.32); --qp-bg: rgba(236, 72, 153, 0.2); --qp-fg: #f9a8d4; }
html[data-theme="dark"] .qual-sbtn { color: #94a3b8; }
html[data-theme="dark"] .qual-sbtn:hover { background: #1e293b; color: #f8fafc; }
html[data-theme="dark"] .qual-web-toggle,
html[data-theme="dark"] .qual-save-btn { background: rgba(16, 185, 129, 0.16); color: #6ee7b7; border-color: rgba(52, 211, 153, 0.36); }
html[data-theme="dark"] .qual-radar-grid { stroke: #334155; }
html[data-theme="dark"] .qual-radar-label { fill: #e2e8f0; }

/* Dark Mode Company Picker, Centered Banners & Dual-Model Disagreement Review */
html[data-theme="dark"] .co-picker-bar { background: #131c2e; border-color: rgba(148, 163, 184, 0.18); }
html[data-theme="dark"] .co-chip { background: #0f172a; border-color: rgba(148, 163, 184, 0.22); color: #e2e8f0; }
html[data-theme="dark"] .co-chip:hover { background: #1e293b; border-color: rgba(129, 140, 248, 0.5); color: #ffffff; }
html[data-theme="dark"] .co-chip.active { background: linear-gradient(135deg, #4338ca, #6d28d9); border-color: transparent; color: #ffffff; box-shadow: 0 8px 18px -10px rgba(99, 102, 241, 0.7); }
html[data-theme="dark"] .co-chip-name { color: inherit; }
html[data-theme="dark"] .co-chip-sym { background: rgba(148, 163, 184, 0.16); color: #cbd5e1; }
html[data-theme="dark"] .co-chip.active .co-chip-sym { background: rgba(255, 255, 255, 0.18); color: #ffffff; }
html[data-theme="dark"] .co-add-input { background: #0f172a; border-color: rgba(148, 163, 184, 0.24); color: #f8fafc; }
html[data-theme="dark"] .co-add-btn { background: #1e293b; border-color: rgba(129, 140, 248, 0.42); color: #c7d2fe; }
html[data-theme="dark"] .co-add-btn:hover { background: #312e81; color: #ffffff; }
html[data-theme="dark"] .co-active-banner {
  background: linear-gradient(145deg, rgba(6, 182, 212, 0.13) 0%, #162033 50%, rgba(129, 140, 248, 0.15) 100%);
  border-color: rgba(129, 140, 248, 0.3);
}
html[data-theme="dark"] .co-active-banner.is-qual {
  background: linear-gradient(145deg, rgba(236, 72, 153, 0.14) 0%, #162033 52%, rgba(139, 92, 246, 0.14) 100%);
  border-color: rgba(244, 114, 182, 0.3);
}
html[data-theme="dark"] .co-active-name { color: #f8fafc; }
html[data-theme="dark"] .co-active-ticker { background: rgba(99, 102, 241, 0.24); color: #c7d2fe; border-color: rgba(129, 140, 248, 0.36); }
html[data-theme="dark"] .co-active-meta { color: #94a3b8; }
html[data-theme="dark"] .qual-pillar-footer { background: #0f172a; border-top-color: rgba(148, 163, 184, 0.18); }
html[data-theme="dark"] .qual-pillar-footer-lbl { color: #cbd5e1; }
html[data-theme="dark"] .qual-pillar-footer-val { color: var(--qp-fg, #f8fafc); }
html[data-theme="dark"] .qual-model-chip.is-neon { background: rgba(14, 165, 233, 0.18); color: #7dd3fc; border-color: rgba(56, 189, 248, 0.36); }
html[data-theme="dark"] .qual-model-chip.is-opus { background: rgba(217, 70, 239, 0.18); color: #f0abfc; border-color: rgba(232, 121, 249, 0.36); }
html[data-theme="dark"] .qual-crit-row.is-disagreed { background: rgba(245, 158, 11, 0.12); border-color: rgba(251, 191, 36, 0.42); }
html[data-theme="dark"] .qual-diff-mini { background: rgba(245, 158, 11, 0.22); color: #fde68a; border-color: rgba(251, 191, 36, 0.42); }
html[data-theme="dark"] .qual-disagree-panel { background: rgba(245, 158, 11, 0.1); border-color: rgba(251, 191, 36, 0.36); }
html[data-theme="dark"] .qual-disagree-panel.is-agreed { background: rgba(16, 185, 129, 0.12); border-color: rgba(52, 211, 153, 0.36); }
html[data-theme="dark"] .qual-disagree-title { color: #fde68a; }
html[data-theme="dark"] .qual-disagree-panel.is-agreed .qual-disagree-title { color: #6ee7b7; }
html[data-theme="dark"] .qual-disagree-sub { color: #cbd5e1; }
html[data-theme="dark"] .qual-disagree-badge { background: rgba(245, 158, 11, 0.24); color: #fde68a; }
html[data-theme="dark"] .qual-disagree-card { background: #0f172a; border-color: rgba(251, 191, 36, 0.28); }
html[data-theme="dark"] .qual-disagree-q { color: #f8fafc; }
html[data-theme="dark"] .qual-disagree-models,
html[data-theme="dark"] .qual-disagree-reason { color: #cbd5e1; }
html[data-theme="dark"] .qual-disagree-foot { border-top-color: rgba(148, 163, 184, 0.14); color: #94a3b8; }
html[data-theme="dark"] .qual-view-tabs { background: #0f172a; border-color: rgba(148, 163, 184, 0.2); }
html[data-theme="dark"] .qual-view-tab { color: #94a3b8; }
html[data-theme="dark"] .qual-view-tab:hover { color: #f8fafc; background: rgba(30, 41, 59, 0.8); }
html[data-theme="dark"] .qual-view-tab.active { background: #1e293b; color: #f8fafc; box-shadow: none; }
html[data-theme="dark"] .qual-tab-count { background: rgba(236, 72, 153, 0.22); color: #f9a8d4; }
html[data-theme="dark"] .qual-date-pill { background: rgba(16, 185, 129, 0.18); color: #6ee7b7; border-color: rgba(52, 211, 153, 0.36); }
html[data-theme="dark"] .qual-archive-section-head h3,
html[data-theme="dark"] .qual-archive-name,
html[data-theme="dark"] .qual-archive-big { color: #f8fafc; }
html[data-theme="dark"] .qual-archive-card { background: #162033; border-color: rgba(148, 163, 184, 0.18); }
html[data-theme="dark"] .qual-archive-card:hover { border-color: rgba(167, 139, 250, 0.45); }
html[data-theme="dark"] .qual-archive-pillars,
html[data-theme="dark"] .qual-archive-sum { color: #cbd5e1; }
html[data-theme="dark"] .qual-archive-foot { border-top-color: rgba(148, 163, 184, 0.14); }
html[data-theme="dark"] .qual-archive-del-btn { background: rgba(244, 63, 94, 0.16); color: #fda4af; border-color: rgba(251, 113, 133, 0.34); }
html[data-theme="dark"] .qual-archive-del-btn:hover { background: rgba(244, 63, 94, 0.26); }
html[data-theme="dark"] .qual-archive-empty { background: #131c2e; border-color: rgba(148, 163, 184, 0.22); color: #94a3b8; }

/* Dark Mode Unified Company Analysis ('Analiza spółek') Hub */
html[data-theme="dark"] .ca-shell-panel {
  background:
    radial-gradient(ellipse 55% 40% at 0% 0%, rgba(236, 72, 153, 0.1) 0%, transparent 56%),
    radial-gradient(ellipse 55% 40% at 100% 0%, rgba(6, 182, 212, 0.11) 0%, transparent 56%),
    #111827;
  border-color: rgba(129, 140, 248, 0.28);
}
html[data-theme="dark"] .ca-topbar { border-bottom-color: rgba(148, 163, 184, 0.16); }
html[data-theme="dark"] .ca-search-input { background: #0f172a; border-color: rgba(129, 140, 248, 0.32); color: #f8fafc; }
html[data-theme="dark"] .ca-search-input:focus { background: #0f172a; border-color: #818cf8; box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.22); }
html[data-theme="dark"] .ca-search-icon { color: #94a3b8; }
html[data-theme="dark"] .ca-search-dropdown { background: #162033; border-color: rgba(129, 140, 248, 0.34); box-shadow: 0 24px 48px -18px rgba(0, 0, 0, 0.72); }
html[data-theme="dark"] .ca-search-item:hover,
html[data-theme="dark"] .ca-search-item.is-hi { background: rgba(99, 102, 241, 0.22); }
html[data-theme="dark"] .ca-search-item-name { color: #f8fafc; }
html[data-theme="dark"] .ca-search-item-sub,
html[data-theme="dark"] .ca-search-empty { color: #94a3b8; }
html[data-theme="dark"] .ca-exch-pill { background: #0f172a; color: #cbd5e1; }
html[data-theme="dark"] .ca-monitor-btn { background: #0f172a; border-color: rgba(129, 140, 248, 0.32); color: #c7d2fe; }
html[data-theme="dark"] .ca-monitor-btn:hover { background: #1e293b; border-color: #818cf8; color: #ffffff; }
html[data-theme="dark"] .ca-monitor-count { background: rgba(99, 102, 241, 0.26); color: #c7d2fe; }
html[data-theme="dark"] .co-mini-badge.is-qual { background: rgba(236, 72, 153, 0.24); color: #f9a8d4; }
html[data-theme="dark"] .co-mini-badge.is-dcf { background: rgba(6, 182, 212, 0.24); color: #67e8f9; }
html[data-theme="dark"] .co-chip.active .co-mini-badge.is-qual,
html[data-theme="dark"] .co-chip.active .co-mini-badge.is-dcf { background: rgba(255, 255, 255, 0.22); color: #ffffff; border-color: transparent; }
html[data-theme="dark"] .ca-refresh-mini { background: #0f172a; border-color: rgba(148, 163, 184, 0.24); color: #cbd5e1; }
html[data-theme="dark"] .ca-refresh-mini:hover { border-color: #818cf8; color: #ffffff; }
html[data-theme="dark"] .ca-split-tile {
  background: linear-gradient(155deg, #162033 0%, #111827 56%, var(--ca-dark-bg) 100%);
  border-color: var(--ca-dark-border);
  box-shadow: 0 14px 32px -20px rgba(0, 0, 0, 0.72);
}
html[data-theme="dark"] .ca-split-tile.is-qual {
  --ca-accent: #f472b6;
  --ca-dark-bg: rgba(236, 72, 153, 0.16);
  --ca-dark-border: rgba(244, 114, 182, 0.36);
  --ca-bg: rgba(236, 72, 153, 0.18);
  --ca-border: rgba(244, 114, 182, 0.36);
  --ca-ink: #fbcfe8;
}
html[data-theme="dark"] .ca-split-tile.is-dcf {
  --ca-accent: #22d3ee;
  --ca-dark-bg: rgba(6, 182, 212, 0.16);
  --ca-dark-border: rgba(34, 211, 238, 0.36);
  --ca-bg: rgba(6, 182, 212, 0.18);
  --ca-border: rgba(34, 211, 238, 0.36);
  --ca-ink: #a5f3fc;
}
html[data-theme="dark"] .ca-tile-title { color: #f8fafc; }
html[data-theme="dark"] .ca-tile-desc,
html[data-theme="dark"] .ca-tile-date { color: #94a3b8; }
html[data-theme="dark"] .ca-tile-foot { border-top-color: rgba(148, 163, 184, 0.14); }
html[data-theme="dark"] .ca-monitor-head h3,
html[data-theme="dark"] .ca-mon-name,
html[data-theme="dark"] .ca-mon-box-val { color: #f8fafc; }
html[data-theme="dark"] .ca-mon-card { background: #162033; border-color: rgba(148, 163, 184, 0.2); }
html[data-theme="dark"] .ca-mon-box { background: #0f172a; border-color: rgba(148, 163, 184, 0.16); }
html[data-theme="dark"] .ca-mon-box.is-qual { background: rgba(236, 72, 153, 0.08); border-color: rgba(244, 114, 182, 0.28); }
html[data-theme="dark"] .ca-mon-box.is-dcf { background: rgba(6, 182, 212, 0.08); border-color: rgba(34, 211, 238, 0.28); }
html[data-theme="dark"] .ca-mon-box-lbl { color: #94a3b8; }
html[data-theme="dark"] .ca-mon-box-meta { color: #cbd5e1; }
html[data-theme="dark"] .ca-mon-foot { border-top-color: rgba(148, 163, 184, 0.14); }
html[data-theme="dark"] .ca-mon-btn.is-del { background: rgba(244, 63, 94, 0.16); color: #fda4af; border-color: rgba(251, 113, 133, 0.34); }
html[data-theme="dark"] .ca-mon-del-mini { background: rgba(244, 63, 94, 0.16); color: #fda4af; border-color: rgba(251, 113, 133, 0.34); }
html[data-theme="dark"] .ca-mon-del-mini:hover { background: rgba(244, 63, 94, 0.28); color: #ffe4e6; }
html[data-theme="dark"] .ca-tile-metric.is-empty { color: #64748b; }

/* Dark Mode Portfolio AI Insights Chat Studio */
html[data-theme="dark"] .ai-ctrl-frame { background: #162033 !important; border-color: rgba(148, 163, 184, 0.24) !important; box-shadow: none; }
html[data-theme="dark"] .ai-ctrl-frame.is-engine .ai-ctrl-tag { color: #6ee7b7; }
html[data-theme="dark"] .ai-ctrl-frame.is-model .ai-ctrl-tag { color: #a5b4fc; }
html[data-theme="dark"] .ai-ctrl-frame.is-lang .ai-ctrl-tag { color: #7dd3fc; }
html[data-theme="dark"] .ai-ctrl-select { background: #0f172a; color: #f1f5f9; border-color: rgba(148, 163, 184, 0.24); }
html[data-theme="dark"] .ai-ctrl-btn.is-new { background: rgba(16, 185, 129, 0.16); border-color: rgba(52, 211, 153, 0.36); color: #6ee7b7; }
html[data-theme="dark"] .ai-ctrl-btn.is-keys { background: rgba(245, 158, 11, 0.16); border-color: rgba(251, 191, 36, 0.36); color: #fcd34d; }
html[data-theme="dark"] .ai-settings-drawer { background: #162033; border-color: rgba(167, 139, 250, 0.3); }
html[data-theme="dark"] .ai-settings-head strong,
html[data-theme="dark"] .ai-key-label-row { color: #f8fafc; }
html[data-theme="dark"] .ai-settings-head p { color: #cbd5e1; }
html[data-theme="dark"] .ai-starter-card {
  background: #162033 !important;
  border-color: rgba(148, 163, 184, 0.2) !important;
}
html[data-theme="dark"] .ai-starter-card:hover:not(:disabled) { border-color: var(--st-accent, #818cf8) !important; background: #1e293b !important; }
html[data-theme="dark"] .ai-starter-title { color: #e2e8f0 !important; }
html[data-theme="dark"] .ai-starter-dot { box-shadow: none; }
html[data-theme="dark"] .ai-chat-thread { background: #0f172a; border-color: rgba(148, 163, 184, 0.16); }
html[data-theme="dark"] .ai-chat-empty { color: #94a3b8; }
html[data-theme="dark"] .ai-chat-empty strong { color: #f8fafc; }
html[data-theme="dark"] .ai-chat-msg.is-assistant { background: #162033; border-color: rgba(129, 140, 248, 0.3); color: #e2e8f0; }
html[data-theme="dark"] .ai-chat-msg.is-assistant strong { color: #f8fafc; }
html[data-theme="dark"] .ai-chat-msg.is-assistant code { background: rgba(99, 102, 241, 0.24); color: #c7d2fe; }
html[data-theme="dark"] .ai-sec-block { background: #0f172a !important; border-color: rgba(148, 163, 184, 0.16) !important; }
html[data-theme="dark"] .ai-chat-msg.is-assistant h3 { background: rgba(99, 102, 241, 0.22); color: #e0e7ff; }
html[data-theme="dark"] .ai-typing-bubble { background: #162033; border-color: rgba(129, 140, 248, 0.36); }
html[data-theme="dark"] .ai-typing-title { color: #c7d2fe; }
html[data-theme="dark"] .ai-chat-composer { background: #0f172a; border-color: rgba(129, 140, 248, 0.32); }
html[data-theme="dark"] .ai-chat-input { color: #f8fafc; }
html[data-theme="dark"] .ai-status-pill.is-ready { background: rgba(16, 185, 129, 0.18); color: #6ee7b7; border-color: rgba(52, 211, 153, 0.36); }
html[data-theme="dark"] .ai-status-pill.is-demo { background: rgba(139, 92, 246, 0.2); color: #ddd6fe; border-color: rgba(167, 139, 250, 0.38); }
html[data-theme="dark"] .ai-status-pill.is-setup { background: rgba(245, 158, 11, 0.18); color: #fcd34d; border-color: rgba(251, 191, 36, 0.36); }
"""


def _now_warsaw() -> datetime:
    """Current report-generation timestamp in Polish local time (Europe/Warsaw, DST-safe)."""
    return datetime.now(ZoneInfo("Europe/Warsaw"))


def _ensure_benchmark_levels(data: ReportData) -> dict[str, pd.Series]:
    """Return currency-adjusted index levels ordered identically to ``data.benchmarks``."""
    if data.benchmark_levels:
        return {
            key: data.benchmark_levels[key]
            for key in data.benchmarks
            if key in data.benchmark_levels
        }
    curr = data.currency.lower()
    dep_col = f"deposits_{curr}"
    result: dict[str, pd.Series] = {}
    if data.nav is None or data.nav.empty or dep_col not in data.nav.columns:
        return result
    deposits = data.nav[dep_col].astype(float)
    for key, sim in data.benchmarks.items():
        if sim is None or sim.dropna().empty:
            result[key] = pd.Series(dtype=float)
            continue
        aligned = sim.reindex(data.nav.index, method="ffill").dropna()
        if aligned.empty:
            result[key] = pd.Series(dtype=float)
            continue
        dep_view = deposits.reindex(aligned.index, method="ffill").fillna(0.0)
        flows = dep_view.diff().fillna(dep_view.iloc[0])
        wealth = 1.0
        vals: list[float] = []
        prev_val = 0.0
        for val, flow in zip(
            aligned.to_numpy(dtype=float), flows.to_numpy(dtype=float), strict=False
        ):
            if prev_val > 0:
                ratio = (val - flow) / prev_val
                if ratio > 0:
                    wealth *= ratio
            vals.append(wealth)
            prev_val = val
        result[key] = pd.Series(vals, index=aligned.index, dtype=float)
    return result


def _benchmark_modes_payload(
    data: ReportData,
    roi_fig: go.Figure,
    twr_fig: go.Figure,
    *,
    lang: str = "en",
) -> dict[str, object]:
    """Build synchronized ROI (cash-flow) and TWR (time-weighted) chart payloads."""
    lang = normalize_language(lang)
    return {
        "roi": {
            "heading": _chart_heading(roi_fig, lang=lang),
            "caption": tr(lang, "bench_caption_roi"),
            "portfolio_final": _fmt_pct(data.measures.roi),
            "fig": json.loads(_report_figure(roi_fig, "chart-benchmark").to_json()),
        },
        "twr": {
            "heading": _chart_heading(twr_fig, lang=lang),
            "caption": tr(lang, "bench_caption_twr"),
            "portfolio_final": _fmt_pct(data.measures.twr),
            "fig": json.loads(_report_figure(twr_fig, "chart-benchmark").to_json()),
        },
    }


def build_live_payload(
    data: ReportData,
    custom_tickers: list[str] | None = None,
    *,
    language: str = "en",
) -> dict[str, object]:
    """Build live HTML fragments and metadata for in-place DOM updates."""
    lang = normalize_language(language)
    now_ts = _now_warsaw()
    tz_abbr = now_ts.tzname() or "CET"
    now_str = f"{now_ts.strftime('%H:%M:%S')} {tz_abbr}"
    generated_str = f"{now_ts.strftime('%Y-%m-%d %H:%M:%S')} {tz_abbr}"
    figures = report_figures(data)
    twr_fig = build_twr_comparison_figure(
        data.nav, data.twr_returns, _ensure_benchmark_levels(data), data.currency
    )
    return {
        "currency": data.currency,
        "as_of": f"{data.measures.as_of} ({now_str})",
        "time_label": now_str,
        "period_days": f"{data.measures.period_days} {tr(lang, 'days')}",
        "generated": generated_str,
        "charts": {
            key: json.loads(_report_figure(fig, key).to_json()) for key, fig in figures.items()
        },
        "chart_headings": {key: _chart_heading(fig, lang=lang) for key, fig in figures.items()},
        "benchmark_modes": _benchmark_modes_payload(
            data, figures["chart-benchmark"], twr_fig, lang=lang
        ),
        "custom_benchmarks": [
            build_custom_benchmark_payload(data.accounts, data.nav, ticker, data.currency)
            for ticker in (custom_tickers or [])
        ],
        "kpi_html": _kpi_section(data, lang=lang),
        "attribution_html": _attribution_section(data.attribution),
        "conversion_html": _conversion_summary_section(
            data.conversion_stats, data.conversion_losses
        ),
        "income_html": _income_table(data.income),
        "risk_html": _risk_cards_html(data.risk, data.trade_stats, lang=lang),
        "company_pnl_html": _table_html(format_company_pnl_table(data.company_pnl, data.currency)),
        "holdings_structure_html": _holdings_structure_html(
            build_holdings_structure_data(data), lang=lang
        ),
    }


def report_figures(data: ReportData) -> dict[str, go.Figure]:
    return {
        "chart-nav": plot_nav_with_deposits(data.nav, data.currency),
        "chart-deposits": plot_monthly_deposits(_ensure_deposit_ops(data), data.currency),
        "chart-monthly": plot_monthly_returns_heatmap(data.twr_returns, data.currency),
        "chart-benchmark": build_return_comparison_figure(data.nav, data.benchmarks, data.currency),
        "chart-pnl": plot_company_pnl(data.company_pnl, data.currency),
    }


_LIVE_SCRIPT = """
<script>
(function() {
  const CURRENCY = __CURRENCY_JSON__;
  const IS_DEMO = __DEMO_JSON__;
  const REPORT_LANG = __LANG_JSON__;
  const INITIAL_THEME = __THEME_JSON__;
  const REPORT_I18N = __I18N_JSON__;
  const PRELOADED_BENCHMARKS = __CUSTOM_BENCHMARKS_JSON__;
  let BENCHMARK_MODES = __BENCHMARK_MODES_JSON__;
  const METRIC_DEFINITIONS = __METRIC_DEFINITIONS_JSON__;
  const INDICATOR_GUIDES = __INDICATOR_GUIDES_JSON__;
  const DEPOSITS_DATA = __DEPOSITS_JSON__;
  const PIT38_DATA = __PIT38_JSON__;
  const AI_CONTEXT = __AI_CONTEXT_JSON__;
  const AI_STATUS = __AI_STATUS_JSON__;
  const AI_INITIAL_CHAT = __AI_INITIAL_CHAT_JSON__;
  const ADVISOR_PROMPT = __ADVISOR_PROMPT_JSON__;
  let AI_RADAR = __AI_RADAR_JSON__;
  const DCF_DATA = __DCF_DATA_JSON__;
  const QUAL_DATA = __QUAL_DATA_JSON__;
  const NAV_PREVIEWS = __NAV_PREVIEWS_JSON__;
  const SECTION_META = __SECTION_META_JSON__;
  const POLL_INTERVAL_MS = 5000;
  const EXTRA_COLORS = ['#1D2631', '#C6A470', '#D4874C', '#3A6B5C', '#7B6F5E', '#526477', '#9A7D56', '#B36A54'];
  let extraColorIdx = 0;
  let activeBenchmarkMode = 'roi';
  const customBenchCache = new Map();
  let liveEnabled = !IS_DEMO;
  let busy = false;
  let currentCompanyFilter = 'all';
  let currentCompanySearch = '';
  const addedCustomKeys = new Set();
  const expandedTableState = new Map();
  let activeZoomChart = null;
  let lastPointer = { x: 0, y: 0 };

  function hideHoverCard() {
    const card = document.getElementById('chart-hover-card');
    if (card) card.hidden = true;
  }

  function refreshHoverAtPointer() {
    if (!lastPointer || lastPointer.x < 2 || lastPointer.y < 2) return;
    const hit = document.elementFromPoint(lastPointer.x, lastPointer.y);
    const plot = hit && hit.closest ? hit.closest('.js-plotly-plot') : null;
    if (!hit || !plot) {
      hideHoverCard();
      return;
    }
    hit.dispatchEvent(new MouseEvent('mousemove', {
      bubbles: true,
      clientX: lastPointer.x,
      clientY: lastPointer.y
    }));
  }

  function resizeVisiblePlots(scope) {
    if (!window.Plotly) return;
    const root = scope || document;
    const pending = [];
    root.querySelectorAll('.js-plotly-plot').forEach(function(gd) {
      try {
        const result = window.Plotly.Plots.resize(gd);
        if (result && typeof result.then === 'function') pending.push(result);
      } catch (e) {}
    });
    Promise.all(pending).then(function() {
      requestAnimationFrame(refreshHoverAtPointer);
    });
  }

  function getTableStateKey(wrap) {
    const tbl = wrap.querySelector('table.data');
    if (tbl && tbl.id) return tbl.id;
    const parentWithId = wrap.parentElement && wrap.parentElement.id ? wrap.parentElement.id : '';
    return parentWithId || 'table-default';
  }

  function refreshTablePagination(wrap) {
    if (!wrap || wrap.getAttribute('data-no-collapse') === '1') return;
    const table = wrap.querySelector('table.data');
    const tbody = table ? table.querySelector('tbody') : null;
    if (!tbody) return;
    const limit = parseInt(wrap.getAttribute('data-preview-limit') || '10', 10);
    if (!limit || limit <= 0) return;

    const key = getTableStateKey(wrap);
    const isExpanded = Boolean(expandedTableState.get(key));
    const allRows = Array.from(tbody.querySelectorAll('tr'));
    const matchingRows = [];
    allRows.forEach(function(tr) {
      if (tr.dataset.filterHidden === '1') {
        tr.style.display = 'none';
      } else {
        matchingRows.push(tr);
      }
    });

    matchingRows.forEach(function(tr, idx) {
      tr.style.display = (!isExpanded && idx >= limit) ? 'none' : '';
    });

    let bar = wrap.querySelector('.table-collapse-bar');
    if (matchingRows.length <= limit && allRows.length <= limit) {
      if (bar) bar.remove();
      return;
    }
    if (!bar) {
      bar = document.createElement('div');
      bar.className = 'table-collapse-bar';
      wrap.appendChild(bar);
    }

    const shownCount = isExpanded ? matchingRows.length : Math.min(limit, matchingRows.length);
    const countHtml = matchingRows.length === 0
      ? '<span class="table-row-count"><b>0</b> matching rows</span>'
      : (isExpanded || matchingRows.length <= limit)
        ? '<span class="table-row-count">Showing all <b>' + matchingRows.length + '</b> rows</span>'
        : '<span class="table-row-count">Showing <b>' + shownCount + '</b> of <b>' + matchingRows.length + '</b> rows</span>';

    const btnHtml = matchingRows.length > limit
      ? (
        '<button type="button" class="table-expand-btn" data-table-expand="' + key + '" aria-expanded="' + (isExpanded ? 'true' : 'false') + '">' +
        (isExpanded ? ('Collapse to ' + limit + ' rows ▲') : ('Show all ' + matchingRows.length + ' rows ▼')) +
        '</button>'
      )
      : '';

    bar.innerHTML = countHtml + btnHtml;
    const btn = bar.querySelector('.table-expand-btn');
    if (btn) {
      btn.addEventListener('click', function() {
        expandedTableState.set(key, !expandedTableState.get(key));
        refreshTablePagination(wrap);
      });
    }
  }

  function setupCollapsibleTables(root) {
    const scope = root || document;
    if (scope.classList && scope.classList.contains('table-wrap')) {
      refreshTablePagination(scope);
      return;
    }
    scope.querySelectorAll('.table-wrap').forEach(refreshTablePagination);
  }

  function setChartZoomState(chartBox, active) {
    if (!chartBox) return;
    const gd = chartBox.querySelector('.js-plotly-plot');
    chartBox.classList.toggle('is-zoom-active', Boolean(active));
    if (!gd || !window.Plotly || !gd._fullLayout) return;

    if (!gd.__initialAxisState) {
      gd.__initialAxisState = {
        dragmode: gd.layout ? gd.layout.dragmode : false,
        xFixed: Boolean(gd.layout && gd.layout.xaxis && gd.layout.xaxis.fixedrange),
        yFixed: Boolean(gd.layout && gd.layout.yaxis && gd.layout.yaxis.fixedrange)
      };
    }
    const isPie = Array.isArray(gd.data) && gd.data.some(function(t) { return t && t.type === 'pie'; });
    const nextCtx = Object.assign({}, gd._context || {}, { scrollZoom: Boolean(active) });
    gd._context = nextCtx;
    if (isPie) return;

    const init = gd.__initialAxisState;
    const nextX = Object.assign({}, (gd.layout && gd.layout.xaxis) || {}, {
      fixedrange: active ? false : init.xFixed
    });
    const nextY = Object.assign({}, (gd.layout && gd.layout.yaxis) || {}, {
      fixedrange: active ? false : init.yFixed
    });
    const nextLayout = Object.assign({}, gd.layout || {}, {
      width: null,
      autosize: true,
      dragmode: active ? (init.dragmode || 'zoom') : init.dragmode,
      xaxis: nextX,
      yaxis: nextY
    });
    gd.__zoomUpdate = window.Plotly.react(gd, gd.data, nextLayout, nextCtx);
  }

  function deactivateActiveChart() {
    if (!activeZoomChart) return;
    const prev = activeZoomChart;
    activeZoomChart = null;
    setChartZoomState(prev, false);
  }

  function chartResetSettings(layout) {
    const settings = {};
    for (const key of ['xaxis', 'yaxis']) {
      const axis = layout[key] || {};
      if (axis.range && (axis.autorange === false || axis.autorange === undefined)) {
        settings[key + '.autorange'] = false;
        settings[key + '.range'] = axis.range.slice();
      } else {
        settings[key + '.autorange'] = axis.autorange || true;
      }
    }
    return settings;
  }

  function tStr(key) {
    const table = (REPORT_I18N && REPORT_I18N[REPORT_LANG]) || (REPORT_I18N && REPORT_I18N.en) || {};
    return table[key] || (REPORT_I18N && REPORT_I18N.en && REPORT_I18N.en[key]) || key;
  }

  function currentThemeIsDark() {
    return document.documentElement.getAttribute('data-theme') === 'dark';
  }

  function applyPlotlyTheme(isDark, scope) {
    if (!window.Plotly) return;
    const root = scope || document;
    const fontColor = isDark ? '#F4EDE1' : '#1B1F24';
    const tickColor = isDark ? '#B3A795' : '#6B6153';
    const axisLine = isDark ? 'rgba(244,237,225,0.16)' : 'rgba(74,56,30,0.15)';
    const zeroLine = isDark ? 'rgba(244,237,225,0.24)' : 'rgba(74,56,30,0.22)';
    const gridColor = isDark ? 'rgba(244,237,225,0.08)' : 'rgba(74,56,30,0.07)';
    const legendBg = 'rgba(0,0,0,0)';
    const navLineColor = isDark ? '#DFC086' : '#1D2631';
    const navFillColor = isDark ? 'rgba(212,178,122,0.20)' : 'rgba(198,162,108,0.26)';
    root.querySelectorAll('.js-plotly-plot').forEach(function(gd) {
      if (!gd || !gd.layout) return;
      try {
        window.Plotly.relayout(gd, {
          paper_bgcolor: 'rgba(0,0,0,0)',
          plot_bgcolor: 'rgba(0,0,0,0)',
          'font.color': fontColor,
          'legend.font.color': fontColor,
          'legend.bgcolor': legendBg,
          'xaxis.tickfont.color': tickColor,
          'xaxis.title.font.color': fontColor,
          'xaxis.linecolor': axisLine,
          'xaxis.zerolinecolor': zeroLine,
          'yaxis.tickfont.color': tickColor,
          'yaxis.title.font.color': fontColor,
          'yaxis.linecolor': axisLine,
          'yaxis.zerolinecolor': zeroLine,
          'yaxis.gridcolor': gridColor
        });
        if ((gd.id === 'chart-nav' || gd.id === 'chart-benchmark') && Array.isArray(gd.data)) {
          gd.data.forEach(function(tr, idx) {
            if (tr && (tr.meta === 'Portfolio NAV' || tr.meta === 'Your portfolio')) {
              window.Plotly.restyle(gd, {
                'line.color': navLineColor,
                fillcolor: navFillColor
              }, [idx]);
            }
          });
        } else if (gd.id === 'chart-deposits' && Array.isArray(gd.data) && gd.data.length) {
          const barTrace = gd.data[0];
          if (barTrace && barTrace.type === 'bar' && barTrace.marker && Array.isArray(barTrace.marker.color)) {
            const nextCols = barTrace.marker.color.map(function(c) {
              if (c === '#1D2631' || c === '#DFC086') return isDark ? '#DFC086' : '#1D2631';
              return c;
            });
            window.Plotly.restyle(gd, { 'marker.color': [nextCols] }, [0]);
          }
        }
      } catch (e) {}
    });
  }

  function applyTheme(theme, persist) {
    const next = theme === 'dark' ? 'dark' : 'light';
    const isDark = next === 'dark';
    document.documentElement.setAttribute('data-theme', next);
    const iconEl = document.getElementById('theme-toggle-icon');
    if (iconEl) iconEl.textContent = isDark ? '☀️' : '🌙';
    applyPlotlyTheme(isDark);
    if (persist) {
      try { window.localStorage.setItem('spt_theme', next); } catch (e) {}
      if (window.pywebview && window.pywebview.api && window.pywebview.api.set_ui_prefs) {
        try { window.pywebview.api.set_ui_prefs(null, next); } catch (e) {}
      }
    }
  }

  const reducedMotion = Boolean(
    window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches
  );
  let revealObserver = null;

  function ensureRevealObserver() {
    if (revealObserver || reducedMotion || !('IntersectionObserver' in window)) return;
    revealObserver = new IntersectionObserver(function(entries) {
      entries.forEach(function(entry) {
        if (entry.isIntersecting) {
          const el = entry.target;
          el.classList.add('is-revealed');
          revealObserver.unobserve(el);
        }
      });
    }, { threshold: 0.04, rootMargin: '0px 0px -16px 0px' });
  }

  function revealItemsInViewport(scope) {
    const root = scope || document;
    const vh = window.innerHeight || 900;
    root.querySelectorAll('.reveal-item:not(.is-revealed)').forEach(function(el) {
      const rect = el.getBoundingClientRect();
      if (rect.width === 0 && rect.height === 0) return;
      if (rect.top < vh * 0.99 && rect.bottom > 0) {
        el.classList.add('is-revealed');
        if (revealObserver) revealObserver.unobserve(el);
      }
    });
  }

  function preparePanelReveals(scope, forceImmediate) {
    const root = scope || document;
    const targets = root.querySelectorAll('.panel-block, .pit38-split-card, .qual-pillar-section');
    ensureRevealObserver();
    const vh = window.innerHeight || 900;
    let inViewIdx = 0;

    targets.forEach(function(el) {
      el.classList.add('reveal-item');
      if (reducedMotion || forceImmediate || document.body.classList.contains('show-all-sections')) {
        el.style.setProperty('--reveal-delay', '0ms');
        el.classList.add('is-revealed');
        return;
      }
      el.classList.remove('is-revealed');
      const rect = el.getBoundingClientRect();
      if (rect.top < vh * 0.98 && rect.bottom > -20) {
        const delay = Math.min(inViewIdx, 3) * 40;
        inViewIdx += 1;
        el.style.setProperty('--reveal-delay', delay + 'ms');
        requestAnimationFrame(function() {
          el.classList.add('is-revealed');
        });
      } else {
        el.style.setProperty('--reveal-delay', '20ms');
        if (revealObserver) revealObserver.observe(el);
        else el.classList.add('is-revealed');
      }
    });
  }

  window.addEventListener('scroll', function() {
    revealItemsInViewport(document);
  }, { passive: true });

  function flipAnimateTiles(mutateDom) {
    const tiles = Array.from(document.querySelectorAll('.nav-cloud'));
    if (reducedMotion || !tiles.length) {
      mutateDom();
      return;
    }
    const first = tiles.map(function(t) { return t.getBoundingClientRect(); });
    mutateDom();
    const last = tiles.map(function(t) { return t.getBoundingClientRect(); });
    tiles.forEach(function(tile, i) {
      const f = first[i];
      const l = last[i];
      if (!f || !l || !l.width || !l.height) return;
      const dx = (f.left + f.width / 2) - (l.left + l.width / 2);
      const dy = (f.top + f.height / 2) - (l.top + l.height / 2);
      const sx = f.width / l.width;
      const sy = f.height / l.height;
      if (Math.abs(dx) < 1 && Math.abs(dy) < 1 && Math.abs(sx - 1) < 0.02) return;
      tile.style.transition = 'none';
      tile.style.transform = 'translate3d(' + dx.toFixed(1) + 'px,' + dy.toFixed(1) + 'px,0) scale(' + sx.toFixed(3) + ',' + sy.toFixed(3) + ')';
    });
    void document.body.offsetWidth;
    requestAnimationFrame(function() {
      tiles.forEach(function(tile) {
        tile.style.transition = 'transform 0.24s cubic-bezier(0.22, 1, 0.36, 1)';
        tile.style.transform = '';
      });
      setTimeout(function() {
        tiles.forEach(function(tile) {
          tile.style.transition = '';
          tile.style.transform = '';
        });
      }, 260);
    });
  }

  const BASE_REPORT_URL = window.location.pathname + window.location.search;

  function updateTopbarMeta(sectionId) {
    const meta = (SECTION_META && SECTION_META[sectionId]) || (SECTION_META && SECTION_META.overview);
    if (!meta) return;
    const titleEl = document.getElementById('ed-page-title');
    const subEl = document.getElementById('ed-page-subtitle');
    if (titleEl && meta.title) titleEl.textContent = meta.title;
    if (subEl && meta.sub) subEl.textContent = meta.sub;
  }

  function returnToHub(fromPopstate) {
    activateSection('overview', null, fromPopstate);
  }

  function activateSection(sectionId, sourceBtn, skipHistory) {
    hideHoverCard();
    deactivateActiveChart();
    const targetPanel = document.getElementById(sectionId);
    if (!targetPanel) sectionId = 'overview';
    const wasAlreadySame = Boolean(
      document.getElementById(sectionId) && document.getElementById(sectionId).classList.contains('active')
    );
    if (sectionId === 'analysis' && wasAlreadySame && window.__sptCompanyAnalysis && window.__sptCompanyAnalysis.setMode) {
      window.__sptCompanyAnalysis.setMode('none');
    }

    document.body.classList.remove('hub-mode', 'show-all-sections');
    const showAllBtn = document.getElementById('btn-show-all');
    if (showAllBtn) showAllBtn.classList.remove('active');

    document.querySelectorAll('.tab-panel').forEach(function(panel) {
      const isTarget = panel.id === sectionId;
      panel.classList.toggle('active', isTarget);
      panel.classList.remove('is-zooming-in');
    });
    document.querySelectorAll('.nav-cloud').forEach(function(cloud) {
      const active = cloud.getAttribute('data-target') === sectionId;
      cloud.classList.toggle('active', active);
      cloud.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    updateTopbarMeta(sectionId);

    if (!skipHistory) {
      try {
        history.pushState({ view: 'section', section: sectionId }, '', '#' + sectionId);
      } catch (e) {}
    }

    requestAnimationFrame(function() {
      const activePanel = document.getElementById(sectionId);
      if (activePanel) {
        preparePanelReveals(activePanel, false);
        resizeVisiblePlots(activePanel);
        if (currentThemeIsDark()) applyPlotlyTheme(true, activePanel);
      }
    });
  }

  function toggleShowAll() {
    hideHoverCard();
    deactivateActiveChart();
    const showingAll = document.body.classList.toggle('show-all-sections');
    const showAllBtn = document.getElementById('btn-show-all');
    if (showAllBtn) showAllBtn.classList.toggle('active', showingAll);
    if (!showingAll && !document.querySelector('.tab-panel.active')) {
      activateSection('overview', null, true);
      return;
    }
    requestAnimationFrame(function() {
      preparePanelReveals(document, true);
      resizeVisiblePlots(document);
      if (currentThemeIsDark()) applyPlotlyTheme(true, document);
    });
  }

  function decorateTableSemantics(root) {
    const scope = root || document;
    scope.querySelectorAll('table.data tbody td').forEach(function(td) {
      const txt = (td.textContent || '').trim();
      td.classList.remove('val-pos', 'val-neg');
      if (!txt || txt === '—') return;
      if (txt === 'Open' || txt === 'Partially closed' || txt === 'Closed') {
        const cls = txt === 'Open' ? 'is-open' : (txt === 'Closed' ? 'is-closed' : 'is-partial');
        td.innerHTML = '<span class="status-pill ' + cls + '">' + txt + '</span>';
        return;
      }
      if (txt.startsWith('+') && (txt.endsWith('%') || txt.endsWith('PLN') || txt.endsWith('USD') || txt.endsWith('EUR'))) {
        td.classList.add('val-pos');
      } else if (txt.startsWith('-') && (txt.endsWith('%') || txt.endsWith('PLN') || txt.endsWith('USD') || txt.endsWith('EUR'))) {
        td.classList.add('val-neg');
      }
    });
  }

  function applyCompanyTableFilter() {
    const container = document.getElementById('live-company-pnl');
    if (!container) return;
    const rows = container.querySelectorAll('table.data tbody tr');
    const query = (currentCompanySearch || '').trim().toLowerCase();

    rows.forEach(function(tr) {
      const cells = tr.querySelectorAll('td');
      if (cells.length < 8) return;
      const symbol = (cells[1].textContent || '').toLowerCase();
      const status = (cells[2].textContent || '').toLowerCase();
      const totalPnlText = (cells[7].textContent || '').trim();
      const isGain = totalPnlText.startsWith('+');
      const isLoss = totalPnlText.startsWith('-');

      let matchFilter = true;
      if (currentCompanyFilter === 'gain') matchFilter = isGain;
      else if (currentCompanyFilter === 'loss') matchFilter = isLoss;
      else if (currentCompanyFilter === 'open') matchFilter = (status.includes('open') || status.includes('partially'));
      else if (currentCompanyFilter === 'closed') matchFilter = status.includes('closed');

      const matchQuery = !query || symbol.includes(query) || status.includes(query);
      tr.dataset.filterHidden = (matchFilter && matchQuery) ? '0' : '1';
    });
    setupCollapsibleTables(container);
  }

  function enableTableSorting(root) {
    const scope = root || document;
    scope.querySelectorAll('table.data').forEach(function(table) {
      const headers = table.querySelectorAll('thead th');
      headers.forEach(function(th, colIdx) {
        if (th.dataset.sortBound === '1') return;
        th.dataset.sortBound = '1';
        th.title = 'Click to sort this column';
        th.addEventListener('click', function() {
          const tbody = table.querySelector('tbody');
          if (!tbody) return;
          const rows = Array.from(tbody.querySelectorAll('tr'));
          const asc = th.dataset.sortDir !== 'asc';
          headers.forEach(function(h) { if (h !== th) delete h.dataset.sortDir; });
          th.dataset.sortDir = asc ? 'asc' : 'desc';

          function parseVal(cellText) {
            const clean = (cellText || '')
              .replace(/\\u00a0/g, '')
              .replace(/\\s+/g, '')
              .replace(/PLN|USD|EUR|%|#/gi, '')
              .replace(/,/g, '');
            const num = parseFloat(clean);
            return Number.isNaN(num) ? cellText.toLowerCase() : num;
          }

          rows.sort(function(a, b) {
            const aTxt = (a.children[colIdx] && a.children[colIdx].textContent) || '';
            const bTxt = (b.children[colIdx] && b.children[colIdx].textContent) || '';
            const va = parseVal(aTxt);
            const vb = parseVal(bTxt);
            if (typeof va === 'number' && typeof vb === 'number') {
              return asc ? va - vb : vb - va;
            }
            return asc ? String(va).localeCompare(String(vb)) : String(vb).localeCompare(String(va));
          });
          rows.forEach(function(r) { tbody.appendChild(r); });
          const wrap = table.closest('.table-wrap');
          if (wrap) refreshTablePagination(wrap);
        });
      });
    });
  }

  function updateContainerInPlace(containerId, newHtml) {
    const container = document.getElementById(containerId);
    if (!container || !newHtml) return;
    const prevDrawer = container.querySelector('#risk-details-drawer');
    const wasDrawerOpen = Boolean(prevDrawer && prevDrawer.open);
    const temp = document.createElement('div');
    temp.innerHTML = newHtml;
    decorateTableSemantics(temp);

    const oldStats = container.querySelectorAll('.stat');
    const newStats = temp.querySelectorAll('.stat');
    const oldCells = container.querySelectorAll('table.data tbody td');
    const newCells = temp.querySelectorAll('table.data tbody td');

    if (oldStats.length === newStats.length && oldCells.length === newCells.length) {
      oldStats.forEach((oldCard, idx) => {
        const newCard = newStats[idx];
        if (oldCard.innerHTML !== newCard.innerHTML) {
          const oldValEl = oldCard.querySelector('.stat-value');
          const newValEl = newCard.querySelector('.stat-value');
          const oldNum = oldValEl ? parseFloat((oldValEl.textContent || '').replace(/[^0-9.\\-]/g, '')) : NaN;
          const newNum = newValEl ? parseFloat((newValEl.textContent || '').replace(/[^0-9.\\-]/g, '')) : NaN;
          oldCard.className = newCard.className;
          oldCard.innerHTML = newCard.innerHTML;
          const updatedValEl = oldCard.querySelector('.stat-value');
          if (updatedValEl && !Number.isNaN(oldNum) && !Number.isNaN(newNum) && oldNum !== newNum) {
            const flashCls = newNum > oldNum ? 'ed-flash-pos' : 'ed-flash-neg';
            updatedValEl.classList.remove('ed-flash-pos', 'ed-flash-neg');
            void updatedValEl.offsetWidth;
            updatedValEl.classList.add(flashCls);
          }
        }
      });
      oldCells.forEach((oldTd, idx) => {
        const newTd = newCells[idx];
        if (oldTd.textContent !== newTd.textContent) {
          oldTd.className = newTd.className;
          oldTd.innerHTML = newTd.innerHTML;
          oldTd.classList.remove('live-updated');
          void oldTd.offsetWidth;
          oldTd.classList.add('live-updated');
        }
      });
      setupCollapsibleTables(container);
    } else {
      container.innerHTML = temp.innerHTML;
      const nextDrawer = container.querySelector('#risk-details-drawer');
      if (nextDrawer && wasDrawerOpen) nextDrawer.open = true;
      enableTableSorting(container);
      setupCollapsibleTables(container);
    }
  }

  function setLiveButtonState(lastTime) {
    const badge = document.getElementById('live-market-badge');
    const dot = document.getElementById('live-dot');
    const text = document.getElementById('live-status-text');
    if (!badge || !dot || !text) return;
    if (IS_DEMO) { badge.disabled = true; text.textContent = REPORT_LANG === 'pl' ? 'Demo offline' : 'Offline synthetic demo'; dot.classList.remove('on'); return; }
    if (!(window.pywebview && window.pywebview.api && window.pywebview.api.get_live_update)) {
      badge.disabled = true;
      text.textContent = 'Saved snapshot';
      dot.classList.remove('on');
      dot.classList.add('off');
      return;
    }
    badge.disabled = false;
    if (liveEnabled) {
      badge.classList.add('is-on');
      badge.classList.remove('is-off');
      dot.classList.add('on');
      dot.classList.remove('off');
      text.textContent = lastTime ? (tStr('live_on') + ' · ' + lastTime) : tStr('live_on');
    } else {
      badge.classList.add('is-off');
      badge.classList.remove('is-on');
      dot.classList.add('off');
      dot.classList.remove('on');
      text.textContent = tStr('live_off');
    }
  }

  async function fetchLivePayload() {
    if (window.pywebview && window.pywebview.api && window.pywebview.api.get_live_update) {
      return await window.pywebview.api.get_live_update(CURRENCY);
    }
    return null;
  }

  async function tick() {
    if (!liveEnabled || busy || document.hidden) return;
    busy = true;
    try {
      const payload = await fetchLivePayload();
      if (payload) {
        if (payload.error) throw new Error(payload.error);
        if (payload.benchmark_modes) {
          BENCHMARK_MODES = payload.benchmark_modes;
          const roiBadge = document.getElementById('bench-mode-val-roi');
          const twrBadge = document.getElementById('bench-mode-val-twr');
          if (roiBadge && BENCHMARK_MODES.roi && BENCHMARK_MODES.roi.portfolio_final) {
            roiBadge.textContent = BENCHMARK_MODES.roi.portfolio_final;
            const negRoi = String(BENCHMARK_MODES.roi.portfolio_final).trim().startsWith('-');
            roiBadge.classList.toggle('is-neg', negRoi);
            roiBadge.classList.toggle('is-pos', !negRoi);
          }
          if (twrBadge && BENCHMARK_MODES.twr && BENCHMARK_MODES.twr.portfolio_final) {
            twrBadge.textContent = BENCHMARK_MODES.twr.portfolio_final;
            const negTwr = String(BENCHMARK_MODES.twr.portfolio_final).trim().startsWith('-');
            twrBadge.classList.toggle('is-neg', negTwr);
            twrBadge.classList.toggle('is-pos', !negTwr);
          }
        }
        for (const [id, figure] of Object.entries(payload.charts || {})) {
          const gd = document.getElementById(id);
          if (!gd || !window.Plotly) continue;
          const chartBox = gd.closest('.chart');
          const isZoomOn = Boolean(chartBox && chartBox.classList.contains('is-zoom-active'));
          const heading = chartBox ? chartBox.querySelector('.chart-heading') : null;
          let activeFig = figure;
          let activeHeading = payload.chart_headings && payload.chart_headings[id];
          if (id === 'chart-benchmark' && BENCHMARK_MODES && BENCHMARK_MODES[activeBenchmarkMode]) {
            activeFig = BENCHMARK_MODES[activeBenchmarkMode].fig || figure;
            activeHeading = BENCHMARK_MODES[activeBenchmarkMode].heading || activeHeading;
          }
          if (heading && activeHeading) heading.outerHTML = activeHeading;
          const traces = (activeFig.data || []).map(t => Object.assign({}, t));
          if (id === 'chart-benchmark') {
            const extra = gd.data.slice(traces.length);
            traces.forEach((trace, i) => { if (gd.data[i]) trace.visible = gd.data[i].visible; });
            traces.push(...extra);
          }
          const nextCtx = Object.assign({}, gd._context || {}, { scrollZoom: isZoomOn });
          const nextLayout = Object.assign({}, activeFig.layout, {width: null, autosize: true});
          gd.__resetView = chartResetSettings(nextLayout);
          if (isZoomOn && nextLayout.xaxis && nextLayout.yaxis) {
            nextLayout.xaxis.fixedrange = false;
            nextLayout.yaxis.fixedrange = false;
            nextLayout.dragmode = nextLayout.dragmode || 'zoom';
          }
          await window.Plotly.react(gd, traces, nextLayout, nextCtx);
          if (currentThemeIsDark()) applyPlotlyTheme(true, gd.closest('.chart') || gd);
        }
        for (const custom of payload.custom_benchmarks || []) {
          const prev = customBenchCache.get(custom.key);
          customBenchCache.set(custom.key, Object.assign({}, prev || {}, custom));
          const btn = document.querySelector('[data-bench-key="' + custom.key + '"]');
          if (btn) {
            const useTwr = activeBenchmarkMode === 'twr' && Array.isArray(custom.twr_x) && Array.isArray(custom.twr_y);
            await window.Plotly.restyle('chart-benchmark', {
              x: [useTwr ? custom.twr_x : custom.x],
              y: [useTwr ? custom.twr_y : custom.y],
              name: useTwr ? (custom.twr_trace_name || custom.trace_name) : custom.trace_name,
              meta: [custom.label]
            }, [Number(btn.dataset.benchTrace)]);
          }
        }
        updateContainerInPlace('live-kpi', payload.kpi_html);
        updateContainerInPlace('live-attribution', payload.attribution_html);
        updateContainerInPlace('live-conversion', payload.conversion_html);
        updateContainerInPlace('live-income', payload.income_html);
        updateContainerInPlace('live-risk', payload.risk_html);
        updateContainerInPlace('live-company-pnl', payload.company_pnl_html);
        if (payload.holdings_structure_html) {
          updateContainerInPlace('live-holdings-structure', payload.holdings_structure_html);
        }
        applyCompanyTableFilter();

        const asOfEl = document.getElementById('live-as-of');
        if (asOfEl && payload.as_of) asOfEl.textContent = payload.as_of;
        const periodEl = document.getElementById('live-period-days');
        if (periodEl && payload.period_days) periodEl.textContent = payload.period_days;
        const genEl = document.getElementById('live-generated');
        if (genEl && payload.generated) genEl.textContent = payload.generated;
        const timePart = payload.time_label || (payload.generated || '').split(' ').slice(1).join(' ');
        setLiveButtonState(timePart);
      } else {
        const text = document.getElementById('live-status-text');
        if (text) text.textContent = 'Saved report · live updates require the app';
      }
    } catch (e) {
      const text = document.getElementById('live-status-text');
      if (text) text.textContent = 'Reconnecting · last successful data remains visible';
      const dot = document.getElementById('live-dot');
      if (dot) { dot.classList.remove('on'); dot.classList.add('off'); }
    } finally {
      busy = false;
    }
  }

  async function switchBenchmarkMode(nextMode) {
    const mode = nextMode === 'twr' ? 'twr' : 'roi';
    const spec = BENCHMARK_MODES && BENCHMARK_MODES[mode];
    const gd = document.getElementById('chart-benchmark');
    if (!spec || !spec.fig || !gd || !window.Plotly) return;
    activeBenchmarkMode = mode;

    document.querySelectorAll('[data-bench-mode]').forEach(function(btn) {
      const isMatch = btn.getAttribute('data-bench-mode') === mode;
      btn.classList.toggle('active', isMatch);
      btn.setAttribute('aria-pressed', isMatch ? 'true' : 'false');
    });
    const capEl = document.getElementById('bench-mode-caption');
    if (capEl && spec.caption) capEl.textContent = spec.caption;

    const chartBox = gd.closest('.chart');
    const heading = chartBox ? chartBox.querySelector('.chart-heading') : null;
    if (heading && spec.heading) heading.outerHTML = spec.heading;

    // Preserve exact visibility of every default and custom trace
    const prevTraces = Array.isArray(gd.data) ? gd.data : [];
    const baseTraces = (spec.fig.data || []).map(function(trace, idx) {
      const copy = Object.assign({}, trace);
      if (prevTraces[idx] && prevTraces[idx].visible !== undefined) {
        copy.visible = prevTraces[idx].visible;
      }
      return copy;
    });

    // Rebuild any user-added custom benchmark traces for the chosen mode
    const customTraces = [];
    document.querySelectorAll('#bench-toggle-group [data-bench-key]').forEach(function(btn) {
      const key = btn.getAttribute('data-bench-key');
      const idx = parseInt(btn.getAttribute('data-bench-trace') || '-1', 10);
      const cached = customBenchCache.get(key);
      if (!cached) return;
      const prevVis = prevTraces[idx] ? prevTraces[idx].visible : btn.classList.contains('active');
      const useTwr = mode === 'twr' && Array.isArray(cached.twr_x) && Array.isArray(cached.twr_y);
      customTraces.push({
        x: useTwr ? cached.twr_x : cached.x,
        y: useTwr ? cached.twr_y : cached.y,
        name: useTwr ? (cached.twr_trace_name || cached.trace_name) : cached.trace_name,
        meta: cached.label,
        mode: 'lines',
        line: { color: cached._color || EXTRA_COLORS[0], width: 2.5, shape: 'linear', dash: 'solid' },
        hoverinfo: 'none',
        visible: prevVis
      });
    });

    const isZoomOn = Boolean(chartBox && chartBox.classList.contains('is-zoom-active'));
    const nextCtx = Object.assign({}, gd._context || {}, { scrollZoom: isZoomOn });
    const nextLayout = Object.assign({}, spec.fig.layout, { width: null, autosize: true });
    // Keep active x-axis zoom range if user selected a shorter window
    if (gd.layout && gd.layout.xaxis && gd.layout.xaxis.autorange === false && Array.isArray(gd.layout.xaxis.range)) {
      nextLayout.xaxis = Object.assign({}, nextLayout.xaxis || {}, {
        autorange: false,
        range: gd.layout.xaxis.range.slice()
      });
    }
    gd.__resetView = chartResetSettings(Object.assign({}, spec.fig.layout, { width: null, autosize: true }));
    if (isZoomOn && nextLayout.xaxis && nextLayout.yaxis) {
      nextLayout.xaxis.fixedrange = false;
      nextLayout.yaxis.fixedrange = false;
      nextLayout.dragmode = nextLayout.dragmode || 'zoom';
    }
    hideHoverCard();
    await window.Plotly.react(gd, baseTraces.concat(customTraces), nextLayout, nextCtx);
    applyPlotlyTheme(currentThemeIsDark(), chartBox || gd);
  }

  function bindBenchmarkToggleButton(btn) {
    if (btn.dataset.bound === '1') return;
    btn.dataset.bound = '1';
    btn.addEventListener('click', function() {
      const traceIdx = parseInt(btn.getAttribute('data-bench-trace') || '0', 10);
      const benchContainer = document.getElementById('benchmark-chart-box');
      const gd = benchContainer ? benchContainer.querySelector('.js-plotly-plot') : null;
      if (!gd || !window.Plotly || !gd.data || !gd.data[traceIdx]) return;
      const currentlyVisible = gd.data[traceIdx].visible !== false && gd.data[traceIdx].visible !== 'legendonly';
      const nextState = currentlyVisible ? false : true;
      window.Plotly.restyle(gd, { visible: nextState }, [traceIdx]);
      btn.classList.toggle('active', nextState);
    });
  }

  async function addCustomInstrumentToChart(rawTicker) {
    const ticker = (rawTicker || '').trim().toUpperCase();
    const feedback = document.getElementById('custom-bench-feedback');
    const addBtn = document.getElementById('custom-bench-add-btn');
    if (feedback) feedback.textContent = '';
    if (IS_DEMO) { if (feedback) feedback.textContent = 'Offline demo: comparison indices are synthetic. Load your export in the desktop app to fetch instruments.'; return; }
    if (!ticker) return;

    const benchContainer = document.getElementById('benchmark-chart-box');
    const gd = benchContainer ? benchContainer.querySelector('.js-plotly-plot') : null;
    if (!gd || !window.Plotly) return;

    if (addBtn) addBtn.disabled = true;
    if (feedback) feedback.textContent = 'Fetching history and converting currencies...';
    try {
      let data = PRELOADED_BENCHMARKS[ticker] || null;
      if (window.pywebview && window.pywebview.api && window.pywebview.api.get_custom_benchmark) {
        const res = await window.pywebview.api.get_custom_benchmark(ticker, CURRENCY);
        if (!res || res.error) {
          throw new Error((res && res.error) || ('Unable to fetch data for ' + ticker));
        }
        data = res;
      }
      if (!data) {
        throw new Error('Open this report in the desktop app to fetch ' + ticker);
      }

      if (addedCustomKeys.has(data.key)) {
        const existingBtn = document.querySelector('[data-bench-key="' + data.key + '"]');
        if (existingBtn && !existingBtn.classList.contains('active')) {
          existingBtn.click();
        }
        return;
      }

      const color = EXTRA_COLORS[extraColorIdx % EXTRA_COLORS.length];
      extraColorIdx++;
      const newTraceIdx = gd.data.length;
      customBenchCache.set(data.key, Object.assign({}, data, { _color: color }));
      const useTwr = activeBenchmarkMode === 'twr' && Array.isArray(data.twr_x) && Array.isArray(data.twr_y);

      await window.Plotly.addTraces(gd, {
        x: useTwr ? data.twr_x : data.x,
        y: useTwr ? data.twr_y : data.y,
        name: useTwr ? (data.twr_trace_name || data.trace_name) : data.trace_name,
        meta: data.label,
        mode: 'lines',
        line: { color: color, width: 2.5, shape: 'linear', dash: 'solid' },
        hoverinfo: 'none',
        visible: true
      });

      addedCustomKeys.add(data.key);
      if (feedback) feedback.textContent = 'Added ' + data.label;
      const group = document.getElementById('bench-toggle-group');
      if (group) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'filter-btn active';
        btn.setAttribute('data-bench-trace', String(newTraceIdx));
        btn.setAttribute('data-bench-key', data.key);
        btn.textContent = data.label;
        group.appendChild(btn);
        bindBenchmarkToggleButton(btn);
      }
    } catch (err) {
      if (feedback) feedback.textContent = err.message || 'Instrument not found';
    } finally {
      if (addBtn) addBtn.disabled = false;
    }
  }

  document.addEventListener('DOMContentLoaded', function() {
    decorateTableSemantics(document);
    enableTableSorting(document);
    setupCollapsibleTables(document);
    document.querySelectorAll('.js-plotly-plot').forEach(function(gd) {
      if (gd.layout) gd.__resetView = chartResetSettings(gd.layout);
    });

    // Block accidental mouse-wheel zoom on inactive charts while allowing native page scroll
    document.addEventListener('wheel', function(e) {
      const chartBox = e.target.closest('.chart');
      if (chartBox && !chartBox.classList.contains('is-zoom-active')) {
        e.stopPropagation();
      }
    }, { capture: true, passive: true });

    // Click inside chart activates wheel zoom; click outside deactivates
    document.addEventListener('click', function(e) {
      const chartBox = e.target.closest('.chart');
      const inControls = e.target.closest('button, a, input, select, .chart-controls');
      if (chartBox && !inControls) {
        if (activeZoomChart !== chartBox) {
          if (activeZoomChart) setChartZoomState(activeZoomChart, false);
          activeZoomChart = chartBox;
          setChartZoomState(chartBox, true);
        }
      } else if (activeZoomChart && (!chartBox || !inControls)) {
        deactivateActiveChart();
      }
    });

    // Double-clicking report space restores each visible chart's current data scope.
    document.addEventListener('dblclick', async function(e) {
      if (e.target.closest('.js-plotly-plot, button, a, input, select, summary, table')) return;
      if (window.getSelection) {
        try { window.getSelection().removeAllRanges(); } catch (_) {}
      }
      deactivateActiveChart();
      hideHoverCard();
      for (const gd of document.querySelectorAll('.js-plotly-plot')) {
        if (!gd.offsetWidth || !gd.offsetHeight || !gd._fullLayout?.xaxis) continue;
        await gd.__zoomUpdate;
        await Plotly.relayout(gd, gd.__resetView);
        const box = gd.closest('.chart');
        if (box) {
          box.querySelectorAll('[data-chart-range]').forEach(
            button => button.classList.toggle('active', button.dataset.chartRange === 'all')
          );
        }
      }
    });

    // One custom hover card. Native Plotly hover labels stay at a zero box.
    const MONTH_NAMES = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    function pointMs(value) {
      if (typeof value === 'number' && Number.isFinite(value)) return value;
      if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value.getTime();
      const s = String(value || '').trim();
      const m = /^(\\d{4})-(\\d{2})-(\\d{2})(?:[T ](\\d{2}):(\\d{2})(?::(\\d{2}))?)?/.exec(s);
      if (m) {
        return Date.UTC(
          Number(m[1]),
          Number(m[2]) - 1,
          Number(m[3]),
          Number(m[4] || 0),
          Number(m[5] || 0),
          Number(m[6] || 0)
        );
      }
      const parsed = Date.parse(s);
      return Number.isNaN(parsed) ? null : parsed;
    }

    function formatHoverDate(rawX) {
      const ms = pointMs(rawX);
      if (ms == null) return String(rawX || '');
      const d = new Date(ms);
      const day = String(d.getUTCDate()).padStart(2, '0');
      return day + ' ' + MONTH_NAMES[d.getUTCMonth()] + ' ' + d.getUTCFullYear();
    }

    function cleanSeriesName(trace) {
      if (trace && typeof trace.meta === 'string' && trace.meta.trim()) return trace.meta.trim();
      const raw = String((trace && trace.name) || 'Series');
      const cut = raw.lastIndexOf(' (');
      if (cut > 0 && raw.endsWith(')')) return raw.slice(0, cut).trim();
      return raw.trim() || raw;
    }

    function positionHoverCard(card, clientX, clientY) {
      const pad = 16;
      const w = card.offsetWidth || 280;
      const h = card.offsetHeight || 160;
      let left = clientX + 18;
      if (left + w > window.innerWidth - pad) {
        left = Math.max(pad, clientX - w - 18);
      }
      let top = clientY - Math.round(h * 0.35);
      top = Math.max(pad, Math.min(top, window.innerHeight - h - pad));
      card.style.left = Math.round(left) + 'px';
      card.style.top = Math.round(top) + 'px';
    }

    function zeroNativeHover(root) {
      (root || document).querySelectorAll('.hoverlayer .hovertext, .hoverlayer .legend').forEach(function(node) {
        node.style.setProperty('display', 'none', 'important');
        node.setAttribute('display', 'none');
      });
    }

    function traceShown(trace) {
      return !!trace && trace.visible !== false && trace.visible !== 'legendonly' && trace.hoverinfo !== 'skip';
    }

    function seriesValues(value) {
      if (value == null) return [];
      if (value._inputArray) return value._inputArray;
      return value;
    }

    function seriesColor(trace, idx) {
      const line = trace.line && trace.line.color;
      if (typeof line === 'string') return line;
      const marker = trace.marker || {};
      const color = marker.color || marker.colors;
      if (typeof color === 'string') return color;
      if (Array.isArray(color) && color.length) return color[Math.min(idx, color.length - 1)] || '#4f46e5';
      return '#4f46e5';
    }

    function moneyText(y) {
      return fmtNum(Number(y), 2) + ' ' + String(CURRENCY || '').toUpperCase();
    }

    function pctParts(y) {
      const n = Number(y);
      return {
        text: (n >= 0 ? '+' : '') + n.toFixed(2) + '%',
        tone: n > 0 ? ' is-pos' : (n < 0 ? ' is-neg' : '')
      };
    }

    function renderHoverCard(card, gd, model, clientX, clientY) {
      if (!model || !model.rows || !model.rows.length) {
        hideHoverCard();
        return;
      }
      const rowsHtml = model.rows.map(function(it) {
        return (
          '<div class="chc-row' + (it.isPortfolio ? ' is-portfolio' : '') + '">' +
          '<span class="chc-dot" style="background:' + escHtml(it.color) + ';box-shadow:0 0 8px ' + escHtml(it.color) + '"></span>' +
          '<span class="chc-name">' + escHtml(it.name) + '</span>' +
          '<span class="chc-val' + (it.toneCls || '') + '">' + escHtml(it.valText) + '</span>' +
          '</div>'
        );
      }).join('');
      card.innerHTML = (
        '<div class="chc-header">' +
        '<span class="chc-date">' + escHtml(model.header) + '</span>' +
        '<span class="chc-badge">' + escHtml(model.badge) + '</span>' +
        '</div><div class="chc-rows">' + rowsHtml + '</div>'
      );
      card.dataset.ownerPlot = gd.id || '';
      card.hidden = false;
      card.setAttribute('aria-hidden', 'false');
      positionHoverCard(card, clientX, clientY);
    }

    function dragRect(gd) {
      const drag = gd.querySelector('.nsewdrag');
      if (!drag) return null;
      const rect = drag.getBoundingClientRect();
      if (rect.width < 2 || rect.height < 2) return null;
      return rect;
    }

    function pointerInside(rect, x, y) {
      return x >= rect.left && x <= rect.right && y >= rect.top && y <= rect.bottom;
    }

    function clampPx(val, maxVal) {
      return Math.max(0.5, Math.min(maxVal - 0.5, val));
    }

    function nearestIndex(xs, mouseMs) {
      let best = 0;
      let bestDist = Infinity;
      for (let i = 0; i < xs.length; i++) {
        const ms = pointMs(xs[i]);
        if (ms == null) continue;
        const dist = Math.abs(ms - mouseMs);
        if (dist < bestDist) {
          bestDist = dist;
          best = i;
        }
      }
      return { index: best, dist: bestDist };
    }

    function labelIndex(labels, label) {
      const wanted = String(label);
      for (let i = 0; i < labels.length; i++) {
        if (String(labels[i]) === wanted) return i;
      }
      return -1;
    }

    function readTimeHover(gd, kind, clientX, clientY) {
      const rect = dragRect(gd);
      const axis = gd._fullLayout && gd._fullLayout.xaxis;
      if (!rect || !axis || !pointerInside(rect, clientX, clientY)) return null;
      const px = Math.max(0, Math.min(rect.width, clientX - rect.left));
      const mouseMs = pointMs(axis.p2d(px));
      const traces = (gd.data || []).filter(traceShown);
      if (mouseMs == null || !traces.length) return null;
      const rows = [];
      let snappedX = null;
      traces.forEach(function(trace) {
        const xs = seriesValues(trace.x);
        const found = nearestIndex(xs, mouseMs);
        if (!Number.isFinite(found.dist) || found.dist > 45 * 86400000) return;
        const ys = seriesValues(trace.y);
        const y = ys[found.index];
        if (y == null || Number.isNaN(Number(y))) return;
        if (snappedX == null) snappedX = xs[found.index];
        const name = cleanSeriesName(trace);
        const formatted = kind === 'pct-time' ? pctParts(y) : { text: moneyText(y), tone: '' };
        rows.push({
          name: name,
          color: seriesColor(trace, found.index),
          y: Number(y),
          valText: formatted.text,
          toneCls: formatted.tone,
          isPortfolio: name === 'Your portfolio' || name === 'Portfolio NAV'
        });
      });
      if (kind === 'money-time') {
        const nav = rows.find(function(row) { return row.name === 'Portfolio NAV'; });
        const dep = rows.find(function(row) { return row.name === 'Net contributions'; });
        if (nav && dep) nav.toneCls = nav.y >= dep.y ? ' is-pos' : ' is-neg';
      }
      rows.sort(function(a, b) { return b.y - a.y; });
      return {
        header: formatHoverDate(snappedX != null ? snappedX : mouseMs),
        badge: kind === 'pct-time' ? 'Return (ROI)' : ('Value (' + String(CURRENCY || '').toUpperCase() + ')'),
        rows: rows
      };
    }

    function readCategoryHover(gd, clientX, clientY) {
      const rect = dragRect(gd);
      const axis = gd._fullLayout && gd._fullLayout.xaxis;
      const trace = (gd.data || []).find(traceShown);
      if (!rect || !axis || !trace || !pointerInside(rect, clientX, clientY)) return null;
      const px = clampPx(clientX - rect.left, rect.width);
      const label = String(axis.p2d(px));
      const xs = seriesValues(trace.x);
      const ys = seriesValues(trace.y);
      let idx = labelIndex(xs, label);
      if (idx < 0) return null;
      const y = ys[idx];
      const customAll = seriesValues(trace.customdata);
      const custom = customAll[idx];
      const header = custom && custom[1] ? String(custom[1]) : label;
      const count = custom && custom[2] != null ? String(custom[2]) : '';
      return {
        header: header,
        badge: count ? (count + ' deposits') : 'Deposited',
        rows: [{
          name: 'Deposited',
          color: seriesColor(trace, idx),
          y: Number(y),
          valText: moneyText(y),
          toneCls: ''
        }]
      };
    }

    function readHBarHover(gd, clientX, clientY) {
      const rect = dragRect(gd);
      const axis = gd._fullLayout && gd._fullLayout.yaxis;
      const trace = (gd.data || []).find(traceShown);
      if (!rect || !axis || !trace || !pointerInside(rect, clientX, clientY)) return null;
      const py = clampPx(clientY - rect.top, rect.height);
      const label = String(axis.p2d(py));
      const xs = seriesValues(trace.x);
      const ys = seriesValues(trace.y);
      const idx = labelIndex(ys, label);
      if (idx < 0) return null;
      const amount = Number(xs[idx]);
      const custom = seriesValues(trace.customdata)[idx];
      if (gd.getAttribute('data-hover-kind') === 'pct-hbar') {
        const pln = Number(custom);
        return {
          header: label,
          badge: 'Allocation',
          rows: [{
            name: label,
            color: seriesColor(trace, idx),
            y: amount,
            valText: amount.toFixed(1) + '%' + (Number.isFinite(pln) ? ' · ' + fmtNum(pln, 0) + ' PLN' : ''),
            toneCls: ''
          }]
        };
      }
      const extra = custom && custom[2] ? ' · ' + custom[2] : '';
      return {
        header: label,
        badge: custom && custom[0] ? String(custom[0]) : 'P&L',
        rows: [{
          name: label,
          color: seriesColor(trace, idx),
          y: amount,
          valText: (amount >= 0 ? '+' : '') + moneyText(amount) + extra,
          toneCls: amount > 0 ? ' is-pos' : (amount < 0 ? ' is-neg' : '')
        }]
      };
    }

    function readHeatHover(gd, clientX, clientY) {
      const rect = dragRect(gd);
      const layout = gd._fullLayout;
      const trace = (gd.data || []).find(traceShown);
      if (!rect || !layout || !trace || !pointerInside(rect, clientX, clientY)) return null;
      const px = clampPx(clientX - rect.left, rect.width);
      const py = clampPx(clientY - rect.top, rect.height);
      const xLabel = String(layout.xaxis.p2d(px));
      const yLabel = String(layout.yaxis.p2d(py));
      const xs = seriesValues(trace.x);
      const ys = seriesValues(trace.y);
      const grid = seriesValues(trace.z);
      const col = labelIndex(xs, xLabel);
      const row = labelIndex(ys, yLabel);
      if (col < 0 || row < 0 || grid[row] == null) return null;
      const z = seriesValues(grid[row])[col];
      if (z == null || Number.isNaN(Number(z))) return null;
      const parts = pctParts(z);
      return {
        header: yLabel + ' ' + xLabel,
        badge: 'Monthly TWR',
        rows: [{
          name: 'Return',
          color: Number(z) >= 0 ? '#059669' : '#e11d48',
          y: Number(z),
          valText: parts.text,
          toneCls: parts.tone
        }]
      };
    }

    function readPieHover(gd, clientX, clientY) {
      const hit = document.elementFromPoint(clientX, clientY);
      const slice = hit && hit.closest ? hit.closest('.slice') : null;
      const datum = slice && slice.__data__;
      if (!datum || !gd.contains(slice)) return null;
      const trace = (gd.data || [])[datum.curveNumber || 0] || (gd.data || [])[0];
      if (!trace) return null;
      const idx = datum.pointNumber != null ? datum.pointNumber : (datum.i || 0);
      const total = Number(datum.vTotal || 0);
      const value = Number(datum.v);
      const pct = total ? (100 * value / total) : null;
      return {
        header: String(datum.label || 'Slice'),
        badge: 'Allocation',
        rows: [{
          name: String(datum.label || 'Slice'),
          color: seriesColor(trace, idx),
          y: value,
          valText: fmtNum(value, 0) + ' PLN' + (pct == null ? '' : ' · ' + pct.toFixed(1) + '%'),
          toneCls: ''
        }]
      };
    }

    function readHoverModel(gd, clientX, clientY) {
      const kind = gd.getAttribute('data-hover-kind') || 'auto';
      if (kind === 'money-time' || kind === 'pct-time') return readTimeHover(gd, kind, clientX, clientY);
      if (kind === 'money-category') return readCategoryHover(gd, clientX, clientY);
      if (kind === 'money-hbar' || kind === 'pct-hbar') return readHBarHover(gd, clientX, clientY);
      if (kind === 'heatmap-pct') return readHeatHover(gd, clientX, clientY);
      if (kind === 'pie') return readPieHover(gd, clientX, clientY);
      const trace = (gd.data || [])[0];
      if (trace && trace.type === 'pie') return readPieHover(gd, clientX, clientY);
      return readTimeHover(gd, 'money-time', clientX, clientY);
    }

    function bindCustomHover(gd) {
      const card = document.getElementById('chart-hover-card');
      if (!gd || !card || gd.dataset.customHoverBound === '1') return;
      gd.dataset.customHoverBound = '1';
      zeroNativeHover(gd);
      const guard = new MutationObserver(function() { zeroNativeHover(gd); });
      guard.observe(gd, { childList: true, subtree: true });
      const chartBox = gd.closest('.chart') || gd;
      chartBox.addEventListener('mousemove', function(ev) {
        if (ev.target.closest && ev.target.closest('.chart-controls, button, a, input, select')) {
          if (card.dataset.ownerPlot === gd.id) hideHoverCard();
          return;
        }
        lastPointer = { x: ev.clientX, y: ev.clientY };
        renderHoverCard(card, gd, readHoverModel(gd, ev.clientX, ev.clientY), ev.clientX, ev.clientY);
      }, { passive: true });
      chartBox.addEventListener('mouseleave', function() {
        const hit = document.elementFromPoint(lastPointer.x, lastPointer.y);
        if (hit && chartBox.contains(hit)) return;
        if (card.dataset.ownerPlot === gd.id) hideHoverCard();
      });
    }

    document.querySelectorAll('.js-plotly-plot').forEach(bindCustomHover);
    window.addEventListener('scroll', refreshHoverAtPointer, { passive: true });
    document.querySelectorAll('.chart-controls').forEach(function(controls) {
      controls.addEventListener('click', async function(event) {
        const button = event.target.closest('button');
        const gd = document.getElementById(controls.dataset.chartTarget);
        if (!button || !gd || !window.Plotly) return;
        if (button.hasAttribute('data-chart-export')) {
          await Plotly.downloadImage(gd, {format:'png', filename:controls.dataset.chartTarget, scale:2});
        } else if (button.hasAttribute('data-chart-range')) {
          const dates = Array.from(gd.data[0].x || []).map(x => new Date(x)).filter(x => !isNaN(x));
          if (!dates.length) return;
          const last = new Date(Math.max(...dates));
          const first = new Date(Math.min(...dates));
          const period = button.dataset.chartRange;
          let start = new Date(last);
          if (period === 'all') {
            start = first;
          } else if (period === 'ytd') {
            start = new Date(last.getFullYear(), 0, 1);
          } else {
            const count = parseInt(period, 10);
            const unit = period.slice(-1);
            if (unit === 'd' || unit === 'w') {
              start.setDate(start.getDate() - count * (unit === 'w' ? 7 : 1));
            } else {
              const day = start.getDate();
              start.setDate(1);
              start.setMonth(start.getMonth() - count * (unit === 'y' ? 12 : 1));
              const monthEnd = new Date(start.getFullYear(), start.getMonth() + 1, 0).getDate();
              start.setDate(Math.min(day, monthEnd));
            }
          }
          if (start < first) start = first;
          await Plotly.relayout(gd, {'xaxis.range':[start, last], 'xaxis.autorange':false});
          controls.querySelectorAll('[data-chart-range]').forEach(b => b.classList.toggle('active', b === button));
        }
      });
    });

    // Editorial Persistent Sidebar Navigation + History
    try { history.replaceState({ view: 'section', section: 'overview' }, '', BASE_REPORT_URL); } catch (e) {}

    document.querySelectorAll('.nav-cloud').forEach(function(cloud) {
      cloud.addEventListener('click', function() {
        const target = cloud.getAttribute('data-target');
        if (target) activateSection(target, cloud, false);
      });
    });

    const sbSettingsBtn = document.getElementById('sb-settings-btn');
    if (sbSettingsBtn) {
      sbSettingsBtn.addEventListener('click', function(e) {
        e.preventDefault();
        e.stopPropagation();
        const abt = document.getElementById('about-report-btn');
        if (abt) abt.click();
      });
    }

    const showAllBtn = document.getElementById('btn-show-all');
    if (showAllBtn) {
      showAllBtn.addEventListener('click', toggleShowAll);
    }

    window.addEventListener('popstate', function(ev) {
      const guidePage = document.getElementById('indicator-guide');
      if (guidePage && !guidePage.hidden) {
        closeGuide(false);
        return;
      }
      const st = ev.state;
      if (st && st.view === 'section' && st.section) {
        activateSection(st.section, null, true);
      } else {
        activateSection('overview', null, true);
      }
    });

    // Dark Mode toggle + initial theme sync
    const themeToggleBtn = document.getElementById('theme-toggle-btn');
    if (themeToggleBtn) {
      themeToggleBtn.addEventListener('click', function() {
        const next = currentThemeIsDark() ? 'light' : 'dark';
        applyTheme(next, true);
      });
    }
    let startTheme = INITIAL_THEME || 'light';
    try {
      const savedT = window.localStorage.getItem('spt_theme');
      if (!window.pywebview && (savedT === 'dark' || savedT === 'light')) startTheme = savedT;
    } catch (e) {}
    applyTheme(startTheme, false);

    // Desktop frameless custom window chrome (hidden in standalone browser HTML and on macOS native titlebar)
    function initDesktopChrome() {
      const bar = document.getElementById('win-chrome-bar');
      const isMac = /Mac|iPhone|iPad|iPod/i.test(navigator.platform || navigator.userAgent || '');
      if (!bar || !window.pywebview || isMac) return;
      bar.hidden = false;
      document.body.classList.add('is-desktop-frameless', 'has-win-chrome');
      if (bar.dataset.wired) return;
      bar.dataset.wired = '1';
      const minB = document.getElementById('win-btn-min');
      const maxB = document.getElementById('win-btn-max');
      const clsB = document.getElementById('win-btn-close');
      const dragEl = document.getElementById('win-chrome-drag');
      if (minB) minB.addEventListener('click', function() { if (window.pywebview && window.pywebview.api && window.pywebview.api.window_minimize) window.pywebview.api.window_minimize(); });
      if (maxB) maxB.addEventListener('click', function() { if (window.pywebview && window.pywebview.api && window.pywebview.api.window_toggle_maximize) window.pywebview.api.window_toggle_maximize(); });
      if (clsB) clsB.addEventListener('click', function() { if (window.pywebview && window.pywebview.api && window.pywebview.api.window_close) window.pywebview.api.window_close(); });
      if (dragEl) dragEl.addEventListener('dblclick', function() { if (window.pywebview && window.pywebview.api && window.pywebview.api.window_toggle_maximize) window.pywebview.api.window_toggle_maximize(); });
    }
    initDesktopChrome();
    window.addEventListener('pywebviewready', initDesktopChrome);

    const hash = (window.location.hash || '').replace('#', '');
    if (['overview', 'holdings', 'transactions', 'deposits', 'benchmarks', 'analysis', 'pit38', 'ai'].includes(hash)) {
      activateSection(hash, null, true);
    } else {
      preparePanelReveals(document.getElementById('overview'), true);
      resizeVisiblePlots(document.getElementById('overview'));
    }

    function escHtml(val) {
      return String(val == null ? '' : val)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#39;');
    }

    function fmtNum(val, decimals) {
      const dec = decimals == null ? 2 : decimals;
      if (val == null || Number.isNaN(Number(val))) return '—';
      return Number(val).toLocaleString('en-US', {
        minimumFractionDigits: dec,
        maximumFractionDigits: dec
      });
    }

    // -----------------------------------------------------------------------
    // Interactive Metric Definitions Popover (hover, click-pin, keyboard, mobile)
    // -----------------------------------------------------------------------
    const popover = document.getElementById('metric-popover');
    const backdrop = document.getElementById('metric-backdrop');
    const popClose = document.getElementById('metric-popover-close');
    let activeMetricBtn = null;
    let pinnedMetricBtn = null;
    let hoverHideTimer = null;

    function positionPopover(anchorBtn) {
      if (!popover || !anchorBtn) return;
      const isMobile = window.innerWidth <= 680;
      if (backdrop) {
        backdrop.hidden = !(isMobile && pinnedMetricBtn);
      }
      if (isMobile) {
        popover.style.left = '';
        popover.style.top = '';
        popover.style.width = '';
        return;
      }
      const rect = anchorBtn.getBoundingClientRect();
      const popWidth = Math.min(360, window.innerWidth - 28);
      popover.style.width = popWidth + 'px';
      const popHeight = popover.offsetHeight || 280;
      let left = rect.left + rect.width / 2 - popWidth / 2;
      left = Math.max(14, Math.min(left, window.innerWidth - popWidth - 14));
      let top = rect.bottom + 10;
      if (top + popHeight > window.innerHeight - 14 && rect.top - popHeight - 10 >= 14) {
        top = rect.top - popHeight - 10;
      } else {
        top = Math.max(14, Math.min(top, window.innerHeight - popHeight - 14));
      }
      popover.style.left = Math.round(left) + 'px';
      popover.style.top = Math.round(top) + 'px';
    }

    function openMetricPopover(btn, pin) {
      if (!popover || !btn) return;
      const key = btn.getAttribute('data-metric-key') || '';
      const def = METRIC_DEFINITIONS[key];
      if (!def) return;
      if (hoverHideTimer) {
        clearTimeout(hoverHideTimer);
        hoverHideTimer = null;
      }
      if (activeMetricBtn && activeMetricBtn !== btn) {
        activeMetricBtn.setAttribute('aria-expanded', 'false');
      }
      activeMetricBtn = btn;
      if (pin) {
        pinnedMetricBtn = btn;
        popover.classList.add('is-pinned');
      } else if (!pinnedMetricBtn) {
        popover.classList.remove('is-pinned');
      }
      btn.setAttribute('aria-expanded', 'true');

      document.getElementById('metric-popover-title').textContent = def.title || '';
      const summaryEl = document.getElementById('metric-popover-summary');
      if (summaryEl) summaryEl.textContent = def.summary || def.explanation || '';
      const valueEl = document.getElementById('metric-popover-value');
      const cardValue = btn.closest('.stat') && btn.closest('.stat').querySelector('.stat-value');
      if (valueEl) valueEl.textContent = cardValue ? cardValue.textContent.trim() : '—';
      popover.hidden = false;
      positionPopover(btn);
    }

    function closeMetricPopover(restoreFocus) {
      if (!popover) return;
      const prevBtn = pinnedMetricBtn || activeMetricBtn;
      if (activeMetricBtn) activeMetricBtn.setAttribute('aria-expanded', 'false');
      if (pinnedMetricBtn) pinnedMetricBtn.setAttribute('aria-expanded', 'false');
      activeMetricBtn = null;
      pinnedMetricBtn = null;
      popover.hidden = true;
      popover.classList.remove('is-pinned');
      if (backdrop) backdrop.hidden = true;
      if (restoreFocus && prevBtn && typeof prevBtn.focus === 'function') {
        prevBtn.focus();
      }
    }

    var guideKey = null;
    var guideReturnBtn = null;

    function guideOrder() {
      return (INDICATOR_GUIDES && INDICATOR_GUIDES.order) || Object.keys(METRIC_DEFINITIONS);
    }

    function guideRecord(key) {
      const scopes = (INDICATOR_GUIDES && INDICATOR_GUIDES.pit_scopes) || {};
      const selected = (typeof pitSelectedYear === 'string') ? pitSelectedYear : (INDICATOR_GUIDES && INDICATOR_GUIDES.default_pit_scope);
      if (selected && scopes[selected] && scopes[selected][key]) return scopes[selected][key];
      return INDICATOR_GUIDES && INDICATOR_GUIDES.indicators ? INDICATOR_GUIDES.indicators[key] : null;
    }

    var _mathJaxQueue = Promise.resolve();

    function typesetMath(elements) {
      const targets = (elements || []).filter(Boolean);
      if (!targets.length) return _mathJaxQueue;
      _mathJaxQueue = _mathJaxQueue.then(function() {
        const mj = window.MathJax;
        if (!mj) return;
        const ready = (mj.startup && mj.startup.promise) ? mj.startup.promise : Promise.resolve();
        return ready.then(function() {
          if (typeof mj.typesetClear === 'function') {
            try { mj.typesetClear(targets); } catch (_e) {}
          }
          if (typeof mj.typesetPromise === 'function') {
            return mj.typesetPromise(targets);
          }
        });
      }).catch(function() {});
      return _mathJaxQueue;
    }

    function typesetFormula(tex) {
      const el = document.getElementById('guide-formula');
      if (!el) return;
      el.setAttribute('data-tex', tex || '');
      el.textContent = '\\\\[' + (tex || '') + '\\\\]';
      typesetMath([
        el,
        document.getElementById('guide-explanation'),
        document.getElementById('guide-steps'),
        document.getElementById('guide-example'),
      ]);
    }

    function renderGuide(record) {
      if (!record) return;
      document.getElementById('guide-title').textContent = record.title || '';
      document.getElementById('guide-summary').textContent = record.summary || '';
      document.getElementById('guide-value').textContent = record.display_value || '—';
      document.getElementById('guide-explanation').textContent = record.explanation || '';
      document.getElementById('guide-example').textContent = record.example || '';
      const note = document.getElementById('guide-range-note');
      if (note) note.textContent = record.range_note || '';
      const steps = document.getElementById('guide-steps');
      steps.innerHTML = (record.steps || []).map(function(step) {
        return '<li class="guide-step' + (step.result ? ' is-result' : '') + '">' +
          '<div><b>' + escHtml(step.label) + '</b><span>' + escHtml(step.detail || '') + '</span></div>' +
          '<em>' + escHtml(step.value || '') + '</em></li>';
      }).join('');
      const ranges = document.getElementById('guide-ranges');
      const items = record.ranges || [];
      if (!items.length) {
        ranges.innerHTML = '<p class="muted">' + (REPORT_LANG === 'pl' ? 'Dla tego wskaźnika nie zdefiniowano przedziałów referencyjnych. Wartość portfela widoczna jest powyżej.' : 'No reference bands are defined for this indicator. The portfolio value is shown above.') + '</p>';
      } else {
        ranges.innerHTML = items.map(function(item) {
          const tone = item.tone === 'pos' || item.tone === 'neg' ? item.tone : 'neutral';
          const marker = item.active
            ? '<span class="metric-range-you">' + (REPORT_LANG === 'pl' ? 'Ten portfel · ' : 'This portfolio · ') + escHtml(record.range_value || record.display_value || '') + '</span>'
            : '';
          return '<div class="metric-range-item metric-range-' + tone + (item.active ? ' is-active' : '') + '">' +
            '<span class="metric-range-band">' + escHtml(item.band) + marker + '</span>' +
            '<span class="metric-range-meaning">' + escHtml(item.meaning) + '</span></div>';
        }).join('');
      }
      const vis = document.getElementById('guide-visual');
      if (vis) {
        if (record.visual_svg) {
          vis.innerHTML = record.visual_svg;
          vis.hidden = false;
        } else {
          vis.innerHTML = '';
          vis.hidden = true;
        }
      }
      const select = document.getElementById('guide-jump');
      if (select && record.key) select.value = record.key;
      typesetFormula(record.formula_tex || '');
      const page = document.getElementById('indicator-guide');
      if (page) page.scrollTop = 0;
    }

    function fillGuideJump() {
      const select = document.getElementById('guide-jump');
      if (!select || select.dataset.ready === '1') return;
      select.dataset.ready = '1';
      guideOrder().forEach(function(key) {
        const option = document.createElement('option');
        option.value = key;
        const rec = INDICATOR_GUIDES.indicators[key];
        option.textContent = (rec && rec.title) || key;
        select.appendChild(option);
      });
      select.addEventListener('change', function() {
        openGuide(select.value, guideReturnBtn);
      });
    }

    function openGuide(key, btn) {
      const record = guideRecord(key);
      if (!record) return;
      fillGuideJump();
      guideKey = key;
      if (btn) guideReturnBtn = btn;
      closeMetricPopover(false);
      closeAboutPopover(false);
      const page = document.getElementById('indicator-guide');
      page.hidden = false;
      renderGuide(record);
      const back = document.getElementById('guide-back');
      if (back) back.focus();
    }

    function closeGuide(restore) {
      const page = document.getElementById('indicator-guide');
      if (!page || page.hidden) return;
      page.hidden = true;
      if (restore && guideReturnBtn && typeof guideReturnBtn.focus === 'function') guideReturnBtn.focus();
    }

    function stepGuide(delta) {
      const order = guideOrder();
      if (!order.length) return;
      const idx = order.indexOf(guideKey);
      const next = order[(idx + delta + order.length) % order.length];
      openGuide(next, guideReturnBtn);
    }

    const guideBack = document.getElementById('guide-back');
    const guidePrev = document.getElementById('guide-prev');
    const guideNext = document.getElementById('guide-next');
    if (guideBack) guideBack.addEventListener('click', function() { closeGuide(true); });
    if (guidePrev) guidePrev.addEventListener('click', function() { stepGuide(-1); });
    if (guideNext) guideNext.addEventListener('click', function() { stepGuide(1); });

    function scheduleHoverClose() {
      if (pinnedMetricBtn) return;
      if (hoverHideTimer) clearTimeout(hoverHideTimer);
      hoverHideTimer = setTimeout(function() {
        if (!pinnedMetricBtn) closeMetricPopover(false);
      }, 170);
    }

    document.addEventListener('mouseover', function(e) {
      const btn = e.target.closest('.metric-info-btn');
      if (btn) {
        if (!pinnedMetricBtn) openMetricPopover(btn, false);
        return;
      }
      if (popover && !popover.hidden && e.target.closest('#metric-popover')) {
        if (hoverHideTimer) {
          clearTimeout(hoverHideTimer);
          hoverHideTimer = null;
        }
      }
    });

    document.addEventListener('mouseout', function(e) {
      const btn = e.target.closest('.metric-info-btn');
      const inPop = e.target.closest('#metric-popover');
      if (btn || inPop) {
        scheduleHoverClose();
      }
    });

    document.addEventListener('focusin', function(e) {
      const btn = e.target.closest('.metric-info-btn');
      if (btn && !pinnedMetricBtn) {
        openMetricPopover(btn, false);
      }
    });

    const aboutPopover = document.getElementById('about-popover');
    const aboutBtn = document.getElementById('about-report-btn');
    const aboutClose = document.getElementById('about-popover-close');

    function closeAboutPopover(restoreFocus) {
      if (!aboutPopover || aboutPopover.hidden) return;
      aboutPopover.hidden = true;
      if (aboutBtn) aboutBtn.setAttribute('aria-expanded', 'false');
      if (backdrop && (!popover || popover.hidden)) backdrop.hidden = true;
      if (restoreFocus && aboutBtn) aboutBtn.focus();
    }

    function openAboutPopover() {
      if (!aboutPopover || !aboutBtn) return;
      closeMetricPopover(false);
      aboutPopover.hidden = false;
      aboutBtn.setAttribute('aria-expanded', 'true');
      const isMobile = window.innerWidth <= 680;
      if (backdrop) backdrop.hidden = !isMobile;
      if (isMobile) {
        aboutPopover.style.left = '';
        aboutPopover.style.top = '';
        aboutPopover.style.width = '';
      } else {
        const rect = aboutBtn.getBoundingClientRect();
        const popW = Math.min(400, window.innerWidth - 28);
        aboutPopover.style.width = popW + 'px';
        const left = Math.max(14, Math.min(rect.right - popW, window.innerWidth - popW - 14));
        const top = Math.min(rect.bottom + 10, window.innerHeight - (aboutPopover.offsetHeight || 220) - 14);
        aboutPopover.style.left = Math.round(left) + 'px';
        aboutPopover.style.top = Math.round(Math.max(14, top)) + 'px';
      }
    }

    if (aboutBtn) {
      aboutBtn.addEventListener('click', function(e) {
        e.preventDefault();
        e.stopPropagation();
        if (aboutPopover && !aboutPopover.hidden) closeAboutPopover(false);
        else openAboutPopover();
      });
    }
    if (aboutClose) {
      aboutClose.addEventListener('click', function(e) {
        e.preventDefault();
        closeAboutPopover(true);
      });
    }

    document.addEventListener('click', function(e) {
      if (e.target.closest('#metric-popover-learn')) {
        e.preventDefault();
        e.stopPropagation();
        const source = pinnedMetricBtn || activeMetricBtn;
        const key = source && source.getAttribute('data-metric-key');
        openGuide(key, source);
        return;
      }
      const btn = e.target.closest('.metric-info-btn');
      if (btn) {
        e.preventDefault();
        e.stopPropagation();
        closeAboutPopover(false);
        if (pinnedMetricBtn === btn) {
          closeMetricPopover(false);
        } else {
          openMetricPopover(btn, true);
        }
        return;
      }
      if (e.target.closest('#metric-popover-close') || e.target.closest('#metric-backdrop')) {
        e.preventDefault();
        closeMetricPopover(true);
        closeAboutPopover(true);
        return;
      }
      if (popover && !popover.hidden && !e.target.closest('#metric-popover')) {
        closeMetricPopover(false);
      }
      if (aboutPopover && !aboutPopover.hidden && !e.target.closest('#about-popover') && !e.target.closest('#about-report-btn')) {
        closeAboutPopover(false);
      }
    });

    document.addEventListener('keydown', function(e) {
      if (e.key === 'Escape') {
        const guidePage = document.getElementById('indicator-guide');
        if (guidePage && !guidePage.hidden) {
          e.preventDefault();
          closeGuide(true);
        } else if (popover && !popover.hidden) {
          e.preventDefault();
          closeMetricPopover(true);
        } else if (aboutPopover && !aboutPopover.hidden) {
          e.preventDefault();
          closeAboutPopover(true);
        } else if (activeZoomChart) {
          e.preventDefault();
          deactivateActiveChart();
        }
      }
    });

    window.addEventListener('resize', function() {
      if (popover && !popover.hidden && activeMetricBtn) {
        positionPopover(activeMetricBtn);
      }
    });
    window.addEventListener('scroll', function() {
      if (popover && !popover.hidden && activeMetricBtn && window.innerWidth > 680) {
        positionPopover(activeMetricBtn);
      }
    }, { passive: true });
    if (popClose) {
      popClose.addEventListener('click', function(e) {
        e.preventDefault();
        closeMetricPopover(true);
      });
    }

    // -----------------------------------------------------------------------
    // Deposit Analytics Interactive Controller
    // -----------------------------------------------------------------------
    const MONTH_SHORT = REPORT_LANG === 'pl'
      ? ['Sty', 'Lut', 'Mar', 'Kwi', 'Maj', 'Cze', 'Lip', 'Sie', 'Wrz', 'Paź', 'Lis', 'Gru']
      : ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    const depSelectedYears = new Set(); // empty => All years
    let depGrouping = 'timeline'; // 'timeline' | 'calendar'
    let depSelectedMonth = null; // 1..12 or null
    let depPinnedYearMonth = null; // 'YYYY-MM' or null

    function bindDepositsPlotClick() {
      const gd = document.getElementById('chart-deposits');
      if (!gd || typeof gd.on !== 'function' || gd.dataset.depClickBound === '1') return;
      gd.dataset.depClickBound = '1';
      gd.on('plotly_click', function(ev) {
        if (!ev || !ev.points || !ev.points.length) return;
        const pt = ev.points[0];
        if (depGrouping === 'calendar') {
          const mNum = (pt.customdata && Number(pt.customdata[0])) || (pt.pointIndex + 1);
          depPinnedYearMonth = null;
          depSelectedMonth = (depSelectedMonth === mNum) ? null : mNum;
        } else {
          const ym = String(pt.x || (pt.customdata && pt.customdata[0]) || '');
          if (!ym) return;
          depSelectedMonth = null;
          depPinnedYearMonth = (depPinnedYearMonth === ym) ? null : ym;
        }
        renderDepositsState();
      });
    }

    function renderDepositsState() {
      if (!DEPOSITS_DATA || !Array.isArray(DEPOSITS_DATA.operations)) return;
      const allOps = DEPOSITS_DATA.operations;
      const curr = DEPOSITS_DATA.currency || CURRENCY.toUpperCase();
      const lifetimeTotal = Number(DEPOSITS_DATA.lifetime_total || 0);

      // Sync toolbar button states
      document.querySelectorAll('[data-dep-year]').forEach(function(btn) {
        const val = btn.getAttribute('data-dep-year');
        if (val === 'all') {
          btn.classList.toggle('active', depSelectedYears.size === 0);
        } else {
          btn.classList.toggle('active', depSelectedYears.has(Number(val)));
        }
      });
      document.querySelectorAll('[data-dep-grouping]').forEach(function(btn) {
        btn.classList.toggle('active', btn.getAttribute('data-dep-grouping') === depGrouping);
      });
      document.querySelectorAll('[data-dep-month]').forEach(function(btn) {
        const val = btn.getAttribute('data-dep-month');
        if (val === 'all') {
          btn.classList.toggle('active', depSelectedMonth === null && !depPinnedYearMonth);
        } else {
          const mNum = Number(val);
          const pinnedMatches = depPinnedYearMonth && Number(depPinnedYearMonth.split('-')[1]) === mNum;
          btn.classList.toggle('active', depSelectedMonth === mNum || Boolean(pinnedMatches));
        }
      });

      // Filter by selected year(s)
      const yearOps = depSelectedYears.size === 0
        ? allOps
        : allOps.filter(function(op) { return depSelectedYears.has(op.year); });

      // Build Top 10 Months within selected year(s)
      const byYm = new Map();
      yearOps.forEach(function(op) {
        const cur = byYm.get(op.year_month) || {
          year_month: op.year_month,
          year: op.year,
          month: op.month,
          label: MONTH_SHORT[op.month - 1] + ' ' + op.year,
          total_amount: 0,
          deposit_count: 0
        };
        cur.total_amount += op.amount;
        cur.deposit_count += 1;
        byYm.set(op.year_month, cur);
      });
      const yearScopeTotal = yearOps.reduce(function(acc, r) { return acc + r.amount; }, 0);
      const top10 = Array.from(byYm.values()).sort(function(a, b) {
        if (b.total_amount !== a.total_amount) return b.total_amount - a.total_amount;
        if (b.deposit_count !== a.deposit_count) return b.deposit_count - a.deposit_count;
        return b.year_month.localeCompare(a.year_month);
      }).slice(0, 10);

      const yearsLabel = depSelectedYears.size === 0
        ? tStr('dep_all_years')
        : Array.from(depSelectedYears).sort().join(' + ');

      const top10Heading = document.getElementById('dep-top10-heading');
      if (top10Heading) top10Heading.textContent = tStr('h_dep_top10') + ' · ' + yearsLabel;

      const top10Wrap = document.getElementById('deposits-top10-wrap');
      if (top10Wrap) {
        if (top10.length === 0) {
          top10Wrap.innerHTML = '<p class="muted">' + escHtml(tStr('dep_no_ops')) + '</p>';
        } else {
          const rowsHtml = top10.map(function(r, idx) {
            const share = yearScopeTotal > 0 ? (r.total_amount / yearScopeTotal * 100).toFixed(2) + '%' : '0.00%';
            const selCls = depPinnedYearMonth === r.year_month ? ' is-selected' : '';
            return (
              '<tr class="clickable-row' + selCls + '" data-inspect-ym="' + escHtml(r.year_month) + '">' +
              '<td><b>#' + (idx + 1) + '</b></td>' +
              '<td>' + escHtml(r.label) + ' <span class="muted">(' + escHtml(r.year_month) + ')</span></td>' +
              '<td>' + r.deposit_count + '</td>' +
              '<td><b>' + fmtNum(r.total_amount, 2) + ' ' + escHtml(curr) + '</b></td>' +
              '<td>' + share + '</td>' +
              '</tr>'
            );
          }).join('');
          top10Wrap.innerHTML = (
            '<div class="table-wrap" data-no-collapse="1"><table class="data" id="deposits-top10-table">' +
            '<thead><tr><th>' + escHtml(tStr('dep_rank')) + '</th><th>' + escHtml(tStr('dep_month_col')) + '</th><th>' + escHtml(tStr('dep_deposits_col')) + '</th><th>' + escHtml(tStr('dep_total_col')) + ' (' + escHtml(curr) + ')</th><th>' + escHtml(tStr('dep_share_col')) + '</th></tr></thead>' +
            '<tbody>' + rowsHtml + '</tbody></table></div>'
          );
          enableTableSorting(top10Wrap);
        }
      }

      // Filter operations down to inspected month (if active)
      let inspectedOps = yearOps;
      let monthScopeLabel = tStr('dep_all_months');
      if (depPinnedYearMonth) {
        inspectedOps = yearOps.filter(function(op) { return op.year_month === depPinnedYearMonth; });
        const parts = depPinnedYearMonth.split('-');
        monthScopeLabel = MONTH_SHORT[Number(parts[1]) - 1] + ' ' + parts[0] + ' (' + depPinnedYearMonth + ')';
      } else if (depSelectedMonth !== null) {
        inspectedOps = yearOps.filter(function(op) { return op.month === depSelectedMonth; });
        monthScopeLabel = MONTH_SHORT[depSelectedMonth - 1] + ' (all selected years)';
      }

      const inspectedTotal = inspectedOps.reduce(function(s, r) { return s + r.amount; }, 0);
      const inspectedMonths = new Set(inspectedOps.map(function(r) { return r.year_month; })).size;
      const inspectedAvg = inspectedMonths > 0 ? inspectedTotal / inspectedMonths : 0;

      // Update KPI cards
      const totalCard = document.getElementById('dep-stat-total');
      if (totalCard) {
        totalCard.querySelector('.stat-value').textContent = fmtNum(inspectedTotal, 2) + ' ' + curr;
        totalCard.querySelector('.stat-sub').textContent = inspectedOps.length + ' deposit operation' + (inspectedOps.length === 1 ? '' : 's');
      }
      const avgCard = document.getElementById('dep-stat-avg');
      if (avgCard) {
        avgCard.querySelector('.stat-value').textContent = fmtNum(inspectedAvg, 2) + ' ' + curr;
        avgCard.querySelector('.stat-sub').textContent = 'across ' + inspectedMonths + ' funded month' + (inspectedMonths === 1 ? '' : 's');
      }
      const peakCard = document.getElementById('dep-stat-peak');
      if (peakCard) {
        if (top10.length > 0) {
          peakCard.querySelector('.stat-value').textContent = fmtNum(top10[0].total_amount, 2) + ' ' + curr;
          peakCard.querySelector('.stat-sub').textContent = top10[0].label + ' (' + top10[0].deposit_count + ' ops)';
        } else {
          peakCard.querySelector('.stat-value').textContent = '0.00 ' + curr;
          peakCard.querySelector('.stat-sub').textContent = 'no deposits in scope';
        }
      }
      const shareCard = document.getElementById('dep-stat-share');
      if (shareCard) {
        const pct = lifetimeTotal > 0 ? (inspectedTotal / lifetimeTotal * 100) : 0;
        shareCard.querySelector('.stat-value').textContent = pct.toFixed(2) + '%';
        shareCard.querySelector('.stat-sub').textContent = 'of ' + fmtNum(lifetimeTotal, 2) + ' ' + curr + ' lifetime';
      }

      const banner = document.getElementById('dep-scope-banner');
      if (banner) {
        banner.innerHTML = (
          'Scope: <b>' + escHtml(yearsLabel) + '</b> · <b>' + escHtml(monthScopeLabel) + '</b> — ' +
          inspectedOps.length + ' deposit' + (inspectedOps.length === 1 ? '' : 's') +
          ' totaling <b>' + fmtNum(inspectedTotal, 2) + ' ' + escHtml(curr) + '</b>'
        );
      }

      // Update Plotly histogram (#chart-deposits)
      const gd = document.getElementById('chart-deposits');
      if (gd && window.Plotly) {
        let xVals = [];
        let yVals = [];
        let customData = [];
        let colors = [];
        let hoverTemplate = '';

        if (depGrouping === 'calendar') {
          for (let m = 1; m <= 12; m++) {
            const mOps = yearOps.filter(function(o) { return o.month === m; });
            const sumM = mOps.reduce(function(s, o) { return s + o.amount; }, 0);
            xVals.push(MONTH_SHORT[m - 1]);
            yVals.push(Number(sumM.toFixed(2)));
            customData.push([m, MONTH_SHORT[m - 1], mOps.length, 'calendar']);
            const isHi = depSelectedMonth === m || (depPinnedYearMonth && Number(depPinnedYearMonth.split('-')[1]) === m);
            const calPal = ['#4f46e5', '#0284c7', '#0d9488', '#059669', '#7c3aed', '#2563eb'];
            colors.push(isHi ? '#db2777' : calPal[(m - 1) % calPal.length]);
          }
          hoverTemplate = '<b>%{x}</b><br>Deposited: <b>%{y:,.2f} ' + curr + '</b><br>Operations: <b>%{customdata[2]}</b><extra></extra>';
        } else {
          const maxYm = allOps.length ? allOps[allOps.length - 1].year_month : '';
          const yrsToPlot = depSelectedYears.size > 0
            ? Array.from(depSelectedYears).sort()
            : (DEPOSITS_DATA.years || []);
          const monthsList = [];
          if (depSelectedYears.size === 0 && allOps.length > 0) {
            const startParts = allOps[0].year_month.split('-').map(Number);
            const endParts = maxYm.split('-').map(Number);
            let cy = startParts[0], cm = startParts[1];
            while (cy < endParts[0] || (cy === endParts[0] && cm <= endParts[1])) {
              monthsList.push([cy, cm]);
              cm++;
              if (cm > 12) { cm = 1; cy++; }
            }
          } else {
            yrsToPlot.forEach(function(y) {
              for (let m = 1; m <= 12; m++) {
                const ym = y + '-' + String(m).padStart(2, '0');
                if (ym <= maxYm || byYm.has(ym)) {
                  monthsList.push([y, m]);
                }
              }
            });
          }
          monthsList.forEach(function(pair) {
            const y = pair[0], m = pair[1];
            const ym = y + '-' + String(m).padStart(2, '0');
            const rec = byYm.get(ym);
            const val = rec ? Number(rec.total_amount.toFixed(2)) : 0;
            const cnt = rec ? rec.deposit_count : 0;
            const lbl = MONTH_SHORT[m - 1] + ' ' + y;
            xVals.push(ym);
            yVals.push(val);
            customData.push([ym, lbl, cnt, m]);
            const isHi = depPinnedYearMonth === ym || (depSelectedMonth !== null && m === depSelectedMonth);
            colors.push(isHi ? '#059669' : '#4f46e5');
          });
          hoverTemplate = '<b>%{customdata[1]}</b> (%{x})<br>Deposited: <b>%{y:,.2f} ' + curr + '</b><br>Operations: <b>%{customdata[2]}</b><extra></extra>';
        }

        const maxBarVal = yVals.length ? Math.max.apply(null, yVals) : 0;
        const yTop = maxBarVal > 0 ? maxBarVal * 1.16 : 100;
        const fixed = !gd.closest('.chart').classList.contains('is-zoom-active');
        const baseYAxis = Object.assign({}, (gd.layout && gd.layout.yaxis) || {});
        delete baseYAxis.autorange;
        baseYAxis.range = [0, yTop];
        baseYAxis.fixedrange = fixed;

        const baseXAxis = Object.assign({}, (gd.layout && gd.layout.xaxis) || {});
        delete baseXAxis.range;
        baseXAxis.autorange = true;
        baseXAxis.type = 'category';
        baseXAxis.tickangle = (depGrouping === 'timeline' && xVals.length > 18) ? -35 : 0;
        baseXAxis.nticks = depGrouping === 'calendar' ? 12 : 14;
        baseXAxis.fixedrange = fixed;

        const nextLayout = Object.assign({}, gd.layout || {}, {
          width: null,
          autosize: true,
          transition: { duration: 0 },
          uirevision: 'dep-' + yearsLabel + '-' + depGrouping,
          xaxis: baseXAxis,
          yaxis: baseYAxis
        });
        gd.__resetView = chartResetSettings(nextLayout);
        gd.__zoomUpdate = window.Plotly.react(
          gd,
          [{
            type: 'bar',
            x: xVals,
            y: yVals,
            marker: { color: colors, line: { width: 0 }, cornerradius: 4 },
            customdata: customData,
            hovertemplate: hoverTemplate
          }],
          nextLayout,
          gd._context
        );
        if (currentThemeIsDark()) applyPlotlyTheme(true, gd.closest('.chart') || gd);
        bindDepositsPlotClick();
      }
    }

    document.querySelectorAll('[data-dep-year]').forEach(function(btn) {
      btn.addEventListener('click', function() {
        const val = btn.getAttribute('data-dep-year');
        if (val === 'all') {
          depSelectedYears.clear();
          depPinnedYearMonth = null;
        } else {
          const yr = Number(val);
          if (depSelectedYears.has(yr)) {
            depSelectedYears.delete(yr);
          } else {
            depSelectedYears.add(yr);
          }
          if (depPinnedYearMonth && depSelectedYears.size > 0) {
            const pYr = Number(depPinnedYearMonth.split('-')[0]);
            if (!depSelectedYears.has(pYr)) depPinnedYearMonth = null;
          }
        }
        renderDepositsState();
      });
    });

    document.querySelectorAll('[data-dep-grouping]').forEach(function(btn) {
      btn.addEventListener('click', function() {
        depGrouping = btn.getAttribute('data-dep-grouping') || 'timeline';
        if (depGrouping === 'calendar' && depPinnedYearMonth) {
          depSelectedMonth = Number(depPinnedYearMonth.split('-')[1]);
          depPinnedYearMonth = null;
        }
        renderDepositsState();
      });
    });

    document.querySelectorAll('[data-dep-month]').forEach(function(btn) {
      btn.addEventListener('click', function() {
        const val = btn.getAttribute('data-dep-month');
        depPinnedYearMonth = null;
        if (val === 'all') {
          depSelectedMonth = null;
        } else {
          const m = Number(val);
          depSelectedMonth = (depSelectedMonth === m) ? null : m;
        }
        renderDepositsState();
      });
    });

    const depResetBtn = document.getElementById('dep-reset-filters');
    if (depResetBtn) {
      depResetBtn.addEventListener('click', function() {
        depSelectedYears.clear();
        depGrouping = 'timeline';
        depSelectedMonth = null;
        depPinnedYearMonth = null;
        renderDepositsState();
      });
    }

    const top10Panel = document.getElementById('deposits-top10-panel');
    if (top10Panel) {
      top10Panel.addEventListener('click', function(e) {
        const row = e.target.closest('tr[data-inspect-ym]');
        if (!row) return;
        const ym = row.getAttribute('data-inspect-ym');
        if (!ym) return;
        depSelectedMonth = null;
        depPinnedYearMonth = (depPinnedYearMonth === ym) ? null : ym;
        renderDepositsState();
      });
    }
    bindDepositsPlotClick();

    // -----------------------------------------------------------------------
    // Polish PIT-38 Interactive Tax Year Controller
    // -----------------------------------------------------------------------
    let pitSelectedYear = (PIT38_DATA && PIT38_DATA.latest_year) ? String(PIT38_DATA.latest_year) : 'all';

    function buildStatCardJs(label, value, sub, tone, metricKey, extraCls, extraHtml) {
      const cls = 'stat stat-big stat-' + (tone || 'neutral') + (extraCls ? (' ' + extraCls) : '');
      const labelHtml = metricKey
        ? (
          '<div class="stat-label-row">' +
          '<span class="stat-label">' + escHtml(label) + '</span>' +
          '<button type="button" class="metric-info-btn" data-metric-key="' + escHtml(metricKey) + '" ' +
          'aria-label="Explain ' + escHtml(label) + '" aria-haspopup="dialog" aria-expanded="false">i</button>' +
          '</div>'
        )
        : '<div class="stat-label">' + escHtml(label) + '</div>';
      const subHtml = sub ? '<div class="stat-sub">' + escHtml(sub) + '</div>' : '';
      return '<div class="' + cls + '">' + labelHtml + '<div class="stat-value">' + escHtml(value) + '</div>' + subHtml + (extraHtml || '') + '</div>';
    }

    function renderPit38State() {
      if (!PIT38_DATA) return;
      document.querySelectorAll('[data-pit-year]').forEach(function(btn) {
        btn.classList.toggle('active', btn.getAttribute('data-pit-year') === pitSelectedYear);
      });

      const summary = (pitSelectedYear !== 'all' && PIT38_DATA.by_year && PIT38_DATA.by_year[pitSelectedYear])
        ? PIT38_DATA.by_year[pitSelectedYear]
        : PIT38_DATA.all_years_summary;
      if (!summary) return;

      const scopeLabel = pitSelectedYear === 'all'
        ? tStr('pit_all_years')
        : (summary.is_ytd ? (pitSelectedYear + ' ' + tStr('pit_ytd_est')) : pitSelectedYear);

      const cardsWrap = document.getElementById('pit38-cards-wrap');
      if (cardsWrap) {
        const secCTax = Number(summary.section_c_tax_pln || 0);
        const secCTaxRnd = Number(summary.section_c_tax_rounded_pln || 0);
        const divDue = Number(summary.dividends_tax_due_pln || 0);
        const divDueRnd = Number(summary.dividends_tax_due_rounded_pln || 0);
        const totTax = Number(summary.total_tax_due_pln || 0);
        const totTaxRnd = Number(summary.total_tax_due_rounded_pln || 0);
        const priorLoss = Number(summary.prior_loss_deducted_pln || 0);
        const exactLbl = tStr('pit_exact');
        let eqSub = tStr('pit_eq_sub') + ' · ' + exactLbl + ': ' + fmtNum(secCTax, 2) + ' PLN';
        if (priorLoss > 0) {
          eqSub += ' · ' + tStr('pit_prior_loss') + ': −' + fmtNum(priorLoss, 2) + ' PLN';
        }
        const denom = Math.max(0, secCTax) + Math.max(0, divDue);
        const eqPct = denom > 0 ? (Math.max(0, secCTax) / denom * 100) : 0;
        const divPct = denom > 0 ? (Math.max(0, divDue) / denom * 100) : 0;
        const ratioBarHtml =
          '<div class="pit38-ratio-wrap">' +
            '<div class="pit38-ratio-track" aria-hidden="true">' +
              (eqPct > 0 ? ('<span class="pit38-ratio-seg is-eq" style="width:' + eqPct.toFixed(2) + '%;"></span>') : '') +
              (divPct > 0 ? ('<span class="pit38-ratio-seg is-div" style="width:' + divPct.toFixed(2) + '%;"></span>') : '') +
            '</div>' +
            '<div class="pit38-ratio-legend">' +
              '<span><i class="pit38-dot is-eq"></i>' + escHtml(tStr('pit_19')) + ': <b>' + eqPct.toFixed(1) + '%</b></span>' +
              '<span><i class="pit38-dot is-div"></i>' + escHtml(tStr('pit_div')) + ': <b>' + divPct.toFixed(1) + '%</b></span>' +
            '</div>' +
          '</div>';

        cardsWrap.innerHTML = (
          '<div class="pit38-statement-grid">' +
            '<div class="pit38-hero-grid">' +
              buildStatCardJs(
                tStr('pit_total') + ' (' + scopeLabel + ')',
                totTaxRnd.toLocaleString('en-US') + ' PLN',
                exactLbl + ': ' + fmtNum(totTax, 2) + ' PLN',
                totTaxRnd > 0 ? 'neg' : 'pos',
                'pit38_total_tax',
                'pit38-total-card',
                ratioBarHtml
              ) +
            '</div>' +
            '<div class="pit38-split-grid">' +
              buildStatCardJs(
                tStr('pit_19'),
                secCTaxRnd.toLocaleString('en-US') + ' PLN',
                eqSub,
                secCTaxRnd > 0 ? 'neg' : 'pos',
                null,
                'pit38-split-card pit38-split-left'
              ) +
              buildStatCardJs(
                tStr('pit_div'),
                divDueRnd.toLocaleString('en-US') + ' PLN',
                tStr('pit_div_sub') + ' · ' + exactLbl + ': ' + fmtNum(divDue, 2) + ' PLN',
                divDueRnd > 0 ? 'neg' : 'pos',
                null,
                'pit38-split-card pit38-split-right'
              ) +
            '</div>' +
          '</div>'
        );
        preparePanelReveals(cardsWrap, false);
      }
    }

    document.querySelectorAll('[data-pit-year]').forEach(function(btn) {
      btn.addEventListener('click', function() {
        pitSelectedYear = btn.getAttribute('data-pit-year') || 'all';
        renderPit38State();
        const guidePage = document.getElementById('indicator-guide');
        if (guideKey && guidePage && !guidePage.hidden) renderGuide(guideRecord(guideKey));
      });
    });

    // Compact Circular Navigation Tab Hover Previews
    (function initNavHoverPreview() {
      const previewEl = document.getElementById('nav-hover-preview');
      if (!previewEl || !NAV_PREVIEWS) return;
      let hideTimer = null;
      let lastShownAt = 0;

      function hidePreview() {
        if (hideTimer) { clearTimeout(hideTimer); hideTimer = null; }
        previewEl.hidden = true;
        previewEl.setAttribute('aria-hidden', 'true');
      }

      function showPreview(btn) {
        if (document.body.classList.contains('hub-mode')) { hidePreview(); return; }
        if (hideTimer) { clearTimeout(hideTimer); hideTimer = null; }
        lastShownAt = Date.now();
        const key = btn.getAttribute('data-target');
        const info = key && NAV_PREVIEWS[key];
        if (!info) { hidePreview(); return; }
        const accent = info.accent || '#4f46e5';
        const bg = info.bg || '#eef2ff';
        previewEl.style.setProperty('--nhp-accent', accent);
        previewEl.style.setProperty('--nhp-bg', bg);
        const iconNode = btn.querySelector('.nav-icon');
        const iconHtml = iconNode ? ('<span class="nhp-icon">' + iconNode.outerHTML + '</span>') : '';
        previewEl.innerHTML =
          iconHtml +
          '<span class="nhp-stat">' + escHtml(info.stat || '') + '</span>' +
          '<span class="nhp-hint">' + escHtml(info.hint || '') + '</span>';
        previewEl.hidden = false;
        previewEl.setAttribute('aria-hidden', 'false');

        const btnRect = btn.getBoundingClientRect();
        const size = previewEl.offsetWidth || 112;
        const left = Math.max(12, Math.min(window.innerWidth - size - 12, btnRect.left + btnRect.width / 2 - size / 2));
        const top = Math.min(window.innerHeight - size - 12, btnRect.bottom + 10);
        previewEl.style.left = left.toFixed(0) + 'px';
        previewEl.style.top = Math.max(8, top).toFixed(0) + 'px';
      }

      document.querySelectorAll('.nav-cloud[data-target]').forEach(function(btn) {
        btn.addEventListener('mouseenter', function() { showPreview(btn); });
        btn.addEventListener('focus', function() { showPreview(btn); });
        btn.addEventListener('mouseleave', function() {
          hideTimer = setTimeout(hidePreview, 80);
        });
        btn.addEventListener('blur', hidePreview);
        btn.addEventListener('click', hidePreview);
      });
      window.addEventListener('scroll', function() {
        if (Date.now() - lastShownAt > 120) hidePreview();
      }, { passive: true });
      document.addEventListener('keydown', function(e) { if (e.key === 'Escape') hidePreview(); });
    })();

    // Earnings & Revisions Radar (inside Holdings tab; auto-loaded on startup)
    (function initHoldingsRadar() {
      function renderRadar(radarObj) {
        const srcWrap = document.getElementById('radar-source-pills');
        const kpiWrap = document.getElementById('radar-kpi-row');
        const tblWrap = document.getElementById('radar-table-wrap');
        if (!tblWrap) return;

        const r = radarObj || { mode: 'live', holdings: [], summary: {} };
        const holdings = Array.isArray(r.holdings) ? r.holdings : [];
        const sum = r.summary || {};
        const isPl = REPORT_LANG === 'pl';

        if (srcWrap) {
          if (r.mode === 'demo') {
            srcWrap.innerHTML = '<span class="radar-src-pill is-demo">' + (isPl ? 'Dane demo' : 'Synthetic Demo Radar') + '</span>';
          } else {
            srcWrap.innerHTML =
              '<span class="radar-src-pill">Yahoo Finance</span>' +
              (r.finnhub_configured
                ? '<span class="radar-src-pill is-fh">Finnhub</span>'
                : '');
          }
        }

        if (kpiWrap) {
          const wUp = sum.weighted_target_upside_pct;
          const upTone = wUp == null ? 'neutral' : (wUp >= 0 ? 'pos' : 'neg');
          const upVal = wUp == null ? '—' : ((wUp >= 0 ? '+' : '') + Number(wUp).toFixed(1) + '%');
          const covW = Number(sum.covered_weight_pct || 0).toFixed(1);

          const u30 = Number(sum.eps_revisions_30d_up || 0);
          const d30 = Number(sum.eps_revisions_30d_down || 0);
          const revTone = (u30 === 0 && d30 === 0) ? 'neutral' : (u30 >= d30 ? 'pos' : 'neg');
          const revVal = '+' + u30 + ' / −' + d30;

          const nxt = sum.next_earnings;
          const nxtVal = nxt && nxt.symbol ? (nxt.symbol + ' · ' + nxt.date) : (isPl ? 'Brak nadchodzących dat' : 'No upcoming dates');

          kpiWrap.innerHTML =
            buildStatCardJs(isPl ? 'Potencjał ceny' : 'Target upside', upVal, covW + (isPl ? '% pokrycia' : '% covered'), upTone, null, '') +
            buildStatCardJs(isPl ? 'Rewizje EPS (30d)' : '30d EPS revisions', revVal, isPl ? 'w górę / w dół' : 'up / down', revTone, null, '') +
            buildStatCardJs(isPl ? 'Najbliższe wyniki' : 'Next earnings', nxtVal, '', 'neutral', null, '');
        }

        if (!holdings.length) {
          tblWrap.innerHTML = '<p class="muted" style="padding: 12px 4px;">' + (isPl ? 'Brak otwartych pozycji akcyjnych dla radaru.' : 'No active equity holdings available for radar coverage.') + '</p>';
          return;
        }

        function consClass(label) {
          const low = String(label || '').toLowerCase();
          if (low.includes('buy')) return 'radar-cons-buy';
          if (low.includes('hold')) return 'radar-cons-hold';
          if (low.includes('sell') || low.includes('under')) return 'radar-cons-sell';
          return 'radar-cons-neutral';
        }

        function buildRangeBar(cur, low, mean, high) {
          if (cur == null || mean == null || low == null || high == null || high <= low) return '';
          const minB = Math.min(low, cur);
          const maxB = Math.max(high, cur);
          const span = Math.max(0.0001, maxB - minB);
          const pLow = ((low - minB) / span) * 100;
          const pHigh = ((high - minB) / span) * 100;
          const pCur = ((cur - minB) / span) * 100;
          const pMean = ((mean - minB) / span) * 100;
          return (
            '<div class="radar-range-bar" title="Low: ' + fmtNum(low, 2) + ' · Current: ' + fmtNum(cur, 2) + ' · Mean: ' + fmtNum(mean, 2) + ' · High: ' + fmtNum(high, 2) + '">' +
              '<div class="radar-range-fill" style="left:' + pLow.toFixed(1) + '%;width:' + Math.max(4, pHigh - pLow).toFixed(1) + '%;"></div>' +
              '<div class="radar-range-mean" style="left:' + pMean.toFixed(1) + '%;"></div>' +
              '<div class="radar-range-cur" style="left:' + pCur.toFixed(1) + '%;"></div>' +
            '</div>' +
            '<div class="radar-range-bounds"><span>L ' + fmtNum(low, 1) + '</span><span>H ' + fmtNum(high, 1) + '</span></div>'
          );
        }

        const rowsHtml = holdings.map(function(h) {
          const curPx = h.current_price;
          const tMean = h.target_mean;
          const upside = h.target_upside_pct;
          let targetCell = '<span class="muted">' + (isPl ? 'Brak celu' : 'No analyst target') + '</span>';
          if (tMean != null) {
            const upCls = upside == null ? 'is-flat' : (upside > 0 ? 'is-pos' : (upside < 0 ? 'is-neg' : 'is-flat'));
            const upTxt = upside == null ? '' : ('<span class="radar-upside-pill ' + upCls + '">' + (upside >= 0 ? '+' : '') + Number(upside).toFixed(1) + '%</span>');
            targetCell =
              '<div class="radar-target-wrap">' +
                '<div class="radar-target-nums"><span>' + (curPx != null ? fmtNum(curPx, 2) : '—') + ' → <strong>' + fmtNum(tMean, 2) + '</strong></span>' + upTxt + '</div>' +
                buildRangeBar(curPx, h.target_low, tMean, h.target_high) +
              '</div>';
          } else if (curPx != null) {
            targetCell = '<span class="muted">' + fmtNum(curPx, 2) + ' · ' + (isPl ? 'Brak celu' : 'No target') + '</span>';
          }

          const cnt = Number(h.analyst_count || 0);
          const consText = (h.consensus || (isPl ? 'Brak oceny' : 'No rating')) + (cnt > 0 ? (' (' + cnt + ')') : '');
          const consCell = '<span class="radar-cons-pill ' + consClass(h.consensus) + '">' + escHtml(consText) + '</span>';

          let revCell = '<span class="muted">—</span>';
          if (h.eps_rev_up_30d != null || h.eps_rev_down_30d != null) {
            const trend90 = h.eps_trend_change_90d_pct;
            const trendTxt = trend90 != null
              ? '<div class="radar-rev-trend">90d EPS: <strong>' + (trend90 >= 0 ? '+' : '') + Number(trend90).toFixed(1) + '%</strong></div>'
              : '';
            revCell =
              '<div class="radar-rev-pair">' +
                '<span class="radar-rev-up">+' + Number(h.eps_rev_up_30d || 0) + '</span>' +
                '<span class="radar-rev-dn">−' + Number(h.eps_rev_down_30d || 0) + '</span>' +
              '</div>' + trendTxt;
          }

          const lastE = Array.isArray(h.last_earnings) && h.last_earnings.length ? h.last_earnings[0] : null;
          let earnParts = [];
          if (h.next_earnings_date) earnParts.push('<div><strong>' + escHtml(h.next_earnings_date) + '</strong></div>');
          if (lastE && lastE.surprise_pct != null) {
            const sPct = Number(lastE.surprise_pct);
            const sCls = sPct >= 0 ? 'is-pos' : 'is-neg';
            const sLbl = (sPct >= 0 ? 'Beat +' : 'Miss ') + sPct.toFixed(1) + '%';
            earnParts.push('<span class="radar-upside-pill ' + sCls + '" style="margin-top:3px;display:inline-block;">' + escHtml(sLbl) + '</span>');
          }
          const earnCell = earnParts.length ? earnParts.join('') : '<span class="muted">—</span>';

          const act = Array.isArray(h.recent_actions) && h.recent_actions.length ? h.recent_actions[0] : null;
          let actCell = '<span class="muted">—</span>';
          if (act && act.firm) {
            const ptPart = act.price_target != null ? (' · PT ' + fmtNum(act.price_target, 1)) : '';
            const gradePart = act.to_grade ? (' · ' + act.to_grade) : '';
            const ptAct = act.pt_action ? (' (' + act.pt_action + ')') : '';
            actCell =
              '<div class="radar-action-text"><strong>' + escHtml(act.firm) + '</strong>' + escHtml(gradePart + ptPart + ptAct) + '</div>' +
              (act.date ? '<div class="radar-action-date">' + escHtml(act.date) + '</div>' : '');
          }

          return (
            '<tr>' +
              '<td><div class="radar-sym-cell"><span class="radar-sym-main">' + escHtml(h.symbol || '') + '</span><span class="radar-sym-sub">' + escHtml(h.currency || '') + '</span></div></td>' +
              '<td>' + targetCell + '</td>' +
              '<td>' + consCell + '</td>' +
              '<td>' + revCell + '</td>' +
              '<td>' + earnCell + '</td>' +
              '<td>' + actCell + '</td>' +
            '</tr>'
          );
        }).join('');

        tblWrap.innerHTML =
          '<table class="data" id="radar-table">' +
            '<thead><tr>' +
              '<th>' + (isPl ? 'Spółka' : 'Holding') + '</th>' +
              '<th>' + (isPl ? 'Cena → Średni cel' : 'Price → Mean Target') + '</th>' +
              '<th>' + (isPl ? 'Konsensus' : 'Consensus') + '</th>' +
              '<th>' + (isPl ? 'Rewizje EPS (30d)' : 'EPS Revisions (30d)') + '</th>' +
              '<th>' + (isPl ? 'Wyniki / Zaskoczenie' : 'Next Earnings / Last Surprise') + '</th>' +
              '<th>' + (isPl ? 'Ostatnia rekomendacja' : 'Latest Analyst Action') + '</th>' +
            '</tr></thead>' +
            '<tbody>' + rowsHtml + '</tbody>' +
          '</table>';
      }

      renderRadar(AI_RADAR);
    })();

    // Portfolio AI Insights: Streamlined Financial Advisor Chat Studio (Model selector only)
    (function initAiChatStudio() {
      const modelSel = document.getElementById('ai-model-select');
      const startersWrap = document.getElementById('ai-starter-prompts');
      const chatForm = document.getElementById('ai-chat-form');
      const chatInput = document.getElementById('ai-chat-input');
      const chatSendBtn = document.getElementById('ai-chat-send-btn');
      const chatThread = document.getElementById('ai-chat-thread');
      if (!chatThread) return;

      const LANG = REPORT_LANG === 'pl' ? 'pl' : 'en';
      const STARTER_PROMPTS = {
        en: [
          {
            title: 'Portfolio summary from latest news',
            prompt: 'Create a full summary of my portfolio based on my current holdings, performance, risk metrics, and the latest available news & analyst forecasts.'
          },
          {
            title: 'Company news & analyst briefing',
            prompt: 'Give me a structured briefing of the latest company news, earnings surprises, and recent analyst upgrades or downgrades across my open holdings.'
          },
          {
            title: 'Strengths, weaknesses & bold ideas',
            prompt: 'Be direct as a financial advisor: what are the strongest and weakest parts of my current strategy, where are my biggest blind spots, and what 3 concrete changes should I consider?'
          },
          {
            title: 'EPS revisions & price targets',
            prompt: 'Which holdings in my portfolio have the strongest and weakest 30-day EPS revisions, 90-day EPS trends, and analyst price target upside?'
          },
          {
            title: 'Concentration & downside risk audit',
            prompt: 'Audit my concentration across top positions and sectors alongside my historical drawdown and volatility — where am I most vulnerable in a market correction?'
          },
          {
            title: 'Upcoming earnings watchlist',
            prompt: 'Which companies in my portfolio report earnings next, how did they perform on recent surprises, and what risks should I watch before each release?'
          }
        ],
        pl: [
          {
            title: 'Podsumowanie portfela na podstawie newsów',
            prompt: 'Stwórz kompleksowe podsumowanie mojego portfela na podstawie obecnych pozycji, wyników, ryzyka oraz dostępnych newsów i prognoz analityków.'
          },
          {
            title: 'Przegląd newsów ze spółek w portfelu',
            prompt: 'Zrób konkretny, uporządkowany przegląd najnowszych newsów, zaskoczeń wynikowych oraz zmian rekomendacji analityków dla spółek z mojego portfela.'
          },
          {
            title: 'Mocne i słabe strony + pomysły zmian',
            prompt: 'Oceń mój portfel bezpośrednio jak doradca finansowy: jakie są największe mocne i słabe strony obecnej strategii, główne ryzyka oraz 3 konkretne zmiany warte rozważenia?'
          },
          {
            title: 'Rewizje EPS i ceny docelowe analityków',
            prompt: 'Które spółki w moim portfelu mają najlepsze, a które najsłabsze 30-dniowe rewizje prognoz EPS, 90-dniowy trend zysków i potencjał względem cen docelowych?'
          },
          {
            title: 'Audyt ryzyka koncentracji i obsunięć',
            prompt: 'Przeanalizuj moje ryzyko koncentracji w największych spółkach i sektorach na tle historycznego obsunięcia kapitału — gdzie portfel jest najbardziej wrażliwy na korektę?'
          },
          {
            title: 'Kalendarz wyników i lista obserwacyjna',
            prompt: 'Które spółki z mojego portfela publikują wyniki najszybciej, jak wypadły w ostatnich zaskoczeniach wynikowych i na jakie ryzyka zwrócić uwagę przed raportami?'
          }
        ]
      };

      const ADVISOR_AVATAR_SVG =
        '<div class="ai-advisor-avatar" aria-hidden="true">' +
          '<svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">' +
            '<circle cx="12" cy="8" r="4"/>' +
            '<path d="M5 20a7 7 0 0 1 14 0"/>' +
          '</svg>' +
        '</div>';

      const WRITER_AVATAR_SVG =
        '<svg class="ai-writer-figure" viewBox="0 0 48 48" fill="none" aria-hidden="true">' +
          '<rect x="2" y="2" width="44" height="44" rx="14" fill="#eef2ff" stroke="#c7d2fe" stroke-width="1.5"/>' +
          '<rect x="25" y="24" width="14" height="16" rx="2.5" fill="#ffffff" stroke="#6366f1" stroke-width="1.5"/>' +
          '<line class="ai-writer-line" x1="28" y1="29" x2="36" y2="29" stroke="#94a3b8" stroke-width="1.4" stroke-linecap="round"/>' +
          '<line class="ai-writer-line" x1="28" y1="33" x2="35" y2="33" stroke="#6366f1" stroke-width="1.4" stroke-linecap="round"/>' +
          '<line class="ai-writer-line" x1="28" y1="37" x2="33" y2="37" stroke="#94a3b8" stroke-width="1.4" stroke-linecap="round"/>' +
          '<g class="ai-writer-head">' +
            '<circle cx="17" cy="15" r="5.2" fill="#4f46e5"/>' +
            '<circle cx="15.4" cy="14.5" r="0.8" fill="#ffffff"/>' +
            '<circle cx="18.6" cy="14.5" r="0.8" fill="#ffffff"/>' +
            '<path d="M15.2 17.2 Q17 18.6 18.8 17.2" stroke="#ffffff" stroke-width="1.2" stroke-linecap="round" fill="none"/>' +
          '</g>' +
          '<path d="M9.5 39 C9.5 28.5 12.2 23.5 17 23.5 C21.8 23.5 23.8 27.5 24 39" fill="#6366f1"/>' +
          '<g class="ai-writer-arm">' +
            '<path d="M20.5 27.5 L29.5 32.5" stroke="#4338ca" stroke-width="3" stroke-linecap="round"/>' +
            '<path d="M29.2 32.3 L34.2 30.2" stroke="#db2777" stroke-width="2.2" stroke-linecap="round"/>' +
            '<circle cx="34.6" cy="30" r="1.1" fill="#0f172a"/>' +
          '</g>' +
        '</svg>';

      const agyAvailable = Boolean(AI_STATUS && AI_STATUS.agy_available);
      const activeProvider = agyAvailable ? 'agy' : ((AI_STATUS && AI_STATUS.provider) || 'gemini_api');
      let aiBusy = false;
      let lastRequestAt = 0;
      const COOLDOWN_MS = 3000;
      const aiChatHistory = [];

      function hasDesktopAiBridge() {
        return Boolean(window.pywebview && window.pywebview.api && window.pywebview.api.ask_ai_question);
      }

      function renderStarterPrompts() {
        if (!startersWrap) return;
        const cards = STARTER_PROMPTS[LANG] || STARTER_PROMPTS.en;
        startersWrap.innerHTML = cards.map(function(item, idx) {
          return (
            '<button type="button" class="ai-starter-card" data-starter-idx="' + idx + '">' +
              '<span class="ai-starter-dot" aria-hidden="true"></span>' +
              '<span class="ai-starter-title">' + escHtml(item.title) + '</span>' +
            '</button>'
          );
        }).join('');
        startersWrap.querySelectorAll('[data-starter-idx]').forEach(function(btn) {
          btn.addEventListener('click', function() {
            const i = Number(btn.getAttribute('data-starter-idx'));
            const chosen = cards[i];
            if (!chosen) return;
            sendAiQuestion(chosen.prompt);
          });
        });
        if (chatInput) {
          chatInput.placeholder = LANG === 'pl' ? 'Zapytaj o swój portfel…' : 'Ask about your portfolio…';
        }
        if (chatSendBtn && !aiBusy) {
          chatSendBtn.textContent = LANG === 'pl' ? 'Wyślij' : 'Send';
        }
      }

      function renderEmptyGreeting() {
        if (!chatThread) return;
        const title = LANG === 'pl'
          ? 'Wybierz pytanie powyżej lub napisz własne'
          : 'Pick a prompt above or ask anything below';
        chatThread.innerHTML = '<div class="ai-chat-empty"><strong>' + escHtml(title) + '</strong></div>';
      }

      function sectionToneForHeading(titleText) {
        const s = String(titleText || '').toLowerCase();
        if (/(strength|mocn|plus|atut|zalet|upside|winner)/.test(s)) return 'pos';
        if (/(weak|risk|vulnerab|blind|drawdown|słab|ryzyk|zagroż|obsuni|wad|uwag)/.test(s)) return 'risk';
        if (/(idea|change|action|rebalan|suggest|recommend|pomysł|zmian|korek|rekomend|rozważ|plan|krok)/.test(s)) return 'idea';
        if (/(news|earning|analyst|target|revision|headline|wiadomoś|wynik|rewizj|celow|kalendarz|raport)/.test(s)) return 'news';
        return 'main';
      }

      function renderChatMarkdown(rawText) {
        const lines = String(rawText || '').replace(/\\r\\n/g, '\\n').split('\\n');
        let html = '';
        let inList = false;
        let inSection = false;
        function inlineFmt(s) {
          var placeholders = [];
          function stash(htmlFrag) {
            var idx = placeholders.length;
            placeholders.push(htmlFrag);
            return '@@MATH_' + idx + '_@@';
          }
          var txt = String(s || '');
          // Preserve explicit display/inline TeX delimiters before markdown formatting
          txt = txt.replace(/\\$\\$([\\s\\S]+?)\\$\\$/g, function(_m, inner) {
            return stash('\\\\[' + escHtml(inner.trim()) + '\\\\]');
          });
          txt = txt.replace(/\\\\\\[([\\s\\S]+?)\\\\\\]/g, function(_m, inner) {
            return stash('\\\\[' + escHtml(inner.trim()) + '\\\\]');
          });
          txt = txt.replace(/\\\\\\(([\\s\\S]+?)\\\\\\)/g, function(_m, inner) {
            return stash('\\\\(' + escHtml(inner.trim()) + '\\\\)');
          });
          // Smart $...$ detection: only treat as math when it contains math syntax, never currency like $100
          txt = txt.replace(/\\$([^$\\s][^$]*?)\\$/g, function(m, inner) {
            if (/[\\\\_^=<>]|\\b(?:frac|sqrt|sum|prod|alpha|beta|sigma|mu|bar|mathrm|text|times|cdot|le|ge)\\b/.test(inner)) {
              return stash('\\\\(' + escHtml(inner.trim()) + '\\\\)');
            }
            return m;
          });
          var out = escHtml(txt)
            .replace(/`([^`]+)`/g, '<code>$1</code>')
            .replace(/\\*\\*([^*]+)\\*\\*/g, '<strong>$1</strong>')
            .replace(/(^|[^*])\\*([^*\\n]+)\\*(?!\\*)/g, '$1<em>$2</em>');
          return out.replace(/@@MATH_(\\d+)_@@/g, function(_m, i) {
            return placeholders[Number(i)] || '';
          });
        }
        lines.forEach(function(rawLine) {
          const line = rawLine.trim();
          if (!line) {
            if (inList) { html += '</ul>'; inList = false; }
            return;
          }
          const headingMatch = line.match(/^#{1,4}\\s+(.*)$/);
          if (headingMatch) {
            if (inList) { html += '</ul>'; inList = false; }
            if (inSection) { html += '</div>'; }
            const tone = sectionToneForHeading(headingMatch[1]);
            html += '<div class="ai-sec-block ai-sec-' + tone + '"><h3>' + inlineFmt(headingMatch[1]) + '</h3>';
            inSection = true;
            return;
          }
          const bulletMatch = line.match(/^(?:[-*•]|\\d+\\.)\\s+(.*)$/);
          if (bulletMatch) {
            if (!inList) { html += '<ul>'; inList = true; }
            html += '<li>' + inlineFmt(bulletMatch[1]) + '</li>';
          } else {
            if (inList) { html += '</ul>'; inList = false; }
            html += '<p>' + inlineFmt(line) + '</p>';
          }
        });
        if (inList) html += '</ul>';
        if (inSection) html += '</div>';
        return html || '<p></p>';
      }

      function clearEmptyGreeting() {
        const empty = chatThread.querySelector('.ai-chat-empty');
        if (empty) empty.remove();
      }

      function appendChatMessage(role, text, modelUsed, shouldScroll) {
        if (!chatThread) return;
        clearEmptyGreeting();
        const row = document.createElement('div');
        row.className = 'ai-chat-row' + (role === 'user' ? ' is-user-row' : '');
        if (role === 'assistant') {
          const tag = modelUsed ? ('<div class="ai-chat-model-tag">Model: ' + escHtml(modelUsed) + '</div>') : '';
          row.innerHTML = ADVISOR_AVATAR_SVG + '<div class="ai-chat-msg is-assistant">' + renderChatMarkdown(text) + tag + '</div>';
          chatThread.appendChild(row);
          const msgBubble = row.querySelector('.ai-chat-msg');
          if (msgBubble && /[\\\\\\[\\(]/.test(msgBubble.textContent || '')) {
            typesetMath([msgBubble]);
          }
        } else if (role === 'error') {
          row.innerHTML = ADVISOR_AVATAR_SVG + '<div class="ai-chat-msg is-error">' + escHtml(text) + '</div>';
          chatThread.appendChild(row);
        } else {
          row.innerHTML = '<div class="ai-chat-msg is-user">' + escHtml(text) + '</div>';
          chatThread.appendChild(row);
        }
        if (shouldScroll !== false) {
          row.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        }
      }

      function showTypingIndicator(model) {
        clearEmptyGreeting();
        const existing = document.getElementById('ai-typing-row');
        if (existing) existing.remove();
        const isPl = LANG === 'pl';
        const row = document.createElement('div');
        row.id = 'ai-typing-row';
        row.className = 'ai-chat-row';
        row.innerHTML =
          '<div class="ai-typing-bubble" role="status" aria-live="polite">' +
            WRITER_AVATAR_SVG +
            '<div class="ai-typing-copy">' +
              '<div class="ai-typing-title">' +
                '<span>' + escHtml(isPl ? 'Doradca pisze odpowiedź' : 'Advisor is writing a response') + '</span>' +
                '<span class="ai-typing-dots"><span></span><span></span><span></span></span>' +
              '</div>' +
              '<div class="ai-typing-sub">' + escHtml((isPl ? 'Analiza portfela i sieci · ' : 'Analyzing portfolio & web · ') + model) + '</div>' +
            '</div>' +
          '</div>';
        chatThread.appendChild(row);
        row.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      }

      function removeTypingIndicator() {
        const el = document.getElementById('ai-typing-row');
        if (el) el.remove();
      }

      function setBusyState(busyFlag) {
        aiBusy = Boolean(busyFlag);
        if (chatSendBtn) {
          chatSendBtn.disabled = aiBusy;
          chatSendBtn.textContent = aiBusy ? (LANG === 'pl' ? 'Pisze…' : 'Writing…') : (LANG === 'pl' ? 'Wyślij' : 'Send');
        }
        if (startersWrap) {
          startersWrap.querySelectorAll('button').forEach(function(b) { b.disabled = aiBusy; });
        }
      }

      async function sendAiQuestion(questionText) {
        const q = (questionText || '').trim();
        if (!q || aiBusy) return;
        const now = Date.now();
        if (now - lastRequestAt < COOLDOWN_MS) {
          const waitSec = Math.ceil((COOLDOWN_MS - (now - lastRequestAt)) / 1000);
          appendChatMessage('error', (LANG === 'pl' ? 'Odczekaj ' : 'Please wait ') + waitSec + 's.');
          return;
        }
        const model = (modelSel && modelSel.value) || (activeProvider === 'agy' ? 'gemini-4-neon-xhigh' : 'gemini-4-hydrogen');
        if (!hasDesktopAiBridge()) {
          appendChatMessage(
            'error',
            LANG === 'pl'
              ? 'Czat AI na żywo wymaga uruchomienia aplikacji Desktop (Antigravity CLI).'
              : 'Live AI chat requires running the Desktop app (Antigravity CLI).'
          );
          return;
        }
        appendChatMessage('user', q);
        if (chatInput) chatInput.value = '';
        setBusyState(true);
        showTypingIndicator(model);
        lastRequestAt = Date.now();
        try {
          const res = await window.pywebview.api.ask_ai_question(q, model, aiChatHistory.slice(-4), CURRENCY, LANG, activeProvider);
          if (!res || !res.ok) throw new Error((res && res.error) || 'Question failed.');
          const answer = res.answer || '';
          const usedModel = res.model || model;
          removeTypingIndicator();
          aiChatHistory.push({ role: 'user', text: q });
          aiChatHistory.push({ role: 'assistant', text: answer });
          appendChatMessage('assistant', answer, usedModel);
        } catch (err) {
          removeTypingIndicator();
          appendChatMessage('error', err && err.message ? err.message : String(err));
        } finally {
          lastRequestAt = Date.now();
          setBusyState(false);
        }
      }

      if (modelSel) {
        modelSel.addEventListener('change', async function() {
          const curM = modelSel.value || '';
          if (window.pywebview && window.pywebview.api && window.pywebview.api.save_ai_config) {
            await window.pywebview.api.save_ai_config(
              null,
              activeProvider === 'gemini_api' ? curM : '',
              null,
              activeProvider,
              activeProvider === 'agy' ? curM : ''
            );
          }
        });
      }

      if (chatForm) {
        chatForm.addEventListener('submit', function(e) {
          e.preventDefault();
          sendAiQuestion(chatInput ? chatInput.value : '');
        });
      }

      renderStarterPrompts();
      if (Array.isArray(AI_INITIAL_CHAT) && AI_INITIAL_CHAT.length) {
        AI_INITIAL_CHAT.forEach(function(msg) {
          appendChatMessage(msg.role || 'assistant', msg.text || '', msg.model || '', false);
          if (msg.role === 'user' || msg.role === 'assistant') {
            aiChatHistory.push({ role: msg.role, text: msg.text || '' });
          }
        });
      } else {
        renderEmptyGreeting();
      }
    })();

__QUAL_SCRIPT__
__DCF_SCRIPT__
__COMPANY_ANALYSIS_SCRIPT__
__EDITORIAL_SCRIPT__

    // Benchmark quick-toggle buttons & ROI / TWR mode switcher
    document.querySelectorAll('[data-bench-trace]').forEach(bindBenchmarkToggleButton);
    document.querySelectorAll('[data-bench-mode]').forEach(function(btn) {
      btn.addEventListener('click', function() {
        const mode = btn.getAttribute('data-bench-mode');
        if (mode && mode !== activeBenchmarkMode) switchBenchmarkMode(mode);
      });
    });

    // Custom benchmark add controls
    const exportBtn = document.getElementById('export-bench-csv');
    if (exportBtn) exportBtn.addEventListener('click', function() {
      const gd = document.getElementById('chart-benchmark');
      const metricCol = activeBenchmarkMode === 'twr' ? 'TWR (%)' : 'ROI (%)';
      const rows = [['Date', 'Instrument', metricCol]];
      (gd.data || []).filter(t => t.visible !== false && t.visible !== 'legendonly').forEach(t => {
        Array.from(t.x).forEach((x, i) => rows.push([x, t.name, t.y[i]]));
      });
      const csv = '\\ufeff' + rows.map(row => row.map(v => '"' + String(v).replace(/"/g, '""') + '"').join(';')).join('\\r\\n');
      const url = URL.createObjectURL(new Blob([csv], {type: 'text/csv;charset=utf-8;'}));
      const suffix = activeBenchmarkMode === 'twr' ? 'twr-' : '';
      const a = document.createElement('a'); a.href = url; a.download = 'comparison-' + suffix + CURRENCY + '.csv'; a.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
    const customInput = document.getElementById('custom-bench-input');
    const customAddBtn = document.getElementById('custom-bench-add-btn');
    const presetSelect = document.getElementById('preset-bench-select');
    if (customAddBtn && customInput) {
      customAddBtn.addEventListener('click', function() {
        addCustomInstrumentToChart(customInput.value);
      });
      customInput.addEventListener('keydown', function(e) {
        if (e.key === 'Enter') {
          e.preventDefault();
          addCustomInstrumentToChart(customInput.value);
        }
      });
    }
    if (presetSelect) {
      presetSelect.addEventListener('change', function() {
        const val = presetSelect.value;
        if (val) {
          addCustomInstrumentToChart(val);
          presetSelect.value = '';
        }
      });
    }
    document.querySelectorAll('[data-quick-bench]').forEach(function(chip) {
      chip.addEventListener('click', async function() {
        const sym = chip.getAttribute('data-quick-bench');
        if (!sym) return;
        chip.classList.add('added');
        await addCustomInstrumentToChart(sym);
      });
    });

    // Recalculation requires the desktop bridge; standalone HTML is a snapshot.
    document.querySelectorAll('[data-switch-currency]').forEach(function(btn) {
      btn.addEventListener('click', async function(e) {
        e.preventDefault();
        if (IS_DEMO) { e.preventDefault(); return; }
        const targetCurr = (btn.getAttribute('data-switch-currency') || '').toLowerCase();
        if (!targetCurr || targetCurr === CURRENCY) return;
        if (window.pywebview && window.pywebview.api && window.pywebview.api.switch_currency) {
          e.preventDefault();
          btn.textContent = '…';
          const res = await window.pywebview.api.switch_currency(targetCurr);
          if (res && res.ok) {
            window.location.reload();
          }
          return;
        }
      });
    });

    // Live toggle button (Green when ON, Red when OFF, independent of market hours)
    const badge = document.getElementById('live-market-badge');
    if (badge) {
      badge.addEventListener('click', function() {
        liveEnabled = !liveEnabled;
        setLiveButtonState();
        if (liveEnabled) tick();
      });
    }

    setLiveButtonState();
    setTimeout(function() { tick(); }, 300);
    setInterval(function() { tick(); }, POLL_INTERVAL_MS);
    document.addEventListener('visibilitychange', function() { if (!document.hidden) tick(); });
    window.addEventListener('pywebviewready', function() { setLiveButtonState(); tick(); });
  });
})();
</script>
"""


def render_html_report(data: ReportData, *, language: str = "en", theme: str = "light") -> str:
    lang = normalize_language(language)
    theme_val = normalize_theme(theme)
    t = lambda k: html_lib.escape(tr(lang, k))  # noqa: E731
    now_ts = _now_warsaw()
    tz_abbr = now_ts.tzname() or "CET"
    generated = f"{now_ts.strftime('%Y-%m-%d %H:%M:%S')} {tz_abbr}"
    as_of_with_time = f"{data.measures.as_of} ({now_ts.strftime('%H:%M:%S')} {tz_abbr})"

    benchmark_fig = build_return_comparison_figure(data.nav, data.benchmarks, data.currency)
    benchmark_twr_fig = build_twr_comparison_figure(
        data.nav, data.twr_returns, _ensure_benchmark_levels(data), data.currency
    )
    benchmark_modes = _benchmark_modes_payload(data, benchmark_fig, benchmark_twr_fig, lang=lang)

    # Default benchmark toggle buttons (matching trace order in benchmark_fig: 0 is portfolio, 1..N are benchmarks)
    bench_keys = list(data.benchmarks.keys())
    bench_buttons = "".join(
        f"<button type='button' class='filter-btn active' data-bench-trace='{idx}'>"
        f"{html_lib.escape(BENCHMARK_META.get(key, (key,))[0])}"
        f"</button>"
        for idx, key in enumerate(bench_keys, start=1)
    )

    # Expanded catalog of indices, ETFs, commodities/crypto, and US/Europe/GPW companies
    portfolio_syms = (
        [str(s) for s in data.company_pnl["symbol"].tolist()] if not data.company_pnl.empty else []
    )

    catalog_indices = [
        ("^GDAXI", "DAX 40 (Germany)"),
        ("WIG20.WA", "WIG20 (Warsaw)"),
        ("^DJI", "Dow Jones 30 (US)"),
        ("^RUT", "Russell 2000 (US small caps)"),
        ("^STOXX50E", "Euro Stoxx 50 (Europe)"),
        ("^FTSE", "FTSE 100 (UK)"),
        ("^N225", "Nikkei 225 (Japan)"),
        ("^HSI", "Hang Seng (Hong Kong)"),
    ]
    catalog_etfs_commodities = [
        ("SPY", "SPDR S&P 500 ETF"),
        ("QQQ", "Invesco QQQ (NASDAQ 100 ETF)"),
        ("IWDA.AS", "iShares Core MSCI World ETF"),
        ("EEM", "iShares Emerging Markets ETF"),
        ("SMH", "VanEck Semiconductor ETF"),
        ("SOXX", "iShares Semiconductor ETF"),
        ("XLK", "Technology Sector SPDR ETF"),
        ("XLF", "Financial Sector SPDR ETF"),
        ("XLV", "Health Care Sector SPDR ETF"),
        ("XLE", "Energy Sector SPDR ETF"),
        ("TLT", "US Treasury 20Y+ ETF (TLT)"),
        ("GLD", "Gold ETF (SPDR Gold)"),
        ("SLV", "Silver ETF (iShares Silver)"),
        ("BTC-USD", "Bitcoin (BTC/USD)"),
        ("ETH-USD", "Ethereum (ETH/USD)"),
    ]
    catalog_stocks = [
        ("NVDA", "NVIDIA"),
        ("AAPL", "Apple"),
        ("MSFT", "Microsoft"),
        ("GOOGL", "Alphabet (Google)"),
        ("AMZN", "Amazon"),
        ("META", "Meta Platforms"),
        ("TSLA", "Tesla"),
        ("AMD", "AMD"),
        ("AVGO", "Broadcom"),
        ("TSM", "TSMC"),
        ("ASML", "ASML Holding"),
        ("NFLX", "Netflix"),
        ("PLTR", "Palantir"),
        ("BRK-B", "Berkshire Hathaway"),
        ("LLY", "Eli Lilly"),
        ("NVO", "Novo Nordisk"),
        ("XTB.WA", "XTB S.A. (GPW)"),
        ("PKO.WA", "PKO BP (GPW)"),
        ("PKN.WA", "Orlen (GPW)"),
        ("KGH.WA", "KGHM (GPW)"),
        ("CDR.WA", "CD Projekt (GPW)"),
        ("DNP.WA", "Dino Polska (GPW)"),
        ("LPP.WA", "LPP (GPW)"),
    ]

    seen_tickers: set[str] = set()
    datalist_options: list[str] = []
    for sym in portfolio_syms:
        if sym not in seen_tickers:
            seen_tickers.add(sym)
            datalist_options.append(
                f"<option value='{html_lib.escape(sym)}'>Portfolio holding ({html_lib.escape(sym)})</option>"
            )
    for sym, desc in catalog_indices + catalog_etfs_commodities + catalog_stocks:
        if sym not in seen_tickers:
            seen_tickers.add(sym)
            datalist_options.append(
                f"<option value='{html_lib.escape(sym)}'>{html_lib.escape(desc)}</option>"
            )
    datalist_html = "".join(datalist_options)

    def _optgroup_html(title: str, items: list[tuple[str, str]]) -> str:
        opts = "".join(
            f"<option value='{html_lib.escape(sym)}'>{html_lib.escape(desc)} ({html_lib.escape(sym)})</option>"
            for sym, desc in items
        )
        return f"<optgroup label='{html_lib.escape(title)}'>{opts}</optgroup>"

    portfolio_opt_items = [(sym, f"Portfolio holding {sym}") for sym in portfolio_syms]
    preset_select_html = (
        "<select id='preset-bench-select' class='preset-select' aria-label='Choose an instrument'>"
        f"<option value=''>{t('bench_choose')}</option>"
        + (
            _optgroup_html(tr(lang, "bench_grp_portfolio"), portfolio_opt_items)
            if portfolio_opt_items
            else ""
        )
        + _optgroup_html(tr(lang, "bench_grp_indices"), catalog_indices)
        + _optgroup_html(tr(lang, "bench_grp_etfs"), catalog_etfs_commodities)
        + _optgroup_html(tr(lang, "bench_grp_stocks"), catalog_stocks)
        + "</select>"
    )

    curr_buttons_html = "".join(
        f"<a href='/?currency={c}' data-switch-currency='{c}' "
        f"class='currency-btn {'active' if c == data.currency.lower() else ''}'>{c.upper()}</a>"
        for c in ("pln", "usd", "eur")
    )

    holdings_struct = build_holdings_structure_data(data)
    open_cnt = int(holdings_struct.get("open_positions_count") or 0)
    dep_ops_df = _ensure_deposit_ops(data)
    dep_cnt = len(dep_ops_df)
    tx_total_cnt = sum(len(acc.transactions) for acc in data.accounts)
    bench_cnt = len(data.benchmarks)

    # Panel 1: Editorial Investment Overview (active immediately on launch!)
    overview_summary_strip = build_overview_summary_strip_html(
        data,
        open_positions_count=open_cnt,
        deposits_count=dep_cnt,
        benchmarks_count=bench_cnt,
        lang=lang,
    )
    overview_alloc_activity = build_overview_alloc_and_activity_html(
        data, holdings_struct, lang=lang
    )
    panel_overview = (
        "<section id='overview' class='tab-panel active' role='tabpanel'>"
        "<div class='panel-block' id='overview-kpis'>"
        f"<div id='live-kpi'>{_kpi_section(data, lang=lang)}</div>"
        f"{overview_summary_strip}"
        "</div>"
        "<div class='panel-block' id='nav-history'>"
        f"{_chart(plot_nav_with_deposits(data.nav, data.currency), plot_id='chart-nav', lang=lang)}"
        "</div>"
        f"{overview_alloc_activity}"
        "<div class='panel-block' id='risk-monthly'>"
        f"<h2>{t('h_risk_monthly')}</h2>"
        f"<div id='live-risk'>{_risk_cards_html(data.risk, data.trade_stats, lang=lang)}</div>"
        f"{_chart(plot_monthly_returns_heatmap(data.twr_returns, data.currency), plot_id='chart-monthly', lang=lang)}"
        "</div>"
        "</section>"
    )

    # Panel 2: Deposit Analytics & Monthly Cash Contributions
    panel_deposits = _deposits_section_html(data, lang=lang)

    # Panel 3: Benchmarks (ROI cash-flow replay + TWR time-weighted toggle + custom search)
    roi_tone_cls = "is-pos" if data.measures.roi >= 0 else "is-neg"
    twr_tone_cls = "is-pos" if data.measures.twr >= 0 else "is-neg"
    panel_benchmarks = (
        "<section id='benchmarks' class='tab-panel' role='tabpanel'>"
        "<div class='panel-block'>"
        "<div class='ed-card-head'>"
        f"<h2>{t('h_benchmarks')}</h2>"
        "<div class='ed-seg-tabs bench-mode-tabs' id='bench-mode-switch' role='group' aria-label='Benchmark return methodology'>"
        f"<button type='button' class='ed-seg-tab active' data-bench-mode='roi' aria-pressed='true'>"
        f"<span>{t('bench_mode_roi')}</span>"
        f"<span class='bench-mode-val {roi_tone_cls}' id='bench-mode-val-roi'>{html_lib.escape(_fmt_pct(data.measures.roi))}</span>"
        "</button>"
        f"<button type='button' class='ed-seg-tab' data-bench-mode='twr' aria-pressed='false'>"
        f"<span>{t('bench_mode_twr')}</span>"
        f"<span class='bench-mode-val {twr_tone_cls}' id='bench-mode-val-twr'>{html_lib.escape(_fmt_pct(data.measures.twr))}</span>"
        "</button>"
        "</div>"
        "</div>"
        f"<p id='bench-mode-caption' class='bench-mode-caption'>{t('bench_caption_roi')}</p>"
        "<div class='interactive-toolbar'>"
        "<div class='filter-group' id='bench-toggle-group'>"
        f"{bench_buttons}"
        "</div>"
        "<div class='custom-bench-form'>"
        f"{preset_select_html}"
        "<input type='text' id='custom-bench-input' list='custom-bench-list' class='search-input' "
        f"placeholder='{t('bench_placeholder')}'>"
        f"<datalist id='custom-bench-list'>{datalist_html}</datalist>"
        f"<button type='button' id='custom-bench-add-btn' class='bench-add-btn'>{t('bench_add')}</button>"
        f"<button type='button' id='export-bench-csv' class='filter-btn'>{t('export_csv')}</button>"
        "<span id='custom-bench-feedback' class='bench-feedback' role='status' aria-live='polite'></span>"
        "</div>"
        "</div>"
        f"<div id='benchmark-chart-box'>{_chart(benchmark_fig, plot_id='chart-benchmark', lang=lang)}</div>"
        "</div>"
        "</section>"
    )

    # Panel 4: Positions / Holdings (Sortable Positions Ledger + Allocation + Radar + Company P&L chart)
    positions_ledger_html = build_positions_ledger_html(data, lang=lang)
    panel_holdings = (
        "<section id='holdings' class='tab-panel' role='tabpanel'>"
        f"{positions_ledger_html}"
        "<div class='panel-block holdings-structure-panel' id='holdings-structure-panel'>"
        f"<h2>{t('h_allocation')}</h2>"
        f"<div id='live-holdings-structure'>{_holdings_structure_html(holdings_struct, lang=lang)}</div>"
        "</div>"
        f"{_holdings_radar_panel_html(lang=lang)}"
        "<div class='panel-block' id='holdings-pnl-panel'>"
        f"<h2>{t('h_company_pnl')}</h2>"
        f"{_chart(plot_company_pnl(data.company_pnl, data.currency), plot_id='chart-pnl', lang=lang)}"
        "</div>"
        "</section>"
    )

    # Panel 4b: Editorial Transactions Financial Ledger
    panel_transactions = build_transactions_section_html(data, lang=lang)

    # Panel 5: Polish PIT-38 Tax Settlement (Clean 3-stat architectural layout)
    panel_pit38 = _pit38_section_html(data, lang=lang)

    # Panel 6: Unified Company Analysis ('Analiza spółek') -> 2 Split Tiles (Soft Analysis + Intrinsic Value DCF)
    dcf_catalog = build_initial_dcf_catalog(
        data.positions,
        is_demo=data.is_demo,
        preloaded_fundamentals=data.dcf_fundamentals,
        language=lang,
    )
    panel_dcf = render_dcf_section_html(dcf_catalog, language=lang)

    qual_catalog = build_initial_qualitative_catalog(
        data.positions,
        is_demo=data.is_demo,
        preloaded_evidence=data.qual_evidence,
    )
    panel_qual = render_qualitative_section_html(qual_catalog, language=lang)
    panel_analysis = build_company_analysis_panel(panel_qual, panel_dcf, language=lang)

    # Panel 8: Portfolio AI Insights (Streamlined Financial Advisor Chat Studio)
    radar_data = data.radar
    if radar_data is None and data.is_demo:
        radar_data = build_demo_radar(data.positions, currency=data.currency)
    ai_context = build_portfolio_ai_context(data, radar=radar_data)
    if data.is_demo:
        ai_status: dict[str, object] = {
            "configured": False,
            "source": "demo",
            "finnhub_configured": False,
            "finnhub_source": "demo",
            "model": DEFAULT_GEMINI_MODEL,
            "models": list(AVAILABLE_GEMINI_MODELS),
            "provider": "agy",
            "agy_available": False,
            "agy_model": DEFAULT_AGY_MODEL,
            "agy_models": list(FALLBACK_AGY_MODELS),
        }
        ai_initial_chat: list[dict[str, str]] = build_demo_chat_sample(ai_context)
    else:
        ai_status = ai_config_status()
        ai_initial_chat = (
            list(data.ai_analysis.get("initial_chat", []))
            if isinstance(data.ai_analysis, dict)
            else []
        )
    panel_ai = _ai_section_html(data, ai_status, lang=lang)

    pit_obj = _ensure_pit38(data)
    pit_years_cnt = len(pit_obj.by_year)
    nav_previews: dict[str, dict[str, str]] = {
        "overview": {
            "stat": f"{data.measures.period_days}d",
            "hint": "NAV · FX\nRyzyko" if lang == "pl" else "NAV · FX\nRisk · TWR",
            "accent": "#4f46e5",
            "bg": "#eef2ff",
        },
        "deposits": {
            "stat": f"{dep_cnt} ops",
            "hint": "Wpłaty\nTop mies." if lang == "pl" else "Deposits\nTop months",
            "accent": "#059669",
            "bg": "#ecfdf5",
        },
        "benchmarks": {
            "stat": "4+ idx",
            "hint": "S&P · NQ\nPorównanie" if lang == "pl" else "S&P · NQ\nCustom vs",
            "accent": "#0284c7",
            "bg": "#e0f2fe",
        },
        "holdings": {
            "stat": f"{open_cnt} otw." if lang == "pl" else f"{open_cnt} open",
            "hint": "Alokacja\nRadar · P&L" if lang == "pl" else "Weights\nRadar · P&L",
            "accent": "#d97706",
            "bg": "#fef3c7",
        },
        "pit38": {
            "stat": f"{pit_years_cnt} lat"
            if (lang == "pl" and pit_years_cnt)
            else (f"{pit_years_cnt} yrs" if pit_years_cnt else "FIFO"),
            "hint": "PIT-38\nPodatek" if lang == "pl" else "PIT-38\nTax · WHT",
            "accent": "#e11d48",
            "bg": "#ffe4e6",
        },
        "analysis": {
            "stat": "DCF · 25",
            "hint": "Analiza miękka\nDCF · Monitoring"
            if lang == "pl"
            else "Soft Analysis\nDCF · Monitor",
            "accent": "#0891b2",
            "bg": "#ecfeff",
        },
        "ai": {
            "stat": "AI",
            "hint": "Doradca\nCzat AI" if lang == "pl" else "AI Chat\nNews · Ideas",
            "accent": "#7c3aed",
            "bg": "#f5f3ff",
        },
    }

    account_ids = ", ".join(account.account_id for account in data.accounts)
    live_script = (
        _LIVE_SCRIPT.replace("__CURRENCY_JSON__", json.dumps(data.currency))
        .replace("__DEMO_JSON__", json.dumps(data.is_demo))
        .replace("__LANG_JSON__", json.dumps(lang))
        .replace("__THEME_JSON__", json.dumps(theme_val))
        .replace("__I18N_JSON__", json.dumps(i18n_bundle()).replace("<", "\\u003c"))
        .replace("__CUSTOM_BENCHMARKS_JSON__", json.dumps(data.custom_benchmarks))
        .replace(
            "__BENCHMARK_MODES_JSON__",
            json.dumps(benchmark_modes, ensure_ascii=False).replace("<", "\\u003c"),
        )
        .replace(
            "__METRIC_DEFINITIONS_JSON__",
            json.dumps(definitions_json_map(lang)).replace("<", "\\u003c"),
        )
        .replace(
            "__INDICATOR_GUIDES_JSON__",
            json.dumps(build_indicator_guides(data, language=lang)).replace("<", "\\u003c"),
        )
        .replace("__DEPOSITS_JSON__", json.dumps(_deposits_payload(data)))
        .replace("__PIT38_JSON__", json.dumps(_ensure_pit38(data).to_payload()))
        .replace("__AI_CONTEXT_JSON__", json.dumps(ai_context).replace("<", "\\u003c"))
        .replace("__AI_STATUS_JSON__", json.dumps(ai_status).replace("<", "\\u003c"))
        .replace("__AI_INITIAL_CHAT_JSON__", json.dumps(ai_initial_chat).replace("<", "\\u003c"))
        .replace(
            "__ADVISOR_PROMPT_JSON__", json.dumps(ADVISOR_SYSTEM_PROMPT).replace("<", "\\u003c")
        )
        .replace("__AI_RADAR_JSON__", json.dumps(radar_data or {}).replace("<", "\\u003c"))
        .replace("__DCF_DATA_JSON__", json.dumps(dcf_catalog).replace("<", "\\u003c"))
        .replace("__QUAL_DATA_JSON__", json.dumps(qual_catalog).replace("<", "\\u003c"))
        .replace("__QUAL_SCRIPT__", QUAL_SCRIPT)
        .replace("__DCF_SCRIPT__", DCF_SCRIPT)
        .replace("__COMPANY_ANALYSIS_SCRIPT__", COMPANY_ANALYSIS_SCRIPT)
        .replace("__EDITORIAL_SCRIPT__", EDITORIAL_SCRIPT)
        .replace("__SECTION_META_JSON__", build_section_meta_json(lang))
        .replace("__NAV_PREVIEWS_JSON__", json.dumps(nav_previews).replace("<", "\\u003c"))
    )

    data_notice = (
        (
            "Tryb demo offline: syntetyczne transakcje, notowania, kursy FX i indeksy bez dostępu do sieci."
            if lang == "pl"
            else "Synthetic demo: fictional trades, quotes, FX, and indices. No network access."
        )
        if data.is_demo
        else (
            "Ceny: Yahoo Finance. Kursy walut: NBP Tabela A (zapasowo Yahoo). Notowania mogą być opóźnione."
            if lang == "pl"
            else "Prices: Yahoo Finance. FX: NBP Table A with Yahoo fallback. Quotes may be delayed."
        )
    )
    theme_icon = "☀️" if theme_val == "dark" else "🌙"

    return f"""<!DOCTYPE html>
<html lang="{lang}" data-theme="{theme_val}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Stock Portfolio Tracker – {data.measures.as_of}</title>
<script>{_plotly_bundle()}</script>
<script>
window.MathJax = {{
  options: {{
    enableMenu: false,
    enableExplorer: false
  }},
  tex: {{
    inlineMath: [['\\\\(', '\\\\)']],
    displayMath: [['\\\\[', '\\\\]']],
    packages: {{'[+]': ['ams', 'textmacros']}}
  }},
  svg: {{fontCache: 'local'}},
  startup: {{typeset: false}}
}};
</script>
<script>{_mathjax_bundle()}</script>
<style>{_CSS}{_DESIGN_CSS}{DCF_CSS}{QUAL_CSS}{COMPANY_ANALYSIS_CSS}{_DARK_CSS}{EDITORIAL_CSS}</style>
</head>
<body>
<div class="win-chrome-bar" id="win-chrome-bar" hidden>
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

<div class="ed-app-shell">
  <aside class="ed-sidebar" id="ed-sidebar" aria-label="Main navigation">
    <div class="sb-brand">
      <div class="sb-brand-left">
        <span class="sb-mark" aria-hidden="true">
          <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="3 17 9 11 13 15 21 7"/><polyline points="15 7 21 7 21 13"/></svg>
        </span>
        <div class="sb-brand-text">
          <span class="sb-brand-name">Stock Portfolio</span>
          <span class="sb-brand-sub">Editorial Ledger</span>
        </div>
      </div>
      <button type="button" class="sb-collapse-btn" id="sidebar-collapse-btn" title="{t("sb_collapse")}" aria-label="{t("sb_collapse")}">
        <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="15 18 9 12 15 6"/></svg>
      </button>
    </div>

    <nav class="sb-nav" role="tablist" aria-label="Report sections">
      <div class="sb-group">
        <span class="sb-group-label">{t("sb_main_group")}</span>

        <button type="button" class="nav-cloud sb-item active" data-target="overview" role="tab" aria-selected="true" title="{t("mod_overview")}">
          <span class="sb-item-icon"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="7" height="9" rx="1.2"/><rect x="14" y="3" width="7" height="5" rx="1.2"/><rect x="14" y="12" width="7" height="9" rx="1.2"/><rect x="3" y="16" width="7" height="5" rx="1.2"/></svg></span>
          <span class="sb-item-label">{t("mod_overview")}</span>
        </button>

        <button type="button" class="nav-cloud sb-item" data-target="holdings" role="tab" aria-selected="false" title="{t("mod_holdings")}">
          <span class="sb-item-icon"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21.21 15.89A10 10 0 1 1 8 2.83"/><path d="M22 12A10 10 0 0 0 12 2v10z"/></svg></span>
          <span class="sb-item-label">{t("mod_holdings")}</span>
          <span class="sb-item-meta">{open_cnt}</span>
        </button>

        <button type="button" class="nav-cloud sb-item" data-target="transactions" role="tab" aria-selected="false" title="{t("mod_transactions")}">
          <span class="sb-item-icon"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><line x1="8" y1="6" x2="21" y2="6"/><line x1="8" y1="12" x2="21" y2="12"/><line x1="8" y1="18" x2="21" y2="18"/><line x1="3" y1="6" x2="3.01" y2="6"/><line x1="3" y1="12" x2="3.01" y2="12"/><line x1="3" y1="18" x2="3.01" y2="18"/></svg></span>
          <span class="sb-item-label">{t("mod_transactions")}</span>
          <span class="sb-item-meta">{tx_total_cnt}</span>
        </button>

        <button type="button" class="nav-cloud sb-item" data-target="deposits" role="tab" aria-selected="false" title="{t("mod_deposits")}">
          <span class="sb-item-icon"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12"/><path d="m8 11 4 4 4-4"/><path d="M4 19h16"/></svg></span>
          <span class="sb-item-label">{t("mod_deposits")}</span>
          <span class="sb-item-meta">{dep_cnt}</span>
        </button>

        <button type="button" class="nav-cloud sb-item" data-target="benchmarks" role="tab" aria-selected="false" title="{t("mod_benchmarks")}">
          <span class="sb-item-icon"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="3 17 9 11 13 15 21 7"/><polyline points="16 7 21 7 21 12"/></svg></span>
          <span class="sb-item-label">{t("mod_benchmarks")}</span>
        </button>

        <button type="button" class="nav-cloud sb-item" data-target="analysis" role="tab" aria-selected="false" title="{t("mod_analysis")}">
          <span class="sb-item-icon"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="11" cy="11" r="7"/><line x1="21" y1="21" x2="16.65" y2="16.65"/><path d="M8 11l2 2 4-4"/></svg></span>
          <span class="sb-item-label">{t("mod_analysis")}</span>
          <span class="sb-item-meta">DCF</span>
        </button>

        <button type="button" class="nav-cloud sb-item" data-target="pit38" role="tab" aria-selected="false" title="{t("mod_pit38")}">
          <span class="sb-item-icon"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/></svg></span>
          <span class="sb-item-label">{t("mod_pit38")}</span>
        </button>
      </div>

      <div class="sb-group">
        <span class="sb-group-label">{t("sb_tools_group")}</span>

        <button type="button" class="nav-cloud sb-item nav-ai" data-target="ai" role="tab" aria-selected="false" title="{t("mod_ai")}">
          <span class="sb-item-icon"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3l1.9 5.3L19 10l-5.1 1.7L12 17l-1.9-5.3L5 10l5.1-1.7L12 3z"/><path d="M19 3v4"/><path d="M21 5h-4"/></svg></span>
          <span class="sb-item-label">{t("mod_ai")}</span>
        </button>
      </div>
    </nav>

    <div class="sb-footer">
      <button type="button" class="sb-footer-btn" id="btn-show-all" title="{t("show_all")}">
        <span class="sb-item-icon"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="6" rx="1.2"/><rect x="3" y="14" width="18" height="6" rx="1.2"/></svg></span>
        <span class="sb-footer-label">{t("show_all")}</span>
      </button>
      <button type="button" class="sb-footer-btn" id="sb-settings-btn" title="{t("sb_settings")}">
        <span class="sb-item-icon"><svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9c.26.6.85 1 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg></span>
        <span class="sb-footer-label">{t("sb_settings")}</span>
      </button>
    </div>
  </aside>

  <div class="sb-backdrop" id="sb-backdrop" hidden></div>

  <div class="ed-workspace">
    <header class="ed-topbar">
      <div class="ed-topbar-left">
        <button type="button" class="ed-mobile-menu-btn" id="mobile-menu-btn" aria-label="{t("sb_menu")}">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"><line x1="3" y1="6" x2="21" y2="6"/><line x1="3" y1="12" x2="21" y2="12"/><line x1="3" y1="18" x2="21" y2="18"/></svg>
        </button>
        <div class="ed-page-heading">
          <h1 class="ed-page-title" id="ed-page-title">{t("h_overview")}</h1>
          <p class="ed-page-subtitle" id="ed-page-subtitle">{t("ed_sub_overview")}</p>
        </div>
      </div>

      <div class="ed-topbar-right">
        <div class="ed-meta-strip">
          <span>{t("accounts")} <b>{account_ids}</b></span>
          <span aria-hidden="true">·</span>
          <span><b id="live-as-of">{as_of_with_time}</b></span>
          <span aria-hidden="true">·</span>
          <span><b id="live-period-days">{data.measures.period_days} {t("days")}</b></span>
        </div>
        <div class="currency-switcher" role="group" aria-label="Report currency">
          <span class="currency-switch-label">{t("currency")}</span>
          {curr_buttons_html}
        </div>
        <button type="button" class="theme-toggle-btn" id="theme-toggle-btn" title="Toggle dark / light mode" aria-label="Toggle dark mode">
          <span id="theme-toggle-icon" aria-hidden="true">{theme_icon}</span>
        </button>
        <button type="button" class="live-trigger is-on" id="live-market-badge" title="Toggle 5-second live polling. Provider quotes may be delayed.">
          <span class="live-dot on" id="live-dot"></span>
          <span id="live-status-text">{t("live_on")}</span>
        </button>
        <button type="button" class="about-trigger" id="about-report-btn" aria-haspopup="dialog" aria-expanded="false" title="Report metadata, data sources, and disclaimer">
          {t("about")}
        </button>
      </div>
    </header>

    <main class="ed-main">
      {panel_overview}
      {panel_holdings}
      {panel_transactions}
      {panel_deposits}
      {panel_benchmarks}
      {panel_analysis}
      {panel_pit38}
      {panel_ai}
    </main>
  </div>
</div>
{_metric_popover_html(generated, data_notice, lang=lang)}
{live_script}
</body>
</html>"""


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


def generate_report(
    data_dir: str | Path = "data",
    output_dir: str | Path = "output",
    currency: str = "pln",
    use_cache: bool = True,
    refresh_latest: bool = True,
    on_progress: Callable[[float, str], None] | None = None,
    market_data: MarketData | None = None,
    include_ai: bool = False,
    ai_model: str | None = None,
    language: str = "en",
    theme: str = "light",
) -> Path:
    """Load XTB CSV exports, compute all analytics and write output/report.html."""
    data_dir = Path(data_dir)
    output_dir = Path(output_dir)

    def progress(fraction: float, message: str) -> None:
        if on_progress is not None:
            on_progress(fraction, message)

    try:
        csv_files = discover_export_files(data_dir)
    except ValueError as exc:
        from stock_portfolio_tracker.parser import describe_export_discovery

        raise FileNotFoundError(str(exc) + "\n\n" + describe_export_discovery(data_dir)) from exc
    if not csv_files:
        from stock_portfolio_tracker.parser import describe_export_discovery

        raise FileNotFoundError(
            f"No XTB exports found in {data_dir.resolve()}.\n" + describe_export_discovery(data_dir)
        )

    progress(0.12, "Reading account histories...")
    accounts = load_accounts(csv_files)
    data = collect_report_data(
        accounts,
        currency=currency,
        use_cache=use_cache,
        refresh_latest=refresh_latest,
        on_progress=on_progress,
        market_data=market_data,
    )
    if include_ai and not data.is_demo:
        progress(0.92, "Generating AI portfolio insights...")
        ai_ctx = build_portfolio_ai_context(data)
        opening_q = (
            "Create a full summary of my portfolio based on my holdings, risk profile, "
            "and latest market news — highlight strengths, weaknesses, and concrete ideas to consider."
        )
        qa_res = ask_portfolio_ai_question(ai_ctx, opening_q, model=ai_model)
        data.ai_analysis = {
            "initial_chat": [
                {"role": "user", "text": opening_q},
                {"role": "assistant", "text": qa_res["answer"], "model": qa_res["model"]},
            ]
        }

    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "report.html"
    report_path.write_text(
        render_html_report(data, language=language, theme=theme),
        encoding="utf-8",
    )
    return report_path
