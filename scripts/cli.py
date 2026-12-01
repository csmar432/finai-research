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


BANNER = f"""
╔══════════════════════════════════════════════════════════╗
║                                                          ║
║   FinAI Research Workflow · CLI                          ║
║   经济金融领域 AI 学术研究工作流                            ║
║                                                          ║
║   v{_read_pyproject_version()} · MIT License · 2026                     ║
║   43 MCP Servers · 58 Methods · 30+ Journal Templates    ║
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
    p_draft.add_argument("--venue", "--journal", dest="venue", default="经济研究", choices=venues, help="目标期刊")
    p_draft.add_argument("--language", choices=["zh", "en"], default="zh", help="输出语言")
    p_draft.add_argument("--output-dir", default="./output", help="输出目录")
    p_draft.add_argument("--use-hitl", action="store_true", help="启用人工确认检查点")
    p_draft.add_argument("--allow-mock", action="store_true", help="显式允许 Mock 模式")

    # ── review ───────────────────────────────────────────────
    p_review = subparsers.add_parser("review", help="稿件规范审计与评审")
    p_review.add_argument("--manuscript", required=True, help="待审稿件路径 (.md/.tex)")
    p_review.add_argument("--package", default="", help="可选 empirical_package.json 路径")
    p_review.add_argument("--venue", default="经济研究", choices=venues, help="目标期刊")

    # ── studio ───────────────────────────────────────────────
    p_studio = subparsers.add_parser("studio", help="启动 Unified Studio Hub HTTP 服务")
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
    p_pipeline.add_argument("--topic", required=True, help="研究主题")
    p_pipeline.add_argument(
        "--venue",
        "--journal",
        dest="venue",
        default="经济研究",
        choices=venues,
        help="目标期刊",
    )
    p_pipeline.add_argument("--language", choices=["zh", "en"], default="zh", help="输出语言")
    p_pipeline.add_argument("--output-dir", default="./output", help="输出目录")
    p_pipeline.add_argument("--max-iter", type=int, default=3, help="最大迭代次数")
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

    manuscript_text: str | None = None
    ms_path = str(getattr(args, "manuscript", "") or "").strip()
    if ms_path:
        p = Path(ms_path)
        if not p.is_file():
            print(f"❌ Manuscript not found: {p}", file=sys.stderr)
            return 2
        manuscript_text = p.read_text(encoding="utf-8")

    report = check_empirical_package(
        package_path=args.package,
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
    """Audit manuscript against FinAI journal standards and optional empirical package."""
    from scripts.core.empirical_package import audit_manuscript, load_package

    ms_path = Path(args.manuscript)
    if not ms_path.is_file():
        print(f"❌ Manuscript not found: {ms_path}", file=sys.stderr)
        return 2
    text = ms_path.read_text(encoding="utf-8")
    pkg = None
    pkg_path = str(getattr(args, "package", "") or "").strip()
    if pkg_path:
        p = Path(pkg_path)
        if not p.is_file():
            print(f"❌ Package not found: {p}", file=sys.stderr)
            return 2
        pkg = load_package(p)

    findings = audit_manuscript(text, pkg)
    errors = [f for f in findings if f.severity == "error"]
    print(f"📝 Manuscript Review ({ms_path.name}, venue={getattr(args, 'venue', '经济研究')}):")
    if not findings:
        print("  ✅ No manuscript audit findings.")
        return 0
    for f in findings:
        print(f"  [{f.severity}] {f.code}: {f.message}")
    return 1 if errors else 0


def studio_cmd(args: Any) -> int:
    """Start Unified Studio Hub HTTP server."""
    from scripts.workflow_viz_server import main as viz_main

    cli_args = [
        "--output-dir", str(getattr(args, "output_dir", "./output")),
        "--port", str(getattr(args, "port", 8502)),
    ]
    if getattr(args, "no_open", False):
        cli_args.append("--no-browser")
    viz_main(cli_args)
    return 0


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
        help="目标期刊（动态加载自 journal_template.py）",
    )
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
    return pipeline_cmd_wrapper(forwarded)


def test_cmd(args: Any = None) -> int:
    """跑测试。入口点签名兼容无参调用。"""
    if args is None:
        args = type("Args", (), {"exitfirst": False, "keyword": None, "cov": False})()

    print("🧪 跑测试套件")
    cmd = ["pytest", "tests/"]
    if args and getattr(args, "exitfirst", False):
        cmd.append("-x")
    if args and getattr(args, "keyword", None):
        cmd.extend(["-k", args.keyword])
    if args and getattr(args, "cov", False):
        cmd.extend(["--cov=scripts", "--cov-report=term-missing"])
    cmd.extend(["-v", "--tb=short"])
    print(f"   命令: {' '.join(cmd)}")
    return subprocess.call(cmd)


def health_cmd(args: Any = None) -> int:
    """健康检查。入口点签名兼容无参调用。"""
    _ = args
    print("🔍 系统健康检查")
    print()
    checks = [
        ("Python 版本", "3.10+", sys.version_info >= (3, 10)),
        ("scripts/ 目录", "./scripts", Path("scripts").exists()),
        ("tests/ 目录", "./tests", Path("tests").exists()),
        ("knowledge/skills/", "./knowledge/skills", Path("knowledge/skills").exists()),
        ("mcp_servers/", "./mcp_servers", Path("mcp_servers").exists()),
        (".env 文件", "./.env", Path(".env").exists() or Path(".env.example").exists()),
        ("pyproject.toml", "./pyproject.toml", Path("pyproject.toml").exists()),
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
    if args is None:
        parser = argparse.ArgumentParser(prog="finai-data", description="FinAI 统一数据获取")
        parser.add_argument("--ticker", default="000001.SZ")
        parser.add_argument("--type", choices=["quote", "financial", "macro", "patent"], default="financial")
        parser.add_argument("--start", default="2020-01-01")
        parser.add_argument("--end", default="2024-12-31")
        parser.add_argument("--output", default="")
        args = parser.parse_args()

    from scripts.universal_data_fetcher import UniversalDataFetcher

    data_type_map = {
        "financial": "a_stock_financial",
        "quote": "a_stock_financial",
        "macro": "macro_data",
        "patent": "patent_data",
    }
    req_type = data_type_map.get(getattr(args, "type", "financial"), "a_stock_financial")
    ticker = getattr(args, "ticker", "000001.SZ") or "000001.SZ"
    start_yr = int(str(getattr(args, "start", "2020-01-01"))[:4])
    end_yr = int(str(getattr(args, "end", "2024-12-31"))[:4])

    fetcher = UniversalDataFetcher()
    try:
        res = fetcher.fetch(
            req_type,
            ts_code=ticker,
            years=[start_yr, end_yr],
            start_date=getattr(args, "start", "2020-01-01"),
            end_date=getattr(args, "end", "2024-12-31"),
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
    print("⚠️  未返回有效数据框（可能受网络/本地数据根目录配置限制）。", file=sys.stderr)
    return 1


def lit_review_cmd(args: Any = None) -> int:
    """文献检索与综述导出 — 调用 ``scripts.literature_download``（非打印桩）。"""
    if args is None:
        parser = argparse.ArgumentParser(prog="finai-lit-review", description="FinAI 文献检索与综述")
        parser.add_argument("--topic", required=True)
        parser.add_argument("--max", type=int, default=20)
        parser.add_argument("--source", default="semantic,openalex,arxiv")
        parser.add_argument("--output", default="./output/lit-review.md")
        args = parser.parse_args()

    from scripts import literature_download as ld

    topic = str(args.topic).strip()
    limit = max(1, int(getattr(args, "max", 20) or 20))
    sources = [s.strip().lower() for s in str(getattr(args, "source", "semantic,openalex,arxiv")).split(",") if s.strip()]
    out_path = Path(getattr(args, "output", "./output/lit-review.md") or "./output/lit-review.md")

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
            hits = fn(topic, limit=limit)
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
        g = (lambda k, d="": rec.get(k, d)) if isinstance(rec, dict) else (lambda k, d="": getattr(rec, k, d))
        yr = g("year", "") or ""
        ttl = str(g("title", "")).replace("|", " ")
        ven = str(g("venue", "") or g("source", "")).replace("|", " ")
        cites = g("citation_count", 0) or 0
        ident = g("doi", "") or g("arxiv_id", "") or ""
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
    _ = argv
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

    for key in keys:
        sources = []
        env_val = os.environ.get(key, "")
        if env_val:
            sources.append(("os.environ", _mask(env_val)))
        for env_name in (".env.local", ".env"):
            env_path_obj = _fef(env_name)
            if env_path_obj:
                dot_val = _read_dotenv_value(env_path_obj, key)
                if dot_val:
                    sources.append((env_name, _mask(dot_val)))
        llm_cfg = root / "config" / "llm_config.json"
        cfg_val = _read_llm_config_value(llm_cfg, key) if llm_cfg.is_file() else ""
        if cfg_val and not cfg_val.startswith("$"):
            sources.append(("config/llm_config.json", _mask(cfg_val)))

        if sources:
            line = "  ✅ " + key + "："
            line += " | ".join(f"{src}={val}" for src, val in sources)
            print(line)
        else:
            print(f"  ⚪ {key}: 未设置")

    print("\n🤖 LLM 路由就绪状态：")
    try:
        from scripts.ai_router import AI  # noqa: F401

        ai = AI()
        status = ai.status() if hasattr(ai, "status") else "unknown"
        if isinstance(status, dict):
            available = [k for k, v in status.items() if v]
            print(f"  可用模型: {available or '无'}")
        else:
            print(f"  AI.status() 返回: {status}")
    except Exception as exc:
        print(f"  ⚠️  AI router 初始化失败: {exc}")

    print("\n📋 总结：")
    has_deepseek = False
    for src in (".env", ".env.local"):
        env_path_obj = _fef(src)
        if env_path_obj and _read_dotenv_value(env_path_obj, "DEEPSEEK_API_KEY"):
            has_deepseek = True
            break
    if not has_deepseek and os.environ.get("DEEPSEEK_API_KEY"):
        has_deepseek = True
    if has_deepseek:
        print("  ✅ 已检测到 LLM 配置。可运行 finai-pipeline --topic '...' 启动流水线。")
        return 0
    print("  ⚠️  未检测到 LLM 配置。建议：")
    print("     1. 创建 .env 并写入 DEEPSEEK_API_KEY=sk-...")
    print("     2. 或运行 `ollama serve` 启用本地模型")
    print("     3. 详见 INSTALL.md")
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
