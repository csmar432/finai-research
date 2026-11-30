r"""Unit tests for PR-3: Top-Journal Templates, Referee Rubrics & AEA Replication Package.

Covers:
1. scripts/core/llm_reviewer.py:
   - AER/QJE/JPE/Econometrica/JF/JFE/RFS/经济研究 venue configs
   - Economics/finance referee rubrics & prompts (ZERO ML-conference jargon)
   - Backward compatibility for ML venues & ReviewResult parsing
2. scripts/journal_template.py + templates/latex/{aer,jingji_yanjiu}.tex:
   - AER template registration, Online Appendix, JEL codes, booktabs/threeparttable
   - Fixed jingji_yanjiu.tex (ctexart options, \zhdash, gbt7714-author-year, 中图/JEL分类号, 三线表)
   - LatexLintChecker passes with 0 ERRORs on both disk files and generated examples
3. scripts/core/replication_package.py:
   - generate_aea_readme() emits AEA Data Editor-compliant README.md + replication_manifest.json
   - All required sections, SHA-256 checksum, dropped slots, JSON path input, seed audit
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.core.latex_lint import LatexLintChecker, Severity
from scripts.core.llm_reviewer import LLMReviewer, ReviewResult, VENUE_CONFIGS
from scripts.core.replication_package import (
    AEA_REQUIRED_SECTIONS,
    ReplicationPackageArtifacts,
    generate_aea_readme,
)
from scripts.journal_template import JOURNAL_METADATA, TEMPLATES, get_template


# ═════════════════════════════════════════════════════════════════════════════
# 1. Economics & Finance Referee Rubrics (llm_reviewer.py)
# ═════════════════════════════════════════════════════════════════════════════

ML_JARGON_FORBIDDEN = (
    "hyperparameters",
    "ablation",
    "program committee",
    "超参数",
    "消融",
    "程序委员会",
)


def _sample_review_json(recommendation: str = "Accept") -> str:
    return json.dumps(
        {
            "scores": {
                "methodology_rigor": {"score": 8.0, "confidence": 0.9, "reasoning": "Credible staggered DID."},
                "novelty": {"score": 7.5, "confidence": 0.85, "reasoning": "Clear marginal contribution."},
                "clarity": {"score": 8.0, "confidence": 0.9, "reasoning": "Reports economic magnitude."},
                "reproducibility": {"score": 8.0, "confidence": 0.85, "reasoning": "AEA README ready."},
                "significance": {"score": 7.5, "confidence": 0.85, "reasoning": "Robust to HonestDiD."},
                "overall": {"score": 8.0, "confidence": 0.88, "reasoning": "Strong top-journal fit."},
            },
            "overall_score": 8.0,
            "overall_recommendation": recommendation,
            "summary": "Solid empirical identification and magnitude discussion.",
            "strengths": ["Clear identification", "Strong robustness"],
            "weaknesses": ["Add Oster bounds in appendix"],
            "detailed_feedback": "Detailed economics referee report.",
            "confidence": 0.88,
            "metadata": {},
        },
        ensure_ascii=False,
    )


class TestEconFinanceRefereeRubrics:
    @pytest.mark.parametrize(
        "venue",
        ["AER", "QJE", "JPE", "Econometrica", "JF", "JFE", "RFS", "经济研究"],
    )
    def test_top_econ_finance_venues_registered(self, venue: str):
        assert venue in VENUE_CONFIGS
        cfg = VENUE_CONFIGS[venue]
        assert cfg["threshold_accept"] >= 7.0
        assert cfg["threshold_accept"] > cfg["threshold_borderline"]
        assert cfg.get("rubric") in ("econ_en", "econ_zh")

    @pytest.mark.parametrize(
        "venue",
        ["AER", "QJE", "JPE", "Econometrica", "JF", "JFE", "RFS"],
    )
    def test_english_econ_prompt_has_no_ml_jargon_and_covers_rubric(self, venue: str):
        reviewer = LLMReviewer(enable_cache=False)
        prompt, lang = reviewer.build_prompt(
            paper_content="We study carbon trading using staggered DID.",
            venue=venue,
        )
        assert lang == "en"
        lower = prompt.lower()
        for forbidden in ML_JARGON_FORBIDDEN:
            assert forbidden not in lower, f"ML jargon '{forbidden}' leaked into {venue} prompt"

        # Required economics referee pillars
        assert "identification" in lower
        assert "economic magnitude" in lower
        assert "mechanism" in lower
        assert "heterogeneity" in lower
        assert "falsification" in lower or "robustness" in lower
        assert "replication" in lower and "data" in lower

    @pytest.mark.parametrize("venue", ["经济研究", "金融研究", "管理世界"])
    def test_chinese_econ_prompt_has_no_ml_jargon_and_covers_rubric(self, venue: str):
        reviewer = LLMReviewer(enable_cache=False)
        prompt, lang = reviewer.build_prompt(
            paper_content="本文基于上市公司面板数据采用交错双重差分方法研究碳交易政策效应。",
            venue=venue,
        )
        assert lang == "zh"
        lower = prompt.lower()
        for forbidden in ML_JARGON_FORBIDDEN:
            assert forbidden not in lower, f"ML jargon '{forbidden}' leaked into {venue} prompt"

        # Required Chinese economics referee pillars
        assert "匿名审稿" in prompt
        assert "识别策略" in prompt
        assert "经济显著性" in prompt
        assert "机制检验" in prompt
        assert "异质性" in prompt
        assert "稳健性" in prompt and "安慰剂" in prompt
        assert "可复现性" in prompt or "复现" in prompt

    def test_ml_venues_preserve_backward_compatible_routing(self):
        reviewer = LLMReviewer(enable_cache=False)
        prompt, lang = reviewer.build_prompt(
            paper_content="We propose a vision transformer.",
            venue="CVPR",
        )
        assert lang == "en"
        assert "CVPR" in prompt
        assert "program committee" in prompt.lower()

    def test_review_routes_aer_and_jjyj_end_to_end(self):
        reviewer = LLMReviewer(enable_cache=False)
        captured: list[tuple[str, str]] = []

        def fake_call(prompt: str, model: str, language: str) -> str:
            captured.append((prompt, language))
            return _sample_review_json(
                "Revise and Resubmit" if language == "en" else "修改后再审"
            )

        reviewer._call_llm = fake_call

        res_aer = reviewer.review("AER draft text", venue="AER", use_cache=False)
        res_jjyj = reviewer.review("经济研究稿件正文", venue="经济研究", use_cache=False)

        assert isinstance(res_aer, ReviewResult)
        assert res_aer.overall_recommendation == "Revise and Resubmit"
        assert "validation_warnings" not in res_aer.metadata
        assert captured[0][1] == "en"
        assert "hyperparameters" not in captured[0][0].lower()

        assert isinstance(res_jjyj, ReviewResult)
        assert res_jjyj.overall_recommendation == "修改后再审"
        assert "validation_warnings" not in res_jjyj.metadata
        assert captured[1][1] == "zh"
        assert "程序委员会" not in captured[1][0]


# ═════════════════════════════════════════════════════════════════════════════
# 2. AER & 《经济研究》 LaTeX Templates (journal_template.py + templates/latex/)
# ═════════════════════════════════════════════════════════════════════════════


class TestTopJournalLatexTemplates:
    def test_aer_template_registered_and_complete(self):
        tmpl = get_template("AER")
        assert tmpl is not None
        assert get_template("aer") is tmpl
        assert "AER" in TEMPLATES
        assert tmpl.bibliography_style == "aer"

        tex = tmpl.latex_code
        assert r"\documentclass" in tex
        assert "Online Appendix" in tex
        assert "JEL Classification" in tex
        assert r"\usepackage{booktabs}" in tex
        assert r"\usepackage{threeparttable}" in tex
        assert r"\thanks{" in tex
        assert r"\bibliographystyle{aer}" in tex

    def test_jingji_yanjiu_template_fixed_and_compliant(self):
        tmpl = get_template("经济研究")
        assert tmpl is not None
        assert tmpl.bibliography_style == "gbt7714-author-year"

        tex = tmpl.latex_code
        # Invalid ctexart options removed
        assert "alanguage=" not in tex
        assert "aaffiliation=" not in tex
        assert "aoptions=" not in tex
        assert r"\documentclass[UTF8, a4paper, 12pt]{ctexart}" in tex

        # Unclosed \zhdash fixed
        assert r"\DeclareDocumentCommand \zhdash}" not in tex
        assert r"\NewDocumentCommand{\zhdash}" in tex

        # Author-year GB/T 7714 bibliography
        assert r"\bibliographystyle{gbt7714-author-year}" in tex
        assert "gbt7714-numerical" not in tex

        # 中图分类号, JEL分类号, and 三线表
        assert "中图分类号" in tex
        assert "JEL 分类号" in tex
        assert r"\usepackage{booktabs}" in tex
        assert r"\usepackage{threeparttable}" in tex
        assert r"\toprule" in tex and r"\midrule" in tex and r"\bottomrule" in tex

    def test_disk_templates_pass_latex_lint_zero_errors(self):
        for rel in ("templates/latex/aer.tex", "templates/latex/jingji_yanjiu.tex"):
            tex_path = ROOT / rel
            assert tex_path.exists(), f"Missing template file: {tex_path}"
            checker = LatexLintChecker(tex_path)
            issues = checker.check_all()
            errors = [i for i in issues if i.severity == Severity.ERROR]
            assert errors == [], f"{rel} failed LatexLintChecker: {errors}"

    def test_generated_templates_pass_latex_lint_zero_errors(self, tmp_path: Path):
        for name, fname in (("AER", "aer_out.tex"), ("经济研究", "jjyj_out.tex")):
            tmpl = get_template(name)
            assert tmpl is not None
            out = tmpl.generate_example(tmp_path / fname)
            checker = LatexLintChecker(out)
            issues = checker.check_all()
            errors = [i for i in issues if i.severity == Severity.ERROR]
            assert errors == [], f"Generated {name} failed LatexLintChecker: {errors}"

    def test_journal_metadata_count_preserved(self):
        assert len(JOURNAL_METADATA) == 30


# ═════════════════════════════════════════════════════════════════════════════
# 3. AEA Data Editor Replication Package Generator (replication_package.py)
# ═════════════════════════════════════════════════════════════════════════════


class TestAEAReplicationPackage:
    def _sample_pkg(self) -> dict:
        return {
            "mode": "core",
            "unit": "firm",
            "title": "Carbon Trading and Corporate Green Innovation",
            "authors": ["Alice Economist", "Bob Finance"],
            "y_construct": "Green Patent Applications (log)",
            "x_construct": "China Carbon ETS Pilot (Staggered DID)",
            "main_col": "(4) Sun-Abraham ATT",
            "main_p": 0.004,
            "slots": {
                "desc": "output/tables/table1_desc.tex",
                "baseline_stepwise": "output/tables/table2_baseline.tex",
                "robust_matrix": "output/tables/table3_robust.tex",
                "mechanism": "output/tables/table4_mechanism.tex",
                "sample_flow": "output/tables/tableA1_sample.tex",
                "parallel_trends": "output/figures/fig1_event_study.pdf",
                "psm": "",
            },
            "dropped": [
                {"slot": "psm", "reason": "Staggered cohort matching handled via Sun-Abraham"},
            ],
            "inference": {
                "staggered_estimator": "sun_abraham",
                "few_cluster_method": "wild_cluster_bootstrap",
            },
        }

    def test_generate_aea_readme_creates_compliant_files(self, tmp_path: Path):
        pkg = self._sample_pkg()
        provenance = [
            {
                "name": "CSMAR A-Share Listed Firm Panel",
                "source": "CSMAR (GTA Education Tech)",
                "coverage": "2010-2022",
                "access": "Restricted proprietary license (institutional subscription required)",
                "file": "data/raw/csmar_firms.parquet",
            },
            {
                "name": "CNIPA Green Patent Registry",
                "source": "China National Intellectual Property Administration",
                "coverage": "2010-2022",
                "access": "Public administrative records",
                "file": "data/raw/green_patents.parquet",
            },
        ]
        seeds = {
            "wild_cluster_bootstrap": 42,
            "placebo_permutation": 202401,
            "romano_wolf_stepdown": 7,
        }

        artifacts = generate_aea_readme(
            pkg,
            tmp_path / "replication",
            provenance=provenance,
            seeds=seeds,
        )

        assert isinstance(artifacts, ReplicationPackageArtifacts)
        assert artifacts.readme_path.exists()
        assert artifacts.manifest_path.exists()

        readme = artifacts.readme_path.read_text(encoding="utf-8")
        for section in AEA_REQUIRED_SECTIONS:
            assert section in readme, f"Missing required AEA section: {section}"

        # Provenance & data details
        assert "CSMAR A-Share Listed Firm Panel" in readme
        assert "CNIPA Green Patent Registry" in readme
        assert "allow_synthetic=False" in readme

        # Table/figure map & dropped slot transparency
        assert "output/tables/table2_baseline.tex" in readme
        assert "output/figures/fig1_event_study.pdf" in readme
        assert "dropped: Staggered cohort matching handled via Sun-Abraham" in readme

        # Seed log & software versions
        assert "wild_cluster_bootstrap" in readme
        assert "202401" in readme
        assert "Python" in readme

        # Manifest JSON structure & SHA-256 verification
        manifest = json.loads(artifacts.manifest_path.read_text(encoding="utf-8"))
        assert manifest["schema_version"] == "aea-replication-v1"
        assert manifest["empirical_package_summary"]["allow_synthetic"] is False
        expected_sha = hashlib.sha256(readme.encode("utf-8")).hexdigest()
        assert manifest["readme_sha256"] == expected_sha
        assert len(manifest["data_provenance"]) == 2
        assert len(manifest["seed_log"]) == 3
        assert len(manifest["table_figure_map"]) == 7

    def test_generate_aea_readme_accepts_json_path_and_auto_audits_bootstrap_seed(self, tmp_path: Path):
        pkg_file = tmp_path / "empirical_package.json"
        pkg_file.write_text(json.dumps(self._sample_pkg()), encoding="utf-8")

        artifacts = generate_aea_readme(pkg_file, tmp_path / "out_from_path")
        procs = [entry["procedure"] for entry in artifacts.manifest["seed_log"]]
        assert "wild_cluster_bootstrap" in procs
        assert artifacts.readme_path.exists()

    def test_generate_aea_readme_requires_output_dir(self):
        with pytest.raises(ValueError, match="output_dir"):
            generate_aea_readme(self._sample_pkg(), None)
