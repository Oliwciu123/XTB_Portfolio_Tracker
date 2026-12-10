"""Tests for global company search, automatic logo domain cache, persistent watchlist & manual DCF save."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import pytest

from stock_portfolio_tracker import company_search, dcf, qualitative


def test_search_companies_parses_yahoo_autosuggest_and_resolves_domains(monkeypatch):
    class FakeResp:
        def raise_for_status(self):
            return None

        def json(self):
            return {
                "quotes": [
                    {
                        "symbol": "MU",
                        "longname": "Micron Technology, Inc.",
                        "quoteType": "EQUITY",
                        "exchange": "NMS",
                        "sectorDisp": "Technology",
                        "industryDisp": "Semiconductors",
                    },
                    {
                        "symbol": "PKN.WA",
                        "shortname": "ORLEN S.A.",
                        "quoteType": "EQUITY",
                        "exchange": "WSE",
                        "sector": "Energy",
                    },
                    {
                        "symbol": "BTC-USD",
                        "shortname": "Bitcoin USD",
                        "quoteType": "CRYPTOCURRENCY",
                    },
                ]
            }

    monkeypatch.setattr(company_search.requests, "get", lambda *a, **kw: FakeResp())
    results = company_search.search_companies("micron", limit=5)
    assert len(results) == 2
    assert results[0]["symbol"] == "MU"
    assert results[0]["exchange"] == "NASDAQ"
    assert results[0]["domain"] == "micron.com"
    assert results[1]["symbol"] == "PKN.WA"
    assert results[1]["exchange"] == "GPW Warsaw"
    assert results[1]["domain"] == "orlen.pl"


def test_company_domain_cache_and_watchlist_hydrate_both_catalogs_across_restarts(
    tmp_path: Path, monkeypatch
):
    monkeypatch.setattr(dcf, "app_writable_root", lambda: tmp_path)
    monkeypatch.setattr(qualitative, "app_writable_root", lambda: tmp_path)
    monkeypatch.setattr(company_search, "app_writable_root", lambda: tmp_path)

    # Remember custom company domain & save a manual DCF snapshot + qualitative evaluation
    dom = company_search.remember_company_domain("RHM.DE", "https://www.rheinmetall.com/en/ir")
    assert dom == "rheinmetall.com"
    assert company_search.resolve_company_domain("RHM.DE") == "rheinmetall.com"

    saved_dcf = dcf.save_dcf_manual_snapshot(
        "RHM.DE",
        {
            "company_name": "Rheinmetall AG",
            "currency": "EUR",
            "current_price": 520.0,
            "market_cap_m": 22600.0,
            "total_debt_m": 1800.0,
            "cash_m": 900.0,
            "ebit_ttm_m": 1250.0,
            "effective_tax_rate_pct": 28.0,
            "beta": 0.95,
            "rf_pct": 2.4,
            "erp_pct": 4.23,
            "credit_rating": "A",
            "spread_pct": 1.07,
            "reinv_pct": 25.0,
            "horizon_years": 8,
            "y1_g": 24.0,
            "y2_g": 20.0,
            "y3_g": 12.0,
            "term_g": 2.2,
        },
    )
    assert saved_dcf["symbol"] == "RHM.DE"
    assert saved_dcf["domain"] == "rheinmetall.com"
    assert saved_dcf["manual_snapshot"]["valuation"]["intrinsic_value"] > 0

    qualitative.save_qualitative_score(
        "RHM.DE",
        {
            "company_name": "Rheinmetall AG",
            "items": {
                c["id"]: {"score": 1.0, "reason": "Strong defense backlog."}
                for c in qualitative.QUALITATIVE_CRITERIA
            },
        },
    )

    # Simulate restart with an EMPTY portfolio -> RHM.DE must automatically appear in BOTH catalogs!
    empty_pos = pd.DataFrame(
        columns=["symbol", "currency", "sector", "market_price", "market_value"]
    )
    dcf_cat = dcf.build_initial_dcf_catalog(empty_pos, is_demo=False)
    qual_cat = qualitative.build_initial_qualitative_catalog(empty_pos, is_demo=False)

    dcf_syms = [it["symbol"] for it in dcf_cat["items"]]
    qual_syms = [it["symbol"] for it in qual_cat["items"]]
    assert "RHM.DE" in dcf_syms
    assert "RHM.DE" in qual_syms
    rhm_dcf = next(it for it in dcf_cat["items"] if it["symbol"] == "RHM.DE")
    assert rhm_dcf["domain"] == "rheinmetall.com"
    assert rhm_dcf["ai_scenarios"]["manual_snapshot"]["scenario"]["horizon_years"] == 8
    assert len(dcf_cat["saved_archive"]) == 1
    assert len(qual_cat["saved_archive"]) == 1
    assert qual_cat["saved_archive"][0]["totals"]["total"] == pytest.approx(25.0)
