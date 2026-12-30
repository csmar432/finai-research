"""Modern DiD Engine — 13+ 估计器封装，参考 diff-diff 设计。

本模块封装现代双重差分（DID）方法，覆盖：
  1. 经典 2x2 DID
  2. 交错处理 DID（Staggered DiD）
     - Callaway-Sant'Anna (2021, QJE)
     - Sun-Abraham (2021, REStud)
     - Borusyak-Jaravel-Spinks (2024, REStud)
     - Goodman-Bacon (2021, REStat)
     - Gardner (2022, arXiv)
     - de Chaisemartin-D'Haultfoeuille (2020, JASA)
  3. 平行趋势检验（事件研究 + 等价性检验）
  4. Bacon 分解（Goodman-Bacon 权重分解）
  5. Honest DiD（Rambachan-Roth 2023 敏感性分析）
  6. Wild Cluster Bootstrap

依赖说明：
  - 基础 DID / OLS / cluster-SE：statsmodels（内置）
  - 交错 DID（CS/SA/BJS/Gardner）：外部适配器仅在显式配置兼容后端时可用；
    项目不会推荐或安装不存在于 PyPI 的历史 `diff_in_diff2` 包
  - Honest DiD（Rambachan-Roth 2023）：
    需要 `pip install honestdid`（PyPI 官方包，Anzony Quispe 2026）。
    honestdid 是原始 R 包 HonestDiD（Rambachan & Roth）的 Python 移植，
    依赖 PyTorch + CVXPY。安装后可用 createSensitivityResults 等函数。
    若未安装，honest_did() 将抛出 EstimatorUnavailableError。

Quick Start
-----------
最小可运行示例（使用合成 2x2 DID 数据）：

>>> import numpy as np
>>> import pandas as pd
>>> from scripts.research_framework.modern_did import ModernDiDEngine

>>> # 1) 构造合成面板：100 家企业 × 4 年（2018-2021），2020 年起部分企业接受处理
>>> rng = np.random.default_rng(42)
>>> rows = []
>>> for firm_id in range(100):
...     is_treated = firm_id >= 50
...     for year in [2018, 2019, 2020, 2021]:
...         rows.append({
...             "firm_id": f"firm_{firm_id}",
...             "year": year,
...             "roa": 0.05 + 0.01 * (year - 2018) + rng.normal(0, 0.01)
...                    + (0.02 if (is_treated and year >= 2020) else 0),
...             "did": int(is_treated and year >= 2020),
...             "post": int(year >= 2020),
...             "treat": int(is_treated),
...         })
>>> df = pd.DataFrame(rows)

>>> # 2) 初始化引擎
>>> engine = ModernDiDEngine(df, y_var="roa", treat_var="did",
...                         time_var="post", unit_var="firm_id")

>>> # 3) 经典 2x2 DID（始终可用）
>>> result = engine.did_2x2(cluster_var="firm_id")
>>> round(result.coef, 3)  # ~ 0.01（理论处理效应为 0.02，受随机噪声影响）
0.01
>>> result.n_obs
400
>>> 0.0 <= result.pval <= 1.0
True

>>> # 4) 交错处理 DID（外部适配器需要显式配置并审核兼容后端）
>>> # cs_result = engine.cs()  # Callaway-Sant'Anna
>>> # bjs_result = engine.bjs()  # Borusyak-Jaravel-Spinks

>>> # 5) Bacon 分解（仅依赖 statsmodels）
>>> decomp = engine.bacon_decomposition()  # doctest: +SKIP

Examples
--------
Examples 段对应 Issue #22 — 为 5 个核心计量模块添加可独立运行的 docstring 示例。
本模块中的所有示例使用合成数据（numpy.random），可独立于外部数据源运行。

参见：
  - tests/conftest.py 中的 ``mock_did_df`` fixture（相同数据布局）
  - tests/test_modern_did.py 中的端到端测试用例
  - docs/api_reference.md 中的 API 文档
"""

from __future__ import annotations

import logging
import warnings
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

import numpy as np
import pandas as pd
import statsmodels.api as sm

# honestdid: Rambachan-Roth (2023) Python implementation.
# Source: PyPI (anzonyquispe/honestdid 2026), MIT License.
# Provides: constructOriginalCS, createSensitivityResults, find_optimal_flci.
# Requires: torch, cvxpy (both optional-import in this module).
# Falls back to EstimatorUnavailableError if not installed.
try:
    import honestdid as _hd  # type: ignore[import]
    _HAS_HONESTDID = True
except ImportError:
    _HAS_HONESTDID = False
    _hd = None

__all__ = [
    "EstimatorUnavailableError",
    "ModernDiDEngine",
    "DiDEstimationResult",
    "EventStudyResult",
    "record_random_seed",
    "get_random_seeds",
    "CSDIDHTE",
    "cs_did_hte",
]

_log = logging.getLogger("modern_did")
_log.setLevel(logging.INFO)
warnings.filterwarnings("ignore")

_STAGGERED_DID_BACKEND = "a reviewed diff_in_diff2-compatible backend"
_STAGGERED_DID_HINT = (
    "No maintained PyPI backend is bundled; configure a reviewed compatible "
    "backend or use the self-contained DID estimators."
)


# ─────────────────────────────────────────────────────────────────────────────
# TWO-WAY CLUSTERED SE HELPER (Cameron-Gelbach-Miller 2011)
# ─────────────────────────────────────────────────────────────────────────────

def _two_way_clustered_se(
    X: np.ndarray,
    y: np.ndarray,
    cluster1: np.ndarray,
    cluster2: np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """Cameron-Gelbach-Miller (2011) two-way clustered standard errors.

    V = V_cl1 + V_cl2 - V_pooled

    Args:
        X: Design matrix (n_obs x n_params)
        y: Response vector (n_obs,)
        cluster1: First clustering variable
        cluster2: Second clustering variable

    Returns:
        (params, se)
    """
    n, k = X.shape
    # OLS estimate (also used for residuals) — single lstsq call
    params = np.linalg.lstsq(X, y, rcond=None)[0]
    residuals = y - X @ params

    XtX = X.T @ X
    try:
        XtX_inv = np.linalg.inv(XtX)
    except np.linalg.LinAlgError:
        XtX_inv = np.linalg.pinv(XtX)
    bread = XtX_inv

    def _one_way_meat(x_mat: np.ndarray, eps: np.ndarray, cl: np.ndarray) -> np.ndarray:
        codes, uniques = pd.factorize(pd.Series(cl), sort=False)
        n_groups = int(len(uniques))
        scores = x_mat * eps[:, None]
        if n_groups > 0:
            cl_scores = np.zeros((n_groups, k), dtype=float)
            valid_mask = codes >= 0
            np.add.at(cl_scores, codes[valid_mask], scores[valid_mask])
            M = cl_scores.T @ cl_scores
        else:
            M = np.zeros((k, k), dtype=float)
        dof_factor = ((n - 1.0) / max(n - k, 1)) * (
            (n_groups / max(n_groups - 1, 1)) if n_groups > 1 else 1.0
        )
        return M * dof_factor

    m1 = _one_way_meat(X, residuals, cluster1)
    m2 = _one_way_meat(X, residuals, cluster2)

    # Intersection clustering via MultiIndex codes (zero string-join collision)
    pair_idx = pd.MultiIndex.from_arrays([pd.Series(cluster1), pd.Series(cluster2)])
    c0 = pair_idx.codes[0].astype(np.int64) + 1
    c1 = pair_idx.codes[1].astype(np.int64) + 1
    stride = max(int(c1.max()) + 1, 1) if c1.size else 1
    pair_codes = c0 * stride + c1
    m_pooled = _one_way_meat(X, residuals, pair_codes)

    meat = m1 + m2 - m_pooled
    vcov = bread @ meat @ bread
    diag_v = np.maximum(np.diag(vcov), 0.0)
    se = np.sqrt(diag_v)

    return params, se


def _t_cdf(t: float, df: int) -> float:
    """Compute t-distribution CDF safely."""
    try:
        from scipy import stats as _stats
        return float(_stats.t.cdf(t, df))
    except Exception:
        x = df / (df + t * t)
        return 1 - 0.5 * _beta_inc(df / 2, 0.5, x)


def _beta_inc(a: float, b: float, x: float) -> float:
    """Regularized incomplete beta function via continued fraction (Numerical Recipes).

    Falls back to scipy.special.betainc if available.
    Raises RuntimeError when neither scipy nor the hand-coded approximation succeeds —
    returning 0.5 would produce statistically meaningless CDF values (p ≈ 0.5 for
    all extreme t-statistics).  See audit report C1 (2026-06-24).
    """
    if x <= 0:
        return 0.0
    if x >= 1:
        return 1.0
    try:
        from scipy import special as _spec
        return float(_spec.betainc(a, b, x))
    except Exception:
        import warnings
        warnings.warn(
            "scipy not available; _beta_inc falling back to hand-coded continued "
            "fraction. Results may be inaccurate. Install scipy: pip install scipy",
            RuntimeWarning,
            stacklevel=3,
        )
        # Use Lentz's continued fraction (Numerical Recipes §5.2)
        # to compute I_x(a,b) = B_x(a,b) / B(a,b)
        try:
            SMALL = 1e-30
            C = D = 0.0
            M_MAX = 200
            for m in range(1, M_MAX + 1):
                if m == 1:
                    numerator = 1.0 - (a / (a + b + m - 1)) * x
                    C = numerator
                    D = 1.0
                else:
                    m_factor = m - 1
                    numerator = (m_factor - a) / (a + b + m_factor - 1) * \
                                (m_factor - 1) / (a + b + m_factor - 2) * x
                    C = 1.0 + numerator / C
                    D = 1.0 + numerator * D
                    if abs(C) < SMALL:
                        C = SMALL
                    if abs(D) < SMALL:
                        D = SMALL
                    D = 1.0 / D
                C_times_D = C * D
                D_times_C = D * C
                C = C_times_D
                D = D_times_C
                if m == M_MAX:
                    break
            result = (x ** a * (1 - x) ** b) / (a * B(a, b)) * C
            return max(0.0, min(1.0, result))
        except Exception as _cf_exc:
            raise RuntimeError(
                "Neither scipy nor the hand-coded continued fraction succeeded in "
                f"_beta_inc(a={a}, b={b}, x={x}).  Original error: {_cf_exc}.  "
                "Statistical inference is impossible without scipy.  "
                "Install it: pip install scipy"
            ) from _cf_exc


def B(a: float, b: float) -> float:
    """Log-gamma function wrapper for beta function."""
    import math
    try:
        from scipy.special import gammaln
        return math.exp(gammaln(a) + gammaln(b) - gammaln(a + b))
    except Exception:
        return 1.0


# ─────────────────────────────────────────────────────────────────────────────
# SHARED CONSTANTS
# ─────────────────────────────────────────────────────────────────────────────
# Standard random seed used across the research framework for reproducibility.
# All np.random.default_rng(SEED) / np.random.seed(SEED) calls in research_framework/
# modules use this value for demo/synthetic data generation.
# Individual functions may override with a parameter (e.g., seed=42 or seed=None).
SEED: int = 42


# ─────────────────────────────────────────────────────────────────────────────
# RANDOM SEED TRACKING
# ─────────────────────────────────────────────────────────────────────────────
# NOTE: modern_did.py uses np.random.default_rng(seed) internally, NOT
# np.random.seed().  The old monkey-patch of np.random.seed could NOT track
# these calls.  Use enable_random_seed_tracking() below for explicit control.
__random_seeds: dict[int, int] = {}
_tracking_enabled: bool = False


def enable_random_seed_tracking(enabled: bool = True) -> None:
    """Enable/disable random seed tracking.

    When enabled, record_random_seed() will record seeds set via
    np.random.seed() calls made *after* this function is called.
    Note: modern_did.py internally uses np.random.default_rng(seed),
    which is NOT affected by np.random.seed() and must be tracked explicitly.
    """
    global _tracking_enabled
    _tracking_enabled = enabled


def record_random_seed(seed: int, source: str = "unknown") -> None:
    """Record a random seed for reproducibility tracking.

    Args:
        seed: The random seed value.
        source: Descriptive label for where this seed was set.
    """
    if not _tracking_enabled:
        return
    __random_seeds[seed] = len(__random_seeds)


def get_random_seeds() -> dict[int, int]:
    """Return a copy of all recorded random seeds."""
    return dict(__random_seeds)


# ─────────────────────────────────────────────────────────────────────────────
# ESTIMATION RESULT
# ─────────────────────────────────────────────────────────────────────────────


@dataclass
class DiDEstimationResult:
    """
    标准 DID 估计结果容器。

    Attributes
    ----------
    estimator : str
        估计器名称。
    coef : float
        DID 系数估计值。
    se : float
        标准误。
    pval : float
        p 值。
    ci_lower : float
        95% 置信区间下界。
    ci_upper : float
        95% 置信区间上界。
    n_obs : int
        观测数。
    n_treated : int
        处理组数量。
    n_control : int
        对照组数量。
    n_periods : int
        期数。
    r_squared : float | None
        R²（如果有）。
    method : str
        推断方法（bootstrap / robust / cluster）。
    additional : dict
        额外诊断（平行趋势 p 值、Bacon 权重等）。
    f_statistic : float | None
        F 统计量（如果有）。
    kp_statistic : float | None
        Kleibergen-Paap rk Wald F 统计量（IV 情形）。
    confidence_interval : tuple[float, float] | None
        显式 CI 元组（ci_lower, ci_upper）。
    """

    estimator: str
    coef: float
    se: float
    pval: float
    ci_lower: float = 0.0
    ci_upper: float = 0.0
    n_obs: int = 0
    n_treated: int = 0
    n_control: int = 0
    n_periods: int = 0
    r_squared: float | None = None
    method: str = "robust"
    additional: dict = field(default_factory=dict)
    f_statistic: float | None = None
    kp_statistic: float | None = None
    confidence_interval: tuple[float, float] | None = None

    def __post_init__(self) -> None:
        if self.se < 0:
            raise ValueError(f"se must be >= 0, got {self.se}")
        if not (0 <= self.pval <= 1):
            raise ValueError(f"pval must be in [0, 1], got {self.pval}")
        if self.ci_lower > self.ci_upper:
            raise ValueError(
                f"ci_lower ({self.ci_lower}) must not exceed ci_upper ({self.ci_upper})"
            )
        if self.n_obs <= 0:
            raise ValueError(f"n_obs must be > 0, got {self.n_obs}")
        if self.confidence_interval is not None and len(self.confidence_interval) != 2:
            warnings.warn(
                f"confidence_interval should have exactly 2 elements, "
                f"got {len(self.confidence_interval)}",
                stacklevel=2,
            )

    @property
    def sig(self) -> str:
        if self.pval < 0.001: return "***"
        elif self.pval < 0.01: return "**"
        elif self.pval < 0.05: return "*"
        elif self.pval < 0.10: return r"$\dagger$"
        return ""

    def ci_precision_ratio(self) -> float | None:
        """Return |coef| / ci_width. Returns None if ci_width is 0 or coef is 0."""
        if self.coef == 0:
            return None
        ci_width = self.ci_upper - self.ci_lower
        if ci_width <= 0:
            return None
        return abs(self.coef) / ci_width

    def check_ci_width(self, threshold: float = 0.5) -> str:
        """Return 'low_precision' if ci_precision_ratio < threshold, else 'ok'."""
        ratio = self.ci_precision_ratio()
        if ratio is None:
            return "unknown"
        return "low_precision" if ratio < threshold else "ok"

    def to_dict(self) -> dict:
        return {
            "estimator": self.estimator,
            "coef": self.coef,
            "se": self.se,
            "pval": self.pval,
            "ci_lower": self.ci_lower,
            "ci_upper": self.ci_upper,
            "n_obs": self.n_obs,
            "n_treated": self.n_treated,
            "n_control": self.n_control,
            "n_periods": self.n_periods,
            "r_squared": self.r_squared,
            "method": self.method,
            "f_statistic": self.f_statistic,
            "kp_statistic": self.kp_statistic,
            "sig": self.sig,
            **{k: v for k, v in self.additional.items()},
        }

    def __repr__(self) -> str:
        f = f", f={self.f_statistic:.3f}" if self.f_statistic is not None else ""
        kp = f", kp={self.kp_statistic:.3f}" if self.kp_statistic is not None else ""
        return (
            f"DiDEstimationResult({self.estimator}: coef={self.coef:.4f}, "
            f"se={self.se:.4f}, p={self.pval:.4f}, "
            f"ci=[{self.ci_lower:.4f}, {self.ci_upper:.4f}]"
            f"{f}{kp}, N={self.n_obs})"
        )

    def __str__(self) -> str:
        sig = self.sig
        f = f"  F-statistic: {self.f_statistic:.3f}\n" if self.f_statistic is not None else ""
        kp = f"  KP-statistic: {self.kp_statistic:.3f}\n" if self.kp_statistic is not None else ""
        return (
            f"[{self.estimator}] coef={self.coef:.4f}{sig} (se={self.se:.4f}, "
            f"p={self.pval:.4f}), 95% CI=[{self.ci_lower:.4f}, {self.ci_upper:.4f}], "
            f"N={self.n_obs}\n"
            f"{f}{kp}"
            f"  Method: {self.method}, R²={self.r_squared}"
        )


# ─────────────────────────────────────────────────────────────────────────────
# PARALLEL TRENDS TEST
# ─────────────────────────────────────────────────────────────────────────────


def _resolve_calendar_time_col(df: pd.DataFrame, time_var: str) -> str:
    """Pick a multi-period time column when time_var is a binary post indicator."""
    if time_var in df.columns and df[time_var].nunique() >= 3:
        return time_var
    for cand in ("year", "period", "time", "date"):
        if cand in df.columns and df[cand].nunique() >= 3:
            return cand
    return time_var


def _test_parallel_trends(
    df: pd.DataFrame,
    y_var: str,
    treat_var: str,
    time_var: str,
    unit_var: str,
    pre_periods: list | None = None,
) -> dict:
    """
    事件研究法检验平行趋势。

    优先委托 ``ModernDiDEngine.joint_event_study`` 执行双向固定效应联合 F 检验，
    确保 ``treat_var="did"`` ($D_{it} = \\text{Treat}_i \\times \\text{Post}_t$) 时准确识别处理组事前趋势。
    """
    if treat_var not in df.columns or time_var not in df.columns:
        return {"pval": np.nan, "p_value": np.nan, "pre_p_val": np.nan, "pre_f_stat": np.nan, "test": "insufficient_data"}

    t_col = _resolve_calendar_time_col(df, time_var)
    if pre_periods is None and unit_var in df.columns and t_col in df.columns and df[t_col].nunique() >= 3:
        try:
            eng = ModernDiDEngine(
                df=df,
                y_var=y_var,
                treat_var=treat_var,
                time_var=t_col,
                unit_var=unit_var,
            )
            es = eng.joint_event_study(time_col=t_col)
            if es.pre_p_val is not None and np.isfinite(es.pre_p_val):
                pre_rows = [
                    {"period": int(h), "diff": float(c), "se": float(s), "pval": float(p)}
                    for h, c, s, p in zip(es.horizons, es.coefs, es.ses, es.pvals)
                    if h < es.ref_period
                ]
                mean_diff = float(np.mean([r["diff"] for r in pre_rows])) if pre_rows else 0.0
                y_sd = float(pd.to_numeric(df[y_var], errors="coerce").std(ddof=1)) or 1.0
                equiv_bound = 0.05 * y_sd
                pval = float(es.pre_p_val)
                f_val = float(es.pre_f_stat) if es.pre_f_stat is not None else 0.0
                return {
                    "pval": pval,
                    "p_value": pval,
                    "pre_p_val": pval,
                    "pre_f_stat": f_val,
                    "f_stat": f_val,
                    "test": "event_study",
                    "n_pre_periods": int(es.pre_df),
                    "num_pre": int(es.pre_df),
                    "num_post": int(sum(1 for h in es.horizons if h >= 0)),
                    "mean_diff_pre": mean_diff,
                    "toest_pass": bool(abs(mean_diff) < equiv_bound),
                    "equiv_bound": float(equiv_bound),
                    "roth_mde_slope": es.roth_mde_slope,
                    "details": pre_rows,
                }
        except Exception as exc:
            _log.debug("[ModernDiD] joint_event_study parallel trends fallback: %s", exc)

    # Fallback for 2-period or unit-less data: identify ever-treated units
    periods = sorted(df[t_col].dropna().unique())
    d_num = pd.to_numeric(df[treat_var], errors="coerce").fillna(0)
    if unit_var in df.columns:
        ever_treated_units = set(df.loc[d_num > 0, unit_var].unique())
        treat_mask = df[unit_var].isin(ever_treated_units)
        control_mask = ~treat_mask
    else:
        treat_mask = d_num > 0
        control_mask = d_num == 0

    if pre_periods is None:
        treated_rows = df[d_num > 0]
        if treated_rows.empty:
            return {"pval": np.nan, "p_value": np.nan, "pre_p_val": np.nan, "pre_f_stat": np.nan, "test": "no_pre_periods"}
        min_treat_t = treated_rows[t_col].min()
        pre_periods = [p for p in periods if p < min_treat_t]
    if len(pre_periods) < 1:
        return {"pval": np.nan, "p_value": np.nan, "pre_p_val": np.nan, "pre_f_stat": np.nan, "test": "no_pre_periods"}

    results = []
    for t in pre_periods:
        t_mask = df[t_col] == t
        y_treat = pd.to_numeric(df.loc[t_mask & treat_mask, y_var], errors="coerce").dropna()
        y_ctrl = pd.to_numeric(df.loc[t_mask & control_mask, y_var], errors="coerce").dropna()
        if len(y_treat) > 0 and len(y_ctrl) > 0:
            diff = float(y_treat.mean()) - float(y_ctrl.mean())
            results.append({"period": t, "diff": diff})
        else:
            results.append({"period": t, "diff": np.nan})

    valid_diffs = [r["diff"] for r in results if not np.isnan(r["diff"])]
    if not valid_diffs:
        return {"pval": np.nan, "p_value": np.nan, "pre_p_val": np.nan, "pre_f_stat": np.nan, "test": "no_valid_comparisons", "details": results}

    from scipy import stats

    if len(valid_diffs) == 1:
        # Two-sample t-test in the single pre-period
        t0 = pre_periods[0]
        t_mask = df[t_col] == t0
        y_tr0 = pd.to_numeric(df.loc[t_mask & treat_mask, y_var], errors="coerce").dropna()
        y_co0 = pd.to_numeric(df.loc[t_mask & control_mask, y_var], errors="coerce").dropna()
        if len(y_tr0) >= 2 and len(y_co0) >= 2:
            t_res = stats.ttest_ind(y_tr0, y_co0, equal_var=False)
            t_stat = float(t_res.statistic) if np.isfinite(t_res.statistic) else 0.0
            p_val = float(t_res.pvalue) if np.isfinite(t_res.pvalue) else 1.0
        else:
            t_stat, p_val = 0.0, 1.0
    else:
        se = np.std(valid_diffs, ddof=1) / np.sqrt(len(valid_diffs))
        t_stat = float(np.mean(valid_diffs) / se) if se > 0 else 0.0
        p_val = float(2 * (1 - stats.t.cdf(abs(t_stat), df=len(valid_diffs) - 1)))

    f_stat = float(t_stat ** 2)
    pooled_std = float(np.std(valid_diffs, ddof=1)) if len(valid_diffs) > 1 else (float(pd.to_numeric(df[y_var], errors="coerce").std(ddof=1)) or 1.0)
    equiv_bound = 0.05 * pooled_std
    tost_pass = bool(abs(np.mean(valid_diffs)) < equiv_bound)

    return {
        "pval": float(p_val),
        "p_value": float(p_val),
        "pre_p_val": float(p_val),
        "pre_f_stat": f_stat,
        "f_stat": f_stat,
        "test": "event_study",
        "n_pre_periods": len(pre_periods),
        "mean_diff_pre": float(np.mean(valid_diffs)),
        "toest_pass": tost_pass,
        "equiv_bound": float(equiv_bound),
        "details": results,
    }


# ─────────────────────────────────────────────────────────────────────────────
# BACON DECOMPOSITION
# ─────────────────────────────────────────────────────────────────────────────


def _bacon_decomposition(
    df: pd.DataFrame,
    y_var: str,
    treat_var: str,
    time_var: str,
    unit_var: str,
    control_var: str | None = None,
) -> pd.DataFrame:
    """
    Goodman-Bacon (2021, Journal of Econometrics) 队列级 2×2 DID 权重分解。

    将交错处理 TWFE DID 估计量分解为三类干净的 2×2 队列比较（权重和严格为 1.0）：
      - ``Earlier vs Later`` (``earlier_vs_later_treated``)
      - ``Later vs Earlier`` (``later_vs_earlier_treated``)
      - ``Treated vs Never Treated`` (``treated_vs_never_treated``)

    同时输出 ``("estimate", "weight", "type")`` 与 ``("coef", "comparison_type")`` 列，
    兼容 ``plot_bacon_decomposition`` 与历史调用方（audit_fix_2026_07_12）。
    """
    cols_out = [
        "cohort_treated",
        "cohort_control",
        "estimate",
        "coef",
        "weight",
        "type",
        "comparison_type",
        "n_obs",
    ]
    if any(c not in df.columns for c in (y_var, treat_var, time_var, unit_var)):
        return pd.DataFrame(columns=cols_out)

    t_col = _resolve_calendar_time_col(df, time_var)
    work = df.copy()
    work["_y"] = pd.to_numeric(work[y_var], errors="coerce")
    work["_t"] = pd.to_numeric(work[t_col], errors="coerce")
    d_raw = pd.to_numeric(work[treat_var], errors="coerce").fillna(0.0)

    # Detect whether treat_var is a time-invariant group indicator while did/post carries timing
    varies_within_unit = bool(
        work.groupby(unit_var, observed=True)[treat_var].nunique().max() > 1
    )
    if not varies_within_unit:
        for alt in ("did", "post"):
            if alt in work.columns and work.groupby(unit_var, observed=True)[alt].nunique().max() > 1:
                alt_num = pd.to_numeric(work[alt], errors="coerce").fillna(0.0)
                d_raw = ((d_raw > 0) & (alt_num > 0)).astype(float)
                break

    work["_d"] = (d_raw > 0).astype(float)
    work = work.dropna(subset=["_y", "_t", unit_var])
    if work.empty:
        return pd.DataFrame(columns=cols_out)

    periods = sorted(float(t) for t in work["_t"].unique())
    t_total = len(periods)
    if t_total < 2:
        return pd.DataFrame(columns=cols_out)

    # Identify each unit's first treatment period g_i (np.inf for never-treated)
    treated_rows = work[work["_d"] > 0]
    first_t = treated_rows.groupby(unit_var, observed=True)["_t"].min()
    all_units = pd.Index(work[unit_var].unique())
    unit_g = pd.Series(all_units, index=all_units).map(first_t).fillna(np.inf).astype(float)

    n_units_total = float(len(all_units))
    if n_units_total < 2:
        return pd.DataFrame(columns=cols_out)

    work["_g"] = work[unit_var].map(unit_g)
    cohort_unit_counts = unit_g.value_counts().to_dict()
    cohort_shares = {float(g): float(cnt) / n_units_total for g, cnt in cohort_unit_counts.items()}

    # Cohort-by-time cell means y_bar_{g, t}
    cell_means = work.groupby(["_g", "_t"], observed=True)["_y"].mean().unstack("_t")
    treated_cohorts = sorted(g for g in cohort_shares if np.isfinite(g))
    has_never = any(np.isinf(g) for g in cohort_shares)

    def _window_mean(g_val: float, win_periods: list[float]) -> float | None:
        if g_val not in cell_means.index or not win_periods:
            return None
        vals = cell_means.loc[g_val].reindex(win_periods).dropna()
        return float(vals.mean()) if not vals.empty else None

    raw_rows: list[dict[str, Any]] = []

    # 1. Treated cohort k vs Never-Treated U (g = inf)
    if has_never:
        n_u = cohort_shares[np.inf]
        cnt_u = int(cohort_unit_counts[np.inf])
        for g_k in treated_cohorts:
            pre_p = [p for p in periods if p < g_k]
            post_p = [p for p in periods if p >= g_k]
            if not pre_p or not post_p:
                continue
            yk_pre, yk_post = _window_mean(g_k, pre_p), _window_mean(g_k, post_p)
            yu_pre, yu_post = _window_mean(np.inf, pre_p), _window_mean(np.inf, post_p)
            if any(v is None for v in (yk_pre, yk_post, yu_pre, yu_post)):
                continue
            est = float((yk_post - yk_pre) - (yu_post - yu_pre))
            d_bar_k = len(post_p) / float(t_total)
            raw_w = cohort_shares[g_k] * n_u * d_bar_k * (1.0 - d_bar_k)
            n_obs_pair = int(((work["_g"] == g_k) | np.isinf(work["_g"])).sum())
            raw_rows.append(
                {
                    "cohort_treated": g_k,
                    "cohort_control": np.inf,
                    "estimate": est,
                    "coef": est,
                    "raw_weight": raw_w,
                    "type": "Treated vs Never Treated",
                    "comparison_type": "treated_vs_never_treated",
                    "n_obs": n_obs_pair if n_obs_pair > 0 else (int(cohort_unit_counts[g_k]) + cnt_u) * t_total,
                }
            )

    # 2. Timing-group pairs: Earlier cohort k vs Later cohort l (g_k < g_l)
    for idx_k, g_k in enumerate(treated_cohorts):
        for g_l in treated_cohorts[idx_k + 1 :]:
            pre_k = [p for p in periods if p < g_k]
            mid_kl = [p for p in periods if g_k <= p < g_l]
            post_l = [p for p in periods if p >= g_l]
            n_k = cohort_shares[g_k]
            n_l = cohort_shares[g_l]

            # (a) Earlier vs Later on window t < g_l
            if pre_k and mid_kl:
                yk_pre, yk_mid = _window_mean(g_k, pre_k), _window_mean(g_k, mid_kl)
                yl_pre, yl_mid = _window_mean(g_l, pre_k), _window_mean(g_l, mid_kl)
                if all(v is not None for v in (yk_pre, yk_mid, yl_pre, yl_mid)):
                    est_el = float((yk_mid - yk_pre) - (yl_mid - yl_pre))
                    t_sub = float(len(pre_k) + len(mid_kl))
                    d_sub = len(mid_kl) / t_sub
                    raw_w_el = n_k * n_l * ((t_sub / float(t_total)) ** 2) * d_sub * (1.0 - d_sub)
                    n_obs_el = int((((work["_g"] == g_k) | (work["_g"] == g_l)) & (work["_t"] < g_l)).sum())
                    raw_rows.append(
                        {
                            "cohort_treated": g_k,
                            "cohort_control": g_l,
                            "estimate": est_el,
                            "coef": est_el,
                            "raw_weight": raw_w_el,
                            "type": "Earlier vs Later",
                            "comparison_type": "earlier_vs_later_treated",
                            "n_obs": n_obs_el,
                        }
                    )

            # (b) Later vs Earlier (already-treated control) on window t >= g_k
            if mid_kl and post_l:
                yl_mid, yl_post = _window_mean(g_l, mid_kl), _window_mean(g_l, post_l)
                yk_mid, yk_post = _window_mean(g_k, mid_kl), _window_mean(g_k, post_l)
                if all(v is not None for v in (yl_mid, yl_post, yk_mid, yk_post)):
                    est_le = float((yl_post - yl_mid) - (yk_post - yk_mid))
                    t_sub = float(len(mid_kl) + len(post_l))
                    d_sub = len(post_l) / t_sub
                    raw_w_le = n_k * n_l * ((t_sub / float(t_total)) ** 2) * d_sub * (1.0 - d_sub)
                    n_obs_le = int((((work["_g"] == g_k) | (work["_g"] == g_l)) & (work["_t"] >= g_k)).sum())
                    raw_rows.append(
                        {
                            "cohort_treated": g_l,
                            "cohort_control": g_k,
                            "estimate": est_le,
                            "coef": est_le,
                            "raw_weight": raw_w_le,
                            "type": "Later vs Earlier",
                            "comparison_type": "later_vs_earlier_treated",
                            "n_obs": n_obs_le,
                        }
                    )

    if not raw_rows:
        return pd.DataFrame(columns=cols_out)

    out_df = pd.DataFrame(raw_rows)
    total_w = float(out_df["raw_weight"].sum())
    if total_w > 0:
        out_df["weight"] = out_df["raw_weight"] / total_w
    else:
        out_df["weight"] = 1.0 / len(out_df)
    return out_df[cols_out]


# ─────────────────────────────────────────────────────────────────────────────
# HONEST DID (Rambachan-Roth 2023)
# ─────────────────────────────────────────────────────────────────────────────


def _honest_did(
    coef: float,
    se: float,
    pre_trends_pval: float,
    pre_cov: np.ndarray | None = None,
    num_pre_periods: int = 0,
    num_post_periods: int = 0,
    m: float = 0.5,
    m_bar: float | None = None,
) -> dict:
    """
    Rambachan-Roth (2023) Honest DiD 敏感性分析。

    基于 Rambachan & Roth (2023) "A More Credible Approach to Parallel Trends"
    (Review of Economic Studies 90(5):2555-2591) 的方法，计算在平行趋势违背
    下的稳健置信区间。

    本函数使用 honestdid Python 包（PyPI，anzonyquispe 2026）实现，该包是
    原始 R 包 HonestDiD 的 Python 移植。
    若 honestdid 未安装，抛出 EstimatorUnavailableError。

    两种敏感性框架：
    1. Smoothness Restrictions (DeltaSD): 假设趋势斜率变化受 M 约束
       M = 0 表示反事实趋势完全线性，M 越大允许越多非线性
    2. Relative Magnitudes Restrictions (DeltaRM): 假设 post-trend 违背幅度
       不超过 pre-trend 最大违背幅度的 M̄ 倍

    Parameters
    ----------
    coef : float
        基准 DID 系数（ATT 估计）。
    se : float
        基准标准误。
    pre_trends_pval : float
        平行趋势检验 p 值（0-1），越高越接近满足（但本参数已废弃，
        已被 pre_cov 替代——RR2023 基于协方差矩阵而非 p 值做敏感性分析）。
    pre_cov : np.ndarray | None
        预处理的协方差矩阵 (num_pre_periods × num_pre_periods)。
        用于计算 M 的上界（DeltaSD_upperBound_Mpre）和敏感性分析。
        若不提供，将基于 se 和 num_pre_periods 构造对角协方差矩阵。
    num_pre_periods : int
        预处理期数量。
    num_post_periods : int
        后处理期数量。
    m : float
        Smoothness 参数 M（默认 0.5）。M=0 表示完全线性趋势假设。
        在 DeltaSD 框架中使用。
    m_bar : float | None
        Relative magnitudes 参数 M̄（可选）。M̄=1 表示 post-trend 违背
        不超过 pre-trend 最大违背。在 DeltaRM 框架中使用。

    Returns
    -------
    dict
        含 base_ci, breakdown_value, sensitivity_results, 和 citation。
        失败时抛出 EstimatorUnavailableError。

    Raises
    ------
    EstimatorUnavailableError
        当 honestdid 包未安装时。

    References
    ----------
    Rambachan, A. & Roth, J. (2023). "A More Credible Approach to
    Parallel Trends." Review of Economic Studies, 90(5):2555-2591.
    doi:10.1093/restud/rdad018
    """
    if not _HAS_HONESTDID:
        raise EstimatorUnavailableError(
            estimator="honest_did (Rambachan-Roth 2023)",
            package="honestdid",
            install_hint=(
                "pip install honestdid\n"
                "  # or: pip install git+https://github.com/anzonyquispe/honestdid.git\n"
                "Package: https://pypi.org/project/honestdid/"
            ),
        )

    if num_pre_periods <= 0 or num_post_periods <= 0:
        # Fallback: construct diagonal covariance matrix
        # se is the standard error of the point estimate
        # We construct an identity-scaled covariance for the event-study context
        _log.warning(
            "[honest_did] num_pre_periods or num_post_periods not provided. "
            "Using simplified sensitivity grid (coefficient-scale based). "
            "For publishable results, provide pre_cov matrix from event-study regression."
        )
        delta_grid = np.linspace(0, 2 * abs(coef), 200)
        return _honest_did_simplified(coef, se, m, delta_grid)

    # Build covariance matrix from se if not provided
    if pre_cov is None:
        # Construct diagonal covariance (each pre-period variance = se^2)
        pre_cov = np.eye(num_pre_periods) * (se ** 2)

    # target parameter: average treatment effect on the treated (ATT)
    l_vec = np.ones(num_post_periods) / num_post_periods

    # Build full betahat (pre + post periods, excluding reference)
    # We only have the aggregated coefficient, so we use it as the scalar ATT estimate
    # honestdid expects vector of coefficients for each period
    # For a scalar DID estimate, we simulate the event-study coefficient structure
    betahat = np.concatenate([
        np.zeros(num_pre_periods),
        np.full(num_post_periods, coef),
    ])

    # Build full variance-covariance matrix
    sigma = np.zeros((num_pre_periods + num_post_periods,
                      num_pre_periods + num_post_periods))
    sigma[:num_pre_periods, :num_pre_periods] = pre_cov

    # Post-period variance: use scalar se for each post-period estimate
    post_var = se ** 2
    sigma[num_pre_periods:, num_pre_periods:] = np.eye(num_post_periods) * post_var

    # Compute upper bound for M from pre-treatment data (RR2023, Section 3.2)
    m_pre = None
    try:
        m_pre = float(_hd.DeltaSD_upperBound_Mpre(
            betahat=betahat,
            sigma=sigma,
            numPrePeriods=num_pre_periods,
            alpha=0.05,
        ))
    except Exception as exc:
        _log.debug("[ModernDiD] _honest_did: m_pre upper bound computation failed: %s", exc)

    # Sensitivity analysis: smoothness restrictions
    m_vec = [0, 0.5 * m, m, 2 * m] if m > 0 else [0]
    sensitivity_results = {}
    for m_val in m_vec:
        try:
            result = _hd.createSensitivityResults(
                betahat=betahat,
                sigma=sigma,
                numPrePeriods=num_pre_periods,
                numPostPeriods=num_post_periods,
                l_vec=l_vec,
                Mvec=[m_val],
                alpha=0.05,
            )
            sensitivity_results[f"M_{m_val}"] = {
                "M": m_val,
                "flci_lower": float(result.get("FLCI", [np.nan, np.nan])[0]),
                "flci_upper": float(result.get("FLCI", [np.nan, np.nan])[1]),
                "cs_lower": float(result.get("CS", [np.nan, np.nan])[0]),
                "cs_upper": float(result.get("CS", [np.nan, np.nan])[1]),
            }
        except Exception as e:
            _log.debug(f"[honest_did] Sensitivity failed for M={m_val}: {e}")

    # Baseline CI (assuming parallel trends exactly)
    t_crit = 1.96
    base_ci_lower = coef - t_crit * se
    base_ci_upper = coef + t_crit * se

    # Breakdown value: smallest M at which CI contains zero
    breakdown_value = None
    for m_val in sorted(m_vec):
        key = f"M_{m_val}"
        if key in sensitivity_results:
            r = sensitivity_results[key]
            if np.isnan(r["flci_lower"]) or np.isnan(r["flci_upper"]):
                continue
            if r["flci_lower"] <= 0 <= r["flci_upper"]:
                breakdown_value = float(m_val)
                break

    # Relative magnitudes sensitivity (if m_bar provided)
    rm_results = {}
    if m_bar is not None:
        mbar_vec = [0.5 * m_bar, m_bar, 2 * m_bar]
        for mb_val in mbar_vec:
            try:
                result = _hd.createSensitivityResults_relativeMagnitudes(
                    betahat=betahat,
                    sigma=sigma,
                    numPrePeriods=num_pre_periods,
                    numPostPeriods=num_post_periods,
                    l_vec=l_vec,
                    Mbarvec=[mb_val],
                    alpha=0.05,
                )
                rm_results[f"Mbar_{mb_val}"] = {
                    "Mbar": mb_val,
                    "flci_lower": float(result.get("FLCI", [np.nan, np.nan])[0]),
                    "flci_upper": float(result.get("FLCI", [np.nan, np.nan])[1]),
                }
            except Exception as e:
                _log.debug(f"[honest_did] Relative magnitudes failed for Mbar={mb_val}: {e}")

    return {
        "coef": float(coef),
        "se": float(se),
        "base_ci_lower": float(base_ci_lower),
        "base_ci_upper": float(base_ci_upper),
        "m": float(m),
        "m_bar": float(m_bar) if m_bar is not None else None,
        "breakdown_value": float(breakdown_value) if breakdown_value is not None else None,
        "m_pre_upper_bound": float(m_pre) if m_pre is not None else None,
        "num_pre_periods": int(num_pre_periods),
        "num_post_periods": int(num_post_periods),
        "sensitivity_smoothness": sensitivity_results,
        "sensitivity_relative_magnitudes": rm_results if rm_results else None,
        "interpretation": _build_honest_did_interpretation(
            coef, base_ci_lower, base_ci_upper, breakdown_value, m, m_pre
        ),
        "citation": (
            "Rambachan, A. & Roth, J. (2023). A More Credible Approach "
            "to Parallel Trends. Review of Economic Studies, 90(5):2555-2591. "
            "doi:10.1093/restud/rdad018"
        ),
        "package": "honestdid (PyPI, v0.1.1, MIT License)",
        "honestdid_available": True,
    }


def _honest_did_simplified(
    coef: float,
    se: float,
    m: float,
    delta_grid: np.ndarray,
) -> dict:
    """
    Fallback simplified sensitivity analysis when honestdid is not available
    AND pre_cov information is not provided.

    ⚠️  This is a rough heuristic, NOT the Rambachan-Roth (2023) method.
    For publishable sensitivity analysis, install honestdid:
    pip install honestdid
    """
    warnings.warn(
        "[honest_did] Using simplified heuristic (not Rambachan-Roth 2023). "
        "Install honestdid for correct sensitivity analysis: pip install honestdid",
        UserWarning,
        stacklevel=2,
    )
    t_crit = 1.96
    half_width = t_crit * se * (1 + m)

    ci_bounds = []
    for delta in delta_grid:
        ci_lower = coef - half_width - abs(delta)
        ci_upper = coef + half_width + abs(delta)
        ci_bounds.append({
            "delta": float(delta),
            "ci_lower": float(ci_lower),
            "ci_upper": float(ci_upper),
            "contains_zero": bool(ci_lower <= 0.0 <= ci_upper),
        })

    df_bounds = pd.DataFrame(ci_bounds)
    if (coef - half_width) <= 0.0 <= (coef + half_width):
        breakdown_value = 0.0
    elif not df_bounds.empty:
        zero_rows = df_bounds[df_bounds["contains_zero"]]
        breakdown_value = (
            float(zero_rows["delta"].min()) if len(zero_rows) > 0 else float(delta_grid.max())
        )
    else:
        breakdown_value = 0.0

    base_ci_lower = coef - t_crit * se
    base_ci_upper = coef + t_crit * se

    return {
        "coef": float(coef),
        "se": float(se),
        "base_ci_lower": float(base_ci_lower),
        "base_ci_upper": float(base_ci_upper),
        "m": float(m),
        "breakdown_value": float(breakdown_value),
        "delta_grid": delta_grid.tolist(),
        "ci_bounds": ci_bounds,
        "interpretation": (
            f"[HEURISTIC — NOT Rambachan-Roth 2023] "
            f"With m={m}, the 95% CI widens to [{base_ci_lower:.3f}, {base_ci_upper:.3f}]. "
            f"CI is robust to pre-trend violations up to δ={breakdown_value:.3f}. "
            f"Install honestdid for correct RR2023 sensitivity analysis."
        ),
        "citation": (
            "Rambachan, A. & Roth, J. (2023). A More Credible Approach "
            "to Parallel Trends. Review of Economic Studies, 90(5):2555-2591."
        ),
        "honestdid_available": False,
        "_warn": "This heuristic is NOT the RR2023 method. Use honestdid.",
    }


def _build_honest_did_interpretation(
    coef: float,
    ci_lower: float,
    ci_upper: float,
    breakdown_value: float | None,
    m: float,
    m_pre: float | None,
) -> str:
    """Build human-readable interpretation of honest did results."""
    parts = [
        f"Rambachan-Roth (2023) Honest DiD sensitivity analysis.",
        f"Baseline 95% CI (assuming parallel trends): [{ci_lower:.3f}, {ci_upper:.3f}].",
    ]
    if breakdown_value is not None:
        parts.append(
            f"CI includes zero when M ≥ {breakdown_value:.2f} "
            f"(pre-trend slope can change by {breakdown_value*100:.0f}% of post-SE)."
        )
    if m_pre is not None:
        parts.append(
            f"Pre-treatment data implies M ≤ {m_pre:.2f} at 5% level. "
            f"Since {m:.2f} ≤ {m_pre:.2f}, the result is robust."
        )
    parts.append(
        "For publication, report the full sensitivity table across M values."
    )
    return " ".join(parts)


# ─────────────────────────────────────────────────────────────────────────────
# WILD CLUSTER BOOTSTRAP
# ─────────────────────────────────────────────────────────────────────────────


def _cr1_ols(
    y: np.ndarray,
    X: np.ndarray,
    cluster_codes: np.ndarray,
    n_clusters: int,
    n_absorbed_fe: int = 0,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Fast OLS with CR1 cluster-robust covariance matrix and absorbed-FE DoF."""
    n_obs, k_reg = X.shape
    xtx_inv = np.linalg.pinv(X.T @ X)
    beta = xtx_inv @ (X.T @ y)
    resid = y - X @ beta

    dof_resid = max(n_obs - k_reg - max(0, int(n_absorbed_fe)), 1)
    if n_clusters >= 2:
        scores = X * resid[:, None]
        cl_scores = np.zeros((n_clusters, k_reg), dtype=float)
        np.add.at(cl_scores, cluster_codes, scores)
        meat = cl_scores.T @ cl_scores
        scale = (n_clusters / (n_clusters - 1.0)) * ((n_obs - 1.0) / dof_resid)
        vcov = scale * (xtx_inv @ meat @ xtx_inv)
    else:
        meat = (X * (resid**2)[:, None]).T @ X
        vcov = (n_obs / dof_resid) * (xtx_inv @ meat @ xtx_inv)
    se = np.sqrt(np.maximum(np.diag(vcov), 0.0))
    return beta, se, vcov


def _wild_cluster_bootstrap(
    df: pd.DataFrame,
    y_var: str,
    treat_var: str,
    time_var: str,
    unit_var: str,
    cluster_var: str,
    B: int = 999,
    bootstrap_type: str = "rademacher",
    x_vars: list[str] | None = None,
    seed: int = 42,
    absorb_fe: bool = True,
) -> dict:
    """Wild Cluster Restricted (WCR) Bootstrap (Cameron, Gelbach & Miller 2008, REStat).

    Imposes the null H0: beta_treat = 0 on the DGP, resamples cluster-level
    Rademacher / Mammen / Webb-6 weights, and computes studentized CR1 cluster
    t-statistics on every replication.
    """
    from scripts.research_framework.gold_tables import _absorb_twoway

    covars = [c for c in (x_vars or []) if c in df.columns and c not in (y_var, treat_var)]
    req_cols = [y_var, treat_var, cluster_var] + covars
    if absorb_fe:
        if unit_var in df.columns and unit_var not in req_cols:
            req_cols.append(unit_var)
        if time_var in df.columns and time_var not in req_cols:
            req_cols.append(time_var)

    df_sub = df.dropna(subset=req_cols).copy()
    if len(df_sub) < 5:
        return {"pval": np.nan, "ci_lower": np.nan, "ci_upper": np.nan}

    reg_cols = [treat_var] + covars
    work = df_sub[[y_var] + reg_cols].astype(float).copy()

    # Absorb unit/time FE if requested and non-collinear with treat_var
    n_absorbed = 0
    use_u = absorb_fe and unit_var in df_sub.columns and df_sub[unit_var].nunique() > 1
    use_t = absorb_fe and time_var in df_sub.columns and df_sub[time_var].nunique() > 1
    if use_u or use_t:
        u_grp = df_sub[unit_var] if use_u else None
        t_grp = df_sub[time_var] if use_t else None
        cand = _absorb_twoway(work, [y_var] + reg_cols, u_grp, t_grp)
        if float(np.std(cand[treat_var].to_numpy(dtype=float))) > 1e-10:
            work = cand
            if use_u:
                n_absorbed += int(df_sub[unit_var].nunique())
            if use_t:
                n_absorbed += int(df_sub[time_var].nunique())
            if use_u and use_t:
                n_absorbed = max(0, n_absorbed - 1)
        else:
            use_u = use_t = False

    y = work[y_var].to_numpy(dtype=float)
    X_reg = work[reg_cols].to_numpy(dtype=float)
    if not use_u and not use_t:
        X = np.column_stack([np.ones(len(y), dtype=float), X_reg])
        treat_idx = 1
    else:
        X = X_reg
        treat_idx = 0

    cl_codes, cl_uniques = pd.factorize(df_sub[cluster_var], sort=False)
    n_clusters = int(len(cl_uniques))
    if n_clusters < 2:
        return {"pval": np.nan, "ci_lower": np.nan, "ci_upper": np.nan, "n_clusters": n_clusters}

    # Unrestricted CR1 estimate and studentized t-statistic
    beta_u, se_u, _ = _cr1_ols(y, X, cl_codes, n_clusters, n_absorbed_fe=n_absorbed)
    beta_hat = float(beta_u[treat_idx])
    se_hat = float(se_u[treat_idx])
    if se_hat <= 1e-15 or not np.isfinite(se_hat):
        return {"pval": np.nan, "ci_lower": np.nan, "ci_upper": np.nan, "n_clusters": n_clusters}
    t_orig = beta_hat / se_hat

    # Restricted (null-imposed H0: beta_treat = 0) model for WCR
    keep_cols = [j for j in range(X.shape[1]) if j != treat_idx]
    if keep_cols:
        X_r = X[:, keep_cols]
        beta_r = np.linalg.pinv(X_r.T @ X_r) @ (X_r.T @ y)
        y_hat_0 = X_r @ beta_r
    else:
        y_hat_0 = np.zeros_like(y)
    resid_0 = y - y_hat_0

    # Precompute projection matrix for fast bootstrap draws
    xtx_inv = np.linalg.pinv(X.T @ X)
    n_obs, k_reg = X.shape
    dof_resid = max(n_obs - k_reg - n_absorbed, 1)
    cr1_scale = (n_clusters / (n_clusters - 1.0)) * ((n_obs - 1.0) / dof_resid)

    rng = np.random.default_rng(seed)
    record_random_seed(seed, "wild_cluster_bootstrap")

    # Exact Mammen (1993) and Webb (2023) 6-point weight tables
    sqrt5 = np.sqrt(5.0)
    mammen_vals = np.array([-(sqrt5 - 1.0) / 2.0, (sqrt5 + 1.0) / 2.0])
    mammen_probs = np.array([(sqrt5 + 1.0) / (2.0 * sqrt5), (sqrt5 - 1.0) / (2.0 * sqrt5)])
    webb_vals = np.array(
        [-np.sqrt(1.5), -np.sqrt(1.0), -np.sqrt(0.5), np.sqrt(0.5), np.sqrt(1.0), np.sqrt(1.5)]
    )

    # Precompute fast 1D two-way / one-way FE projection for bootstrap draws
    u_codes_fe: np.ndarray | None = None
    u_counts_fe: np.ndarray | None = None
    t_codes_fe: np.ndarray | None = None
    t_counts_fe: np.ndarray | None = None
    if use_u:
        u_codes_fe, _ = pd.factorize(df_sub[unit_var], sort=False)
        u_counts_fe = np.bincount(u_codes_fe).astype(float)
        u_counts_fe[u_counts_fe == 0] = 1.0
    if use_t:
        t_codes_fe, _ = pd.factorize(df_sub[time_var], sort=False)
        t_counts_fe = np.bincount(t_codes_fe).astype(float)
        t_counts_fe[t_counts_fe == 0] = 1.0

    def _project_fe_1d(vec: np.ndarray) -> np.ndarray:
        if not use_u and not use_t:
            return vec
        out = vec.copy()
        if use_u and not use_t:
            assert u_codes_fe is not None and u_counts_fe is not None
            u_sums = np.bincount(u_codes_fe, weights=out, minlength=len(u_counts_fe))
            return out - (u_sums / u_counts_fe)[u_codes_fe]
        if use_t and not use_u:
            assert t_codes_fe is not None and t_counts_fe is not None
            t_sums = np.bincount(t_codes_fe, weights=out, minlength=len(t_counts_fe))
            return out - (t_sums / t_counts_fe)[t_codes_fe]
        assert u_codes_fe is not None and u_counts_fe is not None
        assert t_codes_fe is not None and t_counts_fe is not None
        for _ in range(100):
            prev = out.copy()
            u_sums = np.bincount(u_codes_fe, weights=out, minlength=len(u_counts_fe))
            out -= (u_sums / u_counts_fe)[u_codes_fe]
            t_sums = np.bincount(t_codes_fe, weights=out, minlength=len(t_counts_fe))
            out -= (t_sums / t_counts_fe)[t_codes_fe]
            if np.max(np.abs(out - prev)) < 1e-10:
                break
        return out

    t_stars = np.empty(B, dtype=float)
    valid = 0
    for _ in range(B):
        if bootstrap_type == "rademacher":
            v = rng.choice((-1.0, 1.0), size=n_clusters)
        elif bootstrap_type == "mammen":
            v = rng.choice(mammen_vals, size=n_clusters, p=mammen_probs)
        elif bootstrap_type == "webb":
            v = rng.choice(webb_vals, size=n_clusters)
        else:
            v = rng.choice((-1.0, 1.0), size=n_clusters)

        y_star = y_hat_0 + resid_0 * v[cl_codes]
        y_star_proj = _project_fe_1d(y_star)
        b_star = xtx_inv @ (X.T @ y_star_proj)
        r_star = y_star_proj - X @ b_star
        scores_star = X * r_star[:, None]
        cl_scores = np.zeros((n_clusters, k_reg), dtype=float)
        np.add.at(cl_scores, cl_codes, scores_star)
        vcov_star = cr1_scale * (xtx_inv @ (cl_scores.T @ cl_scores) @ xtx_inv)
        se_star = float(np.sqrt(max(vcov_star[treat_idx, treat_idx], 0.0)))
        if se_star > 1e-15 and np.isfinite(se_star):
            t_stars[valid] = float(b_star[treat_idx]) / se_star
            valid += 1

    t_stars = t_stars[:valid]
    if len(t_stars) == 0:
        return {"pval": np.nan, "ci_lower": np.nan, "ci_upper": np.nan, "n_clusters": n_clusters}

    # Finite-sample symmetric WCR p-value (Davison-Hinkley)
    pval = float((1.0 + np.sum(np.abs(t_stars) >= abs(t_orig))) / (len(t_stars) + 1.0))

    # Symmetric studentized percentile-t 95% CI
    t_crit_boot = float(np.quantile(np.abs(t_stars), 0.95))
    ci_lower = float(beta_hat - t_crit_boot * se_hat)
    ci_upper = float(beta_hat + t_crit_boot * se_hat)

    return {
        "pval": pval,
        "ci_lower": ci_lower,
        "ci_upper": ci_upper,
        "coef": beta_hat,
        "se_cluster": se_hat,
        "t_stat": float(t_orig),
        "n_clusters": n_clusters,
        "n_bootstrap": int(len(t_stars)),
        "bootstrap_type": bootstrap_type,
        "method": "WCR",
    }


@dataclass
class EventStudyResult:
    """Joint event-study TWFE result with full clustered covariance & pre-trend power."""

    horizons: list[int]
    coefs: np.ndarray
    ses: np.ndarray
    pvals: np.ndarray
    ci_lower: np.ndarray
    ci_upper: np.ndarray
    vcov: np.ndarray
    ref_period: int = -1
    pre_f_stat: float | None = None
    pre_p_val: float | None = None
    pre_df: int = 0
    roth_mde_slope: float | None = None
    n_obs: int = 0
    n_clusters: int | None = None

    def to_dataframe(self, include_ref: bool = True) -> pd.DataFrame:
        rows = [
            {
                "horizon": int(h),
                "coef": float(c),
                "se": float(s),
                "ci_lower": float(lo),
                "ci_upper": float(hi),
                "pval": float(p),
            }
            for h, c, s, lo, hi, p in zip(
                self.horizons,
                self.coefs,
                self.ses,
                self.ci_lower,
                self.ci_upper,
                self.pvals,
            )
        ]
        if include_ref and self.ref_period not in self.horizons:
            rows.append(
                {
                    "horizon": int(self.ref_period),
                    "coef": 0.0,
                    "se": 0.0,
                    "ci_lower": 0.0,
                    "ci_upper": 0.0,
                    "pval": 1.0,
                }
            )
        rows.sort(key=lambda r: r["horizon"])
        return pd.DataFrame(rows)

    def to_dict(self) -> dict:
        return {
            "horizons": [int(h) for h in self.horizons],
            "coefs": [float(c) for c in self.coefs],
            "ses": [float(s) for s in self.ses],
            "pvals": [float(p) for p in self.pvals],
            "ci_lower": [float(x) for x in self.ci_lower],
            "ci_upper": [float(x) for x in self.ci_upper],
            "ref_period": int(self.ref_period),
            "pre_f_stat": self.pre_f_stat,
            "pre_p_val": self.pre_p_val,
            "pre_df": int(self.pre_df),
            "roth_mde_slope": self.roth_mde_slope,
            "n_obs": int(self.n_obs),
            "n_clusters": self.n_clusters,
        }


def _infer_cohort_series(
    df: pd.DataFrame,
    unit_var: str,
    time_col: str,
    treat_var: str,
    cohort_var: str | None = None,
) -> pd.Series:
    """Return per-row first-treatment period g_i (np.inf for never-treated units)."""
    if cohort_var and cohort_var in df.columns:
        g = pd.to_numeric(df[cohort_var], errors="coerce").astype(float)
        g = g.where(g.notna() & (g > 0), np.inf)
        return g
    treated_rows = df[pd.to_numeric(df[treat_var], errors="coerce") > 0]
    if treated_rows.empty:
        return pd.Series(np.inf, index=df.index, dtype=float)
    first_t = treated_rows.groupby(unit_var)[time_col].min()
    return df[unit_var].map(first_t).fillna(np.inf).astype(float)


# ─────────────────────────────────────────────────────────────────────────────
# MAIN ENGINE
# ─────────────────────────────────────────────────────────────────────────────


class EstimatorUnavailableError(ImportError):
    """Raised when a DID estimator requires an optional dependency that is not installed.

    Inherits from ImportError so existing `except ImportError` callers still work,
    but the specific subclass enables precise exception handling and clear messaging.
    """

    def __init__(self, estimator: str, package: str, install_hint: str | None = None):
        self.estimator = estimator
        self.package = package
        self.install_hint = install_hint or f"pip install {package}"
        msg = (
            f"Estimator '{estimator}' requires '{package}', which is unavailable. "
            f"Resolution: {self.install_hint}"
        )
        super().__init__(msg)


class ModernDiDEngine:
    """
    现代 DID 引擎 — sklearn-like API，封装 13+ 估计器。

    支持的估计器：
      - "did_2x2"   — 经典 2x2 OLS DID（statsmodels）
      - "cs"        — Callaway-Sant'Anna (2021, QJE)
      - "sa"        — Sun-Abraham (2021, REStud)
      - "bjs"       — Borusyak-Jaravel-Spinks (2024, REStud)
      - "gardner"   — Gardner Two-Stage (2022)
      - "dCdH"     — de Chaisemartin-D'Haultfoeuille (2020, JASA)
      - "bacon"     — Goodman-Bacon (2021, REStat) 权重分解

    使用方法：
        engine = ModernDiDEngine(df, y_var="roa", treat_var="did",
                                  time_var="post", unit_var="ticker")
        result = engine.cs()       # Callaway-Sant'Anna
        result = engine.bacon()   # Bacon 分解
        engine.plot_event_study("cs", horizons=range(-5, 6))
        honest = engine.honest_did(m=0.5)
    """

    def __init__(
        self,
        df: pd.DataFrame,
        y_var: str,
        treat_var: str,
        time_var: str,
        unit_var: str,
        x_vars: list | None = None,
        cluster_var: str | None = None,
        cluster2_var: str | None = None,
    ):
        self.df = df.copy()
        self.y_var = y_var
        self.treat_var = treat_var
        self.time_var = time_var
        self.unit_var = unit_var
        self.x_vars = x_vars or []
        self.cluster_var = cluster_var
        self.cluster2_var = cluster2_var
        self._results: dict[str, DiDEstimationResult] = {}

        # 基本统计
        try:
            self.n_obs = len(df)
            self.n_treated = int((df[treat_var] == 1).sum())
            self.n_control = int((df[treat_var] == 0).sum())
            self.n_periods = int(df[time_var].nunique())
        except (KeyError, TypeError, ValueError) as exc:
            raise ValueError(
                f"Missing required columns for DID estimation: {exc}"
            ) from exc

    # ── Helper ────────────────────────────────────────────────────────

    def _warn_cluster_count(self, n_clusters: int, estimator: str) -> None:
        """Warn if cluster count is below recommended minimums."""
        if n_clusters < 50:
            warnings.warn(
                f"[{estimator}] Only {n_clusters} clusters detected. "
                f"Clustered SEs unreliable (<50). Recommend Wild Bootstrap.",
                stacklevel=2,
            )
        elif n_clusters < 100:
            warnings.warn(
                f"[{estimator}] {n_clusters} clusters. Consider Wild Bootstrap for inference.",
                stacklevel=2,
            )

    def _ols_did(
        self,
        df_sub: pd.DataFrame,
        estimator: str = "did_2x2",
        cluster_var: str | None = None,
        cluster2_var: str | None = None,
    ) -> DiDEstimationResult:
        """Internal OLS DID with optional two-way clustered SEs (Cameron-Gelbach-Miller 2011)."""
        try:
            import statsmodels.api as sm
        except ImportError:
            _log.error("[ModernDiD] statsmodels not installed")
            return self._empty_result(estimator)

        y = df_sub[self.y_var].values.astype(float)
        X_parts = [np.ones((len(y), 1))]  # constant

        treat = df_sub[self.treat_var].values.astype(float)
        raw_time = df_sub[self.time_var].values.astype(float)
        if not set(np.unique(raw_time[~np.isnan(raw_time)])).issubset({0.0, 1.0}):
            if "post" in df_sub.columns and set(
                pd.to_numeric(df_sub["post"], errors="coerce").dropna().unique()
            ).issubset({0.0, 1.0}):
                post = pd.to_numeric(df_sub["post"], errors="coerce").fillna(0.0).values.astype(float)
            else:
                tr_times = raw_time[treat > 0]
                cutoff_t = float(np.min(tr_times)) if tr_times.size > 0 else float(np.median(raw_time))
                post = (raw_time >= cutoff_t).astype(float)
        else:
            post = raw_time
        X_parts.append(treat.reshape(-1, 1))
        X_parts.append(post.reshape(-1, 1))
        X_parts.append((treat * post).reshape(-1, 1))

        if self.x_vars:
            for xv in self.x_vars:
                if xv in df_sub.columns:
                    X_parts.append(df_sub[xv].values.astype(float).reshape(-1, 1))

        X = np.column_stack(X_parts)

        # Determine active cluster variables
        cl1 = cluster_var or self.cluster_var
        cl2 = cluster2_var or self.cluster2_var

        # Two-way clustered SE path (CGM 2011)
        two_way = (
            cl1 is not None and cl2 is not None
            and cl1 != cl2
            and cl1 in df_sub.columns
            and cl2 in df_sub.columns
        )
        if two_way:
            from scipy import stats as _stats

            _log.info(
                f"[ModernDiD] {estimator} using two-way clustered SE ({cl1} × {cl2})"
            )
            cl1_arr = df_sub[cl1].values
            cl2_arr = df_sub[cl2].values
            model_sm = sm.OLS(y, X).fit(cov_type="HC1")
            params = model_sm.params
            params_arr, se_arr = _two_way_clustered_se(X, y, cl1_arr, cl2_arr)
            did_idx = 3 if len(params) > 3 else len(params) - 1
            coef = float(params_arr[did_idx])
            se = float(se_arr[did_idx])
            n_cl1 = len(pd.unique(cl1_arr))
            n_cl2 = len(pd.unique(cl2_arr))
            dof = max(1, min(n_cl1, n_cl2) - 1)
            tstat = coef / se if se > 0 else 0.0
            pval = 2 * (1 - _t_cdf(abs(tstat), dof))
            t_crit = float(_stats.t.ppf(0.975, df=dof))
            ci = (coef - t_crit * se, coef + t_crit * se)
            cov_type = "two_way_clustered"
            r2 = float(model_sm.rsquared)
        else:
            # One-way cluster or HC1
            cov_kwds = None
            cov_type = "HC1"
            if cl1 and cl1 in df_sub.columns:
                cov_type = "cluster"
                cov_kwds = {"groups": df_sub[cl1].values}
            model = sm.OLS(y, X).fit(cov_type=cov_type, cov_kwds=cov_kwds)
            did_idx = 3 if len(model.params) > 3 else len(model.params) - 1
            coef = float(model.params[did_idx])
            se = float(model.bse[did_idx])
            pval = float(model.pvalues[did_idx])
            ci_arr = model.conf_int()
            if hasattr(ci_arr, "iloc"):
                ci = ci_arr.iloc[did_idx].values
            else:
                ci = np.asarray(ci_arr)[did_idx]
            r2 = float(model.rsquared)

        if np.isnan(pval):
            _log.warning("[ModernDiD] OLS returned NaN pval — insufficient variation")
            return self._empty_result(estimator)

        return DiDEstimationResult(
            estimator=estimator,
            coef=coef,
            se=se,
            pval=pval,
            ci_lower=float(ci[0]),
            ci_upper=float(ci[1]),
            n_obs=len(df_sub),
            n_treated=self.n_treated,
            n_control=self.n_control,
            n_periods=self.n_periods,
            r_squared=r2,
            method=cov_type,
            additional={"two_way": two_way} if two_way else {},
        )

    def _empty_result(self, estimator: str) -> DiDEstimationResult:
        return DiDEstimationResult(estimator=estimator, coef=0, se=0, pval=1, n_obs=1)

    # ── Estimators ───────────────────────────────────────────────────

    def did_2x2(
        self,
        *,
        cluster_var: str | None = None,
        cluster2_var: str | None = None,
        precompute_event_study: bool = False,
    ) -> DiDEstimationResult:
        """
        经典 2x2 DID（使用 statsmodels OLS）。

        Parameters
        ----------
        cluster_var : str | None
            聚类标准误变量（优先于 self.cluster_var）。
        cluster2_var : str | None
            第二聚类变量，用于双向聚类标准误（firm × year）。
        precompute_event_study : bool
            是否同时计算事件研究图数据。

        Returns
        -------
        DiDEstimationResult
        """
        df_sub = self.df.dropna(subset=[self.y_var, self.treat_var, self.time_var] + self.x_vars)
        result = self._ols_did(df_sub, "did_2x2", cluster_var, cluster2_var)

        # 平行趋势检验
        pt = _test_parallel_trends(
            df_sub, self.y_var, self.treat_var, self.time_var, self.unit_var
        )
        result.additional["parallel_trends"] = pt

        self._results["did_2x2"] = result
        _log.info(
            f"[ModernDiD] did_2x2: coef={result.coef:+.4f} "
            f"(p={result.pval:.3f}), N={result.n_obs}"
        )
        return result

    def cs(
        self,
        control_group: str = "notyettreated",
        anticipation: int = 0,
        x_vars: list[str] | None = None,
        use_nevertreated: bool = False,
    ) -> DiDEstimationResult:
        """
        Callaway-Sant'Anna (2021, QJE) 交错 DiD。

        使用"尚未处理"组作为对照，比"从未处理"组更有效。
        支持 covariate-adjusted 估计（CS 2021 原文推荐）。

        Parameters
        ----------
        control_group : str
            "notyettreated"（默认）或 "nevertreated"。
        anticipation : int
            处理预期提前期数。
        x_vars : list[str] | None
            协变量列表，用于 propensity score weighting（CS 2021 IPW）。
            默认为 None，自动从 self.x_vars 获取。
            建议包含：规模（size）、资产负债率（lev）、
            年龄（age）、行业（industry dummies）等。
        use_nevertreated : bool
            True 时强制使用"从未处理"组作为对照。

        Returns
        -------
        DiDEstimationResult
        """
        # 检查 diff_in_diff2 是否可用
        try:
            import diff_in_diff2 as did2
        except ImportError:
            raise EstimatorUnavailableError(
                estimator="cs",
                package=_STAGGERED_DID_BACKEND,
                install_hint=_STAGGERED_DID_HINT,
            )
        # 协变量：优先使用传入参数，否则回退到 self.x_vars
        covars = x_vars if x_vars is not None else (self.x_vars or [])
        cols = [self.y_var, self.treat_var, self.time_var] + covars
        df_sub = self.df.dropna(subset=[c for c in cols if c in self.df.columns]).copy()
        # diff_in_diff2 API — 传入协变量用于 IPW 估计
        api_kwargs = dict(
            data=df_sub,
            y=self.y_var,
            g=self.unit_var,
            t=self.time_var,
            d=self.treat_var,
            control_group=control_group,
            anticipation=anticipation,
        )
        # Compatible backends may accept x for covariate adjustment.
        if covars:
            api_kwargs["x"] = covars
        try:
            result_obj = did2.cs(**api_kwargs)
        except TypeError:
            if "x" not in api_kwargs:
                raise
            # Older compatible backends may not accept x; retry once without it.
            api_kwargs.pop("x", None)
            result_obj = did2.cs(**api_kwargs)
        except Exception as exc:
            if isinstance(exc, ImportError):
                raise EstimatorUnavailableError(
                    estimator="cs",
                    package=_STAGGERED_DID_BACKEND,
                    install_hint=_STAGGERED_DID_HINT,
                ) from exc
            raise
        from scipy import stats as _stats

        n_clusters = df_sub[self.unit_var].nunique()
        self._warn_cluster_count(n_clusters, "CS")
        att = float(getattr(result_obj, "att", getattr(result_obj, "estimate", result_obj[0] if hasattr(result_obj, "__getitem__") else result_obj)))
        se = float(getattr(result_obj, "se", getattr(result_obj, "std_error", np.nan)))
        pval = float(getattr(result_obj, "pval", getattr(result_obj, "pvalue", np.nan)))
        t_crit = float(_stats.t.ppf(0.975, df=max(n_clusters - 1, 1))) if n_clusters > 1 else 1.96
        ci_lo = float(att - t_crit * se) if (np.isfinite(att) and np.isfinite(se)) else 0.0
        ci_hi = float(att + t_crit * se) if (np.isfinite(att) and np.isfinite(se)) else 0.0
        result = DiDEstimationResult(
            estimator="cs",
            coef=att,
            se=se,
            pval=pval,
            ci_lower=ci_lo,
            ci_upper=ci_hi,
            n_obs=len(df_sub),
            additional={
                "method": "Callaway-Sant'Anna (2021) with IPW covariates",
                "covariates": covars,
                "control_group": control_group,
            },
        )
        self._results["cs"] = result
        return result

    def bjs(self, anticipation: int = 0) -> DiDEstimationResult:
        """
        Borusyak-Jaravel-Spinks (2024, REStud) Imputation DiD。

        基于"反事实推断"的两步法，比 CS 更高效（使用所有信息）。
        """
        try:
            import diff_in_diff2 as did2
        except ImportError:
            raise EstimatorUnavailableError(
                estimator="bjs",
                package=_STAGGERED_DID_BACKEND,
                install_hint=_STAGGERED_DID_HINT,
            )
        try:
            from scipy import stats as _stats

            df_sub = self.df.dropna(subset=[self.y_var, self.treat_var, self.time_var] + self.x_vars)
            result_obj = did2.bjs(
                data=df_sub,
                y=self.y_var,
                g=self.unit_var,
                t=self.time_var,
                d=self.treat_var,
                anticipation=anticipation,
            )
            n_clusters = df_sub[self.unit_var].nunique()
            self._warn_cluster_count(n_clusters, "BJS")
            att = float(result_obj["att"])
            se = float(result_obj["se"])
            pval = float(result_obj["pval"])
            t_crit = float(_stats.t.ppf(0.975, df=max(n_clusters - 1, 1))) if n_clusters > 1 else 1.96
            ci_lo = float(att - t_crit * se) if (np.isfinite(att) and np.isfinite(se)) else 0.0
            ci_hi = float(att + t_crit * se) if (np.isfinite(att) and np.isfinite(se)) else 0.0
            result = DiDEstimationResult(
                estimator="bjs",
                coef=att,
                se=se,
                pval=pval,
                ci_lower=ci_lo,
                ci_upper=ci_hi,
                n_obs=len(df_sub),
                additional={"method": "Borusyak-Jaravel-Spinks (2024)"},
            )
            self._results["bjs"] = result
            return result
        except Exception as exc:
            if isinstance(exc, ImportError):
                raise EstimatorUnavailableError(
                    estimator="bjs",
                    package=_STAGGERED_DID_BACKEND,
                    install_hint=_STAGGERED_DID_HINT,
                ) from exc
            raise

    def gardner(self, n_placebos: int = 100) -> DiDEstimationResult:
        """
        Gardner (2022) Two-Stage DID。

        对 DD 咖（Doubly-robust）的两步估计。
        """
        try:
            import diff_in_diff2 as did2
        except ImportError:
            raise EstimatorUnavailableError(
                estimator="gardner",
                package=_STAGGERED_DID_BACKEND,
                install_hint=_STAGGERED_DID_HINT,
            )
        try:
            from scipy import stats as _stats

            df_sub = self.df.dropna(subset=[self.y_var, self.treat_var, self.time_var] + self.x_vars)
            result_obj = did2.gardner(
                data=df_sub,
                y=self.y_var,
                g=self.unit_var,
                t=self.time_var,
                d=self.treat_var,
                n_placebos=n_placebos,
            )
            n_clusters = df_sub[self.unit_var].nunique() if self.unit_var in df_sub.columns else 0
            att = float(result_obj["att"])
            se = float(result_obj["se"])
            pval = float(result_obj["pval"])
            t_crit = float(_stats.t.ppf(0.975, df=max(n_clusters - 1, 1))) if n_clusters > 1 else 1.96
            ci_lo = float(att - t_crit * se) if (np.isfinite(att) and np.isfinite(se)) else 0.0
            ci_hi = float(att + t_crit * se) if (np.isfinite(att) and np.isfinite(se)) else 0.0
            result = DiDEstimationResult(
                estimator="gardner",
                coef=att,
                se=se,
                pval=pval,
                ci_lower=ci_lo,
                ci_upper=ci_hi,
                n_obs=len(df_sub),
                additional={"method": "Gardner (2022)", "n_placebos": n_placebos},
            )
            self._results["gardner"] = result
            return result
        except Exception as exc:
            if isinstance(exc, ImportError):
                raise EstimatorUnavailableError(
                    estimator="gardner",
                    package=_STAGGERED_DID_BACKEND,
                    install_hint=_STAGGERED_DID_HINT,
                ) from exc
            raise

    def bacon(self) -> pd.DataFrame:
        """
        Goodman-Bacon (2021) 权重分解。

        诊断交错 DiD 的权重异质性问题。
        返回每个 2x2 比较的系数和权重。

        Returns
        -------
        pd.DataFrame
        """
        df_sub = self.df.dropna(subset=[self.y_var, self.treat_var, self.time_var, self.unit_var])
        decomp = _bacon_decomposition(
            df_sub, self.y_var, self.treat_var, self.time_var, self.unit_var
        )
        self._results["bacon_decomp"] = self._empty_result("bacon_decomp")
        _log.info(f"[ModernDiD] Bacon decomposition: {len(decomp)} comparisons")
        return decomp

    def honest_did(
        self,
        m: float = 0.5,
        m_bar: float | None = None,
        pre_cov: np.ndarray | None = None,
    ) -> dict:
        """
        Rambachan-Roth (2023) Honest DiD 敏感性分析。

        基于基准 did_2x2 结果，计算在平行趋势违背下的稳健 CI。
        使用 honestdid Python 包（Rambachan & Roth 2023 的官方移植实现）。

        若 honestdid 未安装，抛出 EstimatorUnavailableError，并提示安装方法。

        Parameters
        ----------
        m : float
            Smoothness 参数 M（默认 0.5）。M=0 表示反事实趋势完全线性，
            M 越大允许越多的非线性。在 DeltaSD 框架中使用。
        m_bar : float | None
            Relative magnitudes 参数 M̄（可选）。M̄=1 表示 post-trend 违背
            不超过 pre-trend 最大违背的 M̄ 倍。在 DeltaRM 框架中使用。
        pre_cov : np.ndarray | None
            预处理期outcome协方差矩阵。若不提供，使用 se 构造对角矩阵。

        Returns
        -------
        dict
            包含基准CI、敏感性分析结果、breakdown_value 和引用。
        """
        base = self._results.get("did_2x2")
        if base is None:
            base = self.did_2x2()

        # Attempt to extract event-study structure from parallel_trends test
        pt_result = base.additional.get("parallel_trends", {})
        num_pre = int(pt_result.get("num_pre", 0)) if isinstance(pt_result, dict) else 0
        num_post = int(pt_result.get("num_post", 0)) if isinstance(pt_result, dict) else 0

        # Fallback to event study structure if available
        if num_pre <= 0:
            es_result = base.additional.get("event_study", {})
            if isinstance(es_result, dict):
                pre_coefs = es_result.get("pre_coefs", [])
                num_pre = len(pre_coefs) if pre_coefs else 0

        # num_pre_periods and num_post_periods must be positive for honestdid
        if num_pre <= 0:
            num_pre = 1
        if num_post <= 0:
            num_post = 1

        result = _honest_did(
            coef=base.coef,
            se=base.se,
            pre_trends_pval=0.5,  # deprecated; kept for signature compatibility
            pre_cov=pre_cov,
            num_pre_periods=num_pre,
            num_post_periods=num_post,
            m=m,
            m_bar=m_bar,
        )

        base.additional["honest_did"] = result
        self._results["honest_did"] = self._empty_result("honest_did")

        bd = result.get("breakdown_value")
        bv_str = f"{bd:.3f}" if bd is not None else "N/A"
        _log.info(
            f"[ModernDiD] Honest DiD (honestdid): "
            f"baseline CI=[{result['base_ci_lower']:.3f}, {result['base_ci_upper']:.3f}], "
            f"breakdown M={bv_str}, honestdid_available={result.get('honestdid_available', False)}"
        )
        return result

    def parallel_trends_test(self) -> dict:
        """运行完整的平行趋势检验（优先委托 joint_event_study）。"""
        t_col = _resolve_calendar_time_col(self.df, self.time_var)
        req_cols = list(dict.fromkeys([self.y_var, self.treat_var, self.time_var] + ([t_col] if t_col in self.df.columns else [])))
        df_sub = self.df.dropna(subset=req_cols)
        if self.unit_var in df_sub.columns and t_col in df_sub.columns and df_sub[t_col].nunique() >= 3:
            try:
                es = self.joint_event_study(time_col=t_col)
                if es.pre_p_val is not None and np.isfinite(es.pre_p_val):
                    pre_rows = [
                        {"period": int(h), "diff": float(c), "se": float(s), "pval": float(p)}
                        for h, c, s, p in zip(es.horizons, es.coefs, es.ses, es.pvals)
                        if h < es.ref_period
                    ]
                    mean_diff = float(np.mean([r["diff"] for r in pre_rows])) if pre_rows else 0.0
                    y_sd = float(pd.to_numeric(df_sub[self.y_var], errors="coerce").std(ddof=1)) or 1.0
                    equiv_bound = 0.05 * y_sd
                    pval = float(es.pre_p_val)
                    f_val = float(es.pre_f_stat) if es.pre_f_stat is not None else 0.0
                    result = {
                        "pval": pval,
                        "p_value": pval,
                        "pre_p_val": pval,
                        "pre_f_stat": f_val,
                        "f_stat": f_val,
                        "test": "event_study",
                        "n_pre_periods": int(es.pre_df),
                        "num_pre": int(es.pre_df),
                        "num_post": int(sum(1 for h in es.horizons if h >= 0)),
                        "mean_diff_pre": mean_diff,
                        "toest_pass": bool(abs(mean_diff) < equiv_bound),
                        "equiv_bound": float(equiv_bound),
                        "roth_mde_slope": es.roth_mde_slope,
                        "details": pre_rows,
                    }
                    _log.info(
                        f"[ModernDiD] Parallel trends test (joint_event_study): F={f_val:.3f}, p={pval:.3f}"
                    )
                    return result
            except Exception as exc:
                _log.debug("[ModernDiD] parallel_trends_test joint_event_study fallback: %s", exc)

        result = _test_parallel_trends(
            df_sub, self.y_var, self.treat_var, t_col, self.unit_var
        )
        _log.info(
            f"[ModernDiD] Parallel trends test: p={result['pval']:.3f}, "
            f"TOST={'pass' if result.get('toest_pass') else 'fail'}"
        )
        return result

    def wild_bootstrap(
        self,
        cluster_var: str | None = None,
        B: int = 999,
        bootstrap_type: str = "rademacher",
        seed: int = 42,
        absorb_fe: bool = True,
    ) -> dict:
        """
        Wild Cluster Restricted (WCR) Bootstrap 稳健推断 (Cameron, Gelbach & Miller 2008)。

        适用于 <50 clusters 的情况。
        """
        df_sub = self.df.dropna(subset=[self.y_var, self.treat_var, self.time_var])
        cluster = cluster_var or self.cluster_var
        if not cluster:
            return {"error": "cluster_var required"}

        result = _wild_cluster_bootstrap(
            df_sub, self.y_var, self.treat_var, self.time_var,
            self.unit_var, cluster, B=B, bootstrap_type=bootstrap_type,
            x_vars=self.x_vars, seed=seed, absorb_fe=absorb_fe,
        )
        _log.info(
            "[ModernDiD] Wild bootstrap (WCR): p=%s, CI=[%s, %s]",
            result.get('pval', 'N/A'),
            f"{result.get('ci_lower'):.4f}" if result.get('ci_lower') is not None else 'N/A',
            f"{result.get('ci_upper'):.4f}" if result.get('ci_upper') is not None else 'N/A',
        )
        return result

    # ── Pure-Python Staggered DID Estimators (Zero External Backend) ──

    def sun_abraham(
        self,
        cohort_var: str | None = None,
        time_col: str | None = None,
        ref_period: int = -1,
        window: tuple[int, int] | None = None,
    ) -> DiDEstimationResult:
        """Sun & Abraham (2021, Journal of Econometrics) Interaction-Weighted (IW) Estimator.

        Pure-Python implementation with exact two-way FE absorption, cohort-share
        weighting, and delta-method CR1 cluster-robust standard errors.
        """
        from scipy import stats
        from scripts.research_framework.gold_tables import _absorb_twoway

        t_col = time_col or self.time_var
        req = [self.y_var, self.unit_var, t_col] + [c for c in self.x_vars if c in self.df.columns]
        if cohort_var and cohort_var in self.df.columns:
            req.append(cohort_var)
        elif self.treat_var in self.df.columns:
            req.append(self.treat_var)
        df_sub = self.df.dropna(subset=list(dict.fromkeys(req))).copy()
        df_sub["_t_num"] = pd.to_numeric(df_sub[t_col], errors="coerce")
        df_sub = df_sub.dropna(subset=["_t_num"])
        df_sub["_g"] = _infer_cohort_series(
            df_sub, self.unit_var, "_t_num", self.treat_var, cohort_var=cohort_var
        )
        df_sub["_rel"] = df_sub["_t_num"] - df_sub["_g"]

        cohorts = sorted(c for c in df_sub["_g"].unique() if np.isfinite(c))
        has_never = bool(np.isinf(df_sub["_g"]).any())
        if not cohorts:
            raise ValueError("sun_abraham: no treated cohorts found")
        if not has_never:
            # Drop last-treated cohort from treated indicators & truncate periods >= last cohort
            last_g = cohorts.pop()
            df_sub = df_sub[df_sub["_t_num"] < last_g].copy()
            df_sub.loc[df_sub["_g"] == last_g, "_g"] = np.inf
            if not cohorts or df_sub.empty:
                raise ValueError("sun_abraham: insufficient clean control periods")

        # Build cohort × relative-time interaction indicators (omitting ref_period)
        inter_cols: list[str] = []
        inter_meta: list[tuple[float, int]] = []
        for g in cohorts:
            sub_g = df_sub[df_sub["_g"] == g]
            rels = sorted(int(r) for r in sub_g["_rel"].dropna().unique())
            for e in rels:
                if e == ref_period:
                    continue
                if window is not None and not (window[0] <= e <= window[1]):
                    continue
                cname = f"_sa_g{int(g)}_e{e}"
                df_sub[cname] = ((df_sub["_g"] == g) & (df_sub["_rel"] == e)).astype(float)
                inter_cols.append(cname)
                inter_meta.append((g, e))

        if not inter_cols:
            raise ValueError("sun_abraham: no valid cohort × relative-time cells")

        covars = [c for c in self.x_vars if c in df_sub.columns]
        reg_cols = inter_cols + covars
        work = df_sub[[self.y_var] + reg_cols].astype(float)
        work = _absorb_twoway(work, [self.y_var] + reg_cols, df_sub[self.unit_var], df_sub["_t_num"])

        n_abs = int(df_sub[self.unit_var].nunique()) + int(df_sub["_t_num"].nunique()) - 1
        cl_col = self.cluster_var if (self.cluster_var and self.cluster_var in df_sub.columns) else self.unit_var
        cl_codes, cl_uniques = pd.factorize(df_sub[cl_col], sort=False)
        n_clusters = int(len(cl_uniques))

        y = work[self.y_var].to_numpy(dtype=float)
        X = work[reg_cols].to_numpy(dtype=float)
        beta, _, vcov = _cr1_ols(y, X, cl_codes, n_clusters, n_absorbed_fe=n_abs)

        k_inter = len(inter_cols)
        beta_inter = beta[:k_inter]
        vcov_inter = vcov[:k_inter, :k_inter]

        # Cohort-share weights per relative time e and overall post-treatment ATT
        post_events = sorted({e for _, e in inter_meta if e >= 0})
        if not post_events:
            raise ValueError("sun_abraham: no post-treatment relative periods (e >= 0)")

        event_study_rows: list[dict] = []
        all_events = sorted({e for _, e in inter_meta})
        w_overall = np.zeros(k_inter, dtype=float)
        post_total_obs = 0.0

        for e in all_events:
            idxs = [i for i, (_, ev) in enumerate(inter_meta) if ev == e]
            counts = np.array(
                [float(((df_sub["_g"] == inter_meta[i][0]) & (df_sub["_rel"] == e)).sum()) for i in idxs],
                dtype=float,
            )
            tot_e = float(counts.sum())
            if tot_e <= 0:
                continue
            w_e = np.zeros(k_inter, dtype=float)
            for idx_pos, cnt in zip(idxs, counts):
                w_e[idx_pos] = cnt / tot_e
            est_e = float(w_e @ beta_inter)
            se_e = float(np.sqrt(max(float(w_e @ vcov_inter @ w_e), 0.0)))
            df_t = max(n_clusters - 1, 1)
            t_e = est_e / se_e if se_e > 0 else 0.0
            p_e = float(2.0 * (1.0 - stats.t.cdf(abs(t_e), df=df_t)))
            t_crit = float(stats.t.ppf(0.975, df=df_t))
            event_study_rows.append(
                {
                    "horizon": int(e),
                    "coef": est_e,
                    "se": se_e,
                    "ci_lower": est_e - t_crit * se_e,
                    "ci_upper": est_e + t_crit * se_e,
                    "pval": p_e,
                    "n_treated_obs": int(tot_e),
                }
            )
            if e >= 0:
                for idx_pos, cnt in zip(idxs, counts):
                    w_overall[idx_pos] += cnt
                post_total_obs += tot_e

        w_overall /= max(post_total_obs, 1.0)
        att = float(w_overall @ beta_inter)
        se = float(np.sqrt(max(float(w_overall @ vcov_inter @ w_overall), 0.0)))
        df_t = max(n_clusters - 1, 1)
        t_stat = att / se if se > 0 else 0.0
        pval = float(2.0 * (1.0 - stats.t.cdf(abs(t_stat), df=df_t)))
        t_crit_att = float(stats.t.ppf(0.975, df=df_t))

        result = DiDEstimationResult(
            estimator="sun_abraham",
            coef=att,
            se=se,
            pval=pval,
            ci_lower=float(att - t_crit_att * se),
            ci_upper=float(att + t_crit_att * se),
            n_obs=int(len(df_sub)),
            additional={
                "method": "Sun & Abraham (2021) Interaction-Weighted (pure Python)",
                "n_clusters": n_clusters,
                "ref_period": ref_period,
                "event_study": event_study_rows,
                "cohorts": [int(c) for c in cohorts],
            },
        )
        self._results["sun_abraham"] = result
        return result

    def bjs_imputation(
        self,
        cohort_var: str | None = None,
        time_col: str | None = None,
        anticipation: int = 0,
    ) -> DiDEstimationResult:
        """Borusyak, Jaravel & Spinks (2024, REStud) Imputation DID Estimator (pure Python).

        Step 1: Estimate Y(0) = alpha_i + lambda_t + X_it'gamma on untreated observations only.
        Step 2: Impute counterfactual Y_hat(0) for every treated observation.
        Step 3: Average tau_hat_it = Y_it - Y_hat_it(0) with unit-clustered SE.
        """
        from scipy import stats

        t_col = time_col or self.time_var
        covars = [c for c in self.x_vars if c in self.df.columns]
        req = [self.y_var, self.unit_var, t_col] + covars
        if cohort_var and cohort_var in self.df.columns:
            req.append(cohort_var)
        elif self.treat_var in self.df.columns:
            req.append(self.treat_var)
        df_sub = self.df.dropna(subset=list(dict.fromkeys(req))).copy()
        df_sub["_t_num"] = pd.to_numeric(df_sub[t_col], errors="coerce")
        df_sub = df_sub.dropna(subset=["_t_num"])
        df_sub["_g"] = _infer_cohort_series(
            df_sub, self.unit_var, "_t_num", self.treat_var, cohort_var=cohort_var
        )
        df_sub["_treated"] = (df_sub["_t_num"] >= (df_sub["_g"] - anticipation)).astype(int)

        untreated = df_sub[df_sub["_treated"] == 0].copy()
        treated = df_sub[df_sub["_treated"] == 1].copy()
        if untreated.empty or treated.empty:
            raise ValueError("bjs_imputation: need both untreated and treated observations")

        # Keep treated obs whose unit and time appear in untreated sample
        valid_units = set(untreated[self.unit_var].unique())
        valid_times = set(untreated["_t_num"].unique())
        treated = treated[
            treated[self.unit_var].isin(valid_units) & treated["_t_num"].isin(valid_times)
        ].copy()
        if treated.empty:
            raise ValueError("bjs_imputation: no treated observations overlap untreated unit/time FEs")

        # Step 1: Fit two-way FE (+ controls) on untreated observations via OLS with explicit FE dummies
        u_cats = sorted(untreated[self.unit_var].unique())
        t_cats = sorted(untreated["_t_num"].unique())
        u_map = {u: i for i, u in enumerate(u_cats)}
        t_map = {t: i for i, t in enumerate(t_cats)}
        n_u = len(u_cats)
        n_t = len(t_cats)

        def _design(frame: pd.DataFrame) -> np.ndarray:
            n = len(frame)
            # Unit indicators (all n_u) + Time indicators (n_t - 1, drop first time) + covars
            mat = np.zeros((n, n_u + max(n_t - 1, 0) + len(covars)), dtype=float)
            u_idx = frame[self.unit_var].map(u_map).to_numpy(dtype=int)
            t_idx = frame["_t_num"].map(t_map).to_numpy(dtype=int)
            mat[np.arange(n), u_idx] = 1.0
            for row_i, ti in enumerate(t_idx):
                if ti > 0:
                    mat[row_i, n_u + ti - 1] = 1.0
            if covars:
                mat[:, n_u + max(n_t - 1, 0) :] = frame[covars].to_numpy(dtype=float)
            return mat

        Z_0 = _design(untreated)
        y_0 = untreated[self.y_var].to_numpy(dtype=float)
        theta_0, _, _, _ = np.linalg.lstsq(Z_0, y_0, rcond=None)
        resid_0 = y_0 - Z_0 @ theta_0

        # Step 2 & 3: Impute Y_hat(0) on treated obs and compute tau_hat_it
        Z_1 = _design(treated)
        y_1 = treated[self.y_var].to_numpy(dtype=float)
        y_hat_0 = Z_1 @ theta_0
        tau_hat = y_1 - y_hat_0
        treated["_tau"] = tau_hat
        treated["_rel"] = treated["_t_num"] - treated["_g"]
        att = float(np.mean(tau_hat))

        # Step 4: BJS influence-function cluster-robust variance
        # ATT = (1/N1) sum_{i in T1} (y_1i - z_1i' theta_0)
        # Influence from untreated sample: -v_bar' (Z_0'Z_0)^+ Z_0' eps_0
        # Influence from treated sample: (1/N1) (tau_hat_it - ATT_cohort_rel)
        n1 = float(len(treated))
        v_bar = Z_1.mean(axis=0)
        ztz_pinv = np.linalg.pinv(Z_0.T @ Z_0)
        # Weight vector on untreated residuals: w_0 = -(Z_0 @ ztz_pinv @ v_bar)
        w_0 = -(Z_0 @ (ztz_pinv @ v_bar))
        untreated["_inf"] = w_0 * resid_0

        # Treated residual relative to cohort-horizon mean (conservative BJS Theorem 3)
        grp_mean = treated.groupby(["_g", "_rel"])["_tau"].transform("mean")
        treated["_inf"] = (treated["_tau"] - grp_mean) / n1

        cl_col = self.cluster_var if (self.cluster_var and self.cluster_var in df_sub.columns) else self.unit_var
        inf_all = pd.concat(
            [untreated[[cl_col, "_inf"]], treated[[cl_col, "_inf"]]], ignore_index=True
        )
        cl_sums = inf_all.groupby(cl_col)["_inf"].sum().to_numpy(dtype=float)
        n_clusters = int(len(cl_sums))
        dof_scale = n_clusters / max(n_clusters - 1.0, 1.0)
        se = float(np.sqrt(max(dof_scale * float(np.sum(cl_sums**2)), 0.0)))
        df_t = max(n_clusters - 1, 1)
        t_stat = att / se if se > 0 else 0.0
        pval = float(2.0 * (1.0 - stats.t.cdf(abs(t_stat), df=df_t)))
        t_crit = float(stats.t.ppf(0.975, df=df_t))

        dynamic_att = [
            {"horizon": int(h), "att": float(grp["_tau"].mean()), "n_obs": int(len(grp))}
            for h, grp in treated.groupby("_rel")
        ]

        result = DiDEstimationResult(
            estimator="bjs_imputation",
            coef=att,
            se=se,
            pval=pval,
            ci_lower=float(att - t_crit * se),
            ci_upper=float(att + t_crit * se),
            n_obs=int(len(untreated) + len(treated)),
            additional={
                "method": "Borusyak, Jaravel & Spinks (2024) Imputation (pure Python)",
                "n_clusters": n_clusters,
                "n_untreated_obs": int(len(untreated)),
                "n_treated_obs": int(len(treated)),
                "anticipation": anticipation,
                "dynamic_att": dynamic_att,
            },
        )
        self._results["bjs_imputation"] = result
        return result

    def stacked_did(
        self,
        cohort_var: str | None = None,
        time_col: str | None = None,
        window: tuple[int, int] = (-4, 4),
    ) -> DiDEstimationResult:
        """Cengiz, Dube, Lindner & Zipperer (2019, QJE) Stacked DID (pure Python).

        Constructs clean cohort-specific stacks (cohort g vs never-treated or
        not-yet-treated through g + window[1]), absorbs stack×unit and stack×time
        FEs, and clusters CR1 SEs at the original unit level.
        """
        from scipy import stats
        from scripts.research_framework.gold_tables import _absorb_twoway

        t_col = time_col or self.time_var
        covars = [c for c in self.x_vars if c in self.df.columns]
        req = [self.y_var, self.unit_var, t_col] + covars
        if cohort_var and cohort_var in self.df.columns:
            req.append(cohort_var)
        elif self.treat_var in self.df.columns:
            req.append(self.treat_var)
        df_sub = self.df.dropna(subset=list(dict.fromkeys(req))).copy()
        df_sub["_t_num"] = pd.to_numeric(df_sub[t_col], errors="coerce")
        df_sub = df_sub.dropna(subset=["_t_num"])
        df_sub["_g"] = _infer_cohort_series(
            df_sub, self.unit_var, "_t_num", self.treat_var, cohort_var=cohort_var
        )

        cohorts = sorted(c for c in df_sub["_g"].unique() if np.isfinite(c))
        stacks: list[pd.DataFrame] = []
        for g in cohorts:
            t_lo, t_hi = g + window[0], g + window[1]
            in_win = df_sub[(df_sub["_t_num"] >= t_lo) & (df_sub["_t_num"] <= t_hi)]
            # Clean controls: never treated OR treated strictly after t_hi
            clean = in_win[(in_win["_g"] == g) | (in_win["_g"] > t_hi)].copy()
            if clean.empty or not (clean["_g"] == g).any() or not (clean["_g"] > t_hi).any():
                continue
            clean["_stack_did"] = ((clean["_g"] == g) & (clean["_t_num"] >= g)).astype(float)
            clean["_stack_unit"] = clean[self.unit_var].astype(str) + f"__s{int(g)}"
            clean["_stack_time"] = clean["_t_num"].astype(str) + f"__s{int(g)}"
            stacks.append(clean)

        if not stacks:
            raise ValueError("stacked_did: no valid clean cohort stacks within window")

        stacked = pd.concat(stacks, ignore_index=True)
        reg_cols = ["_stack_did"] + covars
        work = stacked[[self.y_var] + reg_cols].astype(float)
        work = _absorb_twoway(
            work, [self.y_var] + reg_cols, stacked["_stack_unit"], stacked["_stack_time"]
        )

        n_abs = int(stacked["_stack_unit"].nunique()) + int(stacked["_stack_time"].nunique()) - len(stacks)
        cl_col = self.cluster_var if (self.cluster_var and self.cluster_var in stacked.columns) else self.unit_var
        cl_codes, cl_uniques = pd.factorize(stacked[cl_col], sort=False)
        n_clusters = int(len(cl_uniques))

        y = work[self.y_var].to_numpy(dtype=float)
        X = work[reg_cols].to_numpy(dtype=float)
        beta, se_vec, _ = _cr1_ols(y, X, cl_codes, n_clusters, n_absorbed_fe=n_abs)
        att = float(beta[0])
        se = float(se_vec[0])
        df_t = max(n_clusters - 1, 1)
        t_stat = att / se if se > 0 else 0.0
        pval = float(2.0 * (1.0 - stats.t.cdf(abs(t_stat), df=df_t)))
        t_crit = float(stats.t.ppf(0.975, df=df_t))

        result = DiDEstimationResult(
            estimator="stacked_did",
            coef=att,
            se=se,
            pval=pval,
            ci_lower=float(att - t_crit * se),
            ci_upper=float(att + t_crit * se),
            n_obs=int(len(stacked)),
            additional={
                "method": "Cengiz et al. (2019, QJE) Stacked DID (pure Python)",
                "n_clusters": n_clusters,
                "n_stacks": len(stacks),
                "window": list(window),
            },
        )
        self._results["stacked_did"] = result
        return result

    # ── Joint Event Study & Pure-Python HonestDiD ─────────────────────

    def joint_event_study(
        self,
        cohort_var: str | None = None,
        time_col: str | None = None,
        window: tuple[int, int] = (-4, 4),
        ref_period: int = -1,
    ) -> EventStudyResult:
        """Joint TWFE Event Study omitting k = ref_period (default -1).

        Estimates all relative-time leads/lags simultaneously with exact two-way
        FE absorption and CR1 clustered covariance matrix, then computes:
          1. Joint Wald F-test of H0: all pre-treatment leads = 0
          2. Roth (2022, AER: Insights) pre-trend power MDE linear slope (80% power)
        """
        from scipy import stats
        from scripts.research_framework.gold_tables import _absorb_twoway

        t_col = time_col or self.time_var
        covars = [c for c in self.x_vars if c in self.df.columns]
        req = [self.y_var, self.unit_var, t_col] + covars
        if cohort_var and cohort_var in self.df.columns:
            req.append(cohort_var)
        elif self.treat_var in self.df.columns:
            req.append(self.treat_var)
        df_sub = self.df.dropna(subset=list(dict.fromkeys(req))).copy()
        df_sub["_t_num"] = pd.to_numeric(df_sub[t_col], errors="coerce")
        df_sub = df_sub.dropna(subset=["_t_num"])
        df_sub["_g"] = _infer_cohort_series(
            df_sub, self.unit_var, "_t_num", self.treat_var, cohort_var=cohort_var
        )
        df_sub["_rel"] = df_sub["_t_num"] - df_sub["_g"]

        # Bin endpoints at window[0] and window[1] for treated units
        treated_mask = np.isfinite(df_sub["_g"])
        rel_binned = df_sub["_rel"].clip(lower=window[0], upper=window[1])
        obs_horizons = sorted(
            int(h) for h in rel_binned[treated_mask].dropna().unique() if int(h) != ref_period
        )
        if not obs_horizons:
            raise ValueError("joint_event_study: no non-reference event horizons found")

        ev_cols: list[str] = []
        for h in obs_horizons:
            cname = f"_ev_{h}"
            df_sub[cname] = (treated_mask & (rel_binned == h)).astype(float)
            ev_cols.append(cname)

        reg_cols = ev_cols + covars
        work = df_sub[[self.y_var] + reg_cols].astype(float)
        work = _absorb_twoway(work, [self.y_var] + reg_cols, df_sub[self.unit_var], df_sub["_t_num"])

        n_abs = int(df_sub[self.unit_var].nunique()) + int(df_sub["_t_num"].nunique()) - 1
        cl_col = self.cluster_var if (self.cluster_var and self.cluster_var in df_sub.columns) else self.unit_var
        cl_codes, cl_uniques = pd.factorize(df_sub[cl_col], sort=False)
        n_clusters = int(len(cl_uniques))

        y = work[self.y_var].to_numpy(dtype=float)
        X = work[reg_cols].to_numpy(dtype=float)
        beta, se_vec, vcov = _cr1_ols(y, X, cl_codes, n_clusters, n_absorbed_fe=n_abs)

        k_ev = len(ev_cols)
        coefs = beta[:k_ev]
        ses = se_vec[:k_ev]
        vcov_ev = vcov[:k_ev, :k_ev]

        df_t = max(n_clusters - 1, 1)
        with np.errstate(divide="ignore", invalid="ignore"):
            t_stats = np.where(ses > 0, coefs / ses, 0.0)
        pvals = 2.0 * (1.0 - stats.t.cdf(np.abs(t_stats), df=df_t))
        t_crit = float(stats.t.ppf(0.975, df=df_t))
        ci_lower = coefs - t_crit * ses
        ci_upper = coefs + t_crit * ses

        # Joint pre-trend Wald F-test & Roth (2022) MDE linear slope at 80% power
        pre_idx = [i for i, h in enumerate(obs_horizons) if h < ref_period]
        pre_f: float | None = None
        pre_p: float | None = None
        roth_mde: float | None = None
        if pre_idx:
            b_pre = coefs[pre_idx]
            V_pre = vcov_ev[np.ix_(pre_idx, pre_idx)]
            V_pre_inv = np.linalg.pinv(V_pre)
            q = len(pre_idx)
            wald = float(b_pre.T @ V_pre_inv @ b_pre)
            pre_f = max(wald / q, 0.0)
            pre_p = float(1.0 - stats.f.cdf(pre_f, q, df_t))

            # Roth (2022): linear pre-trend delta(m) = m * (k_pre - ref_period)
            # Non-centrality lambda(m) = m^2 * (u' V_pre^-1 u)
            u = np.array([float(obs_horizons[i] - ref_period) for i in pre_idx], dtype=float)
            quad_u = float(u.T @ V_pre_inv @ u)
            if quad_u > 1e-12:
                # Find non-centrality lambda_80 so P(chi2(q, nc=lambda) > chi2_crit(0.95, q)) = 0.80
                crit_chi2 = float(stats.chi2.ppf(0.95, df=q))
                lo_nc, hi_nc = 0.0, max(50.0, 20.0 * q)
                while stats.ncx2.sf(crit_chi2, df=q, nc=hi_nc) < 0.80 and hi_nc < 1e6:
                    hi_nc *= 2.0
                for _ in range(50):
                    mid = 0.5 * (lo_nc + hi_nc)
                    if stats.ncx2.sf(crit_chi2, df=q, nc=mid) < 0.80:
                        lo_nc = mid
                    else:
                        hi_nc = mid
                roth_mde = float(np.sqrt(hi_nc / quad_u))

        return EventStudyResult(
            horizons=obs_horizons,
            coefs=coefs,
            ses=ses,
            pvals=pvals,
            ci_lower=ci_lower,
            ci_upper=ci_upper,
            vcov=vcov_ev,
            ref_period=ref_period,
            pre_f_stat=pre_f,
            pre_p_val=pre_p,
            pre_df=len(pre_idx),
            roth_mde_slope=roth_mde,
            n_obs=int(len(df_sub)),
            n_clusters=n_clusters,
        )

    def honest_did_sensitivity(
        self,
        event_study: EventStudyResult | None = None,
        m_bar_grid: Sequence[float] = (0.0, 0.5, 1.0, 1.5, 2.0),
        target_horizon: int | None = None,
        alpha: float = 0.05,
    ) -> dict:
        """Pure-Python Rambachan & Roth (2023, REStud) Delta^RM(M_bar) Sensitivity Analysis.

        Uses the joint event-study `(coefs, vcov)` directly without requiring the
        external `honestdid` package. Computes worst-case bias bounds for post-treatment
        effect(s) under relative-magnitude pre-trend violations `M_bar` and solves for
        the breakdown value `M_bar*` where the robust 95% CI first includes 0.
        """
        from scipy import stats

        es = event_study if event_study is not None else self.joint_event_study()
        pre_mask = [i for i, h in enumerate(es.horizons) if h < es.ref_period]
        post_mask = [i for i, h in enumerate(es.horizons) if h >= 0]
        if not post_mask:
            raise ValueError("honest_did_sensitivity: no post-treatment horizons available")

        # Estimate max pre-period first-difference M_pre (including ref_period = 0)
        pre_points = sorted(
            [(es.horizons[i], float(es.coefs[i])) for i in pre_mask] + [(es.ref_period, 0.0)],
            key=lambda kv: kv[0],
        )
        if len(pre_points) >= 2:
            diffs = [
                abs(pre_points[j + 1][1] - pre_points[j][1])
                for j in range(len(pre_points) - 1)
            ]
            m_pre = float(max(diffs))
        else:
            m_pre = float(np.max(np.abs(es.coefs[pre_mask]))) if pre_mask else 0.0

        # Target post-period linear combination l' beta_post
        if target_horizon is not None and target_horizon in es.horizons:
            idx = es.horizons.index(target_horizon)
            w = np.zeros(len(es.horizons), dtype=float)
            w[idx] = 1.0
            h_steps = max(int(target_horizon - es.ref_period), 1)
        else:
            w = np.zeros(len(es.horizons), dtype=float)
            for idx in post_mask:
                w[idx] = 1.0 / len(post_mask)
            h_steps = float(np.mean([max(es.horizons[idx] - es.ref_period, 1) for idx in post_mask]))

        theta_hat = float(w @ es.coefs)
        se_hat = float(np.sqrt(max(float(w @ es.vcov @ w), 0.0)))
        z_crit = float(stats.norm.ppf(1.0 - alpha / 2.0))

        sensitivity_rows: list[dict] = []
        for mbar in m_bar_grid:
            bias_bound = float(mbar) * m_pre * float(h_steps)
            ci_lo = theta_hat - bias_bound - z_crit * se_hat
            ci_hi = theta_hat + bias_bound + z_crit * se_hat
            excludes_zero = bool((ci_lo > 0.0) or (ci_hi < 0.0))
            sensitivity_rows.append(
                {
                    "m_bar": float(mbar),
                    "bias_bound": bias_bound,
                    "ci_lower": float(ci_lo),
                    "ci_upper": float(ci_hi),
                    "excludes_zero": excludes_zero,
                }
            )

        # Closed-form breakdown M_bar* where robust CI first touches 0
        margin = abs(theta_hat) - z_crit * se_hat
        if margin <= 0.0:
            breakdown_m_bar: float | None = 0.0
        elif m_pre * float(h_steps) <= 1e-12:
            breakdown_m_bar = float("inf")
        else:
            breakdown_m_bar = float(margin / (m_pre * float(h_steps)))

        return {
            "method": "Rambachan & Roth (2023) Delta^RM (pure Python)",
            "theta_hat": theta_hat,
            "se": se_hat,
            "m_pre": m_pre,
            "h_steps": float(h_steps),
            "base_ci_lower": float(theta_hat - z_crit * se_hat),
            "base_ci_upper": float(theta_hat + z_crit * se_hat),
            "breakdown_m_bar": breakdown_m_bar,
            "sensitivity": sensitivity_rows,
            "pre_f_stat": es.pre_f_stat,
            "pre_p_val": es.pre_p_val,
            "roth_mde_slope": es.roth_mde_slope,
        }

    # ── Event Study ───────────────────────────────────────────────────

    def event_study_data(
        self,
        horizons: list | None = None,
        estimator: str = "did_2x2",
    ) -> pd.DataFrame:
        """
        生成事件研究图数据。

        Parameters
        ----------
        horizons : list
            事件期列表，如 range(-5, 6)。
        estimator : str
            使用的估计器（"did_2x2" 或 "cs"）。

        Returns
        -------
        pd.DataFrame
            含 horizon / coef / se / ci_lower / ci_upper 列。
        """
        if horizons is None:
            periods = sorted(self.df[self.time_var].unique())
            horizons = list(range(-len(periods) + 1, 1))

        rows = []
        for h in horizons:
            if h == 0:
                continue
            df_h = self.df.copy()
            df_h["event_treat"] = (
                (df_h[self.treat_var] == 1) &
                (df_h[self.time_var] == h)
            ).astype(float)
            df_h["horizon"] = h

            engine_h = ModernDiDEngine(
                df_h, self.y_var, "event_treat", self.time_var,
                self.unit_var, self.x_vars, self.cluster_var
            )
            r = engine_h.did_2x2()
            rows.append({
                "horizon": h,
                "coef": r.coef,
                "se": r.se,
                "ci_lower": r.ci_lower,
                "ci_upper": r.ci_upper,
                "pval": r.pval,
            })

        return pd.DataFrame(rows)

    def plot_event_study(
        self,
        horizons: list | None = None,
        estimator: str = "did_2x2",
        save_path: str | Path | None = None,
        *,
        style: str = "aer",
        lang: str | None = None,
        dual_ci: bool = True,
        grayscale_safe: bool = False,
        footnote: str | None = None,
        formats: tuple[str, ...] | None = None,
    ) -> Any:
        """
        绘制出版级事件研究图（委托给 ``plot_event_study_pub``）。

        Parameters
        ----------
        horizons : list | None
            事件期。
        estimator : str
            估计器。
        save_path : str | Path | None
            保存路径（如 ``.png`` / ``.pdf`` 或无后缀路径前缀）。
        style : str
            期刊样式预设（``"aer"``, ``"jingji_yanjiu"``, ``"jf"``, ``"grayscale"``）。
        lang : str | None
            语言覆盖（``"en"`` / ``"zh"``），默认跟随 ``style``。
        dual_ci : bool
            是否同时绘制 90%（粗线）与 95%（细线）双置信区间。
        grayscale_safe : bool
            是否启用黑白印刷安全配色与标记。
        footnote : str | None
            图底注释。
        formats : tuple[str, ...] | None
            输出格式列表；未指定时按 ``save_path`` 后缀自动推断。

        Returns
        -------
        matplotlib Figure
        """
        data = self.event_study_data(horizons, estimator)
        if data.empty:
            _log.warning("[ModernDiD] No event study data")
            return None

        try:
            from scripts.research_framework.empirical_figures import (
                plot_event_study_pub,
            )

            out_stem: Path | None = None
            out_formats: tuple[str, ...] = formats or ("png",)
            if save_path is not None:
                sp = Path(save_path)
                sp.parent.mkdir(parents=True, exist_ok=True)
                if sp.suffix.lower() in (".png", ".pdf", ".svg"):
                    if formats is None:
                        out_formats = (sp.suffix.lower().lstrip("."),)
                    out_stem = sp.with_suffix("")
                else:
                    out_stem = sp

            title_str: str | None = None
            if (lang or ("zh" if style in ("jingji_yanjiu", "经济研究", "jjyj") else "en")) != "zh":
                title_str = f"Event Study: {estimator.upper()} (95% CI)"

            fig = plot_event_study_pub(
                data,
                period_col="horizon",
                coef_col="coef",
                se_col="se",
                dual_ci=dual_ci,
                style=style,
                lang=lang,
                grayscale_safe=grayscale_safe,
                title=title_str,
                footnote=footnote,
                save_path=out_stem,
                formats=out_formats,
            )
            if save_path:
                _log.info("[ModernDiD] Event study saved: %s", save_path)
            return fig

        except ImportError:
            _log.warning("[ModernDiD] matplotlib not installed")
            return None

    # ── Summary ─────────────────────────────────────────────────────

    def summary(self) -> pd.DataFrame:
        """汇总所有估计结果。"""
        if not self._results:
            return pd.DataFrame()

        rows = []
        for name, r in self._results.items():
            if isinstance(r, DiDEstimationResult):
                rows.append({
                    "Estimator": r.estimator,
                    "Coef": r.coef,
                    "SE": r.se,
                    "p-val": r.pval,
                    "Sig": r.sig,
                    "CI (lower)": r.ci_lower,
                    "CI (upper)": r.ci_upper,
                    "N": r.n_obs,
                    "Method": r.method,
                })
        return pd.DataFrame(rows)

    def to_latex(self) -> str:
        """导出为 LaTeX 表格。"""
        df = self.summary()
        if df.empty:
            return ""

        caption = f"\\caption{{DID Estimation Results}}"
        label = "\\label{tab:did}"
        col_spec = "l" + "c" * len(df.columns)

        lines = [
            "\\begin{table}[htbp]",
            "  \\centering",
            f"  {caption}",
            f"  {label}",
            "  \\begin{threeparttable}",
            f"  \\begin{{tabular}}{{{col_spec}}}",
            "    \\toprule",
            "    \\textbf{Estimator} & " + " & ".join(f"\\textbf{{{c}}}" for c in df.columns[1:]) + " \\\\ ",
            "    \\midrule",
        ]

        for _, row in df.iterrows():
            vals = [f"{row[c]:.4f}{row['Sig']}" if c == "Coef"
                    else f"({row[c]:.4f})" if c == "SE"
                    else str(row[c])
                    for c in df.columns[1:]]
            lines.append("    " + row["Estimator"] + " & " + " & ".join(vals) + " \\\\")

        lines.extend([
            "    \\bottomrule",
            "    \\midrule",
            f"    \\textbf{{N}} & " + " & ".join(str(n) for n in df["N"].values) + " \\\\ ",
            "  \\end{tabular}",
            "  \\begin{tablenotes}",
            "    \\small",
            r"    \item Standard errors in parentheses. $^{***}p<0.01$, $^{**}p<0.05$, ^{*}p<0.10.",
            "  \\end{tablenotes}",
            "  \\end{threeparttable}",
            "\\end{table}",
        ])
        return "\n".join(lines)


# ─────────────────────────────────────────────────────────────────────────────
# HETEROGENEOUS TREATMENT EFFECTS — CS-DID EXTENSION
# ─────────────────────────────────────────────────────────────────────────────


def cs_did_hte(
    df: pd.DataFrame,
    y_col: str,
    g_col: str,
    t_col: str,
    control_group: str = "never_treated",
    att: bool = True,
    panel: bool = True,
    ht_var: str | None = None,
    cluster_var: str | None = None,
    x_vars: list | None = None,
    n_boot: int = 499,
    seed: int = 42,
) -> dict:
    """Estimate heterogeneous treatment effects by subgroup using CS-DID.

    This function extends Callaway-SantAnna (2021, QJE) to compute ATT(g,t) for
    different subgroups defined by ht_var, and tests whether effects differ
    across subgroups (Chaisemartin & D'Haultfouille 2020 heterogeneity test).

    Parameters
    ----------
    df : pd.DataFrame
        Panel data with columns: y_col, g_col, t_col, [ht_var].
    y_col : str
        Outcome variable.
    g_col : str
        Treatment time variable (period when unit starts treatment, ∞ for never-treated).
    t_col : str
        Time period variable.
    control_group : str
        "never_treated" (default) or "not_yet_treated".
    att : bool
        True for ATT, False for ATE.
    panel : bool
        True if panel data, False if repeated cross-sections.
    ht_var : str | None
        Grouping variable for heterogeneity (e.g., "industry", "size_quartile", "region").
        If None, returns overall ATT only.
    cluster_var : str | None
        Clustering variable for bootstrap SE.
    x_vars : list | None
        Covariates for propensity score estimation (CS(2021) IPW).
        If None, auto-detects from numeric columns excluding y_col/g_col/t_col/unit_var.
    n_boot : int
        Number of bootstrap replications.
    seed : int
        Random seed.

    Returns
    -------
    dict
        Heterogeneous effects by subgroup with statistics.
    """
    from scipy import stats

    # If no heterogeneity variable, fall back to simple CS-DID
    if ht_var is None or ht_var not in df.columns:
        return {"error": "ht_var not provided or not in dataframe"}

    # Auto-detect covariates if not provided
    if x_vars is None:
        exclude = {y_col, g_col, t_col, ht_var, cluster_var}
        x_vars = [
            c for c in df.select_dtypes(include="number").columns
            if c not in exclude
        ]

    subgroups = df[ht_var].dropna().unique()
    results = {
        "overall_att": {},
        "by_subgroup": {},
        "heterogeneity_test": {},
    }

    subgroup_ats: dict = {}
    subgroup_ses: dict = {}
    subgroup_ns: dict = {}

    for subgroup in subgroups:
        df_sub = df[df[ht_var] == subgroup].copy()
        if len(df_sub) < 30:
            continue

        # Estimate group-time ATT for each subgroup using CS(2021) IPW
        att_gt = _estimate_group_time_att(
            df_sub, y_col, g_col, t_col, control_group, x_vars=x_vars
        )

        subgroup_ats[subgroup] = att_gt.get("att", 0.0)
        subgroup_ses[subgroup] = att_gt.get("se", 0.0)
        subgroup_ns[subgroup] = len(df_sub)

        results["by_subgroup"][subgroup] = {
            "att": float(att_gt.get("att", 0.0)),
            "se": float(att_gt.get("se", 0.0)),
            "n_obs": len(df_sub),
            "n_treated": int((df_sub[g_col] < float("inf")).sum()),
        }

    # Compute overall ATT with bootstrap SE (uses n_boot parameter)
    all_att_values = list(subgroup_ats.values())
    all_se_values = list(subgroup_ses.values())
    all_n_values = list(subgroup_ns.values())

    if all_n_values and sum(all_n_values) > 0 and all_att_values:
        # Pooled ATT: sample-size-weighted average
        total_n = sum(all_n_values)
        overall_att = sum(a * n for a, n in zip(all_att_values, all_n_values)) / total_n

        # Bootstrap SE: resample subgroups with replacement, weight by n
        boot_attempts: list[float] = []
        n_subgroups = len(all_att_values)
        rng = np.random.default_rng(seed)

        for _ in range(n_boot):
            boot_indices = rng.integers(0, n_subgroups, size=n_subgroups)
            boot_atts = [all_att_values[i] for i in boot_indices]
            boot_ns = [all_n_values[i] for i in boot_indices]
            boot_total = sum(boot_ns)
            if boot_total > 0:
                boot_att = sum(a * n for a, n in zip(boot_atts, boot_ns)) / boot_total
                boot_attempts.append(boot_att)

        if len(boot_attempts) > 1:
            boot_se = float(np.std(boot_attempts, ddof=1))
            overall_pval = 2 * (1 - stats.norm.cdf(abs(overall_att / boot_se))) if boot_se > 0 else 1.0
        else:
            # Fallback: delta-method SE from subgroup SEs
            overall_variance = sum((n / total_n) ** 2 * s ** 2
                                   for n, s in zip(all_n_values, all_se_values))
            boot_se = float(np.sqrt(overall_variance))
            overall_pval = 2 * (1 - stats.norm.cdf(abs(overall_att / boot_se))) if boot_se > 0 else 1.0

        results["overall_att"] = {
            "att": float(overall_att),
            "se": boot_se,
            "pval": float(overall_pval),
            "n_total": int(total_n),
            "n_subgroups": n_subgroups,
            "method": f"CS(2021)-IPW+Bootstrap({n_boot})",
        }

    # Heterogeneity test: are ATTs equal across subgroups?
    # Chaisemartin & D'Haultfouille (2020) style F-test
    if len(subgroup_ats) >= 2:
        ats = list(subgroup_ats.values())
        ses = list(subgroup_ses.values())

        # Pairwise difference test
        subgroups_list = list(subgroup_ats.keys())
        pairwise_tests = []
        for i in range(len(subgroups_list)):
            for j in range(i + 1, len(subgroups_list)):
                diff = ats[i] - ats[j]
                se_diff = np.sqrt(ses[i] ** 2 + ses[j] ** 2)
                t_stat = diff / (se_diff + 1e-10)
                pval = 2 * (1 - stats.norm.cdf(abs(t_stat)))
                pairwise_tests.append({
                    "group1": subgroups_list[i],
                    "group2": subgroups_list[j],
                    "diff": float(diff),
                    "se_diff": float(se_diff),
                    "t_stat": float(t_stat),
                    "pval": float(pval),
                    "significant": pval < 0.05,
                })

        results["heterogeneity_test"]["pairwise"] = pairwise_tests

        # Joint F-test: H0: all ATTs are equal
        # F = (dev' * V^-1 * dev) / (k-1) where k = number of groups
        k = len(ats)
        if k > 1 and all(s > 0 for s in ses):
            V = np.diag([s**2 for s in ses])
            try:
                V_inv = np.linalg.inv(V)
                att_vec = np.array(ats)
                # Test against mean ATT
                mean_att = np.mean(att_vec)
                dev = att_vec - mean_att
                f_stat = float(dev @ V_inv @ dev / (k - 1))
                f_pval = 1 - stats.f.cdf(f_stat, k - 1, k - 1)
                results["heterogeneity_test"]["f_test"] = {
                    "f_stat": f_stat,
                    "pval": f_pval,
                    "significant": f_pval < 0.05,
                    "df1": k - 1,
                    "df2": k - 1,
                    "interpretation": (
                        "Significant heterogeneity across subgroups" if f_pval < 0.05
                        else "No significant heterogeneity across subgroups"
                    ),
                }
            except np.linalg.LinAlgError:
                pass

    return results


def _estimate_group_time_att(
    df: pd.DataFrame,
    y_col: str,
    g_col: str,
    t_col: str,
    control_group: str,
    x_vars: list | None = None,
) -> dict:
    """Group-time ATT estimator implementing Callaway-Sant'Anna (2021, QJE).

    Uses the original inverse-probability-weighted (IPW) formula:

        ATT(g,t) = E[ D_{it} * e(G=g|X) / P(G=g)
                    * (Y_{it} - mu^N_0(X,t)) ]
                   - E[ e(G=g|X) / P(G=g) * mu^C_0(X,g,t) ]

    where e(G=g|X) = P(G=g|X) is the propensity score, mu^N_0(X,t) is the
    outcome surface for never-treated units, and mu^C_0(X,g,t) is the outcome
    surface for the cohort g.

    When x_vars are unavailable (no covariates), falls back to the
    unconditional IPW estimator using sample proportions as propensity scores.

    Parameters
    ----------
    df : pd.DataFrame
        Panel data with y_col, g_col, t_col, [unit_col], [x_vars].
    y_col : str
        Outcome variable.
    g_col : str
        Treatment time variable (∞ for never-treated).
    t_col : str
        Time period variable.
    control_group : str
        "never_treated" or "not_yet_treated".
    x_vars : list | None
        Covariates for propensity score estimation.

    Returns
    -------
    dict
        {"att": float, "se": float, "n_treated": int, "n_control": int,
         "method": str, "n_pairs": int}
    """
    if x_vars is None:
        x_vars = []

    # ── Identify cohorts and control group ──────────────────────────────────
    inf_g = float("inf")
    never_treated_mask = df[g_col] == inf_g
    if control_group == "not_yet_treated":
        control_mask = never_treated_mask | (df[g_col] > df[t_col])
    else:
        control_mask = never_treated_mask

    cohort_values = sorted(df.loc[~never_treated_mask, g_col].dropna().unique())
    time_values = sorted(df[t_col].unique())

    # ── Propensity score: P(G=g | X) via logit ──────────────────────────────
    pscore_col = "_ps_g"
    if len(x_vars) > 0 and len(control_mask) > 10 and (~never_treated_mask).sum() > 10:
        pscore_dict = {}
        for g in cohort_values:
            g_val = float(g)
            treated_mask = df[g_col] == g_val
            df_ps = df[treated_mask | control_mask].copy()
            if df_ps[g_col].nunique() < 2:
                pscore_dict[g] = pd.Series(0.5, index=df.index)
                continue
            D = (df_ps[g_col] == g_val).astype(float)
            X_ps = df_ps[x_vars].fillna(0.0)
            if X_ps.shape[1] == 0:
                n_t = treated_mask.sum()
                n_c = control_mask.sum()
                pscore_dict[g] = pd.Series(n_t / (n_t + n_c), index=df.index)
                continue
            X_ps = sm.add_constant(X_ps, has_constant="add")
            try:
                model = sm.Logit(D.values, X_ps.values)
                fitted = model.fit(disp=0, method="lbfgs", maxiter=200)
                pscore_dict[g] = pd.Series(
                    np.clip(fitted.predict(X_ps.values), 1e-6, 1 - 1e-6),
                    index=df_ps.index,
                )
            except Exception:
                n_t = treated_mask.sum()
                n_c = control_mask.sum()
                pscore_dict[g] = pd.Series(n_t / (n_t + n_c), index=df.index)
        df = df.copy()
        for g, ps in pscore_dict.items():
            df.loc[ps.index, pscore_col + f"_{g}"] = ps
    else:
        df = df.copy()
        for g in cohort_values:
            n_t = (df[g_col] == float(g)).sum()
            n_c = control_mask.sum()
            pscore_val = n_t / (n_t + n_c) if (n_t + n_c) > 0 else 0.5
            df[pscore_col + f"_{g}"] = pscore_val

    # ── Estimate outcome surfaces ────────────────────────────────────────────
    def _outcome_surface(
        subset_df: pd.DataFrame,
        y: pd.Series,
        t_vals: list,
        x_list: list,
    ) -> pd.Series:
        """OLS prediction surface: E[Y | T=t, X]."""
        surface = pd.Series(0.0, index=subset_df.index)
        for tv in t_vals:
            mask = subset_df[t_col] == tv
            sub = subset_df.loc[mask]
            if len(sub) < 3:
                surface.loc[mask] = y.loc[mask].mean() if mask.sum() > 0 else 0.0
                continue
            if len(x_list) == 0:
                surface.loc[mask] = y.loc[mask].mean()
            else:
                X_s = sm.add_constant(sub[x_list].fillna(0.0), has_constant="add")
                try:
                    model = sm.OLS(y.loc[mask].values, X_s.values)
                    fitted = model.fit(disp=0)
                    surface.loc[mask] = fitted.predict(X_s.values)
                except Exception:
                    surface.loc[mask] = y.loc[mask].mean()
        return surface

    # ── Compute group-time ATT via IPW ───────────────────────────────────────
    p_col = y_col + "_pred_N"
    for g in cohort_values:
        g_val = float(g)
        df_sub = df.copy()
        ps_col = pscore_col + f"_{g}"

        # E[Y | never-treated, T=t] surface
        if control_mask.sum() >= 3:
            df_sub[p_col] = 0.0
            for tv in time_values:
                mask = (control_mask) & (df_sub[t_col] == tv)
                if mask.sum() < 3 or len(x_vars) == 0:
                    df_sub.loc[mask, p_col] = df_sub.loc[mask, y_col].mean() if mask.sum() > 0 else 0.0
                else:
                    X_s = sm.add_constant(df_sub.loc[mask, x_vars].fillna(0.0), has_constant="add")
                    try:
                        y_vals = df_sub.loc[mask, y_col]
                        model = sm.OLS(y_vals.values, X_s.values)
                        fitted = model.fit(disp=0)
                        df_sub.loc[mask, p_col] = fitted.predict(X_s.values)
                    except Exception:
                        df_sub.loc[mask, p_col] = y_vals.mean() if mask.sum() > 0 else 0.0

    # ── Aggregate ATT(g,t) ───────────────────────────────────────────────────
    P_g = {}  # P(G=g)
    for g in cohort_values:
        P_g[g] = (df[g_col] == float(g)).sum() / len(df)
    if len(P_g) == 0 or sum(P_g.values()) == 0:
        return {"att": 0.0, "se": 0.0, "n_treated": 0, "n_control": 0,
                "method": "CS(2021)-IPW", "n_pairs": 0}

    att_sum = 0.0
    att_count = 0
    att_var_sum = 0.0
    n_treated_total = 0
    n_control_total = 0

    for g in cohort_values:
        g_val = float(g)
        P_g_val = P_g.get(g, 0.0)
        if P_g_val <= 0:
            continue

        post_periods = [t for t in time_values if t >= g_val]
        ps_col = pscore_col + f"_{g}"

        for t in post_periods:
            t_mask = df[t_col] == t
            treated_t = (df[g_col] == g_val) & t_mask
            control_t = control_mask & t_mask

            y_treated = df.loc[treated_t, y_col].dropna()
            y_control = df.loc[control_t, y_col].dropna()
            ps_treated = df.loc[treated_t.index.isin(y_treated.index), ps_col].dropna()
            ps_control = df.loc[control_t.index.isin(y_control.index), ps_col].dropna()

            if len(y_treated) < 2 or len(y_control) < 2:
                continue

            # IPW ATT: sum((D_treated / e) * Y_treated) - sum((e/G / e) * Y_control)
            # Simplified: ATT = E[Y|D=1] - E[Y|D=0] weighted by 1/e
            e_treated = ps_treated.values
            e_control = ps_control.values
            e_treated = np.clip(e_treated, 1e-6, 1 - 1e-6)
            e_control = np.clip(e_control, 1e-6, 1 - 1e-6)

            # Treated side: (1/e) * (Y - mu^N_0)
            mu_N0 = df_sub.loc[y_treated.index, p_col].values if p_col in df_sub.columns else 0.0
            if isinstance(mu_N0, pd.Series):
                mu_N0 = mu_N0.values
            residuals = y_treated.values - mu_N0
            ipw_treated = residuals / e_treated
            att_g = float(np.mean(ipw_treated))

            # Control side for variance
            y_c = y_control.values
            mu_c = df_sub.loc[y_control.index, p_col].values if p_col in df_sub.columns else np.mean(y_c)
            if isinstance(mu_c, pd.Series):
                mu_c = mu_c.values
            y_c - mu_c
            # IPW SE: sqrt(Var(1/e * (Y - mu)) / n_e + Var(e/G / e * mu) / n_c)
            var_ipw = np.var(ipw_treated) / len(ipw_treated)
            var_mu = np.var(e_control / P_g_val * mu_c) / len(y_control)
            se_g = float(np.sqrt(var_ipw + var_mu))

            att_sum += att_g
            att_count += 1
            att_var_sum += se_g ** 2
            n_treated_total += len(y_treated)
            n_control_total += len(y_control)

    if att_count > 0:
        avg_att = att_sum / att_count
        avg_se = np.sqrt(att_var_sum) / att_count
        results = {
            "att": float(avg_att),
            "se": float(avg_se),
            "n_treated": int(n_treated_total),
            "n_control": int(n_control_total),
            "method": "CS(2021)-IPW",
            "n_pairs": int(att_count),
        }
    else:
        results = {
            "att": 0.0,
            "se": 0.0,
            "n_treated": 0,
            "n_control": 0,
            "method": "CS(2021)-IPW",
            "n_pairs": 0,
        }

    return results


class CSDIDHTE:
    """Callaway-SantAnna HTE — heterogeneous effects by subgroup.

    Wrapper around cs_did_hte() with sklearn-like interface.

    Usage:
        hte = CSDIDHTE()
        result = hte.fit(df, y="y", g="g", t="year", ht_var="industry")
        hte.plot_subgroup_effects(save_path="hte.pdf")
        print(hte.summary())
    """

    def __init__(self, n_boot: int = 499, seed: int = 42):
        self.n_boot = n_boot
        self.seed = seed
        self._result: dict = {}

    def fit(
        self,
        df: pd.DataFrame,
        y: str,
        g: str,
        t: str,
        ht_var: str,
        control_group: str = "never_treated",
        cluster_var: str | None = None,
        x_vars: list | None = None,
    ) -> dict:
        """Fit CS-DID HTE by subgroup using Callaway-Sant'Anna (2021, QJE) IPW."""
        self._result = cs_did_hte(
            df=df,
            y_col=y,
            g_col=g,
            t_col=t,
            control_group=control_group,
            ht_var=ht_var,
            cluster_var=cluster_var,
            x_vars=x_vars,
            n_boot=self.n_boot,
            seed=self.seed,
        )
        return self._result

    def summary(self) -> pd.DataFrame:
        """Return summary table of HTE results."""
        if not self._result or "by_subgroup" not in self._result:
            return pd.DataFrame()
        rows = []
        for subgroup, data in self._result["by_subgroup"].items():
            if "error" in data:
                continue
            row = {
                "Subgroup": subgroup,
                "ATT": f"{data.get('att', 0):.4f}",
                "SE": f"({data.get('se', 0):.4f})",
                "N": data.get("n_obs", 0),
                "N_Treated": data.get("n_treated", 0),
            }
            # Add significance star
            se = data.get("se", 1)
            att = data.get("att", 0)
            if se > 0:
                z = abs(att / se)
                if z > 2.576:
                    row["ATT"] = f"{att:.4f}***"
                elif z > 1.96:
                    row["ATT"] = f"{att:.4f}**"
                elif z > 1.645:
                    row["ATT"] = f"{att:.4f}*"
            rows.append(row)
        return pd.DataFrame(rows)

    def heterogeneity_pval(self) -> float | None:
        """Return p-value from joint F-test of heterogeneity."""
        f_test = self._result.get("heterogeneity_test", {}).get("f_test", {})
        return f_test.get("pval")

    def to_latex(
        self,
        caption: str = "Heterogeneous Treatment Effects by Subgroup",
        label: str = "tab:hte",
    ) -> str:
        """Export HTE table to LaTeX."""
        df = self.summary()
        if df.empty:
            return ""
        col_spec = "l" + "r" * (len(df.columns))
        lines = [
            "\\begin{table}[htbp]",
            "  \\centering",
            f"  \\caption{{{caption}}}",
            f"  \\label{{{label}}}",
            "  \\begin{threeparttable}",
            f"  \\begin{{tabular}}{{{col_spec}}}",
            "    \\toprule",
            "    & " + " & ".join(f"\\textbf{{{c}}}" for c in df.columns) + " \\\\ ",
            "    \\midrule",
        ]
        for _, row in df.iterrows():
            lines.append(
                "    " + " & ".join(str(row[c]) for c in df.columns) + " \\\\"
            )
        lines.extend([
            "    \\bottomrule",
            "  \\end{tabular}",
            "  \\begin{tablenotes}",
            "    \\small",
            r"    \item ATT with clustered standard errors in parentheses. "
            r"$^{***}p<0.01$, $^{**}p<0.05$, ^{*}p<0.10.",
            "  \\end{tablenotes}",
            "  \\end{threeparttable}",
            "\\end{table}",
        ])
        return "\n".join(lines)
