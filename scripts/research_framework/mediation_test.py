"""
mediation_test.py — Causal Mediation Analysis (Baron-Kenny / Sobel / Bootstrap CI)

Implements:
- Baron-Kenny three-step mediation test (Baron & Kenny 1986)
- Sobel standard error approximation (Sobel 1982)
- Joint significance test (MacKinnon et al. 2002)
- Bootstrap confidence intervals (Preacher & Hayes 2008)

References:
- Baron, R. M., & Kenny, D. A. (1986). JPSP
- Sobel, M. E. (1982). Sociological Methods & Research
- MacKinnon, D. P., et al. (2002). Psych Methods
- Preacher, K. J., & Hayes, A. F. (2008). BRM
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, NamedTuple, Sequence

import numpy as np
import pandas as pd
from scipy import stats

_log = logging.getLogger("mediation")

__all__ = [
    "MediationTest",
    "MediationResult",
    "JiangTwoStepResult",
    "BaselineModerationResult",
    "jiang_two_step",
    "jiang_two_step_suite",
    "baseline_moderation",
    "romano_wolf_stepdown",
]


class OLS2DResult(NamedTuple):
    """Result of a two-dimensional OLS regression y = b1*x1 + b2*x2 + a + e."""
    b1: float   # slope of x1 (mediator)
    b2: float   # slope of x2 (treatment / other control)
    se1: float  # standard error of b1
    se2: float  # standard error of b2
    t1: float   # t-statistic of b1
    p1: float   # p-value of b1


@dataclass
class MediationResult:
    """Results of a mediation analysis."""
    method: str                          # "Baron-Kenny", "Sobel", "Bootstrap CI", "Joint Significance"
    alpha: float                        # Total effect (X -> Y), path c
    beta: float                        # Effect of X on mediator (X -> M), path a
    gamma: float                       # Effect of M on Y controlling X (M -> Y|X), path b
    delta: float                       # Direct effect of X on Y controlling M (X -> Y|M), path c'
    indirect_effect: float             # Indirect effect = beta * gamma
    indirect_se: float | None         # Sobel SE (None for Bootstrap/JointSig)
    indirect_pvalue: float | None      # P-value
    proportion_mediated: float | None  # |indirect| / |alpha|
    ci_lower: float | None            # Bootstrap CI lower bound
    ci_upper: float | None            # Bootstrap CI upper bound
    n_bootstrap: int                 # Number of bootstrap replications
    conclusions: dict[str, bool]      # {method_name: is_significant}

    def is_significant(self, method: str | None = None, alpha_level: float = 0.05) -> bool:
        """Check if the indirect effect is significant under the named test."""
        key = method if method else self.method
        return self.conclusions.get(key, False)

    def summary(self) -> str:
        """Generate a publication-ready summary string."""
        lines = [
            f"Mediation Analysis ({self.method})",
            f"{'='*50}",
            f"Total Effect (X->Y, c):        {self.alpha:.4f}",
            f"Path a (X->M):                {self.beta:.4f}",
            f"Path b (M->Y|X):              {self.gamma:.4f}",
            f"Direct Effect (X->Y|M, c'):   {self.delta:.4f}",
            f"Indirect Effect (a*b):         {self.indirect_effect:.4f}",
        ]
        if self.indirect_se is not None:
            z = self.indirect_effect / self.indirect_se
            lines.append(f"Sobel SE:                  {self.indirect_se:.4f}")
            lines.append(f"Sobel Z:                  {z:.4f}")
            if self.indirect_pvalue is not None:
                lines.append(f"Sobel P-value:          {self.indirect_pvalue:.4f}")
        if self.proportion_mediated is not None:
            lines.append(f"Proportion Mediated:      {self.proportion_mediated:.1%}")
        if self.ci_lower is not None and self.ci_upper is not None:
            lines.append(f"Bootstrap 95% CI:         [{self.ci_lower:.4f}, {self.ci_upper:.4f}]")
        conclusions_str = ", ".join(
            f"{k}: {'Significant' if v else 'NS'}"
            for k, v in self.conclusions.items()
        )
        lines.append(f"Conclusions: {conclusions_str}")
        return "\n".join(lines)


class MediationTest:
    """
    Causal Mediation Analysis supporting four methods.

    Parameters
    ----------
    data : pd.DataFrame
        Input data frame.
    x_var : str
        Name of the treatment / independent variable.
    y_var : str
        Name of the outcome variable.
    m_var : str
        Name of the mediator variable.
    cluster_var : str, optional
        If provided, bootstrap resamples are clustered by this variable.

    Examples
    --------
    >>> mt = MediationTest(df, "policy", "innovation", "rd_expenditure")
    >>> results = mt.run_all(n_bootstrap=5000)
    >>> print(results["Sobel"].summary())
    """

    def __init__(
        self,
        data: pd.DataFrame,
        x_var: str,
        y_var: str,
        m_var: str,
        cluster_var: str | None = None,
    ):
        self.data = data.dropna(subset=[x_var, y_var, m_var]).copy()
        self.x = self.data[x_var].values.astype(float)
        self.y = self.data[y_var].values.astype(float)
        self.m = self.data[m_var].values.astype(float)
        self.cluster: np.ndarray | None = (
            self.data[cluster_var].values if cluster_var else None
        )

    # ------------------------------------------------------------------
    # Public methods
    # ------------------------------------------------------------------

    def baron_kenny(self) -> MediationResult:
        """
        Baron-Kenny three-step mediation test (1986).

        Step 1: X -> Y significant (total effect c = alpha)
        Step 2: X -> M significant (path a = beta)
        Step 3: M -> Y significant (path b = gamma) AND
                X -> Y reduced (direct effect delta = c' < c in magnitude)

        Returns
        -------
        MediationResult
        """
        alpha = self._regress_ols(self.y, self.x)[0]
        beta = self._regress_ols(self.m, self.x)[0]

        ols2d = self._regress_ols_2d(self.y, self.m, self.x)
        gamma = ols2d.b1   # M -> Y|X (path b)
        delta = ols2d.b2   # X -> Y|M (path c')

        indirect = beta * gamma
        prop: float | None = self._prop_mediated(alpha, indirect)

        conclusions = {
            "Baron-Kenny": abs(gamma) > 0 and abs(delta) < abs(alpha),
        }
        return MediationResult(
            method="Baron-Kenny",
            alpha=alpha,
            beta=beta,
            gamma=gamma,
            delta=delta,
            indirect_effect=indirect,
            indirect_se=None,
            indirect_pvalue=None,
            proportion_mediated=prop,
            ci_lower=None,
            ci_upper=None,
            n_bootstrap=0,
            conclusions=conclusions,
        )

    def sobel(self) -> MediationResult:
        """
        Sobel standard error approximation (1982).

        SE(ab) = sqrt(a^2 * SE(b)^2 + b^2 * SE(a)^2)
        Z      = ab / SE(ab)
        P-value from standard normal two-tailed test.

        Returns
        -------
        MediationResult
        """
        # X -> M: path a = beta
        beta_res = self._regress_ols(self.m, self.x)
        beta = beta_res[0]
        beta_se = beta_res[1]

        # M -> Y|X and X -> Y|M (path b and c')
        ols2d = self._regress_ols_2d(self.y, self.m, self.x)
        gamma = ols2d.b1    # path b
        gamma_se = ols2d.se1
        delta = ols2d.b2    # direct effect

        alpha = self._regress_ols(self.y, self.x)[0]
        indirect = beta * gamma
        indirect_se = float(np.sqrt(beta**2 * gamma_se**2 + gamma**2 * beta_se**2))
        z_stat = indirect / indirect_se if indirect_se > 1e-12 else 0.0
        p_value = float(2 * (1 - stats.norm.cdf(abs(z_stat))))
        prop: float | None = self._prop_mediated(alpha, indirect)

        return MediationResult(
            method="Sobel",
            alpha=alpha,
            beta=beta,
            gamma=gamma,
            delta=delta,
            indirect_effect=indirect,
            indirect_se=indirect_se,
            indirect_pvalue=p_value,
            proportion_mediated=prop,
            ci_lower=None,
            ci_upper=None,
            n_bootstrap=0,
            conclusions={"Sobel": p_value < 0.05},
        )

    def bootstrap_ci(
        self,
        n_bootstrap: int = 5000,
        seed: int = 42,
        ci_level: float = 0.95,
    ) -> MediationResult:
        """
        Bootstrap confidence intervals for the indirect effect (Preacher & Hayes 2008).

        Uses the percentile bootstrap method on the product ab = a_hat * b_hat.

        Parameters
        ----------
        n_bootstrap : int
            Number of bootstrap resamples.
        seed : int
            Random seed for reproducibility.
        ci_level : float
            Confidence level (default 0.95 for 95% CI).

        Returns
        -------
        MediationResult
        """
        rng = np.random.default_rng(seed)
        alpha, beta, gamma, delta = self._get_coefs()

        ab_boots = self._bootstrap_ab(rng, n_bootstrap)

        indirect = beta * gamma
        tail = (1 - ci_level) / 2
        ci_lower = float(np.percentile(ab_boots, tail * 100))
        ci_upper = float(np.percentile(ab_boots, (1 - tail) * 100))
        b_count = max(len(ab_boots), 1)
        p_le = (float(np.sum(ab_boots <= 0.0)) + 1.0) / (b_count + 1.0)
        p_ge = (float(np.sum(ab_boots >= 0.0)) + 1.0) / (b_count + 1.0)
        p_value = float(min(1.0, 2.0 * min(p_le, p_ge)))
        prop: float | None = self._prop_mediated(alpha, indirect)

        return MediationResult(
            method="Bootstrap CI",
            alpha=alpha,
            beta=beta,
            gamma=gamma,
            delta=delta,
            indirect_effect=indirect,
            indirect_se=None,
            indirect_pvalue=p_value,
            proportion_mediated=prop,
            ci_lower=ci_lower,
            ci_upper=ci_upper,
            n_bootstrap=n_bootstrap,
            conclusions={"Bootstrap": ci_lower > 0 or ci_upper < 0},
        )

    def joint_significance_test(self) -> MediationResult:
        """
        Joint significance test (MacKinnon et al. 2002).

        Test H0: a = 0 OR b = 0 by checking that both paths a and b
        are individually significant. This is the most powerful test among
        the Baron-Kenny family.

        Returns
        -------
        MediationResult
        """
        # X -> M: path a
        beta_res = self._regress_ols(self.m, self.x)
        beta = beta_res[0]
        beta_p = beta_res[3]

        # M -> Y|X: path b
        ols2d = self._regress_ols_2d(self.y, self.m, self.x)
        gamma = ols2d.b1
        gamma_p = ols2d.p1
        delta = ols2d.b2

        alpha = self._regress_ols(self.y, self.x)[0]
        indirect = beta * gamma
        prop: float | None = self._prop_mediated(alpha, indirect)
        is_significant = bool(beta_p < 0.05 and gamma_p < 0.05)

        return MediationResult(
            method="Joint Significance",
            alpha=alpha,
            beta=beta,
            gamma=gamma,
            delta=delta,
            indirect_effect=indirect,
            indirect_se=None,
            indirect_pvalue=None,
            proportion_mediated=prop,
            ci_lower=None,
            ci_upper=None,
            n_bootstrap=0,
            conclusions={"Joint Sig": is_significant},
        )

    def run_all(self, n_bootstrap: int = 5000) -> dict[str, MediationResult]:
        """
        Run all four mediation tests and return a dict keyed by method name.

        Parameters
        ----------
        n_bootstrap : int
            Number of bootstrap replications for the Bootstrap CI method.

        Returns
        -------
        dict[str, MediationResult]
        """
        return {
            "Baron-Kenny": self.baron_kenny(),
            "Sobel": self.sobel(),
            "Bootstrap CI": self.bootstrap_ci(n_bootstrap=n_bootstrap),
            "Joint Significance": self.joint_significance_test(),
        }

    # ------------------------------------------------------------------
    # Private helpers
    # ------------------------------------------------------------------

    def _regress_ols(
        self, y: np.ndarray, x: np.ndarray
    ) -> tuple[float, float, float, float]:
        """
        Simple OLS: y = a * x + b + e.

        Returns
        -------
        slope : float
        slope_se : float
        t_stat : float
        p_value : float
        """
        x_arr = np.asarray(x, dtype=float)
        y_arr = np.asarray(y, dtype=float)
        X = np.column_stack([np.ones(len(x_arr)), x_arr])
        beta, *_ = np.linalg.lstsq(X, y_arr, rcond=None)
        resid = y_arr - X @ beta
        n, k = X.shape
        sigma2 = float(np.sum(resid**2) / max(n - k, 1))
        var_beta = float(sigma2) * np.linalg.pinv(X.T @ X)
        se = np.sqrt(np.maximum(np.diag(var_beta), 0.0))
        with np.errstate(divide="ignore", invalid="ignore"):
            t = np.where(se > 1e-15, beta / se, 0.0)
        df = max(n - k, 1)
        p = 2 * (1 - stats.t.cdf(np.abs(t), df=df))
        return float(beta[1]), float(se[1]), float(t[1]), float(p[1])

    def _regress_ols_2d(
        self, y: np.ndarray, x1: np.ndarray, x2: np.ndarray
    ) -> OLS2DResult:
        """
        Multiple OLS: y = b1*x1 + b2*x2 + a + e.

        Returns OLS2DResult(b1, b2, se1, se2, t1, p1).
        """
        y_arr = np.asarray(y, dtype=float)
        x1_arr = np.asarray(x1, dtype=float)
        x2_arr = np.asarray(x2, dtype=float)
        X = np.column_stack([np.ones(len(y_arr)), x1_arr, x2_arr])
        beta, *_ = np.linalg.lstsq(X, y_arr, rcond=None)
        resid = y_arr - X @ beta
        n, k = X.shape
        sigma2 = float(np.sum(resid**2) / max(n - k, 1))
        var_beta = float(sigma2) * np.linalg.pinv(X.T @ X)
        se = np.sqrt(np.maximum(np.diag(var_beta), 0.0))
        with np.errstate(divide="ignore", invalid="ignore"):
            t = np.where(se > 1e-15, beta / se, 0.0)
        df = max(n - k, 1)
        p = 2 * (1 - stats.t.cdf(np.abs(t), df=df))
        return OLS2DResult(
            b1=float(beta[1]),
            b2=float(beta[2]),
            se1=float(se[1]),
            se2=float(se[2]),
            t1=float(t[1]),
            p1=float(p[1]),
        )

    def _get_coefs(self) -> tuple[float, float, float, float]:
        """Return (alpha, beta, gamma, delta) from OLS regressions."""
        alpha = self._regress_ols(self.y, self.x)[0]
        beta = self._regress_ols(self.m, self.x)[0]
        ols2d = self._regress_ols_2d(self.y, self.m, self.x)
        return alpha, beta, ols2d.b1, ols2d.b2

    def _prop_mediated(self, alpha: float, indirect: float) -> float | None:
        """Compute proportion mediated, or None if invalid."""
        if alpha == 0:
            return None
        prop = abs(indirect) / abs(alpha)
        return prop if 0 <= prop <= 1 else None

    def _bootstrap_ab(
        self, rng: np.random.Generator, n_bootstrap: int
    ) -> np.ndarray:
        """
        Compute bootstrap distribution of the indirect effect ab.

        When cluster_var is set, resamples by cluster; otherwise resamples
        individual observations.
        """
        ab_boots = np.empty(n_bootstrap)
        if self.cluster is not None:
            _, cl_inv = np.unique(self.cluster, return_inverse=True)
            n_cl = int(cl_inv.max()) + 1
            cl_rows = [np.flatnonzero(cl_inv == j) for j in range(n_cl)]
            for i in range(n_bootstrap):
                draw = rng.integers(0, n_cl, size=n_cl)
                idx = np.concatenate([cl_rows[j] for j in draw])
                a_hat = self._regress_ols(self.m[idx], self.x[idx])[0]
                b_hat = self._regress_ols_2d(
                    self.y[idx], self.m[idx], self.x[idx]
                ).b1
                ab_boots[i] = a_hat * b_hat
        else:
            for i in range(n_bootstrap):
                idx = rng.integers(0, len(self.x), size=len(self.x))
                a_hat = self._regress_ols(self.m[idx], self.x[idx])[0]
                b_hat = self._regress_ols_2d(
                    self.y[idx], self.m[idx], self.x[idx]
                ).b1
                ab_boots[i] = a_hat * b_hat
        return ab_boots


# ─────────────────────────────────────────────────────────────────────────────
# Top-Journal Mechanism Rigor (Jiang 2022 + Baseline Moderation + Romano-Wolf)
# ─────────────────────────────────────────────────────────────────────────────


@dataclass
class JiangTwoStepResult:
    """Jiang (2022, 《中国工业经济》) two-step mechanism estimate: Treat → M."""

    channel: str
    coef: float
    se: float
    t_stat: float
    pval: float
    n_obs: int
    n_clusters: int | None
    r_squared: float
    m_mean: float
    m_sd: float
    pct_of_mean: float | None
    sd_impact: float | None
    rw_pval: float | None = None
    fdr_qval: float | None = None
    theoretical_link: str = ""
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "channel": self.channel,
            "coef": self.coef,
            "se": self.se,
            "t_stat": self.t_stat,
            "pval": self.pval,
            "n_obs": self.n_obs,
            "n_clusters": self.n_clusters,
            "r_squared": self.r_squared,
            "m_mean": self.m_mean,
            "m_sd": self.m_sd,
            "pct_of_mean": self.pct_of_mean,
            "sd_impact": self.sd_impact,
            "rw_pval": self.rw_pval,
            "fdr_qval": self.fdr_qval,
            "theoretical_link": self.theoretical_link,
            "warnings": list(self.warnings),
        }


@dataclass
class BaselineModerationResult:
    """Moderation using pre-treatment baseline M_i (avoids post-treatment bad controls)."""

    moderator: str
    did_coef: float
    did_se: float
    did_pval: float
    inter_coef: float
    inter_se: float
    inter_pval: float
    n_obs: int
    n_clusters: int | None
    r_squared: float
    used_pre_treatment_mean: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "moderator": self.moderator,
            "did_coef": self.did_coef,
            "did_se": self.did_se,
            "did_pval": self.did_pval,
            "inter_coef": self.inter_coef,
            "inter_se": self.inter_se,
            "inter_pval": self.inter_pval,
            "n_obs": self.n_obs,
            "n_clusters": self.n_clusters,
            "r_squared": self.r_squared,
            "used_pre_treatment_mean": self.used_pre_treatment_mean,
        }


def romano_wolf_stepdown(
    t_stats: Sequence[float] | np.ndarray,
    boot_t_matrix: np.ndarray,
) -> np.ndarray:
    """Romano & Wolf (2005, Econometrica; 2016, JoE) stepdown FWER-adjusted p-values.

    Parameters
    ----------
    t_stats : array-like of shape (S,)
        Observed test statistics (two-sided; compared in absolute value).
    boot_t_matrix : ndarray of shape (B, S)
        Null-centered bootstrap test statistics across B replications and S hypotheses.

    Returns
    -------
    np.ndarray of shape (S,)
        Stepdown FWER-adjusted p-values in original hypothesis order.
    """
    t_obs = np.abs(np.asarray(t_stats, dtype=float))
    boot = np.abs(np.asarray(boot_t_matrix, dtype=float))
    s_count = int(t_obs.shape[0])
    if s_count == 0:
        return np.array([], dtype=float)
    if boot.ndim != 2 or boot.shape[1] != s_count or boot.shape[0] == 0:
        raise ValueError(
            f"boot_t_matrix must have shape (B, {s_count}) with B >= 1, got {boot.shape}"
        )

    b_count = boot.shape[0]
    order = np.argsort(-t_obs)  # descending |t|
    t_sorted = t_obs[order]
    boot_sorted = boot[:, order]

    # Stepdown maximum over remaining hypotheses r >= j
    rw_sorted = np.empty(s_count, dtype=float)
    prev_p = 0.0
    for j in range(s_count):
        max_boot_j = np.max(boot_sorted[:, j:], axis=1)
        p_j = float((1.0 + np.sum(max_boot_j >= t_sorted[j])) / (b_count + 1.0))
        p_j = min(max(p_j, prev_p), 1.0)
        rw_sorted[j] = p_j
        prev_p = p_j

    rw_out = np.empty(s_count, dtype=float)
    rw_out[order] = rw_sorted
    return rw_out


def jiang_two_step(
    df: pd.DataFrame,
    *,
    treat_var: str,
    m_var: str,
    control_vars: Sequence[str] = (),
    unit_col: str | None = None,
    time_col: str | None = None,
    cluster_col: str | None = None,
    theoretical_link: str = "",
) -> JiangTwoStepResult:
    """Jiang (2022, 《中国工业经济》) two-step mechanism test: Treat → M.

    Avoids the Baron-Kenny Step-3 bad-control endogeneity (`Y ~ T + M`).
    Refuses any mechanism variable `m_var` that is also in `control_vars`.
    """
    from scripts.research_framework.gold_tables import (
        _absorb_twoway,
        _cluster_ols_inference,
    )

    controls = list(control_vars)
    if m_var in controls:
        raise ValueError(
            f"Bad-control / same-construct violation: mechanism {m_var!r} cannot also be in control_vars"
        )
    if m_var == treat_var:
        raise ValueError("m_var must be distinct from treat_var")

    req = [m_var, treat_var] + [c for c in controls if c in df.columns]
    if unit_col and unit_col in df.columns:
        req.append(unit_col)
    if time_col and time_col in df.columns:
        req.append(time_col)
    if cluster_col and cluster_col in df.columns:
        req.append(cluster_col)
    sub = df.dropna(subset=list(dict.fromkeys(req))).copy()
    if len(sub) < 5:
        raise ValueError(f"jiang_two_step({m_var}): insufficient non-missing observations ({len(sub)})")

    m_raw = pd.to_numeric(sub[m_var], errors="coerce")
    m_mean = float(m_raw.mean())
    m_sd = float(m_raw.std(ddof=1)) if len(m_raw) > 1 else 0.0

    used_controls = [c for c in controls if c in sub.columns]
    reg_cols = [treat_var] + used_controls
    work = sub[[m_var] + reg_cols].astype(float)

    u_grp = sub[unit_col] if (unit_col and unit_col in sub.columns) else None
    t_grp = sub[time_col] if (time_col and time_col in sub.columns) else None
    work = _absorb_twoway(work, [m_var] + reg_cols, u_grp, t_grp)

    n_abs = 0
    if u_grp is not None:
        n_abs += int(u_grp.nunique())
    if t_grp is not None:
        n_abs += int(t_grp.nunique())
    if u_grp is not None and t_grp is not None:
        n_abs = max(0, n_abs - 1)

    y_vec = work[m_var].to_numpy(dtype=float)
    X_mat = work[reg_cols].to_numpy(dtype=float)
    if u_grp is None and t_grp is None:
        X_mat = np.column_stack([np.ones(len(work), dtype=float), X_mat])
        t_idx = 1
    else:
        t_idx = 0

    cl_name = cluster_col or (unit_col if (unit_col and unit_col in sub.columns) else None)
    cl_vals = sub[cl_name].to_numpy() if (cl_name and cl_name in sub.columns) else None
    beta, se, pvals, n_clusters, _, r2 = _cluster_ols_inference(
        y_vec, X_mat, cl_vals, n_absorbed_fe=n_abs
    )
    coef = float(beta[t_idx])
    se_val = float(se[t_idx])
    pval = float(pvals[t_idx])
    t_stat = float(coef / se_val) if se_val > 0 else 0.0

    pct_mean = float(coef / abs(m_mean) * 100.0) if abs(m_mean) > 1e-12 else None
    sd_imp = float(coef / m_sd) if m_sd > 1e-12 else None
    warns: list[str] = []
    if not theoretical_link.strip():
        warns.append("theoretical_link is empty: Jiang (2022) requires an explicit M→Y theoretical/literature link")

    return JiangTwoStepResult(
        channel=m_var,
        coef=coef,
        se=se_val,
        t_stat=t_stat,
        pval=pval,
        n_obs=int(len(sub)),
        n_clusters=n_clusters,
        r_squared=r2,
        m_mean=m_mean,
        m_sd=m_sd,
        pct_of_mean=pct_mean,
        sd_impact=sd_imp,
        theoretical_link=theoretical_link,
        warnings=warns,
    )


def jiang_two_step_suite(
    df: pd.DataFrame,
    *,
    treat_var: str,
    mechanism_vars: Sequence[str],
    control_vars: Sequence[str] = (),
    unit_col: str | None = None,
    time_col: str | None = None,
    cluster_col: str | None = None,
    n_boot: int = 299,
    seed: int = 42,
) -> list[JiangTwoStepResult]:
    """Run Jiang (2022) two-step mechanism tests across multiple M with BH-FDR & Romano-Wolf FWER."""
    from scripts.research_framework.gold_tables import _absorb_twoway, _cluster_ols_inference
    from scripts.research_framework.robustness_runner import apply_fdr_correction

    results = [
        jiang_two_step(
            df,
            treat_var=treat_var,
            m_var=m,
            control_vars=control_vars,
            unit_col=unit_col,
            time_col=time_col,
            cluster_col=cluster_col,
        )
        for m in mechanism_vars
    ]
    if not results:
        return results

    # BH-FDR q-values
    qvals = apply_fdr_correction([r.pval for r in results], method="bh")
    for r, q in zip(results, qvals):
        r.fdr_qval = float(q)

    # Joint wild-cluster bootstrap across channels for Romano-Wolf stepdown FWER
    s_count = len(results)
    if s_count == 1:
        results[0].rw_pval = results[0].pval
        return results

    controls = [c for c in control_vars if c in df.columns]
    req = [treat_var] + list(mechanism_vars) + controls
    if unit_col and unit_col in df.columns:
        req.append(unit_col)
    if time_col and time_col in df.columns:
        req.append(time_col)
    cl_name = cluster_col or (unit_col if (unit_col and unit_col in df.columns) else None)
    if cl_name and cl_name in df.columns:
        req.append(cl_name)
    sub = df.dropna(subset=list(dict.fromkeys(req))).copy()
    if len(sub) < 5:
        return results

    reg_cols = [treat_var] + controls
    all_cols = list(mechanism_vars) + reg_cols
    work = sub[all_cols].astype(float)
    u_grp = sub[unit_col] if (unit_col and unit_col in sub.columns) else None
    t_grp = sub[time_col] if (time_col and time_col in sub.columns) else None
    work = _absorb_twoway(work, all_cols, u_grp, t_grp)

    n_abs = 0
    if u_grp is not None:
        n_abs += int(u_grp.nunique())
    if t_grp is not None:
        n_abs += int(t_grp.nunique())
    if u_grp is not None and t_grp is not None:
        n_abs = max(0, n_abs - 1)

    X_mat = work[reg_cols].to_numpy(dtype=float)
    if u_grp is None and t_grp is None:
        X_mat = np.column_stack([np.ones(len(work), dtype=float), X_mat])
        t_idx = 1
    else:
        t_idx = 0

    cl_vals = sub[cl_name].to_numpy() if (cl_name and cl_name in sub.columns) else np.arange(len(sub))
    cl_codes, cl_uniques = pd.factorize(cl_vals, sort=False)
    n_clusters = int(len(cl_uniques))

    # Restricted residuals per channel under H0: beta_treat = 0
    keep_cols = [j for j in range(X_mat.shape[1]) if j != t_idx]
    X_r = X_mat[:, keep_cols] if keep_cols else None
    y_hat_0_list: list[np.ndarray] = []
    resid_0_list: list[np.ndarray] = []
    for m in mechanism_vars:
        y_m = work[m].to_numpy(dtype=float)
        if X_r is not None and X_r.shape[1] > 0:
            b_r = np.linalg.pinv(X_r.T @ X_r) @ (X_r.T @ y_m)
            yh = X_r @ b_r
        else:
            yh = np.zeros_like(y_m)
        y_hat_0_list.append(yh)
        resid_0_list.append(y_m - yh)

    u_codes_fe: np.ndarray | None = None
    u_counts_fe: np.ndarray | None = None
    t_codes_fe: np.ndarray | None = None
    t_counts_fe: np.ndarray | None = None
    if u_grp is not None:
        u_codes_fe, _ = pd.factorize(u_grp, sort=False)
        u_counts_fe = np.bincount(u_codes_fe).astype(float)
        u_counts_fe[u_counts_fe == 0] = 1.0
    if t_grp is not None:
        t_codes_fe, _ = pd.factorize(t_grp, sort=False)
        t_counts_fe = np.bincount(t_codes_fe).astype(float)
        t_counts_fe[t_counts_fe == 0] = 1.0

    def _project_fe(vec: np.ndarray) -> np.ndarray:
        if u_codes_fe is None and t_codes_fe is None:
            return vec
        out = vec.copy()
        if u_codes_fe is not None and t_codes_fe is None:
            assert u_counts_fe is not None
            u_sums = np.bincount(u_codes_fe, weights=out, minlength=len(u_counts_fe))
            return out - (u_sums / u_counts_fe)[u_codes_fe]
        if t_codes_fe is not None and u_codes_fe is None:
            assert t_counts_fe is not None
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

    rng = np.random.default_rng(seed)
    boot_t = np.zeros((n_boot, s_count), dtype=float)
    for b in range(n_boot):
        v = rng.choice((-1.0, 1.0), size=n_clusters)
        w = v[cl_codes]
        for s_idx in range(s_count):
            y_star = _project_fe(y_hat_0_list[s_idx] + resid_0_list[s_idx] * w)
            beta_s, se_s, _, _, _, _ = _cluster_ols_inference(
                y_star, X_mat, cl_vals, n_absorbed_fe=n_abs
            )
            boot_t[b, s_idx] = float(beta_s[t_idx] / se_s[t_idx]) if se_s[t_idx] > 1e-15 else 0.0

    rw_pvals = romano_wolf_stepdown([r.t_stat for r in results], boot_t)
    for r, rwp in zip(results, rw_pvals):
        r.rw_pval = float(rwp)
    return results


def baseline_moderation(
    df: pd.DataFrame,
    *,
    y_var: str,
    did_var: str,
    moderator_var: str,
    control_vars: Sequence[str] = (),
    unit_col: str | None = None,
    time_col: str | None = None,
    post_col: str | None = None,
    cluster_col: str | None = None,
    freeze_pre_treatment: bool = True,
) -> BaselineModerationResult:
    """Moderation mechanism test using pre-treatment baseline M_i (avoids bad controls).

    When ``freeze_pre_treatment=True`` and ``unit_col`` + ``post_col`` are supplied,
    computes each unit's pre-treatment mean ``Base_M_i`` so the moderator is strictly
    predetermined and unaffected by the policy shock.
    """
    from scripts.research_framework.gold_tables import (
        _absorb_twoway,
        _cluster_ols_inference,
    )

    req = [y_var, did_var, moderator_var] + [c for c in control_vars if c in df.columns]
    for opt in (unit_col, time_col, post_col, cluster_col):
        if opt and opt in df.columns and opt not in req:
            req.append(opt)
    sub = df.dropna(subset=list(dict.fromkeys(req))).copy()
    if len(sub) < 6:
        raise ValueError(f"baseline_moderation: insufficient observations ({len(sub)})")

    used_pre = False
    if freeze_pre_treatment and unit_col and unit_col in sub.columns and post_col and post_col in sub.columns:
        pre_rows = sub[pd.to_numeric(sub[post_col], errors="coerce") == 0]
        if not pre_rows.empty:
            base_map = pre_rows.groupby(unit_col)[moderator_var].mean()
            sub["_base_m"] = sub[unit_col].map(base_map)
            sub = sub.dropna(subset=["_base_m"]).copy()
            used_pre = True
        else:
            sub["_base_m"] = pd.to_numeric(sub[moderator_var], errors="coerce")
    else:
        sub["_base_m"] = pd.to_numeric(sub[moderator_var], errors="coerce")

    sub["_did_x_base_m"] = pd.to_numeric(sub[did_var], errors="coerce") * sub["_base_m"]

    used_controls = [c for c in control_vars if c in sub.columns and c != moderator_var]
    # If unit FE is absorbed and _base_m is time-invariant, drop main _base_m to avoid collinearity
    u_grp = sub[unit_col] if (unit_col and unit_col in sub.columns) else None
    t_grp = sub[time_col] if (time_col and time_col in sub.columns) else None
    reg_cols = [did_var, "_did_x_base_m"]
    if u_grp is None or not used_pre:
        reg_cols.append("_base_m")
    reg_cols.extend(used_controls)

    work = sub[[y_var] + reg_cols].astype(float)
    work = _absorb_twoway(work, [y_var] + reg_cols, u_grp, t_grp)

    n_abs = 0
    if u_grp is not None:
        n_abs += int(u_grp.nunique())
    if t_grp is not None:
        n_abs += int(t_grp.nunique())
    if u_grp is not None and t_grp is not None:
        n_abs = max(0, n_abs - 1)

    y_vec = work[y_var].to_numpy(dtype=float)
    X_mat = work[reg_cols].to_numpy(dtype=float)
    if u_grp is None and t_grp is None:
        X_mat = np.column_stack([np.ones(len(work), dtype=float), X_mat])
        did_idx, inter_idx = 1, 2
    else:
        did_idx, inter_idx = 0, 1

    cl_name = cluster_col or (unit_col if (unit_col and unit_col in sub.columns) else None)
    cl_vals = sub[cl_name].to_numpy() if (cl_name and cl_name in sub.columns) else None
    beta, se, pvals, n_clusters, _, r2 = _cluster_ols_inference(
        y_vec, X_mat, cl_vals, n_absorbed_fe=n_abs
    )
    return BaselineModerationResult(
        moderator=moderator_var,
        did_coef=float(beta[did_idx]),
        did_se=float(se[did_idx]),
        did_pval=float(pvals[did_idx]),
        inter_coef=float(beta[inter_idx]),
        inter_se=float(se[inter_idx]),
        inter_pval=float(pvals[inter_idx]),
        n_obs=int(len(sub)),
        n_clusters=n_clusters,
        r_squared=r2,
        used_pre_treatment_mean=used_pre,
    )
