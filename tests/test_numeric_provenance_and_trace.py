"""Unit tests for numeric provenance, manuscript traceability, and pipeline wiring."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scripts.core.agents.base import AgentConfig, HaltDecision
from scripts.core.agents.paper_agents import LiteratureReviewAgent, SectionWritingAgent
from scripts.core.citation_verifier import CitationCheckResult
from scripts.core.manuscript_trace import build_trace_index, write_trace_index
from scripts.core.numeric_provenance import (
    NumericLedger,
    bind_and_audit_manuscript,
    compile_latex_macros,
    compute_file_sha256,
    render_macros_in_text,
)
from scripts.research_framework.report_generator import ReportGenerator


# ─── Fixtures ────────────────────────────────────────────────────────────────


def _sample_empirical_package(*, main_p: float = 0.008, passing_gate: bool = True) -> dict:
    pkg = {
        "mode": "core",
        "unit": "firm",
        "y_construct": "企业绿色专利申请对数",
        "x_construct": "碳交易试点政策虚拟变量",
        "battery": ["Size", "Lev", "ROA"],
        "variable_jobs": [
            {
                "name": "Size",
                "table_row": "企业规模",
                "construct": "总资产对数",
                "job": "控制企业规模对企业绿色专利申请对数与试点名单选择的影响",
                "basis": "总资产自然对数，对应本题企业绿色专利申请对数的事前规模环境",
            },
            {
                "name": "Lev",
                "table_row": "资产负债率",
                "construct": "负债总额比总资产",
                "job": "控制杠杆对企业绿色专利申请对数融资约束路径的干扰",
                "basis": "年末总负债除以总资产，对应本题绿色专利研发的债务约束",
            },
            {
                "name": "ROA",
                "table_row": "总资产收益率",
                "construct": "净利润比总资产",
                "job": "控制盈利能力对企业绿色专利申请对数投入的事前影响",
                "basis": "净利润除以平均总资产，对应本题研发资金内源供给",
            },
        ],
        "slots": {
            "desc": "T1 描述统计",
            "facts_before_reg": "T2 结构事实",
            "baseline_stepwise": "T3 逐步回归",
            "tighter_compare": "T3 更紧比较",
            "robust_matrix": "T5 稳健性矩阵",
            "mechanism": "T4 处理→M 机制表",
            "sample_flow": "A1 样本流",
            "parallel_trends": "Fig1 平行趋势",
            "placebo": "Fig2 随机安慰剂",
            "exclusive": "T6 排他政策",
            "psm": "T6 PSM-DID",
            "hetero": "T7 异质性分析",
        },
        "dropped": [],
        "main_col": "(4) 双向FE+控制",
        "main_coef": 0.0425,
        "main_se": 0.0158,
        "main_p": main_p,
        "main_n": 12480,
        "main_r2": 0.6142,
        "economic_significance": {
            "sample_mean": 0.5120,
            "y_sd": 0.1980,
            "pre_treat_mean": 0.4850,
            "pct_of_pre_mean": 8.76,
            "pct_of_sample_mean": 8.30,
            "sd_impact": 0.215,
            "mde_80": 0.0442,
        },
        "mechanism_channels": ["credit_access", "rd_intensity"],
        "mechanism_methods": ["jiangting", "did_x_baseline"],
        "mechanism_theory": "碳交易试点通过缓解绿色信贷约束与提高研发投入强度促进绿色创新。",
        "mechanism_results": [
            {"channel": "credit_access", "coef": 0.0312, "se": 0.0104, "pval": 0.0027, "n_obs": 12480},
            {"channel": "rd_intensity", "coef": 0.0189, "se": 0.0071, "pval": 0.0078, "n_obs": 12100},
        ],
        "staggered_estimators": {
            "callaway_santanna": {"coef": 0.0410, "se": 0.0162, "pval": 0.0114, "n_obs": 12480},
            "sun_abraham": {"coef": 0.0438, "se": 0.0169, "pval": 0.0096, "n_obs": 12480},
        },
        "inference": {
            "staggered": True,
            "staggered_estimator": "callaway_santanna",
            "in_baseline_table": True,
            "treated_clusters": 64,
            "few_cluster": "none",
            "pretrend_sensitivity": "honest_did",
        },
        "figure_gate": {
            "event_post_n": 4,
            "event_post_cross0_n": 0,
            "placebo_true_outside_mass": True,
            "event0_job": "0点为试点正式启动年，企业当年开始调整减排与研发配置",
        },
        "policy_type": "project_system",
        "policy_type_basis": "国家发改委正式批复碳排放权交易试点省市名单，属于项目制试点政策。",
        "framework": "基于波特假说与融资约束理论框架，检验环境规制价格信号如何通过信贷与研发渠道影响绿色创新。",
        "story": {
            "question": "碳交易试点能否激励企业开展实质性绿色创新？",
            "tension": "合规成本可能挤出研发投入，而碳价信号则激励低碳技术创新。",
            "answer": "碳交易试点通过信贷支持与研发加码推动企业绿色专利显著增长。",
            "pitch": (
                "我国陆续启动碳排放权交易试点，试图以市场化定价工具替代传统行政命令型环境规制。"
                "既有研究对环境规制能否触发企业实质性绿色创新仍存分歧：短期合规成本可能挤占研发预算，"
                "但清晰的碳价预期与配额约束同样能够倒逼企业升级低碳工艺。本文依托国家发改委批复的试点名单，"
                "在双向固定效应与异质稳健估计框架下检验试点政策对企业绿色专利申请的因果效应，"
                "并从绿色信贷可得性与研发投入强度两条可区分渠道揭示传导路径，进一步结合行业碳排放强度与产权属性展开异质性讨论，"
                "为全国碳市场建设提供微观经验证据。"
            ),
            "beats": [
                {"beat": "基准", "claim": "基准回归展示碳交易试点显著提升企业绿色专利申请"},
                {"beat": "识别", "claim": "事件研究与随机安慰剂检验确认平行趋势与识别稳健性"},
                {"beat": "机制", "claim": "机制分析揭示绿色信贷可得性与研发投入强度两条传导渠道"},
                {"beat": "异质", "claim": "异质性分析刻画高碳行业与非国有企业的差异化响应"},
            ],
        },
        "multi_testing": {
            "method": "romano_wolf",
            "romano_wolf_p": 0.0140,
            "bh_fdr_p": 0.0115,
        },
    }
    if not passing_gate:
        pkg["figure_gate"]["event_post_cross0_n"] = 2
        pkg["figure_gate"]["placebo_true_outside_mass"] = False
    return pkg


class _DummyGateway:
    """Minimal LLM gateway stub for SectionWritingAgent / LiteratureReviewAgent tests."""

    def __init__(self, response_text: str):
        self.response_text = response_text
        self.prompts: list[str] = []

    def register_agent(self, *_args, **_kwargs) -> None:
        return None

    def generate(self, prompt: str, **_kwargs):
        self.prompts.append(prompt)
        return SimpleNamespace(
            response=self.response_text,
            model_used="stub-model",
            latency_ms=1,
            tokens_used=10,
        )


# ─── 1. NumericLedger & Macro Compiler ───────────────────────────────────────


def test_numeric_ledger_deterministic_keys_and_panel_sha(tmp_path: Path):
    panel = tmp_path / "panel.csv"
    panel.write_text("firm,year,y\n1,2020,0.5\n", encoding="utf-8")
    pkg = _sample_empirical_package()

    ledger1 = NumericLedger.from_empirical_package(pkg, panel_path=panel)
    ledger2 = NumericLedger.from_empirical_package(pkg, panel_path=panel)

    assert ledger1.package_sha256 == ledger2.package_sha256
    assert ledger1.panel_sha256 == compute_file_sha256(panel)
    assert ledger1.keys() == ledger2.keys()

    # Core semantic keys
    assert ledger1.format_value("did.main.coef") == "0.0425"
    assert ledger1.format_value("did.main.se") == "0.0158"
    assert ledger1.format_value("did.main.pval") == "0.0080"
    assert ledger1.format_value("did.main.n") == "12,480"
    assert ledger1.format_value("did.main.stars") == "***"

    # Economic magnitude keys
    assert ledger1.format_value("econ_mag.pct_of_pre_mean") == "8.76%"
    assert ledger1.format_value("econ_mag.pct_of_pre_mean", latex_escape=True) == r"8.76\%"
    assert ledger1.format_value("econ_mag.sd_impact") == "0.215"
    assert ledger1.format_value("econ_mag.mde_80") == "0.0442"

    # Mechanism & staggered keys
    assert ledger1.format_value("mech.credit_access.coef") == "0.0312"
    assert ledger1.format_value("mech.rd_intensity.pval") == "0.0078"
    assert ledger1.format_value("staggered.callaway_santanna.att") == "0.0410"
    assert ledger1.format_value("staggered.sun_abraham.att") == "0.0438"
    assert ledger1.format_value("mht.romano_wolf_p") == "0.0140"

    # JSON save/reload roundtrip
    saved = ledger1.save(tmp_path / "numeric_ledger.json")
    reloaded = NumericLedger.from_json(saved)
    assert reloaded.to_dict() == ledger1.to_dict()


def test_compile_latex_macros_and_zero_llm_rerender(tmp_path: Path):
    pkg = _sample_empirical_package()
    ledger = NumericLedger.from_empirical_package(pkg)

    out = compile_latex_macros(ledger, tmp_path)
    assert out["tex"] == tmp_path / "empirical_macros.tex"
    assert out["json"] == tmp_path / "numeric_ledger.json"
    assert out["tex"].is_file()
    assert out["json"].is_file()

    tex_content = out["tex"].read_text(encoding="utf-8")
    assert r"\newcommand{\empval}[1]" in tex_content
    assert r"\finai@defemp{did.main.coef}{0.0425}" in tex_content
    assert r"\finai@defemp{econ_mag.pct_of_pre_mean}{8.76\%}" in tex_content
    assert r"\finai@defemp{staggered.callaway_santanna.att}{0.0410}" in tex_content

    # Deterministic 0-LLM re-rendering when regression updates
    draft = (
        r"The baseline DID estimate is \empval{did.main.coef} "
        r"(SE = {{emp:did.main.se}}, p = \empval{did.main.pval}), "
        r"equivalent to {{emp:econ_mag.pct_of_pre_mean}} of pre-treatment mean."
    )
    rendered_v1 = render_macros_in_text(draft, ledger)
    assert "0.0425" in rendered_v1
    assert "0.0158" in rendered_v1
    assert "8.76%" in rendered_v1

    # Update regression numbers and re-render deterministically with 0 LLM calls
    pkg_v2 = _sample_empirical_package()
    pkg_v2["main_coef"] = 0.0512
    pkg_v2["economic_significance"]["pct_of_pre_mean"] = 10.55
    ledger_v2 = NumericLedger.from_empirical_package(pkg_v2)
    rendered_v2 = render_macros_in_text(draft, ledger_v2)
    assert "0.0512" in rendered_v2
    assert "10.55%" in rendered_v2
    assert "0.0425" not in rendered_v2


# ─── 2. Manuscript Binding & Auditing ────────────────────────────────────────


def test_bind_and_audit_manuscript_clean_vs_drift_and_unbound():
    ledger = NumericLedger.from_empirical_package(_sample_empirical_package())

    clean_text = """## Abstract
The policy increases green patents by \\empval{did.main.coef} (p = \\empval{did.main.pval},
representing {{emp:econ_mag.pct_of_pre_mean}} of pre-treatment mean, p < 0.01).

## Results
In Table 3 (Section 4.1), the baseline estimate is \\empval{did.main.coef} with SE = \\empval{did.main.se}.
"""
    clean_report = bind_and_audit_manuscript(clean_text, ledger, strict=True)
    assert clean_report.passed is True
    assert len(clean_report.bound_macros) == 5
    assert clean_report.unbound_macros == []
    assert clean_report.drift_count == 0
    assert clean_report.unbound_float_count == 0
    assert "0.0425" in clean_report.resolved_text

    # Unbound macro + numeric drift + unbound float
    bad_text = """## Abstract
The DID coefficient is 0.0999 (p = 0.0450) and we also cite \\empval{did.missing.key}.

## Mechanism Analysis
Credit channel rises by 0.7777 in our sample.
"""
    audit_soft = bind_and_audit_manuscript(bad_text, ledger, strict=False)
    assert audit_soft.passed is False
    codes_soft = {f.code for f in audit_soft.findings}
    assert "unbound_macro" in codes_soft
    assert "numeric_drift" in codes_soft
    assert "unbound_float" in codes_soft
    assert audit_soft.drift_count >= 2  # coef 0.0999 and p 0.0450
    assert "did.missing.key" in audit_soft.unbound_macros

    # Unbound float only: soft passes (warning), strict fails (error)
    unbound_float_only = """## Results
The baseline effect is \\empval{did.main.coef}, and an auxiliary ratio is 0.7321.
"""
    soft_rep = bind_and_audit_manuscript(unbound_float_only, ledger, strict=False)
    strict_rep = bind_and_audit_manuscript(unbound_float_only, ledger, strict=True)
    assert soft_rep.passed is True
    assert soft_rep.unbound_float_count == 1
    assert strict_rep.passed is False
    assert any(f.code == "unbound_float" and f.severity == "error" for f in strict_rep.findings)


# ─── 3. Paper-to-Data Traceability Index ─────────────────────────────────────


def test_build_trace_index_refs_inline_and_causal_overclaims(tmp_path: Path):
    pkg_pass = _sample_empirical_package(main_p=0.008, passing_gate=True)
    manuscript = r"""\section{Abstract}
研究发现碳交易试点显著促进企业绿色创新，基准系数为 \empval{did.main.coef}
(p = {{emp:did.main.pval}})，详见表\ref{tab:did_main}和图\ref{fig:event_study}。

\section{Results}
We find that the policy significantly increases green patents (coef = 0.0425, p = 0.0080).
In Table \ref{tab:mechanism}, credit access rises by \empval{mech.credit_access.coef}.
"""
    fig_manifest = [
        {"id": "event_study", "label": "fig:event_study", "path": "output/figures/event_study.png"}
    ]
    repl_manifest = {"panel_sha256": "abc123def456", "script": "scripts/run_did.py"}

    idx_ok = build_trace_index(
        manuscript,
        pkg_pass,
        figure_manifest=fig_manifest,
        replication_manifest=repl_manifest,
    )
    assert idx_ok["summary"]["total_macros"] == 3
    assert idx_ok["summary"]["bound_macros"] == 3
    assert idx_ok["summary"]["unbound_macros"] == 0
    assert idx_ok["summary"]["table_refs"] == 2
    assert idx_ok["summary"]["table_refs_resolved"] == 2
    assert idx_ok["summary"]["figure_refs"] == 1
    assert idx_ok["summary"]["figure_refs_resolved"] == 1
    assert idx_ok["summary"]["causal_overclaims"] == 0
    assert idx_ok["summary"]["write_gate_passed"] is True
    assert idx_ok["ledger"]["panel_sha256"] == "abc123def456"
    assert len(idx_ok["inline_numbers"]) >= 2
    assert all(n["status"] == "matched" for n in idx_ok["inline_numbers"])

    # Now test causal overclaim detection when main_p > 0.10
    pkg_insig = _sample_empirical_package(main_p=0.28, passing_gate=True)
    idx_overclaim = build_trace_index(manuscript, pkg_insig, figure_manifest=fig_manifest)
    assert idx_overclaim["summary"]["causal_overclaims"] >= 2
    assert idx_overclaim["summary"]["audit_passed"] is False
    assert any("main_p=0.2800 > 0.10" in c["reason"] for c in idx_overclaim["causal_overclaims"])

    # Also test causal overclaim detection when write-gate fails even if p < 0.05
    pkg_bad_gate = _sample_empirical_package(main_p=0.008, passing_gate=False)
    idx_bad_gate = build_trace_index(manuscript, pkg_bad_gate, figure_manifest=fig_manifest)
    assert idx_bad_gate["summary"]["write_gate_passed"] is False
    assert idx_bad_gate["summary"]["causal_overclaims"] >= 2
    assert any("write_gate_failed" in c["reason"] for c in idx_bad_gate["causal_overclaims"])

    # Write trace_index.json to disk
    out_path = write_trace_index(idx_ok, tmp_path)
    assert out_path == tmp_path / "trace_index.json"
    loaded = json.loads(out_path.read_text(encoding="utf-8"))
    assert loaded["schema_version"] == "1.0"
    assert loaded["summary"]["bound_macros"] == 3


# ─── 4. SectionWritingAgent & LiteratureReviewAgent Integration ──────────────


def test_section_writing_agent_injects_macros_and_audits_in_reflect():
    pkg = _sample_empirical_package()
    ledger = NumericLedger.from_empirical_package(pkg)

    # Case A: Clean chapter using \empval{...}
    clean_body = (
        "The baseline DID coefficient is \\empval{did.main.coef} with standard error "
        "\\empval{did.main.se} and p-value \\empval{did.main.pval}. " + ("analysis " * 210)
    )
    gw_clean = _DummyGateway(clean_body)
    agent = SectionWritingAgent(
        AgentConfig(name="writing", role="writer", goal="write sections", backstory="academic"),
        gw_clean,
    )
    res = agent.act(
        {
            "outline": {
                "chapters": [
                    {"chapter_id": 1, "title": "Results", "summary": "Main DID", "key_points": ["DID"]}
                ]
            },
            "empirical_package": pkg,
        }
    )
    assert r"\empval{did.main.coef}" in gw_clean.prompts[0]
    ref = agent.reflect(res)
    assert ref["halt"] == HaltDecision.APPROVED
    assert ref["numeric_audit"]["passed"] is True

    # Case B: Drifted / unbound chapter triggers REVISE
    bad_body = (
        "The baseline DID coefficient is 0.0999 (p = 0.0450) and \\empval{did.fake.key}. "
        + ("discussion " * 210)
    )
    gw_bad = _DummyGateway(bad_body)
    agent_bad = SectionWritingAgent(
        AgentConfig(name="writing", role="writer", goal="write sections", backstory="academic"),
        gw_bad,
    )
    res_bad = agent_bad.act(
        {
            "outline": {
                "chapters": [
                    {"chapter_id": 1, "title": "Results", "summary": "Main DID", "key_points": ["DID"]}
                ]
            },
            "numeric_ledger": ledger,
        }
    )
    ref_bad = agent_bad.reflect(res_bad)
    assert ref_bad["halt"] == HaltDecision.REVISE
    assert "numeric_drift" in ref_bad["flags"]
    assert "unbound_macro" in ref_bad["flags"]


def test_literature_review_agent_handles_dict_and_dataclass_verifier():
    class DictVerifier:
        def verify(self, _candidate):
            return {"verified": True, "source": "mock_dict", "levenshtein_score": 0.91, "abstract": "A"}

    class DataclassVerifier:
        def verify(self, _candidate):
            return CitationCheckResult(
                valid=True,
                verified=True,
                score=0.88,
                source="semantic_scholar",
                title="Carbon Trading",
            )

    cand = {"title": "Carbon Trading", "authors": ["Author A"], "year": 2023, "doi": "10.1000/abc", "venue": "AER"}

    agent_dict = LiteratureReviewAgent(
        AgentConfig(name="lit", role="lit", goal="review", backstory="academic"),
        _DummyGateway("[]"),
        citation_verifier=DictVerifier(),
    )
    rec1 = agent_dict._verify_and_record(cand)
    assert rec1.verified is True
    assert rec1.verification_source == "mock_dict"
    assert rec1.levenshtein_score == pytest.approx(0.91)

    agent_dc = LiteratureReviewAgent(
        AgentConfig(name="lit", role="lit", goal="review", backstory="academic"),
        _DummyGateway("[]"),
        citation_verifier=DataclassVerifier(),
    )
    rec2 = agent_dc._verify_and_record(cand)
    assert rec2.verified is True
    assert rec2.verification_source == "semantic_scholar"
    assert rec2.levenshtein_score == pytest.approx(0.88)


# ─── 5. ReportGenerator NumericLedger Integration ────────────────────────────


def test_report_generator_numeric_ledger_tex_and_macros(tmp_path: Path):
    pkg = _sample_empirical_package()
    ledger = NumericLedger.from_empirical_package(pkg)

    gen = ReportGenerator(output_dir=tmp_path, language="en", numeric_ledger=ledger)
    gen.set_title("Carbon Trading and Green Innovation")
    gen.set_abstract("The baseline effect is {{emp:did.main.coef}} ({{emp:econ_mag.pct_of_pre_mean}}).")
    gen.add_section("Results", r"We find \empval{did.main.coef} and {{emp:staggered.callaway_santanna.att}}.")

    tex_path = gen.generate_tex("paper.tex")
    tex_text = tex_path.read_text(encoding="utf-8")
    assert r"\input{empirical_macros.tex}" in tex_text
    assert r"\empval{did.main.coef}" in tex_text
    assert r"\empval{econ_mag.pct_of_pre_mean}" in tex_text
    assert r"\empval{staggered.callaway_santanna.att}" in tex_text
    assert "{{emp:" not in tex_text

    macros_tex = tmp_path / "empirical_macros.tex"
    ledger_json = tmp_path / "numeric_ledger.json"
    assert macros_tex.is_file()
    assert ledger_json.is_file()
    assert r"\finai@defemp{did.main.coef}{0.0425}" in macros_tex.read_text(encoding="utf-8")

    # Plain-text rendering helper for non-LaTeX outputs
    rendered = gen._render_plain_macros("Effect is {{emp:did.main.coef}} and \\empval{econ_mag.pct_of_pre_mean}.")
    assert rendered == "Effect is 0.0425 and 8.76%."


# ─── 6. Wave-1 Cross-Module Integration Glue ─────────────────────────────────


def test_audit_manuscript_flags_numeric_drift_and_unbound_macro():
    from scripts.core.empirical_package import audit_manuscript

    pkg = _sample_empirical_package()
    drifted = (
        "# Empirical Results\n"
        "The baseline DID estimate is coef = 0.0999 (p = 0.0040), "
        "and we also report {{emp:did.missing.key}}.\n"
    )
    findings = audit_manuscript(drifted, pkg)
    codes = {f.code for f in findings}
    assert "numeric_drift" in codes
    assert "unbound_macro" in codes


def test_empirical_explorer_accepts_manuscript_trace_index(tmp_path: Path):
    from scripts.core.empirical_explorer_html import build_empirical_explorer_html

    pkg = _sample_empirical_package()
    manuscript = (
        "# Results\n"
        "Table 1 reports coef = {{emp:did.main.coef}} (p = {{emp:did.main.pval}}). "
        "Figure 1 shows the event study.\n"
    )
    trace_index = build_trace_index(manuscript, pkg)
    out_html = tmp_path / "explorer.html"
    build_empirical_explorer_html(
        package_data=pkg,
        trace_index=trace_index,
        output_html=out_html,
    )
    html = out_html.read_text(encoding="utf-8")
    assert "normalizeTraceItems" in html
    assert "did.main.coef" in html
    assert "traceability_score" in html

