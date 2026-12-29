from __future__ import annotations

from dataclasses import dataclass

import pandas as pd
import plotly.graph_objects as go
import plotly.io as pio
from plotly.subplots import make_subplots

from stock_portfolio_tracker.attribution import FxAttribution
from stock_portfolio_tracker.returns import ReturnMeasures
from stock_portfolio_tracker.risk import monthly_returns

CHART_COLORS = {
    "nav": "#1D2631",
    "deposits": "#C8874B",
    "benchmark": "#D4874C",
    "benchmark_alt": "#7B6F5E",
    "benchmark_world": "#3A6B5C",
    "benchmark_sox": "#526477",
    "gain": "#2F7D57",
    "loss": "#C25648",
    "text": "#1B1F24",
    "muted": "#6B6153",
}

CHART_TEMPLATE = go.layout.Template(pio.templates["plotly_white"])
CHART_TEMPLATE.layout.xaxis.showgrid = False
CHART_TEMPLATE.layout.yaxis.showgrid = True
CHART_TEMPLATE.layout.yaxis.gridcolor = "rgba(74, 56, 30, 0.07)"

CHART_LAYOUT = dict(
    template=CHART_TEMPLATE,
    font=dict(
        family="'Inter', 'Segoe UI Variable', 'Segoe UI', -apple-system, BlinkMacSystemFont, sans-serif",
        size=12.5,
        color=CHART_COLORS["text"],
    ),
    paper_bgcolor="rgba(0,0,0,0)",
    plot_bgcolor="rgba(0,0,0,0)",
    hovermode="x unified",
    margin=dict(l=58, r=28, t=72, b=76),
    width=1100,
    height=460,
    dragmode="pan",
    uirevision="portfolio",
    transition=dict(duration=260),
    legend=dict(
        orientation="h",
        yanchor="top",
        y=-0.16,
        xanchor="center",
        x=0.5,
        bgcolor="rgba(0,0,0,0)",
        font=dict(size=12, color="#6B6153"),
    ),
    hoverlabel=dict(
        bgcolor="#FAF6EE",
        bordercolor="#D0C2A8",
        font=dict(
            family="'Inter', 'Segoe UI Variable', 'Segoe UI', -apple-system, BlinkMacSystemFont, sans-serif",
            size=12.5,
            color="#1B1F24",
        ),
    ),
)

PLOTLY_SHOW_CONFIG = {
    "displayModeBar": False,
    "displaylogo": False,
    "responsive": True,
    "scrollZoom": False,
    "modeBarButtonsToRemove": ["select2d", "lasso2d", "sendChartToCloud", "sendDataToCloud"],
    "toImageButtonOptions": {"format": "png", "scale": 2},
}

PIE_COLORS = [
    "#1D2631",  # deep espresso-ink charcoal
    "#C6A470",  # champagne sand / camel
    "#D4874C",  # warm terracotta amber
    "#7B6F5E",  # warm umber taupe
    "#3A6B5C",  # deep forest teal
    "#9A7D56",  # antique bronze
    "#526477",  # muted steel slate
    "#DEC8A4",  # pale cream sand
    "#B36A54",  # burnt clay
    "#2F7D57",  # forest emerald
    "#6C7A5B",  # warm olive
    "#C25648",  # terracotta crimson
]


def _currency_label(currency: str) -> str:
    return currency.upper()


def _format_decimal(value: float, decimals: int = 2) -> str:
    if value is None or pd.isna(value):
        return "—"
    return f"{value:,.{decimals}f}"


def _to_datetime_list(index: pd.Index) -> list:
    return [pd.Timestamp(ts).to_pydatetime() for ts in pd.to_datetime(index)]


def _apply_axis_style(fig: go.Figure, max_ticks: int = 12) -> go.Figure:
    fig.update_xaxes(
        showgrid=False,
        tickangle=-45,
        tickformat="%Y-%m-%d",
        nticks=max_ticks,
    )
    fig.update_yaxes(showgrid=False)
    return fig


def _slice_from_first_deposit(nav: pd.DataFrame, dep_col: str) -> pd.DataFrame:
    active = nav.get(dep_col.replace("deposits_", "gross_deposits_"), nav[dep_col]) > 0
    if not active.any():
        return nav
    return nav.loc[nav.index[active][0] :]


def _monthly_return_comparison_data(
    nav: pd.DataFrame,
    benchmarks: dict[str, pd.Series],
    currency: str,
) -> tuple[pd.Series, dict[str, pd.Series], dict[str, float], float, pd.Timestamp]:
    """Rebased monthly return series (day 1 = 0%) and final % for legend labels."""
    currency = currency.lower()
    nav_col = f"nav_{currency}"
    dep_col = f"deposits_{currency}"

    view = _slice_from_first_deposit(nav, dep_col)
    first_day = view.index[0]

    capital = view.get(f"gross_deposits_{currency}", view[dep_col]).replace(0, float("nan"))
    portfolio_return = (view[nav_col] - view[dep_col]) / capital * 100
    final_portfolio = float(portfolio_return.iloc[-1])

    rebased_columns: dict[str, pd.Series] = {
        "portfolio": portfolio_return,
    }
    final_returns: dict[str, float] = {}

    for key, benchmark in benchmarks.items():
        benchmark_aligned = benchmark.reindex(view.index, method="ffill")
        if benchmark_aligned.isna().all():
            final_returns[key] = float("nan")
            rebased_columns[key] = pd.Series(float("nan"), index=view.index)
            continue
        benchmark_return = (benchmark_aligned - view[dep_col]) / capital * 100
        final_returns[key] = float(benchmark_return.iloc[-1])
        rebased_columns[key] = benchmark_return

    rebased = pd.DataFrame(rebased_columns)
    monthly = rebased.copy()  # Keep actual observation dates, including the live endpoint.
    monthly = monthly[~monthly.index.duplicated(keep="first")]

    benchmarks_monthly = {key: monthly[key] for key in benchmarks}
    return monthly["portfolio"], benchmarks_monthly, final_returns, final_portfolio, first_day


def _monthly_returns_from_first_deposit(
    nav: pd.DataFrame,
    benchmark: pd.Series,
    currency: str,
) -> tuple[pd.Series, pd.Series, float, float, pd.Timestamp]:
    portfolio_monthly, benchmarks_monthly, final_returns, final_portfolio, first_day = (
        _monthly_return_comparison_data(nav, {"benchmark": benchmark}, currency)
    )
    return (
        portfolio_monthly,
        benchmarks_monthly["benchmark"],
        final_portfolio,
        final_returns["benchmark"],
        first_day,
    )


BENCHMARK_META = {
    "demo_sp500": ("S&P 500 (synthetic)", CHART_COLORS["benchmark"], "solid"),
    "demo_nasdaq100": ("Nasdaq-100 (synthetic)", CHART_COLORS["benchmark_alt"], "solid"),
    "demo_sox": ("SOX (synthetic)", CHART_COLORS["benchmark_sox"], "solid"),
    "demo_wig20": ("WIG20 (synthetic)", CHART_COLORS["benchmark_world"], "solid"),
    "demo_equity": ("Synthetic equity index", CHART_COLORS["benchmark"], "solid"),
    "demo_bonds": ("Synthetic bond index", CHART_COLORS["benchmark_alt"], "solid"),
    "sp500": ("S&P 500 TR", CHART_COLORS["benchmark"], "solid"),
    "nasdaq100": ("NASDAQ 100", CHART_COLORS["benchmark_alt"], "dot"),
    "acwi": ("MSCI ACWI", CHART_COLORS["benchmark_world"], "dash"),
    "sox": ("Philadelphia Semiconductor (SOX)", CHART_COLORS["benchmark_sox"], "dashdot"),
}

RETURN_CHART_LAYOUT = {
    **CHART_LAYOUT,
    "height": 580,
    "width": 920,
    "margin": dict(l=64, r=32, t=100, b=150),
    "legend": dict(
        orientation="h",
        yanchor="top",
        y=-0.18,
        xanchor="left",
        x=0,
        bgcolor="rgba(0,0,0,0)",
        font=dict(size=12),
        entrywidth=220,
    ),
}

HOVER_RETURN = "<b>%{meta}</b>: <b>%{y:+.2f}%</b><extra></extra>"


@dataclass
class ReturnComparisonData:
    portfolio_monthly: pd.Series
    benchmarks_monthly: dict[str, pd.Series]
    final_returns: dict[str, float]
    final_portfolio: float
    first_day: pd.Timestamp


def prepare_return_comparison_data(
    nav: pd.DataFrame,
    benchmarks: dict[str, pd.Series],
    currency: str = "pln",
) -> ReturnComparisonData:
    portfolio_monthly, benchmarks_monthly, final_returns, final_portfolio, first_day = (
        _monthly_return_comparison_data(nav, benchmarks, currency)
    )
    return ReturnComparisonData(
        portfolio_monthly=portfolio_monthly,
        benchmarks_monthly=benchmarks_monthly,
        final_returns=final_returns,
        final_portfolio=final_portfolio,
        first_day=first_day,
    )


def _comparison_subtitle(data: ReturnComparisonData, visible: dict[str, bool]) -> str:
    parts = [
        f"From {data.first_day.strftime('%Y-%m-%d')} · report currency",
        f"Portfolio: {_format_decimal(data.final_portfolio)}%",
    ]
    for key, is_visible in visible.items():
        if is_visible and key in data.final_returns and key in BENCHMARK_META:
            label = BENCHMARK_META[key][0]
            parts.append(f"{label}: {_format_decimal(data.final_returns[key])}%")
    return " | ".join(parts)


def _style_return_comparison_axes(fig: go.Figure, point_count: int) -> None:
    fig.update_xaxes(
        type="date",
        showgrid=False,
        tickmode="auto",
        hoverformat="%d %b %Y",
        showspikes=True,
        spikemode="across",
        spikesnap="cursor",
        spikethickness=1,
        spikecolor="rgba(166, 130, 75, 0.45)",
        spikedash="dot",
        tickformatstops=[
            dict(dtickrange=[None, 86400000], value="%d %b<br>%H:%M"),
            dict(dtickrange=[86400000, "M1"], value="%d %b"),
            dict(dtickrange=["M1", "M12"], value="%b %Y"),
            dict(dtickrange=["M12", None], value="%Y"),
        ],
        tickangle=0,
        nticks=min(8, max(2, point_count)),
        tickfont=dict(size=11.5, color="#6B6153"),
        linecolor="rgba(74, 56, 30, 0.15)",
        mirror=False,
    )
    fig.update_yaxes(
        showgrid=True,
        gridcolor="rgba(74, 56, 30, 0.07)",
        ticksuffix="%",
        tickformat=".0f",
        tickfont=dict(size=11.5, color="#6B6153"),
        zeroline=True,
        zerolinecolor="rgba(74, 56, 30, 0.22)",
        zerolinewidth=1.2,
        linecolor="rgba(74, 56, 30, 0.15)",
        mirror=False,
    )


def build_return_comparison_figure(
    nav: pd.DataFrame,
    benchmarks: dict[str, pd.Series],
    currency: str = "pln",
    *,
    visible: dict[str, bool] | None = None,
    data: ReturnComparisonData | None = None,
) -> go.Figure:
    if data is None:
        data = prepare_return_comparison_data(nav, benchmarks, currency)
    if visible is None:
        visible = {key: True for key in data.benchmarks_monthly}

    x_dates = _to_datetime_list(data.portfolio_monthly.index)
    fig = go.Figure()

    fig.add_trace(
        go.Scatter(
            x=x_dates,
            y=data.portfolio_monthly.tolist(),
            name=f"Your portfolio ({_format_decimal(data.final_portfolio)}%)",
            meta="Your portfolio",
            mode="lines",
            line=dict(color=CHART_COLORS["nav"], width=2.6, shape="linear"),
            fill="tozeroy",
            fillcolor="rgba(198, 162, 108, 0.22)",
            hovertemplate=HOVER_RETURN,
            visible=True,
        )
    )

    for key, series in data.benchmarks_monthly.items():
        label, color, dash = BENCHMARK_META.get(key, (key, CHART_COLORS["muted"], "solid"))
        fig.add_trace(
            go.Scatter(
                x=_to_datetime_list(series.index),
                y=series.tolist(),
                name=f"{label} ({_format_decimal(data.final_returns[key])}%)",
                meta=label,
                mode="lines",
                line=dict(color=color, width=2.5, shape="linear", dash="solid"),
                hovertemplate=HOVER_RETURN,
                visible=visible.get(key, True),
            )
        )

    fig.update_layout(
        **RETURN_CHART_LAYOUT,
        title=dict(
            text=(
                "Return on contributed capital<br>"
                f"<sup>From {data.first_day.strftime('%Y-%m-%d')} · results in report currency</sup>"
            ),
            x=0.5,
            xanchor="center",
        ),
        yaxis_title="Return",
        xaxis_title="",
    )
    _style_return_comparison_axes(fig, len(data.portfolio_monthly))
    fig.update_xaxes(range=[data.portfolio_monthly.index[0], data.portfolio_monthly.index[-1]])
    return fig


def prepare_twr_comparison_data(
    nav: pd.DataFrame,
    twr_returns: pd.Series,
    benchmark_levels: dict[str, pd.Series],
    currency: str = "pln",
) -> ReturnComparisonData:
    """Cumulative Time-Weighted Return (%) for portfolio vs currency-adjusted benchmarks.

    Portfolio TWR chain-links daily deposit-neutral returns ``twr_returns`` so its final
    point reconciles exactly with ``ReturnMeasures.twr``. Each benchmark series in
    ``benchmark_levels`` must already be expressed in ``currency`` (via
    ``benchmark_in_currency``) and is rebased to 0% on the first active portfolio day.
    """
    currency = currency.lower()
    dep_col = f"deposits_{currency}"
    view = _slice_from_first_deposit(nav, dep_col)
    first_day = view.index[0]

    aligned_twr = (
        twr_returns.reindex(view.index).fillna(0.0).astype(float)
        if twr_returns is not None and not twr_returns.empty
        else pd.Series(0.0, index=view.index, dtype=float)
    )
    portfolio_twr = ((1.0 + aligned_twr).cumprod() - 1.0) * 100.0
    final_portfolio = float(portfolio_twr.iloc[-1]) if not portfolio_twr.empty else 0.0

    rebased_columns: dict[str, pd.Series] = {"portfolio": portfolio_twr}
    final_returns: dict[str, float] = {}

    for key, levels in benchmark_levels.items():
        if levels is None or levels.empty:
            final_returns[key] = float("nan")
            rebased_columns[key] = pd.Series(float("nan"), index=view.index)
            continue
        clean = levels.dropna().astype(float).sort_index()
        clean = clean[~clean.index.duplicated(keep="last")]
        if clean.empty:
            final_returns[key] = float("nan")
            rebased_columns[key] = pd.Series(float("nan"), index=view.index)
            continue
        aligned = clean.reindex(view.index, method="ffill")
        valid_pos = aligned[aligned > 0]
        if valid_pos.empty:
            final_returns[key] = float("nan")
            rebased_columns[key] = pd.Series(float("nan"), index=view.index)
            continue
        base = float(valid_pos.iloc[0])
        bench_twr = (aligned / base - 1.0) * 100.0
        valid_twr = bench_twr.dropna()
        final_returns[key] = float(valid_twr.iloc[-1]) if not valid_twr.empty else float("nan")
        rebased_columns[key] = bench_twr

    rebased = pd.DataFrame(rebased_columns)
    rebased = rebased[~rebased.index.duplicated(keep="first")]
    benchmarks_twr = {key: rebased[key] for key in benchmark_levels}
    return ReturnComparisonData(
        portfolio_monthly=rebased["portfolio"],
        benchmarks_monthly=benchmarks_twr,
        final_returns=final_returns,
        final_portfolio=final_portfolio,
        first_day=first_day,
    )


def build_twr_comparison_figure(
    nav: pd.DataFrame,
    twr_returns: pd.Series,
    benchmark_levels: dict[str, pd.Series],
    currency: str = "pln",
    *,
    visible: dict[str, bool] | None = None,
    data: ReturnComparisonData | None = None,
) -> go.Figure:
    """Build Time-Weighted Return (TWR) comparison figure against pure benchmarks."""
    if data is None:
        data = prepare_twr_comparison_data(nav, twr_returns, benchmark_levels, currency)
    if visible is None:
        visible = {key: True for key in data.benchmarks_monthly}

    x_dates = _to_datetime_list(data.portfolio_monthly.index)
    fig = go.Figure()

    fig.add_trace(
        go.Scatter(
            x=x_dates,
            y=data.portfolio_monthly.tolist(),
            name=f"Your portfolio ({_format_decimal(data.final_portfolio)}%)",
            meta="Your portfolio",
            mode="lines",
            line=dict(color=CHART_COLORS["nav"], width=2.6, shape="linear"),
            fill="tozeroy",
            fillcolor="rgba(198, 162, 108, 0.22)",
            hovertemplate=HOVER_RETURN,
            visible=True,
        )
    )

    for key, series in data.benchmarks_monthly.items():
        label, color, _dash = BENCHMARK_META.get(key, (key, CHART_COLORS["muted"], "solid"))
        fig.add_trace(
            go.Scatter(
                x=_to_datetime_list(series.index),
                y=series.tolist(),
                name=f"{label} ({_format_decimal(data.final_returns[key])}%)",
                meta=label,
                mode="lines",
                line=dict(color=color, width=2.5, shape="linear", dash="solid"),
                hovertemplate=HOVER_RETURN,
                visible=visible.get(key, True),
            )
        )

    fig.update_layout(
        **RETURN_CHART_LAYOUT,
        title=dict(
            text=(
                "Time-Weighted Return (TWR) vs benchmarks<br>"
                f"<sup>From {data.first_day.strftime('%Y-%m-%d')} · deposit-timing neutral · report currency</sup>"
            ),
            x=0.5,
            xanchor="center",
        ),
        yaxis_title="TWR",
        xaxis_title="",
    )
    _style_return_comparison_axes(fig, len(data.portfolio_monthly))
    fig.update_xaxes(range=[data.portfolio_monthly.index[0], data.portfolio_monthly.index[-1]])
    return fig


def show_return_comparison_widget(
    nav: pd.DataFrame,
    benchmarks: dict[str, pd.Series],
    currency: str = "pln",
    data: ReturnComparisonData | None = None,
) -> None:
    import ipywidgets as widgets
    from IPython.display import display

    if data is None:
        data = prepare_return_comparison_data(nav, benchmarks, currency)

    keys = list(data.benchmarks_monthly)
    initial = {key: key == "sp500" for key in keys}
    fig = go.FigureWidget(
        build_return_comparison_figure(nav, benchmarks, currency, visible=initial, data=data)
    )

    checkboxes = {
        key: widgets.Checkbox(value=initial[key], description=BENCHMARK_META.get(key, (key,))[0])
        for key in keys
    }

    def _update_visibility(_=None) -> None:
        visible = {key: box.value for key, box in checkboxes.items()}
        with fig.batch_update():
            for idx, key in enumerate(keys, start=1):
                fig.data[idx].visible = visible[key]
            fig.layout.title.text = (
                f"Return on contributed capital<br><sup>{_comparison_subtitle(data, visible)}</sup>"
            )

    for box in checkboxes.values():
        box.observe(_update_visibility, names="value")

    panel = widgets.VBox(
        [
            widgets.HTML("<b>Show on chart</b>"),
            widgets.HTML("<i>Your portfolio (always visible)</i>"),
            *checkboxes.values(),
        ],
        layout=widgets.Layout(min_width="180px"),
    )
    display(
        widgets.HBox(
            [panel, fig],
            layout=widgets.Layout(align_items="flex-start", gap="16px"),
        )
    )


def plot_benchmark_comparison(
    nav: pd.DataFrame,
    benchmark: pd.Series,
    currency: str = "pln",
    *,
    benchmark_name: str = "S&P 500 TR",
    benchmark_color: str | None = None,
) -> go.Figure:
    """Backward-compatible wrapper for a single benchmark line."""
    key = "nasdaq100" if "nasdaq" in benchmark_name.lower() else "sp500"
    fig = build_return_comparison_figure(nav, {key: benchmark}, currency, visible={key: True})
    if benchmark_color and len(fig.data) > 1:
        fig.data[1].line.color = benchmark_color
    if len(fig.data) > 1:
        final_label = fig.data[1].name.split("(")[-1].rstrip(")")
        fig.data[1].name = f"{benchmark_name} ({final_label}"
    return fig


def plot_nav_with_deposits(nav: pd.DataFrame, currency: str = "pln") -> go.Figure:
    currency = currency.lower()
    nav_col = f"nav_{currency}"
    dep_col = f"deposits_{currency}"
    return_col = f"return_{currency}"

    view = _slice_from_first_deposit(nav, dep_col)
    x_dates = _to_datetime_list(view.index)
    current_nav = float(nav[nav_col].iloc[-1])
    current_dep = float(nav[dep_col].iloc[-1])
    current_return = float(nav[return_col].iloc[-1]) if return_col in nav.columns else 0.0
    as_of = nav.index[-1].strftime("%Y-%m-%d")

    curr_lbl = _currency_label(currency)
    fig = go.Figure()
    fig.add_trace(
        go.Scatter(
            x=x_dates,
            y=view[dep_col].tolist(),
            name="Net contributions",
            meta="Net contributions",
            mode="lines",
            line=dict(color="rgba(200, 135, 75, 0.90)", width=1.9, dash="dot", shape="hv"),
            fill="tozeroy",
            fillcolor="rgba(212, 135, 76, 0.13)",
            hovertemplate=f"<b>%{{meta}}</b>: <b>%{{y:,.2f}} {curr_lbl}</b><extra></extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            x=x_dates,
            y=view[nav_col].tolist(),
            name="Portfolio NAV",
            meta="Portfolio NAV",
            mode="lines",
            line=dict(color=CHART_COLORS["nav"], width=2.6),
            fill="tozeroy",
            fillcolor="rgba(198, 162, 108, 0.26)",
            hovertemplate=f"<b>%{{meta}}</b>: <b>%{{y:,.2f}} {curr_lbl}</b><extra></extra>",
        )
    )

    fig.update_layout(
        **CHART_LAYOUT,
        title=dict(
            text=(
                f"Portfolio NAV and contributions ({_currency_label(currency)})<br>"
                f"<sup>As of {as_of} | Return: <b>{current_return:+.1%}</b> | "
                f"Portfolio: <b>{_format_decimal(current_nav, 2)}</b> | "
                f"Contributions: <b>{_format_decimal(current_dep, 2)}</b></sup>"
            ),
            x=0.5,
            xanchor="center",
        ),
        yaxis_title=f"Value ({_currency_label(currency)})",
        xaxis_title="",
    )
    fig.update_layout(height=420, margin=dict(l=68, r=24, t=72, b=58))
    fig.update_xaxes(
        type="date",
        range=[view.index[0], view.index[-1]],
        showgrid=False,
        tickmode="auto",
        hoverformat="%d %b %Y",
        showspikes=True,
        spikemode="across",
        spikesnap="cursor",
        spikethickness=1,
        spikecolor="rgba(166, 130, 75, 0.45)",
        spikedash="dot",
        tickformatstops=[
            dict(dtickrange=[None, 86400000], value="%d %b<br>%H:%M"),
            dict(dtickrange=[86400000, "M1"], value="%d %b"),
            dict(dtickrange=["M1", "M12"], value="%b %Y"),
            dict(dtickrange=["M12", None], value="%Y"),
        ],
        tickangle=0,
        nticks=min(8, max(2, len(view))),
        tickfont=dict(size=11.5, color="#6B6153"),
        linecolor="rgba(74, 56, 30, 0.15)",
        mirror=False,
    )
    fig.update_yaxes(
        showgrid=True,
        gridcolor="rgba(74, 56, 30, 0.07)",
        tickformat=",.0f",
        tickfont=dict(size=11.5, color="#6B6153"),
        linecolor="rgba(74, 56, 30, 0.15)",
        zeroline=False,
    )
    return fig


def plot_return_dashboard(nav: pd.DataFrame, currency: str = "pln") -> go.Figure:
    currency = currency.lower()
    nav_col = f"nav_{currency}"
    dep_col = f"deposits_{currency}"
    gain_col = f"gain_{currency}"
    return_col = f"return_{currency}"

    total_return = float(nav[return_col].iloc[-1])
    gain = float(nav[gain_col].iloc[-1])
    invested = float(nav[dep_col].iloc[-1])
    current_nav = float(nav[nav_col].iloc[-1])
    as_of = nav.index[-1].strftime("%Y-%m-%d")

    view = _slice_from_first_deposit(nav, dep_col)
    return_series = view[return_col] * 100

    fig = make_subplots(
        rows=1,
        cols=2,
        column_widths=[0.35, 0.65],
        specs=[[{"type": "indicator"}, {"type": "scatter"}]],
        subplot_titles=("", ""),
    )

    fig.add_trace(
        go.Indicator(
            mode="gauge+number",
            value=total_return * 100,
            number={"suffix": "%", "valueformat": "+.2f"},
            title={"text": f"Return on contributed capital ({_currency_label(currency)})"},
            gauge={
                "axis": {"range": [-50, max(100, total_return * 100 + 20)]},
                "bar": {
                    "color": CHART_COLORS["gain"] if total_return >= 0 else CHART_COLORS["loss"]
                },
                "steps": [
                    {"range": [-50, 0], "color": "rgba(239, 68, 68, 0.2)"},
                    {
                        "range": [0, max(100, total_return * 100 + 20)],
                        "color": "rgba(34, 197, 94, 0.2)",
                    },
                ],
                "threshold": {
                    "line": {"color": CHART_COLORS["text"], "width": 2},
                    "thickness": 0.8,
                    "value": 0,
                },
            },
        ),
        row=1,
        col=1,
    )

    fig.add_trace(
        go.Scatter(
            x=return_series.index,
            y=return_series,
            mode="lines",
            fill="tozeroy",
            line=dict(color=CHART_COLORS["nav"], width=2.5),
            name="Return %",
        ),
        row=1,
        col=2,
    )
    # H1: add_hline breaks on indicator+scatter subplots; use Scatter zero-line instead.
    fig.add_trace(
        go.Scatter(
            x=[return_series.index[0], return_series.index[-1]],
            y=[0, 0],
            mode="lines",
            line=dict(dash="dash", color=CHART_COLORS["muted"], width=1),
            showlegend=False,
            hoverinfo="skip",
        ),
        row=1,
        col=2,
    )

    layout = dict(CHART_LAYOUT)
    layout.update(
        title=dict(
            text=(
                f"Return overview (as of {as_of})<br>"
                f"<sup>Contributions: {_format_decimal(invested, 2)} | "
                f"Value: {_format_decimal(current_nav, 2)} | "
                f"Profit/loss: {_format_decimal(gain, 2)} {_currency_label(currency)}</sup>"
            ),
            x=0.5,
            xanchor="center",
        ),
        showlegend=False,
        height=420,
        margin=dict(l=60, r=40, t=100, b=80),
    )
    fig.update_layout(**layout)
    fig.update_yaxes(title_text="Return (%)", row=1, col=2)
    fig.update_xaxes(tickangle=-45, nticks=10, row=1, col=2)
    return fig


def plot_conversion_losses(losses: pd.DataFrame, summary: dict[str, float]) -> go.Figure:
    fig = make_subplots(
        rows=1,
        cols=2,
        column_widths=[0.55, 0.45],
        specs=[[{"type": "bar"}, {"type": "table"}]],
    )

    if not losses.empty:
        fig.add_trace(
            go.Bar(
                x=losses["timestamp"],
                y=losses["total_loss_pln"],
                name="PLN conversion fee",
                marker_color=CHART_COLORS["loss"],
                text=[f"{value:.2f}" for value in losses["total_loss_pln"]],
                textposition="outside",
            ),
            row=1,
            col=1,
        )
        fig.add_trace(
            go.Scatter(
                x=losses["timestamp"],
                y=losses["cumulative_loss_pln"],
                name="Cumulative cost",
                mode="lines",
                line=dict(color="#fca5a5", width=2),
                yaxis="y2",
            ),
            row=1,
            col=1,
        )

    fig.add_trace(
        go.Table(
            header=dict(
                values=["Metric", "Value"],
                fill_color="#f1f5f9",
                font=dict(color="#475569", size=12),
                align="left",
                height=32,
            ),
            cells=dict(
                values=[
                    [
                        "Total PLN converted",
                        "XTB conversion fee (0.5%)",
                        "Total estimated FX conversion cost",
                    ],
                    [
                        f"{summary['total_pln_converted']:.2f} PLN",
                        f"{summary['total_commission_pln']:.2f} PLN",
                        f"{summary['total_loss_pln']:.2f} PLN",
                    ],
                ],
                fill_color="#ffffff",
                font=dict(color=CHART_COLORS["text"], size=13),
                align="left",
                height=30,
            ),
        ),
        row=1,
        col=2,
    )

    fig.update_layout(
        {
            **CHART_LAYOUT,
            "title": "Estimated PLN conversion cost (assumed fee: 0.5%)",
            "height": 480,
            "showlegend": True,
            "legend": dict(orientation="h", y=-0.15, x=0.5, xanchor="center"),
            "yaxis2": dict(
                title="Cumulative cost",
                overlaying="y",
                side="right",
            ),
        }
    )
    fig.update_yaxes(title_text="PLN", row=1, col=1)
    fig.update_xaxes(tickangle=-45, nticks=8, row=1, col=1)
    return fig


def plot_return_measures(measures: ReturnMeasures) -> go.Figure:
    """Compare ROI, MWR and TWR over the same holding period."""
    items = [
        ("ROI", measures.roi, "profit divided by gross contributions"),
        ("MWR (XIRR)", measures.mwr, "money weighted: includes cash-flow timing"),
        ("TWR", measures.twr, "time weighted: neutralizes external cash flows"),
    ]
    items = [(label, value, desc) for label, value, desc in items if value is not None]

    labels = [label for label, _, _ in items]
    values = [value * 100 for _, value, _ in items]
    descriptions = [desc for _, _, desc in items]
    colors = [CHART_COLORS["gain"] if value >= 0 else CHART_COLORS["loss"] for value in values]

    # Pad the y-axis so outside bar labels never get clipped.
    top = max(values + [0.0])
    bottom = min(values + [0.0])
    span = max(top - bottom, 1.0)
    y_range = [bottom - span * 0.18 if bottom < 0 else 0, top + span * 0.28]

    fig = go.Figure(
        go.Bar(
            x=labels,
            y=values,
            width=0.55,
            marker=dict(color=colors, line=dict(width=0), cornerradius=6),
            text=[f"{value:+.2f}%" for value in values],
            textposition="outside",
            cliponaxis=False,
            textfont=dict(size=15, color=CHART_COLORS["text"]),
            customdata=descriptions,
            hovertemplate="<b>%{x}</b><br>%{y:+.2f}%<br><i>%{customdata}</i><extra></extra>",
        )
    )
    fig.update_layout(
        {
            **CHART_LAYOUT,
            "title": dict(
                text=(
                    f"Holding-period returns: comparison of methods ({measures.currency})<br>"
                    f"<sup>Period: {measures.period_days} days | as of {measures.as_of}</sup>"
                ),
                x=0.5,
                xanchor="center",
            ),
            "yaxis_title": "Return (%)",
            "height": 430,
            "margin": dict(l=60, r=40, t=90, b=50),
            "showlegend": False,
        }
    )
    fig.update_yaxes(
        range=y_range,
        zeroline=True,
        zerolinecolor="rgba(148, 163, 184, 0.5)",
        ticksuffix="%",
    )
    fig.update_xaxes(tickfont=dict(size=14))
    return fig


MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def plot_monthly_returns_heatmap(daily_returns: pd.Series, currency: str = "pln") -> go.Figure:
    monthly = monthly_returns(daily_returns) * 100
    if monthly.empty:
        fig = go.Figure()
        fig.update_layout(**CHART_LAYOUT, title="Monthly returns: no data")
        return fig

    frame = monthly.to_frame("value")
    frame["year"] = frame.index.year
    frame["month"] = frame.index.month
    pivot = frame.pivot_table(index="year", columns="month", values="value", aggfunc="last")
    pivot = pivot.reindex(columns=range(1, 13))

    z = pivot.to_numpy()
    text = [[("" if pd.isna(v) else f"{v:+.1f}%") for v in row] for row in z]
    max_abs = max(abs(float(monthly.min())), abs(float(monthly.max())), 1.0)

    fig = go.Figure(
        go.Heatmap(
            z=z,
            x=MONTH_LABELS,
            y=[str(year) for year in pivot.index],
            text=text,
            texttemplate="%{text}",
            textfont=dict(size=12, color="#1B1F24"),
            zmin=-max_abs,
            zmax=max_abs,
            xgap=4,
            ygap=4,
            colorscale=[
                [0.0, "#C25648"],
                [0.32, "#E8C7BE"],
                [0.5, "#F5EFE4"],
                [0.68, "#C6DDC9"],
                [1.0, "#2F7D57"],
            ],
            hovertemplate="%{y} %{x}<br><b>%{z:+.2f}%</b><extra></extra>",
            colorbar=dict(ticksuffix="%", tickfont=dict(size=11, color="#6B6153"), thickness=12),
        )
    )
    fig.update_layout(
        {
            **CHART_LAYOUT,
            "title": dict(
                text=f"Monthly TWR returns ({_currency_label(currency)})", x=0.5, xanchor="center"
            ),
            "height": 180 + 54 * len(pivot),
            "margin": dict(l=56, r=32, t=64, b=36),
        }
    )
    fig.update_xaxes(tickfont=dict(size=11.5, color="#6B6153"))
    fig.update_yaxes(
        autorange="reversed", showgrid=False, tickfont=dict(size=11.5, color="#6B6153")
    )
    return fig


def plot_fx_attribution_waterfall(attribution: FxAttribution) -> go.Figure:
    labels = ["Investment gain", "FX gain", "Total gain"]
    fig = go.Figure(
        go.Waterfall(
            x=labels,
            y=[
                attribution.investment_gain_pln,
                attribution.fx_gain_pln,
                attribution.total_gain_pln,
            ],
            measure=["relative", "relative", "total"],
            text=[
                f"{attribution.investment_gain_pln:+,.0f}",
                f"{attribution.fx_gain_pln:+,.0f}",
                f"{attribution.total_gain_pln:+,.0f}",
            ],
            textposition="outside",
            textfont=dict(size=13),
            connector=dict(line=dict(color=CHART_COLORS["muted"], width=1)),
            increasing=dict(marker=dict(color=CHART_COLORS["gain"])),
            decreasing=dict(marker=dict(color=CHART_COLORS["loss"])),
            totals=dict(marker=dict(color=CHART_COLORS["benchmark"])),
            hovertemplate="<b>%{x}</b><br>%{y:,.0f} PLN<extra></extra>",
        )
    )
    fig.update_layout(
        {
            **CHART_LAYOUT,
            "title": dict(
                text="Return decomposition: investment + FX (PLN)", x=0.5, xanchor="center"
            ),
            "yaxis_title": "PLN",
            "height": 440,
            "showlegend": False,
        }
    )
    fig.update_yaxes(tickformat=",.0f")
    return fig


def _group_top_n(frame: pd.DataFrame, label_col: str, value_col: str, top_n: int) -> pd.DataFrame:
    frame = frame.sort_values(value_col, ascending=False)
    if len(frame) <= top_n:
        return frame
    head = frame.iloc[:top_n]
    rest = pd.DataFrame([{label_col: "Other", value_col: frame.iloc[top_n:][value_col].sum()}])
    return pd.concat([head, rest], ignore_index=True)


def plot_allocation_donut(
    labels: list[str],
    values: list[float],
    title: str,
    *,
    color_offset: int = 0,
) -> go.Figure:
    """Donut that never collapses in narrow cards.

    The pie uses a fixed domain on the left; the legend sits on the right.
    Percentages only appear inside large enough slices.
    """
    colors = [PIE_COLORS[(color_offset + i) % len(PIE_COLORS)] for i in range(len(labels))]
    total = sum(values) or 1.0
    # Show percent text only for slices big enough to hold it (~8%+).
    text = [f"{value / total * 100:.1f}%" if value / total >= 0.08 else "" for value in values]

    fig = go.Figure(
        go.Pie(
            labels=labels,
            values=values,
            hole=0.46,
            sort=False,
            direction="clockwise",
            text=text,
            textinfo="text",
            textposition="inside",
            insidetextorientation="horizontal",
            textfont=dict(
                size=12,
                color="#ffffff",
                family="'Segoe UI Variable', 'Inter', -apple-system, 'Segoe UI', sans-serif",
            ),
            marker=dict(colors=colors, line=dict(color="#ffffff", width=2.5)),
            domain=dict(x=[0.0, 0.58], y=[0.06, 0.94]),
            hovertemplate="<b>%{label}</b><br>%{value:,.0f} PLN (%{percent})<extra></extra>",
        )
    )
    fig.update_layout(
        {
            **CHART_LAYOUT,
            "title": dict(text=title, x=0.5, xanchor="center", font=dict(size=15)),
            "height": 340,
            "showlegend": True,
            "legend": dict(
                orientation="v",
                yanchor="middle",
                y=0.5,
                xanchor="left",
                x=0.62,
                font=dict(size=12.5, color=CHART_COLORS["text"]),
                bgcolor="rgba(0,0,0,0)",
                itemclick=False,
                itemdoubleclick=False,
                traceorder="normal",
            ),
            "margin": dict(l=16, r=16, t=44, b=16),
        }
    )
    return fig


def plot_holdings_allocation(positions: pd.DataFrame, top_n: int = 10) -> go.Figure:
    """Horizontal bar chart of position weights — readable with any number of holdings."""
    if positions.empty:
        fig = go.Figure()
        fig.update_layout(**CHART_LAYOUT, title="Portfolio allocation – no data")
        return fig

    by_symbol = positions.groupby("symbol", as_index=False)["market_value_pln"].sum()
    by_symbol = _group_top_n(by_symbol, "symbol", "market_value_pln", top_n)
    by_symbol = by_symbol.sort_values("market_value_pln", ascending=True)
    total = float(by_symbol["market_value_pln"].sum()) or 1.0
    weights = by_symbol["market_value_pln"] / total * 100
    colors = [PIE_COLORS[i % len(PIE_COLORS)] for i in range(len(by_symbol))][::-1]

    fig = go.Figure(
        go.Bar(
            x=weights.tolist(),
            y=by_symbol["symbol"].tolist(),
            orientation="h",
            marker=dict(color=colors, line=dict(width=0), cornerradius=4),
            text=[
                f"{w:.1f}%  ·  {_format_decimal(v, 0)} PLN"
                for w, v in zip(weights, by_symbol["market_value_pln"], strict=False)
            ],
            textposition="outside",
            cliponaxis=False,
            textfont=dict(size=12, color=CHART_COLORS["text"]),
            hovertemplate="<b>%{y}</b><br>%{x:.1f}% · %{customdata:,.0f} PLN<extra></extra>",
            customdata=by_symbol["market_value_pln"].tolist(),
        )
    )
    fig.update_layout(
        {
            **CHART_LAYOUT,
            "title": dict(
                text=f"Allocation by holding<br><sup style='color:#64748b'>Total {_format_decimal(total, 0)} PLN</sup>",
                x=0.5,
                xanchor="center",
            ),
            "height": max(320, 56 + 36 * len(by_symbol)),
            "showlegend": False,
            "margin": dict(l=90, r=140, t=70, b=40),
            "xaxis": dict(
                title="Share of invested assets (%)",
                range=[0, max(weights.max() * 1.35, 10)],
                ticksuffix="%",
                zeroline=False,
            ),
            "yaxis": dict(title="", automargin=True, tickfont=dict(size=13)),
        }
    )
    return fig


def plot_currency_allocation(positions: pd.DataFrame) -> go.Figure:
    """Donut: allocation by account currency."""
    if positions.empty:
        fig = go.Figure()
        fig.update_layout(**CHART_LAYOUT, title="Currency allocation – no data")
        return fig
    by_currency = (
        positions.groupby("currency", as_index=False)["market_value_pln"]
        .sum()
        .sort_values("market_value_pln", ascending=False)
    )
    return plot_allocation_donut(
        by_currency["currency"].tolist(),
        by_currency["market_value_pln"].tolist(),
        "Allocation by account currency",
        color_offset=4,
    )


def plot_rolling_volatility(
    daily_returns: pd.Series, window: int = 21, currency: str = "pln"
) -> go.Figure:
    rolling = daily_returns.rolling(window).std() * (252**0.5) * 100
    rolling = rolling.dropna()

    fig = go.Figure(
        go.Scatter(
            x=_to_datetime_list(rolling.index),
            y=rolling.tolist(),
            mode="lines",
            line=dict(color=CHART_COLORS["benchmark_alt"], width=2),
            fill="tozeroy",
            fillcolor="rgba(168, 85, 247, 0.12)",
            name="Volatility",
            hovertemplate="%{x|%Y-%m-%d}<br><b>%{y:.1f}%</b><extra></extra>",
        )
    )
    fig.update_layout(
        {
            **CHART_LAYOUT,
            "title": dict(
                text=f"Rolling volatility ({window} days, annualized, {_currency_label(currency)})",
                x=0.5,
                xanchor="center",
            ),
            "yaxis_title": "Annualized volatility (%)",
            "height": 400,
            "showlegend": False,
        }
    )
    _apply_axis_style(fig)
    fig.update_yaxes(ticksuffix="%")
    return fig


def plot_sector_allocation(alloc: pd.DataFrame) -> go.Figure:
    if alloc.empty:
        fig = go.Figure()
        fig.update_layout(**CHART_LAYOUT, title="Sector allocation – no data")
        return fig

    frame = alloc.copy()
    unknown = frame["sector"] == "Unknown"
    frame = pd.concat([frame[~unknown], frame[unknown]], ignore_index=True)
    frame = frame.sort_values("market_value_pln", ascending=False)

    return plot_allocation_donut(
        frame["sector"].tolist(),
        frame["market_value_pln"].tolist(),
        "Sector allocation",
        color_offset=2,
    )


def plot_company_pnl(company_pnl: pd.DataFrame, currency: str = "pln") -> go.Figure:
    """Horizontal bar chart of total P&L per company from largest profit (top) to largest loss (bottom)."""
    curr_label = _currency_label(currency)
    if company_pnl.empty:
        fig = go.Figure()
        fig.update_layout(**CHART_LAYOUT, title=f"Company profit and loss ({curr_label}) – no data")
        return fig

    # Sort ascending so the highest profit appears at the top of the horizontal bar chart
    ordered = company_pnl.sort_values("total_pnl", ascending=True).reset_index(drop=True)
    values = ordered["total_pnl"].astype(float).tolist()
    symbols = ordered["symbol"].astype(str).tolist()
    returns_pct = (ordered["return_pct"].astype(float) * 100).tolist()
    statuses = ordered["status"].astype(str).tolist()
    local_pnls = ordered["total_pnl_local"].astype(float).tolist()
    local_currs = ordered["currency"].astype(str).tolist()

    colors = [CHART_COLORS["gain"] if v >= 0 else CHART_COLORS["loss"] for v in values]
    labels = [
        f"{'+' if v >= 0 else ''}{_format_decimal(v, 2)} {curr_label} ({r:+.1f}%)"
        for v, r in zip(values, returns_pct, strict=False)
    ]
    customdata = [
        [
            status,
            f"{'+' if lp >= 0 else ''}{_format_decimal(lp, 2)} {lc}",
            f"{r:+.2f}%",
        ]
        for status, lp, lc, r in zip(statuses, local_pnls, local_currs, returns_pct, strict=False)
    ]

    min_val = min(values + [0.0])
    max_val = max(values + [0.0])
    span = max(max_val - min_val, 1.0)
    left_pad = min_val - span * 0.36 if min_val < 0 else -span * 0.05
    right_pad = max_val + span * 0.38 if max_val > 0 else span * 0.05

    total_profit = sum(v for v in values if v > 0)
    total_loss = sum(v for v in values if v < 0)
    net_total = sum(values)

    fig = go.Figure(
        go.Bar(
            x=values,
            y=symbols,
            orientation="h",
            marker=dict(color=colors, line=dict(width=0), cornerradius=5),
            text=labels,
            textposition="outside",
            cliponaxis=False,
            textfont=dict(size=12, color=CHART_COLORS["text"]),
            customdata=customdata,
            hovertemplate=(
                "<b>%{y}</b> (%{customdata[0]})<br>"
                f"P&L ({curr_label}): <b>%{{x:+,.2f}} {curr_label}</b><br>"
                "P&L (account currency): <b>%{customdata[1]}</b><br>"
                "Return: <b>%{customdata[2]}</b><extra></extra>"
            ),
        )
    )
    fig.update_layout(
        {
            **CHART_LAYOUT,
            "title": dict(
                text=(
                    f"Company performance ({curr_label})<br>"
                    f"<sup style='color:#6B6153'>Gains: <b style='color:#2F7D57'>+{_format_decimal(total_profit, 2)} {curr_label}</b> | "
                    f"Losses: <b style='color:#C25648'>{_format_decimal(total_loss, 2)} {curr_label}</b> | "
                    f"Net company P&L: <b>{'+' if net_total >= 0 else ''}{_format_decimal(net_total, 2)} {curr_label}</b></sup>"
                ),
                x=0.5,
                xanchor="center",
            ),
            "height": max(380, 90 + 38 * len(ordered)),
            "showlegend": False,
            "margin": dict(l=95, r=155, t=88, b=48),
            "xaxis": dict(
                title=f"Total profit / loss ({curr_label}) – realized + unrealized",
                range=[left_pad, right_pad],
                zeroline=True,
                zerolinecolor="rgba(74, 56, 30, 0.22)",
                zerolinewidth=1.5,
                gridcolor="rgba(74, 56, 30, 0.07)",
            ),
            "yaxis": dict(
                title="", showgrid=False, automargin=True, tickfont=dict(size=13, color="#1B1F24")
            ),
        }
    )
    return fig


def plot_monthly_deposits(
    deposit_ops: pd.DataFrame,
    currency: str = "pln",
    *,
    years: list[int] | set[int] | None = None,
    by_calendar_month: bool = False,
) -> go.Figure:
    """Interactive monthly bar histogram of inbound deposited capital."""
    from stock_portfolio_tracker.flows import aggregate_deposits_monthly

    curr_label = _currency_label(currency)
    agg = aggregate_deposits_monthly(deposit_ops, years=years, by_calendar_month=by_calendar_month)
    if agg.empty or float(agg["total_amount"].sum()) <= 0:
        fig = go.Figure()
        fig.update_layout(
            **CHART_LAYOUT,
            title=dict(
                text=f"Monthly deposit histogram ({curr_label}) – no deposits",
                x=0.5,
                xanchor="center",
            ),
            height=380,
        )
        return fig

    total_deposited = float(agg["total_amount"].sum())
    total_ops = int(agg["deposit_count"].sum())
    active_months = int((agg["total_amount"] > 0).sum())
    avg_monthly = total_deposited / active_months if active_months > 0 else 0.0

    if by_calendar_month:
        x_vals = agg["month_label"].tolist()
        customdata = [
            [int(r["month"]), str(r["month_label"]), int(r["deposit_count"]), "calendar"]
            for _, r in agg.iterrows()
        ]
        hover = (
            "<b>%{x}</b><br>"
            f"Deposited: <b>%{{y:,.2f}} {curr_label}</b><br>"
            "Operations: <b>%{customdata[2]}</b><extra></extra>"
        )
        scope_label = "Calendar months summed across selected years"
    else:
        x_vals = agg["year_month"].tolist()
        customdata = [
            [str(r["year_month"]), str(r["label"]), int(r["deposit_count"]), int(r["month"])]
            for _, r in agg.iterrows()
        ]
        hover = (
            "<b>%{customdata[1]}</b> (%{x})<br>"
            f"Deposited: <b>%{{y:,.2f}} {curr_label}</b><br>"
            "Operations: <b>%{customdata[2]}</b><extra></extra>"
        )
        scope_label = "Chronological monthly deposits · click any bar to inspect"

    dep_palette = [
        "#1D2631",
        "#C6A470",
        "#D4874C",
        "#7B6F5E",
        "#3A6B5C",
        "#526477",
    ]
    amounts = agg["total_amount"].astype(float).tolist()
    peak_amt = max(amounts) if amounts else 0.0
    bar_colors = [
        dep_palette[idx % len(dep_palette)]
        if by_calendar_month
        else ("#C6A470" if peak_amt > 0 and amt >= peak_amt - 1e-6 else "#1D2631")
        for idx, amt in enumerate(amounts)
    ]
    fig = go.Figure(
        go.Bar(
            x=x_vals,
            y=amounts,
            name=f"Deposits ({curr_label})",
            marker=dict(color=bar_colors, line=dict(width=0), cornerradius=5),
            customdata=customdata,
            hovertemplate=hover,
        )
    )
    fig.update_layout(
        {
            **CHART_LAYOUT,
            "hovermode": "closest",
            "title": dict(
                text=(
                    f"Monthly deposited capital ({curr_label})<br>"
                    f"<sup style='color:#6B6153'>{scope_label} | "
                    f"Total: <b>{_format_decimal(total_deposited, 2)} {curr_label}</b> | "
                    f"Avg active month: <b>{_format_decimal(avg_monthly, 2)} {curr_label}</b> | "
                    f"Deposits: <b>{total_ops}</b></sup>"
                ),
                x=0.5,
                xanchor="center",
            ),
            "height": 390,
            "showlegend": False,
            "margin": dict(l=68, r=24, t=72, b=60),
            "yaxis": dict(
                title=f"Deposited ({curr_label})",
                tickformat=",.0f",
                tickfont=dict(size=11.5, color="#6B6153"),
                gridcolor="rgba(74, 56, 30, 0.07)",
                zeroline=True,
                zerolinecolor="rgba(74, 56, 30, 0.18)",
            ),
            "xaxis": dict(
                title="",
                type="category",
                showgrid=False,
                tickangle=-35 if not by_calendar_month and len(x_vals) > 18 else 0,
                nticks=14 if not by_calendar_month else 12,
                tickfont=dict(size=11.5, color="#6B6153"),
            ),
        }
    )
    return fig
