"""Unit, grounding mock, persistence, and Playwright UI tests for Soft Analysis (25 pts)."""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest

from stock_portfolio_tracker import qualitative
from stock_portfolio_tracker.market_data import MarketData
from stock_portfolio_tracker.report import generate_report

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_25_criteria_structure_and_bilingual_wording():
    assert len(qualitative.QUALITATIVE_CRITERIA) == 25
    ids = [c["id"] for c in qualitative.QUALITATIVE_CRITERIA]
    assert len(set(ids)) == 25

    counts = {"company": 0, "product": 0, "environment": 0}
    for c in qualitative.QUALITATIVE_CRITERIA:
        counts[c["pillar"]] += 1
        assert c["en"].strip()
        assert c["pl"].strip()

    assert counts == {"company": 10, "product": 6, "environment": 9}
    pl_texts = {c["pl"] for c in qualitative.QUALITATIVE_CRITERIA}
    assert "Spółka wydaje coraz więcej na R&D" in pl_texts
    assert "Spółka działa w warunkach bliskich monopolu" in pl_texts
    assert "Jej produktu nie można łatwo zastąpić" in pl_texts


def test_snap_score_and_tier_thresholds():
    assert qualitative.snap_score(-1) == 0.0
    assert qualitative.snap_score(0.2) == 0.0
    assert qualitative.snap_score(0.25) == 0.5
    assert qualitative.snap_score(0.7) == 0.5
    assert qualitative.snap_score(0.75) == 1.0
    assert qualitative.snap_score(2.0) == 1.0
    assert qualitative.snap_score("bad") == 0.5

    all_ids = [c["id"] for c in qualitative.QUALITATIVE_CRITERIA]
    elite = qualitative.summarize_qualitative_scores({cid: 1.0 for cid in all_ids})
    assert elite["total"] == 25.0
    assert elite["pct"] == 100.0
    assert elite["tone"] == "elite"
    assert elite["pillars"]["company"]["score"] == 10.0
    assert elite["pillars"]["product"]["score"] == 6.0
    assert elite["pillars"]["environment"]["score"] == 9.0

    half = qualitative.summarize_qualitative_scores({cid: 0.5 for cid in all_ids})
    assert half["total"] == 12.5
    assert half["tone"] == "caution"

    strong_scores = {cid: (1.0 if i < 18 else 0.0) for i, cid in enumerate(all_ids)}
    strong = qualitative.summarize_qualitative_scores(strong_scores)
    assert strong["total"] == 18.0
    assert strong["tone"] == "strong"


def test_local_qualitative_score_persistence(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(qualitative, "app_writable_root", lambda: tmp_path)
    assert qualitative.load_saved_qualitative_scores() == {}

    items = {
        c["id"]: {"score": 1.0 if idx % 2 == 0 else 0.5, "reason": "Verified", "source_type": "web"}
        for idx, c in enumerate(qualitative.QUALITATIVE_CRITERIA)
    }
    saved = qualitative.save_qualitative_score(
        "asml.nl",
        {
            "model": "gemini-4-hydrogen",
            "web_grounded": True,
            "language": "pl",
            "summary": "Monopolistyczna pozycja EUV.",
            "sources": [{"title": "ASML Annual Report", "url": "https://example.com/asml"}],
            "items": items,
        },
    )
    assert saved["symbol"] == "ASML.NL"
    assert saved["totals"]["total"] == pytest.approx(19.0)

    loaded = qualitative.load_saved_qualitative_scores()
    assert "ASML.NL" in loaded
    assert loaded["ASML.NL"]["web_grounded"] is True
    assert loaded["ASML.NL"]["items"]["c01"]["score"] == 1.0
    assert loaded["ASML.NL"]["saved_at"].endswith(("CET", "CEST"))
    assert len(loaded["ASML.NL"]["saved_date"]) == 10

    # Save a second dated run for the same company -> both snapshots appear in archive
    saved2 = qualitative.save_qualitative_score(
        "asml.nl",
        {
            "entry_id": "ASML.NL_run2",
            "company_name": "ASML Holding N.V.",
            "model": "Gemini 4 Neon Extra High + Claude Opus 5.5 High",
            "web_grounded": True,
            "language": "pl",
            "summary": "Druga aktualizacja oceny.",
            "items": items,
        },
    )
    archive = qualitative.list_saved_qualitative_archive()
    assert len(archive) == 2
    assert archive[0]["entry_id"] == saved2["entry_id"]
    assert archive[0]["company_name"] == "ASML Holding N.V."

    # Deleting one specific historical snapshot leaves the older one intact
    after_del = qualitative.delete_qualitative_score("ASML.NL", saved2["entry_id"])
    assert len(after_del) == 1
    assert after_del[0]["entry_id"] == saved["entry_id"]


def test_fetch_qualitative_evidence_extracts_rd_and_intangibles(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(qualitative, "app_writable_root", lambda: tmp_path)

    inc = pd.DataFrame(
        {
            "2022-12-31": [10_000e6, 1_000e6, 6_000e6, 2_500e6],
            "2023-12-31": [12_500e6, 1_300e6, 7_600e6, 3_300e6],
            "2024-12-31": [15_625e6, 1_700e6, 9_800e6, 4_500e6],
        },
        index=["Total Revenue", "Research And Development", "Gross Profit", "EBIT"],
    )
    bs = pd.DataFrame(
        {
            "2024-12-31": [4_000e6, 20_000e6],
        },
        index=["Other Intangible Assets", "Total Assets"],
    )
    cf = pd.DataFrame(
        {
            "2024-12-31": [-900e6, 3_900e6],
        },
        index=["Capital Expenditure", "Free Cash Flow"],
    )

    class FakeTicker:
        def __init__(self, sym):
            self.sym = sym
            self.info = {
                "longName": "Mock Compounder Inc.",
                "sector": "Technology",
                "industry": "Semiconductors",
                "country": "United States",
                "marketCap": 120e9,
                "grossMargins": 0.627,
                "operatingMargins": 0.288,
                "longBusinessSummary": "Designs proprietary chip equipment.",
            }
            self.income_stmt = inc
            self.balance_sheet = bs
            self.cashflow = cf

    calls = {"n": 0}

    def fake_ticker(sym):
        calls["n"] += 1
        return FakeTicker(sym)

    monkeypatch.setattr(qualitative.yf, "Ticker", fake_ticker)

    ev = qualitative.fetch_qualitative_evidence("MOCK.US", use_cache=True)
    assert calls["n"] == 1
    assert ev["source"] == "yahoo_live"
    assert ev["rd_rising"] is True
    assert "Rising" in ev["rd_trend_label"]
    assert ev["revenue_cagr_pct"] == pytest.approx(25.0, abs=0.2)
    assert ev["intangibles_pct_assets"] == pytest.approx(20.0, abs=0.1)
    assert ev["gross_margin_pct"] == pytest.approx(62.7)

    # Cached second read must NOT call yfinance again
    ev_cached = qualitative.fetch_qualitative_evidence("MOCK.US", use_cache=True)
    assert calls["n"] == 1
    assert ev_cached["company_name"] == "Mock Compounder Inc."


def test_evaluate_qualitative_ai_uses_google_search_grounding_and_extracts_citations(monkeypatch):
    captured_bodies: list[dict] = []
    mock_items = {
        c["id"]: {
            "score": 1 if idx < 15 else (0.5 if idx < 22 else 0),
            "reason": f"Grounded assessment for {c['id']}.",
            "source_type": "data" if c["id"] == "c05" else "web",
        }
        for idx, c in enumerate(qualitative.QUALITATIVE_CRITERIA)
    }
    # Intentionally inject an off-grid score to verify snapping
    mock_items["c01"]["score"] = 0.88

    class FakeResp:
        ok = True
        status_code = 200
        text = ""

        def json(self):
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {
                                            "summary": "Silna fosa technologiczna i monopol EUV.",
                                            "items": mock_items,
                                        }
                                    )
                                }
                            ]
                        },
                        "groundingMetadata": {
                            "groundingChunks": [
                                {
                                    "web": {
                                        "title": "ASML Investor Relations",
                                        "uri": "https://www.asml.com/en/investors",
                                    }
                                },
                                {
                                    "web": {
                                        "title": "Reuters EUV Report",
                                        "uri": "https://www.reuters.com/technology/asml",
                                    }
                                },
                            ]
                        },
                    }
                ]
            }

    def fake_post(url, headers=None, json=None, timeout=None):
        captured_bodies.append(json)
        return FakeResp()

    monkeypatch.setattr(qualitative.requests, "post", fake_post)

    result = qualitative.evaluate_qualitative_ai(
        "ASML.NL",
        evidence={"symbol": "ASML.NL", "company_name": "ASML Holding", "rd_trend_label": "Rising"},
        language="pl",
        use_web_search=True,
        api_key="AQ.test-secret-key",
        model="gemini-4-hydrogen",
        retry_delays=(),
    )

    assert len(captured_bodies) == 1
    assert captured_bodies[0].get("tools") == [{"google_search": {}}]
    assert result["web_grounded"] is True
    assert result["items"]["c01"]["score"] == 1.0  # snapped from 0.88
    assert result["totals"]["total"] == pytest.approx(18.5)
    assert len(result["sources"]) == 2
    assert result["sources"][0]["url"] == "https://www.asml.com/en/investors"


def test_evaluate_qualitative_ai_falls_back_cleanly_if_search_tool_rejected(monkeypatch):
    calls: list[dict] = []
    mock_items = {
        c["id"]: {"score": 0.5, "reason": "Model assessment.", "source_type": "ai"}
        for c in qualitative.QUALITATIVE_CRITERIA
    }

    class FakeErr400:
        ok = False
        status_code = 400
        text = "google_search tool is not supported on this endpoint"

        def json(self):
            return {"error": {"message": self.text}}

    class FakeOk:
        ok = True
        status_code = 200
        text = ""

        def json(self):
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [
                                {
                                    "text": json.dumps(
                                        {"summary": "Fallback ok.", "items": mock_items}
                                    )
                                }
                            ]
                        }
                    }
                ]
            }

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append(json)
        return FakeErr400() if len(calls) == 1 else FakeOk()

    monkeypatch.setattr(qualitative.requests, "post", fake_post)

    res = qualitative.evaluate_qualitative_ai(
        "KO.US",
        evidence={"symbol": "KO.US"},
        use_web_search=True,
        api_key="AQ.test-key",
        model="gemini-4-hydrogen",
        retry_delays=(),
    )
    assert len(calls) == 2
    assert "tools" in calls[0]
    assert "tools" not in calls[1]
    assert res["web_grounded"] is False
    assert res["totals"]["total"] == pytest.approx(12.5)


def test_gemma_auto_skips_google_search_tool_and_errors_redact_key(monkeypatch):
    seen_bodies: list[dict] = []
    mock_items = {
        c["id"]: {"score": 1, "reason": "Strong.", "source_type": "ai"}
        for c in qualitative.QUALITATIVE_CRITERIA
    }

    class FakeOk:
        ok = True
        status_code = 200
        text = ""

        def json(self):
            return {
                "candidates": [
                    {
                        "content": {
                            "parts": [{"text": json.dumps({"summary": "Ok", "items": mock_items})}]
                        }
                    }
                ]
            }

    monkeypatch.setattr(
        qualitative.requests,
        "post",
        lambda url, headers=None, json=None, timeout=None: (seen_bodies.append(json), FakeOk())[1],
    )
    res = qualitative.evaluate_qualitative_ai(
        "MSFT.US",
        evidence={"symbol": "MSFT.US"},
        use_web_search=True,
        api_key="AQ.secret-abc",
        model="gemma-4-31b-it",
        retry_delays=(),
    )
    assert "tools" not in seen_bodies[0]
    assert res["web_grounded"] is False

    # Verify secret key redaction on failure
    class FakeFail:
        ok = False
        status_code = 403
        text = "Invalid API key AQ.secret-abc"

        def json(self):
            return {"error": {"message": self.text}}

    monkeypatch.setattr(qualitative.requests, "post", lambda *a, **kw: FakeFail())
    with pytest.raises(RuntimeError) as exc_info:
        qualitative.evaluate_qualitative_ai(
            "MSFT.US",
            api_key="AQ.secret-abc",
            model="gemini-4-hydrogen",
            retry_delays=(),
        )
    assert "AQ.secret-abc" not in str(exc_info.value)


def test_evaluate_qualitative_dual_ai_compares_neon_and_opus_and_surfaces_disagreements(
    monkeypatch,
):
    seen_models: list[str] = []

    def fake_run_agy_prompt(prompt, *, model=None, json_schema=None, **kwargs):
        seen_models.append(str(model))
        items = {}
        for c in qualitative.QUALITATIVE_CRITERIA:
            score = 1.0
            if model == "claude-opus-5-5-high" and c["id"] == "c05":
                score = 0.5
            elif model == "claude-opus-5-5-high" and c["id"] == "e02":
                score = 0.0
            items[c["id"]] = {
                "score": score,
                "reason": f"{model} analysis for {c['id']}.",
                "source_type": "web",
            }
        payload = {
            "summary": f"Summary by {model}.",
            "sources": [{"title": f"Report ({model})", "url": f"https://example.com/{model}"}],
            "items": items,
        }
        return {
            "text": json.dumps(payload),
            "structured_output": payload,
            "model": model,
            "sources": payload["sources"],
            "usage": {},
            "web_used": True,
        }

    monkeypatch.setattr(qualitative, "resolve_provider", lambda provider=None: "agy")
    monkeypatch.setattr(qualitative, "run_agy_prompt", fake_run_agy_prompt)
    res = qualitative.evaluate_qualitative_dual_ai(
        "MU.US",
        evidence={"symbol": "MU.US", "company_name": "Micron Technology"},
        language="pl",
    )

    assert set(seen_models) == {"gemini-4-neon-xhigh", "claude-opus-5-5-high"}
    assert len(res["dual_models"]) == 2
    assert res["dual_models"][0]["total"] == pytest.approx(25.0)
    assert res["dual_models"][1]["total"] == pytest.approx(23.5)
    assert res["web_grounded"] is True
    dis_ids = [d["id"] for d in res["disagreements"]]
    assert dis_ids == ["c05", "e02"]
    assert res["disagreements"][0]["neon_score"] == 1.0
    assert res["disagreements"][0]["opus_score"] == 0.5
    assert res["disagreements"][1]["neon_score"] == 1.0
    assert res["disagreements"][1]["opus_score"] == 0.0
    assert res["disagreements"][1]["resolved_score"] == 0.5
    assert res["totals"]["total"] == pytest.approx(24.5)
    assert res["saved_at"].endswith(("CET", "CEST"))


def test_dual_ai_retries_single_failed_model_and_recovers_both(monkeypatch):
    neon_attempts = {"n": 0}

    def fake_run_agy_prompt(prompt, *, model=None, json_schema=None, **kwargs):
        if model == "gemini-4-neon-xhigh":
            neon_attempts["n"] += 1
            if neon_attempts["n"] == 1:
                raise RuntimeError(
                    "Antigravity CLI returned an empty response for 'gemini-4-neon-xhigh'."
                )
        items = {
            c["id"]: {"score": 1.0, "reason": f"Ok by {model}", "source_type": "web"}
            for c in qualitative.QUALITATIVE_CRITERIA
        }
        payload = {"summary": f"Summary {model}", "sources": [], "items": items}
        return {
            "text": json.dumps(payload),
            "structured_output": payload,
            "model": model,
            "sources": [],
            "usage": {},
            "web_used": True,
        }

    monkeypatch.setattr(qualitative, "resolve_provider", lambda provider=None: "agy")
    monkeypatch.setattr(qualitative, "run_agy_prompt", fake_run_agy_prompt)
    res = qualitative.evaluate_qualitative_dual_ai(
        "MU.US",
        evidence={"symbol": "MU.US", "company_name": "Micron Technology"},
        language="pl",
    )
    assert neon_attempts["n"] == 2
    assert len(res["dual_models"]) == 2
    assert not res.get("warnings")
    assert res["totals"]["total"] == pytest.approx(25.0)


def test_playwright_soft_analysis_tab_scoring_bilingual_and_radar(tmp_path: Path):
    playwright_mod = pytest.importorskip("playwright.sync_api")
    market = MarketData.from_examples(EXAMPLES)
    report_path = generate_report(EXAMPLES, tmp_path, market_data=market, refresh_latest=False)
    report_pl_path = generate_report(
        EXAMPLES, tmp_path / "pl", market_data=market, refresh_latest=False, language="pl"
    )

    with playwright_mod.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=True)
        except Exception as exc:
            if "Executable doesn't exist" in str(exc):
                pytest.skip("Playwright Chromium browser binary is not installed")
            raise
        page = browser.new_page(viewport={"width": 1600, "height": 960})
        errors: list[str] = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(report_path.resolve().as_uri())

        # Preserve exact 5 Plotly chart invariant
        assert page.locator(".js-plotly-plot").count() == 5

        # Open unified Stock Analysis from persistent sidebar -> verify 2 split tiles & search dropdown
        ca_tab = page.locator('.nav-cloud[data-target="analysis"]')
        ca_tab.click()
        page.wait_for_timeout(320)
        assert page.locator("#analysis").is_visible()
        assert "DCF" in ca_tab.inner_text()

        # Two split tiles sit side-by-side inside Company Analysis before choosing a module
        t_qual = page.locator("#ca-tile-qual")
        t_dcf = page.locator("#ca-tile-dcf")
        assert t_qual.is_visible() and t_dcf.is_visible()
        assert page.locator("#qual").is_hidden() and page.locator("#dcf").is_hidden()
        bq = t_qual.bounding_box()
        bd = t_dcf.bounding_box()
        assert bq and bd and abs(bq["y"] - bd["y"]) < 5.0 and bd["x"] > bq["x"]

        # Live autocomplete search dropdown works in Company Analysis header
        page.fill("#ca-search-input", "Micron")
        page.wait_for_timeout(120)
        assert page.locator("#ca-search-dropdown").is_visible()
        assert "Micron" in page.locator("#ca-search-dropdown").inner_text()
        page.keyboard.press("Escape")
        page.fill("#ca-search-input", "")

        # Enter Soft Analysis split tile
        t_qual.click()
        page.wait_for_timeout(200)
        assert page.locator("#qual").is_visible()

        # Removed controls must not exist; unified company logo chips & banner must render
        assert page.locator("#qual-lang-select").count() == 0
        assert page.locator("#qual-web-toggle").count() == 0
        assert page.locator("#qual-load-btn").count() == 0
        assert page.locator("#ca-company-strip .co-chip").count() >= 2
        assert page.locator("#ca-company-banner .co-active-name").is_visible()

        # Verify 3 side-by-side columns with bottom column sum footers
        assert page.locator(".qual-crit-row").count() == 25
        assert page.locator("#qual-radar-svg polygon").count() >= 4
        assert page.locator("#qual-evidence-strip .qual-ev-chip").count() >= 4
        col_tops = page.evaluate(
            """() => ['company', 'product', 'environment'].map(p => {
                const el = document.querySelector(`[data-qual-col="${p}"]`);
                return el ? Math.round(el.getBoundingClientRect().top) : -1;
            })"""
        )
        assert col_tops[0] > 0 and col_tops[0] == col_tops[1] == col_tops[2]
        assert page.locator('[data-qual-sum="company"]').is_visible()
        assert page.locator('[data-qual-sum="product"]').is_visible()
        assert page.locator('[data-qual-sum="environment"]').is_visible()

        # Verify Results-First progressive disclosure: rationales hidden by default until clicking "Show rationale"
        assert page.locator("#qual-rationale-toggle").is_visible()
        assert page.locator("#qual-summary-box").is_hidden()
        assert page.locator(".qual-crit-meta").first.is_hidden()
        page.locator("#qual-rationale-toggle").click()
        page.wait_for_timeout(120)
        assert page.locator("#qual-summary-box").is_visible()
        assert page.locator(".qual-crit-meta").first.is_visible()
        page.locator("#qual-rationale-toggle").click()
        page.wait_for_timeout(120)
        assert page.locator("#qual-summary-box").is_hidden()

        # Demo KO.US has dual-model Neon vs Opus comparison + disagreements panel + saved date inside #qual only
        ko_chip = page.locator('#ca-company-strip .co-chip[data-ca-sym="KO.US"]')
        if ko_chip.count():
            ko_chip.click()
            page.wait_for_timeout(150)
            assert page.locator("#qual-disagreements-box").is_visible()
            assert page.locator(".qual-disagree-card").count() == 3
            assert "Gemini 4 Neon Extra High" in page.locator("#qual-score-card").inner_text()
            assert "Claude Opus 5.5 High" in page.locator("#qual-score-card").inner_text()
            assert page.locator("#ca-company-banner .qual-date-pill").count() == 0
            assert page.locator("#qual-saved-date-pill").is_visible()
            assert "2026-11-06" in page.locator("#qual-saved-date-pill").inner_text()

        # Unified Saved & Monitor dashboard shows separate Delete buttons for Soft Analysis vs DCF
        assert int(page.locator("#ca-monitor-count").inner_text().strip()) >= 2
        page.locator("#ca-monitor-btn").click()
        page.wait_for_timeout(150)
        assert page.locator("#ca-monitor-view").is_visible()
        assert page.locator("#ca-monitor-view .ca-mon-card").count() >= 2
        assert "2026-11-06" in page.locator("#ca-monitor-view").inner_text()
        assert page.locator("[data-mon-del-qual]").count() >= 2
        assert page.locator("[data-mon-del-dcf]").count() >= 2

        # Delete ONLY Soft Analysis for first card -> DCF remains intact, and Soft Analysis shows clean Empty State
        first_sym = page.locator("[data-mon-del-qual]").first.get_attribute("data-mon-del-qual")
        assert first_sym
        page.locator(f'[data-mon-del-qual="{first_sym}"]').click()
        page.wait_for_timeout(150)
        assert page.locator(f'[data-mon-del-qual="{first_sym}"]').count() == 0
        assert page.locator(f'[data-mon-del-dcf="{first_sym}"]').count() == 1
        page.locator(f'[data-mon-open-qual="{first_sym}"]').click()
        page.wait_for_timeout(150)
        assert page.locator("#qual-empty-state").is_visible()
        assert page.locator("#qual-content-body").is_hidden()
        assert page.locator("#qual-total-score").count() == 0
        # Manual scoring opt-in reveals 25 criteria cleanly
        page.locator("#qual-empty-manual").click()
        page.wait_for_timeout(150)
        assert page.locator("#qual-content-body").is_visible()
        assert page.locator(".qual-crit-row").count() == 25

        # Live manual score override updates total score & column sum immediately
        before_score = float(page.locator("#qual-total-score").inner_text().split()[0])
        c01_zero = page.locator('[data-qual-col="company"] [data-q-id="c01"][data-q-val="0"]')
        c01_one = page.locator('[data-qual-col="company"] [data-q-id="c01"][data-q-val="1"]')
        if "active" in (c01_one.get_attribute("class") or ""):
            c01_zero.click()
            after_score = float(page.locator("#qual-total-score").inner_text().split()[0])
            assert after_score == pytest.approx(before_score - 1.0, abs=0.05)
        else:
            c01_one.click()
            after_score = float(page.locator("#qual-total-score").inner_text().split()[0])
            assert after_score > before_score

        # Polish report uses Polish wording everywhere — including KPI metric explanation popovers & worked guide!
        page.goto(report_pl_path.resolve().as_uri())
        page.locator('.nav-cloud[data-target="overview"]').click()
        page.wait_for_timeout(350)
        page.locator('#overview .metric-info-btn[data-metric-key="nav"]').first.click()
        page.wait_for_timeout(150)
        pop_text = page.locator("#metric-popover").inner_text()
        assert "Wartość aktywów netto portfela (NAV)" in pop_text
        assert "Gotówka powiększona" in pop_text
        assert "Dowiedz się więcej" in pop_text
        assert "What it means" not in pop_text
        page.locator("#metric-popover-learn").click()
        page.wait_for_timeout(150)
        guide_text = page.locator("#indicator-guide").inner_text()
        assert "Wartość aktywów netto portfela (NAV)" in guide_text
        assert "Co mierzy" in guide_text
        assert "Ten portfel" in guide_text
        assert "Gotówka + otwarte pozycje" in guide_text
        assert "Cash + open holdings" not in guide_text
        assert "What it measures" not in guide_text
        page.locator("#guide-back").click()
        page.wait_for_timeout(120)
        page.locator('.nav-cloud[data-target="analysis"]').click()
        page.wait_for_timeout(300)
        page.locator("#ca-tile-qual").click()
        page.wait_for_timeout(200)
        assert page.locator("#qual-lang-select").count() == 0
        assert "Pokaż uzasadnienie" in page.locator("#qual-rationale-toggle").inner_text()
        crit_text = page.locator("#qual-criteria-wrap").inner_text()
        assert "Spółka wydaje coraz więcej na R&D" in crit_text
        assert "Spółka działa w warunkach bliskich monopolu" in crit_text
        assert "Jej produktu nie można łatwo zastąpić" in crit_text

        assert not errors, f"Soft Analysis tab JS errors: {errors}"
        browser.close()
