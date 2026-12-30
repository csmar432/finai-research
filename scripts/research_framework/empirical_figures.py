"""Publication-grade empirical economics & finance figure suite (AER & 《经济研究》).

All functions follow strict top-journal visual standards:
  - **AER**: Tufte-inspired monochrome/muted palette, serif typography,
    dual 95%/90% confidence intervals, zero top/right spines, crisp footnotes.
  - **《经济研究》**: CJK-safe 宋体/黑体 typography (zero tofu boxes),
    grayscale-print-safe distinct markers & line styles, 14 cm / 17 cm widths.
  - **Vector + Raster**: deterministic 300+ DPI PNG + TrueType-embedded PDF
    (`pdf.fonttype = 42`) + SVG.

Public functions:
  - ``plot_event_study_pub``: single or multi-estimator event study with dual CI
  - ``plot_placebo_dual_axis``: 《经济研究》-style KDE + p-value scatter placebo plot
  - ``plot_bacon_decomposition``: Goodman-Bacon (2021) 2x2 weight vs estimate scatter
  - ``plot_sensitivity_bounds``: HonestDiD (Rambachan-Roth) & Oster (2019) bounds
  - ``plot_heterogeneity_forest_pub``: subgroup forest plot with N & diff-test p-value
  - ``plot_grouped_event_study``: small-multiples dynamic effects across subgroups
  - ``plot_spec_curve``: AER/JF specification curve (estimates + spec dot-matrix)
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

from scripts.research_framework.pub_styles import (
    JournalStyleSpec,
    add_figure_footnote,
    add_panel_label,
    format_publication_axes,
    journal_style_context,
    save_publication_figure,
)

__all__ = [
    "plot_event_study_pub",
    "plot_placebo_dual_axis",
    "plot_bacon_decomposition",
    "plot_sensitivity_bounds",
    "plot_heterogeneity_forest_pub",
    "plot_grouped_event_study",
    "plot_spec_curve",
]


def _resolve_lang(spec: JournalStyleSpec, lang: str | None) -> str:
    return (lang or spec.lang).lower()


def _maybe_save(
    fig: plt.Figure,
    save_path: Path | str | None,
    formats: Sequence[str],
    dpi: int,
    title: str = "",
) -> list[Path]:
    if save_path is None:
        return []
    return save_publication_figure(
        fig,
        save_path,
        formats=list(formats),
        dpi=dpi,
        metadata_title=title,
    )


# ─── 1. Event Study / Parallel Trends (Single & Multi-Estimator) ──────────────


def plot_event_study_pub(
    data: pd.DataFrame | Mapping[str, pd.DataFrame],
    *,
    period_col: str = "period",
    coef_col: str = "coef",
    se_col: str = "se",
    ref_period: int = -1,
    treatment_onset: float | None = None,
    dual_ci: bool = True,
    ci_style: str = "whisker",  # "whisker" | "band" | "both"
    pretrend_f: float | None = None,
    pretrend_p: float | None = None,
    style: str = "aer",
    lang: str | None = None,
    grayscale_safe: bool = False,
    figsize: tuple[float, float] | None = None,
    xlabel: str | None = None,
    ylabel: str | None = None,
    title: str | None = None,
    footnote: str | None = None,
    save_path: Path | str | None = None,
    formats: Sequence[str] = ("pdf", "png"),
) -> plt.Figure:
    """Publication-grade event study / parallel trends figure.

    Supports either a single DataFrame or a mapping of ``{estimator_name: df}``
    (e.g. TWFE vs Callaway-Sant'Anna vs Sun-Abraham vs BJS) with automatic
    horizontal dodging, explicit ``ref_period`` hollow marker at 0, dual
    95%/90% confidence intervals, shaded post-treatment region, and pre-trend
    F-test annotation.
    """
    with journal_style_context(style, lang=lang, grayscale_safe=grayscale_safe) as spec:
        eff_lang = _resolve_lang(spec, lang)
        is_zh = eff_lang.startswith("zh")
        colors = spec.colors(grayscale_safe=grayscale_safe)

        if isinstance(data, pd.DataFrame):
            series_map: dict[str, pd.DataFrame] = {
                ("点估计" if is_zh else "Point Estimate"): data
            }
        else:
            series_map = dict(data)

        n_series = len(series_map)
        fig_w = figsize[0] if figsize else spec.double_col_in
        fig_h = figsize[1] if figsize else spec.default_height_in
        fig, ax = plt.subplots(figsize=(fig_w, fig_h))

        # Horizontal zero baseline
        ax.axhline(0.0, color=spec.zero_line_color, linewidth=0.9, linestyle="-", zorder=1)

        # Compute dodge offsets for multi-estimator overlays
        if n_series == 1:
            offsets = [0.0]
        else:
            spread = min(0.32, 0.09 * n_series)
            offsets = list(np.linspace(-spread, spread, n_series))

        all_periods: list[float] = []
        for idx, (label, raw_df) in enumerate(series_map.items()):
            df = raw_df[[period_col, coef_col, se_col]].copy()
            df = df.sort_values(period_col).reset_index(drop=True)
            if ref_period not in df[period_col].values:
                ref_row = pd.DataFrame(
                    [{period_col: ref_period, coef_col: 0.0, se_col: 0.0}]
                )
                df = (
                    pd.concat([df, ref_row], ignore_index=True)
                    .sort_values(period_col)
                    .reset_index(drop=True)
                )

            x = df[period_col].to_numpy(dtype=float) + offsets[idx]
            y = df[coef_col].to_numpy(dtype=float)
            se = df[se_col].to_numpy(dtype=float)
            all_periods.extend(df[period_col].to_numpy(dtype=float).tolist())

            color = colors[idx % len(colors)]
            ls = spec.line_styles[idx % len(spec.line_styles)]
            marker = spec.markers[idx % len(spec.markers)]

            ci95 = 1.96 * se
            ci90 = 1.645 * se

            if ci_style in ("band", "both") and n_series == 1:
                ax.fill_between(
                    x, y - ci95, y + ci95,
                    color=color, alpha=spec.ci_95_alpha, linewidth=0,
                    label=("95% 置信区间" if is_zh else "95% CI"),
                    zorder=2,
                )
                if dual_ci:
                    ax.fill_between(
                        x, y - ci90, y + ci90,
                        color=color, alpha=spec.ci_90_alpha, linewidth=0,
                        label=("90% 置信区间" if is_zh else "90% CI"),
                        zorder=2.2,
                    )

            if ci_style in ("whisker", "both"):
                # Outer 95% thin whisker with caps
                ax.errorbar(
                    x, y, yerr=ci95, fmt="none", ecolor=color,
                    elinewidth=0.95, capsize=2.8, capthick=0.85, alpha=0.85,
                    zorder=2.5,
                )
                if dual_ci:
                    # Inner 90% thicker whisker (no caps) — AER/Stata coefplot norm
                    ax.errorbar(
                        x, y, yerr=ci90, fmt="none", ecolor=color,
                        elinewidth=2.1, capsize=0, alpha=0.95,
                        zorder=2.7,
                    )

            # Connecting line + markers (hollow marker for ref_period)
            is_ref = np.isclose(df[period_col].to_numpy(dtype=float), ref_period)
            ax.plot(
                x, y, linestyle=ls, color=color, linewidth=1.25, alpha=0.85, zorder=3
            )
            ax.scatter(
                x[~is_ref], y[~is_ref],
                marker=marker, s=34, color=color, edgecolor="white", linewidth=0.5,
                label=label, zorder=4,
            )
            if np.any(is_ref):
                ax.scatter(
                    x[is_ref], y[is_ref],
                    marker=marker, s=38, facecolor="white", edgecolor=color,
                    linewidth=1.3, zorder=4.5,
                )

        # Vertical treatment onset line & subtle post-treatment shading
        onset_x = treatment_onset if treatment_onset is not None else (ref_period + 0.5)
        ax.axvline(
            onset_x, color=spec.reference_color, linestyle="--", linewidth=0.95, zorder=1.5
        )
        if all_periods:
            p_min, p_max = min(all_periods), max(all_periods)
            ax.set_xlim(p_min - 0.6, p_max + 0.6)
            ax.axvspan(onset_x, p_max + 0.6, color=spec.shade_color, alpha=0.08, zorder=0)
            unique_int = sorted({int(p) for p in all_periods if float(p).is_integer()})
            if unique_int and len(unique_int) <= 18:
                ax.set_xticks(unique_int)

        # Pre-trend joint test callout box
        if pretrend_f is not None or pretrend_p is not None:
            parts = []
            if pretrend_f is not None:
                parts.append(f"F = {pretrend_f:.2f}")
            if pretrend_p is not None:
                parts.append(f"p = {pretrend_p:.3f}")
            prefix = "事前趋势检验: " if is_zh else "Pre-trend test: "
            ax.text(
                0.02, 0.96, prefix + ", ".join(parts),
                transform=ax.transAxes, ha="left", va="top",
                fontsize=spec.legend_size, color="#222222",
                bbox={"boxstyle": "round,pad=0.3", "facecolor": "white", "edgecolor": "#CCCCCC", "alpha": 0.9},
            )

        default_x = "相对政策时点（年）" if is_zh else "Event Time (Relative to Treatment)"
        default_y = "动态处理效应估计值" if is_zh else "Estimated Treatment Effect"
        default_t = "平行趋势与动态效应检验" if is_zh else "Dynamic Treatment Effects (Event Study)"
        format_publication_axes(
            ax, spec,
            xlabel=xlabel or default_x,
            ylabel=ylabel or default_y,
            title=title if title is not None else default_t,
        )

        if n_series > 1 or ci_style in ("band", "both"):
            ax.legend(
                loc="upper center",
                bbox_to_anchor=(0.5, -0.14),
                ncol=min(4, max(2, n_series)),
                frameon=False,
                fontsize=spec.legend_size,
            )

        if footnote:
            add_figure_footnote(
                fig, footnote, spec,
                y=-0.09 if (n_series > 1 or ci_style in ("band", "both")) else -0.02,
            )

        fig.tight_layout()
        _maybe_save(fig, save_path, formats, spec.dpi, title=title or default_t)
        return fig


# ─── 2. Dual-Axis Placebo Test (《经济研究》 Iconic Figure) ───────────────────


def plot_placebo_dual_axis(
    placebo_coefs: Sequence[float] | np.ndarray,
    true_coef: float,
    *,
    placebo_pvals: Sequence[float] | np.ndarray | None = None,
    p_threshold: float = 0.10,
    style: str = "jingji_yanjiu",
    lang: str | None = None,
    grayscale_safe: bool = False,
    figsize: tuple[float, float] | None = None,
    xlabel: str | None = None,
    title: str | None = None,
    footnote: str | None = None,
    save_path: Path | str | None = None,
    formats: Sequence[str] = ("pdf", "png"),
) -> plt.Figure:
    """《经济研究》 / AER dual-axis placebo test figure.

    Left axis plots the kernel density of placebo coefficients; right axis
    overlays a hollow-circle scatter of placebo p-values (if supplied) with a
    horizontal ``p = 0.10`` threshold line; vertical dashed line marks the
    benchmark true coefficient.
    """
    with journal_style_context(style, lang=lang, grayscale_safe=grayscale_safe) as spec:
        eff_lang = _resolve_lang(spec, lang)
        is_zh = eff_lang.startswith("zh")
        colors = spec.colors(grayscale_safe=grayscale_safe)

        raw_placebo_coefs = np.asarray(placebo_coefs, dtype=float)
        coefs = raw_placebo_coefs[np.isfinite(raw_placebo_coefs)]
        if len(coefs) < 5:
            raise ValueError("placebo_coefs requires at least 5 finite values.")

        fig_w = figsize[0] if figsize else spec.single_col_in
        fig_h = figsize[1] if figsize else spec.default_height_in
        fig, ax = plt.subplots(figsize=(fig_w, fig_h))

        # Left axis: KDE curve + subtle fill (guard against degenerate zero-variance coefs)
        span = max(float(np.ptp(coefs)), abs(true_coef) * 0.4, 1e-4)
        lo = min(float(coefs.min()), true_coef) - 0.15 * span
        hi = max(float(coefs.max()), true_coef) + 0.15 * span
        x_grid = np.linspace(lo, hi, 300)
        if float(np.std(coefs)) < 1e-12:
            narrow_sd = max(span * 0.03, 1e-5)
            y_kde = stats.norm.pdf(x_grid, loc=float(np.mean(coefs)), scale=narrow_sd)
        else:
            kde = stats.gaussian_kde(coefs)
            y_kde = kde(x_grid)

        kde_color = colors[0]
        ax.plot(
            x_grid, y_kde, color=kde_color, linewidth=1.6, linestyle="-",
            label=("核密度曲线" if is_zh else "Kernel Density"), zorder=3,
        )
        ax.fill_between(x_grid, 0, y_kde, color=kde_color, alpha=0.10, zorder=2)

        # Reference lines
        ax.axvline(0.0, color=spec.reference_color, linestyle=":", linewidth=0.9, zorder=2)
        true_color = colors[1] if not grayscale_safe else "#111111"
        ax.axvline(
            true_coef, color=true_color, linestyle="--", linewidth=1.4,
            label=(f"真实估计值 = {true_coef:.4f}" if is_zh else f"Benchmark = {true_coef:.4f}"),
            zorder=4,
        )

        # Empirical randomization p-value
        emp_p = float(np.mean(np.abs(coefs) >= abs(true_coef)))
        ax.text(
            0.03, 0.95,
            (f"置换次数 N = {len(coefs)}\n经验 p 值 = {emp_p:.4f}"
             if is_zh else f"Permutations N = {len(coefs)}\nEmpirical p = {emp_p:.4f}"),
            transform=ax.transAxes, ha="left", va="top",
            fontsize=spec.legend_size, color="#222222",
            bbox={"boxstyle": "round,pad=0.3", "facecolor": "white", "edgecolor": "#CCCCCC", "alpha": 0.9},
        )

        default_x = "安慰剂回归估计系数" if is_zh else "Placebo Coefficient Estimate"
        default_y_left = "核密度" if is_zh else "Kernel Density"
        default_t = "安慰剂检验（随机置换分布）" if is_zh else "Placebo Test Distribution"
        format_publication_axes(
            ax, spec,
            xlabel=xlabel or default_x,
            ylabel=default_y_left,
            title=title if title is not None else default_t,
        )
        ax.set_ylim(bottom=0)

        handles, labels = ax.get_legend_handles_labels()

        # Right axis: hollow-circle scatter of placebo p-values
        if (
            placebo_pvals is not None
            and len(placebo_pvals) == len(raw_placebo_coefs)
            and len(placebo_pvals) > 0
        ):
            pvals = np.asarray(placebo_pvals, dtype=float)
            mask = np.isfinite(pvals) & np.isfinite(raw_placebo_coefs)
            ax2 = ax.twinx()
            p_color = colors[2] if not grayscale_safe else "#555555"
            ax2.scatter(
                raw_placebo_coefs[mask],
                pvals[mask],
                s=18, facecolors="none", edgecolors=p_color,
                linewidths=0.75, alpha=0.7,
                label=("p 值" if is_zh else "p-value"),
                zorder=2.5,
            )
            ax2.axhline(
                p_threshold, color=spec.reference_color, linestyle="-.", linewidth=0.9,
                label=f"p = {p_threshold:.2f}", zorder=2,
            )
            ax2.set_ylabel("p 值" if is_zh else "p-value", fontsize=spec.label_size, labelpad=6)
            ax2.set_ylim(-0.02, 1.05)
            ax2.spines["top"].set_visible(False)
            ax2.spines["right"].set_linewidth(spec.spine_width)
            ax2.spines["right"].set_color("#222222")
            ax2.tick_params(direction=spec.tick_direction, labelsize=spec.tick_size)

            h2, l2 = ax2.get_legend_handles_labels()
            handles += h2
            labels += l2

        ax.legend(
            handles, labels,
            loc="upper center",
            bbox_to_anchor=(0.5, -0.15),
            ncol=min(4, len(labels)),
            frameon=False,
            fontsize=spec.legend_size,
        )

        if footnote:
            add_figure_footnote(fig, footnote, spec, y=-0.09)

        fig.tight_layout()
        _maybe_save(fig, save_path, formats, spec.dpi, title=title or default_t)
        return fig


# ─── 3. Goodman-Bacon (2021) Decomposition Scatter ────────────────────────────


def plot_bacon_decomposition(
    bacon_df: pd.DataFrame,
    twfe_estimate: float | None = None,
    *,
    weight_col: str = "weight",
    estimate_col: str = "estimate",
    type_col: str = "type",
    style: str = "aer",
    lang: str | None = None,
    grayscale_safe: bool = False,
    figsize: tuple[float, float] | None = None,
    title: str | None = None,
    footnote: str | None = None,
    save_path: Path | str | None = None,
    formats: Sequence[str] = ("pdf", "png"),
) -> plt.Figure:
    """Goodman-Bacon (2021) 2x2 DID decomposition: weight vs estimate scatter."""
    with journal_style_context(style, lang=lang, grayscale_safe=grayscale_safe) as spec:
        eff_lang = _resolve_lang(spec, lang)
        is_zh = eff_lang.startswith("zh")
        colors = spec.colors(grayscale_safe=grayscale_safe)

        fig_w = figsize[0] if figsize else spec.single_col_in
        fig_h = figsize[1] if figsize else spec.default_height_in
        fig, ax = plt.subplots(figsize=(fig_w, fig_h))

        df = bacon_df.copy()
        if twfe_estimate is None and len(df) > 0:
            w_sum = float(df[weight_col].sum())
            twfe_estimate = (
                float((df[weight_col] * df[estimate_col]).sum() / w_sum)
                if w_sum > 0 else float(df[estimate_col].mean())
            )

        ax.axhline(0.0, color=spec.reference_color, linestyle=":", linewidth=0.8, zorder=1)
        if twfe_estimate is not None:
            ax.axhline(
                twfe_estimate, color=spec.zero_line_color, linestyle="--", linewidth=1.2,
                label=(f"TWFE 加权估计 = {twfe_estimate:.4f}" if is_zh else f"TWFE Estimate = {twfe_estimate:.4f}"),
                zorder=2,
            )

        groups = list(df[type_col].unique())
        for idx, grp in enumerate(groups):
            sub = df[df[type_col] == grp]
            tot_w = float(sub[weight_col].sum())
            color = colors[idx % len(colors)]
            marker = spec.markers[idx % len(spec.markers)]
            ax.scatter(
                sub[weight_col], sub[estimate_col],
                s=46, marker=marker,
                facecolor="white" if (grayscale_safe and idx % 2 == 1) else color,
                edgecolor=color, linewidth=1.1, alpha=0.9,
                label=f"{grp} (w={tot_w:.2f})",
                zorder=3,
            )

        default_x = "2×2 DID 权重" if is_zh else "2×2 DID Weight"
        default_y = "2×2 DID 估计值" if is_zh else "2×2 DID Estimate"
        default_t = "Goodman-Bacon 分解图" if is_zh else "Goodman-Bacon Decomposition"
        format_publication_axes(
            ax, spec, xlabel=default_x, ylabel=default_y,
            title=title if title is not None else default_t,
            grid_axis="both",
        )
        ax.legend(
            loc="upper center", bbox_to_anchor=(0.5, -0.15),
            ncol=2, frameon=False, fontsize=spec.legend_size,
        )
        if footnote:
            add_figure_footnote(fig, footnote, spec, y=-0.10)

        fig.tight_layout()
        _maybe_save(fig, save_path, formats, spec.dpi, title=title or default_t)
        return fig


# ─── 4. Sensitivity Bounds (HonestDiD / Oster 2019) ──────────────────────────


def plot_sensitivity_bounds(
    grid: Sequence[float] | np.ndarray,
    lower_bounds: Sequence[float] | np.ndarray,
    upper_bounds: Sequence[float] | np.ndarray,
    *,
    point_estimates: Sequence[float] | np.ndarray | None = None,
    mode: str = "honest_did",  # "honest_did" | "oster"
    reference_x: float | None = None,
    style: str = "aer",
    lang: str | None = None,
    grayscale_safe: bool = False,
    figsize: tuple[float, float] | None = None,
    title: str | None = None,
    footnote: str | None = None,
    save_path: Path | str | None = None,
    formats: Sequence[str] = ("pdf", "png"),
) -> plt.Figure:
    """Rambachan-Roth (2023) HonestDiD or Oster (2019) coefficient-stability plot."""
    with journal_style_context(style, lang=lang, grayscale_safe=grayscale_safe) as spec:
        eff_lang = _resolve_lang(spec, lang)
        is_zh = eff_lang.startswith("zh")
        colors = spec.colors(grayscale_safe=grayscale_safe)

        xs = np.asarray(grid, dtype=float)
        lb = np.asarray(lower_bounds, dtype=float)
        ub = np.asarray(upper_bounds, dtype=float)

        fig_w = figsize[0] if figsize else spec.single_col_in
        fig_h = figsize[1] if figsize else spec.default_height_in
        fig, ax = plt.subplots(figsize=(fig_w, fig_h))

        primary = colors[0]
        ax.axhline(0.0, color=spec.zero_line_color, linestyle="-", linewidth=0.9, zorder=1)
        ax.fill_between(
            xs, lb, ub, color=primary, alpha=spec.ci_95_alpha + 0.04,
            label=("稳健置信区间 / 识别区间" if is_zh else "Robust Identified Set / 95% CI"),
            zorder=2,
        )
        ax.plot(xs, lb, color=primary, linestyle="--", linewidth=1.0, zorder=3)
        ax.plot(xs, ub, color=primary, linestyle="--", linewidth=1.0, zorder=3)

        if point_estimates is not None:
            pts = np.asarray(point_estimates, dtype=float)
            ax.plot(
                xs, pts, color=primary, linestyle="-", marker="o", markersize=4.5,
                linewidth=1.4, label=("点估计 / 调整系数" if is_zh else "Adjusted Estimate"),
                zorder=4,
            )

        # Highlight breakdown point where interval crosses zero
        crosses_zero = (lb <= 0.0) & (ub >= 0.0)
        if np.any(crosses_zero) and not np.all(crosses_zero):
            first_cross_idx = int(np.argmax(crosses_zero))
            breakdown_x = float(xs[first_cross_idx])
            ax.axvline(
                breakdown_x, color=colors[1] if not grayscale_safe else "#333333",
                linestyle=":", linewidth=1.2,
                label=(f"失效临界值 ≈ {breakdown_x:.2f}" if is_zh else f"Breakdown ≈ {breakdown_x:.2f}"),
                zorder=3.5,
            )

        if reference_x is not None:
            ax.axvline(
                reference_x, color=spec.reference_color, linestyle="-.", linewidth=1.0,
                label=(f"基准阈值 = {reference_x:.2f}" if is_zh else f"Threshold = {reference_x:.2f}"),
            )

        if mode == "oster":
            default_x = r"选择比例 $\delta$" if is_zh else r"Selection Proportionality $\delta$"
            default_y = r"偏误调整系数 $\beta^*(\delta)$" if is_zh else r"Bias-Adjusted $\beta^*(\delta)$"
            default_t = "Oster (2019) 遗漏变量敏感性分析" if is_zh else "Oster (2019) Coefficient Stability"
        else:
            default_x = r"平行趋势偏离上界 $\bar{M}$" if is_zh else r"Pre-Trend Deviation Bound $\bar{M}$"
            default_y = "稳健置信区间" if is_zh else "Robust Confidence Set"
            default_t = "HonestDiD 平行趋势敏感性分析" if is_zh else "HonestDiD Sensitivity Analysis"

        format_publication_axes(
            ax, spec, xlabel=default_x, ylabel=default_y,
            title=title if title is not None else default_t,
        )
        ax.legend(loc="best", frameon=False, fontsize=spec.legend_size)
        if footnote:
            add_figure_footnote(fig, footnote, spec, y=-0.02)

        fig.tight_layout()
        _maybe_save(fig, save_path, formats, spec.dpi, title=title or default_t)
        return fig


# ─── 5. Heterogeneity Forest Plot (with N & Diff-Test Annotations) ────────────


def plot_heterogeneity_forest_pub(
    subgroups: pd.DataFrame | Sequence[dict[str, Any]],
    *,
    label_col: str = "group",
    coef_col: str = "coef",
    se_col: str = "se",
    n_col: str | None = "n_obs",
    pval_col: str | None = "pval",
    baseline_coef: float | None = None,
    diff_pvalue: float | None = None,
    dual_ci: bool = True,
    style: str = "jingji_yanjiu",
    lang: str | None = None,
    grayscale_safe: bool = False,
    figsize: tuple[float, float] | None = None,
    xlabel: str | None = None,
    title: str | None = None,
    footnote: str | None = None,
    save_path: Path | str | None = None,
    formats: Sequence[str] = ("pdf", "png"),
) -> plt.Figure:
    """Publication-grade subgroup heterogeneity forest plot."""
    with journal_style_context(style, lang=lang, grayscale_safe=grayscale_safe) as spec:
        eff_lang = _resolve_lang(spec, lang)
        is_zh = eff_lang.startswith("zh")
        colors = spec.colors(grayscale_safe=grayscale_safe)

        df = subgroups.copy() if isinstance(subgroups, pd.DataFrame) else pd.DataFrame(subgroups)
        n_rows = len(df)
        y = np.arange(n_rows)[::-1]

        fig_w = figsize[0] if figsize else spec.double_col_in
        fig_h = figsize[1] if figsize else max(3.2, 0.52 * n_rows + 1.4)
        fig, ax = plt.subplots(figsize=(fig_w, fig_h))

        coefs = df[coef_col].to_numpy(dtype=float)
        ses = df[se_col].to_numpy(dtype=float)
        ci95 = 1.96 * ses
        ci90 = 1.645 * ses

        ax.axvline(0.0, color=spec.zero_line_color, linestyle="-", linewidth=0.9, zorder=1)
        if baseline_coef is not None:
            ax.axvline(
                baseline_coef, color=spec.reference_color, linestyle="--", linewidth=1.0,
                label=(f"全样本基准 = {baseline_coef:.3f}" if is_zh else f"Full Sample = {baseline_coef:.3f}"),
                zorder=1.5,
            )

        primary = colors[0]
        ax.errorbar(
            coefs, y, xerr=ci95, fmt="none", ecolor=primary,
            elinewidth=1.0, capsize=3.0, capthick=0.9, zorder=2.5,
        )
        if dual_ci:
            ax.errorbar(
                coefs, y, xerr=ci90, fmt="none", ecolor=primary,
                elinewidth=2.3, capsize=0, zorder=2.7,
            )
        ax.scatter(
            coefs, y, s=42, marker="o", color=primary,
            edgecolor="white", linewidth=0.6, zorder=4,
        )

        # Right-side numeric annotations
        x_min = float(np.min(coefs - ci95))
        x_max = float(np.max(coefs + ci95))
        span = max(x_max - x_min, 1e-4)
        annot_x = x_max + 0.08 * span
        ax.set_xlim(x_min - 0.08 * span, x_max + 0.45 * span)

        for i, row in df.reset_index(drop=True).iterrows():
            c_val, s_val = float(row[coef_col]), float(row[se_col])
            stars = ""
            if pval_col and pval_col in df.columns and pd.notna(row[pval_col]):
                pv = float(row[pval_col])
                stars = "***" if pv < 0.01 else "**" if pv < 0.05 else "*" if pv < 0.10 else ""
            txt = f"{c_val:.3f}{stars} ({s_val:.3f})"
            if n_col and n_col in df.columns and pd.notna(row[n_col]):
                txt += f"  [N={int(row[n_col]):,}]"
            ax.text(
                annot_x, y[i], txt,
                va="center", ha="left", fontsize=spec.tick_size - 0.5, color="#222222",
            )

        ax.set_yticks(y)
        ax.set_yticklabels(df[label_col].astype(str).tolist(), fontsize=spec.tick_size)

        if diff_pvalue is not None:
            d_txt = (
                f"组间系数差异检验 p = {diff_pvalue:.3f}"
                if is_zh else f"Subgroup equality test p = {diff_pvalue:.3f}"
            )
            ax.text(
                0.02, 0.03, d_txt,
                transform=ax.transAxes, ha="left", va="bottom",
                fontsize=spec.legend_size, color="#222222",
                bbox={"boxstyle": "round,pad=0.25", "facecolor": "white", "edgecolor": "#CCCCCC", "alpha": 0.9},
            )

        default_x = "处理效应估计值（90% / 95% 置信区间）" if is_zh else "Treatment Effect (90% / 95% CI)"
        default_t = "异质性分析森林图" if is_zh else "Heterogeneity Analysis (Subgroup Effects)"
        format_publication_axes(
            ax, spec,
            xlabel=xlabel or default_x,
            title=title if title is not None else default_t,
            grid_axis="x",
        )
        if baseline_coef is not None:
            ax.legend(loc="upper right", frameon=False, fontsize=spec.legend_size)
        if footnote:
            add_figure_footnote(fig, footnote, spec, y=-0.02)

        fig.tight_layout()
        _maybe_save(fig, save_path, formats, spec.dpi, title=title or default_t)
        return fig


# ─── 6. Grouped / Spatial Dynamic Effects (Small Multiples) ───────────────────


def plot_grouped_event_study(
    group_dfs: Mapping[str, pd.DataFrame],
    *,
    period_col: str = "period",
    coef_col: str = "coef",
    se_col: str = "se",
    ref_period: int = -1,
    ncols: int = 2,
    style: str = "jingji_yanjiu",
    lang: str | None = None,
    grayscale_safe: bool = False,
    figsize: tuple[float, float] | None = None,
    footnote: str | None = None,
    save_path: Path | str | None = None,
    formats: Sequence[str] = ("pdf", "png"),
) -> plt.Figure:
    """Small-multiples event study across subgroups or spatial regions with shared y-scale."""
    with journal_style_context(style, lang=lang, grayscale_safe=grayscale_safe) as spec:
        eff_lang = _resolve_lang(spec, lang)
        is_zh = eff_lang.startswith("zh")
        colors = spec.colors(grayscale_safe=grayscale_safe)

        items = list(group_dfs.items())
        n_panels = len(items)
        if n_panels == 0:
            raise ValueError("group_dfs must contain at least one subgroup DataFrame.")

        cols = min(ncols, n_panels)
        rows = int(np.ceil(n_panels / cols))
        fig_w = figsize[0] if figsize else spec.double_col_in
        fig_h = figsize[1] if figsize else max(3.2, 2.7 * rows)
        fig, axes = plt.subplots(rows, cols, figsize=(fig_w, fig_h), sharey=True, squeeze=False)
        flat_axes = axes.ravel()

        panel_tags = [f"({chr(97 + i)})" for i in range(n_panels)]
        for idx, (grp_name, raw_df) in enumerate(items):
            ax = flat_axes[idx]
            df = raw_df[[period_col, coef_col, se_col]].sort_values(period_col).reset_index(drop=True)
            if ref_period not in df[period_col].values:
                df = pd.concat(
                    [df, pd.DataFrame([{period_col: ref_period, coef_col: 0.0, se_col: 0.0}])],
                    ignore_index=True,
                ).sort_values(period_col)

            x = df[period_col].to_numpy(dtype=float)
            y = df[coef_col].to_numpy(dtype=float)
            se = df[se_col].to_numpy(dtype=float)
            color = colors[idx % len(colors)]
            marker = spec.markers[idx % len(spec.markers)]

            ax.axhline(0.0, color=spec.zero_line_color, linewidth=0.8, zorder=1)
            ax.axvline(ref_period + 0.5, color=spec.reference_color, linestyle="--", linewidth=0.85, zorder=1.5)
            ax.errorbar(x, y, yerr=1.96 * se, fmt="none", ecolor=color, elinewidth=0.9, capsize=2.3, zorder=2)
            ax.errorbar(x, y, yerr=1.645 * se, fmt="none", ecolor=color, elinewidth=1.9, capsize=0, zorder=2.2)
            ax.plot(x, y, color=color, linewidth=1.1, zorder=3)
            ax.scatter(x, y, marker=marker, s=28, color=color, edgecolor="white", linewidth=0.4, zorder=4)

            format_publication_axes(
                ax, spec,
                xlabel=("相对政策时点" if is_zh else "Event Time") if idx >= (rows - 1) * cols else None,
                ylabel=("处理效应" if is_zh else "Effect") if idx % cols == 0 else None,
            )
            add_panel_label(ax, f"{panel_tags[idx]} {grp_name}", spec)

        for extra_ax in flat_axes[n_panels:]:
            extra_ax.set_visible(False)

        if footnote:
            add_figure_footnote(fig, footnote, spec, y=-0.02)

        fig.tight_layout()
        _maybe_save(fig, save_path, formats, spec.dpi, title="Grouped Event Study")
        return fig


# ─── 7. Specification Curve (Multiverse Robustness) ───────────────────────────


def plot_spec_curve(
    specs_df: pd.DataFrame,
    spec_cols: Sequence[str],
    *,
    coef_col: str = "coef",
    se_col: str = "se",
    baseline_col: str | None = "is_baseline",
    style: str = "aer",
    lang: str | None = None,
    grayscale_safe: bool = False,
    figsize: tuple[float, float] | None = None,
    title: str | None = None,
    footnote: str | None = None,
    save_path: Path | str | None = None,
    formats: Sequence[str] = ("pdf", "png"),
) -> plt.Figure:
    """AER / JF specification curve: sorted estimates (top) + spec indicator matrix (bottom)."""
    with journal_style_context(style, lang=lang, grayscale_safe=grayscale_safe) as spec:
        eff_lang = _resolve_lang(spec, lang)
        is_zh = eff_lang.startswith("zh")
        colors = spec.colors(grayscale_safe=grayscale_safe)

        df = specs_df.sort_values(coef_col).reset_index(drop=True)
        n_specs = len(df)
        x = np.arange(n_specs)

        fig_w = figsize[0] if figsize else spec.double_col_in
        fig_h = figsize[1] if figsize else max(4.4, 2.6 + 0.28 * len(spec_cols))
        fig, (ax_top, ax_bot) = plt.subplots(
            2, 1, figsize=(fig_w, fig_h), sharex=True,
            gridspec_kw={"height_ratios": [2.2, max(1.0, 0.28 * len(spec_cols))], "hspace": 0.08},
        )

        coefs = df[coef_col].to_numpy(dtype=float)
        ses = df[se_col].to_numpy(dtype=float)
        is_base = (
            df[baseline_col].astype(bool).to_numpy()
            if (baseline_col and baseline_col in df.columns)
            else np.zeros(n_specs, dtype=bool)
        )

        primary = colors[0]
        accent = colors[1] if not grayscale_safe else "#111111"

        ax_top.axhline(0.0, color=spec.zero_line_color, linewidth=0.9, zorder=1)
        ax_top.errorbar(
            x[~is_base], coefs[~is_base], yerr=1.96 * ses[~is_base],
            fmt="o", color=primary, ecolor=primary, elinewidth=0.9,
            markersize=4.0, capsize=0, alpha=0.8, zorder=3,
            label=("替代设定 (95% CI)" if is_zh else "Alternative Specs (95% CI)"),
        )
        if np.any(is_base):
            ax_top.errorbar(
                x[is_base], coefs[is_base], yerr=1.96 * ses[is_base],
                fmt="D", color=accent, ecolor=accent, elinewidth=1.4,
                markersize=6.0, capsize=2.5, zorder=4,
                label=("基准设定" if is_zh else "Baseline Spec"),
            )
            ax_top.axhline(
                float(coefs[is_base][0]), color=accent, linestyle=":", linewidth=0.9, alpha=0.7
            )

        default_t = "多设定稳健性曲线（Specification Curve）" if is_zh else "Specification Curve Analysis"
        format_publication_axes(
            ax_top, spec,
            ylabel=("估计系数" if is_zh else "Estimated Coefficient"),
            title=title if title is not None else default_t,
        )
        ax_top.legend(loc="upper left", frameon=False, fontsize=spec.legend_size)

        # Bottom specification indicator dot-matrix
        for row_idx, col_name in enumerate(spec_cols):
            active = df[col_name].astype(bool).to_numpy()
            y_val = len(spec_cols) - 1 - row_idx
            ax_bot.scatter(
                x[~active], np.full(np.sum(~active), y_val),
                s=14, marker="o", color="#E0E0E0", zorder=2,
            )
            ax_bot.scatter(
                x[active], np.full(np.sum(active), y_val),
                s=22, marker="s", color=primary, zorder=3,
            )
            if np.any(is_base & active):
                ax_bot.scatter(
                    x[is_base & active], np.full(np.sum(is_base & active), y_val),
                    s=30, marker="D", color=accent, zorder=4,
                )

        ax_bot.set_yticks(range(len(spec_cols)))
        ax_bot.set_yticklabels(list(reversed(spec_cols)), fontsize=spec.tick_size - 0.5)
        ax_bot.set_ylim(-0.6, len(spec_cols) - 0.4)
        format_publication_axes(
            ax_bot, spec,
            xlabel=("模型设定编号（按估计系数排序）" if is_zh else "Specification (Sorted by Estimate)"),
            grid_axis="x",
        )
        ax_bot.grid(False)

        if footnote:
            add_figure_footnote(fig, footnote, spec, y=-0.02)

        fig.tight_layout()
        _maybe_save(fig, save_path, formats, spec.dpi, title=title or default_t)
        return fig
