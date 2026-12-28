"""Proprietary Financial Institutions Equity Valuation engine (Banks, Insurers, Brokers, Credit Fintechs).

Applies strict equity-only valuation principles whenever a company passes the Financial Institution
Classification Gate (debt/liabilities as operational raw material, mark-to-market/amortized financial
balance sheets, capital regulation such as CET1/Tier 1 or Solvency II/RBC, and meaningless CapEx/WC/EBIT):

Hard prohibitions enforced for balance-sheet financial institutions:
- NO Enterprise Value (EV), EV/EBITDA, EV/EBIT, EV/Sales, WACC, ROIC, or corporate FCFF.
- NO classic FCFE built from CapEx - D&A and delta Non-cash Working Capital.
- NO unlevering/relevering beta via D/E (bottom-up direct equity beta beta_E only).

Supported Equity-Only models:
- ``ddm``: Dividend / Total Payout Discount Model (Dividends + Net Buybacks; g = ROE * (1 - Payout))
- ``reg_fcfe``: Regulatory Capital FCFE (Net Income - Delta Regulatory Capital Required)
- ``excess_return``: Excess Return / Residual Income Model (BV_0 + PV(Excess Returns) + PV(TV))
- ``multistage_fintech``: Multi-stage 5-10y model for credit fintechs, neobanks, or restructurings
  with CET1/capital buildup lockout, ROE ramp-up, and optional share dilution.

Includes regulatory capital excess/shortfall adjustment, buyback economics test (ROE/(P/B) vs k_e),
relative valuation cross-check (P/B vs Fair P/B, P/TBV, P/E, Dividend Yield), market reverse
engineering (implied ROE and implied k_e), and deterministic 5x5 sensitivity (k_e x ROE_term).
"""

from __future__ import annotations

import json
import math
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from stock_portfolio_tracker.agy_bridge import SOFT_ANALYSIS_DUAL_MODELS, run_agy_prompt
from stock_portfolio_tracker.ai_advisor import (
    _call_gemini,
    _parse_json_object,
    resolve_api_key,
    resolve_model,
    resolve_provider,
)

US_IMPLIED_ERP_FIN = 4.23

FINANCIAL_ENTITY_TYPES: dict[str, dict[str, Any]] = {
    "non_financial": {
        "id": "non_financial",
        "en": "Operating Company (Non-Financial)",
        "pl": "Spółka operacyjna (niefinansowa)",
        "is_financial": False,
        "default_model": "fcff",
    },
    "commercial_bank": {
        "id": "commercial_bank",
        "en": "Commercial / Retail Bank",
        "pl": "Bank komercyjny / detaliczny",
        "is_financial": True,
        "default_model": "excess_return",
    },
    "insurer": {
        "id": "insurer",
        "en": "Insurer / Reinsurer",
        "pl": "Ubezpieczyciel / Reasekurator",
        "is_financial": True,
        "default_model": "excess_return",
    },
    "investment_bank_broker": {
        "id": "investment_bank_broker",
        "en": "Investment Bank / Broker",
        "pl": "Bank inwestycyjny / Broker",
        "is_financial": True,
        "default_model": "excess_return",
    },
    "balance_sheet_fintech": {
        "id": "balance_sheet_fintech",
        "en": "Credit Fintech / Neobank / Lender",
        "pl": "Fintech kredytowy / Neobank",
        "is_financial": True,
        "default_model": "multistage_fintech",
    },
    "asset_manager_fee": {
        "id": "asset_manager_fee",
        "en": "Asset Manager / Fee-Only Fintech",
        "pl": "Asset manager / Fintech prowizyjny",
        "is_financial": False,
        "default_model": "fcff",
    },
    "conglomerate_sotp": {
        "id": "conglomerate_sotp",
        "en": "Financial / Mixed Conglomerate (SOTP)",
        "pl": "Konglomerat finansowy / mieszany (SOTP)",
        "is_financial": True,
        "default_model": "excess_return",
    },
}

EQUITY_ONLY_ENTITY_TYPES: frozenset[str] = frozenset(
    {
        "commercial_bank",
        "insurer",
        "investment_bank_broker",
        "balance_sheet_fintech",
        "conglomerate_sotp",
    }
)

FINANCIAL_VALUATION_MODELS: dict[str, dict[str, str]] = {
    "excess_return": {
        "id": "excess_return",
        "en": "Excess Return (Residual Income)",
        "pl": "Excess Return (Residual Income)",
    },
    "ddm": {
        "id": "ddm",
        "en": "Total Payout DDM",
        "pl": "DDM (Dywidendy + Skupy)",
    },
    "reg_fcfe": {
        "id": "reg_fcfe",
        "en": "Regulatory FCFE",
        "pl": "Regulacyjny FCFE",
    },
    "multistage_fintech": {
        "id": "multistage_fintech",
        "en": "Multi-Stage Equity (5–10y)",
        "pl": "Model wieloetapowy Equity (5–10 lat)",
    },
}

_BANK_TICKERS = frozenset(
    {
        "JPM",
        "BAC",
        "WFC",
        "C",
        "USB",
        "PNC",
        "TFC",
        "PKO",
        "PEO",
        "SPL",
        "MBK",
        "ING",
        "ALR",
        "BHW",
        "BNP",
        "SAN",
        "HSBC",
        "HSBA",
        "BARC",
        "LLOY",
        "DBK",
        "CBK",
        "UCG",
        "ISP",
        "BBVA",
        "UBS",
    }
)
_INSURER_TICKERS = frozenset(
    {
        "PZU",
        "ALV",
        "MUV2",
        "HNR1",
        "CS",
        "AXA",
        "CB",
        "PGR",
        "TRV",
        "ALL",
        "MET",
        "PRU",
        "AIG",
        "AFL",
        "ZURN",
        "SREN",
        "G",
    }
)
_BROKER_IB_TICKERS = frozenset(
    {"GS", "MS", "XTB", "IBKR", "SCHW", "HOOD", "FUTU", "LPLA", "RJF", "SF", "EVR", "LAZ", "JEF"}
)
_FINTECH_LENDER_TICKERS = frozenset(
    {"NU", "SOFI", "ALLY", "AXP", "COF", "DFS", "SYF", "UPST", "AFRM", "LC", "KRK", "KLAR", "STNE"}
)
_ASSET_MGR_TICKERS = frozenset(
    {
        "BLK",
        "BX",
        "KKR",
        "APO",
        "ARES",
        "CG",
        "TROW",
        "BEN",
        "IVZ",
        "AMUN",
        "V",
        "MA",
        "PYPL",
        "ADYEN",
        "WISE",
    }
)


def _safe_float(val: Any) -> float | None:
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _now_warsaw_stamp() -> tuple[str, str]:
    now = datetime.now(ZoneInfo("Europe/Warsaw"))
    tz = now.tzname() or "CET"
    return f"{now.strftime('%Y-%m-%d %H:%M')} {tz}", now.strftime("%Y-%m-%d")


def normalize_entity_type(raw: Any) -> str:
    val = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    if val in FINANCIAL_ENTITY_TYPES:
        return val
    if any(k in val for k in ("neobank", "fintech_kred", "credit_fintech", "lender", "leasing")):
        return "balance_sheet_fintech"
    if any(k in val for k in ("insur", "ubezpiecz", "reinsur")):
        return "insurer"
    if any(
        k in val for k in ("broker", "invest_bank", "investment_bank", "makler", "capital_market")
    ):
        return "investment_bank_broker"
    if any(k in val for k in ("asset_manag", "fee_only", "prowizyj")):
        return "asset_manager_fee"
    if any(k in val for k in ("conglomer", "konglomer", "sotp", "mixed")):
        return "conglomerate_sotp"
    if any(k in val for k in ("bank", "financ")):
        return "commercial_bank"
    return "non_financial"


def normalize_financial_model(raw: Any, entity_type: str = "commercial_bank") -> str:
    val = str(raw or "").strip().lower().replace("-", "_").replace(" ", "_")
    if val in FINANCIAL_VALUATION_MODELS:
        return val
    if "ddm" in val or "divid" in val or "payout" in val:
        return "ddm"
    if "fcfe" in val or "reg" in val:
        return "reg_fcfe"
    if "multi" in val or "fintech" in val or "neobank" in val or "restruct" in val:
        return "multistage_fintech"
    if "excess" in val or "residual" in val or "ri" == val:
        return "excess_return"
    return str(FINANCIAL_ENTITY_TYPES.get(entity_type, {}).get("default_model") or "excess_return")


def classify_financial_institution(
    *,
    sector: str = "",
    industry: str = "",
    company_name: str = "",
    symbol: str = "",
) -> dict[str, Any]:
    """Evaluate the 4-criterion Classification Gate to route Financial vs Operating companies."""
    root_sym = str(symbol or "").strip().upper().split(".")[0]
    sec_l = str(sector or "").strip().lower()
    ind_l = str(industry or "").strip().lower()
    name_l = str(company_name or "").strip().lower()
    blob = f"{sec_l} {ind_l} {name_l}"

    entity_type = "non_financial"

    if root_sym in _FINTECH_LENDER_TICKERS or any(
        k in ind_l
        for k in ("credit services", "mortgage finance", "consumer finance", "neobank", "leasing")
    ):
        entity_type = "balance_sheet_fintech"
    elif (
        root_sym in _INSURER_TICKERS
        or "insurance" in ind_l
        or "reinsur" in blob
        or "ubezpiecz" in blob
    ):
        entity_type = "insurer"
    elif root_sym in _BROKER_IB_TICKERS or any(
        k in ind_l for k in ("capital markets", "broker", "securities", "investment bank")
    ):
        entity_type = "investment_bank_broker"
    elif (
        root_sym in _BANK_TICKERS
        or "banks" in ind_l
        or "banking" in ind_l
        or ("bank" in name_l and "softbank" not in name_l and "food bank" not in name_l)
    ):
        entity_type = "commercial_bank"
    elif root_sym in _ASSET_MGR_TICKERS or "asset management" in ind_l:
        entity_type = "asset_manager_fee"
    elif "financial conglomerate" in ind_l or root_sym in ("BRK-B", "BRK", "BRK-A"):
        entity_type = "conglomerate_sotp"
    elif "financial" in sec_l and not any(
        k in ind_l for k in ("data", "exchange", "software", "asset management", "payment")
    ):
        entity_type = "commercial_bank"

    is_fin = entity_type in EQUITY_ONLY_ENTITY_TYPES
    default_model = str(FINANCIAL_ENTITY_TYPES[entity_type]["default_model"])

    if is_fin:
        criteria = {
            "debt_is_raw_material": True,
            "financial_assets_mtm": True,
            "capital_regulated": entity_type != "conglomerate_sotp" or "bank" in blob,
            "capex_wc_ebit_meaningless": True,
        }
    elif entity_type == "asset_manager_fee":
        criteria = {
            "debt_is_raw_material": False,
            "financial_assets_mtm": False,
            "capital_regulated": False,
            "capex_wc_ebit_meaningless": False,
        }
    else:
        criteria = {
            "debt_is_raw_material": False,
            "financial_assets_mtm": False,
            "capital_regulated": False,
            "capex_wc_ebit_meaningless": False,
        }

    return {
        "entity_type": entity_type,
        "is_financial": is_fin,
        "valuation_approach": "equity_only" if is_fin else "corporate_fcff",
        "recommended_model": default_model if is_fin else "fcff",
        "criteria": criteria,
    }


def compute_financial_equity_model(
    today: dict[str, Any],
    scenario: dict[str, Any],
    *,
    ke_override_pct: float | None = None,
    term_roe_override_pct: float | None = None,
    term_g_override_pct: float | None = None,
) -> dict[str, Any]:
    """Deterministic Equity-Only Valuation Engine for Financial Institutions.

    Strictly forbids EV, WACC, ROIC, corporate FCFF, and D/E beta unlevering.
    Enforces Clean Surplus accounting (BV_t = BV_{t-1} + Net Income_t - Payout_t) and
    consistent growth identity (g = Retention * ROE; Terminal Payout = 1 - g_term / ROE_term).
    Computes both the selected primary model AND an auxiliary cross-check model (Excess Return
    vs DDM / Regulatory FCFE), capital excess/shortfall adjustment, buyback economics test,
    fundamental P/B & P/E cross-checks, and market reverse engineering (implied ROE & implied k_e).
    """
    entity_type = normalize_entity_type(
        scenario.get("entity_type") or today.get("entity_type") or "commercial_bank"
    )
    model_type = normalize_financial_model(
        scenario.get("valuation_model") or today.get("valuation_model"),
        entity_type=entity_type,
    )

    price = max(0.01, float(_safe_float(today.get("current_price")) or 100.0))
    mcap = max(1.0, float(_safe_float(today.get("market_cap_m")) or (price * 100.0)))
    shares_raw = _safe_float(today.get("diluted_shares_m"))
    shares = max(0.001, float(shares_raw) if (shares_raw and shares_raw > 0) else (mcap / price))

    bv0_raw = _safe_float(today.get("book_value_m"))
    bv0 = max(1.0, float(bv0_raw) if (bv0_raw and bv0_raw > 0) else (mcap * 0.72))
    tbv0_raw = _safe_float(today.get("tangible_book_value_m"))
    tbv0 = max(1.0, float(tbv0_raw) if (tbv0_raw and tbv0_raw > 0) else (bv0 * 0.85))

    ni_raw = _safe_float(today.get("net_income_ttm_m"))
    norm_roe_raw = _safe_float(today.get("normalized_roe_pct"))
    if norm_roe_raw is None:
        if ni_raw is not None and bv0 > 0:
            norm_roe_raw = (ni_raw / bv0) * 100.0
        else:
            norm_roe_raw = 13.0
    norm_roe_pct = max(-35.0, min(55.0, float(norm_roe_raw)))
    ni_ttm = float(ni_raw) if ni_raw is not None else round(bv0 * norm_roe_pct / 100.0, 1)

    # Direct bottom-up equity beta CAPM: k_e = R_f + beta_E * ERP + CRP (NO Hamada D/E unlevering!)
    rf_pct = max(0.2, min(15.0, float(_safe_float(today.get("rf_pct")) or 4.25)))
    erp_pct = max(2.0, min(10.0, float(_safe_float(today.get("erp_pct")) or US_IMPLIED_ERP_FIN)))
    crp_pct = max(0.0, min(10.0, float(_safe_float(today.get("crp_pct")) or 0.0)))
    beta_e = max(
        0.35,
        min(
            2.80, float(_safe_float(today.get("beta_e")) or _safe_float(today.get("beta")) or 1.10)
        ),
    )
    stress_beta_adj = max(
        0.0, min(0.80, float(_safe_float(scenario.get("stress_beta_adj")) or 0.0))
    )
    eff_beta_e = beta_e + stress_beta_adj

    ke_base_pct = max(4.0, rf_pct + eff_beta_e * erp_pct + crp_pct)
    ke_pct = max(4.0, float(ke_override_pct)) if ke_override_pct is not None else ke_base_pct
    ke = ke_pct / 100.0
    rf = rf_pct / 100.0

    # Regulatory capital excess / shortfall
    cur_cap_ratio = _safe_float(today.get("current_capital_ratio_pct"))
    tgt_cap_ratio = _safe_float(
        scenario.get("target_capital_ratio_pct")
        if scenario.get("target_capital_ratio_pct") is not None
        else today.get("target_capital_ratio_pct")
    )
    rwa_m = max(0.0, float(_safe_float(today.get("rwa_m")) or 0.0))
    exc_raw = _safe_float(today.get("excess_capital_m"))
    if exc_raw is not None:
        excess_capital_m = float(exc_raw)
    elif cur_cap_ratio is not None and tgt_cap_ratio is not None and rwa_m > 0:
        excess_capital_m = rwa_m * ((cur_cap_ratio - tgt_cap_ratio) / 100.0)
    else:
        excess_capital_m = 0.0

    # Include one-time capital adjustment only if not modeled via shortfall lockout retention
    shortfall_lockout_years = max(
        0, min(6, int(round(float(_safe_float(scenario.get("shortfall_lockout_years")) or 0))))
    )
    include_cap_adj = bool(
        scenario.get("include_capital_adj")
        if scenario.get("include_capital_adj") is not None
        else True
    )
    if excess_capital_m < 0 and shortfall_lockout_years > 0:
        # Shortfall is rebuilt via zero-payout retention inside the cash flow schedule -> no double counting
        cap_adj_m = 0.0
    elif include_cap_adj:
        cap_adj_m = excess_capital_m
    else:
        cap_adj_m = 0.0

    # Forecast horizon & ROE path
    default_h = 8 if model_type == "multistage_fintech" else 5
    n = max(3, min(15, int(round(float(_safe_float(scenario.get("horizon_years")) or default_h)))))

    y1_roe_pct = float(
        _safe_float(scenario.get("y1_roe_pct"))
        if scenario.get("y1_roe_pct") is not None
        else norm_roe_pct
    )
    y2_roe_pct = float(
        _safe_float(scenario.get("y2_roe_pct"))
        if scenario.get("y2_roe_pct") is not None
        else y1_roe_pct
    )
    y3_roe_pct = float(
        _safe_float(scenario.get("y3_roe_pct"))
        if scenario.get("y3_roe_pct") is not None
        else y2_roe_pct
    )
    raw_term_roe = (
        float(term_roe_override_pct)
        if term_roe_override_pct is not None
        else float(
            _safe_float(scenario.get("terminal_roe_pct"))
            if scenario.get("terminal_roe_pct") is not None
            else max(ke_pct, norm_roe_pct * 0.92)
        )
    )
    term_roe_pct = max(2.0, min(45.0, raw_term_roe))
    term_roe = term_roe_pct / 100.0

    raw_g_term = (
        float(term_g_override_pct)
        if term_g_override_pct is not None
        else float(
            _safe_float(scenario.get("terminal_growth_pct"))
            if scenario.get("terminal_growth_pct") is not None
            else min(3.0, rf_pct - 0.75)
        )
    )
    g_term = max(0.0, min(raw_g_term / 100.0, rf, ke - 0.005))
    g_term_pct = g_term * 100.0

    # Terminal retention/payout identity: Terminal Retention = g_term / ROE_term
    term_retention = max(0.0, min(0.92, g_term / max(0.01, term_roe)))
    term_payout = 1.0 - term_retention

    exp_payout_raw = _safe_float(scenario.get("explicit_payout_ratio_pct"))
    if exp_payout_raw is None:
        exp_payout_raw = _safe_float(today.get("total_payout_ratio_pct"))
    if exp_payout_raw is None:
        exp_payout_raw = (
            0.0 if model_type == "multistage_fintech" else round(term_payout * 100.0, 1)
        )
    exp_payout = max(0.0, min(0.95, float(exp_payout_raw) / 100.0))

    dilution_pct = max(
        0.0, min(50.0, float(_safe_float(scenario.get("share_dilution_pct")) or 0.0))
    )
    effective_shares = shares * (1.0 + dilution_pct / 100.0)

    bv_cur = bv0
    cum_df = 1.0
    pv_er_sum = 0.0
    pv_payout_sum = 0.0
    schedule: list[dict[str, float | int]] = []

    for yr in range(1, n + 1):
        if yr == 1:
            roe_t = y1_roe_pct / 100.0
        elif yr == 2:
            roe_t = y2_roe_pct / 100.0
        elif yr == 3:
            roe_t = y3_roe_pct / 100.0
        else:
            frac = (yr - 3) / max(1, (n + 1) - 3)
            roe_t = (y3_roe_pct / 100.0) + frac * (term_roe - (y3_roe_pct / 100.0))

        bv_start = bv_cur
        net_income_t = bv_start * roe_t

        if roe_t <= 0.0 or yr <= shortfall_lockout_years:
            payout_ratio_t = 0.0
        else:
            # Smooth convergence from explicit payout toward terminal payout
            if yr <= 2:
                payout_ratio_t = exp_payout
            else:
                frac_p = (yr - 2) / max(1, (n + 1) - 2)
                payout_ratio_t = exp_payout + frac_p * (term_payout - exp_payout)
            payout_ratio_t = max(0.0, min(0.95, payout_ratio_t))

        retention_t = 1.0 - payout_ratio_t
        # Clean Surplus identity: BV_t = BV_{t-1} + Net Income_t * Retention_t  =>  g_t = Retention_t * ROE_t
        reinv_reg_cap_t = net_income_t * retention_t
        payout_fcfe_t = net_income_t - reinv_reg_cap_t
        bv_end = max(1.0, bv_start + reinv_reg_cap_t)
        g_t = (bv_end / bv_start) - 1.0

        excess_return_t = (roe_t - ke) * bv_start
        cum_df = cum_df / (1.0 + ke)
        pv_er_t = excess_return_t * cum_df
        pv_payout_t = payout_fcfe_t * cum_df

        pv_er_sum += pv_er_t
        pv_payout_sum += pv_payout_t
        bv_cur = bv_end

        schedule.append(
            {
                "year": yr,
                "bv_start_m": round(bv_start, 1),
                "roe_pct": round(roe_t * 100.0, 2),
                "net_income_m": round(net_income_t, 1),
                "payout_ratio_pct": round(payout_ratio_t * 100.0, 1),
                "reg_cap_reinv_m": round(reinv_reg_cap_t, 1),
                "fcfe_payout_m": round(payout_fcfe_t, 1),
                "bv_growth_pct": round(g_t * 100.0, 2),
                "bv_end_m": round(bv_end, 1),
                "excess_return_m": round(excess_return_t, 1),
                "ke_pct": round(ke_pct, 2),
                "discount_factor": round(cum_df, 4),
                "pv_er_m": round(pv_er_t, 1),
                "pv_payout_m": round(pv_payout_t, 1),
            }
        )

    # Terminal Year (N+1)
    bv_n = bv_cur
    ni_term = bv_n * term_roe
    reinv_term = ni_term * term_retention
    payout_term = ni_term * term_payout
    er_term = (term_roe - ke) * bv_n

    tv_er = er_term / max(0.005, ke - g_term)
    pv_tv_er = tv_er * cum_df

    tv_payout = payout_term / max(0.005, ke - g_term)
    pv_tv_payout = tv_payout * cum_df

    equity_val_er = max(0.0, bv0 + pv_er_sum + pv_tv_er + cap_adj_m)
    equity_val_payout = max(0.0, pv_payout_sum + pv_tv_payout + cap_adj_m)

    if model_type == "excess_return":
        primary_eq_val = equity_val_er
        aux_eq_val = equity_val_payout
        aux_model_id = "reg_fcfe"
    else:
        primary_eq_val = equity_val_payout
        aux_eq_val = equity_val_er
        aux_model_id = "excess_return"

    iv = primary_eq_val / effective_shares
    aux_iv = aux_eq_val / effective_shares
    upside = ((iv / price) - 1.0) * 100.0 if price > 0 else 0.0

    # Relative Valuation Cross-Checks & Market Reverse Engineering (Step 6)
    current_pb = mcap / bv0
    current_ptbv = mcap / tbv0 if tbv0 > 0 else None
    current_pe = (mcap / ni_ttm) if ni_ttm > 0 else None
    fair_pb = (term_roe - g_term) / max(0.005, ke - g_term)
    model_pb = primary_eq_val / bv0
    fair_pe = (term_payout * (1.0 + g_term)) / max(0.005, ke - g_term)
    div_yield_pct = float(_safe_float(today.get("dividend_yield_pct")) or 0.0)

    # Buyback economics test: approximate return from buybacks ~ ROE / (P/B) vs k_e
    buyback_yield_pct = (norm_roe_pct / current_pb) if current_pb > 0.05 else 0.0
    buyback_accretive = buyback_yield_pct > ke_pct

    # Reverse engineering current market P/B
    implied_roe_pct = (current_pb * (ke - g_term) + g_term) * 100.0
    implied_ke_pct = (((term_roe - g_term) / max(0.05, current_pb)) + g_term) * 100.0

    return {
        "valuation_approach": "equity_only",
        "entity_type": entity_type,
        "valuation_model": model_type,
        "aux_model": aux_model_id,
        "ke_pct": round(ke_pct, 2),
        "beta_e": round(eff_beta_e, 2),
        "rf_pct": round(rf_pct, 2),
        "erp_pct": round(erp_pct, 2),
        "crp_pct": round(crp_pct, 2),
        "terminal_roe_pct": round(term_roe_pct, 2),
        "terminal_growth_pct": round(g_term_pct, 2),
        "terminal_retention_pct": round(term_retention * 100.0, 1),
        "terminal_payout_pct": round(term_payout * 100.0, 1),
        "book_value_0_m": round(bv0, 1),
        "tangible_book_value_0_m": round(tbv0, 1),
        "excess_capital_m": round(excess_capital_m, 1),
        "capital_adj_applied_m": round(cap_adj_m, 1),
        "pv_explicit_er_m": round(pv_er_sum, 1),
        "pv_tv_er_m": round(pv_tv_er, 1),
        "pv_explicit_payout_m": round(pv_payout_sum, 1),
        "pv_tv_payout_m": round(pv_tv_payout, 1),
        "equity_value_m": round(primary_eq_val, 1),
        "aux_equity_value_m": round(aux_eq_val, 1),
        "effective_shares_m": round(effective_shares, 2),
        "intrinsic_value": round(iv, 2),
        "aux_intrinsic_value": round(aux_iv, 2),
        "upside_pct": round(upside, 1),
        "cross_check": {
            "current_pb": round(current_pb, 2),
            "current_ptbv": round(current_ptbv, 2) if current_ptbv is not None else None,
            "fair_pb": round(fair_pb, 2),
            "model_pb": round(model_pb, 2),
            "current_pe": round(current_pe, 1) if current_pe is not None else None,
            "fair_pe": round(fair_pe, 1),
            "dividend_yield_pct": round(div_yield_pct, 2),
            "buyback_yield_pct": round(buyback_yield_pct, 2),
            "buyback_accretive": buyback_accretive,
            "below_book": current_pb < 1.0,
            "implied_roe_pct": round(implied_roe_pct, 2),
            "implied_ke_pct": round(implied_ke_pct, 2),
        },
        "compliance": {
            "no_ev_wacc_roic": True,
            "no_hamada_beta": True,
            "consistent_g_roe_retention": True,
            "g_term_le_rf": g_term <= rf + 1e-6,
            "regulatory_capital_checked": True,
        },
        "schedule": schedule,
        "terminal_row": {
            "bv_start_m": round(bv_n, 1),
            "roe_pct": round(term_roe_pct, 2),
            "net_income_m": round(ni_term, 1),
            "payout_ratio_pct": round(term_payout * 100.0, 1),
            "reg_cap_reinv_m": round(reinv_term, 1),
            "fcfe_payout_m": round(payout_term, 1),
            "bv_growth_pct": round(g_term_pct, 2),
            "excess_return_m": round(er_term, 1),
            "tv_er_m": round(tv_er, 1),
            "tv_payout_m": round(tv_payout, 1),
            "ke_pct": round(ke_pct, 2),
            "discount_factor": round(cum_df, 4),
            "pv_er_m": round(pv_tv_er, 1),
            "pv_payout_m": round(pv_tv_payout, 1),
        },
    }


def compute_financial_sensitivity_5x5(
    today: dict[str, Any], scenario: dict[str, Any]
) -> dict[str, Any]:
    """Build a 5x5 sensitivity grid: Cost of Equity k_e (rows) vs Terminal ROE (columns)."""
    base = compute_financial_equity_model(today, scenario)
    base_ke = float(base["ke_pct"])
    base_roe = float(base["terminal_roe_pct"])
    ke_vals = [round(max(4.5, base_ke + d), 2) for d in (-1.0, -0.5, 0.0, 0.5, 1.0)]
    roe_vals = [round(max(3.0, base_roe + d), 2) for d in (-2.0, -1.0, 0.0, 1.0, 2.0)]
    matrix: list[list[dict[str, float]]] = []
    for kv in ke_vals:
        row: list[dict[str, float]] = []
        for rv in roe_vals:
            res = compute_financial_equity_model(
                today,
                scenario,
                ke_override_pct=kv,
                term_roe_override_pct=rv,
            )
            row.append({"iv": res["intrinsic_value"], "upside_pct": res["upside_pct"]})
        matrix.append(row)
    return {
        "kind": "ke_vs_roe",
        "ke_values": ke_vals,
        "roe_values": roe_vals,
        "matrix": matrix,
    }


_FIN_TODAY_COMPARE_FIELDS: tuple[dict[str, Any], ...] = (
    {
        "field": "entity_type",
        "en": "Institution Type",
        "pl": "Typ instytucji finansowej",
        "unit": "",
        "kind": "str",
        "tol": 0.0,
    },
    {
        "field": "valuation_model",
        "en": "Primary Equity Model",
        "pl": "Główny model Equity",
        "unit": "",
        "kind": "str",
        "tol": 0.0,
    },
    {
        "field": "book_value_m",
        "en": "Book Value of Equity (BV)",
        "pl": "Wartość księgowa (BV)",
        "unit": "M",
        "kind": "rel",
        "tol": 0.05,
    },
    {
        "field": "tangible_book_value_m",
        "en": "Tangible Book Value (TBV)",
        "pl": "Wartość księgowa materialna (TBV)",
        "unit": "M",
        "kind": "rel",
        "tol": 0.06,
    },
    {
        "field": "normalized_roe_pct",
        "en": "Normalized ROE",
        "pl": "Znormalizowane ROE",
        "unit": "%",
        "kind": "abs",
        "tol": 1.25,
    },
    {
        "field": "current_capital_ratio_pct",
        "en": "Current Capital Ratio (CET1 / Solvency)",
        "pl": "Obecny współczynnik kapitałowy",
        "unit": "%",
        "kind": "abs",
        "tol": 0.8,
    },
    {
        "field": "target_capital_ratio_pct",
        "en": "Target Capital Ratio",
        "pl": "Docelowy współczynnik kapitałowy",
        "unit": "%",
        "kind": "abs",
        "tol": 0.8,
    },
    {
        "field": "excess_capital_m",
        "en": "Excess / Shortfall Capital",
        "pl": "Nadwyżka / niedobór kapitału",
        "unit": "M",
        "kind": "abs",
        "tol": 250.0,
    },
    {
        "field": "total_payout_ratio_pct",
        "en": "Total Payout Ratio (Div + Buybacks)",
        "pl": "Łączny wskaźnik wypłat",
        "unit": "%",
        "kind": "abs",
        "tol": 8.0,
    },
    {
        "field": "beta_e",
        "en": "Direct Equity Beta (β_E)",
        "pl": "Bezpośrednia beta kapitału (β_E)",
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
)


def compare_financial_today_data(
    neon_today: dict[str, Any],
    opus_today: dict[str, Any],
    yahoo_today: dict[str, Any],
) -> list[dict[str, Any]]:
    """Surface material baseline discrepancies between Neon Extra High and Opus 5.5 High."""
    diffs: list[dict[str, Any]] = []
    for spec in _FIN_TODAY_COMPARE_FIELDS:
        fk = spec["field"]
        vn = neon_today.get(fk)
        vo = opus_today.get(fk)
        vy = yahoo_today.get(fk)
        if vn is None or vo is None:
            continue
        if spec["kind"] == "str":
            is_diff = str(vn).strip().lower() != str(vo).strip().lower()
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


def _financial_dual_json_schema() -> dict[str, Any]:
    sc_schema = {
        "type": "object",
        "properties": {
            "label": {"type": "string"},
            "horizon_years": {"type": "integer"},
            "y1_roe_pct": {"type": "number"},
            "y2_roe_pct": {"type": "number"},
            "y3_roe_pct": {"type": "number"},
            "terminal_roe_pct": {"type": "number"},
            "explicit_payout_ratio_pct": {"type": "number"},
            "terminal_growth_pct": {"type": "number"},
            "target_capital_ratio_pct": {"type": "number"},
            "shortfall_lockout_years": {"type": "integer"},
            "stress_beta_adj": {"type": "number"},
            "share_dilution_pct": {"type": "number"},
            "probability_pct": {"type": "number"},
            "horizon_rationale": {"type": "string"},
            "assumptions_rationale": {"type": "string"},
            "key_drivers": {"type": "array", "items": {"type": "string"}},
        },
        "required": [
            "label",
            "horizon_years",
            "y1_roe_pct",
            "y2_roe_pct",
            "y3_roe_pct",
            "terminal_roe_pct",
            "explicit_payout_ratio_pct",
            "terminal_growth_pct",
            "probability_pct",
            "horizon_rationale",
            "assumptions_rationale",
            "key_drivers",
        ],
    }
    return {
        "type": "object",
        "properties": {
            "entity_type": {
                "type": "string",
                "enum": [
                    "commercial_bank",
                    "insurer",
                    "investment_bank_broker",
                    "balance_sheet_fintech",
                    "conglomerate_sotp",
                ],
            },
            "valuation_model": {
                "type": "string",
                "enum": ["excess_return", "ddm", "reg_fcfe", "multistage_fintech"],
            },
            "classification_gate": {
                "type": "object",
                "properties": {
                    "debt_is_raw_material": {"type": "boolean"},
                    "financial_assets_mtm": {"type": "boolean"},
                    "capital_regulated": {"type": "boolean"},
                    "capex_wc_ebit_meaningless": {"type": "boolean"},
                    "classification_rationale": {"type": "string"},
                    "model_rationale": {"type": "string"},
                },
                "required": [
                    "debt_is_raw_material",
                    "financial_assets_mtm",
                    "capital_regulated",
                    "capex_wc_ebit_meaningless",
                    "classification_rationale",
                    "model_rationale",
                ],
            },
            "today_data": {
                "type": "object",
                "properties": {
                    "current_price": {"type": "number"},
                    "market_cap_m": {"type": "number"},
                    "diluted_shares_m": {"type": "number"},
                    "book_value_m": {"type": "number"},
                    "tangible_book_value_m": {"type": "number"},
                    "net_income_ttm_m": {"type": "number"},
                    "normalized_roe_pct": {"type": "number"},
                    "current_capital_ratio_pct": {"type": "number"},
                    "target_capital_ratio_pct": {"type": "number"},
                    "capital_metric_name": {"type": "string"},
                    "rwa_m": {"type": "number"},
                    "excess_capital_m": {"type": "number"},
                    "total_payout_ratio_pct": {"type": "number"},
                    "dividend_yield_pct": {"type": "number"},
                    "beta_e": {"type": "number"},
                    "rf_pct": {"type": "number"},
                    "erp_pct": {"type": "number"},
                    "crp_pct": {"type": "number"},
                    "nim_pct": {"type": "number"},
                    "cost_of_risk_pct": {"type": "number"},
                    "npl_ratio_pct": {"type": "number"},
                    "efficiency_ratio_pct": {"type": "number"},
                    "combined_ratio_pct": {"type": "number"},
                    "fee_income_share_pct": {"type": "number"},
                    "balance_sheet_risks_note": {"type": "string"},
                    "data_notes": {"type": "string"},
                },
                "required": [
                    "current_price",
                    "market_cap_m",
                    "book_value_m",
                    "tangible_book_value_m",
                    "net_income_ttm_m",
                    "normalized_roe_pct",
                    "total_payout_ratio_pct",
                    "beta_e",
                    "rf_pct",
                    "erp_pct",
                ],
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
            "most_likely_scenario": {"type": "string", "enum": ["bear", "neutral", "bull"]},
            "probability_rationale": {"type": "string"},
            "market_gap_explanation": {"type": "string"},
            "key_risks": {"type": "array", "items": {"type": "string"}},
            "quarterly_watch_metrics": {"type": "array", "items": {"type": "string"}},
            "sources": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"title": {"type": "string"}, "url": {"type": "string"}},
                    "required": ["title", "url"],
                },
            },
        },
        "required": [
            "entity_type",
            "valuation_model",
            "classification_gate",
            "today_data",
            "scenarios",
            "most_likely_scenario",
            "probability_rationale",
            "market_gap_explanation",
            "key_risks",
            "quarterly_watch_metrics",
        ],
    }


def _normalize_single_financial_model(
    raw: dict[str, Any],
    *,
    model_id: str,
    model_label: str,
    yahoo_today: dict[str, Any],
    extra_sources: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    td_raw = raw.get("today_data") if isinstance(raw.get("today_data"), dict) else {}
    gate_raw = (
        raw.get("classification_gate") if isinstance(raw.get("classification_gate"), dict) else {}
    )

    entity_type = normalize_entity_type(
        raw.get("entity_type") or yahoo_today.get("entity_type") or "commercial_bank"
    )
    if entity_type not in EQUITY_ONLY_ENTITY_TYPES:
        entity_type = "commercial_bank"
    model_type = normalize_financial_model(
        raw.get("valuation_model") or yahoo_today.get("valuation_model"),
        entity_type=entity_type,
    )

    price = round(
        max(
            0.01,
            _safe_float(td_raw.get("current_price"))
            or float(yahoo_today.get("current_price") or 100.0),
        ),
        2,
    )
    mcap = round(
        max(
            1.0,
            _safe_float(td_raw.get("market_cap_m"))
            or float(yahoo_today.get("market_cap_m") or price * 100.0),
        ),
        1,
    )
    shares_raw = _safe_float(td_raw.get("diluted_shares_m")) or _safe_float(
        yahoo_today.get("diluted_shares_m")
    )
    shares = round(shares_raw if (shares_raw and shares_raw > 0) else (mcap / price), 3)

    bv0 = round(
        max(
            1.0,
            _safe_float(td_raw.get("book_value_m"))
            or float(yahoo_today.get("book_value_m") or mcap * 0.72),
        ),
        1,
    )
    tbv0 = round(
        max(
            1.0,
            _safe_float(td_raw.get("tangible_book_value_m"))
            or float(yahoo_today.get("tangible_book_value_m") or bv0 * 0.85),
        ),
        1,
    )
    ni_ttm = round(
        _safe_float(td_raw.get("net_income_ttm_m"))
        if td_raw.get("net_income_ttm_m") is not None
        else float(yahoo_today.get("net_income_ttm_m") or bv0 * 0.13),
        1,
    )
    norm_roe = round(
        max(
            -30.0,
            min(
                50.0,
                _safe_float(td_raw.get("normalized_roe_pct"))
                if td_raw.get("normalized_roe_pct") is not None
                else float(yahoo_today.get("normalized_roe_pct") or ((ni_ttm / bv0) * 100.0)),
            ),
        ),
        2,
    )
    cur_cap = _safe_float(td_raw.get("current_capital_ratio_pct"))
    if cur_cap is None:
        cur_cap = _safe_float(yahoo_today.get("current_capital_ratio_pct"))
    tgt_cap = _safe_float(td_raw.get("target_capital_ratio_pct"))
    if tgt_cap is None:
        tgt_cap = _safe_float(yahoo_today.get("target_capital_ratio_pct"))
    rwa_m = round(
        max(0.0, _safe_float(td_raw.get("rwa_m")) or float(yahoo_today.get("rwa_m") or 0.0)), 1
    )
    exc_cap = _safe_float(td_raw.get("excess_capital_m"))
    if exc_cap is None:
        if cur_cap is not None and tgt_cap is not None and rwa_m > 0:
            exc_cap = rwa_m * ((cur_cap - tgt_cap) / 100.0)
        else:
            exc_cap = float(yahoo_today.get("excess_capital_m") or 0.0)

    rf_pct = round(
        max(
            0.2,
            min(
                14.0, _safe_float(td_raw.get("rf_pct")) or float(yahoo_today.get("rf_pct") or 4.25)
            ),
        ),
        2,
    )
    erp_pct = round(
        max(
            2.5,
            min(
                9.0,
                _safe_float(td_raw.get("erp_pct"))
                or float(yahoo_today.get("erp_pct") or US_IMPLIED_ERP_FIN),
            ),
        ),
        2,
    )
    crp_pct = round(
        max(
            0.0,
            min(
                8.0,
                _safe_float(td_raw.get("crp_pct"))
                if td_raw.get("crp_pct") is not None
                else float(yahoo_today.get("crp_pct") or 0.0),
            ),
        ),
        2,
    )
    beta_e = round(
        max(
            0.40,
            min(
                2.60,
                _safe_float(td_raw.get("beta_e"))
                or _safe_float(td_raw.get("beta"))
                or float(yahoo_today.get("beta_e") or yahoo_today.get("beta") or 1.12),
            ),
        ),
        2,
    )
    payout_pct = round(
        max(
            0.0,
            min(
                95.0,
                _safe_float(td_raw.get("total_payout_ratio_pct"))
                if td_raw.get("total_payout_ratio_pct") is not None
                else float(yahoo_today.get("total_payout_ratio_pct") or 55.0),
            ),
        ),
        1,
    )
    div_yield = round(
        max(
            0.0,
            min(
                20.0,
                _safe_float(td_raw.get("dividend_yield_pct"))
                if td_raw.get("dividend_yield_pct") is not None
                else float(yahoo_today.get("dividend_yield_pct") or 2.5),
            ),
        ),
        2,
    )

    today_clean: dict[str, Any] = {
        "valuation_approach": "equity_only",
        "entity_type": entity_type,
        "valuation_model": model_type,
        "current_price": price,
        "market_cap_m": mcap,
        "diluted_shares_m": shares,
        "book_value_m": bv0,
        "tangible_book_value_m": tbv0,
        "net_income_ttm_m": ni_ttm,
        "normalized_roe_pct": norm_roe,
        "current_capital_ratio_pct": round(cur_cap, 2) if cur_cap is not None else None,
        "target_capital_ratio_pct": round(tgt_cap, 2) if tgt_cap is not None else None,
        "capital_metric_name": str(
            td_raw.get("capital_metric_name")
            or yahoo_today.get("capital_metric_name")
            or ("Solvency II" if entity_type == "insurer" else "CET1")
        )[:32],
        "rwa_m": rwa_m,
        "excess_capital_m": round(float(exc_cap), 1),
        "total_payout_ratio_pct": payout_pct,
        "dividend_yield_pct": div_yield,
        "beta_e": beta_e,
        "rf_pct": rf_pct,
        "erp_pct": erp_pct,
        "crp_pct": crp_pct,
        "nim_pct": _safe_float(td_raw.get("nim_pct")),
        "cost_of_risk_pct": _safe_float(td_raw.get("cost_of_risk_pct")),
        "npl_ratio_pct": _safe_float(td_raw.get("npl_ratio_pct")),
        "efficiency_ratio_pct": _safe_float(td_raw.get("efficiency_ratio_pct")),
        "combined_ratio_pct": _safe_float(td_raw.get("combined_ratio_pct")),
        "fee_income_share_pct": _safe_float(td_raw.get("fee_income_share_pct")),
        "balance_sheet_risks_note": str(td_raw.get("balance_sheet_risks_note") or "").strip()[:420],
        "data_notes": str(td_raw.get("data_notes") or "").strip()[:420],
    }

    raw_sc = raw.get("scenarios") if isinstance(raw.get("scenarios"), dict) else {}
    clean_scenarios: dict[str, dict[str, Any]] = {}
    base_h = 8 if model_type == "multistage_fintech" else 5
    ke_est = rf_pct + beta_e * erp_pct + crp_pct
    defaults_map = {
        "bear": (
            "Bearish",
            max(4, base_h - 1),
            max(4.0, norm_roe - 3.0),
            max(5.0, ke_est - 0.5),
            min(2.0, rf_pct),
        ),
        "neutral": (
            "Neutral",
            base_h,
            norm_roe,
            max(ke_est + 1.0, norm_roe * 0.92),
            min(2.8, rf_pct),
        ),
        "bull": (
            "Bullish",
            min(12, base_h + 2),
            norm_roe + 2.0,
            max(ke_est + 3.0, norm_roe + 1.0),
            min(3.5, rf_pct),
        ),
    }

    for key in ("bear", "neutral", "bull"):
        item = raw_sc.get(key) if isinstance(raw_sc.get(key), dict) else {}
        if not item and key == "neutral" and isinstance(raw_sc.get("base"), dict):
            item = raw_sc["base"]
        d_lbl, d_h, d_roe, d_troe, d_gt = defaults_map[key]
        h_raw = _safe_float(item.get("horizon_years"))
        horizon = max(3, min(15, int(round(h_raw)))) if h_raw is not None else d_h

        y1_r = round(
            max(
                -30.0,
                min(
                    50.0,
                    _safe_float(item.get("y1_roe_pct"))
                    if item.get("y1_roe_pct") is not None
                    else d_roe,
                ),
            ),
            2,
        )
        y2_r = round(
            max(
                -25.0,
                min(
                    50.0,
                    _safe_float(item.get("y2_roe_pct"))
                    if item.get("y2_roe_pct") is not None
                    else y1_r,
                ),
            ),
            2,
        )
        y3_r = round(
            max(
                -20.0,
                min(
                    48.0,
                    _safe_float(item.get("y3_roe_pct"))
                    if item.get("y3_roe_pct") is not None
                    else y2_r,
                ),
            ),
            2,
        )
        t_roe = round(
            max(
                3.0,
                min(
                    42.0,
                    _safe_float(item.get("terminal_roe_pct"))
                    if item.get("terminal_roe_pct") is not None
                    else d_troe,
                ),
            ),
            2,
        )
        gt = round(
            max(
                0.0,
                min(
                    rf_pct,
                    _safe_float(item.get("terminal_growth_pct"))
                    if item.get("terminal_growth_pct") is not None
                    else d_gt,
                ),
            ),
            2,
        )
        pay_raw = _safe_float(item.get("explicit_payout_ratio_pct"))
        pay_c = round(
            max(0.0, min(95.0, pay_raw if pay_raw is not None else payout_pct)),
            1,
        )
        lock_y = max(
            0, min(6, int(round(float(_safe_float(item.get("shortfall_lockout_years")) or 0))))
        )
        stress_b = round(
            max(0.0, min(0.8, float(_safe_float(item.get("stress_beta_adj")) or 0.0))), 2
        )
        dilut = round(
            max(0.0, min(40.0, float(_safe_float(item.get("share_dilution_pct")) or 0.0))), 1
        )
        prob_raw = _safe_float(item.get("probability_pct"))
        prob_c = max(
            0.0,
            min(
                100.0,
                prob_raw
                if prob_raw is not None
                else {"bear": 25.0, "neutral": 50.0, "bull": 25.0}[key],
            ),
        )

        sc_obj: dict[str, Any] = {
            "label": str(item.get("label") or d_lbl),
            "entity_type": entity_type,
            "valuation_model": model_type,
            "horizon_years": horizon,
            "y1_roe_pct": y1_r,
            "y2_roe_pct": y2_r,
            "y3_roe_pct": y3_r,
            "terminal_roe_pct": t_roe,
            "explicit_payout_ratio_pct": pay_c,
            "terminal_growth_pct": gt,
            "target_capital_ratio_pct": _safe_float(item.get("target_capital_ratio_pct"))
            or tgt_cap,
            "shortfall_lockout_years": lock_y,
            "stress_beta_adj": stress_b,
            "share_dilution_pct": dilut,
            "probability_pct": round(prob_c, 1),
            "horizon_rationale": str(item.get("horizon_rationale") or "").strip()[:480],
            "assumptions_rationale": str(item.get("assumptions_rationale") or "").strip()[:560],
            "key_drivers": [
                str(x).strip()[:160] for x in (item.get("key_drivers") or [])[:4] if str(x).strip()
            ],
        }
        val = compute_financial_equity_model(today_clean, sc_obj)
        sc_obj["valuation"] = {
            k: v for k, v in val.items() if k not in ("schedule", "terminal_row")
        }
        clean_scenarios[key] = sc_obj

    # Normalize probabilities to sum strictly to 100%
    p_sum = sum(float(clean_scenarios[k]["probability_pct"]) for k in ("bear", "neutral", "bull"))
    if p_sum <= 0:
        for k, dv in (("bear", 25.0), ("neutral", 50.0), ("bull", 25.0)):
            clean_scenarios[k]["probability_pct"] = dv
    else:
        scaled = {
            k: round((float(clean_scenarios[k]["probability_pct"]) / p_sum) * 100.0, 1)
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

    sensitivity = compute_financial_sensitivity_5x5(today_clean, clean_scenarios["neutral"])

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

    neu_val = clean_scenarios["neutral"]["valuation"]
    return {
        "id": model_id,
        "label": model_label,
        "valuation_approach": "equity_only",
        "entity_type": entity_type,
        "valuation_model": model_type,
        "classification_gate": {
            "debt_is_raw_material": bool(gate_raw.get("debt_is_raw_material", True)),
            "financial_assets_mtm": bool(gate_raw.get("financial_assets_mtm", True)),
            "capital_regulated": bool(gate_raw.get("capital_regulated", True)),
            "capex_wc_ebit_meaningless": bool(gate_raw.get("capex_wc_ebit_meaningless", True)),
            "classification_rationale": str(gate_raw.get("classification_rationale") or "").strip()[
                :480
            ],
            "model_rationale": str(gate_raw.get("model_rationale") or "").strip()[:480],
        },
        "today_data": today_clean,
        "ke_pct": neu_val["ke_pct"],
        "cross_check": neu_val["cross_check"],
        "compliance": neu_val["compliance"],
        "scenarios": clean_scenarios,
        "most_likely_scenario": ml_raw,
        "probability_rationale": str(raw.get("probability_rationale") or "").strip()[:520],
        "market_gap_explanation": str(raw.get("market_gap_explanation") or "").strip()[:480],
        "key_risks": [
            str(x).strip()[:200] for x in (raw.get("key_risks") or [])[:4] if str(x).strip()
        ],
        "quarterly_watch_metrics": [
            str(x).strip()[:160]
            for x in (raw.get("quarterly_watch_metrics") or [])[:3]
            if str(x).strip()
        ],
        "sensitivity": sensitivity,
        "sources": sources,
    }


def compute_financial_consensus(
    models: list[dict[str, Any]], current_price: float
) -> dict[str, Any]:
    """Cross-model Bear/Neutral/Bull consensus averages and probability-weighted expected IV."""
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
        ml = str(m.get("most_likely_scenario") or "neutral").strip().lower()
        if ml not in ("bear", "neutral", "bull"):
            ml = "neutral"
        ml_prob = round(float((sc_map.get(ml) or {}).get("probability_pct") or 50.0), 1)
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


def generate_financial_dual_ai(
    fin_inputs: dict[str, Any],
    *,
    radar_item: dict[str, Any] | None = None,
    language: str = "en",
    api_key: str | None = None,
    provider: str | None = None,
    models: tuple[tuple[str, str], ...] = SOFT_ANALYSIS_DUAL_MODELS,
    timeout: int = 360,
) -> dict[str, Any]:
    """Run BOTH Gemini 4 Neon Extra High and Claude Opus 5.5 High on Financial Institution Equity Valuation."""
    active_provider = resolve_provider(provider) if (provider or not api_key) else "gemini_api"
    is_pl = str(language).lower().startswith("pl")
    lang_code = "pl" if is_pl else "en"
    saved_at, saved_date = _now_warsaw_stamp()

    sym = str(fin_inputs.get("symbol") or "").strip().upper()
    cname = str(fin_inputs.get("company_name") or sym).strip()
    domain = str(fin_inputs.get("domain") or "").strip()
    ccy = str(fin_inputs.get("currency") or "USD").upper()
    c_code = str(fin_inputs.get("country_code") or "US").upper()

    price = max(0.01, float(_safe_float(fin_inputs.get("current_price")) or 100.0))
    mcap = max(
        1.0,
        float(
            _safe_float(fin_inputs.get("market_cap_m"))
            or (price * float(_safe_float(fin_inputs.get("diluted_shares_m")) or 100.0))
        ),
    )
    shares = round(mcap / price, 3)

    gate_hint = classify_financial_institution(
        sector=str(fin_inputs.get("sector") or ""),
        industry=str(fin_inputs.get("industry") or ""),
        company_name=cname,
        symbol=sym,
    )
    entity_init = normalize_entity_type(fin_inputs.get("entity_type") or gate_hint["entity_type"])
    if entity_init not in EQUITY_ONLY_ENTITY_TYPES:
        entity_init = "commercial_bank"
    model_init = normalize_financial_model(
        fin_inputs.get("valuation_model") or gate_hint["recommended_model"],
        entity_type=entity_init,
    )

    bv0 = round(float(_safe_float(fin_inputs.get("book_value_m")) or mcap * 0.72), 1)
    tbv0 = round(float(_safe_float(fin_inputs.get("tangible_book_value_m")) or bv0 * 0.85), 1)
    ni0 = round(float(_safe_float(fin_inputs.get("net_income_ttm_m")) or bv0 * 0.13), 1)
    roe0 = round(
        float(
            _safe_float(fin_inputs.get("normalized_roe_pct"))
            or _safe_float(fin_inputs.get("roe_ttm_pct"))
            or (ni0 / max(1.0, bv0) * 100.0)
        ),
        2,
    )

    yahoo_today: dict[str, Any] = {
        "valuation_approach": "equity_only",
        "entity_type": entity_init,
        "valuation_model": model_init,
        "current_price": round(price, 2),
        "market_cap_m": round(mcap, 1),
        "diluted_shares_m": shares,
        "book_value_m": bv0,
        "tangible_book_value_m": tbv0,
        "net_income_ttm_m": ni0,
        "normalized_roe_pct": roe0,
        "current_capital_ratio_pct": _safe_float(fin_inputs.get("current_capital_ratio_pct")),
        "target_capital_ratio_pct": _safe_float(fin_inputs.get("target_capital_ratio_pct")),
        "capital_metric_name": str(
            fin_inputs.get("capital_metric_name")
            or ("Solvency II" if entity_init == "insurer" else "CET1")
        ),
        "rwa_m": round(float(_safe_float(fin_inputs.get("rwa_m")) or 0.0), 1),
        "excess_capital_m": round(float(_safe_float(fin_inputs.get("excess_capital_m")) or 0.0), 1),
        "total_payout_ratio_pct": round(
            float(_safe_float(fin_inputs.get("total_payout_ratio_pct")) or 55.0), 1
        ),
        "dividend_yield_pct": round(
            float(_safe_float(fin_inputs.get("dividend_yield_pct")) or 2.5), 2
        ),
        "beta_e": round(
            float(
                _safe_float(fin_inputs.get("beta_e")) or _safe_float(fin_inputs.get("beta")) or 1.12
            ),
            2,
        ),
        "rf_pct": round(float(_safe_float(fin_inputs.get("rf_pct")) or 4.25), 2),
        "erp_pct": round(float(_safe_float(fin_inputs.get("erp_pct")) or US_IMPLIED_ERP_FIN), 2),
        "crp_pct": round(float(_safe_float(fin_inputs.get("crp_pct")) or 0.0), 2),
    }

    lang_rule = (
        "Write 100% of every text field (classification_rationale, model_rationale, label, horizon_rationale, "
        "assumptions_rationale, probability_rationale, market_gap_explanation, balance_sheet_risks_note, data_notes, "
        "key_drivers, key_risks, quarterly_watch_metrics) in crisp, natural Polish (Polski)."
        if is_pl
        else "Write 100% of every text field in crisp, institutional English."
    )

    context_payload: dict[str, Any] = {
        "symbol": sym,
        "company_name": cname,
        "sector": fin_inputs.get("sector"),
        "industry": fin_inputs.get("industry"),
        "currency": ccy,
        "country": c_code,
        "yahoo_reference_today_data": yahoo_today,
    }
    if radar_item:
        context_payload["analyst_radar"] = {
            "consensus": radar_item.get("consensus"),
            "target_mean": radar_item.get("target_mean"),
        }

    prompt_text = (
        "You are an independent institutional fundamental analyst specializing in equity valuation of financial institutions "
        "(commercial banks, insurers, investment banks/brokers, credit fintechs/neobanks, and financial conglomerates).\n"
        "Use ONLY search_web (at most 2 quick, targeted searches) to independently verify latest Book Value (BV), "
        "Tangible Book Value (TBV), diluted shares, Net Income, through-the-cycle normalized ROE, regulatory capital "
        "ratios (CET1 / Tier 1 / RWA for banks, Solvency II / RBC for insurers) vs management target, total payout ratio "
        "(dividends + net buybacks), direct bottom-up equity beta (beta_E), risk-free rate in valuation currency, and "
        "key balance-sheet risks (e.g. HTM unrealized bond losses, CRE concentration, derivatives).\n"
        "NEVER call browser tools, read_url_content, subagents, or local file tools.\n\n"
        "HARD PROHIBITIONS (STRICTLY ENFORCED):\n"
        "- NEVER use Enterprise Value (EV), EV/EBITDA, EV/EBIT, EV/Sales, WACC, ROIC, or corporate FCFF.\n"
        "- NEVER compute classic FCFE from CapEx - D&A and delta Non-cash Working Capital.\n"
        "- NEVER unlever or relever beta using D/E (Hamada formula does not apply to financial institutions); "
        "always estimate bottom-up direct equity beta beta_E from comparable peers with similar business mix "
        "(retail banking has lower beta than investment banking/trading).\n\n"
        "METHODOLOGY STEPS:\n"
        "1. Classification Gate: confirm the 4 criteria (debt/deposits/reserves as operational raw material, "
        "mark-to-market/amortized financial assets & liabilities, capital regulation, meaningless CapEx/WC/EBIT), "
        "classify 'entity_type', and choose the primary Equity model ('excess_return', 'ddm', 'reg_fcfe', or "
        "'multistage_fintech').\n"
        "2. Normalize earnings through the credit/underwriting cycle (do not extrapolate peak or trough LLP/credit costs "
        "or one-off trading windfalls into perpetuity). Report excess/shortfall regulatory capital vs target.\n"
        "3. Cost of equity via CAPM: k_e = R_f + beta_E * ERP + CRP. If undercapitalized, reflect insolvency/dilution risk "
        "via 'stress_beta_adj', 'shortfall_lockout_years', or 'share_dilution_pct'.\n"
        "4. Build 3 distinct scenarios ('bear', 'neutral', 'bull') with consistent g = Retention * ROE, terminal_growth_pct <= rf_pct, "
        "and Terminal Payout = 1 - g_term / ROE_term. If no durable moat exists in perpetuity, anchor terminal_roe_pct near k_e "
        "(fair P/B -> 1.0); justify any sustained ROE_term > k_e or < k_e.\n"
        "5. Assign scenario probabilities summing strictly to 100%, pick 'most_likely_scenario', explain the valuation gap "
        "versus current market P/B (implied ROE / implied k_e), list 2-3 core risks, and specify 2-3 quarterly metrics to monitor.\n"
        "6. Never fabricate missing figures; use conservative benchmark estimates and document any data gap in 'data_notes'.\n"
        f"7. {lang_rule}\n\n"
        f"COMPANY_CONTEXT:\n{json.dumps(context_payload, ensure_ascii=False, separators=(',', ':'))}"
    )

    schema = _financial_dual_json_schema()

    def _run_one(model_id: str, model_label: str, delay_s: float = 0.0) -> dict[str, Any]:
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
            return _normalize_single_financial_model(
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
        return _normalize_single_financial_model(
            parsed,
            model_id=used_m,
            model_label=used_m,
            yahoo_today=yahoo_today,
        )

    if active_provider != "agy" or len(models) < 2:
        single = _run_one(resolve_model(None), resolve_model(None), 0.0)
        return {
            "symbol": sym,
            "company_name": cname,
            "domain": domain,
            "currency": ccy,
            "valuation_approach": "equity_only",
            "entity_type": single["entity_type"],
            "valuation_model": single["valuation_model"],
            "language": lang_code,
            "saved_at": saved_at,
            "saved_date": saved_date,
            "model": single["label"],
            "models": [single],
            "today_discrepancies": [],
            "yahoo_today": yahoo_today,
            "consensus_today": single["today_data"],
            "consensus_summary": compute_financial_consensus([single], price),
            "warnings": [],
        }

    (ma_id, ma_lbl), (mb_id, mb_lbl) = models[0], models[1]
    res_a: dict[str, Any] | None = None
    res_b: dict[str, Any] | None = None
    err_a: str | None = None
    err_b: str | None = None

    with ThreadPoolExecutor(max_workers=2) as pool:
        fa = pool.submit(_run_one, ma_id, ma_lbl, 0.0)
        fb = pool.submit(_run_one, mb_id, mb_lbl, 0.5)
        try:
            res_a = fa.result()
        except Exception as exc:
            err_a = str(exc)
        try:
            res_b = fb.result()
        except Exception as exc:
            err_b = str(exc)

    if res_a is None and res_b is not None:
        try:
            res_a = _run_one(ma_id, ma_lbl, 0.0)
            err_a = None
        except Exception as exc:
            err_a = str(exc)
    elif res_b is None and res_a is not None:
        try:
            res_b = _run_one(mb_id, mb_lbl, 0.0)
            err_b = None
        except Exception as exc:
            err_b = str(exc)

    if res_a is None and res_b is None:
        raise RuntimeError(
            f"Both financial valuation models failed ({ma_lbl}: {err_a}; {mb_lbl}: {err_b})."
        )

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
        compare_financial_today_data(res_a["today_data"], res_b["today_data"], yahoo_today)
        if (res_a is not None and res_b is not None)
        else []
    )
    consensus_today = dict(model_results[0]["today_data"])
    if res_a is not None and res_b is not None:
        for fk in (
            "current_price",
            "market_cap_m",
            "diluted_shares_m",
            "book_value_m",
            "tangible_book_value_m",
            "net_income_ttm_m",
            "normalized_roe_pct",
            "current_capital_ratio_pct",
            "target_capital_ratio_pct",
            "rwa_m",
            "excess_capital_m",
            "total_payout_ratio_pct",
            "dividend_yield_pct",
            "beta_e",
            "rf_pct",
            "erp_pct",
            "crp_pct",
        ):
            va = _safe_float(res_a["today_data"].get(fk))
            vb = _safe_float(res_b["today_data"].get(fk))
            if va is not None and vb is not None:
                dec = (
                    2
                    if fk
                    in (
                        "beta_e",
                        "rf_pct",
                        "erp_pct",
                        "crp_pct",
                        "current_price",
                        "normalized_roe_pct",
                        "dividend_yield_pct",
                    )
                    else 1
                )
                consensus_today[fk] = round((va + vb) / 2.0, dec)

    return {
        "symbol": sym,
        "company_name": cname,
        "domain": domain,
        "currency": ccy,
        "valuation_approach": "equity_only",
        "entity_type": model_results[0]["entity_type"],
        "valuation_model": model_results[0]["valuation_model"],
        "language": lang_code,
        "saved_at": saved_at,
        "saved_date": saved_date,
        "model": " + ".join(m["label"] for m in model_results),
        "models": model_results,
        "today_discrepancies": discrepancies,
        "yahoo_today": yahoo_today,
        "consensus_today": consensus_today,
        "consensus_summary": compute_financial_consensus(model_results, price),
        "warnings": warnings,
    }


def build_demo_dual_financial_valuation(
    *,
    symbol: str,
    company_name: str,
    currency: str,
    current_price: float,
    diluted_shares_m: float = 2850.0,
    entity_type: str = "commercial_bank",
    language: str = "en",
) -> dict[str, Any]:
    """Deterministic offline Dual-Model Equity Valuation for synthetic demo financial holdings (e.g. JPM.US)."""
    is_pl = str(language).lower().startswith("pl")
    px = round(max(1.0, float(current_price)), 2)
    mcap = round(px * diluted_shares_m, 1)
    # Calibrate synthetic BV so P/B sits cleanly around ~1.55x for a high-ROE franchise bank
    bv0 = round(mcap / 1.58, 1)
    tbv0 = round(bv0 * 0.84, 1)
    rwa = round(bv0 * 5.2, 1)
    cur_cet1 = 15.2
    tgt_cet1 = 13.5
    exc_cap = round(rwa * ((cur_cet1 - tgt_cet1) / 100.0), 1)
    ni0 = round(bv0 * 0.155, 1)

    yahoo_today: dict[str, Any] = {
        "valuation_approach": "equity_only",
        "entity_type": entity_type,
        "valuation_model": "excess_return",
        "current_price": px,
        "market_cap_m": mcap,
        "diluted_shares_m": diluted_shares_m,
        "book_value_m": bv0,
        "tangible_book_value_m": tbv0,
        "net_income_ttm_m": ni0,
        "normalized_roe_pct": 15.0,
        "current_capital_ratio_pct": cur_cet1,
        "target_capital_ratio_pct": tgt_cet1,
        "capital_metric_name": "CET1",
        "rwa_m": rwa,
        "excess_capital_m": exc_cap,
        "total_payout_ratio_pct": 62.0,
        "dividend_yield_pct": 2.35,
        "beta_e": 1.08,
        "rf_pct": 4.25,
        "erp_pct": US_IMPLIED_ERP_FIN,
        "crp_pct": 0.0,
        "nim_pct": 2.68,
        "cost_of_risk_pct": 0.58,
        "npl_ratio_pct": 0.82,
        "efficiency_ratio_pct": 53.4,
        "fee_income_share_pct": 46.0,
    }

    neon_today = dict(yahoo_today)
    opus_today = dict(yahoo_today)
    neon_today["normalized_roe_pct"] = 15.6
    opus_today["normalized_roe_pct"] = 14.1
    opus_today["beta_e"] = 1.24

    neon_raw = {
        "entity_type": entity_type,
        "valuation_model": "excess_return",
        "classification_gate": {
            "debt_is_raw_material": True,
            "financial_assets_mtm": True,
            "capital_regulated": True,
            "capex_wc_ebit_meaningless": True,
            "classification_rationale": (
                "Depozyty i zobowiązania finansowe stanowią surowiec operacyjny banku, bilans jest regulowany wymogami CET1/Basel III, a wyodrębnienie CapEx/WC/EBIT nie ma sensu ekonomicznego — wyłączono EV, WACC, ROIC i klasyczny FCFF."
                if is_pl
                else "Deposits and funding liabilities are operational raw materials under Basel III CET1 capital rules; separating CapEx, non-cash WC, and EBIT is economically meaningless, so EV, WACC, ROIC, and corporate FCFF are strictly prohibited."
            ),
            "model_rationale": (
                "Excess Return Model (z weryfikacją przez Regulacyjny FCFE) bezpośrednio wycenia premię ROE ponad koszt kapitału własnego k_e oraz jawnie uwzględnia nadwyżkę kapitału CET1 ponad cel 13,5%."
                if is_pl
                else "Excess Return Model (cross-checked via Regulatory FCFE) directly values the durable ROE spread above k_e while explicitly isolating surplus CET1 capital above the 13.5% target."
            ),
        },
        "today_data": {
            **neon_today,
            "balance_sheet_risks_note": (
                "Umiarkowana ekspozycja na biurowe CRE; portfel obligacji HTM pokryty wysokim buforem płynności i dodatnią luką depozytową."
                if is_pl
                else "Manageable office CRE exposure; HTM securities duration cushioned by sticky core deposit franchise and 15.2% CET1."
            ),
            "data_notes": (
                "Znormalizowane ROE 15,6% po uśrednieniu kosztów ryzyka kredytowego (0,58% kredytów) przez pełny cykl."
                if is_pl
                else "Normalized 15.6% ROE using through-the-cycle credit loss provisioning (58 bps) rather than trough reserves."
            ),
        },
        "scenarios": {
            "bear": {
                "label": "Bearish",
                "horizon_years": 5,
                "y1_roe_pct": 12.2,
                "y2_roe_pct": 11.8,
                "y3_roe_pct": 11.5,
                "terminal_roe_pct": 11.0,
                "explicit_payout_ratio_pct": 52.0,
                "terminal_growth_pct": 2.2,
                "stress_beta_adj": 0.12,
                "probability_pct": 20.0,
                "horizon_rationale": (
                    "5-letni cykl kompresji NIM i wyższych odpisów kredytowych (LLP ~0,95%) sprowadza ROE bliżej k_e."
                    if is_pl
                    else "A 5-year credit and NIM downcycle (LLP ~95 bps) compresses ROE toward k_e."
                ),
                "assumptions_rationale": (
                    "Słabsza dynamika akcji kredytowej, wyższe koszty ryzyka oraz bardziej rygorystyczne bufory kapitałowe ograniczają skupy akcji."
                    if is_pl
                    else "Softer loan demand, normalized-high credit losses, and tighter capital buffers reduce buybacks."
                ),
                "key_drivers": (
                    ["Wzrost odpisów na portfel kart i CRE", "Kompresja marży odsetkowej (NIM)"]
                    if is_pl
                    else ["Higher card and CRE charge-offs", "Net interest margin compression"]
                ),
            },
            "neutral": {
                "label": "Neutral",
                "horizon_years": 6,
                "y1_roe_pct": 15.4,
                "y2_roe_pct": 14.8,
                "y3_roe_pct": 14.4,
                "terminal_roe_pct": 13.8,
                "explicit_payout_ratio_pct": 64.0,
                "terminal_growth_pct": 2.8,
                "probability_pct": 55.0,
                "horizon_rationale": (
                    "6-letnia ścieżka normalizacji NII przy utrzymaniu ponadprzeciętnej efektywności kosztowej i silnego segmentu prowizyjnego."
                    if is_pl
                    else "6-year NII normalization glidepath supported by scale efficiency and diversified fee businesses."
                ),
                "assumptions_rationale": (
                    "Trwała przewaga kosztu finansowania depozytów i skala bankowości korporacyjnej wspierają terminalne ROE ~13,8% (powyżej k_e ~8,8%)."
                    if is_pl
                    else "Low-cost core deposit scale and fee mix sustain a durable 13.8% terminal ROE spread over k_e (~8.8%)."
                ),
                "key_drivers": (
                    [
                        "Utrzymanie niskiego kosztu depozytów",
                        "Zdyscyplinowany zwrot nadwyżki CET1 (dywidendy + skupy)",
                    ]
                    if is_pl
                    else ["Low-cost deposit moat", "Disciplined surplus CET1 capital return"]
                ),
            },
            "bull": {
                "label": "Bullish",
                "horizon_years": 7,
                "y1_roe_pct": 16.5,
                "y2_roe_pct": 16.2,
                "y3_roe_pct": 15.8,
                "terminal_roe_pct": 15.2,
                "explicit_payout_ratio_pct": 68.0,
                "terminal_growth_pct": 3.2,
                "probability_pct": 25.0,
                "horizon_rationale": (
                    "7-letni horyzont uwzględnia wzrost udziału w rynku bankowości inwestycyjnej i zarządzania majątkiem przy łagodnym cyklu kredytowym."
                    if is_pl
                    else "7-year runway reflects market-share gains in wealth and IB fees alongside benign credit losses."
                ),
                "assumptions_rationale": (
                    "Wyższy udział stabilnych prowizji i dźwignia technologiczna obniżają efficiency ratio poniżej 51%."
                    if is_pl
                    else "Rising fee-income mix and tech scale push efficiency ratio below 51%."
                ),
                "key_drivers": (
                    [
                        "Odbicie opłat M&A i Asset Management",
                        "Wyższa efektywność operacyjna i niskie NPL",
                    ]
                    if is_pl
                    else [
                        "Rebound in IB and Asset Management fees",
                        "Operating leverage and low NPLs",
                    ]
                ),
            },
        },
        "most_likely_scenario": "neutral",
        "probability_rationale": (
            "Scenariusz bazowy (55%) najlepiej równoważy cykliczną normalizację marży odsetkowej z trwałą przewagą skali i nadwyżką kapitału CET1."
            if is_pl
            else "Base case (55%) best balances cyclical NIM normalization with durable deposit scale and excess CET1 capital."
        ),
        "market_gap_explanation": (
            "Kurs rynkowy implikuje konserwatywniejsze długoterminowe ROE lub wyższe dyskonto na cykl kredytowy względem znormalizowanej rentowności kapitału."
            if is_pl
            else "Market P/B prices in more cautious through-the-cycle ROE and credit normalization relative to franchise profitability."
        ),
        "key_risks": (
            [
                "Głębsza recesja podnosząca koszty ryzyka kredytowego (LLP) powyżej 1,1%",
                "Zaostrzenie wymogów kapitałowych ograniczające skupy akcji własnych",
                "Szybsza migracja depozytów nieoprocentowanych do droższego finansowania",
            ]
            if is_pl
            else [
                "Recessionary spike in credit loss provisions (LLP > 110 bps)",
                "Stricter final capital rules constraining buyback capacity",
                "Faster deposit beta repricing compressing net interest margin",
            ]
        ),
        "quarterly_watch_metrics": (
            [
                "Marża odsetkowa (NIM) i koszt depozytów",
                "Koszt ryzyka kredytowego (LLP / kredyty) oraz wskaźnik NPL",
                "Współczynnik CET1 względem celu i tempo skupu akcji",
            ]
            if is_pl
            else [
                "Net Interest Margin (NIM) and deposit beta trajectory",
                "Credit loss provisions (LLP / loans) and NPL coverage",
                "CET1 ratio vs management target and net buyback pace",
            ]
        ),
        "sources": [
            {"title": f"{company_name} — Pillar 3 Capital & Form 10-K (Demo)", "url": ""},
            {"title": "Global Banking Sector Direct Equity Beta & ERP Benchmark (Demo)", "url": ""},
        ],
    }

    opus_raw = {
        "entity_type": entity_type,
        "valuation_model": "excess_return",
        "classification_gate": dict(neon_raw["classification_gate"]),
        "today_data": {
            **opus_today,
            "balance_sheet_risks_note": (
                "Część zysków z tradingu i bankowości inwestycyjnej podnosi bezpośrednią betę kapitału (1,24) ponad czysto detaliczne banki."
                if is_pl
                else "Trading and investment banking mix justifies a higher bottom-up direct equity beta (1.24) than pure retail banks."
            ),
            "data_notes": (
                "Konserwatywniejsze znormalizowane ROE (14,1%) przy pełnym uwzględnieniu wyższych rezerw cyklicznych i bety 1,24."
                if is_pl
                else "Conservative through-the-cycle ROE (14.1%) incorporating full credit normalization and 1.24 direct equity beta."
            ),
        },
        "scenarios": {
            "bear": {
                "label": "Bearish",
                "horizon_years": 5,
                "y1_roe_pct": 11.4,
                "y2_roe_pct": 10.9,
                "y3_roe_pct": 10.5,
                "terminal_roe_pct": 10.2,
                "explicit_payout_ratio_pct": 48.0,
                "terminal_growth_pct": 2.0,
                "stress_beta_adj": 0.15,
                "probability_pct": 25.0,
                "horizon_rationale": (
                    "W recesji 5-letni okres podwyższonego kosztu ryzyka redukuje nadwyżkę ROE ponad k_e blisko zera (P/B → 1,0)."
                    if is_pl
                    else "Recessionary credit cycle erodes excess ROE spread near zero over 5 years (fair P/B -> 1.0x)."
                ),
                "assumptions_rationale": (
                    "Konserwatywne założenie normalizacji NIM, wyższej bety rynkowej i ostrożniejszych wypłat kapitału."
                    if is_pl
                    else "Conservative NIM compression, higher market beta, and cautious capital distributions."
                ),
                "key_drivers": (
                    ["Wyższe rezerwy na kredyty komercyjne", "Spadek przychodów z tradingu"]
                    if is_pl
                    else ["Higher commercial credit reserves", "Lower trading fee volumes"]
                ),
            },
            "neutral": {
                "label": "Neutral",
                "horizon_years": 5,
                "y1_roe_pct": 14.3,
                "y2_roe_pct": 13.8,
                "y3_roe_pct": 13.4,
                "terminal_roe_pct": 13.0,
                "explicit_payout_ratio_pct": 60.0,
                "terminal_growth_pct": 2.6,
                "probability_pct": 55.0,
                "horizon_rationale": (
                    "5-letnia ścieżka zbieżności do stabilnego, powtarzalnego ROE 13,0% z pełną spójnością g = retencja × ROE."
                    if is_pl
                    else "5-year convergence to sustainable 13.0% ROE maintaining strict g = retention * ROE consistency."
                ),
                "assumptions_rationale": (
                    "Wyższa bezpośrednia beta kapitału (1,24 → k_e ~9,5%) równoważy silną rentowność franczyzy i nadwyżkę CET1."
                    if is_pl
                    else "Higher direct equity beta (1.24 -> k_e ~9.5%) balances franchise ROE durability and surplus CET1."
                ),
                "key_drivers": (
                    ["Stabilne opłaty z wealth management", "Spójna polityka dywidend i skupów"]
                    if is_pl
                    else [
                        "Recurring wealth management fees",
                        "Consistent dividend and buyback policy",
                    ]
                ),
            },
            "bull": {
                "label": "Bullish",
                "horizon_years": 6,
                "y1_roe_pct": 15.5,
                "y2_roe_pct": 15.2,
                "y3_roe_pct": 14.9,
                "terminal_roe_pct": 14.5,
                "explicit_payout_ratio_pct": 65.0,
                "terminal_growth_pct": 3.0,
                "probability_pct": 20.0,
                "horizon_rationale": (
                    "6 lat ponadprzeciętnego ROE przy utrzymaniu silnej bazy depozytowej i wysokiego zwrotu z segmentu CIB."
                    if is_pl
                    else "6 years of elevated ROE on resilient deposit spreads and strong corporate & investment banking returns."
                ),
                "assumptions_rationale": (
                    "Umiarkowane koszty ryzyka i efektywne wykorzystanie nadwyżki kapitału utrzymują trwałą premię P/B."
                    if is_pl
                    else "Benign credit losses and efficient surplus capital deployment sustain a durable P/B premium."
                ),
                "key_drivers": (
                    ["Silna generacja kapitału organicznego", "Ekspansja marży prowizyjnej"]
                    if is_pl
                    else ["Strong organic capital generation", "Fee margin expansion"]
                ),
            },
        },
        "most_likely_scenario": "neutral",
        "probability_rationale": (
            "Bazowy scenariusz (55%) uwzględnia realistyczną normalizację stóp procentowych i wyższą wagę ryzyka cyklicznego (Bear 25%)."
            if is_pl
            else "Base scenario (55%) accounts for realistic rate normalization with a prudent 25% Bear weight for credit cycles."
        ),
        "market_gap_explanation": (
            "Przy wyższym koszcie kapitału k_e (9,5%) wycena rynkowa pozostaje blisko wartości wewnętrznej, z niewielkim marginesem bezpieczeństwa."
            if is_pl
            else "At a 9.5% cost of equity reflecting IB exposure, market P/B sits close to intrinsic value with modest margin of safety."
        ),
        "key_risks": neon_raw["key_risks"],
        "quarterly_watch_metrics": neon_raw["quarterly_watch_metrics"],
        "sources": [
            {"title": f"{company_name} — Cycle Credit Loss & ROE Study (Demo)", "url": ""},
            {"title": "Peer Bank P/B vs ROE Regression Benchmark (Demo)", "url": ""},
        ],
    }

    m_neon = _normalize_single_financial_model(
        neon_raw,
        model_id="gemini-4-neon-xhigh",
        model_label="Gemini 4 Neon Extra High",
        yahoo_today=yahoo_today,
    )
    m_opus = _normalize_single_financial_model(
        opus_raw,
        model_id="claude-opus-5-5-high",
        model_label="Claude Opus 5.5 High",
        yahoo_today=yahoo_today,
    )
    diffs = compare_financial_today_data(m_neon["today_data"], m_opus["today_data"], yahoo_today)
    return {
        "entry_id": f"dcf_{symbol}_demo_fin",
        "symbol": symbol,
        "company_name": company_name,
        "domain": "",
        "currency": currency,
        "valuation_approach": "equity_only",
        "entity_type": entity_type,
        "valuation_model": "excess_return",
        "language": "pl" if is_pl else "en",
        "saved_at": "2026-11-06 18:00 CET",
        "saved_date": "2026-11-06",
        "model": "Gemini 4 Neon Extra High + Claude Opus 5.5 High",
        "models": [m_neon, m_opus],
        "today_discrepancies": diffs,
        "yahoo_today": yahoo_today,
        "consensus_today": yahoo_today,
        "consensus_summary": compute_financial_consensus([m_neon, m_opus], px),
        "warnings": [],
    }
