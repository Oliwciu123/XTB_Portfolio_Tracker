"""Tests for Intrinsic Value (Operating FCFF & Financial Equity), WACC/CAPM, Monte Carlo, Dual-AI & Playwright UI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from stock_portfolio_tracker import ai_advisor, dcf
from stock_portfolio_tracker.market_data import MarketData
from stock_portfolio_tracker.report import generate_report

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_wacc_uses_market_weights_and_marginal_tax_shield():
    inp = dcf.DcfInputs(
        symbol="TEST.US",
        current_price=100.0,
        diluted_shares_m=8.0,  # Market cap E = 800M
        total_debt_m=200.0,  # Debt D = 200M -> wE = 80%, wD = 20%
        rf_pct=4.0,
        beta=1.2,
        erp_pct=4.5,
        crp_pct=0.5,  # Ke = 4.0 + 1.2 * (4.5 + 0.5) = 10.0%
        pretax_cost_of_debt_pct=6.0,
        effective_tax_rate_pct=10.0,  # Must NOT be used in WACC debt shield
        marginal_tax_rate_pct=25.0,  # Kd_after = 6.0 * (1 - 0.25) = 4.5%
    )
    w = dcf.compute_wacc(inp)
    assert w["ke_pct"] == pytest.approx(10.0, abs=1e-3)
    assert w["kd_aftertax_pct"] == pytest.approx(4.5, abs=1e-3)
    assert w["equity_weight_pct"] == pytest.approx(80.0, abs=1e-2)
    assert w["debt_weight_pct"] == pytest.approx(20.0, abs=1e-2)
    # WACC = 0.8 * 10.0% + 0.2 * 4.5% = 8.9%
    assert w["wacc_pct"] == pytest.approx(8.9, abs=1e-3)


def test_tax_convergence_nol_carryforward_and_value_driver_terminal_value():
    inp = dcf.DcfInputs(
        symbol="GROW.US",
        current_price=50.0,
        diluted_shares_m=10.0,
        revenue_ttm_m=1000.0,
        cash_m=100.0,
        total_debt_m=50.0,
        y1_rev_growth_pct=10.0,
        y2_rev_growth_pct=10.0,
        y1_ebit_margin_pct=-5.0,  # Year 1 operating loss -> creates NOL
        y2_ebit_margin_pct=10.0,  # Year 2 partially shielded by NOL
        horizon_years=5,
        y3_rev_growth_pct=8.0,
        target_ebit_margin_pct=20.0,
        sales_to_capital=2.0,
        terminal_growth_pct=3.0,
        terminal_roic_pct=15.0,  # Reinvestment rate = 3% / 15% = 20%
        effective_tax_rate_pct=15.0,
        marginal_tax_rate_pct=25.0,
        mid_year_convention=False,
    )
    res = dcf.compute_dcf_valuation(inp, wacc_override_pct=10.0)
    rows = res["projections"]
    assert len(rows) == 5
    # Year 1 has negative EBIT -> 0% tax
    assert rows[0]["ebit_m"] < 0
    assert rows[0]["tax_rate_pct"] == 0.0
    # Year 2 NOL partially offsets taxable EBIT, so applied tax < 15%
    assert 0.0 < rows[1]["tax_rate_pct"] < 15.0
    # Year 5 reaches statutory marginal tax rate (25%)
    assert rows[-1]["tax_rate_pct"] == pytest.approx(25.0, abs=0.05)

    # Terminal Year Value-Driver check: reinvestment = g / ROIC = 3 / 15 = 20%
    assert res["terminal_reinvestment_rate_pct"] == pytest.approx(20.0, abs=1e-2)
    term = res["terminal_year"]
    assert term["fcff_m"] == pytest.approx(term["nopat_m"] * 0.80, rel=1e-3)
    expected_tv = term["fcff_m"] / (0.10 - 0.03)
    assert res["terminal_value_m"] == pytest.approx(expected_tv, rel=1e-3)

    # Mid-year convention scales PV of explicit cash flows by exactly (1 + WACC)^0.5
    inp_mid = dcf.DcfInputs(**{**inp.__dict__, "mid_year_convention": True})
    res_mid = dcf.compute_dcf_valuation(inp_mid, wacc_override_pct=10.0)
    assert res_mid["pv_explicit_m"] == pytest.approx(res["pv_explicit_m"] * (1.10**0.5), rel=1e-3)

    # Comparative statics: higher terminal ROIC increases value; higher WACC decreases value
    inp_high_roic = dcf.DcfInputs(**{**inp.__dict__, "terminal_roic_pct": 25.0})
    assert (
        dcf.compute_dcf_valuation(inp_high_roic, wacc_override_pct=10.0)[
            "intrinsic_value_per_share"
        ]
        > res["intrinsic_value_per_share"]
    )
    assert (
        dcf.compute_dcf_valuation(inp, wacc_override_pct=12.0)["intrinsic_value_per_share"]
        < res["intrinsic_value_per_share"]
    )


def test_monte_carlo_reproducible_ordered_percentiles_and_sensitivity_grid():
    inp = dcf.DcfInputs(
        symbol="DEMO.US",
        current_price=120.0,
        diluted_shares_m=50.0,
        revenue_ttm_m=4000.0,
        cash_m=500.0,
        total_debt_m=300.0,
        y1_rev_growth_pct=12.0,
        y2_rev_growth_pct=10.0,
        y3_rev_growth_pct=9.0,
        y1_ebit_margin_pct=22.0,
        y2_ebit_margin_pct=22.5,
        target_ebit_margin_pct=24.0,
        horizon_years=7,
    )
    mc1 = dcf.run_dcf_monte_carlo(inp, n_trials=2000, seed=77)
    mc2 = dcf.run_dcf_monte_carlo(inp, n_trials=2000, seed=77)
    assert mc1 == mc2
    assert (
        mc1["p5"]
        <= mc1["p10"]
        <= mc1["p25"]
        <= mc1["p50"]
        <= mc1["p75"]
        <= mc1["p90"]
        <= mc1["p95"]
    )
    assert 0.0 <= mc1["prob_undervalued_pct"] <= 100.0

    grid = dcf.compute_sensitivity_grid(inp)
    assert len(grid["wacc_values"]) == 5
    assert len(grid["g_values"]) == 5
    # Higher WACC row must yield lower intrinsic value than lower WACC row at center g
    assert grid["matrix"][4][2]["iv"] < grid["matrix"][0][2]["iv"]


def test_synthetic_credit_rating_spreads():
    assert dcf.synthetic_credit_spread(500.0, 20.0) == ("AAA", 0.59)
    assert dcf.synthetic_credit_spread(100.0, 25.0) == ("A-", 1.21)
    assert dcf.synthetic_credit_spread(50.0, 100.0) == ("CC/D", 11.78)
    assert dcf.synthetic_credit_spread(100.0, None) == ("AAA", 0.59)


def test_generate_dcf_ai_scenarios_mocked_clamps_terminal_growth(monkeypatch):
    mock_payload = {
        "recommended_horizon_years": 10,
        "horizon_rationale": "Wysoka dynamika wzrostu uzasadnia 10-letnią fazę wygaszania.",
        "methodology_notes": "Podatek zbiega do stawki krańcowej 25%.",
        "scenarios": {
            "bear": {
                "label": "Pesymistyczny",
                "y3_rev_growth_pct": 6.0,
                "target_ebit_margin_pct": 22.0,
                "sales_to_capital": 1.8,
                "terminal_growth_pct": 2.0,
                "terminal_roic_pct": 10.0,
                "thesis": "Spowolnienie popytu.",
                "key_drivers": ["Presja cenowa", "Wyższy CapEx"],
            },
            "base": {
                "label": "Bazowy",
                "y3_rev_growth_pct": 11.0,
                "target_ebit_margin_pct": 27.0,
                "sales_to_capital": 2.3,
                "terminal_growth_pct": 3.0,
                "terminal_roic_pct": 13.0,
                "thesis": "Stabilne wygaszanie.",
                "key_drivers": ["Skalowanie usług", "Dyscyplina kosztów"],
            },
            "bull": {
                "label": "Optymistyczny",
                "y3_rev_growth_pct": 16.0,
                "target_ebit_margin_pct": 32.0,
                "sales_to_capital": 2.9,
                "terminal_growth_pct": 7.5,  # Deliberately > Rf (4.25%) to test hard clamp!
                "terminal_roic_pct": 17.0,
                "thesis": "Trwała przewaga ekosystemu.",
                "key_drivers": ["Nowe rynki", "Wysoka marżowość"],
            },
        },
    }

    class FakeResp:
        ok = True
        status_code = 200
        text = ""

        def json(self):
            return {"candidates": [{"content": {"parts": [{"text": json.dumps(mock_payload)}]}}]}

    monkeypatch.setattr(ai_advisor.requests, "post", lambda *a, **kw: FakeResp())
    out = dcf.generate_dcf_ai_scenarios(
        {"symbol": "NVDA.US", "rf_pct": 4.25, "y1_rev_growth_pct": 25.0, "y2_rev_growth_pct": 18.0},
        language="pl",
        api_key="AQ.mock-key",
        model="gemini-4-hydrogen",
        retry_delays=(),
    )
    assert out["model"] == "gemini-4-hydrogen"
    assert out["recommended_horizon_years"] == 10
    assert out["scenarios"]["bull"]["terminal_growth_pct"] == pytest.approx(4.25)
    assert (
        out["scenarios"]["bear"]["y3_rev_growth_pct"]
        < out["scenarios"]["bull"]["y3_rev_growth_pct"]
    )
    assert out["saved_at"].endswith(("CET", "CEST"))


def test_dcf_saved_analysis_archive_roundtrip_and_delete(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(dcf, "app_writable_root", lambda: tmp_path)
    saved = dcf.save_dcf_analysis(
        "MU.US",
        {
            "model": "Gemini 4 Neon Extra High + Claude Opus 5.5 High",
            "models": [
                {
                    "id": "gemini-4-neon-xhigh",
                    "label": "Gemini 4 Neon Extra High",
                    "wacc_pct": 9.5,
                    "scenarios": {
                        "neutral": {"horizon_years": 6, "valuation": {"intrinsic_value": 142.5}},
                    },
                },
                {
                    "id": "claude-opus-5-5-high",
                    "label": "Claude Opus 5.5 High",
                    "wacc_pct": 9.9,
                    "scenarios": {
                        "neutral": {"horizon_years": 8, "valuation": {"intrinsic_value": 135.2}},
                    },
                },
            ],
            "today_discrepancies": [
                {"field": "ebit_ttm_m", "neon_val": 4200.0, "opus_val": 3850.0}
            ],
        },
        company_name="Micron Technology",
        domain="micron.com",
    )
    assert saved["symbol"] == "MU.US"
    assert saved["saved_at"].endswith(("CET", "CEST"))
    arch = dcf.list_saved_dcf_archive()
    assert len(arch) == 1
    assert arch[0]["company_name"] == "Micron Technology"
    assert len(arch[0]["models"]) == 2
    after = dcf.delete_dcf_analysis("MU.US", saved["entry_id"])
    assert after == []


def test_generate_dcf_dual_ai_compares_two_models_computes_sensitivity_and_surfaces_today_discrepancies(
    monkeypatch,
):
    def fake_run_agy(prompt: str, *, model: str, json_schema=None, timeout: int = 360, **kwargs):
        is_neon = "neon" in model
        return {
            "model": model,
            "text": "",
            "structured_output": {
                "today_data": {
                    "current_price": 100.0,
                    "market_cap_m": 10000.0,
                    "total_debt_m": 2000.0,
                    "cash_m": 1500.0,
                    "ebit_ttm_m": 1200.0 if is_neon else 1020.0,  # Intentional >6% discrepancy
                    "effective_tax_rate_pct": 19.0,
                    "beta": 1.10 if is_neon else 1.28,  # Intentional >0.12 discrepancy
                    "rf_pct": 4.25,
                    "erp_pct": 4.23,
                    "credit_rating": "A",
                    "credit_spread_pct": 1.07,
                    "reinvestment_rate_pct": 25.0,
                    "data_notes": "Non-GAAP EBIT" if is_neon else "GAAP EBIT + 3Y Beta",
                },
                "sources": [{"title": "Official Form 10-K", "url": "https://sec.gov/example"}],
                "scenarios": {
                    "bear": {
                        "label": "Bearish",
                        "horizon_years": 4 if is_neon else 5,
                        "y1_ebit_growth_pct": 3.0,
                        "y2_ebit_growth_pct": 3.0,
                        "y3_to_n_ebit_growth_pct": 2.5,
                        "reinvestment_rate_pct": 32.0,
                        "terminal_growth_pct": 2.0,
                        "horizon_rationale": "Short downturn fade.",
                        "assumptions_rationale": "Margin compression.",
                        "key_drivers": ["Pricing pressure"],
                    },
                    "neutral": {
                        "label": "Neutral",
                        "horizon_years": 6 if is_neon else 8,
                        "y1_ebit_growth_pct": 9.0,
                        "y2_ebit_growth_pct": 8.0,
                        "y3_to_n_ebit_growth_pct": 6.0,
                        "reinvestment_rate_pct": 25.0,
                        "terminal_growth_pct": 2.6,
                        "horizon_rationale": "Historical peer cycle length.",
                        "assumptions_rationale": "Steady compounding.",
                        "key_drivers": ["Recurring base"],
                    },
                    "bull": {
                        "label": "Bullish",
                        "horizon_years": 11 if is_neon else 12,
                        "y1_ebit_growth_pct": 15.0,
                        "y2_ebit_growth_pct": 13.0,
                        "y3_to_n_ebit_growth_pct": 10.0,
                        "reinvestment_rate_pct": 22.0,
                        "terminal_growth_pct": 7.0,  # Exceeds Rf -> must be clamped to 4.25
                        "horizon_rationale": "Long moat durability.",
                        "assumptions_rationale": "Mix shift & leverage.",
                        "key_drivers": ["Scale moat"],
                    },
                },
            },
            "sources": [{"title": "Investor Relations", "url": "https://example.com/ir"}],
        }

    monkeypatch.setattr(dcf, "run_agy_prompt", fake_run_agy)
    res = dcf.generate_dcf_dual_ai(
        {
            "symbol": "TEST.US",
            "company_name": "Test Corp",
            "current_price": 100.0,
            "market_cap_m": 10000.0,
            "total_debt_m": 2000.0,
            "cash_m": 1500.0,
            "ebit_ttm_m": 1100.0,
            "rf_pct": 4.25,
            "erp_pct": 4.23,
            "beta": 1.12,
        },
        language="pl",
        provider="agy",
    )
    assert len(res["models"]) == 2
    neon_m, opus_m = res["models"]
    assert neon_m["id"] == "gemini-4-neon-xhigh"
    assert opus_m["id"] == "claude-opus-5-5-high"

    # Free-choice non-rigid Terminal Years preserved per model & per scenario
    assert [neon_m["scenarios"][k]["horizon_years"] for k in ("bear", "neutral", "bull")] == [
        4,
        6,
        11,
    ]
    assert [opus_m["scenarios"][k]["horizon_years"] for k in ("bear", "neutral", "bull")] == [
        5,
        8,
        12,
    ]
    # Hard clamp terminal_growth <= Rf
    assert neon_m["scenarios"]["bull"]["terminal_growth_pct"] == pytest.approx(4.25)
    # Deterministic Bear < Neutral < Bull intrinsic values per model
    for m in (neon_m, opus_m):
        iv_b = m["scenarios"]["bear"]["valuation"]["intrinsic_value"]
        iv_n = m["scenarios"]["neutral"]["valuation"]["intrinsic_value"]
        iv_u = m["scenarios"]["bull"]["valuation"]["intrinsic_value"]
        assert iv_b < iv_n < iv_u
        # 3x3 sensitivity matrix computed deterministically (higher WACC row -> lower IV)
        sens = m["sensitivity"]
        assert len(sens["wacc_values"]) == 3
        assert len(sens["g_values"]) == 3
        assert sens["matrix"][2][1]["iv"] < sens["matrix"][0][1]["iv"]

    # Today's Data discrepancies surfaced for human review
    diff_fields = {d["field"] for d in res["today_discrepancies"]}
    assert "ebit_ttm_m" in diff_fields
    assert "beta" in diff_fields
    assert "market_cap_m" not in diff_fields
    assert res["saved_at"].endswith(("CET", "CEST"))


def test_palantir_style_growth_tax_convergence_raises_tax_to_marginal_and_lowers_iv():
    stage = dcf.classify_company_lifecycle(
        ebit_margin_pct=16.0,
        y1_rev_growth_pct=28.0,
        y2_rev_growth_pct=24.0,
        eff_tax_pct=1.37,
        marginal_tax_pct=25.0,
        nol_m=0.0,
    )
    assert stage == "growth"

    today_pltr = {
        "lifecycle_stage": "growth",
        "current_price": 65.0,
        "market_cap_m": 145000.0,
        "total_debt_m": 250.0,
        "cash_m": 4500.0,
        "revenue_ttm_m": 2900.0,
        "ebit_margin_ttm_pct": 16.0,
        "effective_tax_rate_pct": 1.37,
        "marginal_tax_rate_pct": 25.0,
        "nol_carryforward_m": 0.0,
        "beta": 1.65,
        "rf_pct": 4.25,
        "erp_pct": 4.23,
        "credit_spread_pct": 0.92,
        "sales_to_capital": 3.0,
    }
    scenario_pltr = {
        "lifecycle_stage": "growth",
        "horizon_years": 9,
        "y1_rev_growth_pct": 28.0,
        "y2_rev_growth_pct": 24.0,
        "y3_rev_growth_pct": 20.0,
        "target_ebit_margin_pct": 34.0,
        "sales_to_capital": 3.0,
        "terminal_growth_pct": 3.0,
        "terminal_roic_pct": 15.0,
        "fade_beta": True,
        "terminal_beta": 1.10,
    }

    res = dcf.compute_simple_dcf_model(today_pltr, scenario_pltr)
    sched = res["schedule"]
    assert len(sched) == 9
    # Year 1 holds the observed 1.37% effective tax rate; final explicit year & terminal year strictly hit 25.0%
    assert sched[0]["tax_rate_pct"] == pytest.approx(1.4, abs=0.1)
    assert sched[-1]["tax_rate_pct"] == pytest.approx(25.0, abs=0.1)
    assert res["terminal_row"]["tax_rate_pct"] == pytest.approx(25.0, abs=0.05)
    assert res["terminal_tax_rate_pct"] == pytest.approx(25.0, abs=0.05)
    # After-tax cost of debt uses statutory marginal tax (25%), NOT temporary 1.37% effective tax
    expected_kd_after = (4.25 + 0.92) * (1.0 - 0.25)
    assert res["kd_aftertax_pct"] == pytest.approx(expected_kd_after, abs=0.02)
    # Beta/WACC maturation lowers WACC from start toward mature terminal level
    assert res["wacc_terminal_pct"] < res["wacc_pct"]
    # Converging tax to 25% must yield strictly lower intrinsic value than naively holding 1.37% forever
    naive_flat = dcf.compute_simple_dcf_model(
        {**today_pltr, "marginal_tax_rate_pct": 5.0},
        scenario_pltr,
    )
    assert res["intrinsic_value"] < naive_flat["intrinsic_value"]


def test_pre_profit_startup_negative_ebit_accumulates_and_uses_nol_shield():
    stage = dcf.classify_company_lifecycle(
        ebit_margin_pct=-15.0,
        y1_rev_growth_pct=45.0,
        y2_rev_growth_pct=35.0,
        eff_tax_pct=0.0,
        marginal_tax_pct=25.0,
        nol_m=50.0,
    )
    assert stage == "startup"

    res = dcf.compute_simple_dcf_model(
        {
            "lifecycle_stage": "startup",
            "current_price": 20.0,
            "market_cap_m": 2000.0,
            "total_debt_m": 100.0,
            "cash_m": 300.0,
            "revenue_ttm_m": 400.0,
            "ebit_margin_ttm_pct": -15.0,
            "effective_tax_rate_pct": 0.0,
            "marginal_tax_rate_pct": 25.0,
            "nol_carryforward_m": 50.0,
            "beta": 1.80,
            "rf_pct": 4.25,
            "erp_pct": 4.23,
            "credit_spread_pct": 3.14,
            "sales_to_capital": 2.4,
        },
        {
            "lifecycle_stage": "startup",
            "horizon_years": 10,
            "y1_rev_growth_pct": 45.0,
            "y2_rev_growth_pct": 35.0,
            "y3_rev_growth_pct": 28.0,
            "target_ebit_margin_pct": 20.0,
            "sales_to_capital": 2.4,
            "terminal_growth_pct": 3.0,
            "terminal_roic_pct": 12.0,
            "fade_beta": True,
            "terminal_beta": 1.10,
        },
    )
    sched = res["schedule"]
    assert res["intrinsic_value"] > 0.0
    # Negative EBIT in Year 1 accumulates NOL and pays 0% tax
    assert sched[0]["ebit_m"] < 0
    assert sched[0]["tax_rate_pct"] == 0.0
    assert sched[0]["nol_end_m"] > 50.0
    # Margin turns positive mid-horizon and converges to 20%, NOL depletes, Terminal hits 25% marginal tax
    assert sched[-1]["ebit_margin_pct"] == pytest.approx(20.0, abs=0.1)
    assert res["terminal_row"]["tax_rate_pct"] == pytest.approx(25.0, abs=0.05)
    assert res["wacc_terminal_pct"] < res["wacc_pct"]


def test_mature_and_decline_lifecycle_classification_and_mechanics():
    assert (
        dcf.classify_company_lifecycle(
            ebit_margin_pct=28.0,
            y1_rev_growth_pct=5.0,
            y2_rev_growth_pct=4.5,
            eff_tax_pct=21.0,
            marginal_tax_pct=25.0,
        )
        == "mature"
    )
    assert (
        dcf.classify_company_lifecycle(
            ebit_margin_pct=12.0,
            y1_rev_growth_pct=-2.0,
            y2_rev_growth_pct=0.5,
            eff_tax_pct=22.0,
            marginal_tax_pct=25.0,
        )
        == "decline"
    )

    mature_res = dcf.compute_simple_dcf_model(
        {
            "lifecycle_stage": "mature",
            "current_price": 60.0,
            "market_cap_m": 60000.0,
            "total_debt_m": 20000.0,
            "cash_m": 8000.0,
            "revenue_ttm_m": 30000.0,
            "ebit_margin_ttm_pct": 28.0,
            "effective_tax_rate_pct": 19.0,
            "marginal_tax_rate_pct": 25.0,
            "beta": 1.25,
            "rf_pct": 4.25,
            "erp_pct": 4.23,
            "credit_spread_pct": 0.92,
        },
        {
            "lifecycle_stage": "mature",
            "horizon_years": 6,
            "y1_rev_growth_pct": 5.0,
            "y2_rev_growth_pct": 4.5,
            "y3_rev_growth_pct": 4.0,
            "target_ebit_margin_pct": 28.5,
            "sales_to_capital": 2.2,
            "terminal_growth_pct": 2.5,
        },
    )
    # Mature defaults to fade_beta=False -> constant WACC
    assert mature_res["wacc_pct"] == pytest.approx(mature_res["wacc_terminal_pct"], abs=1e-4)

    decline_res = dcf.compute_simple_dcf_model(
        {
            "lifecycle_stage": "decline",
            "current_price": 25.0,
            "market_cap_m": 2500.0,
            "total_debt_m": 1200.0,
            "cash_m": 300.0,
            "revenue_ttm_m": 4000.0,
            "ebit_margin_ttm_pct": 12.0,
            "effective_tax_rate_pct": 22.0,
            "marginal_tax_rate_pct": 25.0,
            "beta": 1.15,
            "rf_pct": 4.25,
            "erp_pct": 4.23,
            "credit_spread_pct": 2.21,
        },
        {
            "lifecycle_stage": "decline",
            "horizon_years": 4,
            "y1_rev_growth_pct": -2.0,
            "y2_rev_growth_pct": -1.0,
            "y3_rev_growth_pct": 0.0,
            "target_ebit_margin_pct": 9.0,
            "sales_to_capital": 1.8,
            "terminal_growth_pct": 1.0,
        },
    )
    # Decline stage: shrinking revenue requires 0 reinvestment in Y1, and zero excess terminal ROIC (ROIC = WACC)
    assert decline_res["schedule"][0]["reinv_m"] == 0.0
    expected_term_reinv = (1.0 / decline_res["wacc_terminal_pct"]) * 100.0
    assert decline_res["terminal_reinv_rate_pct"] == pytest.approx(expected_term_reinv, abs=0.2)


def test_wacc_maturation_beta_spread_and_debt_weight_drivers():
    today_base = {
        "lifecycle_stage": "growth",
        "current_price": 50.0,
        "market_cap_m": 20000.0,
        "total_debt_m": 500.0,  # Initial D/(E+D) ~ 2.4%
        "cash_m": 2000.0,
        "revenue_ttm_m": 3000.0,
        "ebit_margin_ttm_pct": 18.0,
        "effective_tax_rate_pct": 8.0,
        "marginal_tax_rate_pct": 25.0,
        "beta": 1.65,
        "rf_pct": 4.25,
        "erp_pct": 4.23,
        "credit_spread_pct": 2.21,  # BB rating today
    }
    base_sc = {
        "lifecycle_stage": "growth",
        "horizon_years": 8,
        "y1_rev_growth_pct": 24.0,
        "y2_rev_growth_pct": 20.0,
        "y3_rev_growth_pct": 16.0,
        "target_ebit_margin_pct": 28.0,
        "sales_to_capital": 2.5,
        "terminal_growth_pct": 2.8,
        "terminal_roic_pct": 14.0,
    }
    flat = dcf.compute_simple_dcf_model(today_base, {**base_sc, "fade_wacc": False})
    beta_only = dcf.compute_simple_dcf_model(
        today_base,
        {
            **base_sc,
            "fade_wacc": True,
            "terminal_beta": 1.05,
            "terminal_spread_pct": 2.21,
            "terminal_debt_weight_pct": flat["debt_weight_pct"],
        },
    )
    beta_and_spread = dcf.compute_simple_dcf_model(
        today_base,
        {
            **base_sc,
            "fade_wacc": True,
            "terminal_beta": 1.05,
            "terminal_spread_pct": 0.92,  # Rating upgrades BB -> A+
            "terminal_debt_weight_pct": flat["debt_weight_pct"],
        },
    )
    full_maturation = dcf.compute_simple_dcf_model(
        today_base,
        {
            **base_sc,
            "fade_wacc": True,
            "terminal_beta": 1.05,
            "terminal_spread_pct": 0.92,
            "terminal_debt_weight_pct": 15.0,  # Mature target D/(E+D) rises to 15%
        },
    )

    # Each driver independently lowers terminal WACC and raises intrinsic value
    assert beta_only["wacc_terminal_pct"] < flat["wacc_terminal_pct"]
    assert beta_and_spread["wacc_terminal_pct"] < beta_only["wacc_terminal_pct"]
    assert full_maturation["wacc_terminal_pct"] < beta_and_spread["wacc_terminal_pct"]
    assert (
        flat["intrinsic_value"]
        < beta_only["intrinsic_value"]
        < beta_and_spread["intrinsic_value"]
        < full_maturation["intrinsic_value"]
    )
    assert full_maturation["ke_terminal_pct"] < full_maturation["ke_pct"]
    assert full_maturation["kd_aftertax_terminal_pct"] < full_maturation["kd_aftertax_pct"]
    assert full_maturation["debt_weight_terminal_pct"] == pytest.approx(15.0, abs=0.1)


def test_dual_dcf_consensus_averages_and_most_likely_verdict():
    models = [
        {
            "id": "gemini-4-neon-xhigh",
            "label": "Gemini 4 Neon Extra High",
            "most_likely_scenario": "neutral",
            "probability_rationale": "Backlog visibility favors base execution.",
            "scenarios": {
                "bear": {"probability_pct": 20.0, "valuation": {"intrinsic_value": 80.0}},
                "neutral": {"probability_pct": 50.0, "valuation": {"intrinsic_value": 120.0}},
                "bull": {"probability_pct": 30.0, "valuation": {"intrinsic_value": 160.0}},
            },
        },
        {
            "id": "claude-opus-5-5-high",
            "label": "Claude Opus 5.5 High",
            "most_likely_scenario": "neutral",
            "probability_rationale": "Normalizing growth and tax support base case.",
            "scenarios": {
                "bear": {"probability_pct": 30.0, "valuation": {"intrinsic_value": 70.0}},
                "neutral": {"probability_pct": 55.0, "valuation": {"intrinsic_value": 110.0}},
                "bull": {"probability_pct": 15.0, "valuation": {"intrinsic_value": 140.0}},
            },
        },
    ]
    cons = dcf.compute_dual_dcf_consensus(models, current_price=100.0)
    assert cons["scenarios"]["bear"]["avg_iv"] == pytest.approx(75.0)
    assert cons["scenarios"]["neutral"]["avg_iv"] == pytest.approx(115.0)
    assert cons["scenarios"]["bull"]["avg_iv"] == pytest.approx(150.0)
    assert cons["scenarios"]["bear"]["avg_probability_pct"] == pytest.approx(25.0)
    assert cons["scenarios"]["neutral"]["avg_probability_pct"] == pytest.approx(52.5)
    assert cons["scenarios"]["bull"]["avg_probability_pct"] == pytest.approx(22.5)
    assert cons["most_likely_scenario"] == "neutral"
    assert cons["models_agree_on_most_likely"] is True
    # Expected IV = 0.25*75 + 0.525*115 + 0.225*150 = 18.75 + 60.375 + 33.75 = 112.875 -> 112.88
    assert cons["expected_iv"] == pytest.approx(112.88, abs=0.02)

    # Divergent picks still select highest combined probability and flag disagreement
    models[0]["most_likely_scenario"] = "bull"
    models[0]["scenarios"]["bull"]["probability_pct"] = 45.0
    models[0]["scenarios"]["neutral"]["probability_pct"] = 35.0
    cons_div = dcf.compute_dual_dcf_consensus(models, current_price=100.0)
    assert cons_div["models_agree_on_most_likely"] is False
    assert cons_div["most_likely_scenario"] == "neutral"


def test_peer_sector_tax_benchmarks_and_scenario_structural_credits():
    # US Technology peers settle around ~18.5% rather than flat 25% statutory, while Energy sits higher
    us_tech_tax = dcf.sector_peer_tax_rate("Technology", "US")
    us_energy_tax = dcf.sector_peer_tax_rate("Energy", "US")
    pl_tech_tax = dcf.sector_peer_tax_rate("Technology", "PL")
    assert 16.0 <= us_tech_tax <= 20.0
    assert us_energy_tax > us_tech_tax
    assert pl_tech_tax <= 19.0

    today = {
        "lifecycle_stage": "growth",
        "current_price": 65.0,
        "market_cap_m": 145000.0,
        "total_debt_m": 250.0,
        "cash_m": 4500.0,
        "revenue_ttm_m": 2900.0,
        "ebit_margin_ttm_pct": 16.0,
        "effective_tax_rate_pct": 1.37,
        "marginal_tax_rate_pct": us_tech_tax,
        "beta": 1.65,
        "rf_pct": 4.25,
        "erp_pct": 4.23,
        "credit_spread_pct": 0.92,
    }
    base_sc = {
        "lifecycle_stage": "growth",
        "horizon_years": 9,
        "y1_rev_growth_pct": 28.0,
        "y2_rev_growth_pct": 24.0,
        "y3_rev_growth_pct": 20.0,
        "target_ebit_margin_pct": 34.0,
        "sales_to_capital": 3.0,
        "terminal_growth_pct": 3.0,
        "terminal_roic_pct": 15.0,
    }
    peer_res = dcf.compute_simple_dcf_model(today, {**base_sc, "terminal_tax_rate_pct": 18.5})
    gov_credit_res = dcf.compute_simple_dcf_model(today, {**base_sc, "terminal_tax_rate_pct": 15.5})
    statutory_res = dcf.compute_simple_dcf_model(today, {**base_sc, "terminal_tax_rate_pct": 25.0})

    assert peer_res["terminal_row"]["tax_rate_pct"] == pytest.approx(18.5, abs=0.05)
    assert gov_credit_res["terminal_row"]["tax_rate_pct"] == pytest.approx(15.5, abs=0.05)
    assert statutory_res["terminal_row"]["tax_rate_pct"] == pytest.approx(25.0, abs=0.05)
    # Durable government/R&D credits (15.5%) > Peer average (18.5%) > Full statutory (25.0%)
    assert (
        gov_credit_res["intrinsic_value"]
        > peer_res["intrinsic_value"]
        > statutory_res["intrinsic_value"]
    )


def test_playwright_dcf_tab_interactive_valuation_and_monte_carlo(tmp_path: Path):
    playwright_mod = pytest.importorskip("playwright.sync_api")
    market = MarketData.from_examples(EXAMPLES)
    report_path = generate_report(EXAMPLES, tmp_path, market_data=market, refresh_latest=False)

    with playwright_mod.sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(headless=True)
        except Exception as exc:
            if "Executable doesn't exist" in str(exc):
                pytest.skip("Playwright Chromium browser binary is not installed")
            raise
        page = browser.new_page(viewport={"width": 1520, "height": 960})
        errors: list[str] = []
        page.on("pageerror", lambda err: errors.append(str(err)))
        page.goto(report_path.resolve().as_uri())

        # Open unified Stock Analysis from persistent sidebar -> click Intrinsic Value (DCF) split tile
        ca_tab = page.locator('.nav-cloud[data-target="analysis"]')
        ca_tab.click()
        page.wait_for_timeout(320)
        assert page.locator("#analysis").is_visible()
        assert "DCF" in ca_tab.inner_text()
        page.locator("#ca-tile-dcf").click()
        page.wait_for_timeout(200)
        assert page.locator("#dcf").is_visible()

        # Dual-Model Simple DCF: AI Lifecycle Strip, Football Field, Discrepancies, 2 Model Columns, Equation
        assert page.locator("#dcf-section-now").is_visible()
        assert page.locator("#dcf-section-forecast").is_visible()
        assert page.locator("#ca-company-banner .co-active-name").is_visible()
        # No duplicate date pills or refresh button outside the opened analysis
        assert page.locator("#ca-dcf-date-pill").count() == 0
        assert page.locator("#ca-refresh-company-btn").count() == 0
        assert page.locator("#dcf-saved-date-pill").is_visible()
        assert page.locator("#ca-company-strip .co-chip").count() >= 2
        assert page.locator("#dcf-save-btn").is_visible()
        assert page.locator("#dcf-delete-btn").is_visible()
        assert page.locator("#dcf-hero-kpis .dcf-hero-card").count() == 4
        assert page.locator("#dcf-hero-kpis .dcf-hero-sub").count() == 0
        assert page.locator("#dcf-mc-svg").count() == 0
        assert page.locator("#dcf-wacc-formula").count() == 0
        assert page.locator("#dcf-methodology-drawer").count() == 0
        assert page.locator("#dcf-load-btn").count() == 0
        assert page.locator("#dcf-lifecycle-bar").count() == 0
        assert page.locator("#dcf-lifecycle-desc").count() == 0
        assert page.locator("#dcf-wacc-strip").count() == 0
        assert page.locator(".dcf-beta-fade-row").count() == 0
        assert page.locator("#dcf-fcff-bar").count() == 0

        # AI-Declared Lifecycle Stage & Model Agreement Strip + Big Visual Valuation Equation
        assert page.locator("#dcf-ai-stage-bar").is_visible()
        assert page.locator("#dcf-ai-stage-consensus").is_visible()
        assert page.locator("#dcf-bridge-grid .dcf-eq-numerator").is_visible()
        assert page.locator("#dcf-eq-share-result").is_visible()

        # Football Field, 2 independent model columns, & Consensus Probability Verdict panel
        assert page.locator("#dcf-football-field").is_visible()
        assert page.locator(".dcf-ff-row").count() == 2
        cols = page.locator("[data-dcf-model-col]")
        assert cols.count() == 2
        b0 = cols.nth(0).bounding_box()
        b1 = cols.nth(1).bounding_box()
        assert b0 and b1 and abs(b0["y"] - b1["y"]) < 5.0 and b1["x"] > b0["x"]
        assert page.locator("#dcf-consensus-panel").is_visible()
        assert page.locator("#dcf-consensus-verdict").is_visible()
        assert page.locator("#dcf-consensus-expected").is_visible()
        assert page.locator("[data-dcf-cons-sc]").count() == 3
        # 3x3 sensitivity matrices present in BOTH model columns + live calculator (>= 27 cells)
        assert page.locator(".dcf-sens-cell").count() >= 27

        # Verify Results-First progressive disclosure: rationales hidden by default until clicking "Show rationale"
        assert page.locator("#dcf-rationale-toggle").is_visible()
        assert page.locator("#dcf-cons-reasons").is_hidden()
        assert page.locator(".dcf-sc-arg").first.is_hidden()
        page.locator("#dcf-rationale-toggle").click()
        page.wait_for_timeout(120)
        assert page.locator("#dcf-cons-reasons").is_visible()
        assert page.locator(".dcf-sc-arg").first.is_visible()
        page.locator("#dcf-rationale-toggle").click()
        page.wait_for_timeout(120)
        assert page.locator("#dcf-cons-reasons").is_hidden()

        # Select JPM.US (Financial Institution — Commercial Bank) -> strict Equity-only UI (NO WACC/EV/ROIC/FCFF)
        jpm_chip = page.locator('#ca-company-strip .co-chip[data-ca-sym="JPM.US"]')
        assert jpm_chip.count() == 1
        jpm_chip.click()
        page.wait_for_timeout(180)
        assert page.locator("#dcf-out-ke").is_visible()
        assert page.locator("#dcf-out-pb").is_visible()
        assert page.locator("#dcf-out-wacc").count() == 0
        assert page.locator("#dcf-out-ev").count() == 0
        assert page.locator("#dcf-fin-crosscheck").is_visible()
        assert page.locator("#dcf-fin-calc").is_visible()
        assert page.locator("#dcf-corp-calc").is_hidden()
        assert page.locator(".dcf-sens-table.is-5x5 .dcf-sens-cell").count() >= 75
        assert page.locator("#dcf-gate-rationale").is_hidden()
        page.locator('[data-dcf-rat="fin_gate"]').click()
        page.wait_for_timeout(100)
        assert page.locator("#dcf-gate-rationale").is_visible()
        # Increasing Terminal ROE raises Financial Institution Intrinsic Value
        jpm_iv_before = float(page.locator("#dcf-out-iv").inner_text().split()[0].replace(",", ""))
        page.fill("#fin-term-roe", "17.5")
        jpm_iv_after = float(page.locator("#dcf-out-iv").inner_text().split()[0].replace(",", ""))
        assert jpm_iv_after > jpm_iv_before
        # Verify Editorial Dark Mode uses Warm Espresso & Champagne Gold (zero legacy purple/slate-navy)
        page.locator("#theme-toggle-btn").click()
        page.wait_for_timeout(150)
        chip_bg = page.evaluate(
            "() => getComputedStyle(document.querySelector('#ca-company-strip .co-chip.active')).backgroundImage"
        )
        assert "gradient" not in chip_bg
        picker_bg = page.evaluate(
            "() => getComputedStyle(document.querySelector('.co-picker-bar')).backgroundColor"
        )
        assert picker_bg != "rgb(19, 28, 46)"
        page.locator("#theme-toggle-btn").click()
        page.wait_for_timeout(100)

        # Select KO.US via unified company strip and verify Today's Data discrepancy panel + 1-click pick
        ko_chip = page.locator('#ca-company-strip .co-chip[data-ca-sym="KO.US"]')
        if ko_chip.count():
            ko_chip.click()
            page.wait_for_timeout(150)
            assert page.locator("#dcf-discrepancies-box .dcf-diff-card").count() >= 2
            iv_before_pick = float(
                page.locator("#dcf-out-iv").inner_text().split()[0].replace(",", "")
            )
            page.locator('[data-dcf-diff-field="ebit_ttm_m"] [data-pick-src="neon"]').click()
            iv_after_neon = float(
                page.locator("#dcf-out-iv").inner_text().split()[0].replace(",", "")
            )
            page.locator('[data-dcf-diff-field="ebit_ttm_m"] [data-pick-src="opus"]').click()
            iv_after_opus = float(
                page.locator("#dcf-out-iv").inner_text().split()[0].replace(",", "")
            )
            assert iv_after_neon > iv_after_opus
            assert iv_after_neon != iv_before_pick or iv_after_opus != iv_before_pick

        # Save DCF manual snapshot button works cleanly
        page.locator("#dcf-save-btn").click()
        page.wait_for_timeout(120)
        assert "Saved DCF snapshot" in page.locator("#dcf-status-bar").inner_text()

        # Changing Credit Rating updates Spread & WACC cleanly
        wacc_before = float(page.locator("#dcf-out-wacc").inner_text().split("%")[0].strip())
        page.select_option("#dcf-rating", "BB")
        assert float(page.locator("#dcf-spread").input_value()) == pytest.approx(2.21, abs=0.02)
        wacc_after = float(page.locator("#dcf-out-wacc").inner_text().split("%")[0].strip())
        assert wacc_after > wacc_before

        # Higher Sales / Capital ratio lowers reinvestment drag and increases Intrinsic Value
        page.fill("#dcf-stc", "1.2")
        iv_low_stc = float(page.locator("#dcf-out-iv").inner_text().split()[0].replace(",", ""))
        page.fill("#dcf-stc", "4.5")
        iv_high_stc = float(page.locator("#dcf-out-iv").inner_text().split()[0].replace(",", ""))
        assert iv_high_stc > iv_low_stc

        # Palantir-style low effective tax (1.37%) converges to Target Peer Tax (25%) at terminal year
        page.fill("#dcf-tax-eff", "1.37")
        page.fill("#dcf-tax-marg", "25")
        term_tax_txt = (
            page.locator("#dcf-cashflow-table tbody tr.dcf-terminal-row td").nth(5).inner_text()
        )
        assert "25.0%" in term_tax_txt

        # Pre-profit negative EBIT margin + NOL carryforward shields early tax to 0.0%
        page.fill("#dcf-margin-now", "-12")
        page.fill("#dcf-target-margin", "20")
        page.fill("#dcf-nol", "150")
        y1_tax_txt = (
            page.locator("#dcf-cashflow-table tbody tr").first.locator("td").nth(5).inner_text()
        )
        assert "0.0%" in y1_tax_txt

        # Apply Bearish vs Bullish scenarios from Model 0 -> Bull IV must strictly exceed Bear IV
        page.locator('[data-apply-model="0"][data-apply-sc="bear"]').click()
        bear_iv = float(page.locator("#dcf-out-iv").inner_text().split()[0].replace(",", ""))
        page.locator('[data-apply-model="0"][data-apply-sc="bull"]').click()
        bull_iv = float(page.locator("#dcf-out-iv").inner_text().split()[0].replace(",", ""))
        assert bull_iv > bear_iv

        # Free-choice Terminal Year input (not locked to 5/7/10) updates cash-flow table rows (N + Terminal)
        page.fill("#dcf-horizon", "6")
        assert page.locator("#dcf-cashflow-table tbody tr").count() == 7
        page.fill("#dcf-horizon", "11")
        assert page.locator("#dcf-cashflow-table tbody tr").count() == 12

        # Deleting DCF alone transitions into clean Empty State (zero fake numbers) while keeping Soft Analysis intact
        page.locator("#dcf-delete-btn").click()
        page.wait_for_timeout(150)
        assert page.locator("#dcf-empty-state").is_visible()
        assert page.locator("#dcf-content-body").is_hidden()
        assert page.locator("#dcf-out-iv").count() == 0
        assert "Not valued" in page.locator("#ca-tile-dcf-metric").inner_text()
        assert "/ 25" in page.locator("#ca-tile-qual-metric").inner_text()
        # Manual entry link restores calculator cleanly on user opt-in
        page.locator("#dcf-empty-manual").click()
        page.wait_for_timeout(120)
        assert page.locator("#dcf-content-body").is_visible()
        assert page.locator("#dcf-eq-share-result").is_visible()

        assert not errors, f"DCF tab JS errors: {errors}"
        browser.close()


def test_financial_classification_gate_and_hard_prohibitions():
    bank = dcf.classify_financial_institution(
        sector="Financial Services",
        industry="Banks—Diversified",
        company_name="JPMorgan Chase",
        symbol="JPM.US",
    )
    assert bank["is_financial"] is True
    assert bank["entity_type"] == "commercial_bank"
    assert bank["valuation_approach"] == "equity_only"

    insurer = dcf.classify_financial_institution(
        sector="Financial Services", industry="Insurance—Property & Casualty", symbol="PZU.WA"
    )
    assert insurer["is_financial"] is True
    assert insurer["entity_type"] == "insurer"

    broker = dcf.classify_financial_institution(
        sector="Financial Services", industry="Capital Markets", symbol="XTB.WA"
    )
    assert broker["is_financial"] is True
    assert broker["entity_type"] == "investment_bank_broker"

    neobank = dcf.classify_financial_institution(
        sector="Financial Services",
        industry="Credit Services",
        company_name="Nu Holdings",
        symbol="NU",
    )
    assert neobank["is_financial"] is True
    assert neobank["entity_type"] == "balance_sheet_fintech"
    assert neobank["recommended_model"] == "multistage_fintech"

    asset_mgr = dcf.classify_financial_institution(
        sector="Financial Services", industry="Asset Management", symbol="BLK"
    )
    assert asset_mgr["entity_type"] == "asset_manager_fee"
    assert asset_mgr["is_financial"] is False

    tech = dcf.classify_financial_institution(
        sector="Technology", industry="Semiconductors", symbol="NVDA.US"
    )
    assert tech["is_financial"] is False
    assert tech["entity_type"] == "non_financial"


def test_financial_equity_clean_surplus_consistency_buyback_test_and_5x5_sensitivity():
    today_bank = {
        "entity_type": "commercial_bank",
        "valuation_model": "excess_return",
        "current_price": 80.0,
        "market_cap_m": 8000.0,
        "diluted_shares_m": 100.0,
        "book_value_m": 10000.0,  # Trading below book: P/B = 0.80x
        "tangible_book_value_m": 9000.0,
        "net_income_ttm_m": 1200.0,
        "normalized_roe_pct": 12.0,
        "current_capital_ratio_pct": 15.0,
        "target_capital_ratio_pct": 13.0,
        "rwa_m": 50000.0,  # Excess capital = 2% * 50,000 = +1,000M
        "total_payout_ratio_pct": 60.0,
        "dividend_yield_pct": 4.0,
        "beta_e": 1.00,
        "rf_pct": 4.0,
        "erp_pct": 5.0,
        "crp_pct": 0.0,  # Direct CAPM k_e = 4.0 + 1.0 * 5.0 = 9.0%
    }
    sc_base = {
        "horizon_years": 5,
        "y1_roe_pct": 12.0,
        "y2_roe_pct": 12.0,
        "y3_roe_pct": 12.0,
        "terminal_roe_pct": 12.0,
        "explicit_payout_ratio_pct": 60.0,
        "terminal_growth_pct": 3.0,
        "include_capital_adj": True,
    }

    er_res = dcf.compute_financial_equity_model(
        today_bank, {**sc_base, "valuation_model": "excess_return"}
    )
    ddm_res = dcf.compute_financial_equity_model(today_bank, {**sc_base, "valuation_model": "ddm"})
    fcfe_res = dcf.compute_financial_equity_model(
        today_bank, {**sc_base, "valuation_model": "reg_fcfe"}
    )

    # Hard prohibitions: zero corporate EV/WACC/ROIC/FCFF keys
    for banned in ("ev_m", "wacc_pct", "wacc_terminal_pct", "terminal_reinv_rate_pct"):
        assert banned not in er_res
    assert er_res["compliance"]["no_ev_wacc_roic"] is True
    assert er_res["compliance"]["no_hamada_beta"] is True
    assert er_res["compliance"]["consistent_g_roe_retention"] is True

    # Clean Surplus accounting identity: Excess Return == DDM == Regulatory FCFE to the cent!
    assert er_res["ke_pct"] == pytest.approx(9.0, abs=1e-3)
    assert er_res["excess_capital_m"] == pytest.approx(1000.0, abs=0.1)
    assert er_res["intrinsic_value"] == pytest.approx(ddm_res["intrinsic_value"], abs=0.05)
    assert er_res["intrinsic_value"] == pytest.approx(fcfe_res["intrinsic_value"], abs=0.05)
    assert er_res["intrinsic_value"] == pytest.approx(er_res["aux_intrinsic_value"], abs=0.05)

    # Fair P/B = (12% - 3%) / (9% - 3%) = 1.50x; P/B = 0.80x -> buyback yield = 12% / 0.80 = 15% > 9% k_e
    cc = er_res["cross_check"]
    assert cc["current_pb"] == pytest.approx(0.80, abs=0.01)
    assert cc["fair_pb"] == pytest.approx(1.50, abs=0.01)
    assert cc["below_book"] is True
    assert cc["buyback_yield_pct"] == pytest.approx(15.0, abs=0.1)
    assert cc["buyback_accretive"] is True
    # Reverse-engineered implied ROE = 0.80 * (9% - 3%) + 3% = 7.8%
    assert cc["implied_roe_pct"] == pytest.approx(7.8, abs=0.05)

    # Multi-stage fintech with capital shortfall lockout and dilution
    fintech = dcf.compute_financial_equity_model(
        {**today_bank, "entity_type": "balance_sheet_fintech", "excess_capital_m": -500.0},
        {
            "valuation_model": "multistage_fintech",
            "horizon_years": 8,
            "y1_roe_pct": -4.0,
            "y2_roe_pct": 4.0,
            "y3_roe_pct": 10.0,
            "terminal_roe_pct": 14.0,
            "explicit_payout_ratio_pct": 0.0,
            "terminal_growth_pct": 3.0,
            "shortfall_lockout_years": 3,
            "share_dilution_pct": 10.0,
        },
    )
    assert fintech["schedule"][0]["payout_ratio_pct"] == 0.0
    assert fintech["schedule"][2]["payout_ratio_pct"] == 0.0
    assert fintech["capital_adj_applied_m"] == 0.0  # No double counting with shortfall lockout
    assert fintech["effective_shares_m"] == pytest.approx(110.0, abs=0.1)

    # 5x5 Sensitivity Grid monotonicity (k_e rows vs ROE_term cols)
    sens = dcf.compute_financial_sensitivity_5x5(today_bank, sc_base)
    assert len(sens["ke_values"]) == 5
    assert len(sens["roe_values"]) == 5
    assert sens["matrix"][4][2]["iv"] < sens["matrix"][0][2]["iv"]  # Higher k_e -> lower IV
    assert sens["matrix"][2][4]["iv"] > sens["matrix"][2][0]["iv"]  # Higher ROE -> higher IV


def test_dual_ai_routes_financial_institution_and_has_zero_damodaran_mentions(
    monkeypatch, tmp_path: Path
):
    captured_prompts: list[str] = []

    def fake_run_agy(prompt: str, *, model: str, json_schema=None, timeout: int = 360, **kwargs):
        captured_prompts.append(prompt)
        is_neon = "neon" in model
        return {
            "model": model,
            "text": "",
            "structured_output": {
                "entity_type": "commercial_bank",
                "valuation_model": "excess_return",
                "classification_gate": {
                    "debt_is_raw_material": True,
                    "financial_assets_mtm": True,
                    "capital_regulated": True,
                    "capex_wc_ebit_meaningless": True,
                    "classification_rationale": "Deposits are operational funding under CET1 regulation.",
                    "model_rationale": "Excess Return matches ROE spread over k_e.",
                },
                "today_data": {
                    "current_price": 200.0,
                    "market_cap_m": 570000.0,
                    "book_value_m": 340000.0,
                    "tangible_book_value_m": 285000.0,
                    "net_income_ttm_m": 51000.0,
                    "normalized_roe_pct": 15.2 if is_neon else 13.4,  # Intentional discrepancy
                    "current_capital_ratio_pct": 15.3,
                    "target_capital_ratio_pct": 13.5,
                    "rwa_m": 1750000.0,
                    "total_payout_ratio_pct": 62.0,
                    "dividend_yield_pct": 2.3,
                    "beta_e": 1.08 if is_neon else 1.25,  # Intentional discrepancy
                    "rf_pct": 4.25,
                    "erp_pct": 4.23,
                    "crp_pct": 0.0,
                },
                "scenarios": {
                    "bear": {
                        "label": "Bearish",
                        "horizon_years": 5,
                        "y1_roe_pct": 11.5,
                        "y2_roe_pct": 11.0,
                        "y3_roe_pct": 10.8,
                        "terminal_roe_pct": 10.5,
                        "explicit_payout_ratio_pct": 50.0,
                        "terminal_growth_pct": 2.0,
                        "probability_pct": 25.0,
                        "horizon_rationale": "Credit downturn.",
                        "assumptions_rationale": "Higher LLP.",
                        "key_drivers": ["Higher LLP"],
                    },
                    "neutral": {
                        "label": "Neutral",
                        "horizon_years": 6,
                        "y1_roe_pct": 14.5,
                        "y2_roe_pct": 14.0,
                        "y3_roe_pct": 13.8,
                        "terminal_roe_pct": 13.5,
                        "explicit_payout_ratio_pct": 62.0,
                        "terminal_growth_pct": 2.8,
                        "probability_pct": 55.0,
                        "horizon_rationale": "Normalized cycle.",
                        "assumptions_rationale": "Durable franchise.",
                        "key_drivers": ["Deposit moat"],
                    },
                    "bull": {
                        "label": "Bullish",
                        "horizon_years": 7,
                        "y1_roe_pct": 16.0,
                        "y2_roe_pct": 15.8,
                        "y3_roe_pct": 15.5,
                        "terminal_roe_pct": 15.0,
                        "explicit_payout_ratio_pct": 68.0,
                        "terminal_growth_pct": 3.2,
                        "probability_pct": 20.0,
                        "horizon_rationale": "Fee expansion.",
                        "assumptions_rationale": "Operating leverage.",
                        "key_drivers": ["IB fees"],
                    },
                },
                "most_likely_scenario": "neutral",
                "probability_rationale": "Balanced base outlook.",
                "market_gap_explanation": "Market prices conservative normalized ROE.",
                "key_risks": ["Credit cycle", "Capital rules"],
                "quarterly_watch_metrics": ["NIM", "LLP", "CET1"],
            },
            "sources": [{"title": "Bank 10-K", "url": "https://sec.gov/bank"}],
        }

    from stock_portfolio_tracker import financial_valuation

    monkeypatch.setattr(financial_valuation, "run_agy_prompt", fake_run_agy)
    res = dcf.generate_dcf_dual_ai(
        {
            "symbol": "JPM.US",
            "company_name": "JPMorgan Chase",
            "sector": "Financial Services",
            "industry": "Banks—Diversified",
            "current_price": 200.0,
            "market_cap_m": 570000.0,
        },
        language="pl",
        provider="agy",
    )
    assert res["valuation_approach"] == "equity_only"
    assert res["entity_type"] == "commercial_bank"
    assert len(res["models"]) == 2
    assert len(res["models"][0]["sensitivity"]["ke_values"]) == 5
    diff_fields = {d["field"] for d in res["today_discrepancies"]}
    assert "normalized_roe_pct" in diff_fields
    assert "beta_e" in diff_fields

    # Assert zero Damodaran branding in AI prompts and generated EN/PL HTML reports
    for p in captured_prompts:
        assert "damodaran" not in p.lower()
    market = MarketData.from_examples(EXAMPLES)
    en_html = generate_report(
        EXAMPLES, tmp_path / "en", market_data=market, refresh_latest=False, language="en"
    ).read_text(encoding="utf-8")
    pl_html = generate_report(
        EXAMPLES, tmp_path / "pl", market_data=market, refresh_latest=False, language="pl"
    ).read_text(encoding="utf-8")
    assert "damodaran" not in en_html.lower()
    assert "damodaran" not in pl_html.lower()
