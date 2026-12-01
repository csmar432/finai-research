"""Comprehensive tests for Wave-2 Executable Adversarial Referee & R&R Workbench.

Covers:
1. All 8 executable econometric attacks in ``scripts/core/adversarial_referee.py``
2. Synthetic panel with injected single-cluster outlier -> exact detection & downgrade flag
3. Synthetic panel with injected pre-trend violation -> exact HonestDiD M_bar* breakdown & downgrade flag
4. Weak-IV Anderson-Rubin & RDD bandwidth sensitivity
5. ``RefereeResponseBuilder`` -> ``REFEREE_RESPONSE.md`` passes
   ``numeric_provenance.bind_and_audit_manuscript(..., strict=True)`` with 0 drift & 0 unbound floats
6. ``scripts/core/rr_workbench.py`` -> parses ``llm_reviewer`` JSON & Markdown reports,
   attaches adversarial evidence, exports valid MD + LaTeX letters and Studio JSON payload
7. ``scripts/core/llm_reviewer.py`` -> ``run_adversarial_falsification`` delegation
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.core.adversarial_referee import (
    ALL_ATTACK_NAMES,
    AdversarialRefereeAgent,
    AttackResult,
    FalsificationExecutor,
    RefereeResponseBuilder,
)
from scripts.core.llm_reviewer import LLMReviewer, run_adversarial_falsification
from scripts.core.numeric_provenance import NumericLedger, bind_and_audit_manuscript
from scripts.core.rr_workbench import (
    COMMENT_CATEGORIES,
    RefereeComment,
    attach_adversarial_results,
    build_rr_workbench_payload,
    export_response_latex,
    export_response_markdown,
    parse_llm_reviewer_json,
    parse_markdown_referee_report,
    write_rr_bundle,
)


# ─── Synthetic Data Generators ──────────────────────────────────────────────


def _make_clean_did_panel(
    *,
    n_units: int = 60,
    n_periods: int = 10,
    treat_start: int = 5,
    true_effect: float = 2.0,
    seed: int = 7,
) -> tuple[pd.DataFrame, dict]:
    """Clean parallel-trend panel where all DID/panel attacks should SURVIVE."""
    rng = np.random.default_rng(seed)
    rows = []
    for u in range(n_units):
        treated_unit = 1 if u < n_units // 2 else 0
        province = f"P{u % 8}"
        unit_fe = rng.normal(0.0, 1.0)
        for t in range(n_periods):
            time_fe = 0.25 * t
            did = 1.0 if (treated_unit and t >= treat_start) else 0.0
            x1 = rng.normal(0.0, 1.0)
            x2 = rng.normal(0.0, 1.0)
            x3 = rng.normal(0.0, 1.0)
            eps = rng.normal(0.0, 0.30)
            y = unit_fe + time_fe + true_effect * did + 0.6 * x1 - 0.4 * x2 + 0.3 * x3 + eps
            rows.append(
                {
                    "unit_id": u,
                    "year": 2010 + t,
                    "province": province,
                    "treated_unit": treated_unit,
                    "did": did,
                    "event_time": (t - treat_start) if treated_unit else np.nan,
                    "x1": x1,
                    "x2": x2,
                    "x3": x3,
                    "y": y,
                }
            )
    df = pd.DataFrame(rows)
    pkg = {
        "design_type": "did",
        "y_col": "y",
        "treat_col": "did",
        "unit_col": "unit_id",
        "time_col": "year",
        "group_col": "province",
        "event_time_col": "event_time",
        "controls": ["x1", "x2", "x3"],
    }
    return df, pkg


def _make_single_cluster_outlier_panel(seed: int = 101) -> tuple[pd.DataFrame, dict]:
    """Panel where true effect is 0 everywhere EXCEPT a massive outlier in province P0."""
    rng = np.random.default_rng(seed)
    rows = []
    n_units = 48
    n_periods = 8
    treat_start = 4
    for u in range(n_units):
        treated_unit = 1 if u < n_units // 2 else 0
        province = f"P{u % 8}"
        unit_fe = rng.normal(0.0, 0.5)
        for t in range(n_periods):
            did = 1.0 if (treated_unit and t >= treat_start) else 0.0
            x1 = rng.normal(0.0, 1.0)
            x2 = rng.normal(0.0, 1.0)
            outlier_boost = 12.0 * did if province == "P0" else 0.0
            y = unit_fe + 0.2 * t + outlier_boost + 0.4 * x1 - 0.3 * x2 + rng.normal(0.0, 0.6)
            rows.append(
                {
                    "unit_id": u,
                    "year": 2012 + t,
                    "province": province,
                    "did": did,
                    "event_time": (t - treat_start) if treated_unit else np.nan,
                    "x1": x1,
                    "x2": x2,
                    "y": y,
                }
            )
    df = pd.DataFrame(rows)
    pkg = {
        "design_type": "did",
        "y_col": "y",
        "treat_col": "did",
        "unit_col": "unit_id",
        "time_col": "year",
        "group_col": "province",
        "event_time_col": "event_time",
        "controls": ["x1", "x2"],
    }
    return df, pkg


def _make_pretrend_violated_panel(seed: int = 202) -> tuple[pd.DataFrame, dict]:
    """Panel where treated units have a strong differential pre-trend and tiny real jump."""
    rng = np.random.default_rng(seed)
    rows = []
    n_units = 40
    n_periods = 10
    treat_start = 5
    for u in range(n_units):
        treated_unit = 1 if u < n_units // 2 else 0
        province = f"P{u % 8}"
        unit_fe = rng.normal(0.0, 0.5)
        for t in range(n_periods):
            did = 1.0 if (treated_unit and t >= treat_start) else 0.0
            x1 = rng.normal(0.0, 1.0)
            x2 = rng.normal(0.0, 1.0)
            # Strong linear pre-trend for treated group with zero real jump drives apparent DID
            pretrend = 0.85 * t if treated_unit else 0.0
            y = unit_fe + 0.1 * t + pretrend + 0.5 * x1 - 0.3 * x2 + rng.normal(0.0, 0.35)
            rows.append(
                {
                    "unit_id": u,
                    "year": 2010 + t,
                    "province": province,
                    "did": did,
                    "event_time": (t - treat_start) if treated_unit else np.nan,
                    "x1": x1,
                    "x2": x2,
                    "y": y,
                }
            )
    df = pd.DataFrame(rows)
    pkg = {
        "design_type": "did",
        "y_col": "y",
        "treat_col": "did",
        "unit_col": "unit_id",
        "time_col": "year",
        "group_col": "province",
        "event_time_col": "event_time",
        "controls": ["x1", "x2"],
    }
    return df, pkg


def _make_iv_dataset(*, first_stage_strength: float = 1.2, seed: int = 303) -> tuple[pd.DataFrame, dict]:
    rng = np.random.default_rng(seed)
    n = 300
    z = rng.normal(0.0, 1.0, n)
    x1 = rng.normal(0.0, 1.0, n)
    u = rng.normal(0.0, 1.0, n)
    d = first_stage_strength * z + 0.5 * x1 + 0.7 * u + rng.normal(0.0, 0.8, n)
    y = 1.5 * d + 0.6 * x1 + 0.8 * u + rng.normal(0.0, 0.8, n)
    df = pd.DataFrame({"y": y, "d": d, "z": z, "x1": x1})
    pkg = {
        "design_type": "iv",
        "y_col": "y",
        "endog_col": "d",
        "iv_col": "z",
        "controls": ["x1"],
    }
    return df, pkg


def _make_rdd_dataset(seed: int = 404) -> tuple[pd.DataFrame, dict]:
    rng = np.random.default_rng(seed)
    n = 600
    r = rng.uniform(-2.0, 2.0, n)
    treat = (r >= 0.0).astype(float)
    y = 1.0 + 0.6 * r + 2.2 * treat - 0.2 * r * treat + rng.normal(0.0, 0.5, n)
    df = pd.DataFrame({"y": y, "score": r})
    pkg = {
        "design_type": "rdd",
        "y_col": "y",
        "running_col": "score",
        "cutoff": 0.0,
        "bandwidth": 1.0,
    }
    return df, pkg


# ═════════════════════════════════════════════════════════════════════════════
# 1. All 8 Executable Attacks Run Cleanly
# ═════════════════════════════════════════════════════════════════════════════


class TestEightExecutableAttacks:
    def test_all_eight_attacks_registered_and_executable(self):
        assert len(ALL_ATTACK_NAMES) == 8
        executor = FalsificationExecutor()

        # Panel / DID attacks (6)
        did_df, did_pkg = _make_clean_did_panel()
        panel_attacks = (
            "rambachan_roth_breakdown",
            "oster_delta_bound",
            "leave_one_group_out",
            "timing_placebo_shift",
            "alt_clustering_twoway",
            "leamer_eba_sign_flip",
        )
        for atk in panel_attacks:
            res = executor.execute(atk, did_df, did_pkg)
            assert isinstance(res, AttackResult)
            assert res.attack_name == atk
            assert res.status == "SURVIVED", f"{atk} unexpectedly returned {res.status}: {res.summary}"
            assert res.breakdown_threshold is not None
            assert res.breaks_headline is False

        # IV attack (7)
        iv_df, iv_pkg = _make_iv_dataset(first_stage_strength=1.2)
        iv_res = executor.execute("anderson_rubin_weak_iv", iv_df, iv_pkg)
        assert iv_res.status == "SURVIVED", iv_res.summary
        assert iv_res.details["first_stage_f"] > 10.0
        assert iv_res.details["ar_ci_bounded"] is True
        assert iv_res.details["ar_ci_95"][0] < 1.5 < iv_res.details["ar_ci_95"][1]

        # RDD attack (8)
        rdd_df, rdd_pkg = _make_rdd_dataset()
        rdd_res = executor.execute("rdd_bandwidth_halving", rdd_df, rdd_pkg)
        assert rdd_res.status == "SURVIVED", rdd_res.summary
        assert abs(rdd_res.baseline_coef - 2.2) < 0.3
        assert rdd_res.details["sign_flip"] is False

    def test_weak_iv_breaks_anderson_rubin_attack(self):
        executor = FalsificationExecutor()
        weak_df, weak_pkg = _make_iv_dataset(first_stage_strength=0.02, seed=999)
        res = executor.execute("anderson_rubin_weak_iv", weak_df, weak_pkg)
        assert res.status in ("BROKEN", "FRAGILE")
        assert res.details["first_stage_f"] < 10.0


# ═════════════════════════════════════════════════════════════════════════════
# 2. Injected Failure Modes: Single-Cluster Outlier & Pre-Trend Violation
# ═════════════════════════════════════════════════════════════════════════════


class TestAdversarialDetectionAndDowngrade:
    def test_single_cluster_outlier_detected_and_flags_downgrade(self):
        df, pkg = _make_single_cluster_outlier_panel()
        agent = AdversarialRefereeAgent()
        report = agent.run(df, pkg)

        assert report.verdict == "BROKEN"
        assert report.claim_downgrade_recommended is True
        assert "leave_one_group_out" in report.breaking_attacks

        logo = next(r for r in report.attacks_run if r.attack_name == "leave_one_group_out")
        assert logo.status == "BROKEN"
        assert logo.breaks_headline is True
        assert logo.details["worst_group"] == "P0"
        assert logo.breakdown_threshold is not None and logo.breakdown_threshold > 0.10
        assert len(report.downgrade_reasons) >= 1

    def test_pretrend_violation_detected_with_exact_m_bar_star_and_downgrade(self):
        df, pkg = _make_pretrend_violated_panel()
        agent = AdversarialRefereeAgent()
        report = agent.run(df, pkg)

        assert report.verdict == "BROKEN"
        assert report.claim_downgrade_recommended is True
        assert "rambachan_roth_breakdown" in report.breaking_attacks

        rr = next(r for r in report.attacks_run if r.attack_name == "rambachan_roth_breakdown")
        assert rr.status == "BROKEN"
        assert rr.threshold_name == "M_bar_star"
        assert rr.breakdown_threshold is not None and rr.breakdown_threshold < 1.0
        assert rr.details["pretrend_pval"] < 0.05

        # Timing placebo should also catch the differential pre-trend
        placebo = next(r for r in report.attacks_run if r.attack_name == "timing_placebo_shift")
        assert placebo.status == "BROKEN"

    def test_clean_panel_survives_with_no_downgrade(self):
        df, pkg = _make_clean_did_panel()
        agent = AdversarialRefereeAgent()
        report = agent.run(df, pkg)

        assert report.verdict == "SURVIVED"
        assert report.claim_downgrade_recommended is False
        assert report.breaking_attacks == []
        assert len(report.attacks_run) == 6


# ═════════════════════════════════════════════════════════════════════════════
# 3. RefereeResponseBuilder + NumericLedger 0-Drift Audit
# ═════════════════════════════════════════════════════════════════════════════


class TestRefereeResponseNumericProvenance:
    @pytest.mark.parametrize("macro_syntax", ["mustache", "latex"])
    def test_referee_response_passes_strict_numeric_audit_zero_drift(
        self, macro_syntax: str, tmp_path: Path
    ):
        df, pkg = _make_pretrend_violated_panel()
        agent = AdversarialRefereeAgent()
        report = agent.run(df, pkg)

        builder = RefereeResponseBuilder()
        md_text, populated_ledger = builder.build_markdown(
            report, macro_syntax=macro_syntax
        )
        assert isinstance(populated_ledger, NumericLedger)
        assert len(populated_ledger) > 10

        audit = bind_and_audit_manuscript(md_text, populated_ledger, strict=True)
        assert audit.passed is True, f"Audit failed: {audit.summary} -> {audit.findings}"
        assert audit.drift_count == 0
        assert audit.unbound_macros == []
        assert audit.unbound_float_count == 0
        assert len(audit.bound_macros) >= 15

        # LaTeX appendix table + disk artifacts
        artifacts = builder.write_artifacts(
            report, tmp_path, ledger=populated_ledger, macro_syntax=macro_syntax
        )
        assert artifacts["markdown"].is_file()
        assert artifacts["latex_table"].is_file()
        assert artifacts["json"].is_file()

        tex = artifacts["latex_table"].read_text(encoding="utf-8")
        assert r"\begin{table}" in tex
        assert r"\toprule" in tex and r"\bottomrule" in tex
        assert r"\empval{redteam." in tex


# ═════════════════════════════════════════════════════════════════════════════
# 4. R&R Workbench: Parsing, Evidence Linking, MD/LaTeX Export & Studio Payload
# ═════════════════════════════════════════════════════════════════════════════


class TestRRWorkbench:
    def _sample_llm_reviewer_json(self) -> dict:
        return {
            "venue": "AER",
            "language": "en",
            "overall_recommendation": "Revise and Resubmit",
            "aggregate_score": 6.2,
            "scores": {
                "methodology_rigor": {
                    "score": 5.5,
                    "justification": "Pre-trends and parallel trend violations are not stress-tested with HonestDiD.",
                },
                "novelty": {"score": 7.5, "justification": "Strong question."},
                "clarity": {
                    "score": 6.0,
                    "justification": "Economic magnitude as percent of pre-treatment mean is missing.",
                },
                "reproducibility": {
                    "score": 6.5,
                    "justification": "AEA replication package and sample construction flow need detail.",
                },
                "significance": {"score": 7.0, "justification": "Relevant policy topic."},
            },
            "strengths": ["Clear research question"],
            "weaknesses": [
                "Check sensitivity to single province outlier via leave-one-out cluster test.",
                "Discuss mechanism channels without post-treatment bad controls.",
                "Report Oster omitted variable bounds in the appendix.",
            ],
        }

    def test_parse_llm_reviewer_json_and_export_md_and_latex(self, tmp_path: Path):
        comments = parse_llm_reviewer_json(self._sample_llm_reviewer_json())
        assert len(comments) >= 5
        for c in comments:
            assert isinstance(c, RefereeComment)
            assert c.category in COMMENT_CATEGORIES
            assert c.id.startswith("R1-C")

        categories_found = {c.category for c in comments}
        assert "Identification" in categories_found
        assert "Mechanism" in categories_found
        assert "Magnitude" in categories_found
        assert "Replication" in categories_found

        # Attach executable adversarial report
        df, pkg = _make_clean_did_panel()
        report = AdversarialRefereeAgent().run(df, pkg)
        enriched = attach_adversarial_results(comments, report)
        linked = [c for c in enriched if c.attack_result is not None]
        assert len(linked) >= 2
        assert any(c.status == "addressed" for c in linked)

        # Export Markdown + LaTeX + Studio payload
        md_letter = export_response_markdown(
            enriched,
            manuscript_title="Carbon Trading and Green Innovation",
            venue="American Economic Review",
            report=report,
            ledger=report.ledger,
        )
        assert "# Response to Referees" in md_letter
        assert "## Summary Matrix of Referee Comments" in md_letter
        assert "## Point-by-Point Responses" in md_letter

        tex_letter = export_response_latex(
            enriched,
            manuscript_title="Carbon Trading and Green Innovation",
            venue="American Economic Review",
            report=report,
            ledger=report.ledger,
        )
        assert r"\documentclass[11pt]{article}" in tex_letter
        assert r"\begin{tabular}" in tex_letter
        assert r"\textbf{Referee Comment:}" in tex_letter
        assert r"\textbf{Author Response:}" in tex_letter
        assert r"\end{document}" in tex_letter

        bundle = write_rr_bundle(
            enriched,
            tmp_path,
            manuscript_title="Carbon Trading and Green Innovation",
            venue="AER",
            report=report,
            ledger=report.ledger,
        )
        assert bundle["markdown"].is_file()
        assert bundle["latex"].is_file()
        assert bundle["json"].is_file()

        payload = build_rr_workbench_payload(enriched, report=report)
        assert payload["schema_version"] == "1.0"
        assert payload["summary"]["total_comments"] == len(enriched)
        assert payload["summary"]["verdict"] == "SURVIVED"
        assert set(payload["summary"]["by_category"].keys()) == set(COMMENT_CATEGORIES)
        assert json.loads(bundle["json"].read_text(encoding="utf-8"))["summary"]["verdict"] == "SURVIVED"

    def test_parse_markdown_referee_report(self):
        md = """
# Referee 1
## Major Comments
1. The identification strategy may suffer from pre-trend violations; please run HonestDiD.
2. Mechanism tests include post-treatment bad controls; use two-step T->M instead.

## Minor Comments
- Please document sample attrition and AEA replication code availability.

# Referee 2
## Major Comments
- Check two-way clustering standard errors at firm and year level.
"""
        comments = parse_markdown_referee_report(md)
        assert len(comments) == 4
        assert comments[0].referee == "Referee 1"
        assert comments[0].category == "Identification"
        assert comments[0].severity == "major"
        assert comments[1].category == "Mechanism"
        assert comments[2].category == "Replication"
        assert comments[2].severity == "minor"
        assert comments[3].referee == "Referee 2"
        assert comments[3].category == "Robustness"


# ═════════════════════════════════════════════════════════════════════════════
# 5. llm_reviewer.py Integration Helper
# ═════════════════════════════════════════════════════════════════════════════


class TestLLMReviewerAdversarialIntegration:
    def test_module_and_method_helper_delegate_cleanly(self):
        df, pkg = _make_clean_did_panel()

        rep_fn = run_adversarial_falsification(df, pkg)
        assert rep_fn.verdict == "SURVIVED"
        assert len(rep_fn.attacks_run) == 6

        reviewer = LLMReviewer(enable_cache=False)
        rep_method = reviewer.run_adversarial_falsification(
            df, pkg, include_attacks=["oster_delta_bound", "alt_clustering_twoway"]
        )
        assert rep_method.verdict == "SURVIVED"
        assert [a.attack_name for a in rep_method.attacks_run] == [
            "oster_delta_bound",
            "alt_clustering_twoway",
        ]
