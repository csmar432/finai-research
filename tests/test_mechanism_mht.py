"""Tests for Jiang (2022) two-step mechanism, baseline moderation, and Romano-Wolf MHT."""
from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from scripts.research_framework.mediation_test import (
    baseline_moderation,
    jiang_two_step,
    jiang_two_step_suite,
    romano_wolf_stepdown,
)


def _make_mechanism_panel(seed: int = 55) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(60):
        treat = int(i < 30)
        u_i = rng.normal(0.0, 0.5)
        base_fin = rng.normal(0.0, 1.0)  # pre-treatment financial constraint
        for t in range(6):
            post = int(t >= 3)
            did = treat * post
            ctrl = rng.normal(0.0, 1.0)
            # Channel 1: strongly affected by policy
            m1 = 1.0 + u_i + 0.1 * t + 0.55 * did + 0.2 * ctrl + rng.normal(0, 0.15)
            # Channel 2: null placebo channel
            m2 = 2.0 + u_i + 0.05 * t + 0.00 * did + 0.1 * ctrl + rng.normal(0, 0.20)
            # Outcome: effect amplified by pre-treatment base_fin
            y = 1.5 + u_i + 0.1 * t + 0.40 * did + 0.35 * did * base_fin + 0.2 * ctrl + rng.normal(0, 0.2)
            # Post-period moderator noisy shift (to verify pre-treatment freeze works)
            mod_tv = base_fin + (0.8 * did) + rng.normal(0, 0.05)
            rows.append(
                {
                    "firm_id": f"F{i:03d}",
                    "year": 2016 + t,
                    "post": post,
                    "did": did,
                    "ctrl": ctrl,
                    "m1": m1,
                    "m2": m2,
                    "mod_tv": mod_tv,
                    "y": y,
                }
            )
    return pd.DataFrame(rows)


def test_jiang_two_step_recovers_channel_and_blocks_bad_control():
    df = _make_mechanism_panel()
    res = jiang_two_step(
        df,
        treat_var="did",
        m_var="m1",
        control_vars=["ctrl"],
        unit_col="firm_id",
        time_col="year",
        theoretical_link="Policy lowers financing cost (M1), which expands green R&D (Y).",
    )
    assert res.coef == pytest.approx(0.55, abs=0.10)
    assert res.pval < 0.01
    assert res.sd_impact is not None and res.sd_impact > 0
    assert res.warnings == []

    # Same variable in both mechanism and controls must raise ValueError
    with pytest.raises(ValueError, match="Bad-control"):
        jiang_two_step(df, treat_var="did", m_var="ctrl", control_vars=["ctrl"])


def test_jiang_two_step_suite_applies_fdr_and_romano_wolf():
    df = _make_mechanism_panel()
    suite = jiang_two_step_suite(
        df,
        treat_var="did",
        mechanism_vars=["m1", "m2"],
        control_vars=["ctrl"],
        unit_col="firm_id",
        time_col="year",
        n_boot=199,
        seed=7,
    )
    assert len(suite) == 2
    r1, r2 = suite
    assert r1.fdr_qval is not None and r1.rw_pval is not None
    assert r2.fdr_qval is not None and r2.rw_pval is not None
    # Active channel survives RW & FDR; null channel does not
    assert r1.rw_pval < 0.05
    assert r2.rw_pval > 0.10


def test_baseline_moderation_freezes_pretreatment_moderator():
    df = _make_mechanism_panel()
    res = baseline_moderation(
        df,
        y_var="y",
        did_var="did",
        moderator_var="mod_tv",
        control_vars=["ctrl"],
        unit_col="firm_id",
        time_col="year",
        post_col="post",
        freeze_pre_treatment=True,
    )
    assert res.used_pre_treatment_mean is True
    assert res.did_coef == pytest.approx(0.40, abs=0.12)
    assert res.inter_coef == pytest.approx(0.35, abs=0.12)
    assert res.inter_pval < 0.01


def test_romano_wolf_stepdown_mathematical_invariants():
    rng = np.random.default_rng(1234)
    t_obs = np.array([3.8, 2.2, 0.9, 0.2])
    boot_t = rng.standard_normal(size=(999, 4))

    rw_p = romano_wolf_stepdown(t_obs, boot_t)
    single_p = np.array(
        [(1.0 + np.sum(np.abs(boot_t[:, j]) >= abs(t_obs[j]))) / 1000.0 for j in range(4)]
    )

    assert rw_p.shape == (4,)
    assert np.all((rw_p > 0.0) & (rw_p <= 1.0))
    # Monotone with descending |t|
    assert rw_p[0] <= rw_p[1] <= rw_p[2] <= rw_p[3]
    # FWER-adjusted >= unadjusted bootstrap p-value
    assert np.all(rw_p >= single_p - 1e-12)
    # Never more conservative than Bonferroni on the same bootstrap null
    assert np.all(rw_p <= np.minimum(4.0 * single_p, 1.0) + 1e-12)
