"""Universal global company search, automatic logo domain discovery, and persistent watchlist.

Powers the unified "Company Analysis" (Analiza spółek) hub so users can search ANY public
company worldwide by name or ticker (US, Europe, Warsaw GPW, Asia), automatically resolve
its official ticker + website logo domain, and persist analyzed/monitored companies locally
across app restarts under ``app_writable_root()``.
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import requests

from stock_portfolio_tracker.paths import app_writable_root

_YAHOO_SEARCH_URL = "https://query1.finance.yahoo.com/v1/finance/search"
_HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept": "application/json",
}

# Curated instant logo-domain lookup for top global & Warsaw GPW issuers (used immediately
# inside live search results before full Yahoo info() metadata has been downloaded).
KNOWN_COMPANY_DOMAINS: dict[str, str] = {
    # US Tech & Semiconductors
    "AAPL": "apple.com",
    "MSFT": "microsoft.com",
    "NVDA": "nvidia.com",
    "GOOGL": "abc.xyz",
    "GOOG": "abc.xyz",
    "AMZN": "amazon.com",
    "META": "meta.com",
    "TSLA": "tesla.com",
    "MU": "micron.com",
    "AMD": "amd.com",
    "INTC": "intel.com",
    "AVGO": "broadcom.com",
    "TSM": "tsmc.com",
    "QCOM": "qualcomm.com",
    "TXN": "ti.com",
    "AMAT": "appliedmaterials.com",
    "LRCX": "lamresearch.com",
    "KLAC": "kla.com",
    "ARM": "arm.com",
    "ORCL": "oracle.com",
    "CRM": "salesforce.com",
    "ADBE": "adobe.com",
    "NOW": "servicenow.com",
    "PLTR": "palantir.com",
    "NFLX": "netflix.com",
    "SPOT": "spotify.com",
    "UBER": "uber.com",
    "ABNB": "airbnb.com",
    "SHOP": "shopify.com",
    "CRWD": "crowdstrike.com",
    "PANW": "paloaltonetworks.com",
    "SNOW": "snowflake.com",
    "NET": "cloudflare.com",
    # US Finance, Consumer, Healthcare & Industrials
    "BRK-B": "berkshirehathaway.com",
    "BRK.B": "berkshirehathaway.com",
    "JPM": "jpmorganchase.com",
    "V": "visa.com",
    "MA": "mastercard.com",
    "BAC": "bankofamerica.com",
    "GS": "goldmansachs.com",
    "BLK": "blackrock.com",
    "KO": "coca-colacompany.com",
    "PEP": "pepsico.com",
    "PG": "pg.com",
    "WMT": "walmart.com",
    "COST": "costco.com",
    "MCD": "mcdonalds.com",
    "NKE": "nike.com",
    "SBUX": "starbucks.com",
    "DIS": "thewaltdisneycompany.com",
    "LLY": "lilly.com",
    "JNJ": "jnj.com",
    "UNH": "unitedhealthgroup.com",
    "ABBV": "abbvie.com",
    "MRK": "merck.com",
    "PFE": "pfizer.com",
    "XOM": "exxonmobil.com",
    "CVX": "chevron.com",
    "CAT": "caterpillar.com",
    "GE": "geaerospace.com",
    "LMT": "lockheedmartin.com",
    "RTX": "rtx.com",
    "BA": "boeing.com",
    # Europe
    "ASML": "asml.com",
    "ASML.AS": "asml.com",
    "ASML.NL": "asml.com",
    "SAP": "sap.com",
    "SAP.DE": "sap.com",
    "MC.PA": "lvmh.com",
    "MC.FR": "lvmh.com",
    "AIR.PA": "airbus.com",
    "AIR.FR": "airbus.com",
    "SIE.DE": "siemens.com",
    "NVO": "novonordisk.com",
    "NOVO-B.CO": "novonordisk.com",
    "RACE": "ferrari.com",
    "RMS.PA": "hermes.com",
    "OR.PA": "loreal.com",
    "NESN.SW": "nestle.com",
    "AZN": "astrazeneca.com",
    "SHEL": "shell.com",
    "RHM.DE": "rheinmetall.com",
    "ALV.DE": "allianz.com",
    "IFX.DE": "infineon.com",
    "ADYEN.AS": "adyen.com",
    # Poland (GPW / WSE)
    "XTB.WA": "xtb.com",
    "XTB.PL": "xtb.com",
    "PKN.WA": "orlen.pl",
    "PKN.PL": "orlen.pl",
    "PKO.WA": "pkobp.pl",
    "PKO.PL": "pkobp.pl",
    "PEO.WA": "pekao.com.pl",
    "PZU.WA": "pzu.pl",
    "CDR.WA": "cdprojekt.com",
    "CDR.PL": "cdprojekt.com",
    "DNP.WA": "grupadino.pl",
    "DNP.PL": "grupadino.pl",
    "LPP.WA": "lppsa.com",
    "LPP.PL": "lppsa.com",
    "KGH.WA": "kghm.com",
    "KGH.PL": "kghm.com",
    "ALE.WA": "allegro.eu",
    "ALE.PL": "allegro.eu",
    "SPL.WA": "santander.pl",
    "MBK.WA": "mbank.pl",
    "ING.WA": "ing.pl",
    "KRU.WA": "kruk.eu",
    "KTY.WA": "grupakety.com",
    "BDX.WA": "budimex.pl",
    "CCC.WA": "ccc.eu",
    "JSW.WA": "jsw.pl",
    "PGE.WA": "gkpge.pl",
    "TPE.WA": "tauron.pl",
    "OPL.WA": "orange.pl",
    "CPS.WA": "grupapolsatplus.pl",
    "ACP.WA": "assecopoland.pl",
    "TXT.WA": "text.com",
    "BFT.WA": "benefitsystems.pl",
    "GPW.WA": "gpw.pl",
    "DOM.WA": "domd.pl",
    "11B.WA": "11bitstudios.com",
}

_EXCHANGE_LABELS: dict[str, str] = {
    "NMS": "NASDAQ",
    "NGM": "NASDAQ",
    "NCM": "NASDAQ",
    "NAS": "NASDAQ",
    "NYQ": "NYSE",
    "ASE": "NYSE",
    "PCX": "NYSE Arca",
    "WSE": "GPW Warsaw",
    "WAR": "GPW Warsaw",
    "AMS": "Euronext AMS",
    "PAR": "Euronext PAR",
    "GER": "XETRA",
    "FRA": "Frankfurt",
    "LSE": "London",
    "EBS": "SIX Swiss",
    "CPH": "Copenhagen",
    "MIL": "Milan",
    "STO": "Stockholm",
    "TOR": "Toronto",
    "TYO": "Tokyo",
    "HKG": "Hong Kong",
}


def _now_warsaw_stamp() -> tuple[str, str]:
    now = datetime.now(ZoneInfo("Europe/Warsaw"))
    tz = now.tzname() or "CET"
    return f"{now.strftime('%Y-%m-%d %H:%M')} {tz}", now.strftime("%Y-%m-%d")


def extract_domain_from_url(url: Any) -> str:
    raw = str(url or "").strip()
    if not raw:
        return ""
    try:
        parsed = urlparse(raw if "://" in raw else f"https://{raw}")
        host = (parsed.netloc or parsed.path or "").lower().strip()
        host = host.split("/")[0].split(":")[0]
        if host.startswith("www."):
            host = host[4:]
        if "." in host and len(host) >= 4:
            return host
    except Exception:
        pass
    return ""


def _domains_cache_path(root: Path | None = None) -> Path:
    return (root if root is not None else app_writable_root()) / "company_domains.json"


def load_domain_cache(root: Path | None = None) -> dict[str, str]:
    path = _domains_cache_path(root)
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {
                str(k).strip().upper(): str(v).strip().lower()
                for k, v in raw.items()
                if str(k).strip() and str(v).strip()
            }
    except Exception:
        pass
    return {}


def remember_company_domain(symbol: str, domain_or_url: str, *, root: Path | None = None) -> str:
    """Persist a verified ticker -> domain mapping locally for instant logos."""
    clean_sym = str(symbol or "").strip().upper()
    dom = extract_domain_from_url(domain_or_url)
    if not clean_sym or not dom:
        return dom
    cache = load_domain_cache(root)
    changed = False
    for key in {clean_sym, clean_sym.split(".")[0]}:
        if key and cache.get(key) != dom:
            cache[key] = dom
            changed = True
    if changed:
        try:
            path = _domains_cache_path(root)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(cache, indent=2, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
    return dom


def resolve_company_domain(
    symbol: str, explicit_domain: str = "", *, root: Path | None = None
) -> str:
    """Resolve best logo domain: explicit -> local disk cache -> curated global map."""
    dom = extract_domain_from_url(explicit_domain)
    if dom:
        return dom
    clean = str(symbol or "").strip().upper()
    if not clean:
        return ""
    base = clean.split(".")[0]
    cache = load_domain_cache(root)
    if clean in cache:
        return cache[clean]
    if clean in KNOWN_COMPANY_DOMAINS:
        return KNOWN_COMPANY_DOMAINS[clean]
    # Only fall back to bare root for US-style tickers (no non-US exchange collision)
    if "." not in clean or clean.endswith(".US"):
        if base in cache:
            return cache[base]
        if base in KNOWN_COMPANY_DOMAINS:
            return KNOWN_COMPANY_DOMAINS[base]
    return ""


# ---------------------------------------------------------------------------
# Global Company Autocomplete Search (Yahoo Finance public Search API)
# ---------------------------------------------------------------------------


def _normalize_search_quote(q: dict[str, Any]) -> dict[str, Any] | None:
    sym = str(q.get("symbol") or "").strip().upper()
    if not sym:
        return None
    qtype = str(q.get("quoteType") or "").strip().upper()
    if qtype and qtype not in ("EQUITY", "ETF", "ADR", "DR"):
        return None
    name = str(q.get("longname") or q.get("shortname") or sym).strip()
    exch_code = str(q.get("exchange") or "").strip().upper()
    exch_disp = str(q.get("exchDisp") or _EXCHANGE_LABELS.get(exch_code) or exch_code).strip()
    sector = str(q.get("sectorDisp") or q.get("sector") or "").strip()
    industry = str(q.get("industryDisp") or q.get("industry") or "").strip()
    return {
        "symbol": sym,
        "name": name,
        "exchange": exch_disp or exch_code,
        "quote_type": qtype or "EQUITY",
        "sector": sector,
        "industry": industry,
        "domain": resolve_company_domain(sym),
    }


def search_companies(query: str, *, limit: int = 8, timeout: float = 5.0) -> list[dict[str, Any]]:
    """Search global public companies by name or ticker via Yahoo Finance autosuggest."""
    q_clean = re.sub(r"\s+", " ", str(query or "").strip())
    if not q_clean:
        return []
    max_n = max(1, min(15, int(limit)))
    try:
        resp = requests.get(
            _YAHOO_SEARCH_URL,
            params={
                "q": q_clean,
                "quotesCount": max(12, max_n * 2),
                "newsCount": 0,
                "listsCount": 0,
                "enableFuzzyQuery": "true",
            },
            headers=_HTTP_HEADERS,
            timeout=timeout,
        )
        resp.raise_for_status()
        payload = resp.json()
    except Exception:
        return search_companies_local_fallback(q_clean, limit=max_n)

    raw_quotes = payload.get("quotes") if isinstance(payload, dict) else []
    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    # Equities first, ETFs after
    equities: list[dict[str, Any]] = []
    etfs: list[dict[str, Any]] = []
    for item in raw_quotes or []:
        if not isinstance(item, dict):
            continue
        norm = _normalize_search_quote(item)
        if norm is None or norm["symbol"] in seen:
            continue
        seen.add(norm["symbol"])
        if norm["quote_type"] == "ETF":
            etfs.append(norm)
        else:
            equities.append(norm)
    results = (equities + etfs)[:max_n]
    return results


def search_companies_local_fallback(query: str, *, limit: int = 8) -> list[dict[str, Any]]:
    """Deterministic offline match against curated global & GPW company map."""
    q_low = str(query or "").strip().lower()
    if not q_low:
        return []
    matches: list[dict[str, Any]] = []
    seen_dom: set[str] = set()
    for sym, dom in KNOWN_COMPANY_DOMAINS.items():
        if sym.endswith((".PL", ".NL", ".FR")):
            continue
        dom_root = dom.split(".")[0]
        if q_low in sym.lower() or q_low in dom_root.lower():
            if dom in seen_dom and "." in sym:
                continue
            seen_dom.add(dom)
            exch = "GPW Warsaw" if sym.endswith(".WA") else ("Europe" if "." in sym else "US")
            matches.append(
                {
                    "symbol": sym,
                    "name": dom_root.replace("-", " ").title(),
                    "exchange": exch,
                    "quote_type": "EQUITY",
                    "sector": "",
                    "industry": "",
                    "domain": dom,
                }
            )
        if len(matches) >= limit:
            break
    return matches


# ---------------------------------------------------------------------------
# Persistent Monitored Companies Watchlist (survives restarts for custom stocks)
# ---------------------------------------------------------------------------


def _watchlist_path(root: Path | None = None) -> Path:
    return (root if root is not None else app_writable_root()) / "company_watchlist.json"


def load_company_watchlist(root: Path | None = None) -> dict[str, dict[str, Any]]:
    path = _watchlist_path(root)
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            return {
                str(k).strip().upper(): v
                for k, v in raw.items()
                if str(k).strip() and isinstance(v, dict)
            }
    except Exception:
        pass
    return {}


def upsert_watchlist_company(
    symbol: str,
    *,
    company_name: str = "",
    domain: str = "",
    sector: str = "",
    industry: str = "",
    currency: str = "",
    last_price: float | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Persist any researched/added company so it stays available for ongoing monitoring."""
    clean_sym = str(symbol or "").strip().upper()
    if not clean_sym:
        raise ValueError("Symbol is required.")
    all_items = load_company_watchlist(root)
    prev = all_items.get(clean_sym) if isinstance(all_items.get(clean_sym), dict) else {}
    stamp, date_str = _now_warsaw_stamp()
    dom = resolve_company_domain(clean_sym, domain or str(prev.get("domain") or ""), root=root)
    if dom:
        remember_company_domain(clean_sym, dom, root=root)
    rec: dict[str, Any] = {
        "symbol": clean_sym,
        "company_name": str(company_name or prev.get("company_name") or clean_sym).strip(),
        "domain": dom,
        "sector": str(sector or prev.get("sector") or "").strip(),
        "industry": str(industry or prev.get("industry") or "").strip(),
        "currency": str(currency or prev.get("currency") or "USD").strip().upper(),
        "last_price": (
            round(float(last_price), 2)
            if last_price is not None and float(last_price) > 0
            else prev.get("last_price")
        ),
        "added_at": str(prev.get("added_at") or stamp),
        "updated_at": stamp,
        "updated_date": date_str,
    }
    all_items[clean_sym] = rec
    path = _watchlist_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(all_items, indent=2, ensure_ascii=False), encoding="utf-8")
    return rec


def remove_watchlist_company(symbol: str, *, root: Path | None = None) -> dict[str, dict[str, Any]]:
    clean_sym = str(symbol or "").strip().upper()
    all_items = load_company_watchlist(root)
    if clean_sym in all_items:
        all_items.pop(clean_sym, None)
        path = _watchlist_path(root)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(all_items, indent=2, ensure_ascii=False), encoding="utf-8")
    return all_items
