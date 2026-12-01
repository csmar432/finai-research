"""
Tests for scripts/research_framework/dsl_ppi_econometrics.py and
Chinese clause-matching / economic-variable annotation in
scripts/core/text_data_pipeline.py.
"""

from __future__ import annotations

import json
import numpy as np
import pandas as pd
import pytest

from scripts.core.text_data_pipeline import (
    EconomicAnnotation,
    SentimentAnalyzer,
    TextDataPipeline,
    annotate_economic_variable,
    batch_annotate_economic_variable,
)
from scripts.research_framework.dsl_ppi_econometrics import (
    DSLEstimator,
    PPIRegressor,
    StratifiedAuditSampler,
)


# ─── Helper DGPs with 15% Treatment-Correlated LLM False Positives ───────────


def _simulate_biased_llm_ols(
    rng: np.random.Generator,
    *,
    n: int = 1200,
    beta_true: float = 0.25,
    fpr_treated: float = 0.15,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Generate cross-sectional data where LLM Y_hat has 15% treatment-correlated FPR.

    Returns (X, Y_true, Y_hat, D) where X = [D, control].
    """
    D = rng.binomial(1, 0.5, size=n).astype(np.float64)
    Z = rng.normal(0.0, 1.0, size=n)
    # Continuous probability-style outcome (bounded linear probability / score)
    prob_y = np.clip(0.30 + beta_true * D + 0.10 * Z, 0.05, 0.90)
    Y_true = rng.binomial(1, prob_y).astype(np.float64)

    # Biased LLM classifier:
    # - Among treated (D=1) with Y_true=0, 15% false-positive rate (non-classical!)
    # - Plus small symmetric noise (3% flip) so Y_hat is imperfect everywhere
    Y_hat = Y_true.copy()
    fp_mask = (D == 1.0) & (Y_true == 0.0) & (rng.random(n) < fpr_treated)
    Y_hat[fp_mask] = 1.0
    sym_noise = rng.random(n) < 0.03
    Y_hat[sym_noise] = 1.0 - Y_hat[sym_noise]

    X = np.column_stack([D, Z])
    return X, Y_true, Y_hat, D


def _simulate_biased_llm_twfe(
    rng: np.random.Generator,
    *,
    n_units: int = 80,
    n_periods: int = 10,
    beta_true: float = 0.35,
    fpr_treated: float = 0.15,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Generate balanced panel DID with unit/time FE and 15% treated-post LLM FPR."""
    unit_ids = np.repeat(np.arange(n_units), n_periods)
    time_ids = np.tile(np.arange(n_periods), n_units)
    n = n_units * n_periods

    treated_unit = (unit_ids >= n_units // 2).astype(np.float64)
    post = (time_ids >= n_periods // 2).astype(np.float64)
    D_it = treated_unit * post

    alpha_i = np.repeat(rng.normal(0.0, 0.6, size=n_units), n_periods)
    gamma_t = np.tile(rng.normal(0.0, 0.4, size=n_periods), n_units)
    eps = rng.normal(0.0, 0.5, size=n)

    Y_true = alpha_i + gamma_t + beta_true * D_it + eps

    # LLM prediction tracks Y_true well overall, but adds a 15% treatment-correlated
    # positive misclassification spike (non-classical error correlated with D_it)
    spike = (D_it == 1.0).astype(np.float64) * rng.binomial(1, fpr_treated, size=n)
    Y_hat = Y_true + spike + rng.normal(0.0, 0.15, size=n)

    X = D_it.reshape(-1, 1)
    return X, Y_true, Y_hat, unit_ids, time_ids, D_it


def _simulate_biased_llm_dsl_joint(
    rng: np.random.Generator,
    *,
    n: int = 1200,
    beta_true: float = 0.80,
    fpr_rate: float = 0.15,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Generate data where BOTH regressor X_hat and outcome Y_hat have LLM error."""
    X_bin_true = rng.binomial(1, 0.45, size=n).astype(np.float64)
    ctrl = rng.normal(0.0, 1.0, size=n)
    eps = rng.normal(0.0, 0.7, size=n)
    Y_true = 0.5 + beta_true * X_bin_true + 0.3 * ctrl + eps

    # Non-classical error in X_hat: 15% false positive rate when Y_true > median
    X_bin_hat = X_bin_true.copy()
    high_y = Y_true > np.median(Y_true)
    x_fp = (X_bin_true == 0.0) & high_y & (rng.random(n) < fpr_rate)
    X_bin_hat[x_fp] = 1.0

    # Non-classical error in Y_hat: 15% upward shift when X_bin_true == 1
    Y_hat = Y_true + (X_bin_true == 1.0) * (rng.random(n) < fpr_rate) * 1.0 + rng.normal(0.0, 0.2, size=n)

    X_true = np.column_stack([X_bin_true, ctrl])
    X_hat = np.column_stack([X_bin_hat, ctrl])
    return X_true, X_hat, Y_true, Y_hat


def _simulate_biased_llm_iv(
    rng: np.random.Generator,
    *,
    n: int = 1500,
    beta_true: float = 0.60,
    fpr_rate: float = 0.15,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Generate IV DGP with endogenous X, instrument Z, and biased LLM outcome Y_hat."""
    Z = rng.normal(0.0, 1.0, size=n)
    W = rng.normal(0.0, 1.0, size=n)
    confounder = rng.normal(0.0, 1.0, size=n)

    X_endog = 0.8 * Z + 0.4 * W + 0.7 * confounder + rng.normal(0.0, 0.5, size=n)
    eps = 0.7 * confounder + rng.normal(0.0, 0.5, size=n)
    Y_true = 1.0 + beta_true * X_endog + 0.3 * W + eps

    # Biased LLM outcome: 15% rate of +1.5 upward error when X_endog > 0
    pos_x = (X_endog > 0).astype(np.float64)
    Y_hat = Y_true + pos_x * (rng.random(n) < fpr_rate) * 1.5 + rng.normal(0.0, 0.2, size=n)
    return X_endog, Z, W, Y_true, Y_hat


# ─── 1. Monte Carlo Coverage & Unbiasedness Tests (200 Replications) ─────────


class TestMonteCarloCoverage:
    """200-replication Monte Carlo verifying naive fails while PPI++/DSL recover beta."""

    def test_ols_ppi_and_dsl_monte_carlo_200_reps(self):
        rng = np.random.default_rng(20260401)
        n_reps = 200
        beta_true = 0.25

        naive_betas: list[float] = []
        naive_covered = 0
        ppi_betas: list[float] = []
        ppi_covered = 0
        dsl_betas: list[float] = []
        dsl_covered = 0
        se_ratios: list[float] = []

        ppi = PPIRegressor(alpha=0.05)
        dsl = DSLEstimator(alpha=0.05)

        for rep in range(n_reps):
            X, Y_true, Y_hat, D = _simulate_biased_llm_ols(
                rng, n=1800, beta_true=beta_true, fpr_treated=0.15
            )
            sampler = StratifiedAuditSampler(seed=1000 + rep)
            audit = sampler.sample(
                audit_fraction=0.20,
                treatment=D.astype(int),
                predicted_class=Y_hat.astype(int),
                allocation="proportional",
            )

            res_ppi = ppi.fit_ols(
                X,
                Y_hat,
                Y_true,
                audit_mask=audit.audit_mask,
                inclusion_probs=audit.inclusion_probs,
                feature_names=["treated", "control"],
                target_param="treated",
            )
            res_dsl = dsl.fit(
                X_hat=X,
                y_hat=Y_hat,
                y_true=Y_true,
                audit_mask=audit.audit_mask,
                inclusion_probs=audit.inclusion_probs,
                feature_names=["treated", "control"],
                target_param="treated",
            )

            naive_betas.append(res_ppi.naive_beta_hat)
            t_idx = res_ppi.param_names.index("treated")
            if res_ppi.naive_ci_low[t_idx] <= beta_true <= res_ppi.naive_ci_high[t_idx]:
                naive_covered += 1

            ppi_betas.append(res_ppi.beta_hat)
            lo, hi = res_ppi.ci
            if lo <= beta_true <= hi:
                ppi_covered += 1

            dsl_betas.append(res_dsl.beta_hat)
            d_lo, d_hi = res_dsl.ci
            if d_lo <= beta_true <= d_hi:
                dsl_covered += 1

            block = res_ppi.audit_block()
            if block["se_ratio_vs_audit_only"] is not None:
                se_ratios.append(block["se_ratio_vs_audit_only"])

        naive_cov = naive_covered / n_reps
        ppi_cov = ppi_covered / n_reps
        dsl_cov = dsl_covered / n_reps

        # Naive OLS must be severely biased and fail coverage
        assert abs(np.mean(naive_betas) - beta_true) > 0.04
        assert naive_cov < 0.60

        # PPI++ and DSL must recover true beta with valid 95% CI coverage in [0.91, 0.99]
        assert abs(np.mean(ppi_betas) - beta_true) < 0.015
        assert 0.91 <= ppi_cov <= 0.99, f"PPI++ OLS coverage={ppi_cov:.3f} outside [0.91, 0.99]"

        assert abs(np.mean(dsl_betas) - beta_true) < 0.015
        assert 0.91 <= dsl_cov <= 0.99, f"DSL OLS coverage={dsl_cov:.3f} outside [0.91, 0.99]"

        # PPI++ should improve efficiency over audit-only IPW
        assert np.mean(se_ratios) < 0.90

    def test_twfe_did_ppi_monte_carlo_200_reps(self):
        rng = np.random.default_rng(20260402)
        n_reps = 200
        beta_true = 0.35

        naive_betas: list[float] = []
        naive_covered = 0
        ppi_betas: list[float] = []
        ppi_covered = 0

        ppi = PPIRegressor(alpha=0.05)

        for rep in range(n_reps):
            X, Y_true, Y_hat, u_ids, t_ids, D_it = _simulate_biased_llm_twfe(
                rng, n_units=80, n_periods=10, beta_true=beta_true, fpr_treated=0.15
            )
            sampler = StratifiedAuditSampler(seed=2000 + rep)
            audit = sampler.sample(
                audit_fraction=0.25,
                treatment=D_it.astype(int),
                allocation="proportional",
            )
            res = ppi.fit_twfe_did(
                X,
                Y_hat,
                Y_true,
                unit_ids=u_ids,
                time_ids=t_ids,
                audit_mask=audit.audit_mask,
                inclusion_probs=audit.inclusion_probs,
                feature_names=["did_treat"],
                target_param="did_treat",
            )

            naive_betas.append(res.naive_beta_hat)
            if res.naive_ci_low[0] <= beta_true <= res.naive_ci_high[0]:
                naive_covered += 1

            ppi_betas.append(res.beta_hat)
            lo, hi = res.ci
            if lo <= beta_true <= hi:
                ppi_covered += 1

        naive_cov = naive_covered / n_reps
        ppi_cov = ppi_covered / n_reps

        assert abs(np.mean(naive_betas) - beta_true) > 0.10
        assert naive_cov < 0.60
        assert abs(np.mean(ppi_betas) - beta_true) < 0.02
        assert 0.91 <= ppi_cov <= 0.99, f"TWFE-DID PPI++ coverage={ppi_cov:.3f} outside [0.91, 0.99]"

    def test_dsl_joint_regressor_and_outcome_error_monte_carlo_200_reps(self):
        rng = np.random.default_rng(20260403)
        n_reps = 200
        beta_true = 0.80

        naive_betas: list[float] = []
        naive_covered = 0
        dsl_betas: list[float] = []
        dsl_covered = 0

        dsl = DSLEstimator(alpha=0.05)

        for rep in range(n_reps):
            X_true, X_hat, Y_true, Y_hat = _simulate_biased_llm_dsl_joint(
                rng, n=1200, beta_true=beta_true, fpr_rate=0.15
            )
            sampler = StratifiedAuditSampler(seed=3000 + rep)
            audit = sampler.sample(
                audit_fraction=0.25,
                predicted_class=X_hat[:, 0].astype(int),
                allocation="proportional",
            )
            res = dsl.fit(
                X_hat=X_hat,
                y_hat=Y_hat,
                X_true=X_true,
                y_true=Y_true,
                audit_mask=audit.audit_mask,
                inclusion_probs=audit.inclusion_probs,
                feature_names=["x_llm", "ctrl"],
                target_param="x_llm",
            )

            naive_betas.append(res.naive_beta_hat)
            t_idx = res.param_names.index("x_llm")
            if res.naive_ci_low[t_idx] <= beta_true <= res.naive_ci_high[t_idx]:
                naive_covered += 1

            dsl_betas.append(res.beta_hat)
            lo, hi = res.ci
            if lo <= beta_true <= hi:
                dsl_covered += 1

        naive_cov = naive_covered / n_reps
        dsl_cov = dsl_covered / n_reps

        assert abs(np.mean(naive_betas) - beta_true) > 0.10
        assert naive_cov < 0.50
        assert abs(np.mean(dsl_betas) - beta_true) < 0.025
        assert 0.91 <= dsl_cov <= 0.99, f"DSL joint coverage={dsl_cov:.3f} outside [0.91, 0.99]"

    def test_iv_2sls_ppi_monte_carlo_200_reps(self):
        rng = np.random.default_rng(20260404)
        n_reps = 200
        beta_true = 0.60

        naive_betas: list[float] = []
        naive_covered = 0
        iv_betas: list[float] = []
        iv_covered = 0
        f_stats: list[float] = []

        ppi = PPIRegressor(alpha=0.05)

        for rep in range(n_reps):
            X_endog, Z, W, Y_true, Y_hat = _simulate_biased_llm_iv(
                rng, n=1500, beta_true=beta_true, fpr_rate=0.15
            )
            sampler = StratifiedAuditSampler(seed=4000 + rep)
            audit = sampler.sample(
                audit_fraction=0.20,
                treatment=(X_endog > 0).astype(int),
                allocation="proportional",
            )
            res = ppi.fit_iv(
                X_endog,
                Z,
                Y_hat,
                Y_true,
                X_exog=W,
                audit_mask=audit.audit_mask,
                inclusion_probs=audit.inclusion_probs,
                endog_names=["x_endog"],
                exog_names=["w_ctrl"],
                target_param="x_endog",
            )

            naive_betas.append(res.naive_beta_hat)
            if res.naive_ci_low[0] <= beta_true <= res.naive_ci_high[0]:
                naive_covered += 1

            iv_betas.append(res.beta_hat)
            lo, hi = res.ci
            if lo <= beta_true <= hi:
                iv_covered += 1

            if res.diagnostics["first_stage_f"] is not None:
                f_stats.append(res.diagnostics["first_stage_f"])

        naive_cov = naive_covered / n_reps
        iv_cov = iv_covered / n_reps

        assert np.mean(f_stats) > 100.0
        assert abs(np.mean(naive_betas) - beta_true) > 0.05
        assert naive_cov < 0.60
        assert abs(np.mean(iv_betas) - beta_true) < 0.02
        assert 0.91 <= iv_cov <= 0.99, f"IV-2SLS PPI++ coverage={iv_cov:.3f} outside [0.91, 0.99]"


# ─── 2. StratifiedAuditSampler Tests ─────────────────────────────────────────


class TestStratifiedAuditSampler:
    def test_reproducibility_and_inclusion_probabilities(self):
        rng = np.random.default_rng(7)
        n = 500
        treatment = rng.binomial(1, 0.3, size=n)
        pred_class = rng.binomial(1, 0.4, size=n)
        strata = rng.choice(["east", "west", "central"], size=n)

        s1 = StratifiedAuditSampler(seed=123).sample(
            n_audit=100,
            treatment=treatment,
            strata=strata,
            predicted_class=pred_class,
            allocation="proportional",
        )
        s2 = StratifiedAuditSampler(seed=123).sample(
            n_audit=100,
            treatment=treatment,
            strata=strata,
            predicted_class=pred_class,
            allocation="proportional",
        )

        np.testing.assert_array_equal(s1.audit_indices, s2.audit_indices)
        np.testing.assert_allclose(s1.inclusion_probs, s2.inclusion_probs)
        assert s1.n_audit == 100
        assert int(s1.audit_mask.sum()) == 100
        assert np.all(s1.inclusion_probs > 0.0)
        assert np.all(s1.inclusion_probs <= 1.0)
        # Sum of inclusion probabilities across all units equals n_audit
        assert np.isclose(np.sum(s1.inclusion_probs), 100.0, atol=1e-6)

    def test_equal_and_neyman_allocation_and_dataframe(self):
        df = pd.DataFrame(
            {
                "treat": [0] * 400 + [1] * 100,
                "pred": ([0, 1] * 250),
                "proxy": np.linspace(0.0, 10.0, 500),
            }
        )
        eq = StratifiedAuditSampler(seed=9).sample_dataframe(
            df, n_audit=100, treatment_col="treat", predicted_col="pred", allocation="equal"
        )
        assert eq.n_audit == 100
        counts = [v["n_audit"] for v in eq.stratum_summary.values()]
        assert max(counts) - min(counts) <= 1

        ney = StratifiedAuditSampler(seed=9).sample(
            n_audit=100,
            treatment=df["treat"],
            allocation="neyman",
            neyman_std=df["proxy"].to_numpy(),
        )
        assert ney.n_audit == 100
        assert np.all(ney.inclusion_probs > 0)

    def test_invalid_budget_raises(self):
        with pytest.raises(ValueError, match="smaller than the number of strata"):
            StratifiedAuditSampler(seed=1).sample(
                n_audit=2,
                strata=["a", "b", "c", "d"],
            )


# ─── 3. Audit Block Schema, No-Leakage, and DSL Regressor-Only Tests ─────────


class TestAuditBlockAndSafety:
    def test_audit_block_schema_and_json_serializable(self):
        rng = np.random.default_rng(99)
        X, Y_true, Y_hat, D = _simulate_biased_llm_ols(rng, n=600, beta_true=0.25)
        audit = StratifiedAuditSampler(seed=5).sample(
            n_audit=120, treatment=D.astype(int), predicted_class=Y_hat.astype(int)
        )
        df_X = pd.DataFrame(X, columns=["policy_treat", "firm_size"])

        res = DSLEstimator().fit(
            X_hat=df_X,
            y_hat=Y_hat,
            y_true=Y_true,
            audit_mask=audit.audit_mask,
            inclusion_probs=audit.inclusion_probs,
            target_param="policy_treat",
        )
        block = res.audit_block()

        # Must serialize cleanly to JSON for empirical_package.json
        serialized = json.dumps(block)
        parsed = json.loads(serialized)

        assert parsed["method"] == "DSL"
        assert parsed["estimator_mode"] == "ols"
        assert parsed["error_side"] == "outcome"
        assert parsed["n_total"] == 600
        assert parsed["n_audit"] == 120
        assert parsed["target_param"] == "policy_treat"
        assert parsed["source_type"] == "llm_annotated_debiased"
        assert 0.0 <= parsed["lambda_star"] <= 1.0
        for key in ("coef", "se", "ci_low", "ci_high", "p_value"):
            assert key in parsed["naive"]
            assert key in parsed["debiased"]
        assert "policy_treat" in parsed["all_params"]
        assert "error_treatment_corr" in parsed["diagnostics"]
        assert "Debiased" in res.summary()

    def test_no_leakage_from_unaudited_gold_labels(self):
        rng = np.random.default_rng(55)
        X_true, X_hat, Y_true, Y_hat = _simulate_biased_llm_dsl_joint(rng, n=500)
        audit = StratifiedAuditSampler(seed=11).sample(
            n_audit=125, predicted_class=X_hat[:, 0].astype(int)
        )

        # Corrupt all unaudited rows of Y_true and X_true with NaN / extreme values
        Y_corrupt = Y_true.copy()
        Y_corrupt[~audit.audit_mask] = np.nan
        X_corrupt = X_true.copy()
        X_corrupt[~audit.audit_mask] = 1e9

        res_clean = DSLEstimator().fit(
            X_hat=X_hat,
            y_hat=Y_hat,
            X_true=X_true,
            y_true=Y_true,
            audit_mask=audit.audit_mask,
            inclusion_probs=audit.inclusion_probs,
        )
        res_corrupt = DSLEstimator().fit(
            X_hat=X_hat,
            y_hat=Y_hat,
            X_true=X_corrupt,
            y_true=Y_corrupt,
            audit_mask=audit.audit_mask,
            inclusion_probs=audit.inclusion_probs,
        )

        np.testing.assert_allclose(res_clean.debiased_coef, res_corrupt.debiased_coef, rtol=1e-12)
        np.testing.assert_allclose(res_clean.debiased_se, res_corrupt.debiased_se, rtol=1e-12)
        assert res_clean.lambda_star == pytest.approx(res_corrupt.lambda_star, rel=1e-12)

    def test_dsl_regressor_only_error_and_twfe_mode(self):
        rng = np.random.default_rng(77)
        n_units, n_periods = 30, 8
        n = n_units * n_periods
        u_ids = np.repeat(np.arange(n_units), n_periods)
        t_ids = np.tile(np.arange(n_periods), n_units)

        x_true = rng.binomial(1, 0.4, size=n).astype(np.float64)
        alpha_i = np.repeat(rng.normal(0, 0.5, size=n_units), n_periods)
        gamma_t = np.tile(rng.normal(0, 0.3, size=n_periods), n_units)
        y_obs = alpha_i + gamma_t + 1.2 * x_true + rng.normal(0, 0.4, size=n)

        # Misclassified regressor X_hat (15% random flip)
        x_hat = x_true.copy()
        flip = rng.random(n) < 0.15
        x_hat[flip] = 1.0 - x_hat[flip]

        audit = StratifiedAuditSampler(seed=3).sample(
            audit_fraction=0.35, predicted_class=x_hat.astype(int)
        )
        res = DSLEstimator().fit(
            X_hat=x_hat,
            y_hat=y_obs,
            X_true=x_true,
            audit_mask=audit.audit_mask,
            inclusion_probs=audit.inclusion_probs,
            unit_ids=u_ids,
            time_ids=t_ids,
            feature_names=["llm_disclosure"],
            target_param="llm_disclosure",
        )
        assert res.estimator_mode == "twfe_did"
        assert res.error_side == "regressor"
        # Naive attenuated below 1.2; DSL should move closer to 1.2
        assert res.naive_beta_hat < 1.05
        assert abs(res.beta_hat - 1.2) < abs(res.naive_beta_hat - 1.2)


# ─── 4. Regression Tests for text_data_pipeline.py ───────────────────────────


class TestChineseClauseMatchingAndAnnotation:
    def test_chinese_positive_clause_matching_fixed(self):
        sa = SentimentAnalyzer()
        text = "报告期内公司营业收入大幅增长，净利润显著提升，盈利能力稳健，核心竞争力持续增强。"
        res = sa.analyze(text)
        assert res["positive_count"] >= 4
        assert res["negative_count"] == 0
        assert res["sentiment_score"] > 0.05
        assert res["sentiment_score"] <= 1.0
        assert res["sentiment_label"] == "positive"

    def test_chinese_negative_clause_matching_fixed(self):
        sa = SentimentAnalyzer()
        text = "受外部冲击影响，公司面临流动性风险与债务风险，毛利率下降，出现商誉减值和亏损。"
        res = sa.analyze(text)
        assert res["negative_count"] >= 5
        assert res["positive_count"] == 0
        assert res["sentiment_score"] < -0.05
        assert res["sentiment_score"] >= -1.0
        assert res["sentiment_label"] == "negative"

    def test_chinese_longest_match_no_double_counting(self):
        sa = SentimentAnalyzer()
        # "大幅增长" contains "增长"; longest-first regex should count it once, not twice
        res = sa.analyze("公司业绩大幅增长。")
        assert res["positive_count"] == 1

    def test_annotate_economic_variable_offline_rubric(self):
        text_pos = "公司持续加大绿色研发投入，本年度新增绿色专利18项，积极推进碳中和与低碳技术改造。"
        ann = annotate_economic_variable(text_pos, "green_innovation", scale="binary")
        assert isinstance(ann, EconomicAnnotation)
        assert ann.value == 1
        assert ann.label == "positive"
        assert ann.source_type == "llm_annotated"
        assert ann.metadata["source_type"] == "llm_annotated"
        assert ann.metadata["fallback_used"] is True
        assert len(ann.evidence_spans) >= 1

        # Custom categorical rubric
        cat_ann = annotate_economic_variable(
            "公司面临显著的流动性风险和偿债压力。",
            "credit_regime",
            rubric={"categories": {"distressed": ["流动性风险", "偿债压力"], "healthy": ["现金流充裕"]}},
            scale="categorical",
        )
        assert cat_ann.value == "distressed"
        assert cat_ann.source_type == "llm_annotated"

    def test_annotate_economic_variable_llm_client_and_fallback(self):
        def fake_llm(_prompt: str) -> str:
            return json.dumps(
                {
                    "value": 1,
                    "label": "positive",
                    "confidence": 0.92,
                    "rationale": "Explicit green patent disclosure.",
                    "evidence_spans": ["新增绿色专利18项"],
                }
            )

        ann = annotate_economic_variable(
            "本年度新增绿色专利18项。",
            "green_innovation",
            llm_client=fake_llm,
            model="test-llm",
            scale="binary",
        )
        assert ann.value == 1
        assert ann.annotator == "test-llm"
        assert ann.source_type == "llm_annotated"
        assert ann.metadata["fallback_used"] is False

        def failing_llm(_prompt: str) -> str:
            raise RuntimeError("API timeout")

        fallback_ann = annotate_economic_variable(
            "公司持续推进低碳技术与绿色专利布局。",
            "green_innovation",
            llm_client=failing_llm,
            scale="binary",
        )
        assert fallback_ann.value == 1
        assert fallback_ann.annotator == "offline_rubric"
        assert fallback_ann.metadata["fallback_used"] is True
        assert "API timeout" in fallback_ann.metadata["fallback_reason"]

    def test_pipeline_method_and_batch_annotate(self):
        pipeline = TextDataPipeline()
        single = pipeline.annotate_economic_variable(
            "公司全面推进数字化转型和人工智能大模型应用。",
            "digital_transformation",
            scale="continuous",
        )
        assert single.source_type == "llm_annotated"
        assert isinstance(single.value, float) and single.value > 0

        batch = batch_annotate_economic_variable(
            ["推进碳中和与绿色专利建设。", "无相关事项披露。"],
            "green_innovation",
            scale="binary",
        )
        assert [a.value for a in batch] == [1, 0]
        assert all(a.source_type == "llm_annotated" for a in batch)
