"""Self-contained Interactive HTML Empirical Lab Studio v2 (Offline, Zero CDN).

Generates a single offline-ready HTML file (zero external CDN or Streamlit
dependencies) from ``empirical_package.json``, ``GOLD_TABLES.md``,
``output/figures/*.{svg,png,pdf}``, and optional ``trace_index.json``:
  1. Write-gate status, slot coverage (GOLD_SLOTS + CORE_OVERLAY_SLOTS),
     economic significance & multiple-testing cards
  2. Interactive Multi-Estimator Event Study SVG overlay (TWFE / Sun-Abraham /
     Callaway-Sant'Anna / BJS / Stacked DID, 90%/95% CI, AER vs 《经济研究》
     grayscale preview, client-side Download SVG)
  3. Interactive HonestDiD (M_bar) & Oster (delta) Sensitivity Scrubber with
     live zero-crossing breakdown highlight + one-click EN/ZH journal prose copy
  4. Interactive Specification Curve / Multiverse Explorer (FE/cluster/winsor/
     estimator filters + synchronized dot-matrix + sign-stability summary)
  5. Publication Figure Gallery with embedded SVG/PNG previews, journal
     compliance badges, and one-click LaTeX ``\\includegraphics`` copy
  6. Sortable HTML Gold Tables parsed from ``GOLD_TABLES.md`` with Copy Booktabs
     LaTeX & Copy Markdown buttons
  7. In-browser ``variable_jobs`` / ``story`` editor with Download Patched
     ``empirical_package.json``
  8. Paper Traceability split-pane tab accepting optional ``trace_index`` JSON

CLI usage:
    python -m scripts.core.empirical_explorer_html \\
        --package output/empirical_package.json \\
        --figures output/figures \\
        --tables output/GOLD_TABLES.md \\
        --trace-index output/trace_index.json \\
        --out output/empirical_explorer.html
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import re
from pathlib import Path
from typing import Any, Mapping

from scripts.core.plotstyle_validator import (
    IssueSeverity,
    JournalStandard,
    PlotStyleValidator,
)

__all__ = [
    "FigureAsset",
    "collect_figure_assets",
    "parse_gold_tables_markdown",
    "render_empirical_explorer_html",
    "build_empirical_explorer_html",
]

_GOLD_SLOT_KEYS: tuple[str, ...] = (
    "desc",
    "facts_before_reg",
    "baseline_stepwise",
    "tighter_compare",
    "robust_matrix",
    "mechanism",
    "sample_flow",
)

_CORE_OVERLAY_KEYS: tuple[str, ...] = (
    "parallel_trends",
    "placebo",
    "exclusive",
    "psm",
    "hetero",
)


class FigureAsset:
    """Metadata and embedded payload for a discovered publication figure."""

    def __init__(
        self,
        name: str,
        path: Path,
        fmt: str,
        data_uri: str | None = None,
        svg_markup: str | None = None,
        size_kb: float = 0.0,
        aer_errors: int = 0,
        chinese_errors: int = 0,
        issues: list[str] | None = None,
    ) -> None:
        self.name = name
        self.path = path
        self.fmt = fmt
        self.data_uri = data_uri
        self.svg_markup = svg_markup
        self.size_kb = size_kb
        self.aer_errors = aer_errors
        self.chinese_errors = chinese_errors
        self.issues = issues or []

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "filename": self.path.name,
            "fmt": self.fmt,
            "size_kb": round(self.size_kb, 1),
            "aer_errors": self.aer_errors,
            "chinese_errors": self.chinese_errors,
            "issues": self.issues,
            "latex_snippet": (
                "\\begin{figure}[htbp]\n"
                "  \\centering\n"
                f"  \\includegraphics[width=0.9\\textwidth]{{figures/{self.path.stem}.pdf}}\n"
                f"  \\caption{{{self.name}}}\n"
                f"  \\label{{fig:{self.path.stem}}}\n"
                "\\end{figure}"
            ),
        }


def collect_figure_assets(figures_dir: Path | str | None) -> list[FigureAsset]:
    """Scan ``figures_dir`` for SVG/PNG/PDF figures and run journal validation."""
    if figures_dir is None:
        return []
    root = Path(figures_dir)
    if not root.exists():
        return []

    aer_val = PlotStyleValidator(journal=JournalStandard.AER)
    cn_val = PlotStyleValidator(journal=JournalStandard.CHINESE)

    by_stem: dict[str, dict[str, Path]] = {}
    for p in sorted(root.iterdir()):
        if p.is_file() and p.suffix.lower() in (".svg", ".png", ".pdf"):
            by_stem.setdefault(p.stem, {})[p.suffix.lower().lstrip(".")] = p

    assets: list[FigureAsset] = []
    for stem, fmt_map in by_stem.items():
        preview_fmt = "svg" if "svg" in fmt_map else "png" if "png" in fmt_map else "pdf"
        path = fmt_map[preview_fmt]
        size_kb = path.stat().st_size / 1024.0

        val_target = fmt_map.get("png") or fmt_map.get("pdf") or path
        aer_issues = aer_val.validate_figure(val_target)
        cn_issues = cn_val.validate_figure(val_target)
        aer_errs = sum(1 for i in aer_issues if i.severity == IssueSeverity.ERROR)
        cn_errs = sum(1 for i in cn_issues if i.severity == IssueSeverity.ERROR)
        issue_msgs = [f"[{i.severity.value}] {i.message}" for i in aer_issues[:3]]

        svg_markup: str | None = None
        data_uri: str | None = None
        if preview_fmt == "svg":
            svg_markup = path.read_text(encoding="utf-8", errors="replace")
        elif preview_fmt == "png":
            b64 = base64.b64encode(path.read_bytes()).decode("ascii")
            data_uri = f"data:image/png;base64,{b64}"

        assets.append(
            FigureAsset(
                name=stem.replace("_", " ").title(),
                path=path,
                fmt=preview_fmt,
                data_uri=data_uri,
                svg_markup=svg_markup,
                size_kb=size_kb,
                aer_errors=aer_errs,
                chinese_errors=cn_errs,
                issues=issue_msgs,
            )
        )
    return assets


def _safe_json_for_script(obj: Any) -> str:
    """Serialize JSON safely for embedding inside an HTML ``<script>`` tag."""
    return (
        json.dumps(obj, ensure_ascii=False, default=str)
        .replace("</", "<\\/")
        .replace("<!--", "<\\!--")
    )


def _extract_dropped_map(pkg: Mapping[str, Any]) -> dict[str, str]:
    """Support BOTH ``dropped`` (list of {slot, reason}) and legacy ``dropped_slots`` (dict)."""
    out: dict[str, str] = {}
    raw_dict = pkg.get("dropped_slots")
    if isinstance(raw_dict, Mapping):
        for k, v in raw_dict.items():
            if k:
                out[str(k)] = str(v or "")
    raw_list = pkg.get("dropped")
    if isinstance(raw_list, list):
        for item in raw_list:
            if isinstance(item, Mapping) and item.get("slot"):
                out[str(item["slot"])] = str(item.get("reason") or "")
    elif isinstance(raw_list, Mapping):
        for k, v in raw_list.items():
            if k:
                out[str(k)] = str(v or "")
    return out


def _normalize_es_rows(raw_rows: Any) -> list[dict[str, Any]]:
    """Normalize event-study rows so BOTH ``period`` and ``horizon`` are present."""
    if not isinstance(raw_rows, list):
        return []
    out: list[dict[str, Any]] = []
    for row in raw_rows:
        if not isinstance(row, Mapping):
            continue
        raw_p = row.get("period") if row.get("period") is not None else row.get("horizon")
        if raw_p is None:
            raw_p = row.get("t")
        if raw_p is None or row.get("coef") is None or row.get("se") is None:
            continue
        try:
            p_num = float(raw_p)
            p_val: int | float = int(p_num) if p_num.is_integer() else p_num
            coef = float(row["coef"])
            se = float(row["se"])
        except (TypeError, ValueError):
            continue
        entry: dict[str, Any] = {
            "period": p_val,
            "horizon": p_val,
            "coef": coef,
            "se": se,
            "ci_lower": float(row.get("ci_lower", coef - 1.96 * se)),
            "ci_upper": float(row.get("ci_upper", coef + 1.96 * se)),
        }
        if row.get("pval") is not None:
            try:
                entry["pval"] = float(row["pval"])
            except (TypeError, ValueError):
                pass
        out.append(entry)
    out.sort(key=lambda r: r["period"])
    return out


def parse_gold_tables_markdown(md_text: str) -> list[dict[str, Any]]:
    """Parse Markdown pipe tables from ``GOLD_TABLES.md`` into structured table dicts."""
    if not md_text or "|" not in md_text:
        return []
    lines = md_text.splitlines()
    tables: list[dict[str, Any]] = []
    current_title = "Gold Table"
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("#"):
            current_title = line.lstrip("#").strip() or current_title
            i += 1
            continue
        if (
            line.startswith("|")
            and i + 1 < len(lines)
            and re.match(r"^\s*\|[\s:\-|]+\|\s*$", lines[i + 1])
        ):
            headers = [c.strip() for c in line.strip("|").split("|")]
            i += 2
            rows: list[list[str]] = []
            while i < len(lines) and lines[i].strip().startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                while len(cells) < len(headers):
                    cells.append("")
                rows.append(cells[: len(headers)])
                i += 1
            if headers and rows:
                tables.append({"title": current_title, "headers": headers, "rows": rows})
            continue
        i += 1
    return tables


def _render_econ_sig_card(pkg: Mapping[str, Any]) -> str:
    econ = pkg.get("economic_significance")
    if not isinstance(econ, Mapping) or not econ:
        return (
            '<div class="meta-card"><h4>Economic Significance</h4>'
            '<p class="empty-msg">No economic_significance metrics recorded yet.</p></div>'
        )
    items: list[tuple[str, str]] = [
        ("SD Impact (1σ X → σ Y)", "sd_impact"),
        ("% of Pre-Treatment Mean", "pct_of_pre_mean"),
        ("% of Sample Mean", "pct_of_sample_mean"),
        ("MDE (80% Power)", "mde_80"),
        ("Outcome Mean (Pre)", "pre_mean"),
        ("Outcome SD", "y_sd"),
    ]
    rows_html = []
    for label, key in items:
        if key in econ and econ[key] is not None:
            val = econ[key]
            val_s = f"{float(val):.4f}" if isinstance(val, (int, float)) else str(val)
            if "pct" in key and isinstance(val, (int, float)):
                val_s = f"{float(val):.2f}%"
            rows_html.append(
                f"<tr><td>{html.escape(label)}</td><td class='num'><strong>{html.escape(val_s)}</strong></td></tr>"
            )
    if not rows_html:
        for k, v in econ.items():
            rows_html.append(
                f"<tr><td>{html.escape(str(k))}</td><td class='num'>{html.escape(str(v))}</td></tr>"
            )
    return (
        '<div class="meta-card" id="card-econ-sig">'
        "<h4>Economic Significance</h4>"
        f'<table class="mini-tbl"><tbody>{"".join(rows_html)}</tbody></table>'
        "</div>"
    )


def _render_multi_testing_card(pkg: Mapping[str, Any]) -> str:
    mht = pkg.get("multi_testing")
    if not isinstance(mht, Mapping) or not mht:
        return (
            '<div class="meta-card" id="card-multi-testing"><h4>Multiple-Hypothesis Testing</h4>'
            '<p class="empty-msg">No multi_testing (BH-FDR / Romano-Wolf) block recorded yet.</p></div>'
        )
    method = str(mht.get("method") or "unspecified")
    adj = mht.get("adjusted_pvals") if isinstance(mht.get("adjusted_pvals"), Mapping) else {}
    rows_html = []
    for ch, pv in adj.items():
        try:
            pf = float(pv)
            badge = (
                '<span class="badge badge-ok">p&lt;0.05</span>'
                if pf < 0.05
                else '<span class="badge badge-warn">p&lt;0.10</span>'
                if pf < 0.10
                else '<span class="badge badge-miss">n.s.</span>'
            )
            p_str = f"{pf:.4f}"
        except (TypeError, ValueError):
            badge = ""
            p_str = str(pv)
        rows_html.append(
            f"<tr><td>{html.escape(str(ch))}</td><td class='num'>{html.escape(p_str)} {badge}</td></tr>"
        )
    body = (
        f'<table class="mini-tbl"><thead><tr><th>Hypothesis / Channel</th><th class="num">Adjusted p</th></tr></thead>'
        f'<tbody>{"".join(rows_html)}</tbody></table>'
        if rows_html
        else '<p class="empty-msg">No adjusted_pvals map populated.</p>'
    )
    return (
        '<div class="meta-card" id="card-multi-testing">'
        f'<h4>Multiple-Hypothesis Testing <span class="badge badge-neutral">{html.escape(method)}</span></h4>'
        f"{body}</div>"
    )


def _render_sortable_gold_tables(parsed_tables: list[dict[str, Any]]) -> str:
    if not parsed_tables:
        return '<p class="empty-msg">No Markdown pipe tables parsed from GOLD_TABLES.md.</p>'
    blocks: list[str] = []
    for t_idx, tbl in enumerate(parsed_tables):
        title = html.escape(tbl["title"])
        ths = "".join(
            f'<th onclick="sortGoldTable({t_idx}, {c_idx})" title="Click to sort">'
            f"{html.escape(h)} <span class='sort-ind'>⇅</span></th>"
            for c_idx, h in enumerate(tbl["headers"])
        )
        trs = []
        for row in tbl["rows"]:
            tds = "".join(f"<td>{html.escape(cell)}</td>" for cell in row)
            trs.append(f"<tr>{tds}</tr>")
        blocks.append(
            f'<div class="gold-tbl-card">'
            f'  <div class="gold-tbl-head">'
            f'    <strong>{title}</strong>'
            f'    <button class="btn-sm" onclick="copyBooktabsLatex({t_idx}, this)">Copy Booktabs LaTeX</button>'
            f'  </div>'
            f'  <div class="tbl-scroll">'
            f'    <table class="sortable-tbl" id="gold-tbl-{t_idx}" data-sort-col="-1" data-sort-dir="1">'
            f'      <thead><tr>{ths}</tr></thead>'
            f'      <tbody>{"".join(trs)}</tbody>'
            f'    </table>'
            f'  </div>'
            f'</div>'
        )
    return "\n".join(blocks)


def render_empirical_explorer_html(
    package_data: dict[str, Any] | None = None,
    *,
    figures: list[FigureAsset] | None = None,
    gold_tables_md: str = "",
    trace_index: dict[str, Any] | None = None,
    causal_dag_payload: dict[str, Any] | None = None,
    rr_workbench_payload: dict[str, Any] | None = None,
    title: str = "FinAI Empirical Lab Studio v2",
) -> str:
    """Render a complete, offline-ready single-file HTML Empirical Lab Studio v2."""
    pkg = dict(package_data or {})
    figs = list(figures or [])

    topic = str(pkg.get("topic") or pkg.get("title") or pkg.get("y_construct") or "Untitled Empirical Study")
    mode = str(pkg.get("mode") or "core")
    unit = str(pkg.get("unit") or "firm")
    slots: dict[str, Any] = dict(pkg.get("slots") or {})
    dropped: dict[str, str] = _extract_dropped_map(pkg)
    main_coef = pkg.get("main_coef")
    main_p = pkg.get("main_p")

    # Normalize primary event_study & optional multi-estimator series
    event_study_rows = _normalize_es_rows(pkg.get("event_study") or [])
    es_series: dict[str, list[dict[str, Any]]] = {}
    if event_study_rows:
        es_series["twfe"] = event_study_rows
    raw_series = pkg.get("event_study_series")
    if isinstance(raw_series, Mapping):
        for k, v in raw_series.items():
            norm = _normalize_es_rows(v)
            if norm:
                es_series[str(k)] = norm

    staggered_estimators = pkg.get("staggered_estimators")
    if not isinstance(staggered_estimators, Mapping):
        staggered_estimators = {}

    honest_did = pkg.get("honest_did") if isinstance(pkg.get("honest_did"), Mapping) else {}
    placebo = pkg.get("placebo") if isinstance(pkg.get("placebo"), Mapping) else {}
    spec_curve = pkg.get("spec_curve")
    parsed_tables = parse_gold_tables_markdown(gold_tables_md)

    def _slot_cards(keys: tuple[str, ...]) -> str:
        cards: list[str] = []
        for k in keys:
            val = slots.get(k)
            drop_reason = dropped.get(k)
            if val:
                badge_cls, badge_txt, detail = "badge-ok", "PRESENT", str(val)
            elif drop_reason:
                badge_cls, badge_txt, detail = "badge-warn", "DROPPED", str(drop_reason)
            else:
                badge_cls, badge_txt, detail = "badge-miss", "MISSING", "Not yet populated"
            cards.append(
                f'<div class="slot-card">'
                f'<div class="slot-head"><span class="slot-key">{html.escape(k)}</span>'
                f'<span class="badge {badge_cls}">{badge_txt}</span></div>'
                f'<div class="slot-detail">{html.escape(detail)}</div>'
                f"</div>"
            )
        return "\n".join(cards)

    fig_cards_html: list[str] = []
    for idx, asset in enumerate(figs):
        aer_badge = (
            '<span class="badge badge-ok">AER OK</span>'
            if asset.aer_errors == 0
            else f'<span class="badge badge-miss">AER {asset.aer_errors} err</span>'
        )
        cn_badge = (
            '<span class="badge badge-ok">经济研究 OK</span>'
            if asset.chinese_errors == 0
            else f'<span class="badge badge-warn">经济研究 {asset.chinese_errors} err</span>'
        )
        if asset.svg_markup:
            preview = f'<div class="fig-preview svg-wrap">{asset.svg_markup}</div>'
        elif asset.data_uri:
            preview = f'<div class="fig-preview"><img src="{asset.data_uri}" alt="{html.escape(asset.name)}"/></div>'
        else:
            preview = f'<div class="fig-preview fig-pdf-placeholder">PDF Vector ({asset.size_kb:.1f} KB)</div>'

        meta = asset.to_dict()
        latex_attr = html.escape(meta["latex_snippet"], quote=True)
        fig_cards_html.append(
            f'<div class="fig-card" data-fig-idx="{idx}">'
            f'  <div class="fig-head">'
            f"    <strong>{html.escape(asset.name)}</strong>"
            f'    <div class="fig-badges">{aer_badge}{cn_badge}'
            f'      <span class="badge badge-neutral">{html.escape(asset.fmt.upper())} · {asset.size_kb:.1f} KB</span>'
            f"    </div>"
            f"  </div>"
            f"  {preview}"
            f'  <div class="fig-actions">'
            f'    <button class="btn-sm" onclick="copyText(this.dataset.latex, this)" data-latex="{latex_attr}">Copy LaTeX</button>'
            f"  </div>"
            f"</div>"
        )

    gallery_body = (
        "\n".join(fig_cards_html)
        if fig_cards_html
        else '<p class="empty-msg">No publication figures discovered in figures directory yet.</p>'
    )

    payload_json = _safe_json_for_script(
        {
            "topic": topic,
            "mode": mode,
            "unit": unit,
            "main_coef": main_coef,
            "main_p": main_p,
            "event_study": event_study_rows,
            "event_study_series": es_series,
            "staggered_estimators": dict(staggered_estimators),
            "honest_did": dict(honest_did),
            "placebo": dict(placebo),
            "spec_curve": spec_curve,
            "parsed_tables": parsed_tables,
            "figures": [a.to_dict() for a in figs],
            "trace_index": trace_index or {},
            "causal_dag": dict(causal_dag_payload)
            if isinstance(causal_dag_payload, Mapping)
            else (dict(pkg.get("causal_dag")) if isinstance(pkg.get("causal_dag"), Mapping) else {}),
            "rr_workbench": dict(rr_workbench_payload)
            if isinstance(rr_workbench_payload, Mapping)
            else (dict(pkg.get("rr_workbench")) if isinstance(pkg.get("rr_workbench"), Mapping) else {}),
            "raw_package": pkg,
        }
    )

    coef_str = f"{float(main_coef):.4f}" if isinstance(main_coef, (int, float)) else "—"
    pval_str = f"{float(main_p):.4f}" if isinstance(main_p, (int, float)) else "—"
    n_present = sum(1 for k in _GOLD_SLOT_KEYS if slots.get(k))
    n_specs = 0
    if isinstance(spec_curve, Mapping) and isinstance(spec_curve.get("specs"), list):
        n_specs = len(spec_curve["specs"])
    elif isinstance(spec_curve, list):
        n_specs = len(spec_curve)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{html.escape(title)}</title>
<style>
  :root {{
    --bg: #f6f8fa; --card: #ffffff; --ink: #1a1d20; --muted: #5c636a;
    --border: #dce1e6; --navy: #1b365d; --burgundy: #8c1d40; --teal: #0f766e;
    --ok-bg: #e6f4ea; --ok-ink: #137333;
    --warn-bg: #fef7e0; --warn-ink: #b06000;
    --miss-bg: #fce8e6; --miss-ink: #c5221f;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "Songti SC", "Noto Sans CJK SC", sans-serif;
    background: var(--bg); color: var(--ink); line-height: 1.5;
  }}
  header {{
    background: var(--navy); color: #fff; padding: 1.15rem 2rem;
    border-bottom: 3px solid var(--burgundy);
  }}
  header h1 {{ margin: 0 0 0.25rem 0; font-size: 1.32rem; font-weight: 600; }}
  header .sub {{ font-size: 0.88rem; opacity: 0.88; }}
  .container {{ max-width: 1280px; margin: 0 auto; padding: 1.25rem 1.75rem 3rem; }}
  .kpi-row {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(175px, 1fr)); gap: 0.9rem; margin-bottom: 1.25rem; }}
  .kpi {{ background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 0.85rem 1.05rem; }}
  .kpi .k-label {{ font-size: 0.74rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); }}
  .kpi .k-val {{ font-size: 1.3rem; font-weight: 700; color: var(--navy); margin-top: 0.2rem; }}
  .tabs {{ display: flex; gap: 0.35rem; border-bottom: 1px solid var(--border); margin-bottom: 1.15rem; flex-wrap: wrap; }}
  .tab-btn {{
    background: transparent; border: none; border-bottom: 2px solid transparent;
    padding: 0.55rem 0.9rem; cursor: pointer; font-size: 0.88rem; font-weight: 500; color: var(--muted);
  }}
  .tab-btn.active {{ color: var(--navy); border-bottom-color: var(--navy); font-weight: 600; }}
  .panel {{ display: none; }}
  .panel.active {{ display: block; }}
  .slot-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 0.8rem; margin-bottom: 1.25rem; }}
  .slot-card, .meta-card, .gold-tbl-card {{ background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 0.9rem 1rem; }}
  .meta-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(340px, 1fr)); gap: 1rem; margin-bottom: 1.25rem; }}
  .meta-card h4 {{ margin: 0 0 0.6rem 0; font-size: 0.95rem; color: var(--navy); }}
  .slot-head {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.35rem; }}
  .slot-key {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.84rem; font-weight: 600; }}
  .slot-detail {{ font-size: 0.84rem; color: var(--muted); }}
  .badge {{ display: inline-block; padding: 0.12rem 0.5rem; border-radius: 999px; font-size: 0.72rem; font-weight: 600; margin-left: 0.25rem; }}
  .badge-ok {{ background: var(--ok-bg); color: var(--ok-ink); }}
  .badge-warn {{ background: var(--warn-bg); color: var(--warn-ink); }}
  .badge-miss {{ background: var(--miss-bg); color: var(--miss-ink); }}
  .badge-neutral {{ background: #eef1f4; color: #3c434a; }}
  .fig-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(460px, 1fr)); gap: 1.15rem; }}
  .fig-card {{ background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 1rem; }}
  .fig-head {{ display: flex; justify-content: space-between; align-items: center; gap: 0.5rem; margin-bottom: 0.75rem; flex-wrap: wrap; }}
  .fig-preview img, .fig-preview svg {{ max-width: 100%; height: auto; display: block; margin: 0 auto; }}
  .fig-pdf-placeholder {{ padding: 2rem; text-align: center; background: #f1f3f5; color: var(--muted); border-radius: 6px; }}
  .fig-actions {{ margin-top: 0.75rem; display: flex; justify-content: flex-end; gap: 0.5rem; }}
  .btn-sm {{
    background: var(--navy); color: #fff; border: none; border-radius: 5px;
    padding: 0.36rem 0.78rem; font-size: 0.8rem; cursor: pointer;
  }}
  .btn-sm:hover {{ opacity: 0.9; }}
  .btn-secondary {{ background: #495057; }}
  .btn-accent {{ background: var(--burgundy); }}
  .controls-bar {{
    display: flex; gap: 0.9rem; align-items: center; flex-wrap: wrap; margin-bottom: 0.9rem;
    background: var(--card); padding: 0.75rem 1rem; border: 1px solid var(--border); border-radius: 8px; font-size: 0.86rem;
  }}
  .es-box {{ background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 1rem; position: relative; }}
  .tooltip {{
    position: absolute; pointer-events: none; background: rgba(26,29,32,0.94); color: #fff;
    padding: 0.45rem 0.65rem; border-radius: 5px; font-size: 0.78rem; display: none; z-index: 20;
  }}
  .mini-tbl, .sortable-tbl {{ width: 100%; border-collapse: collapse; font-size: 0.84rem; }}
  .mini-tbl th, .mini-tbl td, .sortable-tbl th, .sortable-tbl td {{
    padding: 0.42rem 0.6rem; border-bottom: 1px solid var(--border); text-align: left;
  }}
  .sortable-tbl th {{ background: #f1f4f8; cursor: pointer; user-select: none; white-space: nowrap; }}
  .sortable-tbl tr:hover td {{ background: #f8fafc; }}
  .sort-ind {{ font-size: 0.72rem; color: var(--muted); }}
  .num {{ text-align: right; font-variant-numeric: tabular-nums; }}
  .gold-tbl-card {{ margin-bottom: 1rem; }}
  .gold-tbl-head {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.6rem; gap: 0.5rem; flex-wrap: wrap; }}
  .tbl-scroll {{ overflow-x: auto; }}
  pre.tables-pre {{
    background: var(--card); border: 1px solid var(--border); border-radius: 8px;
    padding: 1rem; overflow-x: auto; font-size: 0.82rem; white-space: pre-wrap;
  }}
  .sens-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(420px, 1fr)); gap: 1rem; }}
  .slider-row {{ display: flex; align-items: center; gap: 0.75rem; margin: 0.6rem 0; flex-wrap: wrap; }}
  .slider-row input[type="range"] {{ flex: 1; min-width: 180px; }}
  .prose-box {{
    background: #f8f9fa; border: 1px solid var(--border); border-radius: 6px;
    padding: 0.65rem 0.8rem; font-size: 0.83rem; margin-top: 0.6rem;
  }}
  .editor-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 1rem; }}
  .field-row {{ margin-bottom: 0.65rem; }}
  .field-row label {{ display: block; font-size: 0.78rem; font-weight: 600; color: var(--muted); margin-bottom: 0.2rem; }}
  .field-row input, .field-row textarea, .field-row select {{
    width: 100%; padding: 0.42rem 0.55rem; border: 1px solid var(--border); border-radius: 5px;
    font-family: inherit; font-size: 0.84rem;
  }}
  .trace-split {{ display: grid; grid-template-columns: 1.15fr 1fr; gap: 1rem; }}
  @media (max-width: 860px) {{ .trace-split {{ grid-template-columns: 1fr; }} }}
  .trace-item {{
    border: 1px solid var(--border); border-radius: 6px; padding: 0.65rem 0.8rem;
    margin-bottom: 0.55rem; cursor: pointer; background: var(--card);
  }}
  .trace-item.active {{ border-color: var(--navy); box-shadow: 0 0 0 2px rgba(27,54,93,0.12); }}
  .empty-msg {{ color: var(--muted); font-style: italic; font-size: 0.88rem; }}
</style>
</head>
<body>
<header>
  <h1>{html.escape(title)}</h1>
  <div class="sub">Topic: {html.escape(topic)} · Mode: {html.escape(mode)} · Unit: {html.escape(unit)}</div>
</header>
<div class="container">
  <div class="kpi-row">
    <div class="kpi"><div class="k-label">Main Estimate</div><div class="k-val">{coef_str}</div></div>
    <div class="kpi"><div class="k-label">Main p-value</div><div class="k-val">{pval_str}</div></div>
    <div class="kpi"><div class="k-label">Gold Slots Filled</div><div class="k-val">{n_present} / {len(_GOLD_SLOT_KEYS)}</div></div>
    <div class="kpi"><div class="k-label">Publication Figures</div><div class="k-val">{len(figs)}</div></div>
    <div class="kpi"><div class="k-label">Multiverse Specs</div><div class="k-val">{n_specs}</div></div>
  </div>

  <div class="tabs">
    <button class="tab-btn active" onclick="switchTab('overview', this)">Write-Gate &amp; Slots</button>
    <button class="tab-btn" onclick="switchTab('event-study', this)">Multi-Estimator Event Study</button>
    <button class="tab-btn" onclick="switchTab('sensitivity', this)">HonestDiD &amp; Oster</button>
    <button class="tab-btn" onclick="switchTab('spec-curve', this)">Spec Curve</button>
    <button class="tab-btn" onclick="switchTab('gallery', this)">Publication Figures ({len(figs)})</button>
    <button class="tab-btn" onclick="switchTab('tables', this)">Gold Tables</button>
    <button class="tab-btn" onclick="switchTab('editor', this)">Package Editor</button>
    <button class="tab-btn" onclick="switchTab('trace', this)">Paper Traceability</button>
    <button class="tab-btn" onclick="switchTab('causal-dag', this)">Causal DAG</button>
    <button class="tab-btn" onclick="switchTab('rr-workbench', this)">R&amp;R Workbench</button>
  </div>

  <!-- Tab 1: Overview -->
  <section id="tab-overview" class="panel active">
    <div class="meta-grid">
      {_render_econ_sig_card(pkg)}
      {_render_multi_testing_card(pkg)}
    </div>
    <h3>Gold Slots</h3>
    <div class="slot-grid">{_slot_cards(_GOLD_SLOT_KEYS)}</div>
    <h3>Core Overlay Slots</h3>
    <div class="slot-grid">{_slot_cards(_CORE_OVERLAY_KEYS)}</div>
  </section>

  <!-- Tab 2: Multi-Estimator Event Study -->
  <section id="tab-event-study" class="panel">
    <div class="controls-bar">
      <strong>Estimators:</strong>
      <label><input type="checkbox" class="es-est" value="twfe" checked onchange="renderES()"/> TWFE</label>
      <label><input type="checkbox" class="es-est" value="sun_abraham" checked onchange="renderES()"/> Sun-Abraham</label>
      <label><input type="checkbox" class="es-est" value="cs" checked onchange="renderES()"/> Callaway-Sant'Anna</label>
      <label><input type="checkbox" class="es-est" value="bjs_imputation" checked onchange="renderES()"/> BJS</label>
      <label><input type="checkbox" class="es-est" value="stacked_did" checked onchange="renderES()"/> Stacked DID</label>
      <span style="color:#ccc;">|</span>
      <label><input type="checkbox" id="toggle-ci95" checked onchange="renderES()"/> 95% CI</label>
      <label><input type="checkbox" id="toggle-ci90" checked onchange="renderES()"/> 90% CI</label>
      <label><input type="checkbox" id="toggle-gray" onchange="renderES()"/> 《经济研究》 Grayscale</label>
      <button class="btn-sm" onclick="downloadSvg('es-svg', 'event_study.svg')">Download SVG</button>
    </div>
    <div class="es-box">
      <svg id="es-svg" viewBox="0 0 820 390" width="100%" height="390" role="img" aria-label="Interactive Multi-Estimator Event Study"></svg>
      <div id="es-tooltip" class="tooltip"></div>
    </div>
  </section>

  <!-- Tab 3: HonestDiD & Oster Sensitivity Scrubber -->
  <section id="tab-sensitivity" class="panel">
    <div class="sens-grid">
      <div class="meta-card">
        <h4>Rambachan &amp; Roth (2023) HonestDiD Sensitivity (M&#772;)</h4>
        <div class="slider-row">
          <label for="honest-slider"><strong>M&#772;:</strong> <span id="honest-m-val">0.50</span></label>
          <input type="range" id="honest-slider" min="0" max="2" step="0.05" value="0.5" oninput="renderHonestDiD()"/>
          <span id="honest-status" class="badge badge-ok">Robust</span>
        </div>
        <svg id="honest-svg" viewBox="0 0 460 250" width="100%" height="250" role="img" aria-label="HonestDiD Sensitivity"></svg>
        <div id="honest-breakdown-info" style="font-size:0.84rem;margin-top:0.4rem;"></div>
      </div>

      <div class="meta-card">
        <h4>Oster (2019) Selection-on-Unobservables (&delta;)</h4>
        <div class="slider-row">
          <label for="oster-slider"><strong>&delta;:</strong> <span id="oster-d-val">1.00</span></label>
          <input type="range" id="oster-slider" min="0" max="3" step="0.05" value="1.0" oninput="renderOster()"/>
          <label>R<sub>max</sub>:
            <select id="oster-rmax" onchange="renderOster()">
              <option value="1.3">1.3 &times; R&sup2;</option>
              <option value="1.5">1.5 &times; R&sup2;</option>
              <option value="2.0">2.0 &times; R&sup2;</option>
            </select>
          </label>
          <span id="oster-status" class="badge badge-ok">Stable</span>
        </div>
        <svg id="oster-svg" viewBox="0 0 460 250" width="100%" height="250" role="img" aria-label="Oster Delta Sensitivity"></svg>
        <div id="oster-breakdown-info" style="font-size:0.84rem;margin-top:0.4rem;"></div>
      </div>
    </div>
    <div class="meta-card" style="margin-top:1rem;">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.5rem;">
        <h4 style="margin:0;">Journal Sensitivity Prose Generator</h4>
        <div style="display:flex;gap:0.5rem;">
          <button class="btn-sm" onclick="copyText(document.getElementById('sens-prose-en').textContent, this)">Copy EN Prose</button>
          <button class="btn-sm btn-accent" onclick="copyText(document.getElementById('sens-prose-zh').textContent, this)">Copy ZH Prose</button>
        </div>
      </div>
      <div class="prose-box"><strong>AER / JFE (EN):</strong> <span id="sens-prose-en"></span></div>
      <div class="prose-box"><strong>《经济研究》 (ZH):</strong> <span id="sens-prose-zh"></span></div>
    </div>
  </section>

  <!-- Tab 4: Specification Curve / Multiverse Explorer -->
  <section id="tab-spec-curve" class="panel">
    <div class="controls-bar" id="spec-filters">
      <label>FE: <select id="flt-fe" onchange="renderSpecCurve()"><option value="ALL">All</option></select></label>
      <label>Cluster: <select id="flt-cluster" onchange="renderSpecCurve()"><option value="ALL">All</option></select></label>
      <label>Winsor: <select id="flt-winsor" onchange="renderSpecCurve()"><option value="ALL">All</option></select></label>
      <label>Estimator: <select id="flt-est" onchange="renderSpecCurve()"><option value="ALL">All</option></select></label>
      <button class="btn-sm btn-secondary" onclick="resetSpecFilters()">Reset</button>
      <button class="btn-sm" onclick="downloadSvg('spec-svg', 'spec_curve.svg')">Download SVG</button>
    </div>
    <div class="kpi-row" id="spec-summary-kpis"></div>
    <div class="es-box">
      <svg id="spec-svg" viewBox="0 0 860 440" width="100%" height="440" role="img" aria-label="Specification Curve"></svg>
      <div id="spec-tooltip" class="tooltip"></div>
    </div>
  </section>

  <!-- Tab 5: Publication Figure Gallery -->
  <section id="tab-gallery" class="panel">
    <div class="fig-grid">{gallery_body}</div>
  </section>

  <!-- Tab 6: Gold Tables -->
  <section id="tab-tables" class="panel">
    {_render_sortable_gold_tables(parsed_tables)}
    <div style="margin:0.8rem 0 0.5rem;">
      <button class="btn-sm btn-secondary" onclick="copyText(document.getElementById('gold-md').textContent, this)">Copy Markdown</button>
    </div>
    <pre id="gold-md" class="tables-pre">{html.escape(gold_tables_md or 'No GOLD_TABLES.md provided.')}</pre>
  </section>

  <!-- Tab 7: In-Browser Package Editor -->
  <section id="tab-editor" class="panel">
    <div class="controls-bar" style="justify-content:space-between;">
      <span>Edit <code>variable_jobs</code> &amp; <code>story</code> in-browser, then download a patched <code>empirical_package.json</code> ready for <code>finai audit</code>.</span>
      <button class="btn-sm btn-accent" onclick="downloadPatchedPackage()">Download Patched empirical_package.json</button>
    </div>
    <div class="editor-grid">
      <div class="meta-card">
        <h4>Story &amp; Identification Metadata</h4>
        <div class="field-row"><label>Framework</label><input id="ed-framework" type="text"/></div>
        <div class="field-row"><label>Policy Type</label>
          <select id="ed-policy-type">
            <option value="">(select)</option>
            <option value="project_system">project_system</option>
            <option value="advocacy">advocacy</option>
            <option value="mixed">mixed</option>
            <option value="not_policy">not_policy</option>
          </select>
        </div>
        <div class="field-row"><label>Policy Type Basis</label><input id="ed-policy-basis" type="text"/></div>
        <div class="field-row"><label>Mechanism Theory (T → M → Y)</label><input id="ed-mech-theory" type="text"/></div>
        <div class="field-row"><label>Story Question</label><input id="ed-story-q" type="text"/></div>
        <div class="field-row"><label>Story Tension</label><textarea id="ed-story-tension" rows="2"></textarea></div>
        <div class="field-row"><label>Story Answer (number-free)</label><textarea id="ed-story-answer" rows="2"></textarea></div>
        <div class="field-row"><label>Story Pitch (150–400 chars, number-free)</label><textarea id="ed-story-pitch" rows="4"></textarea></div>
      </div>
      <div class="meta-card">
        <h4>Variable Jobs (Control Battery)</h4>
        <div id="ed-var-jobs"></div>
        <button class="btn-sm" style="margin-top:0.5rem;" onclick="addVariableJobRow()">+ Add Variable Job</button>
      </div>
    </div>
  </section>

  <!-- Tab 8: Paper Traceability Split-Pane -->
  <section id="tab-trace" class="panel">
    <div class="controls-bar">
      <input type="text" id="trace-search" placeholder="Filter manuscript claims, table refs, or metrics..." oninput="renderTracePane()" style="flex:1;min-width:240px;padding:0.4rem 0.6rem;border:1px solid var(--border);border-radius:5px;"/>
      <span id="trace-count" class="badge badge-neutral">0 items</span>
    </div>
    <div class="trace-split">
      <div class="meta-card">
        <h4>Manuscript Claims &amp; Numeric Anchors</h4>
        <div id="trace-left"></div>
      </div>
      <div class="meta-card">
        <h4>Linked Empirical Evidence &amp; Provenance</h4>
        <div id="trace-right"><p class="empty-msg">Select a claim on the left to inspect its backing empirical artifact.</p></div>
      </div>
    </div>
  </section>

  <!-- Tab 9: Interactive Causal DAG Auditor -->
  <section id="tab-causal-dag" class="panel">
    <div class="controls-bar" style="justify-content:space-between;">
      <div>
        <strong>Causal Identification Graph</strong>
        <span id="dag-summary-badge" class="badge badge-neutral" style="margin-left:0.5rem;">No DAG loaded</span>
      </div>
      <div style="display:flex;gap:0.5rem;align-items:center;">
        <span class="badge badge-ok">Valid / Treatment / Outcome</span>
        <span class="badge badge-miss">Bad Control</span>
        <span class="badge badge-warn">Collider Threat</span>
        <button class="btn-sm" onclick="downloadSvg('dag-svg', 'causal_dag.svg')">Download SVG</button>
      </div>
    </div>
    <div class="es-box">
      <svg id="dag-svg" viewBox="0 0 860 380" width="100%" height="380" role="img" aria-label="Interactive Causal DAG"></svg>
    </div>
    <div class="meta-grid" style="margin-top:0.8rem;">
      <div class="meta-card">
        <h4>Threat Annotations (Bad Controls &amp; Colliders)</h4>
        <div id="dag-threats"><p class="empty-msg">No causal DAG payload loaded (pass --causal-dag or causal_dag_payload).</p></div>
      </div>
      <div class="meta-card">
        <h4>Backdoor Adjustment Sets &amp; Thinking Questions</h4>
        <div id="dag-backdoor"><p class="empty-msg">No adjustment set analysis loaded.</p></div>
      </div>
    </div>
  </section>

  <!-- Tab 10: Interactive R&R Workbench -->
  <section id="tab-rr-workbench" class="panel">
    <div class="controls-bar" style="justify-content:space-between;">
      <div style="display:flex;gap:0.6rem;align-items:center;flex-wrap:wrap;">
        <strong>R&amp;R Workbench</strong>
        <span id="rr-verdict-badge" class="badge badge-neutral">UNVERIFIED</span>
        <span id="rr-progress-badge" class="badge badge-neutral">0 / 0 addressed</span>
      </div>
      <div style="display:flex;gap:0.5rem;">
        <select id="rr-filter-status" onchange="renderRRWorkbench()">
          <option value="ALL">All Statuses</option>
          <option value="open">Open</option>
          <option value="partial">Partial</option>
          <option value="addressed">Addressed</option>
          <option value="needs_downgrade">Needs Downgrade</option>
        </select>
        <button class="btn-sm btn-accent" onclick="exportRRResponseLetter()">Export Response Letter (.md)</button>
      </div>
    </div>
    <div id="rr-comments-list"></div>
  </section>
</div>

<script>
const EMPIRICAL_DATA = {payload_json};

const EST_META = {{
  twfe: {{ label: 'TWFE', color: '#1b365d', dash: '', shape: 'circle' }},
  sun_abraham: {{ label: 'Sun-Abraham', color: '#8c1d40', dash: '5 3', shape: 'square' }},
  cs: {{ label: 'Callaway-Sant\'Anna', color: '#0f766e', dash: '2 2', shape: 'diamond' }},
  bjs_imputation: {{ label: 'BJS Imputation', color: '#b45309', dash: '8 3 2 3', shape: 'triangle' }},
  stacked_did: {{ label: 'Stacked DID', color: '#6d28d9', dash: '4 4', shape: 'circle' }},
}};

function switchTab(id, btn) {{
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  const el = document.getElementById('tab-' + id);
  if (el) el.classList.add('active');
  if (btn) btn.classList.add('active');
  if (id === 'event-study') renderES();
  if (id === 'sensitivity') {{ renderHonestDiD(); renderOster(); }}
  if (id === 'spec-curve') renderSpecCurve();
  if (id === 'trace') renderTracePane();
  if (id === 'causal-dag') renderCausalDag();
  if (id === 'rr-workbench') renderRRWorkbench();
}}

function copyText(text, btn) {{
  if (navigator.clipboard && navigator.clipboard.writeText) {{
    navigator.clipboard.writeText(text).then(() => {{
      if (btn) {{
        const prev = btn.textContent; btn.textContent = 'Copied!';
        setTimeout(() => {{ btn.textContent = prev; }}, 1200);
      }}
    }});
  }}
}}

function downloadSvg(svgId, filename) {{
  const svg = document.getElementById(svgId);
  if (!svg) return;
  const src = new XMLSerializer().serializeToString(svg);
  const blob = new Blob([src], {{ type: 'image/svg+xml;charset=utf-8' }});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = filename; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}}

// ── Multi-Estimator Event Study ───────────────────────────────────────────
function renderES() {{
  const svg = document.getElementById('es-svg');
  const tip = document.getElementById('es-tooltip');
  const seriesMap = EMPIRICAL_DATA.event_study_series || {{}};
  const stag = EMPIRICAL_DATA.staggered_estimators || {{}};
  const checked = Array.from(document.querySelectorAll('.es-est:checked')).map(cb => cb.value);

  const activeSeries = [];
  checked.forEach(est => {{
    if (seriesMap[est] && seriesMap[est].length) {{
      activeSeries.push({{ key: est, rows: seriesMap[est].slice().sort((a,b) => (a.period ?? a.horizon) - (b.period ?? b.horizon)) }});
    }}
  }});
  const attOverlays = checked.filter(est => est !== 'twfe' && !seriesMap[est] && stag[est] && typeof stag[est].coef === 'number');

  if (!activeSeries.length) {{
    svg.innerHTML = '<text x="410" y="195" text-anchor="middle" fill="#6c757d" font-size="14">No event_study series in empirical_package.json</text>';
    return;
  }}

  const show95 = document.getElementById('toggle-ci95').checked;
  const show90 = document.getElementById('toggle-ci90').checked;
  const gray = document.getElementById('toggle-gray').checked;
  const W = 820, H = 390, m = {{l: 66, r: 30, t: 34, b: 50}};

  const allRows = activeSeries.flatMap(s => s.rows);
  const xs = allRows.map(r => r.period ?? r.horizon);
  let lo = Math.min(0, ...allRows.map(r => r.coef - 1.96 * r.se));
  let hi = Math.max(0, ...allRows.map(r => r.coef + 1.96 * r.se));
  attOverlays.forEach(k => {{
    lo = Math.min(lo, stag[k].coef - 1.96 * (stag[k].se || 0));
    hi = Math.max(hi, stag[k].coef + 1.96 * (stag[k].se || 0));
  }});
  const pad = Math.max((hi - lo) * 0.14, 0.05);
  const xMin = Math.min(...xs) - 0.6, xMax = Math.max(...xs) + 0.6;
  const yMin = lo - pad, yMax = hi + pad;
  const sx = v => m.l + (v - xMin) / (xMax - xMin) * (W - m.l - m.r);
  const sy = v => H - m.b - (v - yMin) / (yMax - yMin) * (H - m.t - m.b);

  let out = '';
  // Grid & Y ticks
  for (let i = 0; i <= 4; i++) {{
    const yv = yMin + (yMax - yMin) * i / 4;
    const yp = sy(yv);
    out += `<line x1="${{m.l}}" y1="${{yp}}" x2="${{W-m.r}}" y2="${{yp}}" stroke="#eceff3" stroke-width="1"/>`;
    out += `<text x="${{m.l-8}}" y="${{yp+4}}" text-anchor="end" font-size="10.5" fill="#444">${{yv.toFixed(2)}}</text>`;
  }}
  // Zero & onset
  out += `<line x1="${{m.l}}" y1="${{sy(0)}}" x2="${{W-m.r}}" y2="${{sy(0)}}" stroke="#222" stroke-width="1.1"/>`;
  out += `<line x1="${{sx(-0.5)}}" y1="${{m.t}}" x2="${{sx(-0.5)}}" y2="${{H-m.b}}" stroke="#666" stroke-dasharray="4 3" stroke-width="1"/>`;
  out += `<line x1="${{m.l}}" y1="${{m.t}}" x2="${{m.l}}" y2="${{H-m.b}}" stroke="#222" stroke-width="1"/>`;
  out += `<line x1="${{m.l}}" y1="${{H-m.b}}" x2="${{W-m.r}}" y2="${{H-m.b}}" stroke="#222" stroke-width="1"/>`;

  // X ticks
  const uniqX = Array.from(new Set(xs)).sort((a,b) => a - b);
  uniqX.forEach(t => {{
    out += `<text x="${{sx(t)}}" y="${{H-m.b+18}}" text-anchor="middle" font-size="11" fill="#333">${{t}}</text>`;
  }});

  // Legend
  let legX = m.l;
  const nS = activeSeries.length;
  activeSeries.forEach((s, sIdx) => {{
    const meta = EST_META[s.key] || {{ label: s.key, color: '#1b365d', dash: '' }};
    const col = gray ? (sIdx === 0 ? '#111111' : sIdx === 1 ? '#555555' : '#888888') : meta.color;
    const dodge = nS > 1 ? (sIdx - (nS - 1) / 2) * 0.12 : 0;
    const pts = s.rows.map(r => `${{sx((r.period ?? r.horizon) + dodge)}},${{sy(r.coef)}}`).join(' ');
    out += `<polyline fill="none" stroke="${{col}}" stroke-width="1.6" stroke-dasharray="${{meta.dash}}" points="${{pts}}"/>`;

    s.rows.forEach((r, idx) => {{
      const tVal = r.period ?? r.horizon;
      const cx = sx(tVal + dodge), cy = sy(r.coef);
      if (show95) {{
        out += `<line x1="${{cx}}" y1="${{sy(r.coef + 1.96 * r.se)}}" x2="${{cx}}" y2="${{sy(r.coef - 1.96 * r.se)}}" stroke="${{col}}" stroke-width="1.1"/>`;
      }}
      if (show90) {{
        out += `<line x1="${{cx}}" y1="${{sy(r.coef + 1.645 * r.se)}}" x2="${{cx}}" y2="${{sy(r.coef - 1.645 * r.se)}}" stroke="${{col}}" stroke-width="2.6"/>`;
      }}
      const fill = tVal === -1 ? '#ffffff' : col;
      out += `<circle cx="${{cx}}" cy="${{cy}}" r="4.3" fill="${{fill}}" stroke="${{col}}" stroke-width="1.4" data-series="${{sIdx}}" data-idx="${{idx}}" style="cursor:pointer"/>`;
    }});
    out += `<line x1="${{legX}}" y1="16" x2="${{legX+18}}" y2="16" stroke="${{col}}" stroke-width="2" stroke-dasharray="${{meta.dash}}"/>`;
    out += `<text x="${{legX+22}}" y="20" font-size="11" fill="#222">${{meta.label}}</text>`;
    legX += meta.label.length * 7 + 42;
  }});

  // ATT horizontal overlay bands for staggered estimators without dynamic path
  attOverlays.forEach((k, oIdx) => {{
    const meta = EST_META[k] || {{ label: k, color: '#8c1d40', dash: '5 3' }};
    const col = gray ? '#444444' : meta.color;
    const yp = sy(stag[k].coef);
    out += `<line x1="${{sx(-0.5)}}" y1="${{yp}}" x2="${{W-m.r}}" y2="${{yp}}" stroke="${{col}}" stroke-width="1.5" stroke-dasharray="6 3"/>`;
    out += `<text x="${{W-m.r-4}}" y="${{yp-4 - oIdx*12}}" text-anchor="end" font-size="10" fill="${{col}}">${{meta.label}} ATT=${{stag[k].coef.toFixed(3)}}</text>`;
  }});

  svg.innerHTML = out;
  svg.querySelectorAll('circle').forEach(c => {{
    c.addEventListener('mouseenter', () => {{
      const s = activeSeries[Number(c.dataset.series)];
      const r = s.rows[Number(c.dataset.idx)];
      const meta = EST_META[s.key] || {{ label: s.key }};
      const tVal = r.period ?? r.horizon;
      tip.style.display = 'block';
      tip.innerHTML = `<strong>${{meta.label}}</strong> (t = ${{tVal}})<br/>coef = ${{r.coef.toFixed(4)}}<br/>SE = ${{r.se.toFixed(4)}}<br/>90% CI: [${{(r.coef-1.645*r.se).toFixed(3)}}, ${{(r.coef+1.645*r.se).toFixed(3)}}]<br/>95% CI: [${{(r.coef-1.96*r.se).toFixed(3)}}, ${{(r.coef+1.96*r.se).toFixed(3)}}]`;
    }});
    c.addEventListener('mousemove', e => {{
      tip.style.left = (e.offsetX + 14) + 'px';
      tip.style.top = (e.offsetY - 12) + 'px';
    }});
    c.addEventListener('mouseleave', () => {{ tip.style.display = 'none'; }});
  }});
}}

// ── HonestDiD & Oster Sensitivity Scrubber ────────────────────────────────
let _lastBreakdownM = null;
let _lastBreakdownDelta = null;

function renderHonestDiD() {{
  const svg = document.getElementById('honest-svg');
  const slider = document.getElementById('honest-slider');
  const hd = EMPIRICAL_DATA.honest_did || {{}};
  let mGrid = hd.m_grid || [];
  let lower = hd.lower || [];
  let upper = hd.upper || [];
  const baseCoef = typeof EMPIRICAL_DATA.main_coef === 'number' ? EMPIRICAL_DATA.main_coef : 0.12;
  const baseSe = Math.max(Math.abs(baseCoef) * 0.25, 0.02);
  let synthetic = false;
  if (!mGrid.length) {{
    synthetic = true;
    mGrid = [0.0, 0.5, 1.0, 1.5, 2.0];
    lower = mGrid.map(m => baseCoef - 1.96 * baseSe - 0.05 * m);
    upper = mGrid.map(m => baseCoef + 1.96 * baseSe + 0.05 * m);
  }}
  slider.min = mGrid[0];
  slider.max = mGrid[mGrid.length - 1];
  const curM = Number(slider.value);
  document.getElementById('honest-m-val').textContent = curM.toFixed(2);

  // Interpolate [lo, hi] at curM
  function interp(arr, x) {{
    for (let i = 1; i < mGrid.length; i++) {{
      if (x <= mGrid[i] || i === mGrid.length - 1) {{
        const frac = (mGrid[i] - mGrid[i-1]) > 1e-9 ? (x - mGrid[i-1]) / (mGrid[i] - mGrid[i-1]) : 0;
        return arr[i-1] + frac * (arr[i] - arr[i-1]);
      }}
    }}
    return arr[0];
  }}
  const curLo = interp(lower, curM), curHi = interp(upper, curM);
  const includesZero = curLo <= 0 && curHi >= 0;

  // Breakdown M*
  let bm = hd.breakdown_m ?? null;
  if (bm === null) {{
    for (let i = 0; i < mGrid.length; i++) {{
      if (lower[i] <= 0 && upper[i] >= 0) {{
        if (i === 0) {{ bm = mGrid[0]; break; }}
        const pLo = lower[i-1], cLo = lower[i];
        if (pLo > 0 && cLo <= 0) {{ bm = mGrid[i-1] + (pLo / (pLo - cLo)) * (mGrid[i] - mGrid[i-1]); break; }}
        bm = mGrid[i]; break;
      }}
    }}
  }}
  _lastBreakdownM = bm;

  const badge = document.getElementById('honest-status');
  badge.className = 'badge ' + (includesZero ? 'badge-miss' : 'badge-ok');
  badge.textContent = includesZero ? 'Crosses 0 (Breakdown)' : 'Excludes 0 (Robust)';

  const W = 460, H = 250, p = {{l: 52, r: 20, t: 20, b: 36}};
  const yMin = Math.min(0, ...lower) - 0.03, yMax = Math.max(0, ...upper) + 0.03;
  const xMin = mGrid[0], xMax = Math.max(mGrid[mGrid.length - 1], xMin + 0.1);
  const sx = v => p.l + (v - xMin) / (xMax - xMin) * (W - p.l - p.r);
  const sy = v => H - p.b - (v - yMin) / (yMax - yMin) * (H - p.t - p.b);

  const upperPts = mGrid.map((m, i) => `${{sx(m)}},${{sy(upper[i])}}`).join(' ');
  const lowerPts = mGrid.slice().reverse().map((m, i) => `${{sx(m)}},${{sy(lower[lower.length - 1 - i])}}`).join(' ');

  let out = `<polygon points="${{upperPts}} ${{lowerPts}}" fill="rgba(27,54,93,0.16)" stroke="none"/>`;
  out += `<line x1="${{p.l}}" y1="${{sy(0)}}" x2="${{W-p.r}}" y2="${{sy(0)}}" stroke="#c5221f" stroke-dasharray="4 3" stroke-width="1.2"/>`;
  out += `<line x1="${{p.l}}" y1="${{p.t}}" x2="${{p.l}}" y2="${{H-p.b}}" stroke="#222"/>`;
  out += `<line x1="${{p.l}}" y1="${{H-p.b}}" x2="${{W-p.r}}" y2="${{H-p.b}}" stroke="#222"/>`;
  out += `<polyline fill="none" stroke="#1b365d" stroke-width="1.8" points="${{upperPts}}"/>`;
  out += `<polyline fill="none" stroke="#1b365d" stroke-width="1.8" points="${{mGrid.map((m,i)=>`${{sx(m)}},${{sy(lower[i])}}`).join(' ')}}"/>`;
  if (bm !== null) {{
    out += `<line x1="${{sx(bm)}}" y1="${{p.t}}" x2="${{sx(bm)}}" y2="${{H-p.b}}" stroke="#b06000" stroke-dasharray="3 2" stroke-width="1.5"/>`;
    out += `<text x="${{sx(bm)+4}}" y="${{p.t+12}}" font-size="10.5" fill="#b06000">M*=${{bm.toFixed(2)}}</text>`;
  }}
  // Current scrubber bar
  const cx = sx(curM);
  const barCol = includesZero ? '#c5221f' : '#137333';
  out += `<line x1="${{cx}}" y1="${{sy(curHi)}}" x2="${{cx}}" y2="${{sy(curLo)}}" stroke="${{barCol}}" stroke-width="3.2"/>`;
  out += `<circle cx="${{cx}}" cy="${{sy((curHi+curLo)/2)}}" r="4" fill="${{barCol}}"/>`;
  mGrid.forEach(m => {{
    out += `<text x="${{sx(m)}}" y="${{H-p.b+15}}" text-anchor="middle" font-size="10" fill="#333">${{m.toFixed(1)}}</text>`;
  }});
  svg.innerHTML = out;
  document.getElementById('honest-breakdown-info').innerHTML =
    `At M&#772;=${{curM.toFixed(2)}}: Robust 95% CI = [${{curLo.toFixed(4)}}, ${{curHi.toFixed(4)}}]. ` +
    `Breakdown value M* = <strong>${{bm !== null ? bm.toFixed(2) : '&gt;' + xMax.toFixed(1)}}</strong>` +
    (synthetic ? ' <em>(illustrative envelope from main estimate; run honest_did_sensitivity for exact bounds)</em>' : '');
  updateSensitivityProse();
}}

function renderOster() {{
  const svg = document.getElementById('oster-svg');
  const dVal = Number(document.getElementById('oster-slider').value);
  const rMult = Number(document.getElementById('oster-rmax').value);
  document.getElementById('oster-d-val').textContent = dVal.toFixed(2);

  const oster = (EMPIRICAL_DATA.honest_did || {{}}).oster || {{}};
  const bCtrl = typeof oster.beta_controlled === 'number' ? oster.beta_controlled : (typeof EMPIRICAL_DATA.main_coef === 'number' ? EMPIRICAL_DATA.main_coef : 0.148);
  const bUnc = typeof oster.beta_uncontrolled === 'number' ? oster.beta_uncontrolled : bCtrl * 1.18;
  const rCtrl = typeof oster.r2_controlled === 'number' ? oster.r2_controlled : 0.42;
  const rUnc = typeof oster.r2_uncontrolled === 'number' ? oster.r2_uncontrolled : 0.18;
  const rMax = Math.min(1.0, rCtrl * rMult);
  const denom = Math.max(rCtrl - rUnc, 0.02);
  const betaStar = d => bCtrl - d * (bUnc - bCtrl) * ((rMax - rCtrl) / denom);

  // Zero-crossing delta*
  const slope = (bUnc - bCtrl) * ((rMax - rCtrl) / denom);
  const deltaStar = Math.abs(slope) > 1e-9 ? (bCtrl / slope) : null;
  _lastBreakdownDelta = deltaStar;

  const curBeta = betaStar(dVal);
  const flipped = (curBeta * bCtrl) <= 0;
  const badge = document.getElementById('oster-status');
  badge.className = 'badge ' + (flipped ? 'badge-miss' : 'badge-ok');
  badge.textContent = flipped ? 'Sign Flipped / Zero' : 'Same Sign';

  const grid = [0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0];
  const vals = grid.map(betaStar);
  const W = 460, H = 250, p = {{l: 52, r: 20, t: 20, b: 36}};
  const yMin = Math.min(0, ...vals) - 0.03, yMax = Math.max(0, ...vals) + 0.03;
  const sx = v => p.l + (v / 3.0) * (W - p.l - p.r);
  const sy = v => H - p.b - (v - yMin) / (yMax - yMin) * (H - p.t - p.b);

  let out = `<line x1="${{p.l}}" y1="${{sy(0)}}" x2="${{W-p.r}}" y2="${{sy(0)}}" stroke="#c5221f" stroke-dasharray="4 3" stroke-width="1.2"/>`;
  out += `<line x1="${{p.l}}" y1="${{p.t}}" x2="${{p.l}}" y2="${{H-p.b}}" stroke="#222"/>`;
  out += `<line x1="${{p.l}}" y1="${{H-p.b}}" x2="${{W-p.r}}" y2="${{H-p.b}}" stroke="#222"/>`;
  out += `<polyline fill="none" stroke="#0f766e" stroke-width="2" points="${{grid.map((d,i)=>`${{sx(d)}},${{sy(vals[i])}}`).join(' ')}}"/>`;
  if (deltaStar !== null && deltaStar > 0 && deltaStar <= 3.0) {{
    out += `<line x1="${{sx(deltaStar)}}" y1="${{p.t}}" x2="${{sx(deltaStar)}}" y2="${{H-p.b}}" stroke="#b06000" stroke-dasharray="3 2" stroke-width="1.5"/>`;
    out += `<text x="${{sx(deltaStar)+4}}" y="${{p.t+12}}" font-size="10.5" fill="#b06000">&delta;*=${{deltaStar.toFixed(2)}}</text>`;
  }}
  out += `<circle cx="${{sx(dVal)}}" cy="${{sy(curBeta)}}" r="5" fill="${{flipped ? '#c5221f' : '#137333'}}"/>`;
  grid.forEach(d => {{
    out += `<text x="${{sx(d)}}" y="${{H-p.b+15}}" text-anchor="middle" font-size="10" fill="#333">${{d.toFixed(1)}}</text>`;
  }});
  svg.innerHTML = out;
  document.getElementById('oster-breakdown-info').innerHTML =
    `At &delta;=${{dVal.toFixed(2)}} (R<sub>max</sub>=${{rMax.toFixed(2)}}): &beta;* = <strong>${{curBeta.toFixed(4)}}</strong>. ` +
    `Breakdown &delta;* = <strong>${{deltaStar !== null ? deltaStar.toFixed(2) : 'N/A'}}</strong>.`;
  updateSensitivityProse();
}}

function updateSensitivityProse() {{
  const bmStr = _lastBreakdownM !== null ? _lastBreakdownM.toFixed(2) : '>2.00';
  const dStr = _lastBreakdownDelta !== null ? Math.abs(_lastBreakdownDelta).toFixed(2) : '>1.00';
  document.getElementById('sens-prose-en').textContent =
    `Following Rambachan and Roth (2023), the post-treatment effect remains statistically distinct from zero up to a relative magnitude breakdown value of M_bar* = ${{bmStr}}. Oster (2019) selection-on-unobservables bounds yield |delta*| = ${{dStr}}, indicating that omitted variables would need to be ${{dStr}} times as strong as observed controls to overturn the baseline estimate.`;
  document.getElementById('sens-prose-zh').textContent =
    `采用 Rambachan & Roth (2023) 的 HonestDiD 平行趋势敏感性检验，在相对偏离幅度不超过 M_bar* = ${{bmStr}} 时处理效应置信区间仍不包含零；同时基于 Oster (2019) 的不可观测选择偏误检验，零点临界值 |delta*| = ${{dStr}}，表明遗漏变量对结果的影响至少需达到已观测控制变量的 ${{dStr}} 倍才可能推翻基准结论。`;
}}

// ── Specification Curve / Multiverse Explorer ─────────────────────────────
function _getAllSpecs() {{
  const sc = EMPIRICAL_DATA.spec_curve;
  if (sc && Array.isArray(sc.specs)) return sc.specs;
  if (Array.isArray(sc)) return sc;
  // Synthesize from staggered_estimators if spec_curve absent
  const stag = EMPIRICAL_DATA.staggered_estimators || {{}};
  const list = [];
  if (typeof EMPIRICAL_DATA.main_coef === 'number') {{
    list.push({{ name: 'Baseline TWFE', coef: EMPIRICAL_DATA.main_coef, se: 0.03, pval: EMPIRICAL_DATA.main_p ?? 0.01, is_significant: (EMPIRICAL_DATA.main_p ?? 1) < 0.05, fe: 'Unit+Year FE', cluster: 'Firm', winsor: 'None', estimator: 'TWFE' }});
  }}
  Object.entries(stag).forEach(([k, v]) => {{
    if (typeof v.coef === 'number') {{
      list.push({{ name: k, coef: v.coef, se: v.se || 0.03, pval: v.pval ?? 0.05, is_significant: (v.pval ?? 1) < 0.05, fe: 'Unit+Year FE', cluster: 'Firm', winsor: 'None', estimator: k }});
    }}
  }});
  return list;
}}

function initSpecFilters() {{
  const specs = _getAllSpecs();
  const populate = (id, key) => {{
    const sel = document.getElementById(id);
    if (!sel) return;
    const vals = Array.from(new Set(specs.map(s => s[key] || 'Default'))).sort();
    sel.innerHTML = '<option value="ALL">All</option>' + vals.map(v => `<option value="${{v}}">${{v}}</option>`).join('');
  }};
  populate('flt-fe', 'fe');
  populate('flt-cluster', 'cluster');
  populate('flt-winsor', 'winsor');
  populate('flt-est', 'estimator');
}}

function resetSpecFilters() {{
  ['flt-fe', 'flt-cluster', 'flt-winsor', 'flt-est'].forEach(id => {{
    const el = document.getElementById(id); if (el) el.value = 'ALL';
  }});
  renderSpecCurve();
}}

function renderSpecCurve() {{
  const svg = document.getElementById('spec-svg');
  const tip = document.getElementById('spec-tooltip');
  const kpiBox = document.getElementById('spec-summary-kpis');
  const all = _getAllSpecs();
  const fFe = document.getElementById('flt-fe')?.value || 'ALL';
  const fCl = document.getElementById('flt-cluster')?.value || 'ALL';
  const fWn = document.getElementById('flt-winsor')?.value || 'ALL';
  const fEs = document.getElementById('flt-est')?.value || 'ALL';

  const specs = all.filter(s =>
    (fFe === 'ALL' || (s.fe || 'Default') === fFe) &&
    (fCl === 'ALL' || (s.cluster || 'Default') === fCl) &&
    (fWn === 'ALL' || (s.winsor || 'Default') === fWn) &&
    (fEs === 'ALL' || (s.estimator || 'Default') === fEs)
  ).slice().sort((a, b) => a.coef - b.coef);

  if (!specs.length) {{
    kpiBox.innerHTML = '';
    svg.innerHTML = '<text x="430" y="200" text-anchor="middle" fill="#6c757d" font-size="14">No specifications match the active filters.</text>';
    return;
  }}

  const baseCoef = typeof EMPIRICAL_DATA.main_coef === 'number' ? EMPIRICAL_DATA.main_coef : specs[Math.floor(specs.length/2)].coef;
  const sameSign = specs.filter(s => (s.coef * baseCoef) >= 0).length;
  const sigN = specs.filter(s => s.is_significant || (typeof s.pval === 'number' && s.pval < 0.05)).length;
  const med = specs[Math.floor(specs.length / 2)].coef;
  kpiBox.innerHTML = `
    <div class="kpi"><div class="k-label">Filtered Specs</div><div class="k-val">${{specs.length}} / ${{all.length}}</div></div>
    <div class="kpi"><div class="k-label">Sign Stability</div><div class="k-val">${{(100*sameSign/specs.length).toFixed(1)}}%</div></div>
    <div class="kpi"><div class="k-label">Sig (p &lt; 0.05)</div><div class="k-val">${{(100*sigN/specs.length).toFixed(1)}}%</div></div>
    <div class="kpi"><div class="k-label">Median Coef</div><div class="k-val">${{med.toFixed(4)}}</div></div>
  `;

  const W = 860, topH = 220, matTop = 248, rowH = 24, m = {{l: 120, r: 24, t: 20}};
  const lo = Math.min(0, ...specs.map(s => s.coef - 1.96 * (s.se || 0)));
  const hi = Math.max(0, ...specs.map(s => s.coef + 1.96 * (s.se || 0)));
  const pad = Math.max((hi - lo) * 0.14, 0.04);
  const yMin = lo - pad, yMax = hi + pad;
  const sx = idx => m.l + ((idx + 0.5) / specs.length) * (W - m.l - m.r);
  const sy = v => topH - ((v - yMin) / (yMax - yMin)) * (topH - m.t);

  // Matrix rows: distinct choices across FE / Cluster / Winsor / Estimator
  const matRows = [];
  [['fe', 'FE'], ['cluster', 'Cluster'], ['winsor', 'Winsor'], ['estimator', 'Est']].forEach(([k, lbl]) => {{
    Array.from(new Set(specs.map(s => s[k] || 'Default'))).sort().forEach(val => {{
      matRows.push({{ key: k, val, label: `${{lbl}}: ${{val}}` }});
    }});
  }});
  const totalH = Math.max(400, matTop + matRows.length * rowH + 20);
  svg.setAttribute('viewBox', `0 0 ${{W}} ${{totalH}}`);
  svg.setAttribute('height', String(totalH));

  let out = `<line x1="${{m.l}}" y1="${{sy(0)}}" x2="${{W-m.r}}" y2="${{sy(0)}}" stroke="#c5221f" stroke-dasharray="4 3" stroke-width="1"/>`;
  out += `<line x1="${{m.l}}" y1="${{sy(baseCoef)}}" x2="${{W-m.r}}" y2="${{sy(baseCoef)}}" stroke="#1b365d" stroke-dasharray="2 2" stroke-width="1"/>`;
  out += `<line x1="${{m.l}}" y1="${{m.t}}" x2="${{m.l}}" y2="${{topH}}" stroke="#222"/>`;
  out += `<line x1="${{m.l}}" y1="${{topH}}" x2="${{W-m.r}}" y2="${{topH}}" stroke="#222"/>`;

  specs.forEach((s, idx) => {{
    const cx = sx(idx), cy = sy(s.coef);
    const sig = s.is_significant || (typeof s.pval === 'number' && s.pval < 0.05);
    const col = sig ? '#1b365d' : '#9aa0a6';
    out += `<line x1="${{cx}}" y1="${{sy(s.coef + 1.96*(s.se||0))}}" x2="${{cx}}" y2="${{sy(s.coef - 1.96*(s.se||0))}}" stroke="${{col}}" stroke-width="1.4"/>`;
    out += `<circle cx="${{cx}}" cy="${{cy}}" r="4.5" fill="${{col}}" data-sidx="${{idx}}" style="cursor:pointer"/>`;
  }});

  // Synchronized Dot Matrix
  matRows.forEach((mr, rIdx) => {{
    const ry = matTop + rIdx * rowH;
    out += `<text x="${{m.l - 8}}" y="${{ry + 4}}" text-anchor="end" font-size="10.5" fill="#333">${{mr.label}}</text>`;
    out += `<line x1="${{m.l}}" y1="${{ry}}" x2="${{W-m.r}}" y2="${{ry}}" stroke="#f0f2f5"/>`;
    specs.forEach((s, cIdx) => {{
      const hit = (s[mr.key] || 'Default') === mr.val;
      out += `<circle cx="${{sx(cIdx)}}" cy="${{ry}}" r="${{hit ? 4.2 : 2.2}}" fill="${{hit ? '#1b365d' : '#dde2e7'}}"/>`;
    }});
  }});

  svg.innerHTML = out;
  svg.querySelectorAll('circle[data-sidx]').forEach(c => {{
    c.addEventListener('mouseenter', () => {{
      const s = specs[Number(c.dataset.sidx)];
      tip.style.display = 'block';
      tip.innerHTML = `<strong>${{s.name}}</strong><br/>coef = ${{s.coef.toFixed(4)}} (SE = ${{(s.se||0).toFixed(4)}})<br/>p = ${{typeof s.pval === 'number' ? s.pval.toFixed(4) : 'N/A'}}<br/>${{s.fe}} · ${{s.cluster}} · ${{s.estimator}}`;
    }});
    c.addEventListener('mousemove', e => {{
      tip.style.left = (e.offsetX + 14) + 'px';
      tip.style.top = (e.offsetY - 12) + 'px';
    }});
    c.addEventListener('mouseleave', () => {{ tip.style.display = 'none'; }});
  }});
}}

// ── Sortable Gold Tables & Booktabs LaTeX ─────────────────────────────────
function _parseCellNum(txt) {{
  const cleaned = txt.replace(/[*,%()\\s]/g, '');
  const n = Number(cleaned);
  return cleaned !== '' && Number.isFinite(n) ? n : null;
}}

function sortGoldTable(tIdx, colIdx) {{
  const tbl = document.getElementById('gold-tbl-' + tIdx);
  if (!tbl) return;
  const tbody = tbl.querySelector('tbody');
  const prevCol = Number(tbl.dataset.sortCol);
  const dir = (prevCol === colIdx) ? -Number(tbl.dataset.sortDir) : 1;
  tbl.dataset.sortCol = String(colIdx);
  tbl.dataset.sortDir = String(dir);
  const rows = Array.from(tbody.querySelectorAll('tr'));
  rows.sort((a, b) => {{
    const ta = a.children[colIdx]?.textContent.trim() || '';
    const tb = b.children[colIdx]?.textContent.trim() || '';
    const na = _parseCellNum(ta), nb = _parseCellNum(tb);
    if (na !== null && nb !== null) return (na - nb) * dir;
    return ta.localeCompare(tb) * dir;
  }});
  rows.forEach(r => tbody.appendChild(r));
}}

function copyBooktabsLatex(tIdx, btn) {{
  const tbl = (EMPIRICAL_DATA.parsed_tables || [])[tIdx];
  if (!tbl) return;
  const esc = s => String(s).replace(/([_%&#$])/g, '\\\\$1');
  const colSpec = 'l' + 'c'.repeat(Math.max(0, tbl.headers.length - 1));
  const lines = [
    '\\\\begin{{table}}[htbp]',
    '  \\\\centering',
    `  \\\\caption{{${{esc(tbl.title)}}}}`,
    `  \\\\begin{{tabular}}{{${{colSpec}}}}`,
    '    \\\\toprule',
    '    ' + tbl.headers.map(esc).join(' & ') + ' \\\\\\\\',
    '    \\\\midrule',
    ...tbl.rows.map(r => '    ' + r.map(esc).join(' & ') + ' \\\\\\\\'),
    '    \\\\bottomrule',
    '  \\\\end{{tabular}}',
    '\\\\end{{table}}',
  ];
  copyText(lines.join('\\n'), btn);
}}

// ── In-Browser Package Editor ─────────────────────────────────────────────
function initPackageEditor() {{
  const pkg = EMPIRICAL_DATA.raw_package || {{}};
  const story = pkg.story || {{}};
  const setVal = (id, v) => {{ const el = document.getElementById(id); if (el) el.value = v || ''; }};
  setVal('ed-framework', pkg.framework);
  setVal('ed-policy-type', pkg.policy_type);
  setVal('ed-policy-basis', pkg.policy_type_basis);
  setVal('ed-mech-theory', pkg.mechanism_theory);
  setVal('ed-story-q', story.question);
  setVal('ed-story-tension', story.tension);
  setVal('ed-story-answer', story.answer);
  setVal('ed-story-pitch', story.pitch);

  const jobs = Array.isArray(pkg.variable_jobs) ? pkg.variable_jobs : [];
  const box = document.getElementById('ed-var-jobs');
  box.innerHTML = '';
  jobs.forEach(j => addVariableJobRow(j));
}}

function addVariableJobRow(j) {{
  const item = j || {{ name: '', table_row: '', construct: '', job: '', basis: '' }};
  const box = document.getElementById('ed-var-jobs');
  const div = document.createElement('div');
  div.className = 'vj-row';
  div.style.cssText = 'border:1px solid var(--border);border-radius:6px;padding:0.6rem;margin-bottom:0.6rem;background:#fafbfc;';
  div.innerHTML = `
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.4rem;margin-bottom:0.35rem;">
      <input class="vj-name" placeholder="Variable name" value="${{String(item.name||'').replace(/"/g,'&quot;')}}"/>
      <input class="vj-trow" placeholder="Chinese table_row" value="${{String(item.table_row||'').replace(/"/g,'&quot;')}}"/>
    </div>
    <input class="vj-job" placeholder="Job attached to Y / treatment" style="width:100%;margin-bottom:0.35rem;" value="${{String(item.job||'').replace(/"/g,'&quot;')}}"/>
    <input class="vj-basis" placeholder="Non-sticker basis" style="width:100%;" value="${{String(item.basis||'').replace(/"/g,'&quot;')}}"/>
  `;
  box.appendChild(div);
}}

function downloadPatchedPackage() {{
  const patched = JSON.parse(JSON.stringify(EMPIRICAL_DATA.raw_package || {{}}));
  patched.framework = document.getElementById('ed-framework').value.trim();
  patched.policy_type = document.getElementById('ed-policy-type').value;
  patched.policy_type_basis = document.getElementById('ed-policy-basis').value.trim();
  patched.mechanism_theory = document.getElementById('ed-mech-theory').value.trim();
  patched.story = Object.assign({{}}, patched.story || {{}}, {{
    question: document.getElementById('ed-story-q').value.trim(),
    tension: document.getElementById('ed-story-tension').value.trim(),
    answer: document.getElementById('ed-story-answer').value.trim(),
    pitch: document.getElementById('ed-story-pitch').value.trim(),
  }});
  const rows = Array.from(document.querySelectorAll('#ed-var-jobs .vj-row')).map(div => ({{
    name: div.querySelector('.vj-name').value.trim(),
    table_row: div.querySelector('.vj-trow').value.trim(),
    construct: div.querySelector('.vj-trow').value.trim(),
    job: div.querySelector('.vj-job').value.trim(),
    basis: div.querySelector('.vj-basis').value.trim(),
  }})).filter(r => r.name);
  if (rows.length) {{
    patched.variable_jobs = rows;
    patched.battery = rows.map(r => r.name);
  }}
  const blob = new Blob([JSON.stringify(patched, null, 2)], {{ type: 'application/json;charset=utf-8' }});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = 'empirical_package.json'; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}}

// ── Paper Traceability Split-Pane ─────────────────────────────────────────
function normalizeTraceItems(ti) {{
  if (Array.isArray(ti)) return ti;
  if (!ti || typeof ti !== 'object') return [];
  if (Array.isArray(ti.claims)) return ti.claims;
  if (Array.isArray(ti.entries)) return ti.entries;
  const out = [];
  (ti.macros || []).forEach(m => out.push({{
    kind: 'macro',
    section: m.section || 'Manuscript',
    claim: `${{m.raw || m.key}} -> ${{m.formatted ?? 'UNBOUND'}}`,
    table_ref: m.table_ref || m.source || '',
    verified: m.bound !== false,
    ...m,
  }}));
  (ti.table_refs || []).forEach(t => out.push({{
    kind: 'table_ref',
    section: t.section || 'Manuscript',
    claim: t.snippet || t.raw || `Table ${{t.label || ''}}`,
    table_ref: t.slot || t.label || '',
    verified: t.resolved !== false,
    ...t,
  }}));
  (ti.figure_refs || []).forEach(f => out.push({{
    kind: 'figure_ref',
    section: f.section || 'Manuscript',
    claim: f.snippet || f.raw || `Figure ${{f.label || ''}}`,
    figure_ref: f.figure_path || f.label || '',
    verified: f.resolved !== false,
    ...f,
  }}));
  (ti.causal_overclaims || []).forEach(c => out.push({{
    kind: 'causal_overclaim',
    section: c.section || 'Manuscript',
    claim: c.snippet || c.phrase || 'Causal overclaim',
    source: c.reason || c.pattern || '',
    verified: false,
    ...c,
  }}));
  (ti.audit_findings || []).forEach(af => out.push({{
    kind: 'audit_finding',
    section: af.location || 'Manuscript',
    claim: af.message || af.code || 'Audit finding',
    source: af.code || '',
    verified: af.severity !== 'error',
    ...af,
  }}));
  return out;
}}

function renderTracePane() {{
  const left = document.getElementById('trace-left');
  const right = document.getElementById('trace-right');
  const q = (document.getElementById('trace-search')?.value || '').toLowerCase();
  const ti = EMPIRICAL_DATA.trace_index || {{}};
  const items = normalizeTraceItems(ti);
  const filtered = items.filter(it => JSON.stringify(it).toLowerCase().includes(q));
  document.getElementById('trace-count').textContent = `${{filtered.length}} items`;

  if (!filtered.length) {{
    left.innerHTML = '<p class="empty-msg">No trace_index.json entries loaded (pass --trace-index to bind manuscript claims to empirical tables/figures).</p>';
    return;
  }}
  left.innerHTML = '';
  filtered.forEach((it, idx) => {{
    const div = document.createElement('div');
    div.className = 'trace-item' + (idx === 0 ? ' active' : '');
    const sec = it.section || it.location || 'Manuscript';
    const claim = it.claim || it.text || it.sentence || JSON.stringify(it);
    const ref = it.table_ref || it.figure_ref || it.source || '';
    div.innerHTML = `<div style="display:flex;justify-content:space-between;margin-bottom:0.25rem;"><strong>${{sec}}</strong><span class="badge badge-neutral">${{ref}}</span></div><div style="font-size:0.84rem;">${{claim}}</div>`;
    div.onclick = () => {{
      left.querySelectorAll('.trace-item').forEach(el => el.classList.remove('active'));
      div.classList.add('active');
      showTraceDetail(it);
    }};
    left.appendChild(div);
  }});
  showTraceDetail(filtered[0]);
}}

function showTraceDetail(it) {{
  const right = document.getElementById('trace-right');
  const status = it.verified === false ? '<span class="badge badge-miss">Unverified</span>' : '<span class="badge badge-ok">Verified</span>';
  const rows = Object.entries(it).map(([k, v]) =>
    `<tr><td style="font-weight:600;width:34%;">${{k}}</td><td>${{typeof v === 'object' ? JSON.stringify(v) : String(v)}}</td></tr>`
  ).join('');
  right.innerHTML = `<div style="margin-bottom:0.6rem;"><strong>Evidence Record</strong> ${{status}}</div><table class="mini-tbl"><tbody>${{rows}}</tbody></table>`;
}}

// ── Interactive Causal DAG SVG Renderer ───────────────────────────────────
function renderCausalDag() {{
  const svg = document.getElementById('dag-svg');
  const threatsEl = document.getElementById('dag-threats');
  const backdoorEl = document.getElementById('dag-backdoor');
  const badge = document.getElementById('dag-summary-badge');
  const dag = EMPIRICAL_DATA.causal_dag || {{}};
  const nodes = Array.isArray(dag.nodes) ? dag.nodes : [];
  const edges = Array.isArray(dag.edges) ? dag.edges : [];
  if (!nodes.length) {{
    if (svg) svg.innerHTML = '<text x="430" y="190" text-anchor="middle" fill="#64748b" font-size="14">No Causal DAG payload loaded (pass causal_dag_payload or --causal-dag).</text>';
    return;
  }}
  const summary = dag.summary || {{}};
  if (badge) {{
    badge.textContent = summary.passed === false
      ? `Threats: ${{summary.n_errors || 0}} err / ${{summary.n_warnings || 0}} warn`
      : `DAG Passed (${{nodes.length}} nodes, ${{edges.length}} edges)`;
    badge.className = 'badge ' + (summary.passed === false ? 'badge-miss' : 'badge-ok');
  }}
  const W = 860, H = 380;
  const layerX = {{ 0: 120, 1: 330, 2: 540, 3: 740 }};
  const byLayer = {{}};
  nodes.forEach(n => {{
    const l = Number.isFinite(n.x_layer) ? n.x_layer : 2;
    if (!byLayer[l]) byLayer[l] = [];
    byLayer[l].push(n);
  }});
  const pos = {{}};
  Object.entries(byLayer).forEach(([l, arr]) => {{
    const step = H / (arr.length + 1);
    arr.forEach((n, i) => {{
      pos[n.id] = {{ x: layerX[l] || 430, y: Math.round(step * (i + 1)) }};
    }});
  }});
  const statusColor = s => s === 'bad_control' ? '#dc2626' : (s === 'collider_threat' ? '#d97706' : (s === 'warning' ? '#ca8a04' : '#1b365d'));
  const statusFill = s => s === 'bad_control' ? '#fee2e2' : (s === 'collider_threat' ? '#fef3c7' : (s === 'warning' ? '#fef9c3' : '#eff6ff'));
  let markup = `<defs>
    <marker id="dag-arrow" markerWidth="9" markerHeight="9" refX="8" refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="#475569"/></marker>
    <marker id="dag-arrow-threat" markerWidth="9" markerHeight="9" refX="8" refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="#dc2626"/></marker>
  </defs>`;
  edges.forEach(e => {{
    const p1 = pos[e.source], p2 = pos[e.target];
    if (!p1 || !p2) return;
    const isThreat = Boolean(e.threat);
    const stroke = isThreat ? '#dc2626' : (e.kind === 'mechanism' ? '#0f766e' : '#475569');
    const dash = e.style === 'dashed' ? '6,4' : (e.style === 'dotted' ? '2,3' : '');
    const dx = p2.x - p1.x, dy = p2.y - p1.y, len = Math.hypot(dx, dy) || 1;
    const x1 = p1.x + (dx / len) * 58, y1 = p1.y + (dy / len) * 20;
    const x2 = p2.x - (dx / len) * 58, y2 = p2.y - (dy / len) * 20;
    markup += `<line x1="${{x1.toFixed(1)}}" y1="${{y1.toFixed(1)}}" x2="${{x2.toFixed(1)}}" y2="${{y2.toFixed(1)}}" stroke="${{stroke}}" stroke-width="${{isThreat ? 2.4 : 1.7}}" ${{dash ? `stroke-dasharray="${{dash}}"` : ''}} marker-end="url(#${{isThreat ? 'dag-arrow-threat' : 'dag-arrow'}})" />`;
  }});
  nodes.forEach(n => {{
    const p = pos[n.id];
    if (!p) return;
    const col = statusColor(n.status);
    const fill = statusFill(n.status);
    const dash = n.observed === false ? 'stroke-dasharray="4,3"' : '';
    const lbl = String(n.label || n.id).slice(0, 18);
    markup += `<g transform="translate(${{p.x}},${{p.y}})">
      <rect x="-56" y="-19" width="112" height="38" rx="8" fill="${{fill}}" stroke="${{col}}" stroke-width="2" ${{dash}}/>
      <text x="0" y="-2" text-anchor="middle" font-size="11.5" font-weight="600" fill="#0f172a">${{lbl}}</text>
      <text x="0" y="12" text-anchor="middle" font-size="9.5" fill="${{col}}">${{n.role || ''}}${{n.status !== 'ok' ? ' · ' + n.status : ''}}</text>
    </g>`;
  }});
  svg.innerHTML = markup;
  const threats = Array.isArray(dag.threat_annotations) ? dag.threat_annotations : [];
  threatsEl.innerHTML = threats.length
    ? threats.map(t => `<div style="padding:0.4rem 0;border-bottom:1px solid var(--border);font-size:0.84rem;"><span class="badge ${{t.severity === 'error' ? 'badge-miss' : 'badge-warn'}}">${{t.code}}</span> <strong>${{(t.nodes || []).join(', ')}}</strong>: ${{t.message || ''}}</div>`).join('')
    : '<p class="empty-msg">No bad-control or collider threats detected.</p>';
  const bd = dag.backdoor || {{}};
  const sets = Array.isArray(bd.minimal_adjustment_sets) ? bd.minimal_adjustment_sets : [];
  const qs = Array.isArray(dag.thinking_questions) ? dag.thinking_questions : [];
  backdoorEl.innerHTML = `<div style="font-size:0.84rem;margin-bottom:0.5rem;"><strong>Controls satisfy backdoor:</strong> ${{bd.controls_satisfy_backdoor ? 'Yes' : 'No'}}<br/><strong>Minimal adjustment sets:</strong> ${{sets.length ? sets.map(s => '[' + s.join(', ') + ']').join(' or ') : 'None required'}}</div>`
    + (qs.length ? '<ul style="margin:0.4rem 0 0 1.1rem;font-size:0.82rem;">' + qs.map(q => `<li>${{q}}</li>`).join('') + '</ul>' : '');
}}

// ── Interactive R&R Workbench Renderer ────────────────────────────────────
let RR_STATE = null;
function initRRState() {{
  if (RR_STATE !== null) return RR_STATE;
  const raw = EMPIRICAL_DATA.rr_workbench || {{}};
  RR_STATE = {{
    summary: raw.summary || {{}},
    comments: Array.isArray(raw.comments) ? raw.comments.map(c => ({{ ...c }})) : [],
  }};
  return RR_STATE;
}}

function renderRRWorkbench() {{
  const state = initRRState();
  const listEl = document.getElementById('rr-comments-list');
  const vBadge = document.getElementById('rr-verdict-badge');
  const pBadge = document.getElementById('rr-progress-badge');
  const flt = document.getElementById('rr-filter-status')?.value || 'ALL';
  const total = state.comments.length;
  const resolved = state.comments.filter(c => c.status === 'addressed').length;
  const verdict = state.summary.verdict || 'UNVERIFIED';
  if (vBadge) {{
    vBadge.textContent = verdict;
    vBadge.className = 'badge ' + (verdict === 'SURVIVED' ? 'badge-ok' : (verdict === 'BROKEN' ? 'badge-miss' : 'badge-warn'));
  }}
  if (pBadge) pBadge.textContent = `${{resolved}} / ${{total}} addressed`;
  if (!total) {{
    listEl.innerHTML = '<p class="empty-msg">No R&amp;R Workbench payload loaded (pass rr_workbench_payload or --rr-workbench).</p>';
    return;
  }}
  const visible = flt === 'ALL' ? state.comments : state.comments.filter(c => c.status === flt);
  listEl.innerHTML = visible.map(c => {{
    const idx = state.comments.indexOf(c);
    const sevCls = (c.severity === 'critical' || c.severity === 'major') ? 'badge-miss' : 'badge-neutral';
    return `<div class="meta-card" style="margin-bottom:0.7rem;">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.4rem;margin-bottom:0.4rem;">
        <div><strong>${{c.id || ('R' + (idx + 1))}}</strong> <span class="badge badge-neutral">${{c.category || 'General'}}</span> <span class="badge ${{sevCls}}">${{c.severity || 'minor'}}</span></div>
        <select onchange="updateRRStatus(${{idx}}, this.value)">
          ${{['open', 'partial', 'addressed', 'needs_downgrade'].map(st => `<option value="${{st}}" ${{c.status === st ? 'selected' : ''}}>${{st}}</option>`).join('')}}
        </select>
      </div>
      <div style="font-size:0.86rem;margin-bottom:0.45rem;">${{c.comment_text || c.text || ''}}</div>
      <textarea rows="2" style="width:100%;font-size:0.83rem;padding:0.4rem;border:1px solid var(--border);border-radius:4px;" oninput="updateRRResponse(${{idx}}, this.value)" placeholder="Draft response to referee...">${{c.response_text || ''}}</textarea>
    </div>`;
  }}).join('');
}}

function updateRRStatus(idx, val) {{
  const state = initRRState();
  if (state.comments[idx]) state.comments[idx].status = val;
  renderRRWorkbench();
}}

function updateRRResponse(idx, val) {{
  const state = initRRState();
  if (state.comments[idx]) state.comments[idx].response_text = val;
}}

function exportRRResponseLetter() {{
  const state = initRRState();
  const lines = ['# Response to Referees', '', `Verdict: ${{state.summary.verdict || 'UNVERIFIED'}}`, ''];
  state.comments.forEach(c => {{
    lines.push(`## ${{c.id || 'Comment'}} [${{c.category || 'General'}} · ${{c.severity || 'minor'}} · ${{c.status || 'open'}}]`);
    lines.push(`> ${{c.comment_text || c.text || ''}}`);
    lines.push('');
    lines.push(c.response_text || '_Response pending._');
    lines.push('');
  }});
  const blob = new Blob([lines.join('\n')], {{ type: 'text/markdown;charset=utf-8' }});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'response_to_referees.md';
  a.click();
}}

// Init on load
initSpecFilters();
initPackageEditor();
renderES();
</script>
</body>
</html>"""


def build_empirical_explorer_html(
    package_path: Path | str | None = None,
    figures_dir: Path | str | None = None,
    output_html: Path | str = "output/empirical_explorer.html",
    *,
    package_data: dict[str, Any] | None = None,
    gold_tables_path: Path | str | None = None,
    gold_tables_md: str | None = None,
    trace_index_path: Path | str | None = None,
    trace_index: dict[str, Any] | None = None,
    causal_dag_path: Path | str | None = None,
    causal_dag_payload: dict[str, Any] | None = None,
    rr_workbench_path: Path | str | None = None,
    rr_workbench_payload: dict[str, Any] | None = None,
    title: str = "FinAI Empirical Lab Studio v2",
) -> Path:
    """Build and write a self-contained HTML Empirical Lab Studio v2 file."""
    pkg: dict[str, Any] = dict(package_data or {})
    if package_path is not None:
        p = Path(package_path)
        if p.exists():
            pkg = json.loads(p.read_text(encoding="utf-8"))

    md_text = gold_tables_md or ""
    if not md_text and gold_tables_path is not None:
        gp = Path(gold_tables_path)
        if gp.exists():
            md_text = gp.read_text(encoding="utf-8")

    trace_data: dict[str, Any] | None = dict(trace_index) if isinstance(trace_index, Mapping) else None
    if trace_data is None and trace_index_path is not None:
        tp = Path(trace_index_path)
        if tp.exists():
            try:
                loaded = json.loads(tp.read_text(encoding="utf-8"))
                if isinstance(loaded, Mapping):
                    trace_data = dict(loaded)
                elif isinstance(loaded, list):
                    trace_data = {"claims": loaded}
            except (OSError, json.JSONDecodeError):
                trace_data = None

    dag_data: dict[str, Any] | None = (
        dict(causal_dag_payload) if isinstance(causal_dag_payload, Mapping) else None
    )
    if dag_data is None and causal_dag_path is not None:
        dp = Path(causal_dag_path)
        if dp.exists():
            try:
                loaded_dag = json.loads(dp.read_text(encoding="utf-8"))
                if isinstance(loaded_dag, Mapping):
                    dag_data = dict(loaded_dag)
            except (OSError, json.JSONDecodeError):
                dag_data = None

    rr_data: dict[str, Any] | None = (
        dict(rr_workbench_payload) if isinstance(rr_workbench_payload, Mapping) else None
    )
    if rr_data is None and rr_workbench_path is not None:
        rp = Path(rr_workbench_path)
        if rp.exists():
            try:
                loaded_rr = json.loads(rp.read_text(encoding="utf-8"))
                if isinstance(loaded_rr, Mapping):
                    rr_data = dict(loaded_rr)
            except (OSError, json.JSONDecodeError):
                rr_data = None

    assets = collect_figure_assets(figures_dir)
    html_str = render_empirical_explorer_html(
        pkg,
        figures=assets,
        gold_tables_md=md_text,
        trace_index=trace_data,
        causal_dag_payload=dag_data,
        rr_workbench_payload=rr_data,
        title=title,
    )
    out = Path(output_html)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html_str, encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build offline HTML Empirical Lab Studio v2."
    )
    parser.add_argument("--package", type=str, default=None, help="Path to empirical_package.json")
    parser.add_argument("--figures", type=str, default=None, help="Directory with SVG/PNG/PDF figures")
    parser.add_argument("--tables", type=str, default=None, help="Path to GOLD_TABLES.md")
    parser.add_argument("--trace-index", type=str, default=None, help="Optional path to trace_index.json")
    parser.add_argument("--causal-dag", type=str, default=None, help="Optional path to causal_dag.json")
    parser.add_argument("--rr-workbench", type=str, default=None, help="Optional path to rr_workbench.json")
    parser.add_argument("--out", type=str, default="output/empirical_explorer.html", help="Output HTML path")
    parser.add_argument("--title", type=str, default="FinAI Empirical Lab Studio v2")
    args = parser.parse_args(argv)

    out_path = build_empirical_explorer_html(
        package_path=args.package,
        figures_dir=args.figures,
        output_html=args.out,
        gold_tables_path=args.tables,
        trace_index_path=args.trace_index,
        causal_dag_path=args.causal_dag,
        rr_workbench_path=args.rr_workbench,
        title=args.title,
    )
    print(f"Wrote empirical explorer: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
