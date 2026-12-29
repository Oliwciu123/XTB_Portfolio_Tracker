import pandas as pd
import pytest

from stock_portfolio_tracker.charts import (
    build_return_comparison_figure,
    build_twr_comparison_figure,
    prepare_return_comparison_data,
    prepare_twr_comparison_data,
)


def _sample_nav() -> pd.DataFrame:
    dates = pd.date_range("2025-11-01", periods=6, freq="ME")
    deposits = [1000, 2000, 3000, 4000, 5000, 6000]
    nav = [1000, 2100, 3300, 4200, 5500, 6500]
    return pd.DataFrame(
        {
            "nav_pln": nav,
            "deposits_pln": deposits,
            "return_pln": [v / d - 1 for v, d in zip(nav, deposits, strict=False)],
        },
        index=dates,
    )


def _sample_benchmarks(nav: pd.DataFrame) -> dict[str, pd.Series]:
    return {
        "sp500": nav["deposits_pln"] * 1.05,
        "nasdaq100": nav["deposits_pln"] * 1.08,
        "acwi": nav["deposits_pln"] * 1.03,
    }


def test_build_return_comparison_figure_has_all_traces():
    nav = _sample_nav()
    fig = build_return_comparison_figure(nav, _sample_benchmarks(nav), "pln")
    assert len(fig.data) == 4  # portfolio + 3 benchmarks
    assert all(trace.visible is True for trace in fig.data)


def test_build_return_comparison_figure_portfolio_only():
    nav = _sample_nav()
    fig = build_return_comparison_figure(
        nav,
        _sample_benchmarks(nav),
        "pln",
        visible={"sp500": False, "nasdaq100": False, "acwi": False},
    )
    assert fig.data[0].visible is True
    assert all(trace.visible is False for trace in fig.data[1:])


def test_prepare_return_comparison_data():
    nav = _sample_nav()
    data = prepare_return_comparison_data(nav, _sample_benchmarks(nav), "pln")
    assert len(data.portfolio_monthly) >= 2
    assert "sp500" in data.benchmarks_monthly
    assert "nasdaq100" in data.benchmarks_monthly
    assert "acwi" in data.benchmarks_monthly


def test_sox_benchmark_configured():
    from stock_portfolio_tracker.benchmark import BENCHMARK_TICKERS
    from stock_portfolio_tracker.charts import BENCHMARK_META

    assert BENCHMARK_TICKERS.get("sox") == "^SOX"
    assert "sox" in BENCHMARK_META
    assert "SOX" in BENCHMARK_META["sox"][0]


def test_plot_company_pnl_sorted_largest_profit_to_largest_loss():
    from stock_portfolio_tracker.charts import plot_company_pnl
    from stock_portfolio_tracker.metrics import format_company_pnl_table

    company_pnl = pd.DataFrame(
        [
            {
                "symbol": "AMD.US",
                "status": "Closed",
                "currency": "USD",
                "invested_local": 1000.0,
                "total_pnl_local": 200.00,
                "realized_pnl": 800.00,
                "unrealized_pnl": 0.0,
                "total_pnl": 800.00,
                "return_pct": 0.20,
            },
            {
                "symbol": "NOW.US",
                "status": "Open",
                "currency": "USD",
                "invested_local": 520.0,
                "total_pnl_local": 50.00,
                "realized_pnl": 0.0,
                "unrealized_pnl": 200.00,
                "total_pnl": 200.00,
                "return_pct": 0.10,
            },
            {
                "symbol": "UBER.US",
                "status": "Open",
                "currency": "USD",
                "invested_local": 1100.0,
                "total_pnl_local": -100.00,
                "realized_pnl": 0.0,
                "unrealized_pnl": -400.00,
                "total_pnl": -400.00,
                "return_pct": -0.10,
            },
        ]
    )
    fig = plot_company_pnl(company_pnl, "pln")
    assert len(fig.data) == 1
    # Horizontal bar y-axis is ascending from bottom (largest loss) to top (largest profit)
    assert list(fig.data[0].y) == ["UBER.US", "NOW.US", "AMD.US"]

    table = format_company_pnl_table(company_pnl, "pln")
    assert list(table["Symbol"]) == ["AMD.US", "NOW.US", "UBER.US"]
    assert list(table["Rank"]) == ["#1", "#2", "#3"]


def test_chart_titles_centered_and_risk_has_alpha_beta():
    from stock_portfolio_tracker.report import _risk_cards_html
    from stock_portfolio_tracker.risk import BenchmarkRelation, RiskStats

    nav = _sample_nav()
    fig = build_return_comparison_figure(nav, _sample_benchmarks(nav), "pln")
    assert fig.layout.title.x == 0.5
    assert fig.layout.title.xanchor == "center"

    risk = RiskStats(
        volatility_annual=0.18,
        sharpe=1.42,
        sortino=1.95,
        max_drawdown=-0.08,
        max_drawdown_start="2026-01-05",
        max_drawdown_end="2026-02-10",
        calmar=2.1,
        var_95_daily=-0.015,
        best_day=0.04,
        worst_day=-0.03,
        best_month=0.09,
        worst_month=-0.04,
        positive_months_pct=0.75,
        skewness=0.1,
        benchmarks=[BenchmarkRelation("S&P 500 TR", 1.12, 0.064, 0.82, 0.15)],
    )
    html = _risk_cards_html(risk)
    assert "Annualized alpha" in html
    assert "Beta" in html
    assert "+6.40%" in html
    assert "1.12" in html


def test_prepare_twr_comparison_data_reconciles_with_twr_and_is_deposit_invariant():
    """Portfolio TWR stays invariant to a huge late deposit; benchmark TWR matches pure index growth."""
    from stock_portfolio_tracker.returns import twr_daily_returns

    dates = pd.date_range("2026-01-01", periods=4, freq="D")
    # Day 0: deposit 1,000 -> NAV 1,000 (0%)
    # Day 1: +20% -> NAV 1,200
    # Day 2: big deposit +10,000 at start of day (base 11,200), flat 0% -> NAV 11,200
    # Day 3: +10% -> NAV 12,320
    # True cumulative TWR = (1.20 * 1.00 * 1.10) - 1 = +32.00%
    # Simple ROI = (12,320 - 11,000) / 11,000 = +12.00% (heavily diluted by late deposit!)
    nav = pd.DataFrame(
        {
            "nav_pln": [1000.0, 1200.0, 11200.0, 12320.0],
            "deposits_pln": [1000.0, 1000.0, 11000.0, 11000.0],
            "gross_deposits_pln": [1000.0, 1000.0, 11000.0, 11000.0],
        },
        index=dates,
    )
    daily_twr = twr_daily_returns(nav, "pln")
    bench_levels = {
        "sp500": pd.Series([100.0, 105.0, 110.0, 125.0], index=dates),
        "nasdaq100": pd.Series([200.0, 220.0, 210.0, 240.0], index=dates),
    }

    roi_data = prepare_return_comparison_data(nav, {}, "pln")
    twr_data = prepare_twr_comparison_data(nav, daily_twr, bench_levels, "pln")

    assert roi_data.final_portfolio == pytest.approx(12.0, abs=1e-9)
    assert twr_data.final_portfolio == pytest.approx(32.0, abs=1e-9)
    assert twr_data.portfolio_monthly.iloc[0] == pytest.approx(0.0, abs=1e-9)
    assert twr_data.portfolio_monthly.iloc[-1] == pytest.approx(32.0, abs=1e-9)
    assert twr_data.benchmarks_monthly["sp500"].iloc[0] == pytest.approx(0.0, abs=1e-9)
    assert twr_data.final_returns["sp500"] == pytest.approx(25.0, abs=1e-9)
    assert twr_data.final_returns["nasdaq100"] == pytest.approx(20.0, abs=1e-9)


def test_build_twr_comparison_figure_preserves_visibility_and_structure():
    from stock_portfolio_tracker.returns import twr_daily_returns

    nav = _sample_nav()
    daily_twr = twr_daily_returns(nav, "pln")
    levels = {
        "sp500": pd.Series([100, 104, 108, 107, 112, 118], index=nav.index, dtype=float),
        "nasdaq100": pd.Series([200, 210, 220, 215, 230, 244], index=nav.index, dtype=float),
    }
    fig = build_twr_comparison_figure(
        nav,
        daily_twr,
        levels,
        "pln",
        visible={"sp500": True, "nasdaq100": False},
    )
    assert len(fig.data) == 3
    assert fig.data[0].visible is True
    assert fig.data[1].visible is True
    assert fig.data[2].visible is False
    assert "Time-Weighted Return (TWR)" in fig.layout.title.text
    assert fig.layout.title.x == 0.5


def test_custom_benchmark_payload_includes_both_roi_and_twr(monkeypatch):
    from stock_portfolio_tracker.models import Account, Transaction
    from stock_portfolio_tracker.report import build_custom_benchmark_payload

    dates = pd.date_range("2026-01-01", periods=3, freq="D")
    fx = pd.DataFrame({"USDPLN": [4.0, 4.0, 4.4], "EURPLN": [4.3, 4.3, 4.3]}, index=dates)
    account = Account(
        account_id="acc1",
        currency="PLN",
        transactions=[
            Transaction(
                id="1",
                account_id="acc1",
                timestamp=dates[0],
                type="transfer_in",
                symbol=None,
                amount=1000.0,
                currency="PLN",
            ),
            Transaction(
                id="2",
                account_id="acc1",
                timestamp=dates[1],
                type="transfer_in",
                symbol=None,
                amount=1000.0,
                currency="PLN",
            ),
        ],
    )
    nav = pd.DataFrame(
        {
            "nav_pln": [1000.0, 2000.0, 2200.0],
            "deposits_pln": [1000.0, 2000.0, 2000.0],
            "gross_deposits_pln": [1000.0, 2000.0, 2000.0],
        },
        index=dates,
    )
    # Stock stays flat at 100 USD while USDPLN rises +10% (4.0 -> 4.4):
    # Pure PLN TWR = (100*4.4)/(100*4.0) - 1 = +10.00%
    idx = pd.Series([100.0, 100.0, 100.0], index=dates)
    monkeypatch.setattr("stock_portfolio_tracker.report.instrument_currency", lambda _t: "USD")
    monkeypatch.setattr("stock_portfolio_tracker.report.fetch_fx_rates", lambda **_kw: fx)

    payload = build_custom_benchmark_payload(
        [account], nav, "AAPL", currency="pln", index_series=idx
    )
    assert payload["final_return"] == pytest.approx(10.0, abs=0.01)
    assert payload["twr_final_return"] == pytest.approx(10.0, abs=0.01)
    assert payload["twr_x"] == ["2026-01-01", "2026-01-02", "2026-01-03"]
    assert payload["twr_y"] == [0.0, 0.0, 10.0]
    assert "(10.00%)" in str(payload["twr_trace_name"])
