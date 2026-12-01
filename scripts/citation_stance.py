"""Citation Stance Classifier.

Classifies academic citations by their rhetorical stance:
- SUPPORT: Citation explicitly supports the paper's claims
- CONTRAST: Citation offers contrasting or competing views
- NEUTRAL: Citation is neutrally discussed
- MENTION: Citation is a passing reference

Uses clause-aware weighted bilingual (EN/ZH) cue scoring instead of brittle
first-match regex short-circuiting, and supports optional claim-vs-abstract
consistency auditing via ``CitationVerifier.audit_claim_support()``.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class CitationStance(Enum):
    """Citation stance types."""

    SUPPORT = "support"           # Supports the paper's argument
    CONTRAST = "contrast"         # Offers contrasting view
    NEUTRAL = "neutral"           # Neutral reference
    MENTION = "mention"           # Just mentioned


@dataclass
class CitationContext:
    """Context around a citation."""

    citation_marker: str          # e.g., "Smith et al. (2020)"
    surrounding_text: str         # Text before and after citation
    section: str = ""             # Section where citation appears
    claim: str = ""               # Claim being supported/challenged
    abstract: str = ""            # Optional cited paper abstract for consistency check


@dataclass
class CitationAnalysis:
    """Analysis of a single citation."""

    marker: str
    stance: CitationStance
    confidence: float             # 0.0 - 1.0
    reasoning: str
    related_claims: list[str] = field(default_factory=list)
    claim_audit: dict[str, Any] | None = None


# ─── Stance Detection Patterns (Weighted, Bilingual EN + ZH) ───────────────────


class StanceDetector:
    """Detects citation stance using clause-aware weighted bilingual cue scoring."""

    # Strong explicit support cues (weight 1.0)
    SUPPORT_PATTERNS: list[tuple[str, float]] = [
        (r"支持(?:了|着|的|本文|我们)", 1.0),
        (r"证实(?:了|着|的|表明|本文)?", 1.0),
        (r"证明(?:了|着|的|本文)?", 1.0),
        (r"佐证(?:了)?|印证(?:了)?", 1.0),
        (r"符合(?:了|着|的|本文)", 0.9),
        (r"与[^，。；]{0,25}(?:结论|发现|结果|观点)?一致", 1.0),
        (r"同样(?:表明|发现|指出|证实)", 0.9),
        (r"正如[^，。；]{0,25}所(?:示|说|表明|指出)", 0.9),
        (r"\bconsistent\s+with\b", 1.0),
        (r"\bin\s+line\s+with\b", 0.95),
        (r"\balign(?:s|ed|ing)?\s+with\b", 0.95),
        (r"\bcorroborat(?:e|es|ed|ing)\b", 1.0),
        (r"\bsupport(?:s|ed|ing)?\s+(?:the|our|this|these|prior)\b", 1.0),
        (r"\bconfirm(?:s|ed|ing)?\s+(?:the|our|this|these|that)\b", 1.0),
        (r"\bvalidat(?:e|es|ed|ing)\s+(?:the|our|this|these)\b", 1.0),
        (r"\bprovide(?:s|d)?\s+(?:strong\s+|empirical\s+)?evidence\s+(?:for|supporting)\b", 1.0),
        (r"\bdemonstrat(?:e|es|ed|ing)\s+that\b", 0.75),
        (r"\bas\s+shown\s+(?:in|by)\b", 0.75),
        (r"\bshow(?:s|ed)?\s+that\b", 0.65),
        (r"\bfound\s+that\b", 0.60),
    ]

    # Strong explicit contrast cues (weight 1.0) — NO bare "while" or "但" or "然而?"
    CONTRAST_PATTERNS: list[tuple[str, float]] = [
        (r"与[^，。；]{0,25}(?:结论|发现|结果|观点)?(?:不同|相反|相悖|不一致)", 1.1),
        (r"不同于[^，。；]{1,25}", 1.0),
        (r"相反(?:地)?[，,]", 1.0),
        (r"质疑(?:了|着|的)?", 1.0),
        (r"挑战(?:了|着|的)", 1.0),
        (r"反驳(?:了|着|的)?", 1.1),
        (r"否定(?:了|着|的)", 1.0),
        (r"未能复现|无法复现", 1.1),
        (r"\bcontrast(?:s|ed|ing)?\s+with\b", 1.1),
        (r"\bin\s+contrast\s+(?:to|with)\b", 1.1),
        (r"\bcontradict(?:s|ed|ing)?\b", 1.15),
        (r"\brefut(?:e|es|ed|ing)\b", 1.15),
        (r"\bchalleng(?:e|es|ed|ing)\s+(?:the|our|this|prior)\b", 1.05),
        (r"\bdisput(?:e|es|ed|ing)\b", 1.05),
        (r"\bdiffer(?:s|ed|ing)?\s+from\b", 1.0),
        (r"\bcontrary\s+to\b", 1.1),
        (r"\binconsistent\s+with\b", 1.1),
        (r"\boppos(?:e|es|ed|ing)\b", 1.0),
        (r"\bagainst\s+the\s+view\b", 1.0),
        (r"\bfail(?:s|ed)?\s+to\s+(?:replicate|confirm|support)\b", 1.1),
        (r"\bcast(?:s)?\s+doubt\s+on\b", 1.0),
    ]

    # Weak discourse connectives (low weight; NEVER short-circuit to CONTRAST alone)
    WEAK_CONTRAST_CONNECTIVES: list[tuple[str, float]] = [
        (r"\bhowever\b", 0.35),
        (r"\bwhereas\b", 0.30),
        (r"\balthough\b", 0.25),
        (r"然而(?![后])", 0.35),
        (r"但是", 0.30),
    ]

    # Neutral analytical cues
    NEUTRAL_PATTERNS: list[tuple[str, float]] = [
        (r"讨论(?:了|着|的|过)", 0.75),
        (r"分析(?:了|着|的|过)", 0.75),
        (r"研究(?:了|着|的|过)", 0.70),
        (r"考察(?:了|着|的|过)", 0.75),
        (r"探讨(?:了|着|的|过)", 0.75),
        (r"提出(?:了|着|的|过)", 0.70),
        (r"指出(?:了|着|的|过)", 0.65),
        (r"采用[^，。；]{0,20}方法|借鉴[^，。；]{0,20}做法", 0.75),
        (r"\bdiscuss(?:es|ed|ing)?\s+(?:the|how)\b", 0.75),
        (r"\banalyz(?:e|es|ed|ing)?\s+(?:the|how)\b", 0.75),
        (r"\bexamin(?:e|es|ed|ing)\s+(?:the|how)\b", 0.75),
        (r"\bstud(?:y|ies|ied|ying)\s+(?:the|how)\b", 0.70),
        (r"\bpropos(?:e|es|ed|ing)?\s+(?:the|a)\b", 0.70),
        (r"\bsuggest(?:s|ed|ing)?\s+(?:the|a)\b", 0.65),
        (r"\binvestigat(?:e|es|ed|ing)\s+(?:the|how)\b", 0.75),
    ]

    # Passing mention cues
    MENTION_PATTERNS: list[tuple[str, float]] = [
        (r"参见", 0.85),
        (r"详见", 0.85),
        (r"参考[^，。；]{0,15}", 0.75),
        (r"如[^，。；]{0,20}所示", 0.75),
        (r"\bsee\s+also\b", 0.90),
        (r"\bcf\.", 0.90),
        (r"\bfor\s+a\s+(?:review|survey)\s*,?\s*see\b", 0.90),
        (r"\bcompare\s+with\b", 0.70),
        (r"\bsee\s+(?:Figure|Table|Appendix)\b", 0.85),
    ]

    def __init__(self):
        self.support_re = [(re.compile(p, re.IGNORECASE), w) for p, w in self.SUPPORT_PATTERNS]
        self.contrast_re = [(re.compile(p, re.IGNORECASE), w) for p, w in self.CONTRAST_PATTERNS]
        self.weak_contrast_re = [(re.compile(p, re.IGNORECASE), w) for p, w in self.WEAK_CONTRAST_CONNECTIVES]
        self.neutral_re = [(re.compile(p, re.IGNORECASE), w) for p, w in self.NEUTRAL_PATTERNS]
        self.mention_re = [(re.compile(p, re.IGNORECASE), w) for p, w in self.MENTION_PATTERNS]

    def _split_local_and_distant(self, text: str, marker: str) -> tuple[str, str]:
        """Split text into the local clause containing ``marker`` and the remaining clauses."""
        clauses = [c.strip() for c in re.split(r"[。；;!！?？\n]+|(?<=\.)\s+", text) if c.strip()]
        if not clauses:
            return text, ""

        local_parts: list[str] = []
        distant_parts: list[str] = []
        marker_clean = (marker or "").strip()

        for clause in clauses:
            if marker_clean and marker_clean in clause:
                # Further split by comma/semicolon to isolate the exact sub-clause
                subclauses = [s.strip() for s in re.split(r"[,，;；]", clause) if s.strip()]
                for sub in subclauses:
                    if marker_clean in sub:
                        local_parts.append(sub)
                    else:
                        distant_parts.append(sub)
            else:
                distant_parts.append(clause)

        if not local_parts:
            return text, ""
        return " ".join(local_parts), " ".join(distant_parts)

    def _score_bucket(
        self,
        patterns: list[tuple[re.Pattern[str], float]],
        local_text: str,
        distant_text: str,
    ) -> tuple[float, list[str]]:
        """Score a stance bucket with higher weight on local-clause matches."""
        total = 0.0
        hits: list[str] = []
        for pat, weight in patterns:
            if pat.search(local_text):
                total += weight * 1.5
                hits.append(f"local:{pat.pattern[:28]}")
            elif distant_text and pat.search(distant_text):
                total += weight * 0.55
                hits.append(f"distant:{pat.pattern[:28]}")
        return total, hits

    def detect(self, context: CitationContext) -> CitationAnalysis:
        """Detect the stance of a citation using weighted multi-cue scoring."""
        text = (context.surrounding_text or "").strip()
        local_text, distant_text = self._split_local_and_distant(text, context.citation_marker)

        sup_score, sup_hits = self._score_bucket(self.support_re, local_text, distant_text)
        con_score, con_hits = self._score_bucket(self.contrast_re, local_text, distant_text)
        neu_score, neu_hits = self._score_bucket(self.neutral_re, local_text, distant_text)
        men_score, men_hits = self._score_bucket(self.mention_re, local_text, distant_text)

        # Weak connectives only bolster contrast slightly; they NEVER turn a
        # neutral/concessive sentence with no strong contrast verb into high-confidence CONTRAST.
        weak_score, weak_hits = self._score_bucket(self.weak_contrast_re, local_text, distant_text)
        if con_score > 0:
            con_score += weak_score
            con_hits.extend(weak_hits)
        elif sup_score == 0 and neu_score == 0 and men_score == 0 and weak_score > 0:
            # Weak discourse connective alone (e.g. "However, Smith (2020)...") stays low-confidence contrast
            con_score = min(0.45, weak_score)
            con_hits.extend(weak_hits)

        scores = {
            CitationStance.SUPPORT: (sup_score, sup_hits),
            CitationStance.CONTRAST: (con_score, con_hits),
            CitationStance.NEUTRAL: (neu_score, neu_hits),
            CitationStance.MENTION: (men_score, men_hits),
        }

        ranked = sorted(scores.items(), key=lambda kv: kv[1][0], reverse=True)
        best_stance, (best_score, best_hits) = ranked[0]
        runner_up_score = ranked[1][1][0]

        if best_score <= 0.0:
            analysis = CitationAnalysis(
                marker=context.citation_marker,
                stance=CitationStance.NEUTRAL,
                confidence=0.50,
                reasoning="No explicit stance cue found; defaulting to neutral.",
            )
        else:
            margin = max(0.0, best_score - runner_up_score)
            # Calibrated confidence in [0.55, 0.95]
            raw_conf = 0.52 + 0.22 * min(best_score, 1.5) + 0.12 * min(margin, 1.0)
            if best_stance == CitationStance.CONTRAST and not any(
                not h.endswith(p[:28])
                for h in best_hits
                for p, _ in self.WEAK_CONTRAST_CONNECTIVES
            ):
                raw_conf = min(raw_conf, 0.60)
            confidence = round(min(0.95, max(0.55, raw_conf)), 4)
            analysis = CitationAnalysis(
                marker=context.citation_marker,
                stance=best_stance,
                confidence=confidence,
                reasoning=(
                    f"Matched {best_stance.value} cues ({', '.join(best_hits[:3])}); "
                    f"score={best_score:.2f} vs runner_up={runner_up_score:.2f}"
                ),
            )

        # Optional abstract-claim consistency check
        if context.abstract:
            self._attach_abstract_audit(context, analysis)

        return analysis

    def _attach_abstract_audit(self, context: CitationContext, analysis: CitationAnalysis) -> None:
        """Run optional claim-vs-abstract consistency audit when abstract is available."""
        try:
            from scripts.core.citation_verifier import CitationVerifier

            verifier = CitationVerifier()
            claim_text = context.claim or context.surrounding_text
            audit = verifier.audit_claim_support(claim_text, context.abstract)
            abstract_mismatch = (
                analysis.stance == CitationStance.SUPPORT and audit.verdict == "CONTRADICTED"
            )
            analysis.claim_audit = {
                "verdict": audit.verdict,
                "confidence": audit.confidence,
                "overlap_score": audit.overlap_score,
                "claim_polarity": audit.claim_polarity,
                "abstract_polarity": audit.abstract_polarity,
                "reasoning": audit.reasoning,
                "abstract_mismatch": abstract_mismatch,
            }
            if abstract_mismatch:
                analysis.confidence = min(analysis.confidence, 0.55)
                analysis.reasoning += (
                    f" [WARNING: Cited as SUPPORT but abstract CONTRADICTS claim: {audit.reasoning}]"
                )
        except Exception as e:
            logger.warning("Abstract consistency audit failed for %s: %s", context.citation_marker, e)


# ─── Citation Extractor ────────────────────────────────────────────────────────


class CitationExtractor:
    """Extracts citations from text."""

    CITATION_PATTERNS = [
        r"([A-Z][a-z]+(?:\s+(?:et\s+al\.|and\s+[A-Z][a-z]+))?(?:\s+(?:et\s+al\.))?)\s*\(\d{4}[a-z]?\)",
        r"\[\d+(?:,\s*\d+)*\]",
        r"([A-Z][a-z]+(?:\s+(?:et\s+al\.))?)\s*\(\d{4}[a-z]?\)",
    ]

    def __init__(self):
        self.citation_re = re.compile(
            r"\([A-Z][a-z]+.*?\d{4}[a-z]?\)|"  # (Author, Year)
            r"[A-Z][a-z]+(?:\s+(?:et\s+al\.|and\s+[A-Z][a-z]+))?\s*\(\d{4}[a-z]?\)|"  # Author (Year)
            r"\[\d+(?:,\s*\d+)*\]|"  # [1] or [1,2,3]
            r"\d+\(\d{4}[a-z]?\)|"  # 1(2020)
            r"[\u4e00-\u9fff]{2,4}(?:等)?\s*[（(]\d{4}[a-z]?[）)]",  # Chinese Author (Year)
            re.MULTILINE,
        )

    def extract_citations(self, text: str, context_window: int = 120) -> list[CitationContext]:
        """Extract all citations with surrounding context."""
        citations: list[CitationContext] = []

        for match in self.citation_re.finditer(text):
            marker = match.group(0)
            start = max(0, match.start() - context_window)
            end = min(len(text), match.end() + context_window)
            surrounding = text[start:end]

            citations.append(
                CitationContext(
                    citation_marker=marker,
                    surrounding_text=surrounding,
                )
            )

        return citations

    def extract_unique_markers(self, text: str) -> list[str]:
        """Extract unique citation markers."""
        markers = {match.group(0) for match in self.citation_re.finditer(text)}
        return sorted(markers)


# ─── Citation Stance Classifier ────────────────────────────────────────────────


class CitationStanceClassifier:
    """Classifier for citation stance with optional LLM fallback and abstract auditing."""

    def __init__(self, gateway=None):
        self.gateway = gateway
        self.detector = StanceDetector()
        self.extractor = CitationExtractor()

    def classify_citations(
        self,
        text: str,
        use_llm_fallback: bool = True,
        abstracts: dict[str, str] | None = None,
    ) -> list[CitationAnalysis]:
        """Classify all citations in ``text``."""
        contexts = self.extractor.extract_citations(text)
        analyses: list[CitationAnalysis] = []

        for context in contexts:
            if abstracts and context.citation_marker in abstracts:
                context.abstract = abstracts[context.citation_marker]

            analysis = self.detector.detect(context)

            if analysis.confidence < 0.7 and use_llm_fallback and self.gateway:
                llm_analysis = self._llm_classify(context)
                if llm_analysis:
                    if context.abstract and llm_analysis.claim_audit is None:
                        self.detector._attach_abstract_audit(context, llm_analysis)
                    analyses.append(llm_analysis)
                else:
                    analyses.append(analysis)
            else:
                analyses.append(analysis)

        return analyses

    def _llm_classify(self, context: CitationContext) -> CitationAnalysis | None:
        """Use LLM to classify citation stance."""
        if not self.gateway:
            return None

        prompt = f"""分析以下学术引用句子的立场：

引用: {context.citation_marker}
上下文: {context.surrounding_text}

判断立场：
- support: 引用支持了论文的观点
- contrast: 引用提供了对比或质疑
- neutral: 引用是中性讨论
- mention: 引用只是附带提及

请以JSON格式输出：
{{"stance": "support|contrast|neutral|mention", "confidence": 0.0-1.0, "reasoning": "理由"}}"""

        try:
            result = self.gateway.generate(prompt, task_hint="academic_review")
            json_match = re.search(r"\{.*\}", result.response, re.DOTALL)
            if json_match:
                data = json.loads(json_match.group())
                return CitationAnalysis(
                    marker=context.citation_marker,
                    stance=CitationStance(data.get("stance", "neutral")),
                    confidence=float(data.get("confidence", 0.5)),
                    reasoning=str(data.get("reasoning", "")),
                )
        except Exception as e:
            logger.error("LLM classification failed: %s", e)

        return None

    def generate_report(self, analyses: list[CitationAnalysis]) -> str:
        """Generate a human-readable report."""
        lines = ["# 引用立场分析报告\n"]
        total = len(analyses)
        if total == 0:
            lines.append("**总引用数**: 0")
            return "\n".join(lines)

        counts = {
            CitationStance.SUPPORT: 0,
            CitationStance.CONTRAST: 0,
            CitationStance.NEUTRAL: 0,
            CitationStance.MENTION: 0,
        }

        for a in analyses:
            counts[a.stance] += 1

        lines.append(f"**总引用数**: {total}")
        lines.append(f"- 支持性引用: {counts[CitationStance.SUPPORT]} ({counts[CitationStance.SUPPORT] / total * 100:.0f}%)")
        lines.append(f"- 对比性引用: {counts[CitationStance.CONTRAST]} ({counts[CitationStance.CONTRAST] / total * 100:.0f}%)")
        lines.append(f"- 中性引用: {counts[CitationStance.NEUTRAL]} ({counts[CitationStance.NEUTRAL] / total * 100:.0f}%)")
        lines.append(f"- 提及性引用: {counts[CitationStance.MENTION]} ({counts[CitationStance.MENTION] / total * 100:.0f}%)")
        lines.append("")

        lines.append("## 详细分析\n")

        stance_names = {
            CitationStance.SUPPORT: "支持性引用",
            CitationStance.CONTRAST: "对比性引用",
            CitationStance.NEUTRAL: "中性引用",
            CitationStance.MENTION: "提及性引用",
        }

        for stance in [
            CitationStance.SUPPORT,
            CitationStance.CONTRAST,
            CitationStance.NEUTRAL,
            CitationStance.MENTION,
        ]:
            relevant = [a for a in analyses if a.stance == stance]
            if relevant:
                lines.append(f"### {stance_names[stance]}\n")
                for a in relevant[:5]:
                    lines.append(f"- **{a.marker}**: {a.reasoning}")
                lines.append("")

        return "\n".join(lines)


# ─── CLI Interface ──────────────────────────────────────────────────────────────


def main():
    """CLI interface for citation stance classifier."""
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Citation Stance Classifier")
    parser.add_argument("--text", type=str, help="Text to analyze")
    parser.add_argument("--file", type=str, help="File to analyze")
    parser.add_argument("--format", choices=["text", "json"], default="text")
    args = parser.parse_args()

    if args.text:
        text = args.text
    elif args.file:
        text = Path(args.file).read_text(encoding="utf-8")
    else:
        print("Please provide --text or --file")
        return

    classifier = CitationStanceClassifier()
    analyses = classifier.classify_citations(text)

    if args.format == "json":
        print(
            json.dumps(
                [
                    {
                        "marker": a.marker,
                        "stance": a.stance.value,
                        "confidence": a.confidence,
                        "reasoning": a.reasoning,
                        "claim_audit": a.claim_audit,
                    }
                    for a in analyses
                ],
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(classifier.generate_report(analyses))


if __name__ == "__main__":
    main()
