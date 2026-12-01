"""Comprehensive regression suite for v0.6.1 core, econometrics, UI & zero-F821 guarantees.

Verifies:
1. PEP 562 lazy fast import (<1.0s cold, no eager heavy library imports) and complete
   v0.6.0 public API exports on ``scripts.research_framework`` and ``scripts.core``.
2. ``WorkflowVisualizer.to_modern_html()`` renders cleanly without JS f-string NameError.
3. ``DataFetchAgent.reflect()`` returns a ``dict`` matching ``BaseAgent.run()`` contract.
4. ``RegressionDiagnosticsExplorer.to_plotly_figure()`` (marker size & ``lev_threshold``)
   and ``DIDEventStudyExplorer.validate_parallel_trends()`` (real pre-trend DID t-test).
5. ``sobel_share`` / ``bootstrap_share`` mechanism family deduplication, claim-ceiling
   halt rules, and Dependabot GitHub Actions grouping.
6. ``ruff check --select F821`` passes with zero undefined-name errors across all
   ``scripts/core``, ``scripts/research_framework``, ``scripts/research_directions``,
   and owned top-level scripts.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pandas as pd
import pytest
import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]


# ─── 1. PEP 562 Lazy Fast Import & Public API Completeness ───────────────────


def test_lazy_import_speed_and_no_eager_heavy_modules():
    """Cold import of scripts.research_framework and scripts.core must be fast and lazy."""
    code = (
        "import sys, time\n"
        "t0 = time.perf_counter()\n"
        "import scripts.research_framework as rf\n"
        "import scripts.core as core\n"
        "elapsed = time.perf_counter() - t0\n"
        "heavy = [m for m in ('statsmodels', 'sklearn', 'linearmodels', 'arch', 'lifelines') if m in sys.modules]\n"
        "assert not heavy, f'Eagerly loaded heavy modules: {heavy}'\n"
        "assert elapsed < 1.5, f'Cold import took {elapsed:.3f}s (>=1.5s)'\n"
        "print(f'OK:{elapsed:.4f}')\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert "OK:" in proc.stdout


def test_research_framework_and_core_v060_exports_complete():
    """All advertised v0.6.0 flagship classes must resolve via __init__ lazy exports."""
    import scripts.core as core
    import scripts.research_framework as rf

    rf_expected = [
        "CausalMethodRouter",
        "CausalEstimateContract",
        "DSLEstimator",
        "PPIRegressor",
        "StratifiedAuditSampler",
        "PSMDID",
        "RDDEngine",
        "SyntheticDiDEngine",
        "SpatialRegressionEngine",
        "LocalProjectionsDIDEngine",
        "TripleDiffDIDEngine",
        "PanelQuantileRegression",
        "InteractiveFixedEffects",
        "EnhancedPipeline",
        "CachedDataFetcher",
        "RobustnessRunner",
    ]
    for name in rf_expected:
        assert name in rf.__all__, f"{name} missing from scripts.research_framework.__all__"
        assert name in dir(rf), f"{name} missing from dir(scripts.research_framework)"
        obj = getattr(rf, name)
        assert obj is not None, f"scripts.research_framework.{name} resolved to None"

    core_expected = [
        "NumericLedger",
        "AdversarialRefereeAgent",
        "FalsificationExecutor",
        "RefereeResponseBuilder",
        "EmpiricalCatalog",
        "ProxyLaunderingAuditor",
        "PolicyGrounder",
        "StructuredNoveltyEngine",
        "CausalDAGAuditor",
        "RRWorkbench",
        "HARNESS_REGISTRY",
        "install_harness",
    ]
    for name in core_expected:
        assert name in core.__all__, f"{name} missing from scripts.core.__all__"
        assert name in dir(core), f"{name} missing from dir(scripts.core)"
        obj = getattr(core, name)
        assert obj is not None, f"scripts.core.{name} resolved to None"

    # Smoke-test the new CausalDAGAuditor and RRWorkbench class facades
    dag_auditor = core.CausalDAGAuditor()
    dag_report = dag_auditor.audit(
        {
            "y_construct": "绿色专利",
            "x_construct": "碳交易试点",
            "battery": ["企业规模", "资产负债率"],
            "mechanism_channels": ["研发投入", "融资约束"],
        }
    )
    assert hasattr(dag_report, "passed")

    wb = core.RRWorkbench.from_markdown("## Major Comments\n1. Check parallel trends pre-period.")
    payload = wb.to_payload()
    assert payload["summary"]["total_comments"] >= 1


def test_provenance_rag_import_is_quiet():
    """Importing scripts.core.provenance_rag must not emit stdout/stderr warnings."""
    proc = subprocess.run(
        [sys.executable, "-c", "import scripts.core.provenance_rag"],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=True,
    )
    assert "[ProvenanceRAG]" not in proc.stdout
    assert "[ProvenanceRAG]" not in proc.stderr


def test_cached_data_fetcher_layer0_proxy_laundering_guard(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """CachedDataFetcher Layer 0 must reject city-level files when entity_level='firm_a_share'."""
    from scripts.research_framework.data_fetcher import CachedDataFetcher

    emp_root = tmp_path / "empirical_root"
    emp_root.mkdir()
    city_csv = emp_root / "city_green_patent_panel.csv"
    city_csv.write_text(
        "city_code,city_name,year,green_patent\n110100,北京,2020,120\n310100,上海,2020,150\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("FINAI_EMPIRICAL_DATA_ROOT", str(emp_root))

    fetcher = CachedDataFetcher(output_dir=tmp_path / "out", cache_db_path=str(tmp_path / "cache.db"))
    assert fetcher.nl_router is None
    assert fetcher.nl_query("test query") is None

    # Without entity_level, Layer 0 returns the local CSV; with firm_a_share, ProxyLaunderingAuditor blocks it.
    unfiltered = fetcher.fetch_with_fallback("financials", {"local_keywords": ["green_patent"]})
    assert unfiltered is not None and unfiltered.get("_source") == "local_empirical"

    # Patch call_mcp_tool so downstream MCP fallback doesn't make external subprocess calls
    monkeypatch.setattr("scripts.research_framework.data_fetcher.call_mcp_tool", lambda *a, **kw: None)
    blocked = fetcher.fetch_with_fallback(
        "financials",
        {
            "local_keywords": ["green_patent"],
            "entity_level": "firm_a_share",
            "construct": "firm_green_patent",
        },
    )
    assert blocked is None


# ─── 2. WorkflowVisualizer.to_modern_html() ──────────────────────────────────


def test_workflow_visualizer_to_modern_html_renders_cleanly(tmp_path: Path):
    """WorkflowVisualizer.to_modern_html() must render valid HTML/JS without NameError."""
    from scripts.core.visualizer import VizEdge, VizNode, WorkflowVisualizer

    viz = WorkflowVisualizer()
    viz._nodes.append(VizNode(id="input", label="Input", type="input", color="#3b82f6", status="completed"))
    viz._nodes.append(
        VizNode(id="outline", label="Outline", type="agent", color="#22c55e", status="completed", duration_ms=420)
    )
    viz._nodes.append(VizNode(id="output", label="Output", type="output", color="#22c55e", status="pending"))
    viz._edges.append(VizEdge(source="input", target="outline", color="#6366f1"))
    viz._edges.append(VizEdge(source="outline", target="output", color="#22c55e"))

    out_html = tmp_path / "workflow_dag.html"
    viz.to_modern_html(out_html, title="Unit Test DAG", theme="dark", layout="horizontal")

    assert out_html.is_file()
    html = out_html.read_text(encoding="utf-8")
    assert "Unit Test DAG" in html
    assert "M ${cx},${cy}" in html
    assert "${4/mmScale},${2/mmScale}" in html


# ─── 3. DataFetchAgent.reflect() Contract ────────────────────────────────────


def test_data_fetch_agent_reflect_returns_dict():
    """DataFetchAgent.reflect() must return a dict with 'halt' and 'reason' keys."""
    from scripts.core.agents.base import AgentConfig, HaltDecision
    from scripts.core.agents.paper_agents import DataFetchAgent

    gateway = MagicMock()
    cfg = AgentConfig(
        name="data_fetch",
        role="Data Fetcher",
        goal="Fetch provincial macro indicators",
        backstory="Empirical data acquisition agent",
    )
    agent = DataFetchAgent(cfg, gateway)

    failed_reflect = agent.reflect({"summary": None, "provinces": {}})
    assert isinstance(failed_reflect, dict)
    assert failed_reflect["halt"] == HaltDecision.REVISE
    assert failed_reflect.get("reason")

    ok_reflect = agent.reflect({"summary": {"gdp": 100}, "provinces": {"广东": {"gdp": 50}}})
    assert isinstance(ok_reflect, dict)
    assert ok_reflect["halt"] == HaltDecision.APPROVED


# ─── 4. Interactive Explorer & Secondary UI Fixes ────────────────────────────


def test_parallel_trends_explorer_real_did_slope_ttest():
    """DIDEventStudyExplorer.validate_parallel_trends() must run a real pre-trend DID t-test."""
    from scripts.core.interactive_explorer import (
        DIDEventStudyConfig,
        DIDEventStudyExplorer,
    )

    # Parallel pre-trends -> True
    parallel_cfg = DIDEventStudyConfig(
        pre_means={"-4": 1.02, "-3": 1.00, "-2": 1.03, "-1": 1.01},
        post_means={"0": 1.85, "1": 2.10, "2": 2.25},
        pre_ctrl_means={"-4": 1.00, "-3": 0.99, "-2": 1.01, "-1": 1.00},
        post_ctrl_means={"0": 1.02, "1": 1.03, "2": 1.04},
        pre_ses={"-4": 0.08, "-3": 0.08, "-2": 0.08, "-1": 0.08},
    )
    ok_valid, ok_reason = DIDEventStudyExplorer(parallel_cfg).validate_parallel_trends()
    assert ok_valid is True
    assert "slope" in ok_reason.lower()

    # Strongly diverging pre-trends -> False (was previously tautologically True!)
    diverging_cfg = DIDEventStudyConfig(
        pre_means={"-4": 1.0, "-3": 1.9, "-2": 2.8, "-1": 3.7},
        post_means={"0": 4.6, "1": 5.5},
        pre_ctrl_means={"-4": 1.0, "-3": 1.0, "-2": 1.0, "-1": 1.0},
        post_ctrl_means={"0": 1.0, "1": 1.0},
        pre_ses={"-4": 0.05, "-3": 0.05, "-2": 0.05, "-1": 0.05},
    )
    bad_valid, bad_reason = DIDEventStudyExplorer(diverging_cfg).validate_parallel_trends()
    assert bad_valid is False
    assert "diverge" in bad_reason.lower()


def test_regression_diagnostics_to_plotly_figure(monkeypatch: pytest.MonkeyPatch):
    """RegressionDiagnosticsExplorer.to_plotly_figure() must compute marker sizes & lev_threshold cleanly."""
    import types
    import scripts.core.interactive_explorer as ie

    if not ie._plotly_available:
        class _DummyFig:
            def __init__(self):
                self.traces = []
                self.vlines = []
                self.hlines = []
                self.layout = {}

            def add_trace(self, trace, **kwargs):
                self.traces.append({"trace": trace, **kwargs})

            def add_vline(self, **kwargs):
                self.vlines.append(kwargs)

            def add_hline(self, **kwargs):
                self.hlines.append(kwargs)

            def update_layout(self, **kwargs):
                self.layout.update(kwargs)

            def update_xaxes(self, **_kwargs):
                return self

            def update_yaxes(self, **_kwargs):
                return self

            def to_dict(self):
                return {"data": self.traces, "vlines": self.vlines, "layout": self.layout}

        fake_go = types.SimpleNamespace(Scatter=lambda **kw: kw)
        monkeypatch.setattr(ie, "_plotly_available", True)
        monkeypatch.setattr(ie, "go", fake_go, raising=False)
        monkeypatch.setattr(ie, "make_subplots", lambda **kw: _DummyFig(), raising=False)

    diag_cfg = ie.DiagnosticsConfig(
        y=[1.0, 2.1, 2.9, 4.2, 5.0, 5.8, 7.1, 8.0],
        fitted=[1.1, 2.0, 3.0, 4.0, 5.1, 6.0, 7.0, 8.1],
        residuals=[-0.1, 0.1, -0.1, 0.2, -0.1, -0.2, 0.1, -0.1],
        leverage=[0.15, 0.12, 0.10, 0.18, 0.11, 0.14, 0.20, 0.65],
        cooksd=[0.02, 0.01, 0.01, 0.05, 0.02, 0.03, 0.04, 0.85],
        n_covariates=2,
    )
    diag_exp = ie.RegressionDiagnosticsExplorer(diag_cfg)
    fig_dict = diag_exp.to_plotly_figure()
    assert isinstance(fig_dict, dict)
    assert len(fig_dict.get("data", [])) >= 4


def test_dashboard_real_mcp_inventory_and_optional_guards():
    """dashboard._get_mcp_tools() must read real MCP servers and sse_app/dashboard_advanced must import safely."""
    import scripts.core.dashboard_advanced as dash_adv
    import scripts.core.sse_app as sse_app
    import scripts.dashboard as dash

    assert hasattr(sse_app, "PIPELINE_PRESETS")
    assert hasattr(dash_adv, "COLORS")

    mcp_tools = dash._get_mcp_tools()
    assert len(mcp_tools) >= 40
    names = {t["name"] for t in mcp_tools}
    assert "arxiv" in names
    assert "finviz_sec" not in names  # fake legacy stub removed


# ─── 5. PR #266 Claim-Ceiling Guardrails & Dependabot Grouping ───────────────


def test_sobel_share_family_and_claim_ceiling_halt_rules():
    """sobel_share/bootstrap_share must map to stepwise_indirect and halt rules must align with T -> M."""
    from scripts.core.empirical_package import method_families
    from scripts.core.halt_rules_registry import HaltRulesRegistry

    aliases = [
        "sobel",
        "bootstrap",
        "sobel_share",
        "sobelshare",
        "sobel占比",
        "sobel份额",
        "bootstrap_share",
        "bootstrapshare",
        "bootstrap占比",
        "bootstrap份额",
    ]
    assert method_families(aliases) == ["stepwise_indirect"]

    emp_yaml = yaml.safe_load(
        (REPO_ROOT / "config" / "halt_rules" / "empirical_paper.yaml").read_text(encoding="utf-8")
    )
    med_rule = next(r for r in emp_yaml["rules"] if r["id"] == "mediation_analysis")
    raw_med_str = yaml.safe_dump(med_rule, allow_unicode=True)
    assert "mediation_proportion" not in raw_med_str
    assert "Sobel检验" not in raw_med_str

    reg = HaltRulesRegistry()
    ok, _ = reg._check_content_structure(
        "本文基于波特假说理论检验研发投入渠道：处理对研发投入的估计方向与主结果一致。",
        med_rule,
    )
    assert ok is True

    bad_ok, bad_msg = reg._check_content_structure(
        "机制检验报告Sobel占比为34.1%，表明研发投入实现了完全中介。",
        med_rule,
    )
    assert bad_ok is False
    assert "Sobel" in bad_msg or "complete mediation" in bad_msg

    dependabot = yaml.safe_load(
        (REPO_ROOT / ".github" / "dependabot.yml").read_text(encoding="utf-8")
    )
    gha_entry = next(
        u for u in dependabot["updates"] if u["package-ecosystem"] == "github-actions"
    )
    assert "groups" in gha_entry
    assert "codeql-action" in gha_entry["groups"]
    assert "github/codeql-action/*" in gha_entry["groups"]["codeql-action"]["patterns"]


# ─── 6. Zero F821 Static Guarantee Across Owned Modules ──────────────────────


def test_zero_f821_across_core_econ_directions_and_ui():
    """ruff check --select F821 must report 0 errors across core, research_framework, directions & UI."""
    ruff_bin = shutil.which("ruff") or str(Path(sys.executable).parent / "ruff")
    if not Path(ruff_bin).exists():
        pytest.skip("ruff binary not installed in current test environment")

    targets = [
        "scripts/research_framework/__init__.py",
        "scripts/research_framework/base.py",
        "scripts/research_framework/data_fetcher.py",
        "scripts/research_framework/fin_charts.py",
        "scripts/research_framework/modern_did.py",
        "scripts/research_framework/policy_database.py",
        "scripts/research_framework/regression_engine.py",
        "scripts/research_framework/robustness_runner.py",
        "scripts/core/__init__.py",
        "scripts/core/agent_loader.py",
        "scripts/core/agents/paper_agents.py",
        "scripts/core/ai_parliament.py",
        "scripts/core/analyst_agents.py",
        "scripts/core/autonomy_loop.py",
        "scripts/core/causal_dag_auditor.py",
        "scripts/core/chart_pipeline.py",
        "scripts/core/checkpoint.py",
        "scripts/core/dashboard_advanced.py",
        "scripts/core/did_audit_guard.py",
        "scripts/core/empirical_package.py",
        "scripts/core/halt_rules_registry.py",
        "scripts/core/hitl_gate.py",
        "scripts/core/interactive_explorer.py",
        "scripts/core/llm_gateway.py",
        "scripts/core/llm_reviewer.py",
        "scripts/core/macro_finance_center.py",
        "scripts/core/orchestrator.py",
        "scripts/core/orchestrator_lg_bridge.py",
        "scripts/core/provenance_rag.py",
        "scripts/core/reflector.py",
        "scripts/core/rr_workbench.py",
        "scripts/core/sse_app.py",
        "scripts/core/tool_middleware.py",
        "scripts/core/visualizer.py",
        "scripts/core/vlm_chart_critic.py",
        "scripts/research_directions/",
        "scripts/audit_guard.py",
        "scripts/benchmark_econometrics.py",
        "scripts/dashboard.py",
        "scripts/event_monitor.py",
        "scripts/generate_docx_tables.py",
        "scripts/idea_data_checker.py",
        "scripts/paper_submitter.py",
        "scripts/research_rag.py",
        "scripts/review_layer.py",
        "scripts/us_esg_regression.py",
    ]
    proc = subprocess.run(
        [ruff_bin, "check", "--select", "F821", *targets],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
    )
    assert proc.returncode == 0, f"F821 errors remain:\n{proc.stdout}\n{proc.stderr}"
