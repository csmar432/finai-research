# FinAI Research Workflow — Roadmap

> Last updated: 2026-12-01
> Current Status: **v0.6.2** (Production Trustworthy Empirical Research OS)

This document outlines completed milestones and upcoming horizons for FinAI Research Workflow.
Community feedback and GitHub Issues/Discussions directly shape prioritization.

---

## Vision

**FinAI** is an end-to-end trustworthy AI research operating system for empirical economics and finance — connecting governed local/MCP panels, a 6-method causal engine, and Offline Empirical Lab Studio v2.5 with `\empval{}` zero-drift LaTeX drafting, 3-layer anti-DOI-hijacking citation verification, executable red-team refereeing, and AEA replication packages.

---

## Delivered Milestones (v0.3 – v0.6)

### ✅ v0.3 – v0.4 — Foundation, Fail-Closed Governance & Multi-Method Econometrics
- [x] Stable GitHub Releases & PyPI distribution (`finai-research-workflow[extras]`)
- [x] Fail-closed data governance (`allow_synthetic=False`, `MCP_MOCK_MODE=disabled` by default)
- [x] 43 MCP servers with hardware/use-case profiles (`minimal`, `academic`, `quant`, `full`)
- [x] 63 econometric method modules (`61/63` tested) & 19 automated robustness checks
- [x] 30 EN/ZH/JP/DE journal LaTeX templates (`AER`, `JF`, `JFE`, `RFS`, `经济研究`, `金融研究`, `管理世界`, etc.)
- [x] Streamlined `<300`-line bilingual READMEs with deterministic guided workflow preview GIF
- [x] 7-job CI matrix across Ubuntu, macOS, and Windows (Python 3.10–3.13) + 26-check `audit_guard.py`

### ✅ v0.5 – v0.6 — Trustworthy Empirical OS & 36-Harness Ecosystem
- [x] Unified `finai` CLI (`init`, `setup-ide`, `doctor`, `lab`, `studio`, `audit`, `novelty`, `draft`, `review`)
- [x] One-click non-destructive setup for **36 AI IDEs, VSCode extensions, CLI agents, and desktop MCP hosts** (`finai setup-ide` with `.bak` backups) & 5-way synchronized 18 AI skills (`sync_skills.py --check`)
- [x] **Offline Empirical Lab Studio v2.5** (Light/Dark editorial UI, 5-card KPI ribbon, interactive SVG hover probes, Quick Export)
- [x] **6-Method `CausalMethodRouter`** + **`d-separation` `CausalDAGAuditor`** (bad-control & collider detection)
- [x] **DSL & PPI++ Statistical Debiasing** (`dsl_ppi_econometrics.py`) for LLM-annotated variables
- [x] **`\empval{}` `NumericLedger`** + **`manuscript_trace.py`** zero-drift manuscript binding
- [x] **3-Layer Anti-DOI-Hijacking & Stance Auditor** (`CitationVerifier` + `ClaimCitationAuditor`)
- [x] **Executable Adversarial Referee #2** (8 empirical falsification attacks) + **`econ-review` Findings Ledger & Prioritized Fix Plan** + **`RRWorkbench`** point-by-point response generator
- [x] **Schema-Aware `EmpiricalCatalog`**, **`ProxyLaunderingAuditor`**, **`PolicyGrounder`**, **5-Tuple `StructuredNoveltyEngine`**, and **AEA Data Editor `replication_package.py`**
- [x] Automated MkDocs Material documentation site deployed to GitHub Pages

---

## Upcoming Horizons

### 🎯 v0.7 — Deep Empirical Replication & Cross-Language Bridges (2027-Q1)
- [ ] Native Stata `.do` & R (`fixest` / `did` / `rdrobust`) bidirectional parity runners from `empirical_package.json`
- [ ] Expanded policy shock knowledge base (global central bank, industrial, and trade shocks with automated overlap matrices)
- [ ] Interactive DAG visual editor inside Empirical Lab Studio
- [ ] Aggregate test coverage gate raised from 60% → 70%+

### 🌟 v1.0 — Institutional & Collaborative Research OS (2027-H1)
- [ ] Plugin SDK for pip-installable third-party econometric estimators and institutional data connectors
- [ ] Multi-coauthor shared `NumericLedger` & `RRWorkbench` review sessions
- [ ] End-to-end arXiv & journal submission preflight archive builder with reproducible container lockfiles

---

## Transparency Notes

- **Fail-Closed Mock Policy**: Mock/demo branches across MCP servers and pipelines are **disabled by default** (`MCP_MOCK_MODE=disabled`, `allow_synthetic=False`). Users must pass `--allow-demo` or `MCP_MOCK_MODE=allow` for demos, and mock outputs carry explicit watermarks prohibiting publication use.
- **Legal-Risk Opt-In**: `user-cnki`, `user-wanfang`, and `user-chinese-literature` remain excluded from all default profiles; see [LEGAL_CONSENT.md](https://github.com/csmar432/finai-research/blob/main/LEGAL_CONSENT.md).

---

*Maintained by [csmar432](https://github.com/csmar432). Contributions welcome — see [CONTRIBUTING.md](https://github.com/csmar432/finai-research/blob/main/CONTRIBUTING.md).*
