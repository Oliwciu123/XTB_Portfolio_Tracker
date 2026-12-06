"""External market enrichment: Yahoo Finance + Finnhub Earnings & Revisions Radar.

Collects per-holding analyst price targets, 7d/30d EPS revisions, 90d EPS trends,
upcoming earnings dates, historical earnings surprises, recent analyst upgrades/downgrades,
and recent company news with 12-hour local disk caching.

Security model:
- Finnhub API key is optional (Yahoo Finance works free without any key).
- Keys are loaded strictly at runtime from environment, gitignored ``.env``, or user-local
  ``ai_config.json`` under ``app_writable_root()`` — never bundled or written into HTML.
- Offline ``--demo`` mode generates a deterministic synthetic radar with zero network calls.
"""

from __future__ import annotations

import json
import math
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import requests
import yfinance as yf

from stock_portfolio_tracker.paths import app_writable_root, is_frozen
from stock_portfolio_tracker.prices import xtb_to_yahoo

FINNHUB_BASE = "https://finnhub.io/api/v1"
RADAR_CACHE_TTL_SECONDS = 60 * 60 * 12  # 12 hours
_FINNHUB_ENV_NAMES = ("api_key_finnhub", "finnhub_api_key")


def _cache_dir() -> Path:
    path = app_writable_root() / "data" / "cache" / "enrichment"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _safe_cache_name(symbol: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", symbol.upper())
    return f"radar_v1_{clean}.json"


def _parse_dotenv(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return out
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        ck = k.strip().lower()
        cv = v.strip().strip('"').strip("'").strip()
        if ck and cv:
            out[ck] = cv
    return out


def _dotenv_paths() -> list[Path]:
    paths = [Path.cwd() / ".env", app_writable_root() / ".env"]
    if not is_frozen():
        try:
            from stock_portfolio_tracker.parser import find_project_root

            paths.append(find_project_root() / ".env")
        except Exception:
            pass
    seen: list[Path] = []
    for p in paths:
        try:
            rp = p.resolve()
        except OSError:
            rp = p
        if rp not in seen:
            seen.append(rp)
    return seen


def resolve_finnhub_key(explicit_key: str | None = None) -> tuple[str | None, str]:
    """Resolve optional Finnhub API key without leaking secrets."""
    if explicit_key and explicit_key.strip():
        return explicit_key.strip(), "session"

    cfg_path = app_writable_root() / "ai_config.json"
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            if isinstance(cfg, dict):
                saved = str(cfg.get("finnhub_api_key", "") or "").strip()
                if saved:
                    return saved, "local_config"
        except Exception:
            pass

    env_lower = {k.lower(): v.strip() for k, v in os.environ.items() if v and v.strip()}
    for name in _FINNHUB_ENV_NAMES:
        if env_lower.get(name):
            return env_lower[name], "env"

    for env_path in _dotenv_paths():
        parsed = _parse_dotenv(env_path)
        for name in _FINNHUB_ENV_NAMES:
            if parsed.get(name):
                return parsed[name], ".env"

    return None, "none"


def finnhub_config_status() -> dict[str, Any]:
    key, source = resolve_finnhub_key()
    return {"configured": bool(key), "source": source}


def _to_float(val: Any) -> float | None:
    if val is None:
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return None if not math.isfinite(num) else num


def _to_int(val: Any) -> int | None:
    num = _to_float(val)
    return int(round(num)) if num is not None else None


def _consensus_from_counts(
    strong_buy: int, buy: int, hold: int, sell: int, strong_sell: int
) -> tuple[str, int]:
    total = strong_buy + buy + hold + sell + strong_sell
    if total <= 0:
        return "No rating", 0
    score = (strong_buy * 5 + buy * 4 + hold * 3 + sell * 2 + strong_sell * 1) / total
    if score >= 4.35:
        label = "Strong Buy"
    elif score >= 3.55:
        label = "Buy"
    elif score >= 2.6:
        label = "Hold"
    elif score >= 1.8:
        label = "Underperform"
    else:
        label = "Sell"
    return label, total


def _extract_next_earnings_date(calendar: Any) -> str | None:
    if isinstance(calendar, dict):
        raw = calendar.get("Earnings Date")
        dates: list[date] = []
        items = raw if isinstance(raw, (list, tuple)) else ([raw] if raw is not None else [])
        for item in items:
            if isinstance(item, datetime):
                dates.append(item.date())
            elif isinstance(item, date):
                dates.append(item)
            elif isinstance(item, str) and len(item) >= 10:
                try:
                    dates.append(date.fromisoformat(item[:10]))
                except ValueError:
                    pass
        if dates:
            today = date.today()
            upcoming = [d for d in sorted(dates) if d >= today - timedelta(days=2)]
            chosen = upcoming[0] if upcoming else sorted(dates)[-1]
            return chosen.isoformat()
    return None


def _fetch_yahoo_enrichment(yahoo_symbol: str) -> dict[str, Any]:
    out: dict[str, Any] = {
        "current_price": None,
        "target_low": None,
        "target_mean": None,
        "target_median": None,
        "target_high": None,
        "target_upside_pct": None,
        "eps_rev_up_7d": None,
        "eps_rev_down_7d": None,
        "eps_rev_up_30d": None,
        "eps_rev_down_30d": None,
        "eps_rev_net_30d": None,
        "eps_trend_current": None,
        "eps_trend_30d_ago": None,
        "eps_trend_90d_ago": None,
        "eps_trend_change_90d_pct": None,
        "next_earnings_date": None,
        "consensus": "No rating",
        "analyst_count": 0,
        "recent_actions": [],
    }
    try:
        ticker = yf.Ticker(yahoo_symbol)
    except Exception:
        return out

    # 1. Analyst price targets
    try:
        targets = ticker.analyst_price_targets
        if isinstance(targets, dict):
            cur = _to_float(targets.get("current"))
            mean = _to_float(targets.get("mean"))
            median = _to_float(targets.get("median"))
            low = _to_float(targets.get("low"))
            high = _to_float(targets.get("high"))
            out["current_price"] = round(cur, 2) if cur is not None else None
            out["target_mean"] = round(mean, 2) if mean is not None else None
            out["target_median"] = round(median, 2) if median is not None else None
            out["target_low"] = round(low, 2) if low is not None else None
            out["target_high"] = round(high, 2) if high is not None else None
            if cur and cur > 0 and mean and mean > 0:
                out["target_upside_pct"] = round((mean - cur) / cur * 100.0, 2)
    except Exception:
        pass

    # 2. Next earnings date from calendar
    try:
        out["next_earnings_date"] = _extract_next_earnings_date(ticker.calendar)
    except Exception:
        pass

    # 3. EPS revisions (current year / current quarter aggregate)
    try:
        rev = ticker.eps_revisions
        if isinstance(rev, pd.DataFrame) and not rev.empty:
            # Prefer current fiscal year ("0y") if available, else first row
            row = rev.loc["0y"] if "0y" in rev.index else rev.iloc[0]
            up7 = _to_int(row.get("upLast7days"))
            dn7 = _to_int(row.get("downLast7Days"))
            up30 = _to_int(row.get("upLast30days"))
            dn30 = _to_int(row.get("downLast30days"))
            out["eps_rev_up_7d"] = up7
            out["eps_rev_down_7d"] = dn7
            out["eps_rev_up_30d"] = up30
            out["eps_rev_down_30d"] = dn30
            if up30 is not None or dn30 is not None:
                out["eps_rev_net_30d"] = (up30 or 0) - (dn30 or 0)
    except Exception:
        pass

    # 4. EPS trend (current vs 30d / 90d ago for current fiscal year)
    try:
        trend = ticker.eps_trend
        if isinstance(trend, pd.DataFrame) and not trend.empty:
            row = trend.loc["0y"] if "0y" in trend.index else trend.iloc[0]
            cur_eps = _to_float(row.get("current"))
            eps_30 = _to_float(row.get("30daysAgo"))
            eps_90 = _to_float(row.get("90daysAgo"))
            out["eps_trend_current"] = round(cur_eps, 3) if cur_eps is not None else None
            out["eps_trend_30d_ago"] = round(eps_30, 3) if eps_30 is not None else None
            out["eps_trend_90d_ago"] = round(eps_90, 3) if eps_90 is not None else None
            if cur_eps is not None and eps_90 is not None and abs(eps_90) > 1e-6:
                out["eps_trend_change_90d_pct"] = round((cur_eps - eps_90) / abs(eps_90) * 100.0, 2)
    except Exception:
        pass

    # 5. Recommendations summary
    try:
        rec = ticker.recommendations_summary
        if isinstance(rec, pd.DataFrame) and not rec.empty:
            row = rec.iloc[0]
            label, total = _consensus_from_counts(
                _to_int(row.get("strongBuy")) or 0,
                _to_int(row.get("buy")) or 0,
                _to_int(row.get("hold")) or 0,
                _to_int(row.get("sell")) or 0,
                _to_int(row.get("strongSell")) or 0,
            )
            out["consensus"] = label
            out["analyst_count"] = total
    except Exception:
        pass

    # 6. Recent upgrades/downgrades & price target actions
    try:
        ud = ticker.upgrades_downgrades
        if isinstance(ud, pd.DataFrame) and not ud.empty:
            actions: list[dict[str, Any]] = []
            for idx, row in ud.head(4).iterrows():
                dt_str = idx.strftime("%Y-%m-%d") if hasattr(idx, "strftime") else str(idx)[:10]
                firm = str(row.get("Firm", "") or "").strip()
                to_g = str(row.get("ToGrade", "") or "").strip()
                from_g = str(row.get("FromGrade", "") or "").strip()
                action = str(row.get("Action", "") or "").strip()
                pt_act = str(row.get("priceTargetAction", "") or "").strip()
                pt_cur = _to_float(row.get("currentPriceTarget"))
                if firm:
                    actions.append(
                        {
                            "date": dt_str,
                            "firm": firm,
                            "action": action,
                            "from_grade": from_g,
                            "to_grade": to_g,
                            "pt_action": pt_act,
                            "price_target": round(pt_cur, 2) if pt_cur is not None else None,
                        }
                    )
            out["recent_actions"] = actions
    except Exception:
        pass

    return out


def _finnhub_get(path: str, params: dict[str, Any], api_key: str) -> Any:
    try:
        resp = requests.get(
            f"{FINNHUB_BASE}{path}",
            params=params,
            headers={"X-Finnhub-Token": api_key},
            timeout=12,
        )
        if resp.ok:
            return resp.json()
    except Exception:
        pass
    return None


def _is_us_symbol(xtb_symbol: str, yahoo_symbol: str) -> bool:
    return xtb_symbol.upper().endswith(".US") or "." not in yahoo_symbol


def _fetch_finnhub_enrichment(
    xtb_symbol: str, yahoo_symbol: str, finnhub_key: str
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "finnhub_used": False,
        "last_earnings": [],
        "fundamentals": {},
        "news": [],
    }
    if not finnhub_key or not _is_us_symbol(xtb_symbol, yahoo_symbol):
        return out

    fh_sym = yahoo_symbol.upper()
    today = date.today()
    from_date = (today - timedelta(days=14)).isoformat()
    to_date = today.isoformat()

    # 1. Recommendation trend (latest period)
    rec = _finnhub_get("/stock/recommendation", {"symbol": fh_sym}, finnhub_key)
    if isinstance(rec, list) and rec:
        latest = rec[0]
        label, total = _consensus_from_counts(
            _to_int(latest.get("strongBuy")) or 0,
            _to_int(latest.get("buy")) or 0,
            _to_int(latest.get("hold")) or 0,
            _to_int(latest.get("sell")) or 0,
            _to_int(latest.get("strongSell")) or 0,
        )
        if total > 0:
            out["consensus_override"] = label
            out["analyst_count_override"] = total
            out["finnhub_used"] = True

    # 2. Last reported earnings surprises (actual vs estimate)
    earn = _finnhub_get("/stock/earnings", {"symbol": fh_sym, "limit": 2}, finnhub_key)
    if isinstance(earn, list) and earn:
        parsed_earn = []
        for item in earn[:2]:
            act = _to_float(item.get("actual"))
            est = _to_float(item.get("estimate"))
            surp = _to_float(item.get("surprisePercent"))
            period = str(item.get("period", "") or "")
            if period and (act is not None or est is not None):
                parsed_earn.append(
                    {
                        "period": period,
                        "actual": round(act, 3) if act is not None else None,
                        "estimate": round(est, 3) if est is not None else None,
                        "surprise_pct": round(surp, 2) if surp is not None else None,
                    }
                )
        if parsed_earn:
            out["last_earnings"] = parsed_earn
            out["finnhub_used"] = True

    # 3. Core fundamental ratios
    metrics = _finnhub_get("/stock/metric", {"symbol": fh_sym, "metric": "all"}, finnhub_key)
    if isinstance(metrics, dict) and isinstance(metrics.get("metric"), dict):
        m = metrics["metric"]
        fund = {
            "pe_ttm": _to_float(m.get("peTTM")),
            "forward_pe": _to_float(m.get("forwardPE")),
            "week52_high": _to_float(m.get("52WeekHigh")),
            "week52_low": _to_float(m.get("52WeekLow")),
            "roe_ttm": _to_float(m.get("roeTTM")),
            "rev_growth_yoy": _to_float(m.get("revenueGrowthTTMYoy")),
            "gross_margin_ttm": _to_float(m.get("grossMarginTTM")),
        }
        cleaned = {k: round(v, 2) for k, v in fund.items() if v is not None}
        if cleaned:
            out["fundamentals"] = cleaned
            out["finnhub_used"] = True

    # 4. Recent company news (top 3 clean deduplicated headlines)
    news = _finnhub_get(
        "/company-news", {"symbol": fh_sym, "from": from_date, "to": to_date}, finnhub_key
    )
    if isinstance(news, list) and news:
        items: list[dict[str, str]] = []
        seen_titles: set[str] = set()
        for entry in sorted(news, key=lambda x: int(x.get("datetime") or 0), reverse=True):
            headline = str(entry.get("headline", "") or "").strip()
            if not headline:
                continue
            norm = headline.lower()[:70]
            if norm in seen_titles:
                continue
            seen_titles.add(norm)
            ts = int(entry.get("datetime") or 0)
            dt_str = (
                datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d") if ts > 0 else ""
            )
            items.append(
                {
                    "date": dt_str,
                    "headline": headline[:160],
                    "source": str(entry.get("source", "") or "").strip()[:40],
                    "url": str(entry.get("url", "") or "").strip(),
                }
            )
            if len(items) >= 3:
                break
        if items:
            out["news"] = items
            out["finnhub_used"] = True

    return out


def _fetch_single_holding(
    symbol: str,
    weight_pct: float,
    currency: str,
    sector: str,
    market_price: float | None,
    *,
    finnhub_key: str | None,
    use_cache: bool,
    force_refresh: bool,
) -> dict[str, Any]:
    yahoo_sym = xtb_to_yahoo(symbol)
    cache_file = _cache_dir() / _safe_cache_name(symbol)

    cached_data: dict[str, Any] | None = None
    if use_cache and not force_refresh and cache_file.is_file():
        try:
            age = time.time() - cache_file.stat().st_mtime
            if age < RADAR_CACHE_TTL_SECONDS:
                raw = json.loads(cache_file.read_text(encoding="utf-8"))
                # If Finnhub key is newly configured and cached entry lacked Finnhub, refresh US symbols
                if isinstance(raw, dict) and (
                    not finnhub_key
                    or not _is_us_symbol(symbol, yahoo_sym)
                    or raw.get("finnhub_used")
                ):
                    cached_data = raw
        except Exception:
            cached_data = None

    if cached_data is None:
        yh = _fetch_yahoo_enrichment(yahoo_sym)
        fh = _fetch_finnhub_enrichment(symbol, yahoo_sym, finnhub_key or "")
        merged = {**yh}
        if fh.get("consensus_override"):
            merged["consensus"] = fh["consensus_override"]
            merged["analyst_count"] = fh["analyst_count_override"]
        merged["last_earnings"] = fh.get("last_earnings", [])
        merged["fundamentals"] = fh.get("fundamentals", {})
        merged["news"] = fh.get("news", [])
        merged["finnhub_used"] = bool(fh.get("finnhub_used"))
        merged["sources"] = (
            ["Yahoo Finance", "Finnhub"] if merged["finnhub_used"] else ["Yahoo Finance"]
        )
        merged["fetched_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        if use_cache:
            try:
                cache_file.write_text(
                    json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8"
                )
            except OSError:
                pass
    else:
        merged = dict(cached_data)

    # Always stamp live portfolio metadata cleanly
    cur_px = merged.get("current_price")
    if cur_px is None and market_price is not None and market_price > 0:
        cur_px = round(float(market_price), 2)
        merged["current_price"] = cur_px
        t_mean = merged.get("target_mean")
        if t_mean and cur_px > 0:
            merged["target_upside_pct"] = round((float(t_mean) - cur_px) / cur_px * 100.0, 2)

    merged["symbol"] = symbol
    merged["yahoo_symbol"] = yahoo_sym
    merged["weight_pct"] = round(float(weight_pct), 2)
    merged["currency"] = currency
    merged["sector"] = sector
    return merged


def _summarize_radar_metrics(holdings: list[dict[str, Any]]) -> dict[str, Any]:
    w_upside_num = 0.0
    w_upside_den = 0.0
    total_up_30 = 0
    total_dn_30 = 0
    upcoming_list: list[tuple[str, str]] = []

    today_iso = date.today().isoformat()
    for h in holdings:
        w = float(h.get("weight_pct") or 0.0)
        up = _to_float(h.get("target_upside_pct"))
        if up is not None and w > 0:
            w_upside_num += w * up
            w_upside_den += w
        total_up_30 += _to_int(h.get("eps_rev_up_30d")) or 0
        total_dn_30 += _to_int(h.get("eps_rev_down_30d")) or 0
        ed = h.get("next_earnings_date")
        if isinstance(ed, str) and ed >= today_iso:
            upcoming_list.append((ed, str(h.get("symbol", ""))))

    upcoming_list.sort(key=lambda x: x[0])
    next_earn = (
        {"date": upcoming_list[0][0], "symbol": upcoming_list[0][1]} if upcoming_list else None
    )

    all_news: list[dict[str, str]] = []
    for h in holdings:
        sym = str(h.get("symbol", ""))
        for item in (h.get("news") or [])[:2]:
            all_news.append(
                {
                    "symbol": sym,
                    "date": str(item.get("date", "")),
                    "headline": str(item.get("headline", "")),
                    "source": str(item.get("source", "")),
                    "url": str(item.get("url", "")),
                }
            )
    all_news.sort(key=lambda x: x["date"], reverse=True)

    return {
        "weighted_target_upside_pct": (
            round(w_upside_num / w_upside_den, 2) if w_upside_den > 0 else None
        ),
        "covered_weight_pct": round(w_upside_den, 1),
        "eps_revisions_30d_up": total_up_30,
        "eps_revisions_30d_down": total_dn_30,
        "next_earnings": next_earn,
        "news_feed": all_news[:10],
    }


def fetch_earnings_revisions_radar(
    positions: pd.DataFrame,
    *,
    currency: str = "pln",
    finnhub_key: str | None = None,
    use_cache: bool = True,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Fetch Yahoo Finance + optional Finnhub radar for all active open positions."""
    fh_key, fh_source = resolve_finnhub_key(finnhub_key)
    if positions is None or positions.empty:
        return {
            "mode": "live",
            "finnhub_configured": bool(fh_key),
            "finnhub_source": fh_source,
            "holdings": [],
            "summary": _summarize_radar_metrics([]),
        }

    val_col = f"market_value_{currency.lower()}"
    if val_col not in positions.columns:
        val_col = "market_value_pln"
    grouped = (
        positions.groupby("symbol", as_index=False)
        .agg(
            currency=("currency", "first"),
            sector=("sector", "first")
            if "sector" in positions.columns
            else ("currency", lambda _: "Unknown"),
            market_value_report=(val_col, "sum"),
            market_price=("market_price", "first")
            if "market_price" in positions.columns
            else (val_col, lambda _: None),
        )
        .sort_values("market_value_report", ascending=False)
    )
    total_val = float(grouped["market_value_report"].sum()) or 1.0

    jobs = [
        (
            str(row["symbol"]),
            float(row["market_value_report"]) / total_val * 100.0,
            str(row["currency"] or ""),
            str(row["sector"] or "Unknown"),
            _to_float(row.get("market_price")),
        )
        for _, row in grouped.iterrows()
    ]

    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=min(6, max(1, len(jobs)))) as pool:
        futures = [
            pool.submit(
                _fetch_single_holding,
                sym,
                w,
                cur,
                sec,
                px,
                finnhub_key=fh_key,
                use_cache=use_cache,
                force_refresh=force_refresh,
            )
            for sym, w, cur, sec, px in jobs
        ]
        for fut in futures:
            try:
                results.append(fut.result())
            except Exception:
                pass

    results.sort(key=lambda h: float(h.get("weight_pct") or 0.0), reverse=True)
    return {
        "mode": "live",
        "finnhub_configured": bool(fh_key),
        "finnhub_source": fh_source,
        "holdings": results,
        "summary": _summarize_radar_metrics(results),
    }


def build_demo_radar(positions: pd.DataFrame, currency: str = "pln") -> dict[str, Any]:
    """Deterministic zero-network Earnings & Revisions Radar for ``--demo`` & CI."""
    if positions is None or positions.empty:
        return {
            "mode": "demo",
            "finnhub_configured": False,
            "finnhub_source": "demo",
            "holdings": [],
            "summary": _summarize_radar_metrics([]),
        }

    val_col = f"market_value_{currency.lower()}"
    if val_col not in positions.columns:
        val_col = "market_value_pln"
    grouped = (
        positions.groupby("symbol", as_index=False)
        .agg(
            currency=("currency", "first"),
            sector=("sector", "first")
            if "sector" in positions.columns
            else ("currency", lambda _: "Unknown"),
            market_value_report=(val_col, "sum"),
            market_price=("market_price", "first")
            if "market_price" in positions.columns
            else (val_col, lambda _: 100.0),
        )
        .sort_values("market_value_report", ascending=False)
    )
    total_val = float(grouped["market_value_report"].sum()) or 1.0

    # Deterministic synthetic profiles keyed by index so demo screenshots are rich and realistic
    templates = [
        (
            16.4,
            "Buy",
            28,
            7,
            1,
            4.2,
            "2027-01-28",
            5.8,
            "Morgan Stanley",
            "Overweight",
            "Raised PT",
            "Strong quarterly cloud demand lifts forward guidance.",
        ),
        (
            11.2,
            "Strong Buy",
            36,
            9,
            0,
            6.5,
            "2027-02-04",
            8.4,
            "Goldman Sachs",
            "Buy",
            "Maintained",
            "Data-center backlog expands ahead of next product ramp.",
        ),
        (
            6.8,
            "Buy",
            22,
            4,
            2,
            1.9,
            "2027-01-21",
            2.1,
            "JPMorgan",
            "Overweight",
            "Raised PT",
            "Margin expansion outpaces consensus expectations.",
        ),
        (
            -4.5,
            "Hold",
            19,
            1,
            5,
            -3.4,
            "2027-02-11",
            -1.8,
            "Barclays",
            "Equal-Weight",
            "Lowered PT",
            "Cautious near-term commentary weighs on consumer volumes.",
        ),
        (
            19.5,
            "Strong Buy",
            31,
            6,
            1,
            5.1,
            "2027-02-18",
            6.2,
            "BofA Securities",
            "Buy",
            "Raised PT",
            "Enterprise software renewals remain resilient across EMEA.",
        ),
        (
            8.9,
            "Buy",
            15,
            3,
            1,
            2.4,
            "2027-02-25",
            3.5,
            "UBS",
            "Buy",
            "Reiterated",
            "Industrial automation orders stabilize after inventory reset.",
        ),
    ]

    holdings: list[dict[str, Any]] = []
    for idx, (_, row) in enumerate(grouped.iterrows()):
        sym = str(row["symbol"])
        px = round(float(row.get("market_price") or 100.0), 2)
        w = round(float(row["market_value_report"]) / total_val * 100.0, 2)
        is_etf = any(k in str(row["sector"]).lower() for k in ("etf", "diversified"))
        tpl = templates[idx % len(templates)]
        if is_etf:
            holdings.append(
                {
                    "symbol": sym,
                    "yahoo_symbol": xtb_to_yahoo(sym),
                    "weight_pct": w,
                    "currency": str(row["currency"] or ""),
                    "sector": str(row["sector"] or "Diversified ETF"),
                    "current_price": px,
                    "target_low": None,
                    "target_mean": None,
                    "target_median": None,
                    "target_high": None,
                    "target_upside_pct": None,
                    "eps_rev_up_7d": None,
                    "eps_rev_down_7d": None,
                    "eps_rev_up_30d": None,
                    "eps_rev_down_30d": None,
                    "eps_rev_net_30d": None,
                    "eps_trend_current": None,
                    "eps_trend_30d_ago": None,
                    "eps_trend_90d_ago": None,
                    "eps_trend_change_90d_pct": None,
                    "next_earnings_date": None,
                    "consensus": "ETF",
                    "analyst_count": 0,
                    "recent_actions": [],
                    "last_earnings": [],
                    "fundamentals": {},
                    "news": [],
                    "finnhub_used": False,
                    "sources": ["Synthetic Demo"],
                }
            )
            continue

        upside, cons, cnt, up30, dn30, eps90, next_dt, surp, firm, grade, pt_act, headline = tpl
        mean_t = round(px * (1.0 + upside / 100.0), 2)
        low_t = round(mean_t * 0.84, 2)
        high_t = round(mean_t * 1.19, 2)
        holdings.append(
            {
                "symbol": sym,
                "yahoo_symbol": xtb_to_yahoo(sym),
                "weight_pct": w,
                "currency": str(row["currency"] or ""),
                "sector": str(row["sector"] or "Unknown"),
                "current_price": px,
                "target_low": low_t,
                "target_mean": mean_t,
                "target_median": round(mean_t * 0.99, 2),
                "target_high": high_t,
                "target_upside_pct": upside,
                "eps_rev_up_7d": max(0, up30 // 3),
                "eps_rev_down_7d": max(0, dn30 // 3),
                "eps_rev_up_30d": up30,
                "eps_rev_down_30d": dn30,
                "eps_rev_net_30d": up30 - dn30,
                "eps_trend_current": round(5.2 + idx * 0.4, 2),
                "eps_trend_30d_ago": round((5.2 + idx * 0.4) / (1.0 + eps90 / 250.0), 2),
                "eps_trend_90d_ago": round((5.2 + idx * 0.4) / (1.0 + eps90 / 100.0), 2),
                "eps_trend_change_90d_pct": eps90,
                "next_earnings_date": next_dt,
                "consensus": cons,
                "analyst_count": cnt,
                "recent_actions": [
                    {
                        "date": "2026-11-02",
                        "firm": firm,
                        "action": "maintain",
                        "from_grade": grade,
                        "to_grade": grade,
                        "pt_action": pt_act,
                        "price_target": mean_t,
                    }
                ],
                "last_earnings": [
                    {
                        "period": "2026-09-30",
                        "actual": round(1.42 + idx * 0.12, 2),
                        "estimate": round((1.42 + idx * 0.12) / (1.0 + surp / 100.0), 2),
                        "surprise_pct": surp,
                    }
                ],
                "fundamentals": {
                    "pe_ttm": round(21.5 + idx * 2.3, 1),
                    "roe_ttm": round(18.0 + idx * 1.8, 1),
                },
                "news": [
                    {
                        "date": "2026-11-05",
                        "headline": f"{sym}: {headline}",
                        "source": "Demo Wire",
                        "url": "",
                    }
                ],
                "finnhub_used": False,
                "sources": ["Synthetic Demo"],
            }
        )

    return {
        "mode": "demo",
        "finnhub_configured": False,
        "finnhub_source": "demo",
        "holdings": holdings,
        "summary": _summarize_radar_metrics(holdings),
    }


def summarize_radar_for_ai(radar: dict[str, Any] | None) -> dict[str, Any]:
    """Produce a compact, token-efficient radar summary for Gemini prompts."""
    if not radar or not radar.get("holdings"):
        return {}
    compact_holdings = []
    for h in radar["holdings"]:
        compact_holdings.append(
            {
                "symbol": h.get("symbol"),
                "weight_pct": h.get("weight_pct"),
                "current_price": h.get("current_price"),
                "target_mean": h.get("target_mean"),
                "target_low": h.get("target_low"),
                "target_high": h.get("target_high"),
                "target_upside_pct": h.get("target_upside_pct"),
                "consensus": h.get("consensus"),
                "analyst_count": h.get("analyst_count"),
                "eps_rev_up_30d": h.get("eps_rev_up_30d"),
                "eps_rev_down_30d": h.get("eps_rev_down_30d"),
                "eps_trend_change_90d_pct": h.get("eps_trend_change_90d_pct"),
                "next_earnings_date": h.get("next_earnings_date"),
                "last_earnings": (h.get("last_earnings") or [])[:2],
                "recent_actions": (h.get("recent_actions") or [])[:2],
                "fundamentals": h.get("fundamentals") or {},
                "recent_news": [
                    {
                        "date": n.get("date"),
                        "headline": n.get("headline"),
                        "source": n.get("source"),
                    }
                    for n in (h.get("news") or [])[:2]
                ],
                "sources": h.get("sources") or [],
            }
        )
    return {
        "mode": radar.get("mode"),
        "finnhub_active": bool(radar.get("finnhub_configured")),
        "summary": {
            "weighted_target_upside_pct": radar.get("summary", {}).get(
                "weighted_target_upside_pct"
            ),
            "eps_revisions_30d_up": radar.get("summary", {}).get("eps_revisions_30d_up"),
            "eps_revisions_30d_down": radar.get("summary", {}).get("eps_revisions_30d_down"),
            "next_earnings": radar.get("summary", {}).get("next_earnings"),
        },
        "holdings_radar": compact_holdings,
    }
