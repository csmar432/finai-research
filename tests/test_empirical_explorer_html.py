"""Tests for offline self-contained HTML Empirical Results Explorer."""

from __future__ import annotations

import json
import matplotlib.pyplot as plt
import pandas as pd

from scripts.core.empirical_explorer_html import (
    build_empirical_explorer_html,
    collect_figure_assets,
    main,
)
from scripts.research_framework.empirical_figures import plot_event_study_pub


def _make_sample_package() -> dict:
    return {
        "topic": "Carbon Trading Pilot & Green Innovation</script><script>alert(1)</script>",
        "mode": "core",
        "unit": "firm",
        "main_coef": 0.1482,
        "main_p": 0.0012,
        "slots": {
            "desc": "T1 Descriptive Statistics (12 vars)",
            "baseline_stepwise": "T3 Stepwise Ladder (4 cols)",
            "mechanism": "T4 T->M (2 channels)",
            "parallel_trends": "Fig 1 Event Study (F=0.62, p=0.60)",
        },
        "dropped_slots": {
            "facts_before_reg": "Optional stylized facts omitted in compact draft",
        },
        "event_study": [
            {"period": -3, "coef": -0.01, "se": 0.03},
            {"period": -2, "coef": 0.01, "se": 0.025},
            {"period": -1, "coef": 0.0, "se": 0.0},
            {"period": 0, "coef": 0.09, "se": 0.03},
            {"period": 1, "coef": 0.15, "se": 0.032},
            {"period": 2, "coef": 0.19, "se": 0.035},
        ],
    }


def test_build_empirical_explorer_html_end_to_end(tmp_path):
    pkg_path = tmp_path / "empirical_package.json"
    pkg_path.write_text(json.dumps(_make_sample_package(), ensure_ascii=False), encoding="utf-8")

    md_path = tmp_path / "GOLD_TABLES.md"
    md_path.write_text("# Gold Tables\n\n| Col | (1) |\n|---|---|\n| DID | 0.148*** |\n", encoding="utf-8")

    fig_dir = tmp_path / "figures"
    df = pd.DataFrame({"period": [-2, 0, 1], "coef": [0.01, 0.09, 0.15], "se": [0.02, 0.03, 0.03]})
    fig = plot_event_study_pub(df, style="aer", save_path=fig_dir / "fig1_es", formats=("svg", "png"))
    plt.close(fig)

    out_html = tmp_path / "explorer.html"
    written = build_empirical_explorer_html(
        package_path=pkg_path,
        figures_dir=fig_dir,
        output_html=out_html,
        gold_tables_path=md_path,
    )
    assert written == out_html
    content = out_html.read_text(encoding="utf-8")

    # Self-contained: no external CDN script/style URLs
    assert "https://cdn." not in content
    assert "unpkg.com" not in content

    # XSS / script-breakout escaping
    assert "<script>alert(1)</script>" not in content

    # All 4 interactive tabs & key metrics present
    assert "tab-overview" in content
    assert "tab-event-study" in content
    assert "tab-gallery" in content
    assert "tab-tables" in content
    assert "0.1482" in content
    assert "AER OK" in content
    assert "<svg" in content
    assert "Copy LaTeX" in content


def test_collect_figure_assets_handles_missing_dir(tmp_path):
    assert collect_figure_assets(tmp_path / "does_not_exist") == []


def test_cli_main_builds_html(tmp_path):
    pkg_path = tmp_path / "pkg.json"
    pkg_path.write_text(json.dumps(_make_sample_package()), encoding="utf-8")
    out_html = tmp_path / "cli_out.html"
    rc = main(["--package", str(pkg_path), "--out", str(out_html)])
    assert rc == 0
    assert out_html.exists()
    assert out_html.stat().st_size > 2000
