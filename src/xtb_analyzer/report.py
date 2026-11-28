"""Professional interactive HTML report for the XTB portfolio.

``generate_report()`` is the single entry point: it loads XLSX/CSV exports,
computes every metric and renders a self-contained ``report.html`` with
interactive Plotly charts with Plotly.js embedded for offline viewing.
"""

from __future__ import annotations

import html as html_lib
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

import pandas as pd
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs

from xtb_analyzer import __version__
from xtb_analyzer.attribution import FxAttribution, compute_fx_attribution
from xtb_analyzer.benchmark import (
    BENCHMARK_TICKERS,
    benchmark_in_currency,
    build_benchmark_suite,
    build_deposit_benchmark,
    instrument_currency,
)
from xtb_analyzer.cash import income_by_currency
from xtb_analyzer.charts import (
    BENCHMARK_META,
    MONTH_LABELS,
    PLOTLY_SHOW_CONFIG,
    _format_decimal,
    build_return_comparison_figure,
    plot_company_pnl,
    plot_currency_allocation,
    plot_holdings_allocation,
    plot_monthly_deposits,
    plot_monthly_returns_heatmap,
    plot_nav_with_deposits,
    plot_sector_allocation,
    prepare_return_comparison_data,
)
from xtb_analyzer.definitions import METRIC_DEFINITIONS, definitions_json_map
from xtb_analyzer.flows import (
    analyze_conversion_losses,
    attach_deposits_to_nav,
    conversion_summary,
    extract_deposit_operations,
    top_deposit_months,
)
from xtb_analyzer.fx import fetch_fx_rates
from xtb_analyzer.indicator_guides import build_indicator_guides
from xtb_analyzer.market_data import MarketData
from xtb_analyzer.metrics import company_pnl_summary, format_company_pnl_table
from xtb_analyzer.models import Account
from xtb_analyzer.parser import discover_export_files, load_accounts
from xtb_analyzer.paths import asset_path
from xtb_analyzer.portfolio import build_nav_series
from xtb_analyzer.prices import fetch_benchmarks, xtb_to_yahoo
from xtb_analyzer.returns import ReturnMeasures, compute_return_measures, twr_daily_returns
from xtb_analyzer.risk import RiskStats, compute_risk_stats
from xtb_analyzer.sectors import enrich_positions_with_sectors, sector_allocation
from xtb_analyzer.tax import Pit38Report, compute_pit38_report, compute_trade_stats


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
    company_pnl: pd.DataFrame = field(default_factory=pd.DataFrame)
    deposit_ops: pd.DataFrame = field(default_factory=pd.DataFrame)
    pit38: Pit38Report | None = None
    trade_stats: dict[str, object] = field(default_factory=dict)
    custom_benchmarks: dict[str, dict[str, object]] = field(default_factory=dict)
    is_demo: bool = False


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
    sim_series = build_deposit_benchmark(
        accounts,
        nav.index,
        currency=currency,
        ticker=yf_ticker,
        series_name=key,
        use_cache=use_cache,
        refresh_latest=refresh_latest,
        index_series=index_series,
        quote_currency=instrument_currency(yf_ticker),
    )
    if sim_series.dropna().empty:
        raise ValueError(
            f"History for '{raw}' does not cover the full portfolio period, or FX rates are missing."
        )

    comp = prepare_return_comparison_data(nav, {key: sim_series}, currency=currency)
    monthly = comp.benchmarks_monthly[key]
    final_ret = float(comp.final_returns[key])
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
    risk = compute_risk_stats(
        twr_returns,
        benchmarks={
            BENCHMARK_META[key][0]: benchmark_in_currency(
                index_levels.get(ticker, pd.Series(dtype=float)),
                market_data.benchmark_currencies.get(key, "USD") if market_data else "USD",
                currency,
                fx,
            )
            for key, ticker in benchmark_specs.items()
        },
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
        conversion_losses=conversion_losses,
        conversion_stats=conversion_summary(conversion_losses),
        income=income_by_currency(accounts),
        currency=currency,
        company_pnl=company_pnl,
        deposit_ops=deposit_ops,
        pit38=pit38,
        trade_stats=trade_stats,
        custom_benchmarks=custom_benchmarks,
        is_demo=market_data.synthetic if market_data is not None else False,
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


_FIXED_CHARTS = {"chart-monthly", "chart-pnl", "chart-holdings", "chart-deposits"}
_HOVER_KIND = {
    "chart-nav": "money-time",
    "chart-benchmark": "pct-time",
    "chart-deposits": "money-category",
    "chart-monthly": "heatmap-pct",
    "chart-pnl": "money-hbar",
    "chart-holdings": "pct-hbar",
    "chart-currency": "pie",
    "chart-sector": "pie",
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


def _chart_heading(fig: go.Figure) -> str:
    import re

    title = re.split(r"<br\s*/?>", fig.layout.title.text or "", maxsplit=1)[0]
    title = html_lib.escape(html_lib.unescape(re.sub(r"<[^>]+>", "", title)))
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


def _chart(fig: go.Figure, extra_class: str = "", plot_id: str | None = None) -> str:
    cls = f"chart {extra_class}".strip()
    controls = ""
    if plot_id:
        if plot_id in ("chart-nav", "chart-benchmark"):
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
                        ("all", "All"),
                    )
                )
                + "</div>"
            )
        controls += "<div class='chart-actions'>"
        controls += "<button type='button' data-chart-export>Save PNG</button></div>"
        controls = f"<div class='chart-controls' data-chart-target='{plot_id}'>{controls}</div>"
    header = f"<div class='chart-header'>{_chart_heading(fig)}{controls}</div>"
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
        f"</div>"
    )


# ---------------------------------------------------------------------------
# Section builders
# ---------------------------------------------------------------------------


def _kpi_section(data: ReportData) -> str:
    measures = data.measures
    currency = measures.currency
    hero_cards = [
        _stat_card(
            "Portfolio NAV",
            f"{_fmt_num(measures.final_value)} {currency}",
            "current account valuation",
            big=True,
            metric_key="nav",
            extra_cls="kpi-hero kpi-nav",
        ),
        _stat_card(
            "Profit / loss",
            f"{_fmt_num(measures.gain)} {currency}",
            "NAV + withdrawals − contributions",
            _tone(measures.gain),
            big=True,
            metric_key="profit_loss",
            extra_cls="kpi-hero kpi-pnl",
        ),
        _stat_card(
            "ROI",
            _fmt_pct(measures.roi),
            "profit divided by gross contributions",
            _tone(measures.roi),
            big=True,
            metric_key="roi",
            extra_cls="kpi-hero kpi-roi",
        ),
    ]
    secondary_cards = [
        _stat_card(
            "Gross contributions",
            f"{_fmt_num(measures.invested)} {currency}",
            f"withdrawals: {_fmt_num(measures.withdrawn)} {currency}",
            metric_key="contributions",
            extra_cls="kpi-secondary",
        ),
        _stat_card(
            "MWR (XIRR)",
            _fmt_pct(measures.mwr),
            f"annualized: {_fmt_pct(measures.xirr)}",
            _tone(measures.mwr),
            metric_key="mwr_xirr",
            extra_cls="kpi-secondary",
        ),
        _stat_card(
            "TWR",
            _fmt_pct(measures.twr),
            f"annualized: {_fmt_pct(measures.twr_annualized)}",
            _tone(measures.twr),
            metric_key="twr",
            extra_cls="kpi-secondary",
        ),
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


def _risk_cards_html(risk: RiskStats, trade_stats: dict[str, object] | None = None) -> str:
    drawdown_period = (
        f"{risk.max_drawdown_start} → {risk.max_drawdown_end}"
        if risk.max_drawdown_start and risk.max_drawdown_end
        else "based on TWR"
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
        "Maximum drawdown",
        _fmt_pct(risk.max_drawdown),
        drawdown_period,
        _tone(risk.max_drawdown),
        metric_key="max_drawdown",
        extra_cls="risk-key",
    )
    sharpe_card = _stat_card(
        "Sharpe ratio",
        _fmt_num(risk.sharpe),
        "return relative to volatility",
        metric_key="sharpe",
        extra_cls="risk-key",
    )
    vol_card = _stat_card(
        "Annualized volatility",
        _fmt_pct(risk.volatility_annual, sign=False),
        "standard deviation of daily returns",
        metric_key="volatility",
        extra_cls="risk-key",
    )
    alpha_card = _stat_card(
        "Annualized alpha",
        _fmt_pct(alpha_val),
        f"relative to {bench_name}",
        _tone(alpha_val),
        metric_key="alpha",
    )

    primary_cards = [mdd_card, sharpe_card, vol_card]
    detail_cards = [
        _stat_card(
            "Sortino ratio",
            _fmt_num(risk.sortino),
            "return relative to downside risk",
            metric_key="sortino",
        ),
        _stat_card(
            "Beta",
            _fmt_num(beta_val),
            f"sensitivity relative to {bench_name}",
            metric_key="beta",
        ),
        _stat_card(
            "Calmar ratio",
            _fmt_num(risk.calmar),
            "annualized TWR vs max drawdown",
            metric_key="calmar",
        ),
        _stat_card(
            "Daily VaR (95%)",
            _fmt_pct(risk.var_95_daily),
            "5th percentile daily TWR",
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
                "Win rate",
                _fmt_pct(float(win_rate), sign=False) if win_rate is not None else "—",
                f"{win_cnt}/{closed_cnt} closed FIFO lots",
                "pos" if win_rate is not None and float(win_rate) >= 0.5 else "neutral",
                metric_key="win_rate",
                extra_cls="risk-key",
            )
        )
        detail_cards.insert(0, alpha_card)
        detail_cards.append(
            _stat_card(
                "Profit factor",
                _fmt_num(float(profit_factor)) if profit_factor is not None else "—",
                "gross closed profit / loss",
                "pos" if profit_factor is not None and float(profit_factor) >= 1.0 else "neg",
                metric_key="profit_factor",
            )
        )
    else:
        primary_cards.append(
            _stat_card(
                "Annualized alpha",
                _fmt_pct(alpha_val),
                f"relative to {bench_name}",
                _tone(alpha_val),
                metric_key="alpha",
                extra_cls="risk-key",
            )
        )

    detail_cards.extend(
        [
            _stat_card(
                "Best month", _fmt_pct(risk.best_month), tone="pos", metric_key="best_month"
            ),
            _stat_card(
                "Worst month", _fmt_pct(risk.worst_month), tone="neg", metric_key="worst_month"
            ),
        ]
    )

    return (
        "<div class='stat-grid risk-primary'>"
        + "".join(primary_cards)
        + "</div>"
        + "<details class='details-drawer' id='risk-details-drawer'>"
        + "<summary class='details-drawer-summary'>"
        + "<span class='drawer-title'>Detailed risk &amp; trade statistics</span>"
        + f"<span class='drawer-meta'><span class='drawer-count'>{len(detail_cards)} metrics</span>"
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
            "Estimated FX conversion cost (0.5%)",
            f"{_fmt_num(total_loss)} PLN",
            f"assumed fee · conversions: {ops_count}",
            "neg" if total_loss > 0 else "neutral",
            big=True,
            metric_key="fx_conversion_cost",
        ),
        _stat_card(
            "Total converted capital",
            f"{_fmt_num(total_converted)} PLN",
            "total PLN conversion volume",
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
            f"{_fmt_pct(inv_share, 0, sign=False)} of total gain" if inv_share is not None else "",
            _tone(attribution.investment_gain_pln),
            big=True,
            metric_key="investment_gain",
        ),
        _stat_card(
            "FX gain",
            f"{_fmt_num(attribution.fx_gain_pln)} PLN",
            f"{_fmt_pct(fx_share, 0, sign=False)} of total gain" if fx_share is not None else "",
            _tone(attribution.fx_gain_pln),
            big=True,
            metric_key="fx_gain",
        ),
        _stat_card(
            "Total gain",
            f"{_fmt_num(total)} PLN",
            "investment + FX",
            _tone(total),
            big=True,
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


def _deposits_section_html(data: ReportData) -> str:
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
        peak_sub = "no deposits recorded"

    kpis = (
        "<div class='stat-grid deposits-kpis-grid' id='deposits-kpis'>"
        + _stat_card(
            "Deposited in scope",
            f"{_fmt_num(total_amt)} {curr}",
            f"{ops_count} deposit operations",
            tone="pos" if total_amt > 0 else "neutral",
            big=True,
            card_id="dep-stat-total",
            extra_cls="stat-featured",
        )
        + _stat_card(
            "Average active month",
            f"{_fmt_num(avg_month)} {curr}",
            f"across {active_months} funded months",
            big=True,
            card_id="dep-stat-avg",
        )
        + _stat_card(
            "Highest deposit month",
            peak_val,
            peak_sub,
            tone="pos" if total_amt > 0 else "neutral",
            big=True,
            card_id="dep-stat-peak",
        )
        + _stat_card(
            "Share of total history",
            "100.00%" if total_amt > 0 else "0.00%",
            f"lifetime: {_fmt_num(total_amt)} {curr}",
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
    month_btns = "".join(
        f"<button type='button' class='filter-btn' data-dep-month='{idx}'>{lbl}</button>"
        for idx, lbl in enumerate(MONTH_LABELS, start=1)
    )

    top10_rows_html = ""
    if top10.empty:
        top10_html = "<p class='muted'>No deposit operations available.</p>"
    else:
        for _, r in top10.iterrows():
            ym = html_lib.escape(str(r["year_month"]))
            lbl = html_lib.escape(str(r["label"]))
            cnt = int(r["deposit_count"])
            amt = _fmt_num(float(r["total_amount"]))
            shr = _fmt_pct(float(r["share_pct"]), sign=False)
            rk = int(r["rank"])
            top10_rows_html += (
                f"<tr class='clickable-row' data-inspect-ym='{ym}' title='Click to inspect {lbl}'>"
                f"<td><b>#{rk}</b></td>"
                f"<td>{lbl} <span class='muted'>({ym})</span></td>"
                f"<td>{cnt}</td>"
                f"<td><b>{amt} {curr}</b></td>"
                f"<td>{shr}</td>"
                f"</tr>"
            )
        top10_html = (
            "<div class='table-wrap' data-no-collapse='1'><table class='data' id='deposits-top10-table'>"
            "<thead><tr><th>Rank</th><th>Month</th><th>Deposits</th>"
            f"<th>Total ({curr})</th><th>Share</th></tr></thead>"
            f"<tbody>{top10_rows_html}</tbody></table></div>"
        )

    return (
        "<section id='deposits' class='tab-panel' role='tabpanel'>"
        "<div class='panel-block' id='deposits-overview'>"
        "<h2>Deposit analytics &amp; monthly cash contributions</h2>"
        f"{kpis}"
        "<div class='interactive-toolbar deposits-toolbar'>"
        "<div class='toolbar-row'>"
        "<span class='toolbar-label'>Years (combine any):</span>"
        "<div class='filter-group' id='dep-year-group'>"
        "<button type='button' class='filter-btn active' data-dep-year='all'>All years (Total)</button>"
        f"{year_btns}"
        "</div>"
        "<div class='filter-group dep-mode-group'>"
        "<button type='button' class='filter-btn active' data-dep-grouping='timeline'>Monthly timeline (YYYY-MM)</button>"
        "<button type='button' class='filter-btn' data-dep-grouping='calendar'>Calendar months (Jan–Dec sum)</button>"
        "</div>"
        "</div>"
        "<div class='toolbar-row'>"
        "<span class='toolbar-label'>Inspect month:</span>"
        "<div class='filter-group' id='dep-month-group'>"
        "<button type='button' class='filter-btn active' data-dep-month='all'>All months</button>"
        f"{month_btns}"
        "</div>"
        "<button type='button' class='filter-btn dep-reset-btn' id='dep-reset-filters'>Reset filters</button>"
        "</div>"
        "<div class='dep-scope-banner' id='dep-scope-banner' role='status' aria-live='polite'>"
        f"Scope: <b>All years</b> · <b>All months</b> — {ops_count} deposits totaling <b>{_fmt_num(total_amt)} {curr}</b>"
        "</div>"
        "</div>"
        f"<div id='deposits-chart-box'>{_chart(plot_monthly_deposits(ops, data.currency), plot_id='chart-deposits')}</div>"
        "</div>"
        "<div class='panel-block' id='deposits-top10-panel'>"
        "<h2 id='dep-top10-heading'>Top 10 deposit months</h2>"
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


def _pit38_cards_for_summary(summary_dict: dict[str, object], scope_label: str) -> str:
    rev = float(summary_dict.get("section_c_revenue_pln", 0.0) or 0.0)
    costs = float(summary_dict.get("section_c_costs_pln", 0.0) or 0.0)
    comms = float(summary_dict.get("section_c_commissions_pln", 0.0) or 0.0)
    net = float(summary_dict.get("section_c_net_pln", 0.0) or 0.0)
    lots_cnt = int(summary_dict.get("sold_lots_count", 0) or 0)
    sec_c_tax = float(summary_dict.get("section_c_tax_pln", 0.0) or 0.0)
    sec_c_tax_rnd = int(summary_dict.get("section_c_tax_rounded_pln", 0) or 0)
    sec_c_base_rnd = int(summary_dict.get("section_c_tax_base_rounded_pln", 0) or 0)

    div_cnt = int(summary_dict.get("dividends_count", 0) or 0)
    div_gross = float(summary_dict.get("dividends_gross_pln", 0.0) or 0.0)
    div_pl19 = float(summary_dict.get("dividends_polish_tax_19_pln", 0.0) or 0.0)
    div_wht_paid = float(summary_dict.get("dividends_wht_paid_pln", 0.0) or 0.0)
    div_wht_cred = float(summary_dict.get("dividends_wht_credit_pln", 0.0) or 0.0)
    div_due = float(summary_dict.get("dividends_tax_due_pln", 0.0) or 0.0)
    div_due_rnd = int(summary_dict.get("dividends_tax_due_rounded_pln", 0) or 0)

    tot_tax = float(summary_dict.get("total_tax_due_pln", 0.0) or 0.0)
    tot_tax_rnd = int(summary_dict.get("total_tax_due_rounded_pln", 0) or 0)

    net_sign = "+" if net > 0 else ""
    net_label = "Dochód (Taxable profit)" if net >= 0 else "Strata (Tax loss — 0 PLN tax)"

    hero_row = (
        "<div class='pit38-hero-grid'>"
        + _stat_card(
            f"Total PIT-38 tax payable ({scope_label})",
            f"{_fmt_num(tot_tax)} PLN",
            f"statutory full-PLN: {tot_tax_rnd:,} PLN · Section C + Dividend top-up",
            "neg" if tot_tax > 0 else "pos",
            big=True,
            metric_key="pit38_total_tax",
            extra_cls="pit38-total-card",
        )
        + "</div>"
    )

    sec_c_row = (
        "<h3 class='pit38-subhead'>PIT-38 Section C — Capital gains on equity sales (FIFO, Art. 30b)</h3>"
        "<div class='stat-grid pit38-grid'>"
        + _stat_card(
            "Section C revenue (Przychód)",
            f"{_fmt_num(rev)} PLN",
            f"{lots_cnt} matched FIFO lot slices · D−1 NBP",
            "neutral",
            big=True,
            metric_key="pit38_revenue",
        )
        + _stat_card(
            "Deductible costs (Koszty)",
            f"{_fmt_num(costs)} PLN",
            f"FIFO acquisition + commissions ({_fmt_num(comms)} PLN)",
            "neutral",
            big=True,
            metric_key="pit38_costs",
        )
        + _stat_card(
            "Profit / loss (Dochód / Strata)",
            f"{net_sign}{_fmt_num(net)} PLN",
            net_label,
            _tone(net),
            big=True,
            metric_key="pit38_income",
        )
        + _stat_card(
            "Section C 19% tax due",
            f"{_fmt_num(sec_c_tax)} PLN",
            f"tax base: {sec_c_base_rnd:,} PLN → {sec_c_tax_rnd:,} PLN rounded",
            "neg" if sec_c_tax > 0 else "pos",
            big=True,
        )
        + "</div>"
    )

    div_row = (
        "<h3 class='pit38-subhead'>Dividends &amp; foreign withholding tax (Podatek u źródła, Art. 30a)</h3>"
        "<div class='stat-grid pit38-grid'>"
        + _stat_card(
            "Gross dividends (Przychód)",
            f"{_fmt_num(div_gross)} PLN",
            f"{div_cnt} dividend payments at D−1 NBP",
            "neutral",
            big=True,
        )
        + _stat_card(
            "Polish 19% flat tax",
            f"{_fmt_num(div_pl19)} PLN",
            "19% statutory dividend tax before credit",
            "neutral",
            big=True,
        )
        + _stat_card(
            "Foreign WHT credit (Odliczenie)",
            f"{_fmt_num(div_wht_cred)} PLN",
            f"paid abroad: {_fmt_num(div_wht_paid)} PLN (capped at 19%)",
            "pos" if div_wht_cred > 0 else "neutral",
            big=True,
            metric_key="pit38_wht_credit",
        )
        + _stat_card(
            "Dividend tax to pay (Do dopłaty)",
            f"{_fmt_num(div_due)} PLN",
            f"statutory rounded: {div_due_rnd:,} PLN · net Polish surcharge",
            "neg" if div_due > 0 else "pos",
            big=True,
        )
        + "</div>"
    )
    return hero_row + sec_c_row + div_row


def _pit38_section_html(data: ReportData) -> str:
    pit = _ensure_pit38(data)
    payload = pit.to_payload()
    default_yr = pit.latest_year
    if default_yr is not None and str(default_yr) in payload["by_year"]:
        init_sum = payload["by_year"][str(default_yr)]
        init_label = f"{default_yr} YTD estimate" if init_sum.get("is_ytd") else str(default_yr)
    else:
        init_sum = payload["all_years_summary"]
        init_label = "All years"

    year_btns = []
    for yr in pit.available_years:
        yr_info = pit.by_year[yr]
        lbl = f"{yr} (YTD)" if yr_info.is_ytd else str(yr)
        active_cls = " active" if yr == default_yr else ""
        year_btns.append(
            f"<button type='button' class='filter-btn{active_cls}' data-pit-year='{yr}'>{lbl}</button>"
        )
    all_active = " active" if default_yr is None else ""
    year_btns.append(
        f"<button type='button' class='filter-btn{all_active}' data-pit-year='all'>All years</button>"
    )

    cards_html = _pit38_cards_for_summary(init_sum, init_label)

    return (
        "<section id='pit38' class='tab-panel' role='tabpanel'>"
        "<div class='panel-block' id='pit38-summary-panel'>"
        "<h2>Polish PIT-38 tax estimate</h2>"
        "<div class='interactive-toolbar pit38-toolbar'>"
        "<div class='filter-group' id='pit38-year-group'>"
        "<span class='toolbar-label'>Tax year:</span>"
        f"{''.join(year_btns)}"
        "</div>"
        "<div class='custom-bench-form'>"
        "<button type='button' id='export-pit38-csv' class='filter-btn'>Download PIT-38 CSV</button>"
        "</div>"
        "</div>"
        f"<div id='pit38-cards-wrap'>{cards_html}</div>"
        "<p class='pit38-disclaimer'>Verify the estimate against your PIT-8C before filing.</p>"
        "</div>"
        "</section>"
    )


def _metric_popover_html(generated: str, data_notice: str) -> str:
    return (
        "<div id='metric-backdrop' class='metric-backdrop' hidden></div>"
        "<div id='metric-popover' class='metric-popover metric-popover-short' role='dialog' "
        "aria-modal='false' aria-labelledby='metric-popover-title' tabindex='-1' hidden>"
        "<div class='metric-popover-header'>"
        "<div>"
        "<div class='metric-popover-eyebrow'>Indicator</div>"
        "<h4 id='metric-popover-title' class='metric-popover-title'></h4>"
        "</div>"
        "<button type='button' id='metric-popover-close' class='metric-popover-close' "
        "aria-label='Close indicator summary'>×</button>"
        "</div>"
        "<p id='metric-popover-summary' class='metric-popover-summary'></p>"
        "<div class='metric-popover-current'>"
        "<span class='metric-popover-kicker'>This portfolio</span>"
        "<strong id='metric-popover-value'></strong>"
        "</div>"
        "<button type='button' id='metric-popover-learn' class='metric-learn-btn'>Learn more</button>"
        "</div>"
        "<div id='indicator-guide' class='indicator-guide' hidden>"
        "<div class='guide-topbar'>"
        "<button type='button' id='guide-back' class='guide-back'>← Back</button>"
        "<div class='guide-nav'>"
        "<button type='button' id='guide-prev' class='guide-nav-btn'>Previous</button>"
        "<label class='guide-jump-label'>Indicator"
        "<select id='guide-jump'></select>"
        "</label>"
        "<button type='button' id='guide-next' class='guide-nav-btn'>Next</button>"
        "</div>"
        "</div>"
        "<article class='guide-article'>"
        "<p class='guide-kicker'>Indicator guide</p>"
        "<h2 id='guide-title'></h2>"
        "<p id='guide-summary' class='guide-summary'></p>"
        "<div class='guide-current'><span>This portfolio</span><strong id='guide-value'></strong></div>"
        "<section><h3>What it measures</h3><p id='guide-explanation'></p></section>"
        "<section><h3>Formula</h3><div id='guide-formula' class='guide-formula'></div></section>"
        "<section><h3>Calculation for this portfolio</h3><ol id='guide-steps' class='guide-steps'></ol></section>"
        "<section><h3>Simple example</h3><p id='guide-example'></p></section>"
        "<section><h3>Reference ranges</h3><p id='guide-range-note' class='guide-range-note'></p>"
        "<div id='guide-ranges' class='metric-ranges-list'></div></section>"
        "</article>"
        "</div>"
        "<div id='about-popover' class='metric-popover about-popover' role='dialog' "
        "aria-modal='false' aria-labelledby='about-popover-title' tabindex='-1' hidden>"
        "<div class='metric-popover-header'>"
        "<div>"
        "<div class='metric-popover-eyebrow'>Report metadata</div>"
        f"<h4 id='about-popover-title' class='metric-popover-title'>XTB Portfolio Tracker v{__version__}</h4>"
        "</div>"
        "<button type='button' id='about-popover-close' class='metric-popover-close' "
        "aria-label='Close about dialog'>×</button>"
        "</div>"
        "<div class='metric-popover-section'>"
        "<div class='metric-popover-kicker'>Last generated (Poland)</div>"
        f"<p id='live-generated'>{html_lib.escape(generated)}</p>"
        "</div>"
        "<div class='metric-popover-section'>"
        "<div class='metric-popover-kicker'>Data sources</div>"
        f"<p id='about-data-notice'>{html_lib.escape(data_notice)}</p>"
        "</div>"
        "<div class='metric-popover-section metric-popover-example-box'>"
        "<div class='metric-popover-kicker'>Disclaimer</div>"
        "<p>For educational portfolio analysis only; not investment, legal, or tax advice.</p>"
        "</div>"
        "</div>"
        "<div id='chart-hover-card' class='chart-hover-card' hidden aria-hidden='true'></div>"
    )


_DESIGN_CSS = """
:root {
  --bg: #080a0f;
  --surface: #0e1118;
  --card: #121621;
  --card-hover: #171c2b;
  --card-inner: #0b0e15;
  --border: rgba(255, 255, 255, 0.075);
  --border-strong: rgba(255, 255, 255, 0.15);
  --accent: #6366f1;
  --accent-light: #818cf8;
  --font-sans: 'Segoe UI Variable Display', 'Segoe UI Variable', 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
  --font-mono: 'Cascadia Mono', 'SFMono-Regular', Consolas, ui-monospace, monospace;
}
body {
  background:
    radial-gradient(ellipse 70% 38% at 12% -6%, rgba(16, 185, 129, 0.07) 0%, transparent 58%),
    radial-gradient(ellipse 65% 36% at 88% -4%, rgba(99, 102, 241, 0.07) 0%, transparent 55%),
    var(--bg);
}
.hero-title-group h1 { letter-spacing: -0.03em; }
.panel-block {
  background: linear-gradient(180deg, rgba(18, 22, 33, 0.86) 0%, rgba(14, 17, 24, 0.94) 100%);
  border: 1px solid var(--border);
  border-radius: 20px;
  padding: 22px 24px;
  margin-top: 18px;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.045), 0 16px 36px -22px rgba(0, 0, 0, 0.85);
}
.panel-block h2 {
  color: #f4f4f5;
  letter-spacing: -0.025em;
  text-align: left;
  font-size: 16px;
  font-weight: 600;
  margin: 0 0 14px;
}
.stat {
  border-radius: 16px;
  border: 1px solid var(--border);
  background: linear-gradient(180deg, rgba(22, 27, 40, 0.9) 0%, rgba(16, 20, 30, 0.95) 100%);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.045), 0 10px 24px -16px rgba(0, 0, 0, 0.78);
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
  grid-template-columns: repeat(3, minmax(0, 1fr));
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
  padding: 20px 22px;
  border-radius: 18px;
  border-color: rgba(255, 255, 255, 0.11);
  background: linear-gradient(180deg, rgba(26, 32, 48, 0.94) 0%, rgba(16, 20, 31, 0.98) 100%);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.075), 0 18px 34px -20px rgba(0, 0, 0, 0.9);
}
.stat.kpi-hero.kpi-nav {
  background:
    radial-gradient(ellipse 85% 90% at 0% 0%, rgba(16, 185, 129, 0.14) 0%, transparent 65%),
    linear-gradient(180deg, rgba(24, 31, 45, 0.96) 0%, rgba(15, 19, 29, 0.98) 100%);
  border-color: rgba(16, 185, 129, 0.26);
}
.stat.kpi-hero.stat-pos {
  background:
    radial-gradient(ellipse 85% 90% at 0% 0%, rgba(16, 185, 129, 0.12) 0%, transparent 62%),
    linear-gradient(180deg, rgba(24, 30, 44, 0.95) 0%, rgba(15, 19, 29, 0.98) 100%);
  border-color: rgba(16, 185, 129, 0.22);
}
.stat.kpi-hero.stat-neg {
  background:
    radial-gradient(ellipse 85% 90% at 0% 0%, rgba(244, 63, 94, 0.12) 0%, transparent 62%),
    linear-gradient(180deg, rgba(25, 28, 42, 0.95) 0%, rgba(16, 18, 28, 0.98) 100%);
  border-color: rgba(244, 63, 94, 0.22);
}
.stat.kpi-hero .stat-label-row {
  width: 100%;
  justify-content: space-between;
}
.stat.kpi-hero .stat-label {
  font-size: 12px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: #a1a1aa;
}
.stat.kpi-hero .stat-value {
  font-size: clamp(24px, 2.25vw, 33px);
  font-weight: 700;
  letter-spacing: -0.03em;
  line-height: 1.16;
  margin: 10px 0 6px;
}
.stat.kpi-hero .stat-sub {
  font-size: 12.5px;
  color: #8b949e;
}
.stat.kpi-secondary {
  padding: 14px 18px;
  border-radius: 14px;
  background: rgba(15, 19, 28, 0.72);
  border-color: rgba(255, 255, 255, 0.065);
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.035);
}
.stat.kpi-secondary .stat-label-row {
  width: 100%;
  justify-content: space-between;
}
.stat.kpi-secondary .stat-label {
  font-size: 12px;
  color: #8b949e;
}
.stat.kpi-secondary .stat-value {
  font-size: 19px;
  font-weight: 650;
  margin: 6px 0 3px;
}
.stat.kpi-secondary .stat-sub {
  font-size: 12px;
  color: #71717a;
}
.stat-grid.risk-primary,
.stat-grid.risk-secondary,
.stat-grid.deposits-kpis-grid,
.stat-grid.pit38-grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 12px;
  margin: 0;
}
.stat-grid.risk-primary .stat,
.stat-grid.risk-secondary .stat,
.stat-grid.deposits-kpis-grid .stat,
.stat-grid.pit38-grid .stat,
.stat-grid.attribution .stat {
  max-width: none;
  min-width: 0;
  width: 100%;
  text-align: left;
  align-items: flex-start;
  padding: 16px 18px;
}
.stat-grid.attribution {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
  margin: 0 0 16px;
}
.stat-grid.risk-primary .stat-label-row,
.stat-grid.risk-secondary .stat-label-row,
.stat-grid.pit38-grid .stat-label-row,
.stat-grid.attribution .stat-label-row {
  width: 100%;
  justify-content: space-between;
}
.stat.stat-featured {
  background:
    radial-gradient(ellipse 85% 90% at 0% 0%, rgba(16, 185, 129, 0.12) 0%, transparent 62%),
    linear-gradient(180deg, rgba(24, 31, 45, 0.95) 0%, rgba(15, 19, 29, 0.98) 100%);
  border-color: rgba(16, 185, 129, 0.24);
}
.details-drawer {
  margin-top: 14px;
  border: 1px solid var(--border);
  border-radius: 14px;
  background: rgba(10, 13, 20, 0.65);
  overflow: hidden;
  transition: border-color 0.18s ease, background 0.18s ease;
}
.details-drawer:hover {
  border-color: var(--border-strong);
}
.details-drawer[open] {
  border-color: rgba(129, 140, 248, 0.28);
  background: rgba(12, 16, 25, 0.78);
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
  color: #d4d4d8;
  font-size: 13px;
  font-weight: 600;
}
.details-drawer-summary::-webkit-details-marker { display: none; }
.details-drawer-summary:hover { color: #ffffff; }
.drawer-meta {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}
.drawer-count {
  font-size: 11.5px;
  font-weight: 600;
  color: #a1a1aa;
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid rgba(255, 255, 255, 0.08);
  border-radius: 999px;
  padding: 2px 9px;
}
.drawer-chevron {
  font-size: 12px;
  color: #8b949e;
  transition: transform 0.2s ease, color 0.15s ease;
}
.details-drawer[open] .drawer-chevron {
  transform: rotate(180deg);
  color: #f4f4f5;
}
.details-drawer-body {
  padding: 2px 14px 14px;
}
.details-drawer-body .stat {
  background: rgba(18, 22, 33, 0.85);
  padding: 14px 16px;
}
.details-drawer-body .stat .stat-value {
  font-size: 18px;
}
.chart {
  position: relative;
  border-radius: 16px;
  background: #0b0e16;
  border: 1px solid rgba(255, 255, 255, 0.065);
  padding: 16px 16px 10px;
  margin: 14px 0 0;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.03);
  transition: border-color 0.2s ease, box-shadow 0.2s ease;
}
.chart.is-zoom-active {
  border-color: rgba(99, 102, 241, 0.65);
  box-shadow: 0 0 0 1px rgba(99, 102, 241, 0.22), 0 16px 36px -16px rgba(99, 102, 241, 0.28);
}
.chart-header {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 16px;
  padding: 2px 8px 12px;
  margin-bottom: 4px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.05);
}
.chart-heading {
  padding: 0;
  text-align: left;
}
.chart-heading h3 {
  margin: 0;
  font-size: 15.5px;
  font-weight: 600;
  letter-spacing: -0.015em;
  line-height: 1.35;
  color: #f4f4f5;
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
  background: rgba(8, 10, 15, 0.85);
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
  color: #8b949e;
  transition: background 0.15s ease, color 0.15s ease, border-color 0.15s ease;
}
.chart-actions button {
  background: rgba(255, 255, 255, 0.045);
  border-color: var(--border);
  color: #d4d4d8;
  border-radius: 8px;
  padding: 5px 11px;
}
.chart-controls button:hover {
  background: rgba(255, 255, 255, 0.08);
  color: #ffffff;
}
.chart-controls button.active {
  background: rgba(255, 255, 255, 0.13);
  color: #ffffff;
  border-color: rgba(255, 255, 255, 0.12);
}
.search-input:focus { outline: 2px solid var(--accent-light); outline-offset: 2px; }
button:focus-visible, a:focus-visible, summary:focus-visible { outline: 2px solid var(--accent-light); outline-offset: 2px; }
.bench-feedback { min-height: 20px; color: #c4b5fd; }
.js-plotly-plot .plotly .modebar { display: none !important; }
.status-pill {
  display: inline-flex;
  align-items: center;
  padding: 2px 9px;
  border-radius: 999px;
  font-size: 11.5px;
  font-weight: 600;
  letter-spacing: 0.01em;
}
.status-pill.is-open {
  background: rgba(16, 185, 129, 0.14);
  color: #34d399;
  border: 1px solid rgba(16, 185, 129, 0.28);
}
.status-pill.is-partial {
  background: rgba(245, 158, 11, 0.14);
  color: #fbbf24;
  border: 1px solid rgba(245, 158, 11, 0.28);
}
.status-pill.is-closed {
  background: rgba(161, 161, 170, 0.12);
  color: #a1a1aa;
  border: 1px solid rgba(161, 161, 170, 0.22);
}
@media (max-width: 1020px) {
  .stat-grid.kpi-hero-row,
  .stat-grid.kpi-secondary-row,
  .stat-grid.attribution { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .stat-grid.risk-primary,
  .stat-grid.risk-secondary,
  .stat-grid.deposits-kpis-grid,
  .stat-grid.pit38-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
}
@media (max-width: 700px) {
  .stat-grid.kpi-hero-row,
  .stat-grid.kpi-secondary-row,
  .stat-grid.risk-primary,
  .stat-grid.risk-secondary,
  .stat-grid.deposits-kpis-grid,
  .stat-grid.pit38-grid,
  .stat-grid.attribution { grid-template-columns: 1fr; }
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
  --bg: #080a0f;
  --surface: #0e1118;
  --card: #121621;
  --card-hover: #171c2b;
  --card-inner: #0b0e15;
  --border: rgba(255, 255, 255, 0.075);
  --border-strong: rgba(255, 255, 255, 0.15);
  --text: #f4f4f5;
  --muted: #8b949e;
  --pos: #10b981;
  --pos-bg: rgba(16, 185, 129, 0.12);
  --neg: #f43f5e;
  --neg-bg: rgba(244, 63, 94, 0.12);
  --accent: #6366f1;
  --accent-light: #818cf8;
  --accent-glow: rgba(99, 102, 241, 0.16);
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
  width: 28px;
  height: 28px;
  border-radius: 8px;
  background: linear-gradient(135deg, rgba(16, 185, 129, 0.22) 0%, rgba(99, 102, 241, 0.24) 100%);
  border: 1px solid rgba(16, 185, 129, 0.35);
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: #34d399;
  flex-shrink: 0;
}
.hero-title-group h1 {
  margin: 0;
  font-size: clamp(22px, 2.4vw, 26px);
  font-weight: 700;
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
  color: #d4d4d8;
  font-weight: 600;
  font-family: var(--font-sans);
  font-variant-numeric: tabular-nums;
}
.meta-sep {
  color: rgba(255, 255, 255, 0.16);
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
  background: var(--surface);
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 3px;
  gap: 2px;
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
  color: var(--muted);
  font-family: var(--font-sans);
  font-size: 11.5px;
  font-weight: 600;
  padding: 5px 10px;
  border-radius: 7px;
  cursor: pointer;
  transition: all 0.15s ease;
  text-decoration: none;
}
.currency-btn:hover { color: var(--text); }
.currency-btn.active {
  background: rgba(255, 255, 255, 0.12);
  color: #ffffff;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.12);
}

/* Live Stats Toggle Button */
.live-trigger {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  background: var(--surface);
  border: 1px solid var(--border);
  color: #e4e4e7;
  border-radius: 10px;
  padding: 7px 13px;
  font-size: 12px;
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
  transition: border-color 0.15s ease, background 0.15s ease, transform 0.15s ease;
}
.live-trigger.is-on {
  border-color: rgba(16, 185, 129, 0.32);
  background: rgba(16, 185, 129, 0.08);
}
.live-trigger.is-off {
  border-color: rgba(244, 63, 94, 0.32);
  background: rgba(244, 63, 94, 0.08);
}
.live-trigger:hover:not(:disabled) { transform: translateY(-1px); }
.live-trigger:disabled { cursor: default; opacity: 0.9; }
.live-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  display: inline-block;
  flex-shrink: 0;
  background: #52525b;
  transition: background 0.15s ease, box-shadow 0.15s ease;
}
.live-dot.on {
  background: var(--pos);
  box-shadow: 0 0 8px rgba(16, 185, 129, 0.85);
}
.live-dot.off {
  background: var(--neg);
  box-shadow: 0 0 8px rgba(244, 63, 94, 0.75);
}

/* Sleek Segmented Navigation Dock */
.section-switcher-wrap {
  margin: 16px 0 18px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}
.nav-clouds {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  padding: 5px;
  background: rgba(14, 17, 24, 0.92);
  border: 1px solid var(--border);
  border-radius: 14px;
  box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.04);
}
.nav-cloud {
  appearance: none;
  position: relative;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  background: transparent;
  border: 1px solid transparent;
  border-radius: 10px;
  padding: 9px 15px;
  color: #a1a1aa;
  font-family: inherit;
  font-size: 13.5px;
  font-weight: 600;
  cursor: pointer;
  white-space: nowrap;
  transition: background 0.16s ease, color 0.16s ease, border-color 0.16s ease, box-shadow 0.16s ease;
}
.nav-cloud:hover {
  color: #f4f4f5;
  background: rgba(255, 255, 255, 0.05);
}
.nav-cloud.active {
  background: linear-gradient(180deg, rgba(34, 41, 61, 0.95) 0%, rgba(23, 28, 43, 0.98) 100%);
  color: #ffffff;
  border-color: rgba(255, 255, 255, 0.12);
  box-shadow: 0 6px 16px -8px rgba(0, 0, 0, 0.85), inset 0 1px 0 rgba(255, 255, 255, 0.09);
}
.nav-cloud.active::after {
  content: "";
  position: absolute;
  left: 14px;
  right: 14px;
  bottom: 0;
  height: 2px;
  border-radius: 2px;
  background: linear-gradient(90deg, #10b981, #818cf8);
}
.nav-icon {
  width: 15px;
  height: 15px;
  flex-shrink: 0;
  opacity: 0.72;
  transition: opacity 0.15s ease, color 0.15s ease;
}
.nav-cloud:hover .nav-icon,
.nav-cloud.active .nav-icon {
  opacity: 1;
  color: #34d399;
}
.cloud-title {
  font-size: 13.5px;
  font-weight: 600;
  letter-spacing: -0.01em;
}
.view-mode-btn {
  background: rgba(14, 17, 24, 0.9);
  border: 1px solid var(--border);
  color: #a1a1aa;
  border-radius: 10px;
  padding: 9px 14px;
  font-size: 12.5px;
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
  transition: color 0.15s ease, border-color 0.15s ease, background 0.15s ease;
}
.view-mode-btn:hover, .view-mode-btn.active {
  color: #ffffff;
  border-color: rgba(129, 140, 248, 0.45);
  background: rgba(99, 102, 241, 0.14);
}
@media (max-width: 820px) {
  .nav-clouds { width: 100%; }
  .nav-cloud { flex: 1 1 auto; justify-content: center; padding: 8px 10px; }
}

/* Tab Panels */
.tab-panel {
  display: none;
  animation: panelFadeIn 0.18s cubic-bezier(0.16, 1, 0.3, 1);
}
.tab-panel.active, body.show-all-sections .tab-panel { display: block; }
body.show-all-sections .tab-panel {
  margin-bottom: 42px;
  padding-bottom: 28px;
  border-bottom: 1px solid var(--border);
}
@keyframes panelFadeIn {
  from { opacity: 0; transform: translateY(4px); }
  to { opacity: 1; transform: translateY(0); }
}
.panel-block { margin: 20px 0; }
.panel-block:first-child { margin-top: 4px; }
h2 {
  font-size: 17px;
  font-weight: 650;
  margin: 0 0 12px;
  letter-spacing: -0.02em;
  text-wrap: balance;
}
h3 {
  font-size: 14.5px;
  font-weight: 600;
  margin: 22px 0 8px;
  color: #d4d4d8;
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
  transition: transform 0.16s ease, border-color 0.16s ease, background 0.16s ease;
}
.stat:hover {
  transform: translateY(-1px);
  border-color: var(--border-strong);
}
.stat-label {
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
}
.stat-value {
  font-family: var(--font-sans);
  font-variant-numeric: tabular-nums lining-nums;
  font-size: 20px;
  font-weight: 700;
  margin: 6px 0 3px;
  letter-spacing: -0.025em;
  color: #f8fafc;
}
.stat-big .stat-value { font-size: 23px; }
.stat-sub { color: #71717a; font-size: 12px; line-height: 1.35; }
.stat-pos .stat-value { color: #34d399; }
.stat-neg .stat-value { color: #fb7185; }

/* Interactive Controls Bar */
.interactive-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px 14px;
  margin: 14px 0 12px;
  padding: 10px 14px;
  background: rgba(11, 14, 21, 0.78);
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
  background: rgba(255, 255, 255, 0.035);
  border: 1px solid var(--border);
  color: #a1a1aa;
  border-radius: 8px;
  padding: 6px 11px;
  font-size: 12px;
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
  transition: all 0.15s ease;
}
.filter-btn:hover {
  color: #f4f4f5;
  border-color: var(--border-strong);
  background: rgba(255, 255, 255, 0.065);
}
.filter-btn.active {
  background: var(--accent);
  border-color: var(--accent);
  color: #ffffff;
  box-shadow: 0 4px 12px -4px rgba(99, 102, 241, 0.55);
}
.search-input {
  background: #080a0f;
  border: 1px solid var(--border);
  color: var(--text);
  border-radius: 8px;
  padding: 7px 12px;
  font-size: 12.5px;
  font-family: inherit;
  min-width: 220px;
  outline: none;
  transition: border-color 0.15s ease;
}
.search-input:focus { border-color: var(--accent-light); }
.custom-bench-form {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.preset-select {
  background: #080a0f;
  border: 1px solid var(--border);
  color: var(--text);
  border-radius: 8px;
  padding: 7px 11px;
  font-size: 12.5px;
  font-family: inherit;
  outline: none;
  cursor: pointer;
}
.preset-select:focus { border-color: var(--accent-light); }
.bench-add-btn {
  background: var(--accent);
  border: 1px solid var(--accent);
  color: #ffffff;
  border-radius: 8px;
  padding: 7px 13px;
  font-size: 12.5px;
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  white-space: nowrap;
  transition: background 0.15s ease, transform 0.15s ease;
}
.bench-add-btn:hover { background: #4f46e5; }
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
  background: #0c0f17;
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
  background: rgba(18, 22, 33, 0.9);
  color: #8b949e;
  font-weight: 600;
  font-size: 11.5px;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  border-bottom: 1px solid var(--border);
  cursor: pointer;
  user-select: none;
  transition: color 0.15s ease;
}
table.data th:hover { color: #f4f4f5; }
table.data td {
  border-bottom: 1px solid rgba(255, 255, 255, 0.045);
  color: #e4e4e7;
}
table.data tr:last-child td { border-bottom: none; }
table.data tbody tr { transition: background 0.12s ease; }
table.data tbody tr:hover { background: rgba(255, 255, 255, 0.03); }
table.data td.val-pos { color: #34d399; font-weight: 600; font-family: var(--font-sans); font-variant-numeric: tabular-nums; }
table.data td.val-neg { color: #fb7185; font-weight: 600; font-family: var(--font-sans); font-variant-numeric: tabular-nums; }

@keyframes statFlash {
  0% { background-color: rgba(99, 102, 241, 0.18); border-color: rgba(129, 140, 248, 0.5); }
  100% { background-color: var(--card); border-color: var(--border); }
}
@keyframes cellFlash {
  0% { background-color: rgba(99, 102, 241, 0.18); }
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
  border: 1px solid rgba(255, 255, 255, 0.14);
  background: rgba(255, 255, 255, 0.04);
  color: #a1a1aa;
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
  border-color: var(--accent-light);
  color: #ffffff;
  transform: scale(1.06);
}
.metric-backdrop {
  position: fixed;
  inset: 0;
  background: rgba(4, 6, 10, 0.68);
  backdrop-filter: blur(4px);
  z-index: 1190;
}
.metric-popover {
  position: fixed;
  z-index: 1200;
  width: min(420px, calc(100vw - 28px));
  background: #131722;
  border: 1px solid rgba(255, 255, 255, 0.13);
  border-radius: 16px;
  padding: 18px 20px;
  box-shadow: 0 24px 52px rgba(0, 0, 0, 0.78), inset 0 1px 0 rgba(255, 255, 255, 0.07);
  text-align: left;
  color: var(--text);
}
.metric-popover.is-pinned { border-color: rgba(129, 140, 248, 0.5); }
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
  color: #818cf8;
  margin-bottom: 2px;
}
.metric-popover-title {
  margin: 0;
  font-size: 15.5px;
  font-weight: 700;
  color: #f8fafc;
  line-height: 1.3;
}
.metric-popover-close {
  appearance: none;
  background: rgba(255, 255, 255, 0.06);
  border: 1px solid var(--border);
  color: #a1a1aa;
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
.metric-popover-close:hover { background: rgba(255, 255, 255, 0.12); color: #ffffff; }

/* About Button, Hover Card, Popover, Indicator Guide, Collapsible Table Bar */
.about-trigger {
  appearance: none;
  display: inline-flex;
  align-items: center;
  gap: 6px;
  background: var(--surface);
  border: 1px solid var(--border);
  color: #a1a1aa;
  border-radius: 10px;
  padding: 7px 12px;
  font-size: 12px;
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  transition: color 0.15s ease, border-color 0.15s ease, background 0.15s ease;
}
.about-trigger:hover,
.about-trigger[aria-expanded="true"] {
  color: #ffffff;
  border-color: var(--border-strong);
  background: rgba(255, 255, 255, 0.06);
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
  background: rgba(15, 18, 28, 0.94);
  backdrop-filter: blur(14px);
  border: 1px solid rgba(255, 255, 255, 0.13);
  border-radius: 13px;
  padding: 11px 14px;
  box-shadow: 0 22px 44px rgba(0, 0, 0, 0.82), inset 0 1px 0 rgba(255, 255, 255, 0.08);
  color: #f4f4f5;
}
.chc-header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  padding-bottom: 7px;
  margin-bottom: 7px;
  border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}
.chc-date {
  font-family: var(--font-sans);
  font-variant-numeric: tabular-nums;
  font-size: 12.5px;
  font-weight: 700;
  color: #ffffff;
}
.chc-badge {
  font-size: 10px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: #818cf8;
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
  background: rgba(16, 185, 129, 0.09);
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
  color: #d4d4d8;
  font-weight: 500;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.chc-row.is-portfolio .chc-name {
  color: #ffffff;
  font-weight: 650;
}
.chc-val {
  font-family: var(--font-sans);
  font-size: 12.5px;
  font-weight: 700;
  text-align: right;
  font-variant-numeric: tabular-nums;
  color: #f8fafc;
}
.chc-val.is-pos { color: #34d399; }
.chc-val.is-neg { color: #fb7185; }
.metric-popover-short { width: min(356px, calc(100vw - 28px)); }
.metric-popover-summary {
  margin: 0 0 12px;
  color: #d4d4d8;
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
  background: rgba(16, 185, 129, 0.08);
  border: 1px solid rgba(16, 185, 129, 0.24);
  margin-bottom: 12px;
}
.metric-popover-current strong, .guide-current strong {
  font-family: var(--font-sans);
  font-variant-numeric: tabular-nums;
  font-size: 16px;
  font-weight: 700;
  color: #ecfdf5;
}
.metric-learn-btn, .guide-nav-btn, .guide-back {
  appearance: none;
  border-radius: 10px;
  font-family: inherit;
  font-weight: 600;
  cursor: pointer;
}
.metric-learn-btn {
  width: 100%;
  border: 1px solid rgba(129, 140, 248, 0.45);
  background: rgba(99, 102, 241, 0.16);
  color: #e0e7ff;
  padding: 9px 12px;
  font-size: 13px;
  transition: background 0.15s ease;
}
.metric-learn-btn:hover { background: rgba(99, 102, 241, 0.28); }
.indicator-guide {
  position: fixed;
  inset: 0;
  z-index: 1400;
  overflow: auto;
  background: #080a0f;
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
  background: rgba(8, 10, 15, 0.92);
  backdrop-filter: blur(10px);
  border-bottom: 1px solid var(--border);
}
.guide-back, .guide-nav-btn {
  border: 1px solid var(--border);
  background: var(--surface);
  color: var(--text);
  padding: 7px 13px;
  font-size: 13px;
}
.guide-back:hover, .guide-nav-btn:hover { border-color: var(--border-strong); background: var(--card); }
.guide-nav { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
.guide-jump-label { display: flex; flex-direction: column; gap: 3px; font-size: 11px; color: var(--muted); }
.guide-jump-label select {
  min-width: 220px;
  background: var(--card);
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
  color: #34d399;
  font-weight: 700;
}
.guide-article h2 { margin: 0 0 8px; font-size: 28px; letter-spacing: -0.03em; text-align: left; }
.guide-summary { margin: 0 0 18px; font-size: 15.5px; line-height: 1.5; color: #a1a1aa; }
.guide-article h3 { margin: 24px 0 8px; font-size: 14.5px; color: #e4e4e7; text-align: left; }
.guide-article section p { margin: 0; line-height: 1.6; color: #d4d4d8; }
.guide-formula {
  overflow-x: auto;
  overflow-y: visible;
  text-align: center;
  padding: 20px 14px;
  border-radius: 14px;
  background: #0e111a;
  border: 1px solid var(--border);
  font-size: 20px;
}
.guide-formula mjx-container, .guide-formula svg {
  color: #f8fafc !important;
  overflow: visible !important;
  max-width: none;
}
.guide-steps { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; gap: 8px; }
.guide-step {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 6px 16px;
  padding: 12px 14px;
  border-radius: 12px;
  background: rgba(18, 22, 33, 0.78);
  border: 1px solid var(--border);
}
.guide-step.is-result {
  border-color: rgba(16, 185, 129, 0.42);
  background: rgba(16, 185, 129, 0.09);
}
.guide-step b { display: block; color: #f4f4f5; }
.guide-step span { color: #8b949e; font-size: 13px; line-height: 1.4; }
.guide-step em {
  font-style: normal;
  font-family: var(--font-sans);
  font-variant-numeric: tabular-nums;
  font-weight: 700;
  color: #f4f4f5;
  white-space: nowrap;
}
.guide-range-note { margin: 0 0 8px !important; color: #8b949e !important; font-size: 13px; }
.metric-range-item.is-active {
  outline: 1px solid rgba(16, 185, 129, 0.55);
  background: rgba(16, 185, 129, 0.1);
}
.metric-range-you {
  display: inline-block;
  margin-left: 8px;
  padding: 1px 7px;
  border-radius: 999px;
  background: rgba(16, 185, 129, 0.18);
  color: #a7f3d0;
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
  background: rgba(14, 17, 24, 0.9);
  border-top: 1px solid var(--border);
  font-size: 12.5px;
  color: var(--muted);
}
.table-row-count b { color: var(--text); font-variant-numeric: tabular-nums; }
.table-expand-btn {
  appearance: none;
  background: rgba(255, 255, 255, 0.05);
  border: 1px solid var(--border-strong);
  color: #e4e4e7;
  border-radius: 8px;
  padding: 5px 12px;
  font-size: 12px;
  font-weight: 600;
  font-family: inherit;
  cursor: pointer;
  transition: background 0.15s ease, color 0.15s ease, border-color 0.15s ease;
}
.table-expand-btn:hover { background: rgba(255, 255, 255, 0.11); color: #ffffff; }
table.data th[data-sort-dir="asc"]::after { content: " ↑"; color: var(--accent-light); }
table.data th[data-sort-dir="desc"]::after { content: " ↓"; color: var(--accent-light); }
.metric-popover-section { margin-top: 10px; }
.metric-popover-section p { margin: 4px 0 0; font-size: 13px; line-height: 1.55; color: #d4d4d8; }
.metric-popover-kicker {
  font-size: 10.5px;
  font-weight: 700;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  color: #8b949e;
}
.metric-popover-example-box {
  background: rgba(255, 255, 255, 0.03);
  border-left: 3px solid var(--accent-light);
  border-radius: 6px 10px 10px 6px;
  padding: 8px 12px;
}
.metric-popover-example-box p { color: #e4e4e7; font-size: 12.5px; }
.metric-ranges-list { display: flex; flex-direction: column; gap: 6px; margin-top: 6px; }
.metric-range-item {
  display: flex;
  align-items: baseline;
  gap: 10px;
  font-size: 12.5px;
  padding: 7px 10px;
  border-radius: 8px;
  background: rgba(255, 255, 255, 0.03);
}
.metric-range-band {
  font-family: var(--font-sans);
  font-variant-numeric: tabular-nums;
  font-weight: 700;
  font-size: 12px;
  min-width: 118px;
  flex-shrink: 0;
}
.metric-range-pos .metric-range-band { color: #34d399; }
.metric-range-neutral .metric-range-band { color: #fbbf24; }
.metric-range-neg .metric-range-band { color: #fb7185; }
.metric-range-meaning { color: #d4d4d8; line-height: 1.4; }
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
  color: var(--muted);
  font-size: 12px;
  font-weight: 600;
  white-space: nowrap;
}
.dep-scope-banner {
  text-align: left;
  font-size: 12.5px;
  color: #d4d4d8;
  background: rgba(16, 185, 129, 0.06);
  border: 1px solid rgba(16, 185, 129, 0.18);
  border-radius: 9px;
  padding: 7px 12px;
}
tr.clickable-row { cursor: pointer; }
tr.clickable-row.is-selected { background: rgba(99, 102, 241, 0.14) !important; }
.pit38-toolbar { justify-content: space-between; }
.pit38-hero-grid {
  display: flex;
  justify-content: center;
  margin: 16px auto 12px;
}
.pit38-total-card {
  min-width: min(460px, 100%);
  max-width: 580px;
  align-items: center !important;
  text-align: center !important;
  padding: 22px 26px !important;
  background:
    radial-gradient(ellipse 85% 90% at 50% 0%, rgba(99, 102, 241, 0.16) 0%, transparent 68%),
    linear-gradient(180deg, rgba(24, 30, 46, 0.96) 0%, rgba(14, 18, 28, 0.98) 100%) !important;
  border-color: rgba(129, 140, 248, 0.36) !important;
}
.pit38-total-card .stat-label-row { justify-content: center; }
.pit38-total-card .stat-value { font-size: clamp(26px, 2.4vw, 34px); }
.pit38-subhead {
  margin: 20px 0 10px;
  font-size: 13px;
  font-weight: 650;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: #a1a1aa;
  text-align: left;
}
.pit38-disclaimer {
  color: #71717a;
  font-size: 12px;
  line-height: 1.5;
  text-align: left;
  margin: 16px 0 0;
}
"""


def _now_warsaw() -> datetime:
    """Current report-generation timestamp in Polish local time (Europe/Warsaw, DST-safe)."""
    return datetime.now(ZoneInfo("Europe/Warsaw"))


def build_live_payload(
    data: ReportData, custom_tickers: list[str] | None = None
) -> dict[str, object]:
    """Build live HTML fragments and metadata for in-place DOM updates."""
    now_ts = _now_warsaw()
    tz_abbr = now_ts.tzname() or "CET"
    now_str = f"{now_ts.strftime('%H:%M:%S')} {tz_abbr}"
    generated_str = f"{now_ts.strftime('%Y-%m-%d %H:%M:%S')} {tz_abbr}"
    figures = report_figures(data)
    return {
        "currency": data.currency,
        "as_of": f"{data.measures.as_of} ({now_str})",
        "time_label": now_str,
        "period_days": f"{data.measures.period_days} days",
        "generated": generated_str,
        "charts": {
            key: json.loads(_report_figure(fig, key).to_json()) for key, fig in figures.items()
        },
        "chart_headings": {key: _chart_heading(fig) for key, fig in figures.items()},
        "custom_benchmarks": [
            build_custom_benchmark_payload(data.accounts, data.nav, ticker, data.currency)
            for ticker in (custom_tickers or [])
        ],
        "kpi_html": _kpi_section(data),
        "attribution_html": _attribution_section(data.attribution),
        "conversion_html": _conversion_summary_section(
            data.conversion_stats, data.conversion_losses
        ),
        "income_html": _income_table(data.income),
        "risk_html": _risk_cards_html(data.risk, data.trade_stats),
        "company_pnl_html": _table_html(format_company_pnl_table(data.company_pnl, data.currency)),
    }


def report_figures(data: ReportData) -> dict[str, go.Figure]:
    return {
        "chart-nav": plot_nav_with_deposits(data.nav, data.currency),
        "chart-deposits": plot_monthly_deposits(_ensure_deposit_ops(data), data.currency),
        "chart-monthly": plot_monthly_returns_heatmap(data.twr_returns, data.currency),
        "chart-benchmark": build_return_comparison_figure(data.nav, data.benchmarks, data.currency),
        "chart-pnl": plot_company_pnl(data.company_pnl, data.currency),
        "chart-holdings": plot_holdings_allocation(data.positions),
        "chart-currency": plot_currency_allocation(data.positions),
        "chart-sector": plot_sector_allocation(data.sector_alloc),
    }


_LIVE_SCRIPT = """
<script>
(function() {
  const CURRENCY = __CURRENCY_JSON__;
  const IS_DEMO = __DEMO_JSON__;
  const PRELOADED_BENCHMARKS = __CUSTOM_BENCHMARKS_JSON__;
  const METRIC_DEFINITIONS = __METRIC_DEFINITIONS_JSON__;
  const INDICATOR_GUIDES = __INDICATOR_GUIDES_JSON__;
  const DEPOSITS_DATA = __DEPOSITS_JSON__;
  const PIT38_DATA = __PIT38_JSON__;
  const POLL_INTERVAL_MS = 5000;
  const EXTRA_COLORS = ['#f472b6', '#a3e635', '#fb923c', '#818cf8', '#2dd4bf', '#e879f9', '#38bdf8', '#facc15'];
  let extraColorIdx = 0;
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

  function activateSection(sectionId) {
    hideHoverCard();
    deactivateActiveChart();
    document.body.classList.remove('show-all-sections');
    const showAllBtn = document.getElementById('btn-show-all');
    if (showAllBtn) showAllBtn.classList.remove('active');

    const panels = document.querySelectorAll('.tab-panel');
    const clouds = document.querySelectorAll('.nav-cloud');
    panels.forEach(function(panel) {
      panel.classList.toggle('active', panel.id === sectionId);
    });
    clouds.forEach(function(cloud) {
      const active = cloud.getAttribute('data-target') === sectionId;
      cloud.classList.toggle('active', active);
      cloud.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    try {
      history.replaceState(null, '', '#' + sectionId);
    } catch (e) {}
    requestAnimationFrame(function() {
      const activePanel = document.getElementById(sectionId);
      resizeVisiblePlots(activePanel);
    });
  }

  function toggleShowAll() {
    hideHoverCard();
    deactivateActiveChart();
    const showingAll = document.body.classList.toggle('show-all-sections');
    const showAllBtn = document.getElementById('btn-show-all');
    if (showAllBtn) showAllBtn.classList.toggle('active', showingAll);
    requestAnimationFrame(function() {
      resizeVisiblePlots(document);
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
          oldCard.className = newCard.className;
          oldCard.innerHTML = newCard.innerHTML;
          oldCard.classList.remove('live-updated');
          void oldCard.offsetWidth;
          oldCard.classList.add('live-updated');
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
    if (IS_DEMO) { badge.disabled = true; text.textContent = 'Offline synthetic demo'; dot.classList.remove('on'); return; }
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
      text.textContent = lastTime ? 'Live updates: ON · ' + lastTime : 'Live updates: ON';
    } else {
      badge.classList.add('is-off');
      badge.classList.remove('is-on');
      dot.classList.add('off');
      dot.classList.remove('on');
      text.textContent = 'Live updates: OFF';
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
        for (const [id, figure] of Object.entries(payload.charts || {})) {
          const gd = document.getElementById(id);
          if (!gd || !window.Plotly) continue;
          const chartBox = gd.closest('.chart');
          const isZoomOn = Boolean(chartBox && chartBox.classList.contains('is-zoom-active'));
          const heading = chartBox ? chartBox.querySelector('.chart-heading') : null;
          if (heading && payload.chart_headings && payload.chart_headings[id]) heading.outerHTML = payload.chart_headings[id];
          const traces = figure.data;
          if (id === 'chart-benchmark') {
            const extra = gd.data.slice(figure.data.length);
            figure.data.forEach((trace, i) => { if (gd.data[i]) trace.visible = gd.data[i].visible; });
            traces.push(...extra);
          }
          const nextCtx = Object.assign({}, gd._context || {}, { scrollZoom: isZoomOn });
          const nextLayout = Object.assign({}, figure.layout, {width: null, autosize: true});
          gd.__resetView = chartResetSettings(nextLayout);
          if (isZoomOn && nextLayout.xaxis && nextLayout.yaxis) {
            nextLayout.xaxis.fixedrange = false;
            nextLayout.yaxis.fixedrange = false;
            nextLayout.dragmode = nextLayout.dragmode || 'zoom';
          }
          await window.Plotly.react(gd, traces, nextLayout, nextCtx);
        }
        for (const custom of payload.custom_benchmarks || []) {
          const btn = document.querySelector('[data-bench-key="' + custom.key + '"]');
          if (btn) await window.Plotly.restyle('chart-benchmark', {x: [custom.x], y: [custom.y], name: custom.trace_name, meta: [custom.label]}, [Number(btn.dataset.benchTrace)]);
        }
        updateContainerInPlace('live-kpi', payload.kpi_html);
        updateContainerInPlace('live-attribution', payload.attribution_html);
        updateContainerInPlace('live-conversion', payload.conversion_html);
        updateContainerInPlace('live-income', payload.income_html);
        updateContainerInPlace('live-risk', payload.risk_html);
        updateContainerInPlace('live-company-pnl', payload.company_pnl_html);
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

        await window.Plotly.addTraces(gd, {
        x: data.x,
        y: data.y,
        name: data.trace_name,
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
      if (Array.isArray(color) && color.length) return color[Math.min(idx, color.length - 1)] || '#38bdf8';
      return '#38bdf8';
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
          color: Number(z) >= 0 ? '#10b981' : '#f43f5e',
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

    // 6-Section Cloud Navigation
    document.querySelectorAll('.nav-cloud').forEach(function(cloud) {
      cloud.addEventListener('click', function() {
        const target = cloud.getAttribute('data-target');
        if (target) activateSection(target);
      });
    });

    const showAllBtn = document.getElementById('btn-show-all');
    if (showAllBtn) {
      showAllBtn.addEventListener('click', toggleShowAll);
    }

    const hash = (window.location.hash || '').replace('#', '');
    if (['overview', 'deposits', 'benchmarks', 'holdings', 'costs', 'pit38'].includes(hash)) {
      activateSection(hash);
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

    function typesetFormula(tex) {
      const el = document.getElementById('guide-formula');
      if (!el) return;
      el.setAttribute('data-tex', tex || '');
      el.textContent = '\\\\[' + (tex || '') + '\\\\]';
      if (window.MathJax && typeof MathJax.typesetPromise === 'function') {
        if (typeof MathJax.typesetClear === 'function') MathJax.typesetClear([el]);
        MathJax.typesetPromise([el]).catch(function() {});
      }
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
        ranges.innerHTML = '<p class="muted">No reference bands are defined for this indicator. The portfolio value is shown above.</p>';
      } else {
        ranges.innerHTML = items.map(function(item) {
          const tone = item.tone === 'pos' || item.tone === 'neg' ? item.tone : 'neutral';
          const marker = item.active
            ? '<span class="metric-range-you">This portfolio · ' + escHtml(record.range_value || record.display_value || '') + '</span>'
            : '';
          return '<div class="metric-range-item metric-range-' + tone + (item.active ? ' is-active' : '') + '">' +
            '<span class="metric-range-band">' + escHtml(item.band) + marker + '</span>' +
            '<span class="metric-range-meaning">' + escHtml(item.meaning) + '</span></div>';
        }).join('');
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
      renderGuide(record);
      const page = document.getElementById('indicator-guide');
      page.hidden = false;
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
    const MONTH_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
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
        ? 'All years'
        : Array.from(depSelectedYears).sort().join(' + ');

      const top10Heading = document.getElementById('dep-top10-heading');
      if (top10Heading) top10Heading.textContent = 'Top 10 deposit months · ' + yearsLabel;

      const top10Wrap = document.getElementById('deposits-top10-wrap');
      if (top10Wrap) {
        if (top10.length === 0) {
          top10Wrap.innerHTML = '<p class="muted">No deposits in the selected year scope.</p>';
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
            '<thead><tr><th>Rank</th><th>Month</th><th>Deposits</th><th>Total (' + escHtml(curr) + ')</th><th>Share</th></tr></thead>' +
            '<tbody>' + rowsHtml + '</tbody></table></div>'
          );
          enableTableSorting(top10Wrap);
        }
      }

      // Filter operations down to inspected month (if active)
      let inspectedOps = yearOps;
      let monthScopeLabel = 'All months';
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
            colors.push(isHi ? '#34d399' : '#38bdf8');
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
            colors.push(isHi ? '#34d399' : '#38bdf8');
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

    function buildStatCardJs(label, value, sub, tone, metricKey, extraCls) {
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
      return '<div class="' + cls + '">' + labelHtml + '<div class="stat-value">' + escHtml(value) + '</div>' + subHtml + '</div>';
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
        ? 'All years'
        : (summary.is_ytd ? (pitSelectedYear + ' YTD estimate') : pitSelectedYear);

      const cardsWrap = document.getElementById('pit38-cards-wrap');
      if (cardsWrap) {
        const net = Number(summary.section_c_net_pln || 0);
        const netSign = net > 0 ? '+' : '';
        const netTone = net >= 0 ? 'pos' : 'neg';
        const netSub = net >= 0 ? 'Dochód (Taxable profit)' : 'Strata (Tax loss — 0 PLN tax)';
        const secCTax = Number(summary.section_c_tax_pln || 0);
        const divDue = Number(summary.dividends_tax_due_pln || 0);
        const totTax = Number(summary.total_tax_due_pln || 0);

        cardsWrap.innerHTML = (
          '<div class="pit38-hero-grid">' +
          buildStatCardJs(
            'Total PIT-38 tax payable (' + scopeLabel + ')',
            fmtNum(totTax, 2) + ' PLN',
            'statutory full-PLN: ' + Number(summary.total_tax_due_rounded_pln || 0).toLocaleString('en-US') + ' PLN · Section C + Dividend top-up',
            totTax > 0 ? 'neg' : 'pos',
            'pit38_total_tax',
            'pit38-total-card'
          ) +
          '</div>' +
          '<h3 class="pit38-subhead">PIT-38 Section C — Capital gains on equity sales (FIFO, Art. 30b)</h3>' +
          '<div class="stat-grid pit38-grid">' +
          buildStatCardJs(
            'Section C revenue (Przychód)',
            fmtNum(summary.section_c_revenue_pln, 2) + ' PLN',
            Number(summary.sold_lots_count || 0) + ' matched FIFO lot slices · D−1 NBP',
            'neutral',
            'pit38_revenue'
          ) +
          buildStatCardJs(
            'Deductible costs (Koszty)',
            fmtNum(summary.section_c_costs_pln, 2) + ' PLN',
            'FIFO acquisition + commissions (' + fmtNum(summary.section_c_commissions_pln, 2) + ' PLN)',
            'neutral',
            'pit38_costs'
          ) +
          buildStatCardJs(
            'Profit / loss (Dochód / Strata)',
            netSign + fmtNum(net, 2) + ' PLN',
            netSub,
            netTone,
            'pit38_income'
          ) +
          buildStatCardJs(
            'Section C 19% tax due',
            fmtNum(secCTax, 2) + ' PLN',
            'tax base: ' + Number(summary.section_c_tax_base_rounded_pln || 0).toLocaleString('en-US') + ' PLN → ' + Number(summary.section_c_tax_rounded_pln || 0).toLocaleString('en-US') + ' PLN rounded',
            secCTax > 0 ? 'neg' : 'pos',
            null
          ) +
          '</div>' +
          '<h3 class="pit38-subhead">Dividends & foreign withholding tax (Podatek u źródła, Art. 30a)</h3>' +
          '<div class="stat-grid pit38-grid">' +
          buildStatCardJs(
            'Gross dividends (Przychód)',
            fmtNum(summary.dividends_gross_pln, 2) + ' PLN',
            Number(summary.dividends_count || 0) + ' dividend payments at D−1 NBP',
            'neutral',
            null
          ) +
          buildStatCardJs(
            'Polish 19% flat tax',
            fmtNum(summary.dividends_polish_tax_19_pln, 2) + ' PLN',
            '19% statutory dividend tax before credit',
            'neutral',
            null
          ) +
          buildStatCardJs(
            'Foreign WHT credit (Odliczenie)',
            fmtNum(summary.dividends_wht_credit_pln, 2) + ' PLN',
            'paid abroad: ' + fmtNum(summary.dividends_wht_paid_pln, 2) + ' PLN (capped at 19%)',
            Number(summary.dividends_wht_credit_pln || 0) > 0 ? 'pos' : 'neutral',
            'pit38_wht_credit'
          ) +
          buildStatCardJs(
            'Dividend tax to pay (Do dopłaty)',
            fmtNum(divDue, 2) + ' PLN',
            'statutory rounded: ' + Number(summary.dividends_tax_due_rounded_pln || 0).toLocaleString('en-US') + ' PLN · net Polish surcharge',
            divDue > 0 ? 'neg' : 'pos',
            null
          ) +
          '</div>'
        );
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

    const pitExportBtn = document.getElementById('export-pit38-csv');
    if (pitExportBtn) {
      pitExportBtn.addEventListener('click', function() {
        if (!PIT38_DATA) return;
        const rows = [
          ['Category', 'TaxYear', 'Symbol', 'BuyDate', 'SellOrDivDate', 'Shares', 'Currency', 'BuyNBP_D1', 'SellOrDivNBP_D1', 'CostOrWhtPLN', 'RevenueOrGrossPLN', 'TaxOrGainPLN']
        ];
        (PIT38_DATA.fifo_matches || []).filter(function(m) {
          return pitSelectedYear === 'all' || String(m.tax_year) === pitSelectedYear;
        }).forEach(function(m) {
          rows.push([
            'FIFO_SALE', m.tax_year, m.symbol, m.buy_date, m.sell_date, m.shares,
            m.currency, m.buy_nbp_rate, m.sell_nbp_rate, m.deductible_cost_pln,
            m.revenue_pln, m.gain_loss_pln
          ]);
        });
        (PIT38_DATA.dividends || []).filter(function(d) {
          return pitSelectedYear === 'all' || String(d.tax_year) === pitSelectedYear;
        }).forEach(function(d) {
          rows.push([
            'DIVIDEND', d.tax_year, d.symbol, '', d.date, '',
            d.currency, '', d.nbp_rate, d.wht_credit_pln,
            d.gross_pln, d.tax_due_pln
          ]);
        });
        const csv = '\\ufeff' + rows.map(function(row) {
          return row.map(function(v) { return '"' + String(v == null ? '' : v).replace(/"/g, '""') + '"'; }).join(';');
        }).join('\\r\\n');
        const url = URL.createObjectURL(new Blob([csv], {type: 'text/csv;charset=utf-8;'}));
        const a = document.createElement('a');
        a.href = url;
        a.download = 'pit38-' + pitSelectedYear + '.csv';
        a.click();
        setTimeout(function() { URL.revokeObjectURL(url); }, 1000);
      });
    }

    // Company P&L interactive filters
    document.querySelectorAll('[data-company-filter]').forEach(function(btn) {
      btn.addEventListener('click', function() {
        currentCompanyFilter = btn.getAttribute('data-company-filter') || 'all';
        document.querySelectorAll('[data-company-filter]').forEach(function(b) {
          b.classList.toggle('active', b === btn);
        });
        applyCompanyTableFilter();
      });
    });

    const companySearchInput = document.getElementById('company-search-input');
    if (companySearchInput) {
      companySearchInput.addEventListener('input', function(e) {
        currentCompanySearch = e.target.value || '';
        applyCompanyTableFilter();
      });
    }

    // Benchmark quick-toggle buttons
    document.querySelectorAll('[data-bench-trace]').forEach(bindBenchmarkToggleButton);

    // Custom benchmark add controls
    const exportBtn = document.getElementById('export-bench-csv');
    if (exportBtn) exportBtn.addEventListener('click', function() {
      const gd = document.getElementById('chart-benchmark');
      const rows = [['Date', 'Instrument', 'ROI (%)']];
      (gd.data || []).filter(t => t.visible !== false && t.visible !== 'legendonly').forEach(t => {
        Array.from(t.x).forEach((x, i) => rows.push([x, t.name, t.y[i]]));
      });
      const csv = '\\ufeff' + rows.map(row => row.map(v => '"' + String(v).replace(/"/g, '""') + '"').join(';')).join('\\r\\n');
      const url = URL.createObjectURL(new Blob([csv], {type: 'text/csv;charset=utf-8;'}));
      const a = document.createElement('a'); a.href = url; a.download = 'comparison-' + CURRENCY + '.csv'; a.click();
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
    setTimeout(function() { tick(); }, 1500);
    setInterval(function() { tick(); }, POLL_INTERVAL_MS);
    document.addEventListener('visibilitychange', function() { if (!document.hidden) tick(); });
    window.addEventListener('pywebviewready', function() { setLiveButtonState(); tick(); });
  });
})();
</script>
"""


def render_html_report(data: ReportData) -> str:
    now_ts = _now_warsaw()
    tz_abbr = now_ts.tzname() or "CET"
    generated = f"{now_ts.strftime('%Y-%m-%d %H:%M:%S')} {tz_abbr}"
    as_of_with_time = f"{data.measures.as_of} ({now_ts.strftime('%H:%M:%S')} {tz_abbr})"

    benchmark_fig = build_return_comparison_figure(data.nav, data.benchmarks, data.currency)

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
        "<option value=''>Choose an index, ETF, or stock...</option>"
        + (_optgroup_html("Your portfolio", portfolio_opt_items) if portfolio_opt_items else "")
        + _optgroup_html("Market indices", catalog_indices)
        + _optgroup_html("ETFs, bonds, commodities and crypto", catalog_etfs_commodities)
        + _optgroup_html("Popular stocks (US / Europe / Warsaw)", catalog_stocks)
        + "</select>"
    )

    curr_buttons_html = "".join(
        f"<a href='/?currency={c}' data-switch-currency='{c}' "
        f"class='currency-btn {'active' if c == data.currency.lower() else ''}'>{c.upper()}</a>"
        for c in ("pln", "usd", "eur")
    )

    # Panel 1: Overview with alpha, beta, win rate, profit factor, and interactive KPI definitions.
    panel_overview = (
        "<section id='overview' class='tab-panel active' role='tabpanel'>"
        "<div class='panel-block' id='overview-kpis'>"
        "<h2>Portfolio overview</h2>"
        f"<div id='live-kpi'>{_kpi_section(data)}</div>"
        "</div>"
        "<div class='panel-block' id='nav-history'>"
        f"{_chart(plot_nav_with_deposits(data.nav, data.currency), plot_id='chart-nav')}"
        "</div>"
        "<div class='panel-block' id='risk-monthly'>"
        "<h2>Risk and monthly TWR returns</h2>"
        f"<div id='live-risk'>{_risk_cards_html(data.risk, data.trade_stats)}</div>"
        f"{_chart(plot_monthly_returns_heatmap(data.twr_returns, data.currency), plot_id='chart-monthly')}"
        "</div>"
        "</section>"
    )

    # Panel 2: Deposit Analytics & Monthly Cash Contributions
    panel_deposits = _deposits_section_html(data)

    # Panel 3: Benchmarks (default 4 indices + single clean selector & custom search)
    panel_benchmarks = (
        "<section id='benchmarks' class='tab-panel' role='tabpanel'>"
        "<div class='panel-block'>"
        "<h2>Compare portfolio performance</h2>"
        "<div class='interactive-toolbar'>"
        "<div class='filter-group' id='bench-toggle-group'>"
        f"{bench_buttons}"
        "</div>"
        "<div class='custom-bench-form'>"
        f"{preset_select_html}"
        "<input type='text' id='custom-bench-input' list='custom-bench-list' class='search-input' "
        "placeholder='Or enter a ticker (e.g. AAPL, SMH, XTB.WA)...'>"
        f"<datalist id='custom-bench-list'>{datalist_html}</datalist>"
        "<button type='button' id='custom-bench-add-btn' class='bench-add-btn'>+ Add comparison</button>"
        "<button type='button' id='export-bench-csv' class='filter-btn'>Download comparison CSV</button>"
        "<span id='custom-bench-feedback' class='bench-feedback' role='status' aria-live='polite'></span>"
        "</div>"
        "</div>"
        f"<div id='benchmark-chart-box'>{_chart(benchmark_fig, plot_id='chart-benchmark')}</div>"
        "</div>"
        "</section>"
    )

    # Panel 3: Holdings (Company P&L chart + table + allocation charts, WITHOUT open positions table)
    panel_holdings = (
        "<section id='holdings' class='tab-panel' role='tabpanel'>"
        "<div class='panel-block'>"
        "<h2>Company profit and loss (ranked by total profit and loss)</h2>"
        f"{_chart(plot_company_pnl(data.company_pnl, data.currency), plot_id='chart-pnl')}"
        "<div class='interactive-toolbar'>"
        "<div class='filter-group'>"
        "<button type='button' class='filter-btn active' data-company-filter='all'>All companies</button>"
        "<button type='button' class='filter-btn' data-company-filter='gain'>Profitable (+)</button>"
        "<button type='button' class='filter-btn' data-company-filter='loss'>Loss-making (−)</button>"
        "<button type='button' class='filter-btn' data-company-filter='open'>Open positions</button>"
        "<button type='button' class='filter-btn' data-company-filter='closed'>Closed positions</button>"
        "</div>"
        "<input type='search' id='company-search-input' class='search-input' placeholder='Search by ticker (e.g. AMD, NVDA)...'>"
        "</div>"
        f"<div id='live-company-pnl'>{_table_html(format_company_pnl_table(data.company_pnl, data.currency))}</div>"
        "</div>"
        "<div class='panel-block'>"
        "<h2>Asset allocation</h2>"
        f"{_chart(plot_holdings_allocation(data.positions), plot_id='chart-holdings')}"
        "<div class='chart-grid'>"
        f"{_chart(plot_currency_allocation(data.positions), plot_id='chart-currency')}"
        f"{_chart(plot_sector_allocation(data.sector_alloc), plot_id='chart-sector')}"
        "</div>"
        "</div>"
        "</section>"
    )

    # Panel 4: FX, costs and income (FX conversion stats + FX attribution + Dividends & Interest)
    panel_costs = (
        "<section id='costs' class='tab-panel' role='tabpanel'>"
        "<div class='panel-block'>"
        "<h2>Estimated FX conversion costs (0.5% assumption)</h2>"
        f"<div id='live-conversion'>{_conversion_summary_section(data.conversion_stats, data.conversion_losses)}</div>"
        "</div>"
        "<div class='panel-block'>"
        "<h2>FX attribution: investment and currency</h2>"
        f"<div id='live-attribution'>{_attribution_section(data.attribution)}</div>"
        "</div>"
        "<div class='panel-block'>"
        "<h2>Dividends and interest</h2>"
        f"<div id='live-income'>{_income_table(data.income)}</div>"
        "</div>"
        "</section>"
    )

    # Panel 6: Polish PIT-38 Tax Settlement
    panel_pit38 = _pit38_section_html(data)

    account_ids = ", ".join(account.account_id for account in data.accounts)
    live_script = (
        _LIVE_SCRIPT.replace("__CURRENCY_JSON__", json.dumps(data.currency))
        .replace("__DEMO_JSON__", json.dumps(data.is_demo))
        .replace("__CUSTOM_BENCHMARKS_JSON__", json.dumps(data.custom_benchmarks))
        .replace(
            "__METRIC_DEFINITIONS_JSON__",
            json.dumps(definitions_json_map()).replace("<", "\\u003c"),
        )
        .replace(
            "__INDICATOR_GUIDES_JSON__",
            json.dumps(build_indicator_guides(data)).replace("<", "\\u003c"),
        )
        .replace("__DEPOSITS_JSON__", json.dumps(_deposits_payload(data)))
        .replace("__PIT38_JSON__", json.dumps(_ensure_pit38(data).to_payload()))
    )

    data_notice = (
        "Synthetic demo: fictional trades, quotes, FX, and indices. No network access."
        if data.is_demo
        else "Prices: Yahoo Finance. FX: NBP Table A with Yahoo fallback. Quotes may be delayed."
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>XTB Portfolio Report – {data.measures.as_of}</title>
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
<style>{_CSS}{_DESIGN_CSS}</style>
</head>
<body>
<div class="container">
<header class="hero">
  <div class="hero-title-group">
    <div class="hero-brand-row">
      <span class="hero-brand-mark" aria-hidden="true">
        <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round">
          <polyline points="3 17 9 11 13 15 21 7"></polyline>
          <polyline points="15 7 21 7 21 13"></polyline>
        </svg>
      </span>
      <h1>XTB Portfolio Report</h1>
    </div>
    <div class="hero-meta">
      <span>Accounts: <b>{account_ids}</b></span>
      <span class="meta-sep" aria-hidden="true">·</span>
      <span>As of: <b id="live-as-of">{as_of_with_time}</b></span>
      <span class="meta-sep" aria-hidden="true">·</span>
      <span>Period: <b id="live-period-days">{data.measures.period_days} days</b></span>
    </div>
  </div>
  <div class="hero-actions">
    <div class="currency-switcher" role="group" aria-label="Report currency">
      <span class="currency-switch-label">Currency</span>
      {curr_buttons_html}
    </div>
    <button type="button" class="live-trigger is-on" id="live-market-badge" title="Toggle 5-second live polling. Provider quotes may be delayed.">
      <span class="live-dot on" id="live-dot"></span>
      <span id="live-status-text">Live updates: ON</span>
    </button>
    <button type="button" class="about-trigger" id="about-report-btn" aria-haspopup="dialog" aria-expanded="false" title="Report metadata, data sources, and disclaimer">
      About
    </button>
  </div>
</header>

<div class="section-switcher-wrap">
  <div class="nav-clouds" role="tablist" aria-label="Report sections">
    <button type="button" class="nav-cloud active" data-target="overview" role="tab" aria-selected="true">
      <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="3" width="7" height="9" rx="1.5"/><rect x="14" y="3" width="7" height="5" rx="1.5"/><rect x="14" y="12" width="7" height="9" rx="1.5"/><rect x="3" y="16" width="7" height="5" rx="1.5"/></svg>
      <span class="cloud-title">Overview</span>
    </button>

    <button type="button" class="nav-cloud" data-target="deposits" role="tab" aria-selected="false">
      <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 3v12"/><path d="m8 11 4 4 4-4"/><path d="M4 19h16"/></svg>
      <span class="cloud-title">Deposits</span>
    </button>

    <button type="button" class="nav-cloud" data-target="benchmarks" role="tab" aria-selected="false">
      <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><polyline points="3 17 9 11 13 15 21 7"/><polyline points="16 7 21 7 21 12"/></svg>
      <span class="cloud-title">Benchmarks</span>
    </button>

    <button type="button" class="nav-cloud" data-target="holdings" role="tab" aria-selected="false">
      <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21.21 15.89A10 10 0 1 1 8 2.83"/><path d="M22 12A10 10 0 0 0 12 2v10z"/></svg>
      <span class="cloud-title">Holdings</span>
    </button>

    <button type="button" class="nav-cloud" data-target="costs" role="tab" aria-selected="false">
      <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M15 9.5c-.6-.9-1.7-1.5-3-1.5-1.9 0-3.2 1-3.2 2.3 0 1.4 1.3 1.9 3.2 2.3 1.9.4 3.2 1 3.2 2.4 0 1.4-1.4 2.5-3.4 2.5-1.5 0-2.7-.6-3.3-1.6"/><path d="M12 6.5v11"/></svg>
      <span class="cloud-title">FX, costs &amp; income</span>
    </button>

    <button type="button" class="nav-cloud" data-target="pit38" role="tab" aria-selected="false">
      <svg class="nav-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/><line x1="8" y1="13" x2="16" y2="13"/><line x1="8" y1="17" x2="13" y2="17"/></svg>
      <span class="cloud-title">PIT-38</span>
    </button>
  </div>
  <button type="button" class="view-mode-btn" id="btn-show-all">Show all sections</button>
</div>

{panel_overview}
{panel_deposits}
{panel_benchmarks}
{panel_holdings}
{panel_costs}
{panel_pit38}
{_metric_popover_html(generated, data_notice)}
</div>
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
        from xtb_analyzer.parser import describe_export_discovery

        raise FileNotFoundError(str(exc) + "\n\n" + describe_export_discovery(data_dir)) from exc
    if not csv_files:
        from xtb_analyzer.parser import describe_export_discovery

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

    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "report.html"
    report_path.write_text(render_html_report(data), encoding="utf-8")
    return report_path
