"""End-to-end regression tests for v0.6.1 CLI, entrypoints, pipelines, and standalone scripts."""

from __future__ import annotations

import contextlib
import json
import socket
import sys
import tempfile
import unicodedata
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd
import pytest


def _display_width(line: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in line)


def _make_did_panel(n_units: int = 30, seed: int = 19) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for u in range(n_units):
        cohort = 2013 if u < n_units // 2 else 0
        fe = rng.normal(0.0, 0.2)
        for yr in range(2010, 2017):
            did = 1 if (cohort > 0 and yr >= cohort) else 0
            y = 0.05 + fe + 0.01 * (yr - 2010) + 0.14 * did + rng.normal(0.0, 0.04)
            rows.append(
                {
                    "firm_id": f"F{u:03d}",
                    "year": yr,
                    "first_treat": cohort,
                    "treat": 1 if cohort > 0 else 0,
                    "post": 1 if yr >= 2013 else 0,
                    "did": did,
                    "y": y,
                    "size": rng.normal(21.0, 0.8),
                    "lev": rng.uniform(0.2, 0.6),
                }
            )
    return pd.DataFrame(rows)


# ── 1. agent_pipeline.py CLI & F821 fixes ───────────────────────────────────


def test_agent_pipeline_main_uses_argv_not_sys_argv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """`finai draft` and `finai pipeline` must not crash with `unrecognized arguments: draft`."""
    from scripts import agent_pipeline, cli

    monkeypatch.setattr(sys, "argv", ["finai", "draft", "--topic", "Carbon Policy"])
    fake_result = mock.MagicMock(success=True, interaction=None, errors=[])
    with (
        mock.patch.object(agent_pipeline.AgentPipeline, "__init__", lambda self, config=None, use_langgraph=False: setattr(self, "config", config)),
        mock.patch.object(agent_pipeline.AgentPipeline, "run", return_value=fake_result) as m_run,
    ):
        rc = cli.main(
            [
                "draft",
                "--topic",
                "Carbon Policy",
                "--journal",
                "JFE",
                "--output-dir",
                str(tmp_path),
            ]
        )
    assert rc == 0
    assert m_run.called


def test_agent_pipeline_interactive_and_max_iter(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts import agent_pipeline, cli

    # Non-TTY interactive without --topic cleanly exits 2
    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    rc_nontty = agent_pipeline.main(["--interactive", "--output-dir", str(tmp_path)])
    assert rc_nontty == 2

    # TTY interactive prompts for topic, sets use_hitl=True, and forwards --max-iter
    captured_configs: list[agent_pipeline.AgentPipelineConfig] = []
    fake_result = mock.MagicMock(success=True, interaction=None, errors=[])

    def _capture_init(self, config=None, use_langgraph=False):
        self.config = config or agent_pipeline.AgentPipelineConfig()
        captured_configs.append(self.config)

    monkeypatch.setattr("sys.stdin.isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda *_a, **_k: "Interactive Green Bond Topic")
    with (
        mock.patch.object(agent_pipeline.AgentPipeline, "__init__", _capture_init),
        mock.patch.object(agent_pipeline.AgentPipeline, "run", return_value=fake_result),
    ):
        rc_tty = cli.main(["pipeline", "--interactive", "--max-iter", "2", "--output-dir", str(tmp_path)])
    assert rc_tty == 0
    assert captured_configs
    assert captured_configs[0].topic == "Interactive Green Bond Topic"
    assert captured_configs[0].use_hitl is True
    assert captured_configs[0].max_iterations == 2


# ── 2. enhanced_pipeline.py summary, demo fast-path, ledger & policy ────────


def test_enhanced_pipeline_summary_ledger_and_policy_grounding(tmp_path: Path) -> None:
    from scripts.research_framework.enhanced_pipeline import EnhancedPipeline, _cli_main

    panel_csv = tmp_path / "ets_panel.csv"
    _make_did_panel().to_csv(panel_csv, index=False)
    out_dir = tmp_path / "ep_out"

    pipe = EnhancedPipeline(
        topic="China Carbon Emissions Trading Pilots and Firm Green Innovation",
        output_dir=out_dir,
        enable_hitl=False,
        enable_validation_gates=False,
        enable_latex_lint=False,
        enable_latex_diff=False,
        panel_path=panel_csv,
    )
    df = pipe.step1_load_data()
    assert not df.empty
    pipe.step2_modern_did()
    pipe.step2b_gold_tables()
    pkg_path = pipe._write_empirical_package()
    assert pkg_path is not None and pkg_path.is_file()
    assert isinstance(pipe.ctx.step_results["empirical_package"], dict)

    # summary() must never crash with AttributeError on str.get
    summary_txt = pipe.summary()
    assert "Enhanced Pipeline Summary" in summary_txt
    assert "empirical_package" in summary_txt

    # numeric_ledger.json persisted alongside empirical_package.json
    ledger_path = out_dir / "numeric_ledger.json"
    assert ledger_path.is_file()
    ledger_data = json.loads(ledger_path.read_text(encoding="utf-8"))
    assert "entries" in ledger_data

    # PolicyGrounder auto-attached canonical policy metadata
    pkg_data = json.loads(pkg_path.read_text(encoding="utf-8"))
    assert "policy_grounding" in pkg_data
    assert pkg_data["policy_grounding"]["adoption_valid"] is True

    # Empty panel without --allow-demo returns exit code 2
    empty_out = tmp_path / "empty_out"
    no_local = mock.MagicMock(ok=False, df=None, tried=["mock_empty"], error="none")
    with (
        mock.patch("scripts.core.empirical_explore.load_panel_redundant", return_value=no_local),
        mock.patch("scripts.research_framework.data_fetcher.CachedDataFetcher.fetch_with_fallback", return_value=None),
    ):
        rc_empty = _cli_main(
            [
                "--topic",
                "Unmatched Synthetic Topic",
                "--output-dir",
                str(empty_out),
                "--no-validation-gates",
                "--no-latex-lint",
                "--no-latex-diff",
            ]
        )
    assert rc_empty == 2
    assert (empty_out / "enhanced_manifest.json").is_file()


def test_enhanced_pipeline_allow_demo_skips_remote_aapl_probe(tmp_path: Path) -> None:
    from scripts.research_framework.enhanced_pipeline import EnhancedPipeline

    pipe = EnhancedPipeline(
        topic="Demo Fast Path",
        output_dir=tmp_path / "demo_fast",
        enable_hitl=False,
        allow_demo=True,
    )
    no_local = mock.MagicMock(ok=False, df=None, tried=["mock_empty"], error="none")
    with (
        mock.patch("scripts.core.empirical_explore.load_panel_redundant", return_value=no_local),
        mock.patch("scripts.research_framework.data_fetcher.CachedDataFetcher") as m_cdf,
    ):
        df = pipe.step1_load_data()
    assert not df.empty
    assert not m_cdf.called


# ── 3. ai_router lazy secrets, doctor_cmd, version & banner ─────────────────


def test_doctor_cmd_help_and_multi_provider_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    from scripts import cli
    from scripts.core import paths as _paths

    with pytest.raises(SystemExit) as exc_info:
        cli.doctor_cmd(["--help"])
    assert exc_info.value.code == 0
    assert "finai-doctor" in capsys.readouterr().out

    # Configure only OPENAI_API_KEY in isolated workspace -> doctor returns 0
    for k in ("DEEPSEEK_API_KEY", "RELAY_API_KEY", "OPENAI_API_KEY", "ANTHROPIC_API_KEY", "OLLAMA_ENABLED"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("FINAI_PROJECT_ROOT", str(tmp_path))
    monkeypatch.setenv("FINAI_DISABLE_KEYCHAIN", "1")
    (tmp_path / ".env").write_text("OPENAI_API_KEY=sk-test-openai-key-123456\n", encoding="utf-8")

    orig_roots = _paths._candidate_roots
    monkeypatch.setattr(_paths, "_candidate_roots", lambda: [tmp_path.resolve()])
    _paths.resolve_project_root.cache_clear()
    try:
        rc = cli.doctor_cmd([])
    finally:
        _paths.resolve_project_root.cache_clear()
        monkeypatch.setattr(_paths, "_candidate_roots", orig_roots)

    out = capsys.readouterr().out
    assert rc == 0
    assert "OPENAI_API_KEY" in out
    assert "mock_template" not in out


def test_cli_version_flag_and_banner_alignment(capsys) -> None:
    from scripts import cli

    with pytest.raises(SystemExit) as exc_info:
        cli.main(["--version"])
    assert exc_info.value.code == 0
    assert "FinAI Research Workflow v" in capsys.readouterr().out

    assert "63 Methods" in cli.BANNER
    box_lines = [ln for ln in cli.BANNER.strip().splitlines() if ln.strip()]
    widths = {_display_width(ln) for ln in box_lines}
    assert len(widths) == 1, f"Misaligned BANNER widths: {widths}"


# ── 4. CLI subcommands: data, lit-review, review --adversarial, novelty, lab, test, health ──


def test_cli_data_cmd_registry_keys_and_date_validation(tmp_path: Path) -> None:
    from scripts import cli

    # Invalid date -> exit 2 without ValueError traceback
    assert cli.main(["data", "--start", "bad-date", "--end", "2024-12-31"]) == 2
    assert cli.main(["data", "--start", "2025-01-01", "--end", "2020-01-01"]) == 2

    fake_df = pd.DataFrame({"year": [2022], "gdp": [120.5]})
    fake_res = mock.MagicMock(source="local", provenance="Layer0", data=fake_df, available=True)
    for cli_type, expected_key in (("macro", "macro"), ("patent", "patent")):
        with mock.patch("scripts.universal_data_fetcher.UniversalDataFetcher.fetch", return_value=fake_res) as m_fetch:
            rc = cli.main(["data", "--type", cli_type, "--ticker", "000001.SZ", "--start", "2020-01-01", "--end", "2023-12-31"])
        assert rc == 0
        assert m_fetch.call_args[0][0] == expected_key
        assert m_fetch.call_args[1]["stock"] == "000001.SZ"


def test_cli_lit_review_arxiv_signature_normalization_and_unknown_source(tmp_path: Path) -> None:
    from scripts import cli

    # Unknown source -> exit 2
    assert cli.main(["lit-review", "--topic", "carbon", "--source", "nonexistent_db"]) == 2

    # Strict arXiv signature (rejects `limit=` keyword!) + Semantic Scholar camelCase normalization
    def _strict_search_arxiv(query: str, max_results: int = 20, start: int = 0) -> list[dict]:
        _ = (query, max_results, start)
        return [
            {
                "id": "2405.12345",
                "title": "ArXiv Causal Forest Paper",
                "published": "2024-05-18",
                "categories": ["econ.EM"],
                "pdf_url": "https://arxiv.org/pdf/2405.12345.pdf",
            }
        ]

    ss_hits = [
        {
            "title": "Semantic Scholar Carbon Trading Study",
            "year": 2023,
            "venue": "Journal of Financial Economics",
            "citationCount": 87,
            "externalIds": {"DOI": "10.1016/j.jfineco.2023.01.001"},
        }
    ]
    out_md = tmp_path / "lit_out.md"
    with (
        mock.patch("scripts.literature_download.search_arxiv", side_effect=_strict_search_arxiv),
        mock.patch("scripts.literature_download.search_semantic", return_value=ss_hits),
    ):
        rc = cli.main(
            [
                "lit-review",
                "--topic",
                "carbon trading",
                "--source",
                "semantic,arxiv",
                "--max",
                "10",
                "--output",
                str(out_md),
            ]
        )
    assert rc == 0
    content = out_md.read_text(encoding="utf-8")
    assert "87" in content
    assert "10.1016/j.jfineco.2023.01.001" in content
    assert "2024" in content
    assert "arXiv:2405.12345" in content


def test_cli_review_malformed_json_and_adversarial_mode(tmp_path: Path) -> None:
    from scripts import cli

    ms = tmp_path / "paper.md"
    ms.write_text("# Introduction\n\nClean academic prose discussing empirical estimates.\n", encoding="utf-8")
    bad_pkg = tmp_path / "bad.json"
    bad_pkg.write_text("{malformed json", encoding="utf-8")

    # Malformed JSON -> exit 2 cleanly (no raw JSONDecodeError)
    assert cli.main(["review", "--manuscript", str(ms), "--package", str(bad_pkg)]) == 2

    # Missing audit package -> exit 2 cleanly
    assert cli.main(["audit", str(tmp_path / "missing_pkg.json")]) == 2

    # Adversarial review with local panel writes REFEREE_RESPONSE.md & LaTeX table
    panel_csv = tmp_path / "panel.csv"
    _make_did_panel().to_csv(panel_csv, index=False)
    adv_out = tmp_path / "adv_out"
    rc_adv = cli.main(
        [
            "review",
            "--manuscript",
            str(ms),
            "--adversarial",
            "--panel",
            str(panel_csv),
            "--output-dir",
            str(adv_out),
        ]
    )
    assert rc_adv in (0, 1)
    assert (adv_out / "REFEREE_RESPONSE.md").is_file()
    assert (adv_out / "appendix_robustness_table.tex").is_file()
    assert (adv_out / "adversarial_report.json").is_file()


def test_cli_novelty_subcommand_and_lab_method_forwarding(tmp_path: Path, capsys) -> None:
    from scripts import cli

    corpus_file = tmp_path / "corpus.json"
    corpus_file.write_text(
        json.dumps(
            [
                {
                    "title": "Carbon Emissions Trading and Corporate Green Innovation in China",
                    "year": 2023,
                    "venue": "Journal of Financial Economics",
                    "abstract": "Using staggered DID on Chinese listed firms, we study carbon trading and green patents.",
                    "doi": "10.1016/example.2023.01",
                }
            ]
        ),
        encoding="utf-8",
    )
    nov_out = tmp_path / "novelty_out"
    rc_nov = cli.main(
        [
            "novelty",
            "--topic",
            "Carbon trading pilot and corporate green innovation",
            "--corpus",
            str(corpus_file),
            "--output-dir",
            str(nov_out),
            "--offline",
        ]
    )
    assert rc_nov == 0
    assert (nov_out / "novelty_matrix.json").is_file()
    assert (nov_out / "NOVELTY_POSITIONING.md").is_file()
    capsys.readouterr()

    # --json output
    rc_json = cli.main(
        [
            "novelty",
            "--topic",
            "Carbon trading pilot and corporate green innovation",
            "--corpus",
            str(corpus_file),
            "--output-dir",
            str(nov_out),
            "--offline",
            "--json",
        ]
    )
    assert rc_json == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["corpus_size"] == 1
    assert "regime" in payload

    # finai lab --method forwards method to EnhancedPipeline
    panel_csv = tmp_path / "lab_panel.csv"
    _make_did_panel().to_csv(panel_csv, index=False)
    lab_out = tmp_path / "lab_out"
    rc_lab = cli.main(
        [
            "lab",
            "--panel",
            str(panel_csv),
            "--topic",
            "DID Method Flag Test",
            "--method",
            "did",
            "--output-dir",
            str(lab_out),
            "--no-open",
        ]
    )
    assert rc_lab == 0
    assert (lab_out / "numeric_ledger.json").is_file()


def test_cli_test_cmd_and_health_cmd_from_external_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts import cli

    with pytest.raises(SystemExit) as exc_test:
        cli.test_cmd(["--help"])
    assert exc_test.value.code == 0

    with pytest.raises(SystemExit) as exc_health:
        cli.health_cmd(["--help"])
    assert exc_health.value.code == 0

    with mock.patch("subprocess.call", return_value=0) as m_call:
        rc = cli.test_cmd(["-x", "-k", "unit"])
    assert rc == 0
    cmd_called = m_call.call_args[0][0]
    assert cmd_called[:3] == [sys.executable, "-m", "pytest"]
    assert "-x" in cmd_called and "-k" in cmd_called

    # Running health_cmd from an empty CWD must still locate package dirs cleanly
    repo_root = str(Path(__file__).resolve().parent.parent)
    if repo_root not in sys.path:
        monkeypatch.syspath_prepend(repo_root)
    monkeypatch.chdir(tmp_path)
    assert cli.health_cmd([]) == 0


# ── 5. Standalone entrypoints & journal templates ───────────────────────────


def test_health_check_url_normalization_and_setup_wizard_mcp_status(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts import health_check, setup_wizard

    assert health_check._normalize_openai_v1_base("https://api.deepseek.com") == "https://api.deepseek.com/v1"
    assert health_check._normalize_openai_v1_base("https://api.deepseek.com/v1") == "https://api.deepseek.com/v1"
    assert health_check._normalize_openai_v1_base("https://api.b.ai/v1/") == "https://api.b.ai/v1"

    with mock.patch("scripts.core.platform.get_mcp_config", return_value={"mcpServers": {"csmar": {}, "tushare": {"disabled": True}}}):
        statuses = setup_wizard.detect_mcp_status()
    assert statuses["user-csmar"].installed is True
    assert statuses["user-csmar"].enabled is True
    assert statuses["user-tushare"].installed is True
    assert statuses["user-tushare"].enabled is False


def test_register_mcp_servers_backup_fallback_and_no_personal_path(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts import register_mcp_servers as rms

    src_text = Path(rms.__file__).read_text(encoding="utf-8")
    assert "/Users/xuzheyi" not in src_text

    # Broken / missing .venv falls back to sys.executable
    fake_root = tmp_path / "no_venv_root"
    fake_root.mkdir()
    assert rms.resolve_python_executable(fake_root) == Path(sys.executable)

    # Live write with existing file creates timestamped .bak without datetime AttributeError
    mcp_file = tmp_path / "mcp.json"
    mcp_file.write_text(json.dumps({"mcpServers": {}}), encoding="utf-8")
    monkeypatch.setattr(rms, "get_mcp_config_paths", lambda: [mcp_file])
    monkeypatch.setattr(rms, "load_existing_mcp_json", lambda: {"mcpServers": {}})
    monkeypatch.setattr(sys, "argv", ["register_mcp_servers.py", "--profile", "minimal"])
    rms.main()
    backups = list(tmp_path.glob("mcp.json.bak.*"))
    assert len(backups) == 1
    written = json.loads(mcp_file.read_text(encoding="utf-8"))
    assert len(written["mcpServers"]) > 0


def test_start_research_nontty_skip_clarify_and_resume_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    from scripts import start_research

    with contextlib.suppress(SystemExit):
        start_research.main(["--help"])
    help_out = capsys.readouterr().out
    assert "{}" not in help_out

    monkeypatch.setattr("sys.stdin.isatty", lambda: False)
    sess_dir = tmp_path / "clarify_sess"
    rc = start_research.main(["--topic", "Green Bonds & Spreads", "--skip-clarify", "--output-dir", str(sess_dir)])
    assert rc == 0
    assert (sess_dir / "research_profile.json").is_file()


def test_report_generator_docx_table_and_md_outline(tmp_path: Path) -> None:
    from docx import Document
    from scripts.research_framework.base import DataSource
    from scripts.research_framework.report_generator import ReportGenerator

    gen = ReportGenerator(output_dir=str(tmp_path))
    doc = Document()
    tbl_df = pd.DataFrame({"Variable": ["did", "size"], "Coef": ["0.12***", "0.03"], "SE": ["(0.02)", "(0.01)"]})
    gen._add_docx_table(
        doc,
        {
            "label": "tab:did",
            "caption_zh": "表1 DID结果",
            "caption_en": "Table 1 DID",
            "data": tbl_df,
            "provenance": {"size": {"source": DataSource.SIMULATED}},
        },
    )
    docx_out = tmp_path / "table_check.docx"
    doc.save(str(docx_out))
    assert docx_out.is_file()


def test_workflow_viz_server_exits_nonzero_when_port_busy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts import workflow_viz_server

    monkeypatch.setattr(workflow_viz_server, "OUTPUT_DIR", workflow_viz_server.OUTPUT_DIR)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("localhost", 0))
        sock.listen(1)
        busy_port = sock.getsockname()[1]

        rc = workflow_viz_server.main(["--port", str(busy_port), "--no-browser", "--output-dir", str(tmp_path)])
    assert rc == 1


def test_journal_template_list_multilang_and_lint_clean(capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    from scripts import journal_template as jt
    from scripts.core.latex_lint import LatexLintChecker

    monkeypatch.setattr(sys, "argv", ["journal_template.py", "--list"])
    jt.main()
    out = capsys.readouterr().out
    for code in ("MathFinance", "RES", "JoMa", "ZWiSt", "JNS", "JFE", "经济研究"):
        assert code in out

    all_tmpls = jt.get_all_templates()
    for code in ("MathFinance", "RES", "JoMa", "ZWiSt", "JNS"):
        assert "{{" not in all_tmpls[code].latex_code

    with tempfile.TemporaryDirectory() as td:
        jfe_tex = Path(td) / "JFE.tex"
        jfe_tex.write_text(all_tmpls["JFE"].latex_code, encoding="utf-8")
        errs = [i for i in LatexLintChecker(jfe_tex).check_all() if i.severity == "ERROR"]
        assert errs == []
