"""Independent arithmetic cases, with no market API or private account dependency."""

from datetime import datetime
from decimal import Decimal

import numpy as np
import pandas as pd
import pytest

from stock_portfolio_tracker.benchmark import benchmark_in_currency, build_deposit_benchmark
from stock_portfolio_tracker.flows import build_cumulative_deposits, extract_deposits
from stock_portfolio_tracker.fx import convert_value
from stock_portfolio_tracker.models import Account, Transaction
from stock_portfolio_tracker.returns import CashFlow, compute_return_measures, xirr
from stock_portfolio_tracker.risk import (
    TRADING_DAYS,
    _max_drawdown_details,
    _sortino,
    compute_risk_stats,
    drawdown_from_returns,
    resolve_risk_free_rate,
)


def tx(code, currency, amount, kind, day="2026-10-20", comment="", symbol=None, shares=None):
    return Transaction(
        code,
        code,
        currency,
        kind,
        datetime.fromisoformat(day),
        symbol,
        Decimal(str(amount)),
        Decimal(str(shares)) if shares else None,
        comment=comment,
    )


@pytest.fixture
def fx():
    return pd.DataFrame(
        {
            "USDPLN": [4, 4.1, 4.2],
            "EURPLN": [4.4, 4.51, 4.62],
            "EURUSD": [1.1] * 3,
            "USDEUR": [1 / 1.1] * 3,
        },
        index=pd.date_range("2026-10-20", periods=3),
    )


def test_deposits_withdrawals_and_internal_conversions(fx):
    pln = Account(
        "pln",
        "PLN",
        transactions=[
            tx("pln", "PLN", 4000, "transfer_in"),
            tx(
                "pln",
                "PLN",
                -4000,
                "transfer_in",
                comment="Currency conversion, PLN to USD, Exchange rate:0.25",
            ),
        ],
    )
    usd = Account(
        "usd",
        "USD",
        transactions=[
            tx(
                "usd",
                "USD",
                1000,
                "transfer_in",
                comment="Currency conversion, PLN to USD, Exchange rate:0.25",
            ),
            tx("usd", "USD", -100, "transfer_out", "2026-10-22"),
        ],
    )
    deposits = extract_deposits([pln, usd], fx=fx)
    assert [float(d.pln_spent) for d in deposits] == [4000, -420]
    capital = build_cumulative_deposits(deposits, fx.index, fx)
    assert capital.deposits_pln.iloc[-1] == 3580
    assert capital.gross_deposits_pln.iloc[-1] == 4000
    assert capital.withdrawals_pln.iloc[-1] == 420


def test_roi_after_full_withdrawal_uses_gross_capital(fx):
    account = Account(
        "a",
        "PLN",
        transactions=[
            tx("a", "PLN", 1000, "transfer_in"),
            tx("a", "PLN", -1100, "transfer_out", "2026-10-22"),
        ],
    )
    nav = build_cumulative_deposits(extract_deposits([account]), fx.index, fx)
    nav["nav_pln"] = [1000, 1100, 0]
    result = compute_return_measures([account], nav, fx=fx)
    assert result.gain == pytest.approx(100)
    assert result.roi == pytest.approx(0.10)
    assert result.invested == 1000
    assert result.withdrawn == 1100


def test_benchmark_preserves_currency_exposure_and_cost(fx):
    account = Account(
        "a",
        "USD",
        transactions=[
            tx(
                "a",
                "USD",
                1000,
                "transfer_in",
                comment="Currency conversion, PLN to USD, Exchange rate:0.25",
            )
        ],
    )
    index = pd.Series([100, 100, 100], index=fx.index)
    result = build_deposit_benchmark([account], fx.index, currency="pln", index_series=index, fx=fx)
    assert result.tolist() == pytest.approx([4000, 4100, 4200])
    assert benchmark_in_currency(index, "EUR", "usd", fx).tolist() == pytest.approx([110] * 3)


def test_benchmark_rejects_history_starting_after_deposit(fx):
    account = Account("a", "PLN", transactions=[tx("a", "PLN", 1000, "transfer_in")])
    result = build_deposit_benchmark(
        [account], fx.index, index_series=pd.Series([10, 11], index=fx.index[1:]), fx=fx
    )
    assert result.empty


def test_no_fake_or_recursive_fx():
    with pytest.raises(ValueError, match="exchange rate"):
        convert_value(100, "USD", "PLN", pd.Series(dtype=float))


def test_sortino_uses_all_observations_and_zero_target():
    returns = pd.Series([0.02, -0.01, 0.03, -0.02])
    expected = np.sqrt(252) * 0.005 / np.sqrt((0.01**2 + 0.02**2) / 4)
    assert _sortino(returns) == pytest.approx(expected)


def test_initial_loss_is_drawdown():
    returns = pd.Series([-0.1, -0.1], index=pd.date_range("2026-01-01", periods=2))
    assert drawdown_from_returns(returns).iloc[0] == pytest.approx(-0.1)
    mdd, start, end, peak, trough, peak_is_initial = _max_drawdown_details(returns)
    assert peak_is_initial is True
    assert peak == pytest.approx(1.0)
    assert trough == pytest.approx(0.81)
    assert trough / peak - 1 == pytest.approx(mdd)
    assert start == returns.index[0]
    assert end == returns.index[1]


def test_currency_risk_free_rates_and_capm_jensen_alpha():
    rf_pln, _ = resolve_risk_free_rate("PLN", use_live=False)
    rf_usd, _ = resolve_risk_free_rate("USD", use_live=False)
    rf_eur, _ = resolve_risk_free_rate("EUR", use_live=False)
    assert rf_pln == pytest.approx(0.0375)
    assert rf_usd == pytest.approx(0.0435)
    assert rf_eur == pytest.approx(0.0275)

    idx = pd.date_range("2026-01-01", periods=20, freq="B")
    # Synthetic benchmark growing steadily with variance; portfolio = 1.5 * bench + const excess
    bench_rets = pd.Series(
        [0.01, -0.005, 0.008, -0.004, 0.012, 0.003, -0.006, 0.009, 0.002, -0.003] * 2,
        index=idx,
    )
    bench_levels = 100.0 * (1.0 + bench_rets).cumprod()
    rf = 0.05
    rf_d = rf / TRADING_DAYS
    true_alpha_annual = 0.04
    # CAPM exact construction: r_p - r_f = alpha_d + 1.5 * (r_b - r_f)
    port_rets = rf_d + (true_alpha_annual / TRADING_DAYS) + 1.5 * (bench_rets - rf_d)

    stats = compute_risk_stats(port_rets, benchmarks={"Bench": bench_levels}, risk_free_annual=rf)
    assert stats.risk_free_annual == pytest.approx(rf)
    rel = stats.benchmarks[0]
    assert rel.beta == pytest.approx(1.5, rel=1e-6)
    assert rel.alpha_annual == pytest.approx(true_alpha_annual, abs=1e-4)


def test_same_day_xirr_is_undefined():
    day = pd.Timestamp("2026-01-01")
    assert xirr([CashFlow(day, -100), CashFlow(day, 110)]) is None


def test_actual_prices_and_split_reconstruction(monkeypatch, fx):
    from stock_portfolio_tracker.portfolio import build_nav_series

    account = Account(
        "a",
        "USD",
        transactions=[
            tx(
                "a",
                "USD",
                1000,
                "transfer_in",
                comment="Currency conversion, PLN to USD, Exchange rate:0.25",
            ),
            tx("a", "USD", -1000, "buy", symbol="EX.US", shares=10),
            tx("a", "USD", 20, "dividend", "2026-10-21", symbol="EX.US"),
            tx("a", "USD", 275, "sell", "2026-10-22", symbol="EX.US", shares=5),
        ],
    )
    prices = pd.DataFrame({"EX.US": [100, 50, 55]}, index=fx.index)
    prices.attrs["splits"] = {"EX.US": {"2026-10-21": 2}}
    monkeypatch.setattr("stock_portfolio_tracker.portfolio.fetch_prices", lambda *a, **kw: prices)
    nav, _, positions = build_nav_series([account], fx=fx)
    assert nav.nav_usd.tolist() == pytest.approx([1000, 1020, 1120])
    assert positions.shares.iloc[0] == 15
    assert positions.cost_basis.iloc[0] == 750
    assert positions.unrealized_pnl.iloc[0] == 75


def test_spot_history_undoes_yahoo_split_adjustment():
    from stock_portfolio_tracker.prices import _extract_close

    frame = pd.DataFrame(
        {"Close": [50, 50, 55], "Stock Splits": [0, 2, 0]},
        index=pd.date_range("2026-10-20", periods=3),
    )
    spot = _extract_close(frame, "EX", adjusted=False)
    assert spot.tolist() == [100, 50, 55]
    assert spot.attrs["splits"] == {"2026-10-21": 2}


def test_comparison_uses_real_dates_and_same_endpoint():
    from stock_portfolio_tracker.charts import prepare_return_comparison_data

    dates = pd.date_range("2026-10-20", periods=3)
    nav = pd.DataFrame({"nav_pln": [990, 1010, 1100], "deposits_pln": [1000] * 3}, index=dates)
    data = prepare_return_comparison_data(nav, {}, "pln")
    assert data.portfolio_monthly.index[-1] == dates[-1]
    assert data.portfolio_monthly.iloc[0] == pytest.approx(-1)
    assert data.portfolio_monthly.iloc[-1] == pytest.approx(data.final_portfolio)


def test_full_report_and_live_charts_share_financial_snapshot(monkeypatch, fx, tmp_path):
    from stock_portfolio_tracker.report import (
        build_live_payload,
        collect_report_data,
        render_html_report,
    )

    account = Account(
        "a",
        "USD",
        transactions=[
            tx(
                "a",
                "USD",
                1000,
                "transfer_in",
                comment="Currency conversion, PLN to USD, Exchange rate:0.25",
            ),
            tx("a", "USD", -1000, "buy", symbol="EX.US", shares=10),
        ],
    )
    prices = pd.DataFrame({"EX.US": [100, 100, 110]}, index=fx.index)
    monkeypatch.setattr("stock_portfolio_tracker.report.fetch_fx_rates", lambda **kw: fx)
    monkeypatch.setattr("stock_portfolio_tracker.benchmark.fetch_fx_rates", lambda **kw: fx)
    monkeypatch.setattr("stock_portfolio_tracker.portfolio.fetch_prices", lambda *a, **kw: prices)
    monkeypatch.setattr("stock_portfolio_tracker.report.instrument_currency", lambda ticker: "USD")
    monkeypatch.setattr(
        "stock_portfolio_tracker.report.enrich_positions_with_sectors",
        lambda p: p.assign(sector="Technology"),
    )
    monkeypatch.setattr(
        "stock_portfolio_tracker.report.fetch_benchmarks",
        lambda tickers, **kw: {t: pd.Series([100] * 3, index=fx.index) for t in tickers},
    )
    monkeypatch.setattr(
        "stock_portfolio_tracker.report.fetch_earnings_revisions_radar",
        lambda *a, **kw: {
            "mode": "live",
            "finnhub_configured": False,
            "holdings": [],
            "summary": {},
        },
    )
    data = collect_report_data([account], refresh_latest=False)
    assert data.measures.final_value == pytest.approx(4620)
    assert data.measures.gain == pytest.approx(620)
    assert data.measures.roi == pytest.approx(0.155)
    assert data.attribution.total_gain_pln == pytest.approx(620)
    assert data.benchmarks["sp500"].iloc[-1] == pytest.approx(4200)
    report = render_html_report(data)
    live = build_live_payload(data)
    assert len(live["charts"]) == 5
    assert "chart-deposits" in live["charts"]
    assert "holdings_structure_html" in live
    for removed in (
        "chart-drawdown",
        "chart-fx",
        "chart-holdings",
        "chart-currency",
        "chart-sector",
    ):
        assert removed not in live["charts"]
        assert removed not in report
    assert all(f'id="{key}"' in report for key in live["charts"])
    assert '<script src="https://cdn.plot.ly' not in report
    assert "export-bench-csv" in report
    (tmp_path / "report.html").write_text(report, encoding="utf-8")


def test_split_metadata_survives_cache_round_trip(tmp_path):
    from stock_portfolio_tracker.prices import _load_cached_series

    price = pd.Series([100, 50], index=pd.date_range("2026-01-01", periods=2))
    price.attrs["splits"] = {"2026-01-02": 2}
    file = tmp_path / "price.parquet"
    price.to_frame("close").to_parquet(file)
    assert _load_cached_series(file).attrs["splits"] == {"2026-01-02": 2}


def test_internal_fx_transfers_move_capital_basis(fx):
    from stock_portfolio_tracker.attribution import compute_fx_attribution

    comment = "Currency conversion, PLN to USD, Exchange rate:0.25"
    pln = Account(
        "pln",
        "PLN",
        transactions=[
            tx("pln", "PLN", 4000, "transfer_in"),
            tx("pln", "PLN", -4000, "transfer_in", comment=comment),
        ],
    )
    usd = Account(
        "usd", "USD", transactions=[tx("usd", "USD", 1000, "transfer_in", comment=comment)]
    )
    nav = pd.DataFrame(
        {
            "local_pln": [0] * 3,
            "local_usd": [1000] * 3,
            "local_eur": [0] * 3,
            "deposits_pln": [4000] * 3,
        },
        index=fx.index,
    )
    result = compute_fx_attribution([pln, usd], nav, fx=fx)
    assert result.total_gain_pln == pytest.approx(200)
    assert result.fx_gain_pln == pytest.approx(200)
    assert result.investment_gain_pln == pytest.approx(0)


def test_cash_only_portfolio_can_be_valued(monkeypatch, fx):
    from stock_portfolio_tracker.portfolio import build_nav_series

    account = Account("a", "PLN", transactions=[tx("a", "PLN", 1000, "transfer_in")])
    monkeypatch.setattr(
        "stock_portfolio_tracker.portfolio.fetch_prices", lambda *a, **kw: pd.DataFrame()
    )
    nav, _, positions = build_nav_series([account], fx=fx)
    assert nav.nav_pln.tolist() == [1000] * 3
    assert positions.empty


def test_missing_batched_ticker_is_not_replaced_by_another_stock():
    from stock_portfolio_tracker.prices import _extract_close

    data = pd.DataFrame({("Close", "AAPL"): [100]}, index=[pd.Timestamp("2026-01-01")])
    assert _extract_close(data, "MSFT").empty
