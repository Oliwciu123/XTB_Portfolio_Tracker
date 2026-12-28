"""Mocked unit tests for local Antigravity CLI (agy) bridge & multi-engine routing.

Zero live LLM calls or Antigravity credits are consumed during testing.
"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

import pytest

from stock_portfolio_tracker import agy_bridge, ai_advisor, dcf, qualitative


def test_clean_agy_env_strips_ai_studio_api_keys(monkeypatch):
    monkeypatch.setenv("Google_api_key", "AQ.should-not-leak")
    monkeypatch.setenv("GEMINI_API_KEY", "AIza.also-blocked")
    monkeypatch.setenv("KEEP_ME", "yes")
    env = agy_bridge._clean_agy_env()
    assert "KEEP_ME" in env
    assert not any(k.lower() in ("google_api_key", "gemini_api_key") for k in env)


def test_list_agy_models_parses_and_orders_preferred_slugs(tmp_path: Path, monkeypatch):
    fake_exe = tmp_path / "agy.exe"
    fake_exe.write_text("", encoding="utf-8")
    monkeypatch.setattr(agy_bridge, "find_agy_executable", lambda: fake_exe)
    monkeypatch.setattr(agy_bridge, "_models_cache", None)

    sample_out = (
        "Fetching available models...\n"
        "claude-opus-5-5-high\tClaude Opus 5.5 (High)\n"
        "gemini-4-neon-xhigh\tGemini 4 Neon (XHigh)\n"
        "gemini-4-hydrogen-medium\tGemini 4 Hydrogen (Medium)\n"
        "claude-sonnet-5-5-high\tClaude Sonnet 5.5 (High)\n"
    )

    monkeypatch.setattr(
        agy_bridge.subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(a[0], 0, stdout=sample_out, stderr=""),
    )

    models = agy_bridge.list_agy_models(force_refresh=True)
    ids = [m["id"] for m in models]
    assert ids[0] == "gemini-4-neon-xhigh"
    assert ids[1] == "claude-opus-5-5-high"
    assert "gemini-4-hydrogen-medium" in ids
    assert any(m["badge"] == "Claude · AGY" for m in models)


def test_run_agy_prompt_streams_stdin_enforces_schema_and_extracts_web_sources(
    tmp_path: Path, monkeypatch
):
    fake_exe = tmp_path / "agy.exe"
    fake_exe.write_text("", encoding="utf-8")
    monkeypatch.setattr(agy_bridge, "find_agy_executable", lambda: fake_exe)
    monkeypatch.setattr(agy_bridge, "app_writable_root", lambda: tmp_path)

    captured: dict[str, object] = {}

    def fake_run(cmd, **kw):
        captured["cmd"] = list(cmd)
        captured["input"] = kw.get("input")
        captured["env"] = kw.get("env")
        # Read temporary schema file while it exists
        if "--json-schema" in cmd:
            idx = cmd.index("--json-schema") + 1
            captured["schema"] = json.loads(Path(cmd[idx]).read_text(encoding="utf-8"))
        ndjson = "\n".join(
            [
                json.dumps({"event": "init", "init": {"model": "claude-sonnet-5-5-medium"}}),
                json.dumps(
                    {
                        "event": "step_update",
                        "step_update": {
                            "step_type": "tool",
                            "tool_name": "search_web",
                            "tool_info": {
                                "output": "Found [ASML IR](https://www.asml.com/en/investors) and https://www.reuters.com/tech"
                            },
                        },
                    }
                ),
                json.dumps(
                    {
                        "event": "result",
                        "result": {
                            "status": "SUCCESS",
                            "response": '{"answer":"ok"}',
                            "structured_output": {"answer": "ok"},
                            "usage": {"total_tokens": 1234},
                        },
                    }
                ),
            ]
        )
        return subprocess.CompletedProcess(cmd, 0, stdout=ndjson, stderr="")

    monkeypatch.setattr(agy_bridge.subprocess, "run", fake_run)

    res = agy_bridge.run_agy_prompt(
        "Test prompt",
        model="claude-sonnet-5-5-medium",
        json_schema={"type": "OBJECT", "properties": {"answer": {"type": "STRING"}}},
    )
    assert "--input-format" in captured["cmd"]
    assert "--sandbox" in captured["cmd"]
    assert "--disable-slash-commands" in captured["cmd"]
    assert captured["schema"]["type"] == "object"
    assert captured["schema"]["properties"]["answer"]["type"] == "string"
    stdin_obj = json.loads(str(captured["input"]).strip())
    assert stdin_obj == {"event": "user", "message": {"content": "Test prompt"}}
    assert res["structured_output"] == {"answer": "ok"}
    assert res["web_used"] is True
    assert len(res["sources"]) == 2
    assert res["sources"][0]["url"] == "https://www.asml.com/en/investors"


def test_run_agy_prompt_raises_clear_error_on_auth_failure(tmp_path: Path, monkeypatch):
    fake_exe = tmp_path / "agy.exe"
    fake_exe.write_text("", encoding="utf-8")
    monkeypatch.setattr(agy_bridge, "find_agy_executable", lambda: fake_exe)
    monkeypatch.setattr(agy_bridge, "app_writable_root", lambda: tmp_path)

    monkeypatch.setattr(
        agy_bridge.subprocess,
        "run",
        lambda cmd, **kw: subprocess.CompletedProcess(
            cmd, 1, stdout="", stderr="authentication required"
        ),
    )
    with pytest.raises(RuntimeError, match="Antigravity CLI requires login"):
        agy_bridge.run_agy_prompt("Hi", model="gemini-4-hydrogen-medium")


def test_run_agy_prompt_retries_without_schema_when_first_response_is_empty(
    tmp_path: Path, monkeypatch
):
    fake_exe = tmp_path / "agy.exe"
    fake_exe.write_text("", encoding="utf-8")
    monkeypatch.setattr(agy_bridge, "find_agy_executable", lambda: fake_exe)
    monkeypatch.setattr(agy_bridge, "app_writable_root", lambda: tmp_path)

    seen_cmds: list[list[str]] = []
    seen_cwds: list[str] = []

    def fake_run(cmd, **kw):
        seen_cmds.append(list(cmd))
        seen_cwds.append(str(kw.get("cwd") or ""))
        if len(seen_cmds) == 1:
            empty_res = json.dumps(
                {"event": "result", "result": {"status": "SUCCESS", "response": ""}}
            )
            return subprocess.CompletedProcess(cmd, 0, stdout=empty_res + "\n", stderr="")
        ok_res = json.dumps(
            {
                "event": "result",
                "result": {"status": "SUCCESS", "response": '{"summary":"Recovered","items":{}}'},
            }
        )
        return subprocess.CompletedProcess(cmd, 0, stdout=ok_res + "\n", stderr="")

    monkeypatch.setattr(agy_bridge.subprocess, "run", fake_run)
    out = agy_bridge.run_agy_prompt(
        "Audit company",
        model="gemini-4-neon-xhigh",
        json_schema={"type": "OBJECT", "properties": {"summary": {"type": "STRING"}}},
    )
    assert len(seen_cmds) == 2
    assert "--json-schema" in seen_cmds[0]
    assert "--json-schema" not in seen_cmds[1]
    assert seen_cwds[0] != seen_cwds[1]
    assert "Recovered" in out["text"]


def test_chat_dcf_and_qualitative_route_cleanly_through_agy_provider(monkeypatch):
    # 1. Chat advisor via agy
    monkeypatch.setattr(
        ai_advisor,
        "run_agy_prompt",
        lambda prompt, **kw: {
            "text": "### Mocne strony\n- Dobra dywersyfikacja.",
            "structured_output": None,
            "model": kw.get("model") or "gemini-4-hydrogen-medium",
            "sources": [],
            "usage": {},
            "web_used": False,
        },
    )
    chat_res = ai_advisor.ask_portfolio_ai_question(
        {"report_currency": "PLN", "performance": {}, "structure": {}},
        "Oceń portfel",
        provider="agy",
        model="claude-sonnet-5-5-medium",
        language="pl",
    )
    assert chat_res["provider"] == "agy"
    assert chat_res["model"] == "agy:claude-sonnet-5-5-medium"
    assert "dywersyfikacja" in chat_res["answer"]

    # 2. DCF scenarios via agy
    mock_dcf = {
        "recommended_horizon_years": 7,
        "horizon_rationale": "Solid runway.",
        "methodology_notes": "Lifecycle growth fade.",
        "scenarios": {
            "bear": {
                "label": "Bear",
                "y3_rev_growth_pct": 5.0,
                "target_ebit_margin_pct": 22.0,
                "sales_to_capital": 1.8,
                "terminal_growth_pct": 2.0,
                "terminal_roic_pct": 10.0,
                "thesis": "Slower demand.",
                "key_drivers": ["Pricing pressure"],
            },
            "base": {
                "label": "Base",
                "y3_rev_growth_pct": 10.0,
                "target_ebit_margin_pct": 28.0,
                "sales_to_capital": 2.2,
                "terminal_growth_pct": 2.5,
                "terminal_roic_pct": 14.0,
                "thesis": "Steady compounding.",
                "key_drivers": ["Scale leverage"],
            },
            "bull": {
                "label": "Bull",
                "y3_rev_growth_pct": 16.0,
                "target_ebit_margin_pct": 33.0,
                "sales_to_capital": 2.8,
                "terminal_growth_pct": 3.5,
                "terminal_roic_pct": 18.0,
                "thesis": "AI tailwinds.",
                "key_drivers": ["Margin expansion"],
            },
        },
    }
    monkeypatch.setattr(
        dcf,
        "run_agy_prompt",
        lambda prompt, **kw: {
            "text": json.dumps(mock_dcf),
            "structured_output": mock_dcf,
            "model": kw.get("model") or "gemini-4-hydrogen-medium",
            "sources": [],
            "usage": {},
            "web_used": True,
        },
    )
    dcf_res = dcf.generate_dcf_ai_scenarios(
        {"symbol": "MU.US", "rf_pct": 4.25},
        provider="agy",
        model="gemini-4-carbon-medium",
    )
    assert dcf_res["model"] == "agy:gemini-4-carbon-medium"
    assert dcf_res["recommended_horizon_years"] == 7

    # 3. Soft Analysis 25-pt via agy
    mock_qual = {
        "summary": "Strong memory cycle leader with high capex barriers.",
        "sources": [{"title": "Micron IR", "url": "https://investors.micron.com"}],
        "items": {
            c["id"]: {"score": 1 if i < 16 else 0.5, "reason": "Verified.", "source_type": "web"}
            for i, c in enumerate(qualitative.QUALITATIVE_CRITERIA)
        },
    }
    monkeypatch.setattr(
        qualitative,
        "run_agy_prompt",
        lambda prompt, **kw: {
            "text": json.dumps(mock_qual),
            "structured_output": mock_qual,
            "model": kw.get("model") or "gemini-4-hydrogen-medium",
            "sources": [],
            "usage": {},
            "web_used": True,
        },
    )
    qual_res = qualitative.evaluate_qualitative_ai(
        "MU.US",
        evidence={"symbol": "MU.US", "company_name": "Micron Technology"},
        provider="agy",
        model="claude-sonnet-5-5-medium",
    )
    assert qual_res["model"] == "agy:claude-sonnet-5-5-medium"
    assert qual_res["web_grounded"] is True
    assert qual_res["totals"]["total"] == pytest.approx(20.5)
    assert qual_res["sources"][0]["url"] == "https://investors.micron.com"
