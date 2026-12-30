"""Comprehensive tests for scripts/core/ide_harness_setup.py and `finai setup-ide` CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

try:
    import tomllib
except ImportError:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]

from scripts.cli import build_parser, main as cli_main
from scripts.core.ide_harness_setup import (
    CANONICAL_HARNESSES,
    HARNESS_CATEGORIES,
    HARNESS_REGISTRY,
    HARNESS_SPECS,
    detect_installed_harnesses,
    generate_harness_config,
    install_harness,
    list_supported_harnesses,
    render_setup_guide_markdown,
    resolve_harness_targets,
)


ROOT = Path(__file__).resolve().parent.parent


class TestRegistryAndCategories:
    def test_registry_has_at_least_32_harnesses_and_backward_compat(self):
        assert len(CANONICAL_HARNESSES) >= 32
        assert len(HARNESS_REGISTRY) == len(CANONICAL_HARNESSES)
        assert HARNESS_SPECS is HARNESS_REGISTRY

        # Original 5 harnesses must remain present
        for core in ("claude-code", "codex", "windsurf", "cursor", "antigravity"):
            assert core in HARNESS_REGISTRY

        # Every category must be populated
        by_cat = {cat: list_supported_harnesses(category=cat) for cat in HARNESS_CATEGORIES}
        assert len(by_cat["ide"]) >= 10
        assert len(by_cat["extension"]) >= 8
        assert len(by_cat["cli"]) >= 8
        assert len(by_cat["desktop"]) >= 4
        assert sum(len(v) for v in by_cat.values()) == len(CANONICAL_HARNESSES)

    def test_list_supported_harnesses_invalid_category_raises(self):
        with pytest.raises(ValueError, match="Unknown harness category"):
            list_supported_harnesses(category="mobile")


class TestTargetResolution:
    @pytest.mark.parametrize(
        ("alias", "expected"),
        [
            ("cc", ["claude-code"]),
            ("claude-code", ["claude-code"]),
            ("codex", ["codex"]),
            ("wb", ["windsurf"]),
            ("windsurf", ["windsurf"]),
            ("workbench", ["windsurf"]),
            ("cursor", ["cursor"]),
            ("antigravity", ["antigravity"]),
            ("agy", ["antigravity"]),
            ("反重力", ["antigravity"]),
            ("vscode", ["copilot"]),
            ("junie", ["jetbrains"]),
            ("豆包", ["marscode"]),
            ("通义灵码", ["lingma"]),
            ("文心快码", ["comate"]),
            ("roocode", ["roo"]),
            ("kilocode", ["kilo"]),
            ("auggie", ["augment"]),
            ("gemini", ["gemini-cli"]),
            ("block-goose", ["goose"]),
            ("ampcode", ["amp"]),
            ("factory", ["droid"]),
            ("opendevin", ["openhands"]),
            ("sweep", ["devin"]),
            ("lms", ["lm-studio"]),
            ("jan", ["chatwise"]),
            ("cherry", ["cherry-studio"]),
            ("all", list(CANONICAL_HARNESSES)),
            ("cc,codex,反重力,copilot,goose", ["claude-code", "codex", "antigravity", "copilot", "goose"]),
        ],
    )
    def test_aliases_resolve(self, alias: str, expected: list[str]):
        assert resolve_harness_targets(alias) == expected

    def test_resolve_with_category_filter(self):
        desktop_targets = resolve_harness_targets("all", category="desktop")
        assert set(desktop_targets) == {"claude-desktop", "cherry-studio", "lm-studio", "chatwise"}

        with pytest.raises(ValueError, match="does not match --category"):
            resolve_harness_targets("cursor", category="cli")

    def test_unknown_target_raises(self):
        with pytest.raises(ValueError, match="Unknown IDE/harness target"):
            resolve_harness_targets("nonexistent-ide")

    def test_empty_target_raises(self):
        with pytest.raises(ValueError, match="cannot be empty"):
            resolve_harness_targets("   ")


class TestDetectInstalledHarnesses:
    def test_detect_clean_vs_populated_dirs_and_category(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_proj = tmp_path / "proj"
        fake_home.mkdir()
        fake_proj.mkdir()

        empty = detect_installed_harnesses(
            home_dir=fake_home,
            project_root=fake_proj,
            check_path_binaries=False,
        )
        assert set(empty.keys()) == set(CANONICAL_HARNESSES)
        assert all(not info["installed"] for info in empty.values())

        # Populate markers across categories (ide, extension, cli, desktop)
        (fake_proj / ".mcp.json").write_text('{"mcpServers": {}}', encoding="utf-8")
        (fake_home / ".codeium" / "windsurf").mkdir(parents=True)
        (fake_home / ".gemini" / "antigravity").mkdir(parents=True)
        (fake_home / ".config" / "goose").mkdir(parents=True)
        (fake_home / ".lmstudio").mkdir(parents=True)
        (fake_proj / ".vscode").mkdir(parents=True)
        (fake_proj / ".vscode" / "mcp.json").write_text('{"servers": {}}', encoding="utf-8")

        detected = detect_installed_harnesses(
            home_dir=fake_home,
            project_root=fake_proj,
            check_path_binaries=False,
        )
        assert detected["claude-code"]["installed"] is True
        assert detected["windsurf"]["installed"] is True
        assert detected["antigravity"]["installed"] is True
        assert detected["goose"]["installed"] is True
        assert detected["lm-studio"]["installed"] is True
        assert detected["copilot"]["installed"] is True
        assert detected["codex"]["installed"] is False
        assert detected["cursor"]["installed"] is False

        # Category-filtered detection
        desktop_only = detect_installed_harnesses(
            home_dir=fake_home,
            project_root=fake_proj,
            check_path_binaries=False,
            category="desktop",
        )
        assert set(desktop_only.keys()) == {"claude-desktop", "cherry-studio", "lm-studio", "chatwise"}
        assert desktop_only["lm-studio"]["installed"] is True
        assert desktop_only["claude-desktop"]["installed"] is False


class TestGenerateHarnessConfigAll36:
    @pytest.mark.parametrize("target", CANONICAL_HARNESSES)
    def test_generate_valid_syntax_and_no_secrets_for_every_harness(self, target: str, tmp_path: Path):
        spec = HARNESS_REGISTRY[target]
        cfg = generate_harness_config(
            target=target,
            project_root=ROOT,
            profile="academic",
            home_dir=tmp_path,
        )
        assert cfg["target"] == target
        assert cfg["category"] == spec.category
        assert cfg["format"] == spec.config_format
        assert cfg["mcp_key"] == spec.mcp_key
        assert cfg["server_count"] >= 5
        assert "openalex" in cfg["server_keys"]
        # Legal-risk opt-in servers must never appear
        for forbidden in ("cnki", "wanfang", "chinese-literature"):
            assert forbidden not in cfg["server_keys"]

        serialized = cfg["serialized"]
        assert "sk-" not in serialized

        if spec.config_format == "toml":
            parsed = tomllib.loads(serialized)
        elif spec.config_format == "yaml":
            parsed = yaml.safe_load(serialized)
        else:
            parsed = json.loads(serialized)

        assert isinstance(parsed, dict)
        assert spec.mcp_key in parsed
        if spec.entry_style == "continue":
            assert isinstance(parsed[spec.mcp_key], list)
            by_name = {item["name"]: item for item in parsed[spec.mcp_key]}
            assert "openalex" in by_name
            entry = by_name["openalex"]
        else:
            assert "openalex" in parsed[spec.mcp_key]
            entry = parsed[spec.mcp_key]["openalex"]
        if spec.entry_style == "vscode":
            assert entry["type"] == "stdio"
            assert entry["env"] == {}
        elif spec.entry_style == "zed":
            assert entry["source"] == "custom"
            assert entry["env"] == {}
        elif spec.entry_style == "opencode":
            assert entry["type"] == "local"
            assert entry["environment"] == {}
            assert entry["enabled"] is True
        elif spec.entry_style == "goose":
            assert entry["type"] == "stdio"
            assert entry["envs"] == {}
            assert entry["enabled"] is True
        else:
            assert entry["env"] == {}

    def test_profiles_minimal_vs_full(self, tmp_path: Path):
        minimal = generate_harness_config("cc", project_root=ROOT, profile="minimal", home_dir=tmp_path)
        full = generate_harness_config("cc", project_root=ROOT, profile="full", home_dir=tmp_path)
        assert minimal["server_count"] < full["server_count"]


class TestInstallHarnessSafeMergeAndBackup:
    def test_dry_run_writes_nothing_for_all_harnesses(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_proj = tmp_path / "proj"
        fake_home.mkdir()
        fake_proj.mkdir()

        res = install_harness(
            target="all",
            project_root=fake_proj,
            home_dir=fake_home,
            dry_run=True,
            profile="minimal",
        )
        assert res["ok"] is True
        assert res["dry_run"] is True
        assert len(res["results"]) == len(CANONICAL_HARNESSES)
        for item in res["results"]:
            assert item["wrote_file"] is False
            assert item["backup_path"] is None
            assert not Path(item["config_path"]).exists()

    def test_json_safe_merge_preserves_existing_and_creates_bak(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_proj = tmp_path / "proj"
        fake_home.mkdir()
        fake_proj.mkdir()

        # Test standard mcpServers (Claude Code)
        mcp_path = fake_proj / ".mcp.json"
        original = {
            "customTopKey": "keep-me",
            "mcpServers": {
                "my-private-server": {
                    "command": "/usr/local/bin/custom-mcp",
                    "args": ["--serve"],
                    "env": {},
                }
            },
        }
        mcp_path.write_text(json.dumps(original, indent=2), encoding="utf-8")

        res = install_harness(
            target="cc",
            project_root=fake_proj,
            home_dir=fake_home,
            dry_run=False,
            backup=True,
            profile="minimal",
        )
        item = res["results"][0]
        assert item["wrote_file"] is True
        assert item["backup_path"] is not None
        bak = Path(item["backup_path"])
        assert bak.exists()
        assert json.loads(bak.read_text(encoding="utf-8")) == original

        merged = json.loads(mcp_path.read_text(encoding="utf-8"))
        assert merged["customTopKey"] == "keep-me"
        assert "my-private-server" in merged["mcpServers"]
        assert "openalex" in merged["mcpServers"]
        assert "my-private-server" in item["preserved_servers"]

        # Test non-standard JSON mcp_key (VS Code Copilot -> "servers")
        vscode_mcp = fake_proj / ".vscode" / "mcp.json"
        vscode_mcp.parent.mkdir(parents=True)
        vscode_orig = {
            "inputs": [{"id": "token", "type": "promptString"}],
            "servers": {"existing-vs": {"type": "stdio", "command": "node", "args": ["srv.js"]}},
        }
        vscode_mcp.write_text(json.dumps(vscode_orig), encoding="utf-8")

        res_vs = install_harness(
            target="copilot",
            project_root=fake_proj,
            home_dir=fake_home,
            dry_run=False,
            backup=True,
            profile="minimal",
        )
        assert res_vs["results"][0]["backup_path"] is not None
        merged_vs = json.loads(vscode_mcp.read_text(encoding="utf-8"))
        assert merged_vs["inputs"] == vscode_orig["inputs"]
        assert "existing-vs" in merged_vs["servers"]
        assert "openalex" in merged_vs["servers"]

    def test_toml_safe_merge_preserves_existing_and_creates_bak(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_proj = tmp_path / "proj"
        (fake_proj / ".codex").mkdir(parents=True)
        fake_home.mkdir()

        cfg_path = fake_proj / ".codex" / "config.toml"
        original_toml = (
            'model = "o3"\n\n'
            "[mcp_servers.user_custom]\n"
            'command = "/usr/bin/custom"\n'
            'args = ["--port", "9000"]\n'
        )
        cfg_path.write_text(original_toml, encoding="utf-8")

        res = install_harness(
            target="codex",
            project_root=fake_proj,
            home_dir=fake_home,
            dry_run=False,
            backup=True,
            profile="minimal",
        )
        item = res["results"][0]
        assert item["wrote_file"] is True
        assert item["backup_path"] is not None
        assert Path(item["backup_path"]).read_text(encoding="utf-8") == original_toml

        merged = tomllib.loads(cfg_path.read_text(encoding="utf-8"))
        assert merged["model"] == "o3"
        assert merged["mcp_servers"]["user_custom"]["command"] == "/usr/bin/custom"
        assert "openalex" in merged["mcp_servers"]
        assert "user_custom" in item["preserved_servers"]

    def test_yaml_safe_merge_preserves_existing_and_creates_bak(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_proj = tmp_path / "proj"
        (fake_home / ".config" / "goose").mkdir(parents=True)
        fake_home.mkdir(exist_ok=True)
        fake_proj.mkdir()

        goose_cfg = fake_home / ".config" / "goose" / "config.yaml"
        original_yaml = (
            "GOOSE_PROVIDER: anthropic\n"
            "extensions:\n"
            "  my_existing_ext:\n"
            "    type: builtin\n"
            "    enabled: true\n"
        )
        goose_cfg.write_text(original_yaml, encoding="utf-8")

        res = install_harness(
            target="goose",
            project_root=fake_proj,
            home_dir=fake_home,
            dry_run=False,
            backup=True,
            profile="minimal",
        )
        item = res["results"][0]
        assert item["wrote_file"] is True
        assert item["backup_path"] is not None
        assert Path(item["backup_path"]).read_text(encoding="utf-8") == original_yaml

        merged = yaml.safe_load(goose_cfg.read_text(encoding="utf-8"))
        assert merged["GOOSE_PROVIDER"] == "anthropic"
        assert "my_existing_ext" in merged["extensions"]
        assert "openalex" in merged["extensions"]
        assert merged["extensions"]["openalex"]["type"] == "stdio"
        assert "my_existing_ext" in item["preserved_servers"]

    def test_apply_all_harnesses_parse_cleanly(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_proj = tmp_path / "proj"
        fake_home.mkdir()
        fake_proj.mkdir()

        res = install_harness(
            target="all",
            project_root=fake_proj,
            home_dir=fake_home,
            dry_run=False,
            backup=True,
            profile="minimal",
            write_rules=True,
        )
        assert res["ok"] is True
        assert len(res["results"]) == len(CANONICAL_HARNESSES)

        by_target = {r["target"]: r for r in res["results"]}
        assert (fake_proj / ".windsurfrules").exists()
        assert by_target["windsurf"]["rules_written"] == str(fake_proj / ".windsurfrules")
        assert (fake_proj / ".clinerules").exists()
        assert (fake_proj / ".roorules").exists()

        # Verify every written config file parses cleanly according to its format
        for item in res["results"]:
            cfg_path = Path(item["config_path"])
            assert cfg_path.exists()
            raw = cfg_path.read_text(encoding="utf-8")
            if item["format"] == "toml":
                data = tomllib.loads(raw)
            elif item["format"] == "yaml":
                data = yaml.safe_load(raw)
            else:
                data = json.loads(raw)
            assert item["mcp_key"] in data
            assert len(data[item["mcp_key"]]) >= 4


class TestSetupGuideAndCli:
    def test_render_setup_guide_markdown(self):
        md = render_setup_guide_markdown(target="all", project_root=ROOT, profile="minimal")
        assert "Claude Code (CC)" in md
        assert "OpenAI Codex" in md
        assert "Windsurf / Workbench (WB)" in md
        assert "Cursor" in md
        assert "Antigravity / 反重力 (AGY)" in md
        assert "GitHub Copilot / VS Code" in md
        assert "Block Goose" in md
        assert "Claude Desktop" in md
        assert "```toml" in md
        assert "```json" in md
        assert "```yaml" in md
        assert "finai doctor" in md

        # Category-filtered guide
        md_desktop = render_setup_guide_markdown(
            target="all",
            project_root=ROOT,
            profile="minimal",
            category="desktop",
        )
        assert "Claude Desktop" in md_desktop
        assert "LM Studio" in md_desktop
        assert "OpenAI Codex" not in md_desktop

    def test_cli_parser_has_list_category_detect_and_harness_alias(self):
        parser = build_parser()
        args1 = parser.parse_args([
            "setup-ide", "--list", "--category", "ide",
        ])
        assert args1.command == "setup-ide"
        assert args1.list_harnesses is True
        assert args1.category == "ide"

        args2 = parser.parse_args(["harness", "--target", "反重力", "--apply"])
        assert args2.command == "harness"
        assert args2.target == "反重力"
        assert args2.apply is True

    def test_cli_invocation_list_detect_apply_and_invalid(self, tmp_path: Path, capsys):
        fake_home = tmp_path / "home"
        fake_proj = tmp_path / "proj"
        fake_home.mkdir()
        fake_proj.mkdir()

        # --list --json
        rc = cli_main(["setup-ide", "--list", "--json"])
        assert rc == 0
        listed = json.loads(capsys.readouterr().out)
        assert len(listed) >= 32

        # --list --category desktop
        rc = cli_main(["harness", "--list", "--category", "desktop"])
        assert rc == 0
        out_list = capsys.readouterr().out
        assert "claude-desktop" in out_list and "lm-studio" in out_list

        # --detect --json
        rc = cli_main([
            "setup-ide", "--detect", "--json",
            "--project-root", str(fake_proj),
            "--home-dir", str(fake_home),
        ])
        assert rc == 0
        detected = json.loads(capsys.readouterr().out)
        assert "claude-code" in detected and "antigravity" in detected and "goose" in detected

        # --apply via alias `harness` with Chinese target `反重力` and YAML target `goose`
        rc = cli_main([
            "harness", "--target", "反重力,goose", "--profile", "minimal", "--apply",
            "--project-root", str(fake_proj),
            "--home-dir", str(fake_home),
        ])
        assert rc == 0
        assert (fake_home / ".gemini" / "antigravity" / "mcp_config.json").exists()
        assert (fake_home / ".config" / "goose" / "config.yaml").exists()

        # invalid target returns 2
        rc = cli_main(["setup-ide", "--target", "bogus-ide"])
        assert rc == 2
