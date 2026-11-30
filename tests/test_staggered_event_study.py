"""Tests for pure-Python staggered DID (SA/BJS/Stacked), joint event study & HonestDiD."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from scripts.research_framework.modern_did import EventStudyResult, ModernDiDEngine


def _make_staggered_heterogeneous_panel(seed: int = 101, pre_trend_slope: float = 0.0) -> pd.DataFrame:
    """Staggered adoption DGP with strong dynamic treatment effects (Bacon negative-weight trap)."""
    rng = np.random.default_rng(seed)
    rows = []
    n_units = 90
    years = list(range(2012, 2022))
    for i in range(n_units):
        if i < 30:
            g = 2015  # early cohort
        elif i < 60:
            g = 2018  # late cohort
        else:
            g = 0     # never treated
        alpha_i = rng.normal(0.0, 1.0)
        for t in years:
            lam_t = 0.15 * (t - 2012)
            treated = int(g > 0 and t >= g)
            rel = (t - g) if g > 0 else -999
            # Dynamic effect grows over time: +1.0 at e=0, +2.0 at e=1, +3.0 at e=2, ...
            tau = (1.0 + 1.0 * rel) if treated else 0.0
            # Optional pre-trend violation
            pre_bias = (pre_trend_slope * (t - g)) if (g > 0 and t < g) else 0.0
            y = alpha_i + lam_t + tau + pre_bias + rng.normal(0.0, 0.3)
            rows.append(
                {
                    "firm_id": f"F{i:03d}",
                    "year": t,
                    "cohort": g,
                    "did": treated,
                    "y": y,
                }
            )
    return pd.DataFrame(rows)


def test_staggered_estimators_recover_positive_att_pure_python():
    df = _make_staggered_heterogeneous_panel()
    # Compute true sample ATT across all treated unit-periods
    treated_rows = df[df["did"] == 1]
    true_att = float((1.0 + (treated_rows["year"] - treated_rows["cohort"])).mean())

    eng = ModernDiDEngine(
        df, y_var="y", treat_var="did", time_var="year", unit_var="firm_id", cluster_var="firm_id"
    )

    sa = eng.sun_abraham(cohort_var="cohort", time_col="year")
    bjs = eng.bjs_imputation(cohort_var="cohort", time_col="year")
    stacked = eng.stacked_did(cohort_var="cohort", time_col="year", window=(-3, 3))

    # SA and BJS should recover the overall ATT very closely
    assert sa.coef == pytest.approx(true_att, abs=0.25)
    assert sa.pval < 0.01
    assert sa.se > 0

    assert bjs.coef == pytest.approx(true_att, abs=0.25)
    assert bjs.pval < 0.01
    assert bjs.se > 0

    # Stacked DID covers window (-3, 3), where true ATT is mean(1 + rel for rel in 0..3) = 2.5
    assert stacked.coef == pytest.approx(2.5, abs=0.25)
    assert stacked.pval < 0.01
    assert stacked.additional["n_stacks"] == 2


def test_joint_event_study_omits_minus_one_and_tests_pretrends():
    # 1) Clean parallel trends (unbinned window avoids endpoint-binning contamination)
    df_clean = _make_staggered_heterogeneous_panel(seed=101, pre_trend_slope=0.0)
    eng_clean = ModernDiDEngine(
        df_clean, y_var="y", treat_var="did", time_var="year", unit_var="firm_id", cluster_var="firm_id"
    )
    es = eng_clean.joint_event_study(cohort_var="cohort", time_col="year", window=(-6, 6), ref_period=-1)
    assert isinstance(es, EventStudyResult)
    assert -1 not in es.horizons
    assert es.vcov.shape == (len(es.horizons), len(es.horizons))
    # Covariance matrix must be symmetric positive semi-definite
    eigvals = np.linalg.eigvalsh(0.5 * (es.vcov + es.vcov.T))
    assert np.min(eigvals) >= -1e-10
    assert es.pre_p_val is not None and es.pre_p_val > 0.05
    assert es.roth_mde_slope is not None and es.roth_mde_slope > 0.0

    es_df = es.to_dataframe(include_ref=True)
    ref_row = es_df[es_df["horizon"] == -1].iloc[0]
    assert ref_row["coef"] == 0.0 and ref_row["se"] == 0.0

    # 2) Violated pre-trend must be detected by joint Wald F-test
    df_bad = _make_staggered_heterogeneous_panel(seed=7, pre_trend_slope=0.6)
    eng_bad = ModernDiDEngine(
        df_bad, y_var="y", treat_var="did", time_var="year", unit_var="firm_id", cluster_var="firm_id"
    )
    es_bad = eng_bad.joint_event_study(cohort_var="cohort", time_col="year", window=(-6, 6))
    assert es_bad.pre_p_val is not None and es_bad.pre_p_val < 0.01


def test_honest_did_sensitivity_pure_python_monotonic_bounds():
    df = _make_staggered_heterogeneous_panel(seed=15)
    eng = ModernDiDEngine(
        df, y_var="y", treat_var="did", time_var="year", unit_var="firm_id", cluster_var="firm_id"
    )
    es = eng.joint_event_study(cohort_var="cohort", time_col="year", window=(-3, 3))
    hd = eng.honest_did_sensitivity(event_study=es, m_bar_grid=(0.0, 0.5, 1.0, 2.0))

    assert hd["theta_hat"] > 1.5
    assert hd["breakdown_m_bar"] is not None and hd["breakdown_m_bar"] > 1.0
    widths = [row["ci_upper"] - row["ci_lower"] for row in hd["sensitivity"]]
    assert widths == sorted(widths)  # monotonically non-decreasing in M_bar
