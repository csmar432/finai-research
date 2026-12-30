"""Deterministic numeric provenance ledger, LaTeX macro compiler, and manuscript auditor.

Single-source-of-truth numeric binding from ``empirical_package.json`` (plus
optional panel SHA-256) into LaTeX ``\\empval{key}`` / Markdown ``{{emp:key}}``
macros, enabling:

1. Deterministic ``NumericLedger`` construction with semantic keys:
   - ``did.main.coef``, ``did.main.se``, ``did.main.pval``, ``did.main.n``, ...
   - ``econ_mag.pct_of_pre_mean``, ``econ_mag.sd_impact``, ``econ_mag.mde_80``, ...
   - ``mech.<ch>.coef``, ``mech.<ch>.se``, ``mech.<ch>.pval``, ``mech.<ch>.n``
   - ``staggered.<est>.att``, ``staggered.<est>.se``, ``staggered.<est>.pval``, ...
2. ``compile_latex_macros(ledger, output_path)`` emitting ``empirical_macros.tex``
   (with ``\\newcommand{\\empval}[1]{...}``) and ``numeric_ledger.json``.
3. ``render_macros_in_text(text, ledger)`` for deterministic 0-LLM re-rendering
   whenever regressions update.
4. ``bind_and_audit_manuscript(text, ledger, strict=False)`` auditing bound
   macros and inline empirical floats in Abstract/Results/Mechanism sections for
   ``numeric_drift``, ``unbound_macro``, and ``unbound_float``.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping

__all__ = [
    "LedgerEntry",
    "NumericLedger",
    "NumericFinding",
    "NumericAuditReport",
    "compile_latex_macros",
    "render_macros_in_text",
    "bind_and_audit_manuscript",
    "compute_file_sha256",
]

# ─── Regex patterns ──────────────────────────────────────────────────────────

_EMPVAL_RE = re.compile(r"\\empval\{([A-Za-z0-9_.:-]+)\}")
_MUSTACHE_EMP_RE = re.compile(r"\{\{\s*emp:([A-Za-z0-9_.:-]+)\s*\}\}")
_ANY_MACRO_RE = re.compile(
    r"\\empval\{([A-Za-z0-9_.:-]+)\}|\{\{\s*emp:([A-Za-z0-9_.:-]+)\s*\}\}"
)

_SECTION_HEADER_RE = re.compile(
    r"^(?:#{1,4}\s+(.+?)\s*$|\\(?:sub)*section\*?\{([^}]+)\}|\\begin\{(abstract)\})",
    re.I,
)

# Sections where empirical numbers are expected to be bound to the ledger.
_EMPIRICAL_SECTION_KEYWORDS: tuple[str, ...] = (
    "abstract",
    "摘要",
    "result",
    "empirical",
    "baseline",
    "finding",
    "experiment",
    "实证",
    "基准",
    "回归",
    "结果",
    "mechanism",
    "channel",
    "机制",
    "渠道",
    "robust",
    "稳健",
    "heterogen",
    "异质",
    "conclusion",
    "结论",
)

# Inline float pattern: optional sign, digits with decimal point, optional % or SD
_INLINE_FLOAT_RE = re.compile(
    r"(?<![A-Za-z0-9_./\\])([+-]?\d+\.\d+)(\s*%|\s*SD\b)?(?![A-Za-z0-9_/]|\.\d)"
)

# Contextual patterns that explicitly tag a specific metric in prose
_METRIC_CONTEXT_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "did.main.pval",
        re.compile(
            r"(?:p\s*[-=]?\s*value|p\s*=|p值\s*[为:=])\s*([01]?\.\d+)",
            re.I,
        ),
    ),
    (
        "did.main.se",
        re.compile(
            r"(?:standard\s+error|std\.?\s*err\.?|SE\s*=|标准误\s*[为:=])\s*([0-9]+\.\d+)",
            re.I,
        ),
    ),
    (
        "did.main.coef",
        re.compile(
            r"(?:main\s+coefficient|baseline\s+coefficient|DID\s+coefficient|"
            r"estimated\s+coefficient|treatment\s+effect|主回归系数|基准回归系数|"
            r"基准系数|核心系数|处理效应|β\s*=|\\beta\s*=|coef\s*=)\s*"
            r"(?:is\s+|of\s+|为\s*)?([+-]?\d+\.\d+)",
            re.I,
        ),
    ),
    (
        "econ_mag.sd_impact",
        re.compile(r"([+-]?\d+\.\d+)\s*(?:SD\b|standard\s+deviations?|个标准差)", re.I),
    ),
    (
        "econ_mag.mde_80",
        re.compile(r"(?:MDE(?:_80)?|最小可检测效应)\s*(?:is\s+|of\s+|为\s*|=)?\s*([+-]?\d+\.\d+)", re.I),
    ),
)

# Phrases that indicate a float is a reference/threshold rather than an empirical estimate
_IGNORED_FLOAT_BEFORE_RE = re.compile(
    r"(?:Section|Sec\.|Table|Tab\.|Figure|Fig\.|Equation|Eq\.|Panel|Model|Column|"
    r"Version|v|Chapter|Appendix|第|表|图|节|式|p\s*<|p\s*>|p\s*≤|p\s*≥|"
    r"α\s*=|alpha\s*=|level\s+of|threshold\s+of|显著性水平)\s*$",
    re.I,
)

# Standard significance / confidence thresholds that should never be flagged as unbound floats
_STANDARD_THRESHOLDS: frozenset[float] = frozenset(
    {0.01, 0.05, 0.10, 0.001, 1.0, 5.0, 10.0, 80.0, 90.0, 95.0, 99.0, 100.0}
)

# Words indicating empirical prose even in headerless snippets
_EMPIRICAL_PROSE_HINT_RE = re.compile(
    r"(?:coef|coefficient|ATT|DID|p\s*=|SE\s*=|MDE|SD\b|t-stat|r-squared|R\^2|"
    r"系数|标准误|显著|机制|稳健|处理效应|基准回归|经济显著)",
    re.I,
)


# ─── Helpers ─────────────────────────────────────────────────────────────────


def compute_file_sha256(path: str | Path) -> str:
    """Compute SHA-256 hex digest of a file on disk."""
    h = hashlib.sha256()
    with Path(path).open("rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _canonical_sha256(obj: Any) -> str:
    payload = json.dumps(obj, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def _safe_float(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _safe_int(val: Any) -> int | None:
    if isinstance(val, bool) or val is None:
        return None
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return int(round(f))


def _slugify(name: str) -> str:
    """Deterministic ASCII-safe slug for semantic macro keys."""
    raw = str(name or "").strip().lower()
    if not raw:
        return "unknown"
    ascii_part = re.sub(r"[^a-z0-9]+", "_", raw).strip("_")
    if ascii_part:
        return ascii_part
    # Pure non-ASCII (e.g. Chinese channel name): deterministic short hash slug
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:8]
    return f"ch_{digest}"


def _format_value(value: float | int | str, unit: str = "", precision: int = 4) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        return f"{value:,}"
    fval = float(value)
    if unit == "%":
        return f"{fval:.{precision}f}%"
    return f"{fval:.{precision}f}"


def _escape_tex_value(text: str) -> str:
    """Escape TeX special characters in macro replacement values."""
    replacements = (
        ("\\", r"\textbackslash{}"),
        ("%", r"\%"),
        ("_", r"\_"),
        ("&", r"\&"),
        ("#", r"\#"),
        ("$", r"\$"),
    )
    out = text
    for old, new in replacements:
        out = out.replace(old, new)
    return out


def _stars(pval: float) -> str:
    if pval < 0.01:
        return "***"
    if pval < 0.05:
        return "**"
    if pval < 0.10:
        return "*"
    return ""


# ─── Data structures ─────────────────────────────────────────────────────────


@dataclass(frozen=True)
class LedgerEntry:
    """Single traceable empirical value bound to a semantic key."""

    key: str
    value: float | int | str
    formatted: str
    unit: str = ""
    source: str = ""
    precision: int = 4
    table_ref: str = ""
    raw_label: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "LedgerEntry":
        return cls(
            key=str(data["key"]),
            value=data["value"],
            formatted=str(data.get("formatted", data["value"])),
            unit=str(data.get("unit", "")),
            source=str(data.get("source", "")),
            precision=int(data.get("precision", 4)),
            table_ref=str(data.get("table_ref", "")),
            raw_label=str(data.get("raw_label", "")),
        )


@dataclass
class NumericLedger:
    """Deterministic registry of empirical values extracted from an empirical package."""

    entries: dict[str, LedgerEntry] = field(default_factory=dict)
    package_sha256: str = ""
    panel_sha256: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def add(
        self,
        key: str,
        value: float | int | str,
        *,
        unit: str = "",
        precision: int = 4,
        source: str = "",
        table_ref: str = "",
        raw_label: str = "",
        formatted: str | None = None,
    ) -> None:
        fmt = formatted if formatted is not None else _format_value(value, unit=unit, precision=precision)
        self.entries[key] = LedgerEntry(
            key=key,
            value=value,
            formatted=fmt,
            unit=unit,
            source=source,
            precision=precision,
            table_ref=table_ref,
            raw_label=raw_label,
        )

    def get(self, key: str) -> LedgerEntry | None:
        return self.entries.get(key)

    def format_value(self, key: str, *, latex_escape: bool = False) -> str | None:
        entry = self.entries.get(key)
        if entry is None:
            return None
        return _escape_tex_value(entry.formatted) if latex_escape else entry.formatted

    def keys(self) -> list[str]:
        return sorted(self.entries.keys())

    def __contains__(self, key: object) -> bool:
        return key in self.entries

    def __len__(self) -> int:
        return len(self.entries)

    def numeric_entries(self) -> list[LedgerEntry]:
        out: list[LedgerEntry] = []
        for k in sorted(self.entries):
            e = self.entries[k]
            if isinstance(e.value, (int, float)) and not isinstance(e.value, bool):
                out.append(e)
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": "1.0",
            "package_sha256": self.package_sha256,
            "panel_sha256": self.panel_sha256,
            "metadata": dict(self.metadata),
            "entries": {k: self.entries[k].to_dict() for k in sorted(self.entries)},
        }

    def save(self, path: str | Path) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2, sort_keys=False),
            encoding="utf-8",
        )
        return out

    def to_prompt_reference(self, max_keys: int = 40) -> str:
        """Render a concise macro reference table for LLM writing prompts."""
        if not self.entries:
            return ""
        lines = [
            "可用数值宏（请在正文中使用 \\empval{key} 或 {{emp:key}} 引用，禁止手写篡改数字）："
        ]
        for key in sorted(self.entries)[:max_keys]:
            entry = self.entries[key]
            label = f" ({entry.raw_label})" if entry.raw_label else ""
            lines.append(f"- \\empval{{{key}}} = {entry.formatted}{label}")
        if len(self.entries) > max_keys:
            lines.append(f"- ...（共 {len(self.entries)} 个可用键值）")
        return "\n".join(lines)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "NumericLedger":
        entries: dict[str, LedgerEntry] = {}
        raw_entries = data.get("entries")
        if isinstance(raw_entries, Mapping):
            for k in sorted(raw_entries):
                v = raw_entries[k]
                if isinstance(v, Mapping):
                    entries[k] = LedgerEntry.from_dict(v)
        return cls(
            entries=entries,
            package_sha256=str(data.get("package_sha256", "")),
            panel_sha256=data.get("panel_sha256"),
            metadata=dict(data.get("metadata") or {}),
        )

    @classmethod
    def from_json(cls, path: str | Path) -> "NumericLedger":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, Mapping):
            raise ValueError("Expected JSON object for NumericLedger or empirical_package")
        if "entries" in data and "schema_version" in data:
            return cls.from_dict(data)
        return cls.from_empirical_package(data)

    @classmethod
    def from_empirical_package(
        cls,
        package: Mapping[str, Any],
        *,
        panel_path: str | Path | None = None,
        panel_sha256: str | None = None,
        gold_tables: Mapping[str, Any] | None = None,
    ) -> "NumericLedger":
        """Build a deterministic NumericLedger from an ``empirical_package.json`` mapping."""
        computed_panel_sha = panel_sha256
        if computed_panel_sha is None and panel_path is not None:
            p = Path(panel_path)
            if p.is_file():
                computed_panel_sha = compute_file_sha256(p)
        if computed_panel_sha is None and isinstance(package.get("panel_sha256"), str):
            computed_panel_sha = package["panel_sha256"]

        ledger = cls(
            package_sha256=_canonical_sha256(package),
            panel_sha256=computed_panel_sha,
            metadata={
                "mode": package.get("mode", ""),
                "unit": package.get("unit", ""),
                "y_construct": package.get("y_construct", ""),
                "x_construct": package.get("x_construct", ""),
                "main_col": package.get("main_col", ""),
                "main_p": _safe_float(package.get("main_p")),
                "null_effect": bool(package.get("null_effect", False)),
            },
        )

        # ── 1. Main DID regression ──────────────────────────────────────────
        gt = gold_tables if isinstance(gold_tables, Mapping) else (
            package.get("gold_tables") if isinstance(package.get("gold_tables"), Mapping) else {}
        )
        main_block: Mapping[str, Any] = {}
        for candidate_key in ("main_result", "did_main", "baseline_main"):
            if isinstance(package.get(candidate_key), Mapping):
                main_block = package[candidate_key]
                break
        if not main_block and gt:
            if isinstance(gt.get("tighter"), Mapping):
                main_block = gt["tighter"]
            elif isinstance(gt.get("stepwise"), list) and gt["stepwise"]:
                last = gt["stepwise"][-1]
                if isinstance(last, Mapping):
                    main_block = last

        main_coef = _safe_float(package.get("main_coef"))
        if main_coef is None:
            main_coef = _safe_float(main_block.get("coef"))
        main_se = _safe_float(package.get("main_se"))
        if main_se is None:
            main_se = _safe_float(main_block.get("se"))
        main_pval = _safe_float(package.get("main_p"))
        if main_pval is None:
            main_pval = _safe_float(
                main_block.get("pval", main_block.get("p", main_block.get("p_value")))
            )
        main_n = _safe_int(package.get("main_n", package.get("main_n_obs")))
        if main_n is None:
            main_n = _safe_int(main_block.get("n_obs", main_block.get("n")))
        main_r2 = _safe_float(package.get("main_r2", package.get("main_r_squared")))
        if main_r2 is None:
            main_r2 = _safe_float(main_block.get("r_squared", main_block.get("r2")))

        if main_coef is not None:
            ledger.add(
                "did.main.coef",
                main_coef,
                precision=4,
                source="empirical_package.main",
                table_ref="tab:did_main",
                raw_label="Main DID coefficient",
            )
        if main_se is not None:
            ledger.add(
                "did.main.se",
                main_se,
                precision=4,
                source="empirical_package.main",
                table_ref="tab:did_main",
                raw_label="Main DID standard error",
            )
        if main_pval is not None:
            ledger.add(
                "did.main.pval",
                main_pval,
                unit="p",
                precision=4,
                source="empirical_package.main",
                table_ref="tab:did_main",
                raw_label="Main DID p-value",
            )
            ledger.add(
                "did.main.stars",
                _stars(main_pval),
                source="empirical_package.main",
                table_ref="tab:did_main",
                raw_label="Main DID significance stars",
            )
        if main_n is not None:
            ledger.add(
                "did.main.n",
                main_n,
                unit="obs",
                precision=0,
                source="empirical_package.main",
                table_ref="tab:did_main",
                raw_label="Main DID observations",
            )
        if main_r2 is not None:
            ledger.add(
                "did.main.r2",
                main_r2,
                precision=4,
                source="empirical_package.main",
                table_ref="tab:did_main",
                raw_label="Main DID R-squared",
            )

        # ── 2. Economic significance ────────────────────────────────────────
        econ_sig = package.get("economic_significance")
        if not isinstance(econ_sig, Mapping) and isinstance(main_block.get("econ_sig"), Mapping):
            econ_sig = main_block["econ_sig"]
        if isinstance(econ_sig, Mapping):
            econ_specs = (
                ("pct_of_pre_mean", "%", 2, "Effect as % of pre-treatment mean"),
                ("pct_of_sample_mean", "%", 2, "Effect as % of sample mean"),
                ("sd_impact", "SD", 3, "Effect in outcome SD units"),
                ("mde_80", "", 4, "Minimum detectable effect (80% power)"),
                ("sample_mean", "", 4, "Outcome sample mean"),
                ("pre_treat_mean", "", 4, "Pre-treatment treated mean"),
                ("y_sd", "", 4, "Outcome standard deviation"),
            )
            for field_name, unit, prec, label in econ_specs:
                val = _safe_float(econ_sig.get(field_name))
                if val is not None:
                    ledger.add(
                        f"econ_mag.{field_name}",
                        val,
                        unit=unit,
                        precision=prec,
                        source="empirical_package.economic_significance",
                        table_ref="tab:did_main",
                        raw_label=label,
                    )

        # ── 3. Mechanism channels (T -> M) ──────────────────────────────────
        mech_rows: list[Mapping[str, Any]] = []
        for candidate_key in ("mechanism_results", "mechanism_rows", "mechanisms"):
            raw_m = package.get(candidate_key)
            if isinstance(raw_m, list):
                mech_rows.extend(r for r in raw_m if isinstance(r, Mapping))
            elif isinstance(raw_m, Mapping):
                for ch_name, ch_val in sorted(raw_m.items()):
                    if isinstance(ch_val, Mapping):
                        row = dict(ch_val)
                        row.setdefault("channel", ch_name)
                        mech_rows.append(row)
        if not mech_rows and isinstance(gt.get("mechanism"), list):
            mech_rows.extend(r for r in gt["mechanism"] if isinstance(r, Mapping))

        for idx, row in enumerate(mech_rows):
            ch_raw = str(row.get("channel") or row.get("name") or f"ch{idx + 1}")
            ch_slug = _slugify(ch_raw)
            m_coef = _safe_float(row.get("coef"))
            m_se = _safe_float(row.get("se"))
            m_pval = _safe_float(row.get("pval", row.get("p", row.get("p_value"))))
            m_n = _safe_int(row.get("n_obs", row.get("n")))
            if m_coef is not None:
                ledger.add(
                    f"mech.{ch_slug}.coef",
                    m_coef,
                    precision=4,
                    source=f"empirical_package.mechanism.{ch_slug}",
                    table_ref="tab:mechanism",
                    raw_label=f"Mechanism ({ch_raw}) coef",
                )
            if m_se is not None:
                ledger.add(
                    f"mech.{ch_slug}.se",
                    m_se,
                    precision=4,
                    source=f"empirical_package.mechanism.{ch_slug}",
                    table_ref="tab:mechanism",
                    raw_label=f"Mechanism ({ch_raw}) SE",
                )
            if m_pval is not None:
                ledger.add(
                    f"mech.{ch_slug}.pval",
                    m_pval,
                    unit="p",
                    precision=4,
                    source=f"empirical_package.mechanism.{ch_slug}",
                    table_ref="tab:mechanism",
                    raw_label=f"Mechanism ({ch_raw}) p-value",
                )
            if m_n is not None:
                ledger.add(
                    f"mech.{ch_slug}.n",
                    m_n,
                    unit="obs",
                    precision=0,
                    source=f"empirical_package.mechanism.{ch_slug}",
                    table_ref="tab:mechanism",
                    raw_label=f"Mechanism ({ch_raw}) observations",
                )

        # ── 4. Staggered estimators ─────────────────────────────────────────
        staggered = package.get("staggered_estimators")
        if isinstance(staggered, Mapping):
            for est_name in sorted(staggered):
                est_val = staggered[est_name]
                if not isinstance(est_val, Mapping):
                    continue
                est_slug = _slugify(est_name)
                att = _safe_float(est_val.get("att", est_val.get("coef")))
                se = _safe_float(est_val.get("se"))
                pval = _safe_float(est_val.get("pval", est_val.get("p", est_val.get("p_value"))))
                n_obs = _safe_int(est_val.get("n_obs", est_val.get("n")))
                if att is not None:
                    ledger.add(
                        f"staggered.{est_slug}.att",
                        att,
                        precision=4,
                        source=f"empirical_package.staggered_estimators.{est_name}",
                        table_ref="tab:staggered",
                        raw_label=f"Staggered ({est_name}) ATT",
                    )
                if se is not None:
                    ledger.add(
                        f"staggered.{est_slug}.se",
                        se,
                        precision=4,
                        source=f"empirical_package.staggered_estimators.{est_name}",
                        table_ref="tab:staggered",
                        raw_label=f"Staggered ({est_name}) SE",
                    )
                if pval is not None:
                    ledger.add(
                        f"staggered.{est_slug}.pval",
                        pval,
                        unit="p",
                        precision=4,
                        source=f"empirical_package.staggered_estimators.{est_name}",
                        table_ref="tab:staggered",
                        raw_label=f"Staggered ({est_name}) p-value",
                    )
                if n_obs is not None:
                    ledger.add(
                        f"staggered.{est_slug}.n",
                        n_obs,
                        unit="obs",
                        precision=0,
                        source=f"empirical_package.staggered_estimators.{est_name}",
                        table_ref="tab:staggered",
                        raw_label=f"Staggered ({est_name}) observations",
                    )

        # ── 5. Inference & figure gate counts ───────────────────────────────
        inference = package.get("inference")
        if isinstance(inference, Mapping):
            clusters = _safe_int(inference.get("treated_clusters"))
            if clusters is not None:
                ledger.add(
                    "inference.treated_clusters",
                    clusters,
                    unit="clusters",
                    precision=0,
                    source="empirical_package.inference",
                    table_ref="tab:did_main",
                    raw_label="Treated cluster count",
                )

        # ── 6. Stepwise ladder columns (if embedded in gold_tables) ─────────
        stepwise = gt.get("stepwise") if isinstance(gt.get("stepwise"), list) else []
        for idx, col in enumerate(stepwise, 1):
            if not isinstance(col, Mapping):
                continue
            c_val = _safe_float(col.get("coef"))
            s_val = _safe_float(col.get("se"))
            p_val = _safe_float(col.get("pval", col.get("p")))
            n_val = _safe_int(col.get("n_obs", col.get("n")))
            if c_val is not None:
                ledger.add(
                    f"did.stepwise.{idx}.coef",
                    c_val,
                    precision=4,
                    source=f"gold_tables.stepwise.{idx}",
                    table_ref="tab:did_main",
                    raw_label=f"Stepwise col ({idx}) coef",
                )
            if s_val is not None:
                ledger.add(
                    f"did.stepwise.{idx}.se",
                    s_val,
                    precision=4,
                    source=f"gold_tables.stepwise.{idx}",
                    table_ref="tab:did_main",
                    raw_label=f"Stepwise col ({idx}) SE",
                )
            if p_val is not None:
                ledger.add(
                    f"did.stepwise.{idx}.pval",
                    p_val,
                    unit="p",
                    precision=4,
                    source=f"gold_tables.stepwise.{idx}",
                    table_ref="tab:did_main",
                    raw_label=f"Stepwise col ({idx}) p-value",
                )
            if n_val is not None:
                ledger.add(
                    f"did.stepwise.{idx}.n",
                    n_val,
                    unit="obs",
                    precision=0,
                    source=f"gold_tables.stepwise.{idx}",
                    table_ref="tab:did_main",
                    raw_label=f"Stepwise col ({idx}) observations",
                )

        # ── 7. Multi-testing adjusted p-values (if present) ─────────────────
        mht = package.get("multi_testing")
        if isinstance(mht, Mapping):
            for mht_key in ("romano_wolf_p", "bh_fdr_p", "bonferroni_p", "anderson_q"):
                val = _safe_float(mht.get(mht_key))
                if val is not None:
                    ledger.add(
                        f"mht.{mht_key}",
                        val,
                        unit="p",
                        precision=4,
                        source="empirical_package.multi_testing",
                        table_ref="tab:robustness",
                        raw_label=f"Multiple-testing {mht_key}",
                    )
            adj_pvals = mht.get("adjusted_pvals")
            if isinstance(adj_pvals, Mapping):
                for ch_name in sorted(adj_pvals):
                    p_val = _safe_float(adj_pvals[ch_name])
                    if p_val is not None:
                        ch_slug = _slugify(str(ch_name))
                        ledger.add(
                            f"mht.{ch_slug}.pval",
                            p_val,
                            unit="p",
                            precision=4,
                            source=f"empirical_package.multi_testing.adjusted_pvals.{ch_name}",
                            table_ref="tab:robustness",
                            raw_label=f"MHT adjusted p-value ({ch_name})",
                        )

        # Keep deterministic sorted order
        ledger.entries = {k: ledger.entries[k] for k in sorted(ledger.entries)}
        return ledger


# ─── LaTeX Macro Compiler ────────────────────────────────────────────────────


def compile_latex_macros(
    ledger: NumericLedger,
    output_path: str | Path,
    *,
    write_ledger_json: bool = True,
) -> dict[str, Path]:
    """Emit ``empirical_macros.tex`` with ``\\newcommand{\\empval}[1]{...}`` and ``numeric_ledger.json``.

    Args:
        ledger: Populated ``NumericLedger``.
        output_path: Directory path OR explicit ``.tex`` file path.
        write_ledger_json: Also write ``numeric_ledger.json`` alongside the ``.tex`` file.

    Returns:
        Dict with ``"tex"`` (Path) and optionally ``"json"`` (Path).
    """
    target = Path(output_path)
    if target.suffix.lower() == ".tex":
        tex_path = target
        json_path = target.with_name("numeric_ledger.json")
    else:
        tex_path = target / "empirical_macros.tex"
        json_path = target / "numeric_ledger.json"

    tex_path.parent.mkdir(parents=True, exist_ok=True)

    lines = [
        "% Auto-generated by scripts/core/numeric_provenance.py — DO NOT EDIT BY HAND",
        f"% package_sha256: {ledger.package_sha256 or 'none'}",
        f"% panel_sha256: {ledger.panel_sha256 or 'none'}",
        f"% total_entries: {len(ledger)}",
        r"\makeatletter",
        r"\newcommand{\finai@defemp}[2]{\@namedef{finai@emp@#1}{#2}}",
        r"\newcommand{\empval}[1]{%",
        r"  \@ifundefined{finai@emp@#1}{%",
        r"    \textbf{[UNBOUND:#1]}%",
        r"  }{%",
        r"    \@nameuse{finai@emp@#1}%",
        r"  }%",
        r"}",
    ]
    for key in ledger.keys():
        val_tex = ledger.format_value(key, latex_escape=True) or ""
        lines.append(f"\\finai@defemp{{{key}}}{{{val_tex}}}")
    lines.append(r"\makeatother")
    lines.append("")

    tex_path.write_text("\n".join(lines), encoding="utf-8")
    result: dict[str, Path] = {"tex": tex_path}

    if write_ledger_json:
        ledger.save(json_path)
        result["json"] = json_path

    return result


# ─── Deterministic 0-LLM Re-rendering ────────────────────────────────────────


def render_macros_in_text(
    text: str,
    ledger: NumericLedger,
    *,
    latex_escape: bool = False,
    keep_unbound: bool = True,
) -> str:
    """Resolve ``\\empval{key}`` and ``{{emp:key}}`` deterministically without LLM calls."""
    if not text:
        return text

    def _replace(match: re.Match[str]) -> str:
        key = match.group(1) or match.group(2)
        val = ledger.format_value(key, latex_escape=latex_escape)
        if val is not None:
            return val
        return match.group(0) if keep_unbound else f"[UNBOUND:{key}]"

    return _ANY_MACRO_RE.sub(_replace, text)


# ─── Manuscript Binding & Auditing ───────────────────────────────────────────


@dataclass
class NumericFinding:
    """Structured finding from ``bind_and_audit_manuscript``."""

    code: str  # "numeric_drift" | "unbound_macro" | "unbound_float"
    severity: str  # "error" | "warning"
    message: str
    location: str = ""
    key: str = ""
    observed: str = ""
    expected: str = ""
    line: int = 0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class NumericAuditReport:
    """Result of binding macros and auditing inline empirical numbers in a manuscript."""

    passed: bool
    findings: list[NumericFinding] = field(default_factory=list)
    resolved_text: str = ""
    bound_macros: list[dict[str, Any]] = field(default_factory=list)
    unbound_macros: list[str] = field(default_factory=list)
    drift_count: int = 0
    unbound_float_count: int = 0
    summary: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "summary": self.summary,
            "drift_count": self.drift_count,
            "unbound_float_count": self.unbound_float_count,
            "bound_macros": list(self.bound_macros),
            "unbound_macros": list(self.unbound_macros),
            "findings": [f.to_dict() for f in self.findings],
        }


def _is_empirical_section(section_title: str) -> bool:
    low = (section_title or "").lower()
    return any(kw in low for kw in _EMPIRICAL_SECTION_KEYWORDS)


def _float_matches_entry(observed: float, raw_text: str, suffix: str, entry: LedgerEntry) -> bool:
    """Check whether an inline float matches a ledger entry within rounding tolerance."""
    if not isinstance(entry.value, (int, float)) or isinstance(entry.value, bool):
        return False
    target = float(entry.value)
    decimals = len(raw_text.split(".")[1]) if "." in raw_text else 0
    tol = max(1e-4, 0.55 * (10.0 ** (-decimals)))

    # Direct match (including sign-insensitive for prose like "reduces Y by 0.0425")
    if abs(observed - target) <= tol or abs(abs(observed) - abs(target)) <= tol:
        return True

    # Percentage vs decimal equivalence (e.g. 4.25% vs 0.0425 or vice versa)
    is_pct = "%" in suffix
    if is_pct and entry.unit != "%":
        if abs(observed / 100.0 - target) <= tol / 100.0 or abs(abs(observed / 100.0) - abs(target)) <= tol / 100.0:
            return True
    if not is_pct and entry.unit == "%":
        if abs(observed * 100.0 - target) <= max(0.05, tol * 100.0):
            return True

    return False


def _split_sections(text: str) -> list[tuple[str, int, str]]:
    """Return list of (section_title, start_line_1based, section_body_lines)."""
    lines = text.splitlines()
    sections: list[tuple[str, int, list[str]]] = []
    current_title = ""
    current_start = 1
    current_buf: list[str] = []

    for idx, line in enumerate(lines, 1):
        m = _SECTION_HEADER_RE.match(line.strip())
        if m:
            if current_buf or current_title:
                sections.append((current_title, current_start, current_buf))
            current_title = (m.group(1) or m.group(2) or m.group(3) or "").strip()
            current_start = idx
            current_buf = [line]
        else:
            current_buf.append(line)

    if current_buf or current_title:
        sections.append((current_title, current_start, current_buf))

    return [(title, start, "\n".join(buf)) for title, start, buf in sections]


def bind_and_audit_manuscript(
    text: str,
    ledger: NumericLedger,
    *,
    strict: bool = False,
) -> NumericAuditReport:
    """Bind ``\\empval{key}`` / ``{{emp:key}}`` macros and audit inline empirical floats.

    Checks:
    1. ``unbound_macro`` (error): any ``\\empval{key}`` or ``{{emp:key}}`` missing from ``ledger``.
    2. ``numeric_drift`` (error): inline float in an explicit metric context (e.g. ``coef = 0.0500``,
       ``p = 0.025``, ``SE = 0.020``) that disagrees with the corresponding ``ledger`` value.
    3. ``unbound_float`` (warning by default; error when ``strict=True``): inline empirical float
       in Abstract / Results / Mechanism sections that is neither bound via a macro nor matches
       any value in ``ledger``.
    """
    body = text or ""
    findings: list[NumericFinding] = []
    bound_macros: list[dict[str, Any]] = []
    unbound_macros: list[str] = []

    sections = _split_sections(body)
    has_named_sections = any(title for title, _, _ in sections)

    # ── Pass 1: Macro binding & unbound macro detection ─────────────────────
    for sec_title, start_line, sec_text in sections:
        loc = sec_title or "Document"
        for offset, line in enumerate(sec_text.splitlines()):
            line_no = start_line + offset
            for match in _ANY_MACRO_RE.finditer(line):
                key = match.group(1) or match.group(2)
                syntax = "latex" if match.group(1) else "mustache"
                entry = ledger.get(key)
                if entry is not None:
                    bound_macros.append(
                        {
                            "key": key,
                            "syntax": syntax,
                            "formatted": entry.formatted,
                            "value": entry.value,
                            "source": entry.source,
                            "table_ref": entry.table_ref,
                            "section": loc,
                            "line": line_no,
                        }
                    )
                else:
                    unbound_macros.append(key)
                    findings.append(
                        NumericFinding(
                            code="unbound_macro",
                            severity="error",
                            message=f"Macro key '{key}' is not defined in NumericLedger",
                            location=loc,
                            key=key,
                            observed=match.group(0),
                            line=line_no,
                        )
                    )

    # ── Pass 2: Inline empirical float audit in empirical sections ──────────
    numeric_entries = ledger.numeric_entries()
    if numeric_entries:
        for sec_title, start_line, sec_text in sections:
            should_audit = (
                _is_empirical_section(sec_title)
                if has_named_sections
                else bool(_EMPIRICAL_PROSE_HINT_RE.search(sec_text))
            )
            if not should_audit:
                continue

            loc = sec_title or "Document"
            for offset, line in enumerate(sec_text.splitlines()):
                line_no = start_line + offset
                # Skip section headers, LaTeX comments, and markdown table separators
                stripped = line.strip()
                if (
                    not stripped
                    or stripped.startswith("%")
                    or stripped.startswith("#")
                    or stripped.startswith("\\section")
                    or stripped.startswith("\\subsection")
                ):
                    continue

                # Mask out bound macro tokens so their spans aren't re-checked
                masked_line = _ANY_MACRO_RE.sub(lambda m: " " * len(m.group(0)), line)
                drifted_spans: list[tuple[int, int]] = []

                # 2a. Explicit metric context checks → numeric_drift
                for ledger_key, pattern in _METRIC_CONTEXT_PATTERNS:
                    entry = ledger.get(ledger_key)
                    if entry is None:
                        continue
                    for cm in pattern.finditer(masked_line):
                        raw_num = cm.group(1)
                        val = _safe_float(raw_num)
                        if val is None:
                            continue
                        span = cm.span(1)
                        suffix = masked_line[span[1] : span[1] + 4]
                        if not _float_matches_entry(val, raw_num, suffix, entry):
                            drifted_spans.append(span)
                            findings.append(
                                NumericFinding(
                                    code="numeric_drift",
                                    severity="error",
                                    message=(
                                        f"Numeric drift for '{ledger_key}': manuscript reports "
                                        f"{raw_num}, ledger has {entry.formatted}"
                                    ),
                                    location=loc,
                                    key=ledger_key,
                                    observed=raw_num,
                                    expected=entry.formatted,
                                    line=line_no,
                                )
                            )

                # 2b. General inline floats in empirical prose → unbound_float
                for fm in _INLINE_FLOAT_RE.finditer(masked_line):
                    span = fm.span(1)
                    if any(not (span[1] <= ds[0] or span[0] >= ds[1]) for ds in drifted_spans):
                        continue
                    raw_num = fm.group(1)
                    suffix = fm.group(2) or ""
                    val = _safe_float(raw_num)
                    if val is None:
                        continue

                    # Ignore section/table/figure numbers and significance thresholds
                    prefix = masked_line[max(0, span[0] - 24) : span[0]]
                    if _IGNORED_FLOAT_BEFORE_RE.search(prefix):
                        continue
                    if abs(val) in _STANDARD_THRESHOLDS:
                        continue
                    # Ignore years like 2020.0 (rare)
                    if 1900.0 <= val <= 2100.0 and raw_num.endswith(".0"):
                        continue

                    if any(_float_matches_entry(val, raw_num, suffix, e) for e in numeric_entries):
                        continue

                    findings.append(
                        NumericFinding(
                            code="unbound_float",
                            severity="error" if strict else "warning",
                            message=(
                                f"Unbound empirical float '{raw_num}{suffix.strip()}' in {loc} "
                                f"does not match any NumericLedger entry"
                            ),
                            location=loc,
                            observed=f"{raw_num}{suffix.strip()}",
                            line=line_no,
                        )
                    )

    resolved_text = render_macros_in_text(body, ledger, latex_escape=False, keep_unbound=True)
    drift_count = sum(1 for f in findings if f.code == "numeric_drift")
    unbound_float_count = sum(1 for f in findings if f.code == "unbound_float")
    errors = [f for f in findings if f.severity == "error"]
    passed = not errors
    summary = (
        f"Numeric audit passed ({len(bound_macros)} bound macros, "
        f"{unbound_float_count} unbound float warnings)"
        if passed
        else (
            f"Numeric audit failed ({len(errors)} errors: "
            f"{len(unbound_macros)} unbound macros, {drift_count} drifts, "
            f"{unbound_float_count} unbound floats)"
        )
    )
    return NumericAuditReport(
        passed=passed,
        findings=findings,
        resolved_text=resolved_text,
        bound_macros=bound_macros,
        unbound_macros=unbound_macros,
        drift_count=drift_count,
        unbound_float_count=unbound_float_count,
        summary=summary,
    )
