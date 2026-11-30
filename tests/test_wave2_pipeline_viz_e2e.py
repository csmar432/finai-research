"""Wave-2 End-to-End Integration Tests: Pipeline Figures + Explorer + AEA README + /empirical."""

from __future__ import annotations

import json
import threading
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats

from scripts import workflow_viz_server
from scripts.core.replication_package import AEA_REQUIRED_SECTIONS
from scripts.research_framework.enhanced_pipeline import EnhancedPipeline
from scripts.research_framework.modern_did import ModernDiDEngine


def _make_staggered_panel(seed: int = 2026) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for unit in range(40):
        cohort = 2016 if unit < 12 else (2018 if unit < 24 else 0)
        u_fe = rng.normal(0, 0.4)
        for yr in range(2013, 2022):
            treated = 1 if (cohort > 0 and yr >= cohort) else 0
            tau = (0.12 + 0.03 * (yr - cohort)) if treated else 0.0
            y = 1.0 + u_fe + 0.05 * (yr - 2013) + tau + rng.normal(0, 0.15)
            rows.append(
                {
                    "firm_id": f"F{unit:03d}",
                    "year": yr,
                    "first_treat": cohort,
                    "treat": 1 if cohort > 0 else 0,
                    "post": 1 if yr >= 2016 else 0,
                    "did": treated,
                    "y": y,
                }
            )
    return pd.DataFrame(rows)


def test_modern_did_plot_event_study_delegates_to_pub_figure(tmp_path: Path):
    df = _make_staggered_panel()
    engine = ModernDiDEngine(
        df=df,
        y_var="y",
        treat_var="treat",
        time_var="year",
        unit_var="firm_id",
    )
    # Mock event_study_data cleanly to guarantee deterministic horizons
    es_df = pd.DataFrame(
        {
            "horizon": [-3, -2, -1, 0, 1, 2],
            "coef": [-0.01, 0.01, 0.0, 0.11, 0.16, 0.19],
            "se": [0.03, 0.025, 0.0, 0.03, 0.032, 0.035],
            "ci_lower": [-0.07, -0.04, 0.0, 0.05, 0.10, 0.12],
            "ci_upper": [0.05, 0.06, 0.0, 0.17, 0.22, 0.26],
        }
    )
    out_png = tmp_path / "modern_did_es.png"
    with mock.patch.object(engine, "event_study_data", return_value=es_df):
        fig = engine.plot_event_study(
            horizons=[-3, -2, -1, 0, 1, 2],
            estimator="cs",
            save_path=out_png,
            style="aer",
            dual_ci=True,
        )
    assert fig is not None
    assert not fig.axes[0].spines["top"].get_visible()
    assert not fig.axes[0].spines["right"].get_visible()
    plt.close(fig)
    assert out_png.exists()
    assert out_png.stat().st_size > 2000


def test_enhanced_pipeline_step3b_generates_figures_explorer_and_aea_readme(tmp_path: Path):
    out_dir = tmp_path / "run_out"
    out_dir.mkdir(parents=True, exist_ok=True)

    # Seed empirical_package.json & GOLD_TABLES.md
    pkg = {
        "topic": "碳排放权交易与企业绿色创新",
        "mode": "core",
        "unit": "firm",
        "main_coef": 0.1482,
        "main_p": 0.0014,
        "slots": {
            "desc": "T1 描述统计",
            "baseline_stepwise": "T3 逐步回归",
            "mechanism": "T4 机制检验",
            "parallel_trends": "Fig 1 平行趋势",
            "placebo": "Fig 2 安慰剂检验",
        },
        "event_study": [
            {"period": -3, "coef": -0.01, "se": 0.028},
            {"period": -2, "coef": 0.008, "se": 0.025},
            {"period": -1, "coef": 0.0, "se": 0.0},
            {"period": 0, "coef": 0.095, "se": 0.030},
            {"period": 1, "coef": 0.148, "se": 0.032},
            {"period": 2, "coef": 0.185, "se": 0.035},
        ],
    }
    (out_dir / "empirical_package.json").write_text(
        json.dumps(pkg, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (out_dir / "GOLD_TABLES.md").write_text(
        "# 黄金八格实跑表\n\n| 变量 | (1) |\n|---|---|\n| DID | 0.1482*** |\n",
        encoding="utf-8",
    )

    pipeline = EnhancedPipeline(
        topic="碳排放权交易与企业绿色创新",
        output_dir=out_dir,
        enable_hitl=False,
    )

    rng = np.random.default_rng(42)
    placebo_coefs = rng.normal(0.0, 0.03, size=300)
    placebo_pvals = 2 * (1 - stats.norm.cdf(np.abs(placebo_coefs / 0.03)))

    pipeline.ctx.modern_did_results = {
        "event_study_data": pd.DataFrame(
            {
                "horizon": [-3, -2, 0, 1, 2],
                "coef": [-0.01, 0.008, 0.095, 0.148, 0.185],
                "se": [0.028, 0.025, 0.030, 0.032, 0.035],
            }
        ),
        "parallel_trends": {"f_stat": 0.61, "p_value": 0.609},
        "bacon_decomp": {
            "twfe_estimate": 0.148,
            "components": [
                {"weight": 0.55, "estimate": 0.16, "type": "处理组 vs 未处理组"},
                {"weight": 0.30, "estimate": 0.14, "type": "早处理 vs 晚处理"},
                {"weight": 0.15, "estimate": 0.10, "type": "晚处理 vs 早处理"},
            ],
        },
        "honest_did": {
            "m_grid": [0.0, 0.5, 1.0, 1.5, 2.0],
            "lower": [0.08, 0.05, 0.02, -0.02, -0.06],
            "upper": [0.21, 0.24, 0.27, 0.30, 0.34],
            "point_estimates": [0.148, 0.145, 0.142, 0.138, 0.135],
        },
        "placebo": {
            "placebo_coefs": placebo_coefs.tolist(),
            "placebo_pvals": placebo_pvals.tolist(),
            "true_coef": 0.1482,
        },
    }

    summary = pipeline.step3b_generate_figures(
        style="jingji_yanjiu",
        grayscale_safe=True,
        formats=("pdf", "svg", "png"),
    )

    assert summary["status"] == "ok", summary
    assert summary["total_figures"] == 4
    assert summary["total_validator_errors"] == 0

    manifest_path = Path(summary["manifest"])
    assert manifest_path.exists()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    assert manifest["total_figures"] == 4
    assert manifest["total_validator_errors"] == 0

    for stem in (
        "fig_event_study",
        "fig_bacon_decomposition",
        "fig_honest_did_sensitivity",
        "fig_placebo_dual_axis",
    ):
        for ext in ("pdf", "svg", "png"):
            p = out_dir / "figures" / f"{stem}.{ext}"
            assert p.exists() and p.stat().st_size > 500, f"Missing/empty: {p}"

    # Verify offline HTML Explorer
    explorer_path = Path(summary["explorer_html"])
    assert explorer_path.exists()
    html_text = explorer_path.read_text(encoding="utf-8")
    assert "tab-event-study" in html_text
    assert "0.1482" in html_text
    assert "<svg" in html_text

    # Verify AEA Replication Package README + manifest
    readme_path = Path(summary["aea_readme"])
    assert readme_path.exists()
    readme_text = readme_path.read_text(encoding="utf-8")
    for sec in AEA_REQUIRED_SECTIONS:
        assert sec in readme_text, f"Missing AEA section: {sec}"
    assert (out_dir / "replication" / "replication_manifest.json").exists()

    # Verify workflow_viz_server /empirical route serves explorer HTML (HTTP 200)
    with mock.patch.object(workflow_viz_server, "EMPIRICAL_HTML_FILE", explorer_path):
        server = ThreadingHTTPServer(("127.0.0.1", 0), workflow_viz_server.WFHandler)
        port = server.server_address[1]
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/empirical", timeout=5) as resp:
                assert resp.status == 200
                body = resp.read().decode("utf-8")
                assert "FinAI Empirical Explorer" in body
                assert "tab-gallery" in body
        finally:
            server.shutdown()
            server.server_close()


def test_workflow_viz_server_empirical_404_when_missing(tmp_path: Path):
    missing = tmp_path / "nonexistent_explorer.html"
    body, status = workflow_viz_server.get_empirical_html(missing)
    assert status == 404
    assert b"Empirical Explorer Not Generated Yet" in body
