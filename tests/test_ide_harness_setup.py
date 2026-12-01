"""Tests for scripts/core/ide_harness_setup.py and `finai setup-ide` CLI."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

try:
    import tomllib
except ImportError:  # pragma: no cover
    import tomli as tomllib  # type: ignore[no-redef]

from scripts.cli import build_parser, main as cli_main
from scripts.core.ide_harness_setup import (
    CANONICAL_HARNESSES,
    detect_installed_harnesses,
    generate_harness_config,
    install_harness,
    render_setup_guide_markdown,
    resolve_harness_targets,
)


ROOT = Path(__file__).resolve().parent.parent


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
            ("all", list(CANONICAL_HARNESSES)),
            ("cc,codex,反重力", ["claude-code", "codex", "antigravity"]),
        ],
    )
    def test_aliases_resolve(self, alias: str, expected: list[str]):
        assert resolve_harness_targets(alias) == expected

    def test_unknown_target_raises(self):
        with pytest.raises(ValueError, match="Unknown IDE/harness target"):
            resolve_harness_targets("nonexistent-ide")

    def test_empty_target_raises(self):
        with pytest.raises(ValueError, match="cannot be empty"):
            resolve_harness_targets("   ")


class TestDetectInstalledHarnesses:
    def test_detect_clean_vs_populated_dirs(self, tmp_path: Path):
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

        # Populate Claude Code, Windsurf, and Antigravity markers
        (fake_proj / ".mcp.json").write_text('{"mcpServers": {}}', encoding="utf-8")
        (fake_home / ".codeium" / "windsurf").mkdir(parents=True)
        (fake_home / ".gemini" / "antigravity").mkdir(parents=True)

        detected = detect_installed_harnesses(
            home_dir=fake_home,
            project_root=fake_proj,
            check_path_binaries=False,
        )
        assert detected["claude-code"]["installed"] is True
        assert detected["windsurf"]["installed"] is True
        assert detected["antigravity"]["installed"] is True
        assert detected["codex"]["installed"] is False
        assert detected["cursor"]["installed"] is False


class TestGenerateHarnessConfig:
    @pytest.mark.parametrize("target", ["cc", "codex", "wb", "cursor", "antigravity", "反重力"])
    def test_generate_valid_json_or_toml_no_secrets(self, target: str, tmp_path: Path):
        cfg = generate_harness_config(
            target=target,
            project_root=ROOT,
            profile="academic",
            home_dir=tmp_path,
        )
        assert cfg["server_count"] >= 5
        assert "openalex" in cfg["server_keys"]
        # Legal-risk servers must never appear
        for forbidden in ("cnki", "wanfang", "chinese-literature"):
            assert forbidden not in cfg["server_keys"]

        serialized = cfg["serialized"]
        assert "sk-" not in serialized

        if cfg["format"] == "toml":
            parsed = tomllib.loads(serialized)
            assert "mcp_servers" in parsed
            assert "openalex" in parsed["mcp_servers"]
            assert parsed["mcp_servers"]["openalex"]["env"] == {}
        else:
            parsed = json.loads(serialized)
            assert "mcpServers" in parsed
            assert "openalex" in parsed["mcpServers"]
            assert parsed["mcpServers"]["openalex"]["env"] == {}

    def test_profiles_minimal_vs_full(self, tmp_path: Path):
        minimal = generate_harness_config("cc", project_root=ROOT, profile="minimal", home_dir=tmp_path)
        full = generate_harness_config("cc", project_root=ROOT, profile="full", home_dir=tmp_path)
        assert minimal["server_count"] < full["server_count"]


class TestInstallHarnessSafeMergeAndBackup:
    def test_dry_run_writes_nothing(self, tmp_path: Path):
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
        assert len(res["results"]) == 5
        for item in res["results"]:
            assert item["wrote_file"] is False
            assert item["backup_path"] is None
            assert not Path(item["config_path"]).exists()

    def test_json_safe_merge_preserves_existing_and_creates_bak(self, tmp_path: Path):
        fake_home = tmp_path / "home"
        fake_proj = tmp_path / "proj"
        fake_home.mkdir()
        fake_proj.mkdir()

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

    def test_codex_toml_safe_merge_preserves_existing_and_creates_bak(self, tmp_path: Path):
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

    def test_apply_all_five_harnesses_and_windsurf_rules(self, tmp_path: Path):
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
        assert len(res["results"]) == 5

        by_target = {r["target"]: r for r in res["results"]}
        assert (fake_proj / ".mcp.json").exists()
        assert (fake_proj / ".codex" / "config.toml").exists()
        assert (fake_home / ".codeium" / "windsurf" / "mcp_config.json").exists()
        assert (fake_proj / ".windsurfrules").exists()
        assert by_target["windsurf"]["rules_written"] == str(fake_proj / ".windsurfrules")
        assert (fake_proj / ".cursor" / "mcp.json").exists()
        assert (fake_home / ".gemini" / "antigravity" / "mcp_config.json").exists()

        # Verify every written file parses cleanly
        tomllib.loads((fake_proj / ".codex" / "config.toml").read_text(encoding="utf-8"))
        for p in (
            fake_proj / ".mcp.json",
            fake_home / ".codeium" / "windsurf" / "mcp_config.json",
            fake_proj / ".cursor" / "mcp.json",
            fake_home / ".gemini" / "antigravity" / "mcp_config.json",
        ):
            data = json.loads(p.read_text(encoding="utf-8"))
            assert "mcpServers" in data and len(data["mcpServers"]) >= 4


class TestSetupGuideAndCli:
    def test_render_setup_guide_markdown(self):
        md = render_setup_guide_markdown(target="all", project_root=ROOT, profile="minimal")
        assert "Claude Code (CC)" in md
        assert "OpenAI Codex" in md
        assert "Windsurf / Workbench (WB)" in md
        assert "Cursor" in md
        assert "Antigravity / 反重力 (AGY)" in md
        assert "```toml" in md
        assert "```json" in md
        assert "finai doctor" in md

    def test_cli_parser_has_setup_ide_and_harness_alias(self):
        parser = build_parser()
        args1 = parser.parse_args(["setup-ide", "--target", "cc", "--profile", "minimal", "--dry-run"])
        assert args1.command == "setup-ide"
        assert args1.target == "cc"

        args2 = parser.parse_args(["harness", "--target", "反重力", "--apply"])
        assert args2.command == "harness"
        assert args2.target == "反重力"
        assert args2.apply is True

    def test_cli_invocation_detect_dry_run_apply_and_invalid(self, tmp_path: Path, capsys):
        fake_home = tmp_path / "home"
        fake_proj = tmp_path / "proj"
        fake_home.mkdir()
        fake_proj.mkdir()

        # --detect --json
        rc = cli_main([
            "setup-ide", "--detect", "--json",
            "--project-root", str(fake_proj),
            "--home-dir", str(fake_home),
        ])
        assert rc == 0
        out = capsys.readouterr().out
        assert '"claude-code"' in out and '"antigravity"' in out

        # --apply via alias `harness` with Chinese target `反重力`
        rc = cli_main([
            "harness", "--target", "反重力", "--profile", "minimal", "--apply",
            "--project-root", str(fake_proj),
            "--home-dir", str(fake_home),
        ])
        assert rc == 0
        assert (fake_home / ".gemini" / "antigravity" / "mcp_config.json").exists()

        # invalid target returns 2
        rc = cli_main(["setup-ide", "--target", "bogus-ide"])
        assert rc == 2
