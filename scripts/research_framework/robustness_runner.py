"""稳健性检验自动化引擎 — 封装 19 种稳健性检验，覆盖 JF/JFE/RFS 和中文顶刊标准。

本模块自动生成并执行稳健性检验，覆盖：

基础检验（8种）：
  1. 平行趋势检验（事件研究）
  2. Bacon 分解（权重诊断）
  3. 安慰剂检验（Placebo）
  4. 倾向得分匹配（PSM）
  5. 更换因变量（替换被解释变量）
  6. 更换控制变量（排除替代解释）
  7. 子样本检验（异质性稳健）
  8. 剔除极端观测（影响点分析）

高级检验（6种，v1.5.2+）：
  9.  Wild Cluster Bootstrap（聚类稳健推断）
  10. 改变聚类层级（SE 结构变换）
  11. 排除预期效应（anticipation effect）
  12. Honest DiD（Rambachan-Roth 2023）
  13. 三重差分 DDD
  14. Oster Bounds（Selection-on-unobservables）

扩展检验（5种，v1.6.0+）：
  15. PSM 截断（共同取值范围 / Overlap）
  16. 组合 DDD（多第三维度 / 多重差分）
  17. IV 工具变量子样本排除
  18. 滞后因变量（动态面板检验）
  19. 剔除极端观测（分位数截断）

Usage:
    runner = RobustnessRunner(df, baseline_result)
    runner.add_test("parallel_trends")
    runner.add_test("psm_truncation", sub_config={"trim_pct": 5})
    runner.add_test("combined_ddd", sub_config={"max_group3": 3})
    runner.add_test("iv_robust", sub_config={"exclude_var": "province", "exclude_values": ["beijing"]})
    runner.add_test("lagged_depvar", sub_config={"n_lags": 1})
    runner.add_test("oster_bounds", sub_config={"max_R2": 1.5})
    report = runner.run_all()
    report.print_report()
    report.save_latex("robustness.tex")
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

__all__ = [
    "RobustnessRunner",
    "RobustnessTest",
    "RobustnessReport",
    "oster_bounds",
    "apply_fdr_correction",
    "summarize_robustness_with_fdr",
    "run_with_fdr_correction",
]

_log = logging.getLogger("robustness_runner")
_log.setLevel(logging.INFO)


@dataclass
class RobustnessTest:
    """
    单个稳健性检验结果。

    Attributes
    ----------
    test_name : str
        检验名称。
    test_type : str
        检验类型。
    did_coef : float
        估计的 DID 系数。
    did_se : float
        标准误。
    did_pval : float
        p 值。
    is_consistent : bool
        方向是否与基准一致。
    is_significant : bool
        是否显著。
    note : str
        备注。
    details : dict
        额外信息。
    """

    test_name: str
    test_type: str
    did_coef: float
    did_se: float
    did_pval: float
    is_consistent: bool = True
    is_significant: bool = True
    note: str = ""
    details: dict = field(default_factory=dict)


@dataclass
class RobustnessReport:
    """
    完整稳健性检验报告。

    Attributes
    ----------
    baseline_result : dict
        基准回归结果。
    tests : list[RobustnessTest]
        所有检验结果。
    overall_consistency : float
        一致率（方向一致的检验占比）。
    overall_significance : float
        显著率。
    """

    baseline_result: dict
    tests: list[RobustnessTest] = field(default_factory=list)

    @property
    def overall_consistency(self) -> float:
        if not self.tests:
            return 0.0
        consistent = sum(1 for t in self.tests if t.is_consistent)
        return consistent / len(self.tests)

    @property
    def overall_significance(self) -> float:
        if not self.tests:
            return 0.0
        sig = sum(1 for t in self.tests if t.is_significant)
        return sig / len(self.tests)

    def to_dataframe(self) -> pd.DataFrame:
        rows = []
        for t in self.tests:
            rows.append({
                "Test": t.test_name,
                "Type": t.test_type,
                "DID Coef": t.did_coef,
                "SE": t.did_se,
                "p-value": t.did_pval,
                "Consistent": "✓" if t.is_consistent else "✗",
                "Significant": "✓" if t.is_significant else "✗",
                "Note": t.note,
            })

        # Baseline row
        br = self.baseline_result
        rows.insert(0, {
            "Test": "(Baseline)",
            "Type": "OLS",
            "DID Coef": br.get("coef", 0),
            "SE": br.get("se", 0),
            "p-value": br.get("pval", 1),
            "Consistent": "—",
            "Significant": "✓" if br.get("pval", 1) < 0.05 else "✗",
            "Note": "基准回归",
        })

        return pd.DataFrame(rows)

    def to_latex(self) -> str:
        df = self.to_dataframe()
        if df.empty:
            return ""

        caption = "\\caption{Robustness Checks}"
        label = "\\label{tab:robustness}"

        lines = [
            "\\begin{sidewaystable}[htbp]",
            "  \\centering",
            f"  {caption}",
            f"  {label}",
            "  \\begin{threeparttable}",
            "  \\begin{tabular}{lrrrrccl}",
            "    \\toprule",
            "    \\textbf{Test} & \\textbf{Type} & "
            "\\textbf{DID Coef} & \\textbf{SE} & "
            "\\textbf{p-value} & \\textbf{Consistent} & "
            "\\textbf{Sig.} & \\textbf{Note} \\\\ \n    \\midrule",
        ]

        for _, row in df.iterrows():
            # NaN values are rendered as "—" (em-dash) to avoid LaTeX math-mode
            # errors.  This is intentional: unavailable tests have no p-value
            # or coefficient, and the "—" signals "not computed" rather than
            # "zero" or "missing in a confusing way".
            def fmt(val, is_math=False):
                if pd.isna(val):
                    return "—"
                if is_math:
                    return f"${val:.4f}$"
                return f"{val:.4f}"

            lines.append(
                f"    {row['Test']} & {row['Type']} & "
                f"{fmt(row['DID Coef'], True)} & "
                f"{fmt(row['SE'], True)} & "
                f"{fmt(row['p-value'], True)} & "
                f"{row['Consistent']} & {row['Significant']} & {row['Note']} \\\\ "
            )

        lines.extend([
            "    \\bottomrule",
            "  \\end{tabular}",
            "  \\begin{tablenotes}",
            "    \\small",
            "    \\item Consistent = DID coefficient has same sign as baseline. ",
            "    Significant = p-value $<$ 0.05.",
            "    $^{***}p<0.01$, $^{**}p<0.05$, $^{*}p<0.10$.",
            "  \\end{tablenotes}",
            "  \\end{threeparttable}",
            "\\end{sidewaystable}",
        ])
        return "\n".join(lines)


class RobustnessRunner:
    """
    稳健性检验自动化引擎。

    用法：
        runner = RobustnessRunner(df, baseline_result)
        runner.add_test("parallel_trends")
        runner.add_test("placebo")
        runner.add_test("psm")
        runner.add_test("replace_outliers")
        runner.add_test("replace_depvar")
        runner.add_test("iv")
        runner.add_test("wild_bootstrap")
        runner.add_test("sub_sample", sub_config={"year_range": [2019, 2023]})
        runner.add_test("sub_sample", sub_config={"industry": "manufacturing"})
        report = runner.run_all()
    """

    # 中文顶刊所需最小稳健性检验数量
    MIN_TESTS = 4

    def __init__(
        self,
        df: pd.DataFrame,
        baseline_result: dict,
        y_var: str = "y",
        treat_var: str = "did",
        time_var: str = "post",
        unit_var: str = "ticker",
        x_vars: list[str] | None = None,
    ):
        self.df = df.copy()
        self.baseline_result = baseline_result
        self.y_var = y_var
        self.treat_var = treat_var
        self.time_var = time_var
        self.unit_var = unit_var
        self.x_vars = x_vars or []
        self._pending_tests: list[tuple[str, dict]] = []
        self._report: RobustnessReport | None = None

        # ── P2-QUAL-2: Simulated data integrity check ──────────────────────
        # Mirror RegressionEngine's safeguard: if df.attrs flags simulated
        # variables, emit a loud warning. Robustness results on synthetic
        # data must not be used as empirical evidence.
        try:
            df_meta = getattr(df, "attrs", {}) or {}
            is_simulated = bool(df_meta.get("is_simulated", False))
            simulated_vars = list(df_meta.get("simulated_vars", []))
            if is_simulated or simulated_vars:
                msg = (
                    "[RobustnessRunner] WARNING: input dataframe contains "
                    f"{len(simulated_vars)} simulated variable(s). "
                    "Robustness checks on synthetic data are demonstration only."
                )
                _log.warning(msg)
        except Exception:  # noqa: S110
            pass

    def add_test(
        self,
        test_name: str,
        sub_config: dict | None = None,
    ) -> "RobustnessRunner":
        """链式添加稳健性检验。"""
        self._pending_tests.append((test_name, sub_config or {}))
        return self

    def run_all(self) -> RobustnessReport:
        """运行所有待执行检验。"""
        report = RobustnessReport(baseline_result=self.baseline_result)

        for test_name, config in self._pending_tests:
            try:
                test_result = self._run_single_test(test_name, config)
                if test_result:
                    report.tests.append(test_result)
            except Exception as exc:
                _log.warning(f"[RobustnessRunner] {test_name} failed: {exc}")

        self._report = report
        return report

    def _run_single_test(self, test_name: str, config: dict) -> RobustnessTest | None:
        """执行单个检验。"""
        dispatch = {
            "parallel_trends": self._test_parallel_trends,
            "placebo": self._test_placebo,
            "psm": self._test_psm,
            "replace_outliers": self._test_replace_outliers,
            "replace_depvar": self._test_replace_depvar,
            "iv": self._test_iv,
            "wild_bootstrap": self._test_wild_bootstrap,
            "sub_sample": lambda cfg: self._test_sub_sample(
                year_range=cfg.get("year_range"),
                industry=cfg.get("industry"),
                n_firms=cfg.get("n_firms"),
            ),
            "remove_extreme": self._test_remove_extreme,
            "change_control": self._test_change_control,
            # 高级稳健性检验（v1.5.2）
            "honest_did": self._test_honest_did,
            "change_cluster": self._test_change_cluster,
            "triple_did": self._test_triple_did,
            # 新增5种稳健性检验（v1.6.0）
            "exclude_preannouncement": self._test_exclude_preannouncement,
            "psm_truncation": self._test_psm_truncation,
            "combined_ddd": self._test_combined_ddd,
            "iv_robust": self._test_iv_robust,
            "lagged_depvar": self._test_lagged_depvar,
            # v1.7.0 新增
            "oster_bounds": self._test_oster_bounds,
            # v2.2 (2026-07-13, PR-3.5) 新增：伪事件日随机化
            "pseudo_event_day": self._test_pseudo_event_day,
        }

        runner = dispatch.get(test_name)
        if not runner:
            _log.warning(f"[RobustnessRunner] Unknown test: {test_name}")
            return None

        return runner(config)

    # ── Orphan-engine dispatch (v1.8.0 / audit_fix_2026_07_12) ─────────
    # 13 specialized econometric engines reachable via run_method_specific().
    # Imports are wrapped in try/except; missing optional deps degrade gracefully
    # (status="skipped", not a crash). Results are cached by (method, id(df), kw)
    # so repeated calls with the same inputs are idempotent.
    #
    # v1.8.0 (P1-2): wired 11 orphan engines (rdd, lp_did, ife, synthetic_did,
    #   panel_quantile, panel_threshold, spatial, panel_var, garch, tvp_var, cox_ph).
    # v1.8.7 (P1-3): wired triple_diff_did and psm_did (DDD + PSM-DID).
    # The framework was a "library catalog" — code existed but only ~28% was
    # reachable from any pipeline entry point. After this fix 13/47 modules
    # are reachable (28%).
    _METHOD_DISPATCH: dict[str, str] = {
        "rdd": "rdd.RDDEngine",
        "lp_did": "local_projections_did.LocalProjectionsDIDEngine",
        "ife": "interactive_fixed_effects.InteractiveFixedEffects",
        "synthetic_did": "synthetic_did.SyntheticDiDEngine",
        "panel_quantile": "panel_quantile_regression.PanelQuantileRegression",
        "panel_threshold": "panel_threshold_regression.PanelThresholdRegression",
        "spatial": "spatial_regression.SpatialRegressionEngine",
        "panel_var": "panel_var.PanelVAR",
        "garch": "volatility_models.GARCHModel",
        "tvp_var": "time_varying_models.TVPVAR",
        "cox_ph": "survival_analysis.CoxPHModel",
        # v1.8.7 additions (P1-3 audit follow-up): triple-diff DID + PSM-DID
        "triple_diff_did": "triple_diff_did.TripleDiffDIDEngine",
        "psm_did": "psm_did.PSMDID",
    }

    def run_method_specific(
        self,
        method: str,
        df: pd.DataFrame,
        **kwargs,
    ) -> dict:
        """Run one of the 11 specialized orphan econometric engines.

        Lightweight dispatcher that wires previously-orphan modules
        (RDD, Local-Projections DID, IFE, Synthetic DiD, Panel Quantile,
        Panel Threshold, Spatial Regression, Panel VAR, GARCH, TVP-VAR,
        Cox PH) into the orchestrator's public API.

        Parameters
        ----------
        method : str
            One of: "rdd", "lp_did", "ife", "synthetic_did",
            "panel_quantile", "panel_threshold", "spatial", "panel_var",
            "garch", "tvp_var", "cox_ph", "triple_diff_did", "psm_did".
        df : pd.DataFrame
            Input panel / series.
        **kwargs
            Forwarded to the engine's fit/estimate method. Common keys:
            y_var, treat_var, time_var, unit_var, x_vars, cutoff,
            running_var, horizons, duration, event, model_type.

        Returns
        -------
        dict
            Standardized envelope:
            {
              "method": str,
              "status": "ok" | "skipped" | "error",
              "result": <engine-specific object>,
              "summary": markdown str with key coefficients,
              "skipped_reason": str | None,
            }

        Notes
        -----
        Idempotent: repeated calls with the same `(method, df, kwargs)`
        return the cached result without re-executing the heavy fit.
        """
        if not hasattr(self, "_method_specific_cache"):
            self._method_specific_cache: dict = {}

        if method not in self._METHOD_DISPATCH:
            return {
                "method": method,
                "status": "error",
                "result": None,
                "summary": (
                    f"Unknown method {method!r}. Available: "
                    f"{sorted(self._METHOD_DISPATCH.keys())}."
                ),
                "skipped_reason": "unknown_method",
            }

        try:
            # v2.2 (2026-07-13, PR-2.6): content-based fingerprint instead of
            # id(df).  ``id()`` is the in-memory object address which (a)
            # changes on every DataFrame.copy() and (b) may alias after GC
            # to a different DataFrame — both caused silent stale-result
            # bugs in robustness sweeps.
            #
            # Head-limit protects against huge panels; the first 200K rows
            # is enough to fingerprint any real research dataset.
            try:
                df_token = hashlib.sha256(
                    pd.util.hash_pandas_object(
                        df.head(200_000), index=False
                    ).values.tobytes()
                ).hexdigest()[:16]
            except Exception:
                # Fallback to id() if hashing fails (e.g. non-hashable columns)
                df_token = f"id-{id(df)}"
            # MD5 is used purely as a deterministic cache-key fingerprint
            # (NOT for security). Bandit B324 flags it; explicitly opt out.
            kw_token = hashlib.md5(  # nosec B324
                repr(sorted(kwargs.items())).encode(),
                usedforsecurity=False,
            ).hexdigest()
            cache_key = (method, df_token, kw_token)
        except Exception:
            cache_key = None

        if cache_key is not None and cache_key in self._method_specific_cache:
            return self._method_specific_cache[cache_key]

        module_path, _, class_name = self._METHOD_DISPATCH[method].partition(".")
        try:
            mod = __import__(
                f"scripts.research_framework.{module_path}",
                fromlist=[class_name],
            )
            engine_cls = getattr(mod, class_name)
        except ImportError as exc:
            _log.warning(
                f"[RobustnessRunner] {method}: engine import failed ({exc})"
            )
            out = {
                "method": method,
                "status": "skipped",
                "result": None,
                "summary": (
                    f"### {method}\n_skipped: engine import failed_ - {exc}"
                ),
                "skipped_reason": (
                    f"import_error: {module_path} ({type(exc).__name__})"
                ),
            }
            if cache_key is not None:
                self._method_specific_cache[cache_key] = out
            return out
        except Exception as exc:
            _log.warning(
                f"[RobustnessRunner] {method}: cannot resolve {class_name} ({exc})"
            )
            out = {
                "method": method,
                "status": "skipped",
                "result": None,
                "summary": (
                    f"### {method}\n_skipped: cannot resolve {class_name}_ ({exc})"
                ),
                "skipped_reason": f"attribute_error: {type(exc).__name__}",
            }
            if cache_key is not None:
                self._method_specific_cache[cache_key] = out
            return out

        result = None
        summary_text = ""
        try:
            if method == "rdd":
                engine = engine_cls(
                    df,
                    kwargs.get("y_var", self.y_var),
                    kwargs.get("running_var", self.time_var),
                    cutoff=kwargs.get("cutoff", 0.0),
                    treat_var=kwargs.get("treat_var", None),
                    covariate_vars=kwargs.get("x_vars", self.x_vars),
                )
                result = engine.fit()
                summary_text = (
                    f"### RDD (Sharp RD)\n"
                    f"- coef: `{result.coef:.4f}`, se: `{result.se:.4f}`, "
                    f"p: `{result.pval:.4f}`\n"
                    f"- 95% CI: [{result.ci_lower:.4f}, {result.ci_upper:.4f}]\n"
                    f"- bandwidth: `{result.bandwidth:.4f}`, "
                    f"N_left={result.n_left}, N_right={result.n_right}"
                )
            elif method == "lp_did":
                engine = engine_cls(
                    df,
                    outcome_var=kwargs.get("y_var", self.y_var),
                    treatment_var=kwargs.get("treat_var", self.treat_var),
                    time_var=kwargs.get("time_var", self.time_var),
                    unit_var=kwargs.get("unit_var", self.unit_var),
                    horizons=kwargs.get("horizons"),
                    controls=kwargs.get("x_vars", self.x_vars),
                )
                result = engine.fit()
                rs = result if isinstance(result, dict) else {0: result}
                lines = " | ".join(
                    f"h={h}: {r.coef:.4f}" for h, r in sorted(rs.items())
                )
                summary_text = (
                    f"### Local-Projections DID\n"
                    f"- horizons={list(rs.keys())}\n- coefs: {lines}"
                )
            elif method == "ife":
                n_units = df[kwargs.get("unit_var", self.unit_var)].nunique()
                n_periods = df[kwargs.get("time_var", self.time_var)].nunique()
                engine = engine_cls(n_units=n_units, n_periods=n_periods)
                x_cols = kwargs.get("x_vars", self.x_vars) or [self.treat_var]
                # IFE expects (n_units, n_periods, k) panel; first column is y.
                y_col = kwargs.get("y_var", self.y_var)
                panel3d = (
                    df.pivot_table(
                        index=kwargs.get("unit_var", self.unit_var),
                        columns=kwargs.get("time_var", self.time_var),
                        values=[y_col] + x_cols,
                    )
                    .fillna(0)
                    .to_numpy()
                    .reshape(n_units, n_periods, 1 + len(x_cols))
                )
                result = engine.fit(X=panel3d)
                summary_text = (
                    f"### Interactive Fixed Effects (Bai 2009)\n"
                    f"- result attrs: `{sorted(vars(result).keys())[:6]}`"
                )
            elif method == "synthetic_did":
                t_var = kwargs.get("treat_var", self.treat_var)
                treated_mask = df[t_var].astype(float) > 0
                pre = df.loc[~treated_mask].pivot_table(
                    index=kwargs.get("unit_var", self.unit_var),
                    columns=kwargs.get("time_var", self.time_var),
                    values=kwargs.get("y_var", self.y_var),
                )
                engine = engine_cls(
                    pre_outcome_matrix=pre.fillna(0),
                    post_outcome_matrix=pre.fillna(0),
                )
                result = engine.fit()
                summary_text = (
                    f"### Synthetic DiD (Arkhangelsky et al. 2021)\n"
                    f"- ATT: `{result.att:.4f}`, se: `{result.se:.4f}`, "
                    f"estimator: `{result.estimator}`"
                )
            elif method == "panel_quantile":
                engine = engine_cls()
                result = engine.fit(
                    data=df,
                    y=kwargs.get("y_var", self.y_var),
                    X=kwargs.get("x_vars", self.x_vars),
                    quantiles=kwargs.get("quantiles", [0.25, 0.5, 0.75]),
                    unit_var=kwargs.get("unit_var", self.unit_var),
                    time_var=kwargs.get("time_var", self.time_var),
                )
                n_res = len(result) if hasattr(result, "__len__") else 1
                summary_text = (
                    f"### Panel Quantile Regression\n"
                    f"- {n_res} quantile level(s) estimated"
                )
            elif method == "panel_threshold":
                engine = engine_cls()
                result = engine.estimate(
                    df=df,
                    y_var=kwargs.get("y_var", self.y_var),
                    x_vars=kwargs.get("x_vars", self.x_vars),
                    threshold_var=kwargs.get(
                        "threshold_var", self.time_var
                    ),
                    entity_var=kwargs.get("unit_var", self.unit_var),
                    time_var=kwargs.get("time_var", self.time_var),
                )
                summary_text = (
                    f"### Panel Threshold (Hansen 2000)\n"
                    f"- estimated threshold: `{getattr(result, 'threshold', None)}`"
                )
            elif method == "spatial":
                engine = engine_cls(
                    df=df,
                    y_var=kwargs.get("y_var", self.y_var),
                    x_vars=kwargs.get("x_vars", self.x_vars),
                )
                result = engine.fit(model_type=kwargs.get("model_type", "sar"))
                summary_text = (
                    f"### Spatial Regression\n"
                    f"- estimator: `{result.estimator}`"
                )
            elif method == "panel_var":
                y_vars = kwargs.get("y_vars")
                if y_vars is None:
                    base_y = kwargs.get("y_var", self.y_var)
                    extra_x = (
                        kwargs.get("x_vars", self.x_vars)[:1]
                        or [self.treat_var]
                    )
                    y_vars = [base_y, *extra_x]
                engine = engine_cls(max_lags=kwargs.get("max_lags", 2))
                result = engine.fit(
                    data=df,
                    y_vars=list(y_vars),
                    unit_var=kwargs.get("unit_var", self.unit_var),
                    time_var=kwargs.get("time_var", self.time_var),
                )
                summary_text = (
                    f"### Panel VAR (Abrigo & Love 2016)\n"
                    f"- lag order: `{result.lag_order}`, y_vars: `{result.y_vars}`"
                )
            elif method == "garch":
                returns = kwargs.get(
                    "returns",
                    df[kwargs.get("y_var", self.y_var)].astype(float),
                )
                engine = engine_cls(
                    model_type=kwargs.get("model_type", "GARCH"),
                    p=kwargs.get("p", 1),
                    q=kwargs.get("q", 1),
                )
                result = engine.fit(returns=returns)
                summary_text = (
                    f"### GARCH ({result.model_type})\n"
                    f"- params: `{result.params}`, AIC: `{result.aic}`"
                )
            elif method == "tvp_var":
                y_cols = kwargs.get("y_vars")
                if y_cols is None:
                    y_cols = [kwargs.get("y_var", self.y_var)] + list(
                        kwargs.get("x_vars", self.x_vars)[:1]
                    )
                Y = df[list(y_cols)].astype(float).values
                engine = engine_cls(p=kwargs.get("p", 2), sv=kwargs.get("sv", True))
                result = engine.fit(
                    Y=Y,
                    n_iter=kwargs.get("n_iter", 1000),
                    burn=kwargs.get("burn", 200),
                )
                summary_text = (
                    f"### TVP-VAR (Nakajima 2010)\n"
                    f"- periods: `{result.n_periods}`, "
                    f"iter: `{result.n_iterations}`"
                )
            elif method == "cox_ph":
                engine = engine_cls()
                result = engine.fit(
                    df=df,
                    duration=kwargs.get("duration", "duration"),
                    event=kwargs.get("event", "event"),
                    X=kwargs.get("X", kwargs.get("x_vars", self.x_vars)),
                )
                coef_dict = getattr(result, "coef_dict", {})
                lines = ", ".join(
                    f"`{k}`={v:.4f}"
                    for k, v in list(coef_dict.items())[:5]
                )
                summary_text = (
                    f"### Cox Proportional Hazards\n"
                    f"- coefs (first 5): {lines}"
                )
            elif method == "triple_diff_did":
                # TripleDiffDIDEngine.__init__(df, y, treat, time, unit, group3)
                # and .fit(x_vars, cluster_var) returns a DDDResult dataclass.
                # We resolve column names from kwargs > runner defaults > df
                # heuristics, so callers can omit them when df uses standard
                # short names (y/treat/post/unit/...).
                def _pick(df_, explicit, candidates):
                    if explicit and explicit in df_.columns:
                        return explicit
                    for c in candidates:
                        if c in df_.columns:
                            return c
                    return explicit  # may not exist → engine error path

                y_v = _pick(df, kwargs.get("y_var", self.y_var), ["y", "outcome"])
                t_v = _pick(df, kwargs.get("treat_var", self.treat_var),
                            ["treat", "treatment", "did", "D"])
                tm_v = _pick(df, kwargs.get("time_var", self.time_var),
                             ["time", "year", "post", "period"])
                u_v = _pick(df, kwargs.get("unit_var", self.unit_var),
                            ["unit", "firm_id", "id", "ticker"])
                g3_var = kwargs.get("group3_var")
                if not g3_var or g3_var not in df.columns:
                    for cand in ("group3", "industry", "region", "sector",
                                 "province"):
                        if cand in df.columns:
                            g3_var = cand
                            break
                if not g3_var:
                    # Synthetic binary split by unit (deterministic per df).
                    g3_var = f"_dispatch_g3_{id(df)}"
                    df = df.copy()
                    df[g3_var] = (
                        pd.Series(df[u_v].astype(str).values).map(
                            lambda s: int(hash(s) % 2)
                        ).values
                    )
                engine = engine_cls(
                    df=df,
                    y_var=y_v,
                    treat_var=t_v,
                    time_var=tm_v,
                    unit_var=u_v,
                    group3_var=g3_var,
                )
                result = engine.fit(
                    x_vars=kwargs.get("x_vars", self.x_vars),
                    cluster_var=kwargs.get("cluster_var"),
                )
                sig_marker = getattr(result, "sig", "")
                summary_text = (
                    f"### Triple DiD (DDD)\n"
                    f"- coef: `{result.coef:.4f}{sig_marker}`, "
                    f"se: `{result.se:.4f}`, "
                    f"p: `{result.pval:.4f}`\n"
                    f"- group3_var: `{g3_var}`, "
                    f"N: {result.n_obs}, groups: {result.n_groups}\n"
                    f"- 95% CI: [{result.ci_lower:.4f}, {result.ci_upper:.4f}]"
                )
            elif method == "psm_did":
                # PSMDID signature: __init__(outcome, treatment, time, unit, ...);
                # .fit(df, covariates, pre_period=None, post_period=None) returns
                # PSMDIDResult dataclass with did_coefficient / did_se /
                # did_pvalue / first_stage_auc / n_obs_after_match / covariate_balance.
                def _pick(df_, explicit, candidates):
                    if explicit and explicit in df_.columns:
                        return explicit
                    for c in candidates:
                        if c in df_.columns:
                            return c
                    return explicit

                y_v = _pick(df, kwargs.get("y_var", self.y_var), ["y", "outcome"])
                t_v = _pick(df, kwargs.get("treat_var", self.treat_var),
                            ["treat", "treatment", "did", "D"])
                tm_v = _pick(df, kwargs.get("time_var", self.time_var),
                             ["time", "year", "post", "period"])
                u_v = _pick(df, kwargs.get("unit_var", self.unit_var),
                            ["unit", "firm_id", "id", "ticker"])
                engine = engine_cls(
                    outcome=y_v,
                    treatment=t_v,
                    time=tm_v,
                    unit=u_v,
                    method=kwargs.get("psm_method", "nearest"),
                    caliper=kwargs.get("caliper"),
                    n_neighbors=kwargs.get("n_neighbors", 1),
                    replace=kwargs.get("replace", False),
                )
                covs = kwargs.get("x_vars", self.x_vars) or []
                if not covs:
                    reserved = {y_v, t_v, tm_v, u_v}
                    numeric_cols = [
                        c for c in df.columns
                        if c not in reserved
                        and pd.api.types.is_numeric_dtype(df[c])
                    ]
                    covs = numeric_cols[:1]
                if not covs:
                    raise ValueError(
                        "psm_did requires at least one covariate column "
                        "in df or in x_vars"
                    )
                result = engine.fit(
                    df=df,
                    covariates=list(covs),
                    pre_period=kwargs.get("pre_period"),
                    post_period=kwargs.get("post_period"),
                )
                balance_df = getattr(result, "covariate_balance", None)
                n_balanced = (
                    int(balance_df["abs_bias_lt_10pct"].sum())
                    if balance_df is not None and not balance_df.empty
                    else 0
                )
                n_balance_total = (
                    int(len(balance_df))
                    if balance_df is not None and not balance_df.empty
                    else 0
                )
                summary_text = (
                    f"### PSM-DID (Abadie 2005)\n"
                    f"- ATT: `{result.did_coefficient:.4f}`, "
                    f"se: `{result.did_se:.4f}`, "
                    f"t: `{result.did_tstat:.4f}`, "
                    f"p: `{result.did_pvalue:.4f}`\n"
                    f"- method: `{result.method}`, "
                    f"AUC: `{result.first_stage_auc:.4f}`\n"
                    f"- N after match: {result.n_obs_after_match}, "
                    f"balance OK: {n_balanced}/{n_balance_total}"
                )
        except Exception as exc:  # noqa: BLE001
            _log.warning(
                f"[RobustnessRunner] {method} raised: "
                f"{type(exc).__name__}: {exc}"
            )
            out = {
                "method": method,
                "status": "error",
                "result": None,
                "summary": (
                    f"### {method}\n_error: {type(exc).__name__}: {exc}_"
                ),
                "skipped_reason": (
                    f"runtime_error: {type(exc).__name__}"
                ),
            }
            if cache_key is not None:
                self._method_specific_cache[cache_key] = out
            return out

        out = {
            "method": method,
            "status": "ok",
            "result": result,
            "summary": summary_text or f"### {method}\n_fit successful_",
            "skipped_reason": None,
        }
        if cache_key is not None:
            self._method_specific_cache[cache_key] = out
        return out

    @classmethod
    def list_methods(cls) -> list[str]:
        """Return the inventory of orphan-engine method names."""
        return list(cls._METHOD_DISPATCH.keys())

    def _build_did_series(self, df_sub: pd.DataFrame) -> pd.Series:
        """Build the DID treatment regressor column aligned with df_sub.index.

        When ``treat_var`` is a time-invariant unit group dummy (``Treat_i``) and
        ``time_var`` is binary ``{0, 1}`` (``Post_t``), forms ``Treat_i * Post_t``.
        When ``treat_var`` is already a time-varying DID indicator (``D_{it}``) or
        ``time_var`` is a multi-period calendar column (e.g. ``year``), uses
        ``df_sub[self.treat_var]`` directly so calendar years do not rescale ``D_{it}``.
        """
        d_ser = pd.to_numeric(df_sub[self.treat_var], errors="coerce").astype(float)
        t_ser = pd.to_numeric(df_sub[self.time_var], errors="coerce").astype(float)
        is_binary_time = set(t_ser.dropna().unique()).issubset({0.0, 1.0})
        if not is_binary_time:
            return d_ser.rename("__did_target__")

        # Determine on self.df whether treat_var is a time-invariant group indicator
        if self.unit_var and self.unit_var in self.df.columns and self.df[self.unit_var].nunique() >= 2:
            varies_within_unit = bool(
                self.df.groupby(self.unit_var, observed=True)[self.treat_var].nunique().max() > 1
            )
            is_group_dummy = not varies_within_unit
        else:
            base_d = pd.to_numeric(self.df[self.treat_var], errors="coerce")
            base_t = pd.to_numeric(self.df[self.time_var], errors="coerce")
            is_group_dummy = bool(((base_d > 0) & (base_t == 0)).any())

        if is_group_dummy:
            return (d_ser * t_ser).rename("__did_target__")
        return d_ser.rename("__did_target__")

    def _fit_ols_did(
        self,
        df_sub: pd.DataFrame,
        *,
        y_var: str | None = None,
        x_vars: list[str] | None = None,
    ) -> tuple[float, float, float]:
        """Run OLS/TWFE DID regression resolving treatment coefficient by exact column name."""
        try:
            import statsmodels.api as sm

            y_col = y_var or self.y_var
            covs = [c for c in (self.x_vars if x_vars is None else x_vars) if c in df_sub.columns]
            did_col = self._build_did_series(df_sub)
            y_ser = pd.to_numeric(df_sub[y_col], errors="coerce").astype(float)
            x_raw = pd.concat(
                [df_sub[covs].apply(pd.to_numeric, errors="coerce"), did_col],
                axis=1,
            ).fillna(0.0)
            valid = y_ser.notna()
            if int(valid.sum()) <= x_raw.shape[1] + 1:
                return (np.nan, np.nan, 1.0)

            y_v = y_ser.loc[valid].to_numpy(dtype=float)
            x_df_v = x_raw.loc[valid].copy()

            # Absorb unit & time FEs on genuine multi-period panels when DID varies within FE
            u_col = self.unit_var if (self.unit_var and self.unit_var in df_sub.columns) else None
            t_col = None
            if self.time_var and self.time_var in df_sub.columns:
                if self.time_var == "post" and "year" in df_sub.columns and df_sub.loc[valid, "year"].nunique() >= 2:
                    t_col = "year"
                elif df_sub.loc[valid, self.time_var].nunique() >= 2:
                    t_col = self.time_var

            fe_dof = 0
            if (
                u_col is not None
                and t_col is not None
                and u_col != t_col
                and df_sub.loc[valid, u_col].nunique() >= 2
                and len(y_v) > df_sub.loc[valid, u_col].nunique() + df_sub.loc[valid, t_col].nunique() + x_df_v.shape[1]
            ):
                from scripts.research_framework.gold_tables import _absorb_twoway

                u_grp = df_sub.loc[valid, u_col]
                t_grp = df_sub.loc[valid, t_col]
                work_df = pd.concat([pd.Series(y_v, index=x_df_v.index, name="__y__"), x_df_v], axis=1)
                dm_df = _absorb_twoway(work_df, list(work_df.columns), u_grp, t_grp)
                if float(dm_df["__did_target__"].std(ddof=0)) > 1e-10:
                    y_v = dm_df["__y__"].to_numpy(dtype=float)
                    x_df_v = dm_df.drop(columns=["__y__"])
                    fe_dof = int(u_grp.nunique()) + int(t_grp.nunique()) - 1
            elif t_col is not None and t_col not in x_df_v.columns and t_col != self.treat_var:
                t_num = pd.to_numeric(df_sub.loc[valid, t_col], errors="coerce").fillna(0.0)
                if float(t_num.std()) > 1e-10:
                    x_df_v.insert(0, "__time_ctrl__", t_num)

            X_df = sm.add_constant(x_df_v, prepend=True, has_constant="add")
            model = sm.OLS(y_v, X_df).fit(cov_type="HC1")
            if "__did_target__" in model.params.index:
                coef = float(model.params["__did_target__"])
                se = float(model.bse["__did_target__"])
                if fe_dof > 0:
                    n_obs = len(y_v)
                    k_x = X_df.shape[1]
                    adj = np.sqrt(max(n_obs - k_x, 1) / max(n_obs - k_x - fe_dof + 1, 1))
                    se *= float(adj)
                    from scipy import stats as _sp_stats

                    t_stat = coef / se if se > 0 else 0.0
                    pval = float(2.0 * (1.0 - _sp_stats.t.cdf(abs(t_stat), df=max(n_obs - k_x - fe_dof + 1, 1))))
                else:
                    pval = float(model.pvalues["__did_target__"])
                return (coef, se, pval)
        except Exception as exc:
            _log.warning(f"[RobustnessRunner] DID regression failed: {exc}")
        return (np.nan, np.nan, 1.0)

    def _get_result(self, df_sub: pd.DataFrame) -> tuple[float, float, float]:
        """在子样本上运行 DID 回归。"""
        return self._fit_ols_did(df_sub)

    # ── Test implementations ──────────────────────────────────────────

    def _test_parallel_trends(self, config: dict) -> RobustnessTest:
        """平行趋势检验（事件研究）。"""
        from scripts.research_framework.modern_did import ModernDiDEngine

        engine = ModernDiDEngine(
            self.df, self.y_var, self.treat_var, self.time_var,
            self.unit_var, self.x_vars,
        )
        result = engine.did_2x2()
        pt = engine.parallel_trends_test()
        is_consistent = (result.coef * self.baseline_result.get("coef", 0) > 0)
        is_significant = (result.pval < 0.05)

        return RobustnessTest(
            test_name="Parallel Trends",
            test_type="Event Study",
            did_coef=result.coef,
            did_se=result.se,
            did_pval=result.pval,
            is_consistent=is_consistent,
            is_significant=is_significant,
            note=f"pre-trend p={pt.get('pval', 1):.3f}",
            details=pt,
        )

    def _test_placebo(self, config: dict) -> RobustnessTest:
        """Permutation-based placebo test (unit-level randomized treatment assignment).

        Permutes treatment assignment across units (preserving panel time structure)
        and compares the observed DID coefficient against the randomization distribution.
        """
        n_permutations = int(config.get("n_permutations", 500))
        seed = int(config.get("seed", 42))
        rng = np.random.default_rng(seed)
        df_p = self.df.copy()

        obs_coef, _, _ = self._get_result(df_p)

        placebo_coefs = np.full(n_permutations, np.nan, dtype=float)
        placebo_pvals = np.full(n_permutations, np.nan, dtype=float)

        has_units = bool(
            self.unit_var and self.unit_var in df_p.columns and df_p[self.unit_var].nunique() >= 2
        )
        t_ser_raw = pd.to_numeric(df_p[self.time_var], errors="coerce") if self.time_var in df_p.columns else pd.Series(dtype=float)
        is_binary_time = not t_ser_raw.empty and set(t_ser_raw.dropna().unique()).issubset({0.0, 1.0})

        # Precompute unit-level permutation structure for speed and exactness
        u_codes = None
        unit_vals_to_permute = None
        cal_vals = None
        post_for_perm = None
        perm_mode = "row"

        if has_units:
            u_codes, uniques = pd.factorize(df_p[self.unit_var], sort=False)
            n_units = len(uniques)
            d_num = pd.to_numeric(df_p[self.treat_var], errors="coerce").fillna(0.0)
            varies_within_unit = bool(
                df_p.groupby(self.unit_var, observed=True)[self.treat_var].nunique().max() > 1
            )
            cal_col = None
            if not is_binary_time and self.time_var in df_p.columns and df_p[self.time_var].nunique() >= 2:
                cal_col = self.time_var
            else:
                for cand in ("year", "period", "time", "date"):
                    if cand in df_p.columns and df_p[cand].nunique() >= 2:
                        cal_col = cand
                        break

            if not varies_within_unit:
                # treat_var is a unit-level group indicator (Treat_i)
                unit_df = pd.DataFrame({"u": u_codes, "d": d_num.to_numpy(dtype=float)})
                unit_vals_to_permute = unit_df.groupby("u", sort=True)["d"].max().to_numpy(dtype=float)
                if "post" in df_p.columns and not is_binary_time:
                    post_for_perm = pd.to_numeric(df_p["post"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
                    perm_mode = "unit_times_post"
                else:
                    perm_mode = "unit_direct"
            elif cal_col is not None:
                # Permute first-treatment time g_i (inf for never-treated) across units
                cal_vals = pd.to_numeric(df_p[cal_col], errors="coerce").to_numpy(dtype=float)
                unit_g = np.full(n_units, np.inf, dtype=float)
                treated_mask = d_num.to_numpy(dtype=float) > 0
                if np.any(treated_mask):
                    tr_df = pd.DataFrame({"u": u_codes[treated_mask], "t": cal_vals[treated_mask]})
                    g_min = tr_df.groupby("u")["t"].min()
                    unit_g[g_min.index.to_numpy(dtype=int)] = g_min.to_numpy(dtype=float)
                unit_vals_to_permute = unit_g
                perm_mode = "unit_cohort"
            else:
                # Binary time without separate calendar column: permute unit ever-treated * post
                unit_df = pd.DataFrame({"u": u_codes, "d": (d_num.to_numpy(dtype=float) > 0).astype(float)})
                unit_vals_to_permute = unit_df.groupby("u", sort=True)["d"].max().to_numpy(dtype=float)
                if "post" in df_p.columns and df_p["post"].nunique() >= 2:
                    p_raw = pd.to_numeric(df_p["post"], errors="coerce").fillna(0.0).to_numpy(dtype=float)
                    # Guard against post==did (0 on all controls): if post equals treat_var, infer period from row order within unit
                    if np.array_equal(p_raw, (d_num.to_numpy(dtype=float) > 0).astype(float)):
                        within_idx = df_p.groupby(self.unit_var, sort=False).cumcount().to_numpy(dtype=float)
                        med_idx = float(np.median(within_idx))
                        post_for_perm = (within_idx >= max(med_idx, 1.0)).astype(float)
                    else:
                        post_for_perm = p_raw
                    perm_mode = "unit_times_post"
                else:
                    perm_mode = "row"

        raw_treat_arr = pd.to_numeric(df_p[self.treat_var], errors="coerce").fillna(0.0).to_numpy(dtype=float)
        df_b = df_p.copy()
        for i in range(n_permutations):
            if perm_mode == "unit_direct" and unit_vals_to_permute is not None and u_codes is not None:
                perm_u = rng.permutation(unit_vals_to_permute)
                df_b[self.treat_var] = perm_u[u_codes]
            elif perm_mode == "unit_times_post" and unit_vals_to_permute is not None and u_codes is not None and post_for_perm is not None:
                perm_u = rng.permutation(unit_vals_to_permute)
                df_b[self.treat_var] = perm_u[u_codes] * post_for_perm
            elif perm_mode == "unit_cohort" and unit_vals_to_permute is not None and u_codes is not None and cal_vals is not None:
                perm_g = rng.permutation(unit_vals_to_permute)
                df_b[self.treat_var] = (cal_vals >= perm_g[u_codes]).astype(float)
            else:
                df_b[self.treat_var] = rng.permutation(raw_treat_arr)

            try:
                coef, _, pval = self._get_result(df_b)
                if np.isfinite(coef):
                    placebo_coefs[i] = coef
                    placebo_pvals[i] = float(pval) if np.isfinite(pval) else 1.0
            except Exception:
                placebo_coefs[i] = np.nan
                placebo_pvals[i] = np.nan

        valid = np.isfinite(placebo_coefs)
        if int(valid.sum()) < 10 or not np.isfinite(obs_coef):
            return RobustnessTest(
                test_name="Placebo (Randomized)",
                test_type="Placebo",
                did_coef=np.nan,
                did_se=np.nan,
                did_pval=1.0,
                is_consistent=False,
                is_significant=False,
                note=f"Only {int(valid.sum())} valid permutations (need ≥10)",
                details={"n_permutations": n_permutations, "valid": int(valid.sum())},
            )

        valid_coefs = placebo_coefs[valid]
        valid_pvals = placebo_pvals[valid]
        p_value = float((1 + np.sum(np.abs(valid_coefs) >= abs(obs_coef))) / (len(valid_coefs) + 1))

        return RobustnessTest(
            test_name="Placebo (Randomized)",
            test_type="Placebo",
            did_coef=float(obs_coef),
            did_se=float(np.std(valid_coefs, ddof=1)),
            did_pval=p_value,
            is_consistent=True,
            is_significant=bool(p_value < 0.05),
            note=f"p={p_value:.3f} across {len(valid_coefs)} unit-level permutations (|obs|={abs(obs_coef):.3f})",
            details={
                "n_permutations": n_permutations,
                "valid_permutations": int(len(valid_coefs)),
                "placebo_mean": float(np.mean(valid_coefs)),
                "placebo_std": float(np.std(valid_coefs)),
                "placebo_5pct": float(np.percentile(valid_coefs, 5)),
                "placebo_95pct": float(np.percentile(valid_coefs, 95)),
                "placebo_coefs": valid_coefs.tolist(),
                "placebo_pvals": valid_pvals.tolist(),
                "interpretation": "Significant if p_value < 0.05",
            },
        )

    def _test_psm(self, config: dict) -> RobustnessTest:
        """倾向得分匹配（PSM）。"""
        try:
            from scripts.research_framework.regression_engine import RegressionEngine

            engine = RegressionEngine(self.df, None, self.unit_var, self.time_var)
            result = engine.psm_did(
                y_var=self.y_var,
                treat_var=self.treat_var,
                time_var=self.time_var,
                match_vars=self.x_vars[:3],
            )
            did_coef = result.get("did_coef", 0)
            did_se = result.get("did_se", 0)
            did_pval = result.get("did_pval", 1)
            note = result.get("psm_note", "")
        except Exception:
            did_coef, did_se, did_pval = (np.nan, np.nan, 1.0)
            note = "PSM failed"

        is_consistent = (did_coef * self.baseline_result.get("coef", 0) > 0)
        is_significant = (did_pval < 0.05)

        return RobustnessTest(
            test_name="PSM-DID",
            test_type="Matching",
            did_coef=did_coef,
            did_se=did_se,
            did_pval=did_pval,
            is_consistent=is_consistent,
            is_significant=is_significant,
            note=note,
        )

    def _test_replace_outliers(self, config: dict) -> RobustnessTest:
        """替换极端值（缩尾处理）。"""
        df_o = self.df.copy()
        pct = config.get("pct", 1)
        for col in [self.y_var] + self.x_vars:
            if col in df_o.columns:
                low = df_o[col].quantile(pct / 100)
                high = df_o[col].quantile(1 - pct / 100)
                df_o[col] = df_o[col].clip(low, high)

        coef, se, pval = self._get_result(df_o)
        is_consistent = (coef * self.baseline_result.get("coef", 0) > 0)
        is_significant = (pval < 0.05)

        return RobustnessTest(
            test_name=f"Winsorize ({pct}%)",
            test_type="Outlier Removal",
            did_coef=coef,
            did_se=se,
            did_pval=pval,
            is_consistent=is_consistent,
            is_significant=is_significant,
            note=f"winsorized at {pct}%/{100-pct}%",
        )

    def _test_replace_depvar(self, config: dict) -> RobustnessTest:
        """更换因变量。"""
        alt_y = config.get("alt_y_var", None)
        if not alt_y or alt_y not in self.df.columns:
            return RobustnessTest(
                test_name="Alternative Dep. Var.",
                test_type="Variable Replacement",
                did_coef=np.nan, did_se=np.nan, did_pval=1.0,
                note="alt_y_var not specified or not found",
            )

        df_a = self.df.copy()
        coef, se, pval = self._get_result_with_y(df_a, alt_y)
        is_consistent = (coef * self.baseline_result.get("coef", 0) > 0)
        is_significant = (pval < 0.05)

        return RobustnessTest(
            test_name=f"Alt. Dep. Var.: {alt_y}",
            test_type="Variable Replacement",
            did_coef=coef, did_se=se, did_pval=pval,
            is_consistent=is_consistent, is_significant=is_significant,
            note=f"replaced {self.y_var} with {alt_y}",
        )

    def _get_result_with_y(self, df: pd.DataFrame, y_var: str) -> tuple[float, float, float]:
        return self._fit_ols_did(df, y_var=y_var)

    @staticmethod
    def _extract_iv_param(iv_result: Any, target_name: str) -> tuple[float, float, float]:
        """Extract (coef, se, pval) for target_name (or linearmodels 'endog') from IVPanel result."""
        if iv_result is None or not hasattr(iv_result, "params"):
            return (np.nan, np.nan, 1.0)
        params = iv_result.params
        pvals = getattr(iv_result, "pvalues", None)
        ses = getattr(iv_result, "std_errors", getattr(iv_result, "bse", None))
        key = None
        for cand in (target_name, "endog"):
            if cand in params.index:
                key = cand
                break
        if key is None:
            for idx_name in params.index:
                s_name = str(idx_name)
                if target_name in s_name or s_name.startswith("endog"):
                    key = idx_name
                    break
        if key is None:
            return (np.nan, np.nan, 1.0)
        coef = float(params[key])
        se = float(ses[key]) if ses is not None and key in ses.index else np.nan
        pval = float(pvals[key]) if pvals is not None and key in pvals.index else 1.0
        return (coef, se, pval)

    def _resolve_iv_cols(self, df_sub: pd.DataFrame, config: dict) -> list[str]:
        """Find valid excluded instrument columns in df_sub."""
        explicit = config.get("iv_vars")
        if isinstance(explicit, str):
            explicit = [explicit]
        if explicit:
            return [c for c in explicit if c in df_sub.columns]
        if config.get("iv_var") and config["iv_var"] in df_sub.columns:
            return [config["iv_var"]]
        reserved = {self.y_var, self.treat_var, self.time_var, self.unit_var, *self.x_vars}
        iv_candidates = ["iv", "instrument", "z", "excluded_iv", "instrument_var"]
        for c in iv_candidates:
            if c in df_sub.columns and c not in reserved:
                return [c]
        return []

    def _test_iv(self, config: dict) -> RobustnessTest:
        """工具变量检验：委托 IVPanel 执行 2SLS。

        Skips cleanly with informative status if no valid instrument column exists.
        """
        iv_cols = self._resolve_iv_cols(self.df, config)
        if not iv_cols:
            return RobustnessTest(
                test_name="IV Robustness",
                test_type="Instrumental Variable",
                did_coef=np.nan, did_se=np.nan, did_pval=1.0,
                is_consistent=False, is_significant=False,
                note="Skipped: no instrument column found (looked for: iv, instrument, z, excluded_iv)",
                details={"status": "skipped", "reason": "no_valid_instrument"},
            )
        try:
            from scripts.research_framework.iv_panel import IVPanel

            w_vars = [c for c in self.x_vars if c in self.df.columns and c not in iv_cols and c != self.treat_var]
            iv_engine = IVPanel(
                df=self.df,
                y_var=self.y_var,
                x_vars=[self.treat_var],
                iv_vars=iv_cols,
                unit_var=self.unit_var,
                time_var=self.time_var,
                w_vars=w_vars,
            )
            cl = self.unit_var if (self.unit_var and self.unit_var in self.df.columns) else None
            iv_result = iv_engine.fit(method="iv", cluster_var=cl)
            coef, se, pval = self._extract_iv_param(iv_result, self.treat_var)
            if not np.isfinite(coef):
                from scripts.research_framework.causal_router import CausalMethodRouter

                contract = CausalMethodRouter().route(
                    self.df,
                    method="iv",
                    y_var=self.y_var,
                    endog_var=self.treat_var,
                    iv_vars=iv_cols,
                    exog_vars=w_vars,
                    use_iv_panel=False,
                )
                coef, se, pval = contract.estimate, contract.se, contract.pval
            if not np.isfinite(coef):
                raise ValueError("IV estimation returned non-finite coefficient")
            return RobustnessTest(
                test_name="IV Robustness (2SLS)",
                test_type="Instrumental Variable",
                did_coef=coef, did_se=se, did_pval=pval,
                is_consistent=bool(coef * self.baseline_result.get("coef", 0) > 0),
                is_significant=bool(pval < 0.05),
                note=f"iv_cols={iv_cols}",
                details={"status": "ok", "iv_vars": iv_cols},
            )
        except Exception as exc:
            return RobustnessTest(
                test_name="IV Robustness",
                test_type="Instrumental Variable",
                did_coef=np.nan, did_se=np.nan, did_pval=1.0,
                is_consistent=False, is_significant=False,
                note=f"IVPanel failed: {type(exc).__name__}: {exc}",
                details={"status": "error", "error": str(exc)},
            )

    def _test_wild_bootstrap(self, config: dict) -> RobustnessTest:
        """Wild Cluster Bootstrap：委托 ModernDiDEngine.wild_bootstrap()。"""
        B = int(config.get("B", 999))
        seed = int(config.get("seed", 42))
        bootstrap_type = config.get("bootstrap_type", "rademacher")
        cluster_var = config.get("cluster_var", self.unit_var)
        try:
            from scripts.research_framework.modern_did import ModernDiDEngine

            df_wb = self.df.copy()
            # Ensure target DID variable is materialized when treat_var is a group indicator
            df_wb["__wb_did__"] = self._build_did_series(df_wb)
            t_col = "year" if ("year" in df_wb.columns and df_wb["year"].nunique() > 2) else self.time_var
            engine = ModernDiDEngine(
                df=df_wb,
                y_var=self.y_var,
                treat_var="__wb_did__",
                time_var=t_col,
                unit_var=self.unit_var,
                x_vars=self.x_vars,
                cluster_var=cluster_var,
            )
            boot = engine.wild_bootstrap(
                cluster_var=cluster_var, B=B, bootstrap_type=bootstrap_type, seed=seed
            )
            coef = float(boot.get("coef", np.nan))
            se = float(boot.get("se_cluster", boot.get("se", np.nan)))
            pval = float(boot.get("pval", 1.0))
            if not np.isfinite(coef):
                base = engine.did_2x2(cluster_var=cluster_var)
                coef, se, pval = float(base.coef), float(base.se), float(base.pval)
            if not np.isfinite(coef):
                raise ValueError(f"Wild bootstrap returned non-finite coefficient: {boot}")
            return RobustnessTest(
                test_name=f"Wild Bootstrap (B={B})",
                test_type="Wild Cluster Bootstrap",
                did_coef=coef, did_se=se, did_pval=pval,
                is_consistent=bool(coef * self.baseline_result.get("coef", 0) > 0),
                is_significant=bool(pval < 0.05),
                note=f"bootstrap_type={bootstrap_type}, cluster={cluster_var}",
                details=boot if isinstance(boot, dict) else {},
            )
        except Exception as exc:
            return RobustnessTest(
                test_name="Wild Bootstrap",
                test_type="Wild Cluster Bootstrap",
                did_coef=np.nan, did_se=np.nan, did_pval=1.0,
                is_consistent=False, is_significant=False,
                note=f"ModernDiDEngine.wild_bootstrap failed: {type(exc).__name__}: {exc}",
            )

    def _test_sub_sample(
        self,
        config: dict | None = None,
        year_range: list | None = None,
        industry: str | None = None,
        n_firms: int | None = None,
    ) -> RobustnessTest:
        """子样本检验（按年份/行业/企业数限制）。

        Parameters
        ----------
        config : dict | None
            配置字典（从 dispatch 传入时使用），格式为
            {"year_range": [...], "industry": "...", "n_firms": int}
        year_range : list | None
            年份范围，如 [2016, 2022]。
        industry : str | None
            行业限制。
        n_firms : int | None
            企业数限制。
        """
        # 从 config dict 中提取参数（dispatch 路径）
        if isinstance(config, dict):
            year_range = year_range if year_range is not None else config.get("year_range")
            industry = industry if industry is not None else config.get("industry")
            n_firms = n_firms if n_firms is not None else config.get("n_firms")
        df_s = self.df.copy()

        # Bug fix: time_var 是 post（二进制 0/1），不能用它过滤年份
        # 自动检测年份列：优先使用 'year'，其次尝试从 DatetimeIndex 提取
        year_col = "year"
        if year_col not in df_s.columns:
            # 尝试常见年份列名
            for col in ["date", "year_num", "ann_year"]:
                if col in df_s.columns:
                    year_col = col
                    break
            else:
                # 尝试从 DatetimeIndex 提取年份
                if isinstance(df_s.index, pd.DatetimeIndex):
                    df_s = df_s.reset_index()
                    if "date" in df_s.columns:
                        df_s["_year"] = pd.to_datetime(df_s["date"]).dt.year
                        year_col = "_year"
                    else:
                        year_col = None

        if year_range and year_col and year_col in df_s.columns:
            try:
                df_s = df_s[
                    (df_s[year_col] >= year_range[0]) &
                    (df_s[year_col] <= year_range[1])
                ]
            except Exception:  # noqa: S110  # intentional: optional robustness check must not block pipeline
                pass  # 无法过滤年份，继续用全量数据
        if industry and "industry" in df_s.columns:
            df_s = df_s[df_s["industry"] == industry]

        coef, se, pval = self._get_result(df_s)
        is_consistent = (coef * self.baseline_result.get("coef", 0) > 0)
        is_significant = (pval < 0.05)

        note_parts = []
        if year_range:
            note_parts.append(f"{year_range[0]}-{year_range[1]}")
        if industry:
            note_parts.append(industry)
        if n_firms:
            note_parts.append(f"N={n_firms}")
        note = ", ".join(note_parts) if note_parts else f"N={len(df_s)}"

        return RobustnessTest(
            test_name="Sub-sample",
            test_type="Sample Restriction",
            did_coef=coef, did_se=se, did_pval=pval,
            is_consistent=is_consistent, is_significant=is_significant,
            note=note,
        )

    def _test_remove_extreme(self, config: dict) -> RobustnessTest:
        """剔除极端观测。"""
        n_remove = config.get("n_remove", 5)
        df_e = self.df.copy()
        for col in [self.y_var]:
            if col in df_e.columns:
                df_e = df_e.nlargest(len(df_e) - n_remove, col)

        coef, se, pval = self._get_result(df_e)
        is_consistent = (coef * self.baseline_result.get("coef", 0) > 0)
        is_significant = (pval < 0.05)

        return RobustnessTest(
            test_name="Remove Extreme",
            test_type="Sample Restriction",
            did_coef=coef, did_se=se, did_pval=pval,
            is_consistent=is_consistent, is_significant=is_significant,
            note=f"removed {n_remove} largest observations",
        )

    def _test_change_control(self, config: dict) -> RobustnessTest:
        """更换控制变量。"""
        alt_x = config.get("alt_x_vars", [])
        df_c = self.df.copy()
        coef, se, pval = self._get_result_with_x(df_c, alt_x)
        is_consistent = (coef * self.baseline_result.get("coef", 0) > 0)
        is_significant = (pval < 0.05)

        return RobustnessTest(
            test_name="Alternative Controls",
            test_type="Control Variable Change",
            did_coef=coef, did_se=se, did_pval=pval,
            is_consistent=is_consistent, is_significant=is_significant,
            note=f"replaced {self.x_vars} with {alt_x}",
        )

    def _get_result_with_x(self, df: pd.DataFrame, x_vars: list) -> tuple[float, float, float]:
        return self._fit_ols_did(df, x_vars=list(x_vars))

    # ── Report ──────────────────────────────────────────────────────

    def print_report(self):
        if not self._report:
            self.run_all()

        report = self._report
        print(f"\n{'='*70}")
        print(f"  Robustness Report")
        print(f"  Baseline: coef={report.baseline_result.get('coef', 0):.4f} "
              f"p={report.baseline_result.get('pval', 1):.4f}")
        print(f"  Consistency: {report.overall_consistency:.1%} "
              f"  Significance: {report.overall_significance:.1%}")
        print(f"  Total tests: {len(report.tests)}/{self.MIN_TESTS} (min required)")
        print(f"{'='*70}")

        df = report.to_dataframe()
        print(df.to_string(index=False))

    def save_latex(self, path: str | Path):
        if not self._report:
            self.run_all()
        latex = self._report.to_latex()
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(latex, encoding="utf-8")

    # ── 新增：高级稳健性检验 ──────────────────────────────────────────

    def _test_honest_did(self, config: dict) -> RobustnessTest:
        """Honest DiD 敏感性分析（Rambachan-Roth 2023）。"""
        try:
            from scripts.research_framework.modern_did import ModernDiDEngine
        except Exception:
            return RobustnessTest(
                test_name="Honest DiD",
                test_type="Sensitivity",
                did_coef=np.nan, did_se=np.nan, did_pval=np.nan,
                note="modern_did not available",
            )

        engine = ModernDiDEngine(
            self.df, self.y_var, self.treat_var,
            self.time_var, self.unit_var, self.x_vars,
        )
        base = engine.did_2x2()
        m = config.get("m", 0.5)
        try:
            honest = engine.honest_did(m=m)
            breakdown = honest.get("breakdown_value", np.nan)
        except Exception:
            breakdown = np.nan

        base_coef = abs(base.coef)
        # breakdown 越大说明越稳健
        is_robust = (not np.isnan(breakdown)) and (breakdown > 2 * base_coef)
        is_significant = base.pval < 0.05

        return RobustnessTest(
            test_name=f"Honest DiD (m={m})",
            test_type="Sensitivity",
            did_coef=base.coef, did_se=base.se, did_pval=base.pval,
            is_consistent=is_robust, is_significant=is_significant,
            note=f"breakdown={breakdown:.4f}" if not np.isnan(breakdown) else "N/A",
            details={"breakdown": breakdown, "m": m},
        )

    def _test_change_cluster(self, config: dict) -> RobustnessTest:
        """改变聚类层级（从行业聚类改为省份聚类等）。"""
        new_cluster = config.get("cluster_var", "")
        if not new_cluster or new_cluster not in self.df.columns:
            return RobustnessTest(
                test_name="Change Cluster",
                test_type="SE Structure",
                did_coef=np.nan, did_se=np.nan, did_pval=np.nan,
                note=f"cluster var '{new_cluster}' not found",
            )

        try:
            import statsmodels.api as sm
            from scipy import stats

            did_col = self._build_did_series(self.df)
            covs = [c for c in self.x_vars if c in self.df.columns]
            X_df = sm.add_constant(
                pd.concat([self.df[covs].apply(pd.to_numeric, errors="coerce"), did_col], axis=1).fillna(0.0),
                prepend=True,
                has_constant="add",
            )
            y = pd.to_numeric(self.df[self.y_var], errors="coerce").astype(float).values
            groups = self.df[new_cluster].values
            model = sm.OLS(y, X_df).fit(cov_type="cluster", cov_kwds={"groups": groups})
            coef = float(model.params["__did_target__"])
            se = float(model.bse["__did_target__"])
            t = coef / se if se > 0 else 0.0
            n_clusters = len(pd.unique(groups))
            dof = max(1, n_clusters - 1)
            pval = float(2 * (1 - stats.t.cdf(abs(t), df=dof)))
        except Exception:
            return RobustnessTest(
                test_name=f"Cluster ({new_cluster})",
                test_type="SE Structure",
                did_coef=np.nan, did_se=np.nan, did_pval=np.nan,
                note="Cluster SE estimation failed",
            )

        is_consistent = (coef * self.baseline_result.get("coef", 0) > 0)
        is_significant = (pval < 0.05)

        return RobustnessTest(
            test_name=f"Cluster ({new_cluster})",
            test_type="SE Structure",
            did_coef=coef, did_se=se, did_pval=pval,
            is_consistent=is_consistent, is_significant=is_significant,
            note=f"re-clustered by {new_cluster}",
        )

    def _test_triple_did(self, config: dict) -> RobustnessTest:
        """三重差分 DDD稳健性检验。"""
        group3_var = config.get("group3_var", "")
        if not group3_var or group3_var not in self.df.columns:
            return RobustnessTest(
                test_name="Triple DiD",
                test_type="DDD",
                did_coef=np.nan, did_se=np.nan, did_pval=np.nan,
                note=f"group3 var '{group3_var}' not found",
            )

        try:
            from scripts.research_framework.triple_diff_did import TripleDiffDIDEngine

            df_ddd = self.df.copy()
            if not pd.api.types.is_numeric_dtype(df_ddd[group3_var]):
                df_ddd[group3_var] = pd.factorize(df_ddd[group3_var])[0].astype(float)
            engine = TripleDiffDIDEngine(
                df=df_ddd,
                y_var=self.y_var,
                treat_var=self.treat_var,
                time_var=self.time_var,
                unit_var=self.unit_var,
                group3_var=group3_var,
            )
            result = engine.fit(
                x_vars=self.x_vars,
                cluster_var=config.get("cluster") or config.get("cluster_var"),
            )
            coef = float(result.coef if hasattr(result, "coef") else result.get("coef", np.nan))
            se = float(result.se if hasattr(result, "se") else result.get("se", np.nan))
            pval = float(result.pval if hasattr(result, "pval") else result.get("pval", np.nan))
        except Exception as exc:
            return RobustnessTest(
                test_name=f"Triple DiD ({group3_var})",
                test_type="DDD",
                did_coef=np.nan, did_se=np.nan, did_pval=np.nan,
                note=f"DDD failed: {exc}",
            )

        is_consistent = (coef * self.baseline_result.get("coef", 0) > 0) if not np.isnan(coef) else False
        is_significant = (pval < 0.05) if not np.isnan(pval) else False

        return RobustnessTest(
            test_name=f"Triple DiD ({group3_var})",
            test_type="DDD",
            did_coef=coef, did_se=se, did_pval=pval,
            is_consistent=is_consistent, is_significant=is_significant,
            note=f"DDD with {group3_var}",
        )

    def _test_exclude_preannouncement(self, config: dict) -> RobustnessTest:
        """排除预期效应：剔除政策公布前n期的观测，处理同期预期偏差问题。

        预期效应(anticipation effect)指被处理单位在政策正式实施前就做出反应，
        导致DID系数低估或高估处理效应。本检验剔除处理组在政策公布后的部分观测，
        若处理效应仍然显著，说明结果不是由预期效应驱动的。

        Parameters
        ----------
        config : dict
            exclude_periods : int, default 1
                剔除政策前多少期。例如 exclude_periods=2 意味着剔除处理组
                在 post=1 之前2期的所有观测。
            announce_time : float | None, default None
                政策公布时间点（时间变量的值）。若不提供，简化处理：
                剔除处理组 post=1 之前的所有观测（假设 post=1 为政策实施时点）。

        Notes
        -----
        本检验不适用于没有明确政策公布时间和实施时间分离的情形。
        """
        exclude_periods = config.get("exclude_periods", 1)
        announce_time = config.get("announce_time", None)

        df_e = self.df.copy()

        if announce_time is not None:
            # Bug fix: 原逻辑使用 self.unit_var != self.treat_var 比较字符串和整数，永远为 True
            # 正确逻辑：保留控制组（treat=0）的所有观测，保留处理组（treat=1）
            #          在 announce_time - exclude_periods 之后的观测
            # 关键：unit_var 是单位 ID（如 ticker），treat_var 是处理指示（0/1）
            #       announce_time 是时间变量的值（如年份 2018）
            is_control = df_e[self.treat_var] == 0
            is_treated_post = (df_e[self.treat_var] == 1) & (
                df_e[self.time_var] >= announce_time - exclude_periods
            )
            df_e = df_e[is_control | is_treated_post]
        else:
            treat_mask = df_e[self.treat_var] == 1
            pre_mask = df_e[self.time_var] < 1
            if treat_mask.sum() > 0 and pre_mask.sum() > 0:
                df_e = df_e[~(treat_mask & pre_mask)]

        n_original = len(self.df)
        n_trimmed = len(df_e)
        if n_trimmed < 50:
            return RobustnessTest(
                test_name=f"Exclude Pre-ann. ({exclude_periods}p)",
                test_type="Anticipation Robustness",
                did_coef=np.nan, did_se=np.nan, did_pval=1.0,
                is_consistent=False, is_significant=False,
                note=f"样本量不足 (N={n_trimmed})",
            )

        coef, se, pval = self._get_result(df_e)
        is_consistent = (coef * self.baseline_result.get("coef", 0) > 0) if not np.isnan(coef) else False
        is_significant = (pval < 0.05) if not np.isnan(pval) else False

        return RobustnessTest(
            test_name=f"Exclude Pre-ann. ({exclude_periods}p)",
            test_type="Anticipation Robustness",
            did_coef=coef, did_se=se, did_pval=pval,
            is_consistent=is_consistent, is_significant=is_significant,
            note=f"剔除处理组前{exclude_periods}期，N={n_original}→{n_trimmed}",
            details={
                "exclude_periods": exclude_periods,
                "announce_time": announce_time,
                "n_original": n_original,
                "n_trimmed": n_trimmed,
            },
        )

    def _test_psm_truncation(self, config: dict) -> RobustnessTest:
        """倾向得分截断：剔除倾向得分在共同取值范围之外的观测。

        标准PSM在倾向得分分布尾部可能找不到良好的匹配对象，
        这些尾部观测的匹配质量差，导致估计偏误。本检验通过截断
        (trimming) 倾向得分分布的极端值，检验结果是否稳健。

        仅保留处理组和对照组倾向得分的共同区间 [low, high]。
        若截断后结果仍显著，说明估计不依赖于尾部低质量匹配。

        Parameters
        ----------
        config : dict
            trim_pct : float, default 5
                截断比例（两侧各截断trim_pct%）。默认5%即剔除
                倾向得分最低5%和最高5%的观测。
            match_vars : list[str], default None
                PSM 匹配变量。默认使用前3个控制变量。
        """
        trim_pct = config.get("trim_pct", 5)
        match_vars = config.get("match_vars", self.x_vars[:3])

        df_t = self.df.copy()

        try:
            import statsmodels.api as sm

            X_psm_data = df_t[match_vars].astype(float)
            X_psm_data = X_psm_data.apply(pd.to_numeric, errors="coerce").fillna(0)
            X_psm = sm.add_constant(X_psm_data)
            y_treat = df_t[self.treat_var].astype(float)

            logit = sm.Logit(y_treat, X_psm.values).fit(disp=0, method="newton", maxiter=100)
            df_t["_prop_score"] = logit.predict(X_psm.values)

            low = df_t["_prop_score"].quantile(trim_pct / 100)
            high = df_t["_prop_score"].quantile(1 - trim_pct / 100)

            treated_in_range = (
                (df_t[self.treat_var] == 1) &
                (df_t["_prop_score"] >= low) &
                (df_t["_prop_score"] <= high)
            )
            ctrl_in_range = (
                (df_t[self.treat_var] == 0) &
                (df_t["_prop_score"] >= low) &
                (df_t["_prop_score"] <= high)
            )
            df_trimmed = df_t[treated_in_range | ctrl_in_range]
            n_original = len(df_t)
            n_trimmed = len(df_trimmed)
        except Exception as exc:
            return RobustnessTest(
                test_name=f"PSM Truncation ({trim_pct}%/{100-trim_pct}%)",
                test_type="Common Support",
                did_coef=np.nan, did_se=np.nan, did_pval=1.0,
                is_consistent=False, is_significant=False,
                note=f"PSM truncation failed: {exc}",
            )

        if n_trimmed < 50:
            return RobustnessTest(
                test_name=f"PSM Truncation ({trim_pct}%/{100-trim_pct}%)",
                test_type="Common Support",
                did_coef=np.nan, did_se=np.nan, did_pval=1.0,
                is_consistent=False, is_significant=False,
                note=f"截断后样本量不足 (N={n_trimmed})",
            )

        coef, se, pval = self._get_result(df_trimmed)
        is_consistent = (coef * self.baseline_result.get("coef", 0) > 0) if not np.isnan(coef) else False
        is_significant = (pval < 0.05) if not np.isnan(pval) else False

        return RobustnessTest(
            test_name=f"PSM Truncation ({trim_pct}%/{100-trim_pct}%)",
            test_type="Common Support",
            did_coef=coef, did_se=se, did_pval=pval,
            is_consistent=is_consistent, is_significant=is_significant,
            note=f"PS∈[{low:.3f},{high:.3f}]，{n_original}→{n_trimmed}",
            details={
                "trim_pct": trim_pct,
                "ps_low": float(low),
                "ps_high": float(high),
                "n_original": n_original,
                "n_trimmed": n_trimmed,
            },
        )

    def _test_combined_ddd(self, config: dict) -> RobustnessTest:
        """组合DDD：对多个第三维度变量分别运行DDD，检验稳健性。

        DDD (三重差分) 的一致性依赖于第三个维度的正确选择。
        本检验自动检测所有可能的第三维度变量，分别运行DDD，
        汇总各维度的处理效应，报告中位数系数和方向一致率。

        一致率>=60%即认为DDD结果对该维度选择稳健。

        Parameters
        ----------
        config : dict
            group3_vars : list[str], default None
                显式指定的第三维度变量列表。若为空则自动检测。
            max_group3 : int, default 5
                自动检测时最多使用的变量数量。
            cluster : str | None, default None
                聚类标准误的维度。

        Notes
        -----
        本检验使用 Fisher 合并p值方法 (Fisher's combination test)
        对各维度DDD的p值进行合并。
        """
        group3_vars = config.get("group3_vars", [])
        max_group3 = config.get("max_group3", 5)
        cluster = config.get("cluster", None)

        if not group3_vars:
            categorical_cols = []
            for col in self.df.columns:
                if col in {self.y_var, self.treat_var, self.time_var, self.unit_var}:
                    continue
                if col == "_prop_score":
                    continue
                nunique = self.df[col].nunique()
                if nunique >= 2 and nunique <= 15:
                    categorical_cols.append(col)
            group3_vars = categorical_cols[:max_group3]

        results: list[dict] = []
        for gvar in group3_vars:
            if gvar not in self.df.columns:
                continue
            try:
                from scripts.research_framework.triple_diff_did import TripleDiffDIDEngine

                df_ddd = self.df.copy()
                if not pd.api.types.is_numeric_dtype(df_ddd[gvar]):
                    df_ddd[gvar] = pd.factorize(df_ddd[gvar])[0].astype(float)
                engine = TripleDiffDIDEngine(
                    df=df_ddd,
                    y_var=self.y_var,
                    treat_var=self.treat_var,
                    time_var=self.time_var,
                    unit_var=self.unit_var,
                    group3_var=gvar,
                )
                result = engine.fit(x_vars=[c for c in self.x_vars if c != gvar], cluster_var=cluster)
                c_val = float(result.coef if hasattr(result, "coef") else result.get("coef", np.nan))
                s_val = float(result.se if hasattr(result, "se") else result.get("se", np.nan))
                p_val = float(result.pval if hasattr(result, "pval") else result.get("pval", np.nan))
                results.append({
                    "group3_var": gvar,
                    "coef": c_val,
                    "se": s_val,
                    "pval": p_val,
                })
            except Exception:
                continue

        if not results:
            return RobustnessTest(
                test_name="Combined DDD",
                test_type="DDD Multi-dimension",
                did_coef=np.nan, did_se=np.nan, did_pval=1.0,
                is_consistent=False, is_significant=False,
                note="No valid group3 vars found",
            )

        coefs = [r["coef"] for r in results if not np.isnan(r["coef"])]
        ses = [r["se"] for r in results if not np.isnan(r["se"])]

        median_coef = float(np.median(coefs)) if coefs else np.nan
        avg_se = float(np.mean(ses)) if ses else np.nan
        n_valid = len(coefs)

        baseline_coef = self.baseline_result.get("coef", 0)
        consistent_count = sum(1 for c in coefs if c * baseline_coef > 0)
        consistency_rate = consistent_count / n_valid if n_valid > 0 else 0.0

        valid_pvals = [r["pval"] for r in results if not np.isnan(r["pval"]) and r["pval"] > 0]
        if valid_pvals:
            from scipy import stats
            chi2_stat = -2.0 * sum(np.log(p) for p in valid_pvals)
            combined_pval = float(1.0 - stats.chi2.cdf(chi2_stat, 2 * len(valid_pvals)))
        else:
            combined_pval = np.nan

        is_consistent = consistency_rate >= 0.6
        is_significant = (combined_pval < 0.05) if not np.isnan(combined_pval) else False

        return RobustnessTest(
            test_name=f"Combined DDD (n={n_valid})",
            test_type="DDD Multi-dimension",
            did_coef=median_coef, did_se=avg_se, did_pval=combined_pval,
            is_consistent=is_consistent, is_significant=is_significant,
            note=f"{n_valid} group3 vars, {consistency_rate:.0%} consistent, Fisher combined p",
            details={
                "results_by_group3": results,
                "n_group3": n_valid,
                "consistency_rate": consistency_rate,
                "median_coef": median_coef,
                "combined_pval": combined_pval,
            },
        )

    def _test_iv_robust(self, config: dict) -> RobustnessTest:
        """工具变量子样本排除稳健性检验。

        IV估计的一致性依赖于排除性限制（exclusion restriction）。
        若某些子样本违背了IV的外生性假设，则应当剔除后重新估计。
        本检验支持指定剔除变量和对应的取值组合。

        Parameters
        ----------
        config : dict
            exclude_var : str | None, default None
                剔除变量的列名。例如 "province" 或 "industry"。
            exclude_values : list, default []
                剔除变量的取值列表。例如 ["beijing", "shanghai"]。
            iv_vars : list[str] | None, default None
                工具变量列表。若不提供，使用默认IV。

        Notes
        -----
        本检验调用 IVPanel 进行 2SLS 估计。
        提取的是 treat_var 的 IV 估计系数（而非 DID 交乘项）。
        对于 DID 场景，应当将 treat_var 视为内生变量，
        用 IV 估计其在 DID 模型中的间接效应。
        """
        exclude_var = config.get("exclude_var", None)
        exclude_values = config.get("exclude_values", [])

        df_i = self.df.copy()

        if exclude_var and exclude_var in df_i.columns and exclude_values:
            df_i = df_i[~df_i[exclude_var].isin(exclude_values)]

        if len(df_i) < 50:
            return RobustnessTest(
                test_name="IV Subsample",
                test_type="IV Robustness",
                did_coef=np.nan, did_se=np.nan, did_pval=1.0,
                is_consistent=False, is_significant=False,
                note=f"剔除后样本量不足 (N={len(df_i)})",
            )

        iv_cols = self._resolve_iv_cols(df_i, config)
        if not iv_cols:
            return RobustnessTest(
                test_name="IV Subsample",
                test_type="IV Robustness",
                did_coef=np.nan, did_se=np.nan, did_pval=1.0,
                is_consistent=False, is_significant=False,
                note="Skipped: no valid excluded instrument column found",
                details={
                    "status": "skipped",
                    "reason": "no_valid_instrument",
                    "exclude_var": exclude_var,
                    "exclude_values": exclude_values,
                },
            )

        try:
            from scripts.research_framework.iv_panel import IVPanel

            endog_vars = [self.treat_var]
            w_vars = [c for c in self.x_vars if c in df_i.columns and c not in iv_cols and c != self.treat_var]

            panel = IVPanel(
                df_i,
                y_var=self.y_var,
                x_vars=endog_vars,
                iv_vars=iv_cols,
                unit_var=self.unit_var,
                time_var=self.time_var,
                w_vars=w_vars,
            )
            cl = self.unit_var if (self.unit_var and self.unit_var in df_i.columns) else None
            iv_result = panel.fit(method="iv", cluster_var=cl)
            did_coef, did_se, did_pval = self._extract_iv_param(iv_result, self.treat_var)
            if not np.isfinite(did_coef):
                from scripts.research_framework.causal_router import CausalMethodRouter

                contract = CausalMethodRouter().route(
                    df_i,
                    method="iv",
                    y_var=self.y_var,
                    endog_var=self.treat_var,
                    iv_vars=iv_cols,
                    exog_vars=w_vars,
                    use_iv_panel=False,
                )
                did_coef, did_se, did_pval = contract.estimate, contract.se, contract.pval
        except Exception as exc:
            return RobustnessTest(
                test_name="IV Subsample",
                test_type="IV Robustness",
                did_coef=np.nan, did_se=np.nan, did_pval=1.0,
                is_consistent=False, is_significant=False,
                note=f"IV estimation failed: {exc}",
            )

        if np.isnan(did_coef):
            return RobustnessTest(
                test_name="IV Subsample",
                test_type="IV Robustness",
                did_coef=np.nan, did_se=np.nan, did_pval=1.0,
                is_consistent=False, is_significant=False,
                note="IV coefficient not found in result",
            )

        is_consistent = (did_coef * self.baseline_result.get("coef", 0) > 0)
        is_significant = (did_pval < 0.05) if not np.isnan(did_pval) else False

        note_parts = []
        if exclude_values:
            note_parts.append(f"excl.{exclude_var}={exclude_values}")
        note_parts.append(f"IV={iv_cols} on {self.treat_var}, N={len(df_i)}")

        return RobustnessTest(
            test_name="IV Subsample",
            test_type="IV Robustness",
            did_coef=did_coef, did_se=did_se, did_pval=did_pval,
            is_consistent=is_consistent, is_significant=is_significant,
            note=", ".join(note_parts),
            details={
                "status": "ok",
                "iv_vars": iv_cols,
                "exclude_var": exclude_var,
                "exclude_values": exclude_values,
                "n_obs": len(df_i),
            },
        )

    def _test_lagged_depvar(self, config: dict) -> RobustnessTest:
        """滞后因变量检验：在模型中加入 y_{t-1} 后重新估计。

        添加滞后因变量可以控制结果变量的持续性 (persistence)，
        并检验处理效应是否独立于过去的值。
        同时，该检验也是动态面板偏差 (dynamic panel bias) 的诊断工具：
        若滞后项系数接近1，说明存在强持续性，需谨慎解读。

        对于非线性DID（如 PSM-DID）场景，滞后因变量检验尤为重要。

        Parameters
        ----------
        config : dict
            n_lags : int, default 1
                滞后的期数。默认1期。
            drop_incomplete : bool, default True
                是否剔除因滞后导致的缺失观测。
        """
        n_lags = config.get("n_lags", 1)
        drop_incomplete = config.get("drop_incomplete", True)

        df_l = self.df.copy()

        lag_col = f"{self.y_var}_lag{n_lags}"
        if lag_col not in df_l.columns:
            if self.unit_var and self.unit_var in df_l.columns:
                df_l[lag_col] = df_l.groupby(self.unit_var)[self.y_var].shift(n_lags)
            else:
                df_l[lag_col] = df_l[self.y_var].shift(n_lags)

        if drop_incomplete:
            df_l = df_l.dropna(subset=[lag_col])

        x_vars_lagged = [lag_col] + [c for c in self.x_vars if c in df_l.columns and c != lag_col]

        try:
            import statsmodels.api as sm

            did_col = self._build_did_series(df_l)
            X_df = sm.add_constant(
                pd.concat(
                    [df_l[x_vars_lagged].apply(pd.to_numeric, errors="coerce"), did_col],
                    axis=1,
                ).fillna(0.0),
                prepend=True,
                has_constant="add",
            )
            y = pd.to_numeric(df_l[self.y_var], errors="coerce").astype(float)
            model = sm.OLS(y, X_df).fit(cov_type="HC1")

            did_coef = float(model.params["__did_target__"])
            did_se = float(model.bse["__did_target__"])
            did_pval = float(model.pvalues["__did_target__"])

            lag_coef = float(model.params[lag_col]) if lag_col in model.params.index else np.nan
            lag_pval = float(model.pvalues[lag_col]) if lag_col in model.pvalues.index else np.nan
        except Exception as exc:
            return RobustnessTest(
                test_name=f"Lagged DV (lag-{n_lags})",
                test_type="Dynamic Model",
                did_coef=np.nan, did_se=np.nan, did_pval=1.0,
                is_consistent=False, is_significant=False,
                note=f"Lagged DV test failed: {exc}",
            )

        is_consistent = (did_coef * self.baseline_result.get("coef", 0) > 0) if not np.isnan(did_coef) else False
        is_significant = (did_pval < 0.05) if not np.isnan(did_pval) else False

        return RobustnessTest(
            test_name=f"Lagged DV (lag-{n_lags})",
            test_type="Dynamic Model",
            did_coef=did_coef, did_se=did_se, did_pval=did_pval,
            is_consistent=is_consistent, is_significant=is_significant,
            note=f"y{{t-{n_lags}}}={lag_coef:.3f}(p={lag_pval:.3f})，N={len(df_l)}",
            details={
                "n_lags": n_lags,
                "lag_coef": lag_coef,
                "lag_pval": lag_pval,
                "n_obs": len(df_l),
            },
        )

    def _test_oster_bounds(self, config: dict) -> RobustnessTest:
        """Oster (2019) 敏感性分析：选择偏差边界检验。"""
        df_oster = self.df.copy()
        df_oster["__oster_treat__"] = self._build_did_series(df_oster)
        full_controls = list(config.get("control_vars") or self.x_vars)
        full_controls = [c for c in full_controls if c in df_oster.columns and c != "__oster_treat__"]

        fe_cols = config.get("fe_cols")
        if fe_cols is None:
            cand_time = "year" if ("year" in df_oster.columns and df_oster["year"].nunique() > 2) else self.time_var
            fe_cols = [
                c
                for c in (self.unit_var, cand_time)
                if c and c in df_oster.columns and c not in {self.y_var, self.treat_var, "__oster_treat__", *full_controls}
            ]
            # Avoid absorbing unit FE if treatment does not vary within units
            if self.unit_var in fe_cols and df_oster.groupby(self.unit_var, observed=True)["__oster_treat__"].nunique().max() <= 1:
                fe_cols = [c for c in fe_cols if c != self.unit_var]

        oster_res = oster_bounds(
            df=df_oster,
            y_var=self.y_var,
            treatment_var="__oster_treat__",
            x_vars=[],
            control_vars=full_controls,
            r2_max_options=config.get("r2_max_options"),
            cluster_var=None,
            fe_cols=fe_cols or None,
        )
        oster_13 = oster_res.get("oster_13")
        if isinstance(oster_13, dict) and config.get("r2_max_options") is None:
            adjusted_beta = float(oster_13.get("adjusted_beta", oster_res["beta_full"]))
            delta_val = oster_13.get("delta", "inf")
            r2_label = f"{float(oster_13.get('r2_max', 1.0)):.3f}"
            is_consistent = bool(
                oster_13.get("passes_delta_1", True)
                and (
                    (adjusted_beta > 0 and oster_res["beta_full"] > 0)
                    or (adjusted_beta < 0 and oster_res["beta_full"] < 0)
                )
            )
            is_sig = bool(oster_13.get("excludes_zero", not np.isnan(adjusted_beta) and abs(adjusted_beta) > 1e-6))
        else:
            opts = config.get("r2_max_options") or [0.5, 0.7, 0.9, 1.0]
            r2_label = str(opts[-1])
            entry = oster_res["delta_values"].get(r2_label, {})
            adjusted_beta = float(entry.get("adjusted_beta", oster_res["beta_full"]))
            delta_val = entry.get("delta", "inf")
            is_consistent = bool(
                (adjusted_beta > 0 and oster_res["beta_restricted"] > 0)
                or (adjusted_beta < 0 and oster_res["beta_restricted"] < 0)
            )
            is_sig = bool(not np.isnan(adjusted_beta) and abs(adjusted_beta) > 1e-6)

        return RobustnessTest(
            test_name=f"Oster Bounds (R²_max={r2_label})",
            test_type="Oster (2019)",
            did_coef=float(adjusted_beta),
            did_se=0.0,
            did_pval=np.nan,
            is_consistent=is_consistent,
            is_significant=is_sig,
            note=f"delta={delta_val}",
            details={
                "beta_restricted": oster_res["beta_restricted"],
                "beta_full": oster_res["beta_full"],
                "r2_restricted": oster_res["r2_restricted"],
                "r2_full": oster_res["r2_full"],
                "oster_13": oster_13,
                "delta_values": oster_res["delta_values"],
                "interpretation": oster_res["interpretation"],
            },
        )

    # ── v2.2 (2026-07-13, PR-3.5): pseudo-event-day randomization ────
    def _test_pseudo_event_day(self, config: dict) -> RobustnessTest:
        """Pseudo-event-day randomization test (MacKinlay 1997)."""
        n_simulations = int(config.get("n_simulations", 1000))
        window = tuple(config.get("window", (0, 0)))
        if len(window) != 2:
            window = (0, 0)

        y_all = pd.to_numeric(self.df[self.y_var], errors="coerce").dropna().to_numpy(dtype=float) if self.y_var in self.df.columns else np.zeros(1)
        if len(y_all) == 0:
            y_all = np.zeros(1)

        event_mask = None
        if self.treat_var in self.df.columns:
            cand_mask = (self._build_did_series(self.df) > 0).to_numpy(dtype=bool)
            if 0 < int(cand_mask.sum()) < len(self.df):
                event_mask = cand_mask

        if event_mask is not None:
            y_clean = pd.to_numeric(self.df[self.y_var], errors="coerce").fillna(float(np.mean(y_all))).to_numpy(dtype=float)
            observed_car = float(y_clean[event_mask].mean() - y_clean[~event_mask].mean())
        else:
            y_clean = y_all.copy()
            observed_car = float(y_clean.mean())

        pseudo_cars = np.zeros(n_simulations, dtype=float)
        rng = np.random.default_rng(seed=20260713)

        date_col = (
            "date"
            if "date" in self.df.columns
            else (self.time_var if self.time_var in self.df.columns else ("year" if "year" in self.df.columns else None))
        )

        if date_col is not None and self.df[date_col].nunique() >= 3 and event_mask is not None:
            unique_dates = np.sort(self.df[date_col].unique())
            n_dates = unique_dates.size
            grouped = self.df.groupby(date_col)[self.y_var].apply(lambda s: pd.to_numeric(s, errors="coerce").dropna().to_numpy(dtype=float)).to_dict()
            date_arrays = [grouped.get(d, np.array([], dtype=float)) for d in unique_dates]
            ev_dates_count = max(1, min(n_dates - 1, int(round(event_mask.mean() * n_dates))))
            for i in range(n_simulations):
                perm = rng.permutation(n_dates)
                ev_arr = np.concatenate([date_arrays[idx] for idx in perm[:ev_dates_count]])
                ct_arr = np.concatenate([date_arrays[idx] for idx in perm[ev_dates_count:]])
                pseudo_cars[i] = float(ev_arr.mean() - ct_arr.mean()) if (ev_arr.size and ct_arr.size) else 0.0
        elif event_mask is not None:
            n_ev = int(event_mask.sum())
            for i in range(n_simulations):
                perm_idx = rng.permutation(len(y_clean))
                pseudo_cars[i] = float(y_clean[perm_idx[:n_ev]].mean() - y_clean[perm_idx[n_ev:]].mean())
        else:
            # Sign-randomization under H0: E[CAR] = 0
            for i in range(n_simulations):
                signs = rng.choice((-1.0, 1.0), size=len(y_clean))
                pseudo_cars[i] = float((y_clean * signs).mean())

        abs_obs = abs(observed_car)
        p_two = float((1 + np.sum(np.abs(pseudo_cars) >= abs_obs - 1e-12)) / (n_simulations + 1))
        p_greater = float((1 + np.sum(pseudo_cars >= observed_car - 1e-12)) / (n_simulations + 1))
        percentile_95 = float(np.percentile(np.abs(pseudo_cars), 95))
        base_coef = float(self.baseline_result.get("coef", 0.0) or 0.0)
        is_consistent = bool(abs_obs > percentile_95) if abs(base_coef) > 1e-12 else bool(abs_obs <= percentile_95)

        return RobustnessTest(
            test_name=f"Pseudo-event-day (n={n_simulations})",
            test_type="Pseudo-event-day randomization",
            did_coef=float(observed_car),
            did_se=float(pseudo_cars.std(ddof=1)) if n_simulations > 1 else 0.0,
            did_pval=float(p_two),
            is_consistent=is_consistent,
            is_significant=bool(p_two < 0.05),
            note=f"simulations={n_simulations}, window={window}",
            details={
                "observed_car": float(observed_car),
                "pseudo_mean": float(pseudo_cars.mean()),
                "pseudo_std": float(pseudo_cars.std(ddof=1)) if n_simulations > 1 else 0.0,
                "pseudo_p05": float(np.percentile(pseudo_cars, 5)),
                "pseudo_p95": float(np.percentile(pseudo_cars, 95)),
                "p_two_sided": float(p_two),
                "p_greater": float(p_greater),
            },
        )

    def add_oster_bounds(
        self,
        r2_max_options: list[float] | None = None,
        control_vars: list[str] | None = None,
    ) -> "RobustnessRunner":
        """添加 Oster Bounds 敏感性分析.

        Parameters
        ----------
        r2_max_options : list[float] | None
            R²_max 假设列表。默认为 [0.5, 0.7, 0.9, 1.0]。
        control_vars : list[str] | None
            额外控制变量（完整回归用）。
        """
        self._pending_tests.append(("oster_bounds", {
            "r2_max_options": r2_max_options or [0.5, 0.7, 0.9, 1.0],
            "control_vars": control_vars or [],
        }))
        return self

    def run_comprehensive(
        self,
        level: str = "full",
    ) -> "RobustnessReport":
        """一键运行全套稳健性检验。

        Parameters
        ----------
        level : str
            "basic"    — 8种基础检验（中文顶刊最低要求）
            "advanced" — 14种检验（基础 + 高级）
            "full"     — 19种检验（全部）

        Returns
        -------
        RobustnessReport
        """
        BASIC = [
            "parallel_trends",
            "placebo",
            "psm",
            "replace_outliers",
            "replace_depvar",
            "change_control",
            "sub_sample",
            "remove_extreme",
        ]
        ADVANCED = BASIC + [
            "wild_bootstrap",
            "change_cluster",
            "exclude_preannouncement",
            "honest_did",
            "triple_did",
            "oster_bounds",
        ]
        FULL = ADVANCED + [
            "psm_truncation",
            "combined_ddd",
            "iv_robust",
            "lagged_depvar",
        ]

        test_map = {"basic": BASIC, "advanced": ADVANCED, "full": FULL}
        tests = test_map.get(level, FULL)

        for name in tests:
            # Handle sub_sample specially (requires config)
            if name == "sub_sample":
                self.add_test(name, sub_config={"year_range": None})
            else:
                self.add_test(name)

        return self.run_all()


# ── FDR Correction ────────────────────────────────────────────────────────────


def apply_fdr_correction(pvalues: list[float], method: str = "bh") -> list[float]:
    """Apply False Discovery Rate correction to a list of p-values.

    Implements Benjamini-Hochberg (1995) procedure.

    Parameters
    ----------
    pvalues : list[float]
        List of p-values from multiple tests.
    method : str
        'bh' = Benjamini-Hochberg (default)
        'by' = Benjamini-Yekutieli

    Returns
    -------
    list[float]
        Adjusted p-values (q-values). Use these instead of raw p-values.
    """
    n = len(pvalues)
    if n == 0:
        return []
    if method not in ("bh", "by"):
        raise ValueError(f"Unknown method: {method}. Use 'bh' or 'by'.")
    if n == 1:
        return list(pvalues)

    # Sort p-values keeping track of original indices
    indexed = sorted(enumerate(pvalues), key=lambda x: x[1])
    sorted_pvals = [p for _, p in indexed]
    sorted_indices = [i for i, _ in indexed]

    if method == "bh":
        # Benjamini-Hochberg
        # q(i) = p(i) * n / rank(i)
        adjusted = [p * n / (i + 1) for i, p in enumerate(sorted_pvals)]
    elif method == "by":
        # Benjamini-Yekutieli (more conservative)
        # Uses harmonic number H_n = sum(1/i) for i=1 to n
        h_n = sum(1.0 / i for i in range(1, n + 1))
        adjusted = [p * n * h_n / (i + 1) for i, p in enumerate(sorted_pvals)]
    else:
        raise ValueError(f"Unknown method: {method}. Use 'bh' or 'by'.")

    # Ensure monotonicity (q-values must be non-decreasing)
    adjusted_sorted = []
    min_val = 1.0
    for q in reversed(adjusted):
        min_val = min(q, min_val)
        adjusted_sorted.append(min_val)
    adjusted_sorted = list(reversed(adjusted_sorted))

    # Restore original order
    result = [0.0] * n
    for idx, qval in zip(sorted_indices, adjusted_sorted):
        result[idx] = min(qval, 1.0)  # Cap at 1.0

    return result


def summarize_robustness_with_fdr(
    robustness_results: list[dict],
    fdr_threshold: float = 0.05,
) -> dict:
    """Summarize robustness results with FDR-corrected significance.

    Parameters
    ----------
    robustness_results : list[dict]
        List of robustness test results, each with 'name' and 'pvalue' keys.
    fdr_threshold : float
        FDR threshold (default 0.05).

    Returns
    -------
    dict
        Summary with raw and FDR-corrected results.
    """
    if not robustness_results:
        return {"n_tests": 0, "summary": "No tests to summarize"}

    pvalues = [r.get("pvalue", 1.0) for r in robustness_results]
    qvalues = apply_fdr_correction(pvalues, method="bh")

    raw_significant = sum(1 for p in pvalues if p < fdr_threshold)
    fdr_significant = sum(1 for q in qvalues if q < fdr_threshold)

    return {
        "n_tests": len(robustness_results),
        "raw_significant": raw_significant,
        "fdr_significant": fdr_significant,
        "fdr_threshold": fdr_threshold,
        "results": [
            {
                "name": r["name"],
                "pvalue": r.get("pvalue"),
                "qvalue": qvalues[i],
                "raw_reject": r.get("pvalue", 1.0) < fdr_threshold,
                "fdr_reject": qvalues[i] < fdr_threshold,
                "coefficient": r.get("coefficient"),
                "n_obs": r.get("n_obs"),
            }
            for i, r in enumerate(robustness_results)
        ],
        "summary": (
            f"{fdr_significant}/{len(robustness_results)} tests survive FDR correction "
            f"at {fdr_threshold} level "
            f"(raw significant: {raw_significant})"
        ),
    }


def run_with_fdr_correction(
    panel: pd.DataFrame,
    outcome_var: str,
    treatment_var: str,
    confounders: list[str],
    test_types: list[str] | None = None,
    fdr_threshold: float = 0.05,
) -> dict:
    """Run robustness tests and apply FDR correction.

    Convenience function that combines robustness testing with FDR correction.
    """
    runner = RobustnessRunner(
        df=panel,
        baseline_result={"coef": 0.0, "se": 0.0, "pval": 1.0},
        y_var=outcome_var,
        treat_var=treatment_var,
        x_vars=confounders,
    )
    if test_types:
        for t in test_types:
            runner.add_test(t)
    else:
        runner.add_test("parallel_trends")
        runner.add_test("placebo")
        runner.add_test("psm")
        runner.add_test("replace_outliers")
    report = runner.run_all()

    # Build list[dict] from RobustnessReport
    robustness_results: list[dict] = []
    for t in report.tests:
        robustness_results.append({
            "name": t.test_name,
            "pvalue": t.did_pval,
            "coefficient": t.did_coef,
            "n_obs": t.details.get("n_obs"),
        })

    summary = summarize_robustness_with_fdr(robustness_results, fdr_threshold)
    summary["_report"] = report
    return summary


def oster_bounds(
    df: pd.DataFrame,
    y_var: str,
    treatment_var: str,
    x_vars: list[str],
    control_vars: list[str],
    r2_max_options: list[float] | None = None,
    bound_method: str = "oster",
    cluster_var: str | None = None,
    fe_cols: list[str] | None = None,
    beta_target: float = 0.0,
) -> dict:
    """Oster (2019, JBES) Sensitivity Analysis for Selection on Unobservables.

    Implements Oster's (2019) coefficient stability bounds:
      - ``delta*`` (selection ratio needed to drive ``beta = beta_target``):
        ``delta* = (beta_full - beta_target) * (R2_full - R2_restricted)
                   / ((beta_restricted - beta_full) * (R2_max - R2_full))``
      - Bias-adjusted treatment effect at ``delta = 1``:
        ``beta*(R2_max, delta=1) = beta_full - (beta_restricted - beta_full)
                                   * (R2_max - R2_full) / (R2_full - R2_restricted)``
      - Canonical Oster rule of thumb ``R2_max = min(1.3 * R2_full, 1.0)``
        returned in ``result["oster_13"]``.

    Robustness criterion (Oster 2019):
      - ``|delta*| >= 1`` (or ``delta* < 0``, i.e. adding controls moves ``beta``
        away from ``beta_target``) indicates robustness to omitted variable bias.
      - ``0 <= delta* < 1`` indicates fragility (unobservables weaker than
        observables could explain away the estimate).
    """
    import statsmodels.api as sm

    if r2_max_options is None:
        r2_max_options = [0.5, 0.7, 0.9, 1.0]

    # Clean data
    cols = [y_var, treatment_var] + list(x_vars) + list(control_vars)
    if cluster_var and cluster_var not in cols:
        cols.append(cluster_var)
    if fe_cols:
        for fc in fe_cols:
            if fc not in cols:
                cols.append(fc)
    df_sub = df.dropna(subset=cols).copy()

    # Optional fixed-effect absorption (within transformation)
    work = df_sub[[y_var, treatment_var] + list(x_vars) + list(control_vars)].astype(float).copy()
    if fe_cols:
        from scripts.research_framework.gold_tables import _absorb_twoway

        u_grp = df_sub[fe_cols[0]] if len(fe_cols) >= 1 else None
        t_grp = df_sub[fe_cols[1]] if len(fe_cols) >= 2 else None
        work = _absorb_twoway(work, list(work.columns), u_grp, t_grp)
        if len(fe_cols) > 2:
            for extra_fe in fe_cols[2:]:
                means = work.groupby(df_sub[extra_fe], observed=True).transform("mean")
                work = work - means

    # Step 1: Restricted regression (y on treatment + x_vars)
    X_restricted = sm.add_constant(work[[treatment_var] + list(x_vars)], has_constant="add")
    model_restricted = sm.OLS(work[y_var], X_restricted).fit()
    beta_restricted = float(model_restricted.params[treatment_var])
    r2_restricted = float(model_restricted.rsquared)

    # Step 2: Full regression (y on treatment + x_vars + control_vars)
    all_controls = list(x_vars) + list(control_vars)
    X_full = sm.add_constant(work[[treatment_var] + all_controls], has_constant="add")
    model_full = sm.OLS(work[y_var], X_full).fit()
    beta_full = float(model_full.params[treatment_var])
    r2_full = float(model_full.rsquared)

    # Step 3: Auxiliary R² without treatment
    if all_controls:
        X_no_treat = sm.add_constant(work[all_controls], has_constant="add")
        r2_without_treatment = float(sm.OLS(work[y_var], X_no_treat).fit().rsquared)
    else:
        r2_without_treatment = 0.0

    def _compute_for_r2_max(r2_max: float) -> tuple[dict, str]:
        d_r2 = r2_full - r2_restricted
        d_beta = beta_restricted - beta_full  # positive if adding controls shrinks positive beta

        if r2_max <= r2_full:
            delta_val: float | str = "inf"
            beta_adj = beta_full
            passes = True
            interp = "No unobservable R2 room remaining (R2_full >= R2_max); estimate unchanged"
        elif d_r2 <= 1e-12:
            delta_val = "inf"
            beta_adj = beta_full
            passes = True
            interp = "Controls did not increase R2 (R2_full == R2_restricted); delta undefined/inf"
        elif abs(d_beta) <= 1e-12:
            delta_val = "inf"
            beta_adj = beta_full
            passes = True
            interp = "Robust: coefficient completely invariant to adding controls (|delta*| = inf)"
        else:
            r2_ratio = (r2_max - r2_full) / d_r2
            delta_num = (beta_full - beta_target) / (d_beta * r2_ratio)
            beta_adj = beta_full - d_beta * r2_ratio
            delta_val = float(delta_num)
            if delta_num < 0:
                passes = True
                interp = (
                    f"Robust (delta={delta_num:.2f} < 0): adding controls moved beta away from "
                    f"{beta_target}; unobservables would need opposite-sign selection"
                )
            elif delta_num >= 2.0:
                passes = True
                interp = (
                    f"Very strong robustness (delta={delta_num:.2f} >= 2): unobservables would "
                    f"need {delta_num:.1f}x observable selection to explain away effect"
                )
            elif delta_num >= 1.0:
                passes = True
                interp = (
                    f"Robust (delta={delta_num:.2f} >= 1): passes Oster (2019) threshold; "
                    f"unobservables must exceed observable selection"
                )
            else:
                passes = False
                interp = (
                    f"Fragile (0 <= delta={delta_num:.2f} < 1): unobservables weaker than "
                    f"observables could explain away the treatment effect"
                )

        id_low = float(min(beta_full, beta_adj))
        id_high = float(max(beta_full, beta_adj))
        excludes_zero = bool((id_low > 0.0) or (id_high < 0.0))
        entry = {
            "delta": delta_val,
            "adjusted_beta": float(beta_adj),
            "r2_max": float(r2_max),
            "identified_set": [id_low, id_high],
            "excludes_zero": excludes_zero,
            "passes_delta_1": passes,
        }
        return entry, interp

    results: dict = {
        "beta_restricted": beta_restricted,
        "beta_full": beta_full,
        "r2_restricted": r2_restricted,
        "r2_full": r2_full,
        "r2_without_treatment": r2_without_treatment,
        "delta_values": {},
        "interpretation": {},
    }

    for r2_max in r2_max_options:
        entry, interp = _compute_for_r2_max(float(r2_max))
        results["delta_values"][str(r2_max)] = entry
        results["interpretation"][str(r2_max)] = interp

    # Canonical Oster (2019) benchmark: R_max = min(1.3 * R2_full, 1.0)
    r2_max_13 = min(1.3 * r2_full, 1.0)
    oster_13_entry, oster_13_interp = _compute_for_r2_max(r2_max_13)
    oster_13_entry["interpretation"] = oster_13_interp
    results["oster_13"] = oster_13_entry

    # Compute relative stability metrics
    results["beta_change_pct"] = float(
        abs(beta_full - beta_restricted) / (abs(beta_restricted) + 1e-10)
    )
    results["r2_change"] = float(r2_full - r2_restricted)
    results["proportional_selection"] = float(
        results["beta_change_pct"] / (results["r2_change"] + 1e-10)
    )

    return results


if __name__ == "__main__":
    import numpy as np
    np.random.seed(42)
    n = 500
    df = pd.DataFrame({
        "y": np.random.randn(n) + 0.5,
        "did": np.random.binomial(1, 0.5, n),
        "size": np.random.randn(n),
        "lev": np.random.rand(n),
        "roa": np.random.randn(n),
        "ticker": np.repeat(range(100), 5)[:n],
    })
    res = oster_bounds(
        df, y_var="y", treatment_var="did",
        x_vars=["size"], control_vars=["lev", "roa"],
        r2_max_options=[0.5, 0.7, 0.9, 1.0]
    )
    print(f"Beta restricted: {res['beta_restricted']:.4f}")
    print(f"Beta full: {res['beta_full']:.4f}")
    print(f"R² restricted: {res['r2_restricted']:.4f}")
    print(f"R² full: {res['r2_full']:.4f}")
    for k, v in res["delta_values"].items():
        print(f"  R²_max={k}: delta={v['delta']:.3f}, adjusted_beta={v['adjusted_beta']:.4f}")
    print("OK")
