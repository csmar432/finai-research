"""Self-contained Interactive HTML Empirical Results Explorer & Figure Studio.

Generates a single offline-ready HTML file (zero external CDN or Streamlit
dependencies) from ``empirical_package.json``, ``GOLD_TABLES.md``, and
``output/figures/*.{svg,png,pdf}`` so researchers can visually inspect:
  1. Write-gate status & slot coverage (GOLD_SLOTS + CORE_OVERLAY_SLOTS)
  2. Interactive client-side Event Study explorer (toggle 90%/95% CI &
     AER vs 《经济研究》 grayscale preview with hover tooltips)
  3. Publication Figure Gallery with embedded SVG/PNG previews, journal
     compliance badges, and one-click LaTeX ``\\includegraphics`` copy
  4. Gold Tables viewer with Copy Markdown support

CLI usage:
    python -m scripts.core.empirical_explorer_html \
        --package output/empirical_package.json \
        --figures output/figures \
        --out output/empirical_explorer.html
"""

from __future__ import annotations

import argparse
import base64
import html
import json
from pathlib import Path
from typing import Any

from scripts.core.plotstyle_validator import (
    IssueSeverity,
    JournalStandard,
    PlotStyleValidator,
)

__all__ = [
    "FigureAsset",
    "collect_figure_assets",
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

    # Group by stem, preferring svg > png > pdf for inline preview
    by_stem: dict[str, dict[str, Path]] = {}
    for p in sorted(root.iterdir()):
        if p.is_file() and p.suffix.lower() in (".svg", ".png", ".pdf"):
            by_stem.setdefault(p.stem, {})[p.suffix.lower().lstrip(".")] = p

    assets: list[FigureAsset] = []
    for stem, fmt_map in by_stem.items():
        preview_fmt = "svg" if "svg" in fmt_map else "png" if "png" in fmt_map else "pdf"
        path = fmt_map[preview_fmt]
        size_kb = path.stat().st_size / 1024.0

        # Validate preferred raster/pdf file if present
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
        json.dumps(obj, ensure_ascii=False)
        .replace("</", "<\\/")
        .replace("<!--", "<\\!--")
    )


def render_empirical_explorer_html(
    package_data: dict[str, Any] | None = None,
    *,
    figures: list[FigureAsset] | None = None,
    gold_tables_md: str = "",
    title: str = "FinAI Empirical Results Explorer & Figure Studio",
) -> str:
    """Render a complete, offline-ready single-file HTML explorer string."""
    pkg = dict(package_data or {})
    figs = list(figures or [])

    topic = str(pkg.get("topic") or pkg.get("title") or "Untitled Empirical Study")
    mode = str(pkg.get("mode") or "core")
    unit = str(pkg.get("unit") or "firm")
    slots: dict[str, Any] = dict(pkg.get("slots") or {})
    dropped: dict[str, Any] = dict(pkg.get("dropped_slots") or {})
    main_coef = pkg.get("main_coef")
    main_p = pkg.get("main_p")
    event_study_rows = pkg.get("event_study") or []

    # Build slot cards HTML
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
                f'</div>'
            )
        return "\n".join(cards)

    # Build figure gallery HTML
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
            f'    <strong>{html.escape(asset.name)}</strong>'
            f'    <div class="fig-badges">{aer_badge}{cn_badge}'
            f'      <span class="badge badge-neutral">{html.escape(asset.fmt.upper())} · {asset.size_kb:.1f} KB</span>'
            f'    </div>'
            f'  </div>'
            f'  {preview}'
            f'  <div class="fig-actions">'
            f'    <button class="btn-sm" onclick="copyText(this.dataset.latex, this)" data-latex="{latex_attr}">Copy LaTeX</button>'
            f'  </div>'
            f'</div>'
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
            "figures": [a.to_dict() for a in figs],
        }
    )

    coef_str = f"{float(main_coef):.4f}" if isinstance(main_coef, (int, float)) else "—"
    pval_str = f"{float(main_p):.4f}" if isinstance(main_p, (int, float)) else "—"
    n_present = sum(1 for k in _GOLD_SLOT_KEYS if slots.get(k))

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width, initial-scale=1"/>
<title>{html.escape(title)}</title>
<style>
  :root {{
    --bg: #f8f9fa; --card: #ffffff; --ink: #1a1d20; --muted: #5c636a;
    --border: #dee2e6; --navy: #1b365d; --burgundy: #8c1d40;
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
    background: var(--navy); color: #fff; padding: 1.25rem 2rem;
    border-bottom: 3px solid var(--burgundy);
  }}
  header h1 {{ margin: 0 0 0.25rem 0; font-size: 1.35rem; font-weight: 600; }}
  header .sub {{ font-size: 0.9rem; opacity: 0.85; }}
  .container {{ max-width: 1200px; margin: 0 auto; padding: 1.5rem 2rem 3rem; }}
  .kpi-row {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 1rem; margin-bottom: 1.5rem; }}
  .kpi {{ background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 0.9rem 1.1rem; }}
  .kpi .k-label {{ font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.04em; color: var(--muted); }}
  .kpi .k-val {{ font-size: 1.35rem; font-weight: 700; color: var(--navy); margin-top: 0.2rem; }}
  .tabs {{ display: flex; gap: 0.5rem; border-bottom: 1px solid var(--border); margin-bottom: 1.25rem; flex-wrap: wrap; }}
  .tab-btn {{
    background: transparent; border: none; border-bottom: 2px solid transparent;
    padding: 0.6rem 1rem; cursor: pointer; font-size: 0.92rem; font-weight: 500; color: var(--muted);
  }}
  .tab-btn.active {{ color: var(--navy); border-bottom-color: var(--navy); font-weight: 600; }}
  .panel {{ display: none; }}
  .panel.active {{ display: block; }}
  .slot-grid {{ display: grid; grid-template-columns: repeat(auto-fill, minmax(260px, 1fr)); gap: 0.85rem; margin-bottom: 1.5rem; }}
  .slot-card {{ background: var(--card); border: 1px solid var(--border); border-radius: 6px; padding: 0.85rem; }}
  .slot-head {{ display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.35rem; }}
  .slot-key {{ font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 0.85rem; font-weight: 600; }}
  .slot-detail {{ font-size: 0.85rem; color: var(--muted); }}
  .badge {{ display: inline-block; padding: 0.12rem 0.5rem; border-radius: 999px; font-size: 0.72rem; font-weight: 600; margin-left: 0.25rem; }}
  .badge-ok {{ background: var(--ok-bg); color: var(--ok-ink); }}
  .badge-warn {{ background: var(--warn-bg); color: var(--warn-ink); }}
  .badge-miss {{ background: var(--miss-bg); color: var(--miss-ink); }}
  .badge-neutral {{ background: #eef1f4; color: #3c434a; }}
  .fig-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(460px, 1fr)); gap: 1.25rem; }}
  .fig-card {{ background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 1rem; }}
  .fig-head {{ display: flex; justify-content: space-between; align-items: center; gap: 0.5rem; margin-bottom: 0.75rem; flex-wrap: wrap; }}
  .fig-preview img, .fig-preview svg {{ max-width: 100%; height: auto; display: block; margin: 0 auto; }}
  .fig-pdf-placeholder {{ padding: 2rem; text-align: center; background: #f1f3f5; color: var(--muted); border-radius: 6px; }}
  .fig-actions {{ margin-top: 0.75rem; display: flex; justify-content: flex-end; gap: 0.5rem; }}
  .btn-sm {{
    background: var(--navy); color: #fff; border: none; border-radius: 5px;
    padding: 0.35rem 0.75rem; font-size: 0.8rem; cursor: pointer;
  }}
  .controls-bar {{ display: flex; gap: 1rem; align-items: center; flex-wrap: wrap; margin-bottom: 1rem; background: var(--card); padding: 0.75rem 1rem; border: 1px solid var(--border); border-radius: 6px; }}
  .es-box {{ background: var(--card); border: 1px solid var(--border); border-radius: 8px; padding: 1rem; position: relative; }}
  .tooltip {{
    position: absolute; pointer-events: none; background: rgba(26,29,32,0.92); color: #fff;
    padding: 0.4rem 0.6rem; border-radius: 4px; font-size: 0.78rem; display: none;
  }}
  pre.tables-pre {{
    background: var(--card); border: 1px solid var(--border); border-radius: 8px;
    padding: 1rem; overflow-x: auto; font-size: 0.84rem; white-space: pre-wrap;
  }}
  .empty-msg {{ color: var(--muted); font-style: italic; }}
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
  </div>

  <div class="tabs">
    <button class="tab-btn active" onclick="switchTab('overview', this)">Write-Gate &amp; Slots</button>
    <button class="tab-btn" onclick="switchTab('event-study', this)">Interactive Event Study</button>
    <button class="tab-btn" onclick="switchTab('gallery', this)">Publication Figures ({len(figs)})</button>
    <button class="tab-btn" onclick="switchTab('tables', this)">Gold Tables</button>
  </div>

  <section id="tab-overview" class="panel active">
    <h3>Gold Slots</h3>
    <div class="slot-grid">{_slot_cards(_GOLD_SLOT_KEYS)}</div>
    <h3>Core Overlay Slots</h3>
    <div class="slot-grid">{_slot_cards(_CORE_OVERLAY_KEYS)}</div>
  </section>

  <section id="tab-event-study" class="panel">
    <div class="controls-bar">
      <label><input type="checkbox" id="toggle-ci90" checked onchange="renderES()"/> Show 90% Inner CI</label>
      <label><input type="checkbox" id="toggle-gray" onchange="renderES()"/> 《经济研究》 Grayscale Print Preview</label>
    </div>
    <div class="es-box">
      <svg id="es-svg" viewBox="0 0 760 360" width="100%" height="360" role="img" aria-label="Interactive Event Study"></svg>
      <div id="es-tooltip" class="tooltip"></div>
    </div>
  </section>

  <section id="tab-gallery" class="panel">
    <div class="fig-grid">{gallery_body}</div>
  </section>

  <section id="tab-tables" class="panel">
    <div style="margin-bottom:0.6rem;">
      <button class="btn-sm" onclick="copyText(document.getElementById('gold-md').textContent, this)">Copy Markdown</button>
    </div>
    <pre id="gold-md" class="tables-pre">{html.escape(gold_tables_md or 'No GOLD_TABLES.md provided.')}</pre>
  </section>
</div>

<script>
const EMPIRICAL_DATA = {payload_json};

function switchTab(id, btn) {{
  document.querySelectorAll('.panel').forEach(p => p.classList.remove('active'));
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  document.getElementById('tab-' + id).classList.add('active');
  btn.classList.add('active');
  if (id === 'event-study') renderES();
}}

function copyText(text, btn) {{
  if (navigator.clipboard && navigator.clipboard.writeText) {{
    navigator.clipboard.writeText(text).then(() => {{
      const prev = btn.textContent; btn.textContent = 'Copied!';
      setTimeout(() => {{ btn.textContent = prev; }}, 1200);
    }});
  }}
}}

function renderES() {{
  const svg = document.getElementById('es-svg');
  const tip = document.getElementById('es-tooltip');
  const rows = (EMPIRICAL_DATA.event_study || []).slice().sort((a,b) => a.period - b.period);
  if (!rows.length) {{
    svg.innerHTML = '<text x="380" y="180" text-anchor="middle" fill="#6c757d" font-size="14">No event_study series in empirical_package.json</text>';
    return;
  }}
  const show90 = document.getElementById('toggle-ci90').checked;
  const gray = document.getElementById('toggle-gray').checked;
  const color = gray ? '#111111' : '#1b365d';
  const W = 760, H = 360, m = {{l: 64, r: 28, t: 24, b: 46}};
  const xs = rows.map(r => r.period);
  const lo = Math.min(0, ...rows.map(r => r.coef - 1.96 * r.se));
  const hi = Math.max(0, ...rows.map(r => r.coef + 1.96 * r.se));
  const pad = Math.max((hi - lo) * 0.12, 0.05);
  const xMin = Math.min(...xs) - 0.5, xMax = Math.max(...xs) + 0.5;
  const yMin = lo - pad, yMax = hi + pad;
  const sx = v => m.l + (v - xMin) / (xMax - xMin) * (W - m.l - m.r);
  const sy = v => H - m.b - (v - yMin) / (yMax - yMin) * (H - m.t - m.b);

  let out = '';
  // Zero line & onset line
  out += `<line x1="${{m.l}}" y1="${{sy(0)}}" x2="${{W-m.r}}" y2="${{sy(0)}}" stroke="#222" stroke-width="1"/>`;
  out += `<line x1="${{sx(-0.5)}}" y1="${{m.t}}" x2="${{sx(-0.5)}}" y2="${{H-m.b}}" stroke="#666" stroke-dasharray="4 3" stroke-width="1"/>`;
  // Axes
  out += `<line x1="${{m.l}}" y1="${{m.t}}" x2="${{m.l}}" y2="${{H-m.b}}" stroke="#222" stroke-width="1"/>`;
  out += `<line x1="${{m.l}}" y1="${{H-m.b}}" x2="${{W-m.r}}" y2="${{H-m.b}}" stroke="#222" stroke-width="1"/>`;
  // Polyline
  const pts = rows.map(r => `${{sx(r.period)}},${{sy(r.coef)}}`).join(' ');
  out += `<polyline fill="none" stroke="${{color}}" stroke-width="1.5" points="${{pts}}"/>`;

  rows.forEach((r, idx) => {{
    const cx = sx(r.period), cy = sy(r.coef);
    const y95u = sy(r.coef + 1.96 * r.se), y95l = sy(r.coef - 1.96 * r.se);
    out += `<line x1="${{cx}}" y1="${{y95u}}" x2="${{cx}}" y2="${{y95l}}" stroke="${{color}}" stroke-width="1.1"/>`;
    if (show90) {{
      const y90u = sy(r.coef + 1.645 * r.se), y90l = sy(r.coef - 1.645 * r.se);
      out += `<line x1="${{cx}}" y1="${{y90u}}" x2="${{cx}}" y2="${{y90l}}" stroke="${{color}}" stroke-width="2.6"/>`;
    }}
    const fill = r.period === -1 ? '#ffffff' : color;
    out += `<circle cx="${{cx}}" cy="${{cy}}" r="4.5" fill="${{fill}}" stroke="${{color}}" stroke-width="1.4" data-idx="${{idx}}" style="cursor:pointer"/>`;
    out += `<text x="${{cx}}" y="${{H-m.b+18}}" text-anchor="middle" font-size="11" fill="#333">${{r.period}}</text>`;
  }});
  svg.innerHTML = out;
  svg.querySelectorAll('circle').forEach(c => {{
    c.addEventListener('mouseenter', e => {{
      const r = rows[Number(c.dataset.idx)];
      tip.style.display = 'block';
      tip.innerHTML = `t = ${{r.period}}<br/>coef = ${{r.coef.toFixed(4)}}<br/>SE = ${{r.se.toFixed(4)}}<br/>95% CI: [${{(r.coef-1.96*r.se).toFixed(3)}}, ${{(r.coef+1.96*r.se).toFixed(3)}}]`;
    }});
    c.addEventListener('mousemove', e => {{
      tip.style.left = (e.offsetX + 14) + 'px';
      tip.style.top = (e.offsetY - 12) + 'px';
    }});
    c.addEventListener('mouseleave', () => {{ tip.style.display = 'none'; }});
  }});
}}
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
    title: str = "FinAI Empirical Results Explorer & Figure Studio",
) -> Path:
    """Build and write a self-contained HTML empirical explorer file."""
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

    assets = collect_figure_assets(figures_dir)
    html_str = render_empirical_explorer_html(
        pkg,
        figures=assets,
        gold_tables_md=md_text,
        title=title,
    )
    out = Path(output_html)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html_str, encoding="utf-8")
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build offline HTML Empirical Results Explorer & Figure Studio."
    )
    parser.add_argument("--package", type=str, default=None, help="Path to empirical_package.json")
    parser.add_argument("--figures", type=str, default=None, help="Directory with SVG/PNG/PDF figures")
    parser.add_argument("--tables", type=str, default=None, help="Path to GOLD_TABLES.md")
    parser.add_argument("--out", type=str, default="output/empirical_explorer.html", help="Output HTML path")
    parser.add_argument("--title", type=str, default="FinAI Empirical Results Explorer & Figure Studio")
    args = parser.parse_args(argv)

    out_path = build_empirical_explorer_html(
        package_path=args.package,
        figures_dir=args.figures,
        output_html=args.out,
        gold_tables_path=args.tables,
        title=args.title,
    )
    print(f"Wrote empirical explorer: {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
