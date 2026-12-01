"""Comprehensive tests for Wave-1 Empirical Lab Studio v2, Panel Profiler, Studio Hub, and Unified CLI."""

from __future__ import annotations

import json
import threading
import urllib.request
from dataclasses import dataclass, field
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

from scripts import cli, workflow_viz_server
from scripts.core.empirical_explorer_html import (
    build_empirical_explorer_html,
    parse_gold_tables_markdown,
    render_empirical_explorer_html,
)
from scripts.core.empirical_package import package_from_pipeline_ctx
from scripts.core.panel_profiler import profile_panel


# ── Helpers ─────────────────────────────────────────────────────────────────


def _make_staggered_df(n_units: int = 30, seed: int = 7) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for u in range(n_units):
        cohort = 2017 if u < n_units // 3 else (2019 if u < (2 * n_units) // 3 else 0)
        fe = rng.normal(0, 0.3)
        for yr in range(2015, 2023):
            treated = 1 if (cohort > 0 and yr >= cohort) else 0
            y = 0.04 + fe + 0.01 * (yr - 2015) + 0.12 * treated + rng.normal(0, 0.05)
            rows.append(
                {
                    "firm_id": f"F{u:03d}",
                    "year": yr,
                    "first_treat": cohort,
                    "treat": 1 if cohort > 0 else 0,
                    "post": 1 if yr >= 2017 else 0,
                    "did": treated,
                    "y": y,
                    "lev": rng.uniform(0.2, 0.6),
                    "size": rng.normal(21.0, 1.0),
                    "sector": f"S{u % 3}",
                }
            )
    return pd.DataFrame(rows)


def _make_common_df(n_units: int = 120, seed: int = 11) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for u in range(n_units):
        tr = 1 if u < 60 else 0
        for yr in range(2018, 2023):
            post = 1 if yr >= 2020 else 0
            rows.append(
                {
                    "ticker": f"T{u:04d}",
                    "year": yr,
                    "treat": tr,
                    "post": post,
                    "did": tr * post,
                    "roa": 0.05 + 0.08 * tr * post + rng.normal(0, 0.02),
                    "lev": rng.uniform(0.2, 0.5),
                }
            )
    return pd.DataFrame(rows)


@dataclass
class _StubTest:
    test_name: str
    test_type: str
    did_coef: float
    did_se: float
    did_pval: float
    is_consistent: bool = True
    is_significant: bool = True
    note: str = ""
    details: dict = field(default_factory=dict)


@dataclass
class _StubCtx:
    topic: str = "Carbon Trading & Green Innovation"
    gold_tables: object = None
    modern_did_results: dict = field(default_factory=dict)
    robustness_report: list = field(default_factory=list)


# ── 1. empirical_package.py normalization tests ─────────────────────────────


def test_package_from_pipeline_ctx_persists_normalized_top_level_summaries():
    ctx = _StubCtx(
        modern_did_results={
            "did_2x2": {"coef": 0.145, "se": 0.032, "pval": 0.0001, "n_obs": 500},
            "sun_abraham": {"coef": 0.138, "se": 0.035, "pval": 0.0002, "n_obs": 500},
            "bjs_imputation": {"coef": 0.141, "se": 0.033, "pval": 0.0001, "n_obs": 500},
            "joint_event_study": {
                "horizons": [-2, -1, 0, 1, 2],
                "coefs": [-0.01, 0.0, 0.11, 0.15, 0.18],
                "ses": [0.025, 0.0, 0.03, 0.032, 0.035],
                "ci_lower": [-0.06, 0.0, 0.05, 0.087, 0.11],
                "ci_upper": [0.04, 0.0, 0.17, 0.213, 0.25],
                "pvals": [0.68, 1.0, 0.001, 0.0001, 0.0001],
            },
            "honest_did_sensitivity": {
                "m_bar_grid": [0.0, 0.5, 1.0, 1.5],
                "ci_lower": [0.08, 0.04, 0.01, -0.03],
                "ci_upper": [0.21, 0.25, 0.28, 0.32],
                "point_estimates": [0.145, 0.144, 0.142, 0.140],
            },
            "placebo": {
                "true_coef": 0.145,
                "placebo_coefs": [-0.02, 0.01, -0.015, 0.025, 0.005],
                "tail_p": 0.002,
            },
        },
        robustness_report=[
            _StubTest("Winsorize 1%/99%", "replace_outliers", 0.140, 0.031, 0.0002),
            _StubTest("City Cluster SE", "cluster_city", 0.145, 0.038, 0.0005),
            _StubTest("Oster Bounds", "oster", 0.145, 0.032, 0.0001, details={"delta": 2.4, "beta_star": 0.09, "r_max": 0.65}),
        ],
    )

    pkg = package_from_pipeline_ctx(ctx)
    assert pkg["topic"] == "Carbon Trading & Green Innovation"

    # event_study carries BOTH period and horizon
    assert "event_study" in pkg and len(pkg["event_study"]) == 5
    for row in pkg["event_study"]:
        assert "period" in row and "horizon" in row
        assert row["period"] == row["horizon"]

    # honest_did with interpolated breakdown_m and oster block
    assert "honest_did" in pkg
    assert pkg["honest_did"]["m_grid"] == [0.0, 0.5, 1.0, 1.5]
    assert pkg["honest_did"]["breakdown_m"] is not None
    assert 1.0 <= pkg["honest_did"]["breakdown_m"] <= 1.5
    assert pkg["honest_did"]["oster"]["delta"] == 2.4

    # placebo summary
    assert pkg["placebo"]["n_iter"] == 5
    assert pkg["placebo"]["outside_mass"] is True

    # spec_curve summary
    assert pkg["spec_curve"]["n_specs"] >= 4
    assert pkg["spec_curve"]["sign_stability_pct"] == 100.0


# ── 2. Empirical Lab Studio v2 HTML tests ───────────────────────────────────


def test_studio_v2_schema_fixes_and_all_interactive_modules(tmp_path: Path):
    pkg = {
        "topic": "ETS Pilot & Corporate Innovation",
        "mode": "core",
        "unit": "firm",
        "main_coef": 0.152,
        "main_p": 0.001,
        "slots": {"desc": "T1", "baseline_stepwise": "T3"},
        # Use empirical_package.py's list-of-dicts `dropped` schema (not dropped_slots)
        "dropped": [{"slot": "psm", "reason": "Excluded due to exclusive finance policy"}],
        # Use `horizon` key only to verify horizon/period normalization
        "event_study": [
            {"horizon": -2, "coef": 0.005, "se": 0.02},
            {"horizon": -1, "coef": 0.0, "se": 0.0},
            {"horizon": 0, "coef": 0.11, "se": 0.03},
            {"horizon": 1, "coef": 0.16, "se": 0.032},
        ],
        "staggered_estimators": {
            "sun_abraham": {"coef": 0.148, "se": 0.033, "pval": 0.001},
            "bjs_imputation": {"coef": 0.155, "se": 0.031, "pval": 0.001},
        },
        "economic_significance": {
            "sd_impact": 0.24,
            "pct_of_pre_mean": 12.5,
            "mde_80": 0.068,
        },
        "multi_testing": {
            "method": "bh_fdr",
            "adjusted_pvals": {"green_credit": 0.004, "rd_intensity": 0.021},
        },
        "honest_did": {
            "m_grid": [0.0, 0.5, 1.0, 1.5],
            "lower": [0.09, 0.05, 0.01, -0.03],
            "upper": [0.21, 0.25, 0.29, 0.33],
        },
        "spec_curve": {
            "baseline_coef": 0.152,
            "specs": [
                {"name": "Baseline TWFE", "coef": 0.152, "se": 0.03, "pval": 0.001, "fe": "Unit+Year FE", "cluster": "Firm", "winsor": "None", "estimator": "TWFE"},
                {"name": "Winsor 1%", "coef": 0.149, "se": 0.029, "pval": 0.001, "fe": "Unit+Year FE", "cluster": "Firm", "winsor": "1%/99%", "estimator": "TWFE"},
            ],
        },
        "variable_jobs": [
            {"name": "lev", "table_row": "资产负债率", "job": "控制企业事前杠杆", "basis": "影响绿色研发融资"}
        ],
    }

    gold_md = (
        "## Table 3: Stepwise Baseline\n\n"
        "| Variable | (1) | (2) |\n"
        "|---|---:|---:|\n"
        "| DID | 0.152*** | 0.148*** |\n"
        "| Controls | No | Yes |\n"
    )
    trace_path = tmp_path / "trace_index.json"
    trace_path.write_text(
        json.dumps(
            {
                "claims": [
                    {
                        "section": "Abstract",
                        "claim": "Carbon trading increases green innovation by 15.2%.",
                        "table_ref": "Table 3 Col (1)",
                        "verified": True,
                    }
                ]
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    out_html = tmp_path / "studio_v2.html"
    build_empirical_explorer_html(
        package_data=pkg,
        output_html=out_html,
        gold_tables_md=gold_md,
        trace_index_path=trace_path,
    )
    text = out_html.read_text(encoding="utf-8")

    # Zero external CDN
    assert "https://cdn." not in text
    assert "unpkg.com" not in text
    assert "jsdelivr" not in text

    # Dropped list rendered properly
    assert "Excluded due to exclusive finance policy" in text
    assert "DROPPED" in text

    # All Studio v2 tabs & interactive elements present
    for marker in (
        "tab-overview",
        "tab-event-study",
        "tab-sensitivity",
        "tab-spec-curve",
        "tab-gallery",
        "tab-tables",
        "tab-editor",
        "tab-trace",
        "Download SVG",
        "honest-slider",
        "oster-slider",
        "Copy EN Prose",
        "Copy ZH Prose",
        "flt-fe",
        "flt-cluster",
        "flt-winsor",
        "flt-est",
        "Copy Booktabs LaTeX",
        "sortGoldTable(",
        "card-econ-sig",
        "card-multi-testing",
        "Download Patched empirical_package.json",
        "Carbon trading increases green innovation by 15.2%.",
    ):
        assert marker in text, f"Missing Studio v2 marker: {marker}"

    # Markdown table parser unit check
    parsed = parse_gold_tables_markdown(gold_md)
    assert len(parsed) == 1
    assert parsed[0]["headers"] == ["Variable", "(1)", "(2)"]
    assert len(parsed[0]["rows"]) == 2


# ── 3. Panel Profiler tests ─────────────────────────────────────────────────


def test_panel_profiler_staggered_and_few_clusters_wild_bootstrap():
    df = _make_staggered_df(n_units=30)
    prof = profile_panel(df)
    assert prof.unit_col == "firm_id"
    assert prof.time_col == "year"
    assert prof.cohort_col == "first_treat"
    assert prof.y_col == "y"
    assert prof.is_balanced is True
    assert prof.adoption_type == "staggered"
    assert prof.cohorts == [2017, 2019]
    assert prof.treated_clusters == 20
    assert prof.recommend_wild_bootstrap is True
    assert "wild_cluster_bootstrap" in prof.recommended_estimators
    assert "sun_abraham" in prof.recommended_estimators
    assert "Panel Profile" in prof.to_markdown()


def test_panel_profiler_common_adoption_and_many_clusters():
    df = _make_common_df(n_units=120)
    prof = profile_panel(df)
    assert prof.adoption_type == "common"
    assert prof.treated_clusters == 60
    assert prof.recommend_wild_bootstrap is False


# ── 4. Workflow Viz Server Unified Studio Hub tests ─────────────────────────


def test_workflow_viz_server_root_studio_hub_and_trace(tmp_path: Path):
    out_dir = tmp_path / "lab_out"
    out_dir.mkdir()
    (out_dir / "empirical_package.json").write_text(
        json.dumps({"topic": "Hub Test", "mode": "core", "unit": "firm", "main_coef": 0.11, "main_p": 0.01}),
        encoding="utf-8",
    )
    (out_dir / "trace_index.json").write_text(
        json.dumps({"claims": [{"section": "Intro", "claim": "Test claim", "table_ref": "T1", "verified": True}]}),
        encoding="utf-8",
    )

    missing_demo = tmp_path / "no_workflow_demo.html"
    with (
        mock.patch.object(workflow_viz_server, "HTML_FILE", missing_demo),
        mock.patch.object(workflow_viz_server, "OUTPUT_DIR", out_dir),
    ):
        server = ThreadingHTTPServer(("127.0.0.1", 0), workflow_viz_server.WFHandler)
        port = server.server_address[1]
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            # GET / serves Unified Studio Hub (200)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as r:
                assert r.status == 200
                body = r.read().decode("utf-8")
                assert "FinAI Unified Studio Hub" in body
                assert "/empirical" in body
                assert "/trace" in body
                assert "/wf_stream" in body
                assert '[data-theme="dark"]' in body
                assert "finai-studio-theme" in body

            # GET /empirical renders on the fly from empirical_package.json (200)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/empirical", timeout=5) as r:
                assert r.status == 200
                ebody = r.read().decode("utf-8")
                assert "Hub Test" in ebody
                assert "tab-event-study" in ebody
                assert '[data-theme="dark"]' in ebody

            # GET /trace HTML & JSON
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/trace", timeout=5) as r:
                assert r.status == 200
                tbody = r.read().decode("utf-8")
                assert "Test claim" in tbody
                assert '[data-theme="dark"]' in tbody
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/trace?format=json", timeout=5) as r:
                assert r.status == 200
                tdata = json.loads(r.read().decode("utf-8"))
                assert tdata["claims"][0]["table_ref"] == "T1"
        finally:
            server.shutdown()
            server.server_close()


# ── 5. Unified CLI tests ────────────────────────────────────────────────────


def test_cli_dynamic_venues_loaded_from_journal_template():
    venues = cli.load_available_venues()
    assert len(venues) >= 30
    assert "经济研究" in venues
    assert "JFE" in venues
    assert "AER" in venues


def test_cli_pipeline_forwards_args_cleanly():
    captured: list[list[str]] = []

    def _fake_wrapper(argv=None):
        captured.append(list(argv or []))
        return 0

    with mock.patch.object(cli, "pipeline_cmd_wrapper", side_effect=_fake_wrapper):
        rc = cli.main(["pipeline", "--topic", "Green Finance", "--journal", "JFE", "--output-dir", "/tmp/out"])
    assert rc == 0
    assert captured and "--topic" in captured[0] and "Green Finance" in captured[0]
    assert "--venue" in captured[0] and "JFE" in captured[0]


def test_cli_init_and_audit_and_review(tmp_path: Path):
    proj = tmp_path / "my_paper"
    rc_init = cli.main(["init", "--dir", str(proj), "--topic", "Digital Finance", "--mode", "gold", "--unit", "firm"])
    assert rc_init == 0
    assert (proj / "TOPIC.md").exists()
    pkg_path = proj / "output" / "empirical_package.json"
    assert pkg_path.exists()

    # Empty scaffold fails write-gate with exit code 1 (fail-closed)
    rc_audit = cli.main(["audit", str(pkg_path)])
    assert rc_audit == 1

    # Review catches memo voice
    ms = tmp_path / "draft.md"
    ms.write_text("# 摘要\n\n本文不是因果识别，而是描述分析。\n", encoding="utf-8")
    rc_rev = cli.main(["review", "--manuscript", str(ms)])
    assert rc_rev == 1


def test_cli_data_and_lit_review_wired_not_stubs(tmp_path: Path):
    fake_df = pd.DataFrame({"ts_code": ["000001.SZ"], "year": [2024], "roa": [0.05]})
    fake_res = mock.MagicMock(source="local_empirical", provenance="Layer0", data=fake_df)
    out_csv = tmp_path / "fetched.csv"
    with mock.patch("scripts.universal_data_fetcher.UniversalDataFetcher.fetch", return_value=fake_res) as m_fetch:
        rc = cli.main(["data", "--ticker", "000001.SZ", "--type", "financial", "--output", str(out_csv)])
    assert rc == 0
    assert m_fetch.called
    assert out_csv.exists()

    fake_paper = mock.MagicMock(
        year=2024, title="Green Credit and Innovation", venue="JFE", citation_count=42, doi="10.1000/test", arxiv_id=""
    )
    out_md = tmp_path / "lit.md"
    with (
        mock.patch("scripts.literature_download.search_semantic", return_value=[fake_paper]),
        mock.patch("scripts.literature_download.search_openalex", return_value=[]),
        mock.patch("scripts.literature_download.search_arxiv", return_value=[]),
    ):
        rc_lit = cli.main(["lit-review", "--topic", "green credit", "--max", "5", "--output", str(out_md)])
    assert rc_lit == 0
    assert out_md.exists()
    assert "Green Credit and Innovation" in out_md.read_text(encoding="utf-8")


def test_cli_lab_flagship_end_to_end_with_local_panel(tmp_path: Path):
    panel_csv = tmp_path / "panel.csv"
    _make_staggered_df(n_units=36).to_csv(panel_csv, index=False)
    out_dir = tmp_path / "lab_run"

    rc = cli.main(
        [
            "lab",
            "--panel",
            str(panel_csv),
            "--topic",
            "Staggered Carbon Policy",
            "--output-dir",
            str(out_dir),
            "--no-open",
        ]
    )
    assert rc == 0
    assert (out_dir / "panel_profile.json").exists()
    assert (out_dir / "empirical_package.json").exists()
    assert (out_dir / "GOLD_TABLES.md").exists()
    assert (out_dir / "empirical_explorer.html").exists()

    profile_json = json.loads((out_dir / "panel_profile.json").read_text(encoding="utf-8"))
    assert profile_json["adoption_type"] == "staggered"
    assert profile_json["recommend_wild_bootstrap"] is True

    explorer_html = (out_dir / "empirical_explorer.html").read_text(encoding="utf-8")
    assert "Staggered Carbon Policy" in explorer_html
    assert "tab-sensitivity" in explorer_html
    assert "tab-spec-curve" in explorer_html


def test_studio_v2_embeds_causal_dag_and_rr_workbench_tabs(tmp_path: Path) -> None:
    from scripts.core.causal_dag_auditor import build_causal_dag_payload
    from scripts.core.empirical_explorer_html import build_empirical_explorer_html
    from scripts.core.rr_workbench import RefereeComment, build_rr_workbench_payload

    pkg = {
        "topic": "Carbon Policy & Innovation",
        "x_construct": "carbon_policy",
        "y_construct": "green_patents",
        "mechanism_channels": ["rd_spending"],
        "variable_jobs": {
            "firm_size": "pre-treatment baseline scale",
            "rd_spending": "post-treatment innovation channel",
        },
    }
    dag_payload = build_causal_dag_payload(pkg)
    rr_payload = build_rr_workbench_payload(
        [
            RefereeComment(
                id="R1-1",
                category="Identification",
                severity="major",
                comment_text="Check whether rd_spending is a post-treatment bad control.",
                status="open",
            )
        ]
    )

    out_html = tmp_path / "studio_w2.html"
    build_empirical_explorer_html(
        package_data=pkg,
        causal_dag_payload=dag_payload,
        rr_workbench_payload=rr_payload,
        output_html=out_html,
    )
    html = out_html.read_text(encoding="utf-8")
    assert "tab-causal-dag" in html
    assert "tab-rr-workbench" in html
    assert "renderCausalDag" in html
    assert "exportRRResponseLetter" in html
    assert "R1-1" in html
    assert "https://cdn." not in html

