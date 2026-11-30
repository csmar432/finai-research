"""Wave-2 end-to-end econometric packaging & write-gate wiring tests."""
from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pandas as pd

from scripts.core.empirical_explore import explore_did_suite
from scripts.core.empirical_package import (
    empty_package,
    package_from_pipeline_ctx,
    validate_package,
    write_gate,
)
from scripts.research_framework.gold_tables import build_gold_tables
from scripts.research_framework.mediation_test import jiang_two_step_suite
from scripts.research_framework.modern_did import ModernDiDEngine


def _make_staggered_panel(seed: int = 2026) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(60):
        g = 2018 if i < 20 else (2020 if i < 40 else 0)
        treat_grp = int(g > 0)
        u_i = rng.normal(0.0, 0.5)
        for year in range(2015, 2023):
            treated = int(g > 0 and year >= g)
            post = int(year >= 2018)
            x1 = rng.normal(0.0, 1.0)
            m1 = 1.0 + u_i + 0.1 * (year - 2015) + 0.45 * treated + rng.normal(0, 0.15)
            m2 = 2.0 + u_i + 0.05 * (year - 2015) + 0.30 * treated + rng.normal(0, 0.15)
            y = 1.5 + u_i + 0.1 * (year - 2015) + 0.60 * treated + 0.2 * x1 + rng.normal(0, 0.2)
            rows.append(
                {
                    "ticker": f"F{i:03d}",
                    "year": year,
                    "treat": treat_grp,
                    "post": post,
                    "did": treated,
                    "x1": x1,
                    "m1": m1,
                    "m2": m2,
                    "y": y,
                }
            )
    return pd.DataFrame(rows)


def test_end_to_end_pipeline_ctx_populates_econ_sig_staggered_and_mht():
    df = _make_staggered_panel()
    gold = build_gold_tables(
        df,
        y_var="y",
        treat_var="treat",
        time_var="post",
        unit_col="ticker",
        year_col="year",
        x_vars=["x1"],
        mechanism_vars=["m1", "m2"],
    )
    engine = ModernDiDEngine(
        df=df,
        y_var="y",
        treat_var="did",
        time_var="year",
        unit_var="ticker",
        x_vars=["x1"],
        cluster_var="ticker",
    )
    explore = explore_did_suite(engine, level="explore", cluster_var="ticker")
    assert "sun_abraham" in explore.succeeded
    assert "bjs_imputation" in explore.succeeded
    assert "stacked_did" in explore.succeeded
    assert "joint_event_study" in explore.succeeded
    assert "honest_did_sensitivity" in explore.succeeded

    mht_rows = jiang_two_step_suite(
        df,
        treat_var="did",
        mechanism_vars=["m1", "m2"],
        control_vars=["x1"],
        unit_col="ticker",
        time_col="year",
        n_boot=99,
        seed=7,
    )
    ctx = SimpleNamespace(
        topic="Carbon Policy and Firm Output",
        gold_tables=gold,
        modern_did_results=explore.results,
        robustness_report=None,
        figure_manifest=[
            {"name": "fig1_event_study", "path": "output/figures/fig1.pdf", "validator_errors": 0}
        ],
        multi_testing={
            "method": "romano_wolf",
            "adjusted_pvals": {r.channel: r.rw_pval for r in mht_rows},
        },
    )

    pkg = package_from_pipeline_ctx(ctx)
    assert pkg["economic_significance"]["sd_impact"] is not None
    assert pkg["economic_significance"]["mde_80"] is not None
    assert {"sun_abraham", "bjs_imputation", "stacked_did"}.issubset(
        set(pkg["staggered_estimators"].keys())
    )
    assert pkg["inference"]["staggered"] is True
    assert pkg["inference"]["staggered_estimator"] == "sun_abraham"
    assert pkg["inference"]["pretrend_sensitivity"] == "honest_did"
    assert len(pkg["figures"]) == 1
    assert pkg["multi_testing"]["method"] == "romano_wolf"
    assert pkg["figure_gate"]["event_post_n"] > 0


def test_validate_econ_extensions_fail_closed_on_malformed_and_soft_skip_legacy():
    # Legacy package without new keys should not emit new errors
    legacy = empty_package(mode="gold", unit="firm")
    legacy.pop("economic_significance", None)
    legacy.pop("staggered_estimators", None)
    legacy.pop("figures", None)
    legacy.pop("multi_testing", None)
    legacy_codes = {f.code for f in validate_package(legacy) if f.severity == "error"}
    assert "economic_significance" not in legacy_codes
    assert "staggered_estimators" not in legacy_codes
    assert "figures" not in legacy_codes
    assert "multi_testing" not in legacy_codes

    # Malformed new fields must fail closed
    bad = empty_package(mode="gold", unit="firm")
    bad["main_coef"] = 0.5
    bad["economic_significance"] = {"sd_impact": float("nan")}
    bad["staggered_estimators"] = {
        "sun_abraham": {"coef": -0.2, "se": 0.05, "pval": 0.01},
        "broken": {"coef": float("inf"), "se": -1.0, "pval": 2.5},
    }
    bad["figures"] = [{"name": "fig_bad", "path": "x.pdf", "validator_errors": 2}]
    bad["multi_testing"] = {"method": "unknown_method", "adjusted_pvals": {"m1": 1.5}}

    findings = write_gate(bad)
    err_codes = {f.code for f in findings if f.severity == "error"}
    warn_codes = {f.code for f in findings if f.severity == "warning"}
    assert "economic_significance" in err_codes
    assert "staggered_estimators" in err_codes
    assert "figures_invalid" in err_codes
    assert "multi_testing" in err_codes
    assert "staggered_sign_flip" in warn_codes
