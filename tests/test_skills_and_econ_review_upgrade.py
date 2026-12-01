"""Unit tests for v0.6 deep research skills & econ-review methodology upgrade.

Verifies:
1. Core FinAI research skills exist in both `.cursor/skills/<name>/SKILL.md` and
   `.claude/skills/<name>.md`, with valid YAML frontmatter in `.cursor/skills/`
   and synchronized v0.4/v0.5 flagship tooling + `econ-review` rigor protocols.
2. `scripts/core/llm_reviewer.py` structured `ReviewFinding` Findings Ledger,
   `PrioritizedFixItem` / `build_prioritized_fix_plan()`, and clean Markdown
   referee report rendering (`render_referee_report_markdown()`) for both
   `AER` (English) and `经济研究` (Chinese), preserving 100% backward compatibility.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.core.llm_reviewer import (
    LLMReviewer,
    PrioritizedFixItem,
    ReviewFinding,
    ReviewResult,
    ReviewScore,
    build_prioritized_fix_plan,
    render_referee_report_markdown,
)

CURSOR_SKILLS_DIR = ROOT / ".cursor" / "skills"
AGENTS_SKILLS_DIR = ROOT / ".agents" / "skills"
KNOWLEDGE_SKILLS_DIR = ROOT / "knowledge" / "skills"
CLAUDE_SKILLS_DIR = ROOT / ".claude" / "skills"
GITHUB_SKILLS_DIR = ROOT / ".github" / "skills"

EXPECTED_ALL_18_SKILLS: set[str] = {
    "fin-arch-diagram",
    "fin-brief-generator",
    "fin-data-acquisition",
    "fin-experiment-design",
    "fin-full-pipeline",
    "fin-generate-idea",
    "fin-idea-discovery",
    "fin-lit-review",
    "fin-novelty-check",
    "fin-paper-convert",
    "fin-paper-draft",
    "fin-paper-figure",
    "fin-paper-plan",
    "fin-paper-writing",
    "fin-ref-paper",
    "fin-review-loop",
    "fin-submit-check",
    "fin-viz-launch",
}

CORE_SKILL_EXPECTATIONS: dict[str, list[str]] = {
    "fin-novelty-check": [
        "StructuredNoveltyEngine",
        "NOVELTY_POSITIONING.md",
        "5-Tuple",
    ],
    "fin-data-acquisition": [
        "EmpiricalCatalog",
        "ProxyLaunderingAuditor",
        "PolicyGrounder",
    ],
    "fin-experiment-design": [
        "CausalMethodRouter",
        "CausalDAGAuditor",
        "d-separation",
        "DSL",
        "PPI++",
    ],
    "fin-paper-draft": [
        "NumericLedger",
        r"\empval{}",
        "ClaimCitationAuditor",
        "AER",
        "经济研究",
        "replication_package.py",
    ],
    "fin-paper-figure": [
        "pub_styles.py",
        "empirical_figures.py",
        "Empirical Lab Studio v2",
        "finai lab",
    ],
    "fin-review-loop": [
        "AdversarialReferee",
        "RRWorkbench",
        "Findings Ledger",
        "Prioritized Fix Plan",
        "Editing Comments",
    ],
    "fin-full-pipeline": [
        "StructuredNoveltyEngine",
        "ProxyLaunderingAuditor",
        "CausalMethodRouter",
        "NumericLedger",
        "pub_styles.py",
        "AdversarialReferee",
        "RRWorkbench",
        "Findings Ledger",
    ],
    "fin-submit-check": [
        "NumericLedger",
        "ClaimCitationAuditor",
        "replication_package.py",
        "Findings Ledger",
    ],
}


def _parse_yaml_frontmatter(md_text: str) -> dict:
    match = re.match(r"^---\s*\n(.*?)\n---\s*\n", md_text, re.DOTALL)
    assert match is not None, "Missing YAML frontmatter delimited by ---"
    data = yaml.safe_load(match.group(1))
    assert isinstance(data, dict), "YAML frontmatter must parse to a mapping"
    return data


# ═════════════════════════════════════════════════════════════════════════════
# 1. Core Research Skills & Cursor <-> Claude Synchronization
# ═════════════════════════════════════════════════════════════════════════════


class TestCoreResearchSkillsUpgrade:
    @pytest.mark.parametrize("skill_name", sorted(CORE_SKILL_EXPECTATIONS.keys()))
    def test_skill_exists_in_cursor_and_claude_with_valid_frontmatter(
        self, skill_name: str
    ) -> None:
        cursor_file = CURSOR_SKILLS_DIR / skill_name / "SKILL.md"
        claude_file = CLAUDE_SKILLS_DIR / f"{skill_name}.md"

        assert cursor_file.is_file(), f"Missing Cursor skill: {cursor_file}"
        assert claude_file.is_file(), f"Missing Claude skill: {claude_file}"

        cursor_text = cursor_file.read_text(encoding="utf-8")
        fm = _parse_yaml_frontmatter(cursor_text)
        assert fm.get("name") == skill_name
        assert isinstance(fm.get("description"), str) and len(fm["description"].strip()) >= 10

        claude_text = claude_file.read_text(encoding="utf-8")
        assert claude_text.lstrip().startswith("# "), (
            f"Claude flat skill {claude_file.name} should start with Markdown heading"
        )

    @pytest.mark.parametrize("skill_name", sorted(CORE_SKILL_EXPECTATIONS.keys()))
    def test_skill_wires_flagship_tools_in_both_cursor_and_claude(
        self, skill_name: str
    ) -> None:
        cursor_text = (CURSOR_SKILLS_DIR / skill_name / "SKILL.md").read_text(encoding="utf-8")
        claude_text = (CLAUDE_SKILLS_DIR / f"{skill_name}.md").read_text(encoding="utf-8")

        for token in CORE_SKILL_EXPECTATIONS[skill_name]:
            assert token in cursor_text, (
                f"Expected '{token}' in .cursor/skills/{skill_name}/SKILL.md"
            )
            assert token in claude_text, (
                f"Expected '{token}' in .claude/skills/{skill_name}.md"
            )

    def test_cursor_and_claude_skill_rosters_are_aligned(self) -> None:
        cursor_names = {
            p.name for p in CURSOR_SKILLS_DIR.iterdir()
            if p.is_dir() and (p / "SKILL.md").is_file()
        }
        agents_names = {
            p.name for p in AGENTS_SKILLS_DIR.iterdir()
            if p.is_dir() and (p / "SKILL.md").is_file()
        }
        know_names = {
            p.stem for p in KNOWLEDGE_SKILLS_DIR.glob("*.md")
            if p.name != "README.md"
        }
        claude_names = {
            p.stem for p in CLAUDE_SKILLS_DIR.glob("*.md")
            if p.name != "README.md"
        }
        github_names = {
            p.stem for p in GITHUB_SKILLS_DIR.glob("*.md")
            if p.name != "README.md"
        }
        assert len(EXPECTED_ALL_18_SKILLS) == 18
        assert cursor_names == EXPECTED_ALL_18_SKILLS
        assert agents_names == EXPECTED_ALL_18_SKILLS
        assert know_names == EXPECTED_ALL_18_SKILLS
        assert claude_names == EXPECTED_ALL_18_SKILLS
        assert github_names == EXPECTED_ALL_18_SKILLS

    @pytest.mark.parametrize("skill_name", sorted(EXPECTED_ALL_18_SKILLS))
    def test_all_18_skills_valid_frontmatter_and_5way_parity(
        self, skill_name: str
    ) -> None:
        cursor_file = CURSOR_SKILLS_DIR / skill_name / "SKILL.md"
        agents_file = AGENTS_SKILLS_DIR / skill_name / "SKILL.md"
        know_file = KNOWLEDGE_SKILLS_DIR / f"{skill_name}.md"
        claude_file = CLAUDE_SKILLS_DIR / f"{skill_name}.md"
        github_file = GITHUB_SKILLS_DIR / f"{skill_name}.md"

        assert cursor_file.is_file() and agents_file.is_file()
        assert know_file.is_file() and claude_file.is_file() and github_file.is_file()

        cursor_bytes = cursor_file.read_bytes()
        assert cursor_bytes == agents_file.read_bytes(), (
            f"Operational SKILL.md drift for {skill_name} between .cursor/skills and .agents/skills"
        )
        know_bytes = know_file.read_bytes()
        assert know_bytes == claude_file.read_bytes() == github_file.read_bytes(), (
            f"Flat .md drift for {skill_name} across knowledge/skills, .claude/skills, .github/skills"
        )

        fm = _parse_yaml_frontmatter(cursor_bytes.decode("utf-8"))
        assert fm.get("name") == skill_name, f"Missing or mismatched frontmatter name in {cursor_file}"
        assert isinstance(fm.get("description"), str) and len(fm["description"].strip()) >= 10

    def test_sync_skills_check_flag_reports_zero_drift(self) -> None:
        import subprocess

        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "sync_skills.py"), "--check"],
            cwd=str(ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert proc.returncode == 0, f"sync_skills.py --check failed:\n{proc.stdout}\n{proc.stderr}"
        assert "zero skill drift" in proc.stdout


# ═════════════════════════════════════════════════════════════════════════════
# 2. econ-review Findings Ledger, Fix Plan & Markdown Renderer (llm_reviewer.py)
# ═════════════════════════════════════════════════════════════════════════════


def _sample_econ_review_payload(language: str = "en") -> dict:
    if language == "zh":
        return {
            "scores": {
                "methodology_rigor": {"score": 6.5, "confidence": 0.9, "reasoning": "交错DID未报告异质稳健估计量。"},
                "novelty": {"score": 7.5, "confidence": 0.85, "reasoning": "切入中国碳交易与绿色创新。"},
                "clarity": {"score": 7.0, "confidence": 0.85, "reasoning": "需补充经济幅度占均值比例。"},
                "reproducibility": {"score": 6.0, "confidence": 0.8, "reasoning": "缺少随机种子与复现清单。"},
                "significance": {"score": 7.5, "confidence": 0.85, "reasoning": "政策含义重要。"},
                "overall": {"score": 6.5, "confidence": 0.88, "reasoning": "建议大修后复审。"},
            },
            "overall_score": 6.5,
            "overall_recommendation": "修改后再审",
            "summary": "本文研究碳排放权交易试点对企业绿色专利的影响，核心识别需补充交错DID异质稳健估计量与坏控制排查。",
            "strengths": ["问题重要且数据覆盖面广", "基准设定清晰"],
            "weaknesses": ["交错DID仅报告TWFE", "机制检验将中介变量放入主回归"],
            "detailed_feedback": "（一）识别策略需补充CS/SA估计量；（二）机制检验需改为两步法。",
            "findings": [
                {
                    "finding_id": "F2",
                    "severity": "major",
                    "category": "mechanism",
                    "title": "机制检验存在坏控制偏误",
                    "anchor": "表5第(2)列",
                    "evidence_type": "table_cell",
                    "evidence": "将受政策影响的研发投入直接作为控制变量纳入基准方程。",
                    "concern": "处理后变量进入主回归会导致主效应系数有偏且难以解释。",
                    "verification_status": "verified",
                    "recommended_fix": "改用江艇两步法检验 T->M，并补充基期融资约束调节效应。",
                    "resolved_when": "表5改为 T->M 回归且主回归不含处理后中介变量。",
                },
                {
                    "finding_id": "F1",
                    "severity": "fatal",
                    "category": "identification",
                    "title": "交错DID负权重与事前趋势未核验",
                    "anchor": "表2第(4)列 / 图1",
                    "evidence_type": "equation",
                    "evidence": "仅报告双向固定效应(TWFE)系数，未提供Goodman-Bacon分解或CS/BJS估计。",
                    "concern": "多时点政策存在处理效应异质性时，TWFE可能产生负权重偏误。",
                    "verification_status": "verified",
                    "recommended_fix": "在基准表并列报告 Callaway-Sant'Anna 与 Sun-Abraham 估计量，并补充 HonestDiD 敏感性。",
                    "resolved_when": "表2并列展示异质稳健估计量且事前趋势联合检验与 HonestDiD 稳健。",
                },
            ],
            "editing_comments": [
                {
                    "finding_id": "E1",
                    "severity": "minor",
                    "category": "editing",
                    "title": "被解释变量下标不一致",
                    "anchor": "第三节式(1)与表1",
                    "evidence_type": "quote",
                    "evidence": "式(1)写作 Y_{it}，表1标题写作 lnPatent_{i,t+1}。",
                    "concern": "读者无法判断被解释变量是否提前一期。",
                    "verification_status": "verified",
                    "recommended_fix": "统一式(1)与表1的时间下标口径。",
                    "resolved_when": "全文下标口径完全一致。",
                }
            ],
            "confidence": 0.88,
            "metadata": {"venue": "经济研究", "language": "zh", "rubric": "econ_zh"},
        }

    return {
        "scores": {
            "methodology_rigor": {"score": 6.5, "confidence": 0.9, "reasoning": "Staggered TWFE without robust estimator."},
            "novelty": {"score": 7.5, "confidence": 0.85, "reasoning": "Relevant policy shock and firm-level patents."},
            "clarity": {"score": 7.0, "confidence": 0.85, "reasoning": "Missing economic magnitude relative to baseline mean."},
            "reproducibility": {"score": 6.5, "confidence": 0.8, "reasoning": "AEA README and seeds incomplete."},
            "significance": {"score": 7.5, "confidence": 0.85, "reasoning": "High policy relevance."},
            "overall": {"score": 6.5, "confidence": 0.88, "reasoning": "Promising but requires major revision."},
        },
        "overall_score": 6.5,
        "overall_recommendation": "Revise and Resubmit",
        "summary": "The paper estimates the effect of emissions trading on firm green innovation, but identification and inference require strengthening.",
        "strengths": ["Clear institutional setting", "Comprehensive firm-year panel"],
        "weaknesses": ["No staggered-DID heterogeneity-robust estimator", "Missing wild cluster bootstrap"],
        "detailed_feedback": "See structured findings below.",
        "findings": [
            {
                "finding_id": "F2",
                "severity": "major",
                "category": "inference",
                "title": "Few treated provinces without wild cluster bootstrap",
                "anchor": "Table 3, Col. (4)",
                "evidence_type": "table_cell",
                "evidence": "Standard errors are clustered across 7 treated provinces using asymptotic cluster-robust SEs.",
                "concern": "Asymptotic cluster SEs over-reject when treated clusters are few.",
                "verification_status": "verified",
                "recommended_fix": "Report Webb wild cluster bootstrap p-values alongside cluster-robust SEs.",
                "resolved_when": "Table 3 reports wild cluster bootstrap p-values for main specs.",
            },
            {
                "finding_id": "F1",
                "severity": "critical",
                "category": "identification",
                "title": "Negative-weight TWFE bias in staggered adoption",
                "anchor": "Eq. (1) / Table 2, Col. (3)",
                "evidence_type": "equation",
                "evidence": "Baseline estimates rely solely on static TWFE across 2013-2016 pilot waves.",
                "concern": "Already-treated cohorts act as controls for later cohorts, potentially flipping the sign.",
                "verification_status": "verified",
                "recommended_fix": "Add Callaway-Sant'Anna and Sun-Abraham columns to Table 2 and report HonestDiD M-bar sensitivity.",
                "resolved_when": "Table 2 includes CS/SA columns and Figure 2 shows HonestDiD breakdown M-bar.",
            },
        ],
        "editing_comments": [
            {
                "finding_id": "E1",
                "severity": "minor",
                "category": "editing",
                "title": "Table 1 units label | ambiguity",
                "anchor": "Table 1, Panel A",
                "evidence_type": "table_cell",
                "evidence": "Assets reported without specifying millions vs. billions.",
                "concern": "Readers cannot verify scale against text.",
                "verification_status": "verified",
                "recommended_fix": "Add explicit unit header '(RMB millions)' in Table 1.",
                "resolved_when": "Units appear in Table 1 header and notes.",
            }
        ],
        "confidence": 0.88,
        "metadata": {"venue": "AER", "language": "en", "rubric": "econ_en"},
    }


class TestEconReviewFindingsLedgerAndRenderer:
    def test_finding_normalization_and_priority_ordering(self) -> None:
        f_minor = ReviewFinding(
            finding_id="F3", severity="info", category="replication",
            anchor="Appendix A", verification_status="bounded",
            recommended_fix="Add random seed table.",
        )
        f_fatal = ReviewFinding(
            finding_id="F1", severity="critical", category="identification",
            anchor="Table 2", verification_status="verified",
            recommended_fix="Replace static TWFE with CS/SA.",
        )
        f_major = ReviewFinding(
            finding_id="F2", severity="major", category="inference",
            anchor="Table 3", verification_status="supported",
            recommended_fix="Add wild cluster bootstrap.",
        )
        e_edit = ReviewFinding(
            finding_id="E1", severity="minor", category="editing",
            anchor="Section 2", verification_status="verified",
            recommended_fix="Fix typo in Eq. (2).",
            channel="editing",
        )

        assert f_fatal.severity == "fatal"
        assert f_fatal.priority_tier == "P0"
        assert f_major.priority_tier == "P1"
        assert f_minor.severity == "minor"
        assert f_minor.priority_tier == "P2"
        assert e_edit.channel == "editing"

        plan = build_prioritized_fix_plan([f_minor, f_major, f_fatal], [e_edit])
        assert [p.priority for p in plan] == ["P0", "P1", "P2", "P2"]
        assert [p.finding_id for p in plan] == ["F1", "F2", "F3", "E1"]
        assert all(isinstance(p, PrioritizedFixItem) for p in plan)

    def test_from_llm_response_parses_findings_and_renders_aer_markdown(self) -> None:
        raw = json.dumps(_sample_econ_review_payload("en"), ensure_ascii=False)
        result = ReviewResult.from_llm_response(raw)

        assert len(result.findings) == 2
        assert len(result.editing_comments) == 1
        assert len(result.prioritized_fix_plan) == 3
        # F1 was "critical" -> normalized to "fatal" -> P0 first
        assert result.prioritized_fix_plan[0].finding_id == "F1"
        assert result.prioritized_fix_plan[0].priority == "P0"
        assert result.prioritized_fix_plan[1].finding_id == "F2"
        assert result.prioritized_fix_plan[1].priority == "P1"
        assert result.prioritized_fix_plan[2].finding_id == "E1"
        assert result.prioritized_fix_plan[2].priority == "P2"

        md = render_referee_report_markdown(result, venue="AER")
        assert "# Referee Report — AER" in md
        assert "## Substantive Referee Comments" in md
        assert "## Editing Comments" in md
        assert "## Findings Ledger" in md
        assert "## Prioritized Fix Plan" in md
        assert "### P0 — Fatal / Dispositive" in md
        assert "### P1 — Major Revisions" in md
        assert "### P2 — Minor & Editing Polish" in md
        # Pipe inside title/fix must be escaped in Markdown table
        assert r"Table 1 units label \| ambiguity" in md or "| E1 |" in md
        # Fatal F1 must appear before Major F2 in substantive comments
        assert md.index("[F1]") < md.index("[F2]")
        # Method alias works identically
        assert result.render_markdown(venue="AER") == md

    def test_from_llm_response_parses_findings_and_renders_jjyj_markdown(self) -> None:
        raw = json.dumps(_sample_econ_review_payload("zh"), ensure_ascii=False)
        result = ReviewResult.from_llm_response(raw)

        assert len(result.findings) == 2
        assert len(result.editing_comments) == 1
        assert result.prioritized_fix_plan[0].priority == "P0"
        assert result.prioritized_fix_plan[0].finding_id == "F1"

        md = render_referee_report_markdown(result, venue="经济研究")
        assert "# 匿名审稿意见书 — 经济研究" in md
        assert "## 实质性审稿意见（Referee Report）" in md
        assert "## 文字与格式编辑意见（Editing Comments）" in md
        assert "## 证据锚定问题台账（Findings Ledger）" in md
        assert "## 分级修改行动计划（Prioritized Fix Plan）" in md
        assert "### P0 — 致命/否决性问题" in md
        assert "### P1 — 主要修改项" in md
        assert "### P2 — 次要问题与文字润色" in md
        assert md.index("[F1]") < md.index("[F2]")

    def test_legacy_review_without_findings_renders_safely_with_unverified_tag(self) -> None:
        legacy = ReviewResult(
            scores={"overall": ReviewScore(score=6.0, confidence=0.8, reasoning="Borderline")},
            overall_score=6.0,
            overall_recommendation="Borderline",
            summary="Legacy summary.",
            strengths=["Clear topic"],
            weaknesses=["Missing pre-trend joint F-test"],
            detailed_feedback="Legacy feedback.",
            confidence=0.8,
            metadata={"venue": "AER"},
        )
        assert legacy.findings == []
        md = render_referee_report_markdown(legacy, venue="AER")
        assert "## Findings Ledger" in md
        assert "## Prioritized Fix Plan" in md
        assert "unverified" in md
        assert "Missing pre-trend joint F-test" in md

    def test_econ_prompts_embed_findings_ledger_and_preserve_zero_ml_jargon(self) -> None:
        reviewer = LLMReviewer(enable_cache=False)
        prompt_en, lang_en = reviewer.build_prompt("Staggered DID manuscript.", venue="AER")
        prompt_zh, lang_zh = reviewer.build_prompt("交错DID实证论文。", venue="经济研究")

        assert lang_en == "en"
        assert "FINDINGS LEDGER" in prompt_en.upper()
        assert "editing_comments" in prompt_en
        assert "verification_status" in prompt_en
        assert "hyperparameters" not in prompt_en.lower()

        assert lang_zh == "zh"
        assert "证据锚定台账" in prompt_zh
        assert "editing_comments" in prompt_zh
        assert "verification_status" in prompt_zh
        assert "程序委员会" not in prompt_zh
