"""Worked indicator calculations that end at the values shown on the dashboard."""

from __future__ import annotations

import math
from decimal import Decimal
from typing import Any

import numpy as np
import pandas as pd

from stock_portfolio_tracker.definitions import (
    METRIC_DEFINITIONS,
    get_localized_metric_copy,
)
from stock_portfolio_tracker.guide_visuals import build_core_visual, build_pit_visual
from stock_portfolio_tracker.risk import (
    TRADING_DAYS,
    _annualized_return,
    _max_drawdown_details,
    monthly_returns,
)
from stock_portfolio_tracker.tax import Pit38YearSummary, _q2

PIT_KEYS = (
    "pit38_revenue",
    "pit38_costs",
    "pit38_income",
    "pit38_wht_credit",
    "pit38_total_tax",
)


def _fmt_num(value: float | None, decimals: int = 2) -> str:
    if value is None or pd.isna(value):
        return "—"
    return f"{value:,.{decimals}f}"


def _fmt_pct(value: float | None, decimals: int = 2, sign: bool = True) -> str:
    if value is None or pd.isna(value):
        return "—"
    pattern = f"{{:+.{decimals}f}}%" if sign else f"{{:.{decimals}f}}%"
    return pattern.format(value * 100)


def _money(value: float | None, currency: str, decimals: int = 2) -> str:
    if value is None or pd.isna(value):
        return "—"
    return f"{_fmt_num(value, decimals)} {currency.upper()}"


def _step(label: str, detail: str, value: str, *, result: bool = False) -> dict[str, Any]:
    return {"label": label, "detail": detail, "value": value, "result": result}


def _finite(value: float | None) -> float | None:
    if value is None or pd.isna(value):
        return None
    number = float(value)
    if not math.isfinite(number):
        return None
    return number


def _t_pl(is_pl: bool, en: str, pl: str) -> str:
    return pl if is_pl else en


def _ranges(key: str, active: int | None, *, language: str = "en") -> list[dict[str, Any]]:
    copy = get_localized_metric_copy(key, language)
    raw_ranges = list(copy.get("ranges") or [])
    return [
        {
            "band": item["band"],
            "meaning": item["meaning"],
            "tone": item["tone"],
            "active": index == active,
        }
        for index, item in enumerate(raw_ranges)
    ]


def _pack(
    key: str,
    display: str,
    steps: list[dict[str, Any]],
    *,
    active: int | None,
    note: str = "",
    range_value: str | None = None,
    check: dict[str, Any] | None = None,
    language: str = "en",
) -> dict[str, Any]:
    copy = get_localized_metric_copy(key, language)
    if steps and steps[-1].get("result"):
        steps[-1]["value"] = display
    return {
        "key": key,
        "title": copy["title"],
        "summary": copy["summary"],
        "explanation": copy["explanation"],
        "example": copy["example"],
        "formula_tex": copy["formula_tex"],
        "display_value": display,
        "range_value": range_value or display,
        "steps": steps,
        "ranges": _ranges(key, active, language=language),
        "range_note": note,
        "check": check or {},
    }


def _primary_benchmark(data: Any):
    risk = data.risk
    return next(
        (
            item
            for item in risk.benchmarks
            if item.beta is not None or item.alpha_annual is not None
        ),
        risk.benchmarks[0] if risk.benchmarks else None,
    )


def _band_for(
    key: str, value: float | None, ctx: dict[str, Any], *, is_pl: bool = False
) -> tuple[int | None, str]:
    if value is None or (isinstance(value, float) and not math.isfinite(value)):
        return None, _t_pl(
            is_pl,
            "This report has no numeric value for the reference bands.",
            "Ten raport nie zawiera wartości liczbowej dla przedziałów referencyjnych.",
        )
    if key == "nav":
        net = ctx["net_deposits"]
        if value > net:
            return 0, ""
        if value < net:
            return 1, ""
        return None, _t_pl(
            is_pl,
            "NAV equals net deposits, so neither comparison band applies.",
            "NAV jest równe wpłatom netto, więc żaden z przedziałów nie ma zastosowania.",
        )
    if key == "contributions":
        return (0 if ctx["steady_deposits"] else 1), ""
    if key == "profit_loss":
        if value > 0:
            return 0, ""
        if value == 0:
            return 1, ""
        return 2, ""
    if key == "roi":
        if value > 0.20:
            return 0, ""
        if value >= 0:
            return 1, ""
        return 2, ""
    if key == "mwr_xirr":
        xirr = ctx.get("xirr")
        if xirr is None:
            return None, _t_pl(
                is_pl,
                "Annualized XIRR is unavailable, so the bands are not marked.",
                "Roczny XIRR jest niedostępny, więc przedziały nie zostały oznaczone.",
            )
        note = _t_pl(
            is_pl,
            "Bands use the annualized XIRR shown under the dashboard card.",
            "Przedziały odnoszą się do rocznego XIRR widocznego pod kartą wskaźnika.",
        )
        if xirr > 0.10:
            return 0, note
        if xirr >= 0.04:
            return 1, note
        if xirr < 0:
            return 2, note
        return None, _t_pl(
            is_pl,
            "Annualized XIRR is between 0% and 4%, outside the listed bands.",
            "Roczny XIRR mieści się między 0% a 4%, poza wymienionymi przedziałami.",
        )
    if key == "twr":
        bench = ctx.get("benchmark_return")
        name = ctx.get("benchmark_name") or _t_pl(is_pl, "the benchmark", "benchmarku")
        compared = (
            _t_pl(
                is_pl,
                f"Compared with {name} ({_fmt_pct(bench)}).",
                f"W porównaniu do {name} ({_fmt_pct(bench)}).",
            )
            if bench is not None
            else ""
        )
        if value < 0:
            return 2, compared
        if bench is None or not math.isfinite(float(bench)):
            return None, _t_pl(
                is_pl,
                f"No {name} return was available, so the comparison bands are not marked.",
                f"Brak danych zwrotu dla {name}, więc przedziały porównawcze nie są oznaczone.",
            )
        if value > bench:
            return 0, compared
        if 0 < value < bench:
            return 1, compared
        return None, _t_pl(
            is_pl,
            f"{compared} TWR is not strictly inside one listed band.",
            f"{compared} TWR leży na granicy wymienionych przedziałów.",
        )
    if key == "volatility":
        if value < 0.12:
            return 0, ""
        if value <= 0.22:
            return 1, ""
        if value > 0.25:
            return 2, ""
        return None, _t_pl(
            is_pl,
            "The value sits between the 12–22% and >25% bands.",
            "Wartość mieści się między przedziałami 12–22% a >25%.",
        )
    if key in {"sharpe", "sortino"}:
        if value < 0:
            return 0, ""
        if value < 1:
            return 1, ""
        if value <= 2:
            return 2, ""
        return 3, ""
    if key == "alpha":
        if value > 0.02:
            return 0, ""
        if value >= -0.02:
            return 1, ""
        return 2, ""
    if key == "beta":
        if value < 0.85:
            return 0, ""
        if value <= 1.15:
            return 1, ""
        return 2, ""
    if key == "max_drawdown":
        if value >= -0.15:
            return 0, ""
        if value >= -0.30:
            return 1, ""
        return 2, ""
    if key == "calmar":
        if value < 0:
            return 0, ""
        if value < 0.5:
            return 1, ""
        if value <= 1:
            return 2, ""
        return 3, ""
    if key == "var_95":
        if value >= -0.012:
            return 0, ""
        if value >= -0.025:
            return 1, ""
        return 2, ""
    if key == "win_rate":
        if value > 0.60:
            return 0, ""
        if value >= 0.45:
            return 1, ""
        return 2, ""
    if key == "profit_factor":
        if value < 1:
            return 0, ""
        if value < 1.5:
            return 1, ""
        if value <= 2.5:
            return 2, ""
        return 3, ""
    if key == "best_month":
        if value > 0.08:
            return 0, ""
        if value >= 0:
            return 1, ""
        return None, _t_pl(
            is_pl,
            "Every month was negative, below the listed bands.",
            "Każdy miesiąc był ujemny, poniżej wymienionych przedziałów.",
        )
    if key == "worst_month":
        if value > 0:
            return None, _t_pl(
                is_pl,
                "The worst month was positive, above the listed bands.",
                "Najgorszy miesiąc był dodatni, powyżej wymienionych przedziałów.",
            )
        if value >= -0.05:
            return 0, ""
        if value >= -0.10:
            return 1, ""
        return 2, ""
    if key == "pit38_income":
        if value > 0:
            return 0, ""
        if value < 0:
            return 1, ""
        return None, _t_pl(
            is_pl, "Section C is exactly zero.", "Wynik w Sekcji C wynosi dokładnie zero."
        )
    return None, ""


def _core_guides(data: Any, *, language: str = "en") -> dict[str, dict[str, Any]]:
    is_pl = str(language or "en").lower().startswith("pl")
    t = lambda en, pl: pl if is_pl else en  # noqa: E731
    pack = lambda key, disp, steps, **kw: _pack(key, disp, steps, language=language, **kw)  # noqa: E731
    band = lambda key, val, c: _band_for(key, val, c, is_pl=is_pl)  # noqa: E731

    measures = data.measures
    currency = data.currency
    daily = data.twr_returns.replace([np.inf, -np.inf], np.nan).dropna()
    risk = data.risk
    nav_value = float(measures.final_value)
    invested = float(measures.invested)
    withdrawn = float(measures.withdrawn)
    gain = float(measures.gain)
    net_deposits = invested - withdrawn
    cash_col = f"cash_{currency.lower()}"
    cash = float(data.nav[cash_col].iloc[-1]) if cash_col in data.nav.columns else None
    holdings = nav_value - cash if cash is not None else None

    ops = data.deposit_ops
    deposit_count = 0 if ops is None or ops.empty else int(len(ops))
    deposit_sum = 0.0 if ops is None or ops.empty else float(ops["amount"].sum())
    if ops is not None and not ops.empty and "year_month" in ops.columns and deposit_sum:
        month_totals = ops.groupby("year_month")["amount"].sum()
        months = int(month_totals.shape[0])
        max_share = float(month_totals.max() / deposit_sum)
        steady = months >= 6 and max_share < 0.40
    else:
        months = 0
        max_share = 1.0
        steady = False

    ctx: dict[str, Any] = {
        "net_deposits": net_deposits,
        "steady_deposits": steady,
        "xirr": _finite(measures.xirr),
        "benchmark_return": None,
        "benchmark_name": None,
    }
    primary = _primary_benchmark(data)
    if primary is not None:
        ctx["benchmark_return"] = _finite(primary.benchmark_return)
        ctx["benchmark_name"] = primary.name

    guides: dict[str, dict[str, Any]] = {}

    nav_display = _money(nav_value, currency)
    nav_steps = []
    if cash is not None and holdings is not None:
        nav_steps.append(
            _step(
                t("Cash", "Gotówka"),
                t(
                    "Uninvested cash across accounts, converted to the report currency.",
                    "Wolna gotówka na rachunkach przeliczona na walutę raportu.",
                ),
                _money(cash, currency),
            )
        )
        nav_steps.append(
            _step(
                t("Open holdings", "Otwarte pozycje"),
                t(
                    "Shares × unadjusted price × FX for every open position.",
                    "Liczba akcji × cena rynkowa × kurs walutowy dla każdej otwartej pozycji.",
                ),
                _money(holdings, currency),
            )
        )
    nav_steps.append(
        _step(
            t("Portfolio NAV", "NAV portfela"),
            t("Cash + open holdings.", "Gotówka + otwarte pozycje."),
            nav_display,
            result=True,
        )
    )
    nav_active, nav_note = band("nav", nav_value, ctx)
    guides["nav"] = pack(
        "nav",
        nav_display,
        nav_steps,
        active=nav_active,
        note=nav_note,
        check={"kind": "nav", "cash": cash, "holdings": holdings, "nav": nav_value},
    )

    contrib_display = _money(invested, currency)
    contrib_steps = [
        _step(
            t("Inbound deposits", "Wpłaty zewnętrzne"),
            (
                t(
                    f"{deposit_count} external deposits across {months} months. "
                    f"The largest month is {max_share * 100:.1f}% of the total.",
                    f"{deposit_count} wpłat zewnętrznych w {months} miesiącach. "
                    f"Największy miesiąc stanowi {max_share * 100:.1f}% całości.",
                )
                if deposit_count
                else t("No external deposits were found.", "Nie znaleziono wpłat zewnętrznych.")
            ),
            _money(deposit_sum, currency) if deposit_count else contrib_display,
        ),
        _step(
            t("Gross contributions", "Wpłaty brutto"),
            t(
                "Sum of external funding on the valuation ledger. Internal account transfers are excluded.",
                "Suma zewnętrznego zasilenia portfela. Transfery wewnętrzne między subkontami są pomijane.",
            ),
            contrib_display,
            result=True,
        ),
    ]
    contrib_active, contrib_note = band("contributions", invested, ctx)
    guides["contributions"] = pack(
        "contributions",
        contrib_display,
        contrib_steps,
        active=contrib_active,
        note=contrib_note,
        check={
            "kind": "contributions",
            "invested": invested,
            "deposit_sum": deposit_sum,
            "steady": steady,
        },
    )

    pnl_display = _money(gain, currency)
    pnl_active, pnl_note = band("profit_loss", gain, ctx)
    guides["profit_loss"] = pack(
        "profit_loss",
        pnl_display,
        [
            _step(
                t("Portfolio NAV", "NAV portfela"),
                t("Value on the valuation date.", "Wartość na dzień wyceny."),
                _money(nav_value, currency),
            ),
            _step(
                t("Withdrawals", "Wypłaty"),
                t(
                    "Cash taken out to an external account.",
                    "Środki wypłacone na rachunek zewnętrzny.",
                ),
                _money(withdrawn, currency),
            ),
            _step(
                t("Gross contributions", "Wpłaty brutto"),
                t("Cash paid in from outside the accounts.", "Środki wpłacone z zewnątrz."),
                _money(invested, currency),
            ),
            _step(
                t("Profit / loss", "Zysk / strata"),
                t("NAV + withdrawals − gross contributions.", "NAV + wypłaty − wpłaty brutto."),
                pnl_display,
                result=True,
            ),
        ],
        active=pnl_active,
        note=pnl_note,
        check={"kind": "sum", "parts": [nav_value, withdrawn, -invested], "result": gain},
    )

    roi = float(measures.roi)
    roi_display = _fmt_pct(roi)
    roi_active, roi_note = band("roi", roi, ctx)
    guides["roi"] = pack(
        "roi",
        roi_display,
        [
            _step(
                t("Profit / loss", "Zysk / strata"),
                t("NAV + withdrawals − gross contributions.", "NAV + wypłaty − wpłaty brutto."),
                _money(gain, currency),
            ),
            _step(
                t("Gross contributions", "Wpłaty brutto"),
                t("The denominator.", "Mianownik wzoru."),
                _money(invested, currency),
            ),
            _step(
                "ROI",
                t("Profit / loss ÷ gross contributions.", "Zysk / strata ÷ wpłaty brutto."),
                roi_display,
                result=True,
            ),
        ],
        active=roi_active,
        note=roi_note,
        check={"kind": "ratio", "num": gain, "den": invested, "result": roi, "format": "pct"},
    )

    xirr = _finite(measures.xirr)
    mwr = _finite(measures.mwr)
    days = int(measures.period_days)
    mwr_display = _fmt_pct(mwr)
    mwr_active, mwr_note = band("mwr_xirr", mwr, ctx)
    mwr_steps = [
        _step(
            t("Cash-flow set", "Zbiór przepływów"),
            t(
                "Each external deposit is an outflow. The terminal NAV is the final inflow.",
                "Każda wpłata to odpływ gotówki, a końcowe NAV to końcowy wpływ.",
            ),
            t(f"{days} days", f"{days} dni"),
        )
    ]
    if xirr is not None:
        mwr_steps.append(
            _step(
                t("Annualized XIRR", "Roczny XIRR"),
                t(
                    "Rate that sets the NPV of those cash flows to zero, using a 365.25-day year.",
                    "Stopa zerująca NPV wszystkich przepływów przy roku 365,25 dnia.",
                ),
                _fmt_pct(xirr),
            )
        )
        mwr_steps.append(
            _step(
                t("Period MWR", "MWR za okres"),
                t(
                    rf"\((1 + \mathrm{{XIRR}})^{{{days} / 365.25}} - 1\). This is the figure on the dashboard card.",
                    rf"\((1 + \mathrm{{XIRR}})^{{{days} / 365.25}} - 1\). Wartość prezentowana na karcie.",
                ),
                mwr_display,
                result=True,
            )
        )
    else:
        mwr_steps.append(
            _step(
                t("Period MWR", "MWR za okres"),
                t(
                    "XIRR had no solution for these cash flows.",
                    "Brak rozwiązania równania XIRR dla tych przepływów.",
                ),
                mwr_display,
                result=True,
            )
        )
    guides["mwr_xirr"] = pack(
        "mwr_xirr",
        mwr_display,
        mwr_steps,
        active=mwr_active,
        note=mwr_note,
        range_value=_fmt_pct(xirr) if xirr is not None else mwr_display,
        check={"kind": "mwr", "xirr": xirr, "days": days, "result": mwr},
    )

    growth = float((1 + daily).prod()) if not daily.empty else 1.0
    twr = float(measures.twr)
    twr_display = _fmt_pct(twr)
    twr_active, twr_note = band("twr", twr, ctx)
    twr_steps = [
        _step(
            t("Daily sub-period returns", "Dzienne stopy zwrotu"),
            t(
                "Each day uses NAV ÷ (previous NAV + that day's external flow) − 1.",
                "Dla każdego dnia: NAV ÷ (poprzednie NAV + zewnętrzny przepływ dnia) − 1.",
            ),
            t(f"{len(daily)} days", f"{len(daily)} dni"),
        ),
        _step(
            t("Growth of 1", "Wzrost jednostki (1)"),
            t("Product of (1 + daily TWR).", "Iloczyn (1 + dzienny TWR)."),
            f"{growth:,.6f}",
        ),
        _step("TWR", t("Growth of 1 − 1.", "Wzrost jednostki − 1."), twr_display, result=True),
    ]
    if measures.twr_annualized is not None:
        twr_steps.insert(
            -1,
            _step(
                t("Annualized TWR", "Roczny TWR (CAGR)"),
                t(
                    f"The dashboard subtitle compounds TWR over {days} days.",
                    f"Zannualizowana stopa TWR złożona dla {days} dni.",
                ),
                _fmt_pct(measures.twr_annualized),
            ),
        )
    guides["twr"] = pack(
        "twr",
        twr_display,
        twr_steps,
        active=twr_active,
        note=twr_note,
        check={"kind": "twr", "growth": growth, "result": twr, "n": int(len(daily))},
    )

    mean = float(daily.mean()) if len(daily) else float("nan")
    std = float(daily.std()) if len(daily) > 1 else float("nan")
    vol = float(risk.volatility_annual)
    vol_display = _fmt_pct(vol, sign=False)
    vol_active, vol_note = band("volatility", vol, ctx)
    guides["volatility"] = pack(
        "volatility",
        vol_display,
        [
            _step(
                t("Sample size", "Wielkość próby"),
                t(
                    "Daily time-weighted returns, sample standard deviation.",
                    "Dzienne zwroty TWR, odchylenie standardowe z próby.",
                ),
                f"N = {len(daily)}",
            ),
            _step(
                t("Daily standard deviation", "Dzienne odchylenie standardowe"),
                t(
                    "Square root of the sum of squared deviations from the mean, divided by N − 1.",
                    "Pierwiastek z wariancji dziennych stóp zwrotu (dzielonej przez N − 1).",
                ),
                _fmt_pct(std, decimals=4, sign=False) if _finite(std) is not None else "—",
            ),
            _step(
                t("Annualized volatility", "Zmienność roczna"),
                t(
                    r"Daily standard deviation \(\sigma_{\mathrm{daily}} \times \sqrt{252}\).",
                    r"Dzienne odchylenie standardowe \(\sigma_{\mathrm{daily}} \times \sqrt{252}\).",
                ),
                vol_display,
                result=True,
            ),
        ],
        active=vol_active,
        note=vol_note,
        check={"kind": "vol", "std": std, "result": vol},
    )

    rf_annual = float(getattr(risk, "risk_free_annual", 0.0) or 0.0)
    rf_source = str(getattr(risk, "risk_free_source", "") or "")
    rf_daily = rf_annual / TRADING_DAYS
    rf_source_pl = (
        rf_source.replace("NBP reference rate", "stopa referencyjna NBP")
        .replace("ECB deposit rate", "stopa depozytowa EBC")
        .replace("US 3M T-Bill", "bony skarbowe USA 3M")
    )
    excess = daily - rf_daily
    mean_excess = float(excess.mean()) if len(excess) else float("nan")
    sharpe = _finite(float(risk.sharpe)) if len(daily) > 1 else None
    sharpe_display = _fmt_num(sharpe)
    sharpe_active, sharpe_note = band("sharpe", sharpe, ctx)
    rf_detail_en = rf"Currency-matched annual hurdle \(r_f\) ({rf_source or currency}); daily \(r_f / 252 = {rf_daily:.8f}\)."
    rf_detail_pl = rf"Walutowa roczna stopa wolna od ryzyka \(r_f\) ({rf_source_pl or currency}); dziennie \(r_f / 252 = {rf_daily:.8f}\)."
    guides["sharpe"] = pack(
        "sharpe",
        sharpe_display,
        [
            _step(
                t("Risk-free rate", "Stopa wolna od ryzyka"),
                t(rf_detail_en, rf_detail_pl),
                _fmt_pct(rf_annual, sign=False),
            ),
            _step(
                t("Mean daily portfolio return", "Średni dzienny zwrot portfela"),
                t(
                    r"Average daily TWR \(\bar{r}_p\) before subtracting the risk-free hurdle.",
                    r"Średni dzienny TWR \(\bar{r}_p\) przed odjęciem stopy wolnej od ryzyka.",
                ),
                f"{mean:.8f}" if _finite(mean) is not None else "—",
            ),
            _step(
                t("Mean daily excess return", "Średni dzienny zwrot nadwyżkowy"),
                t(
                    r"Daily return above the risk-free rate: \(\bar{r}_p - r_f / 252\).",
                    r"Dzienna nadwyżka ponad stopę wolną od ryzyka: \(\bar{r}_p - r_f / 252\).",
                ),
                f"{mean_excess:.8f}" if _finite(mean_excess) is not None else "—",
            ),
            _step(
                t("Daily excess standard deviation", "Dzienne odchylenie standardowe"),
                t(
                    r"Sample standard deviation of daily returns \(\sigma_p\).",
                    r"Odchylenie standardowe z próby dziennych stóp zwrotu \(\sigma_p\).",
                ),
                f"{std:.8f}" if _finite(std) is not None else "—",
            ),
            _step(
                t("Sharpe ratio", "Wskaźnik Sharpe'a"),
                t(
                    r"\(\sqrt{252} \cdot (\bar{r}_p - r_f / 252) / \sigma_p\).",
                    r"\(\sqrt{252} \cdot (\bar{r}_p - r_f / 252) / \sigma_p\).",
                ),
                sharpe_display,
                result=True,
            ),
        ],
        active=sharpe_active,
        note=sharpe_note,
        check={
            "kind": "sharpe",
            "rf_annual": rf_annual,
            "mean_raw": mean,
            "mean": mean_excess,
            "std": std,
            "result": sharpe,
        },
    )

    downside = (
        float(np.sqrt(np.minimum(excess, 0).pow(2).mean())) if not excess.empty else float("nan")
    )
    sortino = _finite(float(risk.sortino)) if not excess.empty else None
    sortino_display = _fmt_num(sortino)
    sortino_active, sortino_note = band("sortino", sortino, ctx)
    guides["sortino"] = pack(
        "sortino",
        sortino_display,
        [
            _step(
                t("Risk-free rate", "Stopa wolna od ryzyka"),
                t(rf_detail_en, rf_detail_pl),
                _fmt_pct(rf_annual, sign=False),
            ),
            _step(
                t("Mean daily excess return", "Średni dzienny zwrot nadwyżkowy"),
                t(
                    r"Daily average above the hurdle: \(\bar{r}_p - r_f / 252\).",
                    r"Średnia dzienna nadwyżka ponad próg: \(\bar{r}_p - r_f / 252\).",
                ),
                f"{mean_excess:.8f}" if _finite(mean_excess) is not None else "—",
            ),
            _step(
                t("Downside deviation", "Odchylenie spadkowe"),
                t(
                    r"RMS of negative daily excess returns \(\min(r_t - r_f / 252, 0)\) across all \(N\) days.",
                    r"Średnia kwadratowa ujemnych odchyleń \(\min(r_t - r_f / 252, 0)\) dla wszystkich \(N\) dni.",
                ),
                f"{downside:.8f}" if _finite(downside) is not None else "—",
            ),
            _step(
                t("Sortino ratio", "Wskaźnik Sortino"),
                t(
                    r"\(\sqrt{252} \cdot (\bar{r}_p - r_f / 252) / \sigma_{\mathrm{down}}\).",
                    r"\(\sqrt{252} \cdot (\bar{r}_p - r_f / 252) / \sigma_{\mathrm{down}}\).",
                ),
                sortino_display,
                result=True,
            ),
        ],
        active=sortino_active,
        note=sortino_note,
        check={
            "kind": "sortino",
            "rf_annual": rf_annual,
            "mean": mean_excess,
            "downside": downside,
            "result": sortino,
        },
    )

    alpha = _finite(primary.alpha_annual) if primary is not None else None
    beta = _finite(primary.beta) if primary is not None else None
    bench_name = primary.name if primary is not None else "benchmark"
    alpha_display = _fmt_pct(alpha)
    beta_display = _fmt_num(beta)
    alpha_active, alpha_note = band("alpha", alpha, ctx)
    beta_active, beta_note = band("beta", beta, ctx)
    mean_p = _finite(primary.mean_portfolio) if primary is not None else None
    mean_b = _finite(primary.mean_benchmark) if primary is not None else None
    observations = primary.observations if primary is not None else None
    if (
        primary is not None
        and alpha is not None
        and beta is not None
        and mean_p is not None
        and mean_b is not None
    ):
        guides["alpha"] = pack(
            "alpha",
            alpha_display,
            [
                _step(
                    t("Overlapping days", "Wspólne sesje"),
                    t(
                        f"Daily portfolio TWR aligned with {bench_name}.",
                        f"Dzienne zwroty portfela dopasowane do {bench_name}.",
                    ),
                    str(observations or 0),
                ),
                _step(
                    t("Risk-free rate", "Stopa wolna od ryzyka"),
                    t(rf_detail_en, rf_detail_pl),
                    _fmt_pct(rf_annual, sign=False),
                ),
                _step(
                    t("Mean portfolio return", "Średni dzienny zwrot portfela"),
                    t(
                        r"Average daily TWR \(\bar{r}_p\) on those days.",
                        r"Średni dzienny TWR \(\bar{r}_p\) w tych dniach.",
                    ),
                    f"{mean_p:.8f}",
                ),
                _step(
                    t("Mean benchmark return", "Średni dzienny zwrot benchmarku"),
                    t(
                        r"Average daily benchmark return \(\bar{r}_b\) on those days.",
                        r"Średni dzienny zwrot benchmarku \(\bar{r}_b\) w tych dniach.",
                    ),
                    f"{mean_b:.8f}",
                ),
                _step(
                    "Beta",
                    t(
                        r"Market sensitivity \(\beta\) used in CAPM Jensen's Alpha.",
                        r"Wrażliwość rynkowa \(\beta\) użyta w równaniu Alfy Jensena (CAPM).",
                    ),
                    beta_display,
                ),
                _step(
                    t("Annualized alpha", "Roczna Alfa"),
                    rf"\(\left[({mean_p:.8f} - {rf_daily:.8f}) - {beta:.6f} \cdot ({mean_b:.8f} - {rf_daily:.8f})\right] \times {TRADING_DAYS}\).",
                    alpha_display,
                    result=True,
                ),
            ],
            active=alpha_active,
            note=alpha_note,
            check={
                "kind": "alpha",
                "rf_annual": rf_annual,
                "rf_daily": rf_daily,
                "mean_p": mean_p,
                "mean_b": mean_b,
                "beta": beta,
                "days": TRADING_DAYS,
                "result": alpha,
                "name": bench_name,
            },
        )
        guides["beta"] = pack(
            "beta",
            beta_display,
            [
                _step(
                    t("Overlapping days", "Wspólne sesje"),
                    t(
                        f"The same alignment used for alpha versus {bench_name}.",
                        f"To samo dopasowanie dni co dla Alfy wobec {bench_name}.",
                    ),
                    str(observations or 0),
                ),
                _step(
                    "Beta",
                    t(
                        "Cov(daily portfolio return, daily benchmark return) / Var(daily benchmark return).",
                        "Kowariancja(zwrot portfela, zwrot benchmarku) / Wariancja(zwrot benchmarku).",
                    ),
                    beta_display,
                    result=True,
                ),
            ],
            active=beta_active,
            note=beta_note,
            check={"kind": "beta", "beta": beta, "name": bench_name, "observations": observations},
        )
    else:
        guides["alpha"] = pack(
            "alpha",
            alpha_display,
            [
                _step(
                    t("Annualized alpha", "Roczna Alfa"),
                    t(
                        "Not enough overlapping benchmark history.",
                        "Za mało wspólnej historii z benchmarkiem.",
                    ),
                    alpha_display,
                    result=True,
                )
            ],
            active=None,
            note=t(
                "No benchmark relation was available.", "Brak dostępnej relacji z benchmarkiem."
            ),
            check={"kind": "alpha", "alpha": alpha, "beta": beta},
        )
        guides["beta"] = pack(
            "beta",
            beta_display,
            [
                _step(
                    "Beta",
                    t(
                        "Not enough overlapping benchmark history.",
                        "Za mało wspólnej historii z benchmarkiem.",
                    ),
                    beta_display,
                    result=True,
                )
            ],
            active=None,
            note=t(
                "No benchmark relation was available.", "Brak dostępnej relacji z benchmarkiem."
            ),
            check={"kind": "beta", "beta": beta},
        )

    mdd, mdd_start, mdd_end, peak, trough, peak_is_initial = _max_drawdown_details(daily)
    mdd_display = _fmt_pct(float(risk.max_drawdown))
    mdd_active, mdd_note = band("max_drawdown", float(risk.max_drawdown), ctx)
    mdd_steps = []
    if mdd_start is not None and mdd_end is not None and peak is not None and trough is not None:
        peak_detail = (
            t(
                f"Initial wealth index baseline (1.000000) at start on {pd.Timestamp(mdd_start).date().isoformat()}.",
                f"Początkowa baza indeksu bogactwa (1,000000) na starcie {pd.Timestamp(mdd_start).date().isoformat()}.",
            )
            if peak_is_initial
            else t(
                f"Time-weighted wealth index on {pd.Timestamp(mdd_start).date().isoformat()}.",
                f"Indeks bogactwa TWR w dniu {pd.Timestamp(mdd_start).date().isoformat()}.",
            )
        )
        mdd_steps.extend(
            [
                _step(
                    t("Peak", "Szczyt"),
                    peak_detail,
                    f"{peak:,.6f}",
                ),
                _step(
                    t("Trough", "Dołek"),
                    t(
                        f"Wealth index on {pd.Timestamp(mdd_end).date().isoformat()}, before the next peak.",
                        f"Indeks bogactwa w dniu {pd.Timestamp(mdd_end).date().isoformat()}, przed kolejnym szczytem.",
                    ),
                    f"{trough:,.6f}",
                ),
            ]
        )
    mdd_steps.append(
        _step(
            t("Maximum drawdown", "Maksymalne obsunięcie"),
            t(
                "Trough / peak − 1 on the time-weighted wealth index.",
                "Dołek / szczyt − 1 na indeksie bogactwa TWR.",
            ),
            mdd_display,
            result=True,
        )
    )
    guides["max_drawdown"] = pack(
        "max_drawdown",
        mdd_display,
        mdd_steps,
        active=mdd_active,
        note=mdd_note,
        check={
            "kind": "mdd",
            "peak": peak,
            "trough": trough,
            "result": float(risk.max_drawdown),
            "engine": mdd,
        },
    )

    annual = _annualized_return(daily)
    calmar = _finite(risk.calmar)
    calmar_display = _fmt_num(calmar)
    calmar_active, calmar_note = band("calmar", calmar, ctx)
    guides["calmar"] = pack(
        "calmar",
        calmar_display,
        [
            _step(
                t("Annualized TWR", "Roczny TWR"),
                t(
                    "Compound growth of the daily TWR chain over the holding period.",
                    "Składane roczne tempo wzrostu TWR w badanym okresie.",
                ),
                _fmt_pct(annual),
            ),
            _step(
                t("Maximum drawdown", "Maksymalne obsunięcie"),
                t("The denominator, as a positive magnitude.", "Wartość bezwzględna w mianowniku."),
                _fmt_pct(abs(float(risk.max_drawdown)), sign=False),
            ),
            _step(
                t("Calmar ratio", "Wskaźnik Calmara"),
                t("Annualized TWR / |maximum drawdown|.", "Roczny TWR / |maksymalne obsunięcie|."),
                calmar_display,
                result=True,
            ),
        ],
        active=calmar_active,
        note=calmar_note,
        check={
            "kind": "calmar",
            "annual": annual,
            "mdd": float(risk.max_drawdown),
            "result": calmar,
        },
    )

    var = float(risk.var_95_daily)
    var_display = _fmt_pct(var)
    var_active, var_note = band("var_95", var, ctx)
    guides["var_95"] = pack(
        "var_95",
        var_display,
        [
            _step(
                t("Daily returns", "Dzienne zwroty"),
                t("The empirical distribution of daily TWR.", "Empiryczny rozkład dziennego TWR."),
                f"N = {len(daily)}",
            ),
            _step(
                t("Daily VaR (95%)", "Dzienny VaR (95%)"),
                t(
                    "Linear-interpolated 5th percentile. Losses this large or worse occurred on about 1 day in 20.",
                    "5. percentyl rozkładu. Straty równe lub gorsze występowały średnio 1 na 20 sesji.",
                ),
                var_display,
                result=True,
            ),
        ],
        active=var_active,
        note=var_note,
        check={"kind": "var", "n": int(len(daily)), "result": var},
    )

    monthly = monthly_returns(daily)
    best = _finite(risk.best_month)
    worst = _finite(risk.worst_month)
    best_label = "—"
    worst_label = "—"
    if not monthly.empty and best is not None:
        best_label = pd.Timestamp(monthly.idxmax()).strftime("%b %Y")
    if not monthly.empty and worst is not None:
        worst_label = pd.Timestamp(monthly.idxmin()).strftime("%b %Y")
    best_display = _fmt_pct(best)
    worst_display = _fmt_pct(worst)
    best_active, best_note = band("best_month", best, ctx)
    worst_active, worst_note = band("worst_month", worst, ctx)
    guides["best_month"] = pack(
        "best_month",
        best_display,
        [
            _step(
                t("Calendar months", "Miesiące kalendarzowe"),
                t(
                    "Each month compounds that month's daily TWR.",
                    "Każdy miesiąc składa dzienne stopy TWR z tego miesiąca.",
                ),
                t(f"{len(monthly)} months", f"{len(monthly)} mies."),
            ),
            _step(t("Highest month", "Najlepszy miesiąc"), best_label, best_display, result=True),
        ],
        active=best_active,
        note=best_note,
        check={"kind": "best_month", "label": best_label, "result": best},
    )
    guides["worst_month"] = pack(
        "worst_month",
        worst_display,
        [
            _step(
                t("Calendar months", "Miesiące kalendarzowe"),
                t(
                    "The same monthly TWR series as the best month.",
                    "Ten sam szereg miesięcznych zwrotów TWR co dla najlepszego miesiąca.",
                ),
                t(f"{len(monthly)} months", f"{len(monthly)} mies."),
            ),
            _step(t("Lowest month", "Najgorszy miesiąc"), worst_label, worst_display, result=True),
        ],
        active=worst_active,
        note=worst_note,
        check={"kind": "worst_month", "label": worst_label, "result": worst},
    )

    stats = data.trade_stats or {}
    closed = int(stats.get("closed_lots") or 0)
    wins = int(stats.get("winning_lots") or 0)
    win_rate = _finite(float(stats["win_rate"])) if stats.get("win_rate") is not None else None
    profit_factor = (
        _finite(float(stats["profit_factor"])) if stats.get("profit_factor") is not None else None
    )
    matches = list(data.pit38.fifo_matches) if data.pit38 is not None else []
    gross_profit = float(sum(item.gain_loss_pln for item in matches if item.gain_loss_pln > 0))
    gross_loss = float(sum(item.gain_loss_pln for item in matches if item.gain_loss_pln < 0))
    win_display = _fmt_pct(win_rate, sign=False) if win_rate is not None else "—"
    pf_display = _fmt_num(profit_factor) if profit_factor is not None else "—"
    win_active, win_note = band("win_rate", win_rate, ctx)
    pf_active, pf_note = band("profit_factor", profit_factor, ctx)
    guides["win_rate"] = pack(
        "win_rate",
        win_display,
        [
            _step(
                t("Winning lots", "Zyskowne partie"),
                t(
                    "Closed FIFO slices with a positive PLN result.",
                    "Zamknięte partie FIFO z dodatnim wynikiem w PLN.",
                ),
                str(wins),
            ),
            _step(
                t("Closed lots", "Zamknięte partie"),
                t(
                    "Every matched sale slice, including losses and flat results.",
                    "Wszystkie rozliczone partie sprzedaży, łącznie ze stratami.",
                ),
                str(closed),
            ),
            _step(
                t("Win rate", "Skuteczność"),
                t("Winning lots / closed lots.", "Zyskowne partie / zamknięte partie."),
                win_display,
                result=True,
            ),
        ],
        active=win_active,
        note=win_note,
        check={"kind": "win_rate", "wins": wins, "closed": closed, "result": win_rate},
    )
    guides["profit_factor"] = pack(
        "profit_factor",
        pf_display,
        [
            _step(
                t("Gross profit", "Zysk brutto"),
                t("Sum of profitable closed slices.", "Suma zyskownych zamkniętych partii."),
                _money(gross_profit, "PLN"),
            ),
            _step(
                t("Gross loss", "Strata brutto"),
                t(
                    "Sum of losing closed slices, kept as a negative total.",
                    "Suma stratnych zamkniętych partii.",
                ),
                _money(gross_loss, "PLN"),
            ),
            _step(
                "Profit factor",
                t("Gross profit / |gross loss|.", "Zysk brutto / |strata brutto|."),
                pf_display,
                result=True,
            ),
        ],
        active=pf_active,
        note=pf_note,
        check={
            "kind": "profit_factor",
            "gross_profit": gross_profit,
            "gross_loss": gross_loss,
            "result": profit_factor,
        },
    )

    converted = float(data.conversion_stats.get("total_pln_converted", 0.0) or 0.0)
    fee = float(data.conversion_stats.get("total_loss_pln", 0.0) or 0.0)
    fee_display = _money(fee, "PLN")
    guides["fx_conversion_cost"] = pack(
        "fx_conversion_cost",
        fee_display,
        [
            _step(
                t("PLN converted", "Przewalutowane PLN"),
                t(
                    "Sum of PLN spent on external conversions into another account currency.",
                    "Suma PLN przeznaczona na przewalutowania na inne waluty rachunku.",
                ),
                _money(converted, "PLN"),
            ),
            _step(
                t("Estimated fee", "Szacowany koszt"),
                t(
                    "0.5% of converted PLN. The export does not state the fee; it is not deducted again from NAV.",
                    "0,5% przewalutowanej kwoty PLN. Koszt nie jest odejmowany z NAV powtórnie.",
                ),
                fee_display,
                result=True,
            ),
        ],
        active=None,
        note="",
        check={"kind": "fee", "converted": converted, "result": fee},
    )

    guides["investment_gain"] = _fx_guide(data, "investment_gain", language=language)
    guides["fx_gain"] = _fx_guide(data, "fx_gain", language=language)

    vis_ctx = {
        "primary_benchmark": primary,
        "mdd_start": mdd_start,
        "mdd_end": mdd_end,
        "mdd_peak": peak,
        "mdd_trough": trough,
        "calmar_annual": annual,
        "monthly": monthly,
        "gross_profit": gross_profit,
        "gross_loss": gross_loss,
    }
    for gkey, grecord in guides.items():
        grecord["visual_svg"] = build_core_visual(gkey, data, daily=daily, ctx=vis_ctx, is_pl=is_pl)
    return guides


def _fx_guide(data: Any, key: str, *, language: str = "en") -> dict[str, Any]:
    is_pl = str(language or "en").lower().startswith("pl")
    attribution = data.attribution
    column = "investment_gain_pln" if key == "investment_gain" else "fx_gain_pln"
    total = float(getattr(attribution, column))
    display = _money(total, "PLN")
    steps: list[dict[str, Any]] = []
    parts: list[float] = []
    frame = attribution.by_currency
    if frame is not None and not frame.empty:
        for _, row in frame.iterrows():
            amount = float(row[column])
            parts.append(amount)
            if key == "investment_gain":
                detail = (
                    f"({_fmt_num(float(row['current_value_local']), 2)} − "
                    f"{_fmt_num(float(row['units_received']), 2)}) × "
                    f"{_fmt_num(float(row['current_rate']), 4)}"
                )
            else:
                detail = (
                    f"{_fmt_num(float(row['units_received']), 2)} × "
                    f"{_fmt_num(float(row['current_rate']), 4)} − "
                    f"{_fmt_num(float(row['pln_spent']), 2)}"
                )
            steps.append(_step(str(row["currency"]), detail, _money(amount, "PLN")))
    steps.append(
        _step(
            _t_pl(is_pl, "Total", "Razem"),
            _t_pl(
                is_pl, "Sum across PLN, USD, and EUR buckets.", "Suma dla koszyków PLN, USD i EUR."
            ),
            display,
            result=True,
        )
    )
    return _pack(
        key,
        display,
        steps,
        active=None,
        check={"kind": "fx_sum", "parts": parts, "result": total},
        language=language,
    )


def _pit_scope_guides(
    summary: Pit38YearSummary,
    matches: list[Any],
    dividends: list[Any],
    *,
    language: str = "en",
) -> dict[str, dict[str, Any]]:
    is_pl = str(language or "en").lower().startswith("pl")
    t = lambda en, pl: pl if is_pl else en  # noqa: E731
    pack = lambda key, disp, steps, **kw: _pack(key, disp, steps, language=language, **kw)  # noqa: E731

    revenue = float(summary.section_c_revenue_pln)
    costs = float(summary.section_c_costs_pln)
    commissions = float(summary.section_c_commissions_pln)
    net = float(summary.section_c_net_pln)
    wht = float(summary.dividends_wht_credit_pln)
    wht_paid = float(summary.dividends_wht_paid_pln)
    div_due = float(summary.dividends_tax_due_pln)
    div_due_rnd = int(summary.dividends_tax_due_rounded_pln)
    div_19_rnd = int(summary.dividends_polish_tax_19_rounded_pln)
    div_wht_rnd = int(summary.dividends_wht_credit_rounded_pln)
    sec_tax = float(summary.section_c_tax_pln)
    sec_tax_rnd = int(summary.section_c_tax_rounded_pln)
    total_tax = float(summary.total_tax_due_pln)
    total_tax_rnd = int(summary.total_tax_due_rounded_pln)
    prior_loss = float(summary.prior_loss_deducted_pln)
    cfd_rev = float(summary.cfd_revenue_pln)
    cfd_costs = float(summary.cfd_costs_pln)
    lots = int(summary.sold_lots_count)
    div_count = int(summary.dividends_count)
    ledger_revenue = _q2(
        sum((Decimal(str(item.revenue_pln)) for item in matches), Decimal("0"))
        + Decimal(str(cfd_rev))
    )
    ledger_costs = _q2(
        sum((Decimal(str(item.deductible_cost_pln)) for item in matches), Decimal("0"))
        + Decimal(str(cfd_costs))
    )
    wht_sum = _q2(sum((Decimal(str(item.wht_credit_pln)) for item in dividends), Decimal("0")))

    def money(value: float) -> str:
        return _money(value, "PLN")

    income_active, income_note = _band_for("pit38_income", net, {}, is_pl=is_pl)
    revenue_display = money(revenue)
    costs_display = money(costs)
    if net > 0:
        income_display = f"+{_fmt_num(net)} PLN"
    else:
        income_display = f"{_fmt_num(net)} PLN"
    wht_display = money(wht)
    tax_display = f"{total_tax_rnd:,} PLN"
    pit_guides = {
        "pit38_revenue": pack(
            "pit38_revenue",
            revenue_display,
            [
                _step(
                    t("Matched sales", "Rozliczone sprzedaże"),
                    t(
                        "FIFO lot slices closed in this scope.",
                        "Partie FIFO zamknięte w tym okresie.",
                    ),
                    str(lots),
                ),
                _step(
                    t("Ledger sum", "Suma z rejestru"),
                    t(
                        "Each slice's foreign proceeds × the NBP Table A rate from the previous business day.",
                        "Wpływy ze sprzedaży × średni kurs NBP Tabela A z dnia roboczego D−1.",
                    ),
                    money(float(ledger_revenue)),
                ),
                _step(
                    t("Section C revenue", "Przychód (Sekcja C)"),
                    t("The sum shown on the PIT-38 card.", "Suma wykazywana w PIT-38."),
                    revenue_display,
                    result=True,
                ),
            ],
            active=None,
            check={"kind": "pit_revenue", "ledger": float(ledger_revenue), "result": revenue},
        ),
        "pit38_costs": pack(
            "pit38_costs",
            costs_display,
            [
                _step(
                    t("FIFO deductible costs", "Koszty zakupu FIFO"),
                    t(
                        "Acquisition cost at each lot's own buy-date D−1 NBP rate, plus commissions on those lots.",
                        "Koszt nabycia po kursie NBP D−1 z dnia zakupu każdej partii plus prowizje.",
                    ),
                    money(float(ledger_costs)),
                ),
                _step(
                    t("Commissions in the cost total", "Prowizje w kosztach"),
                    t(
                        "Buy and sell commissions included in deductible costs, plus any standalone commission.",
                        "Prowizje zakupu i sprzedaży wliczone w koszty uzyskania przychodu.",
                    ),
                    money(commissions),
                ),
                _step(
                    t("Deductible costs", "Koszty uzyskania"),
                    t("The cost figure on the PIT-38 card.", "Łączne koszty w PIT-38."),
                    costs_display,
                    result=True,
                ),
            ],
            active=None,
            check={"kind": "pit_costs", "ledger": float(ledger_costs), "result": costs},
        ),
        "pit38_income": pack(
            "pit38_income",
            income_display,
            [
                _step(
                    t("Section C revenue", "Przychód (Sekcja C)"),
                    t("Gross sale proceeds in PLN.", "Przychód brutto ze sprzedaży w PLN."),
                    money(revenue),
                ),
                _step(
                    t("Deductible costs", "Koszty uzyskania"),
                    t("FIFO cost plus commissions.", "Koszt zakupu FIFO wraz z prowizjami."),
                    money(costs),
                ),
                _step(
                    t("Profit / loss", "Dochód / strata"),
                    t(
                        "Revenue − costs. A positive result is taxable income; a negative result is a loss.",
                        "Przychód − koszty. Wynik dodatni to dochód, ujemny to strata.",
                    ),
                    income_display,
                    result=True,
                ),
            ],
            active=income_active,
            note=income_note,
            check={"kind": "pit_income", "revenue": revenue, "costs": costs, "result": net},
        ),
        "pit38_wht_credit": pack(
            "pit38_wht_credit",
            wht_display,
            [
                _step(
                    t("Dividend payments", "Wypłaty dywidend"),
                    t("Payments in this scope.", "Liczba wypłat w wybranym okresie."),
                    str(div_count),
                ),
                _step(
                    t("Foreign tax paid", "Podatek zapłacony za granicą"),
                    t(
                        "Withholding tax converted at the dividend's D−1 NBP rate, before the UPO treaty cap (15%; UK/JP 10%).",
                        "Podatek u źródła po kursie NBP D−1 przed ograniczeniem do limitu UPO (15%; UK/JP 10%).",
                    ),
                    money(wht_paid),
                ),
                _step(
                    t("Creditable amount", "Kwota do odliczenia"),
                    t(
                        "Sum of min(foreign tax, UPO treaty cap) across foreign payments (domestic Polish dividends excluded).",
                        "Suma min(podatek zagraniczny, limit UPO) dla dywidend zagranicznych (bez polskich dywidend).",
                    ),
                    wht_display,
                    result=True,
                ),
            ],
            active=None,
            check={"kind": "pit_wht", "ledger": float(wht_sum), "result": wht},
        ),
        "pit38_total_tax": pack(
            "pit38_total_tax",
            tax_display,
            [
                _step(
                    t("Section C tax (rounded)", "Podatek z Sekcji C (zaokr.)"),
                    t(
                        f"19% of rounded Section C tax base (exact: {money(sec_tax)}"
                        + (
                            f"; prior-year loss deducted: −{money(prior_loss)}"
                            if prior_loss > 0
                            else ""
                        )
                        + "). A loss contributes 0 PLN.",
                        f"19% od zaokrąglonej podstawy z Sekcji C (dokładnie: {money(sec_tax)}"
                        + (
                            f"; odliczona strata z lat ub.: −{money(prior_loss)}"
                            if prior_loss > 0
                            else ""
                        )
                        + "). Strata daje 0 PLN.",
                    ),
                    f"{sec_tax_rnd:,} PLN",
                ),
                _step(
                    t("Dividend tax due (Poz. 47 − 48)", "Dopłata od dywidend (poz. 47 − 48)"),
                    t(
                        f"Rounded Polish 19% ({div_19_rnd:,} PLN) minus rounded UPO credit ({div_wht_rnd:,} PLN); exact unrounded: {money(div_due)}.",
                        f"Zaokrąglone polskie 19% ({div_19_rnd:,} PLN) minus zaokrąglone odliczenie UPO ({div_wht_rnd:,} PLN); dokładnie: {money(div_due)}.",
                    ),
                    f"{div_due_rnd:,} PLN",
                ),
                _step(
                    t("Total PIT-38 payable", "Łączny PIT-38 do zapłaty"),
                    t(
                        f"Section C tax + Section G dividend surcharge in full PLN (Art. 63 § 1 OP; unrounded sum: {money(total_tax)}).",
                        f"Podatek z Sekcji C + dopłata z Sekcji G w pełnych złotych (art. 63 § 1 OP; suma groszowa: {money(total_tax)}).",
                    ),
                    tax_display,
                    result=True,
                ),
            ],
            active=None,
            check={
                "kind": "pit_tax",
                "section_c": sec_tax_rnd,
                "dividend": div_due_rnd,
                "result": total_tax_rnd,
            },
        ),
    }
    for pkey, prec in pit_guides.items():
        prec["visual_svg"] = build_pit_visual(pkey, summary, is_pl=is_pl)
    return pit_guides


def build_indicator_guides(data: Any, *, language: str = "en") -> dict[str, Any]:
    """Return dashboard-reconciled guide copy for every defined indicator."""
    guides = _core_guides(data, language=language)
    pit = data.pit38
    scopes: dict[str, dict[str, dict[str, Any]]] = {}
    default_scope = "all"
    if pit is not None:
        default_scope = str(pit.latest_year) if pit.latest_year is not None else "all"
        for year, summary in pit.by_year.items():
            year_matches = [item for item in pit.fifo_matches if item.tax_year == year]
            year_divs = [item for item in pit.dividends if item.tax_year == year]
            scopes[str(year)] = _pit_scope_guides(
                summary, year_matches, year_divs, language=language
            )
        scopes["all"] = _pit_scope_guides(
            pit.all_years_summary,
            list(pit.fifo_matches),
            list(pit.dividends),
            language=language,
        )
        chosen = scopes.get(default_scope) or scopes.get("all") or {}
        guides.update(chosen)
    missing = set(METRIC_DEFINITIONS) - set(guides)
    if missing:
        raise KeyError(f"Indicator guides missing: {sorted(missing)}")
    for guide in guides.values():
        if not guide["steps"] or guide["steps"][-1]["value"] != guide["display_value"]:
            raise ValueError(f"Guide {guide['key']} does not end on its dashboard value")
    return {
        "order": list(METRIC_DEFINITIONS),
        "default_pit_scope": default_scope,
        "indicators": guides,
        "pit_scopes": scopes,
    }
