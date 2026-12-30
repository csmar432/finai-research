#!/usr/bin/env python3
"""
FinAI Research Workflow · Unified CLI 入口

顶级动词 (``finai <verb>``):
  - init       : 初始化研究项目骨架 (TOPIC.md + empirical_package.json)
  - lab        : 一键实证实验室 (Panel Profile → Modern DID → Gold Tables → Studio v2 HTML)
  - audit      : 实证写稿前门控审计 (empirical_package.json + 可选稿件)
  - draft      : 论文草稿写作流水线 (动态支持全部 30+ 期刊模板)
  - review     : 稿件规范审计与评审
  - studio     : 启动 Unified Studio Hub HTTP 服务 (Live DAG + /empirical + /trace)
  - setup-ide  : 一键导入 36+ IDE / 扩展 / CLI / 桌面端 MCP 配置 (别名 harness)
  - doctor     : 环境与 API key 来源诊断
  - pipeline   : 兼容旧版流水线子命令
  - data       : 统一数据获取 (UniversalDataFetcher)
  - lit-review : 文献检索与综述导出 (literature_download)
  - health     : 系统健康检查
  - test       : 运行测试套件
  - version    : 显示版本信息
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any

_FALLBACK_VENUES: tuple[str, ...] = (
    "经济研究",
    "金融研究",
    "管理世界",
    "AER",
    "JF",
    "JFE",
    "RFS",
    "JAE",
)


def load_available_venues() -> list[str]:
    """Dynamically load all available journal venues from ``scripts.journal_template``."""
    try:
        from scripts.journal_template import get_all_templates

        templates = get_all_templates()
        if isinstance(templates, dict) and templates:
            return list(templates.keys())
    except Exception as exc:
        _ = exc
    return list(_FALLBACK_VENUES)


def _read_pyproject_version() -> str:
    """Read version from pyproject.toml (single source of truth)."""
    try:
        try:
            import tomllib
        except ImportError:
            try:
                import tomli as tomllib  # type: ignore[no-redef]
            except ImportError:
                tomllib = None  # type: ignore[assignment]

        if tomllib is not None:
            pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
            if pyproject.exists():
                with open(pyproject, "rb") as f:
                    data = tomllib.load(f)
                v = data.get("project", {}).get("version")
                if v:
                    return str(v)
    except Exception as exc:
        _ = exc

    try:
        pyproject = Path(__file__).resolve().parent.parent / "pyproject.toml"
        if pyproject.exists():
            text = pyproject.read_text(encoding="utf-8")
            m = re.search(r'^version\s*=\s*"([^"]+)"', text, re.MULTILINE)
            if m:
                return m.group(1)
    except Exception as exc:
        _ = exc

    try:
        from importlib.metadata import version as _v

        return _v("finai-research-workflow")
    except Exception as exc:
        _ = exc

    return "0.0.0+unknown"


_BANNER_VER_LINE = f"v{_read_pyproject_version()} · MIT License · 2026"
BANNER = f"""
╔══════════════════════════════════════════════════════════╗
║                                                          ║
║   FinAI Research Workflow · CLI                          ║
║   经济金融领域 AI 学术研究工作流                         ║
║                                                          ║
║   {_BANNER_VER_LINE:<55}║
║   43 MCP Servers · 63 Methods · 30+ Journal Templates    ║
║                                                          ║
╚══════════════════════════════════════════════════════════╝
"""


def build_parser() -> argparse.ArgumentParser:
    """Build the unified ``finai`` argument parser."""
    venues = load_available_venues()
    parser = argparse.ArgumentParser(
        prog="finai",
        description="FinAI Research Workflow · Unified CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "-V",
        "--version",
        action="version",
        version=f"FinAI Research Workflow v{_read_pyproject_version()}",
        help="显示版本号并退出",
    )
    subparsers = parser.add_subparsers(dest="command", help="子命令")

    # ── init ─────────────────────────────────────────────────
    p_init = subparsers.add_parser("init", help="初始化研究项目工作区")
    p_init.add_argument("--dir", default=".", help="项目目录（默认当前目录）")
    p_init.add_argument("--topic", default="", help="初始研究主题（写入 TOPIC.md）")
    p_init.add_argument(
        "--mode",
        default="core",
        choices=["gold", "core", "forum", "cross_section"],
        help="实证包模式",
    )
    p_init.add_argument(
        "--unit",
        default="firm",
        choices=["county", "city", "firm", "household", "right", "other"],
        help="观测单位",
    )

    # ── lab (flagship) ───────────────────────────────────────
    p_lab = subparsers.add_parser("lab", help="一键实证实验室 (Profile + DID + Studio v2)")
    p_lab.add_argument("--panel", default="", help="本地面板数据路径 (csv/parquet/dta/xlsx)")
    p_lab.add_argument("--topic", required=True, help="研究主题")
    p_lab.add_argument("--output-dir", default="./output/lab", help="输出目录")
    p_lab.add_argument("--mechanism", nargs="*", default=[], help="点名机制渠道列名")
    p_lab.add_argument("--explore", action="store_true", help="运行完整交错多估计量与高级稳健性")
    p_lab.add_argument("--allow-demo", action="store_true", help="显式允许演示模拟面板")
    p_lab.add_argument(
        "--method",
        default="auto",
        choices=["auto", "did", "iv", "rdd", "synthetic_did", "synthetic_control", "causal_ml"],
        help="因果识别方法路由 (CausalMethodRouter)",
    )
    p_lab.add_argument(
        "--style",
        default="jingji_yanjiu",
        choices=["jingji_yanjiu", "aer", "jfe"],
        help="出版图表样式",
    )
    p_lab.add_argument("--no-open", action="store_true", help="生成后不自动打开浏览器")

    # ── audit ────────────────────────────────────────────────
    p_audit = subparsers.add_parser("audit", help="审计 empirical_package.json 写稿前门控")
    p_audit.add_argument("package", help="empirical_package.json 路径")
    p_audit.add_argument("--manuscript", default="", help="可选论文稿件路径")

    # ── draft ────────────────────────────────────────────────
    p_draft = subparsers.add_parser("draft", help="论文草稿写作流水线")
    p_draft.add_argument("--topic", required=True, help="研究主题")
    p_draft.add_argument(
        "--venue",
        "--journal",
        dest="venue",
        default="经济研究",
        choices=venues,
        metavar="VENUE",
        help="目标期刊（支持全部 30+ 模板，如 经济研究 / JFE / AER）",
    )
    p_draft.add_argument("--language", choices=["zh", "en"], default="zh", help="输出语言")
    p_draft.add_argument("--output-dir", default="./output", help="输出目录")
    p_draft.add_argument("--use-hitl", action="store_true", help="启用人工确认检查点")
    p_draft.add_argument("--allow-mock", action="store_true", help="显式允许 Mock 模式")

    # ── review ───────────────────────────────────────────────
    p_review = subparsers.add_parser("review", help="稿件规范审计与可执行证伪审稿")
    p_review.add_argument(
        "--manuscript",
        "--draft",
        dest="manuscript",
        required=True,
        help="待审稿件路径 (.md/.tex)",
    )
    p_review.add_argument("--package", default="", help="可选 empirical_package.json 路径")
    p_review.add_argument(
        "--venue",
        default="经济研究",
        choices=venues,
        metavar="VENUE",
        help="目标期刊（支持全部 30+ 模板）",
    )
    p_review.add_argument(
        "--adversarial",
        action="store_true",
        help="启用 AdversarialRefereeAgent 执行证伪检验并输出 REFEREE_RESPONSE.md",
    )
    p_review.add_argument("--panel", default="", help="配合 --adversarial 的本地面板数据路径")
    p_review.add_argument("--output-dir", default="", help="配合 --adversarial 的输出目录")

    # ── novelty ──────────────────────────────────────────────
    p_novelty = subparsers.add_parser("novelty", help="5 元组结构化新颖性与文献饱和度定位 (StructuredNoveltyEngine)")
    p_novelty.add_argument("--topic", required=True, help="研究主题或假说")
    p_novelty.add_argument("--corpus", default="", help="可选本地候选文献 JSON/JSONL 文件")
    p_novelty.add_argument("--output-dir", default="./output/novelty", help="输出目录")
    p_novelty.add_argument("--max", type=int, default=20, help="在线检索最大文献数")
    p_novelty.add_argument("--offline", action="store_true", help="纯离线五元组分析（不访问外部文献 API）")
    p_novelty.add_argument("--json", dest="as_json", action="store_true", help="以 JSON 输出结构化结果")

    # ── studio ───────────────────────────────────────────────
    p_studio = subparsers.add_parser("studio", help="启动 Unified Studio Hub HTTP 服务")
    p_studio.add_argument(
        "target",
        nargs="?",
        default="",
        help="可选：empirical_explorer.html 路径或包含实证产物的目录",
    )
    p_studio.add_argument("--output-dir", default="./output", help="包含 empirical_explorer.html 的目录")
    p_studio.add_argument("--port", type=int, default=8502, help="监听端口")
    p_studio.add_argument("--no-open", action="store_true", help="不自动打开浏览器")

    # ── setup-ide (alias: harness) ───────────────────────────
    p_ide = subparsers.add_parser(
        "setup-ide",
        aliases=["harness"],
        help="一键导入 36+ IDE / 扩展 / CLI / 桌面端 Agent Harness 配置",
    )
    p_ide.add_argument(
        "--list",
        dest="list_harnesses",
        action="store_true",
        help="列出所有支持的 IDE / 扩展 / CLI / 桌面端 Harness",
    )
    p_ide.add_argument(
        "--category",
        default=None,
        choices=["ide", "extension", "cli", "desktop"],
        help="按类别筛选 Harness: ide | extension | cli | desktop",
    )
    p_ide.add_argument(
        "--target",
        default="all",
        help="目标 IDE/Harness 名称、别名或逗号分隔列表（或 all；使用 --list 查看全部 36+ 平台）",
    )
    p_ide.add_argument(
        "--profile",
        default="academic",
        choices=["minimal", "academic", "quant", "full"],
        help="MCP 服务器配置档位（默认 academic）",
    )
    mode_group = p_ide.add_mutually_exclusive_group()
    mode_group.add_argument(
        "--apply",
        action="store_true",
        help="实际写入配置文件（安全合并现有 MCP 并自动生成 .bak 备份）",
    )
    mode_group.add_argument(
        "--dry-run",
        action="store_true",
        help="仅预览变更，不写入磁盘（默认行为）",
    )
    p_ide.add_argument(
        "--detect",
        action="store_true",
        help="仅检测本机已安装的 IDE / Agent Harness",
    )
    p_ide.add_argument(
        "--guide",
        action="store_true",
        help="输出可复制粘贴的 Markdown 配置指南",
    )
    p_ide.add_argument(
        "--scope",
        default="default",
        choices=["default", "workspace", "user"],
        help="配置写入作用域（默认按各 IDE 规范自动选择）",
    )
    p_ide.add_argument(
        "--project-root",
        default="",
        help="项目根目录路径（默认当前 FinAI 仓库根目录）",
    )
    p_ide.add_argument(
        "--home-dir",
        default="",
        help="用户主目录覆盖路径（主要用于测试或容器环境）",
    )
    p_ide.add_argument(
        "--no-backup",
        action="store_true",
        help="覆盖写入时不生成 .bak 备份",
    )
    p_ide.add_argument(
        "--write-rules",
        action="store_true",
        help="同步写入缺失的规则模板（如 Windsurf .windsurfrules）",
    )
    p_ide.add_argument(
        "--json",
        dest="as_json",
        action="store_true",
        help="以 JSON 格式输出结果",
    )

    # ── doctor ───────────────────────────────────────────────
    subparsers.add_parser("doctor", help="诊断环境、.env 与 API key 来源")

    # ── pipeline (legacy, fixed arg forwarding) ──────────────
    p_pipeline = subparsers.add_parser("pipeline", help="启动研究流水线")
    p_pipeline.add_argument("--topic", default="", help="研究主题（--interactive 模式下可省略）")
    p_pipeline.add_argument(
        "--venue",
        "--journal",
        dest="venue",
        default="经济研究",
        choices=venues,
        metavar="VENUE",
        help="目标期刊（支持全部 30+ 模板）",
    )
    p_pipeline.add_argument("--language", choices=["zh", "en"], default="zh", help="输出语言")
    p_pipeline.add_argument("--output-dir", default="./output", help="输出目录")
    p_pipeline.add_argument("--max-iter", type=int, default=None, help="最大迭代次数")
    p_pipeline.add_argument("--langgraph", action="store_true", help="使用 LangGraph 编排")
    p_pipeline.add_argument("--use-hitl", action="store_true", help="启用人工确认检查点")
    p_pipeline.add_argument("--hitl-stages", type=str, default=None, help="逗号分隔 HITL 阶段")
    p_pipeline.add_argument("--novelty-check", action="store_true", help="强制做新颖性检查")
    p_pipeline.add_argument("--skip-health", action="store_true", help="跳过启动健康检查")
    p_pipeline.add_argument("--interactive", action="store_true", help="交互模式")
    p_pipeline.add_argument("--strict-llm", action="store_true", help="无 LLM 时直接退出码 4")
    p_pipeline.add_argument("--allow-mock", action="store_true", help="明确授权 Mock 模式")

    # ── test ─────────────────────────────────────────────────
    p_test = subparsers.add_parser("test", help="跑测试")
    p_test.add_argument("-x", "--exitfirst", action="store_true", help="遇错即停")
    p_test.add_argument("-k", "--keyword", help="只跑匹配的测试")
    p_test.add_argument("--cov", action="store_true", help="显示覆盖率")

    # ── health ───────────────────────────────────────────────
    subparsers.add_parser("health", help="系统健康检查")

    # ── data ─────────────────────────────────────────────────
    p_data = subparsers.add_parser("data", help="数据获取 (UniversalDataFetcher)")
    p_data.add_argument("--ticker", default="000001.SZ", help="股票/实体代码")
    p_data.add_argument(
        "--type",
        choices=["quote", "financial", "macro", "patent"],
        default="financial",
        help="数据类型",
    )
    p_data.add_argument("--start", default="2020-01-01", help="开始日期")
    p_data.add_argument("--end", default="2024-12-31", help="结束日期")
    p_data.add_argument("--output", default="", help="可选导出文件路径 (.csv/.json)")

    # ── lit-review ───────────────────────────────────────────
    p_lit = subparsers.add_parser("lit-review", help="文献检索与综述导出")
    p_lit.add_argument("--topic", required=True, help="研究主题")
    p_lit.add_argument("--max", type=int, default=20, help="最多返回几篇")
    p_lit.add_argument("--source", default="semantic,openalex,arxiv", help="文献源（逗号分隔）")
    p_lit.add_argument("--output", default="./output/lit-review.md", help="输出 Markdown 路径")

    # ── version ──────────────────────────────────────────────
    subparsers.add_parser("version", help="显示版本")

    return parser


def main(argv: list[str] | None = None) -> int:
    """主入口：自动路由到子命令。"""
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "as_json", False):
        print(BANNER)

    if args.command is None:
        return version_cmd(None)

    commands = {
        "init": init_cmd,
        "lab": lab_cmd,
        "audit": audit_cmd,
        "draft": draft_cmd,
        "review": review_cmd,
        "novelty": novelty_cmd,
        "studio": studio_cmd,
        "setup-ide": setup_ide_cmd,
        "harness": setup_ide_cmd,
        "doctor": lambda _a: doctor_cmd([]),
        "pipeline": pipeline_cmd,
        "test": test_cmd,
        "health": health_cmd,
        "data": data_cmd,
        "lit-review": lit_review_cmd,
        "version": version_cmd,
    }
    handler = commands.get(args.command)
    if handler is None:
        parser.print_help()
        return 1
    return handler(args)


def init_cmd(args: Any) -> int:
    """初始化研究工作区：写入 TOPIC.md 与 empirical_package.json 骨架。"""
    from scripts.core.empirical_package import empty_package

    root = Path(getattr(args, "dir", ".") or ".").resolve()
    root.mkdir(parents=True, exist_ok=True)
    topic = str(getattr(args, "topic", "") or "").strip()
    mode = str(getattr(args, "mode", "core") or "core")
    unit = str(getattr(args, "unit", "firm") or "firm")

    topic_file = root / "TOPIC.md"
    if not topic_file.exists():
        topic_file.write_text(
            f"# Research Topic\n\n{topic or 'Describe your research topic here.'}\n",
            encoding="utf-8",
        )

    out_dir = root / "output"
    out_dir.mkdir(parents=True, exist_ok=True)
    pkg_path = out_dir / "empirical_package.json"
    if not pkg_path.exists():
        pkg = empty_package(mode=mode, unit=unit)
        if topic:
            pkg["topic"] = topic
        pkg_path.write_text(json.dumps(pkg, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"✅ Workspace initialized at {root}")
    print(f"   - Topic:   {topic_file}")
    print(f"   - Package: {pkg_path} (mode={mode}, unit={unit})")
    return 0


def lab_cmd(args: Any) -> int:
    """Flagship ``finai lab``: Panel Profile → Modern DID → Gold Tables → Studio v2 HTML."""
    from scripts.core.empirical_explore import load_panel_redundant
    from scripts.core.panel_profiler import profile_panel
    from scripts.research_framework.enhanced_pipeline import EnhancedPipeline

    topic = str(args.topic).strip()
    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    panel_path = str(getattr(args, "panel", "") or "").strip() or None
    explore = bool(getattr(args, "explore", False))
    allow_demo = bool(getattr(args, "allow_demo", False))
    mechanism = list(getattr(args, "mechanism", None) or [])
    method = str(getattr(args, "method", "auto") or "auto")
    style = str(getattr(args, "style", "jingji_yanjiu") or "jingji_yanjiu")
    no_open = bool(getattr(args, "no_open", False))

    print(f"🔬 FinAI Empirical Lab · {topic}")
    if panel_path:
        loaded = load_panel_redundant(topic=topic, panel_path=panel_path)
        if loaded.ok and loaded.df is not None:
            prof = profile_panel(loaded.df)
            print(prof.to_markdown())
            (output_dir / "panel_profile.json").write_text(
                json.dumps(prof.to_dict(), ensure_ascii=False, indent=2, default=str),
                encoding="utf-8",
            )
        else:
            print(f"⚠️  Panel load warning: {loaded.error or 'empty'}", file=sys.stderr)

    pipeline = EnhancedPipeline(
        topic=topic,
        output_dir=output_dir,
        enable_hitl=False,
        enable_validation_gates=False,
        enable_latex_lint=False,
        enable_latex_diff=False,
        enable_pdf_vision=False,
        explore=explore,
        allow_demo=allow_demo,
        panel_path=panel_path,
        mechanism_vars=mechanism,
        method=method,
    )

    df = pipeline.step1_load_data()
    if df is None or df.empty:
        print("❌ No usable panel loaded. Provide --panel <file> or pass --allow-demo.", file=sys.stderr)
        return 2

    if pipeline.ctx.panel_profile and not (output_dir / "panel_profile.json").exists():
        (output_dir / "panel_profile.json").write_text(
            json.dumps(pipeline.ctx.panel_profile, ensure_ascii=False, indent=2, default=str),
            encoding="utf-8",
        )

    pipeline.step2_modern_did()
    pipeline.step2b_gold_tables()
    pipeline.step3_robustness()
    pkg_path = pipeline._write_empirical_package()
    fig_summary = pipeline.step3b_generate_figures(style=style)
    pkg_path = pipeline._write_empirical_package() or pkg_path

    explorer_html = fig_summary.get("explorer_html")
    print("\n✅ Empirical Lab Run Complete:")
    print(f"   - Output dir : {output_dir}")
    print(f"   - Package    : {pkg_path}")
    print(f"   - Studio v2  : {explorer_html}")
    if explorer_html and not no_open:
        webbrowser.open(Path(explorer_html).resolve().as_uri())
    return 0


def lab_cmd_entry(argv: list[str] | None = None) -> int:
    """Standalone ``finai-lab`` entry point."""
    parser = build_parser()
    args = parser.parse_args(["lab", *(argv if argv is not None else sys.argv[1:])])
    return lab_cmd(args)


def audit_cmd(args: Any) -> int:
    """Audit ``empirical_package.json`` (and optional manuscript) via write-gate."""
    from scripts.core.empirical_package import check_empirical_package

    pkg_file = Path(args.package)
    if not pkg_file.is_file():
        print(f"❌ Package not found: {pkg_file}", file=sys.stderr)
        return 2

    manuscript_text: str | None = None
    ms_path = str(getattr(args, "manuscript", "") or "").strip()
    if ms_path:
        p = Path(ms_path)
        if not p.is_file():
            print(f"❌ Manuscript not found: {p}", file=sys.stderr)
            return 2
        manuscript_text = p.read_text(encoding="utf-8")

    report = check_empirical_package(
        package_path=pkg_file,
        manuscript=manuscript_text,
    )
    print(report.summary_message)
    for finding in report.findings:
        print(f"  [{finding.severity}] {finding.code}: {finding.message}")
    return 0 if report.passed else 1


def audit_cmd_entry(argv: list[str] | None = None) -> int:
    """Standalone ``finai-audit`` entry point."""
    parser = build_parser()
    args = parser.parse_args(["audit", *(argv if argv is not None else sys.argv[1:])])
    return audit_cmd(args)


def draft_cmd(args: Any) -> int:
    """Delegate ``finai draft`` to ``pipeline_cmd_wrapper`` with full argument forwarding."""
    forwarded = [
        "--topic", args.topic,
        "--venue", getattr(args, "venue", "经济研究"),
        "--language", getattr(args, "language", "zh"),
        "--output-dir", getattr(args, "output_dir", "./output"),
    ]
    if getattr(args, "use_hitl", False):
        forwarded.append("--use-hitl")
    if getattr(args, "allow_mock", False):
        forwarded.append("--allow-mock")
    return pipeline_cmd_wrapper(forwarded)


def review_cmd(args: Any) -> int:
    """Audit manuscript against FinAI journal standards and optional AdversarialRefereeAgent."""
    from scripts.core.empirical_package import audit_manuscript, load_package

    ms_path = Path(args.manuscript)
    if not ms_path.is_file():
        print(f"❌ Manuscript not found: {ms_path}", file=sys.stderr)
        return 2
    try:
        text = ms_path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"❌ Failed to read manuscript {ms_path}: {exc}", file=sys.stderr)
        return 2

    pkg = None
    pkg_path = str(getattr(args, "package", "") or "").strip()
    if pkg_path:
        p = Path(pkg_path)
        if not p.is_file():
            print(f"❌ Package not found: {p}", file=sys.stderr)
            return 2
        try:
            pkg = load_package(p)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            print(f"❌ Invalid empirical_package.json ({p}): {exc}", file=sys.stderr)
            return 2

    venue = str(getattr(args, "venue", "经济研究") or "经济研究")
    findings = audit_manuscript(text, pkg)
    errors = [f for f in findings if f.severity == "error"]
    print(f"📝 Manuscript Review ({ms_path.name}, venue={venue}):")
    if not findings:
        print("  ✅ No manuscript audit findings.")
    else:
        for f in findings:
            print(f"  [{f.severity}] {f.code}: {f.message}")

    adv_broken = False
    if getattr(args, "adversarial", False):
        panel_str = str(getattr(args, "panel", "") or "").strip()
        if not panel_str:
            print("❌ --adversarial requires --panel <path> to execute falsification checks.", file=sys.stderr)
            return 2
        panel_file = Path(panel_str)
        if not panel_file.is_file():
            print(f"❌ Panel file not found: {panel_file}", file=sys.stderr)
            return 2

        from scripts.core.adversarial_referee import (
            AdversarialRefereeAgent,
            RefereeResponseBuilder,
        )
        from scripts.core.empirical_explore import load_panel_redundant

        topic_hint = str((pkg or {}).get("topic") or ms_path.stem)
        loaded = load_panel_redundant(topic=topic_hint, panel_path=str(panel_file))
        if not loaded.ok or loaded.df is None or loaded.df.empty:
            print(f"❌ Failed to load panel {panel_file}: {loaded.error or 'empty'}", file=sys.stderr)
            return 2

        out_dir_raw = str(getattr(args, "output_dir", "") or "").strip()
        out_dir = Path(out_dir_raw) if out_dir_raw else ms_path.parent
        agent = AdversarialRefereeAgent()
        adv_report = agent.run(loaded.df, pkg)
        artifacts = RefereeResponseBuilder().write_artifacts(adv_report, out_dir)
        print(f"\n🛡️ Adversarial Referee #2 Verdict: {adv_report.verdict}")
        print(
            f"   - Attacks executed: {len(adv_report.attacks_run)} "
            f"(survived={len(adv_report.survived_attacks)}, "
            f"fragile={len(adv_report.fragile_attacks)}, "
            f"broken={len(adv_report.breaking_attacks)})"
        )
        print(f"   - Response letter : {artifacts['markdown']}")
        print(f"   - LaTeX table     : {artifacts['latex_table']}")
        print(f"   - JSON report     : {artifacts['json']}")
        if adv_report.verdict == "BROKEN":
            adv_broken = True

    return 1 if (errors or adv_broken) else 0


def novelty_cmd(args: Any) -> int:
    """5-Tuple ``(T, Y, I, S, K)`` structured novelty & positioning check."""
    from scripts.core.novelty_engine import StructuredNoveltyEngine

    topic = str(getattr(args, "topic", "") or "").strip()
    if not topic:
        print("❌ --topic is required.", file=sys.stderr)
        return 2

    corpus_str = str(getattr(args, "corpus", "") or "").strip()
    out_dir = Path(getattr(args, "output_dir", "./output/novelty") or "./output/novelty")
    limit = max(1, int(getattr(args, "max", 20) or 20))
    offline = bool(getattr(args, "offline", False))
    as_json = bool(getattr(args, "as_json", False))

    papers: list[dict[str, Any]] = []
    if corpus_str:
        cpath = Path(corpus_str)
        if not cpath.is_file():
            print(f"❌ Corpus file not found: {cpath}", file=sys.stderr)
            return 2
        try:
            raw_text = cpath.read_text(encoding="utf-8")
            if cpath.suffix.lower() == ".jsonl":
                papers = [json.loads(line) for line in raw_text.splitlines() if line.strip()]
            else:
                parsed = json.loads(raw_text)
                if isinstance(parsed, list):
                    papers = [x for x in parsed if isinstance(x, dict)]
                elif isinstance(parsed, dict):
                    items = parsed.get("papers") or parsed.get("results") or parsed.get("data") or []
                    if not isinstance(items, list):
                        raise ValueError("Expected list under 'papers'/'results'/'data'")
                    papers = [x for x in items if isinstance(x, dict)]
                else:
                    raise ValueError("Expected JSON array or object")
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            print(f"❌ Invalid corpus file ({cpath}): {exc}", file=sys.stderr)
            return 2
    elif not offline and not os.environ.get("PYTEST_CURRENT_TEST"):
        try:
            from scripts import literature_download as ld

            for fn_name in ("search_openalex", "search_semantic"):
                fn = getattr(ld, fn_name, None)
                if callable(fn):
                    hits = fn(topic, limit=limit)
                    if isinstance(hits, list):
                        papers.extend(h for h in hits if isinstance(h, dict))
        except Exception as exc:
            _ = exc

    engine = StructuredNoveltyEngine()
    report = engine.analyze(topic, papers)
    artifacts = engine.export_artifacts(report, out_dir)

    if as_json:
        payload = report.to_dict()
        payload["artifacts"] = {k: str(v) for k, v in artifacts.items()}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"🧭 Structured Novelty Analysis · {topic}")
    print(f"   - Regime             : {report.regime}")
    print(f"   - (T,Y,I,S) Overlap  : {report.tyis_overlap:.3f}")
    print(f"   - Overall Saturation : {report.overall_saturation:.3f}")
    print(f"   - Corpus Evaluated   : {report.corpus_size} papers")
    print(f"   - Matrix JSON        : {artifacts['novelty_matrix_json']}")
    print(f"   - Positioning Report : {artifacts['novelty_positioning_md']}")
    return 0


def studio_cmd(args: Any) -> int:
    """Start Unified Studio Hub HTTP server."""
    from scripts.workflow_viz_server import main as viz_main

    raw_target = str(getattr(args, "target", "") or "").strip()
    if raw_target:
        tp = Path(raw_target)
        out_dir = tp.parent if (tp.is_file() or tp.suffix.lower() in (".html", ".htm", ".json")) else tp
    else:
        out_dir = Path(str(getattr(args, "output_dir", "./output") or "./output"))

    cli_args = [
        "--output-dir", str(out_dir),
        "--port", str(getattr(args, "port", 8502)),
    ]
    if getattr(args, "no_open", False):
        cli_args.append("--no-browser")
    rc = viz_main(cli_args)
    return int(rc) if isinstance(rc, int) else 0


def studio_cmd_entry(argv: list[str] | None = None) -> int:
    """Standalone ``finai-studio`` entry point."""
    parser = build_parser()
    args = parser.parse_args(["studio", *(argv if argv is not None else sys.argv[1:])])
    return studio_cmd(args)


def pipeline_cmd_wrapper(argv: list[str] | None = None) -> int:
    """``finai-pipeline`` 入口：解析 ``--topic`` 等参数并启动流水线。"""
    venues = load_available_venues()
    parser = argparse.ArgumentParser(
        prog="finai-pipeline",
        description="FinAI Research Workflow · 流水线入口（PyPI wheel 推荐调用）",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "示例:\n"
            "  finai-pipeline --topic '碳排放权交易与企业绿色创新'\n"
            "  finai-pipeline --topic 'CBAM 信息类型与高碳企业市场重估' --venue JFE\n"
            "  finai-pipeline --help\n"
        ),
    )
    parser.add_argument("--topic", help="研究主题")
    parser.add_argument(
        "--venue",
        "--journal",
        dest="venue",
        default="经济研究",
        choices=venues,
        metavar="VENUE",
        help="目标期刊（动态加载自 journal_template.py）",
    )
    parser.add_argument("--max-iter", type=int, default=None, help="单阶段 Agent 最大迭代次数")
    parser.add_argument("--langgraph", action="store_true", help="使用 LangGraph 编排")
    parser.add_argument("--use-hitl", action="store_true", help="启用人工干预检查点")
    parser.add_argument("--hitl-stages", type=str, default=None, help="逗号分隔 HITL 阶段")
    parser.add_argument("--language", choices=["zh", "en"], default="zh", help="输出语言")
    parser.add_argument("--output-dir", default="./output", help="输出目录")
    parser.add_argument("--novelty-check", action="store_true", help="强制做新颖性检查")
    parser.add_argument("--skip-health", action="store_true", help="跳过启动时的健康检查")
    parser.add_argument("--interactive", action="store_true", help="交互模式")
    parser.add_argument("--strict-llm", action="store_true", help="无 LLM 时直接退出码 4")
    parser.add_argument("--allow-mock", action="store_true", help="明确授权 Mock 模式")

    args = parser.parse_args(argv)

    if not args.topic and not args.interactive:
        print("🚀 FinAI Research Workflow · 流水线")
        print()
        print("ℹ️  用法：finai-pipeline --topic '<研究主题>'")
        print()
        print("示例：")
        print("  finai-pipeline --topic '碳排放权交易与企业绿色创新'")
        print("  finai-pipeline --topic 'CBAM 信息类型与高碳企业市场重估' --venue JFE")
        print()
        print("💡 首次使用请先运行 `finai-doctor` 检查环境。")
        return 0

    try:
        from scripts.agent_pipeline import main as pipeline_main
    except ImportError as exc:  # pragma: no cover
        print(f"❌ 无法导入 scripts.agent_pipeline: {exc}", file=sys.stderr)
        print("   请确认 finai-research-workflow 已正确安装。", file=sys.stderr)
        return 2

    forwarded = [
        "--topic", args.topic or "",
        "--venue", args.venue,
        "--language", args.language,
        "--output-dir", args.output_dir,
    ]
    if args.max_iter is not None:
        forwarded.extend(["--max-iter", str(args.max_iter)])
    if args.langgraph:
        forwarded.append("--langgraph")
    if args.use_hitl:
        forwarded.append("--use-hitl")
    if args.hitl_stages:
        forwarded.extend(["--hitl-stages", args.hitl_stages])
    if args.novelty_check:
        forwarded.append("--novelty-check")
    if args.skip_health:
        forwarded.append("--skip-health")
    if args.interactive:
        forwarded.append("--interactive")
    if args.strict_llm:
        forwarded.append("--strict-llm")
    if args.allow_mock:
        forwarded.append("--allow-mock")

    return pipeline_main(forwarded)


def pipeline_cmd(args: Any) -> int:
    """启动研究流水线（正确转发子命令参数至 ``pipeline_cmd_wrapper``）。"""
    venue = getattr(args, "venue", None) or getattr(args, "journal", None) or "经济研究"
    forwarded = [
        "--topic", str(getattr(args, "topic", "") or ""),
        "--venue", str(venue),
        "--language", str(getattr(args, "language", "zh") or "zh"),
        "--output-dir", str(getattr(args, "output_dir", "./output") or "./output"),
    ]
    for flag in ("langgraph", "use_hitl", "novelty_check", "skip_health", "interactive", "strict_llm", "allow_mock"):
        if getattr(args, flag, False):
            forwarded.append("--" + flag.replace("_", "-"))
    if getattr(args, "hitl_stages", None):
        forwarded.extend(["--hitl-stages", str(args.hitl_stages)])
    if getattr(args, "max_iter", None) is not None:
        forwarded.extend(["--max-iter", str(args.max_iter)])
    return pipeline_cmd_wrapper(forwarded)


def test_cmd(args: Any = None) -> int:
    """跑测试。兼容 ``finai test`` 与独立 ``finai-test``（含 ``--help``）。"""
    if args is None or isinstance(args, list):
        p = argparse.ArgumentParser(prog="finai-test", description="运行 FinAI 测试套件")
        p.add_argument("-x", "--exitfirst", action="store_true", help="遇错即停")
        p.add_argument("-k", "--keyword", help="只跑匹配的测试")
        p.add_argument("--cov", action="store_true", help="显示覆盖率")
        args = p.parse_args(args)

    from scripts.core.paths import resolve_project_root

    pkg_root = Path(__file__).resolve().parent.parent
    root = resolve_project_root()
    tests_dir = root / "tests"
    if not tests_dir.exists() and (pkg_root / "tests").exists():
        tests_dir = pkg_root / "tests"
    tests_target = str(tests_dir) if tests_dir.exists() else "tests/"

    print("🧪 跑测试套件")
    cmd = [sys.executable, "-m", "pytest", tests_target]
    if args and getattr(args, "exitfirst", False):
        cmd.append("-x")
    if args and getattr(args, "keyword", None):
        cmd.extend(["-k", args.keyword])
    if args and getattr(args, "cov", False):
        cmd.extend(["--cov=scripts", "--cov-report=term-missing"])
    cmd.extend(["-v", "--tb=short"])
    print(f"   命令: {' '.join(cmd)}")
    try:
        return subprocess.call(cmd)
    except OSError as exc:
        print(f"❌ 启动 pytest 失败: {exc}", file=sys.stderr)
        return 1


def health_cmd(args: Any = None) -> int:
    """健康检查。兼容 ``finai health`` 与独立 ``finai-health``（含 ``--help`` 及任意工作区目录）。"""
    if args is None or isinstance(args, list):
        p = argparse.ArgumentParser(prog="finai-health", description="FinAI 系统健康检查")
        p.parse_args(args)

    from scripts.core.paths import find_env_file, resolve_project_root

    pkg_root = Path(__file__).resolve().parent.parent
    root = resolve_project_root()

    def _has(rel: str) -> tuple[str, bool]:
        for base in (root, pkg_root):
            cand = base / rel
            if cand.exists():
                return str(cand), True
        return str(root / rel), False

    scripts_t, scripts_ok = _has("scripts")
    tests_t, tests_ok = _has("tests")
    skills_t, skills_ok = _has("knowledge/skills")
    mcp_t, mcp_ok = _has("mcp_servers")
    pyproject_t, pyproject_ok = _has("pyproject.toml")
    env_found = (
        find_env_file(".env")
        or find_env_file(".env.local")
        or ((root / ".env.example") if (root / ".env.example").exists() else None)
        or ((pkg_root / ".env.example") if (pkg_root / ".env.example").exists() else None)
    )

    print("🔍 系统健康检查")
    print()
    checks = [
        ("Python 版本", "3.10+", sys.version_info >= (3, 10)),
        ("scripts/ 目录", scripts_t, scripts_ok),
        ("tests/ 目录", tests_t, tests_ok),
        ("knowledge/skills/", skills_t, skills_ok),
        ("mcp_servers/", mcp_t, mcp_ok),
        (".env 文件", str(env_found) if env_found else "./.env", env_found is not None),
        ("pyproject.toml", pyproject_t, pyproject_ok),
    ]
    ok = 0
    for name, target, passed in checks:
        icon = "✅" if passed else "❌"
        print(f"  {icon}  {name:30s} {target}")
        if passed:
            ok += 1
    print()
    print(f"  汇总: {ok}/{len(checks)} 项通过")
    return 0 if ok == len(checks) else 1


def data_cmd(args: Any = None) -> int:
    """统一数据获取命令 — 调用 ``UniversalDataFetcher``（非打印桩）。"""
    if args is None or isinstance(args, list):
        parser = argparse.ArgumentParser(prog="finai-data", description="FinAI 统一数据获取")
        parser.add_argument("--ticker", default="000001.SZ")
        parser.add_argument("--type", choices=["quote", "financial", "macro", "patent"], default="financial")
        parser.add_argument("--start", default="2020-01-01")
        parser.add_argument("--end", default="2024-12-31")
        parser.add_argument("--output", default="")
        args = parser.parse_args(args)

    start_raw = str(getattr(args, "start", "2020-01-01") or "").strip()
    end_raw = str(getattr(args, "end", "2024-12-31") or "").strip()
    date_re = re.compile(r"^(\d{4})(?:-(0[1-9]|1[0-2])-(0[1-9]|[12]\d|3[01]))?$")
    m_start = date_re.match(start_raw)
    m_end = date_re.match(end_raw)
    if not m_start or not m_end:
        print(
            f"❌ 无效日期参数 (--start={start_raw!r}, --end={end_raw!r})，请使用 YYYY-MM-DD 或 YYYY 格式。",
            file=sys.stderr,
        )
        return 2
    start_yr = int(m_start.group(1))
    end_yr = int(m_end.group(1))
    if start_yr > end_yr:
        print(f"❌ 起始年份 ({start_yr}) 不能晚于结束年份 ({end_yr})。", file=sys.stderr)
        return 2

    from scripts.universal_data_fetcher import UniversalDataFetcher

    data_type_map = {
        "financial": "a_stock_financial",
        "quote": "a_stock_financial",
        "macro": "macro",
        "patent": "patent",
    }
    req_type = data_type_map.get(getattr(args, "type", "financial"), "a_stock_financial")
    ticker = getattr(args, "ticker", "000001.SZ") or "000001.SZ"

    fetcher = UniversalDataFetcher()
    try:
        res = fetcher.fetch(
            req_type,
            ts_code=ticker,
            stock=ticker,
            years=[start_yr, end_yr],
            start_date=start_raw,
            end_date=end_raw,
        )
    except Exception as exc:
        print(f"❌ 数据获取失败 ({req_type}, {ticker}): {exc}", file=sys.stderr)
        return 1

    print(f"📊 数据获取完成: type={req_type}, source={getattr(res, 'source', 'unknown')}")
    print(f"   Provenance: {getattr(res, 'provenance', '')}")
    data = getattr(res, "data", None)
    if data is not None and hasattr(data, "shape"):
        print(f"   Shape: {data.shape}")
        out_path = str(getattr(args, "output", "") or "").strip()
        if out_path:
            p = Path(out_path)
            p.parent.mkdir(parents=True, exist_ok=True)
            if p.suffix.lower() == ".json":
                data.to_json(p, orient="records", force_ascii=False, indent=2)
            else:
                data.to_csv(p, index=False)
            print(f"   Saved: {p}")
        return 0
    err_detail = getattr(res, "error", "")
    if err_detail:
        print(f"   Error: {err_detail}", file=sys.stderr)
    print("⚠️  未返回有效数据框（可能受网络/本地数据根目录配置限制）。", file=sys.stderr)
    return 1


def lit_review_cmd(args: Any = None) -> int:
    """文献检索与综述导出 — 调用 ``scripts.literature_download``（非打印桩）。"""
    if args is None or isinstance(args, list):
        parser = argparse.ArgumentParser(prog="finai-lit-review", description="FinAI 文献检索与综述")
        parser.add_argument("--topic", required=True)
        parser.add_argument("--max", type=int, default=20)
        parser.add_argument("--source", default="semantic,openalex,arxiv")
        parser.add_argument("--output", default="./output/lit-review.md")
        args = parser.parse_args(args)

    from scripts import literature_download as ld

    topic = str(args.topic).strip()
    limit = max(1, int(getattr(args, "max", 20) or 20))
    sources = [s.strip().lower() for s in str(getattr(args, "source", "semantic,openalex,arxiv")).split(",") if s.strip()]
    out_path = Path(getattr(args, "output", "./output/lit-review.md") or "./output/lit-review.md")

    valid_sources = {"semantic", "openalex", "arxiv"}
    unknown_sources = [s for s in sources if s not in valid_sources]
    if not sources or unknown_sources:
        print(
            f"❌ 未知或无效文献源: {', '.join(unknown_sources) or '(空)'}。支持: semantic, openalex, arxiv",
            file=sys.stderr,
        )
        return 2

    records: list[Any] = []
    errors: list[str] = []
    search_fns = {
        "semantic": getattr(ld, "search_semantic", None),
        "openalex": getattr(ld, "search_openalex", None),
        "arxiv": getattr(ld, "search_arxiv", None),
    }
    for src in sources:
        fn = search_fns.get(src)
        if not callable(fn):
            continue
        try:
            hits = fn(topic, max_results=limit) if src == "arxiv" else fn(topic, limit=limit)
            if isinstance(hits, list):
                records.extend(hits)
        except Exception as exc:
            errors.append(f"{src}: {exc}")

    # Deduplicate by normalized title
    seen: set[str] = set()
    unique: list[Any] = []
    for rec in records:
        title = str(getattr(rec, "title", "") if not isinstance(rec, dict) else rec.get("title", "")).strip()
        key = title.lower()
        if title and key not in seen:
            seen.add(key)
            unique.append(rec)
    unique = unique[:limit]

    lines = [
        f"# Literature Review: {topic}",
        "",
        f"- Sources queried: {', '.join(sources)}",
        f"- Unique papers collected: {len(unique)}",
        "",
        "| # | Year | Title | Venue | Citations | DOI / ArXiv |",
        "|---|---:|---|---|---:|---|",
    ]
    for idx, rec in enumerate(unique, 1):
        if isinstance(rec, dict):
            pub = str(rec.get("published") or "").strip()
            yr = rec.get("year") or (pub[:4] if len(pub) >= 4 else "")
            ttl = str(rec.get("title") or "").replace("|", " ")
            raw_venue = str(rec.get("venue") or rec.get("source") or "").strip()
            if not raw_venue and (pub or rec.get("categories")):
                raw_venue = "arXiv"
            ven = raw_venue.replace("|", " ")
            cites_raw = rec.get("citation_count")
            if cites_raw is None:
                cites_raw = rec.get("citationCount")
            cites = int(cites_raw) if isinstance(cites_raw, (int, float)) else 0
            ext = rec.get("externalIds") if isinstance(rec.get("externalIds"), dict) else {}
            doi = str(rec.get("doi") or ext.get("DOI") or ext.get("doi") or "").strip()
            arxiv_id = str(rec.get("arxiv_id") or ext.get("ArXiv") or "").strip()
            pdf_host = (urllib.parse.urlparse(str(rec.get("pdf_url") or "")).hostname or "").lower()
            if not arxiv_id and (pub or pdf_host == "arxiv.org" or pdf_host.endswith(".arxiv.org")):
                arxiv_id = str(rec.get("id") or "").strip()
            ident = doi or (f"arXiv:{arxiv_id}" if arxiv_id and not arxiv_id.lower().startswith("arxiv:") else arxiv_id)
        else:
            yr = getattr(rec, "year", "") or ""
            ttl = str(getattr(rec, "title", "")).replace("|", " ")
            ven = str(getattr(rec, "venue", "") or getattr(rec, "source", "")).replace("|", " ")
            cites = getattr(rec, "citation_count", 0) or 0
            ident = getattr(rec, "doi", "") or getattr(rec, "arxiv_id", "") or ""
        lines.append(f"| {idx} | {yr} | {ttl} | {ven} | {cites} | {ident} |")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"📚 文献综述已生成: {out_path} ({len(unique)} 篇)")
    if errors:
        print(f"   ⚠️ 部分源异常: {'; '.join(errors)}", file=sys.stderr)
    return 0 if unique or not errors else 1


def version_cmd(args: Any = None) -> int:
    """显示版本。"""
    _ = args
    version = _read_pyproject_version()
    print(f"FinAI Research Workflow v{version}")
    print(f"Python: {sys.version.split()[0]}")
    print(f"平台: {sys.platform}")
    return 0


def setup_ide_cmd(args: Any) -> int:
    """One-click Multi-IDE / Agent Harness setup for 36+ IDEs, extensions, CLIs & desktop hosts."""
    from scripts.core.ide_harness_setup import (
        CATEGORY_LABELS,
        HARNESS_CATEGORIES,
        detect_installed_harnesses,
        install_harness,
        list_supported_harnesses,
        render_setup_guide_markdown,
    )

    project_root = str(getattr(args, "project_root", "") or "").strip() or None
    home_dir = str(getattr(args, "home_dir", "") or "").strip() or None
    target = str(getattr(args, "target", "all") or "all")
    profile = str(getattr(args, "profile", "academic") or "academic")
    scope = str(getattr(args, "scope", "default") or "default")
    category = getattr(args, "category", None)
    as_json = bool(getattr(args, "as_json", False))

    try:
        if getattr(args, "list_harnesses", False):
            items = list_supported_harnesses(category=category)
            if as_json:
                print(json.dumps(items, ensure_ascii=False, indent=2))
                return 0
            print(f"🧩 Supported IDE / Agent Harnesses ({len(items)}):")
            grouped: dict[str, list[dict[str, Any]]] = {c: [] for c in HARNESS_CATEGORIES}
            for item in items:
                grouped[item["category"]].append(item)
            for cat in HARNESS_CATEGORIES:
                cat_items = grouped[cat]
                if not cat_items:
                    continue
                zh_label, en_label = CATEGORY_LABELS[cat]
                print(f"\n  [{cat}] {zh_label} / {en_label} ({len(cat_items)}):")
                for item in cat_items:
                    aliases = ", ".join(item["aliases"][:4])
                    print(
                        f"    - {item['name']:<15} {item['display_name']:<28} "
                        f"[{item['config_format'].upper():<4} {item['mcp_key']:<15}] "
                        f"aliases: {aliases}"
                    )
            return 0

        if getattr(args, "detect", False):
            detected = detect_installed_harnesses(
                home_dir=home_dir,
                project_root=project_root,
                category=category,
            )
            if as_json:
                print(json.dumps(detected, ensure_ascii=False, indent=2))
                return 0
            installed_count = sum(1 for info in detected.values() if info["installed"])
            print(f"🧭 Detected IDE / Agent Harnesses ({installed_count}/{len(detected)} installed):")
            for name, info in detected.items():
                mark = "✅" if info["installed"] else "⚪"
                print(
                    f"  {mark} [{info['category']:<9}] {info['display_name']} ({name}) "
                    f"[{info['config_format'].upper()}] -> {info['default_config_path']}"
                )
                if info["signals"]:
                    print(f"      signals: {', '.join(info['signals'][:4])}")
            return 0

        if getattr(args, "guide", False):
            guide = render_setup_guide_markdown(
                target=target,
                project_root=project_root,
                profile=profile,
                category=category,
            )
            print(guide)
            return 0

        dry_run = not bool(getattr(args, "apply", False))
        backup = not bool(getattr(args, "no_backup", False))
        write_rules = bool(getattr(args, "write_rules", False))

        result = install_harness(
            target=target,
            project_root=project_root,
            home_dir=home_dir,
            dry_run=dry_run,
            backup=backup,
            profile=profile,
            scope=scope,
            write_rules=write_rules,
            category=category,
        )
    except ValueError as exc:
        print(f"❌ {exc}", file=sys.stderr)
        return 2

    if as_json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    print(f"🔌 {result['summary']}")
    for item in result["results"]:
        action = "PREVIEW" if item["dry_run"] else "WRITTEN"
        print(
            f"  [{action}] {item['display_name']} ({item['target']}) -> {item['config_path']}\n"
            f"           +{len(item['added_servers'])} added, "
            f"~{len(item['updated_servers'])} updated, "
            f"={len(item['preserved_servers'])} preserved "
            f"(total {item['total_servers']} MCP servers)"
        )
        if item["backup_path"]:
            print(f"           backup: {item['backup_path']}")
        if item["rules_written"]:
            print(f"           rules:  {item['rules_written']}")
    if dry_run:
        print("\n💡 Dry-run only. Re-run with `--apply` to write files safely (with .bak backup).")
    return 0


def doctor_cmd(argv: list[str] | None = None) -> int:
    """``finai-doctor`` 入口：诊断环境变量、.env、llm_config.json 来源。"""
    parser = argparse.ArgumentParser(
        prog="finai-doctor",
        description="FinAI Doctor · 诊断环境变量、.env 与 API key 来源",
    )
    parser.parse_args(argv)
    print("🩺 FinAI Doctor · 环境诊断\n")

    try:
        from scripts.core.paths import resolve_project_root, find_env_file

        root = resolve_project_root()
        print(f"📁 项目根目录: {root}")
    except Exception as exc:  # pragma: no cover
        print(f"❌ 无法解析项目根目录: {exc}")
        return 2

    print("\n📄 .env 文件查找：")
    for name in (".env", ".env.local"):
        path = find_env_file(name)
        if path:
            print(f"  ✅ {name}: {path}")
        else:
            print(f"  ⚪ {name}: 未找到")

    print("\n🔑 关键 API key 来源追踪：")
    llm_key_names = {
        "DEEPSEEK_API_KEY",
        "RELAY_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
    }
    keys = [
        "DEEPSEEK_API_KEY",
        "RELAY_API_KEY",
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "TUSHARE_TOKEN",
        "EODHD_API_KEY",
        "FRED_API_KEY",
        "BRAVE_SEARCH_API_KEY",
        "NEWSAPI_API_KEY",
        "E2B_API_KEY",
    ]
    from scripts.core.paths import find_env_file as _fef

    configured_llm_keys: list[str] = []
    for key in keys:
        sources: list[str] = []
        if os.environ.get(key, ""):
            sources.append("os.environ")
        for env_name in (".env.local", ".env"):
            env_path_obj = _fef(env_name)
            if env_path_obj and _read_dotenv_value(env_path_obj, key):
                sources.append(env_name)
        llm_cfg = root / "config" / "llm_config.json"
        if llm_cfg.is_file():
            cfg_val = _read_llm_config_value(llm_cfg, key)
            if cfg_val and not cfg_val.startswith("$") and not cfg_val.startswith("YOUR_"):
                sources.append("config/llm_config.json")

        if sources:
            if key in llm_key_names:
                configured_llm_keys.append(key)
            line = "  ✅ " + key + "：" + " | ".join(f"{src}=已配置" for src in sources)
            print(line)
        else:
            print(f"  ⚪ {key}: 未设置")

    print("\n🤖 LLM 路由就绪状态：")
    available: list[str] = []
    try:
        from scripts.ai_router import AI

        status = AI.status() if hasattr(AI, "status") else "unknown"
        if isinstance(status, dict):
            available = [
                k for k, v in status.items()
                if k != "mock_template" and str(v).startswith("✅")
            ]
            print(f"  可用模型: {available or '无'}")
        else:
            print(f"  AI.status() 返回: {status}")
    except Exception as exc:
        print(f"  ⚠️  AI router 初始化失败: {exc}")

    print("\n📋 总结：")
    ollama_ready = os.environ.get("OLLAMA_ENABLED", "").strip().lower() == "true"
    has_llm = bool(configured_llm_keys or available or ollama_ready)
    if has_llm:
        print("  ✅ 已检测到 LLM 配置。可运行 finai-pipeline --topic '...' 启动流水线。")
        return 0
    print("  ⚠️  未检测到 LLM 配置。建议：")
    print("     1. 创建 .env 并写入 DEEPSEEK_API_KEY=sk-...")
    print("     2. 或运行 `ollama serve` 启用本地模型")
    print("     3. 详见 docs/INSTALL.md")
    return 4


def _mask(value: str, head: int = 4, tail: int = 4) -> str:
    """部分掩码 API key。"""
    if not value or len(value) <= head + tail + 3:
        return "***"
    return f"{value[:head]}...{value[-tail:]}"


def _read_dotenv_value(env_path: Path, key: str) -> str:
    """从 .env 文件读取指定 key 的值（不解析为环境变量）。"""
    try:
        for raw in env_path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == key:
                return v.strip().strip('"').strip("'")
    except OSError:
        return ""
    return ""


def _read_llm_config_value(json_path: Path, key: str) -> str:
    """从 config/llm_config.json 读取与 key 对应的 provider 的 api_key。"""
    try:
        data = json.loads(json_path.read_text(encoding="utf-8"))
        provider = key.replace("_API_KEY", "").replace("_TOKEN", "").lower()
        provider_cfg = data.get(provider, {})
        return str(provider_cfg.get("api_key", "") or "")
    except (OSError, json.JSONDecodeError, AttributeError):
        return ""


if __name__ == "__main__":
    sys.exit(main())
