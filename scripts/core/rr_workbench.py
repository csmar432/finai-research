"""Revise & Resubmit (R&R) Workbench — Referee Comment Parser, Evidence Linker & Response Exporter.

Parses ``llm_reviewer.py`` JSON output or Markdown referee reports into structured
``RefereeComment`` items, links executable ``AdversarialReport`` falsification results,
exports journal-ready ``response_to_referees.md`` and ``response_to_referees.tex``,
and builds the structured JSON payload for Studio's interactive R&R Workbench tab.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Mapping, Sequence

from scripts.core.adversarial_referee import AdversarialReport, AttackResult
from scripts.core.numeric_provenance import NumericLedger, render_macros_in_text

__all__ = [
    "COMMENT_CATEGORIES",
    "COMMENT_SEVERITIES",
    "COMMENT_STATUSES",
    "RefereeComment",
    "RRWorkbench",
    "classify_comment_category",
    "parse_llm_reviewer_json",
    "parse_markdown_referee_report",
    "attach_adversarial_results",
    "export_response_markdown",
    "export_response_latex",
    "write_rr_bundle",
    "build_rr_workbench_payload",
]

COMMENT_CATEGORIES: tuple[str, ...] = (
    "Identification",
    "Magnitude",
    "Mechanism",
    "Robustness",
    "Replication",
)

COMMENT_SEVERITIES: tuple[str, ...] = ("critical", "major", "minor")
COMMENT_STATUSES: tuple[str, ...] = ("open", "addressed", "partial", "needs_downgrade")

# Deterministic keyword rules mapping referee critique text -> canonical category
_CATEGORY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    (
        "Identification",
        (
            "identif",
            "endogene",
            "pre-trend",
            "pretrend",
            "parallel trend",
            "honestdid",
            "rambachan",
            "oster",
            "omitted variable",
            "exclu",
            "instrument",
            "weak iv",
            "anderson-rubin",
            "placebo",
            "causal",
            "selection",
            "staggered",
            "negative weight",
            "识别",
            "内生",
            "平行趋势",
            "工具变量",
            "安慰剂",
            "遗漏变量",
            "因果",
        ),
    ),
    (
        "Mechanism",
        (
            "mechanism",
            "channel",
            "mediat",
            "moderat",
            "heterogen",
            "bad control",
            "pathway",
            "机制",
            "渠道",
            "中介",
            "调节",
            "异质性",
            "坏控制",
        ),
    ),
    (
        "Magnitude",
        (
            "magnitude",
            "economic significance",
            "effect size",
            "mde",
            "power",
            "welfare",
            "elasticity",
            "standard deviation",
            "经济显著",
            "幅度",
            "效应大小",
            "福利",
        ),
    ),
    (
        "Replication",
        (
            "replicat",
            "reproduc",
            "data availability",
            "aea",
            "code",
            "sample construction",
            "attrition",
            "provenance",
            "seed",
            "variable definition",
            "winsor",
            "复现",
            "数据来源",
            "样本筛选",
            "变量定义",
            "缩尾",
            "代码",
        ),
    ),
    (
        "Robustness",
        (
            "robust",
            "sensitivity",
            "cluster",
            "bootstrap",
            "bandwidth",
            "leamer",
            "leave-one",
            "outlier",
            "alternative",
            "falsif",
            "specification",
            "稳健",
            "敏感",
            "聚类",
            "带宽",
            "异常值",
            "野靴带",
        ),
    ),
)

_DIMENSION_TO_CATEGORY: dict[str, str] = {
    "methodology_rigor": "Identification",
    "novelty": "Magnitude",
    "clarity": "Magnitude",
    "reproducibility": "Replication",
    "significance": "Robustness",
    "overall": "Robustness",
}

_ATTACK_KEYWORDS: dict[str, tuple[str, ...]] = {
    "rambachan_roth_breakdown": ("pre-trend", "pretrend", "parallel trend", "honestdid", "rambachan", "平行趋势"),
    "oster_delta_bound": ("oster", "omitted variable", "unobservable", "selection", "遗漏变量"),
    "leave_one_group_out": ("leave-one", "outlier", "single cluster", "province", "industry", "异常值"),
    "timing_placebo_shift": ("placebo", "anticipation", "timing", "安慰剂"),
    "alt_clustering_twoway": ("cluster", "two-way", "twoway", "standard error", "se ", "聚类"),
    "anderson_rubin_weak_iv": ("iv", "instrument", "2sls", "weak", "anderson-rubin", "工具变量"),
    "rdd_bandwidth_halving": ("rdd", "bandwidth", "cutoff", "discontinuity", "带宽", "断点"),
    "leamer_eba_sign_flip": ("control", "specification", "leamer", "subset", "sign flip", "控制变量"),
}


# ─── Data Structure ─────────────────────────────────────────────────────────


@dataclass
class RefereeComment:
    """Structured referee critique item tracked through an R&R cycle."""

    id: str
    category: str  # Identification | Magnitude | Mechanism | Robustness | Replication
    severity: str = "major"  # critical | major | minor
    status: str = "open"  # open | addressed | partial | needs_downgrade
    linked_evidence: list[str] = field(default_factory=list)
    attack_result: dict[str, Any] | None = None
    response_text: str = ""
    referee: str = "Referee 1"
    summary: str = ""
    comment_text: str = ""
    manuscript_changes: str = ""

    def __post_init__(self) -> None:
        if self.category not in COMMENT_CATEGORIES:
            self.category = classify_comment_category(f"{self.category} {self.comment_text}")
        if self.severity not in COMMENT_SEVERITIES:
            self.severity = "major"
        if self.status not in COMMENT_STATUSES:
            self.status = "open"
        if not self.summary and self.comment_text:
            first_sentence = re.split(r"(?<=[.!?。！？])\s+", self.comment_text.strip())[0]
            self.summary = first_sentence[:120]

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "RefereeComment":
        return cls(
            id=str(data.get("id", "R1-C1")),
            category=str(data.get("category", "Robustness")),
            severity=str(data.get("severity", "major")),
            status=str(data.get("status", "open")),
            linked_evidence=list(data.get("linked_evidence") or []),
            attack_result=dict(data["attack_result"]) if isinstance(data.get("attack_result"), Mapping) else None,
            response_text=str(data.get("response_text", "")),
            referee=str(data.get("referee", "Referee 1")),
            summary=str(data.get("summary", "")),
            comment_text=str(data.get("comment_text", "")),
            manuscript_changes=str(data.get("manuscript_changes", "")),
        )


# ─── Classification & Parsers ───────────────────────────────────────────────


def classify_comment_category(text: str) -> str:
    """Deterministically map a referee comment to one of the 5 canonical categories."""
    low = (text or "").lower()
    best_cat = "Robustness"
    best_hits = 0
    for cat, keywords in _CATEGORY_KEYWORDS:
        hits = sum(1 for kw in keywords if kw in low)
        if hits > best_hits:
            best_hits = hits
            best_cat = cat
    return best_cat


def _infer_severity(text: str, default: str = "major") -> str:
    low = (text or "").lower()
    if any(k in low for k in ("critical", "fatal", "fundamental", "invalid", "broken", "严重", "根本")):
        return "critical"
    if any(k in low for k in ("minor", "typo", "clarify", "polish", "small", "footnote", "轻微", "文字")):
        return "minor"
    if any(k in low for k in ("major", "must", "require", "concern", "主要", "必须")):
        return "major"
    return default


def parse_llm_reviewer_json(
    data: Mapping[str, Any] | str | Path | Any,
    *,
    referee_label: str = "Referee 1",
    low_score_threshold: float = 7.0,
) -> list[RefereeComment]:
    """Parse ``llm_reviewer.py`` JSON output (CLI or ``ReviewResult.to_dict()``) into ``RefereeComment`` items."""
    payload: Mapping[str, Any]
    if hasattr(data, "to_dict") and callable(data.to_dict):
        payload = data.to_dict()
    elif isinstance(data, Path):
        payload = json.loads(data.read_text(encoding="utf-8"))
    elif isinstance(data, str):
        p = Path(data)
        if p.is_file():
            payload = json.loads(p.read_text(encoding="utf-8"))
        else:
            payload = json.loads(data)
    elif isinstance(data, Mapping):
        payload = data
    else:
        raise TypeError(f"Unsupported input type for parse_llm_reviewer_json: {type(data).__name__}")

    comments: list[RefereeComment] = []
    seen_texts: set[str] = set()
    counter = 0

    def _add(text: str, *, category: str | None = None, severity: str | None = None) -> None:
        nonlocal counter
        cleaned = str(text or "").strip()
        if not cleaned or cleaned.lower() in seen_texts:
            return
        seen_texts.add(cleaned.lower())
        counter += 1
        cat = category if category in COMMENT_CATEGORIES else classify_comment_category(cleaned)
        sev = severity if severity in COMMENT_SEVERITIES else _infer_severity(cleaned, default="major")
        comments.append(
            RefereeComment(
                id=f"R1-C{counter}",
                referee=referee_label,
                category=cat,
                severity=sev,
                status="open",
                comment_text=cleaned,
            )
        )

    # 1. Explicit weaknesses list (primary source in both ReviewResult and CLI JSON)
    weaknesses = payload.get("weaknesses")
    if isinstance(weaknesses, list):
        for item in weaknesses:
            _add(str(item))

    # 2. Low-scoring rubric dimensions with reasoning/justification
    scores = payload.get("scores")
    if isinstance(scores, Mapping):
        for dim, entry in scores.items():
            if not isinstance(entry, Mapping):
                continue
            score_val = entry.get("score")
            reason = str(entry.get("reasoning") or entry.get("justification") or "").strip()
            if isinstance(score_val, (int, float)) and score_val < low_score_threshold and reason:
                dim_cat = _DIMENSION_TO_CATEGORY.get(str(dim), classify_comment_category(reason))
                sev = "critical" if score_val < 5.0 else "major"
                _add(
                    f"[{dim} ({score_val:.1f}/10)] {reason}",
                    category=dim_cat,
                    severity=sev,
                )

    # 3. Structured numbered items in detailed_feedback if weaknesses were empty
    detailed = str(payload.get("detailed_feedback") or "").strip()
    if detailed and not comments:
        chunks = re.split(r"(?:^|\n)\s*(?:\(\d+\)|\d+\.|-|\*)\s+", detailed)
        for chunk in chunks:
            if len(chunk.strip()) >= 15:
                _add(chunk.strip())

    return comments


def parse_markdown_referee_report(
    md_text: str,
    *,
    referee_label: str = "Referee 1",
) -> list[RefereeComment]:
    """Parse a Markdown referee report into structured ``RefereeComment`` items."""
    if not md_text or not md_text.strip():
        return []

    comments: list[RefereeComment] = []
    current_referee = referee_label
    current_severity = "major"
    ref_idx = 1
    comment_idx = 0

    lines = md_text.splitlines()
    buf: list[str] = []

    def _flush_buf() -> None:
        nonlocal comment_idx
        text = " ".join(s.strip() for s in buf if s.strip()).strip()
        buf.clear()
        if len(text) < 8:
            return
        comment_idx += 1
        cat = classify_comment_category(text)
        sev = _infer_severity(text, default=current_severity)
        comments.append(
            RefereeComment(
                id=f"R{ref_idx}-C{comment_idx}",
                referee=current_referee,
                category=cat,
                severity=sev,
                status="open",
                comment_text=text,
            )
        )

    ref_hdr_re = re.compile(r"^#{1,3}\s*(?:Referee|Reviewer|审稿人)\s*(\d+)", re.I)
    sev_hdr_re = re.compile(r"^#{1,4}\s*(.+)$")
    item_re = re.compile(r"^\s*(?:[-*+]|\d+[.)]|M\d+[:.)]?|C\d+[:.)]?)\s+(.+)$")

    for raw_line in lines:
        line = raw_line.strip()
        if not line:
            _flush_buf()
            continue

        m_ref = ref_hdr_re.match(line)
        if m_ref:
            _flush_buf()
            ref_idx = int(m_ref.group(1))
            current_referee = f"Referee {ref_idx}"
            comment_idx = 0
            continue

        m_hdr = sev_hdr_re.match(line)
        if m_hdr:
            _flush_buf()
            hdr_low = m_hdr.group(1).lower()
            if "minor" in hdr_low or "次要" in hdr_low or "小" in hdr_low:
                current_severity = "minor"
            elif "critical" in hdr_low or "fatal" in hdr_low or "严重" in hdr_low:
                current_severity = "critical"
            elif "major" in hdr_low or "主要" in hdr_low:
                current_severity = "major"
            continue

        m_item = item_re.match(raw_line)
        if m_item:
            _flush_buf()
            buf.append(m_item.group(1).strip())
        elif buf:
            buf.append(line)

    _flush_buf()
    return comments


# ─── Adversarial Evidence Attachment ────────────────────────────────────────


def _match_attack_for_comment(
    comment: RefereeComment,
    attacks: Sequence[AttackResult],
) -> AttackResult | None:
    text_low = f"{comment.summary} {comment.comment_text}".lower()
    best: AttackResult | None = None
    best_score = 0
    for atk in attacks:
        kws = _ATTACK_KEYWORDS.get(atk.attack_name, ())
        hits = sum(2 for kw in kws if kw in text_low)
        if atk.category == comment.category:
            hits += 1
        if hits > best_score:
            best_score = hits
            best = atk
    return best if best_score >= 2 else None


def attach_adversarial_results(
    comments: Sequence[RefereeComment],
    report: AdversarialReport,
) -> list[RefereeComment]:
    """Attach executable ``AdversarialReport`` evidence to comments and surface unaddressed breaks."""
    updated = [RefereeComment.from_dict(c.to_dict()) for c in comments]
    matched_attacks: set[str] = set()

    for comment in updated:
        atk = _match_attack_for_comment(comment, report.attacks_run)
        if atk is None:
            continue
        matched_attacks.add(atk.attack_name)
        comment.attack_result = atk.to_dict()
        ev_key = f"redteam.{atk.attack_name}.threshold"
        if ev_key not in comment.linked_evidence:
            comment.linked_evidence.append(ev_key)
        if "Appendix Table A1 (Adversarial Falsification)" not in comment.linked_evidence:
            comment.linked_evidence.append("Appendix Table A1 (Adversarial Falsification)")

        if atk.status == "SURVIVED":
            comment.status = "addressed"
            if not comment.response_text:
                comment.response_text = (
                    f"We thank the referee for raising this concern. We executed `{atk.attack_name}` "
                    f"({atk.title}), which **SURVIVED** ({atk.summary}). "
                    "Full diagnostics are reported in Appendix Table A1."
                )
        elif atk.status == "FRAGILE":
            comment.status = "partial"
            if not comment.response_text:
                comment.response_text = (
                    f"We executed `{atk.attack_name}` ({atk.title}), which returned **FRAGILE** "
                    f"({atk.summary}). We now report these bounds transparently and temper "
                    "the corresponding discussion in the revised manuscript."
                )
        else:
            comment.status = "needs_downgrade"
            if not comment.response_text:
                comment.response_text = (
                    f"We executed `{atk.attack_name}` ({atk.title}), which **BROKE** the baseline "
                    f"claim ({atk.summary}). Following this diagnostic, we recommend downgrading "
                    "the causal claim and revising the specification before resubmission."
                )

    # Surface any unmatched BROKEN or FRAGILE executable attacks as explicit Adversarial Referee items
    adv_counter = 0
    for atk in report.attacks_run:
        if atk.attack_name in matched_attacks:
            continue
        if atk.status not in ("BROKEN", "FRAGILE"):
            continue
        adv_counter += 1
        updated.append(
            RefereeComment(
                id=f"ADV-C{adv_counter}",
                referee="Adversarial Referee",
                category=atk.category,
                severity="critical" if atk.status == "BROKEN" else "major",
                status="needs_downgrade" if atk.status == "BROKEN" else "partial",
                linked_evidence=[
                    f"redteam.{atk.attack_name}.threshold",
                    "Appendix Table A1 (Adversarial Falsification)",
                ],
                attack_result=atk.to_dict(),
                summary=f"{atk.title} ({atk.status})",
                comment_text=f"Executable falsification `{atk.attack_name}` returned {atk.status}: {atk.summary}",
                response_text=(
                    f"Executable diagnostic `{atk.attack_name}` flagged **{atk.status}** ({atk.summary}). "
                    + (
                        "Claim downgrade and specification revision required."
                        if atk.status == "BROKEN"
                        else "Sensitivity bounds added to Appendix Table A1."
                    )
                ),
            )
        )

    return updated


# ─── Journal-Ready Exporters (Markdown & LaTeX) ─────────────────────────────


def _tex_escape(text: str) -> str:
    out = str(text or "")
    for old, new in (
        ("\\", r"\textbackslash{}"),
        ("&", r"\&"),
        ("%", r"\%"),
        ("$", r"\$"),
        ("#", r"\#"),
        ("_", r"\_"),
        ("{", r"\{"),
        ("}", r"\}"),
        ("^", r"\^{}"),
        ("~", r"\~{}"),
    ):
        out = out.replace(old, new)
    return out


def export_response_markdown(
    comments: Sequence[RefereeComment],
    *,
    manuscript_title: str = "Revised Manuscript",
    venue: str = "Journal Editorial Board",
    report: AdversarialReport | None = None,
    ledger: NumericLedger | None = None,
) -> str:
    """Export a journal-ready ``response_to_referees.md`` point-by-point letter."""
    counts = Counter(c.status for c in comments)
    lines: list[str] = [
        f"# Response to Referees — {manuscript_title}",
        "",
        f"**Target Venue**: {venue}  ",
        f"**Total Comments**: {len(comments)} "
        f"(Addressed: {counts.get('addressed', 0)}, "
        f"Partial: {counts.get('partial', 0)}, "
        f"Needs Downgrade: {counts.get('needs_downgrade', 0)}, "
        f"Open: {counts.get('open', 0)})",
        "",
        "Dear Editor and Anonymous Referees,",
        "",
        "We sincerely thank you for the constructive and thorough evaluation of our manuscript. "
        "Below we provide a summary matrix followed by our point-by-point responses detailing "
        "the empirical diagnostics and manuscript revisions undertaken.",
        "",
    ]

    if report is not None:
        lines.extend(
            [
                "## Adversarial Falsification Overview",
                "",
                f"- **Overall Survival Verdict**: **{report.verdict}**",
                f"- **Claim Downgrade Recommended**: **{'YES' if report.claim_downgrade_recommended else 'NO'}**",
                "",
            ]
        )

    lines.extend(
        [
            "## Summary Matrix of Referee Comments",
            "",
            "| ID | Referee | Category | Severity | Status | Linked Evidence |",
            "|---|---|---|---|---|---|",
        ]
    )
    for c in comments:
        ev = ", ".join(c.linked_evidence) if c.linked_evidence else "—"
        lines.append(
            f"| `{c.id}` | {c.referee} | {c.category} | {c.severity} | **{c.status}** | {ev} |"
        )

    lines.extend(["", "## Point-by-Point Responses", ""])
    for c in comments:
        lines.extend(
            [
                f"### {c.id} ({c.referee} · {c.category} · {c.severity.upper()})",
                "",
                f"> **Referee Comment**: {c.comment_text}",
                "",
                f"**Status**: `{c.status}`",
                "",
            ]
        )
        resp = c.response_text.strip() or (
            "We thank the referee for this insightful comment. We have carefully revised the "
            "manuscript and expanded the empirical appendix to address this point."
        )
        lines.append(f"**Author Response**: {resp}")
        lines.append("")
        if c.linked_evidence:
            lines.append(f"**Linked Evidence**: {', '.join(f'`{e}`' for e in c.linked_evidence)}")
            lines.append("")
        if c.manuscript_changes:
            lines.append(f"**Manuscript Revisions**: {c.manuscript_changes}")
            lines.append("")

    if ledger is not None and "did.main.coef" in ledger:
        lines.extend(
            [
                "---",
                "*Numeric provenance verified against `numeric_ledger.json` "
                "(headline coef = {{emp:did.main.coef}}, SE = {{emp:did.main.se}}).*",
                "",
            ]
        )

    out_md = "\n".join(lines)
    if ledger is not None:
        out_md = render_macros_in_text(out_md, ledger)
    return out_md


def export_response_latex(
    comments: Sequence[RefereeComment],
    *,
    manuscript_title: str = "Revised Manuscript",
    venue: str = "Journal Editorial Board",
    report: AdversarialReport | None = None,
    ledger: NumericLedger | None = None,
) -> str:
    """Export a journal-ready ``response_to_referees.tex`` LaTeX response letter."""
    table_rows: list[str] = []
    for c in comments:
        ev = ", ".join(c.linked_evidence) if c.linked_evidence else "--"
        table_rows.append(
            f"{_tex_escape(c.id)} & {_tex_escape(c.referee)} & {_tex_escape(c.category)} & "
            f"{_tex_escape(c.severity)} & \\textbf{{{_tex_escape(c.status)}}} & {_tex_escape(ev)} \\\\"
        )
    table_body = "\n".join(table_rows) if table_rows else r"\multicolumn{6}{c}{No comments.} \\"

    blocks: list[str] = []
    for c in comments:
        resp = c.response_text.strip() or (
            "We thank the referee for this insightful comment. We have revised the manuscript "
            "and added the corresponding empirical robustness checks to the appendix."
        )
        ev_line = (
            f"\\textbf{{Linked Evidence:}} {_tex_escape(', '.join(c.linked_evidence))}\\\\[4pt]\n"
            if c.linked_evidence
            else ""
        )
        blocks.append(
            f"\\subsection*{{{_tex_escape(c.id)}: {_tex_escape(c.referee)} "
            f"({_tex_escape(c.category)}, {_tex_escape(c.severity.upper())})}}\n"
            f"\\begin{{quote}}\n"
            f"\\textbf{{Referee Comment:}} {_tex_escape(c.comment_text)}\n"
            f"\\end{{quote}}\n"
            f"\\noindent\\textbf{{Status:}} \\texttt{{{_tex_escape(c.status)}}}\\\\[4pt]\n"
            f"{ev_line}"
            f"\\noindent\\textbf{{Author Response:}} {_tex_escape(resp)}\n"
        )

    verdict_note = ""
    if report is not None:
        verdict_note = (
            f"\\noindent\\textbf{{Adversarial Falsification Verdict:}} "
            f"\\textbf{{{_tex_escape(report.verdict)}}} "
            f"(Claim downgrade recommended: {'YES' if report.claim_downgrade_recommended else 'NO'}).\\\\[6pt]\n"
        )

    return "\n".join(
        [
            r"\documentclass[11pt]{article}",
            r"\usepackage[margin=1in]{geometry}",
            r"\usepackage{booktabs}",
            r"\usepackage{longtable}",
            r"\usepackage{hyperref}",
            f"\\title{{Response to Referees: {_tex_escape(manuscript_title)}}}",
            f"\\author{{Submitted to {_tex_escape(venue)}}}",
            r"\date{\today}",
            r"\begin{document}",
            r"\maketitle",
            r"Dear Editor and Anonymous Referees,",
            "",
            r"We thank you for your thoughtful comments. Below we summarize all referee points "
            r"and provide our detailed point-by-point responses.",
            "",
            verdict_note,
            r"\section*{Summary Matrix}",
            r"\begin{table}[htbp]",
            r"\centering",
            r"\begin{tabular}{lllllp{4.2cm}}",
            r"\toprule",
            r"ID & Referee & Category & Severity & Status & Linked Evidence \\",
            r"\midrule",
            table_body,
            r"\bottomrule",
            r"\end{tabular}",
            r"\end{table}",
            "",
            r"\section*{Point-by-Point Responses}",
            *blocks,
            r"\end{document}",
            "",
        ]
    )


def write_rr_bundle(
    comments: Sequence[RefereeComment],
    output_dir: str | Path,
    *,
    manuscript_title: str = "Revised Manuscript",
    venue: str = "Journal Editorial Board",
    report: AdversarialReport | None = None,
    ledger: NumericLedger | None = None,
) -> dict[str, Path]:
    """Write ``response_to_referees.md``, ``response_to_referees.tex``, and ``rr_workbench.json``."""
    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)

    md_path = out / "response_to_referees.md"
    tex_path = out / "response_to_referees.tex"
    json_path = out / "rr_workbench.json"

    md_path.write_text(
        export_response_markdown(
            comments,
            manuscript_title=manuscript_title,
            venue=venue,
            report=report,
            ledger=ledger,
        ),
        encoding="utf-8",
    )
    tex_path.write_text(
        export_response_latex(
            comments,
            manuscript_title=manuscript_title,
            venue=venue,
            report=report,
            ledger=ledger,
        ),
        encoding="utf-8",
    )
    payload = build_rr_workbench_payload(
        comments,
        report=report,
        metadata={"manuscript_title": manuscript_title, "venue": venue},
    )
    json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    return {
        "markdown": md_path,
        "latex": tex_path,
        "json": json_path,
    }


# ─── Studio Interactive R&R Workbench Payload ───────────────────────────────


def build_rr_workbench_payload(
    comments: Sequence[RefereeComment],
    *,
    report: AdversarialReport | None = None,
    metadata: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Build structured JSON payload for Studio's interactive R&R Workbench tab."""
    by_category = {cat: 0 for cat in COMMENT_CATEGORIES}
    by_severity = {sev: 0 for sev in COMMENT_SEVERITIES}
    by_status = {st: 0 for st in COMMENT_STATUSES}

    for c in comments:
        by_category[c.category] = by_category.get(c.category, 0) + 1
        by_severity[c.severity] = by_severity.get(c.severity, 0) + 1
        by_status[c.status] = by_status.get(c.status, 0) + 1

    total = len(comments)
    resolved_count = by_status.get("addressed", 0)
    needs_downgrade = by_status.get("needs_downgrade", 0) > 0 or bool(
        report and report.claim_downgrade_recommended
    )

    return {
        "schema_version": "1.0",
        "metadata": dict(metadata or {}),
        "summary": {
            "total_comments": total,
            "resolved_count": resolved_count,
            "completion_pct": round(100.0 * resolved_count / total, 1) if total else 100.0,
            "by_category": by_category,
            "by_severity": by_severity,
            "by_status": by_status,
            "verdict": report.verdict if report is not None else "UNVERIFIED",
            "claim_downgrade_recommended": needs_downgrade,
            "export_ready": total > 0 and by_status.get("open", 0) == 0 and not needs_downgrade,
        },
        "adversarial_report": report.to_dict() if report is not None else None,
        "comments": [c.to_dict() for c in comments],
    }


class RRWorkbench:
    """Object-oriented Revise & Resubmit (R&R) Workbench facade."""

    def __init__(
        self,
        comments: Sequence[RefereeComment] | None = None,
        *,
        report: AdversarialReport | None = None,
        manuscript_title: str = "",
        venue: str = "",
        ledger: NumericLedger | None = None,
    ) -> None:
        self.comments: list[RefereeComment] = list(comments or [])
        self.report = report
        self.manuscript_title = manuscript_title
        self.venue = venue
        self.ledger = ledger

    @classmethod
    def from_reviewer_json(
        cls,
        data: Mapping[str, Any] | str | Path,
        *,
        manuscript_title: str = "",
        venue: str = "",
        ledger: NumericLedger | None = None,
    ) -> RRWorkbench:
        return cls(
            parse_llm_reviewer_json(data),
            manuscript_title=manuscript_title,
            venue=venue,
            ledger=ledger,
        )

    @classmethod
    def from_markdown(
        cls,
        markdown_text: str | Path,
        *,
        manuscript_title: str = "",
        venue: str = "",
        ledger: NumericLedger | None = None,
    ) -> RRWorkbench:
        if isinstance(markdown_text, Path):
            text = markdown_text.read_text(encoding="utf-8")
        elif isinstance(markdown_text, str) and "\n" not in markdown_text and len(markdown_text) < 1024:
            try:
                p = Path(markdown_text)
                text = p.read_text(encoding="utf-8") if p.is_file() else markdown_text
            except OSError:
                text = markdown_text
        else:
            text = str(markdown_text)
        return cls(
            parse_markdown_referee_report(text),
            manuscript_title=manuscript_title,
            venue=venue,
            ledger=ledger,
        )

    def attach_adversarial(self, report: AdversarialReport) -> list[RefereeComment]:
        self.report = report
        self.comments = attach_adversarial_results(self.comments, report)
        return self.comments

    def to_markdown(self) -> str:
        return export_response_markdown(
            self.comments,
            manuscript_title=self.manuscript_title,
            venue=self.venue,
            report=self.report,
            ledger=self.ledger,
        )

    def to_latex(self) -> str:
        return export_response_latex(
            self.comments,
            manuscript_title=self.manuscript_title,
            venue=self.venue,
            report=self.report,
            ledger=self.ledger,
        )

    def to_payload(self, metadata: Mapping[str, Any] | None = None) -> dict[str, Any]:
        meta = {"manuscript_title": self.manuscript_title, "venue": self.venue}
        if metadata:
            meta.update(metadata)
        return build_rr_workbench_payload(self.comments, report=self.report, metadata=meta)

    def write_bundle(self, output_dir: str | Path) -> dict[str, Path]:
        return write_rr_bundle(
            self.comments,
            output_dir,
            manuscript_title=self.manuscript_title,
            venue=self.venue,
            report=self.report,
            ledger=self.ledger,
        )
