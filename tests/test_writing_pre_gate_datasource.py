"""Writing pre-gate must use scripts.data_source_checker and fail-closed on errors."""

from __future__ import annotations

from dataclasses import dataclass
from unittest.mock import MagicMock, patch

from scripts.agent_pipeline import AgentPipeline, AgentPipelineConfig, AgentPipelineResult
from scripts.data_source_checker import DataSourceGateReport, check_data_sources


def test_check_data_sources_no_claims_passes():
    report = check_data_sources("这是一篇纯理论讨论文章，不涉及任何微观数据。")
    assert report.passed is True
    assert "跳过" in report.summary_message or report.details.get("inferred") == 0


def test_check_data_sources_infers_a_share_and_reports():
    with patch("scripts.data_source_checker.DataSourceChecker") as MockChecker:
        inst = MockChecker.return_value
        result = MagicMock()
        result.requires_synthetic_data = True
        result.summary_message = "no sources"
        result.available_sources = []
        result.unavailable_sources = ["tushare"]
        inst.run.return_value = result

        report = check_data_sources("本文使用A股上市公司财务数据与 Tushare 接口。")

    assert report.passed is False
    assert report.details["requires_synthetic_data"] is True
    MockChecker.assert_called_once()


def test_as_gate_report_handles_dataclass_and_block_flag():
    @dataclass
    class _R:
        passed: bool
        summary_message: str

    d = AgentPipeline._as_gate_report(_R(passed=True, summary_message="ok"))
    assert d["passed"] is True

    @dataclass
    class _N:
        should_block_writing: bool
        summary_message: str

    d2 = AgentPipeline._as_gate_report(_N(should_block_writing=True, summary_message="block"))
    assert d2["passed"] is False


def test_writing_pre_gate_fail_closed_on_import_error():
    cfg = AgentPipelineConfig(topic="t")
    pipeline = AgentPipeline(cfg)
    # Avoid full init — call method with a minimal result object.
    result = AgentPipelineResult(config=cfg, success=True)

    with patch(
        "scripts.data_source_checker.check_data_sources",
        side_effect=RuntimeError("boom"),
    ), patch(
        "scripts.research_framework.manuscript_quality_gate.check_manuscript",
        return_value=DataSourceGateReport(passed=True, summary_message="mq ok"),
    ), patch(
        "scripts.research_framework.reference_validator.validate_references",
        return_value=DataSourceGateReport(passed=True, summary_message="ref ok"),
    ), patch(
        "scripts.research_framework.negative_result_handler.assess_result",
        return_value=DataSourceGateReport(passed=True, summary_message="nr"),
    ):
        pipeline._run_writing_pre_gate(result, "A股财务数据实证草稿")

    ds = result.quality_reports.get("writing_pre_gate/data_source_checker", {})
    assert ds.get("passed") is False
    assert "boom" in ds.get("summary_message", "")
    assert any("data_source_checker" in e for e in result.errors)


def test_extract_baseline_from_writing_payload():
    cfg = AgentPipelineConfig(topic="t")
    result = AgentPipelineResult(
        config=cfg,
        writing={"baseline": {"p": 0.03, "coef": 0.12, "did_type": "cs"}},
    )
    base = AgentPipeline._extract_baseline_for_pre_gate(result)
    assert base == {"p": 0.03, "coef": 0.12, "did_type": "cs"}
    assert AgentPipeline._extract_baseline_for_pre_gate(
        AgentPipelineResult(config=cfg, writing={"body": "no stats"})
    ) is None


def test_writing_pre_gate_soft_skips_negative_result_without_baseline():
    """Compat: writing track without empirics must not hard-block on fake p=1.0."""
    cfg = AgentPipelineConfig(topic="t")
    pipeline = AgentPipeline(cfg)
    result = AgentPipelineResult(config=cfg, success=True)

    with patch(
        "scripts.research_framework.manuscript_quality_gate.check_manuscript",
        return_value=DataSourceGateReport(passed=True, summary_message="mq"),
    ), patch(
        "scripts.research_framework.reference_validator.validate_references",
        return_value=DataSourceGateReport(passed=True, summary_message="ref"),
    ), patch(
        "scripts.data_source_checker.check_data_sources",
        return_value=DataSourceGateReport(passed=True, summary_message="ds"),
    ):
        pipeline._run_writing_pre_gate(result, "理论综述，无回归结果。")

    nr = result.quality_reports["writing_pre_gate/negative_result_handler"]
    assert nr["passed"] is True
    assert nr.get("skipped") is True
    assert result.quality_reports["writing_pre_gate"]["passed"] is True


def test_writing_pre_gate_runs_negative_result_when_baseline_present():
    cfg = AgentPipelineConfig(topic="t")
    pipeline = AgentPipeline(cfg)
    result = AgentPipelineResult(
        config=cfg,
        success=True,
        writing={"p": 0.2, "coef": 0.01, "did_type": "twfe"},
    )
    called = {}

    def _assess(**kwargs):
        called.update(kwargs)
        return DataSourceGateReport(passed=True, summary_message="nr ok")

    with patch(
        "scripts.research_framework.manuscript_quality_gate.check_manuscript",
        return_value=DataSourceGateReport(passed=True, summary_message="mq"),
    ), patch(
        "scripts.research_framework.reference_validator.validate_references",
        return_value=DataSourceGateReport(passed=True, summary_message="ref"),
    ), patch(
        "scripts.data_source_checker.check_data_sources",
        return_value=DataSourceGateReport(passed=True, summary_message="ds"),
    ), patch(
        "scripts.research_framework.negative_result_handler.assess_result",
        side_effect=_assess,
    ):
        pipeline._run_writing_pre_gate(result, "含回归结果的草稿")

    assert called.get("baseline_p") == 0.2
    assert called.get("baseline_coef") == 0.01
    assert result.quality_reports["writing_pre_gate"]["passed"] is True


def test_writing_pre_gate_uses_correct_import_path():
    """Regression: must import scripts.data_source_checker, not research_framework.*."""
    cfg = AgentPipelineConfig(topic="t")
    pipeline = AgentPipeline(cfg)
    result = AgentPipelineResult(config=cfg, success=True)
    called = {}

    def _fake_check(writing_text, design_text=None):
        called["ok"] = True
        return DataSourceGateReport(passed=True, summary_message="ok", details={})

    with patch(
        "scripts.research_framework.manuscript_quality_gate.check_manuscript",
        return_value=DataSourceGateReport(passed=True, summary_message="mq"),
    ), patch(
        "scripts.research_framework.reference_validator.validate_references",
        return_value=DataSourceGateReport(passed=True, summary_message="ref"),
    ), patch(
        "scripts.data_source_checker.check_data_sources",
        side_effect=_fake_check,
    ), patch(
        "scripts.research_framework.negative_result_handler.assess_result",
        return_value=DataSourceGateReport(passed=True, summary_message="nr"),
    ):
        pipeline._run_writing_pre_gate(result, "理论综述，无面板回归。")

    assert called.get("ok") is True
    assert result.quality_reports["writing_pre_gate"]["passed"] is True


def test_writing_pre_gate_runs_negative_result_even_when_manuscript_quality_fails():
    cfg = AgentPipelineConfig(topic="t")
    pipeline = AgentPipeline(cfg)
    result = AgentPipelineResult(
        config=cfg,
        success=True,
        writing={"p": 0.42, "coef": 0.01, "did_type": "twfe"},
    )
    called = {}

    def _assess(**kwargs):
        called.update(kwargs)
        return DataSourceGateReport(passed=False, summary_message="insignificant baseline")

    with patch(
        "scripts.research_framework.manuscript_quality_gate.check_manuscript",
        return_value=DataSourceGateReport(passed=False, summary_message="mq failed"),
    ), patch(
        "scripts.research_framework.reference_validator.validate_references",
        return_value=DataSourceGateReport(passed=True, summary_message="ref ok"),
    ), patch(
        "scripts.data_source_checker.check_data_sources",
        return_value=DataSourceGateReport(passed=True, summary_message="ds ok"),
    ), patch(
        "scripts.research_framework.negative_result_handler.assess_result",
        side_effect=_assess,
    ):
        passed = pipeline._run_writing_pre_gate(result, "草稿")

    assert passed is False
    assert called.get("baseline_p") == 0.42
    assert "writing_pre_gate/negative_result_handler" in result.quality_reports
    assert result.quality_reports["writing_pre_gate/negative_result_handler"]["passed"] is False


def test_writing_pre_gate_searches_output_dir_kwarg_and_parent(tmp_path):
    """When run(output_dir=out/fin-manuscript) is called, parent out/ must be searched."""
    (tmp_path / "empirical_package.json").write_text(
        '{"mode":"core","unit":"firm","y_construct":"Y","x_construct":"X",'
        '"battery":["a","b","c"],"slots":{},"main_col":"1","main_p":0.8}',
        encoding="utf-8",
    )
    cfg = AgentPipelineConfig(topic="t")
    pipeline = AgentPipeline(cfg)
    result = AgentPipelineResult(config=cfg, success=True)
    with patch(
        "scripts.research_framework.manuscript_quality_gate.check_manuscript",
        return_value=DataSourceGateReport(passed=True, summary_message="mq"),
    ), patch(
        "scripts.research_framework.reference_validator.validate_references",
        return_value=DataSourceGateReport(passed=True, summary_message="ref"),
    ), patch(
        "scripts.data_source_checker.check_data_sources",
        return_value=DataSourceGateReport(passed=True, summary_message="ds"),
    ):
        passed = pipeline._run_writing_pre_gate(
            result, "理论综述。", output_dir=tmp_path / "fin-manuscript"
        )

    assert passed is False
    assert result.quality_reports["writing_pre_gate/empirical_package"]["passed"] is False
    assert result.quality_reports["writing_pre_gate"]["passed"] is False
