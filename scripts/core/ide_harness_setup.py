"""Multi-IDE / Agent Harness one-click setup & MCP/rules/skills importer.

Supports all 5 mainstream AI coding IDEs / agent harnesses:
  1. Claude Code (``cc`` / ``claude-code``):
     - Rules:  ``CLAUDE.md``
     - MCP:    ``.mcp.json`` (workspace) or ``~/.claude.json`` (user)
     - Skills: ``.claude/skills/``
  2. OpenAI Codex (``codex``):
     - Rules:  ``AGENTS.md``
     - MCP:    ``.codex/config.toml`` (workspace) or ``~/.codex/config.toml`` (user)
     - Skills: ``.agents/skills/``
  3. Windsurf / Workbench (``wb`` / ``windsurf`` / ``workbench``):
     - Rules:  ``.windsurfrules`` / ``.windsurf/rules/``
     - MCP:    ``~/.codeium/windsurf/mcp_config.json`` (user) or ``.windsurf/mcp_config.json`` (workspace)
     - Skills: ``.windsurf/rules/``
  4. Cursor (``cursor``):
     - Rules:  ``.cursor/rules/``
     - MCP:    ``.cursor/mcp.json`` (workspace) or ``~/.cursor/mcp.json`` (user)
     - Skills: ``.cursor/skills/``
  5. Antigravity / 反重力 (``antigravity`` / ``agy`` / ``反重力``):
     - Rules:  ``AGENTS.md``
     - MCP:    ``~/.gemini/antigravity/mcp_config.json`` (user) or ``.gemini/antigravity/mcp_config.json`` (workspace)
     - Skills: ``.agents/skills/`` (plus Antigravity plugin/skill discovery)

All MCP server definitions are dynamically reused from
``scripts/register_mcp_servers.py`` and ``config/mcp_profiles.json`` —
zero hardcoded secrets or API keys.
"""

from __future__ import annotations

__all__ = [
    "CANONICAL_HARNESSES",
    "HARNESS_ALIASES",
    "HARNESS_SPECS",
    "HarnessSpec",
    "detect_installed_harnesses",
    "generate_harness_config",
    "install_harness",
    "render_setup_guide_markdown",
    "resolve_harness_targets",
    "serialize_codex_toml",
]

import json
import re
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    import tomllib
except ImportError:  # pragma: no cover - Python 3.10 fallback
    import tomli as tomllib  # type: ignore[no-redef]


CANONICAL_HARNESSES: tuple[str, ...] = (
    "claude-code",
    "codex",
    "windsurf",
    "cursor",
    "antigravity",
)

HARNESS_ALIASES: dict[str, str] = {
    "cc": "claude-code",
    "claude": "claude-code",
    "claude-code": "claude-code",
    "claude_code": "claude-code",
    "claudecode": "claude-code",
    "codex": "codex",
    "openai-codex": "codex",
    "openai_codex": "codex",
    "wb": "windsurf",
    "windsurf": "windsurf",
    "workbench": "windsurf",
    "codeium": "windsurf",
    "cursor": "cursor",
    "antigravity": "antigravity",
    "agy": "antigravity",
    "反重力": "antigravity",
}


@dataclass(frozen=True)
class HarnessSpec:
    """Static metadata describing an IDE / agent harness."""

    name: str
    display_name: str
    aliases: tuple[str, ...]
    config_format: str  # "json" | "toml"
    default_scope: str  # "workspace" | "user"
    workspace_mcp_rel: str
    user_mcp_rel: str
    rules_rel: str
    skills_rel: str
    cli_binary: str | None
    notes_zh: str
    notes_en: str


HARNESS_SPECS: dict[str, HarnessSpec] = {
    "claude-code": HarnessSpec(
        name="claude-code",
        display_name="Claude Code (CC)",
        aliases=("cc", "claude-code", "claude"),
        config_format="json",
        default_scope="workspace",
        workspace_mcp_rel=".mcp.json",
        user_mcp_rel=".claude.json",
        rules_rel="CLAUDE.md",
        skills_rel=".claude/skills",
        cli_binary="claude",
        notes_zh="自动读取仓库根目录 CLAUDE.md、.mcp.json 与 .claude/skills/；用户级配置位于 ~/.claude.json。",
        notes_en="Auto-loads CLAUDE.md, .mcp.json, and .claude/skills/ from repo root; user-level config is ~/.claude.json.",
    ),
    "codex": HarnessSpec(
        name="codex",
        display_name="OpenAI Codex",
        aliases=("codex", "openai-codex"),
        config_format="toml",
        default_scope="workspace",
        workspace_mcp_rel=".codex/config.toml",
        user_mcp_rel=".codex/config.toml",
        rules_rel="AGENTS.md",
        skills_rel=".agents/skills",
        cli_binary="codex",
        notes_zh="自动读取 AGENTS.md 与 .codex/config.toml（TOML 格式）；可将 .claude/skills 链接至 .agents/skills/。",
        notes_en="Auto-loads AGENTS.md and .codex/config.toml (TOML format); skills live under .agents/skills/.",
    ),
    "windsurf": HarnessSpec(
        name="windsurf",
        display_name="Windsurf / Workbench (WB)",
        aliases=("wb", "windsurf", "workbench"),
        config_format="json",
        default_scope="user",
        workspace_mcp_rel=".windsurf/mcp_config.json",
        user_mcp_rel=".codeium/windsurf/mcp_config.json",
        rules_rel=".windsurfrules",
        skills_rel=".windsurf/rules",
        cli_binary="windsurf",
        notes_zh="全局 MCP 配置位于 ~/.codeium/windsurf/mcp_config.json（支持 --scope workspace 写入 .windsurf/mcp_config.json）；规则文件为 .windsurfrules / .windsurf/rules/。",
        notes_en="Global MCP config is ~/.codeium/windsurf/mcp_config.json (or .windsurf/mcp_config.json with --scope workspace); rules use .windsurfrules / .windsurf/rules/.",
    ),
    "cursor": HarnessSpec(
        name="cursor",
        display_name="Cursor",
        aliases=("cursor",),
        config_format="json",
        default_scope="workspace",
        workspace_mcp_rel=".cursor/mcp.json",
        user_mcp_rel=".cursor/mcp.json",
        rules_rel=".cursor/rules",
        skills_rel=".cursor/skills",
        cli_binary="cursor",
        notes_zh="原生集成 .cursor/rules/、.cursor/mcp.json 与 .cursor/skills/；开箱即用。",
        notes_en="Native integration with .cursor/rules/, .cursor/mcp.json, and .cursor/skills/ out of the box.",
    ),
    "antigravity": HarnessSpec(
        name="antigravity",
        display_name="Antigravity / 反重力 (AGY)",
        aliases=("antigravity", "agy", "反重力"),
        config_format="json",
        default_scope="user",
        workspace_mcp_rel=".gemini/antigravity/mcp_config.json",
        user_mcp_rel=".gemini/antigravity/mcp_config.json",
        rules_rel="AGENTS.md",
        skills_rel=".agents/skills",
        cli_binary="agy",
        notes_zh="自动读取 AGENTS.md 与 ~/.gemini/antigravity/mcp_config.json；支持 .agents/skills/ 与 Antigravity Plugin/Skill 发现机制。",
        notes_en="Auto-loads AGENTS.md and ~/.gemini/antigravity/mcp_config.json; discovers skills in .agents/skills/ and Antigravity plugins.",
    ),
}


def _default_project_root() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def resolve_harness_targets(target: str) -> list[str]:
    """Resolve a target string or alias (including ``all`` or comma-separated) to canonical names."""
    raw = str(target or "").strip()
    if not raw:
        raise ValueError(
            "Target harness cannot be empty. "
            f"Valid targets: {', '.join(CANONICAL_HARNESSES)}, all (aliases: cc, wb, agy, 反重力)."
        )

    lowered = raw.lower()
    if lowered == "all":
        return list(CANONICAL_HARNESSES)

    parts = [p.strip() for p in re.split(r"[,+\s]+", raw) if p.strip()]
    resolved: list[str] = []
    for part in parts:
        key = part.lower()
        if key == "all":
            return list(CANONICAL_HARNESSES)
        canonical = HARNESS_ALIASES.get(key) or HARNESS_ALIASES.get(part)
        if canonical is None:
            valid = ", ".join(CANONICAL_HARNESSES)
            raise ValueError(
                f"Unknown IDE/harness target: {part!r}. "
                f"Supported: {valid}, all (aliases: cc, codex, wb, cursor, agy, 反重力)."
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
    return home_dir / spec.user_mcp_rel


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


def _discover_mcp_entries(
    project_root: Path,
    profile: str = "academic",
    python_executable: str | Path | None = None,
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
        entries[mcp_key] = {
            "command": py_exec,
            "args": [
                "-c",
                (
                    "import asyncio, sys; "
                    f"sys.path.insert(0, {str(mcp_servers_dir)!r}); "
                    f"from {module}.server import main; "
                    "asyncio.run(main())"
                ),
            ],
            "env": {},
        }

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
    """Serialize a Codex config dict to valid TOML and verify with ``tomllib``."""
    rendered = _serialize_toml_table(config).rstrip() + "\n"
    # Validate round-trip parseability before returning
    tomllib.loads(rendered)
    return rendered


def _windsurf_rules_template() -> str:
    return (
        "# FinAI Research Workflow — Windsurf / Workbench Rules\n\n"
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
) -> dict[str, dict[str, Any]]:
    """Detect which of the 5 supported IDEs / agent harnesses are present locally."""
    home = Path(home_dir).resolve() if home_dir is not None else Path.home()
    root = Path(project_root).resolve() if project_root is not None else _default_project_root()

    results: dict[str, dict[str, Any]] = {}
    for name in CANONICAL_HARNESSES:
        spec = HARNESS_SPECS[name]
        ws_mcp = root / spec.workspace_mcp_rel
        user_mcp = home / spec.user_mcp_rel
        rules_path = root / spec.rules_rel
        skills_path = root / spec.skills_rel

        signals: list[str] = []
        if ws_mcp.exists():
            signals.append(f"workspace_mcp:{ws_mcp}")
        if user_mcp.exists():
            signals.append(f"user_mcp:{user_mcp}")
        if user_mcp.parent.exists() and user_mcp.parent != home:
            signals.append(f"user_dir:{user_mcp.parent}")
        if name == "claude-code" and (home / ".claude").exists():
            signals.append(f"user_dir:{home / '.claude'}")
        if name == "codex" and (home / ".codex").exists():
            signals.append(f"user_dir:{home / '.codex'}")
        if name == "cursor" and (home / ".cursor").exists():
            signals.append(f"user_dir:{home / '.cursor'}")
        if name == "antigravity" and (home / ".gemini" / "antigravity").exists():
            signals.append(f"user_dir:{home / '.gemini' / 'antigravity'}")

        cli_path: str | None = None
        if check_path_binaries and spec.cli_binary:
            cli_path = shutil.which(spec.cli_binary)
            if cli_path:
                signals.append(f"cli:{cli_path}")

        default_cfg = _resolve_config_path(spec, root, home, scope="default")
        results[name] = {
            "name": name,
            "display_name": spec.display_name,
            "aliases": list(spec.aliases),
            "installed": bool(signals),
            "signals": signals,
            "cli_found": cli_path,
            "config_format": spec.config_format,
            "default_config_path": str(default_cfg),
            "config_exists": default_cfg.exists(),
            "rules_path": str(rules_path),
            "rules_exists": rules_path.exists(),
            "skills_path": str(skills_path),
            "skills_exists": skills_path.exists(),
        }
    return results


def generate_harness_config(
    target: str,
    project_root: str | Path | None = None,
    profile: str = "academic",
    *,
    home_dir: str | Path | None = None,
    scope: str = "default",
    python_executable: str | Path | None = None,
) -> dict[str, Any]:
    """Generate clean JSON/TOML MCP + rules + skills payload for a harness target."""
    targets = resolve_harness_targets(target)
    if len(targets) != 1:
        raise ValueError(
            f"generate_harness_config expects a single harness target, got {target!r} -> {targets}. "
            "Use install_harness(..., target='all') or iterate over CANONICAL_HARNESSES."
        )
    canonical = targets[0]
    spec = HARNESS_SPECS[canonical]
    root = Path(project_root).resolve() if project_root is not None else _default_project_root()
    home = Path(home_dir).resolve() if home_dir is not None else Path.home()

    mcp_entries, server_keys = _discover_mcp_entries(
        project_root=root,
        profile=profile,
        python_executable=python_executable,
    )
    config_path = _resolve_config_path(spec, root, home, scope=scope)

    if spec.config_format == "toml":
        payload_dict: dict[str, Any] = {"mcp_servers": mcp_entries}
        serialized = serialize_codex_toml(payload_dict)
    else:
        payload_dict = {"mcpServers": mcp_entries}
        serialized = json.dumps(payload_dict, indent=2, ensure_ascii=False) + "\n"

    rules_path = root / spec.rules_rel
    skills_path = root / spec.skills_rel

    return {
        "target": canonical,
        "display_name": spec.display_name,
        "aliases": list(spec.aliases),
        "profile": profile,
        "format": spec.config_format,
        "scope": spec.default_scope if scope == "default" else scope,
        "config_path": str(config_path),
        "rules_path": str(rules_path),
        "rules_exists": rules_path.exists(),
        "rules_template": _windsurf_rules_template() if canonical == "windsurf" else None,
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


def _merge_json_config(
    existing_path: Path,
    incoming_servers: dict[str, dict[str, Any]],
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

    merged_servers = dict(existing_data.get("mcpServers") or {})
    if not isinstance(existing_data.get("mcpServers", {}), dict):
        raise ValueError(f"Existing 'mcpServers' in {existing_path} is not a JSON object.")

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
    merged_doc["mcpServers"] = merged_servers
    return merged_doc, sorted(added), sorted(updated), preserved


def _merge_toml_config(
    existing_path: Path,
    incoming_servers: dict[str, dict[str, Any]],
) -> tuple[dict[str, Any], list[str], list[str], list[str]]:
    """Safely merge incoming MCP servers into an existing Codex TOML config file."""
    existing_data: dict[str, Any] = {}
    if existing_path.exists():
        raw = existing_path.read_text(encoding="utf-8").strip()
        if raw:
            existing_data = tomllib.loads(raw)

    existing_mcp = existing_data.get("mcp_servers")
    if existing_mcp is not None and not isinstance(existing_mcp, dict):
        raise ValueError(f"Existing 'mcp_servers' in {existing_path} is not a TOML table.")
    merged_servers = dict(existing_mcp or {})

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
    merged_doc["mcp_servers"] = merged_servers
    return merged_doc, sorted(added), sorted(updated), preserved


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
) -> dict[str, Any]:
    """Install (or dry-run preview) FinAI MCP & rules configuration for one or all harnesses.

    Safely merges into existing config files without clobbering unrelated user
    MCP servers, creating a timestamped ``.bak`` backup when ``backup=True``
    and ``dry_run=False``.
    """
    targets = resolve_harness_targets(target)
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

        if fmt == "toml":
            incoming = generated["payload"]["mcp_servers"]
            merged_doc, added, updated, preserved = _merge_toml_config(cfg_path, incoming)
            rendered = serialize_codex_toml(merged_doc)
        else:
            incoming = generated["payload"]["mcpServers"]
            merged_doc, added, updated, preserved = _merge_json_config(cfg_path, incoming)
            rendered = json.dumps(merged_doc, indent=2, ensure_ascii=False) + "\n"

        backup_path: str | None = None
        rules_written: str | None = None

        if not dry_run:
            cfg_path.parent.mkdir(parents=True, exist_ok=True)
            if cfg_path.exists() and backup:
                backup_path = str(_create_backup(cfg_path))
            cfg_path.write_text(rendered, encoding="utf-8")

            if write_rules and canonical == "windsurf" and generated["rules_template"]:
                rules_file = Path(generated["rules_path"])
                if not rules_file.exists():
                    rules_file.write_text(generated["rules_template"], encoding="utf-8")
                    rules_written = str(rules_file)

        per_target_results.append({
            "target": canonical,
            "display_name": generated["display_name"],
            "format": fmt,
            "config_path": str(cfg_path),
            "existed_before": cfg_path.exists() if dry_run else (backup_path is not None),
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
        f"[{mode_label}] profile={profile} targets={','.join(targets)} "
        f"({len(per_target_results)} harness(es))"
    )
    return {
        "ok": True,
        "dry_run": dry_run,
        "profile": profile,
        "targets": targets,
        "results": per_target_results,
        "summary": summary,
    }


def render_setup_guide_markdown(
    target: str = "all",
    project_root: str | Path | None = None,
    profile: str = "academic",
) -> str:
    """Render a copy-pasteable Markdown setup guide for one or all IDE harnesses."""
    targets = resolve_harness_targets(target)
    root = Path(project_root).resolve() if project_root is not None else _default_project_root()

    lines: list[str] = [
        "# FinAI Multi-IDE / Agent Harness Setup Guide",
        "",
        f"- **Profile**: `{profile}`",
        f"- **Targets**: {', '.join(targets)}",
        "",
        "## Quick One-Liners",
        "",
        "```bash",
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
    ]

    for canonical in targets:
        cfg = generate_harness_config(
            target=canonical,
            project_root=root,
            profile=profile,
        )
        spec = HARNESS_SPECS[canonical]
        lang = "toml" if cfg["format"] == "toml" else "json"
        # Show compact preview (first 3 servers) in guide snippet
        sample_keys = cfg["server_keys"][:3]
        if cfg["format"] == "toml":
            sample_payload = {
                "mcp_servers": {k: cfg["payload"]["mcp_servers"][k] for k in sample_keys}
            }
            snippet = serialize_codex_toml(sample_payload).rstrip()
        else:
            sample_payload = {
                "mcpServers": {k: cfg["payload"]["mcpServers"][k] for k in sample_keys}
            }
            snippet = json.dumps(sample_payload, indent=2, ensure_ascii=False)

        lines.extend([
            f"## {spec.display_name} (`{canonical}`)",
            "",
            f"- **Aliases**: `{', '.join(spec.aliases)}`",
            f"- **MCP Config**: `{spec.workspace_mcp_rel}` (workspace) / `~/{spec.user_mcp_rel}` (user)",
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
