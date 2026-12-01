"""Bilingual quasi-experimental policy registry & confounder/DOI grounder.

Grounds declared DID/event-study policy adoption years against canonical
Chinese and US quasi-experimental policy schedules, detects temporal and
spatial confounder-policy overlaps, auto-generates ``exclusive`` robustness
specifications, and emits DOI-cited LaTeX ``measure_dict`` codebook rows.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Sequence

__all__ = [
    "DEFAULT_REGISTRY_PATH",
    "PolicyRecord",
    "VariableRecord",
    "PolicyValidationResult",
    "ConfounderOverlap",
    "ExclusiveRobustnessSpec",
    "PolicyGrounder",
]

DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parent.parent
    / "data"
    / "policy_registry"
    / "canonical_policies.json"
)


@dataclass(frozen=True)
class PolicyRecord:
    id: str
    name_en: str
    name_zh: str
    aliases: tuple[str, ...]
    country: str
    spatial_unit: str
    adoption_years: tuple[int, ...]
    accepted_effective_years: tuple[int, ...]
    staggered: bool
    active_window: tuple[int, int]
    domains: tuple[str, ...]
    issuing_authority: str
    known_confounders: tuple[str, ...]
    reference_citation: str
    doi: str
    notes: str = ""
    staggered_year_range: tuple[int, int] | None = None

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> PolicyRecord:
        srange = raw.get("staggered_year_range")
        staggered_range = (
            (int(srange[0]), int(srange[1]))
            if isinstance(srange, (list, tuple)) and len(srange) == 2
            else None
        )
        aw = raw.get("active_window") or [1900, 2100]
        return cls(
            id=str(raw["id"]),
            name_en=str(raw["name_en"]),
            name_zh=str(raw["name_zh"]),
            aliases=tuple(str(a) for a in raw.get("aliases", [])),
            country=str(raw["country"]),
            spatial_unit=str(raw["spatial_unit"]),
            adoption_years=tuple(int(y) for y in raw.get("adoption_years", [])),
            accepted_effective_years=tuple(
                int(y) for y in raw.get("accepted_effective_years", [])
            ),
            staggered=bool(raw.get("staggered", False)),
            active_window=(int(aw[0]), int(aw[1])),
            domains=tuple(str(d) for d in raw.get("domains", [])),
            issuing_authority=str(raw.get("issuing_authority", "")),
            known_confounders=tuple(str(c) for c in raw.get("known_confounders", [])),
            reference_citation=str(raw.get("reference_citation", "")),
            doi=str(raw.get("doi", "")),
            notes=str(raw.get("notes", "")),
            staggered_year_range=staggered_range,
        )


@dataclass(frozen=True)
class VariableRecord:
    id: str
    symbol: str
    name_en: str
    name_zh: str
    aliases: tuple[str, ...]
    formula_latex: str
    definition_en: str
    definition_zh: str
    data_source: str
    reference: str
    doi: str

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> VariableRecord:
        return cls(
            id=str(raw["id"]),
            symbol=str(raw["symbol"]),
            name_en=str(raw["name_en"]),
            name_zh=str(raw["name_zh"]),
            aliases=tuple(str(a) for a in raw.get("aliases", [])),
            formula_latex=str(raw["formula_latex"]),
            definition_en=str(raw["definition_en"]),
            definition_zh=str(raw["definition_zh"]),
            data_source=str(raw["data_source"]),
            reference=str(raw["reference"]),
            doi=str(raw["doi"]),
        )


@dataclass(frozen=True)
class PolicyValidationResult:
    valid: bool
    policy_id: str
    declared_years: tuple[int, ...]
    canonical_years: tuple[int, ...]
    invalid_years: tuple[int, ...] = ()
    missing_canonical_years: tuple[int, ...] = ()
    reason: str = ""
    doi: str = ""


@dataclass(frozen=True)
class ConfounderOverlap:
    confounder_id: str
    confounder_name_en: str
    confounder_name_zh: str
    overlap_years: tuple[int, int]
    spatial_overlap: bool
    domain_overlap: tuple[str, ...]
    severity: str  # high | medium
    doi: str
    notes: str = ""


@dataclass(frozen=True)
class ExclusiveRobustnessSpec:
    spec_id: str
    confounder_id: str
    strategy: str  # drop_treated_units | add_policy_control | shorten_window
    description_en: str
    description_zh: str
    control_variable: str
    exclude_condition: str
    overlap_years: tuple[int, int]
    doi: str


def _escape_latex_text(text: str) -> str:
    """Escape bare underscores/percent/hash in non-math LaTeX table text."""
    # Avoid double-escaping already escaped sequences like \& or \_
    out = text.replace("%", r"\%").replace("#", r"\#")
    # Escape bare underscores
    result: list[str] = []
    for i, ch in enumerate(out):
        if ch == "_" and (i == 0 or out[i - 1] != "\\"):
            result.append(r"\_")
        else:
            result.append(ch)
    return "".join(result)


def _spatial_units_overlap(unit_a: str, unit_b: str) -> bool:
    """Return True when two spatial units can confound each other in firm/regional panels."""
    if unit_a == unit_b:
        return True
    cn_nested = {"city", "province", "firm_sector"}
    if unit_a in cn_nested and unit_b in cn_nested:
        return True
    us_nested = {"firm_us", "state_us"}
    return unit_a in us_nested and unit_b in us_nested


class PolicyGrounder:
    """Validates policy adoption years, detects confounders, and emits DOI codebooks."""

    def __init__(self, registry_path: Path | str | None = None) -> None:
        self.registry_path = Path(registry_path) if registry_path else DEFAULT_REGISTRY_PATH
        raw = json.loads(self.registry_path.read_text(encoding="utf-8"))
        self.policies: dict[str, PolicyRecord] = {}
        self._policy_index: dict[str, str] = {}
        for item in raw.get("policies", []):
            rec = PolicyRecord.from_dict(item)
            self.policies[rec.id] = rec
            for key in (rec.id, rec.name_en, rec.name_zh, *rec.aliases):
                self._policy_index[key.strip().lower()] = rec.id

        self.variables: dict[str, VariableRecord] = {}
        self._var_index: dict[str, str] = {}
        for item in raw.get("variables", []):
            vrec = VariableRecord.from_dict(item)
            self.variables[vrec.id] = vrec
            for key in (vrec.id, vrec.symbol, vrec.name_en, vrec.name_zh, *vrec.aliases):
                self._var_index[key.strip().lower()] = vrec.id

    def lookup_policy(self, query: str) -> PolicyRecord | None:
        """Resolve a policy by canonical ID, English/Chinese name, or alias."""
        q = (query or "").strip().lower()
        if not q:
            return None
        pid = self._policy_index.get(q)
        if pid:
            return self.policies[pid]
        # Substring fallback for longer phrases (e.g. "China Low-Carbon City Pilots 2010")
        for alias, target_id in self._policy_index.items():
            if len(alias) >= 3 and alias in q:
                return self.policies[target_id]
        return None

    def lookup_variable(self, query: str) -> VariableRecord | None:
        """Resolve a canonical variable formula by ID, symbol, name, or alias."""
        q = (query or "").strip().lower()
        if not q:
            return None
        vid = self._var_index.get(q)
        if vid:
            return self.variables[vid]
        return None

    def validate_adoption_years(
        self,
        policy_query: str,
        declared_years: Sequence[int] | int,
        *,
        strict_official: bool = False,
    ) -> PolicyValidationResult:
        """Validate declared policy adoption year(s) against the canonical registry."""
        years_tuple = (
            (int(declared_years),)
            if isinstance(declared_years, int)
            else tuple(sorted({int(y) for y in declared_years}))
        )
        policy = self.lookup_policy(policy_query)
        if policy is None:
            return PolicyValidationResult(
                valid=False,
                policy_id=policy_query,
                declared_years=years_tuple,
                canonical_years=(),
                invalid_years=years_tuple,
                reason=f"Unknown policy '{policy_query}' not found in canonical registry.",
            )

        if not years_tuple:
            return PolicyValidationResult(
                valid=False,
                policy_id=policy.id,
                declared_years=(),
                canonical_years=policy.adoption_years,
                reason=f"No adoption years provided for policy '{policy.id}'.",
                doi=policy.doi,
            )

        # Continuous staggered policy (e.g. County-to-District Reform 1997-2022)
        if policy.staggered_year_range is not None:
            lo, hi = policy.staggered_year_range
            invalid = tuple(y for y in years_tuple if y < lo or y > hi)
            if invalid:
                return PolicyValidationResult(
                    valid=False,
                    policy_id=policy.id,
                    declared_years=years_tuple,
                    canonical_years=(lo, hi),
                    invalid_years=invalid,
                    reason=(
                        f"Policy '{policy.name_en}' ({policy.id}) staggered rollout spans "
                        f"{lo}-{hi}; invalid declared year(s): {list(invalid)}."
                    ),
                    doi=policy.doi,
                )
            return PolicyValidationResult(
                valid=True,
                policy_id=policy.id,
                declared_years=years_tuple,
                canonical_years=(lo, hi),
                reason=f"Declared years {list(years_tuple)} fall within canonical range {lo}-{hi}.",
                doi=policy.doi,
            )

        allowed = set(
            policy.adoption_years if strict_official else (policy.accepted_effective_years or policy.adoption_years)
        )
        invalid = tuple(y for y in years_tuple if y not in allowed)
        missing = tuple(y for y in policy.adoption_years if y not in years_tuple)

        if invalid:
            return PolicyValidationResult(
                valid=False,
                policy_id=policy.id,
                declared_years=years_tuple,
                canonical_years=policy.adoption_years,
                invalid_years=invalid,
                missing_canonical_years=missing,
                reason=(
                    f"Miscoded adoption year(s) {list(invalid)} for '{policy.name_en}' "
                    f"({policy.id}). Canonical year(s): {list(policy.adoption_years)} "
                    f"(accepted effective: {list(sorted(allowed))}). {policy.notes}"
                ).strip(),
                doi=policy.doi,
            )

        return PolicyValidationResult(
            valid=True,
            policy_id=policy.id,
            declared_years=years_tuple,
            canonical_years=policy.adoption_years,
            invalid_years=(),
            missing_canonical_years=missing,
            reason=(
                f"Validated adoption year(s) {list(years_tuple)} for '{policy.name_en}' "
                f"(canonical={list(policy.adoption_years)})."
            ),
            doi=policy.doi,
        )

    def detect_confounder_overlaps(
        self,
        policy_query: str,
        sample_start: int,
        sample_end: int,
    ) -> list[ConfounderOverlap]:
        """Detect concurrent confounder policies overlapping [sample_start, sample_end]."""
        focal = self.lookup_policy(policy_query)
        if focal is None:
            return []

        s_start, s_end = min(int(sample_start), int(sample_end)), max(int(sample_start), int(sample_end))
        overlaps: list[ConfounderOverlap] = []

        for other in self.policies.values():
            if other.id == focal.id:
                continue
            if other.country != focal.country:
                continue

            o_start = max(s_start, other.active_window[0])
            o_end = min(s_end, other.active_window[1])
            if o_start > o_end:
                continue

            spatial_overlap = _spatial_units_overlap(focal.spatial_unit, other.spatial_unit)
            shared_domains = tuple(sorted(set(focal.domains) & set(other.domains)))
            is_known = other.id in focal.known_confounders or focal.id in other.known_confounders

            if not (is_known or (spatial_overlap and shared_domains)):
                continue

            severity = "high" if (is_known or (focal.spatial_unit == other.spatial_unit and shared_domains)) else "medium"
            overlaps.append(
                ConfounderOverlap(
                    confounder_id=other.id,
                    confounder_name_en=other.name_en,
                    confounder_name_zh=other.name_zh,
                    overlap_years=(o_start, o_end),
                    spatial_overlap=spatial_overlap,
                    domain_overlap=shared_domains,
                    severity=severity,
                    doi=other.doi,
                    notes=other.notes,
                )
            )

        overlaps.sort(key=lambda c: (0 if c.severity == "high" else 1, c.overlap_years[0], c.confounder_id))
        return overlaps

    def generate_exclusive_robustness_specs(
        self,
        policy_query: str,
        sample_start: int,
        sample_end: int,
    ) -> list[ExclusiveRobustnessSpec]:
        """Auto-generate ``exclusive`` robustness specs for detected confounder policies."""
        focal = self.lookup_policy(policy_query)
        if focal is None:
            return []

        overlaps = self.detect_confounder_overlaps(focal.id, sample_start, sample_end)
        specs: list[ExclusiveRobustnessSpec] = []
        for idx, ov in enumerate(overlaps, start=1):
            ctrl_var = f"did_{ov.confounder_id}"
            specs.append(
                ExclusiveRobustnessSpec(
                    spec_id=f"exclusive_{idx}_{ov.confounder_id}",
                    confounder_id=ov.confounder_id,
                    strategy="add_policy_control_and_drop_overlap",
                    description_en=(
                        f"Exclude concurrent policy '{ov.confounder_name_en}' "
                        f"(overlap {ov.overlap_years[0]}-{ov.overlap_years[1]}): "
                        f"add {ctrl_var} dummy and re-estimate dropping co-treated units."
                    ),
                    description_zh=(
                        f"排除同期政策「{ov.confounder_name_zh}」干扰"
                        f"（重叠期 {ov.overlap_years[0]}–{ov.overlap_years[1]}）："
                        f"加入政策虚拟变量 {ctrl_var} 并剔除重叠试点样本重新估计。"
                    ),
                    control_variable=ctrl_var,
                    exclude_condition=f"{ctrl_var} == 0",
                    overlap_years=ov.overlap_years,
                    doi=ov.doi,
                )
            )
        return specs

    def emit_measure_dict_rows(
        self,
        variable_keys: Sequence[str],
        *,
        lang: str = "zh",
    ) -> list[dict[str, str]]:
        """Return structured codebook rows with verified DOI citations."""
        rows: list[dict[str, str]] = []
        for key in variable_keys:
            var = self.lookup_variable(key)
            if var is None:
                continue
            rows.append(
                {
                    "id": var.id,
                    "symbol": var.symbol,
                    "name": var.name_zh if lang == "zh" else var.name_en,
                    "formula_latex": var.formula_latex,
                    "definition": var.definition_zh if lang == "zh" else var.definition_en,
                    "data_source": var.data_source,
                    "reference": var.reference,
                    "doi": var.doi,
                }
            )
        return rows

    def emit_latex_measure_dict(
        self,
        variable_keys: Sequence[str],
        *,
        lang: str = "zh",
        include_table_wrapper: bool = False,
    ) -> str:
        """Emit DOI-cited LaTeX ``measure_dict`` codebook rows."""
        rows = self.emit_measure_dict_rows(variable_keys, lang=lang)
        lines: list[str] = []
        for row in rows:
            sym = _escape_latex_text(row["symbol"])
            name = _escape_latex_text(row["name"])
            defn = f"{row['formula_latex']}; {row['definition']}"
            src = _escape_latex_text(row["data_source"])
            ref = f"{row['reference']} (DOI: \\texttt{{{_escape_latex_text(row['doi'])}}})"
            lines.append(f"{name} ({sym}) & {defn} & {src} & {ref} \\\\")

        body = "\n".join(lines)
        if not include_table_wrapper:
            return body

        header = (
            "变量名称 (符号) & 定义与计算公式 & 数据来源 & 参考文献 (DOI) \\\\"
            if lang == "zh"
            else "Variable (Symbol) & Definition \\& Formula & Data Source & Reference (DOI) \\\\"
        )
        return "\n".join(
            [
                r"\begin{tabular}{p{3.2cm}p{6.2cm}p{2.4cm}p{3.8cm}}",
                r"\toprule",
                header,
                r"\midrule",
                body,
                r"\bottomrule",
                r"\end{tabular}",
            ]
        )
