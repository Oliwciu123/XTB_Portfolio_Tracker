"""25-point Qualitative ('Soft Analysis') Scorecard powered by Yahoo financials + Gemini Web Grounding.

Architecture (3-layer grounding):
1. Hard Quantitative Evidence (Yahoo Finance, 12h disk cache):
   - Multi-year R&D spending trend (directly answers criterion #5),
   - Goodwill & intangible assets ratio (#2),
   - Multi-year revenue CAGR, gross/operating/FCF margins, CapEx intensity (#1, #12, #20, #22),
   - Official business profile (``longBusinessSummary``) + optional user notes.
2. Live Google Search Grounding inside Google Gemini API (``tools: [{"google_search": {}}]``):
   - Enables live web lookup for moat, market share, brand strength, switching costs, and industry
     competition, returning clickable source URLs from ``groundingMetadata.groundingChunks``.
   - Automatically omits ``google_search`` on unsupported open-weight models (e.g. Gemma) and falls
     back cleanly if an endpoint rejects the tool parameter.
3. Human-in-the-Loop Interactive Scoring:
   - Every one of the 25 criteria is scored ``1``, ``0.5``, or ``0`` (max 25.0 points) across
     Company (10), Product (6), and Environment (9), with full manual override and local storage.
"""

from __future__ import annotations

import json
import math
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import pandas as pd
import requests
import yfinance as yf

from stock_portfolio_tracker.agy_bridge import SOFT_ANALYSIS_DUAL_MODELS, run_agy_prompt
from stock_portfolio_tracker.ai_advisor import (
    GEMINI_API_BASE,
    _extract_gemini_text,
    _friendly_http_error,
    _parse_json_object,
    _sanitize_error_message,
    _supports_thinking_level,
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
from stock_portfolio_tracker.paths import app_writable_root
from stock_portfolio_tracker.prices import xtb_to_yahoo

QUAL_CACHE_TTL_SECONDS = 60 * 60 * 12  # 12 hours

# Exact 25 criteria across 3 pillars: Company (10), Product (6), Environment (9)
QUALITATIVE_CRITERIA: tuple[dict[str, str], ...] = (
    # --- Company / Spółka (10) ---
    {
        "id": "c01",
        "pillar": "company",
        "en": "In growth, shakeout, or early mature lifecycle stage",
        "pl": "Znajduje się w fazie: growth, shakeout lub wczesny mature",
    },
    {
        "id": "c02",
        "pillar": "company",
        "en": "Possesses unique know-how and intangible assets",
        "pl": "Spółka posiada unikalne know-how i wartości niematerialne",
    },
    {
        "id": "c03",
        "pillar": "company",
        "en": "Has geographic diversification",
        "pl": "Spółka posiada dywersyfikację geograficzną",
    },
    {
        "id": "c04",
        "pillar": "company",
        "en": "Has product / revenue-stream diversification",
        "pl": "Spółka posiada dywersyfikację produktową",
    },
    {
        "id": "c05",
        "pillar": "company",
        "en": "Consistently increases R&D spending",
        "pl": "Spółka wydaje coraz więcej na R&D",
    },
    {
        "id": "c06",
        "pillar": "company",
        "en": "Possesses a strong corporate brand",
        "pl": "Spółka posiada silną markę własną",
    },
    {
        "id": "c07",
        "pillar": "company",
        "en": "Possesses strong product brand(s)",
        "pl": "Spółka posiada silną markę produktową",
    },
    {
        "id": "c08",
        "pillar": "company",
        "en": "Still has meaningful room for growth",
        "pl": "Jest jeszcze miejsce na rozwój",
    },
    {
        "id": "c09",
        "pillar": "company",
        "en": "Has new addressable markets to capture",
        "pl": "Są jeszcze nowe rynki do zdobycia",
    },
    {
        "id": "c10",
        "pillar": "company",
        "en": "Operates in a future-oriented, secular growth industry",
        "pl": "Branża jest przyszłościowa",
    },
    # --- Product / Produkt (6) ---
    {
        "id": "p01",
        "pillar": "product",
        "en": "Product cannot be easily substituted (high switching costs)",
        "pl": "Jej produktu nie można łatwo zastąpić",
    },
    {
        "id": "p02",
        "pillar": "product",
        "en": "Product is easily scalable",
        "pl": "Jej produkt jest łatwo skalowalny",
    },
    {
        "id": "p03",
        "pillar": "product",
        "en": "Product can adapt / expand into new use cases",
        "pl": "Jej produkt może zmienić zastosowanie",
    },
    {
        "id": "p04",
        "pillar": "product",
        "en": "Product holds a large and stable market share",
        "pl": "Jej produkt ma duży i stabilny udział w rynku",
    },
    {
        "id": "p05",
        "pillar": "product",
        "en": "Product exhibits network effects",
        "pl": "Jej produkt posiada cechy networkingowe",
    },
    {
        "id": "p06",
        "pillar": "product",
        "en": "Product is unique and innovative",
        "pl": "Jej produkt jest unikalny i innowacyjny",
    },
    # --- Environment / Otoczenie (9) ---
    {
        "id": "e01",
        "pillar": "environment",
        "en": "Low competitive intensity in the industry",
        "pl": "W branży istnieje mała konkurencja",
    },
    {
        "id": "e02",
        "pillar": "environment",
        "en": "Operates in near-monopoly or tight oligopoly conditions",
        "pl": "Spółka działa w warunkach bliskich monopolu",
    },
    {
        "id": "e03",
        "pillar": "environment",
        "en": "Difficult for new entrants to enter the market",
        "pl": "Nowym graczom trudno jest wejść na rynek",
    },
    {
        "id": "e04",
        "pillar": "environment",
        "en": "Financial / capital barrier to entry is high",
        "pl": "Finansowa bariera wejścia jest wysoka",
    },
    {
        "id": "e05",
        "pillar": "environment",
        "en": "Company holds clear competitive advantages (moat)",
        "pl": "Spółka ma przewagi nad konkurencją",
    },
    {
        "id": "e06",
        "pillar": "environment",
        "en": "Price is secondary in customers' purchasing decisions",
        "pl": "Kryterium ceny jest mało istotne przy decyzji zakupowej",
    },
    {
        "id": "e07",
        "pillar": "environment",
        "en": "Customers cannot exert strong pricing pressure",
        "pl": "Konsumenci nie posiadają możliwości wywarcia presji cenowej",
    },
    {
        "id": "e08",
        "pillar": "environment",
        "en": "Demand for this product category is structurally growing",
        "pl": "Popyt na tę kategorię produktu jest cały czas rosnący",
    },
    {
        "id": "e09",
        "pillar": "environment",
        "en": "Customers show strong loyalty to the brand and products",
        "pl": "Klienci są lojalni wobec marki i jej produktów",
    },
)

PILLAR_META: dict[str, dict[str, Any]] = {
    "company": {"en": "Company", "pl": "Spółka", "max": 10},
    "product": {"en": "Product", "pl": "Produkt", "max": 6},
    "environment": {"en": "Environment", "pl": "Otoczenie", "max": 9},
}


def snap_score(value: Any) -> float:
    """Snap any numeric score strictly onto the allowed {0.0, 0.5, 1.0} grid."""
    try:
        num = float(value)
    except (TypeError, ValueError):
        return 0.5
    if not math.isfinite(num):
        return 0.5
    if num >= 0.75:
        return 1.0
    if num >= 0.25:
        return 0.5
    return 0.0


def summarize_qualitative_scores(scores: dict[str, Any]) -> dict[str, Any]:
    """Compute pillar totals, overall 0..25 score, percentage, and moat quality tier."""
    totals = {"company": 0.0, "product": 0.0, "environment": 0.0}
    for crit in QUALITATIVE_CRITERIA:
        cid = crit["id"]
        val = snap_score(scores.get(cid, 0.0)) if cid in scores else 0.0
        totals[crit["pillar"]] += val

    total = round(sum(totals.values()), 1)
    pct = round(total / 25.0 * 100.0, 1)
    if total >= 21.0:
        tier, tone = "Wide-Moat Compounder", "elite"
    elif total >= 17.5:
        tier, tone = "High-Quality Business", "strong"
    elif total >= 13.5:
        tier, tone = "Selective / Moderate Moat", "moderate"
    else:
        tier, tone = "Weak Qualitative Profile", "caution"

    return {
        "total": total,
        "max_total": 25,
        "pct": pct,
        "tier": tier,
        "tone": tone,
        "pillars": {
            "company": {"score": round(totals["company"], 1), "max": 10},
            "product": {"score": round(totals["product"], 1), "max": 6},
            "environment": {"score": round(totals["environment"], 1), "max": 9},
        },
    }


# ---------------------------------------------------------------------------
# Local Per-User Score Persistence (never committed, never bundled)
# ---------------------------------------------------------------------------


def _saved_scores_path() -> Path:
    return app_writable_root() / "qualitative_scores.json"


def load_saved_qualitative_scores() -> dict[str, dict[str, Any]]:
    path = _saved_scores_path()
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {str(k).upper(): v for k, v in raw.items() if isinstance(v, dict)}
    except Exception:
        pass
    return {}


def _now_warsaw_stamp() -> tuple[str, str]:
    """Return ``('YYYY-MM-DD HH:MM CET', 'YYYY-MM-DD')`` in Polish local time."""
    now = datetime.now(ZoneInfo("Europe/Warsaw"))
    tz = now.tzname() or "CET"
    return f"{now.strftime('%Y-%m-%d %H:%M')} {tz}", now.strftime("%Y-%m-%d")


def save_qualitative_score(
    symbol: str,
    record: dict[str, Any],
    *,
    append_history: bool = True,
) -> dict[str, Any]:
    """Persist a company's 25-point qualitative evaluation + dated run history in user-local storage."""
    clean_sym = symbol.strip().upper()
    if not clean_sym:
        raise ValueError("Symbol is required.")
    all_saved = load_saved_qualitative_scores()
    prev = all_saved.get(clean_sym) if isinstance(all_saved.get(clean_sym), dict) else {}

    raw_items = record.get("items") if isinstance(record.get("items"), dict) else {}
    clean_items: dict[str, dict[str, Any]] = {}
    for crit in QUALITATIVE_CRITERIA:
        cid = crit["id"]
        entry = raw_items.get(cid) if isinstance(raw_items.get(cid), dict) else {}
        item_out: dict[str, Any] = {
            "score": snap_score(entry.get("score", 0.0)),
            "reason": str(entry.get("reason") or "")[:400],
            "source_type": str(entry.get("source_type") or "manual"),
        }
        for extra_k in ("neon_score", "opus_score", "neon_reason", "opus_reason", "disagreed"):
            if extra_k in entry:
                item_out[extra_k] = entry[extra_k]
        clean_items[cid] = item_out

    saved_at, saved_date = _now_warsaw_stamp()
    req_entry_id = str(record.get("entry_id") or "").strip()
    entry_id = req_entry_id or f"{clean_sym}_{int(time.time() * 1000)}"
    company_name = str(record.get("company_name") or prev.get("company_name") or clean_sym).strip()
    domain = resolve_company_domain(
        clean_sym,
        str(record.get("domain") or prev.get("domain") or "").strip(),
        root=app_writable_root(),
    )
    totals = summarize_qualitative_scores({k: v["score"] for k, v in clean_items.items()})

    snapshot: dict[str, Any] = {
        "entry_id": entry_id,
        "symbol": clean_sym,
        "company_name": company_name,
        "domain": domain,
        "saved_at": saved_at,
        "saved_date": saved_date,
        "updated_at": saved_at,
        "model": str(record.get("model") or "manual"),
        "web_grounded": bool(record.get("web_grounded")),
        "language": str(record.get("language") or "en"),
        "summary": str(record.get("summary") or "")[:1600],
        "sources": list(record.get("sources") or [])[:12],
        "dual_models": list(record.get("dual_models") or [])[:4],
        "disagreements": list(record.get("disagreements") or [])[:25],
        "warnings": list(record.get("warnings") or [])[:4],
        "items": clean_items,
        "totals": totals,
    }

    prev_history: list[dict[str, Any]] = []
    if isinstance(prev.get("history"), list):
        prev_history = [h for h in prev["history"] if isinstance(h, dict)]
    elif prev and isinstance(prev.get("items"), dict):
        # Migrate legacy single-snapshot record into history list cleanly
        legacy_copy = {k: v for k, v in prev.items() if k != "history"}
        legacy_copy.setdefault("entry_id", f"{clean_sym}_legacy")
        legacy_copy.setdefault("saved_at", str(prev.get("updated_at") or ""))
        legacy_copy.setdefault("saved_date", str(prev.get("updated_at") or "")[:10])
        prev_history = [legacy_copy]

    new_history = list(prev_history)
    if append_history:
        replaced = False
        for idx, hist_item in enumerate(new_history):
            if req_entry_id and str(hist_item.get("entry_id") or "") == req_entry_id:
                new_history[idx] = dict(snapshot)
                replaced = True
                break
        if not replaced:
            new_history.insert(0, dict(snapshot))
        new_history = new_history[:15]

    saved_entry = dict(snapshot)
    saved_entry["history"] = new_history
    all_saved[clean_sym] = saved_entry
    path = _saved_scores_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(all_saved, indent=2, ensure_ascii=False), encoding="utf-8")
    try:
        upsert_watchlist_company(
            clean_sym,
            company_name=company_name,
            domain=domain,
            root=app_writable_root(),
        )
    except Exception:
        pass
    return saved_entry


def list_saved_qualitative_archive() -> list[dict[str, Any]]:
    """Return all saved qualitative company evaluations (newest first) for the Saved Analyses tab."""
    all_saved = load_saved_qualitative_scores()
    entries: list[dict[str, Any]] = []
    for sym, rec in all_saved.items():
        if not isinstance(rec, dict):
            continue
        hist = rec.get("history")
        if isinstance(hist, list) and hist:
            for item in hist:
                if isinstance(item, dict) and isinstance(item.get("items"), dict):
                    copy = dict(item)
                    copy.setdefault("symbol", sym)
                    copy.setdefault("company_name", rec.get("company_name") or sym)
                    copy.setdefault("domain", rec.get("domain") or "")
                    copy.setdefault("saved_at", copy.get("updated_at") or "")
                    copy.setdefault("saved_date", str(copy.get("saved_at") or "")[:10])
                    entries.append(copy)
        elif isinstance(rec.get("items"), dict):
            copy = {k: v for k, v in rec.items() if k != "history"}
            copy.setdefault("entry_id", f"{sym}_latest")
            copy.setdefault("symbol", sym)
            copy.setdefault("company_name", sym)
            copy.setdefault("domain", "")
            copy.setdefault("saved_at", copy.get("updated_at") or "")
            copy.setdefault("saved_date", str(copy.get("saved_at") or "")[:10])
            entries.append(copy)

    entries.sort(key=lambda e: str(e.get("saved_at") or e.get("updated_at") or ""), reverse=True)
    return entries


def delete_qualitative_score(symbol: str, entry_id: str | None = None) -> list[dict[str, Any]]:
    """Delete one saved snapshot (by ``entry_id``) or all snapshots for a company."""
    clean_sym = symbol.strip().upper()
    if not clean_sym:
        return list_saved_qualitative_archive()
    all_saved = load_saved_qualitative_scores()
    rec = all_saved.get(clean_sym)
    if not isinstance(rec, dict):
        return list_saved_qualitative_archive()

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
        elif str(rec.get("entry_id") or f"{clean_sym}_latest") == eid:
            all_saved.pop(clean_sym, None)

    path = _saved_scores_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(all_saved, indent=2, ensure_ascii=False), encoding="utf-8")
    return list_saved_qualitative_archive()


# ---------------------------------------------------------------------------
# Layer 1: Hard Quantitative Evidence from Yahoo Finance (12h cache)
# ---------------------------------------------------------------------------


def _cache_dir() -> Path:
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


def _stmt_chronological(df: Any, candidates: tuple[str, ...]) -> list[tuple[str, float]]:
    """Return [(year_label, value), ...] oldest -> newest for the first matching statement row."""
    if not isinstance(df, pd.DataFrame) or df.empty:
        return []
    idx_map = {str(idx).strip().lower(): idx for idx in df.index}
    for name in candidates:
        key = idx_map.get(name.lower())
        if key is None:
            continue
        row = df.loc[key]
        if isinstance(row, pd.DataFrame):
            row = row.iloc[0]
        pairs: list[tuple[str, float]] = []
        for col, raw_v in row.items():
            v = _safe_float(raw_v)
            if v is not None:
                lbl = str(col)[:4]
                pairs.append((lbl, v))
        if pairs:
            pairs.sort(key=lambda x: x[0])
            return pairs[-4:]
    return []


def _extract_domain(url: Any) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    if "://" not in raw:
        raw = "https://" + raw
    try:
        host = (urlparse(raw).netloc or "").lower().strip()
        if host.startswith("www."):
            host = host[4:]
        return host
    except Exception:
        return ""


def fetch_qualitative_evidence(
    symbol: str, *, use_cache: bool = True, force_refresh: bool = False
) -> dict[str, Any]:
    """Fetch hard fundamental signals from Yahoo Finance to anchor qualitative criteria."""
    clean_sym = symbol.strip().upper()
    if not clean_sym:
        raise ValueError("Ticker symbol is required.")
    yahoo_sym = xtb_to_yahoo(clean_sym)
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", yahoo_sym.upper())
    cache_file = _cache_dir() / f"qual_v1_{safe}.json"

    if use_cache and not force_refresh and cache_file.is_file():
        try:
            if time.time() - cache_file.stat().st_mtime < QUAL_CACHE_TTL_SECONDS:
                cached = json.loads(cache_file.read_text(encoding="utf-8"))
                if isinstance(cached, dict) and cached.get("symbol"):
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

    revs = _stmt_chronological(inc, ("Total Revenue", "Operating Revenue"))
    rd_series = _stmt_chronological(inc, ("Research And Development",))
    gross_series = _stmt_chronological(inc, ("Gross Profit",))
    ebit_series = _stmt_chronological(inc, ("EBIT", "Operating Income"))
    capex_series = _stmt_chronological(cf, ("Capital Expenditure",))
    fcf_series = _stmt_chronological(cf, ("Free Cash Flow",))
    intang_series = _stmt_chronological(
        bs, ("Other Intangible Assets", "Goodwill And Other Intangible Assets")
    )
    goodwill_series = _stmt_chronological(bs, ("Goodwill",))
    assets_series = _stmt_chronological(bs, ("Total Assets",))

    # Multi-year Revenue CAGR
    rev_cagr_pct: float | None = None
    if len(revs) >= 2 and revs[0][1] > 0 and revs[-1][1] > 0:
        years = max(1, len(revs) - 1)
        rev_cagr_pct = round(((revs[-1][1] / revs[0][1]) ** (1.0 / years) - 1.0) * 100.0, 2)

    # Multi-year R&D trend (Criterion #5!)
    rd_trend_label = "No R&D line reported"
    rd_rising: bool | None = None
    rd_pct_of_rev: float | None = None
    rd_history_m: list[dict[str, Any]] = []
    if rd_series:
        rd_history_m = [{"year": y, "amount_m": round(v / 1e6, 1)} for y, v in rd_series]
        if len(rd_series) >= 2:
            vals = [v for _, v in rd_series]
            first_v, last_v = vals[0], vals[-1]
            cagr_rd = (
                round(((last_v / first_v) ** (1.0 / (len(vals) - 1)) - 1.0) * 100.0, 1)
                if first_v > 0 and last_v > 0
                else None
            )
            monotonic_up = all(b >= a * 0.98 for a, b in zip(vals, vals[1:], strict=False))
            if last_v > first_v * 1.05 and monotonic_up:
                rd_rising = True
                rd_trend_label = f"Rising ({cagr_rd:+.1f}%/yr)" if cagr_rd is not None else "Rising"
            elif last_v > first_v:
                rd_rising = None  # mixed/partial -> 0.5
                rd_trend_label = (
                    f"Mixed upward ({cagr_rd:+.1f}%/yr)" if cagr_rd is not None else "Mixed"
                )
            else:
                rd_rising = False
                rd_trend_label = (
                    f"Flat/declining ({cagr_rd:+.1f}%/yr)" if cagr_rd is not None else "Declining"
                )
        else:
            rd_trend_label = f"{rd_series[-1][1] / 1e6:,.0f}M (1y only)"
        if revs and revs[-1][1] > 0:
            rd_pct_of_rev = round(rd_series[-1][1] / revs[-1][1] * 100.0, 2)

    # Intangibles + Goodwill % of Total Assets (Criterion #2)
    intang_pct_assets: float | None = None
    if assets_series and assets_series[-1][1] > 0:
        intang_val = intang_series[-1][1] if intang_series else 0.0
        gw_val = goodwill_series[-1][1] if goodwill_series else 0.0
        combined = (
            max(intang_val, intang_val + gw_val) if intang_series != goodwill_series else intang_val
        )
        # Avoid double-counting if "Goodwill And Other Intangible Assets" already included goodwill
        if (
            intang_series
            and intang_val >= gw_val
            and gw_val > 0
            and "goodwill" in str(bs.index).lower()
        ):
            combined = intang_val
        intang_pct_assets = round(min(100.0, max(0.0, combined / assets_series[-1][1] * 100.0)), 1)

    gross_margin_pct = _safe_float(info.get("grossMargins"))
    if gross_margin_pct is not None:
        gross_margin_pct = round(gross_margin_pct * 100.0, 1)
    elif gross_series and revs and revs[-1][1] > 0:
        gross_margin_pct = round(gross_series[-1][1] / revs[-1][1] * 100.0, 1)

    op_margin_pct = _safe_float(info.get("operatingMargins"))
    if op_margin_pct is not None:
        op_margin_pct = round(op_margin_pct * 100.0, 1)
    elif ebit_series and revs and revs[-1][1] > 0:
        op_margin_pct = round(ebit_series[-1][1] / revs[-1][1] * 100.0, 1)

    capex_pct_rev: float | None = None
    if capex_series and revs and revs[-1][1] > 0:
        capex_pct_rev = round(abs(capex_series[-1][1]) / revs[-1][1] * 100.0, 1)

    fcf_margin_pct: float | None = None
    if fcf_series and revs and revs[-1][1] > 0:
        fcf_margin_pct = round(fcf_series[-1][1] / revs[-1][1] * 100.0, 1)

    mcap = _safe_float(info.get("marketCap"))
    raw_dom = _extract_domain(info.get("website") or info.get("irWebsite"))
    domain = (
        remember_company_domain(clean_sym, raw_dom, root=app_writable_root())
        if raw_dom
        else resolve_company_domain(clean_sym, root=app_writable_root())
    )
    evidence = {
        "symbol": clean_sym,
        "yahoo_symbol": yahoo_sym,
        "company_name": str(info.get("shortName") or info.get("longName") or clean_sym),
        "domain": domain,
        "sector": str(info.get("sector") or "Unknown"),
        "industry": str(info.get("industry") or "Unknown"),
        "country": str(info.get("country") or "Unknown"),
        "currency": str(info.get("financialCurrency") or info.get("currency") or "USD").upper(),
        "market_cap_b": round(mcap / 1e9, 2) if mcap else None,
        "employees": info.get("fullTimeEmployees"),
        "business_summary": str(info.get("longBusinessSummary") or "")[:1500],
        "revenue_cagr_pct": rev_cagr_pct,
        "gross_margin_pct": gross_margin_pct,
        "operating_margin_pct": op_margin_pct,
        "fcf_margin_pct": fcf_margin_pct,
        "capex_pct_rev": capex_pct_rev,
        "rd_rising": rd_rising,
        "rd_trend_label": rd_trend_label,
        "rd_pct_of_rev": rd_pct_of_rev,
        "rd_history_m": rd_history_m,
        "intangibles_pct_assets": intang_pct_assets,
        "source": "yahoo_live",
    }
    if use_cache:
        try:
            cache_file.write_text(
                json.dumps(evidence, indent=2, ensure_ascii=False), encoding="utf-8"
            )
        except OSError:
            pass
    return evidence


# ---------------------------------------------------------------------------
# Layer 2: Gemini API + Live Google Search Grounding
# ---------------------------------------------------------------------------


def _supports_google_search(model: str) -> bool:
    low = (model or "").lower()
    # Open-weights Gemma models do not support built-in Google Search grounding tool.
    return low.startswith("gemini-")


def _extract_grounding_sources(payload: dict[str, Any]) -> list[dict[str, str]]:
    """Extract unique clickable web source citations from Gemini groundingMetadata."""
    sources: list[dict[str, str]] = []
    seen: set[str] = set()
    candidates = payload.get("candidates") or []
    if not candidates:
        return sources
    meta = candidates[0].get("groundingMetadata") or {}
    for chunk in meta.get("groundingChunks") or []:
        web = chunk.get("web") if isinstance(chunk, dict) else None
        if not isinstance(web, dict):
            continue
        url = str(web.get("uri") or "").strip()
        title = str(web.get("title") or "").strip()
        if url and url not in seen:
            seen.add(url)
            sources.append({"title": title or url, "url": url})
    return sources[:10]


def _call_gemini_grounded(
    *,
    api_key: str,
    model: str,
    system_instruction: str,
    user_prompt: str,
    use_web_search: bool = True,
    timeout: int = 120,
    retry_delays: tuple[float, ...] = (2.0,),
) -> tuple[str, str, list[dict[str, str]], bool]:
    """Call Gemini with optional Google Search Grounding; gracefully fall back if tool unsupported."""
    want_search = bool(use_web_search and _supports_google_search(model))
    url = f"{GEMINI_API_BASE}/{model}:generateContent"

    def _run_once(with_search: bool) -> tuple[requests.Response, dict[str, Any]]:
        gen_config: dict[str, Any] = {"temperature": 0.25, "maxOutputTokens": 4096}
        if _supports_thinking_level(model):
            gen_config["thinkingConfig"] = {"thinkingLevel": "LOW"}
        if not with_search:
            # Strict JSON mode is safe when not combined with search tools
            gen_config["responseMimeType"] = "application/json"

        body: dict[str, Any] = {
            "system_instruction": {"parts": [{"text": system_instruction}]},
            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
            "generationConfig": gen_config,
        }
        if with_search:
            body["tools"] = [{"google_search": {}}]

        resp = requests.post(
            url,
            headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
            json=body,
            timeout=timeout,
        )
        data = {}
        try:
            data = resp.json()
        except Exception:
            pass
        return resp, data

    max_attempts = 1 + len(retry_delays)
    with_search = want_search
    last_err: str | None = None

    for attempt in range(max_attempts):
        try:
            resp, payload = _run_once(with_search)
        except requests.Timeout as exc:
            raise RuntimeError(
                _sanitize_error_message(
                    f"Model '{model}' timed out after {timeout}s. Retry shortly or switch model.",
                    api_key,
                )
            ) from exc
        except requests.RequestException as exc:
            raise RuntimeError(
                _sanitize_error_message(
                    f"Could not reach Google Gemini API ({exc.__class__.__name__}).",
                    api_key,
                )
            ) from exc

        if resp.ok:
            text = _extract_gemini_text(payload)
            sources = _extract_grounding_sources(payload) if with_search else []
            return text, model, sources, bool(with_search)

        detail = str((payload.get("error") or {}).get("message") or resp.text)
        # If Google Search grounding tool is rejected with HTTP 400, gracefully retry ONCE without tool
        if (
            resp.status_code == 400
            and with_search
            and any(
                tok in detail.lower() for tok in ("google_search", "search", "tool", "grounding")
            )
        ):
            with_search = False
            resp2, payload2 = _run_once(False)
            if resp2.ok:
                return _extract_gemini_text(payload2), model, [], False
            detail = str((payload2.get("error") or {}).get("message") or resp2.text)
            resp = resp2

        last_err = _sanitize_error_message(
            _friendly_http_error(resp.status_code, detail, model), api_key
        )
        if resp.status_code == 503 and attempt < len(retry_delays):
            if retry_delays[attempt] > 0:
                time.sleep(retry_delays[attempt])
            continue
        raise RuntimeError(last_err)

    raise RuntimeError(last_err or f"Gemini request failed for '{model}'.")


def _qualitative_json_schema() -> dict[str, Any]:
    item_schema = {
        "type": "object",
        "properties": {
            "score": {"type": "number"},
            "reason": {"type": "string"},
            "source_type": {"type": "string"},
        },
        "required": ["score", "reason", "source_type"],
    }
    return {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "sources": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "title": {"type": "string"},
                        "url": {"type": "string"},
                    },
                    "required": ["title", "url"],
                },
            },
            "items": {
                "type": "object",
                "properties": {c["id"]: item_schema for c in QUALITATIVE_CRITERIA},
                "required": [c["id"] for c in QUALITATIVE_CRITERIA],
            },
        },
        "required": ["summary", "items"],
    }


def evaluate_qualitative_ai(
    symbol: str,
    evidence: dict[str, Any] | None = None,
    *,
    user_notes: str = "",
    radar_item: dict[str, Any] | None = None,
    language: str = "en",
    use_web_search: bool = True,
    api_key: str | None = None,
    model: str | None = None,
    provider: str | None = None,
    timeout: int = 240,
    retry_delays: tuple[float, ...] = (2.0,),
) -> dict[str, Any]:
    """Evaluate all 25 qualitative criteria (0 / 0.5 / 1) via Antigravity CLI or Gemini API."""
    active_provider = resolve_provider(provider) if (provider or not api_key) else "gemini_api"
    is_pl = str(language).lower().startswith("pl")
    lang_code = "pl" if is_pl else "en"

    clean_sym = symbol.strip().upper()
    ev = evidence if isinstance(evidence, dict) else {"symbol": clean_sym}

    lang_rule = (
        "Write 100% of every 'reason' and 'summary' in crisp, natural Polish (Polski)."
        if is_pl
        else "Write 100% of every 'reason' and 'summary' in crisp, institutional English."
    )

    criteria_list = [
        {"id": c["id"], "pillar": c["pillar"], "question": c["pl" if is_pl else "en"]}
        for c in QUALITATIVE_CRITERIA
    ]

    system_prompt = (
        "You are an institutional fundamental equity analyst performing a strict 25-criterion "
        "qualitative moat and business-quality audit. "
        "Score EACH of the 25 criteria strictly as 1 (clearly met), 0.5 (partially/moderately met), "
        "or 0 (not met / weak). Be rigorous and objective — avoid giving 1 to everything; distinguish "
        "true monopolies, real network effects, and verifiable R&D growth from average businesses. "
        "Use the provided HARD_EVIDENCE (financial statements) AND live Google Search results when available. "
        "For criterion c05 (R&D spending), rely directly on rd_history_m / rd_trend_label if present. "
        "Return ONLY a valid JSON object (no markdown commentary outside JSON). "
        f"{lang_rule}"
    )

    context_obj: dict[str, Any] = {
        "symbol": clean_sym,
        "company_name": ev.get("company_name") or clean_sym,
        "sector": ev.get("sector"),
        "industry": ev.get("industry"),
        "country": ev.get("country"),
        "market_cap_b": ev.get("market_cap_b"),
        "revenue_cagr_pct": ev.get("revenue_cagr_pct"),
        "gross_margin_pct": ev.get("gross_margin_pct"),
        "operating_margin_pct": ev.get("operating_margin_pct"),
        "fcf_margin_pct": ev.get("fcf_margin_pct"),
        "capex_pct_rev": ev.get("capex_pct_rev"),
        "rd_trend_label": ev.get("rd_trend_label"),
        "rd_pct_of_rev": ev.get("rd_pct_of_rev"),
        "rd_history_m": ev.get("rd_history_m"),
        "intangibles_pct_assets": ev.get("intangibles_pct_assets"),
        "business_summary": ev.get("business_summary"),
    }
    if user_notes and user_notes.strip():
        context_obj["user_notes"] = user_notes.strip()[:2000]
    if radar_item:
        context_obj["recent_news"] = (radar_item.get("recent_news") or [])[:3]

    user_prompt = (
        "Evaluate the company below across ALL 25 criteria and return strictly this JSON shape:\n"
        '{"summary":"2-3 sentence synthesis of qualitative moat, key strengths, and weakest gaps",'
        '"items":{"c01":{"score":1,"reason":"concise 1-sentence justification","source_type":"data|web|ai"}, ... all 25 IDs ...}}\n\n'
        "Rules:\n"
        "- Include ALL 25 IDs (c01..c10, p01..p06, e01..e09).\n"
        "- Each score MUST be exactly 0, 0.5, or 1.\n"
        "- Keep each reason concrete and concise (max 22 words).\n"
        "- Set source_type to 'data' if backed by HARD_EVIDENCE numbers, 'web' if verified via web search, else 'ai'.\n\n"
        f"HARD_EVIDENCE:\n{json.dumps(context_obj, ensure_ascii=False, separators=(',', ':'))}\n\n"
        f"CRITERIA_25:\n{json.dumps(criteria_list, ensure_ascii=False, separators=(',', ':'))}"
    )

    if active_provider == "agy":
        agy_model = resolve_agy_model(model)
        search_note = (
            "Use ONLY the search_web tool (at most 2 quick, targeted searches) to verify market share, "
            "competition, moat, geographic/product diversification, and recent strategic positioning, "
            "and list verified URLs in 'sources'. NEVER use browser tools, read_url_content, subagents, "
            "or local file tools — immediately return the complete 25-criterion JSON."
            if use_web_search
            else "Do not use web search or local file tools — rely strictly on HARD_EVIDENCE and your knowledge."
        )
        agy_res = run_agy_prompt(
            f"{system_prompt}\n\n{search_note}\n\n{user_prompt}",
            model=agy_model,
            json_schema=_qualitative_json_schema(),
            timeout=timeout,
        )
        parsed = (
            agy_res["structured_output"]
            if isinstance(agy_res.get("structured_output"), dict)
            else _parse_json_object(agy_res["text"])
        )
        used_model = f"agy:{agy_res['model']}"
        sources = list(agy_res.get("sources") or [])
        seen_urls = {s.get("url") for s in sources if isinstance(s, dict)}
        for extra in parsed.get("sources") or []:
            if isinstance(extra, dict) and str(extra.get("url") or "").startswith(
                ("http://", "https://")
            ):
                u = str(extra["url"]).strip()
                if u not in seen_urls:
                    seen_urls.add(u)
                    sources.append({"title": str(extra.get("title") or u)[:85], "url": u})
        sources = sources[:10]
        web_used = bool(use_web_search and (agy_res.get("web_used") or sources))
    else:
        resolved_key, _src = resolve_api_key(api_key)
        if not resolved_key:
            raise RuntimeError(
                "No Google AI Studio API key configured. Open Portfolio AI Insights → API Keys or switch Engine to Antigravity CLI."
            )
        resolved_model = resolve_model(model)
        raw_text, used_model, sources, web_used = _call_gemini_grounded(
            api_key=resolved_key,
            model=resolved_model,
            system_instruction=system_prompt,
            user_prompt=user_prompt,
            use_web_search=use_web_search,
            timeout=timeout,
            retry_delays=retry_delays,
        )
        parsed = _parse_json_object(raw_text)

    raw_items = parsed.get("items") if isinstance(parsed.get("items"), dict) else {}

    items: dict[str, dict[str, Any]] = {}
    for crit in QUALITATIVE_CRITERIA:
        cid = crit["id"]
        entry = raw_items.get(cid) if isinstance(raw_items.get(cid), dict) else {}
        src_type = str(entry.get("source_type") or ("web" if web_used else "ai")).lower()
        if src_type not in ("data", "web", "ai", "manual"):
            src_type = "web" if web_used else "ai"
        items[cid] = {
            "score": snap_score(entry.get("score", 0.5)),
            "reason": str(entry.get("reason") or "").strip()[:360],
            "source_type": src_type,
        }

    totals = summarize_qualitative_scores({k: v["score"] for k, v in items.items()})
    return {
        "symbol": clean_sym,
        "model": used_model,
        "language": lang_code,
        "web_grounded": web_used,
        "sources": sources,
        "summary": str(parsed.get("summary") or "").strip()[:1000],
        "items": items,
        "totals": totals,
    }


def evaluate_qualitative_dual_ai(
    symbol: str,
    evidence: dict[str, Any] | None = None,
    *,
    user_notes: str = "",
    radar_item: dict[str, Any] | None = None,
    language: str = "en",
    api_key: str | None = None,
    provider: str | None = None,
    models: tuple[tuple[str, str], ...] = SOFT_ANALYSIS_DUAL_MODELS,
    timeout: int = 360,
) -> dict[str, Any]:
    """Run BOTH Gemini 4 Neon Extra High and Claude Opus 5.5 High and surface disagreements for review."""
    active_provider = resolve_provider(provider) if (provider or not api_key) else "gemini_api"
    is_pl = str(language).lower().startswith("pl")
    lang_code = "pl" if is_pl else "en"
    clean_sym = symbol.strip().upper()
    saved_at, saved_date = _now_warsaw_stamp()
    ev = evidence if isinstance(evidence, dict) else {}
    company_name = str(ev.get("company_name") or clean_sym).strip()
    domain = str(ev.get("domain") or "").strip()

    # Fallback gracefully to single-model API path when Antigravity CLI is not available
    if active_provider != "agy" or len(models) < 2:
        single = evaluate_qualitative_ai(
            clean_sym,
            evidence=evidence,
            user_notes=user_notes,
            radar_item=radar_item,
            language=lang_code,
            use_web_search=True,
            api_key=api_key,
            provider=active_provider,
            timeout=timeout,
        )
        single["company_name"] = company_name
        single["domain"] = domain
        single["saved_at"] = saved_at
        single["saved_date"] = saved_date
        single["dual_models"] = [
            {
                "id": single.get("model", ""),
                "label": single.get("model", ""),
                "total": single["totals"]["total"],
            }
        ]
        single["disagreements"] = []
        return single

    (model_a_id, model_a_label), (model_b_id, model_b_label) = models[0], models[1]

    def _run_one(model_id: str, start_delay: float = 0.0) -> dict[str, Any]:
        if start_delay > 0:
            time.sleep(start_delay)
        return evaluate_qualitative_ai(
            clean_sym,
            evidence=evidence,
            user_notes=user_notes,
            radar_item=radar_item,
            language=lang_code,
            use_web_search=True,
            model=model_id,
            provider="agy",
            timeout=timeout,
        )

    res_a: dict[str, Any] | None = None
    res_b: dict[str, Any] | None = None
    err_a: str | None = None
    err_b: str | None = None

    with ThreadPoolExecutor(max_workers=2) as pool:
        fut_a = pool.submit(_run_one, model_a_id, 0.0)
        fut_b = pool.submit(_run_one, model_b_id, 0.5)
        try:
            res_a = fut_a.result()
        except Exception as exc:
            err_a = str(exc)
        try:
            res_b = fut_b.result()
        except Exception as exc:
            err_b = str(exc)

    # If exactly one model failed during concurrent execution, retry it cleanly once on its own
    if res_a is None and res_b is not None:
        try:
            res_a = _run_one(model_a_id, 0.0)
            err_a = None
        except Exception as exc:
            err_a = str(exc)
    elif res_b is None and res_a is not None:
        try:
            res_b = _run_one(model_b_id, 0.0)
            err_b = None
        except Exception as exc:
            err_b = str(exc)

    if res_a is None and res_b is None:
        raise RuntimeError(
            f"Both models failed ({model_a_label}: {err_a}; {model_b_label}: {err_b})."
        )
    if res_a is None and res_b is not None:
        res_b["company_name"] = company_name
        res_b["domain"] = domain
        res_b["saved_at"] = saved_at
        res_b["saved_date"] = saved_date
        res_b["dual_models"] = [
            {"id": model_b_id, "label": model_b_label, "total": res_b["totals"]["total"]}
        ]
        res_b["disagreements"] = []
        res_b["warnings"] = [f"{model_a_label} unavailable: {err_a}"]
        return res_b
    if res_b is None and res_a is not None:
        res_a["company_name"] = company_name
        res_a["domain"] = domain
        res_a["saved_at"] = saved_at
        res_a["saved_date"] = saved_date
        res_a["dual_models"] = [
            {"id": model_a_id, "label": model_a_label, "total": res_a["totals"]["total"]}
        ]
        res_a["disagreements"] = []
        res_a["warnings"] = [f"{model_b_label} unavailable: {err_b}"]
        return res_a

    assert res_a is not None and res_b is not None
    items_a = res_a.get("items") or {}
    items_b = res_b.get("items") or {}

    merged_items: dict[str, dict[str, Any]] = {}
    disagreements: list[dict[str, Any]] = []
    for crit in QUALITATIVE_CRITERIA:
        cid = crit["id"]
        ea = items_a.get(cid) or {"score": 0.5, "reason": "", "source_type": "ai"}
        eb = items_b.get(cid) or {"score": 0.5, "reason": "", "source_type": "ai"}
        sa = snap_score(ea.get("score", 0.5))
        sb = snap_score(eb.get("score", 0.5))
        ra = str(ea.get("reason") or "").strip()
        rb = str(eb.get("reason") or "").strip()
        diff = abs(sa - sb) > 1e-6
        resolved = sa if not diff else snap_score((sa + sb) / 2.0)

        src_a = str(ea.get("source_type") or "web")
        src_b = str(eb.get("source_type") or "web")
        src_type = (
            "data" if ("data" in (src_a, src_b)) else ("web" if ("web" in (src_a, src_b)) else "ai")
        )

        merged_items[cid] = {
            "score": resolved,
            "reason": ra or rb,
            "source_type": src_type,
            "neon_score": sa,
            "opus_score": sb,
            "neon_reason": ra,
            "opus_reason": rb,
            "disagreed": diff,
        }
        if diff:
            disagreements.append(
                {
                    "id": cid,
                    "pillar": crit["pillar"],
                    "question_en": crit["en"],
                    "question_pl": crit["pl"],
                    "neon_score": sa,
                    "neon_reason": ra,
                    "opus_score": sb,
                    "opus_reason": rb,
                    "resolved_score": resolved,
                }
            )

    sources: list[dict[str, str]] = []
    seen_urls: set[str] = set()
    for src_list in (res_a.get("sources") or [], res_b.get("sources") or []):
        for s in src_list:
            if not isinstance(s, dict):
                continue
            u = str(s.get("url") or "").strip()
            key = u or str(s.get("title") or "").strip()
            if key and key not in seen_urls:
                seen_urls.add(key)
                sources.append({"title": str(s.get("title") or u)[:90], "url": u})
            if len(sources) >= 12:
                break

    sum_a = str(res_a.get("summary") or "").strip()
    sum_b = str(res_b.get("summary") or "").strip()
    if sum_a and sum_b and sum_a != sum_b:
        combined_summary = f"{model_a_label}: {sum_a}\n\n{model_b_label}: {sum_b}"
    else:
        combined_summary = sum_a or sum_b

    totals = summarize_qualitative_scores({k: v["score"] for k, v in merged_items.items()})
    return {
        "symbol": clean_sym,
        "company_name": company_name,
        "domain": domain,
        "saved_at": saved_at,
        "saved_date": saved_date,
        "updated_at": saved_at,
        "model": f"{model_a_label} + {model_b_label}",
        "language": lang_code,
        "web_grounded": bool(res_a.get("web_grounded") or res_b.get("web_grounded")),
        "sources": sources,
        "summary": combined_summary[:1600],
        "dual_models": [
            {"id": model_a_id, "label": model_a_label, "total": res_a["totals"]["total"]},
            {"id": model_b_id, "label": model_b_label, "total": res_b["totals"]["total"]},
        ],
        "disagreements": disagreements,
        "items": merged_items,
        "totals": totals,
    }


# ---------------------------------------------------------------------------
# Offline Demo Catalog (deterministic, zero network, zero API calls)
# ---------------------------------------------------------------------------

_DEMO_QUAL_PROFILES: dict[str, dict[str, Any]] = {
    "KO.US": {
        "company_name": "Coca-Cola Co. (Demo)",
        "sector": "Consumer staples",
        "industry": "Beverages — Non-Alcoholic",
        "country": "United States",
        "market_cap_b": 265.0,
        "revenue_cagr_pct": 6.4,
        "gross_margin_pct": 60.8,
        "operating_margin_pct": 29.5,
        "fcf_margin_pct": 22.1,
        "capex_pct_rev": 4.2,
        "rd_rising": False,
        "rd_trend_label": "Minimal (brand marketing model)",
        "rd_pct_of_rev": 0.4,
        "intangibles_pct_assets": 34.5,
        "scores": {
            "c01": 0.5,
            "c02": 1.0,
            "c03": 1.0,
            "c04": 1.0,
            "c05": 0.0,
            "c06": 1.0,
            "c07": 1.0,
            "c08": 0.5,
            "c09": 0.5,
            "c10": 0.5,
            "p01": 0.5,
            "p02": 1.0,
            "p03": 0.5,
            "p04": 1.0,
            "p05": 0.0,
            "p06": 0.5,
            "e01": 0.5,
            "e02": 0.5,
            "e03": 1.0,
            "e04": 1.0,
            "e05": 1.0,
            "e06": 0.5,
            "e07": 0.5,
            "e08": 0.5,
            "e09": 1.0,
        },
        "summary_en": "Iconic global beverage franchise with unmatched distribution, 60%+ gross margins, and extraordinary brand loyalty, offset by mature category growth and zero network effects.",
        "summary_pl": "Globalna marka o niezrównanej sieci dystrybucji, ponad 60% marży brutto i silnej lojalności klientów, jednak w dojrzałej branży o ograniczonym wzroście i braku efektu sieciowego.",
    },
    "ASML.NL": {
        "company_name": "ASML Holding N.V. (Demo)",
        "sector": "Technology",
        "industry": "Semiconductor Equipment",
        "country": "Netherlands",
        "market_cap_b": 310.0,
        "revenue_cagr_pct": 14.8,
        "gross_margin_pct": 51.4,
        "operating_margin_pct": 32.8,
        "fcf_margin_pct": 24.0,
        "capex_pct_rev": 7.5,
        "rd_rising": True,
        "rd_trend_label": "Rising (+16.4%/yr)",
        "rd_pct_of_rev": 14.6,
        "intangibles_pct_assets": 16.2,
        "scores": {
            "c01": 1.0,
            "c02": 1.0,
            "c03": 1.0,
            "c04": 0.5,
            "c05": 1.0,
            "c06": 1.0,
            "c07": 1.0,
            "c08": 1.0,
            "c09": 0.5,
            "c10": 1.0,
            "p01": 1.0,
            "p02": 0.5,
            "p03": 0.5,
            "p04": 1.0,
            "p05": 0.5,
            "p06": 1.0,
            "e01": 1.0,
            "e02": 1.0,
            "e03": 1.0,
            "e04": 1.0,
            "e05": 1.0,
            "e06": 1.0,
            "e07": 1.0,
            "e08": 1.0,
            "e09": 1.0,
        },
        "summary_en": "Textbook wide-moat monopoly in EUV lithography with rising R&D (14.6% of sales), insurmountable engineering barriers, and secular AI/semiconductor tailwinds.",
        "summary_pl": "Książkowy monopol w litografii EUV z rosnącymi nakładami R&D (14,6% przychodów), ekstremalnymi barierami wejścia i silnym trendem sekularnym AI/półprzewodników.",
    },
    "MSFT.US": {
        "company_name": "Microsoft Corp. (Demo)",
        "sector": "Technology",
        "industry": "Infrastructure Software",
        "country": "United States",
        "market_cap_b": 3100.0,
        "revenue_cagr_pct": 13.6,
        "gross_margin_pct": 69.8,
        "operating_margin_pct": 44.5,
        "fcf_margin_pct": 30.2,
        "capex_pct_rev": 18.5,
        "rd_rising": True,
        "rd_trend_label": "Rising (+11.2%/yr)",
        "rd_pct_of_rev": 12.1,
        "intangibles_pct_assets": 25.8,
        "scores": {
            "c01": 1.0,
            "c02": 1.0,
            "c03": 1.0,
            "c04": 1.0,
            "c05": 1.0,
            "c06": 1.0,
            "c07": 1.0,
            "c08": 1.0,
            "c09": 1.0,
            "c10": 1.0,
            "p01": 1.0,
            "p02": 1.0,
            "p03": 1.0,
            "p04": 1.0,
            "p05": 1.0,
            "p06": 0.5,
            "e01": 0.5,
            "e02": 0.5,
            "e03": 1.0,
            "e04": 1.0,
            "e05": 1.0,
            "e06": 0.5,
            "e07": 0.5,
            "e08": 1.0,
            "e09": 1.0,
        },
        "summary_en": "Elite enterprise ecosystem combining mission-critical switching costs, cloud/AI scale, rising R&D, and multi-product diversification across Azure, Office 365, and GitHub.",
        "summary_pl": "Elitarny ekosystem enterprise łączący wysokie koszty zmiany dostawcy, skalowalność chmury/AI, rosnące R&D oraz szeroką dywersyfikację (Azure, Office 365, GitHub).",
    },
    "NVDA.US": {
        "company_name": "NVIDIA Corp. (Demo)",
        "sector": "Technology",
        "industry": "Semiconductors",
        "country": "United States",
        "market_cap_b": 3400.0,
        "revenue_cagr_pct": 54.0,
        "gross_margin_pct": 74.2,
        "operating_margin_pct": 61.0,
        "fcf_margin_pct": 48.0,
        "capex_pct_rev": 2.4,
        "rd_rising": True,
        "rd_trend_label": "Rising (+24.8%/yr)",
        "rd_pct_of_rev": 10.2,
        "intangibles_pct_assets": 6.8,
        "scores": {
            "c01": 1.0,
            "c02": 1.0,
            "c03": 1.0,
            "c04": 0.5,
            "c05": 1.0,
            "c06": 1.0,
            "c07": 1.0,
            "c08": 1.0,
            "c09": 1.0,
            "c10": 1.0,
            "p01": 1.0,
            "p02": 1.0,
            "p03": 1.0,
            "p04": 1.0,
            "p05": 1.0,
            "p06": 1.0,
            "e01": 0.5,
            "e02": 1.0,
            "e03": 1.0,
            "e04": 1.0,
            "e05": 1.0,
            "e06": 1.0,
            "e07": 0.5,
            "e08": 1.0,
            "e09": 0.5,
        },
        "summary_en": "Dominant AI compute leader anchored by the CUDA software moat, explosive R&D velocity, and near-monopoly accelerator share, tempered by hyperscaler concentration.",
        "summary_pl": "Dominujący lider akceleratorów AI z głęboką fosą ekosystemu CUDA, szybkim wzrostem R&D i pozycją bliską monopolowi; głównym ryzykiem jest koncentracja klientów hyperscaler.",
    },
}


def _demo_reason(cid: str, score: float, ev: dict[str, Any]) -> tuple[str, str]:
    if cid == "c05":
        lbl = ev.get("rd_trend_label") or "R&D trend"
        return f"Financial statement signal: {lbl} ({ev.get('rd_pct_of_rev')}% of sales).", "data"
    if cid == "c02":
        return (
            f"IP/brand moat backed by {ev.get('intangibles_pct_assets')}% intangibles share & {ev.get('gross_margin_pct')}% gross margin.",
            "data",
        )
    if cid == "p02":
        return (
            f"Strong unit economics ({ev.get('gross_margin_pct')}% gross / {ev.get('operating_margin_pct')}% EBIT margin).",
            "data",
        )
    if score >= 1.0:
        return (
            "Strong qualitative evidence across market position, brand, and industry structure (demo preview).",
            "web",
        )
    if score >= 0.5:
        return (
            "Partially met — solid fundamentals with moderate competitive or lifecycle constraints (demo preview).",
            "web",
        )
    return (
        "Structural limitation for this business model or industry category (demo preview).",
        "ai",
    )


def build_initial_qualitative_catalog(
    positions: pd.DataFrame,
    *,
    is_demo: bool = False,
    preloaded_evidence: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Build initial 25-point qualitative scorecard catalog (uses preloaded live evidence when present)."""
    saved_map = {} if is_demo else load_saved_qualitative_scores()
    pre_map = {str(k).upper(): v for k, v in (preloaded_evidence or {}).items()}
    items: list[dict[str, Any]] = []
    seen: set[str] = set()

    if positions is not None and not positions.empty:
        grouped = (
            positions.groupby("symbol", as_index=False)
            .agg(
                sector=("sector", "first")
                if "sector" in positions.columns
                else ("currency", lambda _: "Unknown"),
                market_value=("market_value", "sum"),
            )
            .sort_values("market_value", ascending=False)
        )
        for _, row in grouped.iterrows():
            sym = str(row["symbol"]).strip().upper()
            sec = str(row["sector"] or "Unknown")
            if not sym or sym in seen or "etf" in sec.lower():
                continue
            seen.add(sym)

            if is_demo and sym in _DEMO_QUAL_PROFILES:
                prof = _DEMO_QUAL_PROFILES[sym]
                ev = {
                    k: v for k, v in prof.items() if k not in ("scores", "summary_en", "summary_pl")
                }
                ev["symbol"] = sym
                ev["domain"] = ""
                ev["source"] = "demo"
                eval_items: dict[str, dict[str, Any]] = {}
                demo_diffs: list[dict[str, Any]] = []
                # Showcase deterministic Neon Extra High vs Opus 5.5 High disagreement review on KO.US
                diff_overrides: dict[str, tuple[float, float]] = (
                    {"c08": (0.5, 0.0), "p01": (1.0, 0.5), "e06": (1.0, 0.5)}
                    if sym == "KO.US"
                    else {}
                )
                neon_sum = 0.0
                opus_sum = 0.0
                for crit in QUALITATIVE_CRITERIA:
                    cid = crit["id"]
                    sc = snap_score(prof["scores"].get(cid, 0.5))
                    reason, src_t = _demo_reason(cid, sc, ev)
                    n_sc, o_sc = diff_overrides.get(cid, (sc, sc))
                    neon_sum += n_sc
                    opus_sum += o_sc
                    is_diff = abs(n_sc - o_sc) > 1e-6
                    eval_items[cid] = {
                        "score": sc,
                        "reason": reason,
                        "source_type": src_t,
                        "neon_score": n_sc,
                        "opus_score": o_sc,
                        "neon_reason": reason,
                        "opus_reason": (
                            "More conservative view on pricing elasticity and long-term category maturity (demo)."
                            if is_diff
                            else reason
                        ),
                        "disagreed": is_diff,
                    }
                    if is_diff:
                        demo_diffs.append(
                            {
                                "id": cid,
                                "pillar": crit["pillar"],
                                "question_en": crit["en"],
                                "question_pl": crit["pl"],
                                "neon_score": n_sc,
                                "neon_reason": reason,
                                "opus_score": o_sc,
                                "opus_reason": eval_items[cid]["opus_reason"],
                                "resolved_score": sc,
                            }
                        )
                eval_obj = {
                    "entry_id": f"{sym}_demo_1",
                    "symbol": sym,
                    "company_name": prof["company_name"],
                    "domain": "",
                    "saved_at": "2026-11-06 18:00 CET",
                    "saved_date": "2026-11-06",
                    "updated_at": "2026-11-06 18:00 CET",
                    "model": "Gemini 4 Neon Extra High + Claude Opus 5.5 High",
                    "language": "en",
                    "web_grounded": True,
                    "dual_models": [
                        {
                            "id": "gemini-4-neon-xhigh",
                            "label": "Gemini 4 Neon Extra High",
                            "total": round(neon_sum, 1),
                        },
                        {
                            "id": "claude-opus-5-5-high",
                            "label": "Claude Opus 5.5 High",
                            "total": round(opus_sum, 1),
                        },
                    ],
                    "disagreements": demo_diffs,
                    "sources": [
                        {
                            "title": f"{prof['company_name']} — Annual 10-K & Investor Relations (Demo)",
                            "url": "",
                        },
                        {
                            "title": f"{prof['industry']} Industry Competitive Overview (Demo)",
                            "url": "",
                        },
                    ],
                    "summary": prof["summary_en"],
                    "summary_pl": prof["summary_pl"],
                    "items": eval_items,
                    "totals": summarize_qualitative_scores(
                        {k: v["score"] for k, v in eval_items.items()}
                    ),
                }
                items.append({"symbol": sym, "evidence": ev, "evaluation": eval_obj})
            else:
                saved = saved_map.get(sym)
                ev_pre = pre_map.get(sym)
                ev_stub = (
                    dict(ev_pre)
                    if isinstance(ev_pre, dict)
                    else {
                        "symbol": sym,
                        "company_name": str((saved or {}).get("company_name") or sym),
                        "domain": str((saved or {}).get("domain") or ""),
                        "sector": sec,
                        "industry": "—",
                        "country": "—",
                        "source": "placeholder",
                    }
                )
                if not is_demo:
                    ev_stub["domain"] = resolve_company_domain(
                        sym, str(ev_stub.get("domain") or ""), root=app_writable_root()
                    )
                items.append({"symbol": sym, "evidence": ev_stub, "evaluation": saved})

    # Include any previously analyzed or monitored non-portfolio tickers (persist across restarts)
    if not is_demo:
        watchlist = load_company_watchlist(root=app_writable_root())
        extra_syms: list[str] = []
        for s_key in list(saved_map.keys()) + list(watchlist.keys()):
            su = str(s_key).strip().upper()
            if su and su not in seen and su not in extra_syms:
                extra_syms.append(su)
        for saved_sym in extra_syms:
            seen.add(saved_sym)
            saved_rec = saved_map.get(saved_sym)
            w_rec = watchlist.get(saved_sym) or {}
            ev_pre = pre_map.get(saved_sym)
            ev_obj = (
                dict(ev_pre)
                if isinstance(ev_pre, dict)
                else {
                    "symbol": saved_sym,
                    "company_name": str(
                        (saved_rec or {}).get("company_name")
                        or w_rec.get("company_name")
                        or saved_sym
                    ),
                    "domain": resolve_company_domain(
                        saved_sym,
                        str((saved_rec or {}).get("domain") or w_rec.get("domain") or ""),
                        root=app_writable_root(),
                    ),
                    "sector": str(w_rec.get("sector") or "Unknown"),
                    "industry": str(w_rec.get("industry") or "—"),
                    "country": "—",
                    "currency": str(w_rec.get("currency") or "USD"),
                    "source": "saved",
                }
            )
            ev_obj["domain"] = resolve_company_domain(
                saved_sym, str(ev_obj.get("domain") or ""), root=app_writable_root()
            )
            items.append(
                {
                    "symbol": saved_sym,
                    "is_custom": True,
                    "evidence": ev_obj,
                    "evaluation": saved_rec if isinstance(saved_rec, dict) else None,
                }
            )

    if not items:
        fallback_sym = "AAPL.US"
        items.append(
            {
                "symbol": fallback_sym,
                "evidence": {
                    "symbol": fallback_sym,
                    "company_name": "Apple Inc.",
                    "sector": "Technology",
                    "industry": "Consumer Electronics",
                    "country": "United States",
                    "source": "placeholder",
                },
                "evaluation": saved_map.get(fallback_sym),
            }
        )

    if is_demo:
        saved_archive = [
            dict(it["evaluation"]) for it in items if isinstance(it.get("evaluation"), dict)
        ][:4]
    else:
        saved_archive = list_saved_qualitative_archive()

    return {
        "default_symbol": items[0]["symbol"],
        "criteria": list(QUALITATIVE_CRITERIA),
        "pillars": PILLAR_META,
        "items": items,
        "saved_archive": saved_archive,
    }
