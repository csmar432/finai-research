"""CitationVerifier — Verifiable Claim-Evidence-Citation Auditor.

Verifies academic citations against external registries (CrossRef → OpenAlex →
Semantic Scholar cascade), rejects DOI hijacking / metadata mismatches, detects
retractions and NBER/working-paper supersession, audits claim-vs-abstract
entailment (bilingual EN/ZH), and exports structured provenance records.

Fail-closed policy:
- Network/API failures and unverified regex-only free-text citations NEVER
  return ``valid=True``. They return ``valid=False, verified=False,
  status="unverified"``.
- DOI metadata mismatches return ``valid=False, status="DOI_MISMATCH_HIJACK"``.
- Retracted works return ``valid=False, is_retracted=True, status="RETRACTED"``.

Usage:
    verifier = CitationVerifier()
    result = verifier.verify({"doi": "10.1234/example", "title": "Paper Title"})
    audit = verifier.audit_claim_support("Carbon trading increases green patents.", abstract)
"""

from __future__ import annotations

__all__ = [
    "CitationCheckResult",
    "CitationVerifier",
    "main",
]

import difflib
import hashlib
import json
import logging
import re
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

SEMANTIC_SCHOLAR_API = "https://api.semanticscholar.org/graph/v1/paper/{paper_id}"
CROSSREF_API = "https://api.crossref.org/works/{doi}"
OPENALEX_DOI_API = "https://api.openalex.org/works/https://doi.org/{doi}"
OPENALEX_SEARCH_API = "https://api.openalex.org/works"
CROSSREF_SEARCH_API = "https://api.crossref.org/works"
SEMANTIC_SCHOLAR_SEARCH_API = "https://api.semanticscholar.org/graph/v1/paper/search"

_USER_AGENT = "FinAI-CitationAuditor/0.5 (mailto:research@finai.local)"

# ── Stopwords & Polarity Lexicons (Bilingual EN + ZH) ─────────────────────────

_EN_STOPWORDS = frozenset({
    "the", "a", "an", "and", "or", "but", "in", "on", "at", "to", "for", "of",
    "with", "by", "from", "as", "is", "are", "was", "were", "be", "been",
    "being", "this", "that", "these", "those", "it", "its", "we", "our",
    "they", "their", "have", "has", "had", "do", "does", "did", "will",
    "would", "could", "should", "may", "might", "can", "into", "about",
    "over", "under", "between", "through", "during", "after", "before",
    "using", "used", "use", "study", "paper", "research", "results", "find",
    "finds", "found", "show", "shows", "showed", "shown", "et", "al", "also",
    "than", "more", "most", "such", "other", "which", "who", "when", "where",
    "while", "how", "what", "not", "no", "nor", "only", "both", "each",
    "very", "much", "many", "some", "any", "all", "based", "data", "sample",
    "model", "models", "analysis", "evidence", "effect", "effects", "impact",
    "impacts", "examine", "examines", "investigate", "investigates",
})

_ZH_STOPWORDS = frozenset({
    "的", "了", "在", "是", "和", "与", "对", "中", "为", "以", "及", "等",
    "本文", "研究", "表明", "发现", "结果", "显示", "分析", "数据", "样本",
    "模型", "通过", "基于", "采用", "利用", "进行", "具有", "存在", "影响",
    "效应", "关系", "机制", "问题", "方法", "理论", "实证", "检验", "估计",
    "作者", "指出", "认为", "提出", "探讨", "考察", "评估", "进一步",
})

_NULL_POLARITY_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\bno\s+(?:statistically\s+)?significant\b",
        r"\bno\s+(?:robust\s+|clear\s+|consistent\s+|empirical\s+)?evidence\b",
        r"\b(?:does|do|did)\s+not\s+(?:significantly\s+)?(?:increase|improve|boost|promote|raise|reduce|decrease|lower|affect|impact|cause|lead|have)\b",
        r"\bfail(?:s|ed)?\s+to\s+(?:find|confirm|support|increase|improve|reduce|show)\b",
        r"\b(?:statistically\s+)?insignificant\b",
        r"\b(?:null|zero|no)\s+(?:causal\s+|net\s+|measurable\s+)?(?:effect|impact|relationship|association)\b",
        r"\bnot\s+statistically\s+significant\b",
        r"\blittle\s+(?:or\s+no\s+)?evidence\b",
        r"无显著",
        r"没有显著",
        r"不显著",
        r"并未(?:显著)?(?:促进|提高|提升|增加|抑制|降低|减少|改善|影响)",
        r"未能(?:显著)?(?:促进|提高|提升|增加|抑制|降低|减少|改善)",
        r"没有发现(?:显著)?",
        r"不存在显著",
        r"无明显(?:促进|抑制|提高|降低|影响|效应)",
        r"零效应",
    )
]

_POSITIVE_POLARITY_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\b(?:significantly\s+)?(?:increase|increases|increased|increasing)\b",
        r"\b(?:significantly\s+)?(?:improve|improves|improved|improving)\b",
        r"\b(?:significantly\s+)?(?:boost|boosts|boosted|boosting)\b",
        r"\b(?:significantly\s+)?(?:promote|promotes|promoted|promoting)\b",
        r"\b(?:significantly\s+)?(?:enhance|enhances|enhanced|enhancing)\b",
        r"\b(?:significantly\s+)?(?:stimulate|stimulates|stimulated)\b",
        r"\b(?:significantly\s+)?(?:spur|spurs|spurred|accelerate|accelerates|accelerated)\b",
        r"\b(?:significantly\s+)?(?:raise|raises|raised|higher|expand|expands|expanded)\b",
        r"\b(?:significant\s+)?positive(?:ly)?\s+(?:effect|impact|association|relationship|correlation|influence|return|shock|link)\b",
        r"\bpositively\s+(?:affects?|impacts?|associated|correlated|related|influences?)\b",
        r"显著促进",
        r"显著提高",
        r"显著提升",
        r"显著增加",
        r"显著增强",
        r"显著正向",
        r"正向(?:影响|效应|作用|促进|冲击)",
        r"正相关",
        r"促进(?:了|企业|绿色|技术|创新|增长)",
        r"提高(?:了|企业|全要素|效率|水平)",
        r"提升(?:了|企业|全要素|效率|水平)",
        r"推动(?:了|企业|绿色|创新)",
        r"激励(?:了|企业|创新)",
    )
]

_NEGATIVE_POLARITY_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\b(?:significantly\s+)?(?:decrease|decreases|decreased|decreasing)\b",
        r"\b(?:significantly\s+)?(?:reduce|reduces|reduced|reducing)\b",
        r"\b(?:significantly\s+)?(?:decline|declines|declined|declining)\b",
        r"\b(?:significantly\s+)?(?:inhibit|inhibits|inhibited|inhibiting)\b",
        r"\b(?:significantly\s+)?(?:hinder|hinders|hindered|hindering)\b",
        r"\b(?:significantly\s+)?(?:harm|harms|harmed|harming|hurt|hurts)\b",
        r"\b(?:significantly\s+)?(?:suppress|suppresses|suppressed|depress|depresses|depressed)\b",
        r"\b(?:significantly\s+)?(?:crowd(?:s|ed|ing)?\s+out)\b",
        r"\b(?:significantly\s+)?(?:lower|lowers|lowered|deteriorate|deteriorates|deteriorated)\b",
        r"\b(?:significant\s+)?negative(?:ly)?\s+(?:effect|impact|association|relationship|correlation|influence|return|shock|link)\b",
        r"\bnegatively\s+(?:affects?|impacts?|associated|correlated|related|influences?)\b",
        r"显著抑制",
        r"显著降低",
        r"显著减少",
        r"显著下降",
        r"显著负向",
        r"负向(?:影响|效应|作用|冲击)",
        r"负相关",
        r"抑制(?:了|企业|绿色|技术|创新|投资)",
        r"挤出(?:了|效应|企业|研发|投资)",
        r"阻碍(?:了|企业|创新|增长)",
        r"恶化(?:了|企业|融资|绩效)",
        r"削弱(?:了|企业|竞争力)",
    )
]

_OVERCLAIM_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\b(?:proves?\s+(?:conclusively|definitively|universally)|always\s+(?:causes?|leads?|increases?)|universally|in\s+all\s+countries|completely\s+eliminates?)\b",
        r"彻底消除|在所有国家均|普遍证明了|绝对导致|必然引起",
    )
]

_HEDGED_ABSTRACT_PATTERNS = [
    re.compile(p, re.IGNORECASE)
    for p in (
        r"\b(?:mixed\s+evidence|tentative|suggestive|only\s+in|limited\s+to|correlational|inconclusive|heterogeneous\s+across)\b",
        r"仅在|尚无定论|存在异质性|部分样本|初步证据|相关性",
    )
]

_NBER_OR_WP_HINTS = (
    "nber",
    "national bureau of economic research",
    "working paper",
    "ssrn",
    "cepr discussion paper",
    "iza discussion paper",
    "arxiv",
)


# ── Result Dataclasses ────────────────────────────────────────────────────────


@dataclass
class CitationCheckResult:
    valid: bool          # True only when verified AND not hijacked/retracted
    verified: bool       # Was the citation found in external APIs
    score: float         # Similarity / match score (0-1)
    source: str          # Where it was verified ("crossref", "openalex", "semantic_scholar", "unverified", "none")
    title: str | None = None
    authors: str | None = None
    year: int | None = None
    message: str = ""
    status: str = ""     # "verified", "unverified", "DOI_MISMATCH_HIJACK", "RETRACTED", "SUPERSEDED_WP", "invalid"
    doi: str | None = None
    abstract: str | None = None
    venue: str | None = None
    citation_count: int = 0
    is_retracted: bool = False
    retraction_reason: str | None = None
    superseded_by: dict[str, Any] | None = None
    flags: list[str] = field(default_factory=list)
    raw_api_response: dict[str, Any] = field(default_factory=dict)

    @property
    def matched_title(self) -> str | None:
        """Backward-compatible alias for ``title``."""
        return self.title

    @property
    def matched_year(self) -> int | None:
        """Backward-compatible alias for ``year``."""
        return self.year

    @property
    def levenshtein_score(self) -> float:
        """Backward-compatible alias for ``score``."""
        return float(self.score)

    @property
    def confidence(self) -> float:
        """Backward-compatible confidence score in [0, 1]."""
        return round(float(self.score), 4)

    def get(self, key: str, default: Any = None) -> Any:
        """Dict-style field accessor for backward compatibility with dict callers."""
        alias_map = {
            "matched_title": self.title,
            "matched_year": self.year,
            "levenshtein_score": float(self.score),
            "confidence": self.confidence,
        }
        if key in alias_map:
            val = alias_map[key]
            return default if val is None else val
        if hasattr(self, key):
            val = getattr(self, key)
            return default if val is None else val
        return default

    def to_dict(self) -> dict[str, Any]:
        """Serialize result to a plain dictionary."""
        return {
            "valid": self.valid,
            "verified": self.verified,
            "score": self.score,
            "confidence": self.confidence,
            "levenshtein_score": self.levenshtein_score,
            "source": self.source,
            "status": self.status,
            "title": self.title,
            "matched_title": self.title,
            "authors": self.authors,
            "year": self.year,
            "matched_year": self.year,
            "doi": self.doi,
            "abstract": self.abstract,
            "venue": self.venue,
            "citation_count": self.citation_count,
            "is_retracted": self.is_retracted,
            "retraction_reason": self.retraction_reason,
            "superseded_by": self.superseded_by,
            "flags": list(self.flags),
            "message": self.message,
        }


@dataclass
class ClaimAuditResult:
    """Result of auditing whether an abstract entails a cited claim."""

    verdict: str               # "SUPPORTED" | "CONTRADICTED" | "UNSUPPORTED_OVERCLAIM"
    confidence: float          # 0.0 - 1.0
    overlap_score: float       # 0.0 - 1.0
    claim_polarity: str        # "positive" | "negative" | "null" | "neutral"
    abstract_polarity: str     # "positive" | "negative" | "null" | "neutral"
    reasoning: str
    matched_terms: list[str] = field(default_factory=list)


@dataclass
class CitationContextResult:
    """Result of verifying a citation sentence against the cited paper's abstract."""

    is_accurate: bool
    verdict: str               # "SUPPORTED" | "CONTRADICTED" | "UNSUPPORTED_OVERCLAIM"
    issue_type: str            # "" | "contradicted" | "unsupported_overclaim" | "missing_abstract"
    confidence: float
    reasoning: str
    overlap_score: float = 0.0


@dataclass
class CitationIntentResult:
    """Result of classifying a citation sentence's rhetorical intent."""

    intent: str                # "support" | "contrast" | "method" | "background" | "mention"
    confidence: float
    reasoning: str


@dataclass
class CitationFreshnessResult:
    """Result of scoring citation recency / seminal status."""

    freshness_score: float     # 0.0 - 1.0
    age_years: int
    is_classic: bool
    reasoning: str


# ── Utility Helpers ───────────────────────────────────────────────────────────


def _strip_jats_xml(text: str | None) -> str:
    """Remove JATS/HTML tags often embedded in CrossRef abstracts."""
    if not text:
        return ""
    cleaned = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", cleaned).strip()


def _reconstruct_openalex_abstract(inverted_index: dict[str, list[int]] | None) -> str:
    """Reconstruct plain-text abstract from OpenAlex ``abstract_inverted_index``."""
    if not inverted_index or not isinstance(inverted_index, dict):
        return ""
    positions: dict[int, str] = {}
    for word, idxs in inverted_index.items():
        if not isinstance(idxs, list):
            continue
        for pos in idxs:
            if isinstance(pos, int) and pos >= 0:
                positions[pos] = str(word)
    if not positions:
        return ""
    max_pos = max(positions)
    tokens = [positions.get(i, "") for i in range(max_pos + 1)]
    return re.sub(r"\s+", " ", " ".join(t for t in tokens if t)).strip()


def _normalize_text(text: str) -> str:
    """Lowercase and strip punctuation while preserving EN alphanumerics and CJK."""
    lowered = text.lower().strip()
    cleaned = re.sub(r"[^\w\u4e00-\u9fff\s]", " ", lowered)
    return re.sub(r"\s+", " ", cleaned).strip()


def _title_similarity(title_a: str | None, title_b: str | None) -> float:
    """Compute combined sequence + token Jaccard similarity in [0, 1]."""
    if not title_a or not title_b:
        return 0.0
    na = _normalize_text(title_a)
    nb = _normalize_text(title_b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    seq_ratio = difflib.SequenceMatcher(None, na, nb).ratio()

    # For CJK titles without spaces, use character bigrams; for EN, use word tokens.
    has_cjk = bool(re.search(r"[\u4e00-\u9fff]", na + nb))
    if has_cjk:
        ca = na.replace(" ", "")
        cb = nb.replace(" ", "")
        ta = {ca[i:i + 2] for i in range(max(1, len(ca) - 1))}
        tb = {cb[i:i + 2] for i in range(max(1, len(cb) - 1))}
    else:
        ta = {w for w in na.split() if len(w) > 1}
        tb = {w for w in nb.split() if len(w) > 1}

    jaccard = len(ta & tb) / len(ta | tb) if (ta and tb) else 0.0
    return round(0.6 * seq_ratio + 0.4 * jaccard, 4)


def _extract_surnames(authors: list[str] | str | None) -> set[str]:
    """Extract normalized author surnames (supports EN and ZH names)."""
    if not authors:
        return set()
    items: list[str] = []
    if isinstance(authors, str):
        raw = re.sub(r"\bet\s+al\.?", "", authors, flags=re.IGNORECASE)
        raw = re.sub(r"\band\b|&|等|、", ",", raw, flags=re.IGNORECASE)
        items = [part.strip() for part in raw.split(",") if part.strip()]
    elif isinstance(authors, list):
        for entry in authors:
            if isinstance(entry, dict):
                fam = entry.get("family") or entry.get("name") or ""
                if fam:
                    items.append(str(fam))
            elif isinstance(entry, str):
                cleaned = re.sub(r"\bet\s+al\.?", "", entry, flags=re.IGNORECASE).strip()
                if cleaned:
                    items.append(cleaned)

    surnames: set[str] = set()
    for name in items:
        # Chinese full name
        zh_matches = re.findall(r"[\u4e00-\u9fff]{2,4}", name)
        if zh_matches:
            for zh in zh_matches:
                surnames.add(zh)
            continue
        # English name: take longest/last token with >=2 letters
        tokens = [t.lower() for t in re.findall(r"[A-Za-z]{2,}", name)]
        if tokens:
            surnames.add(tokens[-1])
            if len(tokens) >= 2:
                # Also add first token in case "Surname, F." was split
                surnames.add(tokens[0])
    return surnames


def _author_overlap(expected: list[str] | str | None, resolved: list[str] | str | None) -> float:
    """Return fraction of expected author surnames found in resolved authors."""
    exp_set = _extract_surnames(expected)
    res_set = _extract_surnames(resolved)
    if not exp_set or not res_set:
        return 0.0
    return len(exp_set & res_set) / len(exp_set)


def _extract_content_terms(text: str) -> set[str]:
    """Extract meaningful EN words and ZH bigrams/trigrams for claim auditing."""
    if not text:
        return set()
    terms: set[str] = set()
    # English content words (>= 3 chars, not stopword)
    for word in re.findall(r"[a-zA-Z]{3,}", text.lower()):
        stem = word
        if stem.endswith("ies") and len(stem) > 4:
            stem = stem[:-3] + "y"
        elif stem.endswith("ing") and len(stem) > 5:
            stem = stem[:-3]
        elif stem.endswith("ed") and len(stem) > 4:
            stem = stem[:-2]
        elif stem.endswith("s") and len(stem) > 4 and not stem.endswith("ss"):
            stem = stem[:-1]
        if word not in _EN_STOPWORDS and stem not in _EN_STOPWORDS:
            terms.add(stem)

    # Chinese content bigrams
    for run in re.findall(r"[\u4e00-\u9fff]{2,}", text):
        if len(run) <= 4 and run not in _ZH_STOPWORDS:
            terms.add(run)
        for i in range(len(run) - 1):
            bg = run[i:i + 2]
            if bg not in _ZH_STOPWORDS:
                terms.add(bg)
    return terms


def _detect_polarity(text: str) -> str:
    """Classify directional/causal polarity of a claim or abstract excerpt."""
    if not text:
        return "neutral"
    has_null = any(p.search(text) for p in _NULL_POLARITY_PATTERNS)
    if has_null:
        return "null"
    pos_hits = sum(1 for p in _POSITIVE_POLARITY_PATTERNS if p.search(text))
    neg_hits = sum(1 for p in _NEGATIVE_POLARITY_PATTERNS if p.search(text))
    if pos_hits > neg_hits and pos_hits > 0:
        return "positive"
    if neg_hits > pos_hits and neg_hits > 0:
        return "negative"
    return "neutral"


def _detect_retraction_from_crossref(msg: dict[str, Any], title: str | None) -> tuple[bool, str | None]:
    """Check CrossRef payload for retraction metadata."""
    if str(msg.get("type", "")).lower() == "retraction":
        return True, "CrossRef work type is retraction"
    for upd in msg.get("update-to", []) or []:
        label = f"{upd.get('type', '')} {upd.get('label', '')}".lower()
        if "retract" in label or "withdraw" in label:
            return True, f"CrossRef update-to: {label.strip()}"
    rel = msg.get("relation", {}) or {}
    if rel.get("is-retracted-by"):
        return True, "CrossRef relation: is-retracted-by"
    if title and re.search(r"\b(?:retracted|retraction\s+notice|withdrawn)\b", title, re.IGNORECASE):
        return True, f"Title indicates retraction: {title[:80]}"
    return False, None


def _is_working_paper(doi: str | None, venue: str | None, work_type: str | None = None) -> bool:
    """Determine whether a citation is an NBER / SSRN / arXiv working paper."""
    if doi and doi.lower().startswith("10.3386/w"):
        return True
    if work_type and work_type.lower() in {"posted-content", "preprint", "working-paper"}:
        return True
    v_low = (venue or "").lower()
    return any(h in v_low for h in _NBER_OR_WP_HINTS)


# ── Main Verifier Class ───────────────────────────────────────────────────────


class CitationVerifier:
    """Academic citation verifier & claim-evidence auditor.

    Methods
    -------
    verify(citation: str | dict) -> CitationCheckResult
        Verify a single citation string or structured dict.
    verify_batch(citations: list[str | dict], delay: float = 0.2) -> list[CitationCheckResult]
        Verify multiple citations in batch.
    audit_claim_support(claim: str, abstract: str) -> ClaimAuditResult
        Audit whether a paper's abstract supports or contradicts a claim.
    verify_citation_context(citation_sentence: str, paper_abstract: str) -> CitationContextResult
        Verify a citation sentence against the cited paper's abstract.
    classify_citation_intent(citation_sentence: str) -> CitationIntentResult
        Classify citation rhetorical intent.
    score_citation_freshness(citation_year: int, publication_year: int, citation_count: int = 0) -> CitationFreshnessResult
        Score citation recency / seminal status.
    to_provenance_records(results, claims=None) -> list[dict]
        Export structured provenance records for downstream graphs and audits.
    """

    def __init__(self, timeout: float = 5.0, cache_size: int = 200):
        self.timeout = timeout
        self._cache: dict[str, CitationCheckResult] = {}
        self._cache_size = cache_size

    # ── Public Verification API ────────────────────────────────────────────

    def verify(self, citation: str | dict[str, Any]) -> CitationCheckResult:
        """Verify a single citation (string or structured dict)."""
        if isinstance(citation, dict):
            return self._verify_dict(citation)

        if not isinstance(citation, str):
            return CitationCheckResult(
                valid=False,
                verified=False,
                score=0.0,
                source="none",
                status="invalid",
                message=f"Unsupported citation type: {type(citation).__name__}",
            )

        citation = citation.strip()
        if not citation:
            return CitationCheckResult(
                valid=False,
                verified=False,
                score=0.0,
                source="none",
                status="invalid",
                message="Empty citation",
            )

        cache_key = hashlib.sha256(citation.encode("utf-8")).hexdigest()
        if cache_key in self._cache:
            return self._cache[cache_key]

        doi = self._extract_doi(citation)
        if doi:
            parsed = self._parse_citation_text(citation)
            has_meta = bool(parsed["title"] or parsed["authors"] or parsed["year"])
            if has_meta:
                result = self._verify_doi(
                    doi,
                    expected_title=parsed["title"],
                    expected_authors=parsed["authors"],
                    expected_year=parsed["year"],
                )
            else:
                result = self._verify_doi(doi)
        else:
            arxiv_id = self._extract_arxiv(citation)
            if arxiv_id:
                parsed = self._parse_citation_text(citation)
                has_meta = bool(parsed["title"] or parsed["authors"] or parsed["year"])
                if has_meta:
                    result = self._verify_arxiv(
                        arxiv_id,
                        expected_title=parsed["title"],
                        expected_authors=parsed["authors"],
                        expected_year=parsed["year"],
                    )
                else:
                    result = self._verify_arxiv(arxiv_id)
            else:
                result = self._verify_text(citation)

        self._store_cache(cache_key, result)
        return result

    def _is_cached(self, citation: str | dict[str, Any]) -> bool:
        if isinstance(citation, str):
            c = citation.strip()
            if not c:
                return True
            return hashlib.sha256(c.encode("utf-8")).hexdigest() in self._cache
        if isinstance(citation, dict) and citation:
            raw_doi = str(citation.get("doi") or "").strip()
            raw_arxiv = str(citation.get("arxiv_id") or citation.get("arxiv") or "").strip()
            raw_title = str(citation.get("title") or "").strip() or None
            raw_authors = citation.get("authors")
            raw_year = citation.get("year")
            raw_text = str(citation.get("text") or citation.get("citation") or citation.get("raw") or "").strip()
            expected_year: int | None = None
            if raw_year is not None and str(raw_year).strip():
                m_yr = re.search(r"\b(19|20)\d{2}\b", str(raw_year))
                if m_yr:
                    expected_year = int(m_yr.group(0))
            doi = self._extract_doi(raw_doi) if raw_doi else (self._extract_doi(raw_text) if raw_text else None)
            arxiv_id = self._extract_arxiv(raw_arxiv) if raw_arxiv else None
            if not arxiv_id and raw_arxiv and re.fullmatch(r"\d{4}\.\d{4,}(?:v\d+)?", raw_arxiv):
                arxiv_id = raw_arxiv
            if not arxiv_id and raw_text:
                arxiv_id = self._extract_arxiv(raw_text)
            cache_payload = json.dumps(
                {"doi": doi, "arxiv": arxiv_id, "title": raw_title, "authors": raw_authors, "year": expected_year, "text": raw_text},
                sort_keys=True,
                ensure_ascii=False,
            )
            return f"dict:{hashlib.sha256(cache_payload.encode('utf-8')).hexdigest()}" in self._cache
        return False

    def verify_batch(
        self,
        citations: list[str | dict[str, Any]],
        delay: float = 0.2,
    ) -> list[CitationCheckResult]:
        """Verify multiple citations (strings or dicts) in batch with rate limiting (skips sleep on cache hits)."""
        results: list[CitationCheckResult] = []
        for citation in citations:
            was_cached = self._is_cached(citation)
            results.append(self.verify(citation))
            if delay > 0 and not was_cached:
                time.sleep(delay)
        return results

    def _verify_dict(self, citation: dict[str, Any]) -> CitationCheckResult:
        """Verify a structured citation dict (e.g. from LiteratureReviewAgent or enhanced_workflow)."""
        if not citation:
            return CitationCheckResult(
                valid=False,
                verified=False,
                score=0.0,
                source="none",
                status="invalid",
                message="Empty citation dict",
            )

        raw_doi = str(citation.get("doi") or "").strip()
        raw_arxiv = str(citation.get("arxiv_id") or citation.get("arxiv") or "").strip()
        raw_title = str(citation.get("title") or "").strip() or None
        raw_authors = citation.get("authors")
        raw_year = citation.get("year")
        raw_text = str(citation.get("text") or citation.get("citation") or citation.get("raw") or "").strip()

        expected_year: int | None = None
        if raw_year is not None and str(raw_year).strip():
            m_yr = re.search(r"\b(19|20)\d{2}\b", str(raw_year))
            if m_yr:
                expected_year = int(m_yr.group(0))

        doi = self._extract_doi(raw_doi) if raw_doi else None
        if not doi and raw_text:
            doi = self._extract_doi(raw_text)

        arxiv_id = self._extract_arxiv(raw_arxiv) if raw_arxiv else None
        if not arxiv_id and raw_arxiv and re.fullmatch(r"\d{4}\.\d{4,}(?:v\d+)?", raw_arxiv):
            arxiv_id = raw_arxiv
        if not arxiv_id and raw_text:
            arxiv_id = self._extract_arxiv(raw_text)

        if not any([doi, arxiv_id, raw_title, raw_text]):
            return CitationCheckResult(
                valid=False,
                verified=False,
                score=0.0,
                source="none",
                status="invalid",
                message="Empty citation dict (no doi, arxiv_id, title, or text)",
            )

        cache_payload = json.dumps(
            {
                "doi": doi,
                "arxiv": arxiv_id,
                "title": raw_title,
                "authors": raw_authors,
                "year": expected_year,
                "text": raw_text,
            },
            sort_keys=True,
            ensure_ascii=False,
        )
        cache_key = f"dict:{hashlib.sha256(cache_payload.encode('utf-8')).hexdigest()}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        if doi:
            result = self._verify_doi(
                doi,
                expected_title=raw_title,
                expected_authors=raw_authors,
                expected_year=expected_year,
            )
        elif arxiv_id:
            result = self._verify_arxiv(
                arxiv_id,
                expected_title=raw_title,
                expected_authors=raw_authors,
                expected_year=expected_year,
            )
        else:
            text_query = raw_text or raw_title or ""
            result = self._verify_text(
                text_query,
                expected_title=raw_title,
                expected_authors=raw_authors,
                expected_year=expected_year,
            )

        self._store_cache(cache_key, result)
        return result

    def _store_cache(self, key: str, result: CitationCheckResult) -> None:
        """Store result in bounded FIFO cache."""
        if len(self._cache) >= self._cache_size:
            oldest = next(iter(self._cache))
            del self._cache[oldest]
        self._cache[key] = result

    # ── Extraction & Bilingual Parsing ─────────────────────────────────────

    def _extract_doi(self, text: str) -> str | None:
        """Extract DOI from citation text (supports parentheses/SICI/Wiley/JSTOR DOIs)."""
        patterns = [
            r"(?:https?://(?:dx\.)?doi\.org/|doi[:\s]+)(10\.\d{4,9}/[-._;()/:A-Za-z0-9+]+)",
            r"(10\.\d{4,9}/[-._;()/:A-Za-z0-9+]+)",
        ]
        for pattern in patterns:
            m = re.search(pattern, text, re.IGNORECASE)
            if m:
                candidate = m.group(1).rstrip(".,;:")
                while candidate.endswith(")") and candidate.count(")") > candidate.count("("):
                    candidate = candidate[:-1].rstrip(".,;:")
                return candidate
        return None

    def _extract_arxiv(self, text: str) -> str | None:
        """Extract ArXiv ID from citation text."""
        m = re.search(r"(?:arXiv:?)(\d{4}\.\d{4,}(?:v\d+)?)", text, re.IGNORECASE)
        if m:
            return m.group(1)
        return None

    def _parse_citation_text(self, citation: str) -> dict[str, Any]:
        """Parse bilingual (EN/ZH) free-text citation into title, authors, and year."""
        # Remove DOI/URL/arXiv tokens before extracting title/authors
        cleaned = re.sub(r"https?://\S+", "", citation)
        cleaned = re.sub(r"(?:doi[:\s]*)?10\.\d{4,9}/[-._;()/:A-Za-z0-9+]+", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"arXiv:?\d{4}\.\d{4,}(?:v\d+)?", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"^\s*\[\d+\]\s*", "", cleaned).strip()

        # Year
        year_m = re.search(r"\b((?:19|20)\d{2})\b", cleaned)
        year = int(year_m.group(1)) if year_m else None

        # Title extraction (priority: Chinese 《...》, quoted "...", GB/T 7714 [J], APA after (Year).)
        title: str | None = None
        zh_title_m = re.search(r"《([^》]{3,})》", cleaned)
        if zh_title_m:
            title = zh_title_m.group(1).strip()
        else:
            quoted_m = re.search(r'["“\']([^"”\']{6,})["”\']', cleaned)
            if quoted_m:
                title = quoted_m.group(1).strip()
            else:
                gbt_m = re.search(r"[\.．]\s*([^\[。\n]{4,}?)\s*\[[A-Z]\]", cleaned)
                if gbt_m:
                    title = gbt_m.group(1).strip()
                elif year_m:
                    after_year = cleaned[year_m.end():].lstrip(").,，:： ")
                    parts = [p.strip() for p in re.split(r"[\.。]", after_year) if len(p.strip()) >= 6]
                    if parts:
                        title = parts[0]

        # Authors extraction (before year or before first period)
        authors: list[str] = []
        prefix = cleaned[:year_m.start()].strip(" (（,，.．") if year_m else cleaned.split(".")[0].strip()
        if prefix:
            # Chinese authors: e.g. 张三, 李四 / 张三、李四等
            zh_authors = re.findall(r"[\u4e00-\u9fff]{2,4}", prefix)
            if zh_authors and not re.search(r"[A-Za-z]{3,}", prefix):
                authors = [a for a in zh_authors if a not in _ZH_STOPWORDS][:5]
            else:
                # English authors: capitalized surnames
                en_authors = re.findall(r"\b[A-Z][a-z]{1,20}\b", prefix)
                authors = [a for a in en_authors if a.lower() not in {"the", "and", "for", "from", "see", "reference", "about", "some", "paper"}][:5]

        return {"title": title, "authors": authors, "year": year}

    # ── HTTP Helper ────────────────────────────────────────────────────────

    def _fetch_json(self, url: str, headers: dict[str, str] | None = None) -> tuple[dict[str, Any] | None, str | None]:
        """Fetch JSON from ``url``; returns ``(data, error_message)``."""
        req_headers = {"User-Agent": _USER_AGENT}
        if headers:
            req_headers.update(headers)
        try:
            req = urllib.request.Request(url, headers=req_headers)
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                raw = resp.read().decode("utf-8")
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict):
                    return parsed, None
                return None, "Response JSON is not an object"
            except json.JSONDecodeError as e:
                return None, f"Response parse error: {e}"
        except Exception as e:
            return None, str(e)

    # ── Anti-DOI-Hijacking Resolver Cascade ────────────────────────────────

    def _verify_doi(
        self,
        doi: str,
        *,
        expected_title: str | None = None,
        expected_authors: list[str] | str | None = None,
        expected_year: int | None = None,
    ) -> CitationCheckResult:
        """Verify DOI via CrossRef → OpenAlex → Semantic Scholar cascade (fail-closed)."""
        errors: list[str] = []

        # 1. CrossRef
        cr_result, cr_err = self._resolve_doi_crossref(doi)
        if cr_result is not None:
            return self._finalize_resolved_result(
                cr_result,
                expected_title=expected_title,
                expected_authors=expected_authors,
                expected_year=expected_year,
            )
        if cr_err:
            errors.append(f"crossref: {cr_err}")

        # 2. OpenAlex (reconstructs abstract_inverted_index)
        oa_result, oa_err = self._resolve_doi_openalex(doi)
        if oa_result is not None:
            return self._finalize_resolved_result(
                oa_result,
                expected_title=expected_title,
                expected_authors=expected_authors,
                expected_year=expected_year,
            )
        if oa_err:
            errors.append(f"openalex: {oa_err}")

        # 3. Semantic Scholar
        s2_result, s2_err = self._resolve_doi_semantic_scholar(doi)
        if s2_result is not None:
            return self._finalize_resolved_result(
                s2_result,
                expected_title=expected_title,
                expected_authors=expected_authors,
                expected_year=expected_year,
            )
        if s2_err:
            errors.append(f"semantic_scholar: {s2_err}")

        # Fail-closed: NEVER valid=True on network/parse failure
        err_summary = "; ".join(errors) if errors else "All resolvers returned empty metadata"
        logger.warning("DOI verification failed-closed for %s: %s", doi, err_summary)
        return CitationCheckResult(
            valid=False,
            verified=False,
            score=0.0,
            source="crossref",
            status="unverified",
            doi=doi,
            flags=["api_unavailable"],
            message=f"DOI unverified across CrossRef/OpenAlex/Semantic Scholar ({err_summary})",
        )

    def _resolve_doi_crossref(self, doi: str) -> tuple[CitationCheckResult | None, str | None]:
        """Resolve a DOI via CrossRef REST API."""
        url = CROSSREF_API.format(doi=urllib.parse.quote(doi, safe="/"))
        data, err = self._fetch_json(url)
        if err or not data:
            return None, err or "Empty CrossRef response"
        msg = data.get("message")
        if not isinstance(msg, dict) or not msg:
            return None, "Missing CrossRef message payload"

        titles = msg.get("title") or []
        title = titles[0] if isinstance(titles, list) and titles else None
        authors = msg.get("author", []) or []
        author_str = ", ".join(
            f"{a.get('given', '')} {a.get('family', '')}".strip()
            for a in authors[:3]
        ) + (" et al." if len(authors) > 3 else "")

        date_block = (
            msg.get("published-print")
            or msg.get("published-online")
            or msg.get("issued")
            or {}
        )
        date_parts = date_block.get("date-parts", [[None]])
        year = date_parts[0][0] if date_parts and date_parts[0] else None

        container = msg.get("container-title") or []
        venue = container[0] if isinstance(container, list) and container else None
        abstract = _strip_jats_xml(msg.get("abstract"))
        citation_count = int(msg.get("is-referenced-by-count") or 0)

        is_retracted, retraction_reason = _detect_retraction_from_crossref(msg, title)

        # Check CrossRef relation for published version of a preprint/WP
        superseded_by: dict[str, Any] | None = None
        rel = msg.get("relation") or {}
        for rel_key in ("is-preprint-of", "is-version-of"):
            entries = rel.get(rel_key) or []
            if isinstance(entries, list) and entries:
                pub_doi = entries[0].get("id")
                if pub_doi and pub_doi.lower() != doi.lower():
                    superseded_by = {"doi": pub_doi, "relation": rel_key}
                    break

        return (
            CitationCheckResult(
                valid=True,
                verified=True,
                score=1.0,
                source="crossref",
                status="verified",
                title=title,
                authors=author_str,
                year=year,
                doi=doi,
                abstract=abstract or None,
                venue=venue,
                citation_count=citation_count,
                is_retracted=is_retracted,
                retraction_reason=retraction_reason,
                superseded_by=superseded_by,
                message=f"Verified via CrossRef: {title or doi}",
                raw_api_response={
                    "abstract": abstract,
                    "citationCount": citation_count,
                    "type": msg.get("type"),
                    "venue": venue,
                },
            ),
            None,
        )

    def _resolve_doi_openalex(self, doi: str) -> tuple[CitationCheckResult | None, str | None]:
        """Resolve a DOI via OpenAlex API and reconstruct ``abstract_inverted_index``."""
        url = OPENALEX_DOI_API.format(doi=urllib.parse.quote(doi, safe="/"))
        data, err = self._fetch_json(url)
        if err or not data:
            return None, err or "Empty OpenAlex response"
        if not data.get("id") and not data.get("title") and not data.get("display_name"):
            return None, "Not an OpenAlex work object"

        title = data.get("title") or data.get("display_name")
        authorships = data.get("authorships") or []
        names = [
            (a.get("author") or {}).get("display_name", "")
            for a in authorships
            if isinstance(a, dict)
        ]
        names = [n for n in names if n]
        author_str = ", ".join(names[:3]) + (" et al." if len(names) > 3 else "")
        year = data.get("publication_year")
        abstract = _reconstruct_openalex_abstract(data.get("abstract_inverted_index"))
        primary_loc = data.get("primary_location") or {}
        source_obj = primary_loc.get("source") or {}
        venue = source_obj.get("display_name")
        citation_count = int(data.get("cited_by_count") or 0)
        is_retracted = bool(data.get("is_retracted", False))
        retraction_reason = "OpenAlex flagged is_retracted=true" if is_retracted else None

        # Detect published journal version in OpenAlex locations if this is a WP
        superseded_by: dict[str, Any] | None = None
        if _is_working_paper(doi, venue, data.get("type")):
            for loc in data.get("locations") or []:
                loc_src = (loc.get("source") or {}) if isinstance(loc, dict) else {}
                loc_type = str(loc_src.get("type") or "").lower()
                loc_venue = loc_src.get("display_name") or ""
                loc_doi = str(loc.get("doi") or "").replace("https://doi.org/", "").strip()
                if loc_type == "journal" and loc_venue and not _is_working_paper(loc_doi, loc_venue):
                    superseded_by = {
                        "doi": loc_doi or None,
                        "venue": loc_venue,
                        "title": title,
                        "year": year,
                    }
                    break

        return (
            CitationCheckResult(
                valid=True,
                verified=True,
                score=1.0,
                source="openalex",
                status="verified",
                title=title,
                authors=author_str,
                year=year,
                doi=doi,
                abstract=abstract or None,
                venue=venue,
                citation_count=citation_count,
                is_retracted=is_retracted,
                retraction_reason=retraction_reason,
                superseded_by=superseded_by,
                message=f"Verified via OpenAlex: {title or doi}",
                raw_api_response={
                    "abstract": abstract,
                    "citationCount": citation_count,
                    "type": data.get("type"),
                    "venue": venue,
                    "is_retracted": is_retracted,
                },
            ),
            None,
        )

    def _resolve_doi_semantic_scholar(self, doi: str) -> tuple[CitationCheckResult | None, str | None]:
        """Resolve a DOI via Semantic Scholar Graph API."""
        paper_id = f"DOI:{doi}"
        url = (
            SEMANTIC_SCHOLAR_API.format(paper_id=urllib.parse.quote(paper_id, safe=":"))
            + "?fields=title,authors,year,abstract,venue,citationCount,externalIds,isRetracted"
        )
        data, err = self._fetch_json(url)
        if err or not data:
            return None, err or "Empty Semantic Scholar response"
        if not data.get("title"):
            return None, "Semantic Scholar response missing title"

        title = data.get("title")
        authors = data.get("authors") or []
        names = [a.get("name", "") for a in authors if isinstance(a, dict) and a.get("name")]
        author_str = ", ".join(names[:3]) + (" et al." if len(names) > 3 else "")
        year = data.get("year")
        abstract = data.get("abstract") or ""
        venue = data.get("venue") or None
        citation_count = int(data.get("citationCount") or 0)
        is_retracted = bool(data.get("isRetracted", False)) or bool(
            title and re.search(r"\bretracted\b", title, re.IGNORECASE)
        )
        retraction_reason = "Semantic Scholar retraction flag" if is_retracted else None

        return (
            CitationCheckResult(
                valid=True,
                verified=True,
                score=1.0,
                source="semantic_scholar",
                status="verified",
                title=title,
                authors=author_str,
                year=year,
                doi=doi,
                abstract=abstract or None,
                venue=venue,
                citation_count=citation_count,
                is_retracted=is_retracted,
                retraction_reason=retraction_reason,
                message=f"Verified via Semantic Scholar: {title}",
                raw_api_response={
                    "abstract": abstract,
                    "citationCount": citation_count,
                    "venue": venue,
                },
            ),
            None,
        )

    def _check_wp_supersession(self, result: CitationCheckResult) -> None:
        """Detect NBER/WP supersession via OpenAlex title search if not already populated."""
        if result.superseded_by is not None:
            if "SUPERSEDED_WP" not in result.flags:
                result.flags.append("SUPERSEDED_WP")
            if result.status == "verified":
                result.status = "SUPERSEDED_WP"
            return

        work_type = str(result.raw_api_response.get("type") or "")
        is_nber_or_econ_wp = bool(
            (result.doi and result.doi.lower().startswith("10.3386/w"))
            or any(
                h in (result.venue or "").lower()
                for h in ("nber", "national bureau of economic research", "working paper", "ssrn", "cepr", "iza", "arxiv")
            )
            or work_type.lower() in {"posted-content", "working-paper", "preprint"}
        )
        if not is_nber_or_econ_wp:
            return

        if not result.title or len(result.title.strip()) < 8:
            return

        # Best-effort lookup for a published journal version with matching title
        query = urllib.parse.urlencode({"search": result.title, "per-page": 5})
        url = f"{OPENALEX_SEARCH_API}?{query}"
        data, err = self._fetch_json(url)
        if err or not data:
            logger.debug("OpenAlex WP supersession lookup skipped/failed: %s", err)
            return

        for cand in data.get("results") or []:
            if not isinstance(cand, dict):
                continue
            cand_title = cand.get("title") or cand.get("display_name") or ""
            cand_doi = str(cand.get("doi") or "").replace("https://doi.org/", "").strip()
            loc_src = ((cand.get("primary_location") or {}).get("source") or {})
            cand_venue = loc_src.get("display_name") or ""
            cand_type = str(loc_src.get("type") or "").lower()
            if (
                cand_doi
                and result.doi
                and cand_doi.lower() == result.doi.lower()
            ):
                continue
            if _is_working_paper(cand_doi, cand_venue, cand.get("type")):
                continue
            sim = _title_similarity(result.title, cand_title)
            if sim >= 0.85 and (cand_type == "journal" or cand_venue):
                result.superseded_by = {
                    "doi": cand_doi or None,
                    "title": cand_title,
                    "venue": cand_venue,
                    "year": cand.get("publication_year"),
                }
                result.flags.append("SUPERSEDED_WP")
                if result.status == "verified":
                    result.status = "SUPERSEDED_WP"
                result.message = (
                    f"Working paper superseded by published version in {cand_venue} "
                    f"({cand.get('publication_year')}, DOI: {cand_doi or 'N/A'})"
                )
                return

    def _finalize_resolved_result(
        self,
        result: CitationCheckResult,
        *,
        expected_title: str | None = None,
        expected_authors: list[str] | str | None = None,
        expected_year: int | None = None,
    ) -> CitationCheckResult:
        """Run Anti-DOI-Hijacking, Retraction, and WP-Supersession checks on a resolved work."""
        # 1. Anti-DOI-Hijacking cross-check
        title_sim: float | None = None
        if expected_title and result.title:
            title_sim = _title_similarity(expected_title, result.title)
            if len(expected_title.strip()) >= 5 and title_sim < 0.45:
                result.valid = False
                result.verified = False
                result.score = title_sim
                result.status = "DOI_MISMATCH_HIJACK"
                result.flags.append("DOI_MISMATCH_HIJACK")
                result.message = (
                    f"DOI_MISMATCH_HIJACK: cited title {expected_title!r} does not match "
                    f"resolved title {result.title!r} (similarity={title_sim:.2f})"
                )
                return result

        if expected_authors and result.authors:
            auth_ov = _author_overlap(expected_authors, result.authors)
            if auth_ov == 0.0 and (title_sim is None or title_sim < 0.75):
                result.valid = False
                result.verified = False
                result.score = title_sim if title_sim is not None else 0.0
                result.status = "DOI_MISMATCH_HIJACK"
                result.flags.append("DOI_MISMATCH_HIJACK")
                result.message = (
                    f"DOI_MISMATCH_HIJACK: cited authors {expected_authors!r} do not match "
                    f"resolved authors {result.authors!r}"
                )
                return result

        if expected_year is not None and result.year is not None:
            if abs(expected_year - result.year) > 2 and (title_sim is None or title_sim < 0.75):
                result.valid = False
                result.verified = False
                result.score = title_sim if title_sim is not None else 0.0
                result.status = "DOI_MISMATCH_HIJACK"
                result.flags.append("DOI_MISMATCH_HIJACK")
                result.message = (
                    f"DOI_MISMATCH_HIJACK: cited year {expected_year} conflicts with "
                    f"resolved year {result.year}"
                )
                return result

        if title_sim is not None:
            result.score = title_sim

        # 2. Retraction check
        if result.is_retracted:
            result.valid = False
            result.verified = True
            result.status = "RETRACTED"
            if "RETRACTED" not in result.flags:
                result.flags.append("RETRACTED")
            result.message = f"RETRACTED: {result.retraction_reason or result.title or result.doi}"
            return result

        # 3. NBER / Working-Paper Supersession check
        self._check_wp_supersession(result)
        return result

    # ── ArXiv Verification ─────────────────────────────────────────────────

    def _verify_arxiv(
        self,
        arxiv_id: str,
        *,
        expected_title: str | None = None,
        expected_authors: list[str] | str | None = None,
        expected_year: int | None = None,
    ) -> CitationCheckResult:
        """Verify ArXiv paper via Semantic Scholar (fail-closed)."""
        url = (
            f"https://api.semanticscholar.org/graph/v1/paper/arXiv:{arxiv_id}"
            "?fields=title,authors,year,abstract,venue,citationCount,externalIds,isRetracted"
        )
        data, err = self._fetch_json(url)
        if err or not data:
            logger.warning("ArXiv verification failed-closed for %s: %s", arxiv_id, err)
            return CitationCheckResult(
                valid=False,
                verified=False,
                score=0.0,
                source="semantic_scholar",
                status="unverified",
                flags=["api_unavailable"],
                message=f"ArXiv verification failed ({err or 'empty response'})",
            )

        title = data.get("title") or None
        authors = data.get("authors") or []
        author_str = ", ".join(a.get("name", "") for a in authors[:3])
        if len(authors) > 3:
            author_str += " et al."
        year = data.get("year")
        abstract = data.get("abstract") or ""
        venue = data.get("venue") or "arXiv"
        citation_count = int(data.get("citationCount") or 0)
        ext_ids = data.get("externalIds") if isinstance(data.get("externalIds"), dict) else {}
        ext_doi = str(ext_ids.get("DOI") or "").strip() or None
        is_retracted = bool(data.get("isRetracted", False)) or bool(
            title and re.search(r"\bretracted\b", title, re.IGNORECASE)
        )
        retraction_reason = "Semantic Scholar retraction flag" if is_retracted else None

        if not title and not authors and year is None:
            return CitationCheckResult(
                valid=False,
                verified=False,
                score=0.0,
                source="semantic_scholar",
                status="unverified",
                flags=["not_found"],
                message=f"ArXiv ID {arxiv_id} returned empty metadata",
            )

        superseded_by: dict[str, Any] | None = None
        if ext_doi and not ext_doi.lower().startswith("10.48550/arxiv") and venue.lower() != "arxiv":
            superseded_by = {"doi": ext_doi, "venue": venue, "title": title, "year": year}

        result = CitationCheckResult(
            valid=True,
            verified=True,
            score=1.0,
            source="semantic_scholar",
            status="verified",
            title=title,
            authors=author_str,
            year=year,
            doi=ext_doi,
            abstract=abstract or None,
            venue="arXiv" if superseded_by is not None else venue,
            citation_count=citation_count,
            is_retracted=is_retracted,
            retraction_reason=retraction_reason,
            superseded_by=superseded_by,
            message=f"Verified via Semantic Scholar: {title}",
            raw_api_response={
                "abstract": abstract,
                "citationCount": citation_count,
                "venue": venue,
                "externalIds": ext_ids,
                "isRetracted": is_retracted,
                "type": "preprint",
            },
        )
        return self._finalize_resolved_result(
            result,
            expected_title=expected_title,
            expected_authors=expected_authors,
            expected_year=expected_year,
        )

    # ── Free-Text Bilingual Verification ───────────────────────────────────

    def _verify_text(
        self,
        citation: str,
        *,
        expected_title: str | None = None,
        expected_authors: list[str] | str | None = None,
        expected_year: int | None = None,
    ) -> CitationCheckResult:
        """Verify free-text EN/ZH citation via external registry search (never regex-only valid=True)."""
        parsed = self._parse_citation_text(citation)
        target_title = expected_title or parsed["title"]
        target_authors = expected_authors or parsed["authors"]
        target_year = expected_year if expected_year is not None else parsed["year"]

        if not target_title:
            return CitationCheckResult(
                valid=False,
                verified=False,
                score=0.0,
                source="unverified",
                status="unverified",
                year=target_year,
                flags=["unparseable_title"],
                message="Unverified: could not extract a searchable title from free-text citation",
            )

        # Search cascade: OpenAlex → CrossRef → Semantic Scholar
        candidates, api_reached = self._search_title_cascade(target_title)
        if not api_reached:
            return CitationCheckResult(
                valid=False,
                verified=False,
                score=0.0,
                source="unverified",
                status="unverified",
                year=target_year,
                flags=["offline_unverified"],
                message=(
                    "Unverified: external registry lookup unavailable "
                    "(structural regex alone cannot verify citation)"
                ),
            )

        best_candidate: CitationCheckResult | None = None
        best_score = 0.0
        for cand in candidates:
            sim = _title_similarity(target_title, cand.title)
            if sim > best_score:
                best_score = sim
                best_candidate = cand

        if best_candidate is not None and best_score >= 0.72:
            # Verify year and authors consistency if provided
            if target_year is not None and best_candidate.year is not None:
                if abs(target_year - best_candidate.year) > 3 and best_score < 0.90:
                    return CitationCheckResult(
                        valid=False,
                        verified=False,
                        score=best_score,
                        source=best_candidate.source,
                        status="unverified",
                        flags=["year_mismatch"],
                        message=(
                            f"Unverified: closest title match {best_candidate.title!r} "
                            f"has conflicting year {best_candidate.year} vs {target_year}"
                        ),
                    )
            best_candidate.score = best_score
            return self._finalize_resolved_result(
                best_candidate,
                expected_title=target_title,
                expected_authors=target_authors,
                expected_year=target_year,
            )

        return CitationCheckResult(
            valid=False,
            verified=False,
            score=round(best_score, 4),
            source="unverified",
            status="unverified",
            year=target_year,
            flags=["not_found"],
            message=(
                f"Unverified: no matching work found for {target_title!r} "
                f"(best title similarity={best_score:.2f})"
            ),
        )

    def _search_title_cascade(self, title: str) -> tuple[list[CitationCheckResult], bool]:
        """Search OpenAlex → CrossRef → Semantic Scholar by title.

        Returns ``(candidates, any_api_reached)``.
        """
        candidates: list[CitationCheckResult] = []
        any_reached = False

        # 1. OpenAlex search
        oa_url = f"{OPENALEX_SEARCH_API}?{urllib.parse.urlencode({'search': title, 'per-page': 5})}"
        oa_data, oa_err = self._fetch_json(oa_url)
        if not oa_err and isinstance(oa_data, dict) and "results" in oa_data:
            any_reached = True
            for item in oa_data.get("results") or []:
                if not isinstance(item, dict):
                    continue
                c_title = item.get("title") or item.get("display_name")
                if not c_title:
                    continue
                authorships = item.get("authorships") or []
                names = [(a.get("author") or {}).get("display_name", "") for a in authorships if isinstance(a, dict)]
                names = [n for n in names if n]
                author_str = ", ".join(names[:3]) + (" et al." if len(names) > 3 else "")
                abstract = _reconstruct_openalex_abstract(item.get("abstract_inverted_index"))
                doi = str(item.get("doi") or "").replace("https://doi.org/", "").strip() or None
                venue = ((item.get("primary_location") or {}).get("source") or {}).get("display_name")
                is_ret = bool(item.get("is_retracted", False))
                candidates.append(
                    CitationCheckResult(
                        valid=True,
                        verified=True,
                        score=0.0,
                        source="openalex",
                        status="verified",
                        title=c_title,
                        authors=author_str,
                        year=item.get("publication_year"),
                        doi=doi,
                        abstract=abstract or None,
                        venue=venue,
                        citation_count=int(item.get("cited_by_count") or 0),
                        is_retracted=is_ret,
                        retraction_reason="OpenAlex flagged is_retracted=true" if is_ret else None,
                        message=f"Verified via OpenAlex: {c_title}",
                        raw_api_response={
                            "abstract": abstract,
                            "citationCount": int(item.get("cited_by_count") or 0),
                            "type": item.get("type"),
                            "venue": venue,
                        },
                    )
                )
            if candidates:
                return candidates, True

        # 2. CrossRef bibliographic search
        cr_url = f"{CROSSREF_SEARCH_API}?{urllib.parse.urlencode({'query.bibliographic': title, 'rows': 5})}"
        cr_data, cr_err = self._fetch_json(cr_url)
        if not cr_err and isinstance(cr_data, dict) and isinstance(cr_data.get("message"), dict):
            any_reached = True
            for item in cr_data["message"].get("items") or []:
                if not isinstance(item, dict):
                    continue
                titles = item.get("title") or []
                c_title = titles[0] if isinstance(titles, list) and titles else None
                if not c_title:
                    continue
                authors = item.get("author") or []
                author_str = ", ".join(
                    f"{a.get('given', '')} {a.get('family', '')}".strip()
                    for a in authors[:3]
                ) + (" et al." if len(authors) > 3 else "")
                dp = (item.get("published-print") or item.get("published-online") or item.get("issued") or {}).get("date-parts", [[None]])
                yr = dp[0][0] if dp and dp[0] else None
                abstract = _strip_jats_xml(item.get("abstract"))
                is_ret, ret_reason = _detect_retraction_from_crossref(item, c_title)
                container = item.get("container-title") or []
                venue = container[0] if isinstance(container, list) and container else None
                candidates.append(
                    CitationCheckResult(
                        valid=True,
                        verified=True,
                        score=0.0,
                        source="crossref",
                        status="verified",
                        title=c_title,
                        authors=author_str,
                        year=yr,
                        doi=item.get("DOI"),
                        abstract=abstract or None,
                        venue=venue,
                        citation_count=int(item.get("is-referenced-by-count") or 0),
                        is_retracted=is_ret,
                        retraction_reason=ret_reason,
                        message=f"Verified via CrossRef: {c_title}",
                        raw_api_response={
                            "abstract": abstract,
                            "citationCount": int(item.get("is-referenced-by-count") or 0),
                            "type": item.get("type"),
                            "venue": venue,
                        },
                    )
                )
            if candidates:
                return candidates, True

        # 3. Semantic Scholar search
        s2_url = (
            f"{SEMANTIC_SCHOLAR_SEARCH_API}?"
            f"{urllib.parse.urlencode({'query': title, 'limit': 5, 'fields': 'title,authors,year,abstract,venue,citationCount'})}"
        )
        s2_data, s2_err = self._fetch_json(s2_url)
        if not s2_err and isinstance(s2_data, dict) and "data" in s2_data:
            any_reached = True
            for item in s2_data.get("data") or []:
                if not isinstance(item, dict) or not item.get("title"):
                    continue
                c_title = item["title"]
                authors = item.get("authors") or []
                author_str = ", ".join(a.get("name", "") for a in authors[:3]) + (" et al." if len(authors) > 3 else "")
                abstract = item.get("abstract") or ""
                candidates.append(
                    CitationCheckResult(
                        valid=True,
                        verified=True,
                        score=0.0,
                        source="semantic_scholar",
                        status="verified",
                        title=c_title,
                        authors=author_str,
                        year=item.get("year"),
                        abstract=abstract or None,
                        venue=item.get("venue"),
                        citation_count=int(item.get("citationCount") or 0),
                        message=f"Verified via Semantic Scholar: {c_title}",
                        raw_api_response={
                            "abstract": abstract,
                            "citationCount": int(item.get("citationCount") or 0),
                            "venue": item.get("venue"),
                        },
                    )
                )

        return candidates, any_reached

    # ── Claim-vs-Abstract Entailment & Context Verification ────────────────

    def audit_claim_support(self, claim: str, abstract: str) -> ClaimAuditResult:
        """Audit whether ``abstract`` supports, contradicts, or fails to support ``claim``.

        Returns ``ClaimAuditResult`` with verdict in:
        - ``"SUPPORTED"``
        - ``"CONTRADICTED"``
        - ``"UNSUPPORTED_OVERCLAIM"``
        """
        claim_clean = (claim or "").strip()
        abstract_clean = (abstract or "").strip()

        if len(abstract_clean) < 15:
            return ClaimAuditResult(
                verdict="UNSUPPORTED_OVERCLAIM",
                confidence=0.5,
                overlap_score=0.0,
                claim_polarity=_detect_polarity(claim_clean),
                abstract_polarity="neutral",
                reasoning="Abstract is missing or too short to substantiate the claim.",
            )

        claim_terms = _extract_content_terms(claim_clean)
        abstract_terms = _extract_content_terms(abstract_clean)
        matched = sorted(claim_terms & abstract_terms)
        overlap = len(matched) / len(claim_terms) if claim_terms else 0.0

        claim_pol = _detect_polarity(claim_clean)
        abs_pol = _detect_polarity(abstract_clean)

        # Insufficient topical overlap → claim talks about something not in the abstract
        if overlap < 0.12:
            return ClaimAuditResult(
                verdict="UNSUPPORTED_OVERCLAIM",
                confidence=0.8,
                overlap_score=round(overlap, 4),
                claim_polarity=claim_pol,
                abstract_polarity=abs_pol,
                reasoning=(
                    f"Low topical overlap ({overlap:.2f}) between claim and abstract; "
                    "abstract does not cover the claimed construct."
                ),
                matched_terms=matched[:12],
            )

        # Direct polarity contradiction (positive vs negative, or directional vs null)
        contradicting_pairs = {
            ("positive", "negative"),
            ("negative", "positive"),
            ("positive", "null"),
            ("negative", "null"),
            ("null", "positive"),
            ("null", "negative"),
        }
        if (claim_pol, abs_pol) in contradicting_pairs:
            return ClaimAuditResult(
                verdict="CONTRADICTED",
                confidence=round(min(0.95, 0.72 + 0.23 * overlap), 4),
                overlap_score=round(overlap, 4),
                claim_polarity=claim_pol,
                abstract_polarity=abs_pol,
                reasoning=(
                    f"Claim asserts {claim_pol} direction while abstract reports "
                    f"{abs_pol} finding on overlapping concepts ({', '.join(matched[:5])})."
                ),
                matched_terms=matched[:12],
            )

        # Scope / certainty overclaim when abstract is explicitly hedged
        claim_over = any(p.search(claim_clean) for p in _OVERCLAIM_PATTERNS)
        abs_hedged = any(p.search(abstract_clean) for p in _HEDGED_ABSTRACT_PATTERNS)
        if claim_over and abs_hedged:
            return ClaimAuditResult(
                verdict="UNSUPPORTED_OVERCLAIM",
                confidence=0.82,
                overlap_score=round(overlap, 4),
                claim_polarity=claim_pol,
                abstract_polarity=abs_pol,
                reasoning="Claim uses universal/absolute certainty while abstract reports hedged or limited findings.",
                matched_terms=matched[:12],
            )

        # Supported when polarities align (or are compatible) with solid topical overlap
        if claim_pol == abs_pol and claim_pol != "neutral" and overlap >= 0.15:
            return ClaimAuditResult(
                verdict="SUPPORTED",
                confidence=round(min(0.95, 0.65 + 0.30 * overlap), 4),
                overlap_score=round(overlap, 4),
                claim_polarity=claim_pol,
                abstract_polarity=abs_pol,
                reasoning=(
                    f"Abstract aligns with claim polarity ({claim_pol}) and shares "
                    f"key concepts ({', '.join(matched[:5])})."
                ),
                matched_terms=matched[:12],
            )

        if overlap >= 0.25 and (claim_pol == "neutral" or abs_pol == "neutral"):
            return ClaimAuditResult(
                verdict="SUPPORTED",
                confidence=round(min(0.88, 0.55 + 0.33 * overlap), 4),
                overlap_score=round(overlap, 4),
                claim_polarity=claim_pol,
                abstract_polarity=abs_pol,
                reasoning=(
                    f"Substantial conceptual overlap ({overlap:.2f}) without polarity conflict "
                    f"({', '.join(matched[:5])})."
                ),
                matched_terms=matched[:12],
            )

        return ClaimAuditResult(
            verdict="UNSUPPORTED_OVERCLAIM",
            confidence=0.68,
            overlap_score=round(overlap, 4),
            claim_polarity=claim_pol,
            abstract_polarity=abs_pol,
            reasoning=(
                f"Claim goes beyond abstract evidence (overlap={overlap:.2f}, "
                f"claim_polarity={claim_pol}, abstract_polarity={abs_pol})."
            ),
            matched_terms=matched[:12],
        )

    def verify_citation_context(
        self,
        citation_sentence: str,
        paper_abstract: str,
    ) -> CitationContextResult:
        """Verify whether ``citation_sentence`` accurately represents ``paper_abstract``."""
        if not (paper_abstract or "").strip():
            return CitationContextResult(
                is_accurate=False,
                verdict="UNSUPPORTED_OVERCLAIM",
                issue_type="missing_abstract",
                confidence=0.5,
                reasoning="Missing paper abstract; cannot verify citation context.",
                overlap_score=0.0,
            )

        audit = self.audit_claim_support(citation_sentence, paper_abstract)
        is_accurate = audit.verdict == "SUPPORTED"
        issue_type = "" if is_accurate else audit.verdict.lower()
        return CitationContextResult(
            is_accurate=is_accurate,
            verdict=audit.verdict,
            issue_type=issue_type,
            confidence=audit.confidence,
            reasoning=audit.reasoning,
            overlap_score=audit.overlap_score,
        )

    def classify_citation_intent(self, citation_sentence: str) -> CitationIntentResult:
        """Classify citation rhetorical intent (support / contrast / method / background / mention)."""
        text = (citation_sentence or "").strip()
        if not text:
            return CitationIntentResult(
                intent="mention",
                confidence=0.5,
                reasoning="Empty citation sentence.",
            )

        low = text.lower()
        contrast_cues = (
            r"\b(?:contrast(?:s|ed|ing)?\s+with|contradict(?:s|ed)?|refut(?:e|es|ed)|"
            r"challeng(?:e|es|ed)|differ(?:s|ed)?\s+from|contrary\s+to|inconsistent\s+with)\b|"
            r"相反|不同于|与.+?不同|质疑|反驳|不一致"
        )
        method_cues = (
            r"\b(?:following|adopt(?:s|ed|ing)?|using\s+the\s+method|estimator|algorithm|"
            r"proposed\s+by|framework\s+of|measured\s+as\s+in)\b|"
            r"采用.+?方法|借鉴.+?做法|沿用|估计量|模型设定"
        )
        support_cues = (
            r"\b(?:consistent\s+with|confirm(?:s|ed|ing)?|support(?:s|ed|ing)?|"
            r"corroborat(?:e|es|ed)|as\s+shown\s+in|demonstrat(?:e|es|ed)|validat(?:e|es|ed))\b|"
            r"支持了|证实|证明了|与.+?一致|正如.+?所|佐证|印证"
        )
        mention_cues = r"\b(?:see\s+also|cf\.|e\.g\.)\b|参见|详见|见文献"

        if re.search(contrast_cues, low):
            return CitationIntentResult(intent="contrast", confidence=0.82, reasoning="Explicit contrast cue detected")
        if re.search(method_cues, low):
            return CitationIntentResult(intent="method", confidence=0.80, reasoning="Methodological adoption cue detected")
        if re.search(support_cues, low):
            return CitationIntentResult(intent="support", confidence=0.82, reasoning="Explicit support cue detected")
        if re.search(mention_cues, low):
            return CitationIntentResult(intent="mention", confidence=0.72, reasoning="Passing mention cue detected")
        return CitationIntentResult(intent="background", confidence=0.60, reasoning="General background reference")

    def score_citation_freshness(
        self,
        citation_year: int,
        publication_year: int,
        citation_count: int = 0,
    ) -> CitationFreshnessResult:
        """Score citation freshness in [0, 1], preserving credit for high-impact classics."""
        age = max(0, int(citation_year) - int(publication_year))
        is_classic = int(citation_count) >= 500

        # Exponential-like recency curve: 0-3 yrs >= 0.85, 5 yrs ~0.75, 10 yrs ~0.50
        recency = max(0.15, 1.0 - 0.05 * age)
        if is_classic:
            # Seminal papers receive a classic floor scaled by citation impact
            classic_floor = min(0.90, 0.70 + 0.05 * min(4, int(citation_count) // 1000))
            score = max(recency, classic_floor)
            reason = f"Classic high-impact reference (age={age}y, citations={citation_count})"
        else:
            score = recency
            reason = f"Age={age}y, citations={citation_count}"

        return CitationFreshnessResult(
            freshness_score=round(min(1.0, max(0.0, score)), 4),
            age_years=age,
            is_classic=is_classic,
            reasoning=reason,
        )

    # ── Provenance Graph Export ────────────────────────────────────────────

    def to_provenance_records(
        self,
        results: list[CitationCheckResult],
        claims: list[str] | None = None,
    ) -> list[dict[str, Any]]:
        """Export citation verification results as deterministic provenance graph nodes."""
        records: list[dict[str, Any]] = []
        for idx, res in enumerate(results):
            key_src = f"{res.doi or ''}|{res.title or ''}|{res.year or ''}|{idx}"
            node_id = f"cit_{hashlib.sha256(key_src.encode('utf-8')).hexdigest()[:12]}"
            claim_text = claims[idx] if (claims and idx < len(claims)) else None
            claim_audit_dict: dict[str, Any] | None = None
            if claim_text and res.abstract:
                audit = self.audit_claim_support(claim_text, res.abstract)
                claim_audit_dict = {
                    "verdict": audit.verdict,
                    "confidence": audit.confidence,
                    "overlap_score": audit.overlap_score,
                    "reasoning": audit.reasoning,
                }
            records.append(
                {
                    "node_id": node_id,
                    "node_type": "citation_evidence",
                    "valid": res.valid,
                    "verified": res.verified,
                    "status": res.status or ("verified" if res.verified else "unverified"),
                    "source": res.source,
                    "score": res.score,
                    "doi": res.doi,
                    "title": res.title,
                    "authors": res.authors,
                    "year": res.year,
                    "venue": res.venue,
                    "is_retracted": res.is_retracted,
                    "retraction_reason": res.retraction_reason,
                    "superseded_by": res.superseded_by,
                    "flags": list(res.flags),
                    "claim": claim_text,
                    "claim_audit": claim_audit_dict,
                }
            )
        return records


# ── CLI Interface ──────────────────────────────────────────────────────────────


def main():
    import argparse

    parser = argparse.ArgumentParser(description="Citation Verifier CLI")
    parser.add_argument("citation", nargs="?", help="Citation string or DOI to verify")
    parser.add_argument("--batch", "-b", help="File with one citation per line")
    args = parser.parse_args()

    verifier = CitationVerifier()

    if args.batch:
        with open(args.batch, encoding="utf-8") as f:
            citations = [line.strip() for line in f if line.strip()]
        for citation in citations:
            r = verifier.verify(citation)
            status = "✅" if r.valid and r.verified else "⚠️"
            print(f"{status} [{r.score:.2f}] {r.source} ({r.status}) — {r.message}")
    elif args.citation:
        r = verifier.verify(args.citation)
        status = "✅" if r.valid and r.verified else "⚠️"
        print(f"{status} [{r.score:.2f}] {r.source} ({r.status})")
        print(f"  Valid: {r.valid}  |  Verified: {r.verified}")
        print(f"  Message: {r.message}")
        if r.title:
            print(f"  Title: {r.title}")
        if r.authors:
            print(f"  Authors: {r.authors}")
        if r.year:
            print(f"  Year: {r.year}")
        if r.is_retracted:
            print(f"  RETRACTED: {r.retraction_reason}")
        if r.superseded_by:
            print(f"  SUPERSEDED_BY: {r.superseded_by}")
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
