"""Deterministic panel data profiler for empirical DID / causal inference workflows.

Inspects a panel ``pandas.DataFrame`` without calling any LLM or network API:
  - Auto-detects unit ID, time, treatment, cohort, outcome, and cluster columns
  - Classifies treatment rollout as ``staggered``, ``common``, or ``none``
  - Checks panel balance, duplicate (unit, time) keys, and missingness
  - Counts clusters and flags ``treated_clusters < 50`` for automatic Wild Cluster
    Bootstrap / Randomization Inference recommendation (AER / 《经济研究》 standard)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Iterable, Sequence

import numpy as np
import pandas as pd

__all__ = [
    "PanelProfile",
    "profile_panel",
]

_UNIT_CANDIDATES: tuple[str, ...] = (
    "firm_id",
    "stkcd",
    "ts_code",
    "ticker",
    "gvkey",
    "permno",
    "entity",
    "unit",
    "unit_id",
    "county",
    "county_id",
    "city",
    "city_id",
    "province",
    "id",
    "code",
    "证券代码",
    "企业代码",
)

_TIME_CANDIDATES: tuple[str, ...] = (
    "year",
    "yr",
    "time",
    "period",
    "quarter",
    "month",
    "date",
    "t",
    "年份",
    "年度",
)

_TREAT_CANDIDATES: tuple[str, ...] = (
    "did",
    "treated",
    "treat",
    "treatment",
    "post_treat",
    "esg_high",
    "policy",
    "d",
)

_COHORT_CANDIDATES: tuple[str, ...] = (
    "first_treat",
    "cohort",
    "treat_year",
    "event_year",
    "g",
    "gvar",
    "adoption_year",
    "policy_year",
)

_Y_CANDIDATES: tuple[str, ...] = (
    "y",
    "roa",
    "roe",
    "outcome",
    "green_patents",
    "ln_patents",
    "patents",
    "tfp",
    "spread",
    "loan",
)

_CLUSTER_CANDIDATES: tuple[str, ...] = (
    "cluster",
    "sector",
    "industry",
    "ind",
    "province",
    "city",
    "county",
)


@dataclass
class PanelProfile:
    """Structured deterministic profile of a panel dataset."""

    n_obs: int = 0
    n_cols: int = 0
    unit_col: str | None = None
    time_col: str | None = None
    treat_col: str | None = None
    cohort_col: str | None = None
    y_col: str | None = None
    cluster_col: str | None = None
    n_units: int = 0
    n_periods: int = 0
    time_min: Any = None
    time_max: Any = None
    is_balanced: bool = False
    balance_ratio: float = 0.0
    duplicate_unit_time: int = 0
    missing_rate: float = 0.0
    adoption_type: str = "none"  # staggered | common | none
    cohorts: list[Any] = field(default_factory=list)
    n_cohorts: int = 0
    treated_units: int = 0
    never_treated_units: int = 0
    n_clusters: int = 0
    treated_clusters: int = 0
    recommend_wild_bootstrap: bool = False
    wild_bootstrap_reason: str = ""
    recommended_estimators: list[str] = field(default_factory=list)
    control_candidates: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_markdown(self) -> str:
        lines = [
            "## Panel Profile",
            "",
            f"- **Observations**: {self.n_obs:,} ({self.n_units:,} units × {self.n_periods} periods, "
            f"{self.time_min}–{self.time_max})",
            f"- **Balance**: {'Balanced' if self.is_balanced else 'Unbalanced'} "
            f"(ratio={self.balance_ratio:.1%}, duplicate keys={self.duplicate_unit_time})",
            f"- **Detected Columns**: unit=`{self.unit_col}`, time=`{self.time_col}`, "
            f"treat=`{self.treat_col}`, cohort=`{self.cohort_col}`, y=`{self.y_col}`, "
            f"cluster=`{self.cluster_col}`",
            f"- **Adoption Design**: `{self.adoption_type}` "
            f"(cohorts={self.cohorts or 'none'}, treated_units={self.treated_units}, "
            f"never_treated={self.never_treated_units})",
            f"- **Clusters**: total={self.n_clusters}, treated={self.treated_clusters} "
            f"→ Wild Cluster Bootstrap: **{'RECOMMENDED' if self.recommend_wild_bootstrap else 'Optional'}**",
            f"- **Recommended Estimators**: {', '.join(self.recommended_estimators) or 'N/A'}",
        ]
        if self.wild_bootstrap_reason:
            lines.append(f"- **Inference Note**: {self.wild_bootstrap_reason}")
        if self.warnings:
            lines.append("- **Warnings**: " + "; ".join(self.warnings))
        return "\n".join(lines)


def _match_column(
    columns: Sequence[str],
    candidates: Iterable[str],
    exclude: set[str] | None = None,
) -> str | None:
    excl = exclude or set()
    lower_map = {str(c).lower(): str(c) for c in columns if str(c) not in excl}
    for cand in candidates:
        hit = lower_map.get(cand.lower())
        if hit is not None:
            return hit
    # Substring fallback for common prefixes/suffixes
    for cand in candidates:
        cl = cand.lower()
        if len(cl) < 4:
            continue
        for col_l, orig in lower_map.items():
            if cl in col_l:
                return orig
    return None


def _is_binary_series(s: pd.Series) -> bool:
    vals = pd.Series(s).dropna().unique()
    if len(vals) == 0 or len(vals) > 2:
        return False
    try:
        num = {float(v) for v in vals}
        return num.issubset({0.0, 1.0})
    except (TypeError, ValueError):
        return False


def _to_python_scalar(v: Any) -> Any:
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating,)):
        fv = float(v)
        return int(fv) if fv.is_integer() else fv
    if pd.isna(v):
        return None
    return v


def profile_panel(
    df: pd.DataFrame,
    *,
    unit_col: str | None = None,
    time_col: str | None = None,
    treat_col: str | None = None,
    cohort_col: str | None = None,
    y_col: str | None = None,
    cluster_col: str | None = None,
) -> PanelProfile:
    """Deterministically profile a panel DataFrame for DID / causal inference."""
    if df is None or not isinstance(df, pd.DataFrame) or df.empty:
        return PanelProfile(
            warnings=["Empty DataFrame provided"],
            recommended_estimators=[],
        )

    cols = [str(c) for c in df.columns]
    n_obs, n_cols = df.shape
    missing_rate = float(df.isna().mean().mean()) if n_obs and n_cols else 0.0
    used: set[str] = set()

    # 1. Detect unit & time columns
    u_col = unit_col if unit_col in df.columns else _match_column(cols, _UNIT_CANDIDATES)
    if u_col is None:
        # Fallback: first non-numeric or low-to-medium cardinality column
        for c in cols:
            if not pd.api.types.is_numeric_dtype(df[c]) and not str(c).startswith("_"):
                u_col = c
                break
    if u_col:
        used.add(u_col)

    t_col = time_col if time_col in df.columns else _match_column(cols, _TIME_CANDIDATES, exclude=used)
    if t_col is None:
        # Fallback: integer column with year-like range (1900..2100)
        for c in cols:
            if c in used or str(c).startswith("_"):
                continue
            if pd.api.types.is_numeric_dtype(df[c]):
                s = df[c].dropna()
                if not s.empty and s.min() >= 1900 and s.max() <= 2100 and (s % 1 == 0).all():
                    t_col = c
                    break
    if t_col:
        used.add(t_col)

    # 2. Detect cohort & treatment columns
    g_col = cohort_col if cohort_col in df.columns else _match_column(cols, _COHORT_CANDIDATES, exclude=used)
    if g_col:
        used.add(g_col)

    tr_col = treat_col if treat_col in df.columns else _match_column(cols, _TREAT_CANDIDATES, exclude=used)
    if tr_col is None:
        for c in cols:
            if c in used or str(c).startswith("_") or c.lower() == "post":
                continue
            if _is_binary_series(df[c]):
                tr_col = c
                break
    if tr_col:
        used.add(tr_col)

    # 3. Detect outcome column
    y_c = y_col if y_col in df.columns else _match_column(cols, _Y_CANDIDATES, exclude=used)
    if y_c is None:
        for c in cols:
            if c in used or str(c).startswith("_") or c.lower() in {"post", "treat", "did"}:
                continue
            if pd.api.types.is_numeric_dtype(df[c]) and not _is_binary_series(df[c]):
                y_c = c
                break
    if y_c:
        used.add(y_c)

    # 4. Detect cluster column (default to explicit > unit_col if no higher cluster specified)
    cl_col = cluster_col if cluster_col in df.columns else None
    if cl_col is None:
        # Prefer unit-level clustering by default (standard firm/county panel convention),
        # unless unit_col is missing, in which case probe cluster candidates.
        cl_col = u_col or _match_column(cols, _CLUSTER_CANDIDATES, exclude={t_col} if t_col else set())

    # 5. Panel dimensions & balance
    n_units = int(df[u_col].nunique(dropna=True)) if u_col else 0
    n_periods = int(df[t_col].nunique(dropna=True)) if t_col else 0
    time_min = _to_python_scalar(df[t_col].min()) if t_col and not df[t_col].dropna().empty else None
    time_max = _to_python_scalar(df[t_col].max()) if t_col and not df[t_col].dropna().empty else None

    dup_count = 0
    is_balanced = False
    balance_ratio = 0.0
    if u_col and t_col and n_units > 0 and n_periods > 0:
        dup_count = int(df.duplicated(subset=[u_col, t_col]).sum())
        unique_pairs = int(df.drop_duplicates(subset=[u_col, t_col]).shape[0])
        expected = n_units * n_periods
        balance_ratio = round(unique_pairs / expected, 4) if expected > 0 else 0.0
        is_balanced = dup_count == 0 and unique_pairs == expected

    # 6. Adoption / cohort structure
    cohorts: list[Any] = []
    treated_units = 0
    never_treated_units = 0
    unit_treated_map: pd.Series | None = None

    if g_col and u_col:
        unit_g = df.groupby(u_col, dropna=True)[g_col].first()
        # Positive finite cohort values represent treated cohorts; 0 / NaN / inf = never treated
        num_g = pd.to_numeric(unit_g, errors="coerce")
        pos = num_g[(num_g > 0) & np.isfinite(num_g)]
        cohorts = sorted({_to_python_scalar(v) for v in pos.tolist()})
        treated_units = int(len(pos))
        never_treated_units = int(n_units - treated_units)
        unit_treated_map = (num_g > 0) & np.isfinite(num_g)
    elif tr_col and u_col and t_col:
        tr_num = pd.to_numeric(df[tr_col], errors="coerce").fillna(0)
        # If there is a separate 'post' column and tr_col is time-invariant group, combine them
        if "post" in df.columns and tr_col != "did":
            unit_var_tr = df.assign(_tr=tr_num).groupby(u_col)["_tr"].nunique()
            if (unit_var_tr <= 1).all():
                post_num = pd.to_numeric(df["post"], errors="coerce").fillna(0)
                tr_num = (tr_num > 0).astype(int) * (post_num > 0).astype(int)
        treated_rows = df.loc[tr_num > 0, [u_col, t_col]]
        if not treated_rows.empty:
            first_t = treated_rows.groupby(u_col)[t_col].min()
            cohorts = sorted({_to_python_scalar(v) for v in first_t.dropna().tolist()})
            treated_units = int(first_t.shape[0])
            never_treated_units = max(0, n_units - treated_units)
            treated_set = set(first_t.index)
            unit_treated_map = pd.Series(
                {u: (u in treated_set) for u in df[u_col].dropna().unique()}
            )
        else:
            never_treated_units = n_units
    elif tr_col and u_col:
        tr_num = pd.to_numeric(df[tr_col], errors="coerce").fillna(0)
        unit_max = df.assign(_tr=tr_num).groupby(u_col)["_tr"].max()
        treated_units = int((unit_max > 0).sum())
        never_treated_units = max(0, n_units - treated_units)
        unit_treated_map = unit_max > 0

    n_cohorts = len(cohorts)
    if n_cohorts > 1:
        adoption_type = "staggered"
    elif n_cohorts == 1 or treated_units > 0:
        adoption_type = "common"
    else:
        adoption_type = "none"

    # 7. Cluster counts & wild bootstrap recommendation (<50 treated clusters)
    n_clusters = int(df[cl_col].nunique(dropna=True)) if cl_col else 0
    treated_clusters = 0
    if cl_col:
        if cl_col == u_col and unit_treated_map is not None:
            treated_clusters = int(unit_treated_map.sum())
        elif g_col:
            num_g = pd.to_numeric(df[g_col], errors="coerce").fillna(0)
            treated_clusters = int(df.loc[num_g > 0, cl_col].nunique(dropna=True))
        elif tr_col:
            tr_num = pd.to_numeric(df[tr_col], errors="coerce").fillna(0)
            treated_clusters = int(df.loc[tr_num > 0, cl_col].nunique(dropna=True))

    recommend_wb = False
    wb_reason = ""
    if treated_clusters > 0 and treated_clusters < 50:
        recommend_wb = True
        wb_reason = (
            f"Only {treated_clusters} treated clusters (<50 threshold); "
            "cluster-robust SE may over-reject — use Wild Cluster Bootstrap or Randomization Inference."
        )
    elif n_clusters > 0 and n_clusters < 50:
        recommend_wb = True
        wb_reason = (
            f"Only {n_clusters} total clusters (<50 threshold); "
            "use Wild Cluster Bootstrap or Randomization Inference."
        )
    elif treated_clusters >= 50:
        wb_reason = f"{treated_clusters} treated clusters (>=50); standard cluster-robust SE is asymptotic-safe."

    # 8. Recommended estimators
    if adoption_type == "staggered":
        rec_est = [
            "twfe",
            "sun_abraham",
            "callaway_santanna",
            "bjs_imputation",
            "stacked_did",
            "honest_did",
        ]
    elif adoption_type == "common":
        rec_est = ["did_2x2", "event_study", "honest_did"]
    else:
        rec_est = ["ols_fe"]
    if recommend_wb:
        rec_est.append("wild_cluster_bootstrap")

    # 9. Control candidates (numeric columns not already assigned)
    reserved = {u_col, t_col, tr_col, g_col, y_c, "post", "did", "treat", "treated"}
    controls = [
        c
        for c in cols
        if c not in reserved
        and not str(c).startswith("_")
        and pd.api.types.is_numeric_dtype(df[c])
    ]

    # 10. Hygiene warnings
    warnings: list[str] = []
    if dup_count > 0:
        warnings.append(f"{dup_count} duplicate ({u_col}, {t_col}) rows detected")
    if not is_balanced and n_units > 0 and n_periods > 0:
        warnings.append(f"Unbalanced panel (coverage={balance_ratio:.1%})")
    if missing_rate > 0.05:
        warnings.append(f"Overall missing rate is {missing_rate:.1%}")
    if recommend_wb:
        warnings.append(f"Few clusters ({treated_clusters or n_clusters} < 50): enable wild bootstrap")
    if adoption_type == "staggered" and never_treated_units == 0:
        warnings.append("No never-treated units detected; use not-yet-treated comparison group")

    return PanelProfile(
        n_obs=n_obs,
        n_cols=n_cols,
        unit_col=u_col,
        time_col=t_col,
        treat_col=tr_col,
        cohort_col=g_col,
        y_col=y_c,
        cluster_col=cl_col,
        n_units=n_units,
        n_periods=n_periods,
        time_min=time_min,
        time_max=time_max,
        is_balanced=is_balanced,
        balance_ratio=balance_ratio,
        duplicate_unit_time=dup_count,
        missing_rate=round(missing_rate, 4),
        adoption_type=adoption_type,
        cohorts=cohorts,
        n_cohorts=n_cohorts,
        treated_units=treated_units,
        never_treated_units=never_treated_units,
        n_clusters=n_clusters,
        treated_clusters=treated_clusters,
        recommend_wild_bootstrap=recommend_wb,
        wild_bootstrap_reason=wb_reason,
        recommended_estimators=rec_est,
        control_candidates=controls,
        warnings=warnings,
    )
