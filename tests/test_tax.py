"""Unit and regression tests for Polish PIT-38 FIFO tax, D-1 NBP Table A rates, and dividends."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

import pandas as pd
import pytest

from stock_portfolio_tracker.models import Account, Transaction
from stock_portfolio_tracker.tax import (
    compute_pit38_report,
    compute_trade_stats,
    lookup_nbp_d_minus_1_rate,
)


def _tx(
    tx_id: str,
    account_id: str,
    currency: str,
    tx_type: str,
    ts: str,
    amount: float | str,
    *,
    symbol: str | None = None,
    shares: float | str | None = None,
    price: float | str | None = None,
    comment: str = "",
    commission: float | str | None = None,
    raw_type: str = "",
) -> Transaction:
    return Transaction(
        id=tx_id,
        account_id=account_id,
        currency=currency,
        type=tx_type,  # type: ignore[arg-type]
        timestamp=datetime.fromisoformat(ts),
        symbol=symbol,
        amount=Decimal(str(amount)),
        shares=Decimal(str(shares)) if shares is not None else None,
        price=Decimal(str(price)) if price is not None else None,
        comment=comment,
        commission=Decimal(str(commission)) if commission is not None else None,
        raw_type=raw_type,
    )


def test_nbp_d_minus_1_lookback_across_weekends_and_polish_holidays():
    """Transactions on Monday after May 1 & May 3 holidays must use Apr 30 NBP Table A rate."""
    # NBP publishes Table A on Thu 2026-04-30 (3.9500) and Mon 2026-05-04 (4.0500).
    # Fri 2026-05-01 is Labour Day (no NBP table), Sat May 2 & Sun May 3 are weekend.
    nbp_dates = pd.to_datetime(["2026-04-29", "2026-04-30", "2026-05-04", "2026-05-05"])
    fx = pd.DataFrame(
        {
            "USDPLN": [3.9100, 3.9500, 4.0500, 4.0800],
            "EURPLN": [4.2500, 4.3000, 4.3600, 4.3900],
        },
        index=nbp_dates,
    )

    # Monday May 4 -> skips Sun May 3, Sat May 2, Fri May 1 -> Thu Apr 30
    mon_lookup = lookup_nbp_d_minus_1_rate("USD", "2026-05-04 15:35:00", fx)
    assert mon_lookup.rate == Decimal("3.95")
    assert mon_lookup.effective_date == "2026-04-30"

    # Saturday May 2 -> skips Fri May 1 -> Thu Apr 30
    sat_lookup = lookup_nbp_d_minus_1_rate("EUR", "2026-05-02 10:00:00", fx)
    assert sat_lookup.rate == Decimal("4.3")
    assert sat_lookup.effective_date == "2026-04-30"

    # Tuesday May 5 -> uses Monday May 4
    tue_lookup = lookup_nbp_d_minus_1_rate("USD", "2026-05-05 16:00:00", fx)
    assert tue_lookup.rate == Decimal("4.05")
    assert tue_lookup.effective_date == "2026-05-04"

    # PLN transactions always use 1:1
    pln_lookup = lookup_nbp_d_minus_1_rate("PLN", "2026-05-04", fx)
    assert pln_lookup.rate == Decimal("1")

    # Missing preceding NBP rate raises ValueError in strict mode
    with pytest.raises(ValueError, match="No NBP Table A mid rate"):
        lookup_nbp_d_minus_1_rate("USD", "2026-04-29", fx)


def test_fifo_partial_lot_splits_across_multiple_years_with_commissions():
    """Partial FIFO sales consume oldest lots first, pro-rate buy commissions, and preserve remainders."""
    fx = pd.DataFrame(
        {
            "USDPLN": [4.0000, 3.9000, 4.1000, 4.2000],
            "EURPLN": [4.3000, 4.3000, 4.4000, 4.5000],
        },
        index=pd.to_datetime(["2024-01-09", "2024-03-14", "2025-05-08", "2026-02-10"]),
    )

    usd_acc = Account(
        account_id="usd-1",
        currency="USD",
        transactions=[
            # Lot 1 on 2024-01-10 (D-1 = 2024-01-09 @ 4.00): 10 sh @ $100 + $5 buy comm = $1005
            _tx(
                "b1",
                "usd-1",
                "USD",
                "buy",
                "2024-01-10 15:30:00",
                "-1005.00",
                symbol="AAPL.US",
                shares=10,
                price=100,
            ),
            # Lot 2 on 2024-03-15 (D-1 = 2024-03-14 @ 3.90): 10 sh @ $120 + $4 buy comm = $1204
            _tx(
                "b2",
                "usd-1",
                "USD",
                "buy",
                "2024-03-15 15:30:00",
                "-1204.00",
                symbol="AAPL.US",
                shares=10,
                price=120,
            ),
            # Sale 1 on 2025-05-09 (D-1 = 2025-05-08 @ 4.10): 14 sh @ $150 ($2100 gross), $7 sell comm -> $2093 net
            _tx(
                "s1",
                "usd-1",
                "USD",
                "sell",
                "2025-05-09 16:00:00",
                "2093.00",
                symbol="AAPL.US",
                shares=14,
                price=150,
            ),
            # Sale 2 on 2026-02-11 (D-1 = 2026-02-10 @ 4.20): remaining 6 sh @ $140 ($840 gross), $3 explicit comm
            _tx(
                "s2",
                "usd-1",
                "USD",
                "sell",
                "2026-02-11 16:00:00",
                "840.00",
                symbol="AAPL.US",
                shares=6,
                price=140,
                commission="3.00",
            ),
        ],
    )

    report = compute_pit38_report([usd_acc], fx=fx)
    assert report.open_lots_count == 0
    assert len(report.fifo_matches) == 3

    # Match 1 (2025): all 10 shares of Lot 1
    # Revenue: 10 * 150 * 4.10 = 6150.00 PLN
    # Acq cost: 1000 * 4.00 = 4000.00 PLN
    # Buy comm: 5 * 4.00 = 20.00 PLN; Sell comm (10/14 of $7 * 4.10 = 28.70): 20.50 PLN -> total comm 40.50 PLN
    m1, m2, m3 = report.fifo_matches
    assert m1.tax_year == 2025
    assert m1.shares == pytest.approx(10.0)
    assert m1.buy_nbp_date == "2024-01-09"
    assert m1.sell_nbp_date == "2025-05-08"
    assert m1.revenue_pln == pytest.approx(6150.00)
    assert m1.acquisition_cost_pln == pytest.approx(4000.00)
    assert m1.commission_pln == pytest.approx(40.50)
    assert m1.deductible_cost_pln == pytest.approx(4040.50)

    # Match 2 (2025): 4 shares sliced from Lot 2 (4/10 of $1200 * 3.90 = 1872.00 PLN; 4/10 of $4 * 3.90 = 6.24 PLN)
    # Sell comm remainder: 28.70 - 20.50 = 8.20 PLN -> total comm = 6.24 + 8.20 = 14.44 PLN
    assert m2.tax_year == 2025
    assert m2.shares == pytest.approx(4.0)
    assert m2.revenue_pln == pytest.approx(2460.00)
    assert m2.acquisition_cost_pln == pytest.approx(1872.00)
    assert m2.commission_pln == pytest.approx(14.44)

    y2025 = report.by_year[2025]
    assert y2025.section_c_revenue_pln == pytest.approx(8610.00)
    assert y2025.section_c_costs_pln == pytest.approx(5926.94)
    assert y2025.section_c_income_pln == pytest.approx(2683.06)
    assert y2025.section_c_tax_pln == pytest.approx(round(2683.06 * 0.19, 2))
    assert y2025.section_c_tax_base_rounded_pln == 2683
    assert y2025.section_c_tax_rounded_pln == round(2683 * 0.19)

    # Match 3 (2026): remaining 6 shares of Lot 2 -> exact remaining acq cost = 4680 - 1872 = 2808.00 PLN
    # Remaining buy comm = 15.60 - 6.24 = 9.36 PLN + sell comm ($3 * 4.20 = 12.60 PLN) = 21.96 PLN
    assert m3.tax_year == 2026
    assert m3.shares == pytest.approx(6.0)
    assert m3.acquisition_cost_pln == pytest.approx(2808.00)
    assert m3.commission_pln == pytest.approx(21.96)
    assert m3.revenue_pln == pytest.approx(840.0 * 4.20)


def test_separate_commission_rows_and_legacy_close_trade_rows():
    """Standalone XTB Commission rows and split Stock sell + Close trade rows settle accurately."""
    fx = pd.DataFrame(
        {"USDPLN": [4.0000, 4.1000], "EURPLN": [4.3000, 4.4000]},
        index=pd.to_datetime(["2025-01-02", "2025-02-03"]),
    )
    acc = Account(
        account_id="legacy-usd",
        currency="USD",
        transactions=[
            _tx(
                "1",
                "legacy-usd",
                "USD",
                "buy",
                "2025-01-03 10:00:00",
                "-100.00",
                symbol="MSFT.US",
                shares=1,
                price=100,
            ),
            _tx(
                "2",
                "legacy-usd",
                "USD",
                "other",
                "2025-01-03 10:00:01",
                "-2.00",
                symbol="MSFT.US",
                raw_type="Commission",
                comment="Brokerage commission",
            ),
            # Legacy XTB split: Stock sell records returned cost (50.00), Close trade records profit (+10.00)
            _tx(
                "3",
                "legacy-usd",
                "USD",
                "sell",
                "2025-02-04 14:00:00",
                "50.00",
                symbol="MSFT.US",
                shares=0.5,
                price=120,
            ),
            _tx(
                "4",
                "legacy-usd",
                "USD",
                "close_trade",
                "2025-02-04 14:00:00",
                "10.00",
                symbol="MSFT.US",
            ),
            _tx(
                "5",
                "legacy-usd",
                "USD",
                "other",
                "2025-02-04 14:00:01",
                "-1.50",
                symbol="MSFT.US",
                raw_type="Sec fee",
                comment="SEC fee",
            ),
        ],
    )
    pit = compute_pit38_report([acc], fx=fx)
    assert len(pit.fifo_matches) == 1
    m = pit.fifo_matches[0]
    # Proceeds: 0.5 * $120 = $60 * 4.10 = 246.00 PLN (not $50!)
    assert m.proceeds_orig == pytest.approx(60.00)
    assert m.revenue_pln == pytest.approx(246.00)
    # Acq cost: 0.5 * $100 * 4.00 = 200.00 PLN
    # Commissions: 0.5 * ($2 * 4.00) + ($1.50 * 4.10) = 4.00 + 6.15 = 10.15 PLN
    assert m.acquisition_cost_pln == pytest.approx(200.00)
    assert m.commission_pln == pytest.approx(10.15)
    assert m.gain_loss_pln == pytest.approx(35.85)


def test_loss_year_and_dividend_wht_credit_cap_across_currencies():
    """Section C losses yield 0 PLN Section C tax without offsetting dividends; >15% foreign WHT caps at UPO 15%."""
    fx = pd.DataFrame(
        {
            "USDPLN": [4.0000, 3.8000],
            "EURPLN": [4.4000, 4.3000],
        },
        index=pd.to_datetime(["2025-03-10", "2025-06-10"]),
    )

    usd_acc = Account(
        account_id="u1",
        currency="USD",
        transactions=[
            # Buy 10 @ $100 (D-1 = 4.00 -> 4000 PLN), sell 10 @ $90 (D-1 = 3.80 -> 3420 PLN) => -580 PLN loss
            _tx(
                "u-b",
                "u1",
                "USD",
                "buy",
                "2025-03-11 15:00:00",
                "-1000.00",
                symbol="AMD.US",
                shares=10,
                price=100,
            ),
            _tx(
                "u-s",
                "u1",
                "USD",
                "sell",
                "2025-06-11 15:00:00",
                "900.00",
                symbol="AMD.US",
                shares=10,
                price=90,
            ),
            # US Dividend $100 on 2025-06-11 (D-1 = 3.80 -> 380.00 PLN gross; 19% = 72.20 PLN)
            # 15% WHT = -$15 (57.00 PLN) -> Polish tax due = 72.20 - 57.00 = 15.20 PLN (4%)
            _tx("u-d", "u1", "USD", "dividend", "2025-06-11 12:00:00", "100.00", symbol="KO.US"),
            _tx(
                "u-w",
                "u1",
                "USD",
                "withholding_tax",
                "2025-06-11 12:01:00",
                "-15.00",
                symbol="KO.US",
            ),
        ],
    )
    eur_acc = Account(
        account_id="e1",
        currency="EUR",
        transactions=[
            # German Dividend €100 on 2025-06-11 (D-1 = 4.30 -> 430.00 PLN gross; 19% = 81.70 PLN)
            # German 26.38% WHT = -€26.38 (113.43 PLN) -> UPO PL-DE caps credit at 15% (64.50 PLN),
            # leaving 17.20 PLN (4%) due in Poland (excess over 15% is reclaimed from German BZSt, not PIT-38).
            _tx("e-d", "e1", "EUR", "dividend", "2025-06-11 13:00:00", "100.00", symbol="SAP.DE"),
            _tx(
                "e-w",
                "e1",
                "EUR",
                "withholding_tax",
                "2025-06-11 13:01:00",
                "-26.38",
                symbol="SAP.DE",
            ),
            # Zero-WHT ETF Dividend €50 on 2025-06-11 (D-1 = 4.30 -> 215.00 PLN gross; 19% = 40.85 PLN due)
            _tx("e-d2", "e1", "EUR", "dividend", "2025-06-11 14:00:00", "50.00", symbol="VUSA.DE"),
        ],
    )

    pit = compute_pit38_report([usd_acc, eur_acc], fx=fx)
    y2025 = pit.by_year[2025]

    assert y2025.section_c_revenue_pln == pytest.approx(3420.00)
    assert y2025.section_c_costs_pln == pytest.approx(4000.00)
    assert y2025.section_c_income_pln == 0.0
    assert y2025.section_c_loss_pln == pytest.approx(580.00)
    assert y2025.section_c_tax_pln == 0.0

    assert y2025.dividends_count == 3
    assert y2025.dividends_gross_pln == pytest.approx(380.00 + 430.00 + 215.00)
    assert y2025.dividends_wht_paid_pln == pytest.approx(57.00 + 113.43)
    # Credited WHT = 57.00 (US 15%) + 64.50 (DE capped at UPO 15%!) + 0.00 (ETF) = 121.50 PLN
    assert y2025.dividends_wht_credit_pln == pytest.approx(121.50)
    # Net dividend tax to pay = 15.20 (US 4%) + 17.20 (DE 4%) + 40.85 (ETF 19%) = 73.25 PLN
    assert y2025.dividends_tax_due_pln == pytest.approx(73.25)
    # PIT-38 Section G statutory rounding: Poz. 47 = round(194.75) = 195, Poz. 48 = round(121.50) = 122 -> Poz. 49 = 73 PLN
    assert y2025.dividends_polish_tax_19_rounded_pln == 195
    assert y2025.dividends_wht_credit_rounded_pln == 122
    assert y2025.dividends_tax_due_rounded_pln == 73
    # Section C loss (-580 PLN) does not offset Section G dividend tax
    assert y2025.total_tax_due_pln == pytest.approx(73.25)
    assert y2025.total_tax_due_rounded_pln == 73


def test_fifo_preserves_cost_basis_across_stock_splits():
    """A 2-for-1 stock split doubles FIFO lot shares while preserving original D-1 PLN cost basis."""
    fx = pd.DataFrame(
        {"USDPLN": [4.0000, 4.2000], "EURPLN": [4.3000, 4.4000]},
        index=pd.to_datetime(["2025-01-09", "2025-06-09"]),
    )
    acc = Account(
        account_id="u1",
        currency="USD",
        transactions=[
            # Buy 5 shares @ $200 = $1000 (4000 PLN at 4.00)
            _tx(
                "b1",
                "u1",
                "USD",
                "buy",
                "2025-01-10 15:00:00",
                "-1000.00",
                symbol="NVDA.US",
                shares=5,
                price=200,
            ),
            # After 2:1 split on 2025-03-01, lot holds 10 shares @ $100 cost basis; sell 6 shares @ $130
            _tx(
                "s1",
                "u1",
                "USD",
                "sell",
                "2025-06-10 15:00:00",
                "780.00",
                symbol="NVDA.US",
                shares=6,
                price=130,
            ),
        ],
    )
    pit = compute_pit38_report([acc], fx=fx, splits={"NVDA.US": {"2025-03-01": 2.0}})
    assert len(pit.fifo_matches) == 1
    m = pit.fifo_matches[0]
    assert m.shares == pytest.approx(6.0)
    # 6 out of 10 post-split shares = 60% of 4000 PLN = 2400.00 PLN cost basis
    assert m.acquisition_cost_pln == pytest.approx(2400.00)
    assert m.revenue_pln == pytest.approx(780.0 * 4.20)
    stats = compute_trade_stats(pit)
    assert stats["win_rate"] == 1.0
    assert stats["profit_factor"] is None  # zero losing trades


def test_split_on_first_purchase_day_does_not_double_split_post_split_lot():
    """Regression: a lot purchased ON the split effective date is already post-split."""
    fx = pd.DataFrame(
        {"USDPLN": [4.0000, 4.1000], "EURPLN": [4.3000, 4.4000]},
        index=pd.to_datetime(["2025-02-28", "2025-06-09"]),
    )
    acc = Account(
        account_id="u1",
        currency="USD",
        transactions=[
            _tx(
                "b-on-split",
                "u1",
                "USD",
                "buy",
                "2025-03-03 15:00:00",
                "-1000.00",
                symbol="NVDA.US",
                shares=10,
                price=100,
            ),
            _tx(
                "s-later",
                "u1",
                "USD",
                "sell",
                "2025-06-10 15:00:00",
                "1200.00",
                symbol="NVDA.US",
                shares=10,
                price=120,
            ),
        ],
    )
    pit = compute_pit38_report([acc], fx=fx, splits={"NVDA.US": {"2025-03-03": 2.0}})
    assert pit.open_lots_count == 0
    assert len(pit.fifo_matches) == 1
    assert pit.fifo_matches[0].acquisition_cost_pln == pytest.approx(4000.00)
    # 2025 is a completed prior calendar year relative to 2026
    assert pit.by_year[2025].is_ytd is False


def test_early_january_fx_cache_requires_prior_year_d_minus_1_lookback(tmp_path, monkeypatch):
    """Regression: cache starting on Jan 2 must refresh to fetch Dec 29 D-1 NBP rate."""
    from stock_portfolio_tracker import fx as fx_mod

    monkeypatch.setattr(fx_mod, "CACHE_DIR", tmp_path)
    stale_cache = pd.DataFrame(
        {"USDPLN": [3.99], "EURPLN": [4.34], "EURUSD": [4.34 / 3.99], "USDEUR": [3.99 / 4.34]},
        index=pd.to_datetime(["2024-01-02"]),
    )
    stale_cache.to_parquet(tmp_path / "fx_rates_v3.parquet")

    full_dates = pd.to_datetime(["2023-12-22", "2023-12-29", "2024-01-02", "2024-01-03"])
    monkeypatch.setattr(
        fx_mod,
        "_nbp_series",
        lambda code, start, end=None: pd.Series(
            [3.92, 3.9350, 3.98, 3.99] if code.lower() == "usd" else [4.31, 4.3480, 4.35, 4.36],
            index=full_dates,
            name=f"{code.upper()}PLN",
        ),
    )

    loaded = fx_mod.fetch_fx_rates(start="2024-01-02", end="2024-01-04", use_cache=True)
    jan2_nbp = lookup_nbp_d_minus_1_rate("USD", "2024-01-02 10:00:00", loaded)
    assert jan2_nbp.effective_date == "2023-12-29"
    assert jan2_nbp.rate == Decimal("3.935")


def test_eurozone_xtb_suffixes_and_direct_pln_cash_ledger():
    """Verify Eurozone XTB ticker mappings and direct PLN bank deposits in CashLedger."""
    from stock_portfolio_tracker.cash import build_cash_ledger
    from stock_portfolio_tracker.prices import xtb_to_yahoo

    assert xtb_to_yahoo("ASML.NL") == "ASML.AS"
    assert xtb_to_yahoo("MC.FR") == "MC.PA"
    assert xtb_to_yahoo("SAN.ES") == "SAN.MC"
    assert xtb_to_yahoo("ENI.IT") == "ENI.MI"

    pln_acc = Account(
        account_id="pln-direct",
        currency="PLN",
        transactions=[
            _tx("d1", "pln-direct", "PLN", "transfer_in", "2025-04-10 09:00:00", "2500.00"),
        ],
    )
    ledger = build_cash_ledger([pln_acc])
    assert ledger.deposits_pln == Decimal("2500.00")


def test_cross_currency_us_and_gbx_trades_on_pln_account_use_pln_cash_amounts():
    """Regression: selling a USD or GBX stock on a PLN account must use PLN cash proceeds, not USD/GBX quote price."""
    pln_acc = Account(
        account_id="pln-1",
        currency="PLN",
        transactions=[
            # Buy 10 NVDA.US @ $100 on a PLN account (XTB debited 4,020.00 PLN including 0.5% FX)
            _tx(
                "b-us",
                "pln-1",
                "PLN",
                "buy",
                "2025-02-10 15:30:00",
                "-4020.00",
                symbol="NVDA.US",
                shares=10,
                price=100,
            ),
            # Sell 10 NVDA.US @ $120 on PLN account (XTB credited 4,800.00 PLN)
            # Bug previously used 10 * 120 = 1,200 PLN revenue instead of 4,800 PLN!
            _tx(
                "s-us",
                "pln-1",
                "PLN",
                "sell",
                "2025-04-10 16:00:00",
                "4800.00",
                symbol="NVDA.US",
                shares=10,
                price=120,
            ),
            # Buy 100 UK stock quoted in GBX pence (250p = £2.50 -> 1,300.00 PLN) and sell @ 300p -> 1,560.00 PLN
            _tx(
                "b-uk",
                "pln-1",
                "PLN",
                "buy",
                "2025-03-03 10:00:00",
                "-1300.00",
                symbol="BARC.UK",
                shares=100,
                price=250,
            ),
            _tx(
                "s-uk",
                "pln-1",
                "PLN",
                "sell",
                "2025-05-05 10:00:00",
                "1560.00",
                symbol="BARC.UK",
                shares=100,
                price=300,
            ),
        ],
    )
    pit = compute_pit38_report([pln_acc])
    y2025 = pit.by_year[2025]
    assert y2025.section_c_revenue_pln == pytest.approx(4800.00 + 1560.00)
    assert y2025.section_c_costs_pln == pytest.approx(4020.00 + 1300.00)
    assert y2025.section_c_income_pln == pytest.approx(780.00 + 260.00)
    assert y2025.section_c_tax_rounded_pln == round(1040 * 0.19)


def test_ike_ikze_accounts_and_polish_domestic_dividends_excluded_from_pit38(tmp_path):
    """Regression: IKE/IKZE accounts and domestic GPW (.PL) dividends must not create Polish PIT-38 tax."""
    from stock_portfolio_tracker.parser import load_csv

    ike_csv = tmp_path / "IKE_99999999_2025-01-01_2025-12-31.csv"
    ike_csv.write_text(
        "Account number;99999999\n"
        "Cash Operations\n"
        "Type;Ticker;Instrument;Time;Amount;ID;Comment;Product\n"
        "Stock purchase;PKN.PL;Orlen;2025-01-10 10:00:00;-1000,00;1;OPEN BUY 10 @ 100.00;My Trades\n"
        "Stock sell;PKN.PL;Orlen;2025-06-10 10:00:00;1500,00;2;CLOSE BUY 10 @ 150.00;My Trades\n"
        "Dividend;PKN.PL;Orlen;2025-07-10 10:00:00;200,00;3;Polish dividend;My Trades\n",
        encoding="utf-8",
    )
    ike_acc = load_csv(ike_csv)
    assert ike_acc.tax_exempt is True

    # Regular taxable PLN account with:
    # - domestic Polish dividend with 19% Polish WHT (excluded from PIT-38)
    # - domestic Polish dividend credited net without WHT row (excluded from PIT-38 -> no double 19%!)
    # - dual-listed foreign issuer on GPW (.PL) with 15% foreign WHT (kept in PIT-38 -> 4% due!)
    taxable_pln = Account(
        account_id="pln-std",
        currency="PLN",
        transactions=[
            _tx(
                "d1", "pln-std", "PLN", "dividend", "2025-05-15 10:00:00", "100.00", symbol="PKN.PL"
            ),
            _tx(
                "w1",
                "pln-std",
                "PLN",
                "withholding_tax",
                "2025-05-15 10:01:00",
                "-19.00",
                symbol="PKN.PL",
            ),
            _tx(
                "d2", "pln-std", "PLN", "dividend", "2025-06-20 10:00:00", "81.00", symbol="XTB.PL"
            ),
            _tx(
                "d3", "pln-std", "PLN", "dividend", "2025-08-10 10:00:00", "100.00", symbol="PCO.PL"
            ),
            _tx(
                "w3",
                "pln-std",
                "PLN",
                "withholding_tax",
                "2025-08-10 10:01:00",
                "-15.00",
                symbol="PCO.PL",
            ),
        ],
    )

    pit = compute_pit38_report([ike_acc, taxable_pln])
    assert pit.excluded_tax_exempt_accounts == 1
    assert pit.excluded_polish_dividends_count == 2
    y2025 = pit.by_year[2025]
    assert y2025.section_c_revenue_pln == 0.0
    assert y2025.dividends_count == 1
    assert y2025.dividends_tax_due_pln == pytest.approx(4.00)
    assert y2025.total_tax_due_rounded_pln == 4


def test_t1_t2_settlement_dates_year_boundary_and_nbp_rate():
    """Regression: US T+1 & EU T+2 settlement dates govern both NBP D-1 rate and tax year at year-end."""
    from datetime import date

    from stock_portfolio_tracker.tax import settlement_date_for_trade

    # US T+1 (since 2024-05-28): Dec 31, 2025 settles Jan 2, 2026 (skips Jan 1 holiday) -> 2026 tax year!
    assert settlement_date_for_trade("AAPL.US", date(2025, 12, 31)) == date(2026, 1, 2)
    # US T+1 normal Monday: May 5 settles May 6 -> D-1 NBP is May 5 (trade date itself!)
    assert settlement_date_for_trade("AAPL.US", date(2025, 5, 5)) == date(2025, 5, 6)
    # EU T+2: Dec 30, 2025 settles Jan 2, 2026 -> 2026 tax year!
    assert settlement_date_for_trade("SAP.DE", date(2025, 12, 30)) == date(2026, 1, 2)

    fx = pd.DataFrame(
        {
            "USDPLN": [3.9500, 4.0000, 4.0500, 4.1000],
            "EURPLN": [4.2500, 4.3000, 4.3500, 4.4000],
        },
        index=pd.to_datetime(["2025-05-02", "2025-05-05", "2025-12-30", "2025-12-31"]),
    )
    acc = Account(
        account_id="u-settle",
        currency="USD",
        transactions=[
            # Buy on Mon 2025-05-05 -> settles Tue 2025-05-06 -> NBP D-1 = 2025-05-05 (4.0000, NOT Fri 3.95!)
            _tx(
                "b1",
                "u-settle",
                "USD",
                "buy",
                "2025-05-05 16:00:00",
                "-1000.00",
                symbol="AAPL.US",
                shares=10,
                price=100,
            ),
            # Sell on Wed 2025-12-31 -> settles Fri 2026-01-02 -> tax year 2026, NBP D-1 = 2025-12-31 (4.1000)
            _tx(
                "s1",
                "u-settle",
                "USD",
                "sell",
                "2025-12-31 18:00:00",
                "1200.00",
                symbol="AAPL.US",
                shares=10,
                price=120,
            ),
        ],
    )
    pit = compute_pit38_report([acc], fx=fx)
    assert len(pit.fifo_matches) == 1
    m = pit.fifo_matches[0]
    assert m.buy_settlement_date == "2025-05-06"
    assert m.buy_nbp_date == "2025-05-05"
    assert m.buy_nbp_rate == pytest.approx(4.00)
    assert m.sell_settlement_date == "2026-01-02"
    assert m.sell_nbp_date == "2025-12-31"
    assert m.tax_year == 2026
    assert pit.by_year[2025].section_c_revenue_pln == 0.0
    assert pit.by_year[2026].section_c_revenue_pln == pytest.approx(1200.00 * 4.10)
    assert pit.by_year[2026].section_c_costs_pln == pytest.approx(1000.00 * 4.00)


def test_cfd_close_trades_prior_year_loss_carryforward_and_uk_upo_cap():
    """Regression: unpaired CFD close_trade rows enter Section C, 5-year losses offset future gains, UK UPO caps at 10%."""
    fx = pd.DataFrame(
        {
            "USDPLN": [4.0000, 4.0000, 4.0000],
            "GBPPLN": [5.0000, 5.0000, 5.0000],
        },
        index=pd.to_datetime(["2018-06-01", "2024-06-01", "2025-06-01"]),
    )
    acc = Account(
        account_id="cfd-loss",
        currency="USD",
        transactions=[
            # 2018 CFD loss -$500 (-2000 PLN) -> expires before 2025 (2025 - 2018 = 7 > 5 years!)
            _tx(
                "c-old",
                "cfd-loss",
                "USD",
                "close_trade",
                "2018-06-05 12:00:00",
                "-500.00",
                symbol="US100",
            ),
            # 2024 CFD loss -$250 (-1000 PLN) -> valid carryforward into 2025
            _tx(
                "c-24",
                "cfd-loss",
                "USD",
                "close_trade",
                "2024-06-05 12:00:00",
                "-250.00",
                symbol="US100",
            ),
            # 2025 CFD profit +$750 (+3000 PLN) -> after 1000 PLN loss from 2024, taxable base = 2000 PLN -> 19% = 380 PLN
            _tx(
                "c-25",
                "cfd-loss",
                "USD",
                "close_trade",
                "2025-06-05 12:00:00",
                "750.00",
                symbol="US100",
            ),
            # 2025 US dividend without W-8BEN (30% WHT): $100 = 400 PLN, 19% = 76 PLN, UPO cap 15% = 60 PLN -> 16 PLN due
            _tx(
                "d-us",
                "cfd-loss",
                "USD",
                "dividend",
                "2025-06-05 12:00:00",
                "100.00",
                symbol="MSFT.US",
            ),
            _tx(
                "w-us",
                "cfd-loss",
                "USD",
                "withholding_tax",
                "2025-06-05 12:01:00",
                "-30.00",
                symbol="MSFT.US",
            ),
        ],
    )
    gbp_acc = Account(
        account_id="uk-reit",
        currency="GBP",
        transactions=[
            # 2025 UK REIT PID dividend £100 = 500 PLN, 20% WHT -> UPO PL-UK caps credit at 10% (50 PLN) -> 45 PLN due (9%)
            _tx(
                "d-uk",
                "uk-reit",
                "GBP",
                "dividend",
                "2025-06-05 12:00:00",
                "100.00",
                symbol="LAND.UK",
            ),
            _tx(
                "w-uk",
                "uk-reit",
                "GBP",
                "withholding_tax",
                "2025-06-05 12:01:00",
                "-20.00",
                symbol="LAND.UK",
            ),
        ],
    )
    pit = compute_pit38_report([acc, gbp_acc], fx=fx)
    y2024 = pit.by_year[2024]
    y2025 = pit.by_year[2025]
    assert y2024.cfd_count == 1
    assert y2024.section_c_loss_pln == pytest.approx(1000.00)
    assert y2024.section_c_tax_rounded_pln == 0

    assert y2025.cfd_count == 1
    assert y2025.section_c_revenue_pln == pytest.approx(3000.00)
    assert y2025.prior_loss_deducted_pln == pytest.approx(1000.00)
    assert y2025.section_c_tax_base_rounded_pln == 2000
    assert y2025.section_c_tax_rounded_pln == 380
    # Dividends: 16 PLN (US 30% WHT capped at 15%) + 45 PLN (UK 20% WHT capped at 10%) = 61 PLN
    assert y2025.dividends_tax_due_pln == pytest.approx(61.00)
    assert y2025.dividends_tax_due_rounded_pln == 61
    assert y2025.total_tax_due_rounded_pln == 441
