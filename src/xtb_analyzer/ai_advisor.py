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
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import requests

from xtb_analyzer.enrichment import finnhub_config_status, summarize_radar_for_ai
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
        "badge": "Free tier · Fast",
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


def save_local_ai_config(
    api_key: str | None = None,
    model: str | None = None,
    finnhub_api_key: str | None = None,
) -> dict[str, Any]:
    """Persist BYOK settings strictly in per-user app storage (outside git & release builds)."""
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
    return {
        "configured": bool(key),
        "source": source,
        "finnhub_configured": bool(fh.get("configured")),
        "finnhub_source": str(fh.get("source", "none")),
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


def _is_tech_growth_sector(sector: str) -> bool:
    low = (sector or "").lower()
    return any(
        k in low
        for k in ("tech", "semicond", "software", "communic", "internet", "ai", "cloud", "media")
    )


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


def build_stress_test_data(data: ReportData) -> dict[str, Any]:
    """Build client-side What-If Stress Test inputs directly from current holdings & cash."""
    cur = data.currency.upper()
    cur_l = data.currency.lower()
    nav_df = data.nav
    latest_nav = float(nav_df[f"nav_{cur_l}"].iloc[-1]) if not nav_df.empty else 0.0
    latest_cash = float(nav_df[f"cash_{cur_l}"].iloc[-1]) if not nav_df.empty else 0.0

    val_col = f"market_value_{cur_l}"
    if val_col not in data.positions.columns and not data.positions.empty:
        val_col = "market_value_pln"

    holdings: list[dict[str, Any]] = []
    local_holdings_by_ccy: dict[str, float] = {"PLN": 0.0, "USD": 0.0, "EUR": 0.0}
    holdings_total = 0.0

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
            )
            .sort_values("market_value_report", ascending=False)
        )
        for idx, (_, row) in enumerate(grouped.iterrows()):
            mv_rep = float(row["market_value_report"])
            mv_loc = float(row["market_value_local"])
            pos_cur = str(row["currency"] or cur).upper()
            sec = str(row["sector"] or "Unknown")
            holdings_total += mv_rep
            if pos_cur in local_holdings_by_ccy:
                local_holdings_by_ccy[pos_cur] += mv_loc
            holdings.append(
                {
                    "symbol": str(row["symbol"]),
                    "sector": sec,
                    "currency": pos_cur,
                    "market_value": round(mv_rep, 2),
                    "weight_nav_pct": round((mv_rep / latest_nav * 100.0), 2)
                    if latest_nav > 0
                    else 0.0,
                    "is_tech_growth": _is_tech_growth_sector(sec),
                    "is_top_holding": idx == 0,
                }
            )

    # Compute cash breakdown by account currency in report currency so FX shocks affect foreign cash too.
    cash_by_currency: dict[str, float] = {"PLN": 0.0, "USD": 0.0, "EUR": 0.0}
    if not nav_df.empty and latest_cash > 0.0:
        last_row = nav_df.iloc[-1]
        nav_pln = float(last_row.get("nav_pln", 0.0) or 0.0)
        nav_usd = float(last_row.get("nav_usd", 0.0) or 0.0)
        nav_eur = float(last_row.get("nav_eur", 0.0) or 0.0)
        # Implied conversion factor from each currency to report currency: nav_{cur} / nav_{ccy}
        nav_map = {"PLN": nav_pln, "USD": nav_usd, "EUR": nav_eur}
        target_nav = nav_map.get(cur, nav_pln)
        raw_cash_rep: dict[str, float] = {}
        for ccy in ("PLN", "USD", "EUR"):
            local_col = f"local_{ccy.lower()}"
            if local_col in nav_df.columns and nav_map[ccy] > 0 and target_nav > 0:
                local_cash = max(
                    0.0, float(last_row[local_col]) - local_holdings_by_ccy.get(ccy, 0.0)
                )
                rate_to_target = target_nav / nav_map[ccy]
                raw_cash_rep[ccy] = local_cash * rate_to_target
        raw_sum = sum(raw_cash_rep.values())
        if raw_sum > 0:
            scale = latest_cash / raw_sum
            for ccy, amt in raw_cash_rep.items():
                cash_by_currency[ccy] = round(amt * scale, 2)
        else:
            cash_by_currency[cur if cur in cash_by_currency else "PLN"] = round(latest_cash, 2)

    return {
        "currency": cur,
        "total_nav": round(latest_nav, 2),
        "holdings_total": round(holdings_total, 2),
        "cash_total": round(latest_cash, 2),
        "cash_by_currency": cash_by_currency,
        "top_symbol": holdings[0]["symbol"] if holdings else "",
        "holdings": holdings,
    }


def build_portfolio_ai_context(
    data: ReportData, radar: dict[str, Any] | None = None
) -> dict[str, Any]:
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

    if not nav_df.empty and latest_nav > 0 and latest_cash > 0:
        cash_share = round(cash_weight_pct, 2)
        if cash_share > 0.05:
            currency_weights["Cash"] = cash_share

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
        "benchmarks_return_pct": benchmarks_comparison,
        "fx_attribution": {
            "investment_gain_pln": round(float(attr.investment_gain_pln), 2),
            "fx_gain_pln": round(float(attr.fx_gain_pln), 2),
            "total_gain_pln": round(float(attr.total_gain_pln), 2),
        },
        "external_enrichment": enrichment_summary,
    }


def build_demo_ai_preview(context: dict[str, Any], language: str = "en") -> dict[str, Any]:
    """Deterministic, zero-network structural brief shown in ``--demo`` mode."""
    is_pl = str(language).lower().startswith("pl")
    val = context["valuation"]
    risk = context["risk"]
    st = context["structure"]
    cur = context["report_currency"]
    ext = context.get("external_enrichment") or {}
    ext_summary = ext.get("summary") or {}
    ext_holdings = ext.get("holdings_radar") or []

    top_holdings = st["holdings"][:3]
    top_names = ", ".join(
        f"{h['symbol']} ({h['weight_of_equities_pct']:.1f}%)" for h in top_holdings
    ) or ("Brak otwartych pozycji" if is_pl else "No open equity holdings")
    top_sectors = list(st["sectors_pct"].items())[:3]
    sector_str = ", ".join(f"{name} ({w:.1f}%)" for name, w in top_sectors) or (
        "Niesklasyfikowany" if is_pl else "Unclassified"
    )
    roi = val.get("roi_pct")
    roi_str = f"{roi:+.2f}%" if roi is not None else "n/a"
    mdd = risk.get("max_drawdown_pct")
    mdd_str = f"{mdd:.2f}%" if mdd is not None else "n/a"
    vol = risk.get("volatility_annual_pct")
    vol_str = f"{vol:.1f}%" if vol is not None else "n/a"

    w_upside = ext_summary.get("weighted_target_upside_pct")
    up30 = int(ext_summary.get("eps_revisions_30d_up") or 0)
    dn30 = int(ext_summary.get("eps_revisions_30d_down") or 0)
    nxt = ext_summary.get("next_earnings") or {}
    radar_highlights: list[str] = []
    for rh in ext_holdings[:3]:
        sym = rh.get("symbol", "")
        up = rh.get("target_upside_pct")
        cons = rh.get("consensus", "")
        u30 = rh.get("eps_rev_up_30d")
        d30 = rh.get("eps_rev_down_30d")
        ed = rh.get("next_earnings_date")
        if up is not None:
            if is_pl:
                rev_txt = f", rewizje EPS 30d: +{u30}/-{d30}" if u30 is not None else ""
                ed_txt = f", najbliższe wyniki: {ed}" if ed else ""
                radar_highlights.append(
                    f"{sym}: średnia cena docelowa daje potencjał {up:+.1f}% ({cons}){rev_txt}{ed_txt}."
                )
            else:
                rev_txt = f", 30d EPS revisions +{u30}/-{d30}" if u30 is not None else ""
                ed_txt = f", next earnings {ed}" if ed else ""
                radar_highlights.append(
                    f"{sym}: mean analyst target implies {up:+.1f}% upside ({cons}){rev_txt}{ed_txt}."
                )

    if is_pl:
        return {
            "mode": "demo_preview",
            "model": DEFAULT_GEMINI_MODEL,
            "language": "pl",
            "portfolio_archetype": "Skoncentrowany portfel akcyjny (podgląd demo)",
            "risk_profile": "Podwyższona zmienność"
            if (vol or 0) >= 22
            else "Umiarkowany profil wzrostowy",
            "executive_summary": (
                f"Portfel demonstracyjny obejmuje {st['open_positions_count']} otwartych pozycji o łącznej "
                f"wartości {val['nav']:,.2f} {cur} (gotówka: {val['cash_weight_pct']:.1f}%) i osiągnął "
                f"skumulowaną stopę zwrotu ROI {roi_str} w okresie {context['period']['days']} dni. "
                f"Trzy największe pozycje ({top_names}) odpowiadają za {st['top3_weight_pct']:.1f}% części akcyjnej."
            ),
            "portfolio_structure": {
                "headline": (
                    f"{st['open_positions_count']} otwartych pozycji · "
                    f"Udział TOP 3: {st['top3_weight_pct']:.1f}% · "
                    f"Efektywna liczba pozycji: {st['effective_positions']:.1f}"
                ),
                "narrative": (
                    f"Kapitał akcyjny jest rozłożony pomiędzy {len(st['sectors_pct'])} sektorów, z przewagą "
                    f"{sector_str} (wskaźnik koncentracji HHI: {st['hhi']:.0f}). "
                    f"Bufor gotówkowy wynosi {val['cash_weight_pct']:.1f}% wartości portfela."
                ),
                "key_drivers": [
                    f"Największa pozycja to {top_holdings[0]['symbol']} ({st['top1_weight_pct']:.1f}% portfela akcji)."
                    if top_holdings
                    else "Portfel składa się obecnie wyłącznie z gotówki.",
                    f"Łączny udział 3 największych spółek wynosi {st['top3_weight_pct']:.1f}% (TOP 5: {st['top5_weight_pct']:.1f}%).",
                    f"Dominujące sektory w portfelu: {sector_str}.",
                ],
            },
            "strengths": [
                f"Zdywersyfikowana ekspozycja geograficzna ({', '.join(f'{k}: {v:.1f}%' for k, v in st['regions_pct'].items())}) ogranicza ryzyko pojedynczego rynku.",
                f"Niski udział niepracującej gotówki ({val['cash_weight_pct']:.1f}% NAV) pozwala w pełni uczestniczyć w długoterminowym wzroście.",
                f"Wyraźny podział zysku na wynik z samych spółek ({context['fx_attribution']['investment_gain_pln']:+,.2f} PLN) oraz wpływ kursów walut.",
            ],
            "weaknesses": [
                f"Historyczne maksymalne obsunięcie kapitału wyniosło {mdd_str} przy rocznej zmienności {vol_str}.",
                f"Koncentracja w głównym sektorze ({top_sectors[0][0]}: {top_sectors[0][1]:.1f}%) zwiększa wrażliwość na cykl koniunkturalny."
                if top_sectors
                else "Ograniczona dywersyfikacja sektorowa portfela.",
                "Brak wydzielonej części defensywnej (np. obligacji skarbowych) amortyzującej głębsze spadki rynkowe.",
            ],
            "earnings_and_analyst_signals": {
                "headline": (
                    f"Ważony potencjał cen docelowych: {w_upside:+.1f}% · "
                    f"Rewizje EPS (30d): +{up30} w górę / -{dn30} w dół"
                    if w_upside is not None
                    else "Podgląd radaru wyników i prognoz analityków"
                ),
                "narrative": (
                    f"Dane demonstracyjne radaru wskazują na przewagę pozytywnych rewizji prognoz EPS w ostatnich 30 dniach "
                    f"(+{up30} wobec -{dn30}). Najbliższa publikacja wyników w portfelu przypada dla "
                    f"{nxt.get('symbol', 'spółek portfelowych')} ({nxt.get('date', 'wkrótce')})."
                ),
                "highlights": radar_highlights
                or [
                    "Podłącz bezpłatny klucz Google AI Studio i opcjonalny klucz Finnhub, aby pobierać żywe rewizje EPS i newsy."
                ],
            },
            "key_takeaways": [
                "Sprawdź w symulatorze szoków poniżej, jak ewentualna korekta głównego sektora lub największej spółki wpłynie na wartość portfela.",
                "Śledź spółki z negatywnymi rewizjami prognoz EPS przed zbliżającymi się datami publikacji wyników kwartalnych.",
                "Dodaj własny klucz Google AI Studio w ustawieniach, aby generować analizę na żywo modelem Gemini 4 Hydrogen.",
            ],
        }

    return {
        "mode": "demo_preview",
        "model": DEFAULT_GEMINI_MODEL,
        "language": "en",
        "portfolio_archetype": f"{st['concentration_label']} Equity Portfolio",
        "risk_profile": "Elevated Volatility" if (vol or 0) >= 22 else "Moderate Growth",
        "executive_summary": (
            f"This demo portfolio holds {st['open_positions_count']} active positions totaling "
            f"{val['nav']:,.2f} {cur} with a {val['cash_weight_pct']:.1f}% cash buffer and cumulative "
            f"ROI of {roi_str} over {context['period']['days']} days. "
            f"Top holdings ({top_names}) account for {st['top3_weight_pct']:.1f}% of invested equity."
        ),
        "portfolio_structure": {
            "headline": (
                f"{st['open_positions_count']} open holdings · "
                f"Top-3 weight {st['top3_weight_pct']:.1f}% · "
                f"Effective positions {st['effective_positions']:.1f}"
            ),
            "narrative": (
                f"Equity capital is distributed across {len(st['sectors_pct'])} sectors led by "
                f"{sector_str}, with an HHI concentration score of {st['hhi']:.0f}. "
                f"Cash represents {val['cash_weight_pct']:.1f}% of total NAV."
            ),
            "key_drivers": [
                f"Largest single position: {top_holdings[0]['symbol']} at {st['top1_weight_pct']:.1f}% of equities."
                if top_holdings
                else "Portfolio currently holds cash only.",
                f"Top 3 positions represent {st['top3_weight_pct']:.1f}% of invested equities (top 5: {st['top5_weight_pct']:.1f}%).",
                f"Primary sector exposures: {sector_str}.",
            ],
        },
        "strengths": [
            f"Broad market diversification ({', '.join(f'{k}: {v:.1f}%' for k, v in st['regions_pct'].items())}) reduces single-market dependency.",
            f"Low uninvested cash share ({val['cash_weight_pct']:.1f}% of NAV) keeps capital actively compounding.",
            f"Clear separation between stock-selection gain ({context['fx_attribution']['investment_gain_pln']:+,.2f} PLN) and currency effects.",
        ],
        "weaknesses": [
            f"Historical peak-to-trough drawdown reached {mdd_str} with {vol_str} annualized volatility.",
            f"Heavy tilt toward {top_sectors[0][0]} ({top_sectors[0][1]:.1f}% of equities) raises sensitivity to a single sector cycle."
            if top_sectors
            else "Limited sector diversification across active positions.",
            "No defensive fixed-income or low-volatility stabilizer sleeve is currently tracked in these accounts.",
        ],
        "earnings_and_analyst_signals": {
            "headline": (
                f"Weighted target upside: {w_upside:+.1f}% · "
                f"30-day EPS revisions: +{up30} up / -{dn30} down"
                if w_upside is not None
                else "Earnings, analyst targets & revision snapshot"
            ),
            "narrative": (
                f"Across covered holdings, 30-day analyst EPS revisions stand at +{up30} upward vs -{dn30} downward. "
                f"The next scheduled earnings report on the radar is {nxt.get('symbol', 'upcoming')} "
                f"({nxt.get('date', 'TBD')})."
            ),
            "highlights": radar_highlights
            or [
                "Connect a free Google AI Studio key and optional Finnhub key to inspect live EPS revisions, analyst actions, and news."
            ],
        },
        "key_takeaways": [
            "Use the What-If Stress Test below to gauge how a sector pullback or top-holding shock impacts total NAV.",
            "Watch holdings with downward 30-day EPS revisions closely ahead of their upcoming earnings dates.",
            "Connect your own free Google AI Studio key to run live Gemini 4 Hydrogen summaries and ask detailed questions.",
        ],
    }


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
            f"Rate limit or quota reached for '{model}'. Wait a moment or manually switch to another "
            f"free-tier model (e.g. Gemini 3.8 Flash)."
        )
    if status == 503:
        return (
            f"Selected model '{model}' is temporarily overloaded (HTTP 503) after multiple retries. "
            f"Please click retry in a few seconds or manually pick Gemini 3.8 Flash."
        )
    return f"Gemini API error ({status}): {detail[:220]}"


def _compact_context_for_prompt(context: dict[str, Any]) -> str:
    """Serialize portfolio context compactly (no null/empty noise) for fast Gemini responses."""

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
    retry_delays: tuple[float, ...] = (1.5, 3.0),
) -> tuple[str, str]:
    """Call the exact user-selected Gemini model; retries transient 503s without silent model downgrade."""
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
                    f"Please retry or manually choose Gemini 3.8 Flash.",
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
        # Retry ONLY transient 503 overload on the exact selected model — never silently downgrade!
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
    retry_delays: tuple[float, ...] = (1.5, 3.0),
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
            "CRITICAL LANGUAGE RULE: Write 100% of EVERY JSON field value — including portfolio_archetype, "
            "risk_profile, headlines, narratives, and every bullet — in natural, clean, idiomatic Polish (Polski). "
            "Do NOT insert untranslated English headings, ratings, or finance anglicisms such as "
            "'Portfolio Structure', 'Risk Profile', 'Elevated Volatility', 'Focused Conviction', 'Strong Buy', "
            "'Hold', 'Target Upside', 'drawdown', 'upside', 'cash drag', 'momentum', 'headwinds', 'outperform'. "
            "Always translate them naturally into Polish (e.g. 'Silne Kupuj', 'Kupuj', 'Trzymaj', "
            "'obsunięcie kapitału', 'potencjał wzrostu do ceny docelowej', 'bufor gotówkowy'). "
            "Keep ONLY official ticker symbols (e.g. NVDA.US) and universal abbreviations "
            "(PLN, USD, EUR, EPS, P/E, ROI, TWR, XIRR, NAV, ETF)."
        )
    else:
        lang_instruction = "Write 100% of EVERY JSON field value in clear, crisp, natural English."

    system_prompt = (
        "You are a disciplined quantitative portfolio analyst embedded inside XTB Portfolio Tracker. "
        "Analyze ONLY the structured PORTFOLIO_JSON (including external_enrichment from Yahoo Finance and Finnhub). "
        "STYLE & READABILITY RULES: "
        "Write for effortless single-column reading: keep executive_summary to 2-3 punchy sentences, "
        "each section narrative to 2-3 crisp sentences, and each bullet to 1-2 short, concrete sentences "
        "citing exact tickers, weights, price targets, EPS revisions, earnings dates, or news headlines. "
        "Never invent numbers, holdings, or news not present in PORTFOLIO_JSON. "
        "Do NOT compare the portfolio to Poland's WIG index or GPW benchmarks, and do NOT dwell on foreign-currency share "
        "as a headline criticism unless it is a concrete risk driver. "
        "Frame all commentary as objective analytical insight, never licensed investment advice or buy/sell orders. "
        f"{lang_instruction}"
    )

    user_prompt = (
        "Create a crisp, high-signal portfolio summary JSON covering:\n"
        "1. portfolio_archetype, risk_profile, and executive_summary (2-3 concise sentences with exact NAV, ROI, and core drivers).\n"
        "2. portfolio_structure: headline, short narrative, and 3-4 concrete key_drivers bullets (top holdings, sector/region balance, concentration, cash).\n"
        "3. strengths: 3-4 short, concrete, number-backed bullets.\n"
        "4. weaknesses: 3-4 short, concrete risk and vulnerability bullets.\n"
        "5. earnings_and_analyst_signals: analyze external_enrichment (analyst price targets & upside %, 30-day EPS revisions, "
        "90-day EPS trend, upcoming earnings dates, recent earnings surprises, recent upgrades/downgrades, and concrete company news headlines). "
        "Provide headline, short narrative, and 3-4 ticker-specific highlights. If a holding lacks coverage (e.g. ETFs), state that concisely.\n"
        "6. key_takeaways: 3 short neutral monitoring checkpoints.\n\n"
        f"PORTFOLIO_JSON:\n{_compact_context_for_prompt(context)}"
    )

    raw_text, used_model = _call_gemini(
        api_key=resolved_key,
        model=resolved_model,
        system_instruction=system_prompt,
        contents=[{"role": "user", "parts": [{"text": user_prompt}]}],
        response_schema=_ANALYSIS_RESPONSE_SCHEMA,
        temperature=0.3,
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


def ask_portfolio_ai_question(
    context: dict[str, Any],
    question: str,
    *,
    history: list[dict[str, str]] | None = None,
    api_key: str | None = None,
    model: str | None = None,
    language: str | None = None,
    timeout: int = 110,
    retry_delays: tuple[float, ...] = (1.5, 3.0),
) -> dict[str, Any]:
    """Answer a detailed portfolio question grounded strictly in PORTFOLIO_JSON & market radar."""
    clean_q = (question or "").strip()
    if not clean_q:
        raise ValueError("Please enter a question about your portfolio.")
    resolved_key, _source = resolve_api_key(api_key)
    if not resolved_key:
        raise RuntimeError(
            "No Google AI Studio API key configured. Add GOOGLE_API_KEY in .env or save your key in API Keys."
        )
    resolved_model = resolve_model(model)

    lang_hint = ""
    if language and str(language).lower().startswith("pl"):
        lang_hint = "If the user's question is in Polish, respond 100% in natural Polish with zero English jargon insertions. "

    system_prompt = (
        "You are a precise, honest portfolio analytics assistant inside XTB Portfolio Tracker. "
        "You have access ONLY to the PORTFOLIO_JSON supplied in this conversation, which contains the user's "
        "holdings, performance, risk metrics, FX attribution, and external_enrichment (Yahoo Finance & Finnhub "
        "analyst price targets, EPS revisions, consensus ratings, earnings dates/surprises, key fundamental ratios, "
        "and recent company news headlines). "
        "STRICT ANTI-HALLUCINATION HONESTY RULE: "
        "If the user asks a specific question whose factual answer is NOT present in PORTFOLIO_JSON "
        "(for example: full income/cash-flow statements, insider trading, options chains, earnings call transcripts, "
        "tickers outside this portfolio, missing analyst/news coverage for an ETF or local stock, or unverified current events), "
        "you MUST NOT guess, estimate, or pull unverified facts from memory. "
        "Instead, state clearly and directly in the user's language that you do not have access to that data in the "
        "current portfolio and market radar snapshot, and therefore cannot answer that question (or that specific part). "
        "When data IS available in PORTFOLIO_JSON, answer concisely and concretely with exact tickers and numbers, "
        "formatted with short paragraphs and clean Markdown bullet points (`- **Label:** detail`). "
        "Always reply in the exact language of the user's question (Polish or English). "
        f"{lang_hint}"
        "Never give licensed investment advice or direct buy/sell orders."
    )

    contents: list[dict[str, Any]] = [
        {
            "role": "user",
            "parts": [
                {
                    "text": (
                        "Reference PORTFOLIO_JSON for this conversation (do not echo raw JSON):\n"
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
                        "Understood. I will answer strictly from PORTFOLIO_JSON and explicitly say "
                        "when requested information is unavailable."
                    )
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
        temperature=0.3,
        timeout=timeout,
        retry_delays=retry_delays,
    )
    return {
        "answer": answer,
        "model": used_model,
    }
