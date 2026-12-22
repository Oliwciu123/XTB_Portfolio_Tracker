"""Polish PIT-38 tax engine: FIFO capital gains, T+1/T+2 settlement NBP D-1 FX, CFD, UPO WHT credits, and loss carryforward."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

import pandas as pd

from stock_portfolio_tracker.fx import fetch_fx_rates, fetch_nbp_currency_series
from stock_portfolio_tracker.models import Account, Transaction
from stock_portfolio_tracker.prices import warsaw_today

PIT38_TAX_RATE = Decimal("0.19")
DEFAULT_UPO_WHT_CAP = Decimal("0.15")
LOSS_CARRYFORWARD_YEARS = 5
LOSS_ONETIME_CAP_PLN = Decimal("5000000.00")
CENT = Decimal("0.01")
SHARES_EPS = Decimal("0.00000001")
US_T1_EFFECTIVE_DATE = date(2024, 5, 28)
CA_T1_EFFECTIVE_DATE = date(2024, 5, 27)

_POLISH_SUFFIXES = (".PL", ".WA", ".WSE")
_US_SUFFIXES = (".US", ".USD")
_CA_SUFFIXES = (".CA", ".TO")
_UK_SUFFIXES = (".UK", ".GB", ".LSE")
_JP_SUFFIXES = (".JP", ".T")
_EUR_SUFFIXES = (".DE", ".FR", ".NL", ".ES", ".IT", ".PT", ".BE", ".AT", ".IE", ".FI", ".EUR")

_SUFFIX_QUOTE_CURRENCY: dict[str, str] = {
    "PL": "PLN",
    "WA": "PLN",
    "WSE": "PLN",
    "US": "USD",
    "USD": "USD",
    "DE": "EUR",
    "FR": "EUR",
    "NL": "EUR",
    "ES": "EUR",
    "IT": "EUR",
    "PT": "EUR",
    "BE": "EUR",
    "AT": "EUR",
    "IE": "EUR",
    "FI": "EUR",
    "EUR": "EUR",
    "UK": "GBX",
    "GB": "GBX",
    "LSE": "GBX",
    "CH": "CHF",
    "SW": "CHF",
    "SE": "SEK",
    "ST": "SEK",
    "DK": "DKK",
    "NO": "NOK",
    "CZ": "CZK",
    "JP": "JPY",
    "CA": "CAD",
    "TO": "CAD",
}

_COMMISSION_TOKENS = (
    "commission",
    "prowizja",
    "sec fee",
    "stamp",
    "brokerage",
    "ftt",
    "transaction tax",
    "opłata transakcyjna",
    "oplata transakcyjna",
)


def _q2(val: Decimal) -> Decimal:
    return val.quantize(CENT, rounding=ROUND_HALF_UP)


def _round_full_pln(val: Decimal) -> int:
    if val <= 0:
        return 0
    return int(val.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def _instrument_quote_currency(symbol: str | None) -> str | None:
    if not symbol or "." not in symbol:
        return None
    suffix = symbol.rsplit(".", 1)[-1].strip().upper()
    return _SUFFIX_QUOTE_CURRENCY.get(suffix)


def _price_matches_account_currency(
    symbol: str | None,
    account_currency: str,
    gross_est: Decimal | None,
    cash_flow: Decimal,
) -> bool:
    """Return True only when comment unit price is denominated in the account currency."""
    if gross_est is None or gross_est <= 0:
        return False
    quote_ccy = _instrument_quote_currency(symbol)
    acc_ccy = (account_currency or "").strip().upper()
    if quote_ccy is not None and quote_ccy != acc_ccy:
        return False
    # Guard against unrecognized cross-currency or minor-unit (GBX pence) mismatches.
    if cash_flow > Decimal("10"):
        ratio = gross_est / cash_flow
        if ratio < Decimal("0.75") or ratio > Decimal("1.35"):
            return False
    return True


def _add_settlement_days(trade_day: date, days: int, *, include_dec26: bool = True) -> date:
    """Advance ``trade_day`` by ``days`` settlement business days (skipping weekends & year-end holidays)."""
    current = trade_day
    added = 0
    while added < days:
        current += timedelta(days=1)
        if current.weekday() >= 5:
            continue
        md = (current.month, current.day)
        if md in ((1, 1), (12, 25)) or (include_dec26 and md == (12, 26)):
            continue
        added += 1
    return current


def settlement_date_for_trade(symbol: str | None, trade_day: date) -> date:
    """Return stock/ETF legal ownership transfer date (US T+1 since 2024-05-28; EU/GPW T+2)."""
    sym = (symbol or "").strip().upper()
    if sym.endswith(_US_SUFFIXES):
        cycle = 1 if trade_day >= US_T1_EFFECTIVE_DATE else 2
        return _add_settlement_days(trade_day, cycle, include_dec26=False)
    if sym.endswith(_CA_SUFFIXES):
        cycle = 1 if trade_day >= CA_T1_EFFECTIVE_DATE else 2
        return _add_settlement_days(trade_day, cycle, include_dec26=True)
    return _add_settlement_days(trade_day, 2, include_dec26=True)


def _treaty_wht_cap_rate(symbol: str | None) -> Decimal:
    """Maximum creditable foreign dividend WHT rate under Poland's UPO treaties (Art. 30a ust. 9)."""
    sym = (symbol or "").strip().upper()
    if sym.endswith(_UK_SUFFIXES) or sym.endswith(_JP_SUFFIXES):
        return Decimal("0.10")
    return DEFAULT_UPO_WHT_CAP


def _is_polish_domestic_dividend(symbol: str | None, currency: str, eff_wht_pct: float) -> bool:
    """Detect domestic Polish GPW dividends settled by Polish payer (excluded from PIT-38)."""
    sym = (symbol or "").strip().upper()
    if not sym.endswith(_POLISH_SUFFIXES):
        return False
    # 19% Polish payer withholding settles the tax regardless of account currency.
    if 18.5 <= eff_wht_pct <= 19.5:
        return True
    # Net PLN credit with 0 WHT row on a .PL stock is also domestic Polish dividend after payer tax.
    # Dual-listed foreign issuers on GPW with non-19% foreign WHT (e.g. 15% LU/NL) remain taxable.
    return (currency or "").strip().upper() == "PLN" and eff_wht_pct == 0.0


@dataclass(frozen=True)
class NbpRateLookup:
    currency: str
    rate: Decimal
    effective_date: str


@dataclass
class _FifoLot:
    tx_id: str
    buy_date: str
    remaining_shares: Decimal
    unit_price_orig: Decimal
    remaining_principal_orig: Decimal
    remaining_principal_pln: Decimal
    remaining_buy_comm_orig: Decimal
    remaining_buy_comm_pln: Decimal
    nbp_rate: Decimal
    nbp_date: str
    buy_settlement_date: str = ""


@dataclass(frozen=True)
class FifoLotMatch:
    tax_year: int
    account_id: str
    symbol: str
    currency: str
    buy_tx_id: str
    sell_tx_id: str
    buy_date: str
    sell_date: str
    shares: float
    buy_price_orig: float
    sell_price_orig: float
    cost_orig: float
    proceeds_orig: float
    buy_commission_orig: float
    sell_commission_orig: float
    buy_nbp_rate: float
    buy_nbp_date: str
    sell_nbp_rate: float
    sell_nbp_date: str
    acquisition_cost_pln: float
    commission_pln: float
    deductible_cost_pln: float
    revenue_pln: float
    gain_loss_pln: float
    buy_settlement_date: str = ""
    sell_settlement_date: str = ""


@dataclass(frozen=True)
class DividendTaxEntry:
    tax_year: int
    account_id: str
    symbol: str
    currency: str
    tx_id: str
    date: str
    gross_orig: float
    wht_orig: float
    wht_rate_pct: float
    nbp_rate: float
    nbp_date: str
    wht_nbp_rate: float
    wht_nbp_date: str
    gross_pln: float
    wht_paid_pln: float
    polish_tax_19_pln: float
    wht_credit_pln: float
    tax_due_pln: float


@dataclass(frozen=True)
class Pit38YearSummary:
    year: int
    is_ytd: bool
    sold_lots_count: int
    section_c_revenue_pln: float
    section_c_costs_pln: float
    section_c_commissions_pln: float
    section_c_income_pln: float
    section_c_loss_pln: float
    section_c_net_pln: float
    section_c_tax_base_rounded_pln: int
    section_c_tax_pln: float
    section_c_tax_rounded_pln: int
    dividends_count: int
    dividends_gross_pln: float
    dividends_polish_tax_19_pln: float
    dividends_wht_paid_pln: float
    dividends_wht_credit_pln: float
    dividends_tax_due_pln: float
    dividends_tax_due_rounded_pln: int
    total_tax_due_pln: float
    total_tax_due_rounded_pln: int
    prior_loss_deducted_pln: float = 0.0
    cfd_count: int = 0
    cfd_revenue_pln: float = 0.0
    cfd_costs_pln: float = 0.0
    dividends_polish_tax_19_rounded_pln: int = 0
    dividends_wht_credit_rounded_pln: int = 0


@dataclass(frozen=True)
class Pit38Report:
    available_years: list[int]
    latest_year: int | None
    by_year: dict[int, Pit38YearSummary]
    all_years_summary: Pit38YearSummary
    fifo_matches: list[FifoLotMatch]
    dividends: list[DividendTaxEntry]
    open_lots_count: int
    excluded_tax_exempt_accounts: int = 0
    excluded_polish_dividends_count: int = 0

    def to_payload(self) -> dict[str, object]:
        return {
            "available_years": self.available_years,
            "latest_year": self.latest_year,
            "by_year": {str(yr): asdict(summary) for yr, summary in self.by_year.items()},
            "all_years_summary": asdict(self.all_years_summary),
            "fifo_matches": [asdict(m) for m in self.fifo_matches],
            "dividends": [asdict(d) for d in self.dividends],
            "open_lots_count": self.open_lots_count,
            "excluded_tax_exempt_accounts": self.excluded_tax_exempt_accounts,
            "excluded_polish_dividends_count": self.excluded_polish_dividends_count,
        }


def lookup_nbp_d_minus_1_rate(
    currency: str,
    tx_date: date | datetime | pd.Timestamp | str,
    fx: pd.DataFrame,
    *,
    allow_boundary_fallback: bool = False,
) -> NbpRateLookup:
    """Return official NBP Table A mid rate from the last business day preceding ``tx_date``."""
    code = currency.strip().upper()
    day = pd.Timestamp(tx_date).normalize()
    if code == "PLN":
        return NbpRateLookup(
            currency="PLN", rate=Decimal("1"), effective_date=day.strftime("%Y-%m-%d")
        )

    nbp_df = fx.attrs.get("nbp_table_a", fx) if fx is not None else pd.DataFrame()
    col = f"{code}PLN"
    if nbp_df is None or nbp_df.empty or col not in nbp_df.columns:
        raise ValueError(f"Missing NBP Table A exchange-rate column {col} for PIT-38 valuation.")

    series = nbp_df[col].dropna().sort_index()
    if series.empty:
        raise ValueError(f"Empty NBP Table A exchange-rate series {col} for PIT-38 valuation.")

    prior = series.loc[series.index < day]
    if not prior.empty:
        eff_day = pd.Timestamp(prior.index[-1]).strftime("%Y-%m-%d")
        return NbpRateLookup(
            currency=code,
            rate=Decimal(str(float(prior.iloc[-1]))),
            effective_date=eff_day,
        )

    if allow_boundary_fallback and day == pd.Timestamp(series.index[0]).normalize():
        eff_day = pd.Timestamp(series.index[0]).strftime("%Y-%m-%d")
        return NbpRateLookup(
            currency=code,
            rate=Decimal(str(float(series.iloc[0]))),
            effective_date=eff_day,
        )

    raise ValueError(
        f"No NBP Table A mid rate available before {day.strftime('%Y-%m-%d')} for {code}."
    )


def _is_commission_tx(tx: Transaction) -> bool:
    if tx.type != "other" or not tx.symbol or tx.amount >= 0:
        return False
    haystack = f"{tx.raw_type} {tx.comment}".lower()
    return any(tok in haystack for tok in _COMMISSION_TOKENS)


def _ensure_fx_for_tax(
    accounts: list[Account],
    fx: pd.DataFrame | None,
    use_cache: bool,
) -> pd.DataFrame:
    all_txs = [tx for acc in accounts for tx in acc.transactions]
    if not all_txs:
        return pd.DataFrame()

    min_date = min(tx.timestamp for tx in all_txs).date().isoformat()
    max_date = (
        min(
            pd.Timestamp(max(tx.timestamp for tx in all_txs).date()) + pd.Timedelta(days=6),
            warsaw_today() + pd.Timedelta(days=1),
        )
        .date()
        .isoformat()
    )

    if fx is None:
        fx = fetch_fx_rates(start=min_date, end=max_date, use_cache=use_cache, refresh_latest=False)

    needed_currencies = {
        tx.currency.upper() for tx in all_txs if tx.currency and tx.currency.upper() != "PLN"
    }
    is_yahoo_fallback = fx.attrs.get("fx_source") == "yahoo" and "nbp_table_a" not in fx.attrs
    nbp_base = (
        pd.DataFrame()
        if is_yahoo_fallback
        else (fx.attrs.get("nbp_table_a", fx).copy() if not fx.empty else pd.DataFrame())
    )
    missing_cols = [c for c in sorted(needed_currencies) if f"{c}PLN" not in nbp_base.columns]
    if missing_cols:
        extra_series = {
            f"{code}PLN": fetch_nbp_currency_series(
                code, start=min_date, end=max_date, use_cache=use_cache
            )
            for code in missing_cols
        }
        extra_df = pd.DataFrame(extra_series)
        nbp_base = (
            nbp_base.join(extra_df, how="outer").sort_index() if not nbp_base.empty else extra_df
        )
        fx = fx.copy()
        for col_name, ser in extra_series.items():
            fx[col_name] = ser.reindex(fx.index, method="ffill")
        fx.attrs["nbp_table_a"] = nbp_base
    return fx


def _build_summary(
    year: int,
    is_ytd: bool,
    matches: list[FifoLotMatch],
    standalone_commissions_pln: Decimal,
    dividends: list[DividendTaxEntry],
    *,
    cfd_count: int = 0,
    cfd_revenue_pln: Decimal = Decimal("0.00"),
    cfd_costs_pln: Decimal = Decimal("0.00"),
    prior_loss_deducted_pln: Decimal = Decimal("0.00"),
) -> Pit38YearSummary:
    rev_dec = sum((Decimal(str(m.revenue_pln)) for m in matches), Decimal("0.00")) + cfd_revenue_pln
    cost_dec = (
        sum((Decimal(str(m.deductible_cost_pln)) for m in matches), Decimal("0.00"))
        + standalone_commissions_pln
        + cfd_costs_pln
    )
    comm_dec = (
        sum((Decimal(str(m.commission_pln)) for m in matches), Decimal("0.00"))
        + standalone_commissions_pln
    )
    rev_q = _q2(rev_dec)
    cost_q = _q2(cost_dec)
    comm_q = _q2(comm_dec)
    net_q = _q2(rev_q - cost_q)
    inc_q = net_q if net_q > 0 else Decimal("0.00")
    loss_q = abs(net_q) if net_q < 0 else Decimal("0.00")

    prior_ded_q = min(inc_q, max(Decimal("0.00"), _q2(prior_loss_deducted_pln)))
    taxable_inc_q = max(Decimal("0.00"), _q2(inc_q - prior_ded_q))

    sec_c_tax_exact = _q2(taxable_inc_q * PIT38_TAX_RATE) if taxable_inc_q > 0 else Decimal("0.00")
    sec_c_base_rounded = _round_full_pln(taxable_inc_q)
    sec_c_tax_rounded = (
        _round_full_pln(Decimal(sec_c_base_rounded) * PIT38_TAX_RATE)
        if sec_c_base_rounded > 0
        else 0
    )

    div_gross = _q2(sum((Decimal(str(d.gross_pln)) for d in dividends), Decimal("0.00")))
    div_pl_19 = _q2(sum((Decimal(str(d.polish_tax_19_pln)) for d in dividends), Decimal("0.00")))
    div_wht_paid = _q2(sum((Decimal(str(d.wht_paid_pln)) for d in dividends), Decimal("0.00")))
    div_wht_cred = _q2(sum((Decimal(str(d.wht_credit_pln)) for d in dividends), Decimal("0.00")))
    div_due = _q2(sum((Decimal(str(d.tax_due_pln)) for d in dividends), Decimal("0.00")))

    # PIT-38 Section G (Art. 63 § 1 Ordynacja podatkowa): Poz. 47 & 48 rounded to full PLN, Poz. 49 = Poz. 47 - Poz. 48.
    div_pl_19_rounded = _round_full_pln(div_pl_19)
    div_wht_cred_rounded = min(div_pl_19_rounded, _round_full_pln(div_wht_cred))
    div_due_rounded = max(0, div_pl_19_rounded - div_wht_cred_rounded)

    total_exact = _q2(sec_c_tax_exact + div_due)
    total_rounded = sec_c_tax_rounded + div_due_rounded

    return Pit38YearSummary(
        year=year,
        is_ytd=is_ytd,
        sold_lots_count=len(matches),
        section_c_revenue_pln=float(rev_q),
        section_c_costs_pln=float(cost_q),
        section_c_commissions_pln=float(comm_q),
        section_c_income_pln=float(inc_q),
        section_c_loss_pln=float(loss_q),
        section_c_net_pln=float(net_q),
        section_c_tax_base_rounded_pln=sec_c_base_rounded,
        section_c_tax_pln=float(sec_c_tax_exact),
        section_c_tax_rounded_pln=sec_c_tax_rounded,
        dividends_count=len(dividends),
        dividends_gross_pln=float(div_gross),
        dividends_polish_tax_19_pln=float(div_pl_19),
        dividends_wht_paid_pln=float(div_wht_paid),
        dividends_wht_credit_pln=float(div_wht_cred),
        dividends_tax_due_pln=float(div_due),
        dividends_tax_due_rounded_pln=div_due_rounded,
        total_tax_due_pln=float(total_exact),
        total_tax_due_rounded_pln=total_rounded,
        prior_loss_deducted_pln=float(prior_ded_q),
        cfd_count=cfd_count,
        cfd_revenue_pln=float(_q2(cfd_revenue_pln)),
        cfd_costs_pln=float(_q2(cfd_costs_pln)),
        dividends_polish_tax_19_rounded_pln=div_pl_19_rounded,
        dividends_wht_credit_rounded_pln=div_wht_cred_rounded,
    )


def compute_pit38_report(
    accounts: list[Account],
    fx: pd.DataFrame | None = None,
    *,
    splits: dict[str, dict[str, float]] | None = None,
    use_cache: bool = True,
    allow_boundary_fallback: bool = False,
    last_date: date | pd.Timestamp | None = None,
    use_settlement_dates: bool = True,
) -> Pit38Report:
    """Compute Polish PIT-38 capital-gains (FIFO + CFD) and foreign dividend tax settlements."""
    taxable_accounts = [acc for acc in accounts if not getattr(acc, "tax_exempt", False)]
    excluded_tax_exempt_accounts = len(accounts) - len(taxable_accounts)
    all_txs = [tx for acc in taxable_accounts for tx in acc.transactions]
    if not all_txs:
        empty_sum = _build_summary(0, False, [], Decimal("0.00"), [])
        return Pit38Report(
            available_years=[],
            latest_year=None,
            by_year={},
            all_years_summary=empty_sum,
            fifo_matches=[],
            dividends=[],
            open_lots_count=0,
            excluded_tax_exempt_accounts=excluded_tax_exempt_accounts,
            excluded_polish_dividends_count=0,
        )

    fx_df = _ensure_fx_for_tax(taxable_accounts, fx, use_cache=use_cache)

    # Index paired close_trade rows per (account_id, symbol, date); unpaired ones are CFD closures.
    close_trades_by_key: dict[tuple[str, str, date], list[Transaction]] = {}
    symbolless_close_trades: list[Transaction] = []
    commission_txs: list[Transaction] = []
    trade_txs: list[Transaction] = []
    dividend_txs: list[Transaction] = []
    wht_txs: list[Transaction] = []

    for acc in taxable_accounts:
        for tx in acc.transactions:
            if tx.type == "close_trade":
                if tx.symbol:
                    key = (tx.account_id, tx.symbol, tx.timestamp.date())
                    close_trades_by_key.setdefault(key, []).append(tx)
                else:
                    symbolless_close_trades.append(tx)
            elif _is_commission_tx(tx):
                commission_txs.append(tx)
            elif tx.type in ("buy", "sell") and tx.symbol and tx.shares:
                trade_txs.append(tx)
            elif tx.type == "dividend" and tx.amount > 0:
                dividend_txs.append(tx)
            elif tx.type == "withholding_tax":
                wht_txs.append(tx)

    for bucket in close_trades_by_key.values():
        bucket.sort(key=lambda t: t.timestamp)

    # Pair standalone commission rows with same-day buy or sell of (account_id, symbol)
    buy_extra_comm: dict[int, list[tuple[Decimal, Decimal]]] = {}
    sell_extra_comm: dict[int, list[tuple[Decimal, Decimal]]] = {}
    standalone_comm_by_year: dict[int, Decimal] = {}

    trades_by_key_day: dict[tuple[str, str, date], list[Transaction]] = {}
    for tx in trade_txs:
        trades_by_key_day.setdefault(
            (tx.account_id, tx.symbol or "", tx.timestamp.date()), []
        ).append(tx)

    for comm_tx in sorted(commission_txs, key=lambda t: t.timestamp):
        comm_orig = abs(comm_tx.amount)
        candidates = trades_by_key_day.get(
            (comm_tx.account_id, comm_tx.symbol or "", comm_tx.timestamp.date()), []
        )
        if candidates:
            target_tx = min(
                candidates,
                key=lambda t: (
                    abs((t.timestamp - comm_tx.timestamp).total_seconds()),
                    0 if t.type == "sell" else 1,
                ),
            )
            comm_ref_day = (
                settlement_date_for_trade(target_tx.symbol, target_tx.timestamp.date())
                if use_settlement_dates
                else comm_tx.timestamp.date()
            )
            nbp = lookup_nbp_d_minus_1_rate(
                comm_tx.currency,
                comm_ref_day,
                fx_df,
                allow_boundary_fallback=allow_boundary_fallback,
            )
            comm_pln = comm_orig * nbp.rate
            target_map = sell_extra_comm if target_tx.type == "sell" else buy_extra_comm
            target_map.setdefault(id(target_tx), []).append((comm_orig, comm_pln))
        else:
            nbp = lookup_nbp_d_minus_1_rate(
                comm_tx.currency,
                comm_tx.timestamp,
                fx_df,
                allow_boundary_fallback=allow_boundary_fallback,
            )
            comm_pln = comm_orig * nbp.rate
            yr = comm_tx.timestamp.year
            standalone_comm_by_year[yr] = standalone_comm_by_year.get(yr, Decimal("0.00")) + _q2(
                comm_pln
            )

    # Sort buy/sell chronologically; on identical timestamps process buys before sells.
    trade_txs.sort(key=lambda t: (t.timestamp, 0 if t.type == "buy" else 1))

    # Pre-organize split dates per symbol
    split_events: dict[str, list[tuple[date, Decimal]]] = {}
    for sym, sym_splits in (splits or {}).items():
        parsed_splits = sorted(
            (pd.Timestamp(day_str).date(), Decimal(str(ratio)))
            for day_str, ratio in sym_splits.items()
            if ratio and float(ratio) > 0 and float(ratio) != 1.0
        )
        if parsed_splits:
            split_events[sym] = parsed_splits
    applied_splits: dict[tuple[str, str], set[date]] = {}

    open_lots: dict[tuple[str, str], list[_FifoLot]] = {}
    fifo_matches: list[FifoLotMatch] = []

    for tx in trade_txs:
        symbol = tx.symbol or ""
        lot_key = (tx.account_id, symbol)
        tx_day = tx.timestamp.date()
        settle_day = settlement_date_for_trade(symbol, tx_day) if use_settlement_dates else tx_day

        # Apply stock splits effective on or before tx_day strictly to lots opened before sp_date.
        if symbol in split_events:
            done = applied_splits.setdefault(lot_key, set())
            for sp_date, sp_ratio in split_events[symbol]:
                if sp_date <= tx_day and sp_date not in done:
                    sp_iso = sp_date.isoformat()
                    for lot in open_lots.get(lot_key, []):
                        if lot.buy_date < sp_iso:
                            lot.remaining_shares *= sp_ratio
                            lot.unit_price_orig /= sp_ratio
                    done.add(sp_date)

        shares = Decimal(str(tx.shares))
        nbp = lookup_nbp_d_minus_1_rate(
            tx.currency,
            settle_day,
            fx_df,
            allow_boundary_fallback=allow_boundary_fallback,
        )

        if tx.type == "buy":
            cash_outflow = abs(tx.amount)
            explicit_comm = abs(Decimal(str(tx.commission))) if tx.commission is not None else None
            gross_est = (
                (shares * Decimal(str(tx.price))).quantize(CENT, rounding=ROUND_HALF_UP)
                if tx.price is not None
                else None
            )
            same_ccy = _price_matches_account_currency(symbol, tx.currency, gross_est, cash_outflow)

            if explicit_comm is not None:
                if (
                    same_ccy
                    and gross_est is not None
                    and abs(cash_outflow - (gross_est + explicit_comm)) <= Decimal("0.02")
                ):
                    principal_orig = cash_outflow - explicit_comm
                else:
                    principal_orig = cash_outflow
                buy_comm_orig = explicit_comm
            elif same_ccy and gross_est is not None and cash_outflow > gross_est + CENT:
                principal_orig = gross_est
                buy_comm_orig = cash_outflow - gross_est
            else:
                principal_orig = cash_outflow
                buy_comm_orig = Decimal("0")

            principal_pln = principal_orig * nbp.rate
            buy_comm_pln = buy_comm_orig * nbp.rate

            for ex_orig, ex_pln in buy_extra_comm.get(id(tx), []):
                buy_comm_orig += ex_orig
                buy_comm_pln += ex_pln

            unit_price = (
                Decimal(str(tx.price))
                if (same_ccy and tx.price is not None)
                else (principal_orig / shares)
            )
            open_lots.setdefault(lot_key, []).append(
                _FifoLot(
                    tx_id=tx.id,
                    buy_date=tx_day.isoformat(),
                    remaining_shares=shares,
                    unit_price_orig=unit_price,
                    remaining_principal_orig=principal_orig,
                    remaining_principal_pln=principal_pln,
                    remaining_buy_comm_orig=buy_comm_orig,
                    remaining_buy_comm_pln=buy_comm_pln,
                    nbp_rate=nbp.rate,
                    nbp_date=nbp.effective_date,
                    buy_settlement_date=settle_day.isoformat(),
                )
            )

        elif tx.type == "sell":
            lots = open_lots.get(lot_key, [])
            if not lots:
                raise ValueError(
                    f"PIT-38 FIFO error: sale of {symbol} on {tx_day} has no preceding purchase lots."
                )

            close_queue = close_trades_by_key.get((tx.account_id, symbol, tx_day), [])
            paired_close = close_queue.pop(0) if close_queue else None
            close_pnl = paired_close.amount if paired_close is not None else Decimal("0")

            explicit_comm = abs(Decimal(str(tx.commission))) if tx.commission is not None else None
            net_cash = max(Decimal("0.00"), tx.amount + close_pnl)
            gross_est = (
                (shares * Decimal(str(tx.price))).quantize(CENT, rounding=ROUND_HALF_UP)
                if tx.price is not None
                else None
            )
            same_ccy = _price_matches_account_currency(symbol, tx.currency, gross_est, net_cash)

            if same_ccy and gross_est is not None:
                gross_proceeds_orig = gross_est
                embedded_comm = (
                    gross_proceeds_orig - net_cash
                    if (gross_proceeds_orig - net_cash) > CENT
                    else Decimal("0")
                )
            else:
                # Cross-currency trade (e.g. US stock sold on PLN account) or GBX quote:
                # net_cash is already settled in tx.currency by XTB.
                gross_proceeds_orig = net_cash
                embedded_comm = Decimal("0")

            if explicit_comm is not None:
                if embedded_comm > 0 and abs(embedded_comm - explicit_comm) <= Decimal("0.02"):
                    sell_comm_orig = explicit_comm
                else:
                    sell_comm_orig = embedded_comm + explicit_comm
            else:
                sell_comm_orig = embedded_comm

            sell_comm_pln_total = sell_comm_orig * nbp.rate
            for ex_orig, ex_pln in sell_extra_comm.get(id(tx), []):
                sell_comm_orig += ex_orig
                sell_comm_pln_total += ex_pln

            total_revenue_pln_q = _q2(gross_proceeds_orig * nbp.rate)
            total_sell_comm_pln_q = _q2(sell_comm_pln_total)
            sell_unit_price = (
                Decimal(str(tx.price))
                if (same_ccy and tx.price is not None)
                else (gross_proceeds_orig / shares)
            )

            to_sell = shares
            pending_slices: list[tuple[_FifoLot, Decimal, bool]] = []
            while to_sell > SHARES_EPS:
                if not lots:
                    raise ValueError(
                        f"PIT-38 FIFO error: sale of {symbol} ({shares} sh) on {tx_day} exceeds open FIFO lots."
                    )
                head = lots[0]
                if head.remaining_shares <= to_sell + SHARES_EPS:
                    take = head.remaining_shares
                    to_sell = max(Decimal("0"), to_sell - take)
                    lots.pop(0)
                    pending_slices.append((head, take, True))
                else:
                    take = to_sell
                    to_sell = Decimal("0")
                    pending_slices.append((head, take, False))

            rem_rev_pln = total_revenue_pln_q
            rem_proceeds_orig = gross_proceeds_orig
            rem_sell_comm_orig = sell_comm_orig
            rem_sell_comm_pln = total_sell_comm_pln_q

            for idx, (lot, take, exhausted) in enumerate(pending_slices):
                is_last_slice = idx == len(pending_slices) - 1
                sale_fraction = take / shares

                if exhausted:
                    acq_orig = lot.remaining_principal_orig
                    acq_pln_q = _q2(lot.remaining_principal_pln)
                    b_comm_orig = lot.remaining_buy_comm_orig
                    b_comm_pln_q = _q2(lot.remaining_buy_comm_pln)
                else:
                    lot_fraction = take / lot.remaining_shares
                    acq_orig = (lot.remaining_principal_orig * lot_fraction).quantize(
                        CENT, rounding=ROUND_HALF_UP
                    )
                    acq_pln_q = _q2(lot.remaining_principal_pln * lot_fraction)
                    b_comm_orig = (lot.remaining_buy_comm_orig * lot_fraction).quantize(
                        CENT, rounding=ROUND_HALF_UP
                    )
                    b_comm_pln_q = _q2(lot.remaining_buy_comm_pln * lot_fraction)
                    lot.remaining_shares -= take
                    lot.remaining_principal_orig -= acq_orig
                    lot.remaining_principal_pln -= Decimal(str(acq_pln_q))
                    lot.remaining_buy_comm_orig -= b_comm_orig
                    lot.remaining_buy_comm_pln -= Decimal(str(b_comm_pln_q))

                if is_last_slice:
                    slice_proceeds_orig = rem_proceeds_orig
                    slice_rev_pln = rem_rev_pln
                    slice_s_comm_orig = rem_sell_comm_orig
                    slice_s_comm_pln = rem_sell_comm_pln
                else:
                    slice_proceeds_orig = _q2(gross_proceeds_orig * sale_fraction)
                    slice_rev_pln = _q2(total_revenue_pln_q * sale_fraction)
                    slice_s_comm_orig = _q2(sell_comm_orig * sale_fraction)
                    slice_s_comm_pln = _q2(total_sell_comm_pln_q * sale_fraction)
                    rem_proceeds_orig -= slice_proceeds_orig
                    rem_rev_pln -= slice_rev_pln
                    rem_sell_comm_orig -= slice_s_comm_orig
                    rem_sell_comm_pln -= slice_s_comm_pln

                comm_pln = _q2(b_comm_pln_q + slice_s_comm_pln)
                ded_cost_pln = _q2(acq_pln_q + comm_pln)
                gain_pln = _q2(slice_rev_pln - ded_cost_pln)

                fifo_matches.append(
                    FifoLotMatch(
                        tax_year=settle_day.year,
                        account_id=tx.account_id,
                        symbol=symbol,
                        currency=tx.currency.upper(),
                        buy_tx_id=lot.tx_id,
                        sell_tx_id=tx.id,
                        buy_date=lot.buy_date,
                        sell_date=tx_day.isoformat(),
                        shares=float(take),
                        buy_price_orig=float(lot.unit_price_orig),
                        sell_price_orig=float(sell_unit_price),
                        cost_orig=float(_q2(acq_orig)),
                        proceeds_orig=float(_q2(slice_proceeds_orig)),
                        buy_commission_orig=float(_q2(b_comm_orig)),
                        sell_commission_orig=float(_q2(slice_s_comm_orig)),
                        buy_nbp_rate=float(lot.nbp_rate),
                        buy_nbp_date=lot.nbp_date,
                        sell_nbp_rate=float(nbp.rate),
                        sell_nbp_date=nbp.effective_date,
                        acquisition_cost_pln=float(acq_pln_q),
                        commission_pln=float(comm_pln),
                        deductible_cost_pln=float(ded_cost_pln),
                        revenue_pln=float(slice_rev_pln),
                        gain_loss_pln=float(gain_pln),
                        buy_settlement_date=lot.buy_settlement_date,
                        sell_settlement_date=settle_day.isoformat(),
                    )
                )

    # Unpaired close_trade rows are standalone CFD / derivative closures taxed in Section C (T+0).
    cfd_revenue_by_year: dict[int, Decimal] = {}
    cfd_costs_by_year: dict[int, Decimal] = {}
    cfd_count_by_year: dict[int, int] = {}
    unpaired_close_trades = [
        ct for bucket in close_trades_by_key.values() for ct in bucket
    ] + symbolless_close_trades
    for ct in sorted(unpaired_close_trades, key=lambda t: t.timestamp):
        if ct.amount == 0:
            continue
        ct_nbp = lookup_nbp_d_minus_1_rate(
            ct.currency,
            ct.timestamp,
            fx_df,
            allow_boundary_fallback=allow_boundary_fallback,
        )
        ct_pln = _q2(abs(ct.amount) * ct_nbp.rate)
        yr = ct.timestamp.year
        cfd_count_by_year[yr] = cfd_count_by_year.get(yr, 0) + 1
        if ct.amount > 0:
            cfd_revenue_by_year[yr] = cfd_revenue_by_year.get(yr, Decimal("0.00")) + ct_pln
        else:
            cfd_costs_by_year[yr] = cfd_costs_by_year.get(yr, Decimal("0.00")) + ct_pln

    # Pair withholding_tax rows with dividend rows on (account_id, symbol) within [-2, +7] days
    dividend_txs.sort(key=lambda t: t.timestamp)
    wht_txs.sort(key=lambda t: t.timestamp)
    paired_whts: dict[int, list[Transaction]] = {i: [] for i in range(len(dividend_txs))}

    for wtx in wht_txs:
        best_idx: int | None = None
        best_delta: float | None = None
        for idx, dtx in enumerate(dividend_txs):
            if dtx.account_id != wtx.account_id or (dtx.symbol or "") != (wtx.symbol or ""):
                continue
            day_diff = (wtx.timestamp.date() - dtx.timestamp.date()).days
            if -2 <= day_diff <= 7:
                sec_diff = abs((wtx.timestamp - dtx.timestamp).total_seconds())
                # Prefer a dividend that doesn't already have a negative WHT attached unless this is a refund/adjustment
                already_has_wht = len(paired_whts[idx]) > 0 and wtx.amount < 0
                score = sec_diff + (86400 * 10 if already_has_wht else 0)
                if best_delta is None or score < best_delta:
                    best_delta = score
                    best_idx = idx
        if best_idx is not None:
            paired_whts[best_idx].append(wtx)

    dividend_entries: list[DividendTaxEntry] = []
    excluded_polish_dividends_count = 0
    for idx, dtx in enumerate(dividend_txs):
        div_nbp = lookup_nbp_d_minus_1_rate(
            dtx.currency,
            dtx.timestamp,
            fx_df,
            allow_boundary_fallback=allow_boundary_fallback,
        )
        gross_orig = dtx.amount
        gross_pln = _q2(gross_orig * div_nbp.rate)
        pl_tax_19 = _q2(gross_pln * PIT38_TAX_RATE)

        attached = paired_whts[idx]
        wht_orig_net = Decimal("0.00")
        wht_pln_net = Decimal("0.00")
        wht_nbp_rate = div_nbp.rate
        wht_nbp_date = div_nbp.effective_date

        for wtx in attached:
            w_nbp = lookup_nbp_d_minus_1_rate(
                wtx.currency,
                wtx.timestamp,
                fx_df,
                allow_boundary_fallback=allow_boundary_fallback,
            )
            # Negative wtx.amount means tax withheld; positive wtx.amount means WHT refund/reversal
            signed_tax_orig = -wtx.amount
            wht_orig_net += signed_tax_orig
            wht_pln_net += signed_tax_orig * w_nbp.rate
            wht_nbp_rate = w_nbp.rate
            wht_nbp_date = w_nbp.effective_date

        wht_orig_q = max(Decimal("0.00"), _q2(wht_orig_net))
        wht_paid_pln = max(Decimal("0.00"), _q2(wht_pln_net))
        eff_wht_pct = float(wht_orig_q / gross_orig * 100) if gross_orig > 0 else 0.0

        # Polish domestic GPW dividends have 19% withheld by Polish payer and are NOT reported on PIT-38.
        if _is_polish_domestic_dividend(dtx.symbol, dtx.currency, eff_wht_pct):
            excluded_polish_dividends_count += 1
            continue

        # Foreign WHT credit capped at UPO treaty rate (standard 15%; UK/JP 10%) per Art. 30a ust. 9 PIT.
        treaty_cap_pln = _q2(gross_pln * _treaty_wht_cap_rate(dtx.symbol))
        wht_credit_pln = min(wht_paid_pln, treaty_cap_pln, pl_tax_19)
        tax_due_pln = max(Decimal("0.00"), _q2(pl_tax_19 - wht_credit_pln))

        dividend_entries.append(
            DividendTaxEntry(
                tax_year=dtx.timestamp.year,
                account_id=dtx.account_id,
                symbol=dtx.symbol or "—",
                currency=dtx.currency.upper(),
                tx_id=dtx.id,
                date=dtx.timestamp.date().isoformat(),
                gross_orig=float(_q2(gross_orig)),
                wht_orig=float(wht_orig_q),
                wht_rate_pct=round(eff_wht_pct, 2),
                nbp_rate=float(div_nbp.rate),
                nbp_date=div_nbp.effective_date,
                wht_nbp_rate=float(wht_nbp_rate),
                wht_nbp_date=wht_nbp_date,
                gross_pln=float(gross_pln),
                wht_paid_pln=float(wht_paid_pln),
                polish_tax_19_pln=float(pl_tax_19),
                wht_credit_pln=float(wht_credit_pln),
                tax_due_pln=float(tax_due_pln),
            )
        )

    min_yr = min(tx.timestamp.year for tx in all_txs)
    max_tx_date = max(tx.timestamp.date() for tx in all_txs)
    ref_end_date = pd.Timestamp(last_date).date() if last_date is not None else max_tx_date
    match_max_yr = max((m.tax_year for m in fifo_matches), default=min_yr)
    max_yr = max(max_tx_date.year, ref_end_date.year, match_max_yr)
    chronological_years = list(range(min_yr, max_yr + 1))
    available_years = list(reversed(chronological_years))
    current_cal_year = int(warsaw_today().year)

    # Process years chronologically to apply 5-year Section C loss carryforward (Art. 9 ust. 3 PIT).
    loss_buckets: list[tuple[int, Decimal]] = []
    by_year: dict[int, Pit38YearSummary] = {}
    for yr in chronological_years:
        yr_matches = [m for m in fifo_matches if m.tax_year == yr]
        yr_divs = [d for d in dividend_entries if d.tax_year == yr]
        yr_comm = standalone_comm_by_year.get(yr, Decimal("0.00"))
        yr_cfd_rev = cfd_revenue_by_year.get(yr, Decimal("0.00"))
        yr_cfd_cost = cfd_costs_by_year.get(yr, Decimal("0.00"))
        yr_cfd_cnt = cfd_count_by_year.get(yr, 0)

        # Expire losses older than 5 tax years.
        loss_buckets = [
            (orig_yr, rem)
            for orig_yr, rem in loss_buckets
            if (yr - orig_yr) <= LOSS_CARRYFORWARD_YEARS and rem > 0
        ]

        pre_rev = _q2(
            sum((Decimal(str(m.revenue_pln)) for m in yr_matches), Decimal("0.00")) + yr_cfd_rev
        )
        pre_cost = _q2(
            sum((Decimal(str(m.deductible_cost_pln)) for m in yr_matches), Decimal("0.00"))
            + yr_comm
            + yr_cfd_cost
        )
        pre_net = _q2(pre_rev - pre_cost)

        prior_ded = Decimal("0.00")
        if pre_net > 0 and loss_buckets:
            rem_income = pre_net
            updated_buckets: list[tuple[int, Decimal]] = []
            for orig_yr, rem_loss in loss_buckets:
                if rem_income > 0 and rem_loss > 0:
                    avail = min(rem_loss, LOSS_ONETIME_CAP_PLN, rem_income)
                    rem_loss = _q2(rem_loss - avail)
                    prior_ded = _q2(prior_ded + avail)
                    rem_income = _q2(rem_income - avail)
                if rem_loss > 0:
                    updated_buckets.append((orig_yr, rem_loss))
            loss_buckets = updated_buckets
        elif pre_net < 0:
            loss_buckets.append((yr, abs(pre_net)))

        is_ytd = (
            yr == max_yr
            and ref_end_date < date(yr, 12, 31)
            and (last_date is not None or yr >= current_cal_year)
        )
        by_year[yr] = _build_summary(
            yr,
            is_ytd,
            yr_matches,
            yr_comm,
            yr_divs,
            cfd_count=yr_cfd_cnt,
            cfd_revenue_pln=yr_cfd_rev,
            cfd_costs_pln=yr_cfd_cost,
            prior_loss_deducted_pln=prior_ded,
        )

    # All-years aggregate preserves exact per-year statutory taxes (losses never carry backward).
    year_list = [by_year[yr] for yr in chronological_years]
    agg_rev = _q2(sum((Decimal(str(s.section_c_revenue_pln)) for s in year_list), Decimal("0.00")))
    agg_cost = _q2(sum((Decimal(str(s.section_c_costs_pln)) for s in year_list), Decimal("0.00")))
    agg_comm = _q2(
        sum((Decimal(str(s.section_c_commissions_pln)) for s in year_list), Decimal("0.00"))
    )
    agg_net = _q2(agg_rev - agg_cost)
    agg_sec_tax = _q2(sum((Decimal(str(s.section_c_tax_pln)) for s in year_list), Decimal("0.00")))
    agg_sec_tax_rnd = sum(s.section_c_tax_rounded_pln for s in year_list)
    agg_div_gross = _q2(
        sum((Decimal(str(s.dividends_gross_pln)) for s in year_list), Decimal("0.00"))
    )
    agg_div_19 = _q2(
        sum((Decimal(str(s.dividends_polish_tax_19_pln)) for s in year_list), Decimal("0.00"))
    )
    agg_div_19_rnd = sum(s.dividends_polish_tax_19_rounded_pln for s in year_list)
    agg_div_wht_paid = _q2(
        sum((Decimal(str(s.dividends_wht_paid_pln)) for s in year_list), Decimal("0.00"))
    )
    agg_div_wht_cred = _q2(
        sum((Decimal(str(s.dividends_wht_credit_pln)) for s in year_list), Decimal("0.00"))
    )
    agg_div_wht_cred_rnd = sum(s.dividends_wht_credit_rounded_pln for s in year_list)
    agg_div_due = _q2(
        sum((Decimal(str(s.dividends_tax_due_pln)) for s in year_list), Decimal("0.00"))
    )
    agg_div_due_rnd = sum(s.dividends_tax_due_rounded_pln for s in year_list)
    agg_prior_loss = _q2(
        sum((Decimal(str(s.prior_loss_deducted_pln)) for s in year_list), Decimal("0.00"))
    )
    agg_cfd_rev = _q2(sum((Decimal(str(s.cfd_revenue_pln)) for s in year_list), Decimal("0.00")))
    agg_cfd_cost = _q2(sum((Decimal(str(s.cfd_costs_pln)) for s in year_list), Decimal("0.00")))

    all_years_summary = Pit38YearSummary(
        year=0,
        is_ytd=False,
        sold_lots_count=len(fifo_matches),
        section_c_revenue_pln=float(agg_rev),
        section_c_costs_pln=float(agg_cost),
        section_c_commissions_pln=float(agg_comm),
        section_c_income_pln=float(agg_net if agg_net > 0 else Decimal("0.00")),
        section_c_loss_pln=float(abs(agg_net) if agg_net < 0 else Decimal("0.00")),
        section_c_net_pln=float(agg_net),
        section_c_tax_base_rounded_pln=sum(s.section_c_tax_base_rounded_pln for s in year_list),
        section_c_tax_pln=float(agg_sec_tax),
        section_c_tax_rounded_pln=agg_sec_tax_rnd,
        dividends_count=len(dividend_entries),
        dividends_gross_pln=float(agg_div_gross),
        dividends_polish_tax_19_pln=float(agg_div_19),
        dividends_wht_paid_pln=float(agg_div_wht_paid),
        dividends_wht_credit_pln=float(agg_div_wht_cred),
        dividends_tax_due_pln=float(agg_div_due),
        dividends_tax_due_rounded_pln=agg_div_due_rnd,
        total_tax_due_pln=float(_q2(agg_sec_tax + agg_div_due)),
        total_tax_due_rounded_pln=agg_sec_tax_rnd + agg_div_due_rnd,
        prior_loss_deducted_pln=float(agg_prior_loss),
        cfd_count=sum(s.cfd_count for s in year_list),
        cfd_revenue_pln=float(agg_cfd_rev),
        cfd_costs_pln=float(agg_cfd_cost),
        dividends_polish_tax_19_rounded_pln=agg_div_19_rnd,
        dividends_wht_credit_rounded_pln=agg_div_wht_cred_rnd,
    )
    remaining_open_lots = sum(len(v) for v in open_lots.values())

    return Pit38Report(
        available_years=available_years,
        latest_year=available_years[0] if available_years else None,
        by_year=by_year,
        all_years_summary=all_years_summary,
        fifo_matches=fifo_matches,
        dividends=dividend_entries,
        open_lots_count=remaining_open_lots,
        excluded_tax_exempt_accounts=excluded_tax_exempt_accounts,
        excluded_polish_dividends_count=excluded_polish_dividends_count,
    )


def compute_trade_stats(pit38: Pit38Report) -> dict[str, object]:
    """Compute closed-lot win rate and profit factor from FIFO lot matches."""
    matches = pit38.fifo_matches
    total = len(matches)
    if total == 0:
        return {
            "closed_lots": 0,
            "winning_lots": 0,
            "losing_lots": 0,
            "win_rate": None,
            "profit_factor": None,
        }
    wins = [m.gain_loss_pln for m in matches if m.gain_loss_pln > 0]
    losses = [m.gain_loss_pln for m in matches if m.gain_loss_pln < 0]
    gross_profit = sum(wins)
    gross_loss = abs(sum(losses))
    win_rate = len(wins) / total
    profit_factor = (gross_profit / gross_loss) if gross_loss > 0 else None
    return {
        "closed_lots": total,
        "winning_lots": len(wins),
        "losing_lots": len(losses),
        "win_rate": win_rate,
        "profit_factor": profit_factor,
    }
