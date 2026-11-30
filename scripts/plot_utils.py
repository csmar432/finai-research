"""matplotlib 中文字体配置 helper。

P0 修复 2026-06-28：之前 plt.rcParams 只设 font.family="sans-serif"，
而 sans-serif 默认是 DejaVu Sans 等无中文支持的字体，
导致中文字符显示为方块。

本模块提供 setup_chinese_font()，自动探测系统可用中文字体并配置 matplotlib。

用法：
    from scripts.plot_utils import setup_chinese_font
    setup_chinese_font()  # 在 import pyplot 之前调用
    import matplotlib.pyplot as plt
"""

from __future__ import annotations

import matplotlib
import matplotlib.font_manager as fm

# 中文字体关键词（macOS / Linux / Windows 覆盖）
CJK_FONT_KEYWORDS = [
    "noto sans cjk",  # Linux (apt install fonts-noto-cjk)
    "source han sans",  # Cross-platform Adobe/Google
    "wqy",            # Linux (WenQuanYi)
    "ar pl",          # Linux (AR PL)
    "simhei",         # Windows
    "microsoft yahei",  # Windows
    "simsun",         # Windows
    "songti sc",      # macOS
    "songti tc",      # macOS
    "heiti sc",       # macOS
    "heiti tc",       # macOS
    "stheit",         # macOS
    "pingfang",       # macOS
    "hiragino sans gb",  # macOS
    "hiragino",       # macOS
    "arial unicode",  # 全平台 fallback
]

# 宋体 / 衬线中文字体关键词（《经济研究》等中文顶刊正文/图注规范）
CJK_SERIF_KEYWORDS = [
    "songti sc",
    "songti tc",
    "simsun",
    "noto serif cjk",
    "source han serif",
    "stsong",
    "stfangsong",
    "fangsong",
    "hiragino mincho",
    "ar pl uming",
    "fzqingke",
]

# 黑体 / 无衬线中文字体关键词（图表标签/标题清晰印刷）
CJK_SANS_KEYWORDS = [
    "noto sans cjk",
    "source han sans",
    "wqy",
    "simhei",
    "microsoft yahei",
    "pingfang",
    "hiragino sans gb",
    "heiti sc",
    "heiti tc",
    "stheit",
    "arial unicode",
]

LATIN_SERIF_CANDIDATES = [
    "Times New Roman",
    "Liberation Serif",
    "Nimbus Roman",
    "STIXGeneral",
    "DejaVu Serif",
]

LATIN_SANS_CANDIDATES = [
    "Arial",
    "Helvetica",
    "Liberation Sans",
    "DejaVu Sans",
]


def _find_font_by_keywords(keywords: list[str]) -> str | None:
    """在系统字体中找到第一个匹配关键词列表的字体名称。"""
    available = {f.name.lower(): f.name for f in fm.fontManager.ttflist}
    for kw in keywords:
        for name_lower, name_original in available.items():
            if kw in name_lower:
                return name_original
    return None


def _find_cjk_font() -> str | None:
    """在系统字体中找到第一个可用的中文字体名称。"""
    return _find_font_by_keywords(CJK_FONT_KEYWORDS)


def get_cjk_serif_font() -> str | None:
    """查询系统可用的宋体/衬线中文字体（《经济研究》规范优先）。"""
    return _find_font_by_keywords(CJK_SERIF_KEYWORDS)


def get_cjk_sans_font() -> str | None:
    """查询系统可用的黑体/无衬线中文字体。"""
    return _find_font_by_keywords(CJK_SANS_KEYWORDS)


def check_cjk_glyph_coverage(
    font_name: str,
    sample_text: str = "平行趋势检验回归系数标准误样本量安慰剂",
) -> tuple[bool, list[str]]:
    """检查指定字体是否完整覆盖给定中文字符，防止输出豆腐块（□□□）。

    使用 matplotlib 内置的 FT2Font，无额外依赖。
    """
    from matplotlib import ft2font

    font_path = None
    for f in fm.fontManager.ttflist:
        if f.name == font_name:
            font_path = f.fname
            break
    if not font_path:
        return False, list(sample_text)

    try:
        ft = ft2font.FT2Font(font_path)
        charmap = ft.get_charmap()
        missing = [ch for ch in sample_text if ord(ch) not in charmap]
        return (len(missing) == 0), missing
    except Exception:
        return False, list(sample_text)


def configure_publication_fonts(
    lang: str = "en",
    serif: bool = True,
    verbose: bool = False,
) -> dict[str, object]:
    """按论文语言（en / zh）配置期刊出版级字体，避免英文图误用中文字体或中文图出豆腐块。

    - 始终设置 `pdf.fonttype = 42`、`ps.fonttype = 42`（TrueType 嵌入，杜绝 Type 3 位图字体）
    - 始终设置 `axes.unicode_minus = False`
    - `lang="en"`（如 AER/JF/JFE）：拉丁字体优先，绝不把 CJK 字体排在前面
    - `lang="zh"`（如《经济研究》）：优先匹配带完整 CJK 字形覆盖的宋体/黑体，再回退拉丁字体
    """
    available_names = {f.name for f in fm.fontManager.ttflist}
    latin_pool = LATIN_SERIF_CANDIDATES if serif else LATIN_SANS_CANDIDATES
    latin_found = [f for f in latin_pool if f in available_names]
    if not latin_found:
        latin_found = ["DejaVu Serif" if serif else "DejaVu Sans"]

    cjk_font: str | None = None
    if lang.lower().startswith("zh"):
        preferred = get_cjk_serif_font() if serif else get_cjk_sans_font()
        fallback_cjk = get_cjk_sans_font() if serif else get_cjk_serif_font()
        for cand in (preferred, fallback_cjk, _find_cjk_font()):
            if cand:
                ok, _ = check_cjk_glyph_coverage(cand)
                if ok:
                    cjk_font = cand
                    break
        if cjk_font is None:
            cjk_font = preferred or fallback_cjk or _find_cjk_font()

    matplotlib.rcParams["pdf.fonttype"] = 42
    matplotlib.rcParams["ps.fonttype"] = 42
    matplotlib.rcParams["svg.fonttype"] = "none"
    matplotlib.rcParams["axes.unicode_minus"] = False

    if lang.lower().startswith("zh"):
        family_key = "font.serif" if serif else "font.sans-serif"
        font_stack = ([cjk_font] if cjk_font else []) + latin_found
        # 去重保序
        deduped = list(dict.fromkeys(font_stack))
        matplotlib.rcParams["font.family"] = "serif" if serif else "sans-serif"
        matplotlib.rcParams[family_key] = deduped
        # 同时为另一族补充 CJK 兜底，避免个别标签显式指定 sans-serif/serif 时出现豆腐块
        other_key = "font.sans-serif" if serif else "font.serif"
        other_cur = [f for f in matplotlib.rcParams.get(other_key, []) if f != cjk_font]
        if cjk_font:
            matplotlib.rcParams[other_key] = [cjk_font] + other_cur
        primary = deduped[0]
    else:
        family_key = "font.serif" if serif else "font.sans-serif"
        matplotlib.rcParams["font.family"] = "serif" if serif else "sans-serif"
        matplotlib.rcParams[family_key] = list(dict.fromkeys(latin_found))
        primary = latin_found[0]

    if verbose:
        print(
            f"[plot_utils] publication fonts configured: lang={lang}, "
            f"serif={serif}, primary={primary}, cjk={cjk_font}"
        )
    return {
        "lang": lang,
        "serif": serif,
        "primary_font": primary,
        "cjk_font": cjk_font,
        "pdf_fonttype": matplotlib.rcParams["pdf.fonttype"],
    }


def setup_chinese_font(verbose: bool = False) -> str | None:
    """配置 matplotlib 使用中文字体。

    应在 `import matplotlib.pyplot` 之前调用。

    Args:
        verbose: True 时打印找到的字体名称

    Returns:
        找到的字体名称，未找到返回 None
    """
    # 强制重建字体缓存（防止 fontManager 未扫描新装字体）。
    # S110 (try-except-pass): 字体缓存重建是 best-effort, 即使失败
    # 也不影响主流程 (会落到 _find_cjk_font 的文件搜索路径).
    try:
        fm._load_fontmanager(try_read_cache=False)
    except Exception:  # noqa: S110
        pass

    cjk_font = _find_cjk_font()
    if cjk_font is None:
        if verbose:
            print(
                "[plot_utils] ⚠️ 未找到系统中文字体。"
                " 中文字符可能显示为方块。"
                " macOS 安装 PingFang/Microsoft YaHei；"
                " Linux: apt install fonts-noto-cjk；"
                " Windows: 安装 SimHei 或 Microsoft YaHei。"
            )
        # 至少把 font.sans-serif 设为空，让 matplotlib 走 unicode fallback
        matplotlib.rcParams["font.sans-serif"] = []
        matplotlib.rcParams["axes.unicode_minus"] = False
        return None

    # 把中文字体放到 sans-serif 第一位
    current = list(matplotlib.rcParams.get("font.sans-serif", []))
    if cjk_font not in current:
        current = [cjk_font] + current
    matplotlib.rcParams["font.sans-serif"] = current
    matplotlib.rcParams["font.family"] = "sans-serif"
    matplotlib.rcParams["axes.unicode_minus"] = False  # 解决负号方块

    if verbose:
        print(f"[plot_utils] ✅ matplotlib 中文字体: {cjk_font}")
    return cjk_font


def get_cjk_font() -> str | None:
    """不修改配置，仅查询系统中文字体。"""
    return _find_cjk_font()
