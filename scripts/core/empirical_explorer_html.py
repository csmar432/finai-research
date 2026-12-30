"""Self-contained Interactive HTML Empirical Lab Studio v2.5 (Offline, Zero CDN).

Generates a single offline-ready HTML file (zero external CDN or Streamlit
dependencies) with editorial-academic Research IDE aesthetics (Light/Dark theme
toggle, sticky command bar, KPI bento ribbon, pill-tab navigation, theme-aware
interactive SVGs with hover tooltips, and print-friendly stylesheet) from
``empirical_package.json``, ``GOLD_TABLES.md``, ``output/figures/*.{svg,png,pdf}``,
and optional ``trace_index.json``:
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


_SVG_TAG_CANONICAL: dict[str, str] = {
    "clippath": "clipPath",
    "lineargradient": "linearGradient",
    "radialgradient": "radialGradient",
    "textpath": "textPath",
    "feblend": "feBlend",
    "fecolormatrix": "feColorMatrix",
    "feflood": "feFlood",
    "fegaussianblur": "feGaussianBlur",
    "femerge": "feMerge",
    "femergenode": "feMergeNode",
    "feoffset": "feOffset",
}
_SVG_ATTR_CANONICAL: dict[str, str] = {
    "viewbox": "viewBox",
    "preserveaspectratio": "preserveAspectRatio",
    "gradientunits": "gradientUnits",
    "gradienttransform": "gradientTransform",
    "clippathunits": "clipPathUnits",
    "patternunits": "patternUnits",
    "markerwidth": "markerWidth",
    "markerheight": "markerHeight",
    "markerunits": "markerUnits",
    "refx": "refX",
    "refy": "refY",
}
_BLOCKED_SVG_TAGS: frozenset[str] = frozenset(
    {"script", "foreignobject", "iframe", "object", "embed", "applet"}
)


def _sanitize_and_namespace_svg(raw_svg: str, fig_idx: int) -> str:
    """Sanitize SVG via stdlib HTMLParser (no regex tag filters) and namespace internal IDs."""
    from html.parser import HTMLParser

    prefix = f"fig{fig_idx}_"

    class _Collector(HTMLParser):
        def __init__(self) -> None:
            super().__init__(convert_charrefs=False)
            self.ids: set[str] = set()
            self.blocked_depth = 0

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            if tag.lower() in _BLOCKED_SVG_TAGS:
                self.blocked_depth += 1
                return
            if self.blocked_depth > 0:
                return
            for k, v in attrs:
                if k.lower() == "id" and v:
                    self.ids.add(v)

        def handle_endtag(self, tag: str) -> None:
            if tag.lower() in _BLOCKED_SVG_TAGS and self.blocked_depth > 0:
                self.blocked_depth -= 1

    collector = _Collector()
    collector.feed(raw_svg)
    collector.close()
    id_map = {old_id: f"{prefix}{old_id}" for old_id in collector.ids}

    def _rewrite_attr_val(attr_name: str, val: str) -> str:
        low_name = attr_name.lower()
        if low_name == "id" and val in id_map:
            return id_map[val]
        if low_name in {"href", "xlink:href", "src"}:
            stripped = val.strip().lower()
            if stripped.startswith(("javascript:", "vbscript:", "data:text/html")):
                return "#"
            if val.startswith("#") and val[1:] in id_map:
                return f"#{id_map[val[1:]]}"
        out = val
        for old_id, new_id in id_map.items():
            if f"url(#{old_id})" in out:
                out = out.replace(f"url(#{old_id})", f"url(#{new_id})")
        return out

    class _Sanitizer(HTMLParser):
        def __init__(self) -> None:
            super().__init__(convert_charrefs=False)
            self.parts: list[str] = []
            self.blocked_depth = 0

        def _render_attrs(self, attrs: list[tuple[str, str | None]]) -> str:
            rendered: list[str] = []
            for k, v in attrs:
                kl = k.lower()
                if kl.startswith("on"):
                    continue
                canon_k = _SVG_ATTR_CANONICAL.get(kl, k)
                if v is None:
                    rendered.append(f" {canon_k}")
                else:
                    safe_v = html.escape(_rewrite_attr_val(canon_k, v), quote=True)
                    rendered.append(f' {canon_k}="{safe_v}"')
            return "".join(rendered)

        def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            tl = tag.lower()
            if tl in _BLOCKED_SVG_TAGS:
                self.blocked_depth += 1
                return
            if self.blocked_depth > 0:
                return
            canon_t = _SVG_TAG_CANONICAL.get(tl, tag)
            self.parts.append(f"<{canon_t}{self._render_attrs(attrs)}>")

        def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
            tl = tag.lower()
            if tl in _BLOCKED_SVG_TAGS or self.blocked_depth > 0:
                return
            canon_t = _SVG_TAG_CANONICAL.get(tl, tag)
            self.parts.append(f"<{canon_t}{self._render_attrs(attrs)}/>")

        def handle_endtag(self, tag: str) -> None:
            tl = tag.lower()
            if tl in _BLOCKED_SVG_TAGS:
                if self.blocked_depth > 0:
                    self.blocked_depth -= 1
                return
            if self.blocked_depth > 0:
                return
            canon_t = _SVG_TAG_CANONICAL.get(tl, tag)
            self.parts.append(f"</{canon_t}>")

        def handle_data(self, data: str) -> None:
            if self.blocked_depth == 0:
                out = data
                for old_id, new_id in id_map.items():
                    if f"url(#{old_id})" in out:
                        out = out.replace(f"url(#{old_id})", f"url(#{new_id})")
                self.parts.append(out)

        def handle_entityref(self, name: str) -> None:
            if self.blocked_depth == 0:
                self.parts.append(f"&{name};")

        def handle_charref(self, name: str) -> None:
            if self.blocked_depth == 0:
                self.parts.append(f"&#{name};")

    sanitizer = _Sanitizer()
    sanitizer.feed(raw_svg)
    sanitizer.close()
    return "".join(sanitizer.parts).strip()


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
            safe_svg = _sanitize_and_namespace_svg(asset.svg_markup, idx)
            preview = f'<div class="fig-preview svg-wrap">{safe_svg}</div>'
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
    if isinstance(main_p, (int, float)):
        pf = float(main_p)
        sig_stars = "***" if pf < 0.01 else "**" if pf < 0.05 else "*" if pf < 0.10 else "n.s."
        sig_badge_cls = "badge-ok" if pf < 0.05 else ("badge-warn" if pf < 0.10 else "badge-miss")
    else:
        sig_stars = "—"
        sig_badge_cls = "badge-neutral"

    # Economic magnitude KPI
    econ = pkg.get("economic_significance") if isinstance(pkg.get("economic_significance"), Mapping) else {}
    if isinstance(econ.get("pct_of_pre_mean"), (int, float)):
        econ_val_str = f"{float(econ['pct_of_pre_mean']):.1f}%"
        econ_sub_str = "of pre-treatment mean"
    elif isinstance(econ.get("sd_impact"), (int, float)):
        econ_val_str = f"{float(econ['sd_impact']):.2f}σ"
        econ_sub_str = "1σ X → σ Y impact"
    elif isinstance(econ.get("pct_of_sample_mean"), (int, float)):
        econ_val_str = f"{float(econ['pct_of_sample_mean']):.1f}%"
        econ_sub_str = "of sample mean"
    else:
        econ_val_str = "—"
        econ_sub_str = "Add economic_significance"

    # Write-Gate pass rate & traffic-light status (grounded via write_gate(pkg))
    n_present = sum(1 for k in _GOLD_SLOT_KEYS if slots.get(k))
    gold_total = len(_GOLD_SLOT_KEYS)
    pass_pct = round(100 * n_present / gold_total) if gold_total else 0
    if pkg:
        from scripts.core.empirical_package import write_gate

        wg_findings = write_gate(pkg)
        wg_errors = [f for f in wg_findings if f.severity == "error"]
        if not wg_errors:
            wg_state, wg_label = "ok", f"Write-Gate PASS · {n_present}/{gold_total}"
        elif n_present > 0:
            wg_state, wg_label = "warn", f"Write-Gate PARTIAL ({len(wg_errors)} err) · {n_present}/{gold_total}"
        else:
            wg_state, wg_label = "miss", f"Write-Gate BLOCKED ({len(wg_errors)} err) · 0/{gold_total}"
    else:
        wg_state, wg_label = "miss", f"Write-Gate BLOCKED · 0/{gold_total}"

    # Publication figures compliance
    n_fig_compliant = sum(1 for a in figs if a.aer_errors == 0 and a.chinese_errors == 0)
    fig_val_str = f"{n_fig_compliant} / {len(figs)}" if figs else "0"
    fig_sub_str = "AER & 经济研究 compliant" if figs else "No figures discovered"

    # Robustness verdict KPI
    specs_list: list[Any] = []
    if isinstance(spec_curve, Mapping) and isinstance(spec_curve.get("specs"), list):
        specs_list = spec_curve["specs"]
    elif isinstance(spec_curve, list):
        specs_list = spec_curve
    n_specs = len(specs_list)
    if n_specs > 0:
        if isinstance(spec_curve, Mapping) and isinstance(spec_curve.get("sign_stability_pct"), (int, float)):
            stab_pct = float(spec_curve["sign_stability_pct"])
        elif isinstance(main_coef, (int, float)):
            same = sum(
                1
                for s in specs_list
                if isinstance(s, Mapping)
                and isinstance(s.get("coef"), (int, float))
                and float(s["coef"]) * float(main_coef) >= 0
            )
            stab_pct = 100.0 * same / n_specs
        else:
            stab_pct = 100.0
        rob_val_str = f"{stab_pct:.0f}% Stable"
        rob_sub_str = f"{n_specs} multiverse specs"
    elif isinstance(honest_did.get("breakdown_m"), (int, float)):
        rob_val_str = f"M* = {float(honest_did['breakdown_m']):.2f}"
        rob_sub_str = "HonestDiD breakdown"
    else:
        rob_val_str = "Pending"
        rob_sub_str = f"{n_specs} multiverse specs"

    return f"""<!DOCTYPE html>
<html lang="en" data-theme="light">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{html.escape(title)}</title>
<script>
(function() {{
  try {{
    var saved = localStorage.getItem('finai-studio-theme');
    var pref = (window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches) ? 'dark' : 'light';
    document.documentElement.setAttribute('data-theme', saved === 'dark' || saved === 'light' ? saved : pref);
  }} catch (_) {{}}
}})();
</script>
<style>
  :root,
  [data-theme="light"] {{
    --bg: #f8f7f4;
    --bg-elevated: #ffffff;
    --card: #ffffff;
    --bg-subtle: #f1efe9;
    --bg-hover: #ebe8e0;
    --ink: #181a1f;
    --ink-secondary: #3b414d;
    --muted: #5a6270;
    --border: #e2dfd7;
    --border-strong: #cfc9bc;
    --navy: #162f54;
    --navy-soft: rgba(22, 47, 84, 0.08);
    --burgundy: #8c1d40;
    --teal: #0f766e;
    --amber: #b45309;
    --violet: #6d28d9;
    --ok-bg: #e4f3ea;
    --ok-ink: #116634;
    --ok-border: #b8dfc6;
    --warn-bg: #fef4db;
    --warn-ink: #8f4f00;
    --warn-border: #f3d794;
    --miss-bg: #fce6e5;
    --miss-ink: #a91e1c;
    --miss-border: #f4b8b5;
    --neutral-bg: #eceae3;
    --neutral-ink: #3c424d;
    --cmd-bg: rgba(248, 247, 244, 0.92);
    --btn-ink: #ffffff;
    --shadow-sm: 0 1px 2px rgba(20, 24, 31, 0.04);
    --shadow-md: 0 6px 18px rgba(20, 24, 31, 0.07), 0 1px 3px rgba(20, 24, 31, 0.04);
    --shadow-lg: 0 14px 34px rgba(20, 24, 31, 0.14);
    --svg-bg: #ffffff;
    --svg-grid: #e8e5dd;
    --svg-axis: #2c3340;
    --svg-zero: #9f1239;
    --svg-onset: #64748b;
    --svg-post-shade: rgba(22, 47, 84, 0.035);
    --svg-text: #2c3340;
    --svg-text-muted: #5a6270;
    --svg-band: rgba(22, 47, 84, 0.15);
    --svg-dot-inactive: #d6d3cb;
    --svg-stripe: rgba(22, 47, 84, 0.025);
    --svg-node-bg: #eff4fb;
    --svg-node-text: #0f172a;
    --svg-tooltip-bg: rgba(17, 24, 39, 0.96);
    --svg-tooltip-ink: #f8fafc;
    --svg-tooltip-border: rgba(255, 255, 255, 0.14);
    --font-serif: "Iowan Old Style", "Palatino Linotype", Palatino, Georgia, "Songti SC", "STSong", "Noto Serif CJK SC", serif;
    --font-sans: -apple-system, BlinkMacSystemFont, "SF Pro Text", "Segoe UI", "PingFang SC", "Noto Sans CJK SC", sans-serif;
    --font-mono: ui-monospace, "SF Mono", SFMono-Regular, Menlo, Monaco, Consolas, monospace;
  }}

  [data-theme="dark"] {{
    --bg: #0d1117;
    --bg-elevated: #151b23;
    --card: #151b23;
    --bg-subtle: #1c2430;
    --bg-hover: #232d3b;
    --ink: #edf2f7;
    --ink-secondary: #cbd5e1;
    --muted: #94a3b8;
    --border: #263140;
    --border-strong: #37465b;
    --navy: #7db4ff;
    --navy-soft: rgba(125, 180, 255, 0.13);
    --burgundy: #f47292;
    --teal: #2dd4bf;
    --amber: #fbbf24;
    --violet: #a78bfa;
    --ok-bg: rgba(34, 197, 94, 0.14);
    --ok-ink: #4ade80;
    --ok-border: rgba(74, 222, 128, 0.3);
    --warn-bg: rgba(245, 158, 11, 0.15);
    --warn-ink: #fbbf24;
    --warn-border: rgba(251, 191, 36, 0.3);
    --miss-bg: rgba(248, 113, 113, 0.15);
    --miss-ink: #f87171;
    --miss-border: rgba(248, 113, 113, 0.3);
    --neutral-bg: #222b38;
    --neutral-ink: #cbd5e1;
    --cmd-bg: rgba(13, 17, 23, 0.90);
    --btn-ink: #0d1117;
    --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.35);
    --shadow-md: 0 6px 18px rgba(0, 0, 0, 0.42);
    --shadow-lg: 0 14px 36px rgba(0, 0, 0, 0.62);
    --svg-bg: #151b23;
    --svg-grid: #243041;
    --svg-axis: #94a3b8;
    --svg-zero: #fb7185;
    --svg-onset: #64748b;
    --svg-post-shade: rgba(125, 180, 255, 0.06);
    --svg-text: #e2e8f0;
    --svg-text-muted: #94a3b8;
    --svg-band: rgba(125, 180, 255, 0.18);
    --svg-dot-inactive: #2d3a4b;
    --svg-stripe: rgba(255, 255, 255, 0.025);
    --svg-node-bg: #1c293c;
    --svg-node-text: #f1f5f9;
    --svg-tooltip-bg: rgba(9, 13, 19, 0.97);
    --svg-tooltip-ink: #f8fafc;
    --svg-tooltip-border: #37465b;
  }}

  * {{ box-sizing: border-box; }}
  html {{ scroll-behavior: smooth; }}
  body {{
    margin: 0;
    font-family: var(--font-sans);
    background: var(--bg);
    color: var(--ink);
    line-height: 1.55;
    -webkit-font-smoothing: antialiased;
    transition: background-color 0.2s ease, color 0.2s ease;
  }}
  h1, h2, h3, h4 {{ font-family: var(--font-serif); letter-spacing: -0.01em; }}
  code {{
    font-family: var(--font-mono);
    font-size: 0.85em;
    background: var(--bg-subtle);
    padding: 0.1rem 0.35rem;
    border-radius: 4px;
    border: 1px solid var(--border);
  }}

  /* Sticky Top Command Bar */
  header.cmd-bar {{
    position: sticky;
    top: 0;
    z-index: 60;
    background: var(--cmd-bg);
    backdrop-filter: blur(12px);
    -webkit-backdrop-filter: blur(12px);
    border-bottom: 1px solid var(--border);
    box-shadow: var(--shadow-sm);
  }}
  .cmd-inner {{
    max-width: 1340px;
    margin: 0 auto;
    padding: 0.85rem 1.75rem;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 1rem;
    flex-wrap: wrap;
  }}
  .cmd-brand {{ display: flex; flex-direction: column; gap: 0.18rem; min-width: 0; }}
  .cmd-title-row {{ display: flex; align-items: center; gap: 0.6rem; flex-wrap: wrap; }}
  .project-badge {{
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    font-family: var(--font-mono);
    font-size: 0.7rem;
    font-weight: 700;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    padding: 0.18rem 0.55rem;
    border-radius: 999px;
    background: var(--navy-soft);
    color: var(--navy);
    border: 1px solid var(--border-strong);
  }}
  header.cmd-bar h1 {{
    margin: 0;
    font-size: 1.24rem;
    font-weight: 700;
    color: var(--ink);
  }}
  header.cmd-bar .sub {{
    font-size: 0.82rem;
    color: var(--muted);
    overflow: hidden;
    text-overflow: ellipsis;
  }}
  .cmd-actions {{
    display: flex;
    align-items: center;
    gap: 0.55rem;
    flex-wrap: wrap;
  }}
  .wg-pill {{
    display: inline-flex;
    align-items: center;
    gap: 0.42rem;
    padding: 0.32rem 0.72rem;
    border-radius: 999px;
    font-size: 0.76rem;
    font-weight: 600;
    border: 1px solid transparent;
    white-space: nowrap;
  }}
  .wg-pill .dot {{ width: 8px; height: 8px; border-radius: 50%; display: inline-block; }}
  .wg-pill.wg-ok {{ background: var(--ok-bg); color: var(--ok-ink); border-color: var(--ok-border); }}
  .wg-pill.wg-ok .dot {{ background: var(--ok-ink); }}
  .wg-pill.wg-warn {{ background: var(--warn-bg); color: var(--warn-ink); border-color: var(--warn-border); }}
  .wg-pill.wg-warn .dot {{ background: var(--warn-ink); }}
  .wg-pill.wg-miss {{ background: var(--miss-bg); color: var(--miss-ink); border-color: var(--miss-border); }}
  .wg-pill.wg-miss .dot {{ background: var(--miss-ink); }}

  .icon-btn {{
    display: inline-flex;
    align-items: center;
    gap: 0.38rem;
    background: var(--bg-elevated);
    color: var(--ink);
    border: 1px solid var(--border-strong);
    border-radius: 8px;
    padding: 0.36rem 0.72rem;
    font-size: 0.8rem;
    font-weight: 500;
    cursor: pointer;
    box-shadow: var(--shadow-sm);
    transition: background-color 0.15s ease, border-color 0.15s ease, transform 0.12s ease;
  }}
  .icon-btn:hover {{ background: var(--bg-hover); border-color: var(--navy); }}

  details.export-menu {{ position: relative; }}
  details.export-menu > summary {{ list-style: none; }}
  details.export-menu > summary::-webkit-details-marker {{ display: none; }}
  .export-dropdown {{
    position: absolute;
    right: 0;
    top: calc(100% + 6px);
    min-width: 245px;
    background: var(--bg-elevated);
    border: 1px solid var(--border-strong);
    border-radius: 10px;
    padding: 0.38rem;
    box-shadow: var(--shadow-lg);
    z-index: 80;
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
  }}
  .export-dropdown button {{
    background: transparent;
    color: var(--ink);
    border: none;
    border-radius: 7px;
    padding: 0.48rem 0.68rem;
    text-align: left;
    font-size: 0.82rem;
    cursor: pointer;
    transition: background-color 0.12s ease;
  }}
  .export-dropdown button:hover {{ background: var(--navy-soft); color: var(--navy); }}

  /* Main Container */
  .container {{ max-width: 1340px; margin: 0 auto; padding: 1.4rem 1.75rem 3.5rem; }}

  /* KPI Bento Ribbon */
  .kpi-row {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(205px, 1fr));
    gap: 0.95rem;
    margin-bottom: 1.45rem;
  }}
  .kpi {{
    background: var(--bg-elevated);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 0.95rem 1.15rem;
    box-shadow: var(--shadow-sm);
    transition: transform 0.15s ease, box-shadow 0.15s ease, border-color 0.15s ease;
    position: relative;
    overflow: hidden;
  }}
  .kpi:hover {{ transform: translateY(-1px); box-shadow: var(--shadow-md); border-color: var(--border-strong); }}
  .kpi .k-label {{
    font-size: 0.72rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--muted);
    display: flex;
    justify-content: space-between;
    align-items: center;
  }}
  .kpi .k-val {{
    font-family: var(--font-mono);
    font-variant-numeric: tabular-nums;
    font-size: 1.42rem;
    font-weight: 700;
    color: var(--navy);
    margin-top: 0.28rem;
    line-height: 1.2;
  }}
  .kpi .k-sub {{
    font-size: 0.77rem;
    color: var(--muted);
    margin-top: 0.3rem;
    font-variant-numeric: tabular-nums;
  }}
  .kpi-bar {{
    height: 4px;
    background: var(--bg-subtle);
    border-radius: 999px;
    margin-top: 0.45rem;
    overflow: hidden;
  }}
  .kpi-bar > span {{
    display: block;
    height: 100%;
    background: var(--navy);
    border-radius: 999px;
  }}

  /* Refined Pill-Tab Bar */
  .tabs {{
    display: flex;
    gap: 0.32rem;
    background: var(--bg-subtle);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 0.32rem;
    margin-bottom: 1.35rem;
    overflow-x: auto;
    scrollbar-width: thin;
  }}
  .tab-btn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 9px;
    padding: 0.48rem 0.88rem;
    cursor: pointer;
    font-family: var(--font-sans);
    font-size: 0.83rem;
    font-weight: 500;
    color: var(--muted);
    white-space: nowrap;
    transition: background-color 0.16s ease, color 0.16s ease, box-shadow 0.16s ease, border-color 0.16s ease;
  }}
  .tab-btn:hover {{ color: var(--ink); background: var(--bg-hover); }}
  .tab-btn.active {{
    background: var(--bg-elevated);
    color: var(--navy);
    border-color: var(--border);
    font-weight: 600;
    box-shadow: var(--shadow-sm);
  }}

  @keyframes panelFadeIn {{
    from {{ opacity: 0; transform: translateY(4px); }}
    to {{ opacity: 1; transform: translateY(0); }}
  }}
  .panel {{ display: none; }}
  .panel.active {{ display: block; animation: panelFadeIn 0.2s ease-out; }}

  /* Section Headings & Cards */
  .panel h3 {{
    font-size: 1.04rem;
    color: var(--ink);
    margin: 1.25rem 0 0.7rem;
    padding-bottom: 0.3rem;
    border-bottom: 1px solid var(--border);
  }}
  .slot-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 0.85rem; margin-bottom: 1.35rem; }}
  .slot-card, .meta-card, .gold-tbl-card {{
    background: var(--bg-elevated);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 1rem 1.15rem;
    box-shadow: var(--shadow-sm);
  }}
  .slot-card {{ transition: border-color 0.15s ease, box-shadow 0.15s ease; }}
  .slot-card:hover {{ border-color: var(--border-strong); box-shadow: var(--shadow-md); }}
  .meta-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(350px, 1fr)); gap: 1rem; margin-bottom: 1.25rem; }}
  .meta-card h4 {{ margin: 0 0 0.7rem 0; font-size: 0.98rem; color: var(--navy); }}
  .slot-head {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.4rem; gap: 0.4rem; }}
  .slot-key {{ font-family: var(--font-mono); font-size: 0.83rem; font-weight: 600; color: var(--ink); }}
  .slot-detail {{ font-size: 0.84rem; color: var(--muted); }}

  /* Badges */
  .badge {{
    display: inline-block;
    padding: 0.14rem 0.54rem;
    border-radius: 999px;
    font-size: 0.71rem;
    font-weight: 600;
    margin-left: 0.25rem;
    border: 1px solid transparent;
    vertical-align: middle;
  }}
  .badge-ok {{ background: var(--ok-bg); color: var(--ok-ink); border-color: var(--ok-border); }}
  .badge-warn {{ background: var(--warn-bg); color: var(--warn-ink); border-color: var(--warn-border); }}
  .badge-miss {{ background: var(--miss-bg); color: var(--miss-ink); border-color: var(--miss-border); }}
  .badge-neutral {{ background: var(--neutral-bg); color: var(--neutral-ink); border-color: var(--border); }}

  /* Figures */
  .fig-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(460px, 1fr)); gap: 1.2rem; }}
  .fig-card {{
    background: var(--bg-elevated);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 1.1rem;
    box-shadow: var(--shadow-sm);
  }}
  .fig-head {{ display: flex; justify-content: space-between; align-items: center; gap: 0.5rem; margin-bottom: 0.8rem; flex-wrap: wrap; }}
  .fig-preview {{ background: #ffffff; border: 1px solid var(--border); border-radius: 8px; padding: 0.5rem; }}
  .fig-preview img, .fig-preview svg {{ max-width: 100%; height: auto; display: block; margin: 0 auto; }}
  .fig-pdf-placeholder {{ padding: 2rem; text-align: center; background: var(--bg-subtle); color: var(--muted); border-radius: 6px; }}
  .fig-actions {{ margin-top: 0.8rem; display: flex; justify-content: flex-end; gap: 0.5rem; }}

  /* Buttons & Controls */
  .btn-sm {{
    background: var(--navy);
    color: var(--btn-ink);
    border: 1px solid transparent;
    border-radius: 7px;
    padding: 0.4rem 0.82rem;
    font-size: 0.8rem;
    font-weight: 600;
    cursor: pointer;
    transition: opacity 0.15s ease, transform 0.1s ease;
  }}
  .btn-sm:hover {{ opacity: 0.9; }}
  .btn-sm:active {{ transform: scale(0.98); }}
  .btn-secondary {{ background: var(--bg-subtle); color: var(--ink); border-color: var(--border-strong); }}
  .btn-accent {{ background: var(--burgundy); color: #ffffff; }}

  .controls-bar {{
    display: flex;
    gap: 0.85rem;
    align-items: center;
    flex-wrap: wrap;
    margin-bottom: 0.95rem;
    background: var(--bg-elevated);
    padding: 0.78rem 1.05rem;
    border: 1px solid var(--border);
    border-radius: 11px;
    font-size: 0.84rem;
    box-shadow: var(--shadow-sm);
  }}
  .controls-bar label {{ display: inline-flex; align-items: center; gap: 0.32rem; color: var(--ink-secondary); cursor: pointer; }}
  .controls-bar select, .controls-bar input[type="text"] {{
    background: var(--bg-subtle);
    color: var(--ink);
    border: 1px solid var(--border-strong);
    border-radius: 6px;
    padding: 0.32rem 0.55rem;
    font-size: 0.82rem;
  }}

  /* Interactive SVG Box & Floating Tooltip Card */
  .es-box {{
    background: var(--svg-bg);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 1.05rem;
    position: relative;
    box-shadow: var(--shadow-sm);
  }}
  .tooltip {{
    position: absolute;
    pointer-events: none;
    background: var(--svg-tooltip-bg);
    color: var(--svg-tooltip-ink);
    border: 1px solid var(--svg-tooltip-border);
    padding: 0.58rem 0.82rem;
    border-radius: 9px;
    font-family: var(--font-mono);
    font-variant-numeric: tabular-nums;
    font-size: 0.76rem;
    line-height: 1.5;
    display: none;
    z-index: 30;
    box-shadow: var(--shadow-lg);
    min-width: 195px;
    backdrop-filter: blur(8px);
  }}
  .tooltip .tt-head {{
    font-family: var(--font-sans);
    font-weight: 700;
    font-size: 0.8rem;
    margin-bottom: 0.25rem;
    padding-bottom: 0.22rem;
    border-bottom: 1px solid rgba(255, 255, 255, 0.14);
  }}
  .tooltip .tt-row {{ display: flex; justify-content: space-between; gap: 0.9rem; }}
  .tooltip .tt-k {{ opacity: 0.72; }}

  /* Tables */
  .mini-tbl, .sortable-tbl {{ width: 100%; border-collapse: collapse; font-size: 0.84rem; }}
  .mini-tbl th, .mini-tbl td, .sortable-tbl th, .sortable-tbl td {{
    padding: 0.48rem 0.68rem;
    border-bottom: 1px solid var(--border);
    text-align: left;
  }}
  .sortable-tbl th {{
    background: var(--bg-subtle);
    color: var(--ink);
    cursor: pointer;
    user-select: none;
    white-space: nowrap;
    font-weight: 600;
  }}
  .sortable-tbl tr:hover td {{ background: var(--bg-hover); }}
  .sortable-tbl td {{ font-variant-numeric: tabular-nums; }}
  .sort-ind {{ font-size: 0.72rem; color: var(--muted); }}
  .num {{ text-align: right; font-family: var(--font-mono); font-variant-numeric: tabular-nums; }}
  .gold-tbl-card {{ margin-bottom: 1rem; }}
  .gold-tbl-head {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.65rem; gap: 0.5rem; flex-wrap: wrap; }}
  .tbl-scroll {{ overflow-x: auto; }}
  pre.tables-pre {{
    background: var(--bg-elevated);
    color: var(--ink);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 1rem;
    overflow-x: auto;
    font-family: var(--font-mono);
    font-size: 0.81rem;
    white-space: pre-wrap;
  }}

  /* Sensitivity & Forms */
  .sens-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(430px, 1fr)); gap: 1rem; }}
  .slider-row {{ display: flex; align-items: center; gap: 0.75rem; margin: 0.65rem 0; flex-wrap: wrap; font-size: 0.85rem; }}
  .slider-row input[type="range"] {{ flex: 1; min-width: 170px; accent-color: var(--navy); cursor: pointer; }}
  .slider-row select {{
    background: var(--bg-subtle);
    color: var(--ink);
    border: 1px solid var(--border-strong);
    border-radius: 6px;
    padding: 0.25rem 0.45rem;
  }}
  .prose-box {{
    background: var(--bg-subtle);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 0.75rem 0.9rem;
    font-size: 0.84rem;
    margin-top: 0.65rem;
    line-height: 1.6;
  }}
  .editor-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(360px, 1fr)); gap: 1rem; }}
  .field-row {{ margin-bottom: 0.7rem; }}
  .field-row label {{ display: block; font-size: 0.78rem; font-weight: 600; color: var(--muted); margin-bottom: 0.25rem; }}
  .field-row input, .field-row textarea, .field-row select {{
    width: 100%;
    padding: 0.46rem 0.62rem;
    background: var(--bg-subtle);
    color: var(--ink);
    border: 1px solid var(--border-strong);
    border-radius: 7px;
    font-family: inherit;
    font-size: 0.84rem;
  }}
  .vj-row {{
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 0.65rem;
    margin-bottom: 0.65rem;
    background: var(--bg-subtle);
  }}
  .vj-row input {{
    background: var(--bg-elevated);
    color: var(--ink);
    border: 1px solid var(--border-strong);
    border-radius: 5px;
    padding: 0.34rem 0.5rem;
    font-size: 0.82rem;
  }}
  .trace-split {{ display: grid; grid-template-columns: 1.15fr 1fr; gap: 1rem; }}
  @media (max-width: 860px) {{
    .trace-split {{ grid-template-columns: 1fr; }}
    .fig-grid, .sens-grid {{ grid-template-columns: 1fr; }}
  }}
  .trace-item {{
    border: 1px solid var(--border);
    border-radius: 9px;
    padding: 0.72rem 0.88rem;
    margin-bottom: 0.58rem;
    cursor: pointer;
    background: var(--bg-elevated);
    transition: border-color 0.15s ease, box-shadow 0.15s ease;
  }}
  .trace-item:hover {{ border-color: var(--border-strong); }}
  .trace-item.active {{ border-color: var(--navy); box-shadow: 0 0 0 2px var(--navy-soft); }}
  .empty-msg {{ color: var(--muted); font-style: italic; font-size: 0.88rem; }}

  /* Print-friendly Academic Stylesheet */
  @media print {{
    :root, [data-theme="dark"], [data-theme="light"] {{
      --bg: #ffffff !important;
      --bg-elevated: #ffffff !important;
      --card: #ffffff !important;
      --bg-subtle: #f5f5f5 !important;
      --ink: #111111 !important;
      --muted: #444444 !important;
      --border: #cccccc !important;
      --navy: #111111 !important;
      --svg-bg: #ffffff !important;
      --svg-text: #111111 !important;
      --svg-axis: #111111 !important;
      --svg-grid: #e2e2e2 !important;
    }}
    header.cmd-bar {{ position: static; box-shadow: none; border-bottom: 2px solid #111; }}
    .cmd-actions, .tabs, .controls-bar, .btn-sm, .fig-actions, .export-menu, #theme-toggle {{ display: none !important; }}
    .container {{ max-width: 100%; padding: 0.5rem 0; }}
    .kpi, .slot-card, .meta-card, .gold-tbl-card, .fig-card, .es-box {{
      box-shadow: none !important;
      break-inside: avoid;
      page-break-inside: avoid;
    }}
  }}
</style>
</head>
<body>
<header class="cmd-bar">
  <div class="cmd-inner">
    <div class="cmd-brand">
      <div class="cmd-title-row">
        <span class="project-badge">FinAI Studio v2.5</span>
        <h1>{html.escape(title)}</h1>
      </div>
      <div class="sub">Topic: {html.escape(topic)} · Mode: {html.escape(mode)} · Unit: {html.escape(unit)}</div>
    </div>
    <div class="cmd-actions">
      <span id="write-gate-pill" class="wg-pill wg-{wg_state}"><span class="dot"></span>{html.escape(wg_label)}</span>
      <button id="theme-toggle" class="icon-btn" type="button" onclick="toggleTheme()" aria-label="Toggle Light/Dark Theme" title="Switch Light / Dark Theme">
        <span id="theme-icon">&#9790;</span> <span id="theme-label">Dark</span>
      </button>
      <details class="export-menu">
        <summary class="icon-btn">Export &#9662;</summary>
        <div class="export-dropdown">
          <button type="button" onclick="downloadPatchedPackage(); this.closest('details').open=false;">Download empirical_package.json</button>
          <button type="button" onclick="downloadSvg('es-svg', 'event_study.svg'); this.closest('details').open=false;">Download Event Study SVG</button>
          <button type="button" onclick="downloadSvg('spec-svg', 'spec_curve.svg'); this.closest('details').open=false;">Download Spec Curve SVG</button>
          <button type="button" onclick="downloadSvg('dag-svg', 'causal_dag.svg'); this.closest('details').open=false;">Download Causal DAG SVG</button>
          <button type="button" onclick="window.print(); this.closest('details').open=false;">Print / Save PDF</button>
        </div>
      </details>
    </div>
  </div>
</header>
<div class="container">
  <div class="kpi-row">
    <div class="kpi">
      <div class="k-label"><span>Main Effect</span><span class="badge {sig_badge_cls}">{sig_stars}</span></div>
      <div class="k-val">{coef_str}</div>
      <div class="k-sub">p = {pval_str}</div>
    </div>
    <div class="kpi">
      <div class="k-label"><span>Economic Magnitude</span></div>
      <div class="k-val">{html.escape(econ_val_str)}</div>
      <div class="k-sub">{html.escape(econ_sub_str)}</div>
    </div>
    <div class="kpi">
      <div class="k-label"><span>Write-Gate Pass Rate</span><span>{pass_pct}%</span></div>
      <div class="k-val">{n_present} / {gold_total}</div>
      <div class="kpi-bar"><span style="width:{pass_pct}%;"></span></div>
    </div>
    <div class="kpi">
      <div class="k-label"><span>Figures Compliant</span></div>
      <div class="k-val">{fig_val_str}</div>
      <div class="k-sub">{html.escape(fig_sub_str)}</div>
    </div>
    <div class="kpi">
      <div class="k-label"><span>Robustness Verdict</span></div>
      <div class="k-val">{html.escape(rob_val_str)}</div>
      <div class="k-sub">{html.escape(rob_sub_str)}</div>
    </div>
  </div>

  <div class="tabs" role="tablist">
    <button class="tab-btn active" role="tab" onclick="switchTab('overview', this)">Write-Gate &amp; Slots</button>
    <button class="tab-btn" role="tab" onclick="switchTab('event-study', this)">Multi-Estimator Event Study</button>
    <button class="tab-btn" role="tab" onclick="switchTab('sensitivity', this)">HonestDiD &amp; Oster</button>
    <button class="tab-btn" role="tab" onclick="switchTab('spec-curve', this)">Spec Curve</button>
    <button class="tab-btn" role="tab" onclick="switchTab('gallery', this)">Publication Figures ({len(figs)})</button>
    <button class="tab-btn" role="tab" onclick="switchTab('tables', this)">Gold Tables</button>
    <button class="tab-btn" role="tab" onclick="switchTab('editor', this)">Package Editor</button>
    <button class="tab-btn" role="tab" onclick="switchTab('trace', this)">Paper Traceability</button>
    <button class="tab-btn" role="tab" onclick="switchTab('causal-dag', this)">Causal DAG</button>
    <button class="tab-btn" role="tab" onclick="switchTab('rr-workbench', this)">R&amp;R Workbench</button>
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
      <div id="dag-tooltip" class="tooltip"></div>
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

function escHtml(s) {{
  return String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}}

function getChartTheme() {{
  const cs = getComputedStyle(document.documentElement);
  const g = (k, fb) => (cs.getPropertyValue(k) || '').trim() || fb;
  const isDark = document.documentElement.getAttribute('data-theme') === 'dark';
  return {{
    isDark,
    bg: g('--svg-bg', isDark ? '#151b23' : '#ffffff'),
    grid: g('--svg-grid', isDark ? '#243041' : '#e8e5dd'),
    axis: g('--svg-axis', isDark ? '#94a3b8' : '#2c3340'),
    zero: g('--svg-zero', isDark ? '#fb7185' : '#9f1239'),
    onset: g('--svg-onset', '#64748b'),
    postShade: g('--svg-post-shade', isDark ? 'rgba(125,180,255,0.06)' : 'rgba(22,47,84,0.035)'),
    text: g('--svg-text', isDark ? '#e2e8f0' : '#2c3340'),
    textMuted: g('--svg-text-muted', isDark ? '#94a3b8' : '#5a6270'),
    band: g('--svg-band', isDark ? 'rgba(125,180,255,0.18)' : 'rgba(22,47,84,0.15)'),
    dotInactive: g('--svg-dot-inactive', isDark ? '#2d3a4b' : '#d6d3cb'),
    stripe: g('--svg-stripe', isDark ? 'rgba(255,255,255,0.025)' : 'rgba(22,47,84,0.025)'),
    navy: g('--navy', isDark ? '#7db4ff' : '#162f54'),
    burgundy: g('--burgundy', isDark ? '#f47292' : '#8c1d40'),
    teal: g('--teal', isDark ? '#2dd4bf' : '#0f766e'),
    amber: g('--amber', isDark ? '#fbbf24' : '#b45309'),
    violet: g('--violet', isDark ? '#a78bfa' : '#6d28d9'),
    ok: g('--ok-ink', isDark ? '#4ade80' : '#116634'),
    miss: g('--miss-ink', isDark ? '#f87171' : '#a91e1c'),
    nodeBg: g('--svg-node-bg', isDark ? '#1c293c' : '#eff4fb'),
    nodeText: g('--svg-node-text', isDark ? '#f1f5f9' : '#0f172a'),
  }};
}}

function approxPval(coef, se) {{
  if (!se || se <= 0) return null;
  const z = Math.abs(coef / se);
  // Abramowitz & Stegun 7.1.26 erfc approximation
  const t = 1 / (1 + 0.3275911 * (z / Math.SQRT2));
  const poly = t * (0.254829592 + t * (-0.284496736 + t * (1.421413741 + t * (-1.453152027 + t * 1.061405429))));
  return Math.min(1, Math.max(0, poly * Math.exp(-(z * z) / 2)));
}}

function syncThemeButton() {{
  const theme = document.documentElement.getAttribute('data-theme') || 'light';
  const icon = document.getElementById('theme-icon');
  const label = document.getElementById('theme-label');
  if (icon) icon.innerHTML = theme === 'dark' ? '&#9728;' : '&#9790;';
  if (label) label.textContent = theme === 'dark' ? 'Light' : 'Dark';
}}

function toggleTheme() {{
  const cur = document.documentElement.getAttribute('data-theme') || 'light';
  const next = cur === 'dark' ? 'light' : 'dark';
  document.documentElement.setAttribute('data-theme', next);
  try {{ localStorage.setItem('finai-studio-theme', next); }} catch (_) {{}}
  syncThemeButton();
  renderES();
  if (document.getElementById('tab-sensitivity')?.classList.contains('active')) {{ renderHonestDiD(); renderOster(); }}
  if (document.getElementById('tab-spec-curve')?.classList.contains('active')) renderSpecCurve();
  if (document.getElementById('tab-causal-dag')?.classList.contains('active')) renderCausalDag();
}}

function positionTooltip(tip, box, e) {{
  const rect = box.getBoundingClientRect();
  let x = e.clientX - rect.left + 14;
  let y = e.clientY - rect.top - 14;
  const tw = tip.offsetWidth || 210;
  const th = tip.offsetHeight || 110;
  if (x + tw > rect.width - 8) x = Math.max(8, e.clientX - rect.left - tw - 14);
  if (y + th > rect.height - 8) y = Math.max(8, rect.height - th - 8);
  if (y < 6) y = 6;
  tip.style.left = x + 'px';
  tip.style.top = y + 'px';
}}

function getEstMeta(key, th) {{
  const map = {{
    twfe: {{ label: 'TWFE', color: th.navy, dash: '', shape: 'circle' }},
    sun_abraham: {{ label: 'Sun-Abraham', color: th.burgundy, dash: '5 3', shape: 'square' }},
    cs: {{ label: "Callaway-Sant'Anna", color: th.teal, dash: '2 2', shape: 'diamond' }},
    bjs_imputation: {{ label: 'BJS Imputation', color: th.amber, dash: '8 3 2 3', shape: 'triangle' }},
    stacked_did: {{ label: 'Stacked DID', color: th.violet, dash: '4 4', shape: 'circle' }},
  }};
  return map[key] || {{ label: key, color: th.navy, dash: '', shape: 'circle' }};
}}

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
  const th = getChartTheme();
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
    svg.innerHTML = `<rect width="820" height="390" fill="${{th.bg}}"/><text x="410" y="195" text-anchor="middle" fill="${{th.textMuted}}" font-size="14">No event_study series in empirical_package.json</text>`;
    return;
  }}

  const show95 = document.getElementById('toggle-ci95').checked;
  const show90 = document.getElementById('toggle-ci90').checked;
  const gray = document.getElementById('toggle-gray').checked;
  const W = 820, H = 390, m = {{l: 68, r: 30, t: 42, b: 54}};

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

  let out = `<rect width="${{W}}" height="${{H}}" fill="${{th.bg}}" rx="6"/>`;
  // Shaded post-treatment region
  const onsetX = Math.max(m.l, Math.min(W - m.r, sx(-0.5)));
  out += `<rect x="${{onsetX}}" y="${{m.t}}" width="${{Math.max(0, W - m.r - onsetX)}}" height="${{H - m.t - m.b}}" fill="${{th.postShade}}"/>`;

  // Grid & Y ticks
  for (let i = 0; i <= 4; i++) {{
    const yv = yMin + (yMax - yMin) * i / 4;
    const yp = sy(yv);
    out += `<line x1="${{m.l}}" y1="${{yp}}" x2="${{W-m.r}}" y2="${{yp}}" stroke="${{th.grid}}" stroke-width="1"/>`;
    out += `<text x="${{m.l-10}}" y="${{yp+4}}" text-anchor="end" font-size="10.5" fill="${{th.textMuted}}" font-family="ui-monospace,monospace">${{yv.toFixed(2)}}</text>`;
  }}
  // Zero & onset
  out += `<line x1="${{m.l}}" y1="${{sy(0)}}" x2="${{W-m.r}}" y2="${{sy(0)}}" stroke="${{th.zero}}" stroke-opacity="0.75" stroke-width="1.2"/>`;
  out += `<line x1="${{onsetX}}" y1="${{m.t}}" x2="${{onsetX}}" y2="${{H-m.b}}" stroke="${{th.onset}}" stroke-dasharray="4 3" stroke-width="1.1"/>`;
  out += `<text x="${{onsetX + 6}}" y="${{m.t + 12}}" font-size="9.5" fill="${{th.textMuted}}">Treatment Onset</text>`;
  out += `<line x1="${{m.l}}" y1="${{m.t}}" x2="${{m.l}}" y2="${{H-m.b}}" stroke="${{th.axis}}" stroke-width="1.1"/>`;
  out += `<line x1="${{m.l}}" y1="${{H-m.b}}" x2="${{W-m.r}}" y2="${{H-m.b}}" stroke="${{th.axis}}" stroke-width="1.1"/>`;

  // X ticks & axis title
  const uniqX = Array.from(new Set(xs)).sort((a,b) => a - b);
  uniqX.forEach(t => {{
    out += `<line x1="${{sx(t)}}" y1="${{H-m.b}}" x2="${{sx(t)}}" y2="${{H-m.b+4}}" stroke="${{th.axis}}" stroke-width="1"/>`;
    out += `<text x="${{sx(t)}}" y="${{H-m.b+18}}" text-anchor="middle" font-size="11" fill="${{th.text}}" font-family="ui-monospace,monospace">${{t}}</text>`;
  }});
  out += `<text x="${{(m.l + W - m.r)/2}}" y="${{H - 12}}" text-anchor="middle" font-size="11" fill="${{th.textMuted}}">Relative Period (t)</text>`;
  out += `<text x="16" y="${{(m.t + H - m.b)/2}}" text-anchor="middle" font-size="11" fill="${{th.textMuted}}" transform="rotate(-90 16 ${{(m.t + H - m.b)/2}})">Estimate</text>`;

  // Legend pills & series
  let legX = m.l;
  const nS = activeSeries.length;
  activeSeries.forEach((s, sIdx) => {{
    const meta = getEstMeta(s.key, th);
    const col = gray ? (th.isDark ? (sIdx === 0 ? '#f8fafc' : sIdx === 1 ? '#cbd5e1' : '#94a3b8') : (sIdx === 0 ? '#111111' : sIdx === 1 ? '#555555' : '#888888')) : meta.color;
    const dodge = nS > 1 ? (sIdx - (nS - 1) / 2) * 0.12 : 0;
    const pts = s.rows.map(r => `${{sx((r.period ?? r.horizon) + dodge)}},${{sy(r.coef)}}`).join(' ');
    out += `<polyline fill="none" stroke="${{col}}" stroke-width="1.8" stroke-dasharray="${{meta.dash}}" points="${{pts}}"/>`;

    s.rows.forEach((r, idx) => {{
      const tVal = r.period ?? r.horizon;
      const cx = sx(tVal + dodge), cy = sy(r.coef);
      if (show95) {{
        out += `<line x1="${{cx}}" y1="${{sy(r.coef + 1.96 * r.se)}}" x2="${{cx}}" y2="${{sy(r.coef - 1.96 * r.se)}}" stroke="${{col}}" stroke-opacity="0.78" stroke-width="1.2"/>`;
      }}
      if (show90) {{
        out += `<line x1="${{cx}}" y1="${{sy(r.coef + 1.645 * r.se)}}" x2="${{cx}}" y2="${{sy(r.coef - 1.645 * r.se)}}" stroke="${{col}}" stroke-width="2.8" stroke-linecap="round"/>`;
      }}
      const fill = tVal === -1 ? th.bg : col;
      out += `<circle cx="${{cx}}" cy="${{cy}}" r="4.6" fill="${{fill}}" stroke="${{col}}" stroke-width="1.6" data-series="${{sIdx}}" data-idx="${{idx}}" style="cursor:pointer;transition:r 0.12s ease;"/>`;
    }});
    const pillW = meta.label.length * 6.8 + 34;
    out += `<rect x="${{legX}}" y="8" width="${{pillW}}" height="22" rx="11" fill="${{th.postShade}}" stroke="${{th.grid}}" stroke-width="1"/>`;
    out += `<line x1="${{legX+9}}" y1="19" x2="${{legX+23}}" y2="19" stroke="${{col}}" stroke-width="2.2" stroke-dasharray="${{meta.dash}}"/>`;
    out += `<text x="${{legX+28}}" y="23" font-size="10.5" font-weight="600" fill="${{th.text}}">${{meta.label}}</text>`;
    legX += pillW + 8;
  }});

  // ATT horizontal overlay bands for staggered estimators without dynamic path
  attOverlays.forEach((k, oIdx) => {{
    const meta = getEstMeta(k, th);
    const col = gray ? th.textMuted : meta.color;
    const yp = sy(stag[k].coef);
    out += `<line x1="${{onsetX}}" y1="${{yp}}" x2="${{W-m.r}}" y2="${{yp}}" stroke="${{col}}" stroke-width="1.5" stroke-dasharray="6 3"/>`;
    out += `<text x="${{W-m.r-4}}" y="${{yp-5 - oIdx*13}}" text-anchor="end" font-size="10" font-weight="600" fill="${{col}}">${{meta.label}} ATT = ${{stag[k].coef.toFixed(3)}}</text>`;
  }});

  svg.innerHTML = out;
  const box = svg.parentElement;
  svg.querySelectorAll('circle[data-series]').forEach(c => {{
    c.addEventListener('mouseenter', e => {{
      c.setAttribute('r', '6.4');
      const s = activeSeries[Number(c.dataset.series)];
      const r = s.rows[Number(c.dataset.idx)];
      const meta = getEstMeta(s.key, th);
      const tVal = r.period ?? r.horizon;
      const pv = typeof r.pval === 'number' ? r.pval : approxPval(r.coef, r.se);
      const pStr = pv !== null ? pv.toFixed(4) : '—';
      tip.style.display = 'block';
      tip.innerHTML = `
        <div class="tt-head">${{escHtml(meta.label)}} · t = ${{tVal}}</div>
        <div class="tt-row"><span class="tt-k">Coef</span><strong>${{r.coef.toFixed(4)}}</strong></div>
        <div class="tt-row"><span class="tt-k">SE</span><span>${{r.se.toFixed(4)}}</span></div>
        <div class="tt-row"><span class="tt-k">p-value</span><span>${{pStr}}</span></div>
        <div class="tt-row"><span class="tt-k">90% CI</span><span>[${{(r.coef-1.645*r.se).toFixed(3)}}, ${{(r.coef+1.645*r.se).toFixed(3)}}]</span></div>
        <div class="tt-row"><span class="tt-k">95% CI</span><span>[${{(r.coef-1.96*r.se).toFixed(3)}}, ${{(r.coef+1.96*r.se).toFixed(3)}}]</span></div>`;
      positionTooltip(tip, box, e);
    }});
    c.addEventListener('mousemove', e => positionTooltip(tip, box, e));
    c.addEventListener('mouseleave', () => {{
      c.setAttribute('r', '4.6');
      tip.style.display = 'none';
    }});
  }});
}}

// ── HonestDiD & Oster Sensitivity Scrubber ────────────────────────────────
let _lastBreakdownM = null;
let _lastBreakdownDelta = null;

function renderHonestDiD() {{
  const svg = document.getElementById('honest-svg');
  const slider = document.getElementById('honest-slider');
  const th = getChartTheme();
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

  const W = 460, H = 250, p = {{l: 54, r: 20, t: 22, b: 36}};
  const yMin = Math.min(0, ...lower) - 0.03, yMax = Math.max(0, ...upper) + 0.03;
  const xMin = mGrid[0], xMax = Math.max(mGrid[mGrid.length - 1], xMin + 0.1);
  const sx = v => p.l + (v - xMin) / (xMax - xMin) * (W - p.l - p.r);
  const sy = v => H - p.b - (v - yMin) / (yMax - yMin) * (H - p.t - p.b);

  const upperPts = mGrid.map((m, i) => `${{sx(m)}},${{sy(upper[i])}}`).join(' ');
  const lowerPts = mGrid.slice().reverse().map((m, i) => `${{sx(m)}},${{sy(lower[lower.length - 1 - i])}}`).join(' ');

  let out = `<rect width="${{W}}" height="${{H}}" fill="${{th.bg}}" rx="6"/>`;
  for (let i = 0; i <= 3; i++) {{
    const yv = yMin + (yMax - yMin) * i / 3;
    const yp = sy(yv);
    out += `<line x1="${{p.l}}" y1="${{yp}}" x2="${{W-p.r}}" y2="${{yp}}" stroke="${{th.grid}}" stroke-width="1"/>`;
    out += `<text x="${{p.l-7}}" y="${{yp+3.5}}" text-anchor="end" font-size="9.5" fill="${{th.textMuted}}" font-family="ui-monospace,monospace">${{yv.toFixed(2)}}</text>`;
  }}
  out += `<polygon points="${{upperPts}} ${{lowerPts}}" fill="${{th.band}}" stroke="none"/>`;
  out += `<line x1="${{p.l}}" y1="${{sy(0)}}" x2="${{W-p.r}}" y2="${{sy(0)}}" stroke="${{th.zero}}" stroke-dasharray="4 3" stroke-width="1.2"/>`;
  out += `<line x1="${{p.l}}" y1="${{p.t}}" x2="${{p.l}}" y2="${{H-p.b}}" stroke="${{th.axis}}"/>`;
  out += `<line x1="${{p.l}}" y1="${{H-p.b}}" x2="${{W-p.r}}" y2="${{H-p.b}}" stroke="${{th.axis}}"/>`;
  out += `<polyline fill="none" stroke="${{th.navy}}" stroke-width="1.9" points="${{upperPts}}"/>`;
  out += `<polyline fill="none" stroke="${{th.navy}}" stroke-width="1.9" points="${{mGrid.map((m,i)=>`${{sx(m)}},${{sy(lower[i])}}`).join(' ')}}"/>`;
  if (bm !== null) {{
    out += `<line x1="${{sx(bm)}}" y1="${{p.t}}" x2="${{sx(bm)}}" y2="${{H-p.b}}" stroke="${{th.amber}}" stroke-dasharray="3 2" stroke-width="1.5"/>`;
    out += `<text x="${{Math.min(sx(bm)+4, W-68)}}" y="${{p.t+12}}" font-size="10.5" font-weight="600" fill="${{th.amber}}">M*=${{bm.toFixed(2)}}</text>`;
  }}
  const cx = sx(curM);
  const barCol = includesZero ? th.miss : th.ok;
  out += `<line x1="${{cx}}" y1="${{sy(curHi)}}" x2="${{cx}}" y2="${{sy(curLo)}}" stroke="${{barCol}}" stroke-width="3.4" stroke-linecap="round"/>`;
  out += `<circle cx="${{cx}}" cy="${{sy((curHi+curLo)/2)}}" r="4.5" fill="${{barCol}}" stroke="${{th.bg}}" stroke-width="1.4"/>`;
  mGrid.forEach(m => {{
    out += `<text x="${{sx(m)}}" y="${{H-p.b+15}}" text-anchor="middle" font-size="10" fill="${{th.textMuted}}" font-family="ui-monospace,monospace">${{m.toFixed(1)}}</text>`;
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
  const th = getChartTheme();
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
  const W = 460, H = 250, p = {{l: 54, r: 20, t: 22, b: 36}};
  const yMin = Math.min(0, ...vals) - 0.03, yMax = Math.max(0, ...vals) + 0.03;
  const sx = v => p.l + (v / 3.0) * (W - p.l - p.r);
  const sy = v => H - p.b - (v - yMin) / (yMax - yMin) * (H - p.t - p.b);

  let out = `<rect width="${{W}}" height="${{H}}" fill="${{th.bg}}" rx="6"/>`;
  for (let i = 0; i <= 3; i++) {{
    const yv = yMin + (yMax - yMin) * i / 3;
    const yp = sy(yv);
    out += `<line x1="${{p.l}}" y1="${{yp}}" x2="${{W-p.r}}" y2="${{yp}}" stroke="${{th.grid}}" stroke-width="1"/>`;
    out += `<text x="${{p.l-7}}" y="${{yp+3.5}}" text-anchor="end" font-size="9.5" fill="${{th.textMuted}}" font-family="ui-monospace,monospace">${{yv.toFixed(2)}}</text>`;
  }}
  out += `<line x1="${{p.l}}" y1="${{sy(0)}}" x2="${{W-p.r}}" y2="${{sy(0)}}" stroke="${{th.zero}}" stroke-dasharray="4 3" stroke-width="1.2"/>`;
  out += `<line x1="${{p.l}}" y1="${{p.t}}" x2="${{p.l}}" y2="${{H-p.b}}" stroke="${{th.axis}}"/>`;
  out += `<line x1="${{p.l}}" y1="${{H-p.b}}" x2="${{W-p.r}}" y2="${{H-p.b}}" stroke="${{th.axis}}"/>`;
  out += `<polyline fill="none" stroke="${{th.teal}}" stroke-width="2.2" points="${{grid.map((d,i)=>`${{sx(d)}},${{sy(vals[i])}}`).join(' ')}}"/>`;
  if (deltaStar !== null && deltaStar > 0 && deltaStar <= 3.0) {{
    out += `<line x1="${{sx(deltaStar)}}" y1="${{p.t}}" x2="${{sx(deltaStar)}}" y2="${{H-p.b}}" stroke="${{th.amber}}" stroke-dasharray="3 2" stroke-width="1.5"/>`;
    out += `<text x="${{Math.min(sx(deltaStar)+4, W-68)}}" y="${{p.t+12}}" font-size="10.5" font-weight="600" fill="${{th.amber}}">&delta;*=${{deltaStar.toFixed(2)}}</text>`;
  }}
  out += `<circle cx="${{sx(dVal)}}" cy="${{sy(curBeta)}}" r="5.2" fill="${{flipped ? th.miss : th.ok}}" stroke="${{th.bg}}" stroke-width="1.5"/>`;
  grid.forEach(d => {{
    out += `<text x="${{sx(d)}}" y="${{H-p.b+15}}" text-anchor="middle" font-size="10" fill="${{th.textMuted}}" font-family="ui-monospace,monospace">${{d.toFixed(1)}}</text>`;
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
    sel.innerHTML = '<option value="ALL">All</option>' + vals.map(v => `<option value="${{escHtml(v)}}">${{escHtml(v)}}</option>`).join('');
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
  const th = getChartTheme();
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
    svg.innerHTML = `<rect width="860" height="400" fill="${{th.bg}}"/><text x="430" y="200" text-anchor="middle" fill="${{th.textMuted}}" font-size="14">No specifications match the active filters.</text>`;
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

  const W = 860, topH = 220, matTop = 250, rowH = 24, m = {{l: 132, r: 26, t: 24}};
  const lo = Math.min(0, ...specs.map(s => s.coef - 1.96 * (s.se || 0)));
  const hi = Math.max(0, ...specs.map(s => s.coef + 1.96 * (s.se || 0)));
  const pad = Math.max((hi - lo) * 0.14, 0.04);
  const yMin = lo - pad, yMax = hi + pad;
  const sx = idx => m.l + ((idx + 0.5) / specs.length) * (W - m.l - m.r);
  const sy = v => topH - ((v - yMin) / (yMax - yMin)) * (topH - m.t);

  const matRows = [];
  [['fe', 'FE'], ['cluster', 'Cluster'], ['winsor', 'Winsor'], ['estimator', 'Est']].forEach(([k, lbl]) => {{
    Array.from(new Set(specs.map(s => s[k] || 'Default'))).sort().forEach(val => {{
      matRows.push({{ key: k, val, label: `${{lbl}}: ${{val}}` }});
    }});
  }});
  const totalH = Math.max(400, matTop + matRows.length * rowH + 22);
  svg.setAttribute('viewBox', `0 0 ${{W}} ${{totalH}}`);
  svg.setAttribute('height', String(totalH));

  let out = `<rect width="${{W}}" height="${{totalH}}" fill="${{th.bg}}" rx="6"/>`;
  for (let i = 0; i <= 3; i++) {{
    const yv = yMin + (yMax - yMin) * i / 3;
    const yp = sy(yv);
    out += `<line x1="${{m.l}}" y1="${{yp}}" x2="${{W-m.r}}" y2="${{yp}}" stroke="${{th.grid}}" stroke-width="1"/>`;
    out += `<text x="${{m.l-8}}" y="${{yp+3.5}}" text-anchor="end" font-size="10" fill="${{th.textMuted}}" font-family="ui-monospace,monospace">${{yv.toFixed(2)}}</text>`;
  }}
  out += `<line x1="${{m.l}}" y1="${{sy(0)}}" x2="${{W-m.r}}" y2="${{sy(0)}}" stroke="${{th.zero}}" stroke-dasharray="4 3" stroke-width="1.1"/>`;
  out += `<line x1="${{m.l}}" y1="${{sy(baseCoef)}}" x2="${{W-m.r}}" y2="${{sy(baseCoef)}}" stroke="${{th.navy}}" stroke-dasharray="2 2" stroke-width="1.1"/>`;
  out += `<text x="${{W-m.r-4}}" y="${{sy(baseCoef)-5}}" text-anchor="end" font-size="9.5" fill="${{th.navy}}">Baseline ${{baseCoef.toFixed(3)}}</text>`;
  out += `<line x1="${{m.l}}" y1="${{m.t}}" x2="${{m.l}}" y2="${{topH}}" stroke="${{th.axis}}"/>`;
  out += `<line x1="${{m.l}}" y1="${{topH}}" x2="${{W-m.r}}" y2="${{topH}}" stroke="${{th.axis}}"/>`;

  specs.forEach((s, idx) => {{
    const cx = sx(idx), cy = sy(s.coef);
    const sig = s.is_significant || (typeof s.pval === 'number' && s.pval < 0.05);
    const col = sig ? th.navy : th.textMuted;
    out += `<line x1="${{cx}}" y1="${{sy(s.coef + 1.96*(s.se||0))}}" x2="${{cx}}" y2="${{sy(s.coef - 1.96*(s.se||0))}}" stroke="${{col}}" stroke-opacity="0.8" stroke-width="1.5"/>`;
    out += `<circle cx="${{cx}}" cy="${{cy}}" r="4.8" fill="${{col}}" stroke="${{th.bg}}" stroke-width="1.2" data-sidx="${{idx}}" style="cursor:pointer"/>`;
  }});

  // Synchronized Dot Matrix with subtle row striping
  matRows.forEach((mr, rIdx) => {{
    const ry = matTop + rIdx * rowH;
    if (rIdx % 2 === 0) {{
      out += `<rect x="${{m.l}}" y="${{ry - rowH/2}}" width="${{W - m.l - m.r}}" height="${{rowH}}" fill="${{th.stripe}}"/>`;
    }}
    out += `<text x="${{m.l - 10}}" y="${{ry + 4}}" text-anchor="end" font-size="10.5" fill="${{th.text}}">${{escHtml(mr.label)}}</text>`;
    out += `<line x1="${{m.l}}" y1="${{ry}}" x2="${{W-m.r}}" y2="${{ry}}" stroke="${{th.grid}}" stroke-opacity="0.5"/>`;
    specs.forEach((s, cIdx) => {{
      const hit = (s[mr.key] || 'Default') === mr.val;
      out += `<circle cx="${{sx(cIdx)}}" cy="${{ry}}" r="${{hit ? 4.3 : 2.1}}" fill="${{hit ? th.navy : th.dotInactive}}"/>`;
    }});
  }});

  svg.innerHTML = out;
  const box = svg.parentElement;
  svg.querySelectorAll('circle[data-sidx]').forEach(c => {{
    c.addEventListener('mouseenter', e => {{
      c.setAttribute('r', '6.6');
      const s = specs[Number(c.dataset.sidx)];
      const se = s.se || 0;
      tip.style.display = 'block';
      tip.innerHTML = `
        <div class="tt-head">${{escHtml(s.name)}}</div>
        <div class="tt-row"><span class="tt-k">Coef</span><strong>${{s.coef.toFixed(4)}}</strong></div>
        <div class="tt-row"><span class="tt-k">SE</span><span>${{se.toFixed(4)}}</span></div>
        <div class="tt-row"><span class="tt-k">95% CI</span><span>[${{(s.coef-1.96*se).toFixed(3)}}, ${{(s.coef+1.96*se).toFixed(3)}}]</span></div>
        <div class="tt-row"><span class="tt-k">p-value</span><span>${{typeof s.pval === 'number' ? s.pval.toFixed(4) : 'N/A'}}</span></div>
        <div class="tt-row"><span class="tt-k">Spec</span><span>${{escHtml(s.fe || '')}} · ${{escHtml(s.cluster || '')}}</span></div>`;
      positionTooltip(tip, box, e);
    }});
    c.addEventListener('mousemove', e => positionTooltip(tip, box, e));
    c.addEventListener('mouseleave', () => {{
      c.setAttribute('r', '4.8');
      tip.style.display = 'none';
    }});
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
  div.innerHTML = `
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.45rem;margin-bottom:0.4rem;">
      <input class="vj-name" placeholder="Variable name" value="${{escHtml(item.name || '')}}"/>
      <input class="vj-trow" placeholder="Chinese table_row" value="${{escHtml(item.table_row || '')}}"/>
    </div>
    <input class="vj-job" placeholder="Job attached to Y / treatment" style="width:100%;margin-bottom:0.4rem;" value="${{escHtml(item.job || '')}}"/>
    <input class="vj-basis" placeholder="Non-sticker basis" style="width:100%;" value="${{escHtml(item.basis || '')}}"/>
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
    table_ref: t.resolved_slot || t.slot || t.label || '',
    verified: t.resolved !== false,
    ...t,
  }}));
  (ti.figure_refs || []).forEach(f => out.push({{
    kind: 'figure_ref',
    section: f.section || 'Manuscript',
    claim: f.snippet || f.raw || `Figure ${{f.label || ''}}`,
    figure_ref: (f.figure && (f.figure.path || f.figure.id)) || f.figure_path || f.label || '',
    verified: f.resolved !== false,
    ...f,
  }}));
  (ti.inline_numbers || []).forEach(n => out.push({{
    kind: 'inline_number',
    section: n.section || 'Manuscript',
    claim: `${{n.kind || 'number'}}: ${{n.raw ?? n.value}}${{n.expected ? ' (expected ' + n.expected + ')' : ''}}`,
    table_ref: n.matched_key || '',
    verified: n.status !== 'drifted' && n.status !== 'unbound',
    ...n,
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
    div.innerHTML = `<div style="display:flex;justify-content:space-between;margin-bottom:0.25rem;gap:0.4rem;"><strong>${{escHtml(sec)}}</strong><span class="badge badge-neutral">${{escHtml(ref)}}</span></div><div style="font-size:0.84rem;">${{escHtml(claim)}}</div>`;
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
    `<tr><td style="font-weight:600;width:34%;">${{escHtml(k)}}</td><td>${{escHtml(typeof v === 'object' ? JSON.stringify(v) : String(v))}}</td></tr>`
  ).join('');
  right.innerHTML = `<div style="margin-bottom:0.6rem;"><strong>Evidence Record</strong> ${{status}}</div><table class="mini-tbl"><tbody>${{rows}}</tbody></table>`;
}}

// ── Interactive Causal DAG SVG Renderer ───────────────────────────────────
function renderCausalDag() {{
  const svg = document.getElementById('dag-svg');
  const tip = document.getElementById('dag-tooltip');
  const threatsEl = document.getElementById('dag-threats');
  const backdoorEl = document.getElementById('dag-backdoor');
  const badge = document.getElementById('dag-summary-badge');
  const th = getChartTheme();
  const dag = EMPIRICAL_DATA.causal_dag || {{}};
  const nodes = Array.isArray(dag.nodes) ? dag.nodes : [];
  const edges = Array.isArray(dag.edges) ? dag.edges : [];
  if (!nodes.length) {{
    if (svg) svg.innerHTML = `<rect width="860" height="380" fill="${{th.bg}}"/><text x="430" y="190" text-anchor="middle" fill="${{th.textMuted}}" font-size="14">No Causal DAG payload loaded (pass causal_dag_payload or --causal-dag).</text>`;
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
  const statusColor = s => s === 'bad_control' ? th.miss : (s === 'collider_threat' ? th.amber : (s === 'warning' ? th.amber : th.navy));
  const statusFill = s => {{
    if (th.isDark) {{
      return s === 'bad_control' ? 'rgba(248,113,113,0.16)' : (s === 'collider_threat' ? 'rgba(251,191,36,0.16)' : (s === 'warning' ? 'rgba(251,191,36,0.12)' : th.nodeBg));
    }}
    return s === 'bad_control' ? '#fee2e2' : (s === 'collider_threat' ? '#fef3c7' : (s === 'warning' ? '#fef9c3' : th.nodeBg));
  }};
  let markup = `<rect width="${{W}}" height="${{H}}" fill="${{th.bg}}" rx="6"/><defs>
    <marker id="dag-arrow" markerWidth="9" markerHeight="9" refX="8" refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="${{th.axis}}"/></marker>
    <marker id="dag-arrow-threat" markerWidth="9" markerHeight="9" refX="8" refY="3" orient="auto"><path d="M0,0 L0,6 L8,3 z" fill="${{th.miss}}"/></marker>
    <filter id="dag-shadow" x="-10%" y="-10%" width="120%" height="130%">
      <feDropShadow dx="0" dy="2" stdDeviation="2.2" flood-opacity="0.14"/>
    </filter>
  </defs>`;
  edges.forEach(e => {{
    const p1 = pos[e.source], p2 = pos[e.target];
    if (!p1 || !p2) return;
    const isThreat = Boolean(e.threat);
    const stroke = isThreat ? th.miss : (e.kind === 'mechanism' ? th.teal : th.axis);
    const dash = e.style === 'dashed' ? '6,4' : (e.style === 'dotted' ? '2,3' : '');
    const dx = p2.x - p1.x, dy = p2.y - p1.y, len = Math.hypot(dx, dy) || 1;
    const x1 = p1.x + (dx / len) * 60, y1 = p1.y + (dy / len) * 20;
    const x2 = p2.x - (dx / len) * 60, y2 = p2.y - (dy / len) * 20;
    markup += `<line x1="${{x1.toFixed(1)}}" y1="${{y1.toFixed(1)}}" x2="${{x2.toFixed(1)}}" y2="${{y2.toFixed(1)}}" stroke="${{stroke}}" stroke-width="${{isThreat ? 2.4 : 1.7}}" ${{dash ? `stroke-dasharray="${{dash}}"` : ''}} marker-end="url(#${{isThreat ? 'dag-arrow-threat' : 'dag-arrow'}})" />`;
  }});
  nodes.forEach((n, nIdx) => {{
    const p = pos[n.id];
    if (!p) return;
    const col = statusColor(n.status);
    const fill = statusFill(n.status);
    const dash = n.observed === false ? 'stroke-dasharray="4,3"' : '';
    const lbl = escHtml(String(n.label || n.id).slice(0, 18));
    markup += `<g transform="translate(${{p.x}},${{p.y}})" data-nidx="${{nIdx}}" style="cursor:pointer" filter="url(#dag-shadow)">
      <rect x="-58" y="-20" width="116" height="40" rx="9" fill="${{fill}}" stroke="${{col}}" stroke-width="1.9" ${{dash}}/>
      <text x="0" y="-2" text-anchor="middle" font-size="11.5" font-weight="600" fill="${{th.nodeText}}">${{lbl}}</text>
      <text x="0" y="13" text-anchor="middle" font-size="9.5" fill="${{col}}">${{escHtml(n.role || '')}}${{n.status !== 'ok' ? ' · ' + escHtml(n.status) : ''}}</text>
    </g>`;
  }});
  svg.innerHTML = markup;
  if (tip) {{
    const box = svg.parentElement;
    svg.querySelectorAll('g[data-nidx]').forEach(g => {{
      g.addEventListener('mouseenter', e => {{
        const n = nodes[Number(g.dataset.nidx)];
        tip.style.display = 'block';
        tip.innerHTML = `
          <div class="tt-head">${{escHtml(n.label || n.id)}}</div>
          <div class="tt-row"><span class="tt-k">Role</span><span>${{escHtml(n.role || 'variable')}}</span></div>
          <div class="tt-row"><span class="tt-k">Status</span><span>${{escHtml(n.status || 'ok')}}</span></div>
          <div class="tt-row"><span class="tt-k">Observed</span><span>${{n.observed === false ? 'No (Latent)' : 'Yes'}}</span></div>`;
        positionTooltip(tip, box, e);
      }});
      g.addEventListener('mousemove', e => positionTooltip(tip, box, e));
      g.addEventListener('mouseleave', () => {{ tip.style.display = 'none'; }});
    }});
  }}
  const threats = Array.isArray(dag.threat_annotations) ? dag.threat_annotations : [];
  threatsEl.innerHTML = threats.length
    ? threats.map(t => `<div style="padding:0.45rem 0;border-bottom:1px solid var(--border);font-size:0.84rem;"><span class="badge ${{t.severity === 'error' ? 'badge-miss' : 'badge-warn'}}">${{escHtml(t.code)}}</span> <strong>${{escHtml((t.nodes || []).join(', '))}}</strong>: ${{escHtml(t.message || '')}}</div>`).join('')
    : '<p class="empty-msg">No bad-control or collider threats detected.</p>';
  const bd = dag.backdoor || {{}};
  const sets = Array.isArray(bd.minimal_adjustment_sets) ? bd.minimal_adjustment_sets : [];
  const qs = Array.isArray(dag.thinking_questions) ? dag.thinking_questions : [];
  backdoorEl.innerHTML = `<div style="font-size:0.84rem;margin-bottom:0.5rem;"><strong>Controls satisfy backdoor:</strong> ${{bd.controls_satisfy_backdoor ? 'Yes' : 'No'}}<br/><strong>Minimal adjustment sets:</strong> ${{sets.length ? escHtml(sets.map(s => '[' + s.join(', ') + ']').join(' or ')) : 'None required'}}</div>`
    + (qs.length ? '<ul style="margin:0.4rem 0 0 1.1rem;font-size:0.82rem;">' + qs.map(q => `<li>${{escHtml(q)}}</li>`).join('') + '</ul>' : '');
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
    return `<div class="meta-card" style="margin-bottom:0.75rem;">
      <div style="display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:0.4rem;margin-bottom:0.45rem;">
        <div><strong>${{escHtml(c.id || ('R' + (idx + 1)))}}</strong> <span class="badge badge-neutral">${{escHtml(c.category || 'General')}}</span> <span class="badge ${{sevCls}}">${{escHtml(c.severity || 'minor')}}</span></div>
        <select style="background:var(--bg-subtle);color:var(--ink);border:1px solid var(--border-strong);border-radius:6px;padding:0.25rem 0.45rem;" onchange="updateRRStatus(${{idx}}, this.value)">
          ${{['open', 'partial', 'addressed', 'needs_downgrade'].map(st => `<option value="${{st}}" ${{c.status === st ? 'selected' : ''}}>${{st}}</option>`).join('')}}
        </select>
      </div>
      <div style="font-size:0.86rem;margin-bottom:0.5rem;">${{escHtml(c.comment_text || c.text || '')}}</div>
      <textarea rows="2" style="width:100%;font-size:0.83rem;padding:0.45rem 0.6rem;background:var(--bg-subtle);color:var(--ink);border:1px solid var(--border-strong);border-radius:6px;" oninput="updateRRResponse(${{idx}}, this.value)" placeholder="Draft response to referee...">${{escHtml(c.response_text || '')}}</textarea>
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
  const blob = new Blob([lines.join('\\n')], {{ type: 'text/markdown;charset=utf-8' }});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'response_to_referees.md';
  a.click();
}}

// Init on load
syncThemeButton();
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

    base_dir = Path(package_path).parent if package_path is not None else Path(output_html).parent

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
    if dag_data is None:
        if isinstance(pkg.get("causal_dag"), Mapping) and pkg.get("causal_dag"):
            dag_data = dict(pkg["causal_dag"])
        else:
            for cand_name in ("causal_dag_payload.json", "causal_dag.json"):
                cand_dp = base_dir / cand_name
                if cand_dp.is_file():
                    try:
                        loaded_dag = json.loads(cand_dp.read_text(encoding="utf-8"))
                        if isinstance(loaded_dag, Mapping):
                            dag_data = dict(loaded_dag)
                            break
                    except (OSError, json.JSONDecodeError):
                        pass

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
    if rr_data is None:
        if isinstance(pkg.get("rr_workbench"), Mapping) and pkg.get("rr_workbench"):
            rr_data = dict(pkg["rr_workbench"])
        else:
            cand_rp = base_dir / "rr_workbench.json"
            if cand_rp.is_file():
                try:
                    loaded_rr = json.loads(cand_rp.read_text(encoding="utf-8"))
                    if isinstance(loaded_rr, Mapping):
                        rr_data = dict(loaded_rr)
                except (OSError, json.JSONDecodeError):
                    pass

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
