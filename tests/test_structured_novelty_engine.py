"""Comprehensive offline tests for Wave-3 Structured 5-Tuple Bilingual Novelty Engine.

Verifies:
1. Saturated Chinese topic ("碳排放权交易试点对上市企业绿色专利的影响") against
   Chinese & bilingual corpora scores > 0.75 overlap on (T, Y, I, S) instead of 0.0.
2. 0% OpenAlex abstract loss via ``reconstruct_openalex_abstract`` in
   ``novelty_engine``, ``literature_download.search_openalex``, and
   ``NoveltyGate._normalize_paper``.
3. Export of ``novelty_matrix.json`` + publication-ready ``NOVELTY_POSITIONING.md``
   (comparison table of our paper vs 5-8 closest papers across T/Y/I/S/K + >=3
   grounded differentiation pivots (I', K', S')).
4. Venue-tier weighting (Top-5 Econ / Top-3 Fin / Top-5 CSSCI > General).
5. English short-vs-long Jaccard asymmetry fix.
6. Deterministic offline CJK ``NoveltyGate`` evaluation without any LLM keys.
7. OpenAlex BFS expansion fallback in ``scripts/citation_graph.py``.
"""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

from scripts import citation_graph
from scripts import literature_download
from scripts.core.evolution_gate import NoveltyGate
from scripts.core.novelty_engine import (
    AXES,
    StructuredNoveltyEngine,
    bilingual_token_similarity,
    classify_venue_tier,
    extract_research_tuple,
    reconstruct_openalex_abstract,
)


def _saturated_ets_bilingual_corpus() -> list[dict]:
    """Six realistic Chinese + English papers on China's carbon ETS pilot & green patents."""
    return [
        {
            "title": "碳排放权交易试点政策对上市企业绿色专利的影响——基于双重差分法的实证研究",
            "year": 2023,
            "venue": "经济研究",
            "doi": "10.1000/jjyj.2023.01",
            "abstract": (
                "本文以中国碳排放权交易试点为准自然实验，基于沪深A股上市企业面板数据，"
                "采用多期双重差分法检验碳市场对企业绿色专利申请和绿色技术创新的影响。"
                "机制检验发现融资约束缓解和研发投入增加是主要路径。"
            ),
        },
        {
            "title": "碳交易试点能否促进上市公司绿色技术创新？",
            "year": 2024,
            "venue": "管理世界",
            "doi": "10.1000/glsj.2024.02",
            "abstract": (
                "利用中国碳排放权交易试点政策和A股上市公司数据，通过PSM-DID和双重差分"
                "识别碳定价机制对绿色发明专利的影响，并验证了波特假说与遵循成本机制。"
            ),
        },
        {
            "title": "Emissions Trading Scheme and Corporate Green Patents: Evidence from Chinese Listed Firms",
            "year": 2024,
            "venue": "Journal of Financial Economics",
            "doi": "10.1016/j.jfineco.2024.001",
            "abstract_inverted_index": {
                "We": [0],
                "exploit": [1],
                "China's": [2],
                "carbon": [3],
                "emissions": [4],
                "trading": [5],
                "pilot": [6],
                "in": [7],
                "a": [8],
                "staggered": [9],
                "difference-in-differences": [10],
                "design": [11],
                "using": [12],
                "Chinese": [13],
                "listed": [14],
                "firms": [15],
                "to": [16],
                "study": [17],
                "green": [18],
                "patent": [19],
                "innovation": [20],
                "through": [21],
                "financing": [22],
                "constraints": [23],
                "and": [24],
                "R&D": [25],
                "investment.": [26],
            },
        },
        {
            "title": "碳市场建设、研发投入与重污染上市企业绿色专利质量",
            "year": 2023,
            "venue": "中国工业经济",
            "doi": "10.1000/zggyj.2023.04",
            "abstract": (
                "以碳排放权交易试点为准自然实验，基于重污染行业上市企业样本和双重差分模型，"
                "评估碳交易政策对绿色专利数量与质量的影响，并分析政府补助的调节效应。"
            ),
        },
        {
            "title": "Cap-and-Trade Policy Pilot and Green Innovation among China A-Share Companies",
            "year": 2022,
            "venue": "Energy Economics",
            "doi": "10.1016/j.eneco.2022.005",
            "abstract": (
                "Using China A-share listed companies and a quasi-natural experiment of carbon "
                "trading pilots, we apply difference-in-differences to evaluate corporate green "
                "innovation and R&D spending."
            ),
        },
        {
            "title": "碳排放权交易政策与企业碳减排：来自中国上市公司的证据",
            "year": 2023,
            "venue": "金融研究",
            "doi": "10.1000/jryj.2023.06",
            "abstract": (
                "采用双重差分法研究碳排放权交易试点对沪深A股上市公司碳排放与绿色创新的影响。"
            ),
        },
    ]


# ── 1. OpenAlex Abstract Reconstruction (0% loss) ────────────────────────────


class TestOpenAlexAbstractReconstruction:
    def test_reconstruct_standard_inverted_index(self):
        inv = {
            "Carbon": [0],
            "trading": [1, 6],
            "stimulates": [2],
            "green": [3],
            "patents": [4],
            "via": [5],
            "incentives.": [7],
        }
        text = reconstruct_openalex_abstract(inv)
        assert text == "Carbon trading stimulates green patents via trading incentives."

    def test_reconstruct_handles_cjk_and_passthrough(self):
        inv = {"碳排放权交易": [0], "促进": [1], "绿色专利": [2]}
        assert reconstruct_openalex_abstract(inv) == "碳排放权交易 促进 绿色专利"
        assert reconstruct_openalex_abstract("  plain   abstract  ") == "plain abstract"
        assert reconstruct_openalex_abstract(None) == ""
        assert reconstruct_openalex_abstract({}) == ""

    def test_reconstruct_ignores_malformed_positions(self):
        inv = {"Valid": [0], "text": [1], "bad": ["x", -1], "": [2]}
        assert reconstruct_openalex_abstract(inv) == "Valid text"

    def test_literature_download_search_openalex_reconstructs_abstract(self):
        mock_resp = MagicMock()
        mock_resp.raise_for_status.return_value = None
        mock_resp.json.return_value = {
            "results": [
                {
                    "id": "https://openalex.org/W123456",
                    "title": "Carbon ETS and Green Patents",
                    "authorships": [{"author": {"display_name": "Alice Smith"}}],
                    "abstract_inverted_index": {
                        "Carbon": [0],
                        "ETS": [1],
                        "increases": [2],
                        "green": [3],
                        "patents.": [4],
                    },
                    "publication_year": 2024,
                    "primary_location": {"source": {"display_name": "Journal of Finance"}},
                    "doi": "https://doi.org/10.1111/jofi.12345",
                    "cited_by_count": 42,
                    "best_oa_location": None,
                }
            ]
        }

        with patch.object(literature_download._SESSION, "get", return_value=mock_resp):
            results = literature_download.search_openalex("carbon ets green patents", limit=5)

        assert len(results) == 1
        assert isinstance(results[0]["abstract"], str)
        assert results[0]["abstract"] == "Carbon ETS increases green patents."
        assert results[0]["doi"] == "10.1111/jofi.12345"
        assert results[0]["venue"] == "Journal of Finance"

    def test_novelty_gate_normalize_paper_zero_abstract_loss(self):
        item_with_inv = {
            "title": "OpenAlex Paper",
            "publication_year": 2024,
            "primary_location": {"source": {"display_name": "American Economic Review"}},
            "abstract_inverted_index": {"Green": [0], "patents": [1], "rise": [2]},
            "doi": "https://doi.org/10.1257/aer.2024",
        }
        norm1 = NoveltyGate._normalize_paper(item_with_inv, source="openalex")
        assert norm1["abstract"] == "Green patents rise"
        assert norm1["venue"] == "American Economic Review"

        item_dict_abs = {
            "title": "Leaked Dict Abstract",
            "year": 2024,
            "abstract": {"Carbon": [0], "market": [1]},
        }
        norm2 = NoveltyGate._normalize_paper(item_dict_abs, source="openalex")
        assert norm2["abstract"] == "Carbon market"


# ── 2. Bilingual 5-Tuple Extraction & Saturation Matrix ──────────────────────


class TestStructuredNoveltyEngine:
    def test_saturated_chinese_topic_scores_above_075_on_tyis(self):
        topic = "碳排放权交易试点对上市企业绿色专利的影响"
        q_tuple = extract_research_tuple(topic)
        assert "carbon_ets" in q_tuple.axis_concepts["T"]
        assert "green_patent" in q_tuple.axis_concepts["Y"]
        assert "did" in q_tuple.axis_concepts["I"]
        assert "china_a_share" in q_tuple.axis_concepts["S"]

        engine = StructuredNoveltyEngine()
        report = engine.analyze(topic, _saturated_ets_bilingual_corpus())

        assert report.tyis_overlap > 0.75, f"Expected >0.75 TYIS overlap, got {report.tyis_overlap}"
        assert report.overall_saturation > 0.75
        assert report.regime == "red_ocean"
        for ax in ("T", "Y", "I", "S"):
            assert report.saturation_matrix[ax].max_overlap > 0.75

    def test_cross_lingual_chinese_query_against_english_openalex_paper(self):
        topic = "碳排放权交易试点对上市企业绿色专利的影响"
        english_only = [_saturated_ets_bilingual_corpus()[2]]  # JFE paper with inverted_index
        engine = StructuredNoveltyEngine()
        report = engine.analyze(topic, english_only)

        assert report.tyis_overlap > 0.75
        assert report.overall_saturation > 0.75
        assert report.closest_papers[0].venue_tier == "top3_fin"

    def test_english_short_vs_long_asymmetry_fixed(self):
        short_idea = "carbon trading green patent innovation"
        long_abstract = (
            "In this paper we assemble a comprehensive panel dataset of over three thousand "
            "publicly traded manufacturing corporations across thirty provinces over fifteen "
            "years to examine how China's regional carbon trading pilot affects corporate "
            "green patent filings and long-run technological innovation. We control for firm "
            "size, leverage, profitability, cash holdings, board independence, regional GDP "
            "growth, and industry-by-year fixed effects, finding robust positive impacts."
        )
        sim = bilingual_token_similarity(short_idea, long_abstract)
        assert sim > 0.60, f"Short-vs-long similarity should not collapse; got {sim}"

    def test_venue_tier_weighting_orders_top_journals_above_general(self):
        assert classify_venue_tier("American Economic Review")[0] == "top5_econ"
        assert classify_venue_tier("Journal of Finance")[0] == "top3_fin"
        assert classify_venue_tier("经济研究")[0] == "top5_cssci"
        assert classify_venue_tier("Obscure Local Bulletin")[0] == "general"

        engine = StructuredNoveltyEngine()
        topic = "Carbon trading pilot and green patent innovation in Chinese listed firms"
        base_paper = {
            "title": "Carbon trading and corporate outcomes",
            "year": 2024,
            "abstract": "We study carbon trading pilot effects on corporate innovation.",
        }
        top_paper = {**base_paper, "venue": "American Economic Review"}
        gen_paper = {**base_paper, "venue": "Obscure Local Bulletin"}

        q_tuple = extract_research_tuple(topic)
        m_top = engine.score_paper(topic, q_tuple, top_paper)
        m_gen = engine.score_paper(topic, q_tuple, gen_paper)
        assert m_top.weighted_overlap > m_gen.weighted_overlap

    def test_blue_ocean_topic_scores_low(self):
        topic = "High-speed rail expansion and labor income share in US public firms via RDD"
        engine = StructuredNoveltyEngine()
        report = engine.analyze(topic, _saturated_ets_bilingual_corpus())

        assert report.tyis_overlap < 0.30
        assert report.regime == "blue_ocean"

    def test_exports_novelty_matrix_json_and_positioning_md(self, tmp_path: Path):
        topic = "碳排放权交易试点对上市企业绿色专利的影响"
        engine = StructuredNoveltyEngine()
        report = engine.analyze(topic, _saturated_ets_bilingual_corpus())

        paths = engine.export_artifacts(report, tmp_path)
        json_path = paths["novelty_matrix_json"]
        md_path = paths["novelty_positioning_md"]

        assert json_path.exists()
        assert md_path.exists()

        payload = json.loads(json_path.read_text(encoding="utf-8"))
        assert payload["query"] == topic
        assert payload["tyis_overlap"] > 0.75
        assert payload["regime"] == "red_ocean"
        assert set(payload["saturation_matrix"].keys()) == set(AXES)
        assert 5 <= len(payload["closest_papers"]) <= 8
        assert len(payload["pivots"]) >= 3
        pivot_axes = {pv["axis"] for pv in payload["pivots"]}
        assert {"I'", "K'", "S'"}.issubset(pivot_axes)

        md_text = md_path.read_text(encoding="utf-8")
        assert "NOVELTY_POSITIONING.md" in md_text
        assert "Our Paper (Proposed)" in md_text
        assert "Multi-Axis Saturation Matrix" in md_text
        assert "Pivot 1 (`I'`)" in md_text
        assert "Pivot 2 (`K'`)" in md_text
        assert "Pivot 3 (`S'`)" in md_text
        # Comparison table includes at least 5 closest papers
        assert "经济研究" in md_text
        assert "Journal of Financial Economics" in md_text


# ── 3. Offline CJK NoveltyGate Integration (No LLM Keys) ─────────────────────


class TestNoveltyGateOfflineCJK:
    def test_saturated_chinese_topic_rejected_offline_without_llm(self, tmp_path: Path):
        topic = "碳排放权交易试点对上市企业绿色专利的影响"
        corpus = _saturated_ets_bilingual_corpus()

        gate = NoveltyGate(similarity_threshold=0.3, lookback_years=5)
        with patch(
            "scripts.literature_download.search_semantic",
            return_value=corpus[:3],
        ), patch(
            "scripts.literature_download.search_openalex",
            return_value=corpus[3:],
        ), patch.object(
            NoveltyGate,
            "_llm_heuristic_similarity",
            side_effect=AssertionError("LLM heuristic must not be called when search succeeds"),
        ):
            result = gate.evaluate({"ideas": [topic], "export_dir": str(tmp_path)})

        assert result.passed is False
        assert result.details["results"][0]["similarity"] > 0.75
        assert result.details["results"][0]["tyis_overlap"] > 0.75
        assert result.details["results"][0]["regime"] == "red_ocean"
        assert len(result.details["results"][0]["pivots"]) >= 3
        assert any("差异化切入" in s for s in result.suggestions)
        assert (tmp_path / "novelty_matrix.json").exists()
        assert (tmp_path / "NOVELTY_POSITIONING.md").exists()


# ── 4. Citation Graph OpenAlex BFS Fallback ──────────────────────────────────


class TestCitationGraphOpenAlexFallback:
    def test_build_graph_falls_back_to_openalex_bfs_when_ss_unavailable(self):
        seed_work = {
            "id": "https://openalex.org/W1001",
            "title": "Carbon ETS Pilot and Green Patents",
            "publication_year": 2023,
            "primary_location": {"source": {"display_name": "Journal of Financial Economics"}},
            "cited_by_count": 50,
            "authorships": [{"author": {"display_name": "Zhang Wei"}}],
            "doi": "https://doi.org/10.1016/j.jfineco.2023.1001",
            "abstract_inverted_index": {"Carbon": [0], "ETS": [1], "patents": [2]},
            "referenced_works": ["https://openalex.org/W2001"],
        }
        citing_work = {
            "id": "https://openalex.org/W3001",
            "title": "Follow-up on Carbon ETS Spillovers",
            "publication_year": 2024,
            "primary_location": {"source": {"display_name": "Management Science"}},
            "cited_by_count": 12,
            "authorships": [{"author": {"display_name": "Li Ming"}}],
            "doi": "https://doi.org/10.1287/mnsc.2024.3001",
        }
        ref_work = {
            "id": "https://openalex.org/W2001",
            "title": "Foundational Porter Hypothesis Study",
            "publication_year": 2018,
            "primary_location": {"source": {"display_name": "American Economic Review"}},
            "cited_by_count": 300,
            "authorships": [{"author": {"display_name": "Porter M"}}],
            "doi": "https://doi.org/10.1257/aer.2018.2001",
        }

        def fake_oa_get(url: str, params: dict | None = None, **kwargs):
            resp = MagicMock()
            resp.status_code = 200
            params = params or {}
            if url.endswith("/works/W1001"):
                resp.json.return_value = seed_work
            elif url.endswith("/works") and "search" in params:
                resp.json.return_value = {"results": [seed_work]}
            elif url.endswith("/works") and params.get("filter") == "cites:W1001":
                resp.json.return_value = {"results": [citing_work]}
            elif url.endswith("/works") and params.get("filter") == "openalex_id:W2001":
                resp.json.return_value = {"results": [ref_work]}
            else:
                resp.status_code = 404
                resp.json.return_value = {}
            return resp

        with patch.object(citation_graph, "_ss_get", return_value=None), patch.object(
            citation_graph._SESSION, "get", side_effect=fake_oa_get
        ):
            graph = citation_graph.build_graph(
                "carbon ets green patents",
                max_depth=1,
                max_papers=10,
                seed_limit=5,
            )

        assert set(graph.nodes.keys()) == {"W1001", "W3001", "W2001"}
        edge_pairs = {(e.from_id, e.to_id) for e in graph.edges}
        assert ("W3001", "W1001") in edge_pairs  # citing -> seed
        assert ("W1001", "W2001") in edge_pairs  # seed -> reference
