"""Multi-IDE / Agent Harness one-click setup & MCP/rules/skills importer.

Supports 36 mainstream AI coding IDEs, VS Code / editor extensions, CLI &
autonomous coding agents, and desktop MCP hosts across four categories:

  - ``ide``       : Cursor, Windsurf/WB, Antigravity/反重力, Trae, Kiro, Qoder,
                    Zed, PearAI, Void, JetBrains AI/Junie, MarsCode/豆包,
                    Tencent CodeBuddy
  - ``extension`` : GitHub Copilot/VS Code, Cline, Roo Code, Kilo Code,
                    Continue, Augment Code, Amazon Q Developer, Tongyi Lingma,
                    Baidu Comate, Sourcegraph Cody
  - ``cli``       : Claude Code (CC), OpenAI Codex, Gemini CLI, OpenCode,
                    Aider, Block Goose, Sourcegraph Amp, Factory Droid,
                    OpenHands, Sweep/Devin CLI
  - ``desktop``   : Claude Desktop, Cherry Studio, LM Studio, Jan/ChatWise

All MCP server definitions are dynamically reused from
``scripts/register_mcp_servers.py`` and ``config/mcp_profiles.json`` —
zero hardcoded secrets or API keys.
"""

from __future__ import annotations

__all__ = [
    "CANONICAL_HARNESSES",
    "CATEGORY_LABELS",
    "HARNESS_ALIASES",
    "HARNESS_CATEGORIES",
    "HARNESS_REGISTRY",
    "HARNESS_SPECS",
    "HarnessSpec",
    "detect_installed_harnesses",
    "generate_harness_config",
    "install_harness",
    "list_supported_harnesses",
    "render_setup_guide_markdown",
    "resolve_harness_targets",
    "serialize_codex_toml",
    "serialize_yaml_config",
]

import json
import re
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

try:
    import tomllib
except ImportError:  # pragma: no cover - Python 3.10 fallback
    import tomli as tomllib  # type: ignore[no-redef]


HARNESS_CATEGORIES: tuple[str, ...] = ("ide", "extension", "cli", "desktop")

CATEGORY_LABELS: dict[str, tuple[str, str]] = {
    "ide": ("AI 原生 IDE", "AI IDEs"),
    "extension": ("编辑器扩展", "VS Code / Editor Extensions"),
    "cli": ("CLI 与自主 Agent", "CLI & Autonomous Agent Harnesses"),
    "desktop": ("桌面 MCP 客户端", "Desktop MCP Hosts"),
}


@dataclass(frozen=True)
class HarnessSpec:
    """Static metadata describing an IDE / extension / CLI / desktop MCP harness."""

    name: str
    display_name: str
    category: str  # "ide" | "extension" | "cli" | "desktop"
    aliases: tuple[str, ...]
    config_format: str  # "json" | "toml" | "yaml"
    mcp_key: str
    default_scope: str  # "workspace" | "user"
    workspace_mcp_rel: str
    user_mcp_rel: str
    rules_rel: str
    skills_rel: str
    cli_binary: str | None
    detect_dirs: tuple[str, ...]
    notes_zh: str
    notes_en: str
    entry_style: str = "standard"  # "standard" | "vscode" | "zed" | "opencode" | "goose"


_RAW_SPECS: tuple[HarnessSpec, ...] = (
    # ── Core 5 (original v0.5 harnesses preserved first for deterministic ordering) ──
    HarnessSpec(
        name="claude-code",
        display_name="Claude Code (CC)",
        category="cli",
        aliases=("cc", "claude-code", "claude", "claude_code", "claudecode"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".mcp.json",
        user_mcp_rel=".claude.json",
        rules_rel="CLAUDE.md",
        skills_rel=".claude/skills",
        cli_binary="claude",
        detect_dirs=(".claude",),
        notes_zh="自动读取仓库根目录 CLAUDE.md、.mcp.json 与 .claude/skills/；用户级配置位于 ~/.claude.json。",
        notes_en="Auto-loads CLAUDE.md, .mcp.json, and .claude/skills/ from repo root; user-level config is ~/.claude.json.",
    ),
    HarnessSpec(
        name="codex",
        display_name="OpenAI Codex",
        category="cli",
        aliases=("codex", "openai-codex", "openai_codex"),
        config_format="toml",
        mcp_key="mcp_servers",
        default_scope="workspace",
        workspace_mcp_rel=".codex/config.toml",
        user_mcp_rel=".codex/config.toml",
        rules_rel="AGENTS.md",
        skills_rel=".agents/skills",
        cli_binary="codex",
        detect_dirs=(".codex",),
        notes_zh="自动读取 AGENTS.md 与 .codex/config.toml（TOML 格式）；技能目录位于 .agents/skills/。",
        notes_en="Auto-loads AGENTS.md and .codex/config.toml (TOML format); skills live under .agents/skills/.",
    ),
    HarnessSpec(
        name="windsurf",
        display_name="Windsurf / Workbench (WB)",
        category="ide",
        aliases=("wb", "windsurf", "workbench", "codeium"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="user",
        workspace_mcp_rel=".windsurf/mcp_config.json",
        user_mcp_rel=".codeium/windsurf/mcp_config.json",
        rules_rel=".windsurfrules",
        skills_rel=".windsurf/rules",
        cli_binary="windsurf",
        detect_dirs=(".codeium/windsurf", ".windsurf"),
        notes_zh="全局 MCP 配置位于 ~/.codeium/windsurf/mcp_config.json（支持 --scope workspace 写入 .windsurf/mcp_config.json）；规则文件为 .windsurfrules / .windsurf/rules/。",
        notes_en="Global MCP config is ~/.codeium/windsurf/mcp_config.json (or .windsurf/mcp_config.json with --scope workspace); rules use .windsurfrules / .windsurf/rules/.",
    ),
    HarnessSpec(
        name="cursor",
        display_name="Cursor",
        category="ide",
        aliases=("cursor",),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".cursor/mcp.json",
        user_mcp_rel=".cursor/mcp.json",
        rules_rel=".cursor/rules",
        skills_rel=".cursor/skills",
        cli_binary="cursor",
        detect_dirs=(".cursor",),
        notes_zh="原生集成 .cursor/rules/、.cursor/mcp.json 与 .cursor/skills/；开箱即用。",
        notes_en="Native integration with .cursor/rules/, .cursor/mcp.json, and .cursor/skills/ out of the box.",
    ),
    HarnessSpec(
        name="antigravity",
        display_name="Antigravity / 反重力 (AGY)",
        category="ide",
        aliases=("antigravity", "agy", "反重力"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="user",
        workspace_mcp_rel=".gemini/antigravity/mcp_config.json",
        user_mcp_rel=".gemini/antigravity/mcp_config.json",
        rules_rel="AGENTS.md",
        skills_rel=".agents/skills",
        cli_binary="agy",
        detect_dirs=(".gemini/antigravity",),
        notes_zh="自动读取 AGENTS.md 与 ~/.gemini/antigravity/mcp_config.json；支持 .agents/skills/ 与 Antigravity Plugin/Skill 发现机制。",
        notes_en="Auto-loads AGENTS.md and ~/.gemini/antigravity/mcp_config.json; discovers skills in .agents/skills/ and Antigravity plugins.",
    ),
    # ── Additional AI IDEs ───────────────────────────────────────────────────
    HarnessSpec(
        name="trae",
        display_name="Trae",
        category="ide",
        aliases=("trae", "trae-ide"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".trae/mcp.json",
        user_mcp_rel=".trae/mcp.json",
        rules_rel=".trae/rules/project_rules.md",
        skills_rel=".trae/rules",
        cli_binary="trae",
        detect_dirs=(".trae",),
        notes_zh="字节跳动 Trae IDE；工作区 MCP 配置位于 .trae/mcp.json，规则位于 .trae/rules/project_rules.md。",
        notes_en="ByteDance Trae IDE; workspace MCP config at .trae/mcp.json and rules at .trae/rules/project_rules.md.",
    ),
    HarnessSpec(
        name="kiro",
        display_name="Kiro",
        category="ide",
        aliases=("kiro", "aws-kiro"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".kiro/settings/mcp.json",
        user_mcp_rel=".kiro/settings/mcp.json",
        rules_rel=".kiro/steering/finai.md",
        skills_rel=".kiro/steering",
        cli_binary="kiro",
        detect_dirs=(".kiro",),
        notes_zh="AWS Kiro 规范驱动 IDE；MCP 位于 .kiro/settings/mcp.json，规则通过 .kiro/steering/ 注入。",
        notes_en="AWS Kiro spec-driven IDE; MCP at .kiro/settings/mcp.json and steering rules under .kiro/steering/.",
    ),
    HarnessSpec(
        name="qoder",
        display_name="Qoder",
        category="ide",
        aliases=("qoder",),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".qoder/mcp.json",
        user_mcp_rel=".qoder/mcp.json",
        rules_rel=".qoder/rules/finai.md",
        skills_rel=".qoder/skills",
        cli_binary="qoder",
        detect_dirs=(".qoder",),
        notes_zh="Qoder AI 编程平台；支持 .qoder/mcp.json 与 .qoder/rules/ 规则文件。",
        notes_en="Qoder agentic IDE; uses .qoder/mcp.json and .qoder/rules/ for project instructions.",
    ),
    HarnessSpec(
        name="zed",
        display_name="Zed",
        category="ide",
        aliases=("zed", "zed-editor"),
        config_format="json",
        mcp_key="context_servers",
        default_scope="user",
        workspace_mcp_rel=".zed/settings.json",
        user_mcp_rel=".config/zed/settings.json",
        rules_rel=".rules",
        skills_rel=".zed",
        cli_binary="zed",
        detect_dirs=(".config/zed",),
        notes_zh="Zed 编辑器使用 context_servers 键写入 ~/.config/zed/settings.json（或项目级 .zed/settings.json）。",
        notes_en="Zed stores MCP servers under 'context_servers' in ~/.config/zed/settings.json or .zed/settings.json.",
        entry_style="zed",
    ),
    HarnessSpec(
        name="pearai",
        display_name="PearAI",
        category="ide",
        aliases=("pearai", "pear"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".pearai/mcp.json",
        user_mcp_rel=".pearai/mcp.json",
        rules_rel=".pearai/rules.md",
        skills_rel=".pearai/rules",
        cli_binary="pearai",
        detect_dirs=(".pearai",),
        notes_zh="PearAI 开源 AI 编辑器；MCP 位于 .pearai/mcp.json，项目规范位于 .pearai/rules.md。",
        notes_en="PearAI open-source AI editor; MCP at .pearai/mcp.json and project rules at .pearai/rules.md.",
    ),
    HarnessSpec(
        name="void",
        display_name="Void",
        category="ide",
        aliases=("void", "void-editor"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".void/mcp.json",
        user_mcp_rel=".void/mcp.json",
        rules_rel=".voidrules",
        skills_rel=".void/rules",
        cli_binary="void",
        detect_dirs=(".void",),
        notes_zh="Void 开源 AI IDE；MCP 位于 .void/mcp.json，规则文件为 .voidrules。",
        notes_en="Void open-source AI IDE; MCP at .void/mcp.json and rules file at .voidrules.",
    ),
    HarnessSpec(
        name="jetbrains",
        display_name="JetBrains AI / Junie",
        category="ide",
        aliases=("jetbrains", "junie", "idea", "pycharm"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".junie/mcp.json",
        user_mcp_rel=".config/JetBrains/mcp.json",
        rules_rel=".junie/guidelines.md",
        skills_rel=".junie",
        cli_binary="idea",
        detect_dirs=(".junie", ".config/JetBrains"),
        notes_zh="JetBrains AI Assistant 与 Junie；支持 .junie/mcp.json 与 .junie/guidelines.md。",
        notes_en="JetBrains AI Assistant & Junie; uses .junie/mcp.json and .junie/guidelines.md.",
    ),
    HarnessSpec(
        name="marscode",
        display_name="MarsCode / 豆包 MarsCode",
        category="ide",
        aliases=("marscode", "doubao-marscode", "豆包"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".marscode/mcp.json",
        user_mcp_rel=".marscode/mcp.json",
        rules_rel=".marscode/rules.md",
        skills_rel=".marscode/rules",
        cli_binary="marscode",
        detect_dirs=(".marscode",),
        notes_zh="豆包 MarsCode IDE / 插件；支持 .marscode/mcp.json 与 .marscode/rules.md。",
        notes_en="Doubao MarsCode IDE / extension; uses .marscode/mcp.json and .marscode/rules.md.",
    ),
    HarnessSpec(
        name="codebuddy",
        display_name="Tencent CodeBuddy",
        category="ide",
        aliases=("codebuddy", "tencent-codebuddy"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".codebuddy/mcp.json",
        user_mcp_rel=".codebuddy/mcp.json",
        rules_rel=".codebuddy/rules.md",
        skills_rel=".codebuddy/skills",
        cli_binary="codebuddy",
        detect_dirs=(".codebuddy",),
        notes_zh="腾讯 CodeBuddy IDE；支持 .codebuddy/mcp.json、.codebuddy/rules.md 与 .codebuddy/skills/。",
        notes_en="Tencent CodeBuddy IDE; uses .codebuddy/mcp.json, .codebuddy/rules.md, and .codebuddy/skills/.",
    ),
    # ── VS Code / Editor Extensions ──────────────────────────────────────────
    HarnessSpec(
        name="copilot",
        display_name="GitHub Copilot / VS Code",
        category="extension",
        aliases=("copilot", "vscode", "github-copilot", "vs-code"),
        config_format="json",
        mcp_key="servers",
        default_scope="workspace",
        workspace_mcp_rel=".vscode/mcp.json",
        user_mcp_rel=".config/Code/User/mcp.json",
        rules_rel=".github/copilot-instructions.md",
        skills_rel=".github/instructions",
        cli_binary="code",
        detect_dirs=(".vscode", ".config/Code"),
        notes_zh="VS Code / GitHub Copilot 原生 MCP 使用 servers 键写入 .vscode/mcp.json，规则文件为 .github/copilot-instructions.md。",
        notes_en="VS Code / GitHub Copilot native MCP uses the 'servers' key in .vscode/mcp.json and .github/copilot-instructions.md.",
        entry_style="vscode",
    ),
    HarnessSpec(
        name="cline",
        display_name="Cline",
        category="extension",
        aliases=("cline", "claude-dev"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".cline/cline_mcp_settings.json",
        user_mcp_rel=".cline/cline_mcp_settings.json",
        rules_rel=".clinerules",
        skills_rel=".clinerules",
        cli_binary=None,
        detect_dirs=(".cline",),
        notes_zh="Cline (VS Code 自主编码插件)；MCP 配置写入 .cline/cline_mcp_settings.json，规则为 .clinerules。",
        notes_en="Cline autonomous VS Code extension; MCP in .cline/cline_mcp_settings.json and rules in .clinerules.",
    ),
    HarnessSpec(
        name="roo",
        display_name="Roo Code",
        category="extension",
        aliases=("roo", "roo-code", "roocode"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".roo/mcp.json",
        user_mcp_rel=".roo/mcp.json",
        rules_rel=".roorules",
        skills_rel=".roo/rules",
        cli_binary=None,
        detect_dirs=(".roo",),
        notes_zh="Roo Code 扩展；项目级 MCP 为 .roo/mcp.json，规则支持 .roorules 与 .roo/rules/。",
        notes_en="Roo Code extension; project MCP at .roo/mcp.json and rules in .roorules / .roo/rules/.",
    ),
    HarnessSpec(
        name="kilo",
        display_name="Kilo Code",
        category="extension",
        aliases=("kilo", "kilo-code", "kilocode"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".kilocode/mcp.json",
        user_mcp_rel=".kilocode/mcp.json",
        rules_rel=".kilocode/rules/finai.md",
        skills_rel=".kilocode/rules",
        cli_binary=None,
        detect_dirs=(".kilocode",),
        notes_zh="Kilo Code 扩展；工作区 MCP 配置位于 .kilocode/mcp.json，规则位于 .kilocode/rules/。",
        notes_en="Kilo Code extension; workspace MCP at .kilocode/mcp.json and rules under .kilocode/rules/.",
    ),
    HarnessSpec(
        name="continue",
        display_name="Continue",
        category="extension",
        aliases=("continue", "continue-dev"),
        config_format="yaml",
        mcp_key="mcpServers",
        default_scope="user",
        workspace_mcp_rel=".continue/config.yaml",
        user_mcp_rel=".continue/config.yaml",
        rules_rel=".continuerules",
        skills_rel=".continue/rules",
        cli_binary=None,
        detect_dirs=(".continue",),
        notes_zh="Continue 1.0 使用 YAML 格式配置（~/.continue/config.yaml 或 .continue/config.yaml）与 .continuerules。",
        notes_en="Continue 1.0 uses YAML config (~/.continue/config.yaml or .continue/config.yaml) and .continuerules.",
        entry_style="continue",
    ),
    HarnessSpec(
        name="augment",
        display_name="Augment Code",
        category="extension",
        aliases=("augment", "augment-code", "auggie"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".augment/mcp.json",
        user_mcp_rel=".augment/settings.json",
        rules_rel=".augment-guidelines",
        skills_rel=".augment/rules",
        cli_binary="auggie",
        detect_dirs=(".augment",),
        notes_zh="Augment Code 扩展与 Auggie CLI；MCP 位于 .augment/mcp.json，规范为 .augment-guidelines。",
        notes_en="Augment Code extension & Auggie CLI; MCP at .augment/mcp.json and guidelines in .augment-guidelines.",
    ),
    HarnessSpec(
        name="amazonq",
        display_name="Amazon Q Developer",
        category="extension",
        aliases=("amazonq", "amazon-q", "q-developer"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".amazonq/mcp.json",
        user_mcp_rel=".aws/amazonq/mcp.json",
        rules_rel=".amazonq/rules/finai.md",
        skills_rel=".amazonq/rules",
        cli_binary="q",
        detect_dirs=(".amazonq", ".aws/amazonq"),
        notes_zh="Amazon Q Developer（IDE 插件与 Q CLI）；支持 .amazonq/mcp.json 与 ~/.aws/amazonq/mcp.json。",
        notes_en="Amazon Q Developer (IDE & Q CLI); supports .amazonq/mcp.json and ~/.aws/amazonq/mcp.json.",
    ),
    HarnessSpec(
        name="lingma",
        display_name="Tongyi Lingma / 通义灵码",
        category="extension",
        aliases=("lingma", "tongyi-lingma", "通义灵码"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="user",
        workspace_mcp_rel=".lingma/mcp.json",
        user_mcp_rel=".lingma/mcp.json",
        rules_rel=".lingma/rules/finai.md",
        skills_rel=".lingma/rules",
        cli_binary=None,
        detect_dirs=(".lingma",),
        notes_zh="阿里云通义灵码插件；MCP 配置位于 ~/.lingma/mcp.json（或工作区 .lingma/mcp.json）。",
        notes_en="Alibaba Tongyi Lingma extension; MCP at ~/.lingma/mcp.json or workspace .lingma/mcp.json.",
    ),
    HarnessSpec(
        name="comate",
        display_name="Baidu Comate / 文心快码",
        category="extension",
        aliases=("comate", "baidu-comate", "文心快码"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".comate/mcp.json",
        user_mcp_rel=".comate/mcp.json",
        rules_rel=".comate/rules.md",
        skills_rel=".comate/rules",
        cli_binary=None,
        detect_dirs=(".comate",),
        notes_zh="百度文心快码 Comate；支持 .comate/mcp.json 与 .comate/rules.md。",
        notes_en="Baidu Comate extension; supports .comate/mcp.json and .comate/rules.md.",
    ),
    HarnessSpec(
        name="cody",
        display_name="Sourcegraph Cody",
        category="extension",
        aliases=("cody", "sourcegraph-cody", "supermaven"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".sourcegraph/mcp.json",
        user_mcp_rel=".config/sourcegraph/mcp.json",
        rules_rel=".sourcegraph/cody.md",
        skills_rel=".sourcegraph",
        cli_binary="cody",
        detect_dirs=(".sourcegraph", ".config/sourcegraph"),
        notes_zh="Sourcegraph Cody 扩展与 CLI；MCP 配置位于 .sourcegraph/mcp.json。",
        notes_en="Sourcegraph Cody extension & CLI; MCP config at .sourcegraph/mcp.json.",
    ),
    # ── Additional CLI & Autonomous Agent Harnesses ──────────────────────────
    HarnessSpec(
        name="gemini-cli",
        display_name="Gemini CLI",
        category="cli",
        aliases=("gemini-cli", "gemini"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".gemini/settings.json",
        user_mcp_rel=".gemini/settings.json",
        rules_rel="GEMINI.md",
        skills_rel=".gemini/skills",
        cli_binary="gemini",
        detect_dirs=(".gemini",),
        notes_zh="Google Gemini CLI；读取 .gemini/settings.json（mcpServers）与 GEMINI.md。",
        notes_en="Google Gemini CLI; reads .gemini/settings.json (mcpServers) and GEMINI.md.",
    ),
    HarnessSpec(
        name="opencode",
        display_name="OpenCode",
        category="cli",
        aliases=("opencode", "open-code"),
        config_format="json",
        mcp_key="mcp",
        default_scope="workspace",
        workspace_mcp_rel="opencode.json",
        user_mcp_rel=".config/opencode/opencode.json",
        rules_rel="AGENTS.md",
        skills_rel=".opencode/skills",
        cli_binary="opencode",
        detect_dirs=(".config/opencode", ".opencode"),
        notes_zh="OpenCode 终端 Agent；使用 opencode.json 中的 mcp 键（type=local）并自动读取 AGENTS.md。",
        notes_en="OpenCode terminal agent; uses the 'mcp' key (type=local) in opencode.json and reads AGENTS.md.",
        entry_style="opencode",
    ),
    HarnessSpec(
        name="aider",
        display_name="Aider",
        category="cli",
        aliases=("aider",),
        config_format="yaml",
        mcp_key="mcp_servers",
        default_scope="workspace",
        workspace_mcp_rel=".aider.conf.yml",
        user_mcp_rel=".aider.conf.yml",
        rules_rel="CONVENTIONS.md",
        skills_rel=".aider",
        cli_binary="aider",
        detect_dirs=(".aider",),
        notes_zh="Aider CLI 结对编程工具；YAML 配置位于 .aider.conf.yml，项目约定通过 CONVENTIONS.md 传入。",
        notes_en="Aider CLI pair programmer; YAML config in .aider.conf.yml and project conventions in CONVENTIONS.md.",
    ),
    HarnessSpec(
        name="goose",
        display_name="Block Goose",
        category="cli",
        aliases=("goose", "block-goose"),
        config_format="yaml",
        mcp_key="extensions",
        default_scope="user",
        workspace_mcp_rel=".goose/config.yaml",
        user_mcp_rel=".config/goose/config.yaml",
        rules_rel=".goosehints",
        skills_rel=".goose/recipes",
        cli_binary="goose",
        detect_dirs=(".config/goose", ".goose"),
        notes_zh="Block Goose 自主 Agent；使用 YAML 配置 ~/.config/goose/config.yaml 中的 extensions 键与 .goosehints。",
        notes_en="Block Goose agent; YAML config under 'extensions' in ~/.config/goose/config.yaml and .goosehints.",
        entry_style="goose",
    ),
    HarnessSpec(
        name="amp",
        display_name="Sourcegraph Amp",
        category="cli",
        aliases=("amp", "ampcode"),
        config_format="json",
        mcp_key="amp.mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".amp/settings.json",
        user_mcp_rel=".config/amp/settings.json",
        rules_rel="AGENTS.md",
        skills_rel=".agents/skills",
        cli_binary="amp",
        detect_dirs=(".config/amp", ".amp"),
        notes_zh="Sourcegraph Amp Agent；使用 amp.mcpServers 键写入 .amp/settings.json，自动读取 AGENTS.md。",
        notes_en="Sourcegraph Amp agent; stores MCP under 'amp.mcpServers' in .amp/settings.json and loads AGENTS.md.",
    ),
    HarnessSpec(
        name="droid",
        display_name="Factory Droid",
        category="cli",
        aliases=("droid", "factory", "factory-droid"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="workspace",
        workspace_mcp_rel=".factory/mcp.json",
        user_mcp_rel=".factory/mcp.json",
        rules_rel="AGENTS.md",
        skills_rel=".factory/skills",
        cli_binary="droid",
        detect_dirs=(".factory",),
        notes_zh="Factory Droid CLI Agent；读取 .factory/mcp.json、AGENTS.md 与 .factory/skills/。",
        notes_en="Factory Droid CLI agent; loads .factory/mcp.json, AGENTS.md, and .factory/skills/.",
    ),
    HarnessSpec(
        name="openhands",
        display_name="OpenHands",
        category="cli",
        aliases=("openhands", "open-hands", "opendevin"),
        config_format="toml",
        mcp_key="mcp_servers",
        default_scope="workspace",
        workspace_mcp_rel=".openhands/config.toml",
        user_mcp_rel=".openhands/config.toml",
        rules_rel=".openhands/microagents/repo.md",
        skills_rel=".openhands/microagents",
        cli_binary="openhands",
        detect_dirs=(".openhands",),
        notes_zh="OpenHands (原 OpenDevin) 自主研发 Agent；使用 TOML 配置 .openhands/config.toml 与 microagents。",
        notes_en="OpenHands autonomous coding agent; TOML config in .openhands/config.toml and microagents rules.",
    ),
    HarnessSpec(
        name="devin",
        display_name="Sweep / Devin CLI",
        category="cli",
        aliases=("devin", "sweep"),
        config_format="yaml",
        mcp_key="mcp_servers",
        default_scope="workspace",
        workspace_mcp_rel=".devin/config.yaml",
        user_mcp_rel=".config/devin/config.yaml",
        rules_rel="AGENTS.md",
        skills_rel=".devin/playbooks",
        cli_binary="devin",
        detect_dirs=(".devin", ".config/devin"),
        notes_zh="Devin / Sweep 风格自主 CLI；YAML 配置位于 .devin/config.yaml，读取 AGENTS.md 与 playbooks。",
        notes_en="Devin / Sweep-style autonomous CLI; YAML config at .devin/config.yaml with AGENTS.md & playbooks.",
    ),
    # ── Desktop MCP Hosts ────────────────────────────────────────────────────
    HarnessSpec(
        name="claude-desktop",
        display_name="Claude Desktop",
        category="desktop",
        aliases=("claude-desktop", "claudedesktop"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="user",
        workspace_mcp_rel=".claude-desktop/claude_desktop_config.json",
        user_mcp_rel="Library/Application Support/Claude/claude_desktop_config.json",
        rules_rel="CLAUDE.md",
        skills_rel=".claude/skills",
        cli_binary=None,
        detect_dirs=("Library/Application Support/Claude", ".config/Claude"),
        notes_zh="Anthropic Claude 桌面客户端；macOS 默认配置路径为 ~/Library/Application Support/Claude/claude_desktop_config.json。",
        notes_en="Anthropic Claude Desktop app; macOS config at ~/Library/Application Support/Claude/claude_desktop_config.json.",
    ),
    HarnessSpec(
        name="cherry-studio",
        display_name="Cherry Studio",
        category="desktop",
        aliases=("cherry-studio", "cherrystudio", "cherry"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="user",
        workspace_mcp_rel=".cherry-studio/mcp.json",
        user_mcp_rel=".cherry-studio/mcp.json",
        rules_rel="AGENTS.md",
        skills_rel=".agents/skills",
        cli_binary=None,
        detect_dirs=(".cherry-studio", "Library/Application Support/CherryStudio"),
        notes_zh="Cherry Studio 多模型桌面客户端；可直接导入 mcpServers JSON 配置。",
        notes_en="Cherry Studio multi-LLM desktop host; imports standard mcpServers JSON configuration.",
    ),
    HarnessSpec(
        name="lm-studio",
        display_name="LM Studio",
        category="desktop",
        aliases=("lm-studio", "lmstudio", "lms"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="user",
        workspace_mcp_rel=".lmstudio/mcp.json",
        user_mcp_rel=".lmstudio/mcp.json",
        rules_rel="AGENTS.md",
        skills_rel=".agents/skills",
        cli_binary="lms",
        detect_dirs=(".lmstudio", ".cache/lm-studio"),
        notes_zh="LM Studio 本地大模型桌面主机；原生读取 ~/.lmstudio/mcp.json。",
        notes_en="LM Studio local LLM desktop host; natively loads ~/.lmstudio/mcp.json.",
    ),
    HarnessSpec(
        name="chatwise",
        display_name="Jan / ChatWise",
        category="desktop",
        aliases=("chatwise", "jan", "jan-ai"),
        config_format="json",
        mcp_key="mcpServers",
        default_scope="user",
        workspace_mcp_rel=".chatwise/mcp.json",
        user_mcp_rel=".chatwise/mcp.json",
        rules_rel="AGENTS.md",
        skills_rel=".agents/skills",
        cli_binary=None,
        detect_dirs=(".chatwise", "jan"),
        notes_zh="Jan / ChatWise 轻量桌面 MCP 客户端；导入标准 mcpServers JSON 即可调用全部学术数据源。",
        notes_en="Jan / ChatWise lightweight desktop MCP hosts; import standard mcpServers JSON.",
    ),
)

HARNESS_REGISTRY: dict[str, HarnessSpec] = {spec.name: spec for spec in _RAW_SPECS}
# Backward-compatible alias exported in v0.5
HARNESS_SPECS: dict[str, HarnessSpec] = HARNESS_REGISTRY
CANONICAL_HARNESSES: tuple[str, ...] = tuple(HARNESS_REGISTRY.keys())

HARNESS_ALIASES: dict[str, str] = {}
for _spec in _RAW_SPECS:
    HARNESS_ALIASES[_spec.name] = _spec.name
    HARNESS_ALIASES[_spec.name.lower()] = _spec.name
    for _alias in _spec.aliases:
        HARNESS_ALIASES[_alias] = _spec.name
        HARNESS_ALIASES[_alias.lower()] = _spec.name

_RULES_TEMPLATE_HARNESSES: frozenset[str] = frozenset({
    "windsurf",
    "cline",
    "roo",
    "continue",
    "goose",
    "void",
    "augment",
})


def _default_project_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def _platform_user_mcp_rel(
    harness_name: str,
    default_rel: str,
    sys_platform: str | None = None,
) -> str:
    """Return OS-aware user-scope MCP config relative path under ``home_dir``."""
    plat = (sys_platform or sys.platform).lower()
    if harness_name == "copilot":
        if plat == "darwin":
            return "Library/Application Support/Code/User/mcp.json"
        if plat.startswith("win"):
            return "AppData/Roaming/Code/User/mcp.json"
        return ".config/Code/User/mcp.json"
    if harness_name == "claude-desktop":
        if plat == "darwin":
            return "Library/Application Support/Claude/claude_desktop_config.json"
        if plat.startswith("win"):
            return "AppData/Roaming/Claude/claude_desktop_config.json"
        return ".config/Claude/claude_desktop_config.json"
    return default_rel


def _validate_category(category: str | None) -> str | None:
    if category is None:
        return None
    cleaned = str(category).strip().lower()
    if not cleaned or cleaned == "all":
        return None
    if cleaned not in HARNESS_CATEGORIES:
        raise ValueError(
            f"Unknown harness category: {category!r}. "
            f"Valid categories: {', '.join(HARNESS_CATEGORIES)}."
        )
    return cleaned


def list_supported_harnesses(category: str | None = None) -> list[dict[str, Any]]:
    """Return structured metadata for all supported harnesses (optionally filtered by category)."""
    cat = _validate_category(category)
    items: list[dict[str, Any]] = []
    for name in CANONICAL_HARNESSES:
        spec = HARNESS_REGISTRY[name]
        if cat is not None and spec.category != cat:
            continue
        items.append({
            "name": spec.name,
            "display_name": spec.display_name,
            "category": spec.category,
            "aliases": list(spec.aliases),
            "config_format": spec.config_format,
            "mcp_key": spec.mcp_key,
            "default_scope": spec.default_scope,
            "workspace_mcp_rel": spec.workspace_mcp_rel,
            "user_mcp_rel": _platform_user_mcp_rel(spec.name, spec.user_mcp_rel),
            "rules_rel": spec.rules_rel,
            "skills_rel": spec.skills_rel,
            "cli_binary": spec.cli_binary,
            "notes_zh": spec.notes_zh,
            "notes_en": spec.notes_en,
        })
    return items


def resolve_harness_targets(
    target: str,
    *,
    category: str | None = None,
) -> list[str]:
    """Resolve a target string or alias (including ``all`` or comma-separated) to canonical names."""
    cat = _validate_category(category)
    raw = str(target or "").strip()
    if not raw:
        raise ValueError(
            "Target harness cannot be empty. "
            f"Valid targets: {', '.join(CANONICAL_HARNESSES[:8])}... ({len(CANONICAL_HARNESSES)} total), "
            "all (aliases: cc, wb, agy, 反重力)."
        )

    def _category_pool() -> list[str]:
        if cat is None:
            return list(CANONICAL_HARNESSES)
        return [n for n in CANONICAL_HARNESSES if HARNESS_REGISTRY[n].category == cat]

    lowered = raw.lower()
    if lowered == "all":
        return _category_pool()

    parts = [p.strip() for p in re.split(r"[,+\s]+", raw) if p.strip()]
    resolved: list[str] = []
    for part in parts:
        key = part.lower()
        if key == "all":
            return _category_pool()
        canonical = HARNESS_ALIASES.get(key) or HARNESS_ALIASES.get(part)
        if canonical is None:
            sample = ", ".join(CANONICAL_HARNESSES[:10])
            raise ValueError(
                f"Unknown IDE/harness target: {part!r}. "
                f"Supported ({len(CANONICAL_HARNESSES)} total, e.g. {sample}, ...), all. "
                "Run `finai setup-ide --list` to view all targets."
            )
        if cat is not None and HARNESS_REGISTRY[canonical].category != cat:
            raise ValueError(
                f"Target {canonical!r} belongs to category {HARNESS_REGISTRY[canonical].category!r}, "
                f"which does not match --category {cat!r}."
            )
        if canonical not in resolved:
            resolved.append(canonical)
    return resolved


def _resolve_config_path(
    spec: HarnessSpec,
    project_root: Path,
    home_dir: Path,
    scope: str = "default",
) -> Path:
    effective_scope = spec.default_scope if scope == "default" else scope
    if effective_scope not in ("workspace", "user"):
        raise ValueError(f"Invalid scope: {scope!r}. Expected 'default', 'workspace', or 'user'.")
    if effective_scope == "workspace":
        return project_root / spec.workspace_mcp_rel
    return home_dir / _platform_user_mcp_rel(spec.name, spec.user_mcp_rel)


def _resolve_python_executable(
    project_root: Path,
    python_executable: str | Path | None = None,
) -> str:
    if python_executable:
        return str(Path(python_executable))
    for candidate in (
        project_root / ".venv" / "bin" / "python",
        project_root / ".venv" / "Scripts" / "python.exe",
    ):
        if candidate.exists():
            return str(candidate)
    return sys.executable


def _format_server_entry(
    spec: HarnessSpec,
    py_exec: str,
    mcp_servers_dir: Path,
    module: str,
) -> dict[str, Any]:
    """Build a harness-accurate MCP server entry dict without hardcoded secrets."""
    inline_args = [
        "-c",
        (
            "import asyncio, inspect, sys; "
            f"sys.path.insert(0, {str(mcp_servers_dir.parent)!r}); "
            f"from mcp_servers.{module}.server import main; "
            "_r = main(); asyncio.run(_r) if inspect.iscoroutine(_r) else None"
        ),
    ]
    if spec.entry_style == "vscode":
        return {
            "type": "stdio",
            "command": py_exec,
            "args": inline_args,
            "env": {},
        }
    if spec.entry_style == "zed":
        return {
            "source": "custom",
            "command": py_exec,
            "args": inline_args,
            "env": {},
        }
    if spec.entry_style == "opencode":
        return {
            "type": "local",
            "command": [py_exec, *inline_args],
            "environment": {},
            "enabled": True,
        }
    if spec.entry_style == "goose":
        return {
            "type": "stdio",
            "cmd": py_exec,
            "args": inline_args,
            "envs": {},
            "enabled": True,
        }
    return {
        "command": py_exec,
        "args": inline_args,
        "env": {},
    }


def _discover_mcp_entries(
    project_root: Path,
    profile: str = "academic",
    python_executable: str | Path | None = None,
    spec: HarnessSpec | None = None,
) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """Build MCP server config entries by reusing ``scripts/register_mcp_servers.py``."""
    from scripts.register_mcp_servers import (
        discover_servers,
        resolve_profile_server_keys,
    )

    servers = discover_servers()
    all_keys = {s["mcp_key"] for s in servers if s.get("mcp_key") and not s.get("external")}
    allowed_keys = resolve_profile_server_keys(profile, all_keys)

    py_exec = _resolve_python_executable(project_root, python_executable)
    mcp_servers_dir = (project_root / "mcp_servers").resolve()
    effective_spec = spec or HARNESS_REGISTRY["claude-code"]

    entries: dict[str, dict[str, Any]] = {}
    for srv in servers:
        if srv.get("external"):
            continue
        mcp_key = srv.get("mcp_key")
        module = srv.get("module")
        if not mcp_key or not module:
            continue
        if allowed_keys is not None and mcp_key not in allowed_keys:
            continue
        entries[mcp_key] = _format_server_entry(
            effective_spec,
            py_exec=py_exec,
            mcp_servers_dir=mcp_servers_dir,
            module=module,
        )

    return entries, sorted(entries.keys())


def _toml_escape_str(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _toml_format_value(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, str):
        return _toml_escape_str(value)
    if isinstance(value, list):
        return "[" + ", ".join(_toml_format_value(v) for v in value) + "]"
    if isinstance(value, dict):
        items = ", ".join(f"{_toml_format_key(str(k))} = {_toml_format_value(v)}" for k, v in value.items())
        return "{ " + items + " }" if items else "{}"
    return _toml_escape_str(str(value))


def _toml_format_key(key: str) -> str:
    if re.fullmatch(r"[A-Za-z0-9_-]+", key):
        return key
    return _toml_escape_str(key)


def _serialize_toml_table(data: dict[str, Any], prefix: tuple[str, ...] = ()) -> str:
    """Serialize a nested dict cleanly to valid TOML (stdlib-only, verified by tomllib)."""
    lines: list[str] = []
    scalar_items: list[tuple[str, Any]] = []
    table_items: list[tuple[str, dict[str, Any]]] = []

    for k, v in data.items():
        if isinstance(v, dict):
            table_items.append((k, v))
        else:
            scalar_items.append((k, v))

    if prefix and (scalar_items or not table_items):
        header = ".".join(_toml_format_key(p) for p in prefix)
        lines.append(f"[{header}]")

    for k, v in scalar_items:
        lines.append(f"{_toml_format_key(k)} = {_toml_format_value(v)}")

    for k, v in table_items:
        if lines and lines[-1] != "":
            lines.append("")
        sub = _serialize_toml_table(v, prefix + (k,))
        if sub:
            lines.append(sub)

    return "\n".join(lines)


def serialize_codex_toml(config: dict[str, Any]) -> str:
    """Serialize a TOML config dict to valid TOML and verify with ``tomllib``."""
    rendered = _serialize_toml_table(config).rstrip() + "\n"
    tomllib.loads(rendered)
    return rendered


def serialize_yaml_config(config: dict[str, Any]) -> str:
    """Serialize a YAML config dict to valid YAML and verify with ``yaml.safe_load``."""
    rendered = yaml.safe_dump(
        config,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=120,
    )
    parsed = yaml.safe_load(rendered)
    if not isinstance(parsed, dict):
        raise ValueError("Serialized YAML config did not round-trip to a mapping.")
    return rendered


def _rules_template_for(spec: HarnessSpec) -> str | None:
    if spec.name not in _RULES_TEMPLATE_HARNESSES:
        return None
    return (
        f"# FinAI Research Workflow — {spec.display_name} Rules\n\n"
        "Follow `AGENTS.md` in the repository root for all research workflows:\n"
        "- Never fabricate citations, coefficients, or datasets.\n"
        "- Never silently enable Mock / synthetic data (`allow_synthetic=False`).\n"
        "- Use `finai lab` / `scripts/research_framework/enhanced_pipeline.py` for empirics.\n"
        "- Run `finai audit output/empirical_package.json` before drafting causal claims.\n"
        "- Run `finai doctor` to diagnose LLM & MCP configuration.\n"
    )


def detect_installed_harnesses(
    home_dir: str | Path | None = None,
    project_root: str | Path | None = None,
    *,
    check_path_binaries: bool = True,
    category: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Detect which supported IDEs / extensions / CLI agents / desktop hosts are present locally."""
    cat = _validate_category(category)
    home = Path(home_dir).resolve() if home_dir is not None else Path.home()
    root = Path(project_root).resolve() if project_root is not None else _default_project_root()

    results: dict[str, dict[str, Any]] = {}
    for name in CANONICAL_HARNESSES:
        spec = HARNESS_REGISTRY[name]
        if cat is not None and spec.category != cat:
            continue

        ws_mcp = root / spec.workspace_mcp_rel
        user_mcp = home / _platform_user_mcp_rel(spec.name, spec.user_mcp_rel)
        rules_path = root / spec.rules_rel
        skills_path = root / spec.skills_rel

        signals: list[str] = []
        if ws_mcp.exists():
            signals.append(f"workspace_mcp:{ws_mcp}")
        if user_mcp.exists():
            signals.append(f"user_mcp:{user_mcp}")
        if user_mcp.parent.exists() and user_mcp.parent != home:
            signals.append(f"user_dir:{user_mcp.parent}")
        for rel_dir in spec.detect_dirs:
            candidate = home / rel_dir
            sig = f"user_dir:{candidate}"
            if candidate.exists() and sig not in signals:
                signals.append(sig)

        cli_path: str | None = None
        if check_path_binaries and spec.cli_binary:
            cli_path = shutil.which(spec.cli_binary)
            if cli_path:
                signals.append(f"cli:{cli_path}")

        default_cfg = _resolve_config_path(spec, root, home, scope="default")
        results[name] = {
            "name": name,
            "display_name": spec.display_name,
            "category": spec.category,
            "aliases": list(spec.aliases),
            "installed": bool(signals),
            "signals": signals,
            "cli_found": cli_path,
            "config_format": spec.config_format,
            "mcp_key": spec.mcp_key,
            "default_config_path": str(default_cfg),
            "config_exists": default_cfg.exists(),
            "rules_path": str(rules_path),
            "rules_exists": rules_path.exists(),
            "skills_path": str(skills_path),
            "skills_exists": skills_path.exists(),
        }
    return results


def _serialize_payload(fmt: str, payload: dict[str, Any]) -> str:
    if fmt == "toml":
        return serialize_codex_toml(payload)
    if fmt == "yaml":
        return serialize_yaml_config(payload)
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def generate_harness_config(
    target: str,
    project_root: str | Path | None = None,
    profile: str = "academic",
    *,
    home_dir: str | Path | None = None,
    scope: str = "default",
    python_executable: str | Path | None = None,
) -> dict[str, Any]:
    """Generate clean JSON/TOML/YAML MCP + rules + skills payload for a single harness target."""
    targets = resolve_harness_targets(target)
    if len(targets) != 1:
        raise ValueError(
            f"generate_harness_config expects a single harness target, got {target!r} -> {targets}. "
            "Use install_harness(..., target='all') or iterate over CANONICAL_HARNESSES."
        )
    canonical = targets[0]
    spec = HARNESS_REGISTRY[canonical]
    root = Path(project_root).resolve() if project_root is not None else _default_project_root()
    home = Path(home_dir).resolve() if home_dir is not None else Path.home()

    mcp_entries, server_keys = _discover_mcp_entries(
        project_root=root,
        profile=profile,
        python_executable=python_executable,
        spec=spec,
    )
    config_path = _resolve_config_path(spec, root, home, scope=scope)
    if spec.entry_style == "continue":
        payload_dict: dict[str, Any] = {
            spec.mcp_key: [{"name": k, **v} for k, v in mcp_entries.items()]
        }
    else:
        payload_dict = {spec.mcp_key: mcp_entries}
    serialized = _serialize_payload(spec.config_format, payload_dict)

    rules_path = root / spec.rules_rel
    skills_path = root / spec.skills_rel

    return {
        "target": canonical,
        "display_name": spec.display_name,
        "category": spec.category,
        "aliases": list(spec.aliases),
        "profile": profile,
        "format": spec.config_format,
        "mcp_key": spec.mcp_key,
        "scope": spec.default_scope if scope == "default" else scope,
        "config_path": str(config_path),
        "rules_path": str(rules_path),
        "rules_exists": rules_path.exists(),
        "rules_template": _rules_template_for(spec),
        "skills_path": str(skills_path),
        "skills_exists": skills_path.exists(),
        "server_count": len(server_keys),
        "server_keys": server_keys,
        "payload": payload_dict,
        "serialized": serialized,
        "notes_zh": spec.notes_zh,
        "notes_en": spec.notes_en,
    }


def _create_backup(path: Path) -> Path:
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    candidate = path.with_name(f"{path.name}.{ts}.bak")
    counter = 1
    while candidate.exists():
        candidate = path.with_name(f"{path.name}.{ts}.{counter}.bak")
        counter += 1
    shutil.copy2(path, candidate)
    return candidate


def _merge_mapping_section(
    existing_data: dict[str, Any],
    incoming_servers: dict[str, dict[str, Any]],
    mcp_key: str,
    existing_path: Path,
    fmt_label: str,
) -> tuple[dict[str, Any], list[str], list[str], list[str]]:
    existing_section = existing_data.get(mcp_key)
    if existing_section is not None and not isinstance(existing_section, dict):
        raise ValueError(f"Existing {mcp_key!r} in {existing_path} is not a {fmt_label} mapping/object.")
    merged_servers = dict(existing_section or {})

    added: list[str] = []
    updated: list[str] = []
    preserved = sorted(k for k in merged_servers if k not in incoming_servers)

    for key, entry in incoming_servers.items():
        if key in merged_servers:
            updated.append(key)
        else:
            added.append(key)
        merged_servers[key] = entry

    merged_doc = dict(existing_data)
    merged_doc[mcp_key] = merged_servers
    return merged_doc, sorted(added), sorted(updated), preserved


def _merge_json_config(
    existing_path: Path,
    incoming_servers: dict[str, dict[str, Any]],
    mcp_key: str = "mcpServers",
) -> tuple[dict[str, Any], list[str], list[str], list[str]]:
    """Safely merge incoming MCP servers into an existing JSON config file."""
    existing_data: dict[str, Any] = {}
    if existing_path.exists():
        raw = existing_path.read_text(encoding="utf-8").strip()
        if raw:
            parsed = json.loads(raw)
            if not isinstance(parsed, dict):
                raise ValueError(f"Existing JSON config at {existing_path} is not a JSON object.")
            existing_data = parsed
    return _merge_mapping_section(existing_data, incoming_servers, mcp_key, existing_path, "JSON")


def _merge_toml_config(
    existing_path: Path,
    incoming_servers: dict[str, dict[str, Any]],
    mcp_key: str = "mcp_servers",
) -> tuple[dict[str, Any], list[str], list[str], list[str]]:
    """Safely merge incoming MCP servers into an existing TOML config file."""
    existing_data: dict[str, Any] = {}
    if existing_path.exists():
        raw = existing_path.read_text(encoding="utf-8").strip()
        if raw:
            parsed = tomllib.loads(raw)
            if not isinstance(parsed, dict):
                raise ValueError(f"Existing TOML config at {existing_path} is not a TOML table.")
            existing_data = parsed
    return _merge_mapping_section(existing_data, incoming_servers, mcp_key, existing_path, "TOML")


def _merge_yaml_config(
    existing_path: Path,
    incoming_servers: dict[str, dict[str, Any]] | list[dict[str, Any]],
    mcp_key: str = "mcpServers",
    *,
    as_list: bool = False,
) -> tuple[dict[str, Any], list[str], list[str], list[str]]:
    """Safely merge incoming MCP servers into an existing YAML config file.

    Supports both mapping-style sections (e.g. Block Goose ``extensions: {...}``)
    and Continue 1.0 list-of-dicts sections (``mcpServers: [{name: ..., command: ...}]``).
    """
    existing_data: dict[str, Any] = {}
    if existing_path.exists():
        raw = existing_path.read_text(encoding="utf-8").strip()
        if raw:
            parsed = yaml.safe_load(raw)
            if parsed is not None:
                if not isinstance(parsed, dict):
                    raise ValueError(f"Existing YAML config at {existing_path} is not a YAML mapping.")
                existing_data = parsed

    if isinstance(incoming_servers, list):
        incoming_map: dict[str, dict[str, Any]] = {
            str(item["name"]): {k: v for k, v in item.items() if k != "name"}
            for item in incoming_servers
            if isinstance(item, dict) and item.get("name")
        }
        as_list = True
    else:
        incoming_map = dict(incoming_servers)

    existing_section = existing_data.get(mcp_key)
    if as_list or isinstance(existing_section, list):
        if existing_section is not None and not isinstance(existing_section, (list, dict)):
            raise ValueError(f"Existing {mcp_key!r} in {existing_path} is not a YAML list or mapping.")
        existing_list: list[dict[str, Any]] = []
        if isinstance(existing_section, list):
            for item in existing_section:
                if not isinstance(item, dict) or not item.get("name"):
                    raise ValueError(f"Existing {mcp_key!r} list item in {existing_path} lacks 'name'.")
                existing_list.append(dict(item))
        elif isinstance(existing_section, dict):
            for k, v in existing_section.items():
                if isinstance(v, dict):
                    existing_list.append({"name": str(k), **v})

        idx_by_name = {str(item["name"]): i for i, item in enumerate(existing_list)}
        added: list[str] = []
        updated: list[str] = []
        preserved = sorted(n for n in idx_by_name if n not in incoming_map)

        for key, entry in incoming_map.items():
            full_item = {"name": key, **entry}
            if key in idx_by_name:
                existing_list[idx_by_name[key]] = full_item
                updated.append(key)
            else:
                existing_list.append(full_item)
                added.append(key)

        merged_doc = dict(existing_data)
        merged_doc[mcp_key] = existing_list
        return merged_doc, sorted(added), sorted(updated), preserved

    return _merge_mapping_section(existing_data, incoming_map, mcp_key, existing_path, "YAML")


def install_harness(
    target: str,
    project_root: str | Path | None = None,
    home_dir: str | Path | None = None,
    dry_run: bool = True,
    backup: bool = True,
    *,
    profile: str = "academic",
    scope: str = "default",
    python_executable: str | Path | None = None,
    write_rules: bool = False,
    category: str | None = None,
) -> dict[str, Any]:
    """Install (or dry-run preview) FinAI MCP & rules configuration for one or all harnesses.

    Safely merges into existing JSON/TOML/YAML config files without clobbering
    unrelated user MCP servers, creating a timestamped ``.bak`` backup when
    ``backup=True`` and ``dry_run=False``.
    """
    targets = resolve_harness_targets(target, category=category)
    root = Path(project_root).resolve() if project_root is not None else _default_project_root()
    home = Path(home_dir).resolve() if home_dir is not None else Path.home()

    per_target_results: list[dict[str, Any]] = []
    for canonical in targets:
        generated = generate_harness_config(
            target=canonical,
            project_root=root,
            profile=profile,
            home_dir=home,
            scope=scope,
            python_executable=python_executable,
        )
        cfg_path = Path(generated["config_path"])
        fmt = generated["format"]
        mcp_key = generated["mcp_key"]
        incoming = generated["payload"][mcp_key]

        if fmt == "toml":
            merged_doc, added, updated, preserved = _merge_toml_config(cfg_path, incoming, mcp_key=mcp_key)
        elif fmt == "yaml":
            spec = HARNESS_REGISTRY[canonical]
            merged_doc, added, updated, preserved = _merge_yaml_config(
                cfg_path,
                incoming,
                mcp_key=mcp_key,
                as_list=(spec.entry_style == "continue"),
            )
        else:
            merged_doc, added, updated, preserved = _merge_json_config(cfg_path, incoming, mcp_key=mcp_key)

        rendered = _serialize_payload(fmt, merged_doc)

        backup_path: str | None = None
        rules_written: str | None = None
        existed_before = cfg_path.exists()

        if not dry_run:
            cfg_path.parent.mkdir(parents=True, exist_ok=True)
            if existed_before and backup:
                backup_path = str(_create_backup(cfg_path))
            cfg_path.write_text(rendered, encoding="utf-8")

            if write_rules and generated["rules_template"]:
                rules_file = Path(generated["rules_path"])
                if not rules_file.exists():
                    rules_file.parent.mkdir(parents=True, exist_ok=True)
                    rules_file.write_text(generated["rules_template"], encoding="utf-8")
                    rules_written = str(rules_file)

        per_target_results.append({
            "target": canonical,
            "display_name": generated["display_name"],
            "category": generated["category"],
            "format": fmt,
            "mcp_key": mcp_key,
            "config_path": str(cfg_path),
            "existed_before": existed_before,
            "dry_run": dry_run,
            "wrote_file": not dry_run,
            "backup_path": backup_path,
            "rules_path": generated["rules_path"],
            "rules_written": rules_written,
            "skills_path": generated["skills_path"],
            "added_servers": added,
            "updated_servers": updated,
            "preserved_servers": preserved,
            "total_servers": len(added) + len(updated) + len(preserved),
            "rendered": rendered,
        })

    mode_label = "DRY-RUN preview" if dry_run else "APPLIED"
    summary = (
        f"[{mode_label}] profile={profile} targets={','.join(targets[:6])}"
        f"{'...' if len(targets) > 6 else ''} ({len(per_target_results)} harness(es))"
    )
    return {
        "ok": True,
        "dry_run": dry_run,
        "profile": profile,
        "category": _validate_category(category),
        "targets": targets,
        "results": per_target_results,
        "summary": summary,
    }


def render_setup_guide_markdown(
    target: str = "all",
    project_root: str | Path | None = None,
    profile: str = "academic",
    *,
    category: str | None = None,
) -> str:
    """Render a copy-pasteable Markdown setup guide grouped by category for one or all harnesses."""
    targets = resolve_harness_targets(target, category=category)
    root = Path(project_root).resolve() if project_root is not None else _default_project_root()

    lines: list[str] = [
        "# FinAI Multi-IDE / Agent Harness Setup Guide",
        "",
        f"- **Profile**: `{profile}`",
        f"- **Covered Harnesses**: {len(targets)} / {len(CANONICAL_HARNESSES)}",
        "",
        "## Quick One-Liners",
        "",
        "```bash",
        "# List all 36 supported IDEs / extensions / CLI agents / desktop hosts",
        "finai setup-ide --list",
        "",
        "# Detect locally installed IDEs / harnesses",
        "finai setup-ide --detect",
        "",
        f"# Dry-run preview (no files modified) for profile={profile}",
        f"finai setup-ide --target {target} --profile {profile} --dry-run",
        "",
        "# Apply safely (merges with existing MCP servers & creates .bak backup)",
        f"finai setup-ide --target {target} --profile {profile} --apply",
        "",
        "# Verify environment",
        "finai doctor",
        "```",
        "",
        "## Quick-Reference Matrix",
        "",
        "| Harness | Category | Format (`mcp_key`) | Workspace / User Config | Rules |",
        "|---|---|---|---|---|",
    ]

    for canonical in targets:
        spec = HARNESS_REGISTRY[canonical]
        lines.append(
            f"| **{spec.display_name}** (`{canonical}`) | `{spec.category}` | "
            f"`{spec.config_format.upper()}` (`{spec.mcp_key}`) | "
            f"`{spec.workspace_mcp_rel}` / `~/{spec.user_mcp_rel}` | `{spec.rules_rel}` |"
        )
    lines.append("")

    by_category: dict[str, list[str]] = {cat: [] for cat in HARNESS_CATEGORIES}
    for canonical in targets:
        by_category[HARNESS_REGISTRY[canonical].category].append(canonical)

    for cat in HARNESS_CATEGORIES:
        cat_targets = by_category[cat]
        if not cat_targets:
            continue
        zh_label, en_label = CATEGORY_LABELS[cat]
        lines.extend([f"## {zh_label} · {en_label} (`{cat}`)", ""])
        for canonical in cat_targets:
            cfg = generate_harness_config(
                target=canonical,
                project_root=root,
                profile=profile,
            )
            spec = HARNESS_REGISTRY[canonical]
            lang = cfg["format"]
            mcp_key = cfg["mcp_key"]
            sample_keys = cfg["server_keys"][:3]
            raw_section = cfg["payload"][mcp_key]
            sample_payload: dict[str, Any]
            if isinstance(raw_section, list):
                sample_payload = {
                    mcp_key: [item for item in raw_section if item.get("name") in sample_keys]
                }
            else:
                sample_payload = {
                    mcp_key: {k: raw_section[k] for k in sample_keys}
                }
            snippet = _serialize_payload(lang, sample_payload).rstrip()

            lines.extend([
                f"### {spec.display_name} (`{canonical}`)",
                "",
                f"- **Aliases**: `{', '.join(spec.aliases)}`",
                f"- **MCP Config**: `{spec.workspace_mcp_rel}` (workspace) / `~/{spec.user_mcp_rel}` (user)",
                f"- **Format / Key**: `{spec.config_format.upper()}` / `{spec.mcp_key}`",
                f"- **Rules**: `{spec.rules_rel}`",
                f"- **Skills**: `{spec.skills_rel}`",
                f"- **Servers ({profile})**: {cfg['server_count']} servers",
                f"- **Note**: {spec.notes_zh}",
                "",
                "```bash",
                f"finai setup-ide --target {spec.aliases[0]} --profile {profile} --apply",
                "```",
                "",
                f"Sample snippet ({len(sample_keys)} of {cfg['server_count']} servers):",
                "",
                f"```{lang}",
                snippet,
                "```",
                "",
            ])

    return "\n".join(lines).rstrip() + "\n"
