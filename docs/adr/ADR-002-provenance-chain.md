# ADR-002: End-to-End Cryptographic Provenance Chain & `\empval{}` Numeric Ledger

## Status
Accepted (Implemented & Enforced in v0.6+)

## Context
Empirical economics and finance papers frequently suffer from silent table-to-prose drift (e.g., revising a regression specification in Table 3 while leaving stale coefficients, standard errors, or sample sizes in the manuscript body) and opaque data transformations that block AEA Data Editor replication audits.

![FinAI Provenance Chain](../assets/09-provenance-chain.svg)

## Decision
We enforce a five-stage deterministic provenance chain (`SOURCE → RAW → TRANSFORM → VALIDATE → ARTIFACT`) backed by machine-verifiable JSON ledgers and `\empval{}` LaTeX macro bindings:

1. **Source & Raw Snapshot Lineage (`scripts/core/provenance.py`)**:
   - Every local panel (`Layer 0` via `EmpiricalCatalog`) or external MCP/API response records provider, query parameters, UTC ISO-8601 timestamp, and SHA-256 content hash into `ProvenanceNode` / `ProvenanceLink` graphs.
2. **Zero-Drift Numeric Ledger (`scripts/core/numeric_provenance.py` & `scripts/core/manuscript_trace.py`)**:
   - Estimated coefficients, standard errors, $p$-values, and sample sizes are registered in `NumericLedger`, exported to `numeric_macros.tex` + `numeric_ledger.json`, and referenced in LaTeX prose via `\empval{key}` rather than hand-typed literals.
   - `manuscript_trace.py` cross-audits manuscript numbers against `empirical_package.json` to block ungrounded numeric claims.
3. **Vector & Relational Retrieval (`scripts/core/provenance_rag.py`)**:
   - `ProvenanceRAG` indexes extracted figure/table statistics in ChromaDB (with deterministic SQLite fallback and explicit `is_random_fallback` warnings — zero silent random fallbacks).
4. **Interactive Studio & Visualization Hub (`scripts/workflow_viz_server.py` & `scripts/core/empirical_explorer_html.py`)**:
   - Local lineage inspection, `empirical_package.json` audit status, and Studio v2.5 workbenches are served via `scripts/workflow_viz_server.py` (`finai studio`) and exported into AEA replication manifests (`scripts/core/replication_package.py`).

## Consequences

| Impact | Detail |
|---|---|
| **Positive** | Eliminates table-to-text transcription drift across manuscript revisions |
| **Positive** | Produces AEA Data Editor-ready SHA-256 manifests and provenance graphs automatically |
| **Trade-off** | Requires empirical runs to emit `empirical_package.json` before causal claims enter Stage 7 drafting (enforced by `finai audit`) |

## Verification
- `finai audit output/empirical_package.json`
- `python scripts/audit_guard.py --offline` (Check 26 verifies end-to-end empirical package write-gate wiring)
