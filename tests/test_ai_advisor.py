"""Unit tests for the BYOK Gemini AI portfolio advisor (zero real network calls)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from xtb_analyzer import ai_advisor, enrichment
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


def test_ai_context_stress_data_and_demo_preview_en_and_pl():
    data = _demo_data()
    ctx = ai_advisor.build_portfolio_ai_context(data)

    assert ctx["report_currency"] == "PLN"
    assert ctx["structure"]["open_positions_count"] > 0
    assert 0 <= ctx["structure"]["top3_weight_pct"] <= 100.01
    assert ctx["structure"]["hhi"] > 0
    # GPW / WIG comparison was intentionally removed in v1.6.0
    assert "wig_comparison" not in ctx
    assert ctx["external_enrichment"]["holdings_radar"]

    # Ensure account numbers are never leaked into AI payload
    blob = json.dumps(ctx)
    for account in data.accounts:
        assert account.account_id not in blob

    stress = ai_advisor.build_stress_test_data(data)
    assert stress["currency"] == "PLN"
    assert stress["total_nav"] > 0
    assert stress["holdings"]
    assert stress["holdings"][0]["is_top_holding"] is True
    assert stress["holdings_total"] + stress["cash_total"] == pytest.approx(
        stress["total_nav"], rel=1e-3, abs=0.5
    )

    preview_en = ai_advisor.build_demo_ai_preview(ctx, language="en")
    assert preview_en["mode"] == "demo_preview"
    assert preview_en["model"] == ai_advisor.DEFAULT_GEMINI_MODEL
    assert preview_en["language"] == "en"
    assert preview_en["executive_summary"]
    assert len(preview_en["strengths"]) >= 3
    assert len(preview_en["weaknesses"]) >= 3
    assert preview_en["earnings_and_analyst_signals"]["highlights"]
    assert preview_en["key_takeaways"]

    preview_pl = ai_advisor.build_demo_ai_preview(ctx, language="pl")
    assert preview_pl["language"] == "pl"
    assert "Portfel demonstracyjny" in preview_pl["executive_summary"]
    assert preview_pl["earnings_and_analyst_signals"]["highlights"]


def test_resolve_api_key_supports_dotenv_finnhub_and_preserves_saved_keys(
    tmp_path: Path, monkeypatch
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ai_advisor, "app_writable_root", lambda: tmp_path)
    monkeypatch.setattr(ai_advisor, "is_frozen", lambda: True)
    monkeypatch.setattr(enrichment, "app_writable_root", lambda: tmp_path)
    monkeypatch.setattr(enrichment, "is_frozen", lambda: True)
    for key in list(ai_advisor.os.environ):
        if key.lower() in (
            "google_api_key",
            "gemini_api_key",
            "gemini_model",
            "google_ai_model",
            "api_key_finnhub",
            "finnhub_api_key",
        ):
            monkeypatch.delenv(key, raising=False)

    assert ai_advisor.resolve_api_key() == (None, "none")
    status = ai_advisor.ai_config_status()
    assert status["configured"] is False
    assert status["finnhub_configured"] is False
    assert status["model"] == "gemini-4-hydrogen"

    # Case-insensitive .env keys with quotes
    (tmp_path / ".env").write_text(
        'Google_api_key = "AQ.test-key-12345"\napi_key_finnhub = "fh-secret-999"\n',
        encoding="utf-8",
    )
    key, source = ai_advisor.resolve_api_key()
    assert key == "AQ.test-key-12345"
    assert source == ".env"

    # Secret-free status must never leak key material
    safe = ai_advisor.ai_config_status()
    assert safe["configured"] is True
    assert safe["finnhub_configured"] is True
    assert "AQ.test-key-12345" not in json.dumps(safe)
    assert "fh-secret-999" not in json.dumps(safe)

    # Local config overrides .env and preserves Google key when only Finnhub key is updated
    ai_advisor.save_local_ai_config(api_key="AQ.saved-local-999", model="gemini-3.8-flash")
    ai_advisor.save_local_ai_config(api_key=None, model=None, finnhub_api_key="fh-local-123")
    assert ai_advisor.resolve_api_key() == ("AQ.saved-local-999", "local_config")
    assert enrichment.resolve_finnhub_key() == ("fh-local-123", "local_config")
    assert ai_advisor.resolve_model() == "gemini-3.8-flash"

    ai_advisor.clear_local_ai_config()
    assert ai_advisor.resolve_api_key() == ("AQ.test-key-12345", ".env")


def test_generate_analysis_pl_and_honest_followup_use_exact_model(monkeypatch):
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
        "portfolio_archetype": "Skoncentrowany portfel akcyjny",
        "risk_profile": "Umiarkowana zmienność",
        "executive_summary": "Zwięzłe podsumowanie portfela w języku polskim.",
        "portfolio_structure": {
            "headline": "Zrównoważone wagi akcji",
            "narrative": "Kapitał jest rozłożony między kilka sektorów.",
            "key_drivers": ["Największa spółka poniżej 25% portfela."],
        },
        "strengths": ["Szeroka dywersyfikacja geograficzna."],
        "weaknesses": ["Brak części defensywnej."],
        "earnings_and_analyst_signals": {
            "headline": "Pozytywne rewizje EPS",
            "narrative": "Przewaga rewizji prognoz w górę w ostatnich 30 dniach.",
            "highlights": ["NVDA.US: potencjał wzrostu +11,2%."],
        },
        "key_takeaways": ["Monitoruj zbliżające się wyniki kwartalne."],
    }

    def fake_post(url, headers=None, json=None, timeout=None):
        captured.append({"url": url, "headers": headers, "json": json})
        if json and json.get("generationConfig", {}).get("responseMimeType") == "application/json":
            import json as _json

            text = _json.dumps(structured_payload, ensure_ascii=False)
        else:
            text = "Nie mam dostępu do tych danych w bieżącym zrzucie portfela."
        return FakeResponse({"candidates": [{"content": {"parts": [{"text": text}]}}]})

    monkeypatch.setattr(ai_advisor.requests, "post", fake_post)

    result = ai_advisor.generate_portfolio_ai_analysis(
        ctx, api_key="AQ.fake-key", model="gemini-4-hydrogen", language="pl", retry_delays=()
    )
    assert result["mode"] == "live"
    assert result["model"] == "gemini-4-hydrogen"
    assert result["language"] == "pl"
    assert result["executive_summary"] == "Zwięzłe podsumowanie portfela w języku polskim."
    assert captured[0]["url"].endswith("/gemini-4-hydrogen:generateContent")
    assert captured[0]["headers"]["x-goog-api-key"] == "AQ.fake-key"
    sys_text = captured[0]["json"]["system_instruction"]["parts"][0]["text"]
    assert "CRITICAL LANGUAGE RULE" in sys_text
    assert "Polish" in sys_text

    qa = ai_advisor.ask_portfolio_ai_question(
        ctx,
        "Jaki był wolumen opcji call wczoraj?",
        api_key="AQ.fake-key",
        model="gemini-4-hydrogen",
        language="pl",
        retry_delays=(),
    )
    assert "Nie mam dostępu" in qa["answer"]
    assert qa["model"] == "gemini-4-hydrogen"
    qa_sys = captured[1]["json"]["system_instruction"]["parts"][0]["text"]
    assert "STRICT ANTI-HALLUCINATION HONESTY RULE" in qa_sys


def test_no_silent_model_downgrade_on_503(monkeypatch):
    data = _demo_data()
    ctx = ai_advisor.build_portfolio_ai_context(data)
    called_urls: list[str] = []

    class FakeResp:
        def __init__(self, status_code: int, payload: dict):
            self.status_code = status_code
            self.ok = 200 <= status_code < 300
            self.text = json.dumps(payload)
            self._payload = payload

        def json(self) -> dict:
            return self._payload

    # 1. Two transient 503s followed by 200 MUST retry exact chosen model without switching
    responses = [
        FakeResp(503, {"error": {"message": "Overloaded"}}),
        FakeResp(503, {"error": {"message": "Overloaded"}}),
        FakeResp(
            200, {"candidates": [{"content": {"parts": [{"text": "Odpowiedź z Hydrogen."}]}}]}
        ),
    ]

    def fake_post_recover(url, headers=None, json=None, timeout=None):
        called_urls.append(url)
        return responses.pop(0)

    monkeypatch.setattr(ai_advisor.requests, "post", fake_post_recover)
    qa = ai_advisor.ask_portfolio_ai_question(
        ctx,
        "Test?",
        api_key="AQ.fake",
        model="gemini-4-hydrogen",
        retry_delays=(0.0, 0.0),
    )
    assert qa["model"] == "gemini-4-hydrogen"
    assert len(called_urls) == 3
    assert all(u.endswith("/gemini-4-hydrogen:generateContent") for u in called_urls)

    # 2. Persistent 503 MUST fail clearly on exact model — NEVER downgrade to flash-lite
    called_urls.clear()
    monkeypatch.setattr(
        ai_advisor.requests,
        "post",
        lambda url, **kw: (
            called_urls.append(url) or FakeResp(503, {"error": {"message": "Overloaded"}})
        ),
    )
    with pytest.raises(RuntimeError) as exc_info:
        ai_advisor.ask_portfolio_ai_question(
            ctx,
            "Test?",
            api_key="AQ.fake",
            model="gemini-4-hydrogen",
            retry_delays=(0.0, 0.0),
        )
    assert "gemini-4-hydrogen" in str(exc_info.value)
    assert len(called_urls) == 3
    assert all("flash-lite" not in u for u in called_urls)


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
        ai_advisor.generate_portfolio_ai_analysis(
            ctx, api_key="AQ.super-secret-xyz", retry_delays=()
        )
    assert "AQ.super-secret-xyz" not in str(exc_info.value)


def test_extract_gemini_text_skips_thought_parts_and_joins_split_json():
    payload = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"thought": True, "text": "Internal reasoning that is not JSON"},
                        {"text": '{"portfolio_archetype": "Wzrostowy", '},
                        {"text": '"executive_summary": "Zwięzły opis."}'},
                    ]
                }
            }
        ]
    }
    raw = ai_advisor._extract_gemini_text(payload)
    parsed = ai_advisor._parse_json_object(raw)
    assert parsed["portfolio_archetype"] == "Wzrostowy"
    assert parsed["executive_summary"] == "Zwięzły opis."
