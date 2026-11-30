"""Tests for econometric correctness: unbalanced TWFE, CR1 SEs, Oster (2019), WCR wild bootstrap."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest
import statsmodels.api as sm

from scripts.research_framework.gold_tables import build_gold_tables
from scripts.research_framework.modern_did import ModernDiDEngine
from scripts.research_framework.robustness_runner import oster_bounds


def _make_unbalanced_panel(seed: int = 123) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    unit_fe = {i: rng.normal(0.0, 1.5) for i in range(40)}
    time_fe = {t: (t - 2015) * 0.25 for t in range(2015, 2022)}
    for i in range(40):
        treat = int(i < 20)
        # Deliberately unbalanced: treated units enter later / exit earlier
        years = range(2015, 2022) if i % 3 != 0 else range(2016, 2021)
        for t in years:
            if i % 5 == 0 and t == 2018:
                continue  # interior gap
            post = int(t >= 2019)
            x1 = rng.normal(0.0, 1.0)
            y = (
                1.0
                + unit_fe[i]
                + time_fe[t]
                + 0.45 * treat * post
                + 0.30 * x1
                + rng.normal(0.0, 0.2)
            )
            rows.append(
                {
                    "ticker": f"U{i:03d}",
                    "year": t,
                    "treat": treat,
                    "post": post,
                    "x1": x1,
                    "y": y,
                }
            )
    return pd.DataFrame(rows)


def test_gold_tables_unbalanced_twfe_matches_dummy_ols_exact():
    df = _make_unbalanced_panel()
    tables = build_gold_tables(
        df,
        y_var="y",
        treat_var="treat",
        time_var="post",
        unit_col="ticker",
        year_col="year",
        x_vars=["x1"],
    )
    main = tables.tighter
    assert main is not None

    # Compare against exact explicit dummy-variable OLS with firm-clustered SEs
    df_ols = df.copy()
    df_ols["did"] = df_ols["treat"] * df_ols["post"]
    u_dum = pd.get_dummies(df_ols["ticker"], drop_first=True, dtype=float)
    t_dum = pd.get_dummies(df_ols["year"], drop_first=True, dtype=float)
    X = sm.add_constant(pd.concat([df_ols[["did", "x1"]], u_dum, t_dum], axis=1))
    fit = sm.OLS(df_ols["y"], X).fit(
        cov_type="cluster", cov_kwds={"groups": df_ols["ticker"], "use_correction": True}
    )

    assert main.coef == pytest.approx(float(fit.params["did"]), abs=1e-7)
    assert main.se == pytest.approx(float(fit.bse["did"]), rel=1e-3)
    assert main.se_type == "cluster"
    assert main.n_clusters == df["ticker"].nunique()


def test_gold_tables_economic_significance_and_mde():
    df = _make_unbalanced_panel(seed=99)
    tables = build_gold_tables(
        df,
        y_var="y",
        treat_var="treat",
        time_var="post",
        unit_col="ticker",
        year_col="year",
        x_vars=["x1"],
    )
    main = tables.main_column
    assert main is not None and main.econ_sig is not None
    es = main.econ_sig
    assert es.y_sd > 0
    assert es.sd_impact == pytest.approx(main.coef / es.y_sd, rel=1e-6)
    assert es.mde_80 is not None and es.mde_80 > 2.5 * main.se
    assert "经济显著性" in tables.to_markdown()
    assert "econ_sig" in main.to_dict()


def test_oster_bounds_exact_formula_and_correct_interpretation():
    rng = np.random.default_rng(7)
    n = 1200
    u = rng.normal(0, 1, n)
    x_obs = 0.6 * u + rng.normal(0, 0.8, n)
    # Fragile DGP: treatment heavily confounded with x_obs, true beta is small
    treat = 0.7 * x_obs + rng.normal(0, 0.7, n)
    y_fragile = 0.05 * treat + 1.5 * x_obs + rng.normal(0, 0.5, n)
    df_fragile = pd.DataFrame({"y": y_fragile, "d": treat, "x0": rng.normal(0, 1, n), "x_obs": x_obs})

    res_fragile = oster_bounds(
        df_fragile,
        y_var="y",
        treatment_var="d",
        x_vars=["x0"],
        control_vars=["x_obs"],
        r2_max_options=[0.95],
    )
    # Verify exact Oster (2019) closed-form identity
    b_dot, b_tilde = res_fragile["beta_restricted"], res_fragile["beta_full"]
    r_dot, r_tilde = res_fragile["r2_restricted"], res_fragile["r2_full"]
    expected_delta = b_tilde * (r_tilde - r_dot) / ((b_dot - b_tilde) * (0.95 - r_tilde))
    expected_beta_star = b_tilde - (b_dot - b_tilde) * (0.95 - r_tilde) / (r_tilde - r_dot)

    entry = res_fragile["delta_values"]["0.95"]
    assert entry["delta"] == pytest.approx(expected_delta, rel=1e-6)
    assert entry["adjusted_beta"] == pytest.approx(expected_beta_star, rel=1e-6)
    assert entry["delta"] < 1.0
    assert entry["passes_delta_1"] is False
    assert "Fragile" in res_fragile["interpretation"]["0.95"]
    assert "oster_13" in res_fragile
    assert res_fragile["oster_13"]["r2_max"] == pytest.approx(min(1.3 * r_tilde, 1.0), rel=1e-6)

    # Robust DGP: treatment orthogonal to controls, large true beta
    treat_clean = rng.normal(0, 1, n)
    y_robust = 2.0 * treat_clean + 1.0 * x_obs + rng.normal(0, 0.5, n)
    df_robust = pd.DataFrame({"y": y_robust, "d": treat_clean, "x0": rng.normal(0, 1, n), "x_obs": x_obs})
    res_robust = oster_bounds(
        df_robust,
        y_var="y",
        treatment_var="d",
        x_vars=["x0"],
        control_vars=["x_obs"],
    )
    assert res_robust["oster_13"]["passes_delta_1"] is True
    assert res_robust["oster_13"]["excludes_zero"] is True


def test_wild_cluster_bootstrap_wcr_studentized_power_and_weights():
    rng = np.random.default_rng(42)
    rows = []
    for g in range(20):
        treat = int(g < 10)
        cl_shock = rng.normal(0.0, 0.5)
        for t in range(6):
            post = int(t >= 3)
            did = treat * post
            y = cl_shock + 0.2 * t + 0.8 * did + rng.normal(0.0, 0.25)
            rows.append(
                {
                    "firm_id": f"F{g:02d}",
                    "year": 2016 + t,
                    "did": did,
                    "post": post,
                    "y": y,
                }
            )
    df = pd.DataFrame(rows)
    engine = ModernDiDEngine(
        df, y_var="y", treat_var="did", time_var="year", unit_var="firm_id", cluster_var="firm_id"
    )
    for btype in ("rademacher", "mammen", "webb"):
        res = engine.wild_bootstrap(cluster_var="firm_id", B=199, bootstrap_type=btype, seed=11)
        assert res["method"] == "WCR"
        assert res["n_clusters"] == 20
        assert res["pval"] < 0.05
        assert res["ci_lower"] < res["coef"] < res["ci_upper"]
        assert res["ci_lower"] > 0.0


def test_wild_cluster_bootstrap_does_not_overreject_under_null():
    rng = np.random.default_rng(2026)
    rejects = 0
    n_sims = 12
    for s in range(n_sims):
        rows = []
        for g in range(18):
            treat = int(g < 9)
            u_g = rng.normal(0, 1.0)
            # Strong AR(1) serial correlation within cluster
            e_prev = 0.0
            for t in range(6):
                e_cur = 0.7 * e_prev + rng.normal(0, 0.5)
                e_prev = e_cur
                post = int(t >= 3)
                rows.append(
                    {
                        "firm_id": f"F{g:02d}",
                        "year": 2015 + t,
                        "did": treat * post,
                        "y": u_g + 0.1 * t + e_cur,
                    }
                )
        df = pd.DataFrame(rows)
        eng = ModernDiDEngine(
            df, y_var="y", treat_var="did", time_var="year", unit_var="firm_id", cluster_var="firm_id"
        )
        res = eng.wild_bootstrap(cluster_var="firm_id", B=99, bootstrap_type="webb", seed=s + 1)
        if res["pval"] < 0.05:
            rejects += 1
    # Under H0 at alpha=0.05, 12 sims should reject at most ~3 times (not 8-12 like unclustered OLS)
    assert rejects <= 4
