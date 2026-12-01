"""Comprehensive offline unit tests for Wave-1 Verifiable Claim-Evidence-Citation Auditor.

Covers:
1. Backward-compatible str/dict API and all 3 repaired caller paths:
   - LiteratureReviewAgent._verify_and_record (paper_agents.py)
   - AgentPipeline.verify_citations (agent_pipeline.py)
   - CitationValidationWorkflow & test_citation_verifier (enhanced_workflow.py)
2. Anti-DOI-Hijacking Resolver (CrossRef -> OpenAlex with inverted_index -> Semantic Scholar)
   and fail-closed policy on network/JSON errors.
3. Bilingual EN/ZH free-text verification (rejecting fabricated citations, never regex-only valid=True).
4. Retraction detection & NBER Working Paper supersession detection.
5. Claim-vs-Abstract Entailment (SUPPORTED / CONTRADICTED / UNSUPPORTED_OVERCLAIM) in EN & ZH.
6. Provenance node export helper (`to_provenance_records`).
7. Citation stance classifier fixes (`while`/`但`/`然而?` false-contrast regression + abstract audit).

All external HTTP calls are mocked. Zero real network I/O.
"""

from __future__ import annotations

import asyncio
import json
import urllib.error
from typing import Any
from unittest.mock import MagicMock, patch

import pytest

from scripts.citation_stance import (
    CitationContext,
    CitationStance,
    CitationStanceClassifier,
    StanceDetector,
)
from scripts.core.citation_verifier import (
    CitationCheckResult,
    CitationVerifier,
    _reconstruct_openalex_abstract,
)


# ── Mock HTTP Router Helper ───────────────────────────────────────────────────


class _FakeHTTPResponse:
    def __init__(self, payload: dict[str, Any] | bytes):
        if isinstance(payload, dict):
            self._bytes = json.dumps(payload).encode("utf-8")
        else:
            self._bytes = payload

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def read(self) -> bytes:
        return self._bytes


def _route_urlopen(routes: list[tuple[str, dict[str, Any] | bytes | Exception]]):
    """Build a mock ``urllib.request.urlopen`` matching URL substrings in order."""

    def _urlopen(req, timeout=None):  # noqa: ARG001
        url = req.full_url if hasattr(req, "full_url") else str(req)
        for substr, response in routes:
            if substr in url:
                if isinstance(response, Exception):
                    raise response
                return _FakeHTTPResponse(response)
        raise urllib.error.URLError(f"Unmocked URL in offline test: {url}")

    return _urlopen


# ══════════════════════════════════════════════════════════════════════════════
# 1. Anti-DOI-Hijacking Resolver & Cascade
# ══════════════════════════════════════════════════════════════════════════════


class TestAntiDoiHijackingAndCascade:
    def test_crossref_to_openalex_cascade_reconstructs_abstract(self):
        """When CrossRef fails, resolver falls back to OpenAlex and reconstructs abstract_inverted_index."""
        oa_payload = {
            "id": "https://openalex.org/W123456789",
            "title": "Carbon Trading and Corporate Green Innovation",
            "publication_year": 2022,
            "cited_by_count": 145,
            "is_retracted": False,
            "authorships": [
                {"author": {"display_name": "Alice Zhang"}},
                {"author": {"display_name": "Bob Li"}},
            ],
            "primary_location": {"source": {"display_name": "Journal of Finance", "type": "journal"}},
            "abstract_inverted_index": {
                "Carbon": [0],
                "emissions": [1],
                "trading": [2],
                "significantly": [3],
                "increases": [4],
                "corporate": [5],
                "green": [6],
                "innovation": [7],
                "patents.": [8],
            },
        }
        mock_open = _route_urlopen([
            ("api.crossref.org", OSError("CrossRef 503")),
            ("api.openalex.org/works/https://doi.org/", oa_payload),
        ])
        v = CitationVerifier()
        with patch("urllib.request.urlopen", mock_open):
            res = v.verify({
                "doi": "10.1111/jofi.2022.001",
                "title": "Carbon Trading and Corporate Green Innovation",
                "authors": ["Alice Zhang", "Bob Li"],
                "year": 2022,
            })

        assert res.valid is True
        assert res.verified is True
        assert res.source == "openalex"
        assert res.status == "verified"
        assert res.matched_title == "Carbon Trading and Corporate Green Innovation"
        assert res.abstract == "Carbon emissions trading significantly increases corporate green innovation patents."
        assert res.get("abstract") == res.abstract
        assert res.get("verified") is True
        assert res.get("levenshtein_score") >= 0.95

    def test_cascade_falls_back_to_semantic_scholar(self):
        """When CrossRef and OpenAlex both fail, falls back to Semantic Scholar."""
        s2_payload = {
            "title": "Attention Is All You Need",
            "authors": [{"name": "Ashish Vaswani"}, {"name": "Noam Shazeer"}],
            "year": 2017,
            "abstract": "We propose a new simple network architecture, the Transformer, based solely on attention mechanisms.",
            "venue": "NeurIPS",
            "citationCount": 95000,
        }
        mock_open = _route_urlopen([
            ("api.crossref.org", OSError("CrossRef down")),
            ("api.openalex.org", OSError("OpenAlex down")),
            ("api.semanticscholar.org", s2_payload),
        ])
        v = CitationVerifier()
        with patch("urllib.request.urlopen", mock_open):
            res = v.verify({
                "doi": "10.48550/arXiv.1706.03762",
                "title": "Attention Is All You Need",
                "authors": ["Vaswani et al."],
                "year": 2017,
            })

        assert res.valid is True
        assert res.verified is True
        assert res.source == "semantic_scholar"
        assert res.citation_count == 95000
        assert "Transformer" in (res.abstract or "")

    def test_doi_hijacking_mismatched_title_rejected_dict(self):
        """A real DOI paired with an unrelated fabricated title is rejected as DOI_MISMATCH_HIJACK."""
        cr_payload = {
            "message": {
                "title": ["Quantum Entanglement in Photonic Lattices"],
                "author": [{"given": "Marie", "family": "Curie"}],
                "published-print": {"date-parts": [[2021]]},
            }
        }
        v = CitationVerifier()
        with patch("urllib.request.urlopen", _route_urlopen([("api.crossref.org", cr_payload)])):
            res = v.verify({
                "doi": "10.1038/s41567-021-9999",
                "title": "Digital Finance and Corporate Carbon Neutrality in China",
                "authors": ["Zhang Wei"],
                "year": 2024,
            })

        assert res.valid is False
        assert res.verified is False
        assert res.status == "DOI_MISMATCH_HIJACK"
        assert "DOI_MISMATCH_HIJACK" in res.flags
        assert "DOI_MISMATCH_HIJACK" in res.message

    def test_doi_hijacking_mismatched_title_rejected_string(self):
        """Free-text citation string pairing a real DOI with a fake title is rejected as DOI_MISMATCH_HIJACK."""
        cr_payload = {
            "message": {
                "title": ["Protein Folding Dynamics in Cellular Membranes"],
                "author": [{"given": "John", "family": "Doe"}],
                "published-print": {"date-parts": [[2018]]},
            }
        }
        v = CitationVerifier()
        with patch("urllib.request.urlopen", _route_urlopen([("api.crossref.org", cr_payload)])):
            res = v.verify(
                'Smith et al. (2023). "ESG Ratings and Sovereign Bond Spreads". doi:10.1016/j.cell.2018.01'
            )

        assert res.valid is False
        assert res.verified is False
        assert res.status == "DOI_MISMATCH_HIJACK"

    def test_all_resolvers_fail_closed(self):
        """Network failures across all resolvers MUST fail-closed (valid=False, score=0.0, status=unverified)."""
        v = CitationVerifier()
        with patch("urllib.request.urlopen", side_effect=OSError("Network unreachable")):
            res = v.verify("10.1234/unreachable-doi")

        assert res.valid is False
        assert res.verified is False
        assert res.status == "unverified"
        assert res.score == 0.0
        assert "api_unavailable" in res.flags

    def test_reconstruct_openalex_abstract_helper(self):
        inv = {"Green": [0], "finance": [1], "spurs": [2], "patents.": [3]}
        assert _reconstruct_openalex_abstract(inv) == "Green finance spurs patents."
        assert _reconstruct_openalex_abstract(None) == ""
        assert _reconstruct_openalex_abstract({}) == ""


# ══════════════════════════════════════════════════════════════════════════════
# 2. Bilingual EN/ZH Free-Text Verification
# ══════════════════════════════════════════════════════════════════════════════


class TestBilingualFreeTextVerification:
    def test_fabricated_english_citation_rejected_when_no_match(self):
        """Fabricated EN citation returns valid=False when external registries have no close match."""
        oa_search = {
            "results": [
                {
                    "title": "Unrelated Macroeconomics Paper on Inflation",
                    "publication_year": 2015,
                    "authorships": [{"author": {"display_name": "Other Author"}}],
                }
            ]
        }
        v = CitationVerifier()
        with patch("urllib.request.urlopen", _route_urlopen([("api.openalex.org/works?", oa_search)])):
            res = v.verify(
                '[1] Hallucinated, A. (2024). "Blockchain Quantum Carbon Derivatives in Mars Markets". Journal of Finance.'
            )

        assert res.valid is False
        assert res.verified is False
        assert res.status == "unverified"
        assert "not_found" in res.flags

    def test_fabricated_english_citation_offline_never_valid(self):
        """Well-formatted EN citation offline NEVER receives valid=True, 0.9 via regex alone."""
        v = CitationVerifier()
        with patch("urllib.request.urlopen", side_effect=OSError("offline")):
            res = v.verify(
                '[1] Smith et al. (2022). "A Completely Fabricated High-Impact Paper". AER.'
            )

        assert res.valid is False
        assert res.verified is False
        assert res.status == "unverified"
        assert res.score == 0.0

    def test_fabricated_chinese_citation_rejected_offline(self):
        """Fabricated Chinese citation fails closed offline."""
        v = CitationVerifier()
        with patch("urllib.request.urlopen", side_effect=OSError("offline")):
            res = v.verify("张三, 李四 (2023). 《完全虚构的碳金融实证研究》. 经济研究.")

        assert res.valid is False
        assert res.verified is False
        assert res.status == "unverified"

    def test_real_chinese_citation_verified_via_openalex(self):
        """Real Chinese citation with 《...》 title resolves cleanly against OpenAlex."""
        oa_search = {
            "results": [
                {
                    "title": "碳交易政策与企业绿色创新",
                    "publication_year": 2021,
                    "doi": "https://doi.org/10.1234/jjyj.2021.05",
                    "cited_by_count": 220,
                    "is_retracted": False,
                    "authorships": [{"author": {"display_name": "陈诗一"}}],
                    "primary_location": {"source": {"display_name": "经济研究", "type": "journal"}},
                }
            ]
        }
        v = CitationVerifier()
        with patch("urllib.request.urlopen", _route_urlopen([("api.openalex.org/works?", oa_search)])):
            res = v.verify("陈诗一 (2021). 《碳交易政策与企业绿色创新》. 经济研究.")

        assert res.valid is True
        assert res.verified is True
        assert res.source == "openalex"
        assert res.matched_title == "碳交易政策与企业绿色创新"
        assert res.year == 2021


# ══════════════════════════════════════════════════════════════════════════════
# 3. Retraction & NBER Working-Paper Supersession Detection
# ══════════════════════════════════════════════════════════════════════════════


class TestRetractionAndSupersession:
    def test_crossref_retraction_detected(self):
        cr_payload = {
            "message": {
                "title": ["RETRACTED: Manipulated Corporate Earnings in Emerging Markets"],
                "author": [{"given": "Bad", "family": "Actor"}],
                "published-print": {"date-parts": [[2020]]},
                "update-to": [{"type": "retraction", "label": "Retraction"}],
            }
        }
        v = CitationVerifier()
        with patch("urllib.request.urlopen", _route_urlopen([("api.crossref.org", cr_payload)])):
            res = v.verify("10.1000/retracted.2020")

        assert res.is_retracted is True
        assert res.valid is False
        assert res.verified is True
        assert res.status == "RETRACTED"
        assert "RETRACTED" in res.flags

    def test_openalex_retraction_detected(self):
        oa_payload = {
            "id": "https://openalex.org/W999",
            "title": "Flawed Empirical Study",
            "publication_year": 2019,
            "is_retracted": True,
            "authorships": [{"author": {"display_name": "Jane Roe"}}],
            "primary_location": {"source": {"display_name": "Some Journal", "type": "journal"}},
        }
        v = CitationVerifier()
        mock_open = _route_urlopen([
            ("api.crossref.org", OSError("404")),
            ("api.openalex.org/works/https://doi.org/", oa_payload),
        ])
        with patch("urllib.request.urlopen", mock_open):
            res = v.verify("10.1000/oa-retracted")

        assert res.is_retracted is True
        assert res.valid is False
        assert res.status == "RETRACTED"

    def test_nber_wp_supersession_detected_via_title_lookup(self):
        """NBER WP (10.3386/w...) detects published journal version via OpenAlex search."""
        cr_nber = {
            "message": {
                "title": ["The Causal Effect of Carbon Pricing on Innovation"],
                "author": [{"given": "Daron", "family": "Acemoglu"}],
                "published-online": {"date-parts": [[2019]]},
                "container-title": ["NBER Working Paper Series"],
                "type": "report",
            }
        }
        oa_search = {
            "results": [
                {
                    "title": "The Causal Effect of Carbon Pricing on Innovation",
                    "publication_year": 2022,
                    "doi": "https://doi.org/10.1257/aer.20201234",
                    "type": "article",
                    "primary_location": {
                        "source": {"display_name": "American Economic Review", "type": "journal"}
                    },
                }
            ]
        }
        mock_open = _route_urlopen([
            ("api.crossref.org/works/10.3386/w26123", cr_nber),
            ("api.openalex.org/works?", oa_search),
        ])
        v = CitationVerifier()
        with patch("urllib.request.urlopen", mock_open):
            res = v.verify("10.3386/w26123")

        assert res.verified is True
        assert res.status == "SUPERSEDED_WP"
        assert "SUPERSEDED_WP" in res.flags
        assert res.superseded_by is not None
        assert res.superseded_by["venue"] == "American Economic Review"
        assert res.superseded_by["doi"] == "10.1257/aer.20201234"
        assert res.superseded_by["year"] == 2022


# ══════════════════════════════════════════════════════════════════════════════
# 4. Claim-vs-Abstract Entailment & Provenance Export
# ══════════════════════════════════════════════════════════════════════════════


class TestClaimAbstractEntailmentAndProvenance:
    def test_english_claim_supported(self):
        v = CitationVerifier()
        abstract = (
            "Using a staggered difference-in-differences design on Chinese listed firms, "
            "we find that carbon emissions trading significantly increases corporate green patent innovation."
        )
        audit = v.audit_claim_support(
            "Carbon emissions trading significantly increases corporate green patent innovation.",
            abstract,
        )
        assert audit.verdict == "SUPPORTED"
        assert audit.claim_polarity == "positive"
        assert audit.abstract_polarity == "positive"

        ctx = v.verify_citation_context(
            "Zhang et al. (2022) show that carbon trading increases corporate green patent innovation.",
            abstract,
        )
        assert ctx.is_accurate is True
        assert ctx.verdict == "SUPPORTED"

    def test_english_claim_contradicted_opposite_sign(self):
        v = CitationVerifier()
        abstract = (
            "Our empirical estimates show that strict environmental regulation significantly reduces "
            "and crowds out corporate R&D investment and green patent filings among small firms."
        )
        audit = v.audit_claim_support(
            "Environmental regulation significantly increases corporate R&D investment and green patent filings.",
            abstract,
        )
        assert audit.verdict == "CONTRADICTED"
        assert audit.claim_polarity == "positive"
        assert audit.abstract_polarity == "negative"

        ctx = v.verify_citation_context(
            "Prior work proves environmental regulation increases corporate R&D investment.",
            abstract,
        )
        assert ctx.is_accurate is False
        assert ctx.issue_type == "contradicted"

    def test_english_claim_contradicted_null_effect(self):
        v = CitationVerifier()
        abstract = (
            "We examine the impact of board gender quotas on firm profitability and find no statistically "
            "significant effect on return on assets or corporate profitability."
        )
        audit = v.audit_claim_support(
            "Board gender quotas significantly increase firm profitability and return on assets.",
            abstract,
        )
        assert audit.verdict == "CONTRADICTED"
        assert audit.abstract_polarity == "null"

    def test_english_unsupported_overclaim_off_topic(self):
        v = CitationVerifier()
        abstract = "We study monetary policy transmission through interbank liquidity channels in Europe."
        audit = v.audit_claim_support(
            "Carbon trading boosts agricultural crop yields in South America.",
            abstract,
        )
        assert audit.verdict == "UNSUPPORTED_OVERCLAIM"

    def test_chinese_claim_supported_and_contradicted(self):
        v = CitationVerifier()
        zh_abs_pos = "基于中国A股上市公司数据，实证研究表明碳交易试点政策显著促进了企业绿色技术创新与绿色专利产出。"
        zh_abs_neg = "实证结果显示，严格的碳交易成本显著抑制了高耗能企业的绿色技术创新，并未促进企业专利产出。"

        r_sup = v.audit_claim_support("碳交易政策显著促进了企业绿色技术创新。", zh_abs_pos)
        assert r_sup.verdict == "SUPPORTED"

        r_con = v.audit_claim_support("碳交易政策显著促进了企业绿色技术创新。", zh_abs_neg)
        assert r_con.verdict == "CONTRADICTED"

    def test_to_provenance_records(self):
        v = CitationVerifier()
        res = CitationCheckResult(
            valid=True,
            verified=True,
            score=0.96,
            source="openalex",
            status="verified",
            title="Carbon Trading and Green Innovation",
            authors="Alice Zhang",
            year=2022,
            doi="10.1111/jofi.2022.001",
            abstract="Carbon trading significantly increases green innovation.",
        )
        nodes = v.to_provenance_records(
            [res],
            claims=["Carbon trading significantly increases green innovation."],
        )
        assert len(nodes) == 1
        node = nodes[0]
        assert node["node_id"].startswith("cit_")
        assert node["node_type"] == "citation_evidence"
        assert node["valid"] is True
        assert node["claim_audit"]["verdict"] == "SUPPORTED"


# ══════════════════════════════════════════════════════════════════════════════
# 5. All 3 Repaired Caller Paths
# ══════════════════════════════════════════════════════════════════════════════


class TestRepairedCallerPaths:
    def test_caller_1_paper_agents_verify_and_record(self):
        """LiteratureReviewAgent._verify_and_record passes dict and uses .get() on CitationCheckResult."""
        from scripts.core.agents.paper_agents import LiteratureReviewAgent
        from scripts.core.orchestrator import AgentConfig

        cr_payload = {
            "message": {
                "title": ["Green Finance and Innovation"],
                "author": [{"given": "Wei", "family": "Chen"}],
                "published-print": {"date-parts": [[2023]]},
                "abstract": "<jats:p>Green finance significantly promotes firm innovation.</jats:p>",
            }
        }
        verifier = CitationVerifier()
        agent = LiteratureReviewAgent(
            AgentConfig(
                name="lit",
                role="literature",
                goal="Verify academic citations",
                backstory="Rigorous economics literature reviewer",
            ),
            gateway=MagicMock(),
            citation_verifier=verifier,
        )
        with patch("urllib.request.urlopen", _route_urlopen([("api.crossref.org", cr_payload)])):
            rec = agent._verify_and_record({
                "doi": "10.1016/j.jfineco.2023.01",
                "title": "Green Finance and Innovation",
                "authors": ["Wei Chen"],
                "year": 2023,
                "venue": "JFE",
            })

        assert rec.verified is True
        assert rec.verification_source == "crossref"
        assert rec.levenshtein_score >= 0.95
        assert "Green finance significantly promotes firm innovation." in (rec.abstract or "")

    def test_caller_2_agent_pipeline_verify_citations(self):
        """AgentPipeline.verify_citations handles list[dict] and exposes matched_title/confidence/status."""
        from scripts.agent_pipeline import AgentPipeline

        cr_payload = {
            "message": {
                "title": ["Monetary Policy and Asset Prices"],
                "author": [{"given": "Ben", "family": "Bernanke"}],
                "published-print": {"date-parts": [[2005]]},
            }
        }
        pipeline = object.__new__(AgentPipeline)
        pipeline._verifier = CitationVerifier()
        pipeline._ensure_initialized = lambda: None  # type: ignore[method-assign]

        with patch("urllib.request.urlopen", _route_urlopen([("api.crossref.org", cr_payload)])):
            out = pipeline.verify_citations([
                {
                    "doi": "10.1111/jofi.2005.001",
                    "title": "Monetary Policy and Asset Prices",
                    "authors": ["Ben Bernanke"],
                    "year": 2005,
                }
            ])

        assert len(out) == 1
        item = out[0]
        assert item["title"] == "Monetary Policy and Asset Prices"
        assert item["verified"] is True
        assert item["valid"] is True
        assert item["status"] == "verified"
        assert item["source"] == "crossref"
        assert item["confidence"] >= 0.95

    def test_caller_3_enhanced_workflow_citation_validation(self):
        """CitationValidationWorkflow.validate_paper_citations works end-to-end with verify_citation_context."""
        from scripts.enhanced_workflow import CitationValidationWorkflow

        s2_payload = {
            "title": "Attention Is All You Need",
            "authors": [{"name": "Ashish Vaswani"}],
            "year": 2017,
            "abstract": "We propose the Transformer architecture based solely on attention mechanisms.",
            "venue": "NeurIPS",
            "citationCount": 90000,
        }
        mock_open = _route_urlopen([
            ("api.crossref.org", OSError("skip")),
            ("api.openalex.org", OSError("skip")),
            ("api.semanticscholar.org", s2_payload),
        ])
        wf = CitationValidationWorkflow()
        with patch("urllib.request.urlopen", mock_open):
            report = asyncio.run(
                wf.validate_paper_citations(
                    citations=[
                        {
                            "doi": "10.48550/arXiv.1706.03762",
                            "title": "Attention Is All You Need",
                            "authors": ["Vaswani et al."],
                            "year": 2017,
                            "claim": "Vaswani et al. (2017) proposed the Transformer architecture based on attention mechanisms.",
                        }
                    ],
                    content="Vaswani et al. (2017) proposed the Transformer architecture based on attention mechanisms.",
                )
            )

        assert report.total_citations == 1
        assert report.verified == 1
        assert report.unverified == 0
        assert report.context_issues == []
        assert report.overall_quality == "high"
        assert len(report.freshness_scores) == 1
        assert report.freshness_scores[0] >= 0.70  # High-impact classic floor


# ══════════════════════════════════════════════════════════════════════════════
# 6. Citation Stance Classifier Fixes
# ══════════════════════════════════════════════════════════════════════════════


class TestCitationStanceFixes:
    def test_while_does_not_short_circuit_to_contrast(self):
        """Concessive 'while' in a supporting sentence must NOT short-circuit to CONTRAST at 0.8."""
        detector = StanceDetector()
        ctx = CitationContext(
            citation_marker="Smith et al. (2020)",
            surrounding_text=(
                "While prior studies focused on US manufacturing, "
                "Smith et al. (2020) confirms our finding that carbon trading boosts green patents."
            ),
        )
        res = detector.detect(ctx)
        assert res.stance == CitationStance.SUPPORT

    def test_chinese_dan_and_ran_do_not_short_circuit_to_contrast(self):
        """Chinese '虽然...但...' supporting sentence and '显然' neutral sentence must NOT false-trigger CONTRAST."""
        detector = StanceDetector()

        ctx_sup = CitationContext(
            citation_marker="张三(2020)",
            surrounding_text="虽然样本期相对较短，但张三(2020)的实证结果强有力地证实了本文关于绿色创新的核心结论。",
        )
        res_sup = detector.detect(ctx_sup)
        assert res_sup.stance == CitationStance.SUPPORT

        ctx_neu = CitationContext(
            citation_marker="李四(2021)",
            surrounding_text="显然，李四(2021)分析了企业数字化转型对全要素生产率的影响机制。",
        )
        res_neu = detector.detect(ctx_neu)
        assert res_neu.stance == CitationStance.NEUTRAL

    def test_explicit_bilingual_contrast_detected(self):
        detector = StanceDetector()
        en_ctx = CitationContext(
            citation_marker="Jones (2019)",
            surrounding_text="In contrast to Jones (2019), our estimates contradict the crowding-out hypothesis.",
        )
        assert detector.detect(en_ctx).stance == CitationStance.CONTRAST

        zh_ctx = CitationContext(
            citation_marker="王五(2022)",
            surrounding_text="与王五(2022)的结论相反，本文未发现碳排放权交易抑制企业研发投入的证据。",
        )
        assert detector.detect(zh_ctx).stance == CitationStance.CONTRAST

    def test_abstract_consistency_audit_flags_misrepresented_support(self):
        """Citing a paper as SUPPORT when its abstract contradicts the claim flags abstract_mismatch."""
        classifier = CitationStanceClassifier()
        text = (
            "Our baseline result is consistent with Smith et al. (2020), "
            "who confirm that carbon trading significantly increases corporate green innovation."
        )
        abstracts = {
            "Smith et al. (2020)": (
                "We study carbon trading and find no statistically significant effect on corporate green innovation."
            )
        }
        analyses = classifier.classify_citations(text, use_llm_fallback=False, abstracts=abstracts)
        assert len(analyses) == 1
        a = analyses[0]
        assert a.stance == CitationStance.SUPPORT
        assert a.claim_audit is not None
        assert a.claim_audit["verdict"] == "CONTRADICTED"
        assert a.claim_audit["abstract_mismatch"] is True
        assert "WARNING" in a.reasoning

    def test_generate_report_empty_list_no_crash(self):
        classifier = CitationStanceClassifier()
        report = classifier.generate_report([])
        assert "0" in report
