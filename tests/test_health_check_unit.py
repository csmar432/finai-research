"""Unit tests for scripts/health_check.py."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"


@pytest.fixture
def hc():
    _p = str(SCRIPTS_DIR)
    if _p not in sys.path:
        sys.path.insert(0, _p)
    from scripts import health_check as h
    yield h
    if _p in sys.path:
        sys.path.remove(_p)


class TestProblemCategory:
    def test_categories(self, hc):
        assert hc.ProblemCategory.NETWORK in hc.ProblemCategory
        assert hc.ProblemCategory.API_KEY in hc.ProblemCategory
        assert hc.ProblemCategory.OK in hc.ProblemCategory


class TestProblemItem:
    def test_init(self, hc):
        item = hc.ProblemItem(
            category=hc.ProblemCategory.API_KEY,
            name="Tushare",
            name_zh="Tushare Token",
            message="Missing TUSHARE_TOKEN",
            fix_steps=["Register at tushare.pro", "Set TUSHARE_TOKEN env"],
        )
        assert item.name == "Tushare"
        assert item.severity == "high"
        assert item.details == {}


class TestDiagnosticResult:
    def test_init(self, hc):
        result = hc.DiagnosticResult(
            timestamp="2024-01-01T00:00:00",
            platform="darwin",
            llm_available=True,
            llm_status="OK",
            mcp_enabled_count=43,
            mcp_verified_count=40,
            problem_counts={"API_KEY": 2},
            problems=[],
            system_ready=True,
            recommendations=[],
        )
        assert result.llm_available is True
        assert result.verify_mode is False


def test_exit_zero_on_warnings_preserves_json_and_exits_zero(hc, monkeypatch, capsys):
    import json
    from unittest.mock import patch

    diag = hc.DiagnosticResult(
        timestamp="2026-01-01 00:00:00",
        platform="unknown",
        llm_available=True,
        llm_status="ok",
        mcp_enabled_count=0,
        mcp_verified_count=0,
        problem_counts={"api_key": 1, "dependency": 0},
        problems=[
            hc.ProblemItem(
                category=hc.ProblemCategory.API_KEY,
                name="tushare_key",
                name_zh="Tushare Token",
                message="Missing TUSHARE_TOKEN",
                fix_steps=["Set TUSHARE_TOKEN"],
                severity="high",
            )
        ],
        system_ready=True,
        recommendations=[],
    )
    monkeypatch.setattr(
        "sys.argv", ["health_check.py", "--json", "--exit-zero-on-warnings"]
    )
    with patch.object(hc, "run_diagnostic", return_value=diag):
        hc.main()

    out = json.loads(capsys.readouterr().out)
    assert out["problem_counts"]["api_key"] == 1


def test_exit_zero_on_warnings_still_exits_one_on_dependency_error(hc, monkeypatch):
    from unittest.mock import patch

    diag = hc.DiagnosticResult(
        timestamp="2026-01-01 00:00:00",
        platform="unknown",
        llm_available=False,
        llm_status="missing",
        mcp_enabled_count=0,
        mcp_verified_count=0,
        problem_counts={"dependency": 1},
        problems=[
            hc.ProblemItem(
                category=hc.ProblemCategory.DEPENDENCY,
                name="pandas",
                name_zh="pandas",
                message="Missing pandas",
                fix_steps=["pip install pandas"],
                severity="high",
            )
        ],
        system_ready=False,
        recommendations=[],
    )
    monkeypatch.setattr(
        "sys.argv", ["health_check.py", "--json", "--exit-zero-on-warnings"]
    )
    with patch.object(hc, "run_diagnostic", return_value=diag):
        with pytest.raises(SystemExit) as excinfo:
            hc.main()
    assert excinfo.value.code == 1
