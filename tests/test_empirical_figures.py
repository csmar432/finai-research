"""Tests for AER & 《经济研究》 publication-grade empirical figure suite."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest

from scripts.core.plotstyle_validator import (
    IssueSeverity,
    JournalStandard,
    PlotStyleValidator,
)
from scripts.research_framework.empirical_figures import (
    plot_bacon_decomposition,
    plot_event_study_pub,
    plot_grouped_event_study,
    plot_heterogeneity_forest_pub,
    plot_placebo_dual_axis,
    plot_sensitivity_bounds,
    plot_spec_curve,
)
from scripts.research_framework.fin_charts import ChartConfig, FinancialChartFactory


def _assert_nonblank_png(path: Path) -> None:
    from PIL import Image

    assert path.exists()
    img = Image.open(path).convert("RGB")
    arr = np.asarray(img, dtype=float)
    assert arr.std() > 5.0, f"Rendered PNG appears blank or uniform: {path}"


def _sample_event_study_df(shift: float = 0.0) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "period": [-4, -3, -2, 0, 1, 2, 3, 4],
            "coef": [-0.02, 0.01, -0.01, 0.08 + shift, 0.14 + shift, 0.19 + shift, 0.21 + shift, 0.20 + shift],
            "se": [0.03, 0.028, 0.025, 0.032, 0.035, 0.038, 0.041, 0.044],
        }
    )


class TestEventStudyPub:
    def test_aer_multi_estimator_event_study(self, tmp_path):
        data = {
            "TWFE": _sample_event_study_df(0.0),
            "Callaway-Sant'Anna": _sample_event_study_df(0.015),
            "Sun-Abraham": _sample_event_study_df(-0.01),
        }
        stem = tmp_path / "aer_es"
        fig = plot_event_study_pub(
            data,
            ref_period=-1,
            dual_ci=True,
            pretrend_f=0.62,
            pretrend_p=0.601,
            style="aer",
            footnote="Notes: 90% (thick) and 95% (thin) CIs clustered at firm level.",
            save_path=stem,
            formats=("pdf", "svg", "png"),
        )
        assert not fig.axes[0].spines["top"].get_visible()
        assert not fig.axes[0].spines["right"].get_visible()
        plt.close(fig)

        for ext in ("pdf", "svg", "png"):
            assert stem.with_suffix(f".{ext}").exists()
        _assert_nonblank_png(stem.with_suffix(".png"))

        v = PlotStyleValidator(journal=JournalStandard.AER)
        issues = v.validate_figure(stem.with_suffix(".png"))
        assert not any(i.severity == IssueSeverity.ERROR for i in issues), issues

    def test_jjyj_single_band_event_study_grayscale(self, tmp_path):
        stem = tmp_path / "jjyj_es"
        fig = plot_event_study_pub(
            _sample_event_study_df(),
            ci_style="both",
            pretrend_f=0.84,
            pretrend_p=0.472,
            style="jingji_yanjiu",
            grayscale_safe=True,
            save_path=stem,
            formats=("png", "pdf"),
        )
        plt.close(fig)
        _assert_nonblank_png(stem.with_suffix(".png"))


class TestPlaceboDualAxis:
    def test_jjyj_dual_axis_placebo_grayscale(self, tmp_path):
        rng = np.random.default_rng(2026)
        coefs = rng.normal(0.0, 0.032, size=500)
        t_stats = np.abs(coefs / 0.032)
        from scipy import stats

        pvals = 2 * (1 - stats.norm.cdf(t_stats))
        stem = tmp_path / "placebo_jjyj"
        fig = plot_placebo_dual_axis(
            coefs,
            true_coef=0.148,
            placebo_pvals=pvals,
            style="jingji_yanjiu",
            grayscale_safe=True,
            footnote="注：虚线为基准回归真实估计值，水平点划线为 p=0.10 显著性阈值。",
            save_path=stem,
            formats=("pdf", "png"),
        )
        # Twin axis should exist
        assert len(fig.axes) == 2
        plt.close(fig)
        _assert_nonblank_png(stem.with_suffix(".png"))

        v = PlotStyleValidator(journal=JournalStandard.CHINESE)
        issues = v.validate_figure(stem.with_suffix(".png"))
        assert not any(i.severity == IssueSeverity.ERROR for i in issues), issues


class TestBaconAndSensitivity:
    def test_bacon_decomposition(self, tmp_path):
        df = pd.DataFrame(
            {
                "weight": [0.42, 0.21, 0.18, 0.11, 0.08],
                "estimate": [0.16, 0.14, 0.11, -0.02, 0.09],
                "type": [
                    "Treated vs. Never",
                    "Treated vs. Never",
                    "Earlier vs. Later",
                    "Later vs. Earlier",
                    "Earlier vs. Later",
                ],
            }
        )
        stem = tmp_path / "bacon"
        fig = plot_bacon_decomposition(df, style="aer", save_path=stem, formats=("png", "pdf"))
        plt.close(fig)
        _assert_nonblank_png(stem.with_suffix(".png"))

    @pytest.mark.parametrize("mode", ["honest_did", "oster"])
    def test_sensitivity_bounds(self, tmp_path, mode: str):
        grid = np.linspace(0.0, 2.0, 9)
        lb = 0.12 - 0.09 * grid
        ub = 0.20 + 0.04 * grid
        pts = 0.16 - 0.04 * grid
        stem = tmp_path / f"sens_{mode}"
        fig = plot_sensitivity_bounds(
            grid, lb, ub, point_estimates=pts, mode=mode, reference_x=1.0,
            style="aer" if mode == "honest_did" else "jingji_yanjiu",
            save_path=stem, formats=("png",),
        )
        plt.close(fig)
        _assert_nonblank_png(stem.with_suffix(".png"))


class TestHeterogeneityGroupedAndSpecCurve:
    def test_heterogeneity_forest_pub(self, tmp_path):
        rows = [
            {"group": "国有企业", "coef": 0.095, "se": 0.041, "n_obs": 4820, "pval": 0.021},
            {"group": "非国有企业", "coef": 0.214, "se": 0.038, "n_obs": 7310, "pval": 0.000},
            {"group": "东部地区", "coef": 0.188, "se": 0.036, "n_obs": 6950, "pval": 0.000},
            {"group": "中西部地区", "coef": 0.102, "se": 0.048, "n_obs": 5180, "pval": 0.034},
        ]
        stem = tmp_path / "het_forest"
        fig = plot_heterogeneity_forest_pub(
            rows, baseline_coef=0.156, diff_pvalue=0.018,
            style="jingji_yanjiu", save_path=stem, formats=("png", "pdf"),
        )
        plt.close(fig)
        _assert_nonblank_png(stem.with_suffix(".png"))

    def test_grouped_event_study(self, tmp_path):
        group_dfs = {
            "State-Owned Firms": _sample_event_study_df(-0.04),
            "Private Firms": _sample_event_study_df(0.05),
        }
        stem = tmp_path / "grouped_es"
        fig = plot_grouped_event_study(
            group_dfs, style="aer", ncols=2, save_path=stem, formats=("png",)
        )
        assert len(fig.axes) == 2
        plt.close(fig)
        _assert_nonblank_png(stem.with_suffix(".png"))

    def test_spec_curve(self, tmp_path):
        df = pd.DataFrame(
            {
                "coef": [0.11, 0.13, 0.15, 0.16, 0.18, 0.19],
                "se": [0.03, 0.028, 0.025, 0.027, 0.031, 0.035],
                "Firm FE": [True, True, True, True, True, False],
                "Year FE": [True, True, True, False, True, True],
                "Controls": [False, True, True, True, False, True],
                "Cluster Firm": [True, True, True, True, False, True],
                "is_baseline": [False, False, True, False, False, False],
            }
        )
        stem = tmp_path / "spec_curve"
        fig = plot_spec_curve(
            df,
            spec_cols=["Firm FE", "Year FE", "Controls", "Cluster Firm"],
            style="aer",
            save_path=stem,
            formats=("png", "pdf"),
        )
        assert len(fig.axes) == 2
        plt.close(fig)
        _assert_nonblank_png(stem.with_suffix(".png"))


class TestFactoryIntegration:
    def test_factory_dispatches_new_pub_figures(self, tmp_path):
        cfg = ChartConfig(
            output_formats=["png"],
            journal_preset="aer",
            lang="en",
        )
        factory = FinancialChartFactory(output_dir=tmp_path, config=cfg)
        fig = factory.plot("event_study_pub", _sample_event_study_df(), output_name="f_es")
        assert fig is not None
        _assert_nonblank_png(tmp_path / "f_es.png")
