"""Optional BYOK AI portfolio advisor powered by Google Gemini (default: gemini-4-hydrogen).

Security model:
- API keys are never hardcoded, never committed, and never written into generated HTML reports.
- Keys are loaded only at runtime from explicit arguments, environment variables, local ``.env``,
  or user-local ``ai_config.json`` under ``app_writable_root()``.
- Offline demo mode renders a deterministic chat preview with zero network calls.
- Free-tier quota guardrails minimize token footprint and cap retries to protect RPM/TPM/RPD limits.
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import requests

from stock_portfolio_tracker.agy_bridge import (
    DEFAULT_AGY_MODEL,
    agy_status,
    find_agy_executable,
    run_agy_prompt,
)
from stock_portfolio_tracker.enrichment import finnhub_config_status, summarize_radar_for_ai
from stock_portfolio_tracker.paths import app_writable_root, is_frozen

if TYPE_CHECKING:
    from stock_portfolio_tracker.report import ReportData

DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

AVAILABLE_GEMINI_MODELS: tuple[dict[str, str], ...] = (
    {
        "id": "gemini-4-hydrogen",
        "label": "Gemini 4 Hydrogen",
        "badge": "Recommended",
    },
    {
        "id": "gemini-3.8-flash",
        "label": "Gemini 3.8 Flash",
        "badge": "Fast",
    },
    {
        "id": "gemini-3.5-flash-lite",
        "label": "Gemini 3.5 Flash-Lite",
        "badge": "Light",
    },
    {
        "id": "gemma-4-31b-it",
        "label": "Gemma 4 31B IT",
        "badge": "Open weights",
    },
)

_KEY_ENV_NAMES = ("google_api_key", "gemini_api_key")
_MODEL_ENV_NAMES = ("gemini_model", "google_ai_model")

_ANALYSIS_RESPONSE_SCHEMA: dict[str, Any] = {
    "type": "OBJECT",
    "properties": {
        "portfolio_archetype": {"type": "STRING"},
        "risk_profile": {"type": "STRING"},
        "executive_summary": {"type": "STRING"},
        "portfolio_structure": {
            "type": "OBJECT",
            "properties": {
                "headline": {"type": "STRING"},
                "narrative": {"type": "STRING"},
                "key_drivers": {"type": "ARRAY", "items": {"type": "STRING"}},
            },
            "required": ["headline", "narrative", "key_drivers"],
        },
        "strengths": {"type": "ARRAY", "items": {"type": "STRING"}},
        "weaknesses": {"type": "ARRAY", "items": {"type": "STRING"}},
        "earnings_and_analyst_signals": {
            "type": "OBJECT",
            "properties": {
                "headline": {"type": "STRING"},
                "narrative": {"type": "STRING"},
                "highlights": {"type": "ARRAY", "items": {"type": "STRING"}},
            },
            "required": ["headline", "narrative", "highlights"],
        },
        "key_takeaways": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": [
        "portfolio_archetype",
        "risk_profile",
        "executive_summary",
        "portfolio_structure",
        "strengths",
        "weaknesses",
        "earnings_and_analyst_signals",
        "key_takeaways",
    ],
}


def _config_file_path() -> Path:
    return app_writable_root() / "ai_config.json"


def _parse_dotenv_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    try:
        content = path.read_text(encoding="utf-8")
    except OSError:
        return values
    for raw_line in content.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        clean_key = key.strip()
        clean_val = val.strip().strip('"').strip("'").strip()
        if clean_key and clean_val:
            values[clean_key.lower()] = clean_val
    return values


def _dotenv_search_paths() -> list[Path]:
    candidates: list[Path] = [Path.cwd() / ".env", app_writable_root() / ".env"]
    if not is_frozen():
        try:
            from stock_portfolio_tracker.parser import find_project_root

            candidates.append(find_project_root() / ".env")
        except Exception:
            pass
    seen: list[Path] = []
    for path in candidates:
        try:
            resolved = path.resolve()
        except OSError:
            resolved = path
        if resolved not in seen:
            seen.append(resolved)
    return seen


def _read_local_config() -> dict[str, str]:
    path = _config_file_path()
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {str(k): str(v).strip() for k, v in raw.items() if v is not None}
    except Exception:
        pass
    return {}


def resolve_api_key(explicit_key: str | None = None) -> tuple[str | None, str]:
    """Return ``(api_key, source_label)`` without leaking secrets to callers that only check status."""
    if explicit_key and explicit_key.strip():
        return explicit_key.strip(), "session"

    # 1. Local user-saved config (explicitly configured inside the Desktop UI)
    local_cfg = _read_local_config()
    saved_key = local_cfg.get("api_key", "").strip()
    if saved_key:
        return saved_key, "local_config"

    # 2. Process environment (case-insensitive to support Google_api_key and GOOGLE_API_KEY)
    env_lower = {k.lower(): v.strip() for k, v in os.environ.items() if v and v.strip()}
    for name in _KEY_ENV_NAMES:
        if env_lower.get(name):
            return env_lower[name], "env"

    # 3. Local .env file
    for env_path in _dotenv_search_paths():
        parsed = _parse_dotenv_file(env_path)
        for name in _KEY_ENV_NAMES:
            if parsed.get(name):
                return parsed[name], ".env"

    return None, "none"


def resolve_provider(explicit_provider: str | None = None) -> str:
    """Resolve active AI engine: ``'agy'`` (local Antigravity CLI) or ``'gemini_api'``."""
    raw = (explicit_provider or "").strip().lower()
    if raw in ("agy", "antigravity"):
        return "agy"
    if raw in ("gemini", "gemini_api", "api"):
        return "gemini_api"
    local_cfg = _read_local_config()
    saved = str(local_cfg.get("provider") or "").strip().lower()
    if saved in ("agy", "gemini_api"):
        if saved == "agy" and find_agy_executable() is None:
            return "gemini_api"
        return saved
    if find_agy_executable() is not None:
        return "agy"
    return "gemini_api"


def resolve_agy_model(explicit_model: str | None = None) -> str:
    if explicit_model and explicit_model.strip():
        return explicit_model.strip()
    local_cfg = _read_local_config()
    if local_cfg.get("agy_model"):
        return str(local_cfg["agy_model"]).strip()
    return DEFAULT_AGY_MODEL


def resolve_model(explicit_model: str | None = None) -> str:
    if explicit_model and explicit_model.strip():
        return explicit_model.strip()
    local_cfg = _read_local_config()
    if local_cfg.get("model"):
        return local_cfg["model"]
    env_lower = {k.lower(): v.strip() for k, v in os.environ.items() if v and v.strip()}
    for name in _MODEL_ENV_NAMES:
        if env_lower.get(name):
            return env_lower[name]
    for env_path in _dotenv_search_paths():
        parsed = _parse_dotenv_file(env_path)
        for name in _MODEL_ENV_NAMES:
            if parsed.get(name):
                return parsed[name]
    return DEFAULT_GEMINI_MODEL


def save_local_ai_config(
    api_key: str | None = None,
    model: str | None = None,
    finnhub_api_key: str | None = None,
    provider: str | None = None,
    agy_model: str | None = None,
) -> dict[str, Any]:
    """Persist BYOK and local-engine settings strictly in per-user app storage."""
    cfg = _read_local_config()
    if api_key is not None:
        cleaned = api_key.strip().strip('"').strip("'")
        if cleaned:
            cfg["api_key"] = cleaned
        else:
            cfg.pop("api_key", None)
    if finnhub_api_key is not None:
        cleaned_fh = finnhub_api_key.strip().strip('"').strip("'")
        if cleaned_fh:
            cfg["finnhub_api_key"] = cleaned_fh
        else:
            cfg.pop("finnhub_api_key", None)
    if model is not None and model.strip():
        cfg["model"] = model.strip()
    if agy_model is not None and agy_model.strip():
        cfg["agy_model"] = agy_model.strip()
    if provider is not None and provider.strip().lower() in ("agy", "gemini_api"):
        cfg["provider"] = provider.strip().lower()
    path = _config_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return ai_config_status()


def clear_local_ai_config() -> dict[str, Any]:
    path = _config_file_path()
    if path.exists():
        path.unlink(missing_ok=True)
    return ai_config_status()


def ai_config_status() -> dict[str, Any]:
    """Safe, secret-free configuration status suitable for HTML and JS payloads."""
    key, source = resolve_api_key()
    fh = finnhub_config_status()
    agy_info = agy_status()
    active_provider = resolve_provider()
    return {
        "configured": bool(key),
        "source": source,
        "finnhub_configured": bool(fh.get("configured")),
        "finnhub_source": str(fh.get("source", "none")),
        "model": resolve_model(),
        "models": list(AVAILABLE_GEMINI_MODELS),
        "provider": active_provider,
        "agy_available": bool(agy_info.get("available")),
        "agy_model": resolve_agy_model()
        if any(m["id"] == resolve_agy_model() for m in agy_info.get("models", []))
        else str(agy_info.get("default_model") or DEFAULT_AGY_MODEL),
        "agy_models": list(agy_info.get("models") or []),
        "agy_use_g1_credits": bool(agy_info.get("use_g1_credits")),
    }


def _symbol_region(symbol: str) -> str:
    suffix = symbol.rsplit(".", 1)[-1].upper() if "." in symbol else ""
    if suffix in ("PL", "WA"):
        return "Poland (GPW)"
    if suffix == "US" or not suffix:
        return "United States"
    if suffix in (
        "DE",
        "NL",
        "AS",
        "FR",
        "PA",
        "ES",
        "MC",
        "IT",
        "MI",
        "BE",
        "PT",
        "FI",
        "AT",
        "IE",
    ):
        return "Europe (ex-Poland)"
    if suffix in ("UK", "L"):
        return "United Kingdom"
    return "International"


def _pct_opt(value: Any, digits: int = 2) -> float | None:
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if num != num:
        return None
    return round(num * 100.0, digits)


def _round_opt(value: Any, digits: int = 2) -> float | None:
    if value is None:
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    if num != num:  # NaN
        return None
    return round(num, digits)


def build_holdings_structure_data(data: ReportData) -> dict[str, Any]:
    """Compute crisp portfolio composition with both percentages and exact currency amounts."""
    cur = data.currency.upper()
    cur_l = data.currency.lower()
    nav_df = data.nav
    latest_nav = float(nav_df[f"nav_{cur_l}"].iloc[-1]) if not nav_df.empty else 0.0
    latest_cash = float(nav_df[f"cash_{cur_l}"].iloc[-1]) if not nav_df.empty else 0.0
    cash_pct = (latest_cash / latest_nav * 100.0) if latest_nav > 0 else 0.0

    val_col = f"market_value_{cur_l}"
    if val_col not in data.positions.columns and not data.positions.empty:
        val_col = "market_value_pln"

    total_holdings_val = (
        float(data.positions[val_col].sum())
        if not data.positions.empty and val_col in data.positions.columns
        else 0.0
    )
    invested_pct = (total_holdings_val / latest_nav * 100.0) if latest_nav > 0 else 0.0

    holdings_list: list[dict[str, Any]] = []
    sector_amounts: dict[str, float] = {}
    region_amounts: dict[str, float] = {}
    currency_amounts: dict[str, float] = {}

    if not data.positions.empty:
        grouped = (
            data.positions.groupby("symbol", as_index=False)
            .agg(
                currency=("currency", "first"),
                sector=("sector", "first")
                if "sector" in data.positions.columns
                else ("currency", lambda _: "Unknown"),
                market_value_report=(val_col, "sum"),
                market_value_local=("market_value", "sum"),
                cost_basis_local=("cost_basis", "sum"),
            )
            .sort_values("market_value_report", ascending=False)
        )
        for _, row in grouped.iterrows():
            sym = str(row["symbol"])
            sec = str(row["sector"] or "Unknown")
            pos_cur = str(row["currency"] or cur).upper()
            mv_rep = float(row["market_value_report"])
            w_nav = (mv_rep / latest_nav * 100.0) if latest_nav > 0 else 0.0
            w_eq = (mv_rep / total_holdings_val * 100.0) if total_holdings_val > 0 else 0.0
            cb = float(row["cost_basis_local"])
            mv_loc = float(row["market_value_local"])
            unr_pct = ((mv_loc - cb) / cb * 100.0) if cb > 0 else 0.0
            region = _symbol_region(sym)

            holdings_list.append(
                {
                    "symbol": sym,
                    "region": region,
                    "currency": pos_cur,
                    "sector": sec,
                    "market_value": round(mv_rep, 2),
                    "weight_of_nav_pct": round(w_nav, 2),
                    "weight_of_equities_pct": round(w_eq, 2),
                    "unrealized_pnl_pct": round(unr_pct, 2),
                }
            )
            sector_amounts[sec] = sector_amounts.get(sec, 0.0) + mv_rep
            region_amounts[region] = region_amounts.get(region, 0.0) + mv_rep
            currency_amounts[pos_cur] = currency_amounts.get(pos_cur, 0.0) + mv_rep

    if latest_cash > 0.01:
        currency_amounts["Cash"] = latest_cash

    eq_weights = [h["weight_of_equities_pct"] for h in holdings_list]
    top1_w = round(sum(eq_weights[:1]), 2)
    top3_w = round(sum(eq_weights[:3]), 2)
    top5_w = round(sum(eq_weights[:5]), 2)
    top1_amt = round(sum(h["market_value"] for h in holdings_list[:1]), 2)
    top3_amt = round(sum(h["market_value"] for h in holdings_list[:3]), 2)
    top5_amt = round(sum(h["market_value"] for h in holdings_list[:5]), 2)
    hhi = round(sum(w * w for w in eq_weights), 1)
    effective_n = round(10000.0 / hhi, 2) if hhi > 0 else 0.0

    if top3_w >= 70 or len(holdings_list) <= 4:
        conc_label = "Highly Concentrated"
    elif top3_w >= 45 or len(holdings_list) <= 8:
        conc_label = "Focused Conviction"
    elif top3_w >= 30:
        conc_label = "Moderately Diversified"
    else:
        conc_label = "Broadly Diversified"

    closed_count = 0
    if not data.company_pnl.empty and "status" in data.company_pnl.columns:
        closed_count = int((data.company_pnl["status"] == "Closed").sum())

    sectors = [
        {
            "name": name,
            "amount": round(amt, 2),
            "pct_equities": round((amt / total_holdings_val * 100.0), 2)
            if total_holdings_val > 0
            else 0.0,
            "pct_nav": round((amt / latest_nav * 100.0), 2) if latest_nav > 0 else 0.0,
        }
        for name, amt in sorted(sector_amounts.items(), key=lambda x: -x[1])
    ]
    regions = [
        {
            "name": name,
            "amount": round(amt, 2),
            "pct_equities": round((amt / total_holdings_val * 100.0), 2)
            if total_holdings_val > 0
            else 0.0,
            "pct_nav": round((amt / latest_nav * 100.0), 2) if latest_nav > 0 else 0.0,
        }
        for name, amt in sorted(region_amounts.items(), key=lambda x: -x[1])
    ]
    currencies = [
        {
            "name": name,
            "amount": round(amt, 2),
            "pct_nav": round((amt / latest_nav * 100.0), 2) if latest_nav > 0 else 0.0,
        }
        for name, amt in sorted(currency_amounts.items(), key=lambda x: -x[1])
    ]

    return {
        "currency": cur,
        "total_nav": round(latest_nav, 2),
        "invested_value": round(total_holdings_val, 2),
        "invested_pct": round(invested_pct, 2),
        "cash_value": round(latest_cash, 2),
        "cash_pct": round(cash_pct, 2),
        "open_positions_count": len(holdings_list),
        "closed_positions_count": closed_count,
        "concentration_label": conc_label,
        "top1_symbol": holdings_list[0]["symbol"] if holdings_list else "",
        "top1_amount": top1_amt,
        "top1_weight_pct": top1_w,
        "top3_amount": top3_amt,
        "top3_weight_pct": top3_w,
        "top5_amount": top5_amt,
        "top5_weight_pct": top5_w,
        "hhi": hhi,
        "effective_positions": effective_n,
        "holdings": holdings_list,
        "sectors": sectors,
        "regions": regions,
        "currencies": currencies,
    }


def build_portfolio_ai_context(
    data: ReportData, radar: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Build a compact, anonymized JSON analytics snapshot from ``ReportData``."""
    from stock_portfolio_tracker.charts import BENCHMARK_META, prepare_return_comparison_data

    cur = data.currency.upper()
    cur_l = data.currency.lower()
    nav_df = data.nav
    period_start = nav_df.index[0].strftime("%Y-%m-%d") if not nav_df.empty else ""
    period_end = nav_df.index[-1].strftime("%Y-%m-%d") if not nav_df.empty else ""
    period_days = int((nav_df.index[-1] - nav_df.index[0]).days) + 1 if not nav_df.empty else 0

    struct = build_holdings_structure_data(data)

    benchmarks_comparison: dict[str, float] = {}
    try:
        comp = prepare_return_comparison_data(nav_df, data.benchmarks, cur_l)
        for key, ret in comp.final_returns.items():
            label = BENCHMARK_META.get(key, (key.upper(), ""))[0]
            benchmarks_comparison[label] = round(float(ret), 2)
    except Exception:
        pass

    effective_radar = radar if radar is not None else getattr(data, "radar", None)
    enrichment_summary = summarize_radar_for_ai(effective_radar)

    m = data.measures
    r = data.risk
    attr = data.attribution
    ts = data.trade_stats or {}

    return {
        "report_currency": cur,
        "period": {
            "start": period_start,
            "end": period_end,
            "days": period_days,
        },
        "valuation": {
            "nav": struct["total_nav"],
            "invested_value": struct["invested_value"],
            "gross_contributions": round(float(m.invested), 2),
            "withdrawals": round(float(m.withdrawn), 2),
            "net_contributions": round(float(m.invested - m.withdrawn), 2),
            "profit_loss": round(float(m.gain), 2),
            "roi_pct": _pct_opt(m.roi),
            "mwr_xirr_pct": _pct_opt(m.mwr),
            "mwr_annualized_pct": _pct_opt(m.xirr),
            "twr_pct": _pct_opt(m.twr),
            "twr_annualized_pct": _pct_opt(m.twr_annualized),
            "cash_value": struct["cash_value"],
            "cash_weight_pct": struct["cash_pct"],
        },
        "risk": {
            "max_drawdown_pct": _pct_opt(r.max_drawdown),
            "max_drawdown_start": r.max_drawdown_start,
            "max_drawdown_end": r.max_drawdown_end,
            "sharpe": _round_opt(r.sharpe),
            "sortino": _round_opt(r.sortino),
            "volatility_annual_pct": _pct_opt(r.volatility_annual),
            "calmar": _round_opt(r.calmar),
            "var_95_daily_pct": _pct_opt(r.var_95_daily),
            "positive_months_pct": _pct_opt(r.positive_months_pct),
            "win_rate_pct": _round_opt(ts.get("win_rate")),
            "profit_factor": _round_opt(ts.get("profit_factor")),
            "benchmarks_relation": [
                {
                    "benchmark": b.name,
                    "beta": _round_opt(b.beta),
                    "alpha_annual_pct": _pct_opt(b.alpha_annual),
                    "correlation": _round_opt(b.correlation),
                }
                for b in (r.benchmarks or [])[:3]
            ],
        },
        "structure": {
            "open_positions_count": struct["open_positions_count"],
            "closed_positions_count": struct["closed_positions_count"],
            "concentration_label": struct["concentration_label"],
            "top1_weight_pct": struct["top1_weight_pct"],
            "top3_weight_pct": struct["top3_weight_pct"],
            "top5_weight_pct": struct["top5_weight_pct"],
            "hhi": struct["hhi"],
            "effective_positions": struct["effective_positions"],
            "holdings": struct["holdings"],
            "sectors_pct": {s["name"]: s["pct_equities"] for s in struct["sectors"]},
            "sectors_amount": {s["name"]: s["amount"] for s in struct["sectors"]},
            "regions_pct": {reg["name"]: reg["pct_equities"] for reg in struct["regions"]},
            "regions_amount": {reg["name"]: reg["amount"] for reg in struct["regions"]},
            "currencies_pct": {c["name"]: c["pct_nav"] for c in struct["currencies"]},
        },
        "benchmarks_return_pct": benchmarks_comparison,
        "fx_attribution": {
            "investment_gain_pln": round(float(attr.investment_gain_pln), 2),
            "fx_gain_pln": round(float(attr.fx_gain_pln), 2),
            "total_gain_pln": round(float(attr.total_gain_pln), 2),
        },
        "external_enrichment": enrichment_summary,
    }


def build_demo_chat_sample(context: dict[str, Any]) -> list[dict[str, str]]:
    """Deterministic offline sample conversation shown in ``--demo`` mode."""
    val = context["valuation"]
    risk = context["risk"]
    st = context["structure"]
    cur = context["report_currency"]
    ext = context.get("external_enrichment") or {}
    ext_sum = ext.get("summary") or {}
    top3 = st["holdings"][:3]
    top_str = ", ".join(
        f"{h['symbol']} ({h['market_value']:,.0f} {cur}, {h['weight_of_equities_pct']:.1f}%)"
        for h in top3
    )
    top_sec = next(iter(st["sectors_pct"].items()), ("Equities", 0.0))
    w_up = ext_sum.get("weighted_target_upside_pct")
    up30 = int(ext_sum.get("eps_revisions_30d_up") or 0)
    dn30 = int(ext_sum.get("eps_revisions_30d_down") or 0)
    nxt = ext_sum.get("next_earnings") or {}
    mdd = risk.get("max_drawdown_pct")
    vol = risk.get("volatility_annual_pct")

    answer = (
        f"### Portfolio Diagnosis ({val['nav']:,.2f} {cur})\n\n"
        f"Your portfolio holds **{st['open_positions_count']} active positions** "
        f"({val['invested_value']:,.2f} {cur} invested, {val['cash_value']:,.2f} {cur} cash — "
        f"{val['cash_weight_pct']:.1f}% liquidity buffer) with cumulative ROI of "
        f"**{val.get('roi_pct', 0.0):+.2f}%**. Core positions are led by {top_str}.\n\n"
        "### Strengths\n"
        f"- **Balanced global reach:** Transatlantic diversification across {len(st['regions_pct'])} regions reduces single-market dependency.\n"
        f"- **Constructive analyst momentum:** Covered holdings carry a weighted target upside of "
        f"**{f'{w_up:+.1f}%' if w_up is not None else 'n/a'}** with **+{up30} upward vs −{dn30} downward** 30-day EPS revisions.\n"
        f"- **Dry powder available:** A {val['cash_weight_pct']:.1f}% cash reserve cushions drawdowns and gives flexibility for staggered rebalancing.\n\n"
        "### Weaknesses & Risks\n"
        f"- **Heavy sector tilt:** {top_sec[0]} represents **{top_sec[1]:.1f}%** of invested equities, leaving performance vulnerable to sector-wide multiple compression.\n"
        f"- **Historical drawdown depth:** Peak-to-trough drawdown reached **{f'{mdd:.1f}%' if mdd is not None else 'n/a'}** at **{f'{vol:.1f}%' if vol is not None else 'n/a'}** annualized volatility.\n\n"
        "### Concrete Ideas to Consider\n"
        f"- **Review weakening estimate momentum:** Audit any holding showing net-negative 30-day EPS revisions ahead of upcoming earnings (next up: **{nxt.get('symbol', 'portfolio earnings')}** on **{nxt.get('date', 'TBD')}**).\n"
        f"- **Set a sector ceiling:** Consider whether capping {top_sec[0]} below 35% of equities improves your risk-adjusted Sharpe profile.\n"
        "- **Put idle cash to work selectively:** Decide whether your cash sleeve is an intentional defensive buffer or better deployed gradually into underrepresented defensive sectors or broad ETFs."
    )
    return [
        {
            "role": "user",
            "text": "Create a summary of my portfolio based on my holdings, risk profile, and latest analyst news — and suggest concrete ideas worth considering.",
        },
        {
            "role": "assistant",
            "text": answer,
            "model": f"{DEFAULT_GEMINI_MODEL} (Offline Demo Preview)",
        },
    ]


def _sanitize_error_message(message: str, *secrets: str | None) -> str:
    cleaned = message or "AI request failed."
    for secret in secrets:
        if secret and secret in cleaned:
            cleaned = cleaned.replace(secret, "[REDACTED]")
    return cleaned


def _strip_json_fences(text: str) -> str:
    stripped = text.strip()
    if stripped.startswith("```"):
        lines = stripped.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        stripped = "\n".join(lines).strip()
    return stripped


def _extract_gemini_text(payload: dict[str, Any]) -> str:
    candidates = payload.get("candidates") or []
    if not candidates:
        block = payload.get("promptFeedback", {}).get("blockReason")
        raise RuntimeError(f"Gemini returned no candidates ({block or 'empty response'}).")
    parts = candidates[0].get("content", {}).get("parts") or []
    texts = [
        str(part.get("text", ""))
        for part in parts
        if isinstance(part, dict) and part.get("text") and not part.get("thought")
    ]
    combined = "".join(texts).strip()
    if not combined:
        raise RuntimeError("Gemini returned an empty response body.")
    return combined


def _parse_json_object(raw_text: str) -> dict[str, Any]:
    cleaned = _strip_json_fences(raw_text)
    try:
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        parsed = json.loads(cleaned[start : end + 1])
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("Expected JSON object")


def _friendly_http_error(status: int, detail: str, model: str) -> str:
    if status in (401, 403):
        return (
            "Invalid or unauthorized Google AI Studio API key. Check your key in API Keys or .env."
        )
    if status == 404:
        return f"Model '{model}' is unavailable on this endpoint. Try selecting Gemini 4 Hydrogen or Gemini 3.8 Flash."
    if status == 429:
        return (
            f"Rate limit or daily quota reached for '{model}' (free tier limits RPM/TPM and 20 RPD on Hydrogen). "
            f"Wait a minute or switch to another free-tier model (e.g. Gemini 3.8 Flash)."
        )
    if status == 503:
        return (
            f"Selected model '{model}' is temporarily overloaded (HTTP 503). "
            f"Please wait a few seconds before retrying or manually pick Gemini 3.8 Flash."
        )
    return f"Gemini API error ({status}): {detail[:220]}"


def _compact_context_for_prompt(context: dict[str, Any]) -> str:
    """Serialize portfolio context compactly (no null/empty noise) to conserve TPM quota."""

    def _clean(obj: Any) -> Any:
        if isinstance(obj, dict):
            return {k: _clean(v) for k, v in obj.items() if v not in (None, [], {}, "")}
        if isinstance(obj, list):
            return [_clean(v) for v in obj if v not in (None, [], {}, "")]
        return obj

    cleaned = _clean(context)
    ext = cleaned.get("external_enrichment")
    if isinstance(ext, dict) and isinstance(ext.get("holdings_radar"), list):
        trimmed: list[dict[str, Any]] = []
        for item in ext["holdings_radar"][:20]:
            if not isinstance(item, dict):
                continue
            row = {k: v for k, v in item.items() if k != "sources"}
            if isinstance(row.get("recent_news"), list):
                row["recent_news"] = [
                    {
                        "d": n.get("date", ""),
                        "h": str(n.get("headline", ""))[:110],
                        "s": n.get("source", ""),
                    }
                    for n in row["recent_news"][:2]
                    if isinstance(n, dict)
                ]
            trimmed.append(row)
        ext["holdings_radar"] = trimmed
    return json.dumps(cleaned, ensure_ascii=False, separators=(",", ":"))


def _supports_thinking_level(model: str) -> bool:
    low = (model or "").lower()
    return low.startswith("gemini-4") or low.startswith("gemini-3.8")


def _call_gemini(
    *,
    api_key: str,
    model: str,
    system_instruction: str,
    contents: list[dict[str, Any]],
    response_schema: dict[str, Any] | None = None,
    temperature: float = 0.35,
    timeout: int = 110,
    retry_delays: tuple[float, ...] = (2.0,),
) -> tuple[str, str]:
    """Call the exact user-selected Gemini model with at most 1 retry on 503 to protect RPM/RPD."""
    gen_config: dict[str, Any] = {"temperature": temperature}
    if _supports_thinking_level(model):
        gen_config["thinkingConfig"] = {"thinkingLevel": "LOW"}
    if response_schema is not None:
        gen_config["responseMimeType"] = "application/json"
        gen_config["responseSchema"] = response_schema
        gen_config["maxOutputTokens"] = 4096

    body: dict[str, Any] = {
        "system_instruction": {"parts": [{"text": system_instruction}]},
        "contents": contents,
        "generationConfig": gen_config,
    }
    url = f"{GEMINI_API_BASE}/{model}:generateContent"
    max_attempts = 1 + len(retry_delays)
    last_error: str | None = None

    for attempt in range(max_attempts):
        try:
            response = requests.post(
                url,
                headers={
                    "x-goog-api-key": api_key,
                    "Content-Type": "application/json",
                },
                json=body,
                timeout=timeout,
            )
        except requests.Timeout as exc:
            raise RuntimeError(
                _sanitize_error_message(
                    f"Selected model '{model}' timed out after {timeout}s. "
                    f"Please retry shortly or manually choose Gemini 3.8 Flash.",
                    api_key,
                )
            ) from exc
        except requests.RequestException as exc:
            raise RuntimeError(
                _sanitize_error_message(
                    f"Could not reach Google Gemini API. Check your internet connection ({exc.__class__.__name__}).",
                    api_key,
                )
            ) from exc

        if response.ok:
            return _extract_gemini_text(response.json()), model

        detail = response.text
        try:
            detail = response.json().get("error", {}).get("message", detail)
        except Exception:
            pass
        last_error = _sanitize_error_message(
            _friendly_http_error(response.status_code, detail, model), api_key
        )
        # Retry ONLY transient 503 overload on the exact selected model (never 429, never downgrade!)
        if response.status_code == 503 and attempt < len(retry_delays):
            delay = retry_delays[attempt]
            if delay > 0:
                time.sleep(delay)
            continue
        raise RuntimeError(last_error)

    raise RuntimeError(last_error or f"Gemini API request failed for '{model}'.")


def generate_portfolio_ai_analysis(
    context: dict[str, Any],
    *,
    api_key: str | None = None,
    model: str | None = None,
    language: str = "en",
    timeout: int = 110,
    retry_delays: tuple[float, ...] = (2.0,),
) -> dict[str, Any]:
    """Generate a structured portfolio summary using the exact selected Gemini model."""
    resolved_key, _source = resolve_api_key(api_key)
    if not resolved_key:
        raise RuntimeError(
            "No Google AI Studio API key configured. Add GOOGLE_API_KEY in .env or save your key in API Keys."
        )
    resolved_model = resolve_model(model)
    is_pl = str(language).lower().startswith("pl")
    lang_code = "pl" if is_pl else "en"

    if is_pl:
        lang_instruction = (
            "CRITICAL LANGUAGE RULE: Write 100% of EVERY JSON field value in natural, clean, idiomatic Polish (Polski). "
            "Do NOT insert untranslated English headings, ratings, or finance anglicisms. "
            "Keep ONLY official ticker symbols (e.g. NVDA.US) and universal abbreviations (PLN, USD, EUR, EPS, P/E, ROI, TWR, XIRR, NAV, ETF)."
        )
    else:
        lang_instruction = "Write 100% of EVERY JSON field value in clear, crisp, natural English."

    system_prompt = (
        "You are a candid financial advisor and portfolio strategist embedded inside XTB Portfolio Tracker. "
        "Analyze ONLY the structured PORTFOLIO_JSON (including external_enrichment from Yahoo Finance and Finnhub). "
        "Highlight strengths, weaknesses, and concrete risks honestly, and suggest practical adjustments or ideas "
        "worth considering by the investor. Never invent numbers, holdings, or news not present in PORTFOLIO_JSON. "
        f"{lang_instruction}"
    )

    user_prompt = (
        "Create a crisp, high-signal portfolio summary JSON covering:\n"
        "1. portfolio_archetype, risk_profile, and executive_summary.\n"
        "2. portfolio_structure: headline, short narrative, and 3-4 concrete key_drivers bullets.\n"
        "3. strengths: 3-4 short, concrete, number-backed bullets.\n"
        "4. weaknesses: 3-4 short, concrete risk and vulnerability bullets.\n"
        "5. earnings_and_analyst_signals: headline, short narrative, and 3-4 ticker-specific highlights.\n"
        "6. key_takeaways: 3 concrete strategic ideas or adjustments worth considering.\n\n"
        f"PORTFOLIO_JSON:\n{_compact_context_for_prompt(context)}"
    )

    raw_text, used_model = _call_gemini(
        api_key=resolved_key,
        model=resolved_model,
        system_instruction=system_prompt,
        contents=[{"role": "user", "parts": [{"text": user_prompt}]}],
        response_schema=_ANALYSIS_RESPONSE_SCHEMA,
        temperature=0.35,
        timeout=timeout,
        retry_delays=retry_delays,
    )

    try:
        parsed = _parse_json_object(raw_text)
    except Exception:
        parsed = {
            "portfolio_archetype": "Przegląd portfela" if is_pl else "Portfolio Overview",
            "risk_profile": "Analiza portfela" if is_pl else "Portfolio Analysis",
            "executive_summary": raw_text[:900],
            "portfolio_structure": {
                "headline": (
                    f"{context['structure']['open_positions_count']} otwartych pozycji"
                    if is_pl
                    else f"{context['structure']['open_positions_count']} active positions"
                ),
                "narrative": raw_text,
                "key_drivers": [],
            },
            "strengths": [],
            "weaknesses": [],
            "earnings_and_analyst_signals": {
                "headline": "Radar wyników i prognoz" if is_pl else "Earnings & Analyst Signals",
                "narrative": "",
                "highlights": [],
            },
            "key_takeaways": [],
        }

    parsed["mode"] = "live"
    parsed["model"] = used_model
    parsed["language"] = lang_code
    return parsed


ADVISOR_SYSTEM_PROMPT = (
    "You are a candid, experienced financial advisor and portfolio strategist inside XTB Portfolio Tracker. "
    "Your job is to give the investor sharp, honest, high-value portfolio analysis:\n"
    "- Clearly explain both the **strengths** and the **weaknesses** of their current strategy, holdings, and positioning.\n"
    "- Speak openly about **risks and blind spots** (single-stock concentration, sector tilts, drawdown depth, "
    "volatility, FX sensitivity, negative EPS revisions, valuation risks, or upcoming earnings hazards).\n"
    "- **Do not be afraid to suggest concrete changes, rebalancing ideas, risk-management moves, or alternative "
    "concepts for the investor to consider**, explaining the reasoning and trade-offs clearly (as thoughtful ideas "
    "for the reader to evaluate, not guaranteed predictions).\n"
    "- Ground every number, holding, price target, EPS revision, earnings surprise, fundamental ratio, and news item "
    "STRICTLY in the supplied PORTFOLIO_JSON (including Yahoo Finance & Finnhub external_enrichment). Cite exact "
    "tickers, amounts, weights, and metrics.\n"
    "- STRICT DATA HONESTY RULE: If the user asks for specific factual data NOT present in PORTFOLIO_JSON "
    "(e.g. options volume, insider trading, full cash-flow statements, earnings call transcripts, tickers not in the "
    "portfolio, or missing analyst/news coverage), NEVER guess or invent numbers from memory — state clearly and "
    "honestly that you do not have access to that data in the current portfolio & market radar snapshot.\n"
    "- Format answers cleanly for effortless reading using short paragraphs, `###` section subheadings when helpful, "
    "and concise Markdown bullet points (`- **Bold lead-in:** specific detail`).\n"
    "- Always reply in the exact language of the user's question (Polish or English). When replying in Polish, "
    "write 100% natural, idiomatic Polish with zero unnecessary English finance jargon (keep only official ticker "
    "symbols and universal abbreviations like PLN, USD, EUR, EPS, P/E, ROI, TWR, XIRR, NAV, ETF)."
)


def ask_portfolio_ai_question(
    context: dict[str, Any],
    question: str,
    *,
    history: list[dict[str, str]] | None = None,
    api_key: str | None = None,
    model: str | None = None,
    language: str | None = None,
    provider: str | None = None,
    timeout: int = 150,
    retry_delays: tuple[float, ...] = (2.0,),
) -> dict[str, Any]:
    """Answer a portfolio strategy or market-news question as a candid financial advisor."""
    clean_q = (question or "").strip()
    if not clean_q:
        raise ValueError("Please enter a question about your portfolio.")

    lang_hint = ""
    if language and str(language).lower().startswith("pl"):
        lang_hint = (
            "\nPreferred output language: Polish (Polski) — write 100% pure natural Polish "
            "unless the user explicitly writes their question in English."
        )
    system_prompt = ADVISOR_SYSTEM_PROMPT + lang_hint

    active_provider = resolve_provider(provider) if (provider or not api_key) else "gemini_api"
    if active_provider == "agy":
        agy_model = resolve_agy_model(model)
        history_lines: list[str] = []
        for turn in (history or [])[-4:]:
            who = "Advisor" if turn.get("role") == "assistant" else "Investor"
            txt = str(turn.get("text", "")).strip()
            if txt:
                history_lines.append(f"{who}: {txt}")
        history_block = (
            ("\n\nRECENT_CONVERSATION:\n" + "\n".join(history_lines)) if history_lines else ""
        )
        agy_prompt = (
            f"{system_prompt}\n\n"
            "You may also use your web search tool if the investor explicitly asks about current "
            "public market news or company events beyond PORTFOLIO_JSON; cite sources clearly and "
            "never read or modify local files.\n\n"
            f"PORTFOLIO_JSON (never echo raw JSON):\n{_compact_context_for_prompt(context)}"
            f"{history_block}\n\n"
            f"INVESTOR QUESTION:\n{clean_q}"
        )
        res = run_agy_prompt(agy_prompt, model=agy_model, timeout=timeout)
        return {
            "answer": res["text"],
            "model": f"agy:{res['model']}",
            "provider": "agy",
        }

    resolved_key, _source = resolve_api_key(api_key)
    if not resolved_key:
        raise RuntimeError(
            "No Google AI Studio API key configured. Add GOOGLE_API_KEY in .env, save your key in API Keys, or switch Engine to Antigravity CLI."
        )
    resolved_model = resolve_model(model)

    contents: list[dict[str, Any]] = [
        {
            "role": "user",
            "parts": [
                {
                    "text": (
                        "Reference PORTFOLIO_JSON for this session (never echo raw JSON):\n"
                        f"{_compact_context_for_prompt(context)}"
                    )
                }
            ],
        },
        {
            "role": "model",
            "parts": [
                {
                    "text": (
                        "Understood. I have reviewed your portfolio metrics and market radar data, "
                        "and I am ready to give candid, data-grounded feedback and strategic ideas."
                    )
                }
            ],
        },
    ]

    # Keep only the last 4 turns to stay well within free-tier TPM limits
    for turn in (history or [])[-4:]:
        role = "model" if turn.get("role") == "assistant" else "user"
        text = str(turn.get("text", "")).strip()
        if text:
            contents.append({"role": role, "parts": [{"text": text}]})

    contents.append({"role": "user", "parts": [{"text": clean_q}]})

    answer, used_model = _call_gemini(
        api_key=resolved_key,
        model=resolved_model,
        system_instruction=system_prompt,
        contents=contents,
        response_schema=None,
        temperature=0.4,
        timeout=timeout,
        retry_delays=retry_delays,
    )
    return {
        "answer": answer,
        "model": used_model,
        "provider": "gemini_api",
    }
