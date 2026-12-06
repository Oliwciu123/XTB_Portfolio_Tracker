"""Unit tests for the Yahoo Finance + Finnhub Earnings & Revisions Radar."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from stock_portfolio_tracker import enrichment


def _sample_positions() -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "account_id": "1",
                "symbol": "NVDA.US",
                "currency": "USD",
                "sector": "Technology",
                "market_price": 140.0,
                "market_value_pln": 6000.0,
            },
            {
                "account_id": "2",
                "symbol": "EUNL.DE",
                "currency": "EUR",
                "sector": "Diversified ETF",
                "market_price": 95.0,
                "market_value_pln": 4000.0,
            },
        ]
    )


def test_demo_radar_is_deterministic_and_summarizes_cleanly():
    radar = enrichment.build_demo_radar(_sample_positions(), currency="pln")
    assert radar["mode"] == "demo"
    assert len(radar["holdings"]) == 2
    nvda = radar["holdings"][0]
    etf = radar["holdings"][1]
    assert nvda["symbol"] == "NVDA.US"
    assert nvda["target_mean"] > nvda["current_price"]
    assert nvda["eps_rev_up_30d"] is not None
    assert etf["consensus"] == "ETF"

    ai_summary = enrichment.summarize_radar_for_ai(radar)
    assert ai_summary["summary"]["weighted_target_upside_pct"] is not None
    assert len(ai_summary["holdings_radar"]) == 2


def test_finnhub_key_resolution_supports_api_key_finnhub_and_redacts_status(
    tmp_path: Path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(enrichment, "app_writable_root", lambda: tmp_path)
    monkeypatch.setattr(enrichment, "is_frozen", lambda: True)
    for k in list(enrichment.os.environ):
        if k.lower() in ("api_key_finnhub", "finnhub_api_key"):
            monkeypatch.delenv(k, raising=False)

    assert enrichment.resolve_finnhub_key() == (None, "none")

    (tmp_path / ".env").write_text('api_key_finnhub="fh_secret_test_123"\n', encoding="utf-8")
    key, src = enrichment.resolve_finnhub_key()
    assert key == "fh_secret_test_123"
    assert src == ".env"

    safe = enrichment.finnhub_config_status()
    assert safe["configured"] is True
    assert "fh_secret_test_123" not in json.dumps(safe)


def test_fetch_radar_combines_yahoo_and_finnhub_and_caches(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(enrichment, "app_writable_root", lambda: tmp_path)
    yahoo_calls = 0

    def fake_yahoo(sym: str):
        nonlocal yahoo_calls
        yahoo_calls += 1
        return {
            "current_price": 140.0,
            "target_low": 120.0,
            "target_mean": 175.0,
            "target_median": 172.0,
            "target_high": 210.0,
            "target_upside_pct": 25.0,
            "eps_rev_up_7d": 2,
            "eps_rev_down_7d": 0,
            "eps_rev_up_30d": 8,
            "eps_rev_down_30d": 1,
            "eps_rev_net_30d": 7,
            "eps_trend_current": 4.5,
            "eps_trend_30d_ago": 4.3,
            "eps_trend_90d_ago": 4.0,
            "eps_trend_change_90d_pct": 12.5,
            "next_earnings_date": "2027-02-20",
            "consensus": "Buy",
            "analyst_count": 30,
            "recent_actions": [
                {
                    "date": "2026-12-01",
                    "firm": "Citi",
                    "action": "maintain",
                    "from_grade": "Buy",
                    "to_grade": "Buy",
                    "pt_action": "Raises",
                    "price_target": 190.0,
                }
            ],
        }

    def fake_finnhub(xtb_sym: str, yf_sym: str, key: str):
        if xtb_sym != "NVDA.US":
            return {"finnhub_used": False, "last_earnings": [], "fundamentals": {}, "news": []}
        return {
            "finnhub_used": True,
            "consensus_override": "Strong Buy",
            "analyst_count_override": 42,
            "last_earnings": [
                {"period": "2026-10-31", "actual": 1.15, "estimate": 1.05, "surprise_pct": 9.52}
            ],
            "fundamentals": {"pe_ttm": 44.2, "roe_ttm": 92.5},
            "news": [
                {
                    "date": "2026-12-04",
                    "headline": "NVDA unveils next-gen datacenter roadmap",
                    "source": "Reuters",
                    "url": "https://example.com/nvda",
                }
            ],
        }

    monkeypatch.setattr(enrichment, "_fetch_yahoo_enrichment", fake_yahoo)
    monkeypatch.setattr(enrichment, "_fetch_finnhub_enrichment", fake_finnhub)

    positions = _sample_positions().iloc[:1]
    r1 = enrichment.fetch_earnings_revisions_radar(
        positions, finnhub_key="fh_test", use_cache=True, force_refresh=False
    )
    assert yahoo_calls == 1
    assert r1["finnhub_configured"] is True
    item = r1["holdings"][0]
    assert item["consensus"] == "Strong Buy"
    assert item["analyst_count"] == 42
    assert item["target_upside_pct"] == 25.0
    assert item["last_earnings"][0]["surprise_pct"] == 9.52
    assert item["news"][0]["source"] == "Reuters"
    assert r1["summary"]["eps_revisions_30d_up"] == 8

    # Second call hits local 12h cache without calling Yahoo again
    r2 = enrichment.fetch_earnings_revisions_radar(
        positions, finnhub_key="fh_test", use_cache=True, force_refresh=False
    )
    assert yahoo_calls == 1
    assert r2["holdings"][0]["consensus"] == "Strong Buy"
