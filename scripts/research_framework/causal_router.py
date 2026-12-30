"""Unified Causal Method Router & Estimate Contract.

Routes empirical designs across 6 causal identification families behind a single
``CausalEstimateContract`` output schema:

  1. ``did``               — Staggered / 2x2 DiD via ``ModernDiDEngine`` (+ TWFE fallback)
  2. ``iv``                — 2SLS + First-stage F + Anderson-Rubin weak-IV test
  3. ``rdd``               — Sharp / Fuzzy local linear RD + bandwidth sensitivity + McCrary density check
  4. ``synthetic_did``     — Arkhangelsky et al. (2021) Synthetic DiD
  5. ``synthetic_control`` — Abadie et al. (2010) Synthetic Control + placebo inference
  6. ``causal_ml``         — Double/Debiased ML (Chernozhukov et al. 2018) / T-Learner

Every adapter prefers the existing ``scripts/research_framework/`` engine and
provides a clean, deterministic pure-NumPy/SciPy fallback so all 6 methods run
reliably offline without optional third-party crashes.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass, field
from typing import Any, Sequence

import numpy as np
import pandas as pd
from scipy import optimize, stats

__all__ = [
    "SUPPORTED_METHODS",
    "METHOD_ALIASES",
    "CausalEstimateContract",
    "CausalMethodRouter",
    "anderson_rubin_test",
    "mccrary_density_check",
]

_log = logging.getLogger("causal_router")

SUPPORTED_METHODS: tuple[str, ...] = (
    "did",
    "iv",
    "rdd",
    "synthetic_did",
    "synthetic_control",
    "causal_ml",
)

METHOD_ALIASES: dict[str, str] = {
    "did": "did",
    "twfe": "did",
    "staggered_did": "did",
    "modern_did": "did",
    "iv": "iv",
    "2sls": "iv",
    "tsls": "iv",
    "iv_2sls": "iv",
    "rdd": "rdd",
    "rd": "rdd",
    "sharp_rdd": "rdd",
    "fuzzy_rdd": "rdd",
    "synthetic_did": "synthetic_did",
    "sdid": "synthetic_did",
    "synth_did": "synthetic_did",
    "synthetic_control": "synthetic_control",
    "sc": "synthetic_control",
    "scm": "synthetic_control",
    "causal_ml": "causal_ml",
    "dml": "causal_ml",
    "double_ml": "causal_ml",
    "cate": "causal_ml",
    "ml": "causal_ml",
}


def _to_builtin(obj: Any) -> Any:
    """Recursively convert numpy/pandas scalars and arrays to JSON-safe Python builtins."""
    if isinstance(obj, (np.floating,)):
        val = float(obj)
        return None if (math.isnan(val) or math.isinf(val)) else val
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    if isinstance(obj, np.ndarray):
        return [_to_builtin(x) for x in obj.tolist()]
    if isinstance(obj, pd.DataFrame):
        return [_to_builtin(row) for row in obj.to_dict(orient="records")]
    if isinstance(obj, pd.Series):
        return _to_builtin(obj.to_dict())
    if isinstance(obj, dict):
        return {str(k): _to_builtin(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_to_builtin(x) for x in obj]
    if isinstance(obj, float) and (math.isnan(obj) or math.isinf(obj)):
        return None
    return obj


@dataclass
class CausalEstimateContract:
    """Unified output contract across all routed causal identification methods."""

    method: str
    estimate: float
    se: float
    pval: float
    ci_low: float
    ci_high: float
    n_obs: int
    diagnostics: dict[str, Any] = field(default_factory=dict)
    identification_checks: list[dict[str, Any]] = field(default_factory=list)
    economic_magnitude: dict[str, Any] | None = None
    raw_summary: str = ""

    def is_significant(self, alpha: float = 0.05) -> bool:
        return bool(np.isfinite(self.pval) and self.pval < alpha)

    def to_dict(self) -> dict[str, Any]:
        return _to_builtin(
            {
                "method": self.method,
                "estimate": self.estimate,
                "se": self.se,
                "pval": self.pval,
                "ci_low": self.ci_low,
                "ci_high": self.ci_high,
                "n_obs": self.n_obs,
                "diagnostics": self.diagnostics,
                "identification_checks": self.identification_checks,
                "economic_magnitude": self.economic_magnitude,
                "raw_summary": self.raw_summary,
            }
        )


# ─────────────────────────────────────────────────────────────────────────────
# PURE-PYTHON ECONOMETRIC HELPERS (STATISTICAL DIAGNOSTICS & FALLBACKS)
# ─────────────────────────────────────────────────────────────────────────────


def _compute_economic_magnitude(
    df: pd.DataFrame,
    y_var: str | None,
    estimate: float,
) -> dict[str, Any] | None:
    if not y_var or y_var not in df.columns or not np.isfinite(estimate):
        return None
    y = pd.to_numeric(df[y_var], errors="coerce").dropna().to_numpy(dtype=float)
    if y.size < 2:
        return None
    mean_y = float(np.mean(y))
    sd_y = float(np.std(y, ddof=1))
    effect_in_sd = float(estimate / sd_y) if sd_y > 1e-12 else None
    pct_of_mean = float(estimate / abs(mean_y) * 100.0) if abs(mean_y) > 1e-12 else None
    return {
        "y_var": y_var,
        "mean_y": round(mean_y, 6),
        "sd_y": round(sd_y, 6),
        "effect_in_sd": round(effect_in_sd, 4) if effect_in_sd is not None else None,
        "pct_of_mean": round(pct_of_mean, 2) if pct_of_mean is not None else None,
    }


def _ols_hc1(
    X: np.ndarray,
    y: np.ndarray,
    weights: np.ndarray | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Weighted/unweighted OLS with HC1 heteroskedasticity-robust SEs."""
    n, k = X.shape
    if weights is not None:
        sw = np.sqrt(np.clip(weights, 0.0, None))
        Xw = X * sw[:, None]
        yw = y * sw
    else:
        Xw = X
        yw = y
    xtx = Xw.T @ Xw
    xtx_inv = np.linalg.pinv(xtx)
    beta = xtx_inv @ (Xw.T @ yw)
    resid = yw - Xw @ beta
    dof = max(n - k, 1)
    scale = n / dof
    meat = (Xw * resid[:, None]).T @ (Xw * resid[:, None])
    cov = scale * (xtx_inv @ meat @ xtx_inv)
    se = np.sqrt(np.maximum(np.diag(cov), 0.0))
    return beta, se, resid


def _residualize(M: np.ndarray, W: np.ndarray) -> np.ndarray:
    """Frisch-Waugh-Lovell projection: residuals of M on W."""
    if W.shape[1] == 0:
        return M
    coef, *_ = np.linalg.lstsq(W, M, rcond=None)
    return M - W @ coef


def anderson_rubin_test(
    y: np.ndarray,
    d: np.ndarray,
    Z: np.ndarray,
    W: np.ndarray | None = None,
    beta0: float = 0.0,
) -> dict[str, Any]:
    """Anderson-Rubin (1949) weak-instrument-robust test of H0: beta = beta0.

    Tests whether the excluded instruments Z have zero reduced-form effect on
    ``y - beta0 * d`` after partialling out exogenous controls ``W`` (including
    an intercept). Valid regardless of instrument strength.
    """
    y_arr = np.asarray(y, dtype=float).reshape(-1)
    d_arr = np.asarray(d, dtype=float).reshape(-1)
    Z_arr = np.asarray(Z, dtype=float)
    if Z_arr.ndim == 1:
        Z_arr = Z_arr.reshape(-1, 1)
    n = y_arr.shape[0]
    k_z = Z_arr.shape[1]
    if W is None or np.asarray(W).size == 0:
        W_mat = np.ones((n, 1), dtype=float)
    else:
        W_raw = np.asarray(W, dtype=float)
        if W_raw.ndim == 1:
            W_raw = W_raw.reshape(-1, 1)
        W_mat = np.column_stack([np.ones((n, 1), dtype=float), W_raw])

    k_w = W_mat.shape[1]
    y_tilde = _residualize((y_arr - beta0 * d_arr).reshape(-1, 1), W_mat).reshape(-1)
    Z_tilde = _residualize(Z_arr, W_mat)

    coef, *_ = np.linalg.lstsq(Z_tilde, y_tilde, rcond=None)
    fitted = Z_tilde @ coef
    resid = y_tilde - fitted
    df1 = max(k_z, 1)
    df2 = max(n - k_w - k_z, 1)
    ssr_num = float(np.sum(fitted**2))
    ssr_den = float(np.sum(resid**2))
    if ssr_den <= 1e-15:
        f_stat = float("inf") if ssr_num > 0 else 0.0
    else:
        f_stat = (ssr_num / df1) / (ssr_den / df2)
    p_val = float(stats.f.sf(f_stat, df1, df2)) if np.isfinite(f_stat) else 0.0
    return {
        "beta0": float(beta0),
        "f_stat": float(f_stat),
        "chi2_stat": float(f_stat * df1) if np.isfinite(f_stat) else float("inf"),
        "df1": int(df1),
        "df2": int(df2),
        "p_value": float(p_val),
        "reject_h0_5pct": bool(p_val < 0.05),
    }


def mccrary_density_check(
    x: np.ndarray,
    cutoff: float = 0.0,
    bandwidth: float | None = None,
) -> dict[str, Any]:
    """McCrary-style density continuity check around the RD cutoff.

    Compares local observation counts immediately left ``[c - h, c)`` vs
    immediately right ``[c, c + h]`` via a binomial / log-density-ratio z-test.
    """
    arr = np.asarray(x, dtype=float)
    arr = arr[np.isfinite(arr)]
    if arr.size < 10:
        return {
            "log_density_diff": 0.0,
            "se": float("nan"),
            "z_stat": 0.0,
            "p_value": 1.0,
            "n_left": 0,
            "n_right": 0,
            "passed": True,
        }
    centered = arr - cutoff
    if bandwidth is None or bandwidth <= 0:
        sd = float(np.std(centered, ddof=1)) or 1.0
        bandwidth = 1.06 * sd * (arr.size ** (-0.2))
    left_mask = (centered >= -bandwidth) & (centered < 0.0)
    right_mask = (centered >= 0.0) & (centered <= bandwidth)
    n_left = int(np.sum(left_mask))
    n_right = int(np.sum(right_mask))
    n_local = n_left + n_right
    if n_local < 4 or n_left == 0 or n_right == 0:
        return {
            "log_density_diff": 0.0,
            "se": float("nan"),
            "z_stat": 0.0,
            "p_value": 1.0,
            "n_left": n_left,
            "n_right": n_right,
            "bandwidth": float(bandwidth),
            "passed": True,
        }
    theta = float(math.log(n_right / n_left))
    # Delta-method SE of log(n_R / n_L) under Poisson/binomial local counts
    se = float(math.sqrt(1.0 / n_left + 1.0 / n_right))
    z_stat = float(theta / se) if se > 0 else 0.0
    p_val = float(2.0 * stats.norm.sf(abs(z_stat)))
    return {
        "log_density_diff": theta,
        "se": se,
        "z_stat": z_stat,
        "p_value": p_val,
        "n_left": n_left,
        "n_right": n_right,
        "bandwidth": float(bandwidth),
        "passed": bool(p_val >= 0.05),
    }


def _simplex_weights(
    X_donors: np.ndarray,
    y_target: np.ndarray,
    ridge: float = 1e-4,
) -> np.ndarray:
    """Solve min_{w >= 0, sum(w)=1} ||X_donors @ w - y_target||^2 + ridge * ||w||^2."""
    n_donors = X_donors.shape[1]
    if n_donors == 0:
        return np.array([], dtype=float)
    if n_donors == 1:
        return np.array([1.0], dtype=float)
    w0 = np.full(n_donors, 1.0 / n_donors, dtype=float)

    def obj(w: np.ndarray) -> float:
        diff = X_donors @ w - y_target
        return float(np.dot(diff, diff) + ridge * np.dot(w, w))

    def grad(w: np.ndarray) -> np.ndarray:
        diff = X_donors @ w - y_target
        return 2.0 * (X_donors.T @ diff + ridge * w)

    res = optimize.minimize(
        obj,
        w0,
        jac=grad,
        method="SLSQP",
        bounds=[(0.0, 1.0)] * n_donors,
        constraints=[{"type": "eq", "fun": lambda w: float(np.sum(w) - 1.0)}],
        options={"ftol": 1e-10, "maxiter": 500},
    )
    w = np.clip(res.x, 0.0, 1.0)
    total = float(np.sum(w))
    return w / total if total > 0 else w0


def _local_linear_rd(
    x: np.ndarray,
    y: np.ndarray,
    cutoff: float,
    bandwidth: float,
    d: np.ndarray | None = None,
) -> dict[str, Any]:
    """Triangular-kernel local linear RD (sharp if d is None, fuzzy if d given)."""
    xc = x - cutoff
    in_bw = np.abs(xc) <= bandwidth
    if int(np.sum(in_bw)) < 6:
        raise ValueError(f"Insufficient observations ({int(np.sum(in_bw))}) inside bandwidth {bandwidth:.4g}")
    xc_sub = xc[in_bw]
    y_sub = y[in_bw]
    z_sub = (xc_sub >= 0.0).astype(float)
    w_sub = np.maximum(1.0 - np.abs(xc_sub) / bandwidth, 1e-6)
    X_mat = np.column_stack([np.ones_like(xc_sub), z_sub, xc_sub, z_sub * xc_sub])

    beta_rf, se_rf, _ = _ols_hc1(X_mat, y_sub, weights=w_sub)
    n_obs = int(xc_sub.shape[0])
    n_left = int(np.sum(xc_sub < 0.0))
    n_right = int(np.sum(xc_sub >= 0.0))

    if d is None:
        est = float(beta_rf[1])
        se = float(se_rf[1])
        t_stat = est / se if se > 0 else 0.0
        pval = float(2.0 * stats.t.sf(abs(t_stat), df=max(n_obs - 4, 1)))
        crit = float(stats.t.ppf(0.975, df=max(n_obs - 4, 1)))
        return {
            "estimate": est,
            "se": se,
            "pval": pval,
            "ci_low": est - crit * se,
            "ci_high": est + crit * se,
            "n_obs": n_obs,
            "n_left": n_left,
            "n_right": n_right,
            "bandwidth": float(bandwidth),
            "mode": "sharp",
        }

    # Fuzzy RD: Wald ratio of reduced-form jump / first-stage jump + delta-method SE
    d_sub = d[in_bw].astype(float)
    beta_fs, se_fs, _ = _ols_hc1(X_mat, d_sub, weights=w_sub)
    fs_jump = float(beta_fs[1])
    fs_se = float(se_fs[1])
    if abs(fs_jump) < 1e-8:
        raise ValueError("Fuzzy RD first-stage jump at cutoff is near zero")
    rf_jump = float(beta_rf[1])
    est = rf_jump / fs_jump
    # Delta-method SE (using residualized Wald variance)
    resid_iv = y_sub - est * d_sub
    _, se_iv, _ = _ols_hc1(X_mat, resid_iv, weights=w_sub)
    se = float(abs(se_iv[1] / fs_jump))
    t_stat = est / se if se > 0 else 0.0
    pval = float(2.0 * stats.t.sf(abs(t_stat), df=max(n_obs - 4, 1)))
    crit = float(stats.t.ppf(0.975, df=max(n_obs - 4, 1)))
    return {
        "estimate": float(est),
        "se": float(se),
        "pval": pval,
        "ci_low": est - crit * se,
        "ci_high": est + crit * se,
        "n_obs": n_obs,
        "n_left": n_left,
        "n_right": n_right,
        "bandwidth": float(bandwidth),
        "mode": "fuzzy",
        "first_stage_jump": fs_jump,
        "first_stage_f": float((fs_jump / fs_se) ** 2) if fs_se > 0 else float("inf"),
    }


def _pivot_panel_matrix(
    df: pd.DataFrame,
    y_var: str,
    unit_var: str,
    time_var: str,
    treat_unit: Any | None = None,
    treat_units: Sequence[Any] | None = None,
    treat_period: int | float | None = None,
    treat_var: str | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, list[Any], list[Any], Any]:
    """Convert a long panel DataFrame into (Y_co_pre, Y_co_post, Y_tr_pre, Y_tr_post, donors, treated, treat_period)."""
    piv = df.pivot_table(index=unit_var, columns=time_var, values=y_var, aggfunc="mean")
    piv = piv.dropna(axis=0, how="any")
    periods = sorted(piv.columns.tolist())
    piv = piv[periods]

    # Infer treated units and treat_period if not explicitly provided
    tr_list: list[Any] = []
    if treat_units is not None and len(treat_units) > 0:
        tr_list = [u for u in treat_units if u in piv.index]
    elif treat_unit is not None and treat_unit in piv.index:
        tr_list = [treat_unit]
    elif treat_var and treat_var in df.columns:
        tr_df = df[pd.to_numeric(df[treat_var], errors="coerce").fillna(0) > 0]
        tr_list = [u for u in tr_df[unit_var].unique().tolist() if u in piv.index]
        if treat_period is None and not tr_df.empty:
            treat_period = tr_df[time_var].min()

    if not tr_list:
        raise ValueError("Could not identify treated unit(s) for synthetic control / SDID")

    if treat_period is None:
        treat_period = periods[len(periods) // 2]

    donors = [u for u in piv.index.tolist() if u not in set(tr_list)]
    pre_periods = [p for p in periods if p < treat_period]
    post_periods = [p for p in periods if p >= treat_period]

    if len(donors) < 2:
        raise ValueError(f"Need at least 2 donor units, found {len(donors)}")
    if len(pre_periods) < 2 or len(post_periods) < 1:
        raise ValueError(
            f"Need >=2 pre-treatment periods and >=1 post-treatment period "
            f"(got pre={len(pre_periods)}, post={len(post_periods)})"
        )

    Y_co_pre = piv.loc[donors, pre_periods].to_numpy(dtype=float)
    Y_co_post = piv.loc[donors, post_periods].to_numpy(dtype=float)
    Y_tr_pre = piv.loc[tr_list, pre_periods].to_numpy(dtype=float)
    Y_tr_post = piv.loc[tr_list, post_periods].to_numpy(dtype=float)
    return Y_co_pre, Y_co_post, Y_tr_pre, Y_tr_post, donors, tr_list, treat_period


# ─────────────────────────────────────────────────────────────────────────────
# CAUSAL METHOD ROUTER
# ─────────────────────────────────────────────────────────────────────────────


class CausalMethodRouter:
    """Inspect assignment structure and route estimation across 6 causal families."""

    def detect_method(
        self,
        df: pd.DataFrame,
        **kwargs: Any,
    ) -> tuple[str, str]:
        """Auto-detect the best causal identification method from data & kwargs.

        Returns ``(method_name, rationale)``.
        """
        iv_vars = kwargs.get("iv_vars") or kwargs.get("instruments")
        if iv_vars:
            return "iv", "Excluded instrument(s) supplied -> 2SLS / Anderson-Rubin IV."

        running_var = kwargs.get("running_var") or kwargs.get("score_var")
        if running_var and running_var in df.columns:
            return "rdd", f"Running variable '{running_var}' supplied -> Regression Discontinuity."
        if "cutoff" in kwargs and kwargs.get("x_var") in df.columns:
            return "rdd", "Cutoff + running variable supplied -> Regression Discontinuity."

        unit_var = kwargs.get("unit_var")
        time_var = kwargs.get("time_var")
        treat_unit = kwargs.get("treat_unit")
        treat_units = kwargs.get("treat_units")
        treat_period = kwargs.get("treat_period")
        treat_var = kwargs.get("treat_var")

        has_panel = bool(
            unit_var
            and time_var
            and unit_var in df.columns
            and time_var in df.columns
        )

        if has_panel and treat_period is not None:
            if treat_unit is not None and not treat_units:
                return (
                    "synthetic_control",
                    f"Single treated unit '{treat_unit}' with pre/post panel -> Synthetic Control.",
                )
            if treat_units is not None and len(treat_units) >= 1:
                if len(treat_units) == 1:
                    return (
                        "synthetic_control",
                        "Single treated unit in panel -> Synthetic Control.",
                    )
                if len(treat_units) <= 5 or kwargs.get("prefer_sdid"):
                    return (
                        "synthetic_did",
                        f"Small treated cohort ({len(treat_units)} units) -> Synthetic DiD.",
                    )

        if kwargs.get("heterogeneous") or kwargs.get("cate") or kwargs.get("use_ml"):
            return "causal_ml", "Heterogeneous treatment effect / ML nuisance requested -> Causal ML."

        if has_panel and (
            (treat_var and treat_var in df.columns)
            or any(c in df.columns for c in ("did", "first_treat", "treat", "post"))
        ):
            # Check if only 1 treated unit exists in panel
            if treat_var and treat_var in df.columns:
                tr_units = df.loc[
                    pd.to_numeric(df[treat_var], errors="coerce").fillna(0) > 0, unit_var
                ].nunique()
                if tr_units == 1 and df[unit_var].nunique() >= 3:
                    return (
                        "synthetic_control",
                        "Panel has exactly 1 treated unit -> Synthetic Control.",
                    )
            return "did", "Panel structure with treatment indicator -> Modern DiD."

        return (
            "causal_ml",
            "Cross-sectional treatment + covariates without panel/IV/RDD structure -> Causal ML (DML).",
        )

    def normalize_method(self, method: str) -> str:
        key = (method or "auto").strip().lower()
        if key == "auto":
            return "auto"
        if key in METHOD_ALIASES:
            return METHOD_ALIASES[key]
        raise ValueError(
            f"Unsupported causal method '{method}'. Supported: {list(SUPPORTED_METHODS)} or 'auto'."
        )

    def route(
        self,
        df: pd.DataFrame,
        method: str = "auto",
        **kwargs: Any,
    ) -> CausalEstimateContract:
        """Route estimation to the selected (or auto-detected) causal engine."""
        if df is None or df.empty:
            raise ValueError("Input DataFrame is empty")

        norm_method = self.normalize_method(method)
        rationale = f"Explicitly requested method '{norm_method}'."
        if norm_method == "auto":
            norm_method, rationale = self.detect_method(df, **kwargs)

        dispatch = {
            "did": self._run_did,
            "iv": self._run_iv,
            "rdd": self._run_rdd,
            "synthetic_did": self._run_synthetic_did,
            "synthetic_control": self._run_synthetic_control,
            "causal_ml": self._run_causal_ml,
        }
        contract = dispatch[norm_method](df, **kwargs)
        contract.diagnostics.setdefault("routing_rationale", rationale)

        y_var = kwargs.get("y_var") or kwargs.get("outcome")
        if contract.economic_magnitude is None and y_var:
            contract.economic_magnitude = _compute_economic_magnitude(df, y_var, contract.estimate)
        return contract

    # ── 1. DID ───────────────────────────────────────────────────────────────

    def _run_did(self, df: pd.DataFrame, **kwargs: Any) -> CausalEstimateContract:
        y_var = kwargs.get("y_var") or kwargs.get("outcome") or "y"
        treat_var = kwargs.get("treat_var") or ("did" if "did" in df.columns else "treat")
        time_var = kwargs.get("time_var") or ("year" if "year" in df.columns else "post")
        unit_var = kwargs.get("unit_var") or ("ticker" if "ticker" in df.columns else "firm_id")
        x_vars = list(kwargs.get("x_vars") or kwargs.get("controls") or [])
        cluster_var = kwargs.get("cluster_var")
        cohort_var = kwargs.get("cohort_var") or ("first_treat" if "first_treat" in df.columns else None)

        # Determine if staggered adoption is present
        is_staggered = False
        if cohort_var and cohort_var in df.columns:
            cohorts = [
                c for c in pd.to_numeric(df[cohort_var], errors="coerce").dropna().unique() if c > 0
            ]
            is_staggered = len(cohorts) >= 2

        diagnostics: dict[str, Any] = {
            "design": "staggered_did" if is_staggered else "common_did",
            "y_var": y_var,
            "treat_var": treat_var,
            "time_var": time_var,
            "unit_var": unit_var,
            "controls": x_vars,
        }
        checks: list[dict[str, Any]] = []

        # Try ModernDiDEngine first
        try:
            from scripts.research_framework.modern_did import ModernDiDEngine

            engine = ModernDiDEngine(
                df=df,
                y_var=y_var,
                treat_var=treat_var,
                time_var=time_var,
                unit_var=unit_var,
                x_vars=x_vars or None,
                cluster_var=cluster_var,
            )
            res_obj = None
            estimator_used = "twfe"
            time_vals = set(pd.to_numeric(df[time_var], errors="coerce").dropna().unique().tolist())
            is_binary_time = time_vals.issubset({0, 1, 0.0, 1.0})

            if is_staggered:
                if hasattr(engine, "cs"):
                    try:
                        res_obj = engine.cs()
                        estimator_used = "callaway_santanna"
                    except Exception as cs_exc:
                        diagnostics["cs_fallback_reason"] = str(cs_exc)
                if res_obj is None and hasattr(engine, "sun_abraham"):
                    try:
                        res_obj = engine.sun_abraham()
                        estimator_used = "sun_abraham"
                    except Exception as sa_exc:
                        diagnostics["sa_fallback_reason"] = str(sa_exc)
            elif is_binary_time and hasattr(engine, "did_2x2"):
                res_obj = engine.did_2x2()
                estimator_used = "did_2x2"

            if res_obj is not None:
                est = float(getattr(res_obj, "att", getattr(res_obj, "coef", np.nan)))
                se = float(getattr(res_obj, "se", np.nan))
                pval = float(getattr(res_obj, "pval", np.nan))
                ci_low = float(getattr(res_obj, "ci_lower", np.nan))
                ci_high = float(getattr(res_obj, "ci_upper", np.nan))
                if not (np.isfinite(ci_low) and np.isfinite(ci_high) and ci_low < ci_high):
                    ci_low = float(est - 1.96 * se)
                    ci_high = float(est + 1.96 * se)
                n_obs = int(getattr(res_obj, "n_obs", len(df)))
                if np.isfinite(est) and np.isfinite(se) and se > 0:
                    diagnostics["estimator"] = estimator_used
                    # Optional parallel trends check
                    if hasattr(engine, "parallel_trends_test"):
                        try:
                            pt = engine.parallel_trends_test()
                            pt_p = float(pt.get("p_value", pt.get("pval", np.nan))) if isinstance(pt, dict) else float(getattr(pt, "pval", np.nan))
                            if np.isfinite(pt_p):
                                diagnostics["parallel_trends_pval"] = pt_p
                                checks.append(
                                    {
                                        "name": "parallel_trends",
                                        "passed": bool(pt_p >= 0.05),
                                        "statistic": pt.get("f_stat") if isinstance(pt, dict) else None,
                                        "p_value": pt_p,
                                        "threshold": "p >= 0.05",
                                        "message": "Pre-treatment trends statistically indistinguishable from zero."
                                        if pt_p >= 0.05
                                        else "Warning: pre-treatment trend test rejects at 5%.",
                                    }
                                )
                        except Exception as pt_exc:
                            diagnostics["parallel_trends_note"] = str(pt_exc)

                    return CausalEstimateContract(
                        method="did",
                        estimate=est,
                        se=se,
                        pval=pval,
                        ci_low=ci_low,
                        ci_high=ci_high,
                        n_obs=n_obs,
                        diagnostics=diagnostics,
                        identification_checks=checks,
                        raw_summary=f"DiD ({estimator_used}): ATT={est:.4f}, SE={se:.4f}, p={pval:.4f}, N={n_obs}",
                    )
        except Exception as exc:
            _log.debug("[CausalRouter] ModernDiDEngine fallback: %s", exc)
            diagnostics["fallback_reason"] = str(exc)

        # Pure-NumPy/SciPy TWFE fallback via exact alternating-projection absorption
        from scripts.research_framework.gold_tables import _absorb_twoway

        valid_x = [c for c in x_vars if c in df.columns]
        cols = [y_var, treat_var, unit_var, time_var] + valid_x
        sub = df[cols].dropna().copy()
        while not sub.empty:
            u_vc = sub[unit_var].value_counts()
            t_vc = sub[time_var].value_counts()
            mask_ns = (sub[unit_var].map(u_vc) > 1) & (sub[time_var].map(t_vc) > 1)
            if mask_ns.all():
                break
            sub = sub.loc[mask_ns]
        if sub.empty:
            sub = df[cols].dropna().copy()

        num_cols = [y_var, treat_var] + valid_x
        work = _absorb_twoway(sub[num_cols].astype(float), num_cols, sub[unit_var], sub[time_var])
        if valid_x:
            W_x = work[valid_x].to_numpy(dtype=float)
            y_res = _residualize(work[y_var].to_numpy(dtype=float).reshape(-1, 1), W_x).reshape(-1)
            d_res = _residualize(work[treat_var].to_numpy(dtype=float).reshape(-1, 1), W_x).reshape(-1)
        else:
            y_res = work[y_var].to_numpy(dtype=float)
            d_res = work[treat_var].to_numpy(dtype=float)

        denom = float(np.dot(d_res, d_res))
        est = float(np.dot(d_res, y_res) / denom) if denom > 1e-12 else 0.0
        resid = y_res - est * d_res
        # Cluster-robust SE by unit
        cl_codes, uniq_units = pd.factorize(sub[unit_var], sort=False)
        g = int(len(uniq_units))
        scores = np.zeros(g, dtype=float)
        np.add.at(scores, cl_codes, d_res * resid)
        n_fe = max(int(sub[unit_var].nunique() + sub[time_var].nunique() - 1), 0)
        dof_corr = (g / max(g - 1, 1)) * ((len(sub) - 1) / max(len(sub) - n_fe - len(valid_x) - 1, 1))
        var_cl = dof_corr * float(np.sum(scores**2)) / max(denom**2, 1e-24)
        se = float(math.sqrt(max(var_cl, 1e-18)))
        t_stat = est / se
        pval = float(2.0 * stats.t.sf(abs(t_stat), df=max(g - 1, 1)))
        crit = float(stats.t.ppf(0.975, df=max(g - 1, 1)))
        diagnostics["estimator"] = "twfe_fallback"
        diagnostics["n_clusters"] = int(g)
        checks.append(
            {
                "name": "cluster_count",
                "passed": bool(g >= 20),
                "statistic": int(g),
                "p_value": None,
                "threshold": "G >= 20 (or use wild bootstrap)",
                "message": f"Clustered at '{unit_var}' with G={g} clusters.",
            }
        )
        return CausalEstimateContract(
            method="did",
            estimate=est,
            se=se,
            pval=pval,
            ci_low=est - crit * se,
            ci_high=est + crit * se,
            n_obs=int(len(sub)),
            diagnostics=diagnostics,
            identification_checks=checks,
            raw_summary=f"DiD (twfe_fallback): ATT={est:.4f}, SE={se:.4f}, p={pval:.4f}, N={len(sub)}, G={g}",
        )

    # ── 2. IV (2SLS + First-stage F + Anderson-Rubin) ────────────────────────

    def _run_iv(self, df: pd.DataFrame, **kwargs: Any) -> CausalEstimateContract:
        y_var = kwargs.get("y_var") or kwargs.get("outcome") or "y"
        endog_var = kwargs.get("endog_var") or kwargs.get("treat_var") or kwargs.get("x_var")
        iv_vars = kwargs.get("iv_vars") or kwargs.get("instruments")
        if isinstance(iv_vars, str):
            iv_vars = [iv_vars]
        iv_vars = list(iv_vars or [])
        exog_vars = list(kwargs.get("exog_vars") or kwargs.get("controls") or kwargs.get("w_vars") or [])

        if not endog_var or endog_var not in df.columns:
            raise ValueError("IV routing requires 'endog_var' (or 'treat_var') present in DataFrame")
        if not iv_vars or any(z not in df.columns for z in iv_vars):
            raise ValueError(f"IV routing requires valid 'iv_vars' in DataFrame (got {iv_vars})")

        unit_col = kwargs.get("unit_var")
        time_col = kwargs.get("time_var")
        valid_exog = [c for c in exog_vars if c in df.columns]
        cols = [y_var, endog_var] + iv_vars + valid_exog
        if unit_col and unit_col in df.columns and unit_col not in cols:
            cols.append(unit_col)
        if time_col and time_col in df.columns and time_col not in cols:
            cols.append(time_col)
        sub = df[cols].dropna().copy()
        n = int(len(sub))
        if n < len(iv_vars) + len(valid_exog) + 5:
            raise ValueError(f"Insufficient observations ({n}) for 2SLS")

        y = sub[y_var].to_numpy(dtype=float)
        d = sub[endog_var].to_numpy(dtype=float)
        Z = sub[iv_vars].to_numpy(dtype=float)
        W_exog = sub[valid_exog].to_numpy(dtype=float) if valid_exog else np.empty((n, 0), dtype=float)
        W = np.column_stack([np.ones((n, 1), dtype=float), W_exog])

        # Frisch-Waugh-Lovell residualization on exogenous controls + intercept
        y_t = _residualize(y.reshape(-1, 1), W).reshape(-1)
        d_t = _residualize(d.reshape(-1, 1), W).reshape(-1)
        Z_t = _residualize(Z, W)

        # First stage: d_t = Z_t @ pi + v
        pi, *_ = np.linalg.lstsq(Z_t, d_t, rcond=None)
        d_hat = Z_t @ pi
        v_fs = d_t - d_hat
        k_z = Z_t.shape[1]
        df2_fs = max(n - W.shape[1] - k_z, 1)
        ssr_fs = float(np.sum(d_hat**2))
        sse_fs = float(np.sum(v_fs**2))
        first_stage_f = (ssr_fs / k_z) / (sse_fs / df2_fs) if sse_fs > 1e-15 else float("inf")
        first_stage_p = float(stats.f.sf(first_stage_f, k_z, df2_fs)) if np.isfinite(first_stage_f) else 0.0
        partial_r2 = float(ssr_fs / max(ssr_fs + sse_fs, 1e-15))

        # Second stage: 2SLS via projection onto d_hat
        denom = float(np.dot(d_hat, d_hat))
        if denom <= 1e-15:
            raise ValueError("First-stage fitted endogenous variable has zero variance")
        est = float(np.dot(d_hat, y_t) / denom)
        u_2sls = y_t - est * d_t
        # HC1-robust 2SLS variance: (d_hat' d_hat)^-2 * sum((d_hat_i * u_i)^2) * n/(n-k)
        k_total = W.shape[1] + 1
        scale = n / max(n - k_total, 1)
        var_2sls = scale * float(np.sum((d_hat * u_2sls) ** 2)) / (denom**2)
        se = float(math.sqrt(max(var_2sls, 1e-18)))
        t_stat = est / se
        pval = float(2.0 * stats.t.sf(abs(t_stat), df=max(n - k_total, 1)))
        crit = float(stats.t.ppf(0.975, df=max(n - k_total, 1)))
        ci_low = float(est - crit * se)
        ci_high = float(est + crit * se)

        # Anderson-Rubin weak-IV test at H0: beta = 0
        ar_test = anderson_rubin_test(y=y, d=d, Z=Z, W=W_exog, beta0=0.0)

        # Only enable panel entity-FE / clustered IVPanel when a real unit_var with repeated obs exists (n_units < n)
        engine_used = "2sls_pure"
        n_units = int(sub[unit_col].nunique()) if (unit_col and unit_col in sub.columns) else n
        if kwargs.get("use_iv_panel", True) and unit_col and unit_col in sub.columns and 2 <= n_units < n:
            try:
                from scripts.research_framework.gold_tables import _absorb_twoway
                from scripts.research_framework.iv_panel import IVPanel

                iv_df = sub.copy()
                t_col = time_col if (time_col and time_col in iv_df.columns) else "_time"
                if t_col not in iv_df.columns:
                    iv_df[t_col] = iv_df.groupby(unit_col).cumcount()
                if kwargs.get("entity_effects", True):
                    num_c = [y_var, endog_var, *iv_vars, *valid_exog]
                    iv_df[num_c] = _absorb_twoway(
                        iv_df[num_c].astype(float),
                        num_c,
                        iv_df[unit_col],
                        iv_df[t_col] if (time_col and time_col in sub.columns and sub[time_col].nunique() >= 2) else None,
                    )
                panel_iv = IVPanel(
                    iv_df,
                    y_var=y_var,
                    x_vars=[endog_var],
                    iv_vars=iv_vars,
                    unit_var=unit_col,
                    time_var=t_col,
                    w_vars=valid_exog or None,
                )
                lm_res = panel_iv.fit(method="iv", cluster_var=unit_col)
                if lm_res is not None and hasattr(lm_res, "params"):
                    p_key = (
                        endog_var
                        if endog_var in lm_res.params.index
                        else ("endog" if "endog" in lm_res.params.index else None)
                    )
                    if p_key is not None:
                        cand_est = float(lm_res.params[p_key])
                        cand_se = float(lm_res.std_errors[p_key])
                        cand_pval = float(lm_res.pvalues[p_key])
                        if np.isfinite(cand_est) and np.isfinite(cand_se) and cand_se > 0:
                            engine_used = "IVPanel_2sls"
                            est, se, pval = cand_est, cand_se, cand_pval
                            crit_cl = float(stats.t.ppf(0.975, df=max(n_units - 1, 1)))
                            ci_low = float(est - crit_cl * se)
                            ci_high = float(est + crit_cl * se)
            except Exception as exc:
                _log.debug("[CausalRouter] IVPanel bridge skipped, using pure 2SLS: %s", exc)

        checks = [
            {
                "name": "first_stage_f",
                "passed": bool(first_stage_f >= 10.0),
                "statistic": round(float(first_stage_f), 4),
                "p_value": round(first_stage_p, 6),
                "threshold": "F >= 10 (Staiger-Stock)",
                "message": (
                    f"Strong first stage (F={first_stage_f:.2f}, partial R²={partial_r2:.3f})."
                    if first_stage_f >= 10.0
                    else f"Weak-instrument warning: first-stage F={first_stage_f:.2f} < 10."
                ),
            },
            {
                "name": "anderson_rubin",
                "passed": bool(ar_test["reject_h0_5pct"]),
                "statistic": round(float(ar_test["f_stat"]), 4),
                "p_value": round(float(ar_test["p_value"]), 6),
                "threshold": "AR p < 0.05 (weak-IV robust)",
                "message": (
                    f"Anderson-Rubin weak-IV robust test rejects H0: beta=0 (F={ar_test['f_stat']:.2f}, p={ar_test['p_value']:.4f})."
                    if ar_test["reject_h0_5pct"]
                    else f"Anderson-Rubin test does not reject H0: beta=0 at 5% (p={ar_test['p_value']:.4f})."
                ),
            },
        ]

        return CausalEstimateContract(
            method="iv",
            estimate=est,
            se=se,
            pval=pval,
            ci_low=ci_low,
            ci_high=ci_high,
            n_obs=n,
            diagnostics={
                "estimator": engine_used,
                "endog_var": endog_var,
                "iv_vars": iv_vars,
                "exog_vars": exog_vars,
                "first_stage_f": float(first_stage_f),
                "first_stage_p": float(first_stage_p),
                "partial_r2": float(partial_r2),
                "anderson_rubin": ar_test,
            },
            identification_checks=checks,
            raw_summary=(
                f"IV/2SLS ({engine_used}): beta={est:.4f}, SE={se:.4f}, p={pval:.4f}, "
                f"F_1st={first_stage_f:.2f}, AR_p={ar_test['p_value']:.4f}, N={n}"
            ),
        )

    # ── 3. RDD (Sharp / Fuzzy + Bandwidth Sensitivity + McCrary) ─────────────

    def _run_rdd(self, df: pd.DataFrame, **kwargs: Any) -> CausalEstimateContract:
        y_var = kwargs.get("y_var") or kwargs.get("outcome") or "y"
        running_var = kwargs.get("running_var") or kwargs.get("score_var") or kwargs.get("x_var")
        cutoff = float(kwargs.get("cutoff", 0.0))
        treat_var = kwargs.get("treat_var")
        fuzzy = bool(kwargs.get("fuzzy", False))
        bandwidth = kwargs.get("bandwidth")

        if not running_var or running_var not in df.columns:
            raise ValueError("RDD routing requires 'running_var' (or 'score_var'/'x_var') in DataFrame")

        req = [y_var, running_var] + ([treat_var] if (treat_var and treat_var in df.columns) else [])
        sub = df[req].dropna().copy()
        x = sub[running_var].to_numpy(dtype=float)
        y = sub[y_var].to_numpy(dtype=float)
        d = sub[treat_var].to_numpy(dtype=float) if (treat_var and treat_var in sub.columns) else None

        # Auto-detect fuzzy vs sharp if treat_var supplied
        if d is not None and not fuzzy:
            sharp_indicator = (x >= cutoff).astype(float)
            compliance = float(np.mean(np.isclose(d, sharp_indicator)))
            if compliance < 0.999:
                fuzzy = True

        # Select baseline bandwidth (Silverman/IK-style rule if not supplied)
        if bandwidth is None:
            sd_x = float(np.std(x, ddof=1)) or 1.0
            bandwidth = float(1.84 * sd_x * (len(x) ** (-0.2)))
        else:
            bandwidth = float(bandwidth)

        est_dict: dict[str, Any] | None = None
        engine_used = "local_linear_pure"
        try:
            from scripts.research_framework.rdd import RDDEngine

            rdd_eng = RDDEngine(
                df=sub,
                y_var=y_var,
                x_var=running_var,
                cutoff=cutoff,
                treat_var=treat_var if fuzzy else None,
            )
            if fuzzy and treat_var and hasattr(rdd_eng, "fit_fuzzy"):
                r = rdd_eng.fit_fuzzy(treat_var=treat_var, bandwidth=bandwidth)
                engine_used = "RDDEngine_fuzzy"
                est_dict = {
                    "estimate": float(r.coef),
                    "se": float(r.se),
                    "pval": float(r.pval),
                    "ci_low": float(r.ci_lower),
                    "ci_high": float(r.ci_upper),
                    "n_obs": int(r.n_obs),
                    "bandwidth": float(getattr(r, "bandwidth", bandwidth)),
                    "mode": "fuzzy",
                }
            elif not fuzzy:
                r = rdd_eng.fit(bandwidth=bandwidth)
                engine_used = "RDDEngine_sharp"
                est_dict = {
                    "estimate": float(r.coef),
                    "se": float(r.se),
                    "pval": float(r.pval),
                    "ci_low": float(r.ci_lower),
                    "ci_high": float(r.ci_upper),
                    "n_obs": int(r.n_obs),
                    "bandwidth": float(getattr(r, "bandwidth", bandwidth)),
                    "mode": "sharp",
                }
        except Exception as exc:
            _log.debug("[CausalRouter] RDDEngine fallback: %s", exc)

        if est_dict is None or not np.isfinite(est_dict["estimate"]) or not np.isfinite(est_dict["se"]):
            est_dict = _local_linear_rd(x, y, cutoff=cutoff, bandwidth=bandwidth, d=d if fuzzy else None)
            engine_used = f"local_linear_{est_dict['mode']}"

        bw_base = float(est_dict["bandwidth"])

        # Bandwidth sensitivity across [0.5h, 0.75h, 1.0h, 1.25h, 1.5h]
        bw_sensitivity: list[dict[str, Any]] = []
        for mult in (0.5, 0.75, 1.0, 1.25, 1.5):
            bw_m = bw_base * mult
            try:
                r_m = _local_linear_rd(x, y, cutoff=cutoff, bandwidth=bw_m, d=d if fuzzy else None)
                bw_sensitivity.append(
                    {
                        "multiplier": mult,
                        "bandwidth": round(bw_m, 6),
                        "estimate": round(r_m["estimate"], 6),
                        "se": round(r_m["se"], 6),
                        "pval": round(r_m["pval"], 6),
                        "n_obs": r_m["n_obs"],
                    }
                )
            except Exception as bw_exc:
                bw_sensitivity.append({"multiplier": mult, "bandwidth": round(bw_m, 6), "error": str(bw_exc)})

        valid_bw_ests = [row["estimate"] for row in bw_sensitivity if "estimate" in row]
        same_sign = (
            all(np.sign(e) == np.sign(est_dict["estimate"]) for e in valid_bw_ests)
            if valid_bw_ests and est_dict["estimate"] != 0
            else True
        )

        # McCrary-style density continuity check
        density = mccrary_density_check(x, cutoff=cutoff, bandwidth=bw_base * 0.5)

        checks = [
            {
                "name": "mccrary_density_continuity",
                "passed": bool(density["passed"]),
                "statistic": round(float(density["z_stat"]), 4),
                "p_value": round(float(density["p_value"]), 6),
                "threshold": "p >= 0.05 (no sorting at cutoff)",
                "message": (
                    f"No evidence of running-variable manipulation at cutoff={cutoff} (p={density['p_value']:.4f})."
                    if density["passed"]
                    else f"Warning: density jump detected at cutoff={cutoff} (p={density['p_value']:.4f})."
                ),
            },
            {
                "name": "bandwidth_sensitivity",
                "passed": bool(same_sign and len(valid_bw_ests) >= 3),
                "statistic": len(valid_bw_ests),
                "p_value": None,
                "threshold": "Sign stable across 0.5h–1.5h",
                "message": (
                    f"Sign consistent across {len(valid_bw_ests)} bandwidths."
                    if same_sign
                    else "Warning: RD estimate changes sign across bandwidths."
                ),
            },
        ]

        return CausalEstimateContract(
            method="rdd",
            estimate=float(est_dict["estimate"]),
            se=float(est_dict["se"]),
            pval=float(est_dict["pval"]),
            ci_low=float(est_dict["ci_low"]),
            ci_high=float(est_dict["ci_high"]),
            n_obs=int(est_dict["n_obs"]),
            diagnostics={
                "estimator": engine_used,
                "mode": est_dict["mode"],
                "running_var": running_var,
                "cutoff": cutoff,
                "bandwidth": bw_base,
                "bandwidth_sensitivity": bw_sensitivity,
                "mccrary_density": density,
            },
            identification_checks=checks,
            raw_summary=(
                f"RDD ({est_dict['mode']}, {engine_used}): tau={est_dict['estimate']:.4f}, "
                f"SE={est_dict['se']:.4f}, p={est_dict['pval']:.4f}, h={bw_base:.4f}, "
                f"McCrary_p={density['p_value']:.4f}"
            ),
        )

    # ── 4. SYNTHETIC DID ─────────────────────────────────────────────────────

    def _run_synthetic_did(self, df: pd.DataFrame, **kwargs: Any) -> CausalEstimateContract:
        y_var = kwargs.get("y_var") or kwargs.get("outcome") or "y"
        unit_var = kwargs.get("unit_var") or "unit"
        time_var = kwargs.get("time_var") or "year"
        treat_unit = kwargs.get("treat_unit")
        treat_units = kwargs.get("treat_units")
        treat_period = kwargs.get("treat_period")
        treat_var = kwargs.get("treat_var")

        Y_co_pre, Y_co_post, Y_tr_pre, Y_tr_post, donors, treated, tp = _pivot_panel_matrix(
            df,
            y_var=y_var,
            unit_var=unit_var,
            time_var=time_var,
            treat_unit=treat_unit,
            treat_units=treat_units,
            treat_period=treat_period,
            treat_var=treat_var,
        )
        n_co, t_pre = Y_co_pre.shape
        t_post = Y_co_post.shape[1]
        n_tr = Y_tr_pre.shape[0]
        n_obs = int((n_co + n_tr) * (t_pre + t_post))

        y_tr_pre_mean = np.mean(Y_tr_pre, axis=0)

        # Arkhangelsky et al. (2021) unit weights omega & time weights lambda
        # Unit weights match demeaned pre-treatment trajectories of treated average
        Y_co_pre_dm = Y_co_pre - np.mean(Y_co_pre, axis=1, keepdims=True)
        y_tr_pre_dm = y_tr_pre_mean - float(np.mean(y_tr_pre_mean))
        omega = _simplex_weights(Y_co_pre_dm.T, y_tr_pre_dm, ridge=1e-3)

        # Time weights match donor pre-periods to donor post-period average
        y_co_post_mean = np.mean(Y_co_post, axis=1)
        Y_co_pre_col_dm = Y_co_pre - np.mean(Y_co_pre, axis=0, keepdims=True)
        y_co_post_dm = y_co_post_mean - float(np.mean(y_co_post_mean))
        lam = _simplex_weights(Y_co_pre_col_dm, y_co_post_dm, ridge=1e-3)

        def _sdid_tau(co_pre: np.ndarray, co_post: np.ndarray, tr_pre: np.ndarray, tr_post: np.ndarray, w_u: np.ndarray, w_t: np.ndarray) -> float:
            tr_post_avg = float(np.mean(tr_post))
            tr_pre_w = float(np.dot(w_t, np.mean(tr_pre, axis=0)))
            co_post_w = float(np.dot(w_u, np.mean(co_post, axis=1)))
            co_pre_w = float(w_u @ co_pre @ w_t)
            return (tr_post_avg - tr_pre_w) - (co_post_w - co_pre_w)

        est = _sdid_tau(Y_co_pre, Y_co_post, Y_tr_pre, Y_tr_post, omega, lam)

        # Placebo SE per Arkhangelsky et al. (2021, AER, Algorithm 4):
        # draw size-n_tr control cohorts without replacement per draw when n_co > n_tr,
        # falling back to size-1 placebos scaled by 1/sqrt(n_tr) when n_co <= n_tr.
        placebo_taus: list[float] = []
        if n_tr == 1:
            for idx in range(n_co):
                others = [j for j in range(n_co) if j != idx]
                if len(others) < 2:
                    continue
                p_co_pre = Y_co_pre[others]
                p_co_post = Y_co_post[others]
                p_tr_pre = Y_co_pre[[idx]]
                p_tr_post = Y_co_post[[idx]]
                w_u_p = _simplex_weights(
                    (p_co_pre - np.mean(p_co_pre, axis=1, keepdims=True)).T,
                    p_tr_pre[0] - float(np.mean(p_tr_pre[0])),
                    ridge=1e-3,
                )
                placebo_taus.append(_sdid_tau(p_co_pre, p_co_post, p_tr_pre, p_tr_post, w_u_p, lam))
        elif n_co > n_tr and (n_co - n_tr) >= 2:
            n_placebos = int(kwargs.get("n_placebos", 120))
            rng = np.random.default_rng(int(kwargs.get("seed", 42)))
            for _ in range(n_placebos):
                tr_idx = rng.choice(n_co, size=n_tr, replace=False)
                tr_set = set(tr_idx.tolist())
                co_idx = [j for j in range(n_co) if j not in tr_set]
                p_co_pre = Y_co_pre[co_idx]
                p_co_post = Y_co_post[co_idx]
                p_tr_pre = Y_co_pre[tr_idx]
                p_tr_post = Y_co_post[tr_idx]
                p_tr_mean = np.mean(p_tr_pre, axis=0)
                w_u_p = _simplex_weights(
                    (p_co_pre - np.mean(p_co_pre, axis=1, keepdims=True)).T,
                    p_tr_mean - float(np.mean(p_tr_mean)),
                    ridge=1e-3,
                )
                placebo_taus.append(_sdid_tau(p_co_pre, p_co_post, p_tr_pre, p_tr_post, w_u_p, lam))
        else:
            scale_1 = 1.0 / math.sqrt(max(n_tr, 1))
            for idx in range(n_co):
                others = [j for j in range(n_co) if j != idx]
                if len(others) < 2:
                    continue
                p_co_pre = Y_co_pre[others]
                p_co_post = Y_co_post[others]
                p_tr_pre = Y_co_pre[[idx]]
                p_tr_post = Y_co_post[[idx]]
                w_u_p = _simplex_weights(
                    (p_co_pre - np.mean(p_co_pre, axis=1, keepdims=True)).T,
                    p_tr_pre[0] - float(np.mean(p_tr_pre[0])),
                    ridge=1e-3,
                )
                placebo_taus.append(scale_1 * _sdid_tau(p_co_pre, p_co_post, p_tr_pre, p_tr_post, w_u_p, lam))

        se = float(np.std(placebo_taus, ddof=1)) if len(placebo_taus) >= 2 else float(abs(est) * 0.25 + 1e-6)
        se = max(se, 1e-8)
        z_stat = est / se
        pval = float(2.0 * stats.norm.sf(abs(z_stat)))

        # Pre-treatment RMSPE after unit weighting + level shift
        synth_pre = omega @ Y_co_pre
        level_shift = float(np.mean(y_tr_pre_mean - synth_pre))
        pre_rmspe = float(np.sqrt(np.mean((y_tr_pre_mean - (synth_pre + level_shift)) ** 2)))
        y_sd = float(np.std(Y_co_pre)) or 1.0
        rel_rmspe = pre_rmspe / y_sd

        checks = [
            {
                "name": "pre_treatment_fit",
                "passed": bool(rel_rmspe < 0.5),
                "statistic": round(pre_rmspe, 4),
                "p_value": None,
                "threshold": "pre_RMSPE / SD(Y_pre) < 0.50",
                "message": f"Pre-treatment RMSPE={pre_rmspe:.4f} (relative={rel_rmspe:.3f}).",
            }
        ]

        return CausalEstimateContract(
            method="synthetic_did",
            estimate=float(est),
            se=float(se),
            pval=float(pval),
            ci_low=float(est - 1.96 * se),
            ci_high=float(est + 1.96 * se),
            n_obs=n_obs,
            diagnostics={
                "estimator": "synthetic_did",
                "treat_period": tp,
                "n_treated": int(n_tr),
                "n_donors": int(n_co),
                "n_pre_periods": int(t_pre),
                "n_post_periods": int(t_post),
                "unit_weights": {str(d): round(float(w), 4) for d, w in zip(donors, omega)},
                "time_weights": [round(float(w), 4) for w in lam],
                "pre_rmspe": float(pre_rmspe),
                "placebo_count": len(placebo_taus),
            },
            identification_checks=checks,
            raw_summary=(
                f"Synthetic DiD: ATT={est:.4f}, SE={se:.4f}, p={pval:.4f}, "
                f"donors={n_co}, pre_RMSPE={pre_rmspe:.4f}"
            ),
        )

    # ── 5. SYNTHETIC CONTROL ─────────────────────────────────────────────────

    def _run_synthetic_control(self, df: pd.DataFrame, **kwargs: Any) -> CausalEstimateContract:
        y_var = kwargs.get("y_var") or kwargs.get("outcome") or "y"
        unit_var = kwargs.get("unit_var") or "unit"
        time_var = kwargs.get("time_var") or "year"
        treat_unit = kwargs.get("treat_unit")
        treat_units = kwargs.get("treat_units")
        treat_period = kwargs.get("treat_period")
        treat_var = kwargs.get("treat_var")

        Y_co_pre, Y_co_post, Y_tr_pre, Y_tr_post, donors, treated, tp = _pivot_panel_matrix(
            df,
            y_var=y_var,
            unit_var=unit_var,
            time_var=time_var,
            treat_unit=treat_unit,
            treat_units=treat_units,
            treat_period=treat_period,
            treat_var=treat_var,
        )
        n_co, t_pre = Y_co_pre.shape
        t_post = Y_co_post.shape[1]
        n_obs = int((n_co + Y_tr_pre.shape[0]) * (t_pre + t_post))

        y_tr_pre_vec = np.mean(Y_tr_pre, axis=0)
        y_tr_post_vec = np.mean(Y_tr_post, axis=0)

        # Bridge SyntheticControlEngine if single treated unit
        engine_used = "synthetic_control_pure"
        weights = _simplex_weights(Y_co_pre.T, y_tr_pre_vec, ridge=1e-4)
        if len(treated) == 1:
            try:
                from scripts.research_framework.synthetic_control import SyntheticControlEngine

                sc_eng = SyntheticControlEngine(
                    df=df,
                    y_var=y_var,
                    unit_var=unit_var,
                    time_var=time_var,
                    treat_unit=treated[0],
                    treat_period=tp,
                )
                sc_res = sc_eng.fit()
                if hasattr(sc_res, "weights") and sc_res.weights is not None and len(sc_res.weights) == n_co:
                    weights = np.asarray(sc_res.weights, dtype=float)
                    engine_used = "SyntheticControlEngine"
            except Exception as exc:
                _log.debug("[CausalRouter] SyntheticControlEngine fallback: %s", exc)

        synth_pre = weights @ Y_co_pre
        synth_post = weights @ Y_co_post
        gaps_pre = y_tr_pre_vec - synth_pre
        gaps_post = y_tr_post_vec - synth_post
        est = float(np.mean(gaps_post))
        pre_rmspe = float(np.sqrt(np.mean(gaps_pre**2)))
        post_rmspe = float(np.sqrt(np.mean(gaps_post**2)))
        rmspe_ratio = float(post_rmspe / max(pre_rmspe, 1e-8))

        # Unit placebo inference
        placebo_gaps: list[float] = []
        placebo_ratios: list[float] = []
        for idx in range(n_co):
            others = [j for j in range(n_co) if j != idx]
            if len(others) < 2:
                continue
            w_p = _simplex_weights(Y_co_pre[others].T, Y_co_pre[idx], ridge=1e-4)
            g_pre_p = Y_co_pre[idx] - w_p @ Y_co_pre[others]
            g_post_p = Y_co_post[idx] - w_p @ Y_co_post[others]
            placebo_gaps.append(float(np.mean(g_post_p)))
            r_pre = float(np.sqrt(np.mean(g_pre_p**2)))
            r_post = float(np.sqrt(np.mean(g_post_p**2)))
            placebo_ratios.append(r_post / max(r_pre, 1e-8))

        se = float(np.std(placebo_gaps, ddof=1)) if len(placebo_gaps) >= 2 else max(pre_rmspe, 1e-6)
        se = max(se, 1e-8)
        # Permutation p-value based on RMSPE ratio
        n_exceed = sum(1 for r in placebo_ratios if r >= rmspe_ratio)
        perm_pval = float((n_exceed + 1) / (len(placebo_ratios) + 1))

        checks = [
            {
                "name": "rmspe_ratio_placebo",
                "passed": bool(rmspe_ratio > 2.0),
                "statistic": round(rmspe_ratio, 4),
                "p_value": round(perm_pval, 4),
                "threshold": "post/pre RMSPE ratio > 2.0",
                "message": (
                    f"Post/pre RMSPE ratio={rmspe_ratio:.2f} (permutation p={perm_pval:.4f}, donors={n_co})."
                ),
            }
        ]

        return CausalEstimateContract(
            method="synthetic_control",
            estimate=est,
            se=se,
            pval=perm_pval,
            ci_low=float(est - 1.96 * se),
            ci_high=float(est + 1.96 * se),
            n_obs=n_obs,
            diagnostics={
                "estimator": engine_used,
                "treated_unit": treated[0] if len(treated) == 1 else treated,
                "treat_period": tp,
                "n_donors": int(n_co),
                "donor_weights": {str(d): round(float(w), 4) for d, w in zip(donors, weights)},
                "pre_rmspe": pre_rmspe,
                "post_rmspe": post_rmspe,
                "rmspe_ratio": rmspe_ratio,
                "permutation_pval": perm_pval,
            },
            identification_checks=checks,
            raw_summary=(
                f"Synthetic Control ({engine_used}): ATT={est:.4f}, SE={se:.4f}, "
                f"perm_p={perm_pval:.4f}, RMSPE_ratio={rmspe_ratio:.2f}"
            ),
        )

    # ── 6. CAUSAL ML (DoubleML / Cross-fitted Robinson) ──────────────────────

    def _run_causal_ml(self, df: pd.DataFrame, **kwargs: Any) -> CausalEstimateContract:
        y_var = kwargs.get("y_var") or kwargs.get("outcome") or "y"
        treat_var = kwargs.get("treat_var") or kwargs.get("treatment") or "treat"
        x_vars = list(kwargs.get("x_vars") or kwargs.get("controls") or kwargs.get("X") or [])
        n_folds = int(kwargs.get("n_folds", 5))
        seed = int(kwargs.get("seed", 42))

        if not x_vars:
            x_vars = [
                c
                for c in df.columns
                if c not in {y_var, treat_var}
                and pd.api.types.is_numeric_dtype(df[c])
            ]

        cols = [y_var, treat_var] + [c for c in x_vars if c in df.columns]
        sub = df[cols].dropna().copy()
        n = int(len(sub))
        if n < 20:
            raise ValueError(f"Insufficient observations ({n}) for Causal ML")

        # Try DoubleML from scripts.research_framework.causal_ml if requested & fast
        if kwargs.get("use_sklearn_dml", False) and x_vars:
            try:
                from scripts.research_framework.causal_ml import DoubleML

                dml = DoubleML(n_folds=min(n_folds, max(n // 10, 2)), seed=seed)
                res = dml.fit(sub, treatment=treat_var, outcome=y_var, X=x_vars)
                est = float(res.ate)
                se = float(res.se)
                pval = float(res.pval)
                ci_low = float(res.ci_lower)
                ci_high = float(res.ci_upper)
                if np.isfinite(est) and np.isfinite(se) and se > 0:
                    return CausalEstimateContract(
                        method="causal_ml",
                        estimate=est,
                        se=se,
                        pval=pval,
                        ci_low=ci_low,
                        ci_high=ci_high,
                        n_obs=n,
                        diagnostics={
                            "estimator": "DoubleML_sklearn",
                            "n_folds": n_folds,
                            "x_vars": x_vars,
                        },
                        identification_checks=[
                            {
                                "name": "cross_fitting",
                                "passed": True,
                                "statistic": n_folds,
                                "p_value": None,
                                "threshold": "K >= 2 folds",
                                "message": f"Cross-fitted DoubleML with K={n_folds} folds.",
                            }
                        ],
                        raw_summary=f"Causal ML (DoubleML): ATE={est:.4f}, SE={se:.4f}, p={pval:.4f}, N={n}",
                    )
            except Exception as exc:
                _log.debug("[CausalRouter] DoubleML sklearn fallback: %s", exc)

        # Clean pure-NumPy/SciPy cross-fitted Robinson partialling-out DML (ridge nuisance)
        y = sub[y_var].to_numpy(dtype=float)
        t = sub[treat_var].to_numpy(dtype=float)
        if x_vars:
            X_raw = sub[x_vars].to_numpy(dtype=float)
            X_std = (X_raw - np.mean(X_raw, axis=0)) / np.where(np.std(X_raw, axis=0) > 1e-12, np.std(X_raw, axis=0), 1.0)
            # Include linear + squared terms for flexible nonlinear nuisance approximation
            X_feat = np.column_stack([np.ones((n, 1), dtype=float), X_std, X_std**2])
        else:
            X_feat = np.ones((n, 1), dtype=float)

        rng = np.random.default_rng(seed)
        perm = rng.permutation(n)
        k_folds = max(2, min(n_folds, n // 5))
        folds = np.array_split(perm, k_folds)
        y_res = np.zeros(n, dtype=float)
        t_res = np.zeros(n, dtype=float)
        ridge = 1.0
        eye = np.eye(X_feat.shape[1], dtype=float)
        eye[0, 0] = 0.0  # don't penalize intercept

        for k in range(k_folds):
            val_idx = folds[k]
            tr_idx = np.concatenate([folds[j] for j in range(k_folds) if j != k])
            X_tr, X_val = X_feat[tr_idx], X_feat[val_idx]
            gram = X_tr.T @ X_tr + ridge * eye
            beta_y = np.linalg.solve(gram, X_tr.T @ y[tr_idx])
            beta_t = np.linalg.solve(gram, X_tr.T @ t[tr_idx])
            y_res[val_idx] = y[val_idx] - X_val @ beta_y
            t_res[val_idx] = t[val_idx] - X_val @ beta_t

        denom = float(np.dot(t_res, t_res))
        if denom <= 1e-12:
            raise ValueError("Residualized treatment has near-zero variance (overlap violation)")
        est = float(np.dot(t_res, y_res) / denom)
        psi = t_res * (y_res - est * t_res)
        se = float(math.sqrt(float(np.sum(psi**2)) / (denom**2)))
        se = max(se, 1e-8)
        z_stat = est / se
        pval = float(2.0 * stats.norm.sf(abs(z_stat)))

        # Overlap check: variance ratio of residualized treatment
        t_var = float(np.var(t)) or 1.0
        overlap_ratio = float(np.var(t_res) / t_var)
        checks = [
            {
                "name": "treatment_overlap",
                "passed": bool(overlap_ratio >= 0.05),
                "statistic": round(overlap_ratio, 4),
                "p_value": None,
                "threshold": "Var(T_res)/Var(T) >= 0.05",
                "message": (
                    f"Adequate covariate overlap (residual treatment variance ratio={overlap_ratio:.3f})."
                    if overlap_ratio >= 0.05
                    else f"Warning: weak overlap (residual treatment variance ratio={overlap_ratio:.3f})."
                ),
            },
            {
                "name": "cross_fitting",
                "passed": True,
                "statistic": k_folds,
                "p_value": None,
                "threshold": "K >= 2 folds",
                "message": f"Orthogonalized Robinson DML with K={k_folds}-fold cross-fitting.",
            },
        ]

        return CausalEstimateContract(
            method="causal_ml",
            estimate=est,
            se=se,
            pval=pval,
            ci_low=float(est - 1.96 * se),
            ci_high=float(est + 1.96 * se),
            n_obs=n,
            diagnostics={
                "estimator": "dml_robinson_ridge",
                "n_folds": k_folds,
                "x_vars": x_vars,
                "overlap_ratio": overlap_ratio,
            },
            identification_checks=checks,
            raw_summary=(
                f"Causal ML (dml_robinson_ridge): ATE={est:.4f}, SE={se:.4f}, "
                f"p={pval:.4f}, K={k_folds}, overlap={overlap_ratio:.3f}, N={n}"
            ),
        )
