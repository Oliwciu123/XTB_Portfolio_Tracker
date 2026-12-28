"""Proprietary Intrinsic Value engine (Operating FCFF DCF & Financial Equity Valuation), Monte Carlo, Yahoo autofill & Dual-AI research.

Key corporate finance conventions (operating companies):
- Cost of Equity (CAPM + Country Risk): ``Ke = Rf + beta_L * (ERP + CRP)``
- After-tax Cost of Debt uses the **marginal** statutory tax rate: ``Kd * (1 - t_marginal)``
- WACC uses **market-value** weights (``E = Price * Shares``, ``D = Total Debt``).
- Explicit Year 1-2 inputs accept manual forecasts (e.g. analyst consensus);
  Years 3..N smoothly fade growth toward terminal growth (linear or exponential) and converge
  operating margin toward steady-state target margin.
- Effective tax rate (3y normalized median clamped to ``[0%, t_marginal]``) applies in Years 1-2
  and converges linearly to the target long-run tax rate by Terminal Year (with NOL carryforward).
- Terminal Value uses the Value-Driver formula:
  ``Reinvestment_inf = max(0, g_inf) / ROIC_inf``,
  ``FCFF_{N+1} = NOPAT_{N+1} * (1 - Reinvestment_inf)``,
  ``TV_N = FCFF_{N+1} / (WACC - g_inf)``.
- Financial institutions (banks, insurers, investment banks/brokers, credit fintechs/neobanks)
  are automatically routed through the equity-only valuation engine in ``financial_valuation.py``
  (Excess Return, DDM, Regulatory FCFE, Multi-Stage Equity) with hard bans on EV/WACC/ROIC/FCFF.
- Monte Carlo simulation runs Cholesky-correlated stochastic draws across growth, operating margin,
  WACC, terminal growth, and reinvestment efficiency.
"""

from __future__ import annotations

import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import yfinance as yf

from stock_portfolio_tracker.agy_bridge import SOFT_ANALYSIS_DUAL_MODELS, run_agy_prompt
from stock_portfolio_tracker.ai_advisor import (
    _call_gemini,
    _parse_json_object,
    resolve_agy_model,
    resolve_api_key,
    resolve_model,
    resolve_provider,
)
from stock_portfolio_tracker.company_search import (
    load_company_watchlist,
    remember_company_domain,
    resolve_company_domain,
    upsert_watchlist_company,
)
from stock_portfolio_tracker.financial_valuation import (
    EQUITY_ONLY_ENTITY_TYPES as EQUITY_ONLY_ENTITY_TYPES,
)
from stock_portfolio_tracker.financial_valuation import (
    FINANCIAL_ENTITY_TYPES,
    FINANCIAL_VALUATION_MODELS,
    build_demo_dual_financial_valuation,
    classify_financial_institution,
    compute_financial_equity_model,
    generate_financial_dual_ai,
    normalize_entity_type,
    normalize_financial_model,
)
from stock_portfolio_tracker.financial_valuation import (
    compute_financial_sensitivity_5x5 as compute_financial_sensitivity_5x5,
)
from stock_portfolio_tracker.paths import app_writable_root
from stock_portfolio_tracker.prices import xtb_to_yahoo

DCF_CACHE_TTL_SECONDS = 60 * 60 * 12  # 12 hours
RISK_FREE_CACHE_TTL_SECONDS = 60 * 60 * 12

# Implied S&P 500 FCFE Equity Risk Premium (%)
US_IMPLIED_ERP = 4.23

# Country risk profiles: CRP (sovereign spread * equity/bond vol), statutory marginal tax,
# and fallback 10Y risk-free yield in local currency.
COUNTRY_RISK_PROFILES: dict[str, dict[str, Any]] = {
    "US": {
        "name": "United States",
        "crp_pct": 0.00,
        "marginal_tax_pct": 25.0,
        "default_rf_pct": 4.25,
        "currency": "USD",
    },
    "PL": {
        "name": "Poland",
        "crp_pct": 1.15,
        "marginal_tax_pct": 19.0,
        "default_rf_pct": 5.40,
        "currency": "PLN",
    },
    "DE": {
        "name": "Germany",
        "crp_pct": 0.00,
        "marginal_tax_pct": 30.0,
        "default_rf_pct": 2.50,
        "currency": "EUR",
    },
    "NL": {
        "name": "Netherlands",
        "crp_pct": 0.00,
        "marginal_tax_pct": 25.8,
        "default_rf_pct": 2.75,
        "currency": "EUR",
    },
    "FR": {
        "name": "France",
        "crp_pct": 0.55,
        "marginal_tax_pct": 25.8,
        "default_rf_pct": 3.05,
        "currency": "EUR",
    },
    "GB": {
        "name": "United Kingdom",
        "crp_pct": 0.55,
        "marginal_tax_pct": 25.0,
        "default_rf_pct": 4.40,
        "currency": "GBP",
    },
    "CH": {
        "name": "Switzerland",
        "crp_pct": 0.00,
        "marginal_tax_pct": 18.0,
        "default_rf_pct": 0.55,
        "currency": "CHF",
    },
    "JP": {
        "name": "Japan",
        "crp_pct": 0.65,
        "marginal_tax_pct": 30.6,
        "default_rf_pct": 1.40,
        "currency": "JPY",
    },
    "TW": {
        "name": "Taiwan",
        "crp_pct": 0.65,
        "marginal_tax_pct": 20.0,
        "default_rf_pct": 1.65,
        "currency": "TWD",
    },
    "EM": {
        "name": "Emerging Markets (Avg)",
        "crp_pct": 2.40,
        "marginal_tax_pct": 25.0,
        "default_rf_pct": 4.25,
        "currency": "USD",
    },
}

_COUNTRY_NAME_TO_CODE: dict[str, str] = {
    "united states": "US",
    "usa": "US",
    "us": "US",
    "poland": "PL",
    "polska": "PL",
    "germany": "DE",
    "netherlands": "NL",
    "france": "FR",
    "united kingdom": "GB",
    "uk": "GB",
    "switzerland": "CH",
    "japan": "JP",
    "taiwan": "TW",
}

# Empirical steady-state effective tax rate medians by sector (US/Global large-cap peers)
SECTOR_PEER_EFFECTIVE_TAX_US: tuple[tuple[tuple[str, ...], float], ...] = (
    (("technology", "software", "semiconductor", "information"), 18.5),
    (("health", "pharma", "biotech", "medical"), 17.5),
    (("communication", "media", "telecom"), 19.5),
    (("real estate", "reit"), 15.0),
    (("utilit",), 20.0),
    (("financial", "bank", "insurance"), 20.5),
    (("industrial", "defense", "aerospace", "defense"), 21.0),
    (("consumer", "retail", "staple", "cyclical", "defensive"), 21.5),
    (("material", "chemical", "mining", "metal"), 22.5),
    (("energy", "oil", "gas"), 23.5),
)


def sector_peer_tax_rate(sector: str, country_code: str = "US") -> float:
    """Estimate steady-state terminal effective tax rate from domestic/global sector peers."""
    c_code = str(country_code or "US").upper()
    c_prof = COUNTRY_RISK_PROFILES.get(c_code, COUNTRY_RISK_PROFILES["US"])
    stat_rate = float(c_prof["marginal_tax_pct"])
    sec_l = str(sector or "").lower()
    us_peer = 21.0
    for keywords, rate in SECTOR_PEER_EFFECTIVE_TAX_US:
        if any(kw in sec_l for kw in keywords):
            us_peer = rate
            break
    if c_code == "US":
        return round(min(stat_rate, us_peer), 1)
    scaled = us_peer * (stat_rate / 25.0)
    return round(max(min(15.0, stat_rate), min(stat_rate, scaled)), 1)


# Large-cap synthetic credit rating table: (min_interest_coverage, rating, spread_pct)
SYNTHETIC_RATING_TABLE: tuple[tuple[float, str, float], ...] = (
    (8.50, "AAA", 0.59),
    (6.50, "AA", 0.70),
    (5.50, "A+", 0.92),
    (4.25, "A", 1.07),
    (3.00, "A-", 1.21),
    (2.50, "BBB", 1.47),
    (2.25, "BB+", 1.74),
    (2.00, "BB", 2.21),
    (1.75, "B+", 3.14),
    (1.50, "B", 3.61),
    (1.25, "B-", 5.24),
    (0.80, "CCC", 8.51),
    (-1e9, "CC/D", 11.78),
)


@dataclass
class DcfInputs:
    """All transparent inputs required for a multi-stage FCFF DCF valuation."""

    symbol: str
    company_name: str = ""
    currency: str = "USD"
    country_code: str = "US"
    sector: str = "Technology"
    current_price: float = 100.0
    diluted_shares_m: float = 100.0  # millions of shares
    revenue_ttm_m: float = 1000.0  # millions in local reporting currency
    ebit_margin_ttm_pct: float = 20.0
    cash_m: float = 200.0
    total_debt_m: float = 100.0
    minority_interest_m: float = 0.0
    invested_capital_m: float | None = None

    # Explicit Year 1-2 forecasts (e.g. from Scrab.com / analyst consensus)
    y1_rev_growth_pct: float = 12.0
    y2_rev_growth_pct: float = 10.0
    y1_ebit_margin_pct: float = 20.5
    y2_ebit_margin_pct: float = 21.0

    # Fade phase (Years 3..N) & Terminal Year assumptions
    horizon_years: int = 7  # 5 = Mature, 7 = Compounder, 10 = High-growth
    y3_rev_growth_pct: float = 9.0  # Fade anchor at Year 3 (shaped by Bear/Base/Bull)
    fade_mode: str = "linear"  # "linear" or "exponential"
    target_ebit_margin_pct: float = 22.0
    sales_to_capital: float = 2.0  # Incremental revenue per 1 unit of reinvested capital
    terminal_growth_pct: float = 3.0
    terminal_roic_pct: float = 12.0  # Perpetuity ROIC in Value-Driver formula
    mid_year_convention: bool = True

    # WACC & Tax schedule
    rf_pct: float = 4.25
    beta: float = 1.10
    erp_pct: float = US_IMPLIED_ERP
    crp_pct: float = 0.00
    pretax_cost_of_debt_pct: float = 5.20
    effective_tax_rate_pct: float = 18.0
    marginal_tax_rate_pct: float = 25.0


def synthetic_credit_spread(ebit_m: float, interest_expense_m: float | None) -> tuple[str, float]:
    """Estimate credit rating and default spread (%) from Interest Coverage Ratio."""
    if interest_expense_m is None or abs(interest_expense_m) < 1e-6:
        return "AAA", 0.59
    coverage = ebit_m / abs(interest_expense_m)
    for threshold, rating, spread in SYNTHETIC_RATING_TABLE:
        if coverage >= threshold:
            return rating, spread
    return "CC/D", 11.78


def compute_wacc(inputs: DcfInputs) -> dict[str, float]:
    """Compute market-value weighted WACC with marginal-tax debt shield."""
    rf = inputs.rf_pct / 100.0
    erp = inputs.erp_pct / 100.0
    crp = inputs.crp_pct / 100.0
    ke = rf + inputs.beta * (erp + crp)

    kd_pre = inputs.pretax_cost_of_debt_pct / 100.0
    t_marg = max(0.0, min(0.60, inputs.marginal_tax_rate_pct / 100.0))
    kd_after = kd_pre * (1.0 - t_marg)

    market_cap_m = max(0.0, inputs.current_price * inputs.diluted_shares_m)
    debt_m = max(0.0, inputs.total_debt_m)
    total_cap = market_cap_m + debt_m
    if total_cap > 0:
        w_e = market_cap_m / total_cap
        w_d = debt_m / total_cap
    else:
        w_e, w_d = 1.0, 0.0

    wacc = w_e * ke + w_d * kd_after
    return {
        "ke_pct": round(ke * 100.0, 3),
        "kd_pretax_pct": round(kd_pre * 100.0, 3),
        "kd_aftertax_pct": round(kd_after * 100.0, 3),
        "equity_weight_pct": round(w_e * 100.0, 2),
        "debt_weight_pct": round(w_d * 100.0, 2),
        "market_cap_m": round(market_cap_m, 2),
        "wacc_pct": round(wacc * 100.0, 3),
    }


def compute_dcf_valuation(
    inputs: DcfInputs, *, wacc_override_pct: float | None = None
) -> dict[str, Any]:
    """Run deterministic multi-stage FCFF DCF valuation with Value-Driver terminal value."""
    wacc_info = compute_wacc(inputs)
    wacc_pct = wacc_info["wacc_pct"] if wacc_override_pct is None else float(wacc_override_pct)
    wacc = max(0.02, wacc_pct / 100.0)

    n_years = max(3, min(15, int(inputs.horizon_years)))
    g_term = min(inputs.terminal_growth_pct / 100.0, wacc - 0.005)
    t_eff = max(0.0, min(0.60, inputs.effective_tax_rate_pct / 100.0))
    t_marg = max(0.0, min(0.60, inputs.marginal_tax_rate_pct / 100.0))
    sales_to_cap = max(0.25, float(inputs.sales_to_capital))
    roic_term = max(0.02, float(inputs.terminal_roic_pct) / 100.0)

    rev_prev = max(0.01, float(inputs.revenue_ttm_m))
    if inputs.invested_capital_m is not None and inputs.invested_capital_m > 0:
        inv_cap = float(inputs.invested_capital_m)
    else:
        inv_cap = max(rev_prev / sales_to_cap, 1.0)

    nol = 0.0
    rows: list[dict[str, Any]] = []
    pv_explicit_sum = 0.0

    g1 = inputs.y1_rev_growth_pct / 100.0
    g2 = inputs.y2_rev_growth_pct / 100.0
    g3 = inputs.y3_rev_growth_pct / 100.0
    m1 = inputs.y1_ebit_margin_pct / 100.0
    m2 = inputs.y2_ebit_margin_pct / 100.0
    m_target = inputs.target_ebit_margin_pct / 100.0
    fade_exp = str(inputs.fade_mode).lower().startswith("exp")

    for yr in range(1, n_years + 1):
        if yr == 1:
            g_t = g1
            m_t = m1
            tax_rate_t = t_eff
        elif yr == 2:
            g_t = g2
            m_t = m2
            tax_rate_t = t_eff
        else:
            # Smooth fade from Year 3 anchor (g3) down to g_term at Year N+1
            steps_after_y2 = n_years - 2
            frac_rem = max(0.0, (n_years + 1 - yr) / max(1, steps_after_y2))
            weight = (frac_rem**1.6) if fade_exp else frac_rem
            g_t = g_term + (g3 - g_term) * weight

            # Margin & tax rate converge linearly from Year 2 to Year N
            conv = (yr - 2) / max(1, n_years - 2)
            m_t = m2 + (m_target - m2) * conv
            tax_rate_t = t_eff + (t_marg - t_eff) * conv

        rev_t = rev_prev * (1.0 + g_t)
        ebit_t = rev_t * m_t
        if ebit_t < 0:
            nol += abs(ebit_t)
            tax_paid = 0.0
            eff_tax_applied = 0.0
        else:
            taxable = max(0.0, ebit_t - nol)
            nol = max(0.0, nol - ebit_t)
            tax_paid = taxable * tax_rate_t
            eff_tax_applied = (tax_paid / ebit_t) if ebit_t > 0 else tax_rate_t

        nopat_t = ebit_t - tax_paid
        delta_rev = max(0.0, rev_t - rev_prev)
        reinvest_t = delta_rev / sales_to_cap
        fcff_t = nopat_t - reinvestment_guard(reinvest_t)

        disc_exp = (yr - 0.5) if inputs.mid_year_convention else float(yr)
        disc_factor = 1.0 / ((1.0 + wacc) ** disc_exp)
        pv_fcff_t = fcff_t * disc_factor
        pv_explicit_sum += pv_fcff_t

        roic_t = (nopat_t / inv_cap * 100.0) if inv_cap > 0 else 0.0
        inv_cap += reinvest_t
        rev_prev = rev_t

        rows.append(
            {
                "year": f"Y{yr}",
                "revenue_m": round(rev_t, 2),
                "rev_growth_pct": round(g_t * 100.0, 2),
                "ebit_margin_pct": round(m_t * 100.0, 2),
                "ebit_m": round(ebit_t, 2),
                "tax_rate_pct": round(eff_tax_applied * 100.0, 2),
                "nopat_m": round(nopat_t, 2),
                "reinvestment_m": round(reinvest_t, 2),
                "fcff_m": round(fcff_t, 2),
                "discount_factor": round(disc_factor, 4),
                "pv_fcff_m": round(pv_fcff_t, 2),
                "implied_roic_pct": round(roic_t, 2),
            }
        )

    # Terminal Year (N+1) — Value-Driver formula
    rev_term = rev_prev * (1.0 + g_term)
    ebit_term = rev_term * m_target
    nopat_term = ebit_term * (1.0 - t_marg) if ebit_term > 0 else ebit_term
    reinv_rate_term = min(0.95, max(0.0, g_term) / roic_term)
    reinvest_term = max(0.0, nopat_term) * reinv_rate_term
    fcff_term = nopat_term - reinvest_term

    terminal_value = fcff_term / max(0.005, wacc - g_term)
    pv_terminal_factor = 1.0 / ((1.0 + wacc) ** n_years)
    pv_terminal = terminal_value * pv_terminal_factor

    operating_value_m = pv_explicit_sum + pv_terminal
    equity_value_m = (
        operating_value_m + inputs.cash_m - inputs.total_debt_m - inputs.minority_interest_m
    )
    shares_m = max(1e-6, float(inputs.diluted_shares_m))
    intrinsic_per_share = max(0.0, equity_value_m / shares_m)

    price = max(0.0, float(inputs.current_price))
    upside_pct = ((intrinsic_per_share - price) / price * 100.0) if price > 0 else None
    margin_of_safety_pct = (
        ((intrinsic_per_share - price) / intrinsic_per_share * 100.0)
        if intrinsic_per_share > 0 and price > 0
        else None
    )
    tv_share_pct = (pv_terminal / operating_value_m * 100.0) if operating_value_m > 0 else 0.0

    terminal_row = {
        "year": "Terminal",
        "revenue_m": round(rev_term, 2),
        "rev_growth_pct": round(g_term * 100.0, 2),
        "ebit_margin_pct": round(m_target * 100.0, 2),
        "ebit_m": round(ebit_term, 2),
        "tax_rate_pct": round(t_marg * 100.0, 2),
        "nopat_m": round(nopat_term, 2),
        "reinvestment_m": round(reinvest_term, 2),
        "fcff_m": round(fcff_term, 2),
        "discount_factor": round(pv_terminal_factor, 4),
        "pv_fcff_m": round(pv_terminal, 2),
        "implied_roic_pct": round(roic_term * 100.0, 2),
    }

    return {
        "symbol": inputs.symbol,
        "currency": inputs.currency,
        "wacc": wacc_info,
        "wacc_used_pct": round(wacc * 100.0, 3),
        "terminal_growth_used_pct": round(g_term * 100.0, 2),
        "terminal_reinvestment_rate_pct": round(reinv_rate_term * 100.0, 2),
        "pv_explicit_m": round(pv_explicit_sum, 2),
        "terminal_value_m": round(terminal_value, 2),
        "pv_terminal_m": round(pv_terminal, 2),
        "tv_share_of_ev_pct": round(tv_share_pct, 1),
        "operating_value_m": round(operating_value_m, 2),
        "cash_m": round(inputs.cash_m, 2),
        "total_debt_m": round(inputs.total_debt_m, 2),
        "minority_interest_m": round(inputs.minority_interest_m, 2),
        "equity_value_m": round(equity_value_m, 2),
        "diluted_shares_m": round(shares_m, 3),
        "intrinsic_value_per_share": round(intrinsic_per_share, 2),
        "current_price": round(price, 2),
        "upside_pct": round(upside_pct, 2) if upside_pct is not None else None,
        "margin_of_safety_pct": (
            round(margin_of_safety_pct, 2) if margin_of_safety_pct is not None else None
        ),
        "projections": rows,
        "terminal_year": terminal_row,
    }


def reinvestment_guard(value: float) -> float:
    return value if math.isfinite(value) else 0.0


def compute_sensitivity_grid(
    inputs: DcfInputs,
    *,
    wacc_steps: tuple[float, ...] = (-1.0, -0.5, 0.0, 0.5, 1.0),
    g_steps: tuple[float, ...] = (-1.0, -0.5, 0.0, 0.5, 1.0),
) -> dict[str, Any]:
    """Build a 5x5 WACC x Terminal Growth sensitivity matrix of intrinsic value per share."""
    base_wacc = compute_wacc(inputs)["wacc_pct"]
    wacc_vals = [round(max(3.5, base_wacc + d), 2) for d in wacc_steps]
    g_vals = [
        round(max(0.5, min(inputs.rf_pct, inputs.terminal_growth_pct + d)), 2) for d in g_steps
    ]
    matrix: list[list[dict[str, Any]]] = []
    for w in wacc_vals:
        row: list[dict[str, Any]] = []
        for g in g_vals:
            if w <= g + 0.5:
                row.append({"iv": None, "upside_pct": None})
                continue
            clone = DcfInputs(**asdict(inputs))
            clone.terminal_growth_pct = g
            res = compute_dcf_valuation(clone, wacc_override_pct=w)
            row.append({"iv": res["intrinsic_value_per_share"], "upside_pct": res["upside_pct"]})
        matrix.append(row)
    return {
        "wacc_values": wacc_vals,
        "g_values": g_vals,
        "matrix": matrix,
        "current_price": inputs.current_price,
    }


def run_dcf_monte_carlo(
    inputs: DcfInputs,
    *,
    n_trials: int = 5000,
    growth_sigma_pct: float = 3.0,
    margin_sigma_pct: float = 2.0,
    wacc_sigma_pct: float = 0.75,
    rho_growth_margin: float = 0.35,
    rho_growth_wacc: float = -0.20,
    seed: int = 42,
) -> dict[str, Any]:
    """Run Cholesky-correlated Monte Carlo DCF simulation across 5 key uncertain drivers."""
    n = max(200, min(20000, int(n_trials)))
    rng = np.random.default_rng(seed)
    base_wacc = compute_wacc(inputs)["wacc_pct"]

    # 3x3 correlation matrix for (Growth, EBIT Margin, WACC)
    r_gm = max(-0.85, min(0.85, float(rho_growth_margin)))
    r_gw = max(-0.85, min(0.85, float(rho_growth_wacc)))
    r_mw = -0.10
    corr = np.array([[1.0, r_gm, r_gw], [r_gm, 1.0, r_mw], [r_gw, r_mw, 1.0]], dtype=float)
    try:
        chol = np.linalg.cholesky(corr)
    except np.linalg.LinAlgError:
        chol = np.eye(3)

    z = rng.standard_normal((n, 3)) @ chol.T
    g_mid_draw = np.clip(inputs.y3_rev_growth_pct + growth_sigma_pct * z[:, 0], -15.0, 60.0)
    m_tgt_draw = np.clip(inputs.target_ebit_margin_pct + margin_sigma_pct * z[:, 1], 1.0, 75.0)
    wacc_draw = np.clip(base_wacc + wacc_sigma_pct * z[:, 2], 4.0, 22.0)

    g_low = max(0.5, inputs.terminal_growth_pct - 0.75)
    g_high = min(max(g_low + 0.25, inputs.rf_pct), inputs.terminal_growth_pct + 0.50)
    g_mode = min(g_high, max(g_low, inputs.terminal_growth_pct))
    g_term_draw = rng.triangular(g_low, g_mode, g_high, size=n)

    sc_base = max(0.4, inputs.sales_to_capital)
    sc_draw = rng.triangular(sc_base * 0.80, sc_base, sc_base * 1.25, size=n)

    # Ensure WACC strictly exceeds terminal growth + 1.5%
    wacc_draw = np.maximum(wacc_draw, g_term_draw + 1.5)

    # Vectorized multi-stage FCFF across all N trials simultaneously (fast!)
    n_years = max(3, min(15, int(inputs.horizon_years)))
    wacc_vec = wacc_draw / 100.0
    g_term_vec = g_term_draw / 100.0
    g3_vec = g_mid_draw / 100.0
    m_tgt_vec = m_tgt_draw / 100.0
    t_eff = max(0.0, min(0.60, inputs.effective_tax_rate_pct / 100.0))
    t_marg = max(0.0, min(0.60, inputs.marginal_tax_rate_pct / 100.0))
    roic_term = max(0.02, inputs.terminal_roic_pct / 100.0)
    g1 = inputs.y1_rev_growth_pct / 100.0
    g2 = inputs.y2_rev_growth_pct / 100.0
    m1 = inputs.y1_ebit_margin_pct / 100.0
    m2 = inputs.y2_ebit_margin_pct / 100.0
    fade_exp = str(inputs.fade_mode).lower().startswith("exp")

    rev_prev = np.full(n, max(0.01, inputs.revenue_ttm_m), dtype=float)
    pv_explicit = np.zeros(n, dtype=float)

    for yr in range(1, n_years + 1):
        if yr == 1:
            g_t = np.full(n, g1)
            m_t = np.full(n, m1)
            tax_t = t_eff
        elif yr == 2:
            g_t = np.full(n, g2)
            m_t = np.full(n, m2)
            tax_t = t_eff
        else:
            steps_after_y2 = max(1, n_years - 2)
            frac_rem = max(0.0, (n_years + 1 - yr) / steps_after_y2)
            weight = (frac_rem**1.6) if fade_exp else frac_rem
            g_t = g_term_vec + (g3_vec - g_term_vec) * weight
            conv = (yr - 2) / steps_after_y2
            m_t = m2 + (m_tgt_vec - m2) * conv
            tax_t = t_eff + (t_marg - t_eff) * conv

        rev_t = rev_prev * (1.0 + g_t)
        ebit_t = rev_t * m_t
        nopat_t = np.where(ebit_t > 0, ebit_t * (1.0 - tax_t), ebit_t)
        reinv_t = np.maximum(0.0, rev_t - rev_prev) / sc_draw
        fcff_t = nopat_t - reinv_t
        disc_exp = (yr - 0.5) if inputs.mid_year_convention else float(yr)
        pv_explicit += fcff_t / np.power(1.0 + wacc_vec, disc_exp)
        rev_prev = rev_t

    rev_term = rev_prev * (1.0 + g_term_vec)
    ebit_term = rev_term * m_tgt_vec
    nopat_term = np.where(ebit_term > 0, ebit_term * (1.0 - t_marg), ebit_term)
    reinv_rate_term = np.minimum(0.95, np.maximum(0.0, g_term_vec) / roic_term)
    fcff_term = nopat_term - np.maximum(0.0, nopat_term) * reinv_rate_term
    pv_terminal = (fcff_term / np.maximum(0.005, wacc_vec - g_term_vec)) / np.power(
        1.0 + wacc_vec, n_years
    )

    eq_val = (
        pv_explicit + pv_terminal + inputs.cash_m - inputs.total_debt_m - inputs.minority_interest_m
    )
    iv = np.maximum(0.0, eq_val / max(1e-6, inputs.diluted_shares_m))

    price = max(0.0, inputs.current_price)
    prob_under = float(np.mean(iv > price) * 100.0) if price > 0 else 0.0
    p5, p10, p25, p50, p75, p90, p95 = (
        float(x) for x in np.percentile(iv, [5, 10, 25, 50, 75, 90, 95])
    )
    return {
        "trials": n,
        "mean": round(float(np.mean(iv)), 2),
        "std": round(float(np.std(iv)), 2),
        "p5": round(p5, 2),
        "p10": round(p10, 2),
        "p25": round(p25, 2),
        "p50": round(p50, 2),
        "p75": round(p75, 2),
        "p90": round(p90, 2),
        "p95": round(p95, 2),
        "prob_undervalued_pct": round(prob_under, 1),
        "upside_p50_pct": round((p50 - price) / price * 100.0, 2) if price > 0 else None,
    }


# ---------------------------------------------------------------------------
# Yahoo Finance Fundamentals Loader (12h local disk cache)
# ---------------------------------------------------------------------------


def _dcf_cache_dir() -> Path:
    path = app_writable_root() / "data" / "cache" / "enrichment"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _safe_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def fetch_us_10y_yield(use_cache: bool = True) -> float:
    """Fetch live US 10Y Treasury yield (%) via Yahoo ``^TNX`` with 12h disk cache."""
    cache_file = _dcf_cache_dir() / "dcf_rf_us10y.json"
    if use_cache and cache_file.is_file():
        try:
            age = time.time() - cache_file.stat().st_mtime
            if age < RISK_FREE_CACHE_TTL_SECONDS:
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                val = _safe_float(cached.get("rf_pct"))
                if val is not None and 0.5 <= val <= 15.0:
                    return round(val, 2)
        except Exception:
            pass
    try:
        hist = yf.Ticker("^TNX").history(period="5d")
        if isinstance(hist, pd.DataFrame) and not hist.empty and "Close" in hist.columns:
            close = _safe_float(hist["Close"].dropna().iloc[-1])
            if close is not None and 0.5 <= close <= 15.0:
                val = round(close, 2)
                if use_cache:
                    try:
                        cache_file.write_text(json.dumps({"rf_pct": val}), encoding="utf-8")
                    except OSError:
                        pass
                return val
    except Exception:
        pass
    return 4.25


def _stmt_series(df: Any, candidates: tuple[str, ...]) -> list[float]:
    if not isinstance(df, pd.DataFrame) or df.empty:
        return []
    index_lower = {str(idx).strip().lower(): idx for idx in df.index}
    for name in candidates:
        key = index_lower.get(name.lower())
        if key is not None:
            row = df.loc[key]
            if isinstance(row, pd.DataFrame):
                row = row.iloc[0]
            vals = [_safe_float(v) for v in row.tolist()]
            cleaned = [v for v in vals if v is not None]
            if cleaned:
                return cleaned
    return []


def _infer_country_code(info: dict[str, Any], symbol: str) -> str:
    raw_country = str(info.get("country") or "").strip().lower()
    if raw_country in _COUNTRY_NAME_TO_CODE:
        return _COUNTRY_NAME_TO_CODE[raw_country]
    suffix = symbol.rsplit(".", 1)[-1].upper() if "." in symbol else ""
    if suffix in ("PL", "WA"):
        return "PL"
    if suffix == "DE":
        return "DE"
    if suffix in ("NL", "AS"):
        return "NL"
    if suffix in ("FR", "PA"):
        return "FR"
    if suffix in ("UK", "L"):
        return "GB"
    return "US"


def _recommended_horizon(y1_growth: float, sector: str) -> int:
    sec_low = (sector or "").lower()
    if y1_growth >= 15.0 or any(k in sec_low for k in ("tech", "semicon", "comm", "biotech")):
        return 10 if y1_growth >= 18.0 else 7
    if y1_growth <= 6.5 or any(k in sec_low for k in ("staple", "utilit", "energy", "financ")):
        return 5
    return 7


def fetch_dcf_fundamentals(
    symbol: str, *, use_cache: bool = True, force_refresh: bool = False
) -> dict[str, Any]:
    """Fetch company financials from Yahoo Finance to pre-fill the DCF model (12h cache)."""
    clean_sym = symbol.strip().upper()
    if not clean_sym:
        raise ValueError("Ticker symbol is required.")
    yahoo_sym = xtb_to_yahoo(clean_sym)
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", yahoo_sym.upper())
    cache_file = _dcf_cache_dir() / f"dcf_v2_{safe_name}.json"

    if use_cache and not force_refresh and cache_file.is_file():
        try:
            age = time.time() - cache_file.stat().st_mtime
            if age < DCF_CACHE_TTL_SECONDS:
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                if isinstance(cached, dict) and cached.get("inputs"):
                    return cached
        except Exception:
            pass

    ticker = yf.Ticker(yahoo_sym)
    try:
        info = ticker.info or {}
    except Exception:
        info = {}
    if not isinstance(info, dict):
        info = {}

    quote_type = str(info.get("quoteType") or "").upper()
    sector = str(info.get("sector") or "Unknown")
    industry = str(info.get("industry") or "")
    company_name = str(info.get("shortName") or info.get("longName") or clean_sym)
    fin_gate = classify_financial_institution(
        sector=sector, industry=industry, company_name=company_name, symbol=clean_sym
    )
    is_financial = bool(fin_gate["is_financial"])
    raw_site = str(info.get("website") or info.get("irWebsite") or "").strip()
    domain = ""
    if raw_site:
        if "://" not in raw_site:
            raw_site = "https://" + raw_site
        try:
            host = (urlparse(raw_site).netloc or "").lower().strip()
            domain = host[4:] if host.startswith("www.") else host
        except Exception:
            domain = ""
    if domain:
        domain = remember_company_domain(clean_sym, domain, root=app_writable_root())
    else:
        domain = resolve_company_domain(clean_sym, root=app_writable_root())
    currency = str(info.get("financialCurrency") or info.get("currency") or "USD").upper()
    price_currency = str(info.get("currency") or currency).upper()

    price = (
        _safe_float(info.get("currentPrice"))
        or _safe_float(info.get("regularMarketPrice"))
        or _safe_float(info.get("previousClose"))
    )
    if price is None or price <= 0:
        try:
            hist = ticker.history(period="5d")
            if isinstance(hist, pd.DataFrame) and not hist.empty:
                price = _safe_float(hist["Close"].dropna().iloc[-1])
        except Exception:
            pass
    if price is None or price <= 0:
        raise ValueError(f"Could not find a live market price for '{clean_sym}' ({yahoo_sym}).")

    # Statements
    try:
        inc = ticker.income_stmt
    except Exception:
        inc = pd.DataFrame()
    try:
        bs = ticker.balance_sheet
    except Exception:
        bs = pd.DataFrame()
    try:
        cf = ticker.cashflow
    except Exception:
        cf = pd.DataFrame()

    revs = _stmt_series(inc, ("Total Revenue", "Operating Revenue"))
    ebits = _stmt_series(inc, ("EBIT", "Operating Income"))
    net_incomes = _stmt_series(
        inc, ("Net Income Common Stockholders", "Net Income", "Net Income Continuous Operations")
    )
    pretax_list = _stmt_series(inc, ("Pretax Income",))
    tax_list = _stmt_series(inc, ("Tax Provision", "Income Tax Expense"))
    interest_list = _stmt_series(inc, ("Interest Expense", "Interest Expense Non Operating"))

    rev_ttm = _safe_float(info.get("totalRevenue")) or (revs[0] if revs else None)
    if (rev_ttm is None or rev_ttm <= 0) and is_financial:
        ni_fb = _safe_float(info.get("netIncomeToCommon")) or (
            net_incomes[0] if net_incomes else None
        )
        if ni_fb is not None and abs(ni_fb) > 0:
            rev_ttm = abs(ni_fb) * 3.0
    if rev_ttm is None or rev_ttm <= 0:
        raise ValueError(
            f"No corporate revenue statement found for '{clean_sym}' ({quote_type or 'instrument'}). "
            "Valuation applies to operating companies and financial institutions (not broad ETFs)."
        )

    op_margin = _safe_float(info.get("operatingMargins"))
    if op_margin is None and ebits and revs and revs[0] > 0:
        op_margin = ebits[0] / revs[0]
    op_margin_pct = round(max(-30.0, min(75.0, (op_margin or 0.15) * 100.0)), 2)

    ebit_ttm = (rev_ttm * op_margin_pct / 100.0) if rev_ttm else (ebits[0] if ebits else 0.0)

    shares = _safe_float(info.get("sharesOutstanding"))
    if shares is None or shares <= 0:
        mcap = _safe_float(info.get("marketCap"))
        shares = (mcap / price) if (mcap and price > 0) else 100_000_000.0

    cash = _safe_float(info.get("totalCash"))
    if cash is None:
        cash_vals = _stmt_series(
            bs, ("Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents")
        )
        cash = cash_vals[0] if cash_vals else 0.0

    debt = _safe_float(info.get("totalDebt"))
    if debt is None:
        debt_vals = _stmt_series(bs, ("Total Debt",))
        debt = debt_vals[0] if debt_vals else 0.0

    minority_vals = _stmt_series(bs, ("Minority Interest", "Preferred Stock"))
    minority = max(0.0, minority_vals[0]) if minority_vals else 0.0

    equity_book_vals = _stmt_series(
        bs, ("Stockholders Equity", "Common Stock Equity", "Total Equity Gross Minority Interest")
    )
    book_eq = equity_book_vals[0] if equity_book_vals else None
    invested_cap_m = (
        round(max(1.0, (book_eq + debt - cash) / 1e6), 2)
        if book_eq is not None and (book_eq + debt - cash) > 0
        else None
    )

    country_code = _infer_country_code(info, clean_sym)
    profile = COUNTRY_RISK_PROFILES.get(country_code, COUNTRY_RISK_PROFILES["US"])
    statutory_tax = float(profile["marginal_tax_pct"])
    peer_target_tax = sector_peer_tax_rate(sector, country_code)
    rf_pct = (
        fetch_us_10y_yield(use_cache=use_cache)
        if currency == "USD"
        else float(profile["default_rf_pct"])
    )

    # Effective tax rate: 3-year median of Tax Provision / Pretax Income, clamped to [0%, statutory_tax]
    tax_ratios: list[float] = []
    for t_val, p_val in zip(tax_list[:3], pretax_list[:3], strict=False):
        if p_val and p_val > 0 and t_val is not None:
            ratio = (t_val / p_val) * 100.0
            if 0.0 <= ratio <= 55.0:
                tax_ratios.append(ratio)
    if tax_ratios:
        eff_tax_pct = round(min(statutory_tax, max(0.0, float(np.median(tax_ratios)))), 2)
    else:
        eff_tax_pct = round(peer_target_tax * 0.90, 2)

    # Estimate NOL carryforward from recent operating losses (for young/post-loss growth companies)
    nol_m = 0.0
    if ebits:
        for eb in reversed(ebits[:5]):
            if eb < 0:
                nol_m += abs(eb) / 1e6
            else:
                nol_m = max(0.0, nol_m - eb / 1e6)
        nol_m = round(nol_m, 1)

    beta_raw = _safe_float(info.get("beta"))
    beta = round(max(0.45, min(2.40, beta_raw)), 2) if beta_raw is not None else 1.05

    interest_m = (abs(interest_list[0]) / 1e6) if interest_list else None
    rating, spread_pct = synthetic_credit_spread(ebit_ttm / 1e6, interest_m)
    kd_pretax = round(rf_pct + spread_pct, 2)

    # Historical Reinvestment Rate (% of NOPAT) from cashflow statement for Simple DCF
    nopat_ttm = ebit_ttm * (1.0 - eff_tax_pct / 100.0)
    reinv_rate_pct = 25.0
    if nopat_ttm > 0:
        fcf_vals = _stmt_series(cf, ("Free Cash Flow",))
        capex_vals = _stmt_series(cf, ("Capital Expenditure", "Purchase Of PPE"))
        da_vals = _stmt_series(
            cf, ("Depreciation And Amortization", "Depreciation Amortization Depletion")
        )
        if fcf_vals and fcf_vals[0] > 0:
            raw_r = (1.0 - fcf_vals[0] / nopat_ttm) * 100.0
            reinv_rate_pct = round(max(0.0, min(80.0, raw_r)), 1)
        elif capex_vals and da_vals:
            raw_r = ((abs(capex_vals[0]) - abs(da_vals[0])) / nopat_ttm) * 100.0
            reinv_rate_pct = round(max(0.0, min(80.0, raw_r)), 1)

    # Analyst 2-year revenue growth estimates from Yahoo (pre-fill for Scrab.com overrides)
    y1_g: float | None = None
    y2_g: float | None = None
    try:
        rev_est = ticker.revenue_estimate
        if isinstance(rev_est, pd.DataFrame) and not rev_est.empty and "growth" in rev_est.columns:
            if "0y" in rev_est.index:
                g0 = _safe_float(rev_est.loc["0y", "growth"])
                if g0 is not None:
                    y1_g = round(max(-20.0, min(60.0, g0 * 100.0)), 2)
            if "+1y" in rev_est.index:
                g1 = _safe_float(rev_est.loc["+1y", "growth"])
                if g1 is not None:
                    y2_g = round(max(-20.0, min(55.0, g1 * 100.0)), 2)
    except Exception:
        pass

    if y1_g is None:
        info_g = _safe_float(info.get("revenueGrowth"))
        if info_g is not None:
            y1_g = round(max(-15.0, min(40.0, info_g * 100.0)), 2)
        elif len(revs) >= 2 and revs[1] > 0:
            y1_g = round(max(-15.0, min(35.0, (revs[0] / revs[1] - 1.0) * 100.0)), 2)
        else:
            y1_g = 8.0
    if y2_g is None:
        y2_g = round(max(2.0, y1_g * 0.85), 2)

    horizon = _recommended_horizon(y1_g, sector)
    y3_g = round(max(2.5, y2_g * 0.82), 2)
    sales_to_cap = (
        round(max(0.8, min(5.0, (rev_ttm / 1e6) / invested_cap_m)), 2)
        if invested_cap_m and invested_cap_m > 0
        else 2.0
    )
    term_g = round(min(3.0, max(2.0, rf_pct - 1.25)), 2)

    dcf_in = DcfInputs(
        symbol=clean_sym,
        company_name=company_name,
        currency=currency,
        country_code=country_code,
        sector=sector,
        current_price=round(price, 2),
        diluted_shares_m=round(shares / 1e6, 3),
        revenue_ttm_m=round(rev_ttm / 1e6, 2),
        ebit_margin_ttm_pct=op_margin_pct,
        cash_m=round(cash / 1e6, 2),
        total_debt_m=round(debt / 1e6, 2),
        minority_interest_m=round(minority / 1e6, 2),
        invested_capital_m=invested_cap_m,
        y1_rev_growth_pct=y1_g,
        y2_rev_growth_pct=y2_g,
        y1_ebit_margin_pct=op_margin_pct,
        y2_ebit_margin_pct=round(min(70.0, op_margin_pct + 0.5), 2),
        horizon_years=horizon,
        y3_rev_growth_pct=y3_g,
        fade_mode="linear",
        target_ebit_margin_pct=round(min(70.0, max(5.0, op_margin_pct + 1.0)), 2),
        sales_to_capital=sales_to_cap,
        terminal_growth_pct=term_g,
        terminal_roic_pct=12.0,
        mid_year_convention=True,
        rf_pct=rf_pct,
        beta=beta,
        erp_pct=US_IMPLIED_ERP,
        crp_pct=float(profile["crp_pct"]),
        pretax_cost_of_debt_pct=kd_pretax,
        effective_tax_rate_pct=eff_tax_pct,
        marginal_tax_rate_pct=peer_target_tax,
    )
    # Set sensible default terminal ROIC = WACC + 2.0% (modest moat)
    wacc_calc = compute_wacc(dcf_in)["wacc_pct"]
    dcf_in.terminal_roic_pct = round(max(wacc_calc + 1.5, 10.0), 2)

    # Extract equity-focused balance sheet & payout figures for financial institutions
    mcap_live_m = round((price * shares) / 1e6, 2)
    book_eq_m = round(book_eq / 1e6, 1) if (book_eq is not None and book_eq > 0) else None
    if book_eq_m is None:
        bv_ps = _safe_float(info.get("bookValue"))
        if bv_ps is not None and bv_ps > 0:
            book_eq_m = round((bv_ps * shares) / 1e6, 1)
    if book_eq_m is None:
        book_eq_m = round(mcap_live_m * 0.72, 1)

    tbv_vals = _stmt_series(bs, ("Tangible Book Value",))
    goodwill_vals = _stmt_series(bs, ("Goodwill And Other Intangible Assets", "Goodwill"))
    if tbv_vals and tbv_vals[0] > 0:
        tbv_m = round(tbv_vals[0] / 1e6, 1)
    elif goodwill_vals and book_eq_m > (goodwill_vals[0] / 1e6):
        tbv_m = round(book_eq_m - goodwill_vals[0] / 1e6, 1)
    else:
        tbv_m = round(book_eq_m * 0.85, 1)

    ni_ttm_val = _safe_float(info.get("netIncomeToCommon")) or (
        net_incomes[0] if net_incomes else None
    )
    ni_ttm_m = round(ni_ttm_val / 1e6, 1) if ni_ttm_val is not None else round(book_eq_m * 0.13, 1)
    roe_info = _safe_float(info.get("returnOnEquity"))
    roe_ttm_pct = (
        round(max(-35.0, min(55.0, roe_info * 100.0)), 2)
        if roe_info is not None
        else round(max(-35.0, min(55.0, (ni_ttm_m / max(1.0, book_eq_m)) * 100.0)), 2)
    )
    div_paid_vals = _stmt_series(cf, ("Cash Dividends Paid", "Common Stock Dividend Paid"))
    buyback_vals = _stmt_series(cf, ("Repurchase Of Capital Stock",))
    issuance_vals = _stmt_series(cf, ("Issuance Of Capital Stock",))
    div_paid_m = abs(div_paid_vals[0]) / 1e6 if div_paid_vals else 0.0
    net_bb_m = (
        max(
            0.0,
            (abs(buyback_vals[0]) if buyback_vals else 0.0)
            - (abs(issuance_vals[0]) if issuance_vals else 0.0),
        )
        / 1e6
    )
    if ni_ttm_m > 0 and (div_paid_m > 0 or net_bb_m > 0):
        total_payout_pct = round(
            max(0.0, min(95.0, ((div_paid_m + net_bb_m) / ni_ttm_m) * 100.0)), 1
        )
    else:
        pr_info = _safe_float(info.get("payoutRatio"))
        total_payout_pct = (
            round(max(0.0, min(95.0, pr_info * 100.0)), 1) if pr_info is not None else 55.0
        )
    div_yield_raw = _safe_float(info.get("dividendYield"))
    if div_yield_raw is not None:
        div_yield_pct = round(div_yield_raw if div_yield_raw > 1.0 else div_yield_raw * 100.0, 2)
    else:
        div_yield_pct = round((div_paid_m / max(1.0, mcap_live_m)) * 100.0, 2)

    financial_today: dict[str, Any] = {
        "valuation_approach": "equity_only" if is_financial else "corporate_fcff",
        "entity_type": fin_gate["entity_type"],
        "valuation_model": fin_gate["recommended_model"],
        "current_price": round(price, 2),
        "market_cap_m": mcap_live_m,
        "diluted_shares_m": round(shares / 1e6, 3),
        "book_value_m": book_eq_m,
        "tangible_book_value_m": tbv_m,
        "net_income_ttm_m": ni_ttm_m,
        "normalized_roe_pct": roe_ttm_pct,
        "current_capital_ratio_pct": None,
        "target_capital_ratio_pct": None,
        "capital_metric_name": "Solvency II" if fin_gate["entity_type"] == "insurer" else "CET1",
        "rwa_m": 0.0,
        "excess_capital_m": 0.0,
        "total_payout_ratio_pct": total_payout_pct,
        "dividend_yield_pct": div_yield_pct,
        "beta_e": beta,
        "rf_pct": rf_pct,
        "erp_pct": US_IMPLIED_ERP,
        "crp_pct": float(profile["crp_pct"]),
    }

    warnings: list[str] = []
    if quote_type in ("ETF", "MUTUALFUND"):
        warnings.append("ETF detected — valuation applies to individual companies.")
    if price_currency != currency:
        warnings.append(
            f"Note: quote currency is {price_currency} while statements report in {currency} — double-check unit consistency."
        )

    lifecycle_stage = classify_company_lifecycle(
        ebit_margin_pct=op_margin_pct,
        y1_rev_growth_pct=y1_g,
        y2_rev_growth_pct=y2_g,
        eff_tax_pct=eff_tax_pct,
        marginal_tax_pct=peer_target_tax,
        nol_m=nol_m,
    )

    result = {
        "symbol": clean_sym,
        "yahoo_symbol": yahoo_sym,
        "domain": domain,
        "industry": industry,
        "source": "yahoo_live",
        "valuation_approach": "equity_only" if is_financial else "corporate_fcff",
        "entity_type": fin_gate["entity_type"],
        "valuation_model": fin_gate["recommended_model"],
        "financial_today": financial_today,
        "lifecycle_stage": lifecycle_stage,
        "nol_carryforward_m": nol_m,
        "synthetic_rating": rating,
        "credit_spread_pct": spread_pct,
        "reinvestment_rate_pct": reinv_rate_pct,
        "ebit_ttm_m": round(ebit_ttm / 1e6, 2),
        "market_cap_m": mcap_live_m,
        "warnings": warnings,
        "inputs": asdict(dcf_in),
    }
    if use_cache:
        try:
            cache_file.write_text(json.dumps(result, indent=2), encoding="utf-8")
        except OSError:
            pass
    return result


# ---------------------------------------------------------------------------
# Offline Synthetic Demo DCF Catalog (zero network, zero Gemini calls)
# ---------------------------------------------------------------------------

_DEMO_COMPANY_PROFILES: dict[str, dict[str, Any]] = {
    "AAPL.US": {
        "company_name": "Apple Inc. (Demo)",
        "currency": "USD",
        "country_code": "US",
        "sector": "Technology",
        "revenue_ttm_m": 412000.0,
        "ebit_margin_ttm_pct": 31.2,
        "cash_m": 65000.0,
        "total_debt_m": 106000.0,
        "diluted_shares_m": 15200.0,
        "beta": 1.18,
        "y1_rev_growth_pct": 7.5,
        "y2_rev_growth_pct": 7.0,
        "y3_rev_growth_pct": 6.2,
        "target_ebit_margin_pct": 32.5,
        "sales_to_capital": 3.2,
        "horizon_years": 7,
        "effective_tax_rate_pct": 16.5,
    },
    "MSFT.US": {
        "company_name": "Microsoft Corp. (Demo)",
        "currency": "USD",
        "country_code": "US",
        "sector": "Technology",
        "revenue_ttm_m": 265000.0,
        "ebit_margin_ttm_pct": 44.5,
        "cash_m": 78000.0,
        "total_debt_m": 67000.0,
        "diluted_shares_m": 7450.0,
        "beta": 1.05,
        "y1_rev_growth_pct": 14.0,
        "y2_rev_growth_pct": 13.0,
        "y3_rev_growth_pct": 11.5,
        "target_ebit_margin_pct": 45.0,
        "sales_to_capital": 2.4,
        "horizon_years": 10,
        "effective_tax_rate_pct": 18.2,
    },
    "NVDA.US": {
        "company_name": "NVIDIA Corp. (Demo)",
        "currency": "USD",
        "country_code": "US",
        "sector": "Technology",
        "revenue_ttm_m": 135000.0,
        "ebit_margin_ttm_pct": 61.0,
        "cash_m": 38500.0,
        "total_debt_m": 10200.0,
        "diluted_shares_m": 24600.0,
        "beta": 1.55,
        "y1_rev_growth_pct": 34.0,
        "y2_rev_growth_pct": 22.0,
        "y3_rev_growth_pct": 16.5,
        "target_ebit_margin_pct": 48.0,
        "sales_to_capital": 2.8,
        "horizon_years": 10,
        "effective_tax_rate_pct": 14.5,
    },
    "KO.US": {
        "company_name": "Coca-Cola Co. (Demo)",
        "currency": "USD",
        "country_code": "US",
        "sector": "Consumer staples",
        "revenue_ttm_m": 47200.0,
        "ebit_margin_ttm_pct": 29.5,
        "cash_m": 14200.0,
        "total_debt_m": 43800.0,
        "diluted_shares_m": 4320.0,
        "beta": 0.62,
        "y1_rev_growth_pct": 5.2,
        "y2_rev_growth_pct": 4.8,
        "y3_rev_growth_pct": 4.5,
        "target_ebit_margin_pct": 30.0,
        "sales_to_capital": 2.1,
        "horizon_years": 5,
        "effective_tax_rate_pct": 19.2,
    },
    "ASML.NL": {
        "company_name": "ASML Holding N.V. (Demo)",
        "currency": "EUR",
        "country_code": "NL",
        "sector": "Technology",
        "revenue_ttm_m": 29800.0,
        "ebit_margin_ttm_pct": 32.8,
        "cash_m": 7400.0,
        "total_debt_m": 4700.0,
        "diluted_shares_m": 393.0,
        "beta": 1.25,
        "y1_rev_growth_pct": 14.5,
        "y2_rev_growth_pct": 13.0,
        "y3_rev_growth_pct": 11.0,
        "target_ebit_margin_pct": 36.0,
        "sales_to_capital": 2.5,
        "horizon_years": 10,
        "effective_tax_rate_pct": 16.0,
    },
    "SAP.DE": {
        "company_name": "SAP SE (Demo)",
        "currency": "EUR",
        "country_code": "DE",
        "sector": "Technology",
        "revenue_ttm_m": 34800.0,
        "ebit_margin_ttm_pct": 24.5,
        "cash_m": 10200.0,
        "total_debt_m": 9600.0,
        "diluted_shares_m": 1168.0,
        "beta": 1.02,
        "y1_rev_growth_pct": 11.0,
        "y2_rev_growth_pct": 10.5,
        "y3_rev_growth_pct": 9.0,
        "target_ebit_margin_pct": 29.0,
        "sales_to_capital": 2.3,
        "horizon_years": 7,
        "effective_tax_rate_pct": 24.0,
    },
    "AMZN.US": {
        "company_name": "Amazon.com Inc. (Demo)",
        "currency": "USD",
        "country_code": "US",
        "sector": "Consumer discretionary",
        "revenue_ttm_m": 638000.0,
        "ebit_margin_ttm_pct": 10.8,
        "cash_m": 88000.0,
        "total_debt_m": 132000.0,
        "diluted_shares_m": 10650.0,
        "beta": 1.22,
        "y1_rev_growth_pct": 11.0,
        "y2_rev_growth_pct": 10.5,
        "y3_rev_growth_pct": 9.5,
        "target_ebit_margin_pct": 14.5,
        "sales_to_capital": 1.85,
        "horizon_years": 10,
        "effective_tax_rate_pct": 17.5,
    },
}


def build_demo_ai_scenarios(inputs: DcfInputs, language: str = "en") -> dict[str, Any]:
    """Deterministic sample AI scenario brief for offline demo / preview (zero API calls)."""
    is_pl = str(language).lower().startswith("pl")
    g_base = inputs.y3_rev_growth_pct
    m_base = inputs.target_ebit_margin_pct
    sc_base = inputs.sales_to_capital
    g_term = inputs.terminal_growth_pct
    roic_base = inputs.terminal_roic_pct

    if is_pl:
        return {
            "model": "demo-offline-preview",
            "language": "pl",
            "recommended_horizon_years": inputs.horizon_years,
            "horizon_rationale": (
                f"Horyzont {inputs.horizon_years}-letni odzwierciedla czas potrzebny {inputs.symbol}, "
                f"aby dynamika przychodów zeszła płynnie z prognozy 2-letniej ({inputs.y2_rev_growth_pct:.1f}%) "
                f"do tempa stabilnego (≤ stopy wolnej od ryzyka {inputs.rf_pct:.2f}%)."
            ),
            "methodology_notes": (
                f"Efektywna stopa podatkowa ({inputs.effective_tax_rate_pct:.1f}%) zbiega liniowo do stawki krańcowej "
                f"({inputs.marginal_tax_rate_pct:.1f}%) w roku terminalnym; reinwestycje w nieskończoności "
                f"wyznaczane są formułą g/ROIC."
            ),
            "scenarios": {
                "bear": {
                    "label": "Pesymistyczny (Bear)",
                    "y3_rev_growth_pct": round(max(1.5, g_base - 4.0), 1),
                    "target_ebit_margin_pct": round(max(4.0, m_base - 3.5), 1),
                    "sales_to_capital": round(max(0.8, sc_base * 0.82), 2),
                    "terminal_growth_pct": round(max(1.5, g_term - 0.5), 2),
                    "terminal_roic_pct": round(max(7.5, roic_base - 2.5), 1),
                    "thesis": "Presja konkurencyjna i wyższe nakłady CapEx kompresują marżę operacyjną oraz spowalniają wzrost w latach 3–N.",
                    "key_drivers": [
                        "Wolniejsza adopcja nowych produktów i presja cenowa w segmencie core.",
                        "Wyższa kapitałochłonność obniża wskaźnik Sales-to-Capital i wolne przepływy FCFF.",
                    ],
                },
                "base": {
                    "label": "Bazowy (Base)",
                    "y3_rev_growth_pct": round(g_base, 1),
                    "target_ebit_margin_pct": round(m_base, 1),
                    "sales_to_capital": round(sc_base, 2),
                    "terminal_growth_pct": round(g_term, 2),
                    "terminal_roic_pct": round(roic_base, 1),
                    "thesis": "Stabilne wygaszanie wzrostu po 2. roku konsensusu przy utrzymaniu dyscypliny kosztowej i umiarkowanej przewagi konkurencyjnej.",
                    "key_drivers": [
                        "Stopniowe wygaszanie wzrostu w latach 3–N w kierunku nominalnego PKB.",
                        "Dźwignia operacyjna stabilizuje marżę EBIT blisko historycznego zakresu jakościowego.",
                    ],
                },
                "bull": {
                    "label": "Optymistyczny (Bull)",
                    "y3_rev_growth_pct": round(min(45.0, g_base + 4.0), 1),
                    "target_ebit_margin_pct": round(min(65.0, m_base + 3.0), 1),
                    "sales_to_capital": round(min(6.0, sc_base * 1.18), 2),
                    "terminal_growth_pct": round(min(inputs.rf_pct, g_term + 0.5), 2),
                    "terminal_roic_pct": round(roic_base + 3.0, 1),
                    "thesis": "Dłuższa faza ponadprzeciętnego wzrostu wsparta przewagą ekosystemu, poprawą miksu produktowego i wysokim ROIC.",
                    "key_drivers": [
                        "Ekspansja wysokomarżowych usług podnosi docelową marżę EBIT i efektywność kapitału.",
                        "Trwała fosa (moat) pozwala utrzymać ROIC powyżej WACC w okresie rezydualnym.",
                    ],
                },
            },
        }

    return {
        "model": "demo-offline-preview",
        "language": "en",
        "recommended_horizon_years": inputs.horizon_years,
        "horizon_rationale": (
            f"A {inputs.horizon_years}-year explicit horizon gives {inputs.symbol} realistic runway to fade "
            f"from Year-2 consensus growth ({inputs.y2_rev_growth_pct:.1f}%) down to steady-state GDP growth "
            f"(capped at Rf = {inputs.rf_pct:.2f}%)."
        ),
        "methodology_notes": (
            f"Effective tax rate ({inputs.effective_tax_rate_pct:.1f}%) converges linearly to the "
            f"{inputs.marginal_tax_rate_pct:.1f}% statutory marginal rate by Year {inputs.horizon_years}; "
            "terminal reinvestment follows the g/ROIC value-driver identity."
        ),
        "scenarios": {
            "bear": {
                "label": "Bear Case",
                "y3_rev_growth_pct": round(max(1.5, g_base - 4.0), 1),
                "target_ebit_margin_pct": round(max(4.0, m_base - 3.5), 1),
                "sales_to_capital": round(max(0.8, sc_base * 0.82), 2),
                "terminal_growth_pct": round(max(1.5, g_term - 0.5), 2),
                "terminal_roic_pct": round(max(7.5, roic_base - 2.5), 1),
                "thesis": "Pricing pressure and elevated CapEx intensity compress steady-state operating margins and shorten the high-growth runway.",
                "key_drivers": [
                    "Slower core volume expansion and sharper competitive discounting in Years 3–N.",
                    "Higher capital intensity lowers Sales-to-Capital efficiency and terminal ROIC.",
                ],
            },
            "base": {
                "label": "Base Case",
                "y3_rev_growth_pct": round(g_base, 1),
                "target_ebit_margin_pct": round(m_base, 1),
                "sales_to_capital": round(sc_base, 2),
                "terminal_growth_pct": round(g_term, 2),
                "terminal_roic_pct": round(roic_base, 1),
                "thesis": "Orderly fade from Year-2 forecasts toward macro growth with durable operating discipline and modest terminal moat.",
                "key_drivers": [
                    "Smooth growth normalization across Years 3–N without abrupt cliff assumptions.",
                    "Operating leverage keeps steady-state EBIT margin anchored near historical quality bands.",
                ],
            },
            "bull": {
                "label": "Bull Case",
                "y3_rev_growth_pct": round(min(45.0, g_base + 4.0), 1),
                "target_ebit_margin_pct": round(min(65.0, m_base + 3.0), 1),
                "sales_to_capital": round(min(6.0, sc_base * 1.18), 2),
                "terminal_growth_pct": round(min(inputs.rf_pct, g_term + 0.5), 2),
                "terminal_roic_pct": round(roic_base + 3.0, 1),
                "thesis": "Extended compounding phase driven by higher-margin mix shift, pricing power, and sustained excess ROIC over WACC.",
                "key_drivers": [
                    "Recurring high-margin mix lifts target EBIT margin and capital turnover.",
                    "Wide competitive moat sustains a durable ROIC spread above WACC in perpetuity.",
                ],
            },
        },
    }


def _now_warsaw_stamp() -> tuple[str, str]:
    now = datetime.now(ZoneInfo("Europe/Warsaw"))
    tz = now.tzname() or "CET"
    return f"{now.strftime('%Y-%m-%d %H:%M')} {tz}", now.strftime("%Y-%m-%d")


def _saved_dcf_path() -> Path:
    return app_writable_root() / "dcf_saved_analyses.json"


def load_saved_dcf_analyses() -> dict[str, dict[str, Any]]:
    path = _saved_dcf_path()
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {str(k).upper(): v for k, v in raw.items() if isinstance(v, dict)}
    except Exception:
        pass
    return {}


def save_dcf_analysis(
    symbol: str,
    result: dict[str, Any],
    *,
    company_name: str = "",
    domain: str = "",
) -> dict[str, Any]:
    """Auto-persist a company's DCF AI forecasts/scenarios with Warsaw timestamp & run history."""
    clean_sym = symbol.strip().upper()
    if not clean_sym:
        raise ValueError("Symbol is required.")
    all_saved = load_saved_dcf_analyses()
    prev = all_saved.get(clean_sym) if isinstance(all_saved.get(clean_sym), dict) else {}
    saved_at, saved_date = _now_warsaw_stamp()
    entry_id = (
        str(result.get("entry_id") or "").strip() or f"dcf_{clean_sym}_{int(time.time() * 1000)}"
    )
    cname = str(
        company_name or result.get("company_name") or prev.get("company_name") or clean_sym
    ).strip()
    dom = resolve_company_domain(
        clean_sym,
        str(domain or result.get("domain") or prev.get("domain") or "").strip(),
        root=app_writable_root(),
    )

    snapshot = {k: v for k, v in result.items() if k != "history"}
    snapshot["entry_id"] = entry_id
    snapshot["symbol"] = clean_sym
    snapshot["company_name"] = cname
    snapshot["domain"] = dom
    snapshot["saved_at"] = saved_at
    snapshot["saved_date"] = saved_date

    prev_hist = [h for h in (prev.get("history") or []) if isinstance(h, dict)]
    if (
        not prev_hist
        and prev
        and (
            isinstance(prev.get("models"), list)
            or isinstance(prev.get("scenarios"), dict)
            or isinstance(prev.get("manual_snapshot"), dict)
        )
    ):
        prev_hist = [{k: v for k, v in prev.items() if k != "history"}]
    new_hist = [dict(snapshot)] + [h for h in prev_hist if h.get("entry_id") != entry_id]
    new_hist = new_hist[:10]

    saved_rec = dict(snapshot)
    saved_rec["history"] = new_hist
    all_saved[clean_sym] = saved_rec
    path = _saved_dcf_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(all_saved, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        px_val = _safe_float(
            (snapshot.get("yahoo_today") or {}).get("current_price")
        ) or _safe_float(
            ((snapshot.get("manual_snapshot") or {}).get("today") or {}).get("current_price")
        )
        upsert_watchlist_company(
            clean_sym,
            company_name=cname,
            domain=dom,
            currency=str(snapshot.get("currency") or "USD"),
            last_price=px_val,
            root=app_writable_root(),
        )
    except Exception:
        pass
    return saved_rec


def save_dcf_manual_snapshot(symbol: str, payload: dict[str, Any]) -> dict[str, Any]:
    """Save user's manual valuation snapshot (operating FCFF or financial equity-only)."""
    clean_sym = symbol.strip().upper()
    if not clean_sym:
        raise ValueError("Symbol is required.")

    if str(payload.get("valuation_approach") or "").strip().lower() == "equity_only":
        entity_type = normalize_entity_type(payload.get("entity_type") or "commercial_bank")
        val_model = normalize_financial_model(
            payload.get("valuation_model"), entity_type=entity_type
        )
        price = round(max(0.01, float(_safe_float(payload.get("current_price")) or 100.0)), 2)
        mcap = round(max(1.0, float(_safe_float(payload.get("market_cap_m")) or price * 100.0)), 1)
        shares = round(float(_safe_float(payload.get("diluted_shares_m")) or (mcap / price)), 3)
        bv0 = round(max(1.0, float(_safe_float(payload.get("book_value_m")) or mcap * 0.72)), 1)
        tbv0 = round(
            max(1.0, float(_safe_float(payload.get("tangible_book_value_m")) or bv0 * 0.85)), 1
        )
        norm_roe = round(
            float(
                _safe_float(payload.get("normalized_roe_pct"))
                if payload.get("normalized_roe_pct") is not None
                else 13.5
            ),
            2,
        )
        ni_ttm = round(
            float(
                _safe_float(payload.get("net_income_ttm_m"))
                if payload.get("net_income_ttm_m") is not None
                else (bv0 * norm_roe / 100.0)
            ),
            1,
        )
        today_fin = {
            "valuation_approach": "equity_only",
            "entity_type": entity_type,
            "valuation_model": val_model,
            "current_price": price,
            "market_cap_m": mcap,
            "diluted_shares_m": shares,
            "book_value_m": bv0,
            "tangible_book_value_m": tbv0,
            "net_income_ttm_m": ni_ttm,
            "normalized_roe_pct": norm_roe,
            "current_capital_ratio_pct": _safe_float(payload.get("current_capital_ratio_pct")),
            "target_capital_ratio_pct": _safe_float(payload.get("target_capital_ratio_pct")),
            "capital_metric_name": str(payload.get("capital_metric_name") or "CET1"),
            "rwa_m": round(max(0.0, float(_safe_float(payload.get("rwa_m")) or 0.0)), 1),
            "excess_capital_m": round(
                float(_safe_float(payload.get("excess_capital_m")) or 0.0), 1
            ),
            "total_payout_ratio_pct": round(
                float(
                    _safe_float(payload.get("total_payout_ratio_pct"))
                    if payload.get("total_payout_ratio_pct") is not None
                    else 55.0
                ),
                1,
            ),
            "dividend_yield_pct": round(
                float(_safe_float(payload.get("dividend_yield_pct")) or 2.5), 2
            ),
            "beta_e": round(
                float(
                    _safe_float(payload.get("beta_e")) or _safe_float(payload.get("beta")) or 1.10
                ),
                2,
            ),
            "rf_pct": round(float(_safe_float(payload.get("rf_pct")) or 4.25), 2),
            "erp_pct": round(float(_safe_float(payload.get("erp_pct")) or US_IMPLIED_ERP), 2),
            "crp_pct": round(float(_safe_float(payload.get("crp_pct")) or 0.0), 2),
        }
        sc_fin = {
            "entity_type": entity_type,
            "valuation_model": val_model,
            "horizon_years": max(
                3, min(15, int(round(float(_safe_float(payload.get("horizon_years")) or 5))))
            ),
            "y1_roe_pct": round(
                float(
                    _safe_float(payload.get("y1_roe_pct"))
                    if payload.get("y1_roe_pct") is not None
                    else norm_roe
                ),
                2,
            ),
            "y2_roe_pct": round(
                float(
                    _safe_float(payload.get("y2_roe_pct"))
                    if payload.get("y2_roe_pct") is not None
                    else norm_roe
                ),
                2,
            ),
            "y3_roe_pct": round(
                float(
                    _safe_float(payload.get("y3_roe_pct"))
                    if payload.get("y3_roe_pct") is not None
                    else norm_roe
                ),
                2,
            ),
            "terminal_roe_pct": round(
                float(
                    _safe_float(payload.get("terminal_roe_pct"))
                    if payload.get("terminal_roe_pct") is not None
                    else norm_roe
                ),
                2,
            ),
            "explicit_payout_ratio_pct": round(
                float(
                    _safe_float(payload.get("explicit_payout_ratio_pct"))
                    if payload.get("explicit_payout_ratio_pct") is not None
                    else today_fin["total_payout_ratio_pct"]
                ),
                1,
            ),
            "terminal_growth_pct": round(
                float(
                    _safe_float(payload.get("terminal_growth_pct"))
                    if payload.get("terminal_growth_pct") is not None
                    else 2.6
                ),
                2,
            ),
            "shortfall_lockout_years": max(
                0,
                min(6, int(round(float(_safe_float(payload.get("shortfall_lockout_years")) or 0)))),
            ),
            "share_dilution_pct": round(
                max(0.0, float(_safe_float(payload.get("share_dilution_pct")) or 0.0)), 1
            ),
        }
        val_fin = compute_financial_equity_model(today_fin, sc_fin)
        prev = load_saved_dcf_analyses().get(clean_sym) or {}
        base_rec: dict[str, Any] = {}
        if isinstance(prev, dict) and isinstance(prev.get("models"), list):
            base_rec = {k: v for k, v in prev.items() if k not in ("history", "entry_id")}
        base_rec["symbol"] = clean_sym
        base_rec["valuation_approach"] = "equity_only"
        base_rec["entity_type"] = entity_type
        base_rec["valuation_model"] = val_model
        base_rec["company_name"] = str(
            payload.get("company_name") or base_rec.get("company_name") or clean_sym
        ).strip()
        base_rec["domain"] = str(payload.get("domain") or base_rec.get("domain") or "").strip()
        base_rec["currency"] = str(
            payload.get("currency") or base_rec.get("currency") or "USD"
        ).upper()
        base_rec["model"] = str(base_rec.get("model") or "manual")
        base_rec["manual_snapshot"] = {
            "valuation_approach": "equity_only",
            "today": today_fin,
            "scenario": sc_fin,
            "valuation": val_fin,
        }
        base_rec["yahoo_today"] = today_fin
        return save_dcf_analysis(
            clean_sym,
            base_rec,
            company_name=base_rec["company_name"],
            domain=base_rec["domain"],
        )

    rev_val = _safe_float(payload.get("revenue_ttm_m"))
    ebit_val = _safe_float(payload.get("ebit_ttm_m"))
    margin_val = _safe_float(payload.get("ebit_margin_ttm_pct"))
    if rev_val is None or rev_val <= 0:
        if ebit_val is not None and margin_val and abs(margin_val) > 0.5:
            rev_val = abs(ebit_val) / (abs(margin_val) / 100.0)
        else:
            rev_val = max(100.0, abs(ebit_val or 500.0) * 5.0)
    if margin_val is None:
        margin_val = (
            ((ebit_val / rev_val) * 100.0) if (ebit_val is not None and rev_val > 0) else 20.0
        )
    if ebit_val is None:
        ebit_val = rev_val * margin_val / 100.0
    stage = normalize_lifecycle_stage(payload.get("lifecycle_stage"))
    eff_raw = _safe_float(payload.get("effective_tax_rate_pct"))
    eff_tax = round(max(0.0, min(55.0, eff_raw if eff_raw is not None else 19.0)), 2)
    marg_raw = _safe_float(payload.get("marginal_tax_rate_pct"))
    marg_tax = round(max(5.0, min(55.0, marg_raw if marg_raw is not None else 25.0)), 1)
    stc = round(max(0.35, min(10.0, float(payload.get("sales_to_capital") or 2.0))), 2)
    today = {
        "lifecycle_stage": stage,
        "current_price": round(max(0.01, float(payload.get("current_price") or 100.0)), 2),
        "market_cap_m": round(max(1.0, float(payload.get("market_cap_m") or 10000.0)), 1),
        "total_debt_m": round(max(0.0, float(payload.get("total_debt_m") or 0.0)), 1),
        "cash_m": round(max(0.0, float(payload.get("cash_m") or 0.0)), 1),
        "revenue_ttm_m": round(rev_val, 1),
        "ebit_margin_ttm_pct": round(margin_val, 2),
        "ebit_ttm_m": round(ebit_val, 1),
        "effective_tax_rate_pct": eff_tax,
        "marginal_tax_rate_pct": marg_tax,
        "nol_carryforward_m": round(max(0.0, float(payload.get("nol_carryforward_m") or 0.0)), 1),
        "beta": round(float(payload.get("beta") or 1.05), 2),
        "rf_pct": round(float(payload.get("rf_pct") or 4.25), 2),
        "erp_pct": round(float(payload.get("erp_pct") or US_IMPLIED_ERP), 2),
        "credit_rating": str(payload.get("credit_rating") or "A"),
        "credit_spread_pct": round(
            float(payload.get("spread_pct") or payload.get("credit_spread_pct") or 1.07), 2
        ),
        "sales_to_capital": stc,
        "reinvestment_rate_pct": round(
            float(payload.get("reinv_pct") or payload.get("reinvestment_rate_pct") or 25.0), 1
        ),
    }
    g1_v = _safe_float(payload.get("y1_g"))
    if g1_v is None:
        g1_v = _safe_float(payload.get("y1_rev_growth_pct")) or _safe_float(
            payload.get("y1_ebit_growth_pct")
        )
    g2_v = _safe_float(payload.get("y2_g"))
    if g2_v is None:
        g2_v = _safe_float(payload.get("y2_rev_growth_pct")) or _safe_float(
            payload.get("y2_ebit_growth_pct")
        )
    g3_v = _safe_float(payload.get("y3_g"))
    if g3_v is None:
        g3_v = _safe_float(payload.get("y3_rev_growth_pct")) or _safe_float(
            payload.get("y3_to_n_ebit_growth_pct")
        )
    t_margin = _safe_float(payload.get("target_ebit_margin_pct"))
    t_roic = _safe_float(payload.get("terminal_roic_pct"))
    fade_b = payload.get("fade_wacc")
    if fade_b is None:
        fade_b = payload.get("fade_beta")
    if fade_b is None:
        fade_b = stage in ("startup", "growth")
    t_beta_v = _safe_float(payload.get("terminal_beta"))
    t_spread_v = _safe_float(payload.get("terminal_spread_pct"))
    t_dw_v = _safe_float(payload.get("terminal_debt_weight_pct"))
    stage_m = LIFECYCLE_STAGES[stage]
    cur_dw = (
        (today["total_debt_m"] / (today["market_cap_m"] + today["total_debt_m"])) * 100.0
        if (today["market_cap_m"] + today["total_debt_m"]) > 0
        else 0.0
    )
    scenario = {
        "horizon_years": max(3, min(15, int(round(float(payload.get("horizon_years") or 6))))),
        "y1_rev_growth_pct": round(g1_v if g1_v is not None else 8.0, 1),
        "y2_rev_growth_pct": round(g2_v if g2_v is not None else 7.0, 1),
        "y3_rev_growth_pct": round(g3_v if g3_v is not None else 5.0, 1),
        "target_ebit_margin_pct": round(t_margin if t_margin is not None else margin_val, 1),
        "sales_to_capital": stc,
        "terminal_growth_pct": round(
            float(payload.get("term_g") or payload.get("terminal_growth_pct") or 2.5), 2
        ),
        "terminal_roic_pct": round(t_roic if t_roic is not None else 12.0, 1),
        "fade_beta": bool(fade_b),
        "fade_wacc": bool(fade_b),
        "terminal_beta": round(
            t_beta_v if t_beta_v is not None else min(today["beta"], float(stage_m["target_beta"])),
            2,
        ),
        "terminal_spread_pct": round(
            t_spread_v
            if t_spread_v is not None
            else min(today["credit_spread_pct"], float(stage_m["target_spread_pct"])),
            2,
        ),
        "terminal_debt_weight_pct": round(
            t_dw_v
            if t_dw_v is not None
            else (
                min(45.0, max(cur_dw, float(stage_m["target_debt_weight_pct"])))
                if fade_b
                else cur_dw
            ),
            1,
        ),
    }
    val = compute_simple_dcf_model(today, scenario)
    prev = load_saved_dcf_analyses().get(clean_sym) or {}
    base_rec: dict[str, Any] = {}
    if isinstance(prev, dict) and isinstance(prev.get("models"), list):
        base_rec = {k: v for k, v in prev.items() if k not in ("history", "entry_id")}
    base_rec["symbol"] = clean_sym
    base_rec["company_name"] = str(
        payload.get("company_name") or base_rec.get("company_name") or clean_sym
    ).strip()
    base_rec["domain"] = str(payload.get("domain") or base_rec.get("domain") or "").strip()
    base_rec["currency"] = str(payload.get("currency") or base_rec.get("currency") or "USD").upper()
    base_rec["model"] = str(base_rec.get("model") or "manual")
    base_rec["manual_snapshot"] = {"today": today, "scenario": scenario, "valuation": val}
    base_rec["yahoo_today"] = today
    return save_dcf_analysis(
        clean_sym,
        base_rec,
        company_name=base_rec["company_name"],
        domain=base_rec["domain"],
    )


def list_saved_dcf_archive() -> list[dict[str, Any]]:
    all_saved = load_saved_dcf_analyses()
    entries: list[dict[str, Any]] = []
    for sym, rec in all_saved.items():
        if not isinstance(rec, dict):
            continue
        hist = rec.get("history")
        if isinstance(hist, list) and hist:
            for item in hist:
                if isinstance(item, dict) and (
                    isinstance(item.get("models"), list)
                    or isinstance(item.get("scenarios"), dict)
                    or isinstance(item.get("manual_snapshot"), dict)
                ):
                    copy = dict(item)
                    copy.setdefault("symbol", sym)
                    copy.setdefault("company_name", rec.get("company_name") or sym)
                    copy.setdefault("domain", rec.get("domain") or "")
                    entries.append(copy)
        elif (
            isinstance(rec.get("models"), list)
            or isinstance(rec.get("scenarios"), dict)
            or isinstance(rec.get("manual_snapshot"), dict)
        ):
            copy = {k: v for k, v in rec.items() if k != "history"}
            copy.setdefault("entry_id", f"dcf_{sym}_latest")
            copy.setdefault("symbol", sym)
            entries.append(copy)
    entries.sort(key=lambda e: str(e.get("saved_at") or ""), reverse=True)
    return entries


def delete_dcf_analysis(symbol: str, entry_id: str | None = None) -> list[dict[str, Any]]:
    clean_sym = symbol.strip().upper()
    if not clean_sym:
        return list_saved_dcf_archive()
    all_saved = load_saved_dcf_analyses()
    rec = all_saved.get(clean_sym)
    if not isinstance(rec, dict):
        return list_saved_dcf_archive()
    eid = (entry_id or "").strip()
    if not eid:
        all_saved.pop(clean_sym, None)
    else:
        hist = [
            h
            for h in (rec.get("history") or [])
            if isinstance(h, dict) and str(h.get("entry_id") or "") != eid
        ]
        if hist:
            newest = dict(hist[0])
            newest["history"] = hist
            all_saved[clean_sym] = newest
        else:
            all_saved.pop(clean_sym, None)
    path = _saved_dcf_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(all_saved, indent=2, ensure_ascii=False), encoding="utf-8")
    return list_saved_dcf_archive()


def build_initial_dcf_catalog(
    positions: pd.DataFrame,
    *,
    is_demo: bool = False,
    preloaded_fundamentals: dict[str, dict[str, Any]] | None = None,
    language: str = "en",
) -> dict[str, Any]:
    """Build initial DCF presets for open portfolio holdings (uses preloaded live fundamentals when available)."""
    pre_map = {str(k).upper(): v for k, v in (preloaded_fundamentals or {}).items()}
    saved_dcf_map = {} if is_demo else load_saved_dcf_analyses()
    items: list[dict[str, Any]] = []
    seen: set[str] = set()

    if positions is not None and not positions.empty:
        price_col = (
            "market_price"
            if "market_price" in positions.columns
            else ("last_price" if "last_price" in positions.columns else "market_value")
        )
        grouped = (
            positions.groupby("symbol", as_index=False)
            .agg(
                currency=("currency", "first"),
                sector=("sector", "first")
                if "sector" in positions.columns
                else ("currency", lambda _: "Unknown"),
                unit_price=(price_col, "last"),
                market_value=("market_value", "sum"),
            )
            .sort_values("market_value", ascending=False)
        )
        for _, row in grouped.iterrows():
            sym = str(row["symbol"]).strip().upper()
            if not sym or sym in seen:
                continue
            seen.add(sym)
            sec = str(row["sector"] or "Unknown")
            cur = str(row["currency"] or "USD").upper()
            px = _safe_float(row["unit_price"]) or 100.0
            is_etf = "etf" in sec.lower()

            if is_demo and sym == "JPM.US":
                demo_fin = build_demo_dual_financial_valuation(
                    symbol=sym,
                    company_name="JPMorgan Chase & Co. (Demo)",
                    currency=cur,
                    current_price=px,
                    diluted_shares_m=2850.0,
                    entity_type="commercial_bank",
                    language=language,
                )
                fin_td = demo_fin["yahoo_today"]
                dcf_in = DcfInputs(
                    symbol=sym,
                    company_name="JPMorgan Chase & Co. (Demo)",
                    currency=cur,
                    country_code="US",
                    sector="Financial Services",
                    current_price=round(px, 2),
                    diluted_shares_m=float(fin_td["diluted_shares_m"]),
                    rf_pct=float(fin_td["rf_pct"]),
                    beta=float(fin_td["beta_e"]),
                    erp_pct=US_IMPLIED_ERP,
                )
                items.append(
                    {
                        "symbol": sym,
                        "domain": "",
                        "industry": "Banks—Diversified",
                        "is_etf": False,
                        "loaded": True,
                        "source": "demo",
                        "valuation_approach": "equity_only",
                        "entity_type": "commercial_bank",
                        "valuation_model": "excess_return",
                        "financial_today": fin_td,
                        "lifecycle_stage": "mature",
                        "nol_carryforward_m": 0.0,
                        "synthetic_rating": "AA",
                        "credit_spread_pct": 0.70,
                        "reinvestment_rate_pct": 38.0,
                        "ebit_ttm_m": 0.0,
                        "market_cap_m": float(fin_td["market_cap_m"]),
                        "warnings": [],
                        "inputs": asdict(dcf_in),
                        "ai_scenarios": demo_fin,
                    }
                )
            elif is_demo and sym in _DEMO_COMPANY_PROFILES:
                prof = _DEMO_COMPANY_PROFILES[sym]
                c_code = str(prof["country_code"])
                c_prof = COUNTRY_RISK_PROFILES[c_code]
                rf = float(c_prof["default_rf_pct"])
                # Scale synthetic demo revenue & balance sheet to match the demo share price cleanly
                base_ev_ratio = max(
                    1.0,
                    (px * float(prof["diluted_shares_m"])) / max(1.0, float(prof["revenue_ttm_m"])),
                )
                # Calibrate revenue so demo intrinsic value sits within realistic +/-25% of demo price
                scale = (px * float(prof["diluted_shares_m"]) / 5.5) / max(
                    1.0, float(prof["revenue_ttm_m"])
                )
                rev_m = round(float(prof["revenue_ttm_m"]) * max(0.05, scale), 2)
                cash_m = round(float(prof["cash_m"]) * max(0.05, scale), 2)
                debt_m = round(float(prof["total_debt_m"]) * max(0.05, scale), 2)
                _ = base_ev_ratio
                dcf_in = DcfInputs(
                    symbol=sym,
                    company_name=str(prof["company_name"]),
                    currency=str(prof["currency"]),
                    country_code=c_code,
                    sector=str(prof["sector"]),
                    current_price=round(px, 2),
                    diluted_shares_m=float(prof["diluted_shares_m"]),
                    revenue_ttm_m=rev_m,
                    ebit_margin_ttm_pct=float(prof["ebit_margin_ttm_pct"]),
                    cash_m=cash_m,
                    total_debt_m=debt_m,
                    y1_rev_growth_pct=float(prof["y1_rev_growth_pct"]),
                    y2_rev_growth_pct=float(prof["y2_rev_growth_pct"]),
                    y1_ebit_margin_pct=float(prof["ebit_margin_ttm_pct"]),
                    y2_ebit_margin_pct=round(float(prof["ebit_margin_ttm_pct"]) + 0.5, 2),
                    horizon_years=int(prof["horizon_years"]),
                    y3_rev_growth_pct=float(prof["y3_rev_growth_pct"]),
                    target_ebit_margin_pct=float(prof["target_ebit_margin_pct"]),
                    sales_to_capital=float(prof["sales_to_capital"]),
                    terminal_growth_pct=round(min(3.0, max(2.0, rf - 1.25)), 2),
                    terminal_roic_pct=12.5,
                    rf_pct=rf,
                    beta=float(prof["beta"]),
                    erp_pct=US_IMPLIED_ERP,
                    crp_pct=float(c_prof["crp_pct"]),
                    pretax_cost_of_debt_pct=round(rf + 0.95, 2),
                    effective_tax_rate_pct=float(prof["effective_tax_rate_pct"]),
                    marginal_tax_rate_pct=sector_peer_tax_rate(str(prof["sector"]), c_code),
                )
                wacc_now = compute_wacc(dcf_in)["wacc_pct"]
                dcf_in.terminal_roic_pct = round(max(wacc_now + 2.0, 11.0), 2)
                ebit_demo_m = round(rev_m * float(prof["ebit_margin_ttm_pct"]) / 100.0, 2)
                mcap_demo_m = round(px * float(prof["diluted_shares_m"]), 2)
                reinv_demo = round(
                    max(
                        10.0,
                        min(
                            55.0,
                            (
                                float(prof["y1_rev_growth_pct"])
                                / max(0.8, float(prof["sales_to_capital"]))
                            )
                            / max(5.0, float(prof["ebit_margin_ttm_pct"]))
                            * 100.0,
                        ),
                    ),
                    1,
                )
                stage_demo = classify_company_lifecycle(
                    ebit_margin_pct=float(prof["ebit_margin_ttm_pct"]),
                    y1_rev_growth_pct=float(prof["y1_rev_growth_pct"]),
                    y2_rev_growth_pct=float(prof["y2_rev_growth_pct"]),
                    eff_tax_pct=float(prof["effective_tax_rate_pct"]),
                    marginal_tax_pct=float(c_prof["marginal_tax_pct"]),
                )
                demo_dual = build_demo_dual_dcf(
                    dcf_in,
                    ebit_ttm_m=ebit_demo_m,
                    market_cap_m=mcap_demo_m,
                    rating="AA",
                    spread_pct=0.70,
                    reinv_rate_pct=reinv_demo,
                    lifecycle_stage=stage_demo,
                    language=language,
                )
                items.append(
                    {
                        "symbol": sym,
                        "domain": "",
                        "is_etf": False,
                        "loaded": True,
                        "source": "demo",
                        "valuation_approach": "corporate_fcff",
                        "entity_type": "non_financial",
                        "lifecycle_stage": stage_demo,
                        "nol_carryforward_m": 0.0,
                        "synthetic_rating": "AA",
                        "credit_spread_pct": 0.70,
                        "reinvestment_rate_pct": reinv_demo,
                        "ebit_ttm_m": ebit_demo_m,
                        "market_cap_m": mcap_demo_m,
                        "warnings": [],
                        "inputs": asdict(dcf_in),
                        "ai_scenarios": demo_dual,
                    }
                )
            elif not is_etf:
                pre = pre_map.get(sym)
                saved_sc = saved_dcf_map.get(sym)
                if isinstance(pre, dict) and isinstance(pre.get("inputs"), dict):
                    pre_in = dict(pre["inputs"])
                    pre_ebit = _safe_float(pre.get("ebit_ttm_m"))
                    if pre_ebit is None:
                        pre_ebit = round(
                            float(pre_in.get("revenue_ttm_m") or 0)
                            * float(pre_in.get("ebit_margin_ttm_pct") or 20)
                            / 100.0,
                            2,
                        )
                    pre_mcap = _safe_float(pre.get("market_cap_m"))
                    if pre_mcap is None:
                        pre_mcap = round(
                            float(pre_in.get("current_price") or 0)
                            * float(pre_in.get("diluted_shares_m") or 0),
                            2,
                        )
                    items.append(
                        {
                            "symbol": sym,
                            "domain": resolve_company_domain(
                                sym, str(pre.get("domain") or ""), root=app_writable_root()
                            ),
                            "industry": str(pre.get("industry") or ""),
                            "is_etf": False,
                            "loaded": True,
                            "source": str(pre.get("source") or "yahoo_live"),
                            "valuation_approach": str(
                                (saved_sc or {}).get("valuation_approach")
                                or pre.get("valuation_approach")
                                or "corporate_fcff"
                            ),
                            "entity_type": str(
                                (saved_sc or {}).get("entity_type")
                                or pre.get("entity_type")
                                or "non_financial"
                            ),
                            "valuation_model": str(
                                (saved_sc or {}).get("valuation_model")
                                or pre.get("valuation_model")
                                or "fcff"
                            ),
                            "financial_today": pre.get("financial_today"),
                            "lifecycle_stage": str(pre.get("lifecycle_stage") or "mature"),
                            "nol_carryforward_m": float(pre.get("nol_carryforward_m") or 0.0),
                            "synthetic_rating": str(pre.get("synthetic_rating") or "A"),
                            "credit_spread_pct": float(pre.get("credit_spread_pct") or 1.07),
                            "reinvestment_rate_pct": float(
                                pre.get("reinvestment_rate_pct") or 25.0
                            ),
                            "ebit_ttm_m": pre_ebit,
                            "market_cap_m": pre_mcap,
                            "warnings": list(pre.get("warnings") or []),
                            "inputs": pre_in,
                            "ai_scenarios": saved_sc,
                        }
                    )
                    continue
                c_code = _infer_country_code({}, sym)
                c_prof = COUNTRY_RISK_PROFILES.get(c_code, COUNTRY_RISK_PROFILES["US"])
                rf = float(c_prof["default_rf_pct"])
                dcf_in = DcfInputs(
                    symbol=sym,
                    company_name=sym,
                    currency=cur,
                    country_code=c_code,
                    sector=sec,
                    current_price=round(px, 2),
                    diluted_shares_m=100.0,
                    revenue_ttm_m=round(max(100.0, px * 25.0), 2),
                    ebit_margin_ttm_pct=20.0,
                    cash_m=round(max(20.0, px * 4.0), 2),
                    total_debt_m=round(max(10.0, px * 3.0), 2),
                    y1_rev_growth_pct=10.0,
                    y2_rev_growth_pct=9.0,
                    y1_ebit_margin_pct=20.0,
                    y2_ebit_margin_pct=20.5,
                    horizon_years=7,
                    y3_rev_growth_pct=8.0,
                    target_ebit_margin_pct=21.5,
                    sales_to_capital=2.2,
                    terminal_growth_pct=round(min(3.0, max(2.0, rf - 1.25)), 2),
                    terminal_roic_pct=12.0,
                    rf_pct=rf,
                    beta=1.10,
                    erp_pct=US_IMPLIED_ERP,
                    crp_pct=float(c_prof["crp_pct"]),
                    pretax_cost_of_debt_pct=round(rf + 1.10, 2),
                    effective_tax_rate_pct=round(float(c_prof["marginal_tax_pct"]) * 0.85, 2),
                    marginal_tax_rate_pct=float(c_prof["marginal_tax_pct"]),
                )
                ebit_fb_m = round(dcf_in.revenue_ttm_m * dcf_in.ebit_margin_ttm_pct / 100.0, 2)
                mcap_fb_m = round(dcf_in.current_price * dcf_in.diluted_shares_m, 2)
                fb_gate = classify_financial_institution(sector=sec, company_name=sym, symbol=sym)
                fb_is_fin = bool(
                    (saved_sc or {}).get("valuation_approach") == "equity_only"
                    or fb_gate["is_financial"]
                )
                items.append(
                    {
                        "symbol": sym,
                        "domain": (
                            ""
                            if is_demo
                            else resolve_company_domain(
                                sym,
                                str((saved_sc or {}).get("domain") or ""),
                                root=app_writable_root(),
                            )
                        ),
                        "is_etf": False,
                        "loaded": bool(is_demo),
                        "source": "demo" if is_demo else "placeholder",
                        "valuation_approach": "equity_only" if fb_is_fin else "corporate_fcff",
                        "entity_type": str(
                            (saved_sc or {}).get("entity_type") or fb_gate["entity_type"]
                        ),
                        "valuation_model": str(
                            (saved_sc or {}).get("valuation_model") or fb_gate["recommended_model"]
                        ),
                        "synthetic_rating": "A",
                        "credit_spread_pct": 1.07,
                        "reinvestment_rate_pct": 25.0,
                        "ebit_ttm_m": ebit_fb_m,
                        "market_cap_m": mcap_fb_m,
                        "warnings": [],
                        "inputs": asdict(dcf_in),
                        "ai_scenarios": build_demo_dual_dcf(
                            dcf_in,
                            ebit_ttm_m=ebit_fb_m,
                            market_cap_m=mcap_fb_m,
                            rating="A",
                            spread_pct=1.07,
                            reinv_rate_pct=25.0,
                            language=language,
                        )
                        if is_demo
                        else saved_sc,
                    }
                )

    # Include any previously analyzed/monitored non-portfolio companies so they persist across restarts
    if not is_demo:
        watchlist = load_company_watchlist(root=app_writable_root())
        extra_syms: list[str] = []
        for s_key in list(saved_dcf_map.keys()) + list(watchlist.keys()):
            su = str(s_key).strip().upper()
            if su and su not in seen and su not in extra_syms:
                extra_syms.append(su)
        for extra_sym in extra_syms:
            seen.add(extra_sym)
            saved_sc = saved_dcf_map.get(extra_sym)
            w_rec = watchlist.get(extra_sym) or {}
            pre = pre_map.get(extra_sym)
            if isinstance(pre, dict) and isinstance(pre.get("inputs"), dict):
                pre_in = dict(pre["inputs"])
                items.append(
                    {
                        "symbol": extra_sym,
                        "domain": resolve_company_domain(
                            extra_sym,
                            str(pre.get("domain") or w_rec.get("domain") or ""),
                            root=app_writable_root(),
                        ),
                        "is_etf": False,
                        "is_custom": True,
                        "loaded": True,
                        "source": str(pre.get("source") or "yahoo_live"),
                        "valuation_approach": str(
                            (saved_sc or {}).get("valuation_approach")
                            or pre.get("valuation_approach")
                            or "corporate_fcff"
                        ),
                        "entity_type": str(
                            (saved_sc or {}).get("entity_type")
                            or pre.get("entity_type")
                            or "non_financial"
                        ),
                        "valuation_model": str(
                            (saved_sc or {}).get("valuation_model")
                            or pre.get("valuation_model")
                            or "fcff"
                        ),
                        "financial_today": pre.get("financial_today"),
                        "synthetic_rating": str(pre.get("synthetic_rating") or "A"),
                        "credit_spread_pct": float(pre.get("credit_spread_pct") or 1.07),
                        "reinvestment_rate_pct": float(pre.get("reinvestment_rate_pct") or 25.0),
                        "ebit_ttm_m": _safe_float(pre.get("ebit_ttm_m")) or 500.0,
                        "market_cap_m": _safe_float(pre.get("market_cap_m")) or 10000.0,
                        "warnings": list(pre.get("warnings") or []),
                        "inputs": pre_in,
                        "ai_scenarios": saved_sc,
                    }
                )
                continue
            td = {}
            if isinstance(saved_sc, dict):
                td = (
                    (saved_sc.get("manual_snapshot") or {}).get("today")
                    or saved_sc.get("consensus_today")
                    or saved_sc.get("yahoo_today")
                    or {}
                )
            px = (
                _safe_float(td.get("current_price"))
                or _safe_float(w_rec.get("last_price"))
                or 100.0
            )
            mcap_s = _safe_float(td.get("market_cap_m")) or round(px * 100.0, 1)
            ebit_s = _safe_float(td.get("ebit_ttm_m")) or round(mcap_s * 0.06, 1)
            ccy_s = str((saved_sc or {}).get("currency") or w_rec.get("currency") or "USD").upper()
            cname_s = str(
                (saved_sc or {}).get("company_name") or w_rec.get("company_name") or extra_sym
            ).strip()
            dom_s = resolve_company_domain(
                extra_sym,
                str((saved_sc or {}).get("domain") or w_rec.get("domain") or ""),
                root=app_writable_root(),
            )
            c_code = _infer_country_code({}, extra_sym)
            c_prof = COUNTRY_RISK_PROFILES.get(c_code, COUNTRY_RISK_PROFILES["US"])
            rf_s = _safe_float(td.get("rf_pct")) or float(c_prof["default_rf_pct"])
            dcf_in = DcfInputs(
                symbol=extra_sym,
                company_name=cname_s,
                currency=ccy_s,
                country_code=c_code,
                sector=str(w_rec.get("sector") or "Unknown"),
                current_price=round(px, 2),
                diluted_shares_m=round(mcap_s / max(0.01, px), 3),
                revenue_ttm_m=round(max(100.0, abs(ebit_s) * 5.0), 2),
                ebit_margin_ttm_pct=20.0,
                cash_m=round(_safe_float(td.get("cash_m")) or 0.0, 1),
                total_debt_m=round(_safe_float(td.get("total_debt_m")) or 0.0, 1),
                rf_pct=rf_s,
                beta=round(_safe_float(td.get("beta")) or 1.05, 2),
                erp_pct=round(_safe_float(td.get("erp_pct")) or US_IMPLIED_ERP, 2),
                effective_tax_rate_pct=round(
                    _safe_float(td.get("effective_tax_rate_pct")) or 19.0, 1
                ),
            )
            extra_gate = classify_financial_institution(
                sector=str(w_rec.get("sector") or ""),
                industry=str(w_rec.get("industry") or ""),
                company_name=cname_s,
                symbol=extra_sym,
            )
            extra_is_fin = bool(
                (saved_sc or {}).get("valuation_approach") == "equity_only"
                or extra_gate["is_financial"]
            )
            items.append(
                {
                    "symbol": extra_sym,
                    "domain": dom_s,
                    "industry": str(w_rec.get("industry") or ""),
                    "is_etf": False,
                    "is_custom": True,
                    "loaded": bool(td),
                    "source": "saved",
                    "valuation_approach": "equity_only" if extra_is_fin else "corporate_fcff",
                    "entity_type": str(
                        (saved_sc or {}).get("entity_type") or extra_gate["entity_type"]
                    ),
                    "valuation_model": str(
                        (saved_sc or {}).get("valuation_model") or extra_gate["recommended_model"]
                    ),
                    "financial_today": td if extra_is_fin and td else None,
                    "synthetic_rating": str(td.get("credit_rating") or "A"),
                    "credit_spread_pct": float(_safe_float(td.get("credit_spread_pct")) or 1.07),
                    "reinvestment_rate_pct": float(
                        _safe_float(td.get("reinvestment_rate_pct")) or 25.0
                    ),
                    "ebit_ttm_m": ebit_s,
                    "market_cap_m": mcap_s,
                    "warnings": [],
                    "inputs": asdict(dcf_in),
                    "ai_scenarios": saved_sc,
                }
            )

    if not items:
        fallback = DcfInputs(symbol="AAPL.US", company_name="Apple Inc. (Template)")
        ebit_tpl_m = round(fallback.revenue_ttm_m * fallback.ebit_margin_ttm_pct / 100.0, 2)
        mcap_tpl_m = round(fallback.current_price * fallback.diluted_shares_m, 2)
        items.append(
            {
                "symbol": "AAPL.US",
                "is_etf": False,
                "loaded": False,
                "source": "template",
                "synthetic_rating": "AA",
                "credit_spread_pct": 0.70,
                "reinvestment_rate_pct": 22.0,
                "ebit_ttm_m": ebit_tpl_m,
                "market_cap_m": mcap_tpl_m,
                "warnings": [],
                "inputs": asdict(fallback),
                "ai_scenarios": build_demo_dual_dcf(
                    fallback,
                    ebit_ttm_m=ebit_tpl_m,
                    market_cap_m=mcap_tpl_m,
                    rating="AA",
                    spread_pct=0.70,
                    reinv_rate_pct=22.0,
                    language=language,
                )
                if is_demo
                else saved_dcf_map.get("AAPL.US"),
            }
        )

    if is_demo:
        saved_archive = [
            dict(it["ai_scenarios"])
            for it in items
            if isinstance(it.get("ai_scenarios"), dict) and it["ai_scenarios"].get("saved_at")
        ][:3]
    else:
        saved_archive = list_saved_dcf_archive()

    return {
        "default_symbol": items[0]["symbol"],
        "us_implied_erp": US_IMPLIED_ERP,
        "countries": COUNTRY_RISK_PROFILES,
        "lifecycle_stages": LIFECYCLE_STAGES,
        "financial_entity_types": FINANCIAL_ENTITY_TYPES,
        "financial_models": FINANCIAL_VALUATION_MODELS,
        "rating_spreads": [
            {"rating": r, "spread_pct": sp, "min_coverage": cov}
            for cov, r, sp in SYNTHETIC_RATING_TABLE
        ],
        "items": items,
        "saved_archive": saved_archive,
    }


# ---------------------------------------------------------------------------
# BYOK Gemini AI Scenario Architect (Bear / Base / Bull for Years 3..N)
# ---------------------------------------------------------------------------

_SCENARIO_ITEM_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "label": {"type": "STRING"},
        "y3_rev_growth_pct": {"type": "NUMBER"},
        "target_ebit_margin_pct": {"type": "NUMBER"},
        "sales_to_capital": {"type": "NUMBER"},
        "terminal_growth_pct": {"type": "NUMBER"},
        "terminal_roic_pct": {"type": "NUMBER"},
        "thesis": {"type": "STRING"},
        "key_drivers": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": [
        "label",
        "y3_rev_growth_pct",
        "target_ebit_margin_pct",
        "sales_to_capital",
        "terminal_growth_pct",
        "terminal_roic_pct",
        "thesis",
        "key_drivers",
    ],
}

_DCF_AI_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "y1_rev_growth_pct": {"type": "NUMBER"},
        "y2_rev_growth_pct": {"type": "NUMBER"},
        "y1_ebit_margin_pct": {"type": "NUMBER"},
        "y2_ebit_margin_pct": {"type": "NUMBER"},
        "recommended_horizon_years": {"type": "INTEGER"},
        "horizon_rationale": {"type": "STRING"},
        "methodology_notes": {"type": "STRING"},
        "scenarios": {
            "type": "OBJECT",
            "properties": {
                "bear": _SCENARIO_ITEM_SCHEMA,
                "base": _SCENARIO_ITEM_SCHEMA,
                "bull": _SCENARIO_ITEM_SCHEMA,
            },
            "required": ["bear", "base", "bull"],
        },
    },
    "required": [
        "recommended_horizon_years",
        "horizon_rationale",
        "methodology_notes",
        "scenarios",
    ],
}


def generate_dcf_ai_scenarios(
    dcf_inputs: dict[str, Any],
    *,
    radar_item: dict[str, Any] | None = None,
    language: str = "en",
    api_key: str | None = None,
    model: str | None = None,
    provider: str | None = None,
    timeout: int = 240,
    retry_delays: tuple[float, ...] = (2.0,),
) -> dict[str, Any]:
    """Generate grounded Bear/Base/Bull Years 3..N DCF scenarios via Antigravity CLI or Gemini API."""
    active_provider = resolve_provider(provider) if (provider or not api_key) else "gemini_api"
    is_pl = str(language).lower().startswith("pl")
    lang_code = "pl" if is_pl else "en"

    lang_rule = (
        "Write 100% of every text field (label, thesis, key_drivers, horizon_rationale, methodology_notes) "
        "in crisp, natural Polish (Polski)."
        if is_pl
        else "Write 100% of every text field in crisp, institutional English."
    )

    system_prompt = (
        "You are an independent institutional equity valuation analyst specializing in fundamental corporate finance. "
        "The user already supplies Year 1 and Year 2 explicit forecasts (e.g. analyst consensus) and current "
        "financials. Your job is to propose realistic, differentiated Bear, Base, and Bull scenarios for Years 3..N "
        "fade growth, steady-state EBIT margin, Sales-to-Capital reinvestment ratio, terminal growth (strictly <= Rf), "
        "terminal ROIC, and recommended explicit horizon (5, 7, or 10 years) with clear fundamental justification. "
        "Never fabricate recent quarterly numbers that are not provided in the input JSON. "
        f"{lang_rule}"
    )

    payload: dict[str, Any] = {
        "company": {
            "symbol": dcf_inputs.get("symbol"),
            "name": dcf_inputs.get("company_name"),
            "sector": dcf_inputs.get("sector"),
            "country": dcf_inputs.get("country_code"),
            "currency": dcf_inputs.get("currency"),
            "revenue_ttm_m": dcf_inputs.get("revenue_ttm_m"),
            "ebit_margin_ttm_pct": dcf_inputs.get("ebit_margin_ttm_pct"),
            "cash_m": dcf_inputs.get("cash_m"),
            "total_debt_m": dcf_inputs.get("total_debt_m"),
            "rf_pct": dcf_inputs.get("rf_pct"),
            "beta": dcf_inputs.get("beta"),
            "user_y1_rev_growth_pct": dcf_inputs.get("y1_rev_growth_pct"),
            "user_y2_rev_growth_pct": dcf_inputs.get("y2_rev_growth_pct"),
            "user_y1_ebit_margin_pct": dcf_inputs.get("y1_ebit_margin_pct"),
            "user_y2_ebit_margin_pct": dcf_inputs.get("y2_ebit_margin_pct"),
            "current_sales_to_capital": dcf_inputs.get("sales_to_capital"),
        }
    }
    if radar_item:
        payload["market_radar"] = {
            "consensus": radar_item.get("consensus"),
            "target_mean": radar_item.get("target_mean"),
            "eps_rev_up_30d": radar_item.get("eps_rev_up_30d"),
            "eps_rev_down_30d": radar_item.get("eps_rev_down_30d"),
            "eps_trend_change_90d_pct": radar_item.get("eps_trend_change_90d_pct"),
            "recent_news": (radar_item.get("recent_news") or [])[:3],
        }

    user_prompt = (
        "Return a strict JSON object with Bear, Base, and Bull scenarios for Years 3..N.\n"
        "Constraints:\n"
        "- recommended_horizon_years must be 5 (mature), 7 (compounder), or 10 (high-growth).\n"
        "- terminal_growth_pct MUST be <= rf_pct (typically 2.0% to 3.5%).\n"
        "- Bear < Base < Bull for y3_rev_growth_pct and target_ebit_margin_pct.\n"
        "- Each scenario must have a 1-2 sentence thesis and 2 concise bullet key_drivers.\n\n"
        f"INPUT_JSON:\n{json.dumps(payload, ensure_ascii=False, separators=(',', ':'))}"
    )

    if active_provider == "agy":
        agy_model = resolve_agy_model(model)
        full_prompt = (
            f"{system_prompt}\n\n"
            "Use ONLY search_web (at most 2 quick, targeted searches) for public official company reports "
            "(10-K/10-Q/IR guidance) and public Wall Street consensus estimates to return realistic "
            "y1_rev_growth_pct, y2_rev_growth_pct, y1_ebit_margin_pct, and y2_ebit_margin_pct alongside "
            "Bear/Base/Bull Years 3..N scenarios. NEVER use browser tools, read_url_content, subagents, "
            "or local file tools — immediately return strictly the requested JSON schema.\n\n"
            f"{user_prompt}"
        )
        agy_res = run_agy_prompt(
            full_prompt,
            model=agy_model,
            json_schema=_DCF_AI_SCHEMA,
            timeout=timeout,
        )
        parsed = (
            agy_res["structured_output"]
            if isinstance(agy_res.get("structured_output"), dict)
            else _parse_json_object(agy_res["text"])
        )
        used_model = f"agy:{agy_res['model']}"
    else:
        resolved_key, _src = resolve_api_key(api_key)
        if not resolved_key:
            raise RuntimeError(
                "No Google AI Studio API key configured. Open Portfolio AI Insights → API Keys or switch Engine to Antigravity CLI."
            )
        resolved_model = resolve_model(model)
        raw_text, used_model = _call_gemini(
            api_key=resolved_key,
            model=resolved_model,
            system_instruction=system_prompt,
            contents=[{"role": "user", "parts": [{"text": user_prompt}]}],
            response_schema=_DCF_AI_SCHEMA,
            temperature=0.35,
            timeout=timeout,
            retry_delays=retry_delays,
        )
        parsed = _parse_json_object(raw_text)
    rf_cap = float(dcf_inputs.get("rf_pct") or 4.25)
    raw_h = int(parsed.get("recommended_horizon_years") or 7)
    horizon = 5 if raw_h <= 5 else (10 if raw_h >= 9 else 7)

    clean_scenarios: dict[str, dict[str, Any]] = {}
    raw_sc = parsed.get("scenarios") if isinstance(parsed.get("scenarios"), dict) else {}
    for key in ("bear", "base", "bull"):
        item = raw_sc.get(key) if isinstance(raw_sc.get(key), dict) else {}
        clean_scenarios[key] = {
            "label": str(item.get("label") or key.title()),
            "y3_rev_growth_pct": round(
                max(-15.0, min(55.0, float(item.get("y3_rev_growth_pct") or 8.0))), 2
            ),
            "target_ebit_margin_pct": round(
                max(1.0, min(75.0, float(item.get("target_ebit_margin_pct") or 20.0))), 2
            ),
            "sales_to_capital": round(
                max(0.4, min(8.0, float(item.get("sales_to_capital") or 2.0))), 2
            ),
            "terminal_growth_pct": round(
                max(0.5, min(rf_cap, float(item.get("terminal_growth_pct") or 2.5))), 2
            ),
            "terminal_roic_pct": round(
                max(5.0, min(40.0, float(item.get("terminal_roic_pct") or 12.0))), 2
            ),
            "thesis": str(item.get("thesis") or ""),
            "key_drivers": [str(x) for x in (item.get("key_drivers") or [])[:4]],
        }

    saved_at, saved_date = _now_warsaw_stamp()
    out_dict: dict[str, Any] = {
        "model": used_model,
        "language": lang_code,
        "saved_at": saved_at,
        "saved_date": saved_date,
        "recommended_horizon_years": horizon,
        "horizon_rationale": str(parsed.get("horizon_rationale") or ""),
        "methodology_notes": str(parsed.get("methodology_notes") or ""),
        "scenarios": clean_scenarios,
    }
    for fk, lo, hi in (
        ("y1_rev_growth_pct", -30.0, 90.0),
        ("y2_rev_growth_pct", -30.0, 75.0),
        ("y1_ebit_margin_pct", -30.0, 75.0),
        ("y2_ebit_margin_pct", -30.0, 75.0),
    ):
        fv = _safe_float(parsed.get(fk))
        if fv is not None:
            out_dict[fk] = round(max(lo, min(hi, fv)), 2)
    return out_dict


# ---------------------------------------------------------------------------
# Lifecycle-Aware Dual-Model DCF Engine
# ---------------------------------------------------------------------------

LIFECYCLE_STAGES: dict[str, dict[str, Any]] = {
    "startup": {
        "id": "startup",
        "en": "Startup",
        "pl": "Startup",
        "desc_en": "Pre-profit / negative EBIT with NOL shield and maturing WACC.",
        "desc_pl": "Wczesny wzrost z tarczą NOL i dojrzewającym WACC.",
        "default_horizon": 10,
        "margin_conv_ratio": 0.75,
        "fade_beta": True,
        "target_beta": 1.10,
        "target_spread_pct": 1.21,
        "target_debt_weight_pct": 15.0,
        "roic_spread_pct": 1.5,
    },
    "growth": {
        "id": "growth",
        "en": "Growth",
        "pl": "Growth",
        "desc_en": "Scaling profitability with tax convergence and gradual WACC maturation.",
        "desc_pl": "Faza wzrostu ze zbieżnością podatku i dojrzewaniem WACC.",
        "default_horizon": 8,
        "margin_conv_ratio": 0.65,
        "fade_beta": True,
        "target_beta": 1.05,
        "target_spread_pct": 0.92,
        "target_debt_weight_pct": 12.0,
        "roic_spread_pct": 3.0,
    },
    "mature": {
        "id": "mature",
        "en": "Mature",
        "pl": "Mature",
        "desc_en": "Stable margins, statutory tax convergence, and steady capital structure.",
        "desc_pl": "Stabilne marże, ustawowy podatek i dojrzała struktura kapitału.",
        "default_horizon": 6,
        "margin_conv_ratio": 0.50,
        "fade_beta": False,
        "target_beta": 1.00,
        "target_spread_pct": 0.92,
        "target_debt_weight_pct": 0.0,
        "roic_spread_pct": 2.5,
    },
    "decline": {
        "id": "decline",
        "en": "Decline",
        "pl": "Decline",
        "desc_en": "Short horizon, margin pressure, and zero excess terminal ROIC.",
        "desc_pl": "Krótki horyzont, presja marż i brak nadwyżki ROIC.",
        "default_horizon": 4,
        "margin_conv_ratio": 0.50,
        "fade_beta": False,
        "target_beta": 1.00,
        "target_spread_pct": 1.47,
        "target_debt_weight_pct": 0.0,
        "roic_spread_pct": 0.0,
    },
}


def normalize_lifecycle_stage(raw: Any) -> str:
    val = str(raw or "").strip().lower()
    if val in LIFECYCLE_STAGES:
        return val
    if any(k in val for k in ("start", "young", "early", "pre-profit", "ipo")):
        return "startup"
    if any(k in val for k in ("grow", "scale", "wzrost")):
        return "growth"
    if any(k in val for k in ("declin", "shrink", "schył", "distress", "restruct")):
        return "decline"
    return "mature"


def classify_company_lifecycle(
    *,
    ebit_margin_pct: float,
    y1_rev_growth_pct: float,
    y2_rev_growth_pct: float = 0.0,
    eff_tax_pct: float = 20.0,
    marginal_tax_pct: float = 25.0,
    nol_m: float = 0.0,
) -> str:
    """Auto-classify a public operating company into 4 DCF lifecycle profiles."""
    if ebit_margin_pct <= 0.0 or (ebit_margin_pct < 6.0 and y1_rev_growth_pct >= 18.0):
        return "startup"
    if y1_rev_growth_pct < 1.5 and y2_rev_growth_pct < 2.0:
        return "decline"
    if (
        y1_rev_growth_pct >= 12.0
        or (y1_rev_growth_pct >= 9.0 and eff_tax_pct < marginal_tax_pct * 0.55)
        or nol_m > 0.0
    ):
        return "growth"
    return "mature"


def _tax_hold_years(stage: str, horizon_years: int) -> int:
    if stage in ("startup", "growth"):
        if horizon_years <= 4:
            return 1
        if horizon_years <= 6:
            return 2
        if horizon_years <= 9:
            return 3
        return min(horizon_years - 2, 4)
    return 1


_RATING_TO_SPREAD: dict[str, float] = {r: sp for _cov, r, sp in SYNTHETIC_RATING_TABLE}


def _spread_for_rating(rating: str, fallback: float = 1.07) -> tuple[str, float]:
    clean = str(rating or "").strip().upper()
    if clean in _RATING_TO_SPREAD:
        return clean, _RATING_TO_SPREAD[clean]
    for k, v in _RATING_TO_SPREAD.items():
        if clean.startswith(k):
            return k, v
    return "A", fallback


def compute_simple_dcf_model(
    today: dict[str, Any],
    scenario: dict[str, Any],
    *,
    wacc_override_pct: float | None = None,
    term_g_override_pct: float | None = None,
) -> dict[str, Any]:
    """Lifecycle-aware corporate FCFF DCF engine.

    Handles all 4 lifecycle stages (Startup/Pre-Profit, High Growth, Mature, Decline):
    - Revenue -> EBIT Margin convergence (works seamlessly even when current EBIT < 0)
    - NOL carryforward loss shield + linear tax convergence (effective tax -> statutory marginal tax)
    - Marginal statutory tax rate strictly applied to after-tax Cost of Debt and Terminal Year
    - Growth-tied Reinvestment (dRevenue / Sales-to-Capital) + Value-Driver TV (g / Terminal ROIC)
    - Optional Beta/WACC maturation glidepath for high-beta Startup & Growth companies
    """
    stage = normalize_lifecycle_stage(
        scenario.get("lifecycle_stage") or today.get("lifecycle_stage")
    )
    stage_meta = LIFECYCLE_STAGES[stage]

    price = max(0.01, float(today.get("current_price") or 100.0))
    mcap = max(0.01, float(today.get("market_cap_m") or (price * 100.0)))
    shares = mcap / price
    debt = max(0.0, float(today.get("total_debt_m") or 0.0))
    cash = max(0.0, float(today.get("cash_m") or 0.0))

    rev0_raw = _safe_float(today.get("revenue_ttm_m"))
    m0_raw = _safe_float(today.get("ebit_margin_ttm_pct"))
    ebit0_raw = _safe_float(today.get("ebit_ttm_m"))
    if rev0_raw is not None and rev0_raw > 0:
        rev0 = float(rev0_raw)
        if m0_raw is not None:
            m0 = max(-0.80, min(0.80, float(m0_raw) / 100.0))
        elif ebit0_raw is not None:
            m0 = max(-0.80, min(0.80, float(ebit0_raw) / rev0))
        else:
            m0 = 0.20
    else:
        ebit_fb = float(ebit0_raw if ebit0_raw is not None else 100.0)
        m0 = (
            max(-0.80, min(0.80, float(m0_raw) / 100.0))
            if (m0_raw is not None and abs(float(m0_raw)) > 0.2)
            else (0.20 if ebit_fb >= 0 else -0.15)
        )
        rev0 = max(10.0, abs(ebit_fb) / max(0.05, abs(m0)))

    t_eff_raw = _safe_float(today.get("effective_tax_rate_pct"))
    t_eff = max(0.0, min(0.60, float(t_eff_raw if t_eff_raw is not None else 19.0) / 100.0))
    t_marg_raw = _safe_float(today.get("marginal_tax_rate_pct"))
    t_debt_shield = (
        max(0.05, min(0.60, float(t_marg_raw) / 100.0))
        if t_marg_raw is not None
        else max(t_eff, 0.21)
    )
    t_term_raw = _safe_float(scenario.get("terminal_tax_rate_pct"))
    if t_term_raw is None:
        t_term_raw = _safe_float(today.get("target_tax_rate_pct"))
    t_term = (
        max(0.05, min(0.60, float(t_term_raw) / 100.0)) if t_term_raw is not None else t_debt_shield
    )
    t_marg = t_debt_shield
    nol_rem = max(0.0, float(_safe_float(today.get("nol_carryforward_m")) or 0.0))

    beta = max(0.25, float(_safe_float(today.get("beta")) or 1.05))
    rf_raw = _safe_float(today.get("rf_pct"))
    rf = float(rf_raw if rf_raw is not None else 4.25) / 100.0
    erp_raw = _safe_float(today.get("erp_pct"))
    erp = float(erp_raw if erp_raw is not None else US_IMPLIED_ERP) / 100.0
    spread_raw = _safe_float(today.get("credit_spread_pct"))
    spread = max(0.0, float(spread_raw if spread_raw is not None else 1.07)) / 100.0

    # WACC uses marginal statutory tax rate for after-tax debt shield
    ke_0 = rf + beta * erp
    kd_pre = rf + spread
    kd_after = kd_pre * (1.0 - t_marg)
    tot = mcap + debt
    w_e = mcap / tot if tot > 0 else 1.0
    w_d = debt / tot if tot > 0 else 0.0
    wacc_0_base = max(0.03, w_e * ke_0 + w_d * kd_after)

    fade_wacc = (
        bool(scenario["fade_wacc"])
        if scenario.get("fade_wacc") is not None
        else (
            bool(scenario["fade_beta"])
            if scenario.get("fade_beta") is not None
            else bool(stage_meta["fade_beta"])
        )
    )
    if fade_wacc:
        term_beta_cfg = _safe_float(scenario.get("terminal_beta"))
        if term_beta_cfg is not None:
            beta_term = max(0.50, min(2.00, float(term_beta_cfg)))
        else:
            beta_term = min(beta, float(stage_meta["target_beta"]))

        term_sp_cfg = _safe_float(scenario.get("terminal_spread_pct"))
        if term_sp_cfg is not None:
            spread_term = max(0.0, min(0.15, float(term_sp_cfg) / 100.0))
        else:
            spread_term = min(spread, float(stage_meta["target_spread_pct"]) / 100.0)

        term_dw_cfg = _safe_float(scenario.get("terminal_debt_weight_pct"))
        if term_dw_cfg is not None:
            w_d_term = max(0.0, min(0.60, float(term_dw_cfg) / 100.0))
        else:
            w_d_term = min(0.45, max(w_d, float(stage_meta["target_debt_weight_pct"]) / 100.0))
    else:
        beta_term = beta
        spread_term = spread
        w_d_term = w_d

    w_e_term = 1.0 - w_d_term
    ke_term = rf + beta_term * erp
    kd_pre_term = rf + spread_term
    kd_after_term = kd_pre_term * (1.0 - t_marg)
    wacc_term_base = max(0.03, w_e_term * ke_term + w_d_term * kd_after_term)

    if wacc_override_pct is not None:
        w_ov = max(0.03, float(wacc_override_pct) / 100.0)
        delta_w = w_ov - wacc_0_base
        wacc_0 = w_ov
        wacc_term = max(0.03, wacc_term_base + delta_w)
    else:
        delta_w = 0.0
        wacc_0 = wacc_0_base
        wacc_term = wacc_term_base

    n = max(
        3,
        min(15, int(round(float(scenario.get("horizon_years") or stage_meta["default_horizon"])))),
    )
    g1_raw = _safe_float(scenario.get("y1_rev_growth_pct"))
    if g1_raw is None:
        g1_raw = _safe_float(scenario.get("y1_ebit_growth_pct"))
    g2_raw = _safe_float(scenario.get("y2_rev_growth_pct"))
    if g2_raw is None:
        g2_raw = _safe_float(scenario.get("y2_ebit_growth_pct"))
    g3_raw = _safe_float(scenario.get("y3_rev_growth_pct"))
    if g3_raw is None:
        g3_raw = _safe_float(scenario.get("y3_to_n_ebit_growth_pct"))
    g1 = (g1_raw if g1_raw is not None else 8.0) / 100.0
    g2 = (g2_raw if g2_raw is not None else 7.0) / 100.0
    g3 = (g3_raw if g3_raw is not None else 5.0) / 100.0

    m_tgt_raw = _safe_float(scenario.get("target_ebit_margin_pct"))
    if m_tgt_raw is not None:
        m_target = max(-0.20, min(0.75, float(m_tgt_raw) / 100.0))
    else:
        m_target = max(0.08, m0) if stage == "startup" else m0

    stc_raw = _safe_float(scenario.get("sales_to_capital"))
    if stc_raw is None:
        stc_raw = _safe_float(today.get("sales_to_capital"))
    sales_to_cap = max(0.35, min(10.0, float(stc_raw if stc_raw is not None else 2.2)))

    raw_g_term = (
        float(term_g_override_pct)
        if term_g_override_pct is not None
        else float(
            scenario.get("terminal_growth_pct")
            if scenario.get("terminal_growth_pct") is not None
            else (1.0 if stage == "decline" else 2.5)
        )
    )
    g_term = max(-0.02, min(raw_g_term / 100.0, rf, wacc_term - 0.005))

    roic_raw = _safe_float(scenario.get("terminal_roic_pct"))
    if roic_raw is not None:
        roic_term = max(0.02, min(0.60, float(roic_raw) / 100.0))
    else:
        roic_term = max(
            wacc_term + float(stage_meta["roic_spread_pct"]) / 100.0, max(0.04, g_term + 0.02)
        )

    hold_y = _tax_hold_years(stage, n)
    conv_yr = max(2, min(n, int(round(n * float(stage_meta["margin_conv_ratio"])))))
    half_y = max(1, n // 2)

    rev_cur = rev0
    cum_df = 1.0
    pv_explicit = 0.0
    schedule: list[dict[str, float | int]] = []

    for yr in range(1, n + 1):
        if yr == 1:
            g_t = g1
        elif yr == 2:
            g_t = g2
        elif yr == 3:
            g_t = g3
        else:
            frac_g = (yr - 3) / max(1, (n + 1) - 3)
            g_t = g3 + frac_g * (g_term - g3)

        prev_rev = rev_cur
        rev_cur = max(1.0, rev_cur * (1.0 + g_t))
        d_rev = rev_cur - prev_rev

        if yr <= conv_yr:
            m_t = m0 + (yr / conv_yr) * (m_target - m0)
        else:
            m_t = m_target
        ebit_t = rev_cur * m_t

        # Linear tax convergence from current effective tax -> target peer/steady-state tax rate
        if yr <= hold_y:
            base_tax_t = t_eff
        else:
            frac_t = (yr - hold_y) / max(1, n - hold_y)
            base_tax_t = t_eff + frac_t * (t_term - t_eff)

        # NOL carryforward loss shield
        if ebit_t <= 0:
            nol_rem += abs(ebit_t)
            tax_amt = 0.0
            applied_tax_pct = 0.0
        else:
            shield = min(ebit_t, nol_rem)
            nol_rem -= shield
            taxable = ebit_t - shield
            tax_amt = taxable * base_tax_t
            applied_tax_pct = (tax_amt / ebit_t) * 100.0

        nopat_t = ebit_t - tax_amt
        reinv_t = max(0.0, d_rev) / sales_to_cap
        fcff_t = nopat_t - reinv_t

        # Compounded year-by-year WACC (maturing Beta, Credit Spread, and D/(E+D) weight)
        if yr <= half_y or not fade_wacc:
            wacc_t = wacc_0
        else:
            frac_w = (yr - half_y) / max(1, n - half_y)
            beta_t = beta + frac_w * (beta_term - beta)
            spread_t = spread + frac_w * (spread_term - spread)
            w_d_t = w_d + frac_w * (w_d_term - w_d)
            ke_t = rf + beta_t * erp
            kd_after_t = (rf + spread_t) * (1.0 - t_marg)
            wacc_t = max(0.03, (1.0 - w_d_t) * ke_t + w_d_t * kd_after_t + delta_w)
        cum_df = cum_df / (1.0 + wacc_t)
        pv_t = fcff_t * cum_df
        pv_explicit += pv_t

        schedule.append(
            {
                "year": yr,
                "rev_m": round(rev_cur, 1),
                "growth_pct": round(g_t * 100.0, 1),
                "ebit_margin_pct": round(m_t * 100.0, 1),
                "ebit_m": round(ebit_t, 1),
                "tax_rate_pct": round(applied_tax_pct, 1),
                "tax_m": round(tax_amt, 1),
                "nopat_m": round(nopat_t, 1),
                "reinv_m": round(reinv_t, 1),
                "fcff_m": round(fcff_t, 1),
                "wacc_pct": round(wacc_t * 100.0, 2),
                "discount_factor": round(cum_df, 4),
                "pv_m": round(pv_t, 1),
                "nol_end_m": round(nol_rem, 1),
            }
        )

    # Terminal Year (N+1): peer/steady-state target tax & Value-Driver g/ROIC reinvestment
    rev_term = rev_cur * (1.0 + g_term)
    ebit_term = rev_term * m_target
    tax_term = max(0.0, ebit_term) * t_term
    nopat_term = ebit_term - tax_term
    term_reinv_rate = max(0.0, min(0.90, max(0.0, g_term) / max(0.02, roic_term)))
    reinv_term = max(0.0, nopat_term) * term_reinv_rate
    fcff_term = nopat_term - reinv_term
    tv = fcff_term / max(0.005, wacc_term - g_term)
    pv_tv = tv * cum_df

    ev = pv_explicit + pv_tv
    equity_val = max(0.0, ev + cash - debt)
    iv = equity_val / max(0.0001, shares)
    upside = ((iv / price) - 1.0) * 100.0 if price > 0 else 0.0

    return {
        "lifecycle_stage": stage,
        "wacc_pct": round(wacc_0 * 100.0, 2),
        "wacc_terminal_pct": round(wacc_term * 100.0, 2),
        "ke_pct": round(ke_0 * 100.0, 2),
        "ke_terminal_pct": round(ke_term * 100.0, 2),
        "kd_pretax_pct": round(kd_pre * 100.0, 2),
        "kd_pretax_terminal_pct": round(kd_pre_term * 100.0, 2),
        "kd_aftertax_pct": round(kd_after * 100.0, 2),
        "kd_aftertax_terminal_pct": round(kd_after_term * 100.0, 2),
        "debt_weight_pct": round(w_d * 100.0, 1),
        "debt_weight_terminal_pct": round(w_d_term * 100.0, 1),
        "beta_terminal": round(beta_term, 2),
        "spread_terminal_pct": round(spread_term * 100.0, 2),
        "terminal_tax_rate_pct": round(t_term * 100.0, 1),
        "terminal_reinv_rate_pct": round(term_reinv_rate * 100.0, 1),
        "pv_explicit_m": round(pv_explicit, 2),
        "pv_tv_m": round(pv_tv, 2),
        "ev_m": round(ev, 2),
        "equity_value_m": round(equity_val, 2),
        "intrinsic_value": round(iv, 2),
        "upside_pct": round(upside, 1),
        "schedule": schedule,
        "terminal_row": {
            "rev_m": round(rev_term, 1),
            "growth_pct": round(g_term * 100.0, 2),
            "ebit_margin_pct": round(m_target * 100.0, 1),
            "ebit_m": round(ebit_term, 1),
            "tax_rate_pct": round(t_term * 100.0, 1),
            "tax_m": round(tax_term, 1),
            "nopat_m": round(nopat_term, 1),
            "reinv_m": round(reinv_term, 1),
            "fcff_m": round(fcff_term, 1),
            "tv_m": round(tv, 1),
            "wacc_pct": round(wacc_term * 100.0, 2),
            "discount_factor": round(cum_df, 4),
            "pv_m": round(pv_tv, 1),
        },
    }


def compute_simple_sensitivity_3x3(
    today: dict[str, Any], scenario: dict[str, Any]
) -> dict[str, Any]:
    """Build a compact 3x3 sensitivity table (WACC +/- 1.0% vs Terminal g +/- 0.5%)."""
    base = compute_simple_dcf_model(today, scenario)
    base_w = float(base["wacc_pct"])
    base_g = min(
        float(scenario.get("terminal_growth_pct") or 2.5), float(base["wacc_terminal_pct"]) - 0.5
    )
    w_vals = [round(max(3.5, base_w - 1.0), 2), round(base_w, 2), round(base_w + 1.0, 2)]
    g_vals = [round(max(0.0, base_g - 0.5), 2), round(base_g, 2), round(base_g + 0.5, 2)]
    matrix: list[list[dict[str, float]]] = []
    for wv in w_vals:
        row: list[dict[str, float]] = []
        for gv in g_vals:
            val = compute_simple_dcf_model(
                today,
                scenario,
                wacc_override_pct=wv,
                term_g_override_pct=min(gv, wv - 0.5),
            )
            row.append({"iv": val["intrinsic_value"], "upside_pct": val["upside_pct"]})
        matrix.append(row)
    return {"wacc_values": w_vals, "g_values": g_vals, "matrix": matrix}


_TODAY_COMPARE_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "field": "lifecycle_stage",
        "en": "Lifecycle Stage",
        "pl": "Faza rozwoju spółki",
        "unit": "",
        "kind": "str",
        "tol": 0.0,
    },
    {
        "field": "market_cap_m",
        "en": "Market Cap (E)",
        "pl": "Kapitalizacja (E)",
        "unit": "M",
        "kind": "rel",
        "tol": 0.04,
    },
    {
        "field": "total_debt_m",
        "en": "Total Debt (D)",
        "pl": "Dług całkowity (D)",
        "unit": "M",
        "kind": "rel",
        "tol": 0.06,
    },
    {
        "field": "cash_m",
        "en": "Cash & Equivalents",
        "pl": "Gotówka",
        "unit": "M",
        "kind": "rel",
        "tol": 0.06,
    },
    {
        "field": "revenue_ttm_m",
        "en": "Revenue (TTM)",
        "pl": "Przychody (TTM)",
        "unit": "M",
        "kind": "rel",
        "tol": 0.05,
    },
    {
        "field": "ebit_margin_ttm_pct",
        "en": "Current EBIT Margin",
        "pl": "Dzisiejsza marża EBIT",
        "unit": "%",
        "kind": "abs",
        "tol": 2.0,
    },
    {
        "field": "ebit_ttm_m",
        "en": "Current EBIT (TTM)",
        "pl": "Dzisiejszy EBIT (TTM)",
        "unit": "M",
        "kind": "rel",
        "tol": 0.06,
    },
    {
        "field": "effective_tax_rate_pct",
        "en": "Effective Tax Rate (Now)",
        "pl": "Efektywna stopa podatkowa (dziś)",
        "unit": "%",
        "kind": "abs",
        "tol": 2.0,
    },
    {
        "field": "marginal_tax_rate_pct",
        "en": "Target Tax Rate (Peers)",
        "pl": "Podatek docelowy (branża / peers)",
        "unit": "%",
        "kind": "abs",
        "tol": 2.0,
    },
    {
        "field": "nol_carryforward_m",
        "en": "NOL Tax-Loss Carryforward",
        "pl": "Strata podatkowa (NOL)",
        "unit": "M",
        "kind": "abs",
        "tol": 25.0,
    },
    {
        "field": "beta",
        "en": "Levered Beta",
        "pl": "Levered Beta",
        "unit": "",
        "kind": "abs",
        "tol": 0.12,
    },
    {
        "field": "rf_pct",
        "en": "Risk-Free Rate (Rf)",
        "pl": "Stopa wolna od ryzyka (Rf)",
        "unit": "%",
        "kind": "abs",
        "tol": 0.25,
    },
    {
        "field": "erp_pct",
        "en": "Implied Market ERP",
        "pl": "Premia za ryzyko rynku (ERP)",
        "unit": "%",
        "kind": "abs",
        "tol": 0.25,
    },
    {
        "field": "credit_rating",
        "en": "Credit Rating",
        "pl": "Rating długu",
        "unit": "",
        "kind": "str",
        "tol": 0.0,
    },
    {
        "field": "credit_spread_pct",
        "en": "Credit Spread",
        "pl": "Spread długu",
        "unit": "%",
        "kind": "abs",
        "tol": 0.25,
    },
    {
        "field": "sales_to_capital",
        "en": "Sales-to-Capital Ratio",
        "pl": "Wskaźnik Sales / Capital",
        "unit": "x",
        "kind": "abs",
        "tol": 0.45,
    },
)


def _compare_today_data(
    neon_today: dict[str, Any],
    opus_today: dict[str, Any],
    yahoo_today: dict[str, Any],
) -> list[dict[str, Any]]:
    """Detect material discrepancies in Today's Data between the two AI models for human review."""
    diffs: list[dict[str, Any]] = []
    for spec in _TODAY_COMPARE_FIELDS:
        fk = spec["field"]
        vn = neon_today.get(fk)
        vo = opus_today.get(fk)
        vy = yahoo_today.get(fk)
        if vn is None or vo is None:
            continue
        is_diff = False
        if spec["kind"] == "str":
            is_diff = str(vn).strip().upper() != str(vo).strip().upper()
        else:
            fn = _safe_float(vn)
            fo = _safe_float(vo)
            if fn is None or fo is None:
                continue
            if spec["kind"] == "abs":
                is_diff = abs(fn - fo) > float(spec["tol"])
            else:
                denom = max(1.0, abs(fn), abs(fo))
                is_diff = (abs(fn - fo) / denom) > float(spec["tol"])
        if is_diff:
            diffs.append(
                {
                    "field": fk,
                    "label_en": spec["en"],
                    "label_pl": spec["pl"],
                    "unit": spec["unit"],
                    "neon_val": vn,
                    "opus_val": vo,
                    "yahoo_val": vy,
                }
            )
    return diffs


def _dual_dcf_json_schema() -> dict[str, Any]:
    sc_schema = {
        "type": "object",
        "properties": {
            "label": {"type": "string"},
            "horizon_years": {"type": "integer"},
            "y1_rev_growth_pct": {"type": "number"},
            "y2_rev_growth_pct": {"type": "number"},
            "y3_rev_growth_pct": {"type": "number"},
            "target_ebit_margin_pct": {"type": "number"},
            "sales_to_capital": {"type": "number"},
            "terminal_growth_pct": {"type": "number"},
            "terminal_roic_pct": {"type": "number"},
            "terminal_tax_rate_pct": {"type": "number"},
            "fade_beta": {"type": "boolean"},
            "terminal_beta": {"type": "number"},
            "terminal_spread_pct": {"type": "number"},
            "terminal_debt_weight_pct": {"type": "number"},
            "probability_pct": {"type": "number"},
            "horizon_rationale": {"type": "string"},
            "assumptions_rationale": {"type": "string"},
            "key_drivers": {"type": "array", "items": {"type": "string"}},
        },
        "required": [
            "label",
            "horizon_years",
            "y1_rev_growth_pct",
            "y2_rev_growth_pct",
            "y3_rev_growth_pct",
            "target_ebit_margin_pct",
            "sales_to_capital",
            "terminal_growth_pct",
            "terminal_roic_pct",
            "probability_pct",
            "horizon_rationale",
            "assumptions_rationale",
            "key_drivers",
        ],
    }
    return {
        "type": "object",
        "properties": {
            "lifecycle_stage": {
                "type": "string",
                "enum": ["startup", "growth", "mature", "decline"],
            },
            "lifecycle_rationale": {"type": "string"},
            "today_data": {
                "type": "object",
                "properties": {
                    "lifecycle_stage": {
                        "type": "string",
                        "enum": ["startup", "growth", "mature", "decline"],
                    },
                    "current_price": {"type": "number"},
                    "market_cap_m": {"type": "number"},
                    "total_debt_m": {"type": "number"},
                    "cash_m": {"type": "number"},
                    "revenue_ttm_m": {"type": "number"},
                    "ebit_margin_ttm_pct": {"type": "number"},
                    "ebit_ttm_m": {"type": "number"},
                    "effective_tax_rate_pct": {"type": "number"},
                    "marginal_tax_rate_pct": {"type": "number"},
                    "nol_carryforward_m": {"type": "number"},
                    "beta": {"type": "number"},
                    "rf_pct": {"type": "number"},
                    "erp_pct": {"type": "number"},
                    "credit_rating": {"type": "string"},
                    "credit_spread_pct": {"type": "number"},
                    "sales_to_capital": {"type": "number"},
                    "data_notes": {"type": "string"},
                },
                "required": [
                    "current_price",
                    "market_cap_m",
                    "total_debt_m",
                    "cash_m",
                    "revenue_ttm_m",
                    "ebit_margin_ttm_pct",
                    "effective_tax_rate_pct",
                    "marginal_tax_rate_pct",
                    "nol_carryforward_m",
                    "beta",
                    "rf_pct",
                    "erp_pct",
                    "credit_rating",
                    "credit_spread_pct",
                    "sales_to_capital",
                ],
            },
            "sources": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"title": {"type": "string"}, "url": {"type": "string"}},
                    "required": ["title", "url"],
                },
            },
            "scenarios": {
                "type": "object",
                "properties": {
                    "bear": sc_schema,
                    "neutral": sc_schema,
                    "bull": sc_schema,
                },
                "required": ["bear", "neutral", "bull"],
            },
            "most_likely_scenario": {
                "type": "string",
                "enum": ["bear", "neutral", "bull"],
            },
            "probability_rationale": {"type": "string"},
        },
        "required": [
            "lifecycle_stage",
            "lifecycle_rationale",
            "today_data",
            "scenarios",
            "most_likely_scenario",
            "probability_rationale",
        ],
    }


def _normalize_single_dual_dcf(
    raw: dict[str, Any],
    *,
    model_id: str,
    model_label: str,
    yahoo_today: dict[str, Any],
    extra_sources: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    td_raw = raw.get("today_data") if isinstance(raw.get("today_data"), dict) else {}
    stage = normalize_lifecycle_stage(
        raw.get("lifecycle_stage")
        or td_raw.get("lifecycle_stage")
        or yahoo_today.get("lifecycle_stage")
    )
    stage_meta = LIFECYCLE_STAGES[stage]
    rating_clean, rating_spread = _spread_for_rating(
        str(td_raw.get("credit_rating") or yahoo_today.get("credit_rating") or "A"),
        fallback=float(yahoo_today.get("credit_spread_pct") or 1.07),
    )
    spread_val = _safe_float(td_raw.get("credit_spread_pct"))
    spread_final = round(
        max(0.3, min(15.0, spread_val if spread_val is not None else rating_spread)), 2
    )

    rev_raw = _safe_float(td_raw.get("revenue_ttm_m"))
    if rev_raw is None or rev_raw <= 0:
        rev_raw = _safe_float(yahoo_today.get("revenue_ttm_m"))
    ebit_raw = _safe_float(td_raw.get("ebit_ttm_m"))
    margin_raw = _safe_float(td_raw.get("ebit_margin_ttm_pct"))
    if rev_raw is None or rev_raw <= 0:
        ebit_fb = (
            ebit_raw if ebit_raw is not None else float(yahoo_today.get("ebit_ttm_m") or 500.0)
        )
        rev_raw = max(100.0, abs(ebit_fb) * 5.0)
    if margin_raw is None:
        if ebit_raw is not None and rev_raw > 0:
            margin_raw = (ebit_raw / rev_raw) * 100.0
        else:
            margin_raw = float(yahoo_today.get("ebit_margin_ttm_pct") or 20.0)
    margin_clean = round(max(-75.0, min(75.0, margin_raw)), 2)
    ebit_clean = (
        round(ebit_raw, 1) if ebit_raw is not None else round(rev_raw * margin_clean / 100.0, 1)
    )

    eff_raw = _safe_float(td_raw.get("effective_tax_rate_pct"))
    yahoo_eff_raw = _safe_float(yahoo_today.get("effective_tax_rate_pct"))
    eff_tax = round(
        max(
            0.0,
            min(
                55.0,
                eff_raw
                if eff_raw is not None
                else (yahoo_eff_raw if yahoo_eff_raw is not None else 19.0),
            ),
        ),
        2,
    )
    marg_raw = _safe_float(td_raw.get("marginal_tax_rate_pct"))
    yahoo_marg_raw = _safe_float(yahoo_today.get("marginal_tax_rate_pct"))
    marg_tax = round(
        max(
            5.0,
            min(
                55.0,
                marg_raw
                if marg_raw is not None
                else (yahoo_marg_raw if yahoo_marg_raw is not None else 25.0),
            ),
        ),
        1,
    )
    nol_raw = _safe_float(td_raw.get("nol_carryforward_m"))
    nol_clean = round(
        max(
            0.0,
            nol_raw if nol_raw is not None else float(yahoo_today.get("nol_carryforward_m") or 0.0),
        ),
        1,
    )
    stc_raw = _safe_float(td_raw.get("sales_to_capital"))
    stc_clean = round(
        max(
            0.35,
            min(
                10.0,
                stc_raw
                if stc_raw is not None
                else float(yahoo_today.get("sales_to_capital") or 2.2),
            ),
        ),
        2,
    )

    today_clean: dict[str, Any] = {
        "lifecycle_stage": stage,
        "current_price": round(
            max(
                0.01,
                _safe_float(td_raw.get("current_price"))
                or float(yahoo_today.get("current_price") or 100.0),
            ),
            2,
        ),
        "market_cap_m": round(
            max(
                1.0,
                _safe_float(td_raw.get("market_cap_m"))
                or float(yahoo_today.get("market_cap_m") or 10000.0),
            ),
            1,
        ),
        "total_debt_m": round(
            max(
                0.0,
                _safe_float(td_raw.get("total_debt_m"))
                if td_raw.get("total_debt_m") is not None
                else float(yahoo_today.get("total_debt_m") or 0.0),
            ),
            1,
        ),
        "cash_m": round(
            max(
                0.0,
                _safe_float(td_raw.get("cash_m"))
                if td_raw.get("cash_m") is not None
                else float(yahoo_today.get("cash_m") or 0.0),
            ),
            1,
        ),
        "revenue_ttm_m": round(rev_raw, 1),
        "ebit_margin_ttm_pct": margin_clean,
        "ebit_ttm_m": ebit_clean,
        "effective_tax_rate_pct": eff_tax,
        "marginal_tax_rate_pct": marg_tax,
        "nol_carryforward_m": nol_clean,
        "beta": round(
            max(
                0.3,
                min(3.0, _safe_float(td_raw.get("beta")) or float(yahoo_today.get("beta") or 1.05)),
            ),
            2,
        ),
        "rf_pct": round(
            max(
                0.2,
                min(
                    12.0,
                    _safe_float(td_raw.get("rf_pct")) or float(yahoo_today.get("rf_pct") or 4.25),
                ),
            ),
            2,
        ),
        "erp_pct": round(
            max(
                2.5,
                min(
                    9.0,
                    _safe_float(td_raw.get("erp_pct"))
                    or float(yahoo_today.get("erp_pct") or US_IMPLIED_ERP),
                ),
            ),
            2,
        ),
        "credit_rating": rating_clean,
        "credit_spread_pct": spread_final,
        "sales_to_capital": stc_clean,
        "reinvestment_rate_pct": round(
            max(
                0.0,
                min(
                    90.0,
                    _safe_float(td_raw.get("reinvestment_rate_pct"))
                    if td_raw.get("reinvestment_rate_pct") is not None
                    else float(yahoo_today.get("reinvestment_rate_pct") or 25.0),
                ),
            ),
            1,
        ),
        "data_notes": str(td_raw.get("data_notes") or "").strip()[:360],
    }

    rf_cap = float(today_clean["rf_pct"])
    raw_sc = raw.get("scenarios") if isinstance(raw.get("scenarios"), dict) else {}
    clean_scenarios: dict[str, dict[str, Any]] = {}
    base_h = int(stage_meta["default_horizon"])
    defaults_map = {
        "bear": ("Bearish", max(3, base_h - 2), 2.0, 2.0, 2.0, min(2.0, rf_cap)),
        "neutral": ("Neutral", base_h, 8.0, 7.0, 5.5, min(2.5, rf_cap)),
        "bull": ("Bullish", min(15, base_h + 3), 14.0, 12.0, 9.5, min(3.2, rf_cap)),
    }
    for key in ("bear", "neutral", "bull"):
        item = raw_sc.get(key) if isinstance(raw_sc.get(key), dict) else {}
        if not item and key == "neutral" and isinstance(raw_sc.get("base"), dict):
            item = raw_sc["base"]
        d_lbl, d_h, d_g1, d_g2, d_g3, d_gt = defaults_map[key]
        h_raw = _safe_float(item.get("horizon_years"))
        horizon = max(3, min(15, int(round(h_raw)))) if h_raw is not None else d_h

        g1_v = _safe_float(item.get("y1_rev_growth_pct"))
        if g1_v is None:
            g1_v = _safe_float(item.get("y1_ebit_growth_pct"))
        g2_v = _safe_float(item.get("y2_rev_growth_pct"))
        if g2_v is None:
            g2_v = _safe_float(item.get("y2_ebit_growth_pct"))
        g3_v = _safe_float(item.get("y3_rev_growth_pct"))
        if g3_v is None:
            g3_v = _safe_float(item.get("y3_to_n_ebit_growth_pct"))

        g1_c = round(max(-40.0, min(90.0, g1_v if g1_v is not None else d_g1)), 1)
        g2_c = round(max(-35.0, min(75.0, g2_v if g2_v is not None else d_g2)), 1)
        g3_c = round(max(-20.0, min(55.0, g3_v if g3_v is not None else d_g3)), 1)

        tm_v = _safe_float(item.get("target_ebit_margin_pct"))
        default_tm = max(12.0, margin_clean) if stage == "startup" else margin_clean
        tm_c = round(max(-15.0, min(72.0, tm_v if tm_v is not None else default_tm)), 1)

        sc_stc = _safe_float(item.get("sales_to_capital"))
        stc_sc = round(max(0.35, min(10.0, sc_stc if sc_stc is not None else stc_clean)), 2)

        gt_v = _safe_float(item.get("terminal_growth_pct"))
        gt_min = 0.0 if stage == "decline" else 0.5
        gt_c = round(max(gt_min, min(rf_cap, gt_v if gt_v is not None else d_gt)), 2)

        roic_v = _safe_float(item.get("terminal_roic_pct"))
        roic_default = round(max(9.0, 9.0 + float(stage_meta["roic_spread_pct"])), 1)
        roic_c = round(max(4.0, min(45.0, roic_v if roic_v is not None else roic_default)), 1)

        fade_b = (
            bool(item["fade_wacc"])
            if item.get("fade_wacc") is not None
            else (
                bool(item["fade_beta"])
                if item.get("fade_beta") is not None
                else bool(stage_meta["fade_beta"])
            )
        )
        t_beta_v = _safe_float(item.get("terminal_beta"))
        t_beta_c = round(
            max(
                0.5,
                min(
                    2.0,
                    t_beta_v
                    if t_beta_v is not None
                    else min(today_clean["beta"], float(stage_meta["target_beta"])),
                ),
            ),
            2,
        )
        t_sp_v = _safe_float(item.get("terminal_spread_pct"))
        t_sp_c = round(
            max(
                0.0,
                min(
                    15.0,
                    t_sp_v
                    if t_sp_v is not None
                    else min(
                        today_clean["credit_spread_pct"], float(stage_meta["target_spread_pct"])
                    ),
                ),
            ),
            2,
        )
        cur_tot_cap = float(today_clean["market_cap_m"]) + float(today_clean["total_debt_m"])
        cur_dw_pct = (
            (float(today_clean["total_debt_m"]) / cur_tot_cap) * 100.0 if cur_tot_cap > 0 else 0.0
        )
        t_dw_v = _safe_float(item.get("terminal_debt_weight_pct"))
        default_dw = (
            min(45.0, max(cur_dw_pct, float(stage_meta["target_debt_weight_pct"])))
            if fade_b
            else cur_dw_pct
        )
        t_dw_c = round(max(0.0, min(60.0, t_dw_v if t_dw_v is not None else default_dw)), 1)

        t_tax_v = _safe_float(item.get("terminal_tax_rate_pct"))
        t_tax_c = round(
            max(
                5.0,
                min(
                    55.0,
                    t_tax_v if t_tax_v is not None else float(today_clean["marginal_tax_rate_pct"]),
                ),
            ),
            1,
        )

        prob_raw = _safe_float(item.get("probability_pct"))
        default_prob = {"bear": 25.0, "neutral": 50.0, "bull": 25.0}[key]
        prob_c = max(0.0, min(100.0, prob_raw if prob_raw is not None else default_prob))

        sc_obj: dict[str, Any] = {
            "label": str(item.get("label") or d_lbl),
            "lifecycle_stage": stage,
            "horizon_years": horizon,
            "y1_rev_growth_pct": g1_c,
            "y2_rev_growth_pct": g2_c,
            "y3_rev_growth_pct": g3_c,
            # Keep backward-compatible aliases for legacy UI/archive consumers
            "y1_ebit_growth_pct": g1_c,
            "y2_ebit_growth_pct": g2_c,
            "y3_to_n_ebit_growth_pct": g3_c,
            "target_ebit_margin_pct": tm_c,
            "sales_to_capital": stc_sc,
            "terminal_growth_pct": gt_c,
            "terminal_roic_pct": roic_c,
            "terminal_tax_rate_pct": t_tax_c,
            "fade_beta": fade_b,
            "fade_wacc": fade_b,
            "terminal_beta": t_beta_c,
            "terminal_spread_pct": t_sp_c,
            "terminal_debt_weight_pct": t_dw_c,
            "probability_pct": round(prob_c, 1),
            "horizon_rationale": str(item.get("horizon_rationale") or "").strip()[:480],
            "assumptions_rationale": str(item.get("assumptions_rationale") or "").strip()[:560],
            "key_drivers": [
                str(x).strip()[:160] for x in (item.get("key_drivers") or [])[:3] if str(x).strip()
            ],
        }
        val = compute_simple_dcf_model(today_clean, sc_obj)
        sc_obj["valuation"] = {
            k: v for k, v in val.items() if k not in ("schedule", "terminal_row")
        }
        clean_scenarios[key] = sc_obj

    # Normalize scenario probabilities so bear + neutral + bull strictly sum to 100.0%
    prob_sum = sum(
        float(clean_scenarios[k]["probability_pct"]) for k in ("bear", "neutral", "bull")
    )
    if prob_sum <= 0:
        for k, dv in (("bear", 25.0), ("neutral", 50.0), ("bull", 25.0)):
            clean_scenarios[k]["probability_pct"] = dv
    else:
        scaled = {
            k: round((float(clean_scenarios[k]["probability_pct"]) / prob_sum) * 100.0, 1)
            for k in ("bear", "neutral", "bull")
        }
        top_k = max(("bear", "neutral", "bull"), key=lambda x: scaled[x])
        rem = round(100.0 - sum(scaled.values()), 1)
        scaled[top_k] = round(max(0.0, scaled[top_k] + rem), 1)
        for k in ("bear", "neutral", "bull"):
            clean_scenarios[k]["probability_pct"] = scaled[k]

    ml_raw = str(raw.get("most_likely_scenario") or "").strip().lower()
    if ml_raw not in ("bear", "neutral", "bull"):
        ml_raw = max(
            ("bear", "neutral", "bull"),
            key=lambda x: float(clean_scenarios[x]["probability_pct"]),
        )
    prob_rationale = str(raw.get("probability_rationale") or "").strip()[:520]

    sensitivity = compute_simple_sensitivity_3x3(today_clean, clean_scenarios["neutral"])

    sources: list[dict[str, str]] = []
    seen_u: set[str] = set()
    for src_list in (extra_sources or [], raw.get("sources") or []):
        for s in src_list:
            if not isinstance(s, dict):
                continue
            u = str(s.get("url") or "").strip()
            t = str(s.get("title") or u).strip()
            key = u or t
            if key and key not in seen_u:
                seen_u.add(key)
                sources.append({"title": t[:85], "url": u})
            if len(sources) >= 8:
                break

    return {
        "id": model_id,
        "label": model_label,
        "lifecycle_stage": stage,
        "lifecycle_rationale": str(raw.get("lifecycle_rationale") or "").strip()[:420],
        "today_data": today_clean,
        "wacc_pct": clean_scenarios["neutral"]["valuation"]["wacc_pct"],
        "wacc_terminal_pct": clean_scenarios["neutral"]["valuation"]["wacc_terminal_pct"],
        "scenarios": clean_scenarios,
        "most_likely_scenario": ml_raw,
        "probability_rationale": prob_rationale,
        "sensitivity": sensitivity,
        "sources": sources,
    }


def compute_dual_dcf_consensus(
    models: list[dict[str, Any]], current_price: float
) -> dict[str, Any]:
    """Compute cross-model averages per scenario (Bear/Neutral/Bull), expected IV, and top probability call."""
    px = max(0.01, float(current_price or 100.0))
    sc_summary: dict[str, dict[str, Any]] = {}
    for sk in ("bear", "neutral", "bull"):
        ivs: list[float] = []
        probs: list[float] = []
        for m in models:
            sc = (m.get("scenarios") or {}).get(sk) or {}
            iv = _safe_float((sc.get("valuation") or {}).get("intrinsic_value"))
            if iv is not None:
                ivs.append(round(iv, 2))
            pr = _safe_float(sc.get("probability_pct"))
            if pr is not None:
                probs.append(round(pr, 1))
        avg_iv = round(sum(ivs) / len(ivs), 2) if ivs else 0.0
        avg_prob = (
            round(sum(probs) / len(probs), 1) if probs else (50.0 if sk == "neutral" else 25.0)
        )
        avg_up = round(((avg_iv / px) - 1.0) * 100.0, 1) if avg_iv > 0 else 0.0
        sc_summary[sk] = {
            "avg_iv": avg_iv,
            "avg_upside_pct": avg_up,
            "avg_probability_pct": avg_prob,
            "model_ivs": ivs,
            "model_probs": probs,
        }

    # Ensure averaged probabilities sum exactly to 100.0%
    p_tot = sum(sc_summary[k]["avg_probability_pct"] for k in ("bear", "neutral", "bull"))
    if p_tot > 0:
        for k in ("bear", "neutral", "bull"):
            sc_summary[k]["avg_probability_pct"] = round(
                (sc_summary[k]["avg_probability_pct"] / p_tot) * 100.0, 1
            )
        top_p = max(("bear", "neutral", "bull"), key=lambda x: sc_summary[x]["avg_probability_pct"])
        rem_p = round(
            100.0 - sum(sc_summary[k]["avg_probability_pct"] for k in ("bear", "neutral", "bull")),
            1,
        )
        sc_summary[top_p]["avg_probability_pct"] = round(
            max(0.0, sc_summary[top_p]["avg_probability_pct"] + rem_p), 1
        )

    expected_iv = round(
        sum(
            (sc_summary[k]["avg_probability_pct"] / 100.0) * sc_summary[k]["avg_iv"]
            for k in ("bear", "neutral", "bull")
        ),
        2,
    )
    expected_up = round(((expected_iv / px) - 1.0) * 100.0, 1) if expected_iv > 0 else 0.0

    model_picks: list[dict[str, Any]] = []
    for m in models:
        sc_map = m.get("scenarios") or {}
        ml = str(m.get("most_likely_scenario") or "").strip().lower()
        if ml not in ("bear", "neutral", "bull"):
            ml = max(
                ("bear", "neutral", "bull"),
                key=lambda x: float((sc_map.get(x) or {}).get("probability_pct") or 0.0),
            )
        ml_prob = round(float((sc_map.get(ml) or {}).get("probability_pct") or 0.0), 1)
        model_picks.append(
            {
                "id": str(m.get("id") or ""),
                "label": str(m.get("label") or m.get("id") or ""),
                "most_likely": ml,
                "probability_pct": ml_prob,
                "rationale": str(m.get("probability_rationale") or "").strip(),
            }
        )

    top_sc = max(("bear", "neutral", "bull"), key=lambda x: sc_summary[x]["avg_probability_pct"])
    unique_picks = {p["most_likely"] for p in model_picks}
    return {
        "scenarios": sc_summary,
        "expected_iv": expected_iv,
        "expected_upside_pct": expected_up,
        "most_likely_scenario": top_sc,
        "most_likely_probability_pct": sc_summary[top_sc]["avg_probability_pct"],
        "models_agree_on_most_likely": len(unique_picks) == 1 if model_picks else True,
        "model_picks": model_picks,
    }


def generate_dcf_dual_ai(
    dcf_inputs: dict[str, Any],
    *,
    radar_item: dict[str, Any] | None = None,
    language: str = "en",
    api_key: str | None = None,
    provider: str | None = None,
    models: tuple[tuple[str, str], ...] = SOFT_ANALYSIS_DUAL_MODELS,
    timeout: int = 360,
) -> dict[str, Any]:
    """Run BOTH Gemini 4 Neon Extra High and Claude Opus 5.5 High independently for company valuation.

    Automatically passes the company through the Financial Institution Classification Gate:
    - Balance-sheet financial institutions (banks, insurers, investment banks/brokers, credit
      fintechs/neobanks, financial conglomerates) are routed to the Equity-Only Financial Valuation
      engine (Excess Return / DDM / Regulatory FCFE / Multi-Stage Equity, zero EV/WACC/ROIC/FCFF).
    - Operating companies use the lifecycle-aware FCFF DCF engine with free-choice Terminal Year
      (3..15y), Bearish/Neutral/Bullish scenarios, sensitivity matrices, and discrepancy review.
    """
    explicit_approach = str(dcf_inputs.get("valuation_approach") or "").strip().lower()
    if explicit_approach != "corporate_fcff":
        gate = classify_financial_institution(
            sector=str(dcf_inputs.get("sector") or ""),
            industry=str(dcf_inputs.get("industry") or ""),
            company_name=str(dcf_inputs.get("company_name") or ""),
            symbol=str(dcf_inputs.get("symbol") or ""),
        )
        if explicit_approach == "equity_only" or gate["is_financial"]:
            return generate_financial_dual_ai(
                dcf_inputs,
                radar_item=radar_item,
                language=language,
                api_key=api_key,
                provider=provider,
                models=models,
                timeout=timeout,
            )

    active_provider = resolve_provider(provider) if (provider or not api_key) else "gemini_api"
    is_pl = str(language).lower().startswith("pl")
    lang_code = "pl" if is_pl else "en"
    saved_at, saved_date = _now_warsaw_stamp()

    sym = str(dcf_inputs.get("symbol") or "").strip().upper()
    cname = str(dcf_inputs.get("company_name") or sym).strip()
    domain = str(dcf_inputs.get("domain") or "").strip()
    price = max(0.01, float(dcf_inputs.get("current_price") or 100.0))
    mcap = float(
        dcf_inputs.get("market_cap_m")
        or (price * float(dcf_inputs.get("diluted_shares_m") or 100.0))
    )
    rev0 = _safe_float(dcf_inputs.get("revenue_ttm_m"))
    margin0 = _safe_float(dcf_inputs.get("ebit_margin_ttm_pct"))
    ebit0 = _safe_float(dcf_inputs.get("ebit_ttm_m"))
    if rev0 is None or rev0 <= 0:
        if ebit0 is not None and margin0 and abs(margin0) > 0.5:
            rev0 = abs(ebit0) / (abs(margin0) / 100.0)
        else:
            rev0 = max(100.0, abs(ebit0 or 500.0) * 5.0)
    if margin0 is None:
        margin0 = ((ebit0 / rev0) * 100.0) if (ebit0 is not None and rev0 > 0) else 20.0
    if ebit0 is None:
        ebit0 = rev0 * margin0 / 100.0
    c_code = str(dcf_inputs.get("country_code") or "US").upper()
    sec_str = str(dcf_inputs.get("sector") or "Unknown")
    eff_t_raw = _safe_float(dcf_inputs.get("effective_tax_rate_pct"))
    eff_t = round(eff_t_raw if eff_t_raw is not None else 19.0, 2)
    peer_t_default = sector_peer_tax_rate(sec_str, c_code)
    marg_t_raw = _safe_float(dcf_inputs.get("marginal_tax_rate_pct"))
    marg_t = round(marg_t_raw if marg_t_raw is not None else peer_t_default, 1)
    nol0 = round(max(0.0, float(dcf_inputs.get("nol_carryforward_m") or 0.0)), 1)
    stage_init = normalize_lifecycle_stage(
        dcf_inputs.get("lifecycle_stage")
        or classify_company_lifecycle(
            ebit_margin_pct=margin0,
            y1_rev_growth_pct=float(
                dcf_inputs.get("y1_rev_growth_pct") or dcf_inputs.get("y1_g") or 8.0
            ),
            y2_rev_growth_pct=float(
                dcf_inputs.get("y2_rev_growth_pct") or dcf_inputs.get("y2_g") or 7.0
            ),
            eff_tax_pct=eff_t,
            marginal_tax_pct=marg_t,
            nol_m=nol0,
        )
    )
    yahoo_today: dict[str, Any] = {
        "lifecycle_stage": stage_init,
        "current_price": round(price, 2),
        "market_cap_m": round(mcap, 1),
        "total_debt_m": round(float(dcf_inputs.get("total_debt_m") or 0.0), 1),
        "cash_m": round(float(dcf_inputs.get("cash_m") or 0.0), 1),
        "revenue_ttm_m": round(rev0, 1),
        "ebit_margin_ttm_pct": round(margin0, 2),
        "ebit_ttm_m": round(ebit0, 1),
        "effective_tax_rate_pct": eff_t,
        "marginal_tax_rate_pct": marg_t,
        "nol_carryforward_m": nol0,
        "beta": round(float(dcf_inputs.get("beta") or 1.05), 2),
        "rf_pct": round(float(dcf_inputs.get("rf_pct") or 4.25), 2),
        "erp_pct": round(float(dcf_inputs.get("erp_pct") or US_IMPLIED_ERP), 2),
        "credit_rating": str(dcf_inputs.get("credit_rating") or "A"),
        "credit_spread_pct": round(
            float(dcf_inputs.get("spread_pct") or dcf_inputs.get("credit_spread_pct") or 1.07), 2
        ),
        "sales_to_capital": round(float(dcf_inputs.get("sales_to_capital") or 2.2), 2),
        "reinvestment_rate_pct": round(
            float(dcf_inputs.get("reinv_pct") or dcf_inputs.get("reinvestment_rate_pct") or 25.0),
            1,
        ),
    }

    lang_rule = (
        "Write 100% of every text field (lifecycle_rationale, label, horizon_rationale, assumptions_rationale, probability_rationale, key_drivers, data_notes) "
        "in crisp, natural Polish (Polski)."
        if is_pl
        else "Write 100% of every text field in crisp, institutional English."
    )

    context_payload: dict[str, Any] = {
        "symbol": sym,
        "company_name": cname,
        "sector": dcf_inputs.get("sector"),
        "currency": dcf_inputs.get("currency") or "USD",
        "country": c_code,
        "yahoo_reference_today_data": yahoo_today,
    }
    if radar_item:
        context_payload["analyst_radar"] = {
            "consensus": radar_item.get("consensus"),
            "target_mean": radar_item.get("target_mean"),
            "eps_rev_up_30d": radar_item.get("eps_rev_up_30d"),
            "eps_rev_down_30d": radar_item.get("eps_rev_down_30d"),
        }

    prompt_text = (
        "You are an independent institutional equity analyst applying a proprietary lifecycle DCF framework "
        "(Revenue -> EBIT Margin convergence -> NOL loss shield + Tax Rate convergence from current Effective Tax to long-run Peer/Industry Effective Tax -> "
        "Reinvestment = dRevenue / Sales-to-Capital -> Value-Driver Terminal Value where Terminal Reinvestment = g / Terminal ROIC).\n"
        "Use ONLY search_web (at most 2 quick, targeted searches) to independently verify latest TTM Revenue, EBIT margin, "
        "total debt, cash, market cap, credit rating/spread, beta, implied market ERP, current effective tax rate, domestic/global peer effective tax rates, "
        "any NOL tax-loss carryforwards (from 10-K/10-Q/IR), and analyst growth/margin consensus. "
        "NEVER call browser tools, read_url_content, subagents, or local file tools.\n\n"
        "CRITICAL RULES:\n"
        "1. First classify 'lifecycle_stage' into one of: 'startup' (young/pre-profit or negative/tiny EBIT), 'growth' (fast-scaling profitable company, often with temporarily low effective tax due to NOL/R&D/SBC credits like Palantir), 'mature' (stable compounder), or 'decline' (flat/shrinking sales). Justify briefly in 'lifecycle_rationale'.\n"
        "2. In 'today_data', report independently verified current figures (in millions). Always distinguish 'effective_tax_rate_pct' (actual current tax rate, e.g. 1.4% if shielded by NOL/R&D/SBC) from 'marginal_tax_rate_pct' (the realistic long-run TARGET effective tax rate grounded in the average effective tax rate of domestic/global industry peers — NOT blindly the flat 25% statutory rate, unless the company is too unique to benchmark against peers!). Also weigh durable company-specific structural incentives (e.g. persistent R&D tax credits, patent-box/IP regimes, or US federal/defense government programs for companies like Palantir) based on how credible you judge their persistence, and report 'nol_carryforward_m' if applicable.\n"
        "3. Build 3 distinct lifecycle-appropriate scenarios: 'bear' (Bearish), 'neutral' (Neutral), and 'bull' (Bullish). Set 'terminal_tax_rate_pct' per scenario reflecting your conviction (e.g. Bear = full peer/statutory tax normalization; Neutral = peer average effective tax adjusted only for credible durable credits; Bull = lower steady-state tax if government/R&D incentives realistically endure).\n"
        "4. DO NOT use rigid 5/7/10 year boxes! Choose the exact 'horizon_years' (any integer 3..15) when Terminal Year "
        "occurs for EACH scenario independently, grounded in this company's lifecycle, historical industry cycles, and fade rates of similar peers. Explain WHY in 'horizon_rationale'.\n"
        "5. For 'startup' or 'growth' companies, model realistic Revenue growth fade (y1_rev_growth_pct, y2_rev_growth_pct, y3_rev_growth_pct), "
        "operating margin expansion/normalization ('target_ebit_margin_pct'), 'sales_to_capital', 'terminal_roic_pct', and gradual WACC maturation ('fade_beta': true) across all three drivers without extreme jumps: "
        "matured 'terminal_beta' (~1.00-1.15), tighter 'terminal_spread_pct' as credit rating improves, and realistic mature 'terminal_debt_weight_pct' (D/(E+D) ~10-20% as debt capacity rises). "
        "For 'decline', keep horizon short and 'terminal_roic_pct' near WACC.\n"
        "6. Assign realistic 'probability_pct' to each scenario ('bear', 'neutral', 'bull') summing strictly to 100, select 'most_likely_scenario', and justify your probability call concisely in 'probability_rationale'.\n"
        "7. Ensure Bear < Neutral < Bull for growth/margins/valuation and terminal_growth_pct <= rf_pct.\n"
        f"8. {lang_rule}\n\n"
        f"COMPANY_CONTEXT:\n{json.dumps(context_payload, ensure_ascii=False, separators=(',', ':'))}"
    )

    schema = _dual_dcf_json_schema()

    def _run_one_model(model_id: str, model_label: str, delay_s: float = 0.0) -> dict[str, Any]:
        if delay_s > 0:
            time.sleep(delay_s)
        if active_provider == "agy":
            agy_res = run_agy_prompt(
                prompt_text,
                model=model_id,
                json_schema=schema,
                timeout=timeout,
            )
            parsed = (
                agy_res["structured_output"]
                if isinstance(agy_res.get("structured_output"), dict)
                else _parse_json_object(agy_res["text"])
            )
            return _normalize_single_dual_dcf(
                parsed,
                model_id=model_id,
                model_label=model_label,
                yahoo_today=yahoo_today,
                extra_sources=list(agy_res.get("sources") or []),
            )
        resolved_key, _src = resolve_api_key(api_key)
        if not resolved_key:
            raise RuntimeError("No AI engine configured (Antigravity CLI or Google AI Studio key).")
        raw_text, used_m = _call_gemini(
            api_key=resolved_key,
            model=resolve_model(None),
            system_instruction="Return strictly valid JSON matching the schema.",
            contents=[{"role": "user", "parts": [{"text": prompt_text}]}],
            response_schema=schema,
            temperature=0.35,
            timeout=timeout,
        )
        parsed = _parse_json_object(raw_text)
        return _normalize_single_dual_dcf(
            parsed,
            model_id=used_m,
            model_label=used_m,
            yahoo_today=yahoo_today,
        )

    if active_provider != "agy" or len(models) < 2:
        single = _run_one_model(resolve_model(None), resolve_model(None), 0.0)
        return {
            "symbol": sym,
            "company_name": cname,
            "domain": domain,
            "currency": str(dcf_inputs.get("currency") or "USD"),
            "language": lang_code,
            "saved_at": saved_at,
            "saved_date": saved_date,
            "model": single["label"],
            "models": [single],
            "today_discrepancies": [],
            "yahoo_today": yahoo_today,
            "consensus_today": single["today_data"],
            "consensus_summary": compute_dual_dcf_consensus([single], price),
            "warnings": [],
        }

    (ma_id, ma_lbl), (mb_id, mb_lbl) = models[0], models[1]
    res_a: dict[str, Any] | None = None
    res_b: dict[str, Any] | None = None
    err_a: str | None = None
    err_b: str | None = None

    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(_run_one_model, ma_id, ma_lbl, 0.0)
        fb = pool.submit(_run_one_model, mb_id, mb_lbl, 0.5)
        try:
            res_a = fa.result()
        except Exception as exc:
            err_a = str(exc)
        try:
            res_b = fb.result()
        except Exception as exc:
            err_b = str(exc)

    # Clean sequential retry if exactly one model failed during concurrent execution
    if res_a is None and res_b is not None:
        try:
            res_a = _run_one_model(ma_id, ma_lbl, 0.0)
            err_a = None
        except Exception as exc:
            err_a = str(exc)
    elif res_b is None and res_a is not None:
        try:
            res_b = _run_one_model(mb_id, mb_lbl, 0.0)
            err_b = None
        except Exception as exc:
            err_b = str(exc)

    if res_a is None and res_b is None:
        raise RuntimeError(f"Both DCF models failed ({ma_lbl}: {err_a}; {mb_lbl}: {err_b}).")

    model_results: list[dict[str, Any]] = []
    warnings: list[str] = []
    if res_a is not None:
        model_results.append(res_a)
    else:
        warnings.append(f"{ma_lbl} unavailable: {err_a}")
    if res_b is not None:
        model_results.append(res_b)
    else:
        warnings.append(f"{mb_lbl} unavailable: {err_b}")

    discrepancies = (
        _compare_today_data(res_a["today_data"], res_b["today_data"], yahoo_today)
        if (res_a is not None and res_b is not None)
        else []
    )
    consensus_today = dict(model_results[0]["today_data"])
    if res_a is not None and res_b is not None:
        for fk in (
            "current_price",
            "market_cap_m",
            "total_debt_m",
            "cash_m",
            "revenue_ttm_m",
            "ebit_margin_ttm_pct",
            "ebit_ttm_m",
            "effective_tax_rate_pct",
            "marginal_tax_rate_pct",
            "nol_carryforward_m",
            "beta",
            "rf_pct",
            "erp_pct",
            "credit_spread_pct",
            "sales_to_capital",
            "reinvestment_rate_pct",
        ):
            va = _safe_float(res_a["today_data"].get(fk))
            vb = _safe_float(res_b["today_data"].get(fk))
            if va is not None and vb is not None:
                dec = (
                    2
                    if fk
                    in (
                        "beta",
                        "rf_pct",
                        "erp_pct",
                        "credit_spread_pct",
                        "current_price",
                        "sales_to_capital",
                        "effective_tax_rate_pct",
                    )
                    else 1
                )
                consensus_today[fk] = round((va + vb) / 2.0, dec)

    return {
        "symbol": sym,
        "company_name": cname,
        "domain": domain,
        "currency": str(dcf_inputs.get("currency") or "USD"),
        "language": lang_code,
        "saved_at": saved_at,
        "saved_date": saved_date,
        "model": " + ".join(m["label"] for m in model_results),
        "models": model_results,
        "today_discrepancies": discrepancies,
        "yahoo_today": yahoo_today,
        "consensus_today": consensus_today,
        "consensus_summary": compute_dual_dcf_consensus(model_results, price),
        "warnings": warnings,
    }


def build_demo_dual_dcf(
    dcf_in: DcfInputs,
    *,
    ebit_ttm_m: float,
    market_cap_m: float,
    rating: str = "AA",
    spread_pct: float = 0.70,
    reinv_rate_pct: float = 22.0,
    lifecycle_stage: str | None = None,
    language: str = "en",
) -> dict[str, Any]:
    """Deterministic offline Lifecycle-Aware Dual-Model DCF preview (Neon XHigh vs Opus 5.5)."""
    is_pl = str(language).lower().startswith("pl")
    sym = dcf_in.symbol
    rf = float(dcf_in.rf_pct)
    g1 = float(dcf_in.y1_rev_growth_pct)
    g2 = float(dcf_in.y2_rev_growth_pct)
    g3 = float(dcf_in.y3_rev_growth_pct)
    gt = min(float(dcf_in.terminal_growth_pct), rf - 0.5)
    m0 = float(dcf_in.ebit_margin_ttm_pct)
    m_tgt = float(dcf_in.target_ebit_margin_pct)
    stc = float(dcf_in.sales_to_capital)
    roic = float(dcf_in.terminal_roic_pct)
    stage = normalize_lifecycle_stage(
        lifecycle_stage
        or classify_company_lifecycle(
            ebit_margin_pct=m0,
            y1_rev_growth_pct=g1,
            y2_rev_growth_pct=g2,
            eff_tax_pct=float(dcf_in.effective_tax_rate_pct),
            marginal_tax_pct=float(dcf_in.marginal_tax_rate_pct),
        )
    )
    stage_m = LIFECYCLE_STAGES[stage]
    fade_b = stage in ("startup", "growth")
    t_beta = (
        round(min(float(dcf_in.beta), float(stage_m["target_beta"])), 2)
        if fade_b
        else round(float(dcf_in.beta), 2)
    )
    t_spread = (
        round(min(float(spread_pct), float(stage_m["target_spread_pct"])), 2)
        if fade_b
        else round(float(spread_pct), 2)
    )
    cur_dw = (
        (float(dcf_in.total_debt_m) / (float(market_cap_m) + float(dcf_in.total_debt_m))) * 100.0
        if (float(market_cap_m) + float(dcf_in.total_debt_m)) > 0
        else 0.0
    )
    t_dw = (
        round(min(45.0, max(cur_dw, float(stage_m["target_debt_weight_pct"]))), 1)
        if fade_b
        else round(cur_dw, 1)
    )

    yahoo_today = {
        "lifecycle_stage": stage,
        "current_price": round(dcf_in.current_price, 2),
        "market_cap_m": round(market_cap_m, 1),
        "total_debt_m": round(dcf_in.total_debt_m, 1),
        "cash_m": round(dcf_in.cash_m, 1),
        "revenue_ttm_m": round(dcf_in.revenue_ttm_m, 1),
        "ebit_margin_ttm_pct": round(m0, 2),
        "ebit_ttm_m": round(ebit_ttm_m, 1),
        "effective_tax_rate_pct": round(dcf_in.effective_tax_rate_pct, 2),
        "marginal_tax_rate_pct": round(dcf_in.marginal_tax_rate_pct, 1),
        "nol_carryforward_m": 0.0,
        "beta": round(dcf_in.beta, 2),
        "rf_pct": round(rf, 2),
        "erp_pct": round(dcf_in.erp_pct, 2),
        "credit_rating": rating,
        "credit_spread_pct": round(spread_pct, 2),
        "sales_to_capital": round(stc, 2),
        "reinvestment_rate_pct": round(reinv_rate_pct, 1),
    }

    neon_today = dict(yahoo_today)
    opus_today = dict(yahoo_today)
    if sym == "KO.US":
        neon_today["ebit_margin_ttm_pct"] = round(m0 + 1.4, 2)
        neon_today["ebit_ttm_m"] = round(
            dcf_in.revenue_ttm_m * neon_today["ebit_margin_ttm_pct"] / 100.0, 1
        )
        opus_today["ebit_margin_ttm_pct"] = round(m0 - 1.4, 2)
        opus_today["ebit_ttm_m"] = round(
            dcf_in.revenue_ttm_m * opus_today["ebit_margin_ttm_pct"] / 100.0, 1
        )
        opus_today["beta"] = round(dcf_in.beta + 0.16, 2)
        neon_today["data_notes"] = (
            "Skorygowana marża operacyjna non-GAAP wg ostatniego raportu 10-K; podatek zbiega do 25%."
            if is_pl
            else "Comparable non-GAAP operating margin from latest 10-K; tax converges to 25% marginal."
        )
        opus_today["data_notes"] = (
            "Ścisła księgowa marża GAAP oraz 3-letnia beta uwzględniająca wrażliwość na stopy."
            if is_pl
            else "Strict GAAP operating margin and 3-year levered beta reflecting rate sensitivity."
        )

    is_fast = stage in ("startup", "growth")
    n_bear, n_neu, n_bull = (6, 9, 12) if is_fast else (4, 6, 8)
    o_bear, o_neu, o_bull = (5, 8, 11) if is_fast else (4, 6, 9)
    n_probs = (20.0, 50.0, 30.0) if is_fast else (20.0, 60.0, 20.0)
    o_probs = (25.0, 55.0, 20.0) if is_fast else (25.0, 55.0, 20.0)
    peer_tax = round(float(dcf_in.marginal_tax_rate_pct), 1)
    c_stat_tax = float(
        COUNTRY_RISK_PROFILES.get(dcf_in.country_code, COUNTRY_RISK_PROFILES["US"])[
            "marginal_tax_pct"
        ]
    )
    tax_bear = round(min(c_stat_tax, peer_tax + 2.5), 1)
    tax_neu = peer_tax
    tax_bull = round(max(12.0, peer_tax - (2.0 if is_fast else 1.0)), 1)
    neon_prob_rat = (
        "Największe prawdopodobieństwo (50%) przypisano scenariuszowi Neutral — bieżący portfel zamówień i skala działalności wspierają stabilne wygaszanie wzrostu, przy asymetrii ryzyk po stronie Bullish (30%) w przypadku utrzymania przewagi marżowej."
        if (is_pl and is_fast)
        else (
            "Scenariusz Neutral (60%) najlepiej odzwierciedla dojrzałą pozycję rynkową, przewidywalność przepływów pieniężnych i symetryczny bilans ryzyk makroekonomicznych."
            if is_pl
            else (
                "Neutral carries the highest weight (50%) as backlog visibility supports orderly growth fade, with a secondary tilt toward Bullish (30%) if operating leverage persists longer than historical peers."
                if is_fast
                else "Neutral carries the highest weight (60%) given mature cash-flow stability, resilient pricing power, and balanced upside/downside macro risks."
            )
        )
    )
    opus_prob_rat = (
        "Scenariusz Neutral (55%) jest najbardziej prawdopodobny wobec stopniowej normalizacji tempa wzrostu i stawki podatkowej; wyższa waga Bearish (25%) uwzględnia ryzyko presji konkurencyjnej i cyklicznego spowolnienia nakładów."
        if (is_pl and is_fast)
        else (
            "Scenariusz Neutral (55%) pozostaje bazowym wyborem przy stabilnych marżach i strukturze finansowania, natomiast waga Bearish (25%) odzwierciedla ryzyko presji kosztowej i niższego popytu."
            if is_pl
            else (
                "Neutral is most probable (55%) as top-line growth and effective tax rates normalize over the cycle, while a 25% Bearish weight reflects competitive and capex-cycle sensitivity."
                if is_fast
                else "Neutral is the primary call (55%) on predictable cash generation and stable capital structure, with a 25% Bearish weight guarding against margin or volume headwinds."
            )
        )
    )

    neon_raw = {
        "lifecycle_stage": stage,
        "lifecycle_rationale": "",
        "most_likely_scenario": "neutral",
        "probability_rationale": neon_prob_rat,
        "today_data": neon_today,
        "sources": [
            {"title": f"{dcf_in.company_name} — Form 10-K & IR Guidance (Demo)", "url": ""},
            {"title": "Implied Market ERP & Credit Spreads Benchmark (Demo)", "url": ""},
        ],
        "scenarios": {
            "bear": {
                "label": "Bearish",
                "horizon_years": n_bear,
                "probability_pct": n_probs[0],
                "y1_rev_growth_pct": round(max(-5.0, g1 - 3.5), 1),
                "y2_rev_growth_pct": round(max(-2.0, g2 - 3.0), 1),
                "y3_rev_growth_pct": round(max(1.5, g3 - 3.0), 1),
                "target_ebit_margin_pct": round(max(4.0, m_tgt - 3.5), 1),
                "sales_to_capital": round(max(0.8, stc * 0.85), 2),
                "terminal_growth_pct": round(max(1.5, gt - 0.5), 2),
                "terminal_roic_pct": round(max(8.5, roic - 2.0), 1),
                "terminal_tax_rate_pct": tax_bear,
                "fade_beta": fade_b,
                "terminal_beta": t_beta,
                "terminal_spread_pct": t_spread,
                "terminal_debt_weight_pct": t_dw,
                "horizon_rationale": (
                    f"Rok terminalny w roku {n_bear}: historyczne spowolnienia w sektorze "
                    f"{dcf_in.sector} przy presji marż szybko sprowadzają wzrost do tempa PKB."
                    if is_pl
                    else f"Terminal year in Year {n_bear}: historical downturns in {dcf_in.sector} compress excess growth back to GDP pace rapidly."
                ),
                "assumptions_rationale": (
                    "Wolniejszy wzrost przychodów, niższa docelowa marża EBIT i wyższe zapotrzebowanie na kapitał w słabszej fazie cyklu."
                    if is_pl
                    else "Slower revenue scaling, lower steady-state EBIT margin, and higher capital intensity in a softer cycle."
                ),
                "key_drivers": (
                    [
                        "Presja cenowa i wolniejszy wzrost wolumenów",
                        "Wyższa kapitałochłonność wzrostu",
                    ]
                    if is_pl
                    else [
                        "Pricing pressure and slower volume growth",
                        "Higher capital intensity",
                    ]
                ),
            },
            "neutral": {
                "label": "Neutral",
                "horizon_years": n_neu,
                "probability_pct": n_probs[1],
                "y1_rev_growth_pct": round(g1, 1),
                "y2_rev_growth_pct": round(g2, 1),
                "y3_rev_growth_pct": round(g3, 1),
                "target_ebit_margin_pct": round(m_tgt, 1),
                "sales_to_capital": round(stc, 2),
                "terminal_growth_pct": round(gt, 2),
                "terminal_roic_pct": round(roic, 1),
                "terminal_tax_rate_pct": tax_neu,
                "fade_beta": fade_b,
                "terminal_beta": t_beta,
                "terminal_spread_pct": t_spread,
                "terminal_debt_weight_pct": t_dw,
                "horizon_rationale": (
                    f"Rok terminalny w roku {n_neu}: odpowiada historycznej długości cyklu wygaszania przewagi "
                    "konkurencyjnej dla globalnych liderów w tej kategorii."
                    if is_pl
                    else f"Terminal year in Year {n_neu}: matches the historical competitive-advantage fade period for established category leaders."
                ),
                "assumptions_rationale": (
                    "Konsensus przychodów na lata 1–2 ze stopniowym wygaszaniem wzrostu, normalizacją stopy podatkowej i dojrzewaniem kosztu kapitału."
                    if is_pl
                    else "Consensus Years 1–2 revenue trajectory fading smoothly alongside tax normalization and gradual WACC maturation."
                ),
                "key_drivers": (
                    [
                        "Utrzymanie siły cenowej i dyscypliny kosztów",
                        "Efektywna konwersja przyrostu przychodów",
                    ]
                    if is_pl
                    else [
                        "Sustained pricing power and cost discipline",
                        "Capital-efficient incremental revenue scaling",
                    ]
                ),
            },
            "bull": {
                "label": "Bullish",
                "horizon_years": n_bull,
                "probability_pct": n_probs[2],
                "y1_rev_growth_pct": round(g1 + 3.0, 1),
                "y2_rev_growth_pct": round(g2 + 2.8, 1),
                "y3_rev_growth_pct": round(g3 + 2.5, 1),
                "target_ebit_margin_pct": round(min(68.0, m_tgt + 3.0), 1),
                "sales_to_capital": round(min(6.0, stc * 1.15), 2),
                "terminal_growth_pct": round(min(rf, gt + 0.5), 2),
                "terminal_roic_pct": round(roic + 2.5, 1),
                "terminal_tax_rate_pct": tax_bull,
                "fade_beta": fade_b,
                "terminal_beta": t_beta,
                "terminal_spread_pct": t_spread,
                "terminal_debt_weight_pct": t_dw,
                "horizon_rationale": (
                    f"Wydłużony horyzont do roku {n_bull}: trwała przewaga skali i ekspansja nowych linii "
                    "historycznie pozwalają liderom rosnąć powyżej PKB przez ponad dekadę."
                    if is_pl
                    else f"Extended runway to Year {n_bull}: durable scale advantages and adjacent expansion historically sustain above-GDP growth longer."
                ),
                "assumptions_rationale": (
                    "Dźwignia operacyjna podnosi docelową marżę EBIT i efektywność kapitału mimo normalizacji stawki podatkowej."
                    if is_pl
                    else "Operating leverage lifts steady-state EBIT margin and capital turnover even after full statutory tax normalization."
                ),
                "key_drivers": (
                    [
                        "Ekspansja wysokomarżowych segmentów",
                        "Trwała przewaga ROIC nad WACC w fazie dojrzałej",
                    ]
                    if is_pl
                    else [
                        "High-margin mix expansion",
                        "Durable terminal ROIC spread over WACC",
                    ]
                ),
            },
        },
    }

    opus_raw = {
        "lifecycle_stage": stage,
        "lifecycle_rationale": "",
        "most_likely_scenario": "neutral",
        "probability_rationale": opus_prob_rat,
        "today_data": opus_today,
        "sources": [
            {
                "title": f"{dcf_in.company_name} — 10-Year Historical Margin & Cycle Study (Demo)",
                "url": "",
            },
            {"title": "Global Sector Fade-Rate & WACC Benchmark (Demo)", "url": ""},
        ],
        "scenarios": {
            "bear": {
                "label": "Bearish",
                "horizon_years": o_bear,
                "probability_pct": o_probs[0],
                "y1_rev_growth_pct": round(max(-6.0, g1 - 4.2), 1),
                "y2_rev_growth_pct": round(max(-3.0, g2 - 3.6), 1),
                "y3_rev_growth_pct": round(max(1.0, g3 - 3.5), 1),
                "target_ebit_margin_pct": round(max(3.5, m_tgt - 4.5), 1),
                "sales_to_capital": round(max(0.75, stc * 0.80), 2),
                "terminal_growth_pct": round(max(1.5, gt - 0.6), 2),
                "terminal_roic_pct": round(max(8.0, roic - 2.5), 1),
                "terminal_tax_rate_pct": tax_bear,
                "fade_beta": fade_b,
                "terminal_beta": t_beta,
                "terminal_spread_pct": t_spread,
                "terminal_debt_weight_pct": t_dw,
                "horizon_rationale": (
                    f"Szybsza normalizacja w roku {o_bear}: historycznie spółki o dużej skali przychodów "
                    "rzadko bronią ponadrynkowego wzrostu w czasie cyklicznego spowolnienia."
                    if is_pl
                    else f"Faster normalization by Year {o_bear}: historically large revenue bases mean-revert quickly during macro slowdowns."
                ),
                "assumptions_rationale": (
                    "Konserwatywna ścieżka marżowa, pełna konwergencja podatkowa oraz niższa efektywność inwestycji w słabszym cyklu."
                    if is_pl
                    else "Conservative margin path, full tax normalization, and softer capital turnover during cyclical slowdowns."
                ),
                "key_drivers": (
                    [
                        "Szybsza saturacja rynków bazowych",
                        "Normalizacja podatku i wyższe nakłady obronne",
                    ]
                    if is_pl
                    else [
                        "Faster core-market saturation",
                        "Tax normalization and defensive reinvestment",
                    ]
                ),
            },
            "neutral": {
                "label": "Neutral",
                "horizon_years": o_neu,
                "probability_pct": o_probs[1],
                "y1_rev_growth_pct": round(max(1.0, g1 - 0.6), 1),
                "y2_rev_growth_pct": round(max(1.0, g2 - 0.5), 1),
                "y3_rev_growth_pct": round(max(1.5, g3 - 0.6), 1),
                "target_ebit_margin_pct": round(max(4.0, m_tgt - 1.0), 1),
                "sales_to_capital": round(max(0.8, stc * 0.95), 2),
                "terminal_growth_pct": round(max(1.5, gt - 0.15), 2),
                "terminal_roic_pct": round(max(8.5, roic - 0.5), 1),
                "terminal_tax_rate_pct": round(min(c_stat_tax, tax_neu + 0.5), 1),
                "fade_beta": fade_b,
                "terminal_beta": t_beta,
                "terminal_spread_pct": t_spread,
                "terminal_debt_weight_pct": t_dw,
                "horizon_rationale": (
                    f"Rok terminalny w roku {o_neu}: zgodny z historyczną medianą wygaszania wzrostu "
                    "dla spółek na tym etapie cyklu życia."
                    if is_pl
                    else f"Terminal year in Year {o_neu}: aligns with the historical median fade period for companies at this lifecycle stage."
                ),
                "assumptions_rationale": (
                    "Zdyscyplinowana trajektoria przychodów i marży EBIT ze zbieżnością podatku do średniej rówieśników z branży oraz dojrzałym WACC."
                    if is_pl
                    else "Disciplined revenue and EBIT margin trajectory converging to sector peer effective tax and mature WACC."
                ),
                "key_drivers": (
                    [
                        "Przewidywalne wygaszanie wzrostu przychodów",
                        "Ostrożny bufor reinwestycyjny i zbieżność podatkowa",
                    ]
                    if is_pl
                    else [
                        "Orderly revenue growth fade",
                        "Conservative reinvestment and tax convergence",
                    ]
                ),
            },
            "bull": {
                "label": "Bullish",
                "horizon_years": o_bull,
                "probability_pct": o_probs[2],
                "y1_rev_growth_pct": round(g1 + 2.2, 1),
                "y2_rev_growth_pct": round(g2 + 2.0, 1),
                "y3_rev_growth_pct": round(g3 + 1.8, 1),
                "target_ebit_margin_pct": round(min(66.0, m_tgt + 2.0), 1),
                "sales_to_capital": round(min(6.0, stc * 1.10), 2),
                "terminal_growth_pct": round(min(rf, gt + 0.35), 2),
                "terminal_roic_pct": round(roic + 2.0, 1),
                "terminal_tax_rate_pct": round(max(12.0, tax_bull + 0.5), 1),
                "fade_beta": fade_b,
                "terminal_beta": t_beta,
                "terminal_spread_pct": t_spread,
                "terminal_debt_weight_pct": t_dw,
                "horizon_rationale": (
                    f"Horyzont {o_bull} lat: przy utrzymaniu fosy i ekspansji geograficznej spółka może "
                    "bronić ponadprzeciętnego zwrotu z kapitału dłużej niż średnia branżowa."
                    if is_pl
                    else f"Year {o_bull} terminal horizon: sustained moat and international runway can defend excess returns longer than peers."
                ),
                "assumptions_rationale": (
                    "Silna generacja wolnej gotówki przy wysokiej efektywności kapitałowej i utrzymaniu części strukturalnych ulg podatkowych."
                    if is_pl
                    else "Strong free cash flow conversion on resilient capital efficiency with partial retention of structural tax incentives."
                ),
                "key_drivers": (
                    [
                        "Trwała przewaga marki / technologii",
                        "Wyższa docelowa marża EBIT i ROIC",
                    ]
                    if is_pl
                    else [
                        "Durable brand / technology moat",
                        "Higher steady-state EBIT margin and ROIC",
                    ]
                ),
            },
        },
    }

    m_neon = _normalize_single_dual_dcf(
        neon_raw,
        model_id="gemini-4-neon-xhigh",
        model_label="Gemini 4 Neon Extra High",
        yahoo_today=yahoo_today,
    )
    m_opus = _normalize_single_dual_dcf(
        opus_raw,
        model_id="claude-opus-5-5-high",
        model_label="Claude Opus 5.5 High",
        yahoo_today=yahoo_today,
    )
    diffs = _compare_today_data(m_neon["today_data"], m_opus["today_data"], yahoo_today)
    return {
        "entry_id": f"dcf_{sym}_demo",
        "symbol": sym,
        "company_name": dcf_in.company_name,
        "domain": "",
        "currency": dcf_in.currency,
        "language": "pl" if is_pl else "en",
        "saved_at": "2026-11-06 18:00 CET",
        "saved_date": "2026-11-06",
        "model": "Gemini 4 Neon Extra High + Claude Opus 5.5 High",
        "models": [m_neon, m_opus],
        "today_discrepancies": diffs,
        "yahoo_today": yahoo_today,
        "consensus_today": yahoo_today,
        "consensus_summary": compute_dual_dcf_consensus([m_neon, m_opus], dcf_in.current_price),
        "warnings": [],
    }
