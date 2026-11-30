"""Tests for PEP 562 lazy exports in scripts/core/__init__.py."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_stdlib_core_submodules_import_without_openai():
    """Importing stdlib-only scripts.core submodules must not require openai/anthropic."""
    code = """
import sys

class _BlockOptional:
    BLOCKED = {"openai", "anthropic", "tiktoken"}
    def find_spec(self, fullname, path, target=None):
        if fullname.split(".")[0] in self.BLOCKED:
            raise ModuleNotFoundError(f"blocked optional dep: {fullname}")
        return None

sys.meta_path.insert(0, _BlockOptional())

import scripts.core
import scripts.core.empirical_package as ep
import scripts.core.delivery_contract as dc
import scripts.core.paid_source_notifier as psn

assert len(ep.THINKING_QUESTIONS) >= 10
assert callable(dc.validate_delivery)
assert isinstance(psn.PAID_SOURCE_REGISTRY, dict) and len(psn.PAID_SOURCE_REGISTRY) >= 6
assert "openai" not in sys.modules
"""
    res = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 0, f"stderr:\n{res.stderr}\nstdout:\n{res.stdout}"


def test_core_lazy_getattr_and_dir_preserve_public_api():
    import scripts.core as core

    names = dir(core)
    for exported in core.__all__:
        assert exported in names

    # Accessing a lightweight export works via __getattr__
    assert core.ProvenanceTracker is not None
    assert core.ResearchMemory is not None

    with pytest.raises(AttributeError):
        _ = core.NON_EXISTENT_SYMBOL_XYZ
