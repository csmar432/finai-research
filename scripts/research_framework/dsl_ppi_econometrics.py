"""
dsl_ppi_econometrics.py — Debiased Text-as-Data Econometrics (PPI++ & DSL).

Implements design-based debiasing estimators for regressions using LLM-predicted
or ML-predicted variables with arbitrary (including treatment-correlated /
non-classical) measurement error:

1. ``StratifiedAuditSampler``:
   Reproducible stratified gold-standard audit sampler (by treatment, stratum,
   and/or predicted class) returning audit indices, masks, and strictly positive
   inclusion probabilities ``pi_i = P(R_i = 1 | S_i)``.

2. ``PPIRegressor`` (Angelopoulos et al. 2023 *Science*; Angelopoulos, Duchi &
   Zrnic 2024 *JMLR* PPI++):
   Doubly-robust Prediction-Powered Inference with optimal power-tuning
   ``lambda*`` and valid asymptotic SE / 95% CI for:
   - OLS (``mode="ols"``)
   - Two-Way Fixed Effects DID with absorbed unit & time FE (``mode="twfe_did"``)
   - Two-Stage Least Squares IV (``mode="iv_2sls"``)
   when outcomes ``Y_hat`` are LLM-predicted with non-classical measurement error.

3. ``DSLEstimator`` (Egami et al. 2024 *APSR* Design-Based Supervised Learning):
   Doubly-robust GMM / M-estimation correcting outcome-side (``Y_hat``),
   regressor-side (``X_hat``), or joint (``Y_hat`` and ``X_hat``) LLM
   classification error using gold-standard audit labels and inverse probability
   weights, returning naive vs. debiased estimates, SE, 95% CI, ``lambda*``,
   and an ``audit_block()`` dict formatted for ``empirical_package.json``'s
   ``dsl_ppi_audit`` field.
"""

from __future__ import annotations

__all__ = [
    "AuditSample",
    "StratifiedAuditSampler",
    "DebiasedRegressionResult",
    "PPIRegressor",
    "DSLEstimator",
]

import logging
from dataclasses import dataclass, field
from typing import Any, Literal, Sequence

import numpy as np
import pandas as pd
from scipy import stats

logger = logging.getLogger(__name__)


# ─── Internal Numeric Helpers ────────────────────────────────────────────────


def _to_1d_float(arr: Any, name: str) -> np.ndarray:
    """Convert array-like to contiguous 1D float64 numpy array."""
    out = np.asarray(arr, dtype=np.float64)
    if out.ndim != 1:
        raise ValueError(f"{name} must be 1-dimensional, got shape {out.shape}")
    return out


def _to_2d_design(
    X: Any,
    *,
    add_constant: bool = False,
    feature_names: Sequence[str] | None = None,
) -> tuple[np.ndarray, list[str]]:
    """Convert X (DataFrame, Series, 1D/2D array) to 2D float64 matrix + names."""
    names: list[str]
    if isinstance(X, pd.DataFrame):
        names = [str(c) for c in X.columns]
        mat = X.to_numpy(dtype=np.float64)
    elif isinstance(X, pd.Series):
        names = [str(X.name) if X.name is not None else "x0"]
        mat = X.to_numpy(dtype=np.float64).reshape(-1, 1)
    else:
        mat = np.asarray(X, dtype=np.float64)
        if mat.ndim == 1:
            mat = mat.reshape(-1, 1)
        elif mat.ndim != 2:
            raise ValueError(f"Design matrix must be 1D or 2D, got shape {mat.shape}")
        if feature_names is not None:
            names = [str(n) for n in feature_names]
            if len(names) != mat.shape[1]:
                raise ValueError(
                    f"feature_names length ({len(names)}) != X columns ({mat.shape[1]})"
                )
        else:
            names = [f"x{j}" for j in range(mat.shape[1])]

    if add_constant:
        # Avoid adding a duplicate intercept if a constant column already exists.
        has_const = any(
            np.all(np.isfinite(mat[:, j])) and np.allclose(mat[:, j], 1.0)
            for j in range(mat.shape[1])
        )
        if not has_const:
            mat = np.column_stack([np.ones(mat.shape[0], dtype=np.float64), mat])
            names = ["const", *names]

    return mat, names


def _resolve_audit_mask_and_pi(
    n_total: int,
    *,
    y_true: np.ndarray | None = None,
    X_true: np.ndarray | None = None,
    audit_mask: Any = None,
    audit_indices: Any = None,
    inclusion_probs: Any = None,
) -> tuple[np.ndarray, np.ndarray]:
    """Resolve boolean audit mask R and inclusion probabilities pi (length N)."""
    if audit_mask is not None and audit_indices is not None:
        raise ValueError("Provide at most one of audit_mask or audit_indices.")

    if audit_mask is not None:
        mask = np.asarray(audit_mask, dtype=bool)
        if mask.shape != (n_total,):
            raise ValueError(
                f"audit_mask must have shape ({n_total},), got {mask.shape}"
            )
    elif audit_indices is not None:
        idx = np.asarray(audit_indices, dtype=np.int64)
        if idx.ndim != 1:
            raise ValueError("audit_indices must be 1-dimensional.")
        if np.any((idx < 0) | (idx >= n_total)):
            raise ValueError("audit_indices contains out-of-bounds indices.")
        mask = np.zeros(n_total, dtype=bool)
        mask[idx] = True
    else:
        # Infer audit mask from finite entries of y_true / X_true.
        mask = np.ones(n_total, dtype=bool)
        if y_true is not None:
            mask &= np.isfinite(y_true)
        if X_true is not None:
            mask &= np.all(np.isfinite(X_true), axis=1)

    n_audit = int(mask.sum())
    if n_audit < 2:
        raise ValueError(f"At least 2 audited observations required, got {n_audit}.")

    if inclusion_probs is None:
        pi = np.full(n_total, n_audit / float(n_total), dtype=np.float64)
    elif np.isscalar(inclusion_probs):
        pi_val = float(inclusion_probs)
        pi = np.full(n_total, pi_val, dtype=np.float64)
    else:
        pi = _to_1d_float(inclusion_probs, "inclusion_probs")
        if pi.shape != (n_total,):
            raise ValueError(
                f"inclusion_probs must have length {n_total}, got {pi.shape[0]}"
            )

    if np.any(~np.isfinite(pi)) or np.any(pi <= 0.0) or np.any(pi > 1.0 + 1e-12):
        raise ValueError(
            "All inclusion_probs must satisfy 0 < pi_i <= 1 (positivity requirement)."
        )
    pi = np.clip(pi, 1e-12, 1.0)
    return mask, pi


def _demean_twoway(
    arr: np.ndarray,
    unit_ids: np.ndarray,
    time_ids: np.ndarray,
    *,
    tol: float = 1e-10,
    max_iter: int = 200,
) -> np.ndarray:
    """Absorb unit and time fixed effects via alternating projections (FWL).

    Works for both balanced (converges in 1 pass) and unbalanced panels.
    Accepts 1D or 2D arrays; returns same shape.
    """
    is_1d = arr.ndim == 1
    work = arr.astype(np.float64, copy=True)
    if is_1d:
        work = work.reshape(-1, 1)

    _, u_inv = np.unique(unit_ids, return_inverse=True)
    _, t_inv = np.unique(time_ids, return_inverse=True)
    n_u = int(u_inv.max()) + 1
    n_t = int(t_inv.max()) + 1

    u_counts = np.bincount(u_inv, minlength=n_u).astype(np.float64)[:, None]
    t_counts = np.bincount(t_inv, minlength=n_t).astype(np.float64)[:, None]

    for _ in range(max_iter):
        prev = work.copy()

        # Subtract unit means
        u_sums = np.zeros((n_u, work.shape[1]), dtype=np.float64)
        np.add.at(u_sums, u_inv, work)
        work -= (u_sums / u_counts)[u_inv]

        # Subtract time means
        t_sums = np.zeros((n_t, work.shape[1]), dtype=np.float64)
        np.add.at(t_sums, t_inv, work)
        work -= (t_sums / t_counts)[t_inv]

        if np.max(np.abs(work - prev)) < tol:
            break

    return work.ravel() if is_1d else work


def _sandwich_cov(
    bread: np.ndarray,
    scores: np.ndarray,
    *,
    clusters: np.ndarray | None = None,
    dof_correction: float = 1.0,
) -> tuple[np.ndarray, int | None]:
    """Compute HC or cluster-robust sandwich covariance: bread @ meat @ bread.T."""
    n = scores.shape[0]
    if clusters is not None:
        _, c_inv = np.unique(clusters, return_inverse=True)
        n_clusters = int(c_inv.max()) + 1
        if n_clusters < 2:
            raise ValueError("At least 2 clusters are required for cluster-robust SE.")
        c_scores = np.zeros((n_clusters, scores.shape[1]), dtype=np.float64)
        np.add.at(c_scores, c_inv, scores)
        scale = (n_clusters / float(n_clusters - 1)) * dof_correction
        meat = scale * (c_scores.T @ c_scores)
        return bread @ meat @ bread.T, n_clusters

    scale = (n / float(max(n - scores.shape[1], 1))) * dof_correction
    meat = scale * (scores.T @ scores)
    return bread @ meat @ bread.T, None


def _safe_inv(mat: np.ndarray) -> np.ndarray:
    """Invert square matrix with Moore-Penrose fallback for near-singular cases."""
    try:
        return np.linalg.inv(mat)
    except np.linalg.LinAlgError:
        logger.warning("Matrix near-singular; falling back to pseudo-inverse.")
        return np.linalg.pinv(mat)


def _normal_inference(
    coef: np.ndarray,
    se: np.ndarray,
    alpha: float = 0.05,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (ci_low, ci_high, p_value) under normal asymptotic approximation."""
    z_crit = float(stats.norm.ppf(1.0 - alpha / 2.0))
    ci_low = coef - z_crit * se
    ci_high = coef + z_crit * se
    with np.errstate(divide="ignore", invalid="ignore"):
        z_stat = np.where(se > 0, coef / se, np.nan)
    p_val = 2.0 * (1.0 - stats.norm.cdf(np.abs(z_stat)))
    return ci_low, ci_high, p_val


def _safe_corr(a: np.ndarray, b: np.ndarray) -> float | None:
    """Pearson correlation returning None if degenerate."""
    if a.size < 2 or np.std(a) < 1e-12 or np.std(b) < 1e-12:
        return None
    val = float(np.corrcoef(a, b)[0, 1])
    return val if np.isfinite(val) else None


def _resolve_target_idx(
    param_names: list[str],
    target_param: str | int | None,
) -> int:
    """Pick the default target parameter index (first non-constant if omitted)."""
    if target_param is None:
        for idx, name in enumerate(param_names):
            if name != "const":
                return idx
        return 0
    if isinstance(target_param, int):
        if target_param < 0 or target_param >= len(param_names):
            raise IndexError(
                f"target_param index {target_param} out of range for {len(param_names)} params"
            )
        return target_param
    if target_param in param_names:
        return param_names.index(target_param)
    raise KeyError(
        f"target_param {target_param!r} not found in param_names {param_names}"
    )


# ─── 1. Stratified Gold-Standard Audit Sampler ──────────────────────────────


@dataclass
class AuditSample:
    """Result of stratified gold-standard audit sampling."""

    audit_indices: np.ndarray
    inclusion_probs: np.ndarray
    audit_mask: np.ndarray
    stratum_labels: np.ndarray
    stratum_summary: dict[str, dict[str, float | int]]
    n_total: int
    n_audit: int
    seed: int | None

    def to_dict(self) -> dict[str, Any]:
        """Serialize summary metadata to JSON-compatible dict."""
        return {
            "n_total": self.n_total,
            "n_audit": self.n_audit,
            "audit_fraction": round(self.n_audit / max(self.n_total, 1), 6),
            "min_inclusion_prob": float(np.min(self.inclusion_probs)),
            "max_inclusion_prob": float(np.max(self.inclusion_probs)),
            "n_strata": len(self.stratum_summary),
            "seed": self.seed,
            "stratum_summary": self.stratum_summary,
        }


class StratifiedAuditSampler:
    """Stratified gold-standard audit sampler with exact inclusion probabilities.

    Constructs composite strata from any combination of ``treatment``,
    ``stratum``, and ``predicted_class`` indicators, allocates the audit budget
    according to ``proportional``, ``equal``, or ``neyman`` allocation while
    enforcing positivity (``pi_i > 0`` for every unit), and samples without
    replacement within each stratum using a reproducible RNG seed.
    """

    def __init__(self, seed: int | None = 42, min_per_stratum: int = 2) -> None:
        if min_per_stratum < 1:
            raise ValueError("min_per_stratum must be >= 1.")
        self.seed = seed
        self.min_per_stratum = min_per_stratum

    def sample(
        self,
        *,
        n_audit: int | None = None,
        audit_fraction: float | None = None,
        strata: Sequence[Any] | np.ndarray | pd.Series | None = None,
        treatment: Sequence[Any] | np.ndarray | pd.Series | None = None,
        predicted_class: Sequence[Any] | np.ndarray | pd.Series | None = None,
        allocation: Literal["proportional", "equal", "neyman"] = "proportional",
        neyman_std: Sequence[float] | np.ndarray | None = None,
        n_total: int | None = None,
    ) -> AuditSample:
        """Draw a stratified audit sample and compute inclusion probabilities."""
        parts: list[tuple[str, np.ndarray]] = []
        for label, seq in (
            ("T", treatment),
            ("S", strata),
            ("Yhat", predicted_class),
        ):
            if seq is not None:
                arr = np.asarray(seq)
                if arr.ndim != 1:
                    raise ValueError(f"{label} must be 1-dimensional.")
                parts.append((label, arr))

        if parts:
            inferred_n = parts[0][1].shape[0]
            for label, arr in parts[1:]:
                if arr.shape[0] != inferred_n:
                    raise ValueError(
                        f"Length mismatch: {label} has {arr.shape[0]} rows, expected {inferred_n}."
                    )
            if n_total is not None and n_total != inferred_n:
                raise ValueError(
                    f"n_total ({n_total}) does not match input length ({inferred_n})."
                )
            n_total = inferred_n
        elif n_total is None:
            raise ValueError(
                "Provide at least one of strata/treatment/predicted_class or n_total."
            )

        if n_total < 2:
            raise ValueError(f"n_total must be >= 2, got {n_total}.")

        if n_audit is None and audit_fraction is None:
            raise ValueError("Provide either n_audit or audit_fraction.")
        if n_audit is not None and audit_fraction is not None:
            raise ValueError("Provide only one of n_audit or audit_fraction.")
        if audit_fraction is not None:
            if not (0.0 < audit_fraction <= 1.0):
                raise ValueError("audit_fraction must be in (0, 1].")
            n_audit = max(1, int(round(audit_fraction * n_total)))
        assert n_audit is not None
        if n_audit < 1 or n_audit > n_total:
            raise ValueError(f"n_audit ({n_audit}) must be in [1, {n_total}].")

        # Build composite stratum label for each unit
        if parts:
            stratum_labels = np.array(
                [
                    "|".join(f"{name}={arr[i]}" for name, arr in parts)
                    for i in range(n_total)
                ],
                dtype=object,
            )
        else:
            stratum_labels = np.full(n_total, "all", dtype=object)

        unique_strata = list(dict.fromkeys(stratum_labels.tolist()))
        stratum_indices = {
            s: np.flatnonzero(stratum_labels == s) for s in unique_strata
        }
        stratum_sizes = {s: int(idx.size) for s, idx in stratum_indices.items()}

        if n_audit < len(unique_strata):
            raise ValueError(
                f"n_audit ({n_audit}) is smaller than the number of strata "
                f"({len(unique_strata)}); cannot guarantee positive inclusion "
                f"probabilities for all strata."
            )

        # Compute allocation weights per stratum
        if allocation == "proportional":
            raw_weights = {s: float(stratum_sizes[s]) for s in unique_strata}
        elif allocation == "equal":
            raw_weights = {s: 1.0 for s in unique_strata}
        elif allocation == "neyman":
            if neyman_std is None:
                raw_weights = {s: float(stratum_sizes[s]) for s in unique_strata}
            else:
                std_arr = _to_1d_float(neyman_std, "neyman_std")
                if std_arr.shape[0] != n_total:
                    raise ValueError("neyman_std length must equal n_total.")
                raw_weights = {
                    s: float(stratum_sizes[s])
                    * max(float(np.std(std_arr[stratum_indices[s]])), 1e-6)
                    for s in unique_strata
                }
        else:
            raise ValueError(
                f"Unknown allocation {allocation!r}; expected 'proportional', 'equal', or 'neyman'."
            )

        # Allocate integer sample sizes respecting min_s <= n_s <= N_s and sum == n_audit
        min_req = {
            s: min(self.min_per_stratum, stratum_sizes[s]) for s in unique_strata
        }
        if sum(min_req.values()) > n_audit:
            # Relax floor to 1 per stratum while preserving positivity
            min_req = {s: 1 for s in unique_strata}

        alloc = dict(min_req)
        remaining = n_audit - sum(alloc.values())

        while remaining > 0:
            eligible = [s for s in unique_strata if alloc[s] < stratum_sizes[s]]
            if not eligible:
                break
            total_w = sum(raw_weights[s] for s in eligible)
            if total_w <= 0:
                total_w = float(len(eligible))
                shares = {s: remaining / total_w for s in eligible}
            else:
                shares = {s: remaining * raw_weights[s] / total_w for s in eligible}

            # Floor step capped by stratum capacity
            added = 0
            remainders: list[tuple[float, str]] = []
            for s in eligible:
                cap = stratum_sizes[s] - alloc[s]
                inc = min(int(np.floor(shares[s])), cap)
                alloc[s] += inc
                added += inc
                if alloc[s] < stratum_sizes[s]:
                    remainders.append((shares[s] - np.floor(shares[s]), s))

            remaining -= added
            if remaining <= 0:
                break

            # Largest-remainder tie-break for leftover units
            remainders.sort(key=lambda item: (-item[0], item[1]))
            progressed = False
            for _, s in remainders:
                if remaining <= 0:
                    break
                if alloc[s] < stratum_sizes[s]:
                    alloc[s] += 1
                    remaining -= 1
                    progressed = True
            if not progressed:
                break

        rng = np.random.default_rng(self.seed)
        selected: list[np.ndarray] = []
        inclusion_probs = np.zeros(n_total, dtype=np.float64)
        stratum_summary: dict[str, dict[str, float | int]] = {}

        for s in unique_strata:
            idx_s = stratum_indices[s]
            n_s = alloc[s]
            N_s = stratum_sizes[s]
            pi_s = n_s / float(N_s)
            chosen = rng.choice(idx_s, size=n_s, replace=False)
            selected.append(chosen)
            inclusion_probs[idx_s] = pi_s
            stratum_summary[str(s)] = {
                "n_pop": N_s,
                "n_audit": n_s,
                "inclusion_prob": round(pi_s, 6),
            }

        audit_indices = np.sort(np.concatenate(selected)).astype(np.int64)
        audit_mask = np.zeros(n_total, dtype=bool)
        audit_mask[audit_indices] = True

        return AuditSample(
            audit_indices=audit_indices,
            inclusion_probs=inclusion_probs,
            audit_mask=audit_mask,
            stratum_labels=stratum_labels.astype(str),
            stratum_summary=stratum_summary,
            n_total=n_total,
            n_audit=int(audit_indices.size),
            seed=self.seed,
        )

    def sample_dataframe(
        self,
        df: pd.DataFrame,
        *,
        n_audit: int | None = None,
        audit_fraction: float | None = None,
        treatment_col: str | None = None,
        strata_col: str | None = None,
        predicted_col: str | None = None,
        allocation: Literal["proportional", "equal", "neyman"] = "proportional",
    ) -> AuditSample:
        """Convenience wrapper to draw an audit sample directly from a DataFrame."""
        return self.sample(
            n_audit=n_audit,
            audit_fraction=audit_fraction,
            treatment=df[treatment_col] if treatment_col is not None else None,
            strata=df[strata_col] if strata_col is not None else None,
            predicted_class=df[predicted_col] if predicted_col is not None else None,
            allocation=allocation,
            n_total=len(df),
        )


# ─── Shared Result Object ────────────────────────────────────────────────────


@dataclass
class DebiasedRegressionResult:
    """Unified result container for PPIRegressor and DSLEstimator."""

    method: str  # "PPI++" or "DSL"
    estimator_mode: str  # "ols", "twfe_did", "iv_2sls"
    error_side: str  # "outcome", "regressor", "both"
    param_names: list[str]
    target_param: str
    naive_coef: np.ndarray
    naive_se: np.ndarray
    naive_ci_low: np.ndarray
    naive_ci_high: np.ndarray
    naive_p_value: np.ndarray
    debiased_coef: np.ndarray
    debiased_se: np.ndarray
    debiased_ci_low: np.ndarray
    debiased_ci_high: np.ndarray
    debiased_p_value: np.ndarray
    audit_only_coef: np.ndarray
    audit_only_se: np.ndarray
    lambda_star: float
    n_total: int
    n_audit: int
    cov_matrix: np.ndarray
    diagnostics: dict[str, Any] = field(default_factory=dict)
    alpha: float = 0.05

    @property
    def _target_idx(self) -> int:
        return self.param_names.index(self.target_param)

    @property
    def beta_hat(self) -> float:
        """Debiased point estimate for ``target_param``."""
        return float(self.debiased_coef[self._target_idx])

    @property
    def se(self) -> float:
        """Debiased standard error for ``target_param``."""
        return float(self.debiased_se[self._target_idx])

    @property
    def ci(self) -> tuple[float, float]:
        """Debiased confidence interval for ``target_param``."""
        idx = self._target_idx
        return (float(self.debiased_ci_low[idx]), float(self.debiased_ci_high[idx]))

    @property
    def p_value(self) -> float:
        """Debiased two-sided p-value for ``target_param``."""
        return float(self.debiased_p_value[self._target_idx])

    @property
    def naive_beta_hat(self) -> float:
        """Naive point estimate for ``target_param``."""
        return float(self.naive_coef[self._target_idx])

    def audit_block(self, target_param: str | int | None = None) -> dict[str, Any]:
        """Build a JSON-serializable dict for ``empirical_package.json['dsl_ppi_audit']``."""
        idx = (
            self._target_idx
            if target_param is None
            else _resolve_target_idx(self.param_names, target_param)
        )
        t_name = self.param_names[idx]

        naive_c = float(self.naive_coef[idx])
        debiased_c = float(self.debiased_coef[idx])
        bias_corr = debiased_c - naive_c
        rel_bias = (
            round(100.0 * (naive_c - debiased_c) / abs(debiased_c), 3)
            if abs(debiased_c) > 1e-12
            else None
        )
        audit_se = float(self.audit_only_se[idx])
        se_ratio = (
            round(float(self.debiased_se[idx]) / audit_se, 4)
            if np.isfinite(audit_se) and audit_se > 1e-12
            else None
        )

        all_params: dict[str, dict[str, float]] = {}
        for j, name in enumerate(self.param_names):
            all_params[name] = {
                "naive_coef": float(self.naive_coef[j]),
                "naive_se": float(self.naive_se[j]),
                "debiased_coef": float(self.debiased_coef[j]),
                "se": float(self.debiased_se[j]),
                "ci_low": float(self.debiased_ci_low[j]),
                "ci_high": float(self.debiased_ci_high[j]),
                "p_value": float(self.debiased_p_value[j]),
                "audit_only_coef": float(self.audit_only_coef[j]),
                "audit_only_se": float(self.audit_only_se[j]),
            }

        return {
            "method": self.method,
            "estimator_mode": self.estimator_mode,
            "error_side": self.error_side,
            "n_total": int(self.n_total),
            "n_audit": int(self.n_audit),
            "audit_fraction": round(self.n_audit / float(self.n_total), 6),
            "lambda_star": round(float(self.lambda_star), 6),
            "alpha": float(self.alpha),
            "target_param": t_name,
            "naive": {
                "coef": naive_c,
                "se": float(self.naive_se[idx]),
                "ci_low": float(self.naive_ci_low[idx]),
                "ci_high": float(self.naive_ci_high[idx]),
                "p_value": float(self.naive_p_value[idx]),
            },
            "debiased": {
                "coef": debiased_c,
                "se": float(self.debiased_se[idx]),
                "ci_low": float(self.debiased_ci_low[idx]),
                "ci_high": float(self.debiased_ci_high[idx]),
                "p_value": float(self.debiased_p_value[idx]),
            },
            "audit_only": {
                "coef": float(self.audit_only_coef[idx]),
                "se": audit_se,
            },
            "bias_correction": float(bias_corr),
            "relative_bias_pct": rel_bias,
            "se_ratio_vs_audit_only": se_ratio,
            "all_params": all_params,
            "diagnostics": dict(self.diagnostics),
            "source_type": "llm_annotated_debiased",
        }

    def summary(self) -> str:
        """Render a concise tabular summary comparing Naive vs Debiased estimates."""
        lines = [
            f"=== {self.method} Debiased Estimation ({self.estimator_mode}, error={self.error_side}) ===",
            f"N={self.n_total}, n_audit={self.n_audit} ({100.0 * self.n_audit / self.n_total:.1f}%), "
            f"lambda*={self.lambda_star:.4f}, target={self.target_param}",
            f"{'Param':<18} {'Naive':>10} {'Debiased':>10} {'SE':>9} {'95% CI':>22} {'p-val':>8}",
            "-" * 82,
        ]
        for j, name in enumerate(self.param_names):
            ci_str = f"[{self.debiased_ci_low[j]: .4f}, {self.debiased_ci_high[j]: .4f}]"
            lines.append(
                f"{name:<18} {self.naive_coef[j]:>10.4f} {self.debiased_coef[j]:>10.4f} "
                f"{self.debiased_se[j]:>9.4f} {ci_str:>22} {self.debiased_p_value[j]:>8.4f}"
            )
        return "\n".join(lines)


# ─── 2. PPIRegressor (Angelopoulos et al. 2023 Science / PPI++) ─────────────


class PPIRegressor:
    """Prediction-Powered Inference (PPI++) for OLS, TWFE-DID, and 2SLS IV.

    Uses the design-based doubly-robust pseudo-outcome:
        ``Y_tilde_i(lambda) = lambda * Y_hat_i + (R_i / pi_i) * (Y_i - lambda * Y_hat_i)``

    which satisfies ``E_R[Y_tilde_i(lambda) | X, Y, Y_hat] = Y_i`` for every
    ``lambda`` and under arbitrary non-classical measurement error in ``Y_hat``.
    Optimal ``lambda*`` minimizes the asymptotic variance of the target
    coefficient (or trace of the covariance matrix) and is clipped to ``[0, 1]``
    by default.
    """

    def __init__(
        self,
        *,
        alpha: float = 0.05,
        clip_lambda: bool = True,
        tune_target: Literal["target", "trace"] = "target",
    ) -> None:
        if not (0.0 < alpha < 1.0):
            raise ValueError("alpha must be in (0, 1).")
        self.alpha = alpha
        self.clip_lambda = clip_lambda
        self.tune_target = tune_target

    def _compute_optimal_lambda(
        self,
        H_inv_Z: np.ndarray,
        y_true_audit: np.ndarray,
        y_hat_audit: np.ndarray,
        pi_audit: np.ndarray,
        target_idx: int,
    ) -> float:
        """Compute closed-form PPI++ optimal power-tuning parameter lambda*."""
        if self.tune_target == "target":
            w_i = H_inv_Z[:, target_idx] ** 2
        else:
            w_i = np.sum(H_inv_Z ** 2, axis=1)

        # Sampling variance weight: (1 - pi_i) / pi_i, IPW-estimated via 1 / pi_i
        ipw_var_w = ((1.0 - pi_audit) / (pi_audit ** 2)) * w_i
        denom = float(np.sum(ipw_var_w * (y_hat_audit ** 2)))
        if denom <= 1e-12:
            return 0.0
        numer = float(np.sum(ipw_var_w * y_hat_audit * y_true_audit))
        lam = numer / denom
        if self.clip_lambda:
            lam = float(np.clip(lam, 0.0, 1.0))
        return float(lam)

    def _fit_linear_core(
        self,
        *,
        X_reg: np.ndarray,
        X_instr: np.ndarray,
        y_hat: np.ndarray,
        y_true: np.ndarray,
        audit_mask: np.ndarray,
        pi: np.ndarray,
        param_names: list[str],
        target_param: str | int | None,
        mode: str,
        lambda_: float | None,
        clusters: np.ndarray | None,
        unit_ids: np.ndarray | None = None,
        time_ids: np.ndarray | None = None,
        fe_dof: int = 0,
        first_stage_f: float | None = None,
    ) -> DebiasedRegressionResult:
        """Core linear PPI++ engine shared across OLS, TWFE-DID, and 2SLS IV."""
        n_total, p = X_reg.shape
        target_idx = _resolve_target_idx(param_names, target_param)
        target_name = param_names[target_idx]

        # Strictly isolate audited y_true so unaudited rows can never leak
        y_true_masked = np.zeros(n_total, dtype=np.float64)
        y_true_masked[audit_mask] = y_true[audit_mask]
        if not np.all(np.isfinite(y_true_masked[audit_mask])):
            raise ValueError("Audited y_true observations must be finite.")

        # Bread matrix: (X_instr^T X_reg)^{-1}
        # For OLS/TWFE: X_instr == X_reg, so (X^T X)^{-1}.
        # For 2SLS IV: X_instr == P_Z X, so (X_hat^T X)^{-1} = (X_hat^T X_hat)^{-1}.
        gram = X_instr.T @ X_reg
        bread = _safe_inv(gram)

        # Leverage vectors H_inv @ X_instr_i for optimal lambda*
        H_inv_Z_audit = X_instr[audit_mask] @ bread.T  # shape (n_audit, p)

        if lambda_ is None:
            lam = self._compute_optimal_lambda(
                H_inv_Z_audit,
                y_true_masked[audit_mask],
                y_hat[audit_mask],
                pi[audit_mask],
                target_idx,
            )
        else:
            lam = float(lambda_)

        R = audit_mask.astype(np.float64)
        dof_corr = (
            float(n_total - p) / float(max(n_total - p - fe_dof, 1))
            if fe_dof > 0
            else 1.0
        )

        def _solve_for_outcome(y_vec: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, int | None]:
            if mode == "twfe_did":
                assert unit_ids is not None and time_ids is not None
                y_work = _demean_twoway(y_vec, unit_ids, time_ids)
            else:
                y_work = y_vec
            coef = bread @ (X_instr.T @ y_work)
            resid = y_work - X_reg @ coef
            scores = X_instr * resid[:, None]
            cov, n_cl = _sandwich_cov(
                bread, scores, clusters=clusters, dof_correction=dof_corr
            )
            se = np.sqrt(np.maximum(np.diag(cov), 0.0))
            return coef, se, cov, n_cl

        # 1. Naive estimator (uses Y_hat on full sample)
        naive_coef, naive_se, _, _ = _solve_for_outcome(y_hat)
        naive_ci_lo, naive_ci_hi, naive_p = _normal_inference(
            naive_coef, naive_se, self.alpha
        )

        # 2. Audit-only IPW estimator (lambda = 0)
        y_ipw = (R / pi) * y_true_masked
        audit_coef, audit_se, _, _ = _solve_for_outcome(y_ipw)

        # 3. Debiased PPI++ estimator (lambda = lam)
        y_tilde = lam * y_hat + (R / pi) * (y_true_masked - lam * y_hat)
        deb_coef, deb_se, deb_cov, n_clusters = _solve_for_outcome(y_tilde)
        deb_ci_lo, deb_ci_hi, deb_p = _normal_inference(deb_coef, deb_se, self.alpha)

        # Diagnostics on audit set
        y_a = y_true_masked[audit_mask]
        yhat_a = y_hat[audit_mask]
        err_a = yhat_a - y_a
        corr_yy = _safe_corr(yhat_a, y_a)
        r2_yy = round(corr_yy ** 2, 6) if corr_yy is not None else None
        err_x_corr = _safe_corr(err_a, X_reg[audit_mask, target_idx])

        diagnostics: dict[str, Any] = {
            "audit_corr_yhat_y": round(corr_yy, 6) if corr_yy is not None else None,
            "audit_r2_yhat_y": r2_yy,
            "error_treatment_corr": (
                round(err_x_corr, 6) if err_x_corr is not None else None
            ),
            "audit_mean_error": float(np.mean(err_a)),
            "audit_rmse": float(np.sqrt(np.mean(err_a ** 2))),
            "min_inclusion_prob": float(np.min(pi)),
            "max_inclusion_prob": float(np.max(pi)),
            "first_stage_f": round(first_stage_f, 4) if first_stage_f is not None else None,
            "n_clusters": n_clusters,
        }

        return DebiasedRegressionResult(
            method="PPI++",
            estimator_mode=mode,
            error_side="outcome",
            param_names=param_names,
            target_param=target_name,
            naive_coef=naive_coef,
            naive_se=naive_se,
            naive_ci_low=naive_ci_lo,
            naive_ci_high=naive_ci_hi,
            naive_p_value=naive_p,
            debiased_coef=deb_coef,
            debiased_se=deb_se,
            debiased_ci_low=deb_ci_lo,
            debiased_ci_high=deb_ci_hi,
            debiased_p_value=deb_p,
            audit_only_coef=audit_coef,
            audit_only_se=audit_se,
            lambda_star=lam,
            n_total=n_total,
            n_audit=int(audit_mask.sum()),
            cov_matrix=deb_cov,
            diagnostics=diagnostics,
            alpha=self.alpha,
        )

    def fit_ols(
        self,
        X: Any,
        y_hat: Any,
        y_true: Any,
        *,
        audit_mask: Any = None,
        audit_indices: Any = None,
        inclusion_probs: Any = None,
        add_constant: bool = True,
        feature_names: Sequence[str] | None = None,
        target_param: str | int | None = None,
        lambda_: float | None = None,
        clusters: Any = None,
    ) -> DebiasedRegressionResult:
        """Fit PPI++ debiased OLS regression."""
        X_mat, names = _to_2d_design(
            X, add_constant=add_constant, feature_names=feature_names
        )
        yh = _to_1d_float(y_hat, "y_hat")
        yt = _to_1d_float(y_true, "y_true")
        n = X_mat.shape[0]
        if yh.shape[0] != n or yt.shape[0] != n:
            raise ValueError("X, y_hat, and y_true must have the same number of rows.")

        mask, pi = _resolve_audit_mask_and_pi(
            n,
            y_true=yt,
            audit_mask=audit_mask,
            audit_indices=audit_indices,
            inclusion_probs=inclusion_probs,
        )
        cl = np.asarray(clusters) if clusters is not None else None
        return self._fit_linear_core(
            X_reg=X_mat,
            X_instr=X_mat,
            y_hat=yh,
            y_true=yt,
            audit_mask=mask,
            pi=pi,
            param_names=names,
            target_param=target_param,
            mode="ols",
            lambda_=lambda_,
            clusters=cl,
        )

    def fit_twfe_did(
        self,
        X: Any,
        y_hat: Any,
        y_true: Any,
        *,
        unit_ids: Any,
        time_ids: Any,
        audit_mask: Any = None,
        audit_indices: Any = None,
        inclusion_probs: Any = None,
        feature_names: Sequence[str] | None = None,
        target_param: str | int | None = None,
        lambda_: float | None = None,
        clusters: Any = None,
    ) -> DebiasedRegressionResult:
        """Fit PPI++ debiased Two-Way Fixed Effects DID with absorbed unit & time FE.

        By default clusters standard errors at the unit level if ``clusters`` is
        omitted (standard practice for panel DID). Pass ``clusters=False`` to
        disable clustering and use HC1 standard errors instead.
        """
        X_mat, names = _to_2d_design(
            X, add_constant=False, feature_names=feature_names
        )
        yh = _to_1d_float(y_hat, "y_hat")
        yt = _to_1d_float(y_true, "y_true")
        u_arr = np.asarray(unit_ids)
        t_arr = np.asarray(time_ids)
        n = X_mat.shape[0]
        if not (yh.shape[0] == yt.shape[0] == u_arr.shape[0] == t_arr.shape[0] == n):
            raise ValueError(
                "X, y_hat, y_true, unit_ids, and time_ids must have equal length."
            )

        mask, pi = _resolve_audit_mask_and_pi(
            n,
            y_true=yt,
            audit_mask=audit_mask,
            audit_indices=audit_indices,
            inclusion_probs=inclusion_probs,
        )

        # Absorb unit & time FE from X via alternating projections (FWL)
        X_dd = _demean_twoway(X_mat, u_arr, t_arr)
        n_units = int(np.unique(u_arr).size)
        n_times = int(np.unique(t_arr).size)
        fe_dof = max(n_units + n_times - 1, 0)

        if clusters is None:
            cl = u_arr if n_units >= 2 else None
        elif clusters is False:
            cl = None
        else:
            cl = np.asarray(clusters)

        return self._fit_linear_core(
            X_reg=X_dd,
            X_instr=X_dd,
            y_hat=yh,
            y_true=yt,
            audit_mask=mask,
            pi=pi,
            param_names=names,
            target_param=target_param,
            mode="twfe_did",
            lambda_=lambda_,
            clusters=cl,
            unit_ids=u_arr,
            time_ids=t_arr,
            fe_dof=fe_dof,
        )

    def fit_iv(
        self,
        X_endog: Any,
        Z_excl: Any,
        y_hat: Any,
        y_true: Any,
        *,
        X_exog: Any = None,
        audit_mask: Any = None,
        audit_indices: Any = None,
        inclusion_probs: Any = None,
        add_constant: bool = True,
        endog_names: Sequence[str] | None = None,
        exog_names: Sequence[str] | None = None,
        target_param: str | int | None = None,
        lambda_: float | None = None,
        clusters: Any = None,
    ) -> DebiasedRegressionResult:
        """Fit PPI++ debiased 2SLS Instrumental Variables regression.

        Args:
            X_endog: Endogenous regressor(s), shape (N,) or (N, k_endog).
            Z_excl: Excluded instrument(s), shape (N,) or (N, k_excl), k_excl >= k_endog.
            y_hat: Full-sample LLM-predicted outcome.
            y_true: Gold-standard outcome (observed on audit rows).
            X_exog: Optional exogenous control covariates.
        """
        Xe_mat, e_names = _to_2d_design(
            X_endog, add_constant=False, feature_names=endog_names
        )
        Z_mat, _ = _to_2d_design(Z_excl, add_constant=False)
        n = Xe_mat.shape[0]
        if Z_mat.shape[0] != n:
            raise ValueError("X_endog and Z_excl must have the same number of rows.")
        if Z_mat.shape[1] < Xe_mat.shape[1]:
            raise ValueError(
                f"Order condition violated: {Z_mat.shape[1]} excluded instruments "
                f"< {Xe_mat.shape[1]} endogenous regressors."
            )

        if X_exog is not None:
            Xc_mat, c_names = _to_2d_design(
                X_exog, add_constant=add_constant, feature_names=exog_names
            )
            if Xc_mat.shape[0] != n:
                raise ValueError("X_exog must have the same number of rows as X_endog.")
            X_full = np.column_stack([Xe_mat, Xc_mat])
            Z_full = np.column_stack([Z_mat, Xc_mat])
            names = [*e_names, *c_names]
        elif add_constant:
            ones = np.ones((n, 1), dtype=np.float64)
            X_full = np.column_stack([Xe_mat, ones])
            Z_full = np.column_stack([Z_mat, ones])
            names = [*e_names, "const"]
        else:
            X_full = Xe_mat
            Z_full = Z_mat
            names = list(e_names)

        yh = _to_1d_float(y_hat, "y_hat")
        yt = _to_1d_float(y_true, "y_true")
        if yh.shape[0] != n or yt.shape[0] != n:
            raise ValueError("y_hat and y_true must match X_endog length.")

        mask, pi = _resolve_audit_mask_and_pi(
            n,
            y_true=yt,
            audit_mask=audit_mask,
            audit_indices=audit_indices,
            inclusion_probs=inclusion_probs,
        )

        # First-stage projection: X_hat = P_Z X_full
        ZtZ_inv = _safe_inv(Z_full.T @ Z_full)
        X_hat = Z_full @ (ZtZ_inv @ (Z_full.T @ X_full))

        # First-stage F-statistic for the first endogenous regressor
        first_stage_f: float | None = None
        if Xe_mat.shape[1] >= 1:
            x1 = Xe_mat[:, 0]
            r_full = x1 - X_hat[:, 0]
            rss_u = float(r_full @ r_full)
            if X_exog is not None or add_constant:
                W_exog = X_full[:, Xe_mat.shape[1]:]
                beta_r = _safe_inv(W_exog.T @ W_exog) @ (W_exog.T @ x1)
                r_res = x1 - W_exog @ beta_r
                rss_r = float(r_res @ r_res)
            else:
                rss_r = float(np.sum((x1 - np.mean(x1)) ** 2))
            q_excl = Z_mat.shape[1]
            df_denom = max(n - Z_full.shape[1], 1)
            if rss_u > 1e-12:
                first_stage_f = ((rss_r - rss_u) / q_excl) / (rss_u / df_denom)

        cl = np.asarray(clusters) if clusters is not None else None
        return self._fit_linear_core(
            X_reg=X_full,
            X_instr=X_hat,
            y_hat=yh,
            y_true=yt,
            audit_mask=mask,
            pi=pi,
            param_names=names,
            target_param=target_param if target_param is not None else 0,
            mode="iv_2sls",
            lambda_=lambda_,
            clusters=cl,
            first_stage_f=first_stage_f,
        )


# ─── 3. DSLEstimator (Egami et al. 2024 APSR Design-Based Supervised Learning) ─


class DSLEstimator:
    """Design-Based Supervised Learning (Egami et al. 2024 *APSR*).

    Corrects non-classical LLM classification error in outcomes (``Y_hat``),
    regressors (``X_hat``), or both jointly using the doubly-robust moment:

        ``m_tilde_i(beta; lambda) = lambda * m(D_hat_i; beta)``
        ``                          + (R_i / pi_i) * [m(D_i; beta) - lambda * m(D_hat_i; beta)]``

    where ``m(D_i; beta) = X_i (Y_i - X_i^T beta)``.

    - When only ``Y_hat`` has error (``X_true`` omitted), uses the exact
      outcome-side doubly-robust estimator (supporting OLS, TWFE-DID, and IV).
    - When ``X_hat`` (or both ``X_hat`` and ``Y_hat``) has error, solves the
      closed-form doubly-robust linear system ``A_tilde(lambda) beta = b_tilde(lambda)``
      with GMM sandwich standard errors and optimal power-tuning ``lambda*``.
    """

    def __init__(
        self,
        *,
        alpha: float = 0.05,
        clip_lambda: bool = True,
        tune_target: Literal["target", "trace"] = "target",
    ) -> None:
        if not (0.0 < alpha < 1.0):
            raise ValueError("alpha must be in (0, 1).")
        self.alpha = alpha
        self.clip_lambda = clip_lambda
        self.tune_target = tune_target

    def fit(
        self,
        *,
        X_hat: Any,
        y_hat: Any,
        y_true: Any = None,
        X_true: Any = None,
        audit_mask: Any = None,
        audit_indices: Any = None,
        inclusion_probs: Any = None,
        add_constant: bool = True,
        feature_names: Sequence[str] | None = None,
        target_param: str | int | None = None,
        lambda_: float | None = None,
        clusters: Any = None,
        unit_ids: Any = None,
        time_ids: Any = None,
    ) -> DebiasedRegressionResult:
        """Fit the DSL doubly-robust estimator.

        Provide ``y_true`` (for outcome-side error), ``X_true`` (for
        regressor-side error), or both (for joint outcome & regressor error).
        """
        if y_true is None and X_true is None:
            raise ValueError("Provide at least one of y_true or X_true for gold-standard auditing.")

        use_twfe = unit_ids is not None and time_ids is not None
        eff_const = False if use_twfe else add_constant

        Xh_mat, names = _to_2d_design(
            X_hat, add_constant=eff_const, feature_names=feature_names
        )
        yh = _to_1d_float(y_hat, "y_hat")
        n_total, p = Xh_mat.shape
        if yh.shape[0] != n_total:
            raise ValueError("X_hat and y_hat must have the same number of rows.")

        # Case 1: Outcome-side error only (X_true is None) -> exact TWFE/OLS PPI++ path
        if X_true is None:
            assert y_true is not None
            ppi = PPIRegressor(
                alpha=self.alpha,
                clip_lambda=self.clip_lambda,
                tune_target=self.tune_target,
            )
            if use_twfe:
                res = ppi.fit_twfe_did(
                    Xh_mat,
                    yh,
                    y_true,
                    unit_ids=unit_ids,
                    time_ids=time_ids,
                    audit_mask=audit_mask,
                    audit_indices=audit_indices,
                    inclusion_probs=inclusion_probs,
                    feature_names=names,
                    target_param=target_param,
                    lambda_=lambda_,
                    clusters=clusters,
                )
            else:
                res = ppi.fit_ols(
                    Xh_mat,
                    yh,
                    y_true,
                    audit_mask=audit_mask,
                    audit_indices=audit_indices,
                    inclusion_probs=inclusion_probs,
                    add_constant=False,
                    feature_names=names,
                    target_param=target_param,
                    lambda_=lambda_,
                    clusters=clusters,
                )
            res.method = "DSL"
            return res

        # Case 2: Regressor-side error (X_true provided) or Joint error (X_true & y_true)
        Xt_mat, _ = _to_2d_design(
            X_true, add_constant=eff_const, feature_names=feature_names
        )
        if Xt_mat.shape != Xh_mat.shape:
            raise ValueError(
                f"X_true shape {Xt_mat.shape} does not match X_hat shape {Xh_mat.shape}."
            )

        if y_true is None:
            yt = yh.copy()
            error_side = "regressor"
        else:
            yt = _to_1d_float(y_true, "y_true")
            if yt.shape[0] != n_total:
                raise ValueError("y_true must have the same length as y_hat.")
            error_side = "both"

        mask, pi = _resolve_audit_mask_and_pi(
            n_total,
            y_true=yt if error_side == "both" else None,
            X_true=Xt_mat,
            audit_mask=audit_mask,
            audit_indices=audit_indices,
            inclusion_probs=inclusion_probs,
        )

        # Strictly zero out unaudited gold-standard rows so they can never leak
        Xt_masked = np.zeros_like(Xt_mat)
        Xt_masked[mask] = Xt_mat[mask]
        yt_masked = np.zeros(n_total, dtype=np.float64)
        yt_masked[mask] = yt[mask]

        if not np.all(np.isfinite(Xt_masked[mask])) or not np.all(np.isfinite(yt_masked[mask])):
            raise ValueError("Audited X_true and y_true values must be finite.")

        mode = "ols"
        cl = np.asarray(clusters) if clusters is not None else None
        n_audit = int(mask.sum())
        n_fe_dummies = 0
        fe_demeaned_mode = False
        yh_work = yh
        if use_twfe:
            mode = "twfe_did"
            u_arr = np.asarray(unit_ids)
            t_arr = np.asarray(time_ids)
            if u_arr.shape[0] != n_total or t_arr.shape[0] != n_total:
                raise ValueError("unit_ids and time_ids must match X_hat length.")
            u_vals = np.unique(u_arr)
            t_vals = np.unique(t_arr)
            n_fe_explicit = (u_vals.size - 1) + (t_vals.size - 1) + 1
            if clusters is None and u_vals.size >= 2:
                cl = u_arr

            if n_fe_explicit > 0.5 * n_audit or n_audit <= n_fe_explicit + p:
                # High-dimensional FE guard: demean full-sample predictions via FWL,
                # and subtract full-sample predicted unit/time FE projections from audited
                # X_true / y_true so single-audit units are never trivially zeroed out
                # and unaudited gold labels never leak.
                fe_demeaned_mode = True
                n_fe_dummies = max(int(u_vals.size + t_vals.size - 1), 0)
                Xh_dm = _demean_twoway(Xh_mat, u_arr, t_arr)
                fe_proj_X = Xh_mat - Xh_dm
                yh_dm = _demean_twoway(yh, u_arr, t_arr)
                fe_proj_y = yh - yh_dm

                Xh_work = Xh_dm
                Xt_work = np.zeros_like(Xt_masked)
                Xt_work[mask] = Xt_masked[mask] - fe_proj_X[mask]
                yh_work = yh_dm
                yt_masked = yt_masked.copy()
                if error_side == "both":
                    yt_masked[mask] = yt_masked[mask] - fe_proj_y[mask]
                else:
                    yt_masked[mask] = yh_dm[mask]
                n_keep = p
            else:
                # Low-dimensional FE: append explicit unit & time dummy indicators
                fe_cols: list[np.ndarray] = []
                fe_names: list[str] = []
                for u in u_vals[1:]:
                    fe_cols.append((u_arr == u).astype(np.float64))
                    fe_names.append(f"fe_u_{u}")
                for t in t_vals[1:]:
                    fe_cols.append((t_arr == t).astype(np.float64))
                    fe_names.append(f"fe_t_{t}")
                fe_cols.append(np.ones(n_total, dtype=np.float64))
                fe_names.append("const")
                fe_block = np.column_stack(fe_cols)
                Xh_work = np.column_stack([Xh_mat, fe_block])
                Xt_work = np.column_stack([Xt_masked, fe_block])
                n_keep = p
                n_fe_dummies = len(fe_names)
        else:
            Xh_work = Xh_mat
            Xt_work = Xt_masked
            n_keep = p

        target_idx = _resolve_target_idx(names, target_param)
        target_name = names[target_idx]

        p_eff = n_keep
        if n_fe_dummies > 0 and (fe_demeaned_mode or cl is not None):
            dof_correction = float(n_total - p_eff) / float(
                max(n_total - p_eff - n_fe_dummies, 1)
            )
        else:
            dof_correction = 1.0

        # Precompute full-sample predicted moments & audit-weighted true/pred moments
        A_hat_full = (Xh_work.T @ Xh_work) / float(n_total)
        b_hat_full = (Xh_work.T @ yh_work) / float(n_total)

        Xt_a = Xt_work[mask]
        Xh_a = Xh_work[mask]
        yt_a = yt_masked[mask]
        yh_a = yh_work[mask]
        w_a = 1.0 / pi[mask]

        A_true_ipw = ((Xt_a * w_a[:, None]).T @ Xt_a) / float(n_total)
        b_true_ipw = ((Xt_a * w_a[:, None]).T @ yt_a) / float(n_total)
        A_hat_ipw = ((Xh_a * w_a[:, None]).T @ Xh_a) / float(n_total)
        b_hat_ipw = ((Xh_a * w_a[:, None]).T @ yh_a) / float(n_total)

        # 1. Naive OLS on (X_hat, y_hat)
        A_hat_inv = _safe_inv(A_hat_full)
        naive_full = A_hat_inv @ b_hat_full
        naive_resid = yh_work - Xh_work @ naive_full
        naive_scores = (Xh_work * naive_resid[:, None]) / float(n_total)
        naive_cov_full, _ = _sandwich_cov(
            A_hat_inv, naive_scores, clusters=cl, dof_correction=dof_correction
        )
        naive_se_full = np.sqrt(np.maximum(np.diag(naive_cov_full), 0.0))

        # 2. Audit-only IPW estimator (lambda = 0)
        A_ipw_inv = _safe_inv(A_true_ipw)
        audit_full = A_ipw_inv @ b_true_ipw
        audit_scores = np.zeros_like(Xh_work)
        audit_resid_a = yt_a - Xt_a @ audit_full
        audit_scores[mask] = (Xt_a * (w_a * audit_resid_a)[:, None]) / float(n_total)
        audit_cov_full, _ = _sandwich_cov(
            A_ipw_inv, audit_scores, clusters=cl, dof_correction=dof_correction
        )
        audit_se_full = np.sqrt(np.maximum(np.diag(audit_cov_full), 0.0))

        # 3. Compute optimal lambda* using pilot estimate (audit-only IPW)
        if lambda_ is None:
            pilot_beta = audit_full
            g_true_a = Xt_a * (yt_a - Xt_a @ pilot_beta)[:, None]
            g_hat_a = Xh_a * (yh_a - Xh_a @ pilot_beta)[:, None]

            # Project moments onto influence direction
            infl_true = g_true_a @ A_ipw_inv.T
            infl_hat = g_hat_a @ A_ipw_inv.T
            var_w = (1.0 - pi[mask]) / (pi[mask] ** 2)

            if self.tune_target == "target":
                num = float(np.sum(var_w * infl_true[:, target_idx] * infl_hat[:, target_idx]))
                den = float(np.sum(var_w * (infl_hat[:, target_idx] ** 2)))
            else:
                num = float(
                    np.sum(
                        var_w
                        * np.sum(infl_true[:, :n_keep] * infl_hat[:, :n_keep], axis=1)
                    )
                )
                den = float(
                    np.sum(var_w * np.sum(infl_hat[:, :n_keep] ** 2, axis=1))
                )
            lam = num / den if den > 1e-12 else 0.0
            if self.clip_lambda:
                lam = float(np.clip(lam, 0.0, 1.0))
        else:
            lam = float(lambda_)

        # 4. Solve DSL linear system with positive-definiteness guard
        def _build_A(lam_val: float) -> np.ndarray:
            return lam_val * (A_hat_full - A_hat_ipw) + A_true_ipw

        A_dsl = _build_A(lam)
        min_eig = float(np.min(np.linalg.eigvalsh(0.5 * (A_dsl + A_dsl.T))))
        if min_eig <= 1e-8 and lam > 0.0:
            # Shrink lambda toward 0 until A_dsl is strictly positive definite
            for scale in (0.75, 0.5, 0.25, 0.1, 0.0):
                cand_lam = lam * scale
                cand_A = _build_A(cand_lam)
                if float(np.min(np.linalg.eigvalsh(0.5 * (cand_A + cand_A.T)))) > 1e-8:
                    lam = cand_lam
                    A_dsl = cand_A
                    break

        b_dsl = lam * (b_hat_full - b_hat_ipw) + b_true_ipw
        A_dsl_inv = _safe_inv(A_dsl)
        deb_full = A_dsl_inv @ b_dsl

        # 5. GMM sandwich covariance for DSL
        m_hat_all = Xh_work * (yh_work - Xh_work @ deb_full)[:, None]
        scores = lam * m_hat_all
        m_true_a = Xt_a * (yt_a - Xt_a @ deb_full)[:, None]
        scores[mask] += (m_true_a - lam * m_hat_all[mask]) * w_a[:, None]
        scores /= float(n_total)

        deb_cov_full, n_clusters = _sandwich_cov(
            A_dsl_inv, scores, clusters=cl, dof_correction=dof_correction
        )
        deb_se_full = np.sqrt(np.maximum(np.diag(deb_cov_full), 0.0))

        # Slice to user-facing parameters (excluding absorbed FE dummies if TWFE)
        naive_coef = naive_full[:n_keep]
        naive_se = naive_se_full[:n_keep]
        audit_coef = audit_full[:n_keep]
        audit_se = audit_se_full[:n_keep]
        deb_coef = deb_full[:n_keep]
        deb_se = deb_se_full[:n_keep]
        deb_cov = deb_cov_full[:n_keep, :n_keep]

        naive_ci_lo, naive_ci_hi, naive_p = _normal_inference(
            naive_coef, naive_se, self.alpha
        )
        deb_ci_lo, deb_ci_hi, deb_p = _normal_inference(deb_coef, deb_se, self.alpha)

        # Audit-set diagnostics (on raw audited arrays)
        yh_raw_a = yh[mask]
        yt_raw_a = yt[mask]
        corr_yy = _safe_corr(yh_raw_a, yt_raw_a) if error_side == "both" else 1.0
        corr_xx = _safe_corr(Xh_mat[mask, target_idx], Xt_mat[mask, target_idx])
        err_y_corr = (
            _safe_corr(yh_raw_a - yt_raw_a, Xt_mat[mask, target_idx])
            if error_side == "both"
            else None
        )
        err_x_y_corr = _safe_corr(
            Xh_mat[mask, target_idx] - Xt_mat[mask, target_idx], yt_raw_a
        )

        diagnostics: dict[str, Any] = {
            "audit_corr_yhat_y": round(corr_yy, 6) if corr_yy is not None else None,
            "audit_r2_yhat_y": round(corr_yy ** 2, 6) if corr_yy is not None else None,
            "audit_corr_xhat_x": round(corr_xx, 6) if corr_xx is not None else None,
            "error_treatment_corr": (
                round(err_y_corr, 6) if err_y_corr is not None else None
            ),
            "x_error_outcome_corr": (
                round(err_x_y_corr, 6) if err_x_y_corr is not None else None
            ),
            "min_inclusion_prob": float(np.min(pi)),
            "max_inclusion_prob": float(np.max(pi)),
            "first_stage_f": None,
            "n_clusters": n_clusters,
            "n_fe_dummies": n_fe_dummies,
            "fe_demeaned_mode": fe_demeaned_mode,
        }

        return DebiasedRegressionResult(
            method="DSL",
            estimator_mode=mode,
            error_side=error_side,
            param_names=names,
            target_param=target_name,
            naive_coef=naive_coef,
            naive_se=naive_se,
            naive_ci_low=naive_ci_lo,
            naive_ci_high=naive_ci_hi,
            naive_p_value=naive_p,
            debiased_coef=deb_coef,
            debiased_se=deb_se,
            debiased_ci_low=deb_ci_lo,
            debiased_ci_high=deb_ci_hi,
            debiased_p_value=deb_p,
            audit_only_coef=audit_coef,
            audit_only_se=audit_se,
            lambda_star=lam,
            n_total=n_total,
            n_audit=int(mask.sum()),
            cov_matrix=deb_cov,
            diagnostics=diagnostics,
            alpha=self.alpha,
        )
