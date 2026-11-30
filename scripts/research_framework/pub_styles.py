"""Publication-grade journal style presets for economics & finance figures.

Provides deterministic, colorblind-safe, and grayscale-print-safe Matplotlib
presets tailored to:
  - **AER** (American Economic Review): Tufte-inspired muted/monochrome palette,
    serif typography (Times New Roman / Liberation Serif), 3.25 in single-column
    / 6.5 in double-column widths, crisp 0.8 pt axes, zero chartjunk.
  - **《经济研究》** (Economic Research Journal / jingji_yanjiu): CJK-safe
    宋体/黑体 typography with verified glyph coverage, 14 cm (5.51 in) /
    17 cm (6.69 in) print widths, grayscale-print-safe line styles & markers.
  - **JF / JFE / RFS**: Top finance journal preset (3.3 in / 6.75 in, serif).
  - **Grayscale**: Pure monochrome print-safe preset with luminance separation.

All presets enforce ``pdf.fonttype = 42``, ``ps.fonttype = 42`` (TrueType
embedding, never Type 3 bitmap fonts), and ``axes.unicode_minus = False``.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterator

import matplotlib as mpl
import matplotlib.pyplot as plt

from scripts.plot_utils import configure_publication_fonts

__all__ = [
    "JournalStyleSpec",
    "JOURNAL_PRESETS",
    "get_journal_preset",
    "apply_journal_style",
    "journal_style_context",
    "format_publication_axes",
    "add_figure_footnote",
    "add_panel_label",
    "save_publication_figure",
    "luminance_contrast_ratio",
    "hex_to_relative_luminance",
]


@dataclass(frozen=True)
class JournalStyleSpec:
    """Immutable typography, geometry, and color specification for a journal."""

    name: str
    display_name: str
    lang: str  # "en" | "zh"
    serif: bool
    single_col_in: float
    double_col_in: float
    default_height_in: float
    dpi: int
    font_size: float
    title_size: float
    label_size: float
    tick_size: float
    legend_size: float
    footnote_size: float
    palette: tuple[str, ...]
    grayscale_palette: tuple[str, ...]
    line_styles: tuple[str, ...]
    markers: tuple[str, ...]
    accent_color: str
    reference_color: str
    zero_line_color: str
    shade_color: str
    grid: bool
    grid_axis: str  # "y" | "x" | "both"
    grid_alpha: float
    despine: bool
    spine_width: float
    tick_direction: str  # "out" | "in"
    ci_95_alpha: float
    ci_90_alpha: float

    def colors(self, grayscale_safe: bool = False) -> tuple[str, ...]:
        return self.grayscale_palette if grayscale_safe else self.palette


# Okabe-Ito / Tufte muted academic palettes (colorblind-safe & print-legible)
_AER_PALETTE = (
    "#1B365D",  # Deep Navy (primary estimate)
    "#8C1D40",  # Muted Burgundy (secondary / contrast)
    "#2E6B5E",  # Forest Teal (third estimator)
    "#B5651D",  # Warm Ochre (fourth estimator)
    "#5C5470",  # Muted Plum (fifth estimator)
    "#6C757D",  # Slate Gray (neutral)
)

_JJYJ_PALETTE = (
    "#1A1A1A",  # Charcoal Black (primary — prints crisply in B&W)
    "#005A9C",  # Academic Blue (high luminance contrast)
    "#A63603",  # Deep Rust (distinct in deuteranopia & grayscale)
    "#238B45",  # Deep Emerald
    "#6A51A3",  # Muted Violet
    "#636363",  # Mid Gray
)

_JF_PALETTE = (
    "#0072B2",  # Okabe-Ito Blue
    "#D55E00",  # Okabe-Ito Vermilion
    "#009E73",  # Okabe-Ito Bluish Green
    "#CC79A7",  # Okabe-Ito Reddish Purple
    "#E69F00",  # Okabe-Ito Orange
    "#56B4E9",  # Okabe-Ito Sky Blue
)

_GRAYSCALE_PALETTE = (
    "#111111",  # Near-black
    "#4A4A4A",  # Dark gray
    "#7A7A7A",  # Medium gray
    "#A6A6A6",  # Light-medium gray
    "#2E2E2E",  # Charcoal
    "#636363",  # Neutral gray
)

_LINE_STYLES = ("-", "--", "-.", ":", (0, (5, 1)), (0, (3, 1, 1, 1)))
_MARKERS = ("o", "s", "^", "D", "v", "P")


JOURNAL_PRESETS: dict[str, JournalStyleSpec] = {
    "aer": JournalStyleSpec(
        name="aer",
        display_name="American Economic Review (AER)",
        lang="en",
        serif=True,
        single_col_in=3.25,
        double_col_in=6.5,
        default_height_in=4.0,
        dpi=300,
        font_size=10.0,
        title_size=11.0,
        label_size=10.0,
        tick_size=9.0,
        legend_size=8.5,
        footnote_size=8.0,
        palette=_AER_PALETTE,
        grayscale_palette=_GRAYSCALE_PALETTE,
        line_styles=_LINE_STYLES,
        markers=_MARKERS,
        accent_color="#8C1D40",
        reference_color="#495057",
        zero_line_color="#212529",
        shade_color="#ADB5BD",
        grid=True,
        grid_axis="y",
        grid_alpha=0.18,
        despine=True,
        spine_width=0.8,
        tick_direction="out",
        ci_95_alpha=0.18,
        ci_90_alpha=0.32,
    ),
    "jingji_yanjiu": JournalStyleSpec(
        name="jingji_yanjiu",
        display_name="《经济研究》 (Economic Research Journal)",
        lang="zh",
        serif=True,
        single_col_in=5.51,  # 14.0 cm
        double_col_in=6.69,  # 17.0 cm
        default_height_in=4.1,
        dpi=300,
        font_size=10.5,
        title_size=11.5,
        label_size=10.5,
        tick_size=9.0,
        legend_size=9.0,
        footnote_size=8.5,
        palette=_JJYJ_PALETTE,
        grayscale_palette=_GRAYSCALE_PALETTE,
        line_styles=_LINE_STYLES,
        markers=_MARKERS,
        accent_color="#1A1A1A",
        reference_color="#525252",
        zero_line_color="#252525",
        shade_color="#BDBDBD",
        grid=True,
        grid_axis="y",
        grid_alpha=0.22,
        despine=True,
        spine_width=0.9,
        tick_direction="in",
        ci_95_alpha=0.16,
        ci_90_alpha=0.30,
    ),
    "jf": JournalStyleSpec(
        name="jf",
        display_name="Journal of Finance / JFE / RFS",
        lang="en",
        serif=True,
        single_col_in=3.3,
        double_col_in=6.75,
        default_height_in=4.2,
        dpi=300,
        font_size=10.0,
        title_size=11.0,
        label_size=10.0,
        tick_size=9.0,
        legend_size=8.5,
        footnote_size=8.0,
        palette=_JF_PALETTE,
        grayscale_palette=_GRAYSCALE_PALETTE,
        line_styles=_LINE_STYLES,
        markers=_MARKERS,
        accent_color="#D55E00",
        reference_color="#555555",
        zero_line_color="#222222",
        shade_color="#CCCCCC",
        grid=True,
        grid_axis="y",
        grid_alpha=0.20,
        despine=True,
        spine_width=0.8,
        tick_direction="out",
        ci_95_alpha=0.18,
        ci_90_alpha=0.32,
    ),
    "grayscale": JournalStyleSpec(
        name="grayscale",
        display_name="Grayscale Print-Safe Academic",
        lang="en",
        serif=True,
        single_col_in=3.5,
        double_col_in=6.5,
        default_height_in=4.0,
        dpi=300,
        font_size=10.0,
        title_size=11.0,
        label_size=10.0,
        tick_size=9.0,
        legend_size=8.5,
        footnote_size=8.0,
        palette=_GRAYSCALE_PALETTE,
        grayscale_palette=_GRAYSCALE_PALETTE,
        line_styles=_LINE_STYLES,
        markers=_MARKERS,
        accent_color="#111111",
        reference_color="#4A4A4A",
        zero_line_color="#111111",
        shade_color="#BFBFBF",
        grid=True,
        grid_axis="y",
        grid_alpha=0.20,
        despine=True,
        spine_width=0.9,
        tick_direction="out",
        ci_95_alpha=0.15,
        ci_90_alpha=0.28,
    ),
}

_PRESET_ALIASES: dict[str, str] = {
    "aer": "aer",
    "aea": "aer",
    "qje": "aer",
    "jpe": "aer",
    "econometrica": "aer",
    "ecta": "aer",
    "jingji_yanjiu": "jingji_yanjiu",
    "jjyj": "jingji_yanjiu",
    "经济研究": "jingji_yanjiu",
    "管理世界": "jingji_yanjiu",
    "金融研究": "jingji_yanjiu",
    "中国工业经济": "jingji_yanjiu",
    "chinese": "jingji_yanjiu",
    "cn": "jingji_yanjiu",
    "zh": "jingji_yanjiu",
    "jf": "jf",
    "jfe": "jf",
    "rfs": "jf",
    "grayscale": "grayscale",
    "bw": "grayscale",
    "print": "grayscale",
}


def get_journal_preset(name: str | JournalStyleSpec) -> JournalStyleSpec:
    """Resolve a journal name or alias to its ``JournalStyleSpec``."""
    if isinstance(name, JournalStyleSpec):
        return name
    key = _PRESET_ALIASES.get(str(name).strip().lower())
    if key is None:
        key = _PRESET_ALIASES.get(str(name).strip())
    if key is None:
        raise ValueError(
            f"Unknown journal preset: {name!r}. "
            f"Available: {sorted(JOURNAL_PRESETS.keys())} (plus aliases like '经济研究', 'JFE', 'bw')."
        )
    return JOURNAL_PRESETS[key]


def apply_journal_style(
    preset: str | JournalStyleSpec = "aer",
    *,
    lang: str | None = None,
    grayscale_safe: bool = False,
) -> JournalStyleSpec:
    """Apply publication-grade Matplotlib rcParams for the target journal."""
    spec = get_journal_preset(preset)
    effective_lang = lang or spec.lang

    configure_publication_fonts(lang=effective_lang, serif=spec.serif, verbose=False)

    palette = list(spec.colors(grayscale_safe=grayscale_safe))
    mpl.rcParams.update(
        {
            "figure.dpi": spec.dpi,
            "savefig.dpi": spec.dpi,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "savefig.facecolor": "white",
            "font.size": spec.font_size,
            "axes.titlesize": spec.title_size,
            "axes.titleweight": "normal",
            "axes.labelsize": spec.label_size,
            "xtick.labelsize": spec.tick_size,
            "ytick.labelsize": spec.tick_size,
            "legend.fontsize": spec.legend_size,
            "legend.frameon": False,
            "axes.spines.top": not spec.despine,
            "axes.spines.right": not spec.despine,
            "axes.linewidth": spec.spine_width,
            "axes.edgecolor": "#222222",
            "xtick.direction": spec.tick_direction,
            "ytick.direction": spec.tick_direction,
            "xtick.major.width": spec.spine_width,
            "ytick.major.width": spec.spine_width,
            "xtick.major.size": 3.5,
            "ytick.major.size": 3.5,
            "axes.grid": spec.grid,
            "axes.grid.axis": spec.grid_axis,
            "grid.alpha": spec.grid_alpha,
            "grid.linestyle": ":",
            "grid.linewidth": 0.6,
            "grid.color": "#888888",
            "lines.linewidth": 1.4,
            "lines.markersize": 5.0,
            "axes.prop_cycle": mpl.cycler(color=palette),
            "pdf.fonttype": 42,
            "ps.fonttype": 42,
            "svg.fonttype": "none",
            "axes.unicode_minus": False,
        }
    )
    return spec


@contextmanager
def journal_style_context(
    preset: str | JournalStyleSpec = "aer",
    *,
    lang: str | None = None,
    grayscale_safe: bool = False,
) -> Iterator[JournalStyleSpec]:
    """Context manager that applies a journal style and restores rcParams on exit."""
    snapshot = mpl.rcParams.copy()
    try:
        spec = apply_journal_style(preset, lang=lang, grayscale_safe=grayscale_safe)
        yield spec
    finally:
        mpl.rcParams.update(snapshot)


def format_publication_axes(
    ax: plt.Axes,
    spec: JournalStyleSpec,
    *,
    xlabel: str | None = None,
    ylabel: str | None = None,
    title: str | None = None,
    grid_axis: str | None = None,
) -> None:
    """Apply consistent publication axis polish (despine, subtle grid, crisp ticks)."""
    if spec.despine:
        ax.spines["top"].set_visible(False)
        ax.spines["right"].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_linewidth(spec.spine_width)
        ax.spines[side].set_color("#222222")

    ax.tick_params(
        direction=spec.tick_direction,
        width=spec.spine_width,
        length=3.5,
        labelsize=spec.tick_size,
    )

    if spec.grid:
        ax.grid(
            True,
            axis=grid_axis or spec.grid_axis,
            linestyle=":",
            linewidth=0.6,
            alpha=spec.grid_alpha,
            color="#888888",
        )
        ax.set_axisbelow(True)
    else:
        ax.grid(False)

    if xlabel is not None:
        ax.set_xlabel(xlabel, fontsize=spec.label_size, labelpad=6)
    if ylabel is not None:
        ax.set_ylabel(ylabel, fontsize=spec.label_size, labelpad=6)
    if title is not None:
        ax.set_title(title, fontsize=spec.title_size, pad=10, loc="left")


def add_panel_label(
    ax: plt.Axes,
    label: str,
    spec: JournalStyleSpec,
    *,
    x: float = 0.0,
    y: float = 1.04,
) -> None:
    """Place a crisp panel label such as ``Panel A`` or ``(a)`` above an axis."""
    ax.text(
        x,
        y,
        label,
        transform=ax.transAxes,
        fontsize=spec.label_size,
        fontweight="bold",
        va="bottom",
        ha="left",
        color="#111111",
    )


def add_figure_footnote(
    fig: plt.Figure,
    note: str,
    spec: JournalStyleSpec,
    *,
    x: float = 0.01,
    y: float = -0.01,
) -> None:
    """Attach an AER / 《经济研究》 style bottom-left explanatory footnote."""
    if not note:
        return
    fig.text(
        x,
        y,
        note,
        ha="left",
        va="top",
        fontsize=spec.footnote_size,
        color="#333333",
        wrap=True,
    )


def save_publication_figure(
    fig: plt.Figure,
    path_stem: Path | str,
    *,
    formats: tuple[str, ...] | list[str] = ("pdf", "svg", "png"),
    dpi: int = 300,
    metadata_title: str = "",
) -> list[Path]:
    """Save a figure to PDF/SVG/PNG with format-appropriate deterministic metadata."""
    stem = Path(path_stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    saved: list[Path] = []

    for fmt in formats:
        fmt_clean = fmt.lower().lstrip(".")
        out_path = stem.with_suffix(f".{fmt_clean}")
        save_kwargs: dict[str, Any] = {
            "bbox_inches": "tight",
            "pad_inches": 0.08,
            "facecolor": "white",
        }
        if fmt_clean == "pdf":
            save_kwargs["metadata"] = {
                "Title": metadata_title or stem.name,
                "Author": "",
                "Subject": "",
                "Keywords": "",
                "Creator": "FinAI Publication Figures",
                "Producer": "matplotlib",
                "CreationDate": None,
                "ModDate": None,
            }
        elif fmt_clean == "png":
            save_kwargs["dpi"] = dpi
            save_kwargs["metadata"] = {
                "Title": metadata_title or stem.name,
                "Software": "FinAI Publication Figures",
            }
        elif fmt_clean == "svg":
            save_kwargs["metadata"] = {
                "Title": metadata_title or stem.name,
                "Creator": "FinAI Publication Figures",
                "Date": None,
            }
        fig.savefig(out_path, **save_kwargs)
        saved.append(out_path)

    return saved


def hex_to_relative_luminance(hex_color: str) -> float:
    """Compute WCAG 2.1 relative luminance in [0.0, 1.0] for a hex color."""
    s = hex_color.lstrip("#")
    if len(s) == 3:
        s = "".join(c * 2 for c in s)
    r, g, b = (int(s[i : i + 2], 16) / 255.0 for i in (0, 2, 4))

    def _linear(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * _linear(r) + 0.7152 * _linear(g) + 0.0722 * _linear(b)


def luminance_contrast_ratio(hex1: str, hex2: str) -> float:
    """Compute WCAG contrast ratio (>= 1.0) between two hex colors."""
    l1 = hex_to_relative_luminance(hex1)
    l2 = hex_to_relative_luminance(hex2)
    lighter, darker = max(l1, l2), min(l1, l2)
    return (lighter + 0.05) / (darker + 0.05)
