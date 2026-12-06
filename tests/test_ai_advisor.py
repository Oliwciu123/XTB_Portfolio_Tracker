"""Unit tests for the BYOK Gemini AI portfolio advisor (zero real network calls)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from stock_portfolio_tracker import ai_advisor, enrichment
from stock_portfolio_tracker.market_data import MarketData
from stock_portfolio_tracker.parser import discover_export_files, load_accounts
from stock_portfolio_tracker.report import collect_report_data

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def _demo_data():
    market = MarketData.from_examples(EXAMPLES)
    accounts = load_accounts(discover_export_files(EXAMPLES))
    data = collect_report_data(accounts, market_data=market, refresh_latest=False)
    data.is_demo = True
    return data


def test_holdings_structure_amounts_ai_context_and_demo_chat_sample():
    data = _demo_data()
    struct = ai_advisor.build_holdings_structure_data(data)

    assert struct["currency"] == "PLN"
    assert struct["total_nav"] > 0
    assert struct["invested_value"] + struct["cash_value"] == pytest.approx(
        struct["total_nav"], rel=1e-3, abs=0.5
    )
    assert struct["holdings"]
    assert struct["sectors"]
    assert struct["regions"]
    assert sum(s["amount"] for s in struct["sectors"]) == pytest.approx(
        struct["invested_value"], rel=1e-3, abs=1.0
    )
    assert sum(r["amount"] for r in struct["regions"]) == pytest.approx(
        struct["invested_value"], rel=1e-3, abs=1.0
    )

    ctx = ai_advisor.build_portfolio_ai_context(data)
    assert ctx["report_currency"] == "PLN"
    assert ctx["structure"]["open_positions_count"] == struct["open_positions_count"]
    assert "wig_comparison" not in ctx
    assert ctx["external_enrichment"]["holdings_radar"]

    # Ensure account numbers are never leaked into AI payload
    blob = json.dumps(ctx)
    for account in data.accounts:
        assert account.account_id not in blob

    demo_chat = ai_advisor.build_demo_chat_sample(ctx)
    assert len(demo_chat) == 2
    assert demo_chat[0]["role"] == "user"
    assert demo_chat[1]["role"] == "assistant"
    assert "Strengths" in demo_chat[1]["text"]
    assert "Concrete Ideas to Consider" in demo_chat[1]["text"]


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

    (tmp_path / ".env").write_text(
        'Google_api_key = "AQ.test-key-12345"\napi_key_finnhub = "fh-secret-999"\n',
        encoding="utf-8",
    )
    key, source = ai_advisor.resolve_api_key()
    assert key == "AQ.test-key-12345"
    assert source == ".env"

    safe = ai_advisor.ai_config_status()
    assert safe["configured"] is True
    assert safe["finnhub_configured"] is True
    assert "AQ.test-key-12345" not in json.dumps(safe)
    assert "fh-secret-999" not in json.dumps(safe)

    ai_advisor.save_local_ai_config(api_key="AQ.saved-local-999", model="gemini-3.8-flash")
    ai_advisor.save_local_ai_config(api_key=None, model=None, finnhub_api_key="fh-local-123")
    assert ai_advisor.resolve_api_key() == ("AQ.saved-local-999", "local_config")
    assert enrichment.resolve_finnhub_key() == ("fh-local-123", "local_config")
    assert ai_advisor.resolve_model() == "gemini-3.8-flash"

    ai_advisor.clear_local_ai_config()
    assert ai_advisor.resolve_api_key() == ("AQ.test-key-12345", ".env")


def test_advisor_chat_persona_polish_and_honesty_use_exact_model(monkeypatch):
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

    def fake_post(url, headers=None, json=None, timeout=None):
        captured.append({"url": url, "headers": headers, "json": json})
        return FakeResponse(
            {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": "### Mocne strony i pomysły zmian\n- Warto rozważyć ograniczenie koncentracji."
                                }
                            ]
                        }
                    }
                ]
            }
        )

    monkeypatch.setattr(ai_advisor.requests, "post", fake_post)

    # Pass 6 turns of history; verify only last 4 turns are sent to protect TPM quota
    long_history = [
        {"role": "user" if i % 2 == 0 else "assistant", "text": f"t{i}"} for i in range(6)
    ]
    qa = ai_advisor.ask_portfolio_ai_question(
        ctx,
        "Oceń mój portfel i zasugeruj zmiany.",
        history=long_history,
        api_key="AQ.fake-key",
        model="gemini-4-hydrogen",
        language="pl",
        retry_delays=(),
    )
    assert qa["model"] == "gemini-4-hydrogen"
    assert "koncentracji" in qa["answer"]
    assert captured[0]["url"].endswith("/gemini-4-hydrogen:generateContent")
    assert captured[0]["headers"]["x-goog-api-key"] == "AQ.fake-key"
    sys_text = captured[0]["json"]["system_instruction"]["parts"][0]["text"]
    assert "financial advisor" in sys_text.lower()
    assert "suggest concrete changes" in sys_text.lower()
    assert "STRICT DATA HONESTY RULE" in sys_text
    # 2 primer turns + max 4 history turns + 1 current question = 7 contents entries
    assert len(captured[0]["json"]["contents"]) == 7


def test_quota_safe_single_retry_on_503_and_no_retry_on_429(monkeypatch):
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

    # 1. One transient 503 followed by 200 succeeds on exact selected model (max 2 calls total)
    responses = [
        FakeResp(503, {"error": {"message": "Overloaded"}}),
        FakeResp(200, {"candidates": [{"content": {"parts": [{"text": "OK z Hydrogen."}]}}]}),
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
        retry_delays=(0.0,),
    )
    assert qa["model"] == "gemini-4-hydrogen"
    assert len(called_urls) == 2
    assert all(u.endswith("/gemini-4-hydrogen:generateContent") for u in called_urls)

    # 2. HTTP 429 MUST fail fast in 1 single call without retrying or downgrading
    called_urls.clear()
    monkeypatch.setattr(
        ai_advisor.requests,
        "post",
        lambda url, **kw: (
            called_urls.append(url) or FakeResp(429, {"error": {"message": "Quota exceeded"}})
        ),
    )
    with pytest.raises(RuntimeError) as exc_info:
        ai_advisor.ask_portfolio_ai_question(
            ctx,
            "Test?",
            api_key="AQ.fake",
            model="gemini-4-hydrogen",
            retry_delays=(0.0,),
        )
    assert "20 RPD" in str(exc_info.value)
    assert len(called_urls) == 1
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
        ai_advisor.ask_portfolio_ai_question(
            ctx, "Test?", api_key="AQ.super-secret-xyz", retry_delays=()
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
