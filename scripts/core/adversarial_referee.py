"""Executable Adversarial Referee & Deterministic Econometric Falsification Engine.

Implements 8 real executable econometric attacks against ``(df, empirical_package)``:
1. ``rambachan_roth_breakdown`` — HonestDiD relative-magnitude breakdown :math:`\\bar{M}^*`
2. ``oster_delta_bound`` — Oster (2019) selection-on-unobservables :math:`\\delta^*` & :math:`\\beta^*`
3. ``leave_one_group_out`` — Leave-one-cluster/province/industry-out stability check
4. ``timing_placebo_shift`` — Pre-period pseudo-treatment timing placebo
5. ``alt_clustering_twoway`` — One-way vs. Cameron-Gelbach-Miller two-way clustering SE inflation
6. ``anderson_rubin_weak_iv`` — Weak-IV robust Anderson-Rubin 95% confidence set
7. ``rdd_bandwidth_halving`` — Local-linear RDD 0.5x / 1.5x bandwidth sensitivity
8. ``leamer_eba_sign_flip`` — Leamer Extreme Bounds Analysis sign-flip check across control subsets

Provides:
- ``AttackSpec``, ``AttackResult``, ``AdversarialReport`` typed dataclasses
- ``FalsificationExecutor`` executing each attack deterministically
- ``AdversarialRefereeAgent`` selecting applicable attacks, running them,
  computing overall verdict (``SURVIVED`` / ``FRAGILE`` / ``BROKEN``), and
  flagging claim-downgrade recommendations
- ``RefereeResponseBuilder`` generating ``REFEREE_RESPONSE.md`` bound to
  ``NumericLedger`` (``{{emp:...}}`` / ``\\empval{...}`` — zero hallucinated numbers)
  plus a journal-ready LaTeX appendix robustness table.
"""

from __future__ import annotations

import itertools
import json
import math
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd
from scipy import stats

from scripts.core.numeric_provenance import NumericLedger

__all__ = [
    "ALL_ATTACK_NAMES",
    "ATTACK_CATALOG",
    "AttackSpec",
    "AttackResult",
    "AdversarialReport",
    "FalsificationExecutor",
    "AdversarialRefereeAgent",
    "RefereeResponseBuilder",
]

ALL_ATTACK_NAMES: tuple[str, ...] = (
    "rambachan_roth_breakdown",
    "oster_delta_bound",
    "leave_one_group_out",
    "timing_placebo_shift",
    "alt_clustering_twoway",
    "anderson_rubin_weak_iv",
    "rdd_bandwidth_halving",
    "leamer_eba_sign_flip",
)


# ─── Typed Data Structures ──────────────────────────────────────────────────


@dataclass(frozen=True)
class AttackSpec:
    """Declarative specification for a single executable econometric attack."""

    name: str
    title: str
    category: str  # Identification | Magnitude | Mechanism | Robustness | Replication
    applicable_designs: tuple[str, ...]
    description: str
    params: dict[str, Any] = field(default_factory=dict)
    severity_if_broken: str = "major"  # critical | major | minor

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AttackResult:
    """Deterministic output of executing a single falsification attack."""

    attack_name: str
    title: str
    category: str
    status: str  # SURVIVED | FRAGILE | BROKEN | SKIPPED | ERROR
    baseline_coef: float | None = None
    baseline_se: float | None = None
    baseline_pval: float | None = None
    attack_coef: float | None = None
    attack_se: float | None = None
    attack_pval: float | None = None
    breakdown_threshold: float | None = None
    threshold_name: str = ""
    breaks_headline: bool = False
    summary: str = ""
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AdversarialReport:
    """Aggregate verdict and full attack ledger from ``AdversarialRefereeAgent``."""

    verdict: str  # SURVIVED | FRAGILE | BROKEN
    claim_downgrade_recommended: bool
    downgrade_reasons: list[str] = field(default_factory=list)
    design_type: str = "did"
    baseline_summary: dict[str, Any] = field(default_factory=dict)
    attacks_run: list[AttackResult] = field(default_factory=list)
    attacks_skipped: list[AttackResult] = field(default_factory=list)
    breaking_attacks: list[str] = field(default_factory=list)
    fragile_attacks: list[str] = field(default_factory=list)
    survived_attacks: list[str] = field(default_factory=list)
    ledger: NumericLedger | None = field(default=None, repr=False)

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "claim_downgrade_recommended": self.claim_downgrade_recommended,
            "downgrade_reasons": list(self.downgrade_reasons),
            "design_type": self.design_type,
            "baseline_summary": dict(self.baseline_summary),
            "breaking_attacks": list(self.breaking_attacks),
            "fragile_attacks": list(self.fragile_attacks),
            "survived_attacks": list(self.survived_attacks),
            "attacks_run": [a.to_dict() for a in self.attacks_run],
            "attacks_skipped": [a.to_dict() for a in self.attacks_skipped],
        }


ATTACK_CATALOG: dict[str, AttackSpec] = {
    "rambachan_roth_breakdown": AttackSpec(
        name="rambachan_roth_breakdown",
        title="Rambachan-Roth HonestDiD Pre-Trend Breakdown (M̄*)",
        category="Identification",
        applicable_designs=("did", "staggered_did", "event_study", "panel"),
        description=(
            "Computes the relative-magnitudes breakdown value M̄* at which the "
            "HonestDiD 95% robust confidence interval first includes zero."
        ),
        severity_if_broken="critical",
    ),
    "oster_delta_bound": AttackSpec(
        name="oster_delta_bound",
        title="Oster (2019) Omitted Variable Bias Bound (δ* & β*)",
        category="Identification",
        applicable_designs=("did", "staggered_did", "panel", "cross_section", "ols"),
        description=(
            "Computes proportional selection ratio δ* needed for unobservables to "
            "explain away the estimate and bias-adjusted β*(δ=1, R_max=1.3*R²)."
        ),
        params={"r_max_mult": 1.3},
        severity_if_broken="major",
    ),
    "leave_one_group_out": AttackSpec(
        name="leave_one_group_out",
        title="Leave-One-Group-Out Cluster Stability",
        category="Robustness",
        applicable_designs=("did", "staggered_did", "panel", "cross_section", "ols"),
        description=(
            "Drops each province, industry, or cluster group one at a time to test "
            "whether sign or statistical significance depends on a single cluster."
        ),
        severity_if_broken="critical",
    ),
    "timing_placebo_shift": AttackSpec(
        name="timing_placebo_shift",
        title="Pre-Period Timing Placebo Shift",
        category="Identification",
        applicable_designs=("did", "staggered_did", "event_study", "panel"),
        description=(
            "Assigns a pseudo-treatment exclusively in the pre-treatment period "
            "to falsify anticipation or pre-existing differential trends."
        ),
        params={"shift_periods": 2},
        severity_if_broken="critical",
    ),
    "alt_clustering_twoway": AttackSpec(
        name="alt_clustering_twoway",
        title="Two-Way (Unit × Time) Clustering SE Inflation",
        category="Robustness",
        applicable_designs=("did", "staggered_did", "panel"),
        description=(
            "Compares one-way unit-clustered SE against Cameron-Gelbach-Miller (2011) "
            "two-way unit+time clustered SE to check cross-sectional correlation."
        ),
        severity_if_broken="major",
    ),
    "anderson_rubin_weak_iv": AttackSpec(
        name="anderson_rubin_weak_iv",
        title="Weak-IV Robust Anderson-Rubin 95% Confidence Set",
        category="Identification",
        applicable_designs=("iv", "2sls"),
        description=(
            "Computes first-stage F-statistic and exact inverted Anderson-Rubin (1949) "
            "95% confidence set robust to arbitrarily weak instruments."
        ),
        severity_if_broken="critical",
    ),
    "rdd_bandwidth_halving": AttackSpec(
        name="rdd_bandwidth_halving",
        title="RDD Local-Linear Bandwidth Sensitivity (0.5x / 1.5x)",
        category="Robustness",
        applicable_designs=("rdd", "rd"),
        description=(
            "Re-estimates local-linear triangular-kernel RDD at 0.5x and 1.5x the "
            "baseline bandwidth to verify local treatment stability."
        ),
        severity_if_broken="major",
    ),
    "leamer_eba_sign_flip": AttackSpec(
        name="leamer_eba_sign_flip",
        title="Leamer Extreme Bounds Analysis (Control-Subset Sign Flip)",
        category="Robustness",
        applicable_designs=("did", "staggered_did", "panel", "cross_section", "ols"),
        description=(
            "Estimates the treatment coefficient across control-variable subsets to "
            "detect sign flips or severe specification fragility."
        ),
        params={"max_subsets": 64},
        severity_if_broken="major",
    ),
}


# ─── Internal Econometric Helpers ───────────────────────────────────────────


def _finite_float(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _first_present_col(df: pd.DataFrame, candidates: Sequence[str | None]) -> str | None:
    for col in candidates:
        if col and col in df.columns:
            return col
    return None


def _resolve_spec(
    df: pd.DataFrame,
    empirical_package: Mapping[str, Any] | None = None,
    spec: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve column names and design metadata from ``spec``, ``empirical_package``, and ``df``."""
    pkg = empirical_package or {}
    sp = dict(spec or {})

    y_col = _first_present_col(
        df,
        (
            sp.get("y_col"),
            sp.get("outcome"),
            pkg.get("y_col"),
            pkg.get("outcome_col"),
            pkg.get("y"),
            pkg.get("y_construct"),
            "y",
            "outcome",
            "roa",
        ),
    )
    treat_col = _first_present_col(
        df,
        (
            sp.get("treat_col"),
            sp.get("treatment"),
            sp.get("x_col"),
            pkg.get("treat_col"),
            pkg.get("treatment_col"),
            pkg.get("x_col"),
            "did",
            "treat_post",
            "treated_post",
            "treat",
            "D",
        ),
    )
    unit_col = _first_present_col(
        df,
        (
            sp.get("unit_col"),
            sp.get("entity_col"),
            pkg.get("unit_col"),
            pkg.get("entity_col"),
            "unit_id",
            "firm_id",
            "entity_id",
            "unit",
            "id",
        ),
    )
    time_col = _first_present_col(
        df,
        (
            sp.get("time_col"),
            sp.get("year_col"),
            pkg.get("time_col"),
            pkg.get("year_col"),
            "year",
            "time",
            "period",
            "t",
        ),
    )
    group_col = _first_present_col(
        df,
        (
            sp.get("group_col"),
            sp.get("cluster_col"),
            pkg.get("group_col"),
            pkg.get("cluster_col"),
            "province",
            "industry",
            "city",
            "cluster",
            "group",
            unit_col,
        ),
    )
    event_time_col = _first_present_col(
        df,
        (
            sp.get("event_time_col"),
            pkg.get("event_time_col"),
            "event_time",
            "rel_time",
        ),
    )
    cohort_col = _first_present_col(
        df,
        (
            sp.get("cohort_col"),
            pkg.get("cohort_col"),
            "treat_year",
            "cohort",
            "first_treat",
            "g",
        ),
    )
    iv_col = _first_present_col(
        df,
        (
            sp.get("iv_col"),
            sp.get("instrument_col"),
            pkg.get("iv_col"),
            pkg.get("instrument_col"),
        ),
    )
    endog_col = _first_present_col(
        df,
        (
            sp.get("endog_col"),
            pkg.get("endog_col"),
            treat_col,
        ),
    )
    running_col = _first_present_col(
        df,
        (
            sp.get("running_col"),
            sp.get("score_col"),
            pkg.get("running_col"),
            pkg.get("score_col"),
        ),
    )

    raw_controls = sp.get("controls")
    if raw_controls is None:
        raw_controls = pkg.get("controls")
    if raw_controls is None and pkg.get("battery"):
        raw_controls = pkg.get("battery")
    if raw_controls is None:
        vj = pkg.get("variable_jobs")
        if isinstance(vj, Mapping):
            raw_controls = list(vj.keys())
        elif isinstance(vj, (list, tuple)):
            raw_controls = [
                j["name"] for j in vj if isinstance(j, Mapping) and j.get("name")
            ]
    controls: list[str] = []
    if isinstance(raw_controls, (list, tuple)):
        reserved = {y_col, treat_col, unit_col, time_col, event_time_col, cohort_col, iv_col, running_col}
        controls = [str(c) for c in raw_controls if str(c) in df.columns and str(c) not in reserved]

    cutoff = _finite_float(sp.get("cutoff", pkg.get("cutoff", 0.0)))
    if cutoff is None:
        cutoff = 0.0
    bandwidth = _finite_float(sp.get("bandwidth", pkg.get("bandwidth")))

    design_type = str(sp.get("design_type") or pkg.get("design_type") or "").strip().lower()
    if not design_type:
        if running_col is not None:
            design_type = "rdd"
        elif iv_col is not None:
            design_type = "iv"
        elif unit_col is not None and time_col is not None:
            design_type = "did"
        else:
            design_type = "ols"

    return {
        "y_col": y_col,
        "treat_col": treat_col,
        "unit_col": unit_col,
        "time_col": time_col,
        "group_col": group_col,
        "event_time_col": event_time_col,
        "cohort_col": cohort_col,
        "iv_col": iv_col,
        "endog_col": endog_col,
        "running_col": running_col,
        "cutoff": cutoff,
        "bandwidth": bandwidth,
        "controls": controls,
        "design_type": design_type,
    }


def _build_fe_design(
    work: pd.DataFrame,
    x_cols: Sequence[str],
    unit_col: str | None = None,
    time_col: str | None = None,
) -> tuple[np.ndarray, list[str]]:
    """Build numeric design matrix with intercept + regressors + optional unit/time FE dummies."""
    parts: list[np.ndarray] = [np.ones((len(work), 1), dtype=float)]
    names: list[str] = ["const"]

    for col in x_cols:
        parts.append(work[col].to_numpy(dtype=float).reshape(-1, 1))
        names.append(col)

    if unit_col and unit_col in work.columns and work[unit_col].nunique() > 1:
        u_dummies = pd.get_dummies(work[unit_col], prefix="_u", drop_first=True, dtype=float)
        if u_dummies.shape[1] > 0:
            parts.append(u_dummies.to_numpy(dtype=float))
            names.extend(u_dummies.columns.tolist())

    if time_col and time_col in work.columns and work[time_col].nunique() > 1:
        t_dummies = pd.get_dummies(work[time_col], prefix="_t", drop_first=True, dtype=float)
        if t_dummies.shape[1] > 0:
            parts.append(t_dummies.to_numpy(dtype=float))
            names.extend(t_dummies.columns.tolist())

    return np.hstack(parts), names


def _cluster_meat(X: np.ndarray, resid: np.ndarray, groups: np.ndarray) -> tuple[np.ndarray, int]:
    """Compute cluster-summed score outer product ``sum_g (X_g' e_g)(X_g' e_g)'``."""
    codes, uniques = pd.factorize(groups, sort=False)
    n_clusters = len(uniques)
    k = X.shape[1]
    Xe = X * resid[:, None]
    cluster_sums = np.zeros((n_clusters, k), dtype=float)
    np.add.at(cluster_sums, codes, Xe)
    meat = cluster_sums.T @ cluster_sums
    return meat, n_clusters


def _fit_ols_robust(
    df: pd.DataFrame,
    y_col: str,
    x_cols: Sequence[str],
    *,
    unit_col: str | None = None,
    time_col: str | None = None,
    cluster_col: str | None = None,
    twoway_cluster: tuple[str, str] | None = None,
    weights: np.ndarray | None = None,
) -> dict[str, Any]:
    """Fast, exact OLS/TWFE with HC1, one-way cluster, or CGM two-way cluster SEs."""
    needed = [y_col, *x_cols]
    for opt in (unit_col, time_col, cluster_col):
        if opt and opt not in needed:
            needed.append(opt)
    if twoway_cluster:
        for opt in twoway_cluster:
            if opt and opt not in needed:
                needed.append(opt)

    if weights is not None:
        w_series = pd.Series(weights, index=df.index, dtype=float)
        mask = df[needed].notna().all(axis=1) & (w_series > 0) & np.isfinite(w_series)
        work = df.loc[mask].copy()
        w = w_series.loc[mask].to_numpy(dtype=float)
    else:
        work = df.dropna(subset=needed).copy()
        w = None

    n = len(work)
    if n < 5:
        raise ValueError(f"Insufficient observations ({n}) for OLS estimation")

    y = work[y_col].to_numpy(dtype=float)
    X, col_names = _build_fe_design(work, x_cols, unit_col=unit_col, time_col=time_col)
    k = X.shape[1]

    if w is not None:
        sw = np.sqrt(w)
        Xw = X * sw[:, None]
        yw = y * sw
    else:
        Xw = X
        yw = y

    beta, *_ = np.linalg.lstsq(Xw, yw, rcond=None)
    resid = yw - Xw @ beta
    rss = float(np.sum(resid**2))
    y_mean = float(np.average(y, weights=w)) if w is not None else float(np.mean(y))
    tss = float(np.sum((w if w is not None else 1.0) * (y - y_mean) ** 2))
    r2 = 1.0 - (rss / tss) if tss > 1e-15 else 0.0

    xtx_inv = np.linalg.pinv(Xw.T @ Xw)
    dof = max(n - k, 1)

    if twoway_cluster is not None:
        c1, c2 = twoway_cluster
        g1 = work[c1].to_numpy()
        g2 = work[c2].to_numpy()
        g12 = pd.Series(list(zip(g1, g2)), dtype=object).to_numpy()

        m1, g1_n = _cluster_meat(Xw, resid, g1)
        m2, g2_n = _cluster_meat(Xw, resid, g2)
        m12, g12_n = _cluster_meat(Xw, resid, g12)

        # Finite-sample cluster scaling (Cameron-Gelbach-Miller 2011)
        def _scale(g_cnt: int) -> float:
            if g_cnt <= 1:
                return 1.0
            return (g_cnt / (g_cnt - 1.0)) * ((n - 1.0) / dof)

        v1 = _scale(g1_n) * (xtx_inv @ m1 @ xtx_inv)
        v2 = _scale(g2_n) * (xtx_inv @ m2 @ xtx_inv)
        v12 = _scale(g12_n) * (xtx_inv @ m12 @ xtx_inv)
        vcov = v1 + v2 - v12
        # Floor negative diagonal variances at max(diag(v1), diag(v2)) per CGM (2011)
        diag_v = np.maximum(np.diag(vcov), np.maximum(np.diag(v1), np.diag(v2)) * 1e-6)
        se = np.sqrt(np.maximum(diag_v, 0.0))
        df_t = max(min(g1_n, g2_n) - 1, 1)
    elif cluster_col and cluster_col in work.columns and work[cluster_col].nunique() > 1:
        g = work[cluster_col].to_numpy()
        meat, g_n = _cluster_meat(Xw, resid, g)
        scale = (g_n / (g_n - 1.0)) * ((n - 1.0) / dof)
        vcov = scale * (xtx_inv @ meat @ xtx_inv)
        se = np.sqrt(np.maximum(np.diag(vcov), 0.0))
        df_t = max(g_n - 1, 1)
    else:
        # HC1 heteroskedasticity-robust SE
        scale = n / dof
        meat = (Xw * resid[:, None]).T @ (Xw * resid[:, None])
        vcov = scale * (xtx_inv @ meat @ xtx_inv)
        se = np.sqrt(np.maximum(np.diag(vcov), 0.0))
        df_t = dof

    coef_map = {name: float(beta[idx]) for idx, name in enumerate(col_names)}
    se_map = {name: float(se[idx]) for idx, name in enumerate(col_names)}
    pval_map: dict[str, float] = {}
    for idx, name in enumerate(col_names):
        s = se[idx]
        if s > 1e-12:
            t_val = abs(beta[idx] / s)
            pval_map[name] = float(2.0 * stats.t.sf(t_val, df=df_t))
        else:
            pval_map[name] = 1.0

    return {
        "n_obs": n,
        "r2": float(r2),
        "df_t": int(df_t),
        "coef": coef_map,
        "se": se_map,
        "pval": pval_map,
        "vcov": vcov,
        "col_names": col_names,
    }


def _derive_event_time(
    df: pd.DataFrame,
    unit_col: str,
    time_col: str,
    treat_col: str,
    event_time_col: str | None = None,
    cohort_col: str | None = None,
) -> pd.Series:
    """Return integer event-time series (NaN for never-treated units)."""
    if event_time_col and event_time_col in df.columns:
        return pd.to_numeric(df[event_time_col], errors="coerce")

    times = pd.to_numeric(df[time_col], errors="coerce")
    if cohort_col and cohort_col in df.columns:
        cohorts = pd.to_numeric(df[cohort_col], errors="coerce")
        cohorts = cohorts.where(cohorts > 0, np.nan)
        return times - cohorts

    # Infer first treatment period per unit from binary treat_col
    treated_rows = df.loc[pd.to_numeric(df[treat_col], errors="coerce") > 0]
    if treated_rows.empty:
        return pd.Series(np.nan, index=df.index, dtype=float)
    first_treat = treated_rows.groupby(unit_col)[time_col].min()
    unit_cohort = df[unit_col].map(first_treat)
    return times - pd.to_numeric(unit_cohort, errors="coerce")


# ─── Falsification Executor (8 Executable Attacks) ──────────────────────────


class FalsificationExecutor:
    """Deterministic executor for all 8 econometric falsification attacks."""

    def execute(
        self,
        attack_name: str,
        df: pd.DataFrame,
        empirical_package: Mapping[str, Any] | None = None,
        *,
        spec: Mapping[str, Any] | None = None,
        params: Mapping[str, Any] | None = None,
    ) -> AttackResult:
        """Dispatch and run a single named falsification attack."""
        if attack_name not in ATTACK_CATALOG:
            raise ValueError(f"Unknown attack '{attack_name}'. Expected one of {ALL_ATTACK_NAMES}")

        resolved = _resolve_spec(df, empirical_package, spec)
        merged_params = dict(ATTACK_CATALOG[attack_name].params)
        if params:
            merged_params.update(params)

        dispatch = {
            "rambachan_roth_breakdown": self.attack_rambachan_roth_breakdown,
            "oster_delta_bound": self.attack_oster_delta_bound,
            "leave_one_group_out": self.attack_leave_one_group_out,
            "timing_placebo_shift": self.attack_timing_placebo_shift,
            "alt_clustering_twoway": self.attack_alt_clustering_twoway,
            "anderson_rubin_weak_iv": self.attack_anderson_rubin_weak_iv,
            "rdd_bandwidth_halving": self.attack_rdd_bandwidth_halving,
            "leamer_eba_sign_flip": self.attack_leamer_eba_sign_flip,
        }
        return dispatch[attack_name](df, resolved, merged_params)

    # ── 1. Rambachan-Roth HonestDiD Breakdown ────────────────────────────────

    def attack_rambachan_roth_breakdown(
        self,
        df: pd.DataFrame,
        spec: Mapping[str, Any],
        params: Mapping[str, Any],
    ) -> AttackResult:
        meta = ATTACK_CATALOG["rambachan_roth_breakdown"]
        y_col = spec.get("y_col")
        treat_col = spec.get("treat_col")
        unit_col = spec.get("unit_col")
        time_col = spec.get("time_col")
        controls: list[str] = list(spec.get("controls") or [])

        if not (y_col and treat_col and unit_col and time_col):
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="SKIPPED",
                summary="Skipped: requires panel y_col, treat_col, unit_col, and time_col.",
            )

        base = _fit_ols_robust(
            df, y_col, [treat_col, *controls],
            unit_col=unit_col, time_col=time_col, cluster_col=unit_col,
        )
        base_coef = base["coef"][treat_col]
        base_se = base["se"][treat_col]
        base_p = base["pval"][treat_col]

        ev = _derive_event_time(
            df, unit_col, time_col, treat_col,
            event_time_col=spec.get("event_time_col"),
            cohort_col=spec.get("cohort_col"),
        )
        valid_ev = ev.dropna()
        if valid_ev.empty:
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="SKIPPED",
                baseline_coef=base_coef,
                baseline_se=base_se,
                baseline_pval=base_p,
                summary="Skipped: no treated event-time variation found.",
            )

        pre_leads = sorted(int(k) for k in valid_ev.unique() if k <= -2)
        post_lags = sorted(int(k) for k in valid_ev.unique() if k >= 0)
        if not pre_leads or not post_lags:
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="SKIPPED",
                baseline_coef=base_coef,
                baseline_se=base_se,
                baseline_pval=base_p,
                summary="Skipped: need at least one pre-period (<= -2) and one post-period (>= 0).",
            )

        # Keep window compact [-5, +5] for finite-sample precision
        pre_leads = pre_leads[-5:]
        post_lags = post_lags[:5]
        work = df.copy()
        lead_cols: list[str] = []
        for lead in pre_leads:
            cname = f"_ev_pre_{abs(lead)}"
            work[cname] = (ev == lead).astype(float)
            lead_cols.append(cname)
        lag_cols: list[str] = []
        for lag in post_lags:
            cname = f"_ev_post_{lag}"
            work[cname] = (ev == lag).astype(float)
            lag_cols.append(cname)

        es = _fit_ols_robust(
            work, y_col, [*lead_cols, *lag_cols, *controls],
            unit_col=unit_col, time_col=time_col, cluster_col=unit_col,
        )

        # Pre-trend coefficients ordered from earliest lead to -1 (normalized to 0)
        pre_betas = [es["coef"][c] for c in lead_cols] + [0.0]
        pre_diffs = [abs(pre_betas[i + 1] - pre_betas[i]) for i in range(len(pre_betas) - 1)]
        max_pre_jump = max(pre_diffs) if pre_diffs else 0.0

        # Joint Wald test for pre-trends = 0
        idx_pre = [es["col_names"].index(c) for c in lead_cols]
        b_pre = np.array([es["coef"][c] for c in lead_cols], dtype=float)
        v_pre = es["vcov"][np.ix_(idx_pre, idx_pre)]
        wald_stat = float(b_pre.T @ np.linalg.pinv(v_pre) @ b_pre)
        pretrend_pval = float(stats.chi2.sf(max(wald_stat, 0.0), df=len(lead_cols)))

        # Event-study post-treatment average (relative to l = -1) & its exact SE
        idx_post = [es["col_names"].index(c) for c in lag_cols]
        b_post_vec = np.array([es["coef"][c] for c in lag_cols], dtype=float)
        v_post = es["vcov"][np.ix_(idx_post, idx_post)]
        w_post = np.full(len(lag_cols), 1.0 / len(lag_cols), dtype=float)
        es_post_coef = float(w_post @ b_post_vec)
        es_post_se = float(math.sqrt(max(float(w_post @ v_post @ w_post), 0.0)))

        # Average post-treatment horizon relative to -1
        avg_horizon = float(np.mean([lag + 1 for lag in post_lags]))
        z_crit = float(stats.norm.ppf(0.975))
        margin = abs(es_post_coef) - z_crit * es_post_se

        if margin <= 0.0:
            m_bar_star = 0.0
        elif max_pre_jump <= 1e-10:
            m_bar_star = 10.0
        else:
            m_bar_star = float(min(10.0, margin / (avg_horizon * max_pre_jump)))

        # Worst-case bias-adjusted estimate at M_bar = 1.0
        bias_at_1 = avg_horizon * max_pre_jump
        sign_b = 1.0 if es_post_coef >= 0 else -1.0
        worst_coef_m1 = es_post_coef - sign_b * bias_at_1

        if m_bar_star < 0.5 or (pretrend_pval < 0.05 and m_bar_star < 1.0):
            status = "BROKEN"
            breaks = True
        elif m_bar_star < 1.0 or pretrend_pval < 0.10:
            status = "FRAGILE"
            breaks = False
        else:
            status = "SURVIVED"
            breaks = False

        return AttackResult(
            attack_name=meta.name,
            title=meta.title,
            category=meta.category,
            status=status,
            baseline_coef=base_coef,
            baseline_se=base_se,
            baseline_pval=base_p,
            attack_coef=float(worst_coef_m1),
            attack_se=es_post_se,
            attack_pval=pretrend_pval,
            breakdown_threshold=m_bar_star,
            threshold_name="M_bar_star",
            breaks_headline=breaks,
            summary=(
                f"HonestDiD breakdown M_bar* = {m_bar_star:.3f}, "
                f"joint pre-trend p = {pretrend_pval:.4f}, "
                f"max pre-period slope jump = {max_pre_jump:.4f}."
            ),
            details={
                "pre_leads": pre_leads,
                "post_lags": post_lags,
                "pre_coefs": {str(k): es["coef"][c] for k, c in zip(pre_leads, lead_cols)},
                "es_post_coef": es_post_coef,
                "es_post_se": es_post_se,
                "max_pre_jump": max_pre_jump,
                "avg_horizon": avg_horizon,
                "pretrend_wald": wald_stat,
                "pretrend_pval": pretrend_pval,
                "worst_coef_at_m1": worst_coef_m1,
            },
        )

    # ── 2. Oster (2019) Omitted Variable Bias Bound ──────────────────────────

    def attack_oster_delta_bound(
        self,
        df: pd.DataFrame,
        spec: Mapping[str, Any],
        params: Mapping[str, Any],
    ) -> AttackResult:
        meta = ATTACK_CATALOG["oster_delta_bound"]
        y_col = spec.get("y_col")
        treat_col = spec.get("treat_col")
        unit_col = spec.get("unit_col")
        time_col = spec.get("time_col")
        controls: list[str] = list(spec.get("controls") or [])
        r_max_mult = float(params.get("r_max_mult", 1.3))

        if not (y_col and treat_col):
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="SKIPPED",
                summary="Skipped: requires y_col and treat_col.",
            )

        # Short regression (no controls, no FE if no controls so R2 increases meaningfully)
        short_res = _fit_ols_robust(
            df, y_col, [treat_col],
            unit_col=unit_col if controls else None,
            time_col=time_col if controls else None,
            cluster_col=unit_col,
        )
        full_res = _fit_ols_robust(
            df, y_col, [treat_col, *controls],
            unit_col=unit_col, time_col=time_col, cluster_col=unit_col,
        )

        beta_short = short_res["coef"][treat_col]
        r2_short = short_res["r2"]
        beta_full = full_res["coef"][treat_col]
        se_full = full_res["se"][treat_col]
        p_full = full_res["pval"][treat_col]
        r2_full = full_res["r2"]

        r_max = min(1.0, max(r2_full + 1e-6, r_max_mult * r2_full))
        dr2 = r2_full - r2_short
        dbeta = beta_short - beta_full

        if dr2 <= 1e-10 or abs(dbeta) <= 1e-10:
            beta_star = beta_full
            delta_star = 10.0 if abs(beta_full) > 1e-10 else 0.0
        else:
            ratio = (r_max - r2_full) / dr2
            beta_star = beta_full - dbeta * ratio
            delta_star = (beta_full * dr2) / (dbeta * (r_max - r2_full))
            delta_star = float(max(-10.0, min(10.0, delta_star)))

        sign_flip = (beta_full * beta_star) < 0.0
        # Negative delta_star means adding controls moved beta AWAY from zero (strengthened effect)
        if sign_flip or (0.0 <= delta_star < 1.0):
            status = "BROKEN"
            breaks = True
        elif 1.0 <= delta_star < 2.0:
            status = "FRAGILE"
            breaks = False
        else:
            status = "SURVIVED"
            breaks = False

        return AttackResult(
            attack_name=meta.name,
            title=meta.title,
            category=meta.category,
            status=status,
            baseline_coef=beta_full,
            baseline_se=se_full,
            baseline_pval=p_full,
            attack_coef=float(beta_star),
            attack_se=se_full,
            attack_pval=p_full,
            breakdown_threshold=float(delta_star),
            threshold_name="oster_delta_star",
            breaks_headline=breaks,
            summary=(
                f"Oster δ* = {delta_star:.3f}, bias-adjusted β*(δ=1, R_max={r_max:.3f}) = "
                f"{beta_star:.4f} (short β = {beta_short:.4f}, controlled β = {beta_full:.4f})."
            ),
            details={
                "beta_short": beta_short,
                "r2_short": r2_short,
                "beta_full": beta_full,
                "r2_full": r2_full,
                "r_max": r_max,
                "beta_star": beta_star,
                "delta_star": delta_star,
                "sign_flip": sign_flip,
            },
        )

    # ── 3. Leave-One-Group-Out Cluster Stability ─────────────────────────────

    def attack_leave_one_group_out(
        self,
        df: pd.DataFrame,
        spec: Mapping[str, Any],
        params: Mapping[str, Any],
    ) -> AttackResult:
        meta = ATTACK_CATALOG["leave_one_group_out"]
        y_col = spec.get("y_col")
        treat_col = spec.get("treat_col")
        unit_col = spec.get("unit_col")
        time_col = spec.get("time_col")
        group_col = spec.get("group_col") or unit_col
        controls: list[str] = list(spec.get("controls") or [])

        if not (y_col and treat_col and group_col):
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="SKIPPED",
                summary="Skipped: requires y_col, treat_col, and group_col/unit_col.",
            )

        unique_groups = sorted(df[group_col].dropna().unique().tolist(), key=str)
        if len(unique_groups) < 3:
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="SKIPPED",
                summary=f"Skipped: fewer than 3 unique groups in '{group_col}'.",
            )

        base = _fit_ols_robust(
            df, y_col, [treat_col, *controls],
            unit_col=unit_col, time_col=time_col, cluster_col=unit_col or group_col,
        )
        base_coef = base["coef"][treat_col]
        base_se = base["se"][treat_col]
        base_p = base["pval"][treat_col]

        # Cap to 40 groups deterministically if unit_col has many entities
        max_groups = int(params.get("max_groups", 40))
        eval_groups = unique_groups[:max_groups]

        results_by_group: list[dict[str, Any]] = []
        for grp in eval_groups:
            sub = df.loc[df[group_col] != grp]
            if sub[treat_col].nunique() < 2 or len(sub) < 10:
                continue
            fit = _fit_ols_robust(
                sub, y_col, [treat_col, *controls],
                unit_col=unit_col, time_col=time_col, cluster_col=unit_col or group_col,
            )
            results_by_group.append(
                {
                    "dropped_group": str(grp),
                    "coef": fit["coef"][treat_col],
                    "se": fit["se"][treat_col],
                    "pval": fit["pval"][treat_col],
                }
            )

        if not results_by_group:
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="SKIPPED",
                baseline_coef=base_coef,
                baseline_se=base_se,
                baseline_pval=base_p,
                summary="Skipped: no valid leave-one-group-out subsamples.",
            )

        sign_flips = [r for r in results_by_group if (r["coef"] * base_coef) < 0.0]
        worst = max(results_by_group, key=lambda r: (r["pval"], -abs(r["coef"])))
        max_pval = float(worst["pval"])
        rel_shift = abs(worst["coef"] - base_coef) / max(abs(base_coef), 1e-8)

        if sign_flips or (base_p < 0.05 and max_pval > 0.10):
            status = "BROKEN"
            breaks = True
        elif (base_p < 0.05 and max_pval > 0.05) or rel_shift > 0.35:
            status = "FRAGILE"
            breaks = False
        else:
            status = "SURVIVED"
            breaks = False

        return AttackResult(
            attack_name=meta.name,
            title=meta.title,
            category=meta.category,
            status=status,
            baseline_coef=base_coef,
            baseline_se=base_se,
            baseline_pval=base_p,
            attack_coef=float(worst["coef"]),
            attack_se=float(worst["se"]),
            attack_pval=max_pval,
            breakdown_threshold=max_pval,
            threshold_name="max_leave_one_out_pval",
            breaks_headline=breaks,
            summary=(
                f"Evaluated {len(results_by_group)} '{group_col}' omissions: "
                f"worst drop is '{worst['dropped_group']}' "
                f"(coef = {worst['coef']:.4f}, p = {max_pval:.4f}, sign flips = {len(sign_flips)})."
            ),
            details={
                "group_col": group_col,
                "n_groups_evaluated": len(results_by_group),
                "worst_group": worst["dropped_group"],
                "min_coef": min(r["coef"] for r in results_by_group),
                "max_coef": max(r["coef"] for r in results_by_group),
                "max_pval": max_pval,
                "sign_flip_count": len(sign_flips),
                "relative_shift": rel_shift,
            },
        )

    # ── 4. Pre-Period Timing Placebo Shift ───────────────────────────────────

    def attack_timing_placebo_shift(
        self,
        df: pd.DataFrame,
        spec: Mapping[str, Any],
        params: Mapping[str, Any],
    ) -> AttackResult:
        meta = ATTACK_CATALOG["timing_placebo_shift"]
        y_col = spec.get("y_col")
        treat_col = spec.get("treat_col")
        unit_col = spec.get("unit_col")
        time_col = spec.get("time_col")
        controls: list[str] = list(spec.get("controls") or [])
        shift_periods = int(params.get("shift_periods", 2))

        if not (y_col and treat_col and unit_col and time_col):
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="SKIPPED",
                summary="Skipped: requires panel y_col, treat_col, unit_col, and time_col.",
            )

        base = _fit_ols_robust(
            df, y_col, [treat_col, *controls],
            unit_col=unit_col, time_col=time_col, cluster_col=unit_col,
        )
        base_coef = base["coef"][treat_col]
        base_se = base["se"][treat_col]
        base_p = base["pval"][treat_col]

        ev = _derive_event_time(
            df, unit_col, time_col, treat_col,
            event_time_col=spec.get("event_time_col"),
            cohort_col=spec.get("cohort_col"),
        )
        # Keep strictly pre-treatment observations (ev < 0 for treated units, and all never-treated
        # up to the max pre-treatment calendar period)
        treated_pre_mask = ev.notna() & (ev < 0)
        if not treated_pre_mask.any():
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="SKIPPED",
                baseline_coef=base_coef,
                baseline_se=base_se,
                baseline_pval=base_p,
                summary="Skipped: no pre-treatment observations available for timing placebo.",
            )

        max_pre_time = df.loc[treated_pre_mask, time_col].max()
        pre_df = df.loc[treated_pre_mask | (ev.isna() & (df[time_col] <= max_pre_time))].copy()
        pre_ev = ev.loc[pre_df.index]

        # Shift pseudo-treatment start backwards by shift_periods (e.g., ev >= -shift_periods)
        pre_df["_pseudo_treat"] = (pre_ev.notna() & (pre_ev >= -shift_periods)).astype(float)
        if pre_df["_pseudo_treat"].nunique() < 2 or len(pre_df) < 10:
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="SKIPPED",
                baseline_coef=base_coef,
                baseline_se=base_se,
                baseline_pval=base_p,
                summary="Skipped: insufficient pre-period variation for pseudo-treatment.",
            )

        plac = _fit_ols_robust(
            pre_df, y_col, ["_pseudo_treat", *controls],
            unit_col=unit_col, time_col=time_col, cluster_col=unit_col,
        )
        p_coef = plac["coef"]["_pseudo_treat"]
        p_se = plac["se"]["_pseudo_treat"]
        p_val = plac["pval"]["_pseudo_treat"]

        same_sign = (p_coef * base_coef) > 0.0
        if (p_val < 0.05 and same_sign) or p_val < 0.01:
            status = "BROKEN"
            breaks = True
        elif p_val < 0.10:
            status = "FRAGILE"
            breaks = False
        else:
            status = "SURVIVED"
            breaks = False

        return AttackResult(
            attack_name=meta.name,
            title=meta.title,
            category=meta.category,
            status=status,
            baseline_coef=base_coef,
            baseline_se=base_se,
            baseline_pval=base_p,
            attack_coef=p_coef,
            attack_se=p_se,
            attack_pval=p_val,
            breakdown_threshold=p_val,
            threshold_name="placebo_pval",
            breaks_headline=breaks,
            summary=(
                f"Pre-period timing placebo (shift=-{shift_periods}): "
                f"coef = {p_coef:.4f}, SE = {p_se:.4f}, p = {p_val:.4f} (N = {plac['n_obs']})."
            ),
            details={
                "shift_periods": shift_periods,
                "pre_n_obs": plac["n_obs"],
                "same_sign_as_baseline": same_sign,
            },
        )

    # ── 5. Two-Way Clustering SE Inflation ───────────────────────────────────

    def attack_alt_clustering_twoway(
        self,
        df: pd.DataFrame,
        spec: Mapping[str, Any],
        params: Mapping[str, Any],
    ) -> AttackResult:
        meta = ATTACK_CATALOG["alt_clustering_twoway"]
        y_col = spec.get("y_col")
        treat_col = spec.get("treat_col")
        unit_col = spec.get("unit_col")
        time_col = spec.get("time_col")
        controls: list[str] = list(spec.get("controls") or [])

        if not (y_col and treat_col and unit_col and time_col):
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="SKIPPED",
                summary="Skipped: requires panel y_col, treat_col, unit_col, and time_col.",
            )

        oneway = _fit_ols_robust(
            df, y_col, [treat_col, *controls],
            unit_col=unit_col, time_col=time_col, cluster_col=unit_col,
        )
        twoway = _fit_ols_robust(
            df, y_col, [treat_col, *controls],
            unit_col=unit_col, time_col=time_col, twoway_cluster=(unit_col, time_col),
        )

        b_coef = oneway["coef"][treat_col]
        se_1 = oneway["se"][treat_col]
        p_1 = oneway["pval"][treat_col]
        se_2 = twoway["se"][treat_col]
        p_2 = twoway["pval"][treat_col]
        inflation = se_2 / max(se_1, 1e-12)

        if p_1 < 0.05 and p_2 > 0.10:
            status = "BROKEN"
            breaks = True
        elif inflation > 1.5 or (p_1 < 0.05 and p_2 > 0.05):
            status = "FRAGILE"
            breaks = False
        else:
            status = "SURVIVED"
            breaks = False

        return AttackResult(
            attack_name=meta.name,
            title=meta.title,
            category=meta.category,
            status=status,
            baseline_coef=b_coef,
            baseline_se=se_1,
            baseline_pval=p_1,
            attack_coef=b_coef,
            attack_se=se_2,
            attack_pval=p_2,
            breakdown_threshold=float(inflation),
            threshold_name="se_inflation_ratio",
            breaks_headline=breaks,
            summary=(
                f"Two-way ({unit_col} × {time_col}) SE = {se_2:.4f} vs one-way SE = {se_1:.4f} "
                f"(inflation = {inflation:.2f}x, two-way p = {p_2:.4f})."
            ),
            details={
                "se_oneway": se_1,
                "pval_oneway": p_1,
                "se_twoway": se_2,
                "pval_twoway": p_2,
                "se_inflation_ratio": inflation,
            },
        )

    # ── 6. Weak-IV Robust Anderson-Rubin 95% Confidence Set ──────────────────

    def attack_anderson_rubin_weak_iv(
        self,
        df: pd.DataFrame,
        spec: Mapping[str, Any],
        params: Mapping[str, Any],
    ) -> AttackResult:
        meta = ATTACK_CATALOG["anderson_rubin_weak_iv"]
        y_col = spec.get("y_col")
        endog_col = spec.get("endog_col") or spec.get("treat_col")
        iv_col = spec.get("iv_col")
        controls: list[str] = list(spec.get("controls") or [])

        if not (y_col and endog_col and iv_col):
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="SKIPPED",
                summary="Skipped: no IV specification (iv_col + endog_col) provided.",
            )

        needed = [y_col, endog_col, iv_col, *controls]
        work = df.dropna(subset=needed).copy()
        n = len(work)
        if n < 15:
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="SKIPPED",
                summary=f"Skipped: insufficient IV observations ({n}).",
            )

        y = work[y_col].to_numpy(dtype=float)
        d = work[endog_col].to_numpy(dtype=float)
        z = work[iv_col].to_numpy(dtype=float)

        # Partial out constant + controls via Frisch-Waugh-Lovell
        W_parts = [np.ones((n, 1), dtype=float)]
        for c in controls:
            W_parts.append(work[c].to_numpy(dtype=float).reshape(-1, 1))
        W = np.hstack(W_parts)
        k_w = W.shape[1]
        dof = max(n - k_w - 1, 1)

        def _resid(v: np.ndarray) -> np.ndarray:
            coef, *_ = np.linalg.lstsq(W, v, rcond=None)
            return v - W @ coef

        y_p = _resid(y)
        d_p = _resid(d)
        z_p = _resid(z)

        zz = float(z_p @ z_p)
        zd = float(z_p @ d_p)
        zy = float(z_p @ y_p)
        if zz <= 1e-12:
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="ERROR",
                summary="Instrument has zero residual variation after controls.",
            )

        # First-stage F-statistic
        pi_hat = zd / zz
        v1 = d_p - pi_hat * z_p
        rss1 = float(v1 @ v1)
        ess1 = float((pi_hat**2) * zz)
        f_first = (ess1 / 1.0) / max(rss1 / dof, 1e-15)

        # 2SLS point estimate & asymptotic SE
        if abs(zd) > 1e-12:
            beta_2sls = zy / zd
            u_2sls = y_p - beta_2sls * d_p
            sigma2 = float((u_2sls @ u_2sls) / dof)
            se_2sls = math.sqrt(max(sigma2 * zz / (zd**2), 0.0))
            p_2sls = float(2.0 * stats.t.sf(abs(beta_2sls / max(se_2sls, 1e-12)), df=dof))
        else:
            beta_2sls = 0.0
            se_2sls = float("inf")
            p_2sls = 1.0

        # Exact Anderson-Rubin test for H0: beta = 0
        # AR(b) = dof * (z'(y - b*d))^2 / (zz * ||y - b*d||^2 - (z'(y - b*d))^2) <= F_crit
        # Equivalent quadratic: A*b^2 + B*b + C <= 0
        f_crit = float(stats.f.ppf(0.95, 1, dof))
        ar_num_0 = zy**2
        ar_den_0 = max(zz * float(y_p @ y_p) - ar_num_0, 1e-15)
        ar_stat_0 = dof * (ar_num_0 / ar_den_0)
        ar_pval_0 = float(stats.f.sf(max(ar_stat_0, 0.0), 1, dof))

        # Invert AR(b) <= f_crit:
        # (dof + f_crit) * (zy - b*zd)^2 - f_crit * zz * (yy - 2*b*dy + b^2*dd) <= 0
        yy = float(y_p @ y_p)
        dd = float(d_p @ d_p)
        dy = float(d_p @ y_p)
        c_mult = dof + f_crit
        A = c_mult * (zd**2) - f_crit * zz * dd
        B = -2.0 * (c_mult * zy * zd - f_crit * zz * dy)
        C = c_mult * (zy**2) - f_crit * zz * yy

        ci_bounded = False
        ar_ci: list[float | None] = [None, None]
        disc = B**2 - 4.0 * A * C
        if A > 0.0 and disc >= 0.0:
            root_lo = (-B - math.sqrt(disc)) / (2.0 * A)
            root_hi = (-B + math.sqrt(disc)) / (2.0 * A)
            ar_ci = [float(min(root_lo, root_hi)), float(max(root_lo, root_hi))]
            ci_bounded = True

        if not ci_bounded or (p_2sls < 0.05 and ar_pval_0 > 0.10):
            status = "BROKEN"
            breaks = True
        elif f_first < 10.0 or (p_2sls < 0.05 and ar_pval_0 > 0.05):
            status = "FRAGILE"
            breaks = False
        else:
            status = "SURVIVED"
            breaks = False

        ci_str = f"[{ar_ci[0]:.4f}, {ar_ci[1]:.4f}]" if ci_bounded else "unbounded (-∞, +∞)"
        return AttackResult(
            attack_name=meta.name,
            title=meta.title,
            category=meta.category,
            status=status,
            baseline_coef=float(beta_2sls),
            baseline_se=float(se_2sls) if math.isfinite(se_2sls) else None,
            baseline_pval=float(p_2sls),
            attack_coef=float(beta_2sls),
            attack_se=float(se_2sls) if math.isfinite(se_2sls) else None,
            attack_pval=ar_pval_0,
            breakdown_threshold=float(f_first),
            threshold_name="first_stage_f",
            breaks_headline=breaks,
            summary=(
                f"First-stage F = {f_first:.2f}, 2SLS β = {beta_2sls:.4f} (p = {p_2sls:.4f}), "
                f"Anderson-Rubin p(H0:β=0) = {ar_pval_0:.4f}, 95% AR CI = {ci_str}."
            ),
            details={
                "first_stage_f": f_first,
                "ar_stat_zero": ar_stat_0,
                "ar_pval_zero": ar_pval_0,
                "ar_ci_95": ar_ci,
                "ar_ci_bounded": ci_bounded,
                "n_obs": n,
            },
        )

    # ── 7. RDD Bandwidth Sensitivity (0.5x / 1.5x) ───────────────────────────

    def attack_rdd_bandwidth_halving(
        self,
        df: pd.DataFrame,
        spec: Mapping[str, Any],
        params: Mapping[str, Any],
    ) -> AttackResult:
        meta = ATTACK_CATALOG["rdd_bandwidth_halving"]
        y_col = spec.get("y_col")
        running_col = spec.get("running_col")
        cutoff = float(spec.get("cutoff", 0.0))

        if not (y_col and running_col):
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="SKIPPED",
                summary="Skipped: no RDD specification (running_col) provided.",
            )

        work = df[[y_col, running_col]].dropna().copy()
        r = work[running_col].to_numpy(dtype=float) - cutoff
        n = len(work)
        if n < 30:
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="SKIPPED",
                summary=f"Skipped: insufficient RDD observations ({n}).",
            )

        h_base = spec.get("bandwidth")
        if h_base is None or h_base <= 0:
            r_sd = float(np.std(r, ddof=1))
            h_base = max(1.84 * r_sd * (n ** (-0.2)), 1e-4)

        work["_r_centered"] = r
        work["_treat_rd"] = (r >= 0.0).astype(float)
        work["_r_x_treat"] = work["_r_centered"] * work["_treat_rd"]

        def _fit_local_linear(h: float) -> dict[str, Any]:
            w = np.maximum(0.0, 1.0 - np.abs(r) / h)
            fit = _fit_ols_robust(
                work,
                y_col,
                ["_treat_rd", "_r_centered", "_r_x_treat"],
                weights=w,
            )
            return {
                "bandwidth": float(h),
                "n_eff": int(fit["n_obs"]),
                "coef": float(fit["coef"]["_treat_rd"]),
                "se": float(fit["se"]["_treat_rd"]),
                "pval": float(fit["pval"]["_treat_rd"]),
            }

        est_10 = _fit_local_linear(h_base)
        est_05 = _fit_local_linear(0.5 * h_base)
        est_15 = _fit_local_linear(1.5 * h_base)

        b10, p10 = est_10["coef"], est_10["pval"]
        b05, p05 = est_05["coef"], est_05["pval"]
        b15, p15 = est_15["coef"], est_15["pval"]

        sign_flip = (b10 * b05 < 0.0) or (b10 * b15 < 0.0)
        max_rel_change = max(abs(b05 - b10), abs(b15 - b10)) / max(abs(b10), 1e-8)
        worst = est_05 if p05 >= p15 else est_15

        if sign_flip or (p10 < 0.05 and max(p05, p15) > 0.10):
            status = "BROKEN"
            breaks = True
        elif max_rel_change > 0.35 or (p10 < 0.05 and max(p05, p15) > 0.05):
            status = "FRAGILE"
            breaks = False
        else:
            status = "SURVIVED"
            breaks = False

        return AttackResult(
            attack_name=meta.name,
            title=meta.title,
            category=meta.category,
            status=status,
            baseline_coef=b10,
            baseline_se=est_10["se"],
            baseline_pval=p10,
            attack_coef=worst["coef"],
            attack_se=worst["se"],
            attack_pval=worst["pval"],
            breakdown_threshold=float(max_rel_change),
            threshold_name="bw_max_rel_change",
            breaks_headline=breaks,
            summary=(
                f"RDD bandwidth sensitivity (h={h_base:.3f}): "
                f"1.0h β={b10:.4f} (p={p10:.4f}), "
                f"0.5h β={b05:.4f} (p={p05:.4f}), "
                f"1.5h β={b15:.4f} (p={p15:.4f})."
            ),
            details={
                "cutoff": cutoff,
                "est_05x": est_05,
                "est_10x": est_10,
                "est_15x": est_15,
                "sign_flip": sign_flip,
                "max_rel_change": max_rel_change,
            },
        )

    # ── 8. Leamer Extreme Bounds Analysis Sign Flip ──────────────────────────

    def attack_leamer_eba_sign_flip(
        self,
        df: pd.DataFrame,
        spec: Mapping[str, Any],
        params: Mapping[str, Any],
    ) -> AttackResult:
        meta = ATTACK_CATALOG["leamer_eba_sign_flip"]
        y_col = spec.get("y_col")
        treat_col = spec.get("treat_col")
        unit_col = spec.get("unit_col")
        time_col = spec.get("time_col")
        controls: list[str] = list(spec.get("controls") or [])
        max_subsets = int(params.get("max_subsets", 64))

        if not (y_col and treat_col):
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="SKIPPED",
                summary="Skipped: requires y_col and treat_col.",
            )

        if not controls:
            return AttackResult(
                attack_name=meta.name,
                title=meta.title,
                category=meta.category,
                status="SKIPPED",
                summary="Skipped: no control variables available for Leamer EBA subsets.",
            )

        base = _fit_ols_robust(
            df, y_col, [treat_col, *controls],
            unit_col=unit_col, time_col=time_col, cluster_col=unit_col,
        )
        base_coef = base["coef"][treat_col]
        base_se = base["se"][treat_col]
        base_p = base["pval"][treat_col]

        # Build deterministic subset list
        subsets: list[tuple[str, ...]] = []
        if len(controls) <= 6:
            for r in range(len(controls) + 1):
                subsets.extend(itertools.combinations(controls, r))
        else:
            subsets.append(())
            subsets.extend((c,) for c in controls)
            subsets.extend(
                tuple(c for c in controls if c != drop_c) for drop_c in controls
            )
            subsets.append(tuple(controls))
            for pair in itertools.combinations(controls, 2):
                if len(subsets) >= max_subsets:
                    break
                subsets.append(pair)
        subsets = subsets[:max_subsets]

        runs: list[dict[str, Any]] = []
        for sub_ctrls in subsets:
            fit = _fit_ols_robust(
                df, y_col, [treat_col, *sub_ctrls],
                unit_col=unit_col, time_col=time_col, cluster_col=unit_col,
            )
            runs.append(
                {
                    "controls": list(sub_ctrls),
                    "coef": fit["coef"][treat_col],
                    "se": fit["se"][treat_col],
                    "pval": fit["pval"][treat_col],
                }
            )

        coefs = [r["coef"] for r in runs]
        lower_b = float(min(coefs))
        upper_b = float(max(coefs))
        sign_flip_count = sum(1 for c in coefs if (c * base_coef) < 0.0)
        sign_flip_rate = sign_flip_count / len(runs)
        insig_count = sum(1 for r in runs if r["pval"] > 0.10)
        insig_rate = insig_count / len(runs)
        spread_ratio = (upper_b - lower_b) / max(abs(base_coef), 1e-8)

        worst_run = max(runs, key=lambda r: (r["pval"], abs(r["coef"] - base_coef)))

        if (lower_b * upper_b) < 0.0 or (base_p < 0.05 and insig_rate > 0.50):
            status = "BROKEN"
            breaks = True
        elif insig_rate > 0.20 or spread_ratio > 0.75:
            status = "FRAGILE"
            breaks = False
        else:
            status = "SURVIVED"
            breaks = False

        return AttackResult(
            attack_name=meta.name,
            title=meta.title,
            category=meta.category,
            status=status,
            baseline_coef=base_coef,
            baseline_se=base_se,
            baseline_pval=base_p,
            attack_coef=float(worst_run["coef"]),
            attack_se=float(worst_run["se"]),
            attack_pval=float(worst_run["pval"]),
            breakdown_threshold=float(sign_flip_rate),
            threshold_name="sign_flip_rate",
            breaks_headline=breaks,
            summary=(
                f"Leamer EBA across {len(runs)} control subsets: "
                f"β ∈ [{lower_b:.4f}, {upper_b:.4f}], "
                f"sign flips = {sign_flip_count}/{len(runs)}, "
                f"insignificant (p>0.10) = {insig_count}/{len(runs)}."
            ),
            details={
                "n_subsets": len(runs),
                "lower_bound": lower_b,
                "upper_bound": upper_b,
                "sign_flip_count": sign_flip_count,
                "sign_flip_rate": sign_flip_rate,
                "insig_count": insig_count,
                "insig_rate": insig_rate,
                "spread_ratio": spread_ratio,
                "worst_controls": worst_run["controls"],
            },
        )


# ─── Adversarial Referee Agent ──────────────────────────────────────────────


def _populate_attack_ledger(
    ledger: NumericLedger,
    report: AdversarialReport,
) -> NumericLedger:
    """Register all adversarial attack metrics into ``NumericLedger`` under ``redteam.*``."""
    b_coef = _finite_float(report.baseline_summary.get("coef"))
    b_se = _finite_float(report.baseline_summary.get("se"))
    b_p = _finite_float(report.baseline_summary.get("pval"))

    if b_coef is not None and "did.main.coef" not in ledger:
        ledger.add("did.main.coef", b_coef, precision=4, source="adversarial_referee.baseline")
    if b_se is not None and "did.main.se" not in ledger:
        ledger.add("did.main.se", b_se, precision=4, source="adversarial_referee.baseline")
    if b_p is not None and "did.main.pval" not in ledger:
        ledger.add("did.main.pval", b_p, unit="p", precision=4, source="adversarial_referee.baseline")

    ledger.add(
        "redteam.summary.total_run",
        len(report.attacks_run),
        precision=0,
        source="adversarial_referee",
        raw_label="Total adversarial attacks executed",
    )
    ledger.add(
        "redteam.summary.broken_count",
        len(report.breaking_attacks),
        precision=0,
        source="adversarial_referee",
        raw_label="Breaking attacks count",
    )
    ledger.add(
        "redteam.summary.fragile_count",
        len(report.fragile_attacks),
        precision=0,
        source="adversarial_referee",
        raw_label="Fragile attacks count",
    )
    ledger.add(
        "redteam.summary.survived_count",
        len(report.survived_attacks),
        precision=0,
        source="adversarial_referee",
        raw_label="Survived attacks count",
    )

    for res in report.attacks_run:
        prefix = f"redteam.{res.attack_name}"
        if res.baseline_coef is not None:
            ledger.add(
                f"{prefix}.baseline_coef",
                res.baseline_coef,
                precision=4,
                source=f"adversarial_referee.{res.attack_name}",
                table_ref="tab:appendix_adversarial",
                raw_label=f"{res.title} baseline coef",
            )
        if res.baseline_se is not None:
            ledger.add(
                f"{prefix}.baseline_se",
                res.baseline_se,
                precision=4,
                source=f"adversarial_referee.{res.attack_name}",
                table_ref="tab:appendix_adversarial",
            )
        if res.baseline_pval is not None:
            ledger.add(
                f"{prefix}.baseline_pval",
                res.baseline_pval,
                unit="p",
                precision=4,
                source=f"adversarial_referee.{res.attack_name}",
                table_ref="tab:appendix_adversarial",
            )
        if res.attack_coef is not None:
            ledger.add(
                f"{prefix}.attack_coef",
                res.attack_coef,
                precision=4,
                source=f"adversarial_referee.{res.attack_name}",
                table_ref="tab:appendix_adversarial",
                raw_label=f"{res.title} attack coef",
            )
        if res.attack_se is not None:
            ledger.add(
                f"{prefix}.attack_se",
                res.attack_se,
                precision=4,
                source=f"adversarial_referee.{res.attack_name}",
                table_ref="tab:appendix_adversarial",
            )
        if res.attack_pval is not None:
            ledger.add(
                f"{prefix}.attack_pval",
                res.attack_pval,
                unit="p",
                precision=4,
                source=f"adversarial_referee.{res.attack_name}",
                table_ref="tab:appendix_adversarial",
            )
        if res.breakdown_threshold is not None:
            ledger.add(
                f"{prefix}.threshold",
                res.breakdown_threshold,
                precision=4,
                source=f"adversarial_referee.{res.attack_name}",
                table_ref="tab:appendix_adversarial",
                raw_label=f"{res.title} ({res.threshold_name})",
            )

    return ledger


class AdversarialRefereeAgent:
    """Selects, executes, and synthesizes econometric falsification attacks."""

    def __init__(self, executor: FalsificationExecutor | None = None) -> None:
        self.executor = executor or FalsificationExecutor()

    def select_attacks(
        self,
        df: pd.DataFrame,
        empirical_package: Mapping[str, Any] | None = None,
        *,
        design_type: str | None = None,
        spec: Mapping[str, Any] | None = None,
        include_attacks: Sequence[str] | None = None,
    ) -> list[AttackSpec]:
        """Select applicable attacks based on design type and available columns."""
        if include_attacks is not None:
            selected: list[AttackSpec] = []
            for name in include_attacks:
                if name not in ATTACK_CATALOG:
                    raise ValueError(f"Unknown attack '{name}'")
                selected.append(ATTACK_CATALOG[name])
            return selected

        resolved = _resolve_spec(df, empirical_package, spec)
        dtype = (design_type or resolved["design_type"]).strip().lower()

        chosen: list[AttackSpec] = []
        for name in ALL_ATTACK_NAMES:
            attack = ATTACK_CATALOG[name]
            if dtype in attack.applicable_designs:
                chosen.append(attack)
            elif name == "anderson_rubin_weak_iv" and resolved.get("iv_col"):
                chosen.append(attack)
            elif name == "rdd_bandwidth_halving" and resolved.get("running_col"):
                chosen.append(attack)
        return chosen

    def run(
        self,
        df: pd.DataFrame,
        empirical_package: Mapping[str, Any] | None = None,
        *,
        design_type: str | None = None,
        spec: Mapping[str, Any] | None = None,
        include_attacks: Sequence[str] | None = None,
        ledger: NumericLedger | None = None,
    ) -> AdversarialReport:
        """Execute all selected attacks and compute the overall survival verdict."""
        resolved = _resolve_spec(df, empirical_package, spec)
        dtype = (design_type or resolved["design_type"]).strip().lower()
        attacks = self.select_attacks(
            df,
            empirical_package,
            design_type=dtype,
            spec=spec,
            include_attacks=include_attacks,
        )

        attacks_run: list[AttackResult] = []
        attacks_skipped: list[AttackResult] = []
        breaking: list[str] = []
        fragile: list[str] = []
        survived: list[str] = []
        errored: list[str] = []
        downgrade_reasons: list[str] = []

        for attack in attacks:
            try:
                res = self.executor.execute(
                    attack.name,
                    df,
                    empirical_package,
                    spec=resolved,
                    params=attack.params,
                )
            except Exception as exc:
                res = AttackResult(
                    attack_name=attack.name,
                    title=attack.title,
                    category=attack.category,
                    status="ERROR",
                    summary=f"Execution error: {exc}",
                )
            if res.status == "SKIPPED":
                attacks_skipped.append(res)
                continue

            attacks_run.append(res)
            if res.status == "BROKEN" or res.breaks_headline:
                breaking.append(res.attack_name)
                downgrade_reasons.append(
                    f"{res.title}: {res.summary}"
                )
            elif res.status == "ERROR":
                errored.append(res.attack_name)
                downgrade_reasons.append(
                    f"{res.title} failed to verify: {res.summary}"
                )
            elif res.status == "FRAGILE":
                fragile.append(res.attack_name)
            elif res.status == "SURVIVED":
                survived.append(res.attack_name)

        if breaking:
            verdict = "BROKEN"
            claim_downgrade = True
        elif len(attacks_run) == 0 or errored:
            verdict = "UNVERIFIED"
            claim_downgrade = bool(errored)
        elif fragile:
            verdict = "FRAGILE"
            claim_downgrade = len(fragile) >= 2
            if claim_downgrade:
                downgrade_reasons.append(
                    f"Multiple ({len(fragile)}) robustness checks flagged FRAGILE: {', '.join(fragile)}."
                )
        else:
            verdict = "SURVIVED"
            claim_downgrade = False

        # Extract representative baseline summary from first run with baseline_coef
        baseline_summary: dict[str, Any] = {}
        for res in attacks_run:
            if res.baseline_coef is not None:
                baseline_summary = {
                    "coef": res.baseline_coef,
                    "se": res.baseline_se,
                    "pval": res.baseline_pval,
                }
                break

        base_ledger = (
            NumericLedger.from_dict(ledger.to_dict())
            if ledger is not None
            else NumericLedger.from_empirical_package(empirical_package or {})
        )

        report = AdversarialReport(
            verdict=verdict,
            claim_downgrade_recommended=claim_downgrade,
            downgrade_reasons=downgrade_reasons,
            design_type=dtype,
            baseline_summary=baseline_summary,
            attacks_run=attacks_run,
            attacks_skipped=attacks_skipped,
            breaking_attacks=breaking,
            fragile_attacks=fragile,
            survived_attacks=survived,
        )
        report.ledger = _populate_attack_ledger(base_ledger, report)
        return report


# ─── Referee Response Builder (NumericLedger-Bound) ─────────────────────────


def _tex_escape(text: str) -> str:
    out = str(text or "")
    for old, new in (
        ("\\", r"\textbackslash{}"),
        ("&", r"\&"),
        ("%", r"\%"),
        ("$", r"\$"),
        ("#", r"\#"),
        ("_", r"\_"),
    ):
        out = out.replace(old, new)
    return out


class RefereeResponseBuilder:
    """Generates ``REFEREE_RESPONSE.md`` and LaTeX appendix tables bound to ``NumericLedger``."""

    def build_markdown(
        self,
        report: AdversarialReport,
        ledger: NumericLedger | None = None,
        *,
        title: str = "Adversarial Referee & Falsification Response",
        macro_syntax: str = "mustache",
    ) -> tuple[str, NumericLedger]:
        """Build Markdown response with every empirical value bound via ``NumericLedger`` macros.

        Returns ``(markdown_text, populated_ledger)`` so callers can immediately pass both
        into ``numeric_provenance.bind_and_audit_manuscript()`` with zero numeric drift.
        """
        active_ledger = (
            NumericLedger.from_dict(ledger.to_dict())
            if ledger is not None
            else (
                NumericLedger.from_dict(report.ledger.to_dict())
                if report.ledger is not None
                else NumericLedger()
            )
        )
        _populate_attack_ledger(active_ledger, report)

        def _ref(key: str) -> str:
            if key not in active_ledger:
                return "N/A"
            if macro_syntax == "latex":
                return f"\\empval{{{key}}}"
            return f"{{{{emp:{key}}}}}"

        lines: list[str] = [
            f"# {title}",
            "",
            "## Executive Verdict & Claim-Boundary Assessment",
            "",
            f"- **Design Type**: `{report.design_type}`",
            f"- **Overall Adversarial Verdict**: **{report.verdict}**",
            f"- **Attacks Executed**: {_ref('redteam.summary.total_run')} "
            f"(Survived: {_ref('redteam.summary.survived_count')}, "
            f"Fragile: {_ref('redteam.summary.fragile_count')}, "
            f"Broken: {_ref('redteam.summary.broken_count')})",
            f"- **Claim Downgrade Recommended**: **{'YES' if report.claim_downgrade_recommended else 'NO'}**",
        ]

        if "did.main.coef" in active_ledger:
            lines.append(
                f"- **Headline Estimate**: coef = {_ref('did.main.coef')}, "
                f"SE = {_ref('did.main.se')}, p = {_ref('did.main.pval')}"
            )

        if report.claim_downgrade_recommended:
            lines.extend(
                [
                    "",
                    "> **Claim-Downgrade Advisory**: One or more executable falsification "
                    "attacks broke the headline specification. Downgrade causal language to "
                    "associational / conditional evidence and report the exact breakdown "
                    "thresholds in the manuscript.",
                ]
            )
            for reason in report.downgrade_reasons:
                # Strip raw floats from advisory bullet by referencing attack names cleanly
                lines.append(f"- Trigger: `{reason.split(':', 1)[0]}`")

        lines.extend(
            [
                "",
                "## Robustness & Falsification Summary Table",
                "",
                "| Attack | Category | Status | Baseline Coef | Attack Coef | Attack p-val | Threshold Metric | Breakdown Value |",
                "|---|---|---|---:|---:|---:|---|---:|",
            ]
        )

        for res in report.attacks_run:
            p = f"redteam.{res.attack_name}"
            lines.append(
                f"| {res.title} | {res.category} | **{res.status}** | "
                f"{_ref(f'{p}.baseline_coef')} | {_ref(f'{p}.attack_coef')} | "
                f"{_ref(f'{p}.attack_pval')} | `{res.threshold_name or 'n/a'}` | "
                f"{_ref(f'{p}.threshold')} |"
            )

        lines.extend(["", "## Point-by-Point Technical Notes", ""])
        for idx, res in enumerate(report.attacks_run, 1):
            p = f"redteam.{res.attack_name}"
            lines.extend(
                [
                    f"### {idx}. {res.title} (`{res.attack_name}`)",
                    f"- **Category**: {res.category}",
                    f"- **Verdict**: **{res.status}** (Breaks headline: {'Yes' if res.breaks_headline else 'No'})",
                    f"- **Bound Estimates**: baseline coef = {_ref(f'{p}.baseline_coef')}, "
                    f"attack coef = {_ref(f'{p}.attack_coef')}, "
                    f"attack p-val = {_ref(f'{p}.attack_pval')}, "
                    f"`{res.threshold_name or 'threshold'}` = {_ref(f'{p}.threshold')}",
                    "",
                ]
            )

        if report.attacks_skipped:
            lines.extend(["## Skipped Attacks (Not Applicable to Design)", ""])
            for res in report.attacks_skipped:
                lines.append(f"- `{res.attack_name}` ({res.title}): {res.summary}")
            lines.append("")

        return "\n".join(lines), active_ledger

    def build_latex_appendix_table(
        self,
        report: AdversarialReport,
        ledger: NumericLedger | None = None,
        *,
        caption: str = "Adversarial Falsification and Robustness Diagnostics",
        label: str = "tab:appendix_adversarial",
    ) -> str:
        """Emit a journal-ready ``booktabs`` + ``threeparttable`` LaTeX appendix table."""
        active_ledger = (
            NumericLedger.from_dict(ledger.to_dict())
            if ledger is not None
            else (
                NumericLedger.from_dict(report.ledger.to_dict())
                if report.ledger is not None
                else NumericLedger()
            )
        )
        _populate_attack_ledger(active_ledger, report)

        def _tex_ref(key: str) -> str:
            return f"\\empval{{{key}}}" if key in active_ledger else "--"

        rows: list[str] = []
        for res in report.attacks_run:
            p = f"redteam.{res.attack_name}"
            rows.append(
                f"{_tex_escape(res.title)} & {_tex_escape(res.category)} & "
                f"\\textbf{{{_tex_escape(res.status)}}} & "
                f"{_tex_ref(f'{p}.baseline_coef')} & {_tex_ref(f'{p}.attack_coef')} & "
                f"{_tex_ref(f'{p}.attack_pval')} & {_tex_ref(f'{p}.threshold')} \\\\"
            )

        body = "\n".join(rows) if rows else r"\multicolumn{7}{c}{No attacks executed.} \\"
        return "\n".join(
            [
                r"\begin{table}[htbp]",
                r"\centering",
                r"\begin{threeparttable}",
                f"\\caption{{{_tex_escape(caption)}}}",
                f"\\label{{{_tex_escape(label)}}}",
                r"\begin{tabular}{lllrrrr}",
                r"\toprule",
                r"Falsification Test & Category & Status & Baseline $\hat{\beta}$ & Attack $\hat{\beta}$ & Attack $p$ & Threshold \\",
                r"\midrule",
                body,
                r"\bottomrule",
                r"\end{tabular}",
                r"\begin{tablenotes}[flushleft]",
                r"\small",
                f"\\item \\textit{{Notes:}} Overall adversarial verdict: \\textbf{{{_tex_escape(report.verdict)}}}. "
                r"All numeric values are bound via \texttt{\textbackslash empval\{\}} to \texttt{numeric\_ledger.json}.",
                r"\end{tablenotes}",
                r"\end{threeparttable}",
                r"\end{table}",
                "",
            ]
        )

    def write_artifacts(
        self,
        report: AdversarialReport,
        output_dir: str | Path,
        *,
        ledger: NumericLedger | None = None,
        macro_syntax: str = "mustache",
    ) -> dict[str, Path]:
        """Write ``REFEREE_RESPONSE.md``, ``appendix_robustness_table.tex``, and ``adversarial_report.json``."""
        out_dir = Path(output_dir)
        out_dir.mkdir(parents=True, exist_ok=True)

        md_text, populated_ledger = self.build_markdown(
            report, ledger=ledger, macro_syntax=macro_syntax
        )
        tex_text = self.build_latex_appendix_table(report, ledger=populated_ledger)

        md_path = out_dir / "REFEREE_RESPONSE.md"
        tex_path = out_dir / "appendix_robustness_table.tex"
        json_path = out_dir / "adversarial_report.json"

        md_path.write_text(md_text, encoding="utf-8")
        tex_path.write_text(tex_text, encoding="utf-8")
        json_path.write_text(
            json.dumps(report.to_dict(), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return {
            "markdown": md_path,
            "latex_table": tex_path,
            "json": json_path,
        }
