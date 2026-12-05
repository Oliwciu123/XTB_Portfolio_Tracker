"""Unit tests for the BYOK Gemini AI portfolio advisor (zero real network calls)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from xtb_analyzer import ai_advisor
from xtb_analyzer.market_data import MarketData
from xtb_analyzer.parser import discover_export_files, load_accounts
from xtb_analyzer.report import collect_report_data

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def _demo_data():
    market = MarketData.from_examples(EXAMPLES)
    accounts = load_accounts(discover_export_files(EXAMPLES))
    data = collect_report_data(accounts, market_data=market, refresh_latest=False)
    data.is_demo = True
    return data


def test_ai_context_and_demo_preview_are_complete_and_anonymized():
    data = _demo_data()
    ctx = ai_advisor.build_portfolio_ai_context(data)

    assert ctx["report_currency"] == "PLN"
    assert ctx["structure"]["open_positions_count"] > 0
    assert 0 <= ctx["structure"]["top3_weight_pct"] <= 100.01
    assert ctx["structure"]["hhi"] > 0
    assert "wig_reference" in ctx["wig_comparison"]
    assert "portfolio_gpw_equity_weight_pct" in ctx["wig_comparison"]

    # Ensure account numbers are never leaked into AI payload
    blob = json.dumps(ctx)
    for account in data.accounts:
        assert account.account_id not in blob

    preview = ai_advisor.build_demo_ai_preview(ctx)
    assert preview["mode"] == "demo_preview"
    assert preview["model"] == ai_advisor.DEFAULT_GEMINI_MODEL
    assert preview["executive_summary"]
    assert len(preview["strengths"]) >= 3
    assert len(preview["weaknesses"]) >= 3
    assert preview["wig_allocation_comparison"]["comparison_points"]


def test_resolve_api_key_supports_case_insensitive_dotenv_and_local_config(
    tmp_path: Path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ai_advisor, "app_writable_root", lambda: tmp_path)
    monkeypatch.setattr(ai_advisor, "is_frozen", lambda: True)
    for key in list(ai_advisor.os.environ):
        if key.lower() in ("google_api_key", "gemini_api_key", "gemini_model", "google_ai_model"):
            monkeypatch.delenv(key, raising=False)

    assert ai_advisor.resolve_api_key() == (None, "none")
    status = ai_advisor.ai_config_status()
    assert status["configured"] is False
    assert status["source"] == "none"
    assert status["model"] == "gemini-4-hydrogen"

    # Case-insensitive .env key with quotes (matches Google_api_key="AQ....")
    (tmp_path / ".env").write_text('Google_api_key = "AQ.test-key-12345"\n', encoding="utf-8")
    key, source = ai_advisor.resolve_api_key()
    assert key == "AQ.test-key-12345"
    assert source == ".env"

    # Secret-free status must never leak key material
    safe = ai_advisor.ai_config_status()
    assert safe["configured"] is True
    assert "AQ.test-key-12345" not in json.dumps(safe)

    # Local config overrides .env and can be cleared
    ai_advisor.save_local_ai_config(api_key="AQ.saved-local-999", model="gemini-3.8-flash")
    assert ai_advisor.resolve_api_key() == ("AQ.saved-local-999", "local_config")
    assert ai_advisor.resolve_model() == "gemini-3.8-flash"

    ai_advisor.clear_local_ai_config()
    assert ai_advisor.resolve_api_key() == ("AQ.test-key-12345", ".env")


def test_generate_analysis_and_followup_use_x_goog_api_key_header(monkeypatch):
    data = _demo_data()
    ctx = ai_advisor.build_portfolio_ai_context(data)
    captured: list[dict] = []

    class FakeResponse:
        ok = True
        status_code = 200
        text = ""

        def __init__(self, payload: dict):
            self._payload = payload

        def json(self) -> dict:
            return self._payload

    structured_payload = {
        "portfolio_archetype": "Growth Core",
        "risk_profile": "Moderate",
        "executive_summary": "Solid multi-currency portfolio.",
        "portfolio_structure": {
            "headline": "Balanced equity weights",
            "narrative": "Well-spread across holdings.",
            "key_drivers": ["Top holding under 20%"],
        },
        "strengths": ["Global diversification"],
        "weaknesses": ["FX exposure"],
        "wig_allocation_comparison": {
            "headline": "0% GPW overlap",
            "narrative": "Complements WIG financials.",
            "comparison_points": ["Zero Polish bank weight"],
        },
        "actionable_observations": ["Monitor currency drift"],
    }

    def fake_post(url, headers=None, json=None, timeout=None):
        captured.append({"url": url, "headers": headers, "json": json})
        if json and json.get("generationConfig", {}).get("responseMimeType") == "application/json":
            import json as _json

            text = _json.dumps(structured_payload)
        else:
            text = "USD/PLN moves drive most of your FX attribution."
        return FakeResponse({"candidates": [{"content": {"parts": [{"text": text}]}}]})

    monkeypatch.setattr(ai_advisor.requests, "post", fake_post)

    result = ai_advisor.generate_portfolio_ai_analysis(
        ctx, api_key="AQ.fake-key", model="gemini-4-hydrogen"
    )
    assert result["mode"] == "live"
    assert result["model"] == "gemini-4-hydrogen"
    assert result["executive_summary"] == "Solid multi-currency portfolio."
    assert captured[0]["url"].endswith("/gemini-4-hydrogen:generateContent")
    assert captured[0]["headers"]["x-goog-api-key"] == "AQ.fake-key"

    qa = ai_advisor.ask_portfolio_ai_question(
        ctx, "How exposed am I to USD/PLN?", api_key="AQ.fake-key", model="gemini-4-hydrogen"
    )
    assert "USD/PLN" in qa["answer"]
    assert qa["model"] == "gemini-4-hydrogen"


def test_error_messages_redact_api_key(monkeypatch):
    data = _demo_data()
    ctx = ai_advisor.build_portfolio_ai_context(data)

    class FakeErrorResponse:
        ok = False
        status_code = 403
        text = "Rejected key AQ.super-secret-xyz"

        def json(self) -> dict:
            return {"error": {"message": "Rejected key AQ.super-secret-xyz"}}

    monkeypatch.setattr(ai_advisor.requests, "post", lambda *a, **kw: FakeErrorResponse())

    with pytest.raises(RuntimeError) as exc_info:
        ai_advisor.generate_portfolio_ai_analysis(ctx, api_key="AQ.super-secret-xyz")
    assert "AQ.super-secret-xyz" not in str(exc_info.value)
