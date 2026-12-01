"""Backward-compatible facade for multi-language journal templates.

Canonical implementation lives in ``scripts/journal_templates_multilang.py``.
This module re-exports the structured multi-language template API for callers
importing from ``scripts.research_framework.journal_templates_multilang``.
"""

from __future__ import annotations

from scripts.journal_templates_multilang import (
    MultiLangJournalTemplate as JournalTemplate,
    TemplateStyle,
    format_latex_preamble,
    get_multilang_template as get_template,
    get_multilang_templates,
    list_multilang_templates,
)

__all__ = [
    "JournalTemplate",
    "TemplateStyle",
    "format_latex_preamble",
    "get_multilang_templates",
    "get_template",
    "list_multilang_templates",
]
