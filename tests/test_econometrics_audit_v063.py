"""v0.6.3 Econometrics & Research Directions Numerical Audit Suite.

Covers root-cause numerical and contract regressions across:
  1. RobustnessRunner: exact treatment coef extraction after add_constant(prepend=True),
     unit-permuted placebo test, non-degenerate Oster bounds (oster_13), and check wiring
  2. ModernDiDEngine: CGM two-way clustered SE scaling (no 1/sqrt(N) shrinkage),
     MultiIndex pair factorization, WCR bootstrap FE re-projection, parallel_trends_test
     with treat_var="did", cohort Goodman-Bacon decomposition, staggered DID non-zero CIs,
     and non-inverted _honest_did_simplified breakdown
  3. MediationTest & DSLEstimator: cluster bootstrap multiplicity, continuous two-sided
     bootstrap p-values, high-dimensional FE overfitting guard & FE DoF correction
  4. gold_tables, causal_router, empirical_figures, and EnhancedPipeline:
     label fix, horizon >= 0 figure gate, singleton FE pruning, SDID cohort placebos,
     IV cross-sectional vs repeated-unit panel handling, non-DID pipeline routing,
     and honest_did_sensitivity unpacking + empirical_package figure persistence
  5. ResearchDirections: separated _runner_registry vs _registry (zero AttributeError
     across search_directions / get_all_as_dict / DirectionRecommender after importing
     all 12 domain modules), YAML-less legacy fallback, LiteratureParser.parse_arxiv &
     _extract_sections, and working domain run_regressions().
"""

from __future__ import annotations

import importlib
import json
import sys
import types
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest
import statsmodels.api as sm


# ─────────────────────────────────────────────────────────────────────────────
# Synthetic DGP Fixtures
# ─────────────────────────────────────────────────────────────────────────────


def _make_panel_dgp(
    n_units: int = 80,
    n_years: int = 6,
    true_did: float = 2.5,
    x1_beta: float = -4.0,
    x2_beta: float = 7.0,
    time_slope: float = 0.0,
    seed: int = 42,
) -> pd.DataFrame:
    """Panel with distinct control slopes (-4.0, +7.0) vs treatment (+2.5) to catch off-by-one bugs."""
    rng = np.random.default_rng(seed)
    rows = []
    years = list(range(2017, 2017 + n_years))
    for i in range(n_units):
        treated = int(i < n_units // 2)
        g_i = 2019 if (treated and i % 2 == 0) else (2020 if treated else 9999)
        u_fe = rng.normal(0.0, 0.5)
        for yr in years:
            post = int(yr >= 2019)
            did = int(yr >= g_i)
            x1 = rng.normal(0.0, 1.0) + 0.4 * did
            x2 = rng.normal(0.0, 1.0) - 0.3 * did
            z_iv = rng.normal(0.0, 1.0)
            y = (
                10.0
                + u_fe
                + time_slope * (yr - 2017)
                + true_did * did
                + x1_beta * x1
                + x2_beta * x2
                + rng.normal(0.0, 0.35)
            )
            alt_y = 5.0 + 1.8 * did + 2.0 * x1 + rng.normal(0.0, 0.3)
            rows.append(
                {
                    "ticker": f"F{i:03d}",
                    "year": yr,
                    "post": post,
                    "treat": treated,
                    "did": did,
                    "y": y,
                    "alt_y": alt_y,
                    "x1": x1,
                    "x2": x2,
                    "z": z_iv + 0.8 * did,
                    "province": f"P{i % 8}",
                    "industry": "mfg" if (i % 3 == 0) else "tech",
                }
            )
    return pd.DataFrame(rows)


# ─────────────────────────────────────────────────────────────────────────────
# 1. RobustnessRunner Exact Indexing, Placebo, Oster & Check Wiring
# ─────────────────────────────────────────────────────────────────────────────


class TestRobustnessRunnerAudit:
    def test_exact_treatment_coef_extraction_not_control_or_const(self):
        from scripts.research_framework.robustness_runner import RobustnessRunner

        df = _make_panel_dgp(true_did=2.5, x1_beta=-4.0, x2_beta=7.0)
        runner = RobustnessRunner(
            df=df,
            baseline_result={"coef": 2.5, "se": 0.05, "pval": 0.0001},
            y_var="y",
            treat_var="did",
            time_var="post",
            unit_var="ticker",
            x_vars=["x1", "x2"],
        )

        # _get_result must recover ~2.5 (treatment), NEVER +7.0 (x2) or +10.0 (const)
        coef, se, pval = runner._get_result(df)
        assert coef == pytest.approx(2.5, abs=0.25)
        assert se > 0 and pval < 0.001

        # _get_result_with_y must recover ~1.8 on alt_y, NEVER +2.0 (x1) or +5.0 (const)
        alt_res = runner._test_replace_depvar({"alt_y_var": "alt_y"})
        assert alt_res.did_coef == pytest.approx(1.8, abs=0.25)

        # _get_result_with_x must recover treatment effect on subset of controls
        ctrl_res = runner._test_change_control({"alt_x_vars": ["x1"]})
        assert np.isfinite(ctrl_res.did_coef)
        assert abs(ctrl_res.did_coef - (-4.0)) > 1.0  # not x1's slope

        # _test_change_cluster must extract treatment coef (~2.5), not x2 (+7.0)
        cl_res = runner._test_change_cluster({"cluster_var": "province"})
        assert cl_res.did_coef == pytest.approx(2.5, abs=0.25)

        # _test_lagged_depvar must extract DID coef (~2.5) AND y_lag coef (NOT const ~10.0!)
        lag_res = runner._test_lagged_depvar({"n_lags": 1})
        assert lag_res.did_coef == pytest.approx(2.5, abs=0.45)
        assert abs(lag_res.details["lag_coef"]) < 2.0  # const is ~10, lag slope is near 0

    def test_unit_permuted_placebo_null_distribution_and_details(self):
        from scripts.research_framework.robustness_runner import RobustnessRunner

        df = _make_panel_dgp(true_did=2.5)
        runner = RobustnessRunner(
            df=df,
            baseline_result={"coef": 2.5, "se": 0.05, "pval": 0.0001},
            y_var="y",
            treat_var="did",
            time_var="post",
            unit_var="ticker",
            x_vars=["x1", "x2"],
        )
        res = runner._test_placebo({"n_permutations": 120, "seed": 123})
        assert res.did_coef == pytest.approx(2.5, abs=0.25)
        # Strong true effect (2.5) must be in extreme tail of unit-permuted placebos
        assert res.did_pval < 0.05
        assert res.is_significant is True
        p_coefs = np.asarray(res.details["placebo_coefs"], dtype=float)
        p_pvals = np.asarray(res.details["placebo_pvals"], dtype=float)
        assert len(p_coefs) == 120 and len(p_pvals) == 120
        # Placebo distribution must be genuinely centered near 0 (NOT constant obs_coef!)
        assert abs(float(np.mean(p_coefs))) < 0.35
        assert float(np.std(p_coefs)) > 0.02

    def test_oster_bounds_non_degenerate_restricted_vs_full(self):
        from scripts.research_framework.robustness_runner import RobustnessRunner

        df = _make_panel_dgp(true_did=2.5, x1_beta=-4.0, x2_beta=7.0)
        runner = RobustnessRunner(
            df=df,
            baseline_result={"coef": 2.5, "se": 0.05, "pval": 0.0001},
            y_var="y",
            treat_var="did",
            time_var="post",
            unit_var="ticker",
            x_vars=["x1", "x2"],
        )
        res = runner._test_oster_bounds({})
        assert res.details["beta_restricted"] != pytest.approx(res.details["beta_full"], abs=1e-4)
        assert res.details["r2_full"] > res.details["r2_restricted"] + 0.05
        assert isinstance(res.details.get("oster_13"), dict)
        assert np.isfinite(res.did_coef)

    def test_wired_checks_and_fdr_exports(self):
        import scripts.research_framework.robustness_runner as rr

        for sym in ("apply_fdr_correction", "summarize_robustness_with_fdr", "run_with_fdr_correction"):
            assert sym in rr.__all__

        df = _make_panel_dgp(n_units=40, n_years=5, true_did=2.0)
        runner = rr.RobustnessRunner(
            df=df,
            baseline_result={"coef": 2.0, "se": 0.1, "pval": 0.001},
            y_var="y",
            treat_var="did",
            time_var="post",
            unit_var="ticker",
            x_vars=["x1", "x2"],
        )

        wb = runner._test_wild_bootstrap({"B": 99, "seed": 7})
        assert np.isfinite(wb.did_coef) and wb.did_se > 0

        ddd = runner._test_triple_did({"group3_var": "industry"})
        assert np.isfinite(ddd.did_coef) and np.isfinite(ddd.did_se)

        cddd = runner._test_combined_ddd({"group3_vars": ["industry", "treat"]})
        assert np.isfinite(cddd.did_coef)

        iv_ok = runner._test_iv({"iv_var": "z"})
        assert np.isfinite(iv_ok.did_coef)

        df_no_iv = df.drop(columns=["z"])
        runner_no_iv = rr.RobustnessRunner(
            df=df_no_iv,
            baseline_result={"coef": 2.0, "se": 0.1, "pval": 0.001},
            y_var="y",
            treat_var="did",
            time_var="post",
            unit_var="ticker",
            x_vars=["x1"],
        )
        iv_skip = runner_no_iv._test_iv({})
        assert iv_skip.details.get("status") == "skipped"
        ivr_skip = runner_no_iv._test_iv_robust({})
        assert ivr_skip.details.get("status") == "skipped"

        ped = runner._test_pseudo_event_day({"n_simulations": 100})
        assert np.isfinite(ped.did_coef) and 0.0 <= ped.did_pval <= 1.0


# ─────────────────────────────────────────────────────────────────────────────
# 2. ModernDiDEngine SE Scaling, Parallel Trends, Bacon, CIs & HonestDiD
# ─────────────────────────────────────────────────────────────────────────────


class TestModernDiDAudit:
    def test_two_way_clustered_se_no_sqrt_n_shrinkage_and_no_string_collision(self):
        from scripts.research_framework.modern_did import ModernDiDEngine, _two_way_clustered_se

        rng = np.random.default_rng(2026)
        n_firms, n_years = 60, 10
        n = n_firms * n_years
        cl1 = np.repeat(np.arange(n_firms), n_years)
        cl2 = np.tile(np.arange(n_years), n_firms)
        x = rng.normal(size=n)
        # Equicorrelated within firm + year shocks so true clustered SE is O(1/sqrt(G)), NOT O(1/N)
        u_firm = rng.normal(0.0, 1.0, size=n_firms)[cl1]
        u_year = rng.normal(0.0, 0.5, size=n_years)[cl2]
        y = 1.0 + 2.0 * x + u_firm + u_year + rng.normal(0.0, 0.5, size=n)
        X = np.column_stack([np.ones(n), x])

        params, se_2w = _two_way_clustered_se(X, y, cl1, cl2)
        sm_1w = sm.OLS(y, X).fit(cov_type="cluster", cov_kwds={"groups": cl1})
        # Without the /n bug, two-way SE must be on the same order of magnitude as 1-way cluster SE
        ratio = se_2w[1] / float(sm_1w.bse[1])
        assert 0.5 < ratio < 3.0, f"Two-way SE {se_2w[1]} vs 1-way SE {sm_1w.bse[1]} (ratio={ratio})"

        # Verify MultiIndex pair factorization prevents string-join collision ("a_b","c") vs ("a","b_c")
        X_tiny = np.column_stack([np.ones(8), np.linspace(-1.0, 1.0, 8)])
        y_tiny = np.array([1.0, -1.0, 2.0, -2.0, 0.5, -0.5, 1.5, -1.5])
        c1_str = np.array(["a_b", "a_b", "a", "a", "d_e", "d_e", "d", "d"], dtype=object)
        c2_str = np.array(["c", "c", "b_c", "b_c", "f", "f", "e_f", "e_f"], dtype=object)
        c1_int = np.array([0, 0, 1, 1, 2, 2, 3, 3])
        c2_int = np.array([0, 0, 1, 1, 2, 2, 3, 3])
        _, se_str = _two_way_clustered_se(X_tiny, y_tiny, c1_str, c2_str)
        _, se_int = _two_way_clustered_se(X_tiny, y_tiny, c1_int, c2_int)
        np.testing.assert_allclose(se_str, se_int, rtol=1e-12)

        # Verify _ols_did uses t-critical value with dof = min(G1, G2) - 1 (not hardcoded 1.96)
        df = _make_panel_dgp(n_units=20, n_years=4, true_did=1.5)
        eng = ModernDiDEngine(
            df=df,
            y_var="y",
            treat_var="treat",
            time_var="post",
            unit_var="ticker",
            cluster_var="ticker",
            cluster2_var="year",
        )
        res = eng.did_2x2()
        from scipy import stats

        expected_t = float(stats.t.ppf(0.975, df=3))  # min(20, 4) - 1 = 3 -> t_crit ≈ 3.182 != 1.96
        half_w = 0.5 * (res.ci_upper - res.ci_lower)
        assert half_w == pytest.approx(expected_t * res.se, rel=1e-6)

    def test_parallel_trends_with_did_treat_var(self):
        from scripts.research_framework.modern_did import ModernDiDEngine

        df = _make_panel_dgp(n_units=60, n_years=6, true_did=2.0)
        eng = ModernDiDEngine(
            df=df,
            y_var="y",
            treat_var="did",
            time_var="post",
            unit_var="ticker",
        )
        pt = eng.parallel_trends_test()
        assert np.isfinite(pt["pval"])
        assert 0.0 <= pt["pval"] <= 1.0
        assert pt["pre_p_val"] == pytest.approx(pt["pval"])
        assert pt["p_value"] == pytest.approx(pt["pval"])
        assert np.isfinite(pt["pre_f_stat"])

    def test_cohort_bacon_decomposition_weights_and_columns(self, tmp_path: Path):
        from scripts.research_framework.empirical_figures import plot_bacon_decomposition
        from scripts.research_framework.gold_tables import _absorb_twoway
        from scripts.research_framework.modern_did import ModernDiDEngine

        df = _make_panel_dgp(n_units=60, n_years=6, true_did=2.0, x1_beta=0.0, x2_beta=0.0, time_slope=0.35)
        eng = ModernDiDEngine(
            df=df,
            y_var="y",
            treat_var="did",
            time_var="year",
            unit_var="ticker",
        )
        bacon_df = eng.bacon()
        assert not bacon_df.empty
        assert {"estimate", "weight", "type", "coef", "comparison_type"}.issubset(bacon_df.columns)
        assert float(bacon_df["weight"].sum()) == pytest.approx(1.0, abs=1e-9)
        assert {"Earlier vs Later", "Later vs Earlier", "Treated vs Never Treated"}.issubset(
            set(bacon_df["type"].unique())
        )

        # Goodman-Bacon Theorem 1 exact algebraic identity on balanced panel:
        # weighted average of 2x2 DIDs == two-way FE OLS DID coefficient!
        work = _absorb_twoway(df[["y", "did"]].astype(float), ["y", "did"], df["ticker"], df["year"])
        twfe_beta = float(np.dot(work["did"], work["y"]) / np.dot(work["did"], work["did"]))
        bacon_weighted = float((bacon_df["weight"] * bacon_df["estimate"]).sum())
        assert bacon_weighted == pytest.approx(twfe_beta, abs=1e-8)

        # Verify direct compatibility with plot_bacon_decomposition
        fig = plot_bacon_decomposition(bacon_df, save_path=tmp_path / "bacon", formats=("png",))
        plt.close(fig)
        assert (tmp_path / "bacon.png").exists()

    def test_all_six_staggered_estimators_populate_nonzero_cis(self, monkeypatch):
        from scripts.research_framework.modern_did import EventStudyResult, ModernDiDEngine
        import scripts.research_framework as rf

        assert rf.EventStudyResult is EventStudyResult

        df = _make_panel_dgp(n_units=60, n_years=6, true_did=2.0, x1_beta=0.0, x2_beta=0.0, time_slope=0.35)
        eng = ModernDiDEngine(
            df=df,
            y_var="y",
            treat_var="did",
            time_var="year",
            unit_var="ticker",
        )
        for m_name in ("sun_abraham", "bjs_imputation", "stacked_did"):
            res = getattr(eng, m_name)()
            assert (res.ci_lower, res.ci_upper) != (0.0, 0.0)
            assert res.ci_lower < res.coef < res.ci_upper

        # Also test cs / bjs / gardner CIs with a mock diff_in_diff2 backend
        fake_did2 = types.SimpleNamespace(
            cs=lambda **kw: types.SimpleNamespace(att=2.0, se=0.25, pval=0.0001),
            bjs=lambda **kw: {"att": 2.1, "se": 0.22, "pval": 0.0001},
            gardner=lambda **kw: {"att": 1.95, "se": 0.24, "pval": 0.0001},
        )
        monkeypatch.setitem(sys.modules, "diff_in_diff2", fake_did2)
        for m_name in ("cs", "bjs", "gardner"):
            res = getattr(eng, m_name)()
            assert (res.ci_lower, res.ci_upper) != (0.0, 0.0)
            assert res.ci_lower < res.coef < res.ci_upper

    def test_honest_did_simplified_non_inverted_breakdown(self):
        from scripts.research_framework.modern_did import _honest_did_simplified

        grid = np.linspace(0.0, 2.0, 201)
        with pytest.warns(UserWarning):
            # Baseline CI at delta=0 is [1.0 - 1.96*0.1*1.0, ...] = [0.804, 1.196]; crosses 0 at delta=0.81
            r_mid = _honest_did_simplified(coef=1.0, se=0.1, m=0.0, delta_grid=grid)
            assert r_mid["breakdown_value"] == pytest.approx(0.81, abs=0.02)

            # Already insignificant at delta=0 -> breakdown must be 0.0 (NOT grid max!)
            r_zero = _honest_did_simplified(coef=0.05, se=0.2, m=0.5, delta_grid=grid)
            assert r_zero["breakdown_value"] == 0.0

            # Very large effect never crossing 0 on [0, 0.5] -> breakdown is grid.max() = 0.5
            small_grid = np.linspace(0.0, 0.5, 51)
            r_strong = _honest_did_simplified(coef=5.0, se=0.1, m=0.0, delta_grid=small_grid)
            assert r_strong["breakdown_value"] == pytest.approx(0.5)


# ─────────────────────────────────────────────────────────────────────────────
# 3. MediationTest, DSLEstimator, GoldTables, CausalRouter & EmpiricalFigures
# ─────────────────────────────────────────────────────────────────────────────


class TestMediationDslAndHelpersAudit:
    def test_mediation_cluster_bootstrap_multiplicity_and_continuous_pvalue(self):
        from scripts.research_framework.mediation_test import MediationTest

        # Construct 6 clusters with very different sizes & slopes so multiplicity matters
        rows = []
        rng = np.random.default_rng(77)
        for cl_id in range(8):
            n_c = 15 if cl_id < 4 else 5
            slope_a = 1.8 if cl_id < 4 else 0.4
            for _ in range(n_c):
                x = rng.normal()
                m = slope_a * x + rng.normal(0, 0.3)
                y = 1.5 * m + 0.5 * x + rng.normal(0, 0.3)
                rows.append({"cl": f"C{cl_id}", "x": x, "m": m, "y": y})
        df = pd.DataFrame(rows)

        mt = MediationTest(df, x_var="x", y_var="y", m_var="m", cluster_var="cl")
        res = mt.bootstrap_ci(n_bootstrap=400, seed=42)
        assert res.ci_lower is not None and res.ci_upper is not None
        assert res.ci_lower > 0.0
        assert res.indirect_pvalue is not None
        # Must NOT be hardcoded 0.05; with 400 strong-signal draws all > 0, p = 2 / 401 ≈ 0.00499
        assert res.indirect_pvalue < 0.02
        assert res.indirect_pvalue != 0.05

        # Collinear / zero-variance x must not crash with LinAlgError
        df_deg = pd.DataFrame({"x": np.ones(20), "m": np.arange(20.0), "y": np.arange(20.0)})
        mt_deg = MediationTest(df_deg, x_var="x", y_var="y", m_var="m")
        assert mt_deg.sobel() is not None

    def test_dsl_high_dim_fe_guard_preserves_single_audit_units(self):
        from scripts.research_framework.dsl_ppi_econometrics import DSLEstimator

        rng = np.random.default_rng(99)
        n_units, n_times = 80, 5
        n_total = n_units * n_times
        u_ids = np.repeat(np.arange(n_units), n_times)
        t_ids = np.tile(np.arange(n_times), n_units)

        x_true = rng.normal(size=n_total)
        # Non-classical error in X_hat
        x_hat = x_true + 0.25 * rng.normal(size=n_total)
        y = 3.0 * x_true + u_ids * 0.1 + t_ids * 0.2 + rng.normal(0, 0.3, size=n_total)

        # Audit only 50 rows (< n_fe_dummies ≈ 84, triggering high-dim FE guard), 1 row per audited unit!
        audit_idx = np.array([u * n_times + (u % n_times) for u in range(50)], dtype=np.int64)
        mask = np.zeros(n_total, dtype=bool)
        mask[audit_idx] = True
        x_true_obs = np.full(n_total, np.nan)
        x_true_obs[mask] = x_true[mask]

        dsl = DSLEstimator()
        res = dsl.fit(
            X_hat=pd.DataFrame({"treat": x_hat}),
            y_hat=y,
            X_true=pd.DataFrame({"treat": x_true_obs}),
            audit_mask=mask,
            inclusion_probs=50.0 / n_total,
            unit_ids=u_ids,
            time_ids=t_ids,
        )
        assert res.diagnostics["fe_demeaned_mode"] is True
        assert res.beta_hat == pytest.approx(3.0, abs=0.45)
        assert res.se > 0 and np.isfinite(res.se)

    def test_gold_tables_label_horizon0_coercion_and_singletons(self):
        from scripts.research_framework.gold_tables import (
            build_gold_tables,
            figure_gate_from_event_study,
        )

        df = _make_panel_dgp(n_units=30, n_years=4, true_did=1.5)
        # Coerce string treat_var ("1" / "0") + append a singleton unit row
        df["treat_str"] = df["treat"].astype(str)
        singleton = df.iloc[[0]].copy()
        singleton["ticker"] = "SINGLETON_FIRM"
        df_with_sing = pd.concat([df, singleton], ignore_index=True)

        gt = build_gold_tables(
            df_with_sing,
            y_var="y",
            treat_var="treat_str",
            time_var="post",
            unit_col="ticker",
            year_col="year",
            x_vars=["x1", "x2"],
        )
        assert gt.tighter is not None
        assert gt.tighter.label == "+ 单位与时间固定效应"
        # Singleton firm must be pruned from the TWFE column
        assert gt.tighter.n_obs == len(df)
        assert gt.tighter.n_clusters == 30

        # horizon == 0 is treatment onset (ref_period = -1), so post count must include 0
        gate = figure_gate_from_event_study(
            [
                {"horizon": -2, "ci_lower": -0.2, "ci_upper": 0.2, "pval": 0.8},
                {"horizon": 0, "ci_lower": 0.5, "ci_upper": 1.5, "pval": 0.001},
                {"horizon": 1, "ci_lower": 0.6, "ci_upper": 1.6, "pval": 0.001},
            ]
        )
        assert gate["event_post_n"] == 2
        assert gate["event_post_cross0_n"] == 0

    def test_causal_router_sdid_cohort_placebos_and_iv_cross_section(self):
        from scripts.research_framework.causal_router import CausalMethodRouter

        router = CausalMethodRouter()

        # Multi-treated-unit Synthetic DiD (n_tr = 6, n_co = 24)
        rng = np.random.default_rng(101)
        rows = []
        for u in range(30):
            is_tr = u < 6
            for yr in range(2015, 2023):
                did = int(is_tr and yr >= 2019)
                rows.append(
                    {
                        "unit": f"U{u:02d}",
                        "year": yr,
                        "treat": did,
                        "y": 2.0 + 0.1 * u + 0.2 * (yr - 2015) + 1.5 * did + rng.normal(0, 0.4),
                    }
                )
        sdid_res = router.route(
            pd.DataFrame(rows),
            method="synthetic_did",
            y_var="y",
            unit_var="unit",
            time_var="year",
            treat_var="treat",
            n_placebos=60,
        )
        assert sdid_res.estimate == pytest.approx(1.5, abs=0.35)
        assert 0.02 < sdid_res.se < 0.5  # Size-6 cohort placebo SE, not inflated by sqrt(6)

        # Cross-sectional IV without unit_var must use pure 2SLS (not fabricate n singleton clusters)
        n = 400
        z = rng.normal(size=n)
        v = rng.normal(size=n)
        d = 0.9 * z + 0.5 * v
        y_iv = 1.0 + 2.5 * d + 0.5 * v + rng.normal(0, 0.5, size=n)
        iv_res = router.route(
            pd.DataFrame({"y": y_iv, "d": d, "z": z}),
            method="iv",
            y_var="y",
            endog_var="d",
            iv_vars=["z"],
        )
        assert iv_res.diagnostics["estimator"] == "2sls_pure"
        assert iv_res.estimate == pytest.approx(2.5, abs=0.25)
        assert iv_res.ci_low < iv_res.estimate < iv_res.ci_high

    def test_placebo_dual_axis_handles_empty_pvals_and_zero_std(self, tmp_path: Path):
        from scripts.research_framework.empirical_figures import plot_placebo_dual_axis

        # Empty placebo_pvals=[] and constant placebo_coefs must not crash
        fig = plot_placebo_dual_axis(
            [0.0] * 10,
            true_coef=1.2,
            placebo_pvals=[],
            save_path=tmp_path / "placebo_const",
            formats=("png",),
        )
        plt.close(fig)
        assert (tmp_path / "placebo_const.png").exists()


# ─────────────────────────────────────────────────────────────────────────────
# 4. EnhancedPipeline Non-DID Routing, HonestDiD Unpacking & CLI
# ─────────────────────────────────────────────────────────────────────────────


class TestEnhancedPipelineAudit:
    def test_non_did_iv_and_rdd_panels_accepted_and_not_overwritten(self, tmp_path: Path):
        from scripts.research_framework.enhanced_pipeline import EnhancedPipeline

        rng = np.random.default_rng(303)
        n = 300
        # IV panel WITHOUT ticker/year/roa/esg_high/post/did
        z = rng.normal(size=n)
        u = rng.normal(size=n)
        d = 0.85 * z + 0.5 * u
        y = 1.0 + 2.2 * d + 0.5 * u + rng.normal(0, 0.4, size=n)
        iv_csv = tmp_path / "iv_panel.csv"
        pd.DataFrame({"outcome": y, "endog": d, "instr": z}).to_csv(iv_csv, index=False)

        pipe_iv = EnhancedPipeline(
            topic="IV causal test",
            output_dir=tmp_path / "out_iv",
            panel_path=iv_csv,
            method="iv",
            causal_kwargs={"y_var": "outcome", "endog_var": "endog", "iv_vars": ["instr"]},
            enable_hitl=False,
            enable_validation_gates=False,
            enable_latex_lint=False,
            enable_latex_diff=False,
        )
        df_loaded = pipe_iv.step1_load_data()
        assert len(df_loaded) == n
        res_iv = pipe_iv.step2_modern_did()
        assert "iv" in res_iv
        assert res_iv["iv"]["coef"] == pytest.approx(2.2, abs=0.3)
        assert pipe_iv.step2b_gold_tables() is None
        assert pipe_iv.ctx.step_results["step2b"]["status"] == "skipped"

        # RDD panel WITHOUT DID columns
        score = rng.uniform(-2.0, 2.0, size=n)
        y_rdd = 1.0 + 0.5 * score + 3.0 * (score >= 0.0) + rng.normal(0, 0.3, size=n)
        rdd_csv = tmp_path / "rdd_panel.csv"
        pd.DataFrame({"y": y_rdd, "score": score}).to_csv(rdd_csv, index=False)

        pipe_rdd = EnhancedPipeline(
            topic="RDD causal test",
            output_dir=tmp_path / "out_rdd",
            panel_path=rdd_csv,
            method="rdd",
            causal_kwargs={"y_var": "y", "running_var": "score", "cutoff": 0.0},
            enable_hitl=False,
            enable_validation_gates=False,
            enable_latex_lint=False,
            enable_latex_diff=False,
        )
        assert len(pipe_rdd.step1_load_data()) == n
        res_rdd = pipe_rdd.step2_modern_did()
        assert res_rdd["rdd"]["coef"] == pytest.approx(3.0, abs=0.4)
        assert pipe_rdd.step2b_gold_tables() is None

    def test_explore_unpacks_honest_did_sensitivity_and_records_figures(self, tmp_path: Path):
        from scripts.research_framework.enhanced_pipeline import EnhancedPipeline

        df = _make_panel_dgp(n_units=40, n_years=6, true_did=0.06, x1_beta=0.01, x2_beta=-0.01)
        df = df.rename(columns={"y": "roa", "treat": "esg_high", "x1": "lev", "x2": "size"})
        panel_csv = tmp_path / "did_panel.csv"
        df.to_csv(panel_csv, index=False)

        out_dir = tmp_path / "out_did"
        pipe = EnhancedPipeline(
            topic="Carbon trading and green innovation",
            language="zh",
            output_dir=out_dir,
            panel_path=panel_csv,
            explore=True,
            enable_hitl=False,
            enable_validation_gates=False,
            enable_latex_lint=False,
            enable_latex_diff=False,
        )
        pipe.step1_load_data()
        res = pipe.step2_modern_did()
        assert "honest_did" in res
        assert {"m_grid", "lower", "upper"}.issubset(res["honest_did"].keys())
        pipe.step2b_gold_tables()
        pipe.step3_robustness()
        pipe._write_empirical_package()
        fig_summary = pipe.step3b_generate_figures(formats=("png",), build_aea_readme=False)
        assert fig_summary["total_figures"] >= 2
        assert (out_dir / "figures" / "fig_honest_did_sensitivity.png").exists()

        pkg = json.loads((out_dir / "empirical_package.json").read_text(encoding="utf-8"))
        assert len(pkg.get("figures", [])) >= 2


# ─────────────────────────────────────────────────────────────────────────────
# 5. ResearchDirections Registry Isolation, Parser & Domain Regressions
# ─────────────────────────────────────────────────────────────────────────────


class TestResearchDirectionsAudit:
    DOMAIN_SLUGS = (
        "asset_pricing",
        "behavioral_finance",
        "carbon_economics",
        "corporate_finance",
        "digital_finance",
        "esg_finance",
        "fintech_innovation",
        "green_finance",
        "international_finance",
        "macro_finance",
        "political_economy_finance",
        "real_estate_finance",
    )

    def test_importing_all_12_domains_preserves_research_direction_registry(self, tmp_path: Path):
        from scripts.research_directions import (
            BaseResearchDirection,
            DirectionFactory,
            DirectionRecommender,
            DirectionRegistry,
            ResearchDirection,
        )

        for slug in self.DOMAIN_SLUGS:
            mod = importlib.import_module(f"scripts.research_directions.{slug}")
            assert hasattr(mod, "__all__") and len(mod.__all__) >= 1

        # Every entry in DirectionFactory._registry MUST be a ResearchDirection
        assert all(isinstance(v, ResearchDirection) for v in DirectionFactory._registry.values())

        # Every domain runner MUST be retrievable via get_runner
        for slug in self.DOMAIN_SLUGS:
            runner = DirectionFactory.get_runner(slug)
            assert isinstance(runner, BaseResearchDirection)
            assert DirectionRegistry.get_runner(slug) is runner

        # Metadata operations must work with zero AttributeError
        assert len(DirectionFactory.search_directions("carbon")) >= 1
        assert len(DirectionFactory.suggest_directions("碳交易与绿色创新")) >= 1
        assert len(DirectionFactory.list_with_descriptions()) >= 45
        all_dicts = DirectionFactory.get_all_as_dict()
        assert "digital_finance" in all_dicts and "carbon_trading" in all_dicts
        exported = DirectionFactory.export_markdown_all(str(tmp_path / "dirs_md"))
        assert (exported / "index.md").exists()
        recs = DirectionRecommender().suggest("金融科技与银行信贷")
        assert len(recs) >= 1

    def test_yaml_fallback_and_literature_parser(self):
        from scripts.research_directions import DirectionFactory, LiteratureParser

        # Verify AST legacy loader recovers all 40 legacy directions without PyYAML
        saved = dict(DirectionFactory._registry)
        try:
            DirectionFactory._registry.clear()
            n_legacy = DirectionFactory._load_from_legacy()
            assert n_legacy == 40
            assert "carbon_trading" in DirectionFactory._registry
        finally:
            DirectionFactory._registry.clear()
            DirectionFactory._registry.update(saved)

        parser = LiteratureParser(use_mcp=False)
        parsed = parser.parse_arxiv(
            "2305.12345",
            raw_text=(
                "Carbon Pricing and Green Innovation\n"
                "Abstract\n"
                "We study difference-in-differences with N = 12,500 firms. "
                "We find: carbon pricing boosts green patents.\n"
                "1 Introduction\n"
                "Climate policy shapes corporate innovation.\n"
                "2 Methodology\n"
                "We use staggered DID and event study.\n"
                "3 Conclusion\n"
                "Policy implications follow.\n"
            ),
        )
        assert isinstance(parsed, dict)
        assert parsed["year"] == 2023
        assert "Introduction" in parsed["sections"]
        assert "Methodology" in parsed["sections"]
        assert "Conclusion" in parsed["sections"]
        assert "DID" in parsed["methodology"]

    def test_fixed_domain_run_regressions_execute_real_models(self):
        from scripts.research_directions import DirectionFactory

        rng = np.random.default_rng(505)

        # 1. digital_finance
        df_dfi = pd.DataFrame(
            [
                {
                    "firm_id": f"F{i:02d}",
                    "year": yr,
                    "province": "北京" if i % 2 == 0 else "四川",
                    "dfi_index": 150.0 + 10.0 * (yr - 2015) + rng.normal(0, 5),
                    "roa": 0.03 + 0.0005 * (150 + 10 * (yr - 2015)) + rng.normal(0, 0.01),
                    "roe": 0.06 + rng.normal(0, 0.02),
                    "lev": 0.45 + rng.normal(0, 0.05),
                    "size": 21.0 + rng.normal(0, 0.5),
                    "age": 12 + (yr - 2015),
                }
                for i in range(25)
                for yr in range(2015, 2021)
            ]
        )
        res_dfi = DirectionFactory.get_runner("digital_finance").run_regressions(df_dfi)
        assert res_dfi["status"] == "ok"
        assert all(r["coefficient"] is not None for r in res_dfi["main_results"])

        # 2. real_estate_finance
        df_re = pd.DataFrame(
            [
                {
                    "city": city,
                    "year": yr,
                    "housing_price": 20000.0 + 500.0 * (yr - 2015) + rng.normal(0, 400),
                    "gdp_growth": 6.5 + rng.normal(0, 1.0),
                    "population": 12.0 + rng.normal(0, 2.0),
                    "mortgage_rate": 0.048 + rng.normal(0, 0.003),
                    "leverage_ratio": 0.68 + rng.normal(0, 0.08),
                    "distance_threshold": rng.uniform(-0.15, 0.15),
                }
                for city in ("上海", "重庆", "北京", "深圳", "广州", "杭州", "成都", "武汉")
                for yr in range(2015, 2023)
            ]
        )
        res_re = DirectionFactory.get_runner("real_estate_finance").run_regressions({"df": df_re})
        assert res_re["status"] == "success"
        assert "table1_three_redlines" in res_re["tables"]
        assert "table2_rdd" in res_re["tables"]

        # 3. political_economy_finance
        df_pol = pd.DataFrame(
            [
                {
                    "ts_code": f"0000{i:02d}.SZ",
                    "ann_date": f"{yr}-12-31",
                    "roa": 0.04 + 0.02 * (i % 2) + rng.normal(0, 0.01),
                    "loan_availability": 0.25 + 0.05 * (i % 2) + rng.normal(0, 0.02),
                    "political_connection": int(i % 2 == 0),
                    "is_soe": int(i % 3 == 0),
                    "size": 21.5 + rng.normal(0, 0.6),
                    "age": 15 + (yr - 2016),
                    "leverage": 0.48 + rng.normal(0, 0.06),
                }
                for i in range(1, 31)
                for yr in range(2016, 2022)
            ]
        )
        res_pol = DirectionFactory.get_runner("political_economy_finance").run_regressions({"df": df_pol})
        assert res_pol["status"] == "success"
        assert res_pol["tables"]["table1_ols"]["status"] == "ok"
        assert res_pol["tables"]["table2_loan"]["status"] == "ok"

        # 4. carbon_economics
        carbon_runner = DirectionFactory.get_runner("carbon_economics")
        df_carb_raw = pd.DataFrame(
            [
                {
                    "firm_id": f"C{i:03d}",
                    "year": yr,
                    "province_code": "110000" if i < 15 else "320000",
                    "ln_co2": 10.0 - 0.35 * int(i < 15 and yr >= 2013) + rng.normal(0, 0.1),
                    "ln_green_patents": 1.0 + 0.4 * int(i < 15 and yr >= 2013) + rng.normal(0, 0.1),
                    "size": 22.0 + rng.normal(0, 0.5),
                    "lev": 0.5 + rng.normal(0, 0.05),
                    "roa": 0.05 + rng.normal(0, 0.01),
                    "age": 10 + (yr - 2010),
                }
                for i in range(30)
                for yr in range(2010, 2017)
            ]
        )
        carb_panel = carbon_runner.build_panel({"panel": df_carb_raw})
        res_carb = carbon_runner.run_regressions(carb_panel)
        assert res_carb["status"] == "success"
        assert "main_did" in res_carb["tables"]
        co2_coef = float(res_carb["tables"]["main_did"].loc[0, "coef"])
        assert co2_coef == pytest.approx(-0.35, abs=0.1)

        # 5. fintech_innovation
        df_fin = pd.DataFrame(
            [
                {
                    "firm_id": f"FT{i:02d}",
                    "fintech_adoption": int(i >= 15),
                    "analyst_accuracy": 0.5 + 0.3 * int(i >= 15) + rng.normal(0, 0.1),
                    "forecast_accuracy": 0.7 + 0.4 * int(i >= 15) + rng.normal(0, 0.1),
                    "firm_size": 21.0 + rng.normal(0, 0.5),
                    "analyst_experience": 6.0 + rng.normal(0, 1.5),
                }
                for i in range(30)
                for _ in range(4)
            ]
        )
        res_fin = DirectionFactory.get_runner("fintech_innovation").run_regressions({"df": df_fin})
        assert res_fin["status"] == "success"
        assert res_fin["tables"]["did_main"]["coef"] == pytest.approx(0.4, abs=0.15)


__all__: list[str] = []
