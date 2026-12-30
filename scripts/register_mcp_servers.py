#!/usr/bin/env python3
"""
将所有 mcp_servers/ 中的服务器注册到 MCP 配置文件。

支持多平台自动检测 (Cursor / Claude Code / VS Code / 通用)，
按优先级自动选择配置文件路径。

用法:
    python scripts/register_mcp_servers.py [--dry-run]
    python scripts/register_mcp_servers.py --list
    python scripts/register_mcp_servers.py --profile academic --prune --dry-run
    python scripts/register_mcp_servers.py --remove <server_name> ...
    RESEARCH_MCP_CONFIG=/path/to/mcp.json python scripts/register_mcp_servers.py  # 手动指定
"""
import argparse
from datetime import datetime
import json
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent.resolve()
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.core.platform import (
    get_mcp_config,
    get_mcp_config_paths,
)
from scripts.core.ide_platform import PLATFORM


def resolve_python_executable(root: Path = ROOT) -> Path:
    """Resolve working .venv Python interpreter, falling back cleanly to ``sys.executable``."""
    candidates = [
        root / ".venv" / "bin" / "python",
        root / ".venv" / "Scripts" / "python.exe",
    ]
    for cand in candidates:
        try:
            if cand.exists() and os.access(cand, os.X_OK):
                return cand
        except OSError:
            continue
    return Path(sys.executable)


VENV_PYTHON = resolve_python_executable(ROOT)
PROFILES_PATH = ROOT / "config" / "mcp_profiles.json"


def load_mcp_profiles() -> dict:
    """加载 config/mcp_profiles.json；缺失时返回空 dict。"""
    if not PROFILES_PATH.exists():
        return {}
    try:
        data = json.loads(PROFILES_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return {k: v for k, v in data.items() if not str(k).startswith(("$", "_"))}


def resolve_profile_server_keys(profile_name: str, all_mcp_keys: set[str]) -> set[str] | None:
    """解析 profile 允许的 mcp.json key 集合。

    Returns
    -------
    set[str] | None
        None 表示 full / 未限制（注册全部可发现服务器）。
    """
    profiles = load_mcp_profiles()
    if profile_name not in profiles:
        raise ValueError(
            f"未知 profile: {profile_name!r}. 可选: {sorted(profiles) or ['(无配置)']}"
        )
    servers = profiles[profile_name].get("servers")
    if servers == "ALL_EXCEPT_LEGAL_RISK" or servers is None:
        return None
    if not isinstance(servers, list):
        raise ValueError(f"profile {profile_name!r} 的 servers 字段无效")
    wanted = set(servers)
    # 仅保留确实可发现的 key，避免写入幽灵条目
    return wanted & all_mcp_keys if all_mcp_keys else wanted


def get_module_name(dir_name: str) -> str:
    return dir_name


def get_mcp_json_key(server_identifier: str) -> str:
    """将 SERVER_METADATA.serverIdentifier 转为 mcp.json key"""
    # serverIdentifier 格式: "user-province-stats" → mcp.json key: "province-stats"
    # serverIdentifier 格式: "user-eastmoney-reports" → "eastmoney-reports"
    # 已注册项验证: "user-hubei-stats" → "hubei-stats" ✓
    if server_identifier.startswith("user-"):
        return server_identifier[len("user-"):]
    return server_identifier


def get_server_entry(module: str) -> dict:
    """构建 mcp.json 中的一条服务器配置"""
    py_exe = resolve_python_executable(ROOT)
    return {
        "command": str(py_exe),
        "args": [
            "-c",
            (
                f"import asyncio, inspect, sys; "
                f"sys.path.insert(0, {str(ROOT)!r}); "
                f"from mcp_servers.{module}.server import main; "
                f"_r = main(); asyncio.run(_r) if inspect.iscoroutine(_r) else None"
            ),
        ],
        "env": {},
    }


def load_existing_mcp_json() -> dict:
    """Load existing MCP config from platform-aware paths (Cursor/Claude Code/VS Code/project-local)."""
    return get_mcp_config()


def discover_servers() -> list[dict]:
    """Discover and register MCP servers.

    Servers in OPTIN_ONLY are always skipped from auto-registration,
    regardless of profile. See LEGAL_CONSENT.md for how to enable them
    after reading and accepting the legal risk.

    Servers in EXTERNAL_WHITELIST live outside this repo
    (configured via ``FINAI_PDF_EXCEL_ROOT``) and are NOT discovered from
    mcp_servers/, but their existence is SURFACED in --list output so the
    operator knows external tools are registered manually.
    """

    # Legal-risk servers: ALWAYS excluded from auto-registration.
    # They exist in mcp_servers/ but require CLI_ACCEPT_RISK to load.
    # See scripts/check_legal_consent.py for the enforcement mechanism.
    OPTIN_ONLY = {"user_cnki", "user_wanfang", "user_chinese_literature"}

    # External repos registered manually by the operator.
    # Not auto-registered, but listed in --list output for visibility.
    ext_pdf_root = os.environ.get("FINAI_PDF_EXCEL_ROOT", "").strip() or "${FINAI_PDF_EXCEL_ROOT}"
    EXTERNAL_WHITELIST = {
        "user_pdf_excel": {
            "mcp_key": "pdf-excel",
            "external_root": ext_pdf_root,
            "description": f"外部 PDF→Excel 工具 (通过 FINAI_PDF_EXCEL_ROOT 配置: {ext_pdf_root}, 非本仓库内)",
        },
    }

    servers = []
    for d in sorted((ROOT / "mcp_servers").glob("user_*/")):
        if d.name in OPTIN_ONLY:
            continue  # skip auto-registration
        mdata_path = d / "SERVER_METADATA.json"
        module = get_module_name(d.name)
        if mdata_path.exists():
            with open(mdata_path) as _f:
                mdata = json.load(_f)
            server_id = mdata.get("serverIdentifier") or mdata.get("id")
            mcp_key = get_mcp_json_key(server_id) if server_id else None
            servers.append({
                "dir": d.name,
                "module": module,
                "server_id": server_id,
                "mcp_key": mcp_key,
                "description": mdata.get("description", "")[:60],
                "has_metadata": True,
            })
        else:
            servers.append({
                "dir": d.name,
                "module": module,
                "server_id": None,
                "mcp_key": None,
                "description": "(无 SERVER_METADATA.json — 需要手动创建)",
                "has_metadata": False,
            })

    # Surface external whitelist entries in --list output
    for ext_name, info in EXTERNAL_WHITELIST.items():
        servers.append({
            "dir": ext_name,
            "module": ext_name,
            "server_id": f"external:{info['mcp_key']}",
            "mcp_key": info["mcp_key"],
            "description": info["description"],
            "has_metadata": False,
            "external": True,
        })

    return servers


def main():
    from scripts.core.platform import PROJECT_ROOT

    target_paths = get_mcp_config_paths()
    # Prefer the first existing path, otherwise write to project-local .mcp.json
    default_write_path = target_paths[0] if target_paths else (PROJECT_ROOT / ".mcp.json")

    parser = argparse.ArgumentParser(
        description=(
            f"注册 MCP 服务器到配置文件 (当前平台: {PLATFORM})\n"
            f"自动写入: {default_write_path}\n"
            f"可用路径: {' / '.join(str(p) for p in get_mcp_config_paths() or ['(无)'])}\n\n"
            "mcp.json key 格式 = SERVER_METADATA.serverIdentifier 去掉 'user-' 前缀"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    profiles = load_mcp_profiles()
    parser.add_argument("--dry-run", action="store_true", help="只显示将做的更改，不写入文件")
    parser.add_argument("--remove", nargs="+", help="从 mcp.json 移除指定服务器（按 mcp.json key）")
    parser.add_argument("--list", action="store_true", help="列出所有服务器及其注册状态")
    parser.add_argument(
        "--profile",
        type=str,
        default=None,
        metavar="NAME",
        help=(
            "按 config/mcp_profiles.json 只注册该 profile 内的服务器 "
            f"(可选: {', '.join(sorted(profiles)) or '无'}); "
            "省略则注册全部可发现服务器（等同 full）"
        ),
    )
    parser.add_argument(
        "--prune",
        action="store_true",
        help="与 --profile 联用：移除 mcp.json 中不在该 profile 内的服务器",
    )
    args = parser.parse_args()

    existing = load_existing_mcp_json()
    if "mcpServers" not in existing or not isinstance(existing.get("mcpServers"), dict):
        existing["mcpServers"] = {}
    existing_keys = set(existing.get("mcpServers", {}).keys())
    servers = discover_servers()
    all_keys = {s["mcp_key"] for s in servers if s.get("mcp_key")}

    profile_keys: set[str] | None = None
    if args.profile:
        try:
            profile_keys = resolve_profile_server_keys(args.profile, all_keys)
        except ValueError as exc:
            print(f"❌ {exc}", file=sys.stderr)
            return
        scope = "全部可发现" if profile_keys is None else f"{len(profile_keys)} 个服务器"
        print(f"📦 profile={args.profile} ({scope})")

    # ── List mode ────────────────────────────────────────────────────────────
    if args.list:
        print(f"{'状态':<5} {'mcp.json key':<24} {'SERVER_METADATA.id':<24} {'目录'}")
        print("-" * 75)
        for srv in servers:
            in_mcp = srv["mcp_key"] in existing_keys if srv["mcp_key"] else False
            sm = "✅" if in_mcp else ("⚠️" if srv["mcp_key"] else "❌")
            print(f"{sm:<5} {str(srv['mcp_key'] or '?'):<24} {str(srv['server_id'] or '?'):<24} {srv['dir']}")
            if srv["has_metadata"]:
                print(f"      {srv['description']}")
        print(f"\n现有 mcp.json: {sorted(existing_keys)}")
        print(f"可用 profiles: {sorted(profiles)}")
        print("脚本将生成 mcp.json key (去掉 user- 前缀)")
        return

    # ── Remove mode ───────────────────────────────────────────────────────────
    if args.remove:
        removed = []
        for key in args.remove:
            if key in existing.get("mcpServers", {}):
                del existing["mcpServers"][key]
                removed.append(key)
        if removed:
            write_path = target_paths[0] if target_paths else default_write_path
            write_path.parent.mkdir(parents=True, exist_ok=True)
            with open(write_path, "w") as f:
                json.dump(existing, f, indent=2, ensure_ascii=False)
            print(f"已移除: {removed}")
            print(f"已写入 {write_path}")
        else:
            print(f"未找到任何匹配的服务器: {args.remove}")
        return

    # ── Register mode ─────────────────────────────────────────────────────────
    new_entries = {}
    for srv in servers:
        if not srv["mcp_key"]:
            print(f"  ⏭  {srv['dir']}: 无 serverIdentifier，跳过")
            continue
        if srv.get("external"):
            continue  # 外部白名单不自动注册
        if profile_keys is not None and srv["mcp_key"] not in profile_keys:
            print(f"  ⏭  {srv['mcp_key']}: 不在 profile={args.profile} 内，跳过")
            continue
        if srv["mcp_key"] in existing_keys:
            print(f"  ✅ {srv['mcp_key']}: 已存在")
            continue
        new_entries[srv["mcp_key"]] = get_server_entry(srv["module"])
        print(f"  ➕ {srv['mcp_key']}: 新增")

    pruned = []
    if args.prune:
        if profile_keys is None:
            print("⚠️  --prune 在 full/无限制 profile 下无效果（不会删除服务器）")
        else:
            for key in list(existing.get("mcpServers", {}).keys()):
                if key not in profile_keys:
                    del existing["mcpServers"][key]
                    pruned.append(key)
                    print(f"  🗑  {key}: 将 prune（不在 profile 内）")

    if not new_entries and not pruned:
        print("\n所有目标服务器均已对齐，无需更改。")
        return

    print(f"\n将新增 {len(new_entries)} 个、prune {len(pruned)} 个条目")

    if args.dry_run:
        print("\n[DRY RUN] 未写入文件。去掉 --dry-run 执行写入。")
        return

    existing["mcpServers"].update(new_entries)
    write_path = target_paths[0] if target_paths else default_write_path
    write_path.parent.mkdir(parents=True, exist_ok=True)

    # 原子写入：先写临时文件，再 rename（防止写入中途崩溃导致配置损坏）
    if write_path.exists():
        backup_path = write_path.with_suffix(f".json.bak.{datetime.now():%Y%m%d_%H%M%S}")
        shutil.copy2(write_path, backup_path)
        print(f"  已备份: {backup_path}")

    tmp_path = write_path.with_suffix(".json.tmp")
    try:
        tmp_path.write_text(json.dumps(existing, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp_path.rename(write_path)  # atomic on POSIX
    except Exception:
        if tmp_path.exists():
            tmp_path.unlink()
        raise

    print(f"已写入 {write_path}")
    print(f"总计 {len(existing['mcpServers'])} 个服务器")


if __name__ == "__main__":
    main()
