"""Tests for publication typography, journal presets (AER & 《经济研究》), and validator fixes."""

from __future__ import annotations

import matplotlib as mpl
import matplotlib.pyplot as plt
import pytest

from scripts.core.plotstyle_validator import (
    IssueSeverity,
    JournalStandard,
    PlotStyleValidator,
)
from scripts.plot_utils import (
    check_cjk_glyph_coverage,
    configure_publication_fonts,
    get_cjk_font,
)
from scripts.research_framework.pub_styles import (
    JOURNAL_PRESETS,
    apply_journal_style,
    get_journal_preset,
    journal_style_context,
    luminance_contrast_ratio,
    save_publication_figure,
)


class TestPublicationFonts:
    def test_english_aer_font_never_puts_cjk_first(self):
        info = configure_publication_fonts(lang="en", serif=True)
        assert info["pdf_fonttype"] == 42
        assert mpl.rcParams["ps.fonttype"] == 42
        assert mpl.rcParams["svg.fonttype"] == "none"
        assert mpl.rcParams["axes.unicode_minus"] is False
        primary = str(info["primary_font"]).lower()
        for cjk_kw in ("heiti", "songti", "pingfang", "simhei", "simsun", "noto sans cjk", "wqy"):
            assert cjk_kw not in primary, f"English AER font polluted by CJK font: {primary}"

    def test_chinese_font_has_verified_cjk_glyphs_when_available(self):
        info = configure_publication_fonts(lang="zh", serif=True)
        assert info["pdf_fonttype"] == 42
        if get_cjk_font() is not None and info["cjk_font"] is not None:
            ok, missing = check_cjk_glyph_coverage(
                str(info["cjk_font"]), "平行趋势检验回归系数标准误安慰剂"
            )
            assert ok, f"Missing CJK glyphs in {info['cjk_font']}: {missing}"


class TestJournalPresets:
    @pytest.mark.parametrize(
        "alias,expected",
        [
            ("aer", "aer"),
            ("AER", "aer"),
            ("经济研究", "jingji_yanjiu"),
            ("jingji_yanjiu", "jingji_yanjiu"),
            ("jjyj", "jingji_yanjiu"),
            ("JFE", "jf"),
            ("bw", "grayscale"),
        ],
    )
    def test_preset_aliases(self, alias: str, expected: str):
        spec = get_journal_preset(alias)
        assert spec.name == expected

    def test_unknown_preset_raises(self):
        with pytest.raises(ValueError, match="Unknown journal preset"):
            get_journal_preset("not_a_real_journal_xyz")

    def test_context_manager_restores_rcparams(self):
        orig_dpi = mpl.rcParams["figure.dpi"]
        mpl.rcParams["figure.dpi"] = 123
        with journal_style_context("aer") as spec:
            assert spec.name == "aer"
            assert mpl.rcParams["figure.dpi"] == 300
            assert mpl.rcParams["pdf.fonttype"] == 42
            assert mpl.rcParams["axes.spines.top"] is False
            assert mpl.rcParams["axes.spines.right"] is False
        assert mpl.rcParams["figure.dpi"] == 123
        mpl.rcParams["figure.dpi"] = orig_dpi

    def test_grayscale_and_aer_palettes_have_high_white_contrast(self):
        for name in ("aer", "jingji_yanjiu", "grayscale"):
            spec = JOURNAL_PRESETS[name]
            # Primary & secondary colors must be clearly legible on white
            assert luminance_contrast_ratio(spec.palette[0], "#FFFFFF") >= 4.5
            assert luminance_contrast_ratio(spec.grayscale_palette[0], "#FFFFFF") >= 10.0


class TestValidatorUnitFixes:
    def test_chinese_journal_width_is_inches_not_cm(self):
        v = PlotStyleValidator(journal=JournalStandard.CHINESE)
        # 14 cm = 5.51 in (single), 17 cm = 6.69 in (double)
        assert v.params["max_width_single"] == pytest.approx(5.51, abs=0.05)
        assert v.params["max_width_double"] == pytest.approx(6.69, abs=0.05)

        # 7.0 in exceeds double-column limit (6.69 in) -> ERROR
        issues_too_wide = v.validate_from_metadata(
            fig_size=(7.2, 4.0), dpi=300, font_family="Songti SC", font_size=10.5, label_size=9.5
        )
        assert any(i.severity == IssueSeverity.ERROR and i.category == "size" for i in issues_too_wide)

        # 5.5 in single-column figure -> 0 errors
        issues_ok = v.validate_from_metadata(
            fig_size=(5.5, 3.8), dpi=300, font_family="Songti SC", font_size=10.5, label_size=9.5
        )
        assert not any(i.severity == IssueSeverity.ERROR for i in issues_ok)

    def test_validate_grayscale_palette_flags_low_contrast(self):
        v = PlotStyleValidator(journal=JournalStandard.CHINESE)
        issues = v.validate_grayscale_palette(["#111111", "#EEEEEE"], min_bg_contrast=3.0)
        assert len(issues) == 1
        assert issues[0].category == "color"

    def test_save_publication_figure_all_formats(self, tmp_path):
        apply_journal_style("aer")
        fig, ax = plt.subplots(figsize=(5.5, 3.5))
        ax.plot([1, 2, 3], [0.1, 0.2, 0.3])
        paths = save_publication_figure(
            fig, tmp_path / "sample_fig", formats=("pdf", "svg", "png"), dpi=300
        )
        plt.close(fig)
        assert len(paths) == 3
        for p in paths:
            assert p.exists()
            assert p.stat().st_size > 500
