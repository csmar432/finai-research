"""Backward-compatible facade for provenance-enhanced RAG.

Canonical implementation lives in ``scripts/core/provenance_rag.py``.
This module re-exports the LaTeX-table provenance RAG API for callers
importing from ``scripts.research_framework.provenance_rag``.
"""

from __future__ import annotations

from scripts.core.provenance_rag import (
    ExtractedNumber,
    LatexNumberExtractor as NumberExtractor,
    LatexProvenanceRAG as ProvenanceRAG,
    NumberWithContext,
    ProvenanceResult,
    RAGResult,
    _CJK_RE,
)

__all__ = [
    "ExtractedNumber",
    "NumberExtractor",
    "NumberWithContext",
    "ProvenanceRAG",
    "ProvenanceResult",
    "RAGResult",
    "_CJK_RE",
]
