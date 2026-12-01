"""Tests for Wave-2 Causal Method Router, Structural Causal DAG Auditor, and EnhancedPipeline hooks."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from scripts.core.causal_dag_auditor import (
    CausalDAG,
    audit_package_dag,
    build_causal_dag_payload,
    detect_bad_controls,
    detect_collider_bias,
    find_backdoor_adjustment_sets,
    is_d_separated,
    satisfies_backdoor,
)
from scripts.research_framework.causal_router import (
    CausalEstimateContract,
    CausalMethodRouter,
    anderson_rubin_test,
    mccrary_density_check,
)
from scripts.research_framework.enhanced_pipeline import EnhancedPipeline


# ─────────────────────────────────────────────────────────────────────────────
# SYNTHETIC DGP FACTORIES
# ─────────────────────────────────────────────────────────────────────────────


def _make_did_panel(seed: int = 101, true_att: float = 1.5, staggered: bool = True) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for u in range(40):
        if staggered:
            cohort = 2016 if u < 14 else (2018 if u < 26 else 0)
        else:
            cohort = 2017 if u < 20 else 0
        u_fe = rng.normal(0.0, 0.5)
        for yr in range(2013, 2022):
            did = 1 if (cohort > 0 and yr >= cohort) else 0
            x1 = rng.normal(0.0, 1.0)
            y = 2.0 + u_fe + 0.1 * (yr - 2013) + 0.4 * x1 + true_att * did + rng.normal(0.0, 0.25)
            rows.append(
                {
                    "firm_id": f"F{u:03d}",
                    "year": yr,
                    "first_treat": cohort,
                    "treat": 1 if cohort > 0 else 0,
                    "post": 1 if yr >= 2017 else 0,
                    "did": did,
                    "x1": x1,
                    "y": y,
                }
            )
    return pd.DataFrame(rows)


def _make_iv_data(seed: int = 202, true_beta: float = 2.0, pi: float = 0.8, n: int = 600) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    z = rng.normal(0.0, 1.0, n)
    w = rng.normal(0.0, 1.0, n)
    u = rng.normal(0.0, 1.0, n)
    # Endogeneity: d correlates with structural error u
    d = pi * z + 0.5 * w + 0.8 * u + rng.normal(0.0, 0.5, n)
    y = 1.0 + true_beta * d + 0.7 * w + u + rng.normal(0.0, 0.3, n)
    return pd.DataFrame({"y": y, "d": d, "z": z, "w": w})


def _make_rdd_data(seed: int = 303, true_tau: float = 2.5, fuzzy: bool = False, n: int = 1200) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    score = rng.uniform(-1.0, 1.0, n)
    above = (score >= 0.0).astype(float)
    if fuzzy:
        prob = np.where(above > 0, 0.85, 0.15)
        treat = rng.binomial(1, prob).astype(float)
    else:
        treat = above
    y = 1.0 + 1.2 * score + true_tau * treat + rng.normal(0.0, 0.4, n)
    return pd.DataFrame({"score": score, "treat": treat, "y": y})


def _make_sc_panel(
    seed: int = 404,
    true_att: float = 4.0,
    n_treated: int = 1,
    n_donors: int = 10,
) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    years = list(range(2005, 2021))
    treat_year = 2015
    f1 = np.linspace(0.0, 3.0, len(years)) + rng.normal(0, 0.15, len(years))
    f2 = np.sin(np.linspace(0, 2 * np.pi, len(years)))
    rows = []
    # Donors with diverse factor loadings
    donor_loadings = []
    for d in range(n_donors):
        l1 = 0.5 + 0.15 * d
        l2 = -1.0 + 0.25 * d
        donor_loadings.append((l1, l2))
        for i, yr in enumerate(years):
            y = 10.0 + l1 * f1[i] + l2 * f2[i] + rng.normal(0, 0.08)
            rows.append({"unit": f"D{d:02d}", "year": yr, "y": y, "treat": 0})
    # Treated units as convex combination of donors + post-treatment jump
    for t_idx in range(n_treated):
        l1 = 0.5 * donor_loadings[2][0] + 0.5 * donor_loadings[6][0]
        l2 = 0.5 * donor_loadings[2][1] + 0.5 * donor_loadings[6][1]
        for i, yr in enumerate(years):
            jump = true_att if yr >= treat_year else 0.0
            y = 10.0 + l1 * f1[i] + l2 * f2[i] + jump + rng.normal(0, 0.08)
            rows.append({"unit": f"T{t_idx:02d}", "year": yr, "y": y, "treat": 1 if yr >= treat_year else 0})
    return pd.DataFrame(rows)


def _make_causal_ml_data(seed: int = 505, true_ate: float = 1.8, n: int = 800) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    x1 = rng.normal(0.0, 1.0, n)
    x2 = rng.normal(0.0, 1.0, n)
    logit = 0.6 * x1 - 0.5 * x2 + 0.3 * (x1**2)
    prob = 1.0 / (1.0 + np.exp(-logit))
    treat = rng.binomial(1, prob).astype(float)
    y = 1.0 + true_ate * treat + 1.2 * x1 - 0.8 * x2 + 0.5 * (x1**2) + rng.normal(0.0, 0.5, n)
    return pd.DataFrame({"y": y, "treat": treat, "x1": x1, "x2": x2})


# ─────────────────────────────────────────────────────────────────────────────
# 1. CAUSAL METHOD ROUTER — ALL 6 METHODS + AUTO-DETECTION
# ─────────────────────────────────────────────────────────────────────────────


def test_router_did_staggered_and_contract_json():
    df = _make_did_panel(true_att=1.5, staggered=True)
    router = CausalMethodRouter()
    res = router.route(
        df,
        method="did",
        y_var="y",
        treat_var="did",
        time_var="year",
        unit_var="firm_id",
        x_vars=["x1"],
    )
    assert isinstance(res, CausalEstimateContract)
    assert res.method == "did"
    assert abs(res.estimate - 1.5) < 0.35
    assert res.se > 0
    assert res.ci_low < res.estimate < res.ci_high
    assert res.is_significant(0.05)
    assert res.economic_magnitude is not None
    assert res.economic_magnitude["effect_in_sd"] > 0
    # Must be strictly JSON-serializable
    dumped = json.dumps(res.to_dict())
    assert '"method": "did"' in dumped


def test_router_iv_strong_and_weak_instruments():
    router = CausalMethodRouter()

    # Strong IV
    df_strong = _make_iv_data(true_beta=2.0, pi=0.85, n=600)
    res_strong = router.route(
        df_strong,
        method="iv",
        y_var="y",
        endog_var="d",
        iv_vars=["z"],
        exog_vars=["w"],
        use_iv_panel=False,
    )
    assert res_strong.method == "iv"
    assert abs(res_strong.estimate - 2.0) < 0.25
    assert res_strong.diagnostics["first_stage_f"] > 10.0
    assert res_strong.diagnostics["anderson_rubin"]["reject_h0_5pct"] is True
    fs_check = next(c for c in res_strong.identification_checks if c["name"] == "first_stage_f")
    assert fs_check["passed"] is True

    # Weak IV (pi ~ 0.02)
    df_weak = _make_iv_data(seed=209, true_beta=2.0, pi=0.02, n=400)
    res_weak = router.route(
        df_weak,
        method="iv",
        y_var="y",
        endog_var="d",
        iv_vars=["z"],
        exog_vars=["w"],
        use_iv_panel=False,
    )
    assert res_weak.diagnostics["first_stage_f"] < 10.0
    fs_weak = next(c for c in res_weak.identification_checks if c["name"] == "first_stage_f")
    assert fs_weak["passed"] is False

    # Direct Anderson-Rubin test at true beta should NOT reject
    ar_true = anderson_rubin_test(
        df_strong["y"].to_numpy(),
        df_strong["d"].to_numpy(),
        df_strong["z"].to_numpy(),
        df_strong["w"].to_numpy(),
        beta0=2.0,
    )
    assert ar_true["p_value"] > 0.05


def test_router_rdd_sharp_fuzzy_and_mccrary():
    router = CausalMethodRouter()

    # Sharp RDD
    df_sharp = _make_rdd_data(true_tau=2.5, fuzzy=False, n=1200)
    res_sharp = router.route(
        df_sharp,
        method="rdd",
        y_var="y",
        running_var="score",
        cutoff=0.0,
    )
    assert res_sharp.method == "rdd"
    assert abs(res_sharp.estimate - 2.5) < 0.35
    assert len(res_sharp.diagnostics["bandwidth_sensitivity"]) == 5
    assert res_sharp.diagnostics["mccrary_density"]["passed"] is True

    # Fuzzy RDD
    df_fuzzy = _make_rdd_data(seed=304, true_tau=2.5, fuzzy=True, n=1600)
    res_fuzzy = router.route(
        df_fuzzy,
        method="fuzzy_rdd",
        y_var="y",
        running_var="score",
        treat_var="treat",
        cutoff=0.0,
        fuzzy=True,
    )
    assert res_fuzzy.method == "rdd"
    assert res_fuzzy.diagnostics["mode"] == "fuzzy"
    assert abs(res_fuzzy.estimate - 2.5) < 0.6

    # McCrary density check detects deliberate sorting above cutoff
    rng = np.random.default_rng(77)
    manipulated = np.concatenate([rng.uniform(-1.0, 0.0, 200), rng.uniform(0.0, 1.0, 600)])
    mc = mccrary_density_check(manipulated, cutoff=0.0, bandwidth=0.4)
    assert mc["passed"] is False
    assert mc["p_value"] < 0.01


def test_router_synthetic_did():
    df = _make_sc_panel(true_att=3.5, n_treated=3, n_donors=10)
    router = CausalMethodRouter()
    res = router.route(
        df,
        method="synthetic_did",
        y_var="y",
        unit_var="unit",
        time_var="year",
        treat_units=["T00", "T01", "T02"],
        treat_period=2015,
    )
    assert res.method == "synthetic_did"
    assert abs(res.estimate - 3.5) < 0.35
    assert res.diagnostics["n_donors"] == 10
    assert abs(sum(res.diagnostics["unit_weights"].values()) - 1.0) < 0.02
    assert abs(sum(res.diagnostics["time_weights"]) - 1.0) < 0.02


def test_router_synthetic_control():
    df = _make_sc_panel(true_att=4.0, n_treated=1, n_donors=10)
    router = CausalMethodRouter()
    res = router.route(
        df,
        method="synthetic_control",
        y_var="y",
        unit_var="unit",
        time_var="year",
        treat_unit="T00",
        treat_period=2015,
    )
    assert res.method == "synthetic_control"
    assert abs(res.estimate - 4.0) < 0.35
    assert res.diagnostics["rmspe_ratio"] > 5.0
    assert res.diagnostics["permutation_pval"] < 0.25


def test_router_causal_ml():
    df = _make_causal_ml_data(true_ate=1.8, n=800)
    router = CausalMethodRouter()
    res = router.route(
        df,
        method="causal_ml",
        y_var="y",
        treat_var="treat",
        x_vars=["x1", "x2"],
    )
    assert res.method == "causal_ml"
    assert abs(res.estimate - 1.8) < 0.25
    assert res.is_significant(0.01)
    overlap_chk = next(c for c in res.identification_checks if c["name"] == "treatment_overlap")
    assert overlap_chk["passed"] is True


def test_router_auto_detection_and_aliases():
    router = CausalMethodRouter()
    assert router.detect_method(_make_iv_data(), iv_vars=["z"])[0] == "iv"
    assert router.detect_method(_make_rdd_data(), running_var="score", cutoff=0.0)[0] == "rdd"
    assert (
        router.detect_method(
            _make_sc_panel(n_treated=1), unit_var="unit", time_var="year", treat_unit="T00", treat_period=2015
        )[0]
        == "synthetic_control"
    )
    assert (
        router.detect_method(
            _make_sc_panel(n_treated=3),
            unit_var="unit",
            time_var="year",
            treat_units=["T00", "T01", "T02"],
            treat_period=2015,
        )[0]
        == "synthetic_did"
    )
    assert (
        router.detect_method(_make_did_panel(), unit_var="firm_id", time_var="year", treat_var="did")[0]
        == "did"
    )
    assert router.detect_method(_make_causal_ml_data(), treat_var="treat", x_vars=["x1", "x2"])[0] == "causal_ml"

    assert router.normalize_method("2SLS") == "iv"
    assert router.normalize_method("sdid") == "synthetic_did"
    assert router.normalize_method("SCM") == "synthetic_control"
    assert router.normalize_method("dml") == "causal_ml"
    with pytest.raises(ValueError, match="Unsupported causal method"):
        router.normalize_method("magic_estimator")


# ─────────────────────────────────────────────────────────────────────────────
# 2. EXACT D-SEPARATION ON CHAINS, FORKS, COLLIDERS, M-BIAS
# ─────────────────────────────────────────────────────────────────────────────


def test_d_separation_chain_fork_collider_and_descendant():
    # Chain: A -> B -> C
    chain = CausalDAG([("A", "B"), ("B", "C")])
    assert chain.is_dag() is True
    assert is_d_separated(chain, "A", "C", set()) is False
    assert is_d_separated(chain, "A", "C", {"B"}) is True

    # Fork: A <- B -> C
    fork = CausalDAG([("B", "A"), ("B", "C")])
    assert is_d_separated(fork, "A", "C", set()) is False
    assert is_d_separated(fork, "A", "C", {"B"}) is True

    # Collider: A -> B <- C, plus descendant B -> D
    collider = CausalDAG([("A", "B"), ("C", "B"), ("B", "D")])
    assert is_d_separated(collider, "A", "C", set()) is True
    assert is_d_separated(collider, "A", "C", {"B"}) is False
    # Conditioning on descendant D of collider B also opens the path!
    assert is_d_separated(collider, "A", "C", {"D"}) is False


def test_d_separation_m_bias():
    # Classic M-bias: U1 -> X, U1 -> M, U2 -> M, U2 -> Y
    m_dag = CausalDAG([("U1", "X"), ("U1", "M"), ("U2", "M"), ("U2", "Y")])
    assert is_d_separated(m_dag, "X", "Y", set()) is True
    # Conditioning on M opens the spurious path X <- U1 -> M <- U2 -> Y
    assert is_d_separated(m_dag, "X", "Y", {"M"}) is False
    # Conditioning on M and U1 closes it again
    assert is_d_separated(m_dag, "X", "Y", {"M", "U1"}) is True


def test_cycle_detection():
    cyclic = CausalDAG([("A", "B"), ("B", "C"), ("C", "A")])
    assert cyclic.is_dag() is False


# ─────────────────────────────────────────────────────────────────────────────
# 3. BAD-CONTROL, COLLIDER BIAS, & BACKDOOR ADJUSTMENT SETS
# ─────────────────────────────────────────────────────────────────────────────


def test_detect_bad_controls():
    # Confounder C -> T, C -> Y; Mediator T -> M -> Y; Post-treatment T -> P; Outcome descendant Y -> D
    dag = CausalDAG(
        [
            ("C", "T"),
            ("C", "Y"),
            ("T", "M"),
            ("M", "Y"),
            ("T", "Y"),
            ("T", "P"),
            ("Y", "D"),
        ]
    )
    findings = detect_bad_controls(dag, "T", "Y", controls=["C", "M", "P", "D"], mediators=["M"])
    codes = {f.code for f in findings}
    assert "mechanism_as_control" in codes
    assert "post_treatment_control" in codes
    assert "outcome_descendant_control" in codes
    # Pre-treatment confounder C must NOT be flagged
    flagged_nodes = {n for f in findings for n in f.nodes}
    assert "C" not in flagged_nodes


def test_detect_collider_bias_common_effect_and_m_bias():
    # 1. Common-effect collider T -> Col <- Y, Col -> ColDesc
    dag_ce = CausalDAG([("T", "Y"), ("T", "Col"), ("Y", "Col"), ("Col", "ColDesc")])
    ce_findings = detect_collider_bias(dag_ce, "T", "Y", controls=["Col", "ColDesc"])
    assert len(ce_findings) == 2
    assert all(f.code == "collider_bias_common_effect" for f in ce_findings)

    # 2. M-bias collider U1 -> T, U1 -> M, U2 -> M, U2 -> Y, T -> Y
    dag_m = CausalDAG([("U1", "T"), ("U1", "M"), ("U2", "M"), ("U2", "Y"), ("T", "Y")])
    m_findings = detect_collider_bias(dag_m, "T", "Y", controls=["M"])
    assert len(m_findings) == 1
    assert m_findings[0].code == "collider_bias_m_bias"


def test_backdoor_adjustment_sets():
    # C1 -> T, C1 -> Y; U1 -> T, U1 -> M, U2 -> M, U2 -> Y (U1, U2 unobserved)
    dag = CausalDAG([("C1", "T"), ("C1", "Y"), ("U1", "T"), ("U1", "M"), ("U2", "M"), ("U2", "Y"), ("T", "Y")])
    dag.add_node("U1", role="unobserved", observed=False)
    dag.add_node("U2", role="unobserved", observed=False)

    assert satisfies_backdoor(dag, "T", "Y", ["C1"]) is True
    # Adding M-bias collider breaks backdoor!
    assert satisfies_backdoor(dag, "T", "Y", ["C1", "M"]) is False

    sets = find_backdoor_adjustment_sets(dag, "T", "Y")
    assert ["C1"] in sets
    assert all("M" not in s for s in sets)


# ─────────────────────────────────────────────────────────────────────────────
# 4. EMPIRICAL PACKAGE DAG AUDIT & STUDIO SVG PAYLOAD
# ─────────────────────────────────────────────────────────────────────────────


def test_audit_package_dag_clean_and_dirty():
    clean_pkg = {
        "x_construct": "碳排放权交易试点",
        "y_construct": "企业绿色专利产出",
        "mechanism_channels": ["研发投入强度", "绿色信贷融资成本"],
        "variable_jobs": [
            {"var": "企业规模", "job": "挡住试点名单选择与企业绿色专利产出事前环境", "timing": "pre"},
            {"var": "资产负债率", "job": "挡住企业绿色专利产出事前融资环境", "timing": "pre"},
        ],
    }
    clean_report = audit_package_dag(clean_pkg)
    assert clean_report.passed is True
    assert len(clean_report.bad_controls) == 0
    assert len(clean_report.colliders) == 0

    dirty_pkg = {
        "x_construct": "碳排放权交易试点",
        "y_construct": "企业绿色专利产出",
        "mechanism_channels": ["研发投入强度"],
        "variable_jobs": [
            {"var": "研发投入强度", "job": "控制企业创新投入", "timing": "post"},
            {"var": "处理后碳排放量", "job": "处理后企业碳排水平", "timing": "post"},
        ],
    }
    dirty_report = audit_package_dag(dirty_pkg)
    assert dirty_report.passed is False
    codes = {f.code for f in dirty_report.findings}
    assert "mechanism_as_control" in codes
    assert "post_treatment_control" in codes

    payload = build_causal_dag_payload(dirty_pkg)
    assert payload["summary"]["passed"] is False
    assert payload["summary"]["n_errors"] >= 2
    assert len(payload["nodes"]) >= 4
    assert len(payload["edges"]) >= 3
    assert len(payload["threat_annotations"]) >= 2
    assert len(payload["thinking_questions"]) >= 3
    # JSON serializable for Studio SVG renderer
    json.dumps(payload, ensure_ascii=False)


# ─────────────────────────────────────────────────────────────────────────────
# 5. ENHANCED PIPELINE BACKWARD COMPATIBILITY & ROUTER / DAG HOOKS
# ─────────────────────────────────────────────────────────────────────────────


def test_enhanced_pipeline_causal_router_and_dag_hooks(tmp_path: Path):
    # 1. Explicit non-DID method routes cleanly via CausalMethodRouter
    df_iv = _make_iv_data(true_beta=2.0, pi=0.85, n=500)
    pipe_iv = EnhancedPipeline(
        topic="IV Test Topic",
        output_dir=tmp_path / "iv_run",
        enable_hitl=False,
        method="iv",
        causal_kwargs={
            "y_var": "y",
            "endog_var": "d",
            "iv_vars": ["z"],
            "exog_vars": ["w"],
            "use_iv_panel": False,
        },
    )
    pipe_iv.ctx.df = df_iv
    res = pipe_iv.step2_modern_did()
    assert "iv" in res
    assert abs(res["iv"]["coef"] - 2.0) < 0.3
    assert pipe_iv.ctx.causal_result["method"] == "iv"
    assert pipe_iv.ctx.to_dict()["causal_method"] == "iv"

    # 2. Causal DAG audit attachment
    dag_payload = pipe_iv.run_causal_dag_audit(
        package={
            "x_construct": "T",
            "y_construct": "Y",
            "variable_jobs": [{"var": "W", "job": "挡住T名单选择与Y事前环境", "timing": "pre"}],
            "mechanism_channels": ["M1"],
        }
    )
    assert dag_payload["summary"]["passed"] is True
    assert pipe_iv.ctx.causal_dag_audit["summary"]["passed"] is True
    assert pipe_iv.ctx.to_dict()["causal_dag_passed"] is True
