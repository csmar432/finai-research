"""Paper-to-data traceability index builder for Studio's Paper Traceability tab.

Extracts every traceable reference in a manuscript:
- ``\\empval{...}`` and ``{{emp:...}}`` numeric macros (linked to ``NumericLedger``)
- ``\\ref{tab:...}`` table references (linked to ``empirical_package["slots"]``)
- ``\\ref{fig:...}`` figure references (linked to ``figure_manifest`` / ``package["figures"]``)
- Detected inline coefficients, standard errors, and p-values (with match/drift/unbound status)
- Causal overclaims when ``main_p > 0.10`` or the empirical write-gate fails

Emits a structured JSON-serializable dict and ``trace_index.json`` artifact.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

from scripts.core.empirical_package import write_gate
from scripts.core.numeric_provenance import (
    NumericLedger,
    _ANY_MACRO_RE,
    _INLINE_FLOAT_RE,
    _IGNORED_FLOAT_BEFORE_RE,
    _STANDARD_THRESHOLDS,
    _float_matches_entry,
    _safe_float,
    _split_sections,
    bind_and_audit_manuscript,
)

__all__ = [
    "build_trace_index",
    "write_trace_index",
]

# ─── Regex patterns ──────────────────────────────────────────────────────────

_TAB_REF_RE = re.compile(r"\\ref\{(tab:[^}]+|tbl:[^}]+)\}")
_FIG_REF_RE = re.compile(r"\\ref\{(fig:[^}]+)\}")

# Inline coefficient / p-value / SE detections for traceability
_INLINE_ESTIMATE_RE = re.compile(
    r"(?P<kind>p\s*[-=]?\s*value|p\s*=|p值\s*[为:=]|"
    r"SE\s*=|standard\s+error\s*(?:of|is|=)?|标准误\s*[为:=]|"
    r"coef(?:ficient)?\s*(?:of|is|=)?|ATT\s*(?:of|is|=)?|β\s*=|\\beta\s*=|"
    r"系数\s*[为:=]?|处理效应\s*[为:=]?)\s*"
    r"(?P<value>[+-]?\d+\.\d+)(?P<suffix>\s*%|\s*SD\b)?",
    re.I,
)

# Causal claim phrases that become overclaims when main_p > 0.10 or write-gate fails
_CAUSAL_CLAIM_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("zh_research_finding", re.compile(r"研究发现|实证结果表明|本文发现")),
    (
        "zh_significant_causal",
        re.compile(r"显著(?:促进|提升|提高|降低|减少|增加|推动|改善|抑制|扩大|缩小)"),
    ),
    ("zh_causal_effect", re.compile(r"具有显著的?因果效应|产生了?显著影响|产生正向因果")),
    (
        "en_significant_effect",
        re.compile(
            r"\bsignificantly\s+(?:increases?|reduces?|improves?|promotes?|raises?|lowers?|boosts?|decreases?|affects?)\b",
            re.I,
        ),
    ),
    (
        "en_causal_claim",
        re.compile(
            r"\b(?:causal\s+effect|causally\s+(?:increases?|reduces?|improves?)|"
            r"leads?\s+to\s+a\s+significant|demonstrates?\s+a\s+significant|"
            r"we\s+find\s+that\s+[^.]{0,80}\bsignificantly\b|"
            r"confirms?\s+(?:hypothesis\s*)?H\s*1)\b",
            re.I,
        ),
    ),
)

_SLOT_LABEL_HINTS: dict[str, tuple[str, ...]] = {
    "desc": ("desc", "summary", "stat"),
    "facts_before_reg": ("fact", "stylized", "pre_reg"),
    "baseline_stepwise": ("did", "main", "baseline", "stepwise"),
    "tighter_compare": ("tighter", "within"),
    "robust_matrix": ("robust", "placebo", "sensitivity"),
    "mechanism": ("mech", "channel"),
    "sample_flow": ("sample", "flow"),
    "parallel_trends": ("parallel", "event"),
    "hetero": ("hetero", "subgroup"),
    "psm": ("psm", "match"),
}


# ─── Helpers ─────────────────────────────────────────────────────────────────


def _resolve_table_slot(ref_label: str, slots: Mapping[str, Any]) -> tuple[str | None, Any]:
    """Match a LaTeX ``tab:...`` label to a slot in ``empirical_package['slots']``."""
    low = ref_label.lower()
    if low in slots:
        return low, slots[low]
    slug = low.split(":", 1)[-1]
    if slug in slots:
        return slug, slots[slug]
    for slot_name, hints in _SLOT_LABEL_HINTS.items():
        if slot_name in slots and any(h in slug for h in hints):
            return slot_name, slots[slot_name]
    return None, None


def _normalize_figures(
    figure_manifest: Sequence[Mapping[str, Any]] | Mapping[str, Any] | None,
    package: Mapping[str, Any],
) -> list[dict[str, Any]]:
    raw_list: list[Any] = []
    if isinstance(figure_manifest, Mapping):
        if isinstance(figure_manifest.get("figures"), list):
            raw_list.extend(figure_manifest["figures"])
        else:
            for k, v in figure_manifest.items():
                if isinstance(v, Mapping):
                    item = dict(v)
                    item.setdefault("id", k)
                    raw_list.append(item)
    elif isinstance(figure_manifest, Sequence) and not isinstance(figure_manifest, (str, bytes)):
        raw_list.extend(figure_manifest)

    if not raw_list and isinstance(package.get("figures"), list):
        raw_list.extend(package["figures"])

    out: list[dict[str, Any]] = []
    for item in raw_list:
        if isinstance(item, Mapping):
            out.append(dict(item))
        elif isinstance(item, str):
            out.append({"path": item, "id": Path(item).stem})
    return out


def _resolve_figure(ref_label: str, figures: list[dict[str, Any]]) -> dict[str, Any] | None:
    slug = ref_label.split(":", 1)[-1].lower()
    for fig in figures:
        candidates = [
            str(fig.get("label", "")),
            str(fig.get("id", "")),
            str(fig.get("name", "")),
            Path(str(fig.get("path", ""))).stem if fig.get("path") else "",
        ]
        for cand in candidates:
            c_low = cand.lower()
            if not c_low:
                continue
            if c_low == ref_label.lower() or c_low == slug or slug in c_low or c_low in slug:
                return fig
    return None


def _classify_inline_number(
    raw_num: str,
    suffix: str,
    ledger: NumericLedger,
) -> tuple[str, str | None, str | None]:
    """Return (status, matched_key, ledger_formatted)."""
    val = _safe_float(raw_num)
    if val is None:
        return "unbound", None, None
    for entry in ledger.numeric_entries():
        if _float_matches_entry(val, raw_num, suffix, entry):
            return "matched", entry.key, entry.formatted
    return "unbound", None, None


# ─── Public API ──────────────────────────────────────────────────────────────


def build_trace_index(
    manuscript_text: str,
    package: Mapping[str, Any] | None,
    figure_manifest: Sequence[Mapping[str, Any]] | Mapping[str, Any] | None = None,
    replication_manifest: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build a structured paper-to-data traceability index for Studio.

    Args:
        manuscript_text: Full manuscript (LaTeX or Markdown).
        package: Parsed ``empirical_package.json`` dict (or empty dict).
        figure_manifest: Optional list/dict of figure metadata from visualization pipeline.
        replication_manifest: Optional replication manifest dict (data/code SHA-256, scripts).

    Returns:
        JSON-serializable ``trace_index`` dict.
    """
    text = manuscript_text or ""
    pkg: Mapping[str, Any] = package if isinstance(package, Mapping) else {}

    panel_sha = None
    if isinstance(replication_manifest, Mapping):
        panel_sha = (
            replication_manifest.get("panel_sha256")
            or replication_manifest.get("data_sha256")
        )
    ledger = NumericLedger.from_empirical_package(pkg, panel_sha256=panel_sha)
    audit = bind_and_audit_manuscript(text, ledger, strict=False)

    # Evaluate write-gate & main_p for causal overclaim detection
    main_p = _safe_float(pkg.get("main_p"))
    null_effect = bool(pkg.get("null_effect", False))
    wg_findings = write_gate(pkg) if pkg else []
    wg_errors = [
        {"code": f.code, "message": f.message}
        for f in wg_findings
        if f.severity == "error"
    ]
    write_gate_passed = (not wg_errors) if pkg else True

    main_p_insignificant = main_p is not None and main_p > 0.10 and not null_effect
    causal_blocked = main_p_insignificant or (bool(pkg) and not write_gate_passed)

    slots = pkg.get("slots") if isinstance(pkg.get("slots"), Mapping) else {}
    figures = _normalize_figures(figure_manifest, pkg)

    macros: list[dict[str, Any]] = []
    table_refs: list[dict[str, Any]] = []
    figure_refs: list[dict[str, Any]] = []
    inline_numbers: list[dict[str, Any]] = []
    causal_overclaims: list[dict[str, Any]] = []

    drift_by_line_val: dict[tuple[int, str], dict[str, Any]] = {
        (f.line, f.observed): {"key": f.key, "expected": f.expected, "message": f.message}
        for f in audit.findings
        if f.code == "numeric_drift"
    }

    for sec_title, start_line, sec_text in _split_sections(text):
        section = sec_title or "Document"
        for offset, line in enumerate(sec_text.splitlines()):
            line_no = start_line + offset

            # 1. Macros: \empval{...} and {{emp:...}}
            for m in _ANY_MACRO_RE.finditer(line):
                key = m.group(1) or m.group(2)
                syntax = "latex" if m.group(1) else "mustache"
                entry = ledger.get(key)
                macros.append(
                    {
                        "key": key,
                        "syntax": syntax,
                        "raw": m.group(0),
                        "bound": entry is not None,
                        "value": entry.value if entry is not None else None,
                        "formatted": entry.formatted if entry is not None else None,
                        "source": entry.source if entry is not None else "",
                        "table_ref": entry.table_ref if entry is not None else "",
                        "section": section,
                        "line": line_no,
                    }
                )

            # 2. Table references: \ref{tab:...}
            for tm in _TAB_REF_RE.finditer(line):
                label = tm.group(1)
                slot_name, slot_val = _resolve_table_slot(label, slots)
                table_refs.append(
                    {
                        "label": label,
                        "section": section,
                        "line": line_no,
                        "resolved_slot": slot_name,
                        "slot_value": slot_val,
                        "resolved": slot_name is not None and bool(slot_val),
                    }
                )

            # 3. Figure references: \ref{fig:...}
            for fm in _FIG_REF_RE.finditer(line):
                label = fm.group(1)
                matched_fig = _resolve_figure(label, figures)
                figure_refs.append(
                    {
                        "label": label,
                        "section": section,
                        "line": line_no,
                        "resolved": matched_fig is not None,
                        "figure": matched_fig,
                    }
                )

            # 4. Detected inline coefficients / p-values / SEs
            masked = _ANY_MACRO_RE.sub(lambda mm: " " * len(mm.group(0)), line)
            seen_spans: list[tuple[int, int]] = []
            for em in _INLINE_ESTIMATE_RE.finditer(masked):
                raw_val = em.group("value")
                suffix = em.group("suffix") or ""
                kind = em.group("kind").strip()
                span = em.span("value")
                seen_spans.append(span)

                drift_info = drift_by_line_val.get((line_no, raw_val))
                if drift_info is not None:
                    status = "drifted"
                    matched_key = drift_info["key"]
                    expected = drift_info["expected"]
                else:
                    status, matched_key, expected = _classify_inline_number(raw_val, suffix, ledger)

                inline_numbers.append(
                    {
                        "kind": kind,
                        "raw": f"{raw_val}{suffix.strip()}",
                        "value": _safe_float(raw_val),
                        "status": status,
                        "matched_key": matched_key,
                        "expected": expected,
                        "section": section,
                        "line": line_no,
                        "snippet": line.strip()[:160],
                    }
                )

            # Also record any drifted/unbound empirical floats outside explicit kind labels
            for im in _INLINE_FLOAT_RE.finditer(masked):
                span = im.span(1)
                if any(not (span[1] <= s[0] or span[0] >= s[1]) for s in seen_spans):
                    continue
                raw_val = im.group(1)
                suffix = im.group(2) or ""
                fval = _safe_float(raw_val)
                if fval is None or abs(fval) in _STANDARD_THRESHOLDS:
                    continue
                prefix = masked[max(0, span[0] - 24) : span[0]]
                if _IGNORED_FLOAT_BEFORE_RE.search(prefix):
                    continue
                drift_info = drift_by_line_val.get((line_no, raw_val))
                if drift_info is not None:
                    inline_numbers.append(
                        {
                            "kind": "float",
                            "raw": f"{raw_val}{suffix.strip()}",
                            "value": fval,
                            "status": "drifted",
                            "matched_key": drift_info["key"],
                            "expected": drift_info["expected"],
                            "section": section,
                            "line": line_no,
                            "snippet": line.strip()[:160],
                        }
                    )

            # 5. Causal overclaims when main_p > 0.10 or write-gate failed
            if causal_blocked:
                reasons: list[str] = []
                if main_p_insignificant:
                    reasons.append(f"main_p={main_p:.4f} > 0.10")
                if pkg and not write_gate_passed:
                    codes = ", ".join(e["code"] for e in wg_errors[:5])
                    reasons.append(f"write_gate_failed({codes})")
                reason_str = "; ".join(reasons)

                for pattern_id, pat in _CAUSAL_CLAIM_PATTERNS:
                    for cm in pat.finditer(line):
                        causal_overclaims.append(
                            {
                                "pattern": pattern_id,
                                "phrase": cm.group(0),
                                "section": section,
                                "line": line_no,
                                "reason": reason_str,
                                "snippet": line.strip()[:180],
                            }
                        )

    total_macros = len(macros)
    bound_macros_count = sum(1 for m in macros if m["bound"])
    unbound_macros_count = total_macros - bound_macros_count

    # Simple 0..1 traceability score for Studio UI badge
    total_tracked = total_macros + len(table_refs) + len(figure_refs)
    total_resolved = (
        bound_macros_count
        + sum(1 for t in table_refs if t["resolved"])
        + sum(1 for f in figure_refs if f["resolved"])
    )
    base_score = (total_resolved / total_tracked) if total_tracked > 0 else 1.0
    penalty = min(
        1.0,
        0.25 * audit.drift_count
        + 0.20 * unbound_macros_count
        + 0.25 * len(causal_overclaims),
    )
    traceability_score = round(max(0.0, base_score - penalty), 3)

    return {
        "schema_version": "1.0",
        "summary": {
            "total_macros": total_macros,
            "bound_macros": bound_macros_count,
            "unbound_macros": unbound_macros_count,
            "table_refs": len(table_refs),
            "table_refs_resolved": sum(1 for t in table_refs if t["resolved"]),
            "figure_refs": len(figure_refs),
            "figure_refs_resolved": sum(1 for f in figure_refs if f["resolved"]),
            "inline_numbers": len(inline_numbers),
            "numeric_drifts": audit.drift_count,
            "unbound_floats": audit.unbound_float_count,
            "causal_overclaims": len(causal_overclaims),
            "write_gate_passed": write_gate_passed,
            "main_p": main_p,
            "audit_passed": audit.passed and len(causal_overclaims) == 0,
            "traceability_score": traceability_score,
        },
        "ledger": ledger.to_dict(),
        "macros": macros,
        "table_refs": table_refs,
        "figure_refs": figure_refs,
        "inline_numbers": inline_numbers,
        "causal_overclaims": causal_overclaims,
        "audit_findings": [f.to_dict() for f in audit.findings],
        "write_gate": {
            "passed": write_gate_passed,
            "errors": wg_errors,
        },
        "replication": dict(replication_manifest) if isinstance(replication_manifest, Mapping) else {},
    }


def write_trace_index(trace_index: Mapping[str, Any], output_path: str | Path) -> Path:
    """Write ``trace_index.json`` to disk (accepts directory or file path)."""
    target = Path(output_path)
    if target.suffix.lower() != ".json":
        target = target / "trace_index.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(trace_index, ensure_ascii=False, indent=2, default=str),
        encoding="utf-8",
    )
    return target
