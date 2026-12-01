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


def _extract_script_blocks(html_text: str) -> list[str]:
    from html.parser import HTMLParser

    class _ScriptExtractor(HTMLParser):
        def __init__(self) -> None:
            super().__init__(convert_charrefs=False)
            self._in_script = False
            self._buf: list[str] = []
            self.scripts: list[str] = []

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            if tag.lower() == "script":
                self._in_script = True
                self._buf = []

        def handle_endtag(self, tag: str) -> None:
            if tag.lower() == "script" and self._in_script:
                self.scripts.append("".join(self._buf))
                self._in_script = False

        def handle_data(self, data: str) -> None:
            if self._in_script:
                self._buf.append(data)

    parser = _ScriptExtractor()
    parser.feed(html_text)
    return parser.scripts


def test_studio_v25_theme_tokens_tooltips_print_and_js_integrity(tmp_path):
    import shutil
    import subprocess

    from scripts.core.empirical_explorer_html import render_empirical_explorer_html

    pkg = _make_sample_package()
    pkg["economic_significance"] = {"pct_of_pre_mean": 14.8, "sd_impact": 0.28}
    pkg["spec_curve"] = {
        "specs": [
            {"name": "Baseline", "coef": 0.1482, "se": 0.03, "pval": 0.001, "fe": "Unit+Year", "cluster": "Firm", "winsor": "None", "estimator": "TWFE"},
            {"name": "Winsor 1%", "coef": 0.1410, "se": 0.029, "pval": 0.001, "fe": "Unit+Year", "cluster": "Firm", "winsor": "1%/99%", "estimator": "TWFE"},
        ]
    }
    rendered = render_empirical_explorer_html(pkg)

    # Light & Dark theme tokens + persistence + system preference
    for marker in (
        '[data-theme="light"]',
        '[data-theme="dark"]',
        "prefers-color-scheme: dark",
        "localStorage.getItem('finai-studio-theme')",
        'id="theme-toggle"',
        'id="write-gate-pill"',
        'class="export-menu"',
        "Main Effect",
        "Economic Magnitude",
        "Write-Gate Pass Rate",
        "Figures Compliant",
        "Robustness Verdict",
        "getChartTheme()",
        "positionTooltip(",
        'id="es-tooltip"',
        'id="spec-tooltip"',
        'id="dag-tooltip"',
        "@media print",
    ):
        assert marker in rendered, f"Missing Studio v2.5 UI marker: {marker}"

    # Zero external CDN
    assert "https://cdn." not in rendered
    assert "unpkg.com" not in rendered
    assert "fonts.googleapis.com" not in rendered

    # Zero unescaped </script> inside script payload (XSS check)
    assert "<script>alert(1)</script>" not in rendered
    scripts = _extract_script_blocks(rendered)
    assert len(scripts) == 2  # early theme bootstrap + main studio script
    for s in scripts:
        assert "</script>" not in s

    # Verify JS syntax with node --check if available
    node_bin = shutil.which("node")
    if node_bin:
        for idx, s in enumerate(scripts):
            js_file = tmp_path / f"studio_script_{idx}.js"
            js_file.write_text(s, encoding="utf-8")
            proc = subprocess.run([node_bin, "--check", str(js_file)], capture_output=True, text=True, check=False)
            assert proc.returncode == 0, f"JS syntax error in script #{idx}: {proc.stderr}"
