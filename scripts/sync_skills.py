"""Sync skill docs across all 5 IDE & Agent Harness target directories.

SSOT (single source of truth):
  - knowledge/skills/      (flat .md skill docs + README.md index)
  - .cursor/skills/        (canonical operational <name>/SKILL.md folders)
Mirrors:
  - .claude/skills/        (Claude Code — flat .md docs)
  - .github/skills/        (GitHub Copilot — flat .md docs)
  - .agents/skills/        (OpenAI Codex, Antigravity/AGY, Amp, Cherry Studio, LM Studio, Jan/ChatWise — <name>/SKILL.md folders)

Why both flat and folder formats? Each AI harness has its own discovery convention:
  - Claude Code & GitHub Copilot read flat `.md` files (`knowledge/skills/` -> `.claude/skills/`, `.github/skills/`).
  - Cursor, OpenAI Codex, Antigravity, Sourcegraph Amp, and desktop hosts read `<name>/SKILL.md` folders
    with YAML frontmatter (`name` + `description`), mirrored from `.cursor/skills/` -> `.agents/skills/`.

Usage:
  python scripts/sync_skills.py           # sync all mirrors from SSOT
  python scripts/sync_skills.py --check   # verify zero drift across all 5 skill directories (exit 1 on drift)
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SSOT_DOCS = PROJECT_ROOT / "knowledge" / "skills"            # flat .md docs (Claude/Copilot)
SSOT_OPS = PROJECT_ROOT / ".cursor" / "skills"               # operational SKILL.md (Cursor/Codex/AGY)
DOC_MIRRORS = [                                              # flat .md targets
    PROJECT_ROOT / ".claude" / "skills",
    PROJECT_ROOT / ".github" / "skills",
]
OP_MIRRORS = [                                               # SKILL.md folder targets
    PROJECT_ROOT / ".agents" / "skills",
]


def sync_docs(mirror: Path) -> tuple[int, int, int]:
    """Sync knowledge/skills/*.md -> <mirror>/*.md. Returns (copied, updated, removed)."""
    if not SSOT_DOCS.exists():
        print(f"ERROR: SSOT_DOCS not found: {SSOT_DOCS}", file=sys.stderr)
        return (0, 0, 0)
    mirror.mkdir(parents=True, exist_ok=True)
    copied = updated = removed = 0
    src_files = {p.name: p for p in SSOT_DOCS.glob("*.md")}
    dst_files = {p.name: p for p in mirror.glob("*.md")}
    for name, src in src_files.items():
        dst = mirror / name
        if not dst.exists():
            shutil.copy(src, dst)
            copied += 1
        elif src.read_bytes() != dst.read_bytes():
            shutil.copy(src, dst)
            updated += 1
    for name in dst_files.keys() - src_files.keys():
        (mirror / name).unlink()
        removed += 1
    return (copied, updated, removed)


def sync_ops(mirror: Path) -> tuple[int, int, int]:
    """Sync .cursor/skills/<name>/SKILL.md -> <mirror>/<name>/SKILL.md (Codex/AGY format)."""
    if not SSOT_OPS.exists():
        print(f"ERROR: SSOT_OPS not found: {SSOT_OPS}", file=sys.stderr)
        return (0, 0, 0)
    mirror.mkdir(parents=True, exist_ok=True)
    copied = updated = removed = 0
    src_skill_dirs = {
        p.name: p for p in SSOT_OPS.iterdir()
        if p.is_dir() and (p / "SKILL.md").exists()
    }
    dst_skill_dirs = {p.name: p for p in mirror.iterdir() if p.is_dir()}
    for name, src_dir in src_skill_dirs.items():
        dst_dir = mirror / name
        dst_dir.mkdir(parents=True, exist_ok=True)
        src_files = {p.name: p for p in src_dir.iterdir() if p.is_file()}
        dst_files = {p.name: p for p in dst_dir.iterdir() if p.is_file()}
        for fname, src_file in src_files.items():
            dst_file = dst_dir / fname
            if not dst_file.exists():
                shutil.copy(src_file, dst_file)
                copied += 1
            elif src_file.read_bytes() != dst_file.read_bytes():
                shutil.copy(src_file, dst_file)
                updated += 1
        for extra_name in dst_files.keys() - src_files.keys():
            (dst_dir / extra_name).unlink()
            removed += 1
    for name in dst_skill_dirs.keys() - src_skill_dirs.keys():
        shutil.rmtree(mirror / name)
        removed += 1
    return (copied, updated, removed)


def check_docs(mirror: Path) -> list[str]:
    """Check zero drift between SSOT_DOCS and <mirror> without modifying disk."""
    issues: list[str] = []
    if not SSOT_DOCS.exists():
        return [f"Missing SSOT_DOCS: {SSOT_DOCS}"]
    if not mirror.exists():
        return [f"Missing mirror directory: {mirror}"]
    src_files = {p.name: p for p in SSOT_DOCS.glob("*.md")}
    dst_files = {p.name: p for p in mirror.glob("*.md")}
    for name in sorted(src_files.keys() - dst_files.keys()):
        issues.append(f"{mirror}: missing {name}")
    for name in sorted(dst_files.keys() - src_files.keys()):
        issues.append(f"{mirror}: extra {name}")
    for name in sorted(src_files.keys() & dst_files.keys()):
        if src_files[name].read_bytes() != dst_files[name].read_bytes():
            issues.append(f"{mirror}: content drift in {name}")
    return issues


def check_ops(mirror: Path) -> list[str]:
    """Check zero drift between SSOT_OPS and <mirror> without modifying disk."""
    issues: list[str] = []
    if not SSOT_OPS.exists():
        return [f"Missing SSOT_OPS: {SSOT_OPS}"]
    if not mirror.exists():
        return [f"Missing mirror directory: {mirror}"]
    src_dirs = {
        p.name: p for p in SSOT_OPS.iterdir()
        if p.is_dir() and (p / "SKILL.md").exists()
    }
    dst_dirs = {p.name: p for p in mirror.iterdir() if p.is_dir()}
    for name in sorted(src_dirs.keys() - dst_dirs.keys()):
        issues.append(f"{mirror}: missing skill folder {name}/SKILL.md")
    for name in sorted(dst_dirs.keys() - src_dirs.keys()):
        issues.append(f"{mirror}: extra skill folder {name}/")
    for name in sorted(src_dirs.keys() & dst_dirs.keys()):
        src_files = {p.name: p for p in src_dirs[name].iterdir() if p.is_file()}
        dst_files = {p.name: p for p in dst_dirs[name].iterdir() if p.is_file()}
        for fname in sorted(src_files.keys() - dst_files.keys()):
            issues.append(f"{mirror}/{name}: missing {fname}")
        for fname in sorted(dst_files.keys() - src_files.keys()):
            issues.append(f"{mirror}/{name}: extra {fname}")
        for fname in sorted(src_files.keys() & dst_files.keys()):
            if src_files[fname].read_bytes() != dst_files[fname].read_bytes():
                issues.append(f"{mirror}/{name}: content drift in {fname}")
    return issues


def check_all_mirrors() -> list[str]:
    """Verify zero drift across all 5 skill directories and roster parity between SSOT_DOCS & SSOT_OPS."""
    issues: list[str] = []
    if SSOT_DOCS.exists() and SSOT_OPS.exists():
        doc_roster = {p.stem for p in SSOT_DOCS.glob("*.md") if p.name != "README.md"}
        ops_roster = {
            p.name for p in SSOT_OPS.iterdir()
            if p.is_dir() and (p / "SKILL.md").exists()
        }
        for missing_doc in sorted(ops_roster - doc_roster):
            issues.append(f"{SSOT_DOCS}: missing flat skill {missing_doc}.md (present in {SSOT_OPS})")
        for missing_op in sorted(doc_roster - ops_roster):
            issues.append(f"{SSOT_OPS}: missing operational {missing_op}/SKILL.md (present in {SSOT_DOCS})")
    for m in DOC_MIRRORS:
        issues.extend(check_docs(m))
    for m in OP_MIRRORS:
        issues.extend(check_ops(m))
    return issues


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Sync or check FinAI skill mirrors across all 5 directories.")
    parser.add_argument(
        "--check",
        action="store_true",
        help="Verify zero drift across knowledge/skills, .claude/skills, .github/skills, .cursor/skills, and .agents/skills without modifying files.",
    )
    args = parser.parse_args(argv)

    print(f"SSOT_DOCS = {SSOT_DOCS.relative_to(PROJECT_ROOT)}")
    print(f"SSOT_OPS  = {SSOT_OPS.relative_to(PROJECT_ROOT)}")
    print()

    if args.check:
        issues = check_all_mirrors()
        if issues:
            print(f"DRIFT DETECTED ({len(issues)} issue(s)):", file=sys.stderr)
            for issue in issues:
                print(f"  - {issue}", file=sys.stderr)
            print("\nRun `python scripts/sync_skills.py` to synchronize mirrors.", file=sys.stderr)
            return 1
        print("OK: zero skill drift across all 5 directories (knowledge/skills, .claude/skills, .github/skills, .cursor/skills, .agents/skills)")
        return 0

    total = 0
    for m in DOC_MIRRORS:
        c, u, r = sync_docs(m)
        rel = m.relative_to(PROJECT_ROOT)
        if c or u or r:
            print(f"  {rel}: +{c} copied, ~{u} updated, -{r} removed")
            total += c + u + r
        else:
            print(f"  {rel}: in sync")
    for m in OP_MIRRORS:
        c, u, r = sync_ops(m)
        rel = m.relative_to(PROJECT_ROOT)
        if c or u or r:
            print(f"  {rel}: +{c} copied, ~{u} updated, -{r} removed (SKILL.md folder format)")
            total += c + u + r
        else:
            print(f"  {rel}: in sync (SKILL.md folder format)")
    if total == 0:
        print("\nOK: all skill mirrors in sync with knowledge/skills/ + .cursor/skills/")
    else:
        print(f"\nOK: synced ({total} file changes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
