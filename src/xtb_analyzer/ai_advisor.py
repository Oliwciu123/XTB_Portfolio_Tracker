"""Optional BYOK AI portfolio advisor powered by Google Gemini (default: gemini-4-hydrogen).

Security model:
- API keys are never hardcoded, never committed, and never written into generated HTML reports.
- Keys are loaded only at runtime from explicit arguments, environment variables, local ``.env``,
  or user-local ``ai_config.json`` under ``app_writable_root()``.
- Offline demo mode renders a deterministic structural preview with zero network calls.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

import requests

from xtb_analyzer.paths import app_writable_root, is_frozen

if TYPE_CHECKING:
    from xtb_analyzer.report import ReportData

DEFAULT_GEMINI_MODEL = "gemini-4-hydrogen"
GEMINI_API_BASE = "https://generativelanguage.googleapis.com/v1beta/models"

AVAILABLE_GEMINI_MODELS: tuple[dict[str, str], ...] = (
    {
        "id": "gemini-4-hydrogen",
        "label": "Gemini 4 Hydrogen",
        "badge": "Free tier · Recommended",
    },
    {
        "id": "gemini-3.8-flash",
        "label": "Gemini 3.8 Flash",
        "badge": "Free tier · Fast fallback",
    },
    {
        "id": "gemini-3.5-flash-lite",
        "label": "Gemini 3.5 Flash-Lite",
        "badge": "Free tier · Ultra-light",
    },
    {
        "id": "gemma-4-31b-it",
        "label": "Gemma 4 31B IT",
        "badge": "Free tier · Open weights",
    },
)

WIG_REFERENCE_PROFILE: dict[str, Any] = {
    "index": "WIG (Warsaw Stock Exchange Broad Index)",
    "currency": "PLN (100% domestic Polish market exposure)",
    "typical_sector_weights_pct": {
        "Financials & Banks": 36.0,
        "Consumer & Retail": 16.0,
        "Energy & Utilities": 14.0,
        "Technology, Telecom & Gaming": 14.0,
        "Basic Materials & Mining": 10.0,
        "Industrials, Healthcare & Other": 10.0,
    },
    "characteristics": (
        "Domestically oriented Polish equity benchmark dominated by banks, retail, energy, "
        "and commodities, denominated in PLN with lower direct exposure to US mega-cap tech "
        "and global semiconductors."
    ),
}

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
        "wig_allocation_comparison": {
            "type": "OBJECT",
            "properties": {
                "headline": {"type": "STRING"},
                "narrative": {"type": "STRING"},
                "comparison_points": {"type": "ARRAY", "items": {"type": "STRING"}},
            },
            "required": ["headline", "narrative", "comparison_points"],
        },
        "actionable_observations": {"type": "ARRAY", "items": {"type": "STRING"}},
    },
    "required": [
        "portfolio_archetype",
        "risk_profile",
        "executive_summary",
        "portfolio_structure",
        "strengths",
        "weaknesses",
        "wig_allocation_comparison",
        "actionable_observations",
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
            from xtb_analyzer.parser import find_project_root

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


def save_local_ai_config(api_key: str | None = None, model: str | None = None) -> dict[str, Any]:
    """Persist BYOK settings strictly in per-user app storage (outside git & release builds)."""
    cfg = _read_local_config()
    if api_key is not None:
        cleaned = api_key.strip().strip('"').strip("'")
        if cleaned:
            cfg["api_key"] = cleaned
        else:
            cfg.pop("api_key", None)
    if model is not None and model.strip():
        cfg["model"] = model.strip()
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
    return {
        "configured": bool(key),
        "source": source,
        "model": resolve_model(),
        "models": list(AVAILABLE_GEMINI_MODELS),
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


def build_portfolio_ai_context(data: ReportData) -> dict[str, Any]:
    """Build a compact, anonymized JSON analytics snapshot from ``ReportData``."""
    from xtb_analyzer.charts import BENCHMARK_META, prepare_return_comparison_data

    cur = data.currency.upper()
    cur_l = data.currency.lower()
    nav_df = data.nav
    latest_nav = float(nav_df[f"nav_{cur_l}"].iloc[-1]) if not nav_df.empty else 0.0
    latest_cash = float(nav_df[f"cash_{cur_l}"].iloc[-1]) if not nav_df.empty else 0.0
    cash_weight_pct = (latest_cash / latest_nav * 100.0) if latest_nav > 0 else 0.0

    period_start = nav_df.index[0].strftime("%Y-%m-%d") if not nav_df.empty else ""
    period_end = nav_df.index[-1].strftime("%Y-%m-%d") if not nav_df.empty else ""
    period_days = int((nav_df.index[-1] - nav_df.index[0]).days) + 1 if not nav_df.empty else 0

    holdings_list: list[dict[str, Any]] = []
    sector_weights: dict[str, float] = {}
    currency_weights: dict[str, float] = {}
    region_weights: dict[str, float] = {}

    val_col = f"market_value_{cur_l}"
    total_holdings_val = (
        float(data.positions[val_col].sum())
        if not data.positions.empty and val_col in data.positions.columns
        else 0.0
    )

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
            pos_cur = str(row["currency"] or cur)
            mv_rep = float(row["market_value_report"])
            w_pct = (mv_rep / latest_nav * 100.0) if latest_nav > 0 else 0.0
            w_eq_pct = (mv_rep / total_holdings_val * 100.0) if total_holdings_val > 0 else 0.0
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
                    "weight_of_nav_pct": round(w_pct, 2),
                    "weight_of_equities_pct": round(w_eq_pct, 2),
                    "market_value": round(mv_rep, 2),
                    "unrealized_pnl_pct": round(unr_pct, 2),
                }
            )
            sector_weights[sec] = sector_weights.get(sec, 0.0) + w_eq_pct
            currency_weights[pos_cur] = currency_weights.get(pos_cur, 0.0) + w_pct
            region_weights[region] = region_weights.get(region, 0.0) + w_eq_pct

    # Include cash currency shares from latest local_* columns if present
    if not nav_df.empty and latest_nav > 0 and latest_cash > 0:
        cash_share = round(cash_weight_pct, 2)
        if cash_share > 0.05:
            currency_weights["Cash (all currencies)"] = cash_share

    eq_weights = [h["weight_of_equities_pct"] for h in holdings_list]
    top1 = round(sum(eq_weights[:1]), 2)
    top3 = round(sum(eq_weights[:3]), 2)
    top5 = round(sum(eq_weights[:5]), 2)
    hhi = round(sum(w * w for w in eq_weights), 1)
    effective_n = round(10000.0 / hhi, 2) if hhi > 0 else 0.0
    if top3 >= 70 or len(holdings_list) <= 4:
        conc_label = "Highly Concentrated"
    elif top3 >= 45 or len(holdings_list) <= 8:
        conc_label = "Focused Conviction"
    elif top3 >= 30:
        conc_label = "Moderately Diversified"
    else:
        conc_label = "Broadly Diversified"

    gpw_weight = round(region_weights.get("Poland (GPW)", 0.0), 2)
    pln_nav_weight = round(
        (float(nav_df["local_pln"].iloc[-1]) / latest_nav * 100.0)
        if not nav_df.empty and "local_pln" in nav_df.columns and latest_nav > 0
        else 0.0,
        2,
    )
    wig_core_sectors_pct = round(
        sum(
            w
            for s, w in sector_weights.items()
            if any(k in s.lower() for k in ("financ", "bank", "energy", "utilit", "basic", "mater"))
        ),
        2,
    )
    tech_growth_pct = round(
        sum(
            w
            for s, w in sector_weights.items()
            if any(k in s.lower() for k in ("tech", "semicond", "communic"))
        ),
        2,
    )

    benchmarks_comparison: dict[str, float] = {}
    try:
        comp = prepare_return_comparison_data(nav_df, data.benchmarks, cur_l)
        for key, ret in comp.final_returns.items():
            label = BENCHMARK_META.get(key, (key.upper(), ""))[0]
            benchmarks_comparison[label] = round(float(ret), 2)
    except Exception:
        pass

    closed_count = 0
    if not data.company_pnl.empty and "status" in data.company_pnl.columns:
        closed_count = int((data.company_pnl["status"] == "Closed").sum())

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
            "nav": round(latest_nav, 2),
            "gross_contributions": round(float(m.invested), 2),
            "withdrawals": round(float(m.withdrawn), 2),
            "net_contributions": round(float(m.invested - m.withdrawn), 2),
            "profit_loss": round(float(m.gain), 2),
            "roi_pct": _pct_opt(m.roi),
            "mwr_xirr_pct": _pct_opt(m.mwr),
            "mwr_annualized_pct": _pct_opt(m.xirr),
            "twr_pct": _pct_opt(m.twr),
            "twr_annualized_pct": _pct_opt(m.twr_annualized),
            "cash_value": round(latest_cash, 2),
            "cash_weight_pct": round(cash_weight_pct, 2),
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
            "open_positions_count": len(holdings_list),
            "closed_positions_count": closed_count,
            "concentration_label": conc_label,
            "top1_weight_pct": top1,
            "top3_weight_pct": top3,
            "top5_weight_pct": top5,
            "hhi": hhi,
            "effective_positions": effective_n,
            "holdings": holdings_list,
            "sectors_pct": {
                k: round(v, 2) for k, v in sorted(sector_weights.items(), key=lambda x: -x[1])
            },
            "regions_pct": {
                k: round(v, 2) for k, v in sorted(region_weights.items(), key=lambda x: -x[1])
            },
            "currencies_pct": {
                k: round(v, 2) for k, v in sorted(currency_weights.items(), key=lambda x: -x[1])
            },
        },
        "wig_comparison": {
            "portfolio_gpw_equity_weight_pct": gpw_weight,
            "portfolio_pln_asset_weight_pct": pln_nav_weight,
            "portfolio_foreign_asset_weight_pct": round(max(0.0, 100.0 - pln_nav_weight), 2),
            "portfolio_wig_core_sectors_pct": wig_core_sectors_pct,
            "portfolio_tech_growth_sectors_pct": tech_growth_pct,
            "wig_reference": WIG_REFERENCE_PROFILE,
        },
        "benchmarks_return_pct": benchmarks_comparison,
        "fx_attribution": {
            "investment_gain_pln": round(float(attr.investment_gain_pln), 2),
            "fx_gain_pln": round(float(attr.fx_gain_pln), 2),
            "total_gain_pln": round(float(attr.total_gain_pln), 2),
        },
        "external_enrichment": {},
    }


def build_demo_ai_preview(context: dict[str, Any]) -> dict[str, Any]:
    """Deterministic, zero-network structural brief shown in ``--demo`` mode."""
    val = context["valuation"]
    risk = context["risk"]
    st = context["structure"]
    wig = context["wig_comparison"]
    cur = context["report_currency"]

    top_holdings = st["holdings"][:3]
    top_names = (
        ", ".join(f"{h['symbol']} ({h['weight_of_equities_pct']:.1f}%)" for h in top_holdings)
        or "No open equity holdings"
    )
    top_sectors = list(st["sectors_pct"].items())[:3]
    sector_str = ", ".join(f"{name} ({w:.1f}%)" for name, w in top_sectors) or "Unclassified"
    roi = val.get("roi_pct")
    roi_str = f"{roi:+.2f}%" if roi is not None else "n/a"
    mdd = risk.get("max_drawdown_pct")
    mdd_str = f"{mdd:.2f}%" if mdd is not None else "n/a"
    vol = risk.get("volatility_annual_pct")
    vol_str = f"{vol:.1f}%" if vol is not None else "n/a"

    return {
        "mode": "demo_preview",
        "model": DEFAULT_GEMINI_MODEL,
        "portfolio_archetype": f"{st['concentration_label']} Multi-Currency Equity Portfolio",
        "risk_profile": "Elevated Volatility" if (vol or 0) >= 22 else "Moderate Growth",
        "executive_summary": (
            f"This demo portfolio holds {st['open_positions_count']} active positions totaling "
            f"{val['nav']:,.2f} {cur} with {val['cash_weight_pct']:.1f}% cash buffer and cumulative "
            f"ROI of {roi_str} over {context['period']['days']} days. "
            f"Top holdings ({top_names}) account for {st['top3_weight_pct']:.1f}% of invested equity, "
            f"creating a {st['concentration_label'].lower()} profile tilted toward {sector_str}."
        ),
        "portfolio_structure": {
            "headline": (
                f"{st['open_positions_count']} open holdings · "
                f"Top-3 weight {st['top3_weight_pct']:.1f}% · "
                f"Effective positions {st['effective_positions']:.1f}"
            ),
            "narrative": (
                f"Equity capital is distributed across {len(st['sectors_pct'])} sectors led by "
                f"{sector_str}, with HHI concentration of {st['hhi']:.0f}. "
                f"Cash represents {val['cash_weight_pct']:.1f}% of NAV, keeping capital actively "
                f"deployed in the market."
            ),
            "key_drivers": [
                f"Largest single position: {top_holdings[0]['symbol']} at {st['top1_weight_pct']:.1f}% of equities."
                if top_holdings
                else "Portfolio currently holds cash only.",
                f"Top 3 positions represent {st['top3_weight_pct']:.1f}% of invested equities (top 5: {st['top5_weight_pct']:.1f}%).",
                f"Foreign-currency asset share sits at {wig['portfolio_foreign_asset_weight_pct']:.1f}% vs {wig['portfolio_pln_asset_weight_pct']:.1f}% in PLN.",
            ],
        },
        "strengths": [
            f"International diversification across developed markets ({', '.join(f'{k}: {v:.1f}%' for k, v in st['regions_pct'].items())}) reduces single-country domestic risk.",
            f"Low uninvested cash drag ({val['cash_weight_pct']:.1f}% of NAV) maximizes market participation over multi-year compounding.",
            f"Transparent multi-currency separation shows exact price return vs FX impact ({context['fx_attribution']['fx_gain_pln']:+,.2f} PLN FX effect).",
            "Clear position sizing discipline across core holdings without excessive tail fragmentation.",
        ],
        "weaknesses": [
            f"Historical peak-to-trough drawdown reached {mdd_str} with {vol_str} annualized volatility, indicating meaningful downside swings.",
            f"Sector tilt toward {top_sectors[0][0] if top_sectors else 'primary sector'} ({top_sectors[0][1]:.1f}% of equities) increases sensitivity to a single macro cycle."
            if top_sectors
            else "Limited sector diversification across active positions.",
            f"High foreign-currency exposure ({wig['portfolio_foreign_asset_weight_pct']:.1f}% non-PLN) leaves PLN-denominated returns exposed to USD/PLN and EUR/PLN fluctuations.",
            "No defensive fixed-income or low-volatility stabilizer sleeve is currently tracked inside the brokerage holdings.",
        ],
        "wig_allocation_comparison": {
            "headline": (
                f"GPW / WIG direct overlap: {wig['portfolio_gpw_equity_weight_pct']:.1f}% · "
                f"Foreign equity tilt: {wig['portfolio_foreign_asset_weight_pct']:.1f}%"
            ),
            "narrative": (
                f"Compared with Poland's broad WIG index (100% PLN-denominated and heavily weighted "
                f"in Financials/Banks ~36%, Consumer/Retail ~16%, and Energy/Utilities ~14%), this "
                f"portfolio allocates {wig['portfolio_gpw_equity_weight_pct']:.1f}% to GPW stocks and "
                f"{wig['portfolio_tech_growth_sectors_pct']:.1f}% to technology/growth segments. "
                f"That creates strong structural complementarity to a domestic WIG exposure while "
                f"introducing full FX translation risk against PLN."
            ),
            "comparison_points": [
                f"Domestic Polish equity weight: {wig['portfolio_gpw_equity_weight_pct']:.1f}% vs 100% in WIG.",
                f"WIG core value/cyclical sectors (Financials, Energy, Materials): {wig['portfolio_wig_core_sectors_pct']:.1f}% vs ~60% in WIG.",
                f"Technology & growth weight: {wig['portfolio_tech_growth_sectors_pct']:.1f}% vs ~14% in WIG.",
                f"Currency mismatch: {wig['portfolio_foreign_asset_weight_pct']:.1f}% foreign currency exposure vs 0% direct FX exposure in WIG.",
            ],
        },
        "actionable_observations": [
            "Review whether your largest sector and single-ticker weights match your intended maximum drawdown tolerance.",
            "Evaluate whether adding a PLN/WIG or broad defensive ETF sleeve aligns with your domestic currency liabilities.",
            "Monitor FX attribution alongside local-currency returns so currency headwinds do not mask underlying stock selection.",
            "Connect your own free Google AI Studio key to run live Gemini 4 Hydrogen analysis and ask interactive follow-up questions.",
        ],
    }


def _sanitize_error_message(message: str, api_key: str | None) -> str:
    cleaned = message or "AI request failed."
    if api_key and api_key in cleaned:
        cleaned = cleaned.replace(api_key, "[REDACTED]")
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
        str(part.get("text", "")) for part in parts if isinstance(part, dict) and part.get("text")
    ]
    combined = "\n".join(texts).strip()
    if not combined:
        raise RuntimeError("Gemini returned an empty response body.")
    return combined


def _friendly_http_error(status: int, detail: str, model: str) -> str:
    if status in (401, 403):
        return "Invalid or unauthorized Google AI Studio API key. Check your key in AI Settings or .env."
    if status == 404:
        return f"Model '{model}' is unavailable on this endpoint. Try selecting Gemini 4 Hydrogen or Gemini 3.8 Flash."
    if status == 429:
        return (
            f"Rate limit or quota reached for '{model}'. Wait a moment or switch to another free-tier "
            f"model (e.g. Gemini 4 Hydrogen or Gemini 3.8 Flash)."
        )
    if status == 503:
        return f"Model '{model}' is temporarily overloaded (503). Retry shortly or switch to Gemini 3.8 Flash."
    return f"Gemini API error ({status}): {detail[:220]}"


_FALLBACK_FREE_MODELS = ("gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.5-flash-lite")


def _call_gemini(
    *,
    api_key: str,
    model: str,
    system_instruction: str,
    contents: list[dict[str, Any]],
    response_schema: dict[str, Any] | None = None,
    temperature: float = 0.35,
    timeout: int = 60,
) -> tuple[str, str]:
    gen_config: dict[str, Any] = {"temperature": temperature}
    if response_schema is not None:
        gen_config["responseMimeType"] = "application/json"
        gen_config["responseSchema"] = response_schema

    body: dict[str, Any] = {
        "system_instruction": {"parts": [{"text": system_instruction}]},
        "contents": contents,
        "generationConfig": gen_config,
    }
    candidates = [model]
    if model in _FALLBACK_FREE_MODELS:
        candidates.extend(m for m in _FALLBACK_FREE_MODELS if m != model)

    last_error: str | None = None
    for idx, candidate in enumerate(candidates):
        url = f"{GEMINI_API_BASE}/{candidate}:generateContent"
        try:
            response = requests.post(
                url,
                headers={
                    "x-goog-api-key": api_key,
                    "Content-Type": "application/json",
                },
                json=body,
                timeout=min(timeout, 35) if idx < len(candidates) - 1 else timeout,
            )
        except requests.Timeout as exc:
            last_error = _sanitize_error_message(
                f"Model '{candidate}' timed out. Try again or switch to Gemini 3.8 Flash.",
                api_key,
            )
            if idx < len(candidates) - 1:
                continue
            raise RuntimeError(last_error) from exc
        except requests.RequestException as exc:
            raise RuntimeError(
                _sanitize_error_message(
                    f"Could not reach Google Gemini API. Check your internet connection ({exc.__class__.__name__}).",
                    api_key,
                )
            ) from exc

        if response.ok:
            return _extract_gemini_text(response.json()), candidate

        detail = response.text
        try:
            detail = response.json().get("error", {}).get("message", detail)
        except Exception:
            pass
        last_error = _sanitize_error_message(
            _friendly_http_error(response.status_code, detail, candidate), api_key
        )
        # Fall back on transient overload (503) so invalid keys (401/403) fail fast.
        if response.status_code == 503 and idx < len(candidates) - 1:
            continue
        raise RuntimeError(last_error)

    raise RuntimeError(last_error or "Gemini API request failed.")


def generate_portfolio_ai_analysis(
    context: dict[str, Any],
    *,
    api_key: str | None = None,
    model: str | None = None,
    language: str = "en",
    timeout: int = 60,
) -> dict[str, Any]:
    """Generate a structured portfolio analysis using Gemini (default: ``gemini-4-hydrogen``)."""
    resolved_key, _source = resolve_api_key(api_key)
    if not resolved_key:
        raise RuntimeError(
            "No Google AI Studio API key configured. Add GOOGLE_API_KEY in .env or save your own key in AI Settings."
        )
    resolved_model = resolve_model(model)

    lang_instruction = (
        "Write all field values in clear, concise, professional Polish (Polski)."
        if str(language).lower().startswith("pl")
        else "Write all field values in clear, concise, professional English."
    )
    system_prompt = (
        "You are a quantitative portfolio analyst embedded inside XTB Portfolio Tracker. "
        "Analyze ONLY the structured JSON portfolio metrics provided by the user. "
        "Be concrete, cite the exact tickers, weights, percentages, and metrics from the JSON, "
        "and never invent holdings or numbers. Frame everything as objective analytical insight, "
        "never personalized licensed investment advice or buy/sell commands. "
        f"{lang_instruction}"
    )
    user_prompt = (
        "Analyze this portfolio JSON and return the required structured JSON response covering:\n"
        "1. Executive summary, portfolio archetype, and risk profile label.\n"
        "2. Portfolio structure (concentration, top holdings, sector/region/currency balance, cash buffer).\n"
        "3. Key strengths (3 to 5 concrete, number-backed points).\n"
        "4. Key weaknesses and risk blind spots (3 to 5 concrete, number-backed points).\n"
        "5. Allocation comparison against Poland's broad WIG index (GPW equity overlap, PLN vs foreign currency exposure, "
        "sector divergence vs WIG's heavy Financials/Energy/Retail weights, and diversification trade-offs).\n"
        "6. Actionable analytical observations (3 to 4 neutral things worth monitoring).\n\n"
        f"PORTFOLIO_JSON:\n{json.dumps(context, ensure_ascii=False)}"
    )

    raw_text, used_model = _call_gemini(
        api_key=resolved_key,
        model=resolved_model,
        system_instruction=system_prompt,
        contents=[{"role": "user", "parts": [{"text": user_prompt}]}],
        response_schema=_ANALYSIS_RESPONSE_SCHEMA,
        temperature=0.3,
        timeout=timeout,
    )

    try:
        parsed = json.loads(_strip_json_fences(raw_text))
        if not isinstance(parsed, dict):
            raise ValueError("Expected JSON object")
    except Exception:
        parsed = {
            "portfolio_archetype": context["structure"]["concentration_label"],
            "risk_profile": "Custom Analysis",
            "executive_summary": raw_text[:900],
            "portfolio_structure": {
                "headline": f"{context['structure']['open_positions_count']} active positions",
                "narrative": raw_text,
                "key_drivers": [],
            },
            "strengths": [],
            "weaknesses": [],
            "wig_allocation_comparison": {
                "headline": f"GPW exposure: {context['wig_comparison']['portfolio_gpw_equity_weight_pct']:.1f}%",
                "narrative": "See summary above.",
                "comparison_points": [],
            },
            "actionable_observations": [],
        }

    parsed["mode"] = "live"
    parsed["model"] = used_model
    return parsed


def ask_portfolio_ai_question(
    context: dict[str, Any],
    question: str,
    *,
    history: list[dict[str, str]] | None = None,
    api_key: str | None = None,
    model: str | None = None,
    timeout: int = 60,
) -> dict[str, Any]:
    """Answer an interactive follow-up question grounded in the portfolio analytics JSON."""
    clean_q = (question or "").strip()
    if not clean_q:
        raise ValueError("Please enter a question about your portfolio.")
    resolved_key, _source = resolve_api_key(api_key)
    if not resolved_key:
        raise RuntimeError(
            "No Google AI Studio API key configured. Add GOOGLE_API_KEY in .env or save your own key in AI Settings."
        )
    resolved_model = resolve_model(model)

    system_prompt = (
        "You are an insightful portfolio analytics assistant inside XTB Portfolio Tracker. "
        "Answer the user's question concisely using ONLY the supplied portfolio analytics JSON "
        "and general financial education. Cite specific tickers, weights, and metrics where relevant. "
        "If the user asks for external live data not present in the JSON (such as analyst price target "
        "revisions or upcoming earnings transcripts), explicitly note that live external enrichment is "
        "not yet connected in this snapshot while giving the best analytical framing from available data. "
        "Always reply in the exact language used in the user's question (English or Polish). "
        "Keep answers clear, structured with short bullet points when helpful, and non-advisory."
    )

    contents: list[dict[str, Any]] = [
        {
            "role": "user",
            "parts": [
                {
                    "text": (
                        "Reference portfolio JSON for this conversation (do not echo raw JSON):\n"
                        f"{json.dumps(context, ensure_ascii=False)}"
                    )
                }
            ],
        },
        {
            "role": "model",
            "parts": [
                {
                    "text": "Understood. I have loaded your portfolio metrics and am ready for your questions."
                }
            ],
        },
    ]

    for turn in (history or [])[-6:]:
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
    )
    return {
        "answer": answer,
        "model": used_model,
    }
