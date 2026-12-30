# Changelog

All notable changes to FinAI Research Workflow are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.6.4] - 2026-12-31

Dependency security/lockfile refresh and CI macOS runner queue concurrency hardening.

### Changed
- **Dependencies & Lockfile Refresh (`#295`, `#296`, `#297`, `#298`)**:
  - Upgraded `cryptography` to `51.0.1`, `ruff` to `0.17.8`, `pip` to `26.3.1`, `urllib3` to `2.8.1`, `pyyaml` to `6.0.5`, `python-dotenv` to `1.2.5`, `idna` to `3.22`, `markdown-it-py` to `4.4.0`, `narwhals` to `2.30.0`, `pygments` to `2.21.1`, `pyparsing` to `3.3.4`, `tqdm` to `4.70.2`, and `cyclonedx-python-lib` to `11.14.0` in `requirements-ci-lock.txt`.
  - Expanded optional `[rag]` `sentence-transformers` compatibility range to `>=2.3.0,<7.0` in `pyproject.toml`, and bumped `codecov/codecov-action` to `v7.2.0` in `.github/workflows/ci.yml`.
- **CI Queue & Dependabot Hygiene** (`.github/workflows/ci.yml`, `.github/dependabot.yml`):
  - Added `max-parallel: 3` on the `cross-platform` smoke matrix to prevent simultaneous `macos-latest` runner queue starvation/cancellations, and constrained Docker `python` base image Dependabot updates to FinAI's validated `<3.14` range.


## [0.6.3] - 2026-12-30

Security hardening (closing CWE-95 expression-evaluation escapes), econometric accuracy & inference fixes, HITL/CLI/Studio contract alignment, wheel packaging & Docker runtime fixes, and Chinese journal LaTeX template compliance.

### Security
- **AST-Only Expression Evaluators & Sandbox Isolation (`#290`, CWE-95)**:
  - Replaced `eval()` in `mcp_servers/user_e2b_mcp/server.py` (`e2b_safe_eval`) with a bounded `ast.parse(..., mode="eval")` evaluator (rejecting attribute walking, subscripts, comprehensions, lambdas, and dunder identifiers, with PEP-508 package validation and shell quoting). Credit: Dilanka Kaushal Hewage (`r3vpwnx`).
  - Replaced `DataFrame.eval()` in `mcp_servers/user_pandas_mcp/server.py` (`pd_filter`, `pd_transform`) with a pure AST Series evaluator (`_safe_df_eval`) and enforced `--data-dir` path-traversal containment.
  - Added `-no-shell-escape` and dangerous TeX primitive blocking (`\write18`, `\input`, `\openin`, `\openout`) in `mcp_servers/user_latex_mcp/server.py`.
  - Blocked dunder attribute traversal and unsafe reflection builtins in `scripts/core/sandbox.py`, restored global `matplotlib.pyplot.savefig` on exit, fixed macOS subprocess resource-limit handling, and hardened `sandbox_runner.py` and `sandbox_executor.py`.

### Fixed
- **Econometric & Causal Inference Accuracy** (`scripts/research_framework/`, `scripts/research_directions/`):
  - Fixed `ModernDiDEngine._two_way_clustered_se` variance scaling (removed erroneous `/ n` factor, added CR1 DoF & PSD diagonal guard), populated 95% CIs across all 6 staggered DID estimators, fixed `_honest_did_simplified` breakdown logic, re-projected two-way FEs in wild cluster bootstrap draws, and upgraded cohort-level Goodman-Bacon decomposition & parallel-trends delegation.
  - Fixed `RobustnessRunner` constant-offset treatment coefficient indexing, unit-level randomization in `_test_placebo`, non-degenerate `_test_oster_bounds`, and `MediationTest` cluster bootstrap resampling multiplicity.
  - Separated executable `BaseResearchDirection` runners from `DirectionFactory` metadata entries and replaced legacy stub calls across domain modules.
- **Core Pipeline, HITL, CLI, MCP Protocol & Studio Contracts** (`scripts/cli.py`, `scripts/agent_pipeline.py`, `scripts/core/`, `mcp_servers/`):
  - Fixed `HITLGate` SQLite state reload, enforced `_run_writing_pre_gate` on `AgentPipeline.resume_pipeline()`, supported `finai studio <path>` and `finai review --draft`, preserved `LLMGateway.generate_batch` ordering and `:8000/health` runtime server, aligned `empirical_package.json` → `NumericLedger` / `AdversarialRefereeAgent` / Studio v2.5 contracts, added platform-native IDE config paths & Continue YAML list merging, and routed all 43 MCP startup diagnostics to `stderr` with fail-closed mock gating.
- **Wheel Packaging, Docker, LaTeX Templates & Documentation** (`pyproject.toml`, `docker/`, `docker-compose.yml`, `templates/latex/`, `docs/`):
  - Anchored root-only Hatchling wheel exclusions so `scripts/data/policy_registry/canonical_policies.json` ships in PyPI wheels; added Python 3.10 `tomli` dependency marker.
  - Fixed `Dockerfile.{dashboard,gateway,sse}` & `.devcontainer/Dockerfile`, disabled opt-in legal-risk scrapers (`mcp_cnki`, `mcp_wanfang`) by default in `docker-compose.yml`, and wired MCP container healthchecks.
  - Fixed compilation and Convention-#5 two-step $T \to M$ mechanism compliance across `ctex_article.tex`, `guanli_shijie.tex`, and `jinrong_yanjiu.tex`; resolved post-`v0.6.2` path & MkDocs asset references.


## [0.6.2] - 2026-12-01

Visual identity, README rendering, and repository-root declutter release. No changes to the econometric engine or public Python APIs.

### Added
- **Flagship visual assets** (`.github/demo/`, `.github/social-preview.png`, `docs/assets/`):
  - 1200×675 animated `demo.gif` interface walkthrough (`setup-ide` → `lab` → `audit` → Empirical Lab Studio v2.5 light/dark), labelled as an interface demo with no live statistical claims.
  - Bilingual 1440×860 vector architecture diagrams (`architecture-v06-zh.svg`, `architecture-v06-en.svg`) and a 1440×880 `studio-v25-preview.svg`.
  - 1280×640 and 800×800 social previews; refreshed hero/banner/quickstart SVGs with SSOT numbers (63 method modules, 43 MCP servers, 36 IDEs & harnesses, 30 journal templates, 18 skills).

### Fixed
- **README rendering on GitHub, PyPI & MkDocs** (`README.md`, `README_EN.md`, `docs/index.md`):
  - Fixed CommonMark §6.2 flanking failures where `**` next to CJK punctuation showed up as literal `**` on GitHub.
  - Rewrote HTML hero/figure blocks as plain semantic HTML so `#`, `**`, backticks and links inside them no longer appear as raw text; turned Markdown-in-`<details>` accordions into top-level sections.
  - Swapped broken Mermaid blocks (literal `\n` and `\empval{}` in node labels) for the new vector SVGs plus structured 8-stage tables; removed escaped table pipes and inline table math.

### Changed
- **Repository-root declutter** (67 → 47 root entries; `output/` removed from the tracked tree):
  - Moved `BENCHMARK.md`, `FAQ.md`, `INSTALL.md`, `MAINTAINERS.md`, `QUICKSTART.md`, `ROADMAP.md`, `SETUP_GUIDE.md` and `USAGE_GUIDE.md` into `docs/`, and `FIN_BRIEF.md` into `examples/_template/`.
  - Moved `Dockerfile.{dashboard,gateway,sse}` into `docker/`, `FUNDING.yml` / `codecov.yml` / `.all-contributorsrc` into `.github/`, IDE manifests into `config/ide_manifests/`, `run.sh` / `run.bat` into `scripts/`, and tracked case-study scripts into `examples/case_studies/`; removed the redundant `MANIFEST.in`.
  - Updated all callers (CI workflows, `docker-compose.yml`, `pyproject.toml`, `mkdocs.yml` nav, `scripts/cli.py`, `scripts/check_openssf.py`, tutorials) to the new paths.

## [0.6.1] - 2026-12-01

Module completeness, zero-`F821` codebase guarantee, CLI/MCP/UI rock-solid polish, 5-way 18-skill sync, and refreshed documentation & GitHub Pages site.

### Fixed
- **Zero-`F821` Codebase Guarantee & Runtime Crash Elimination** (`scripts/`, `mcp_servers/`):
  - Resolved all undefined-name (`F821`) and runtime hazards across `scripts/research_framework/`, `scripts/core/`, `scripts/research_directions/`, top-level scripts, and all 43 `mcp_servers/` (**0 `F821` errors repo-wide**).
  - Fixed `robustness_runner.py` SHA-256/MD5 method cache (`import hashlib`), replaced fabricated uniform PSM fallback in `regression_engine.py` with empirical linear-probability propensity scores, wired `CachedDataFetcher.nl_query()` + Layer-0 `EmpiricalCatalog` / `ProxyLaunderingAuditor` checks in `data_fetcher.py`, fixed `WorkflowVisualizer.to_modern_html()` JS template escaping, and aligned `DataFetchAgent.reflect()` dict contract.
- **Unified `finai` CLI, Entrypoints & Lazy Secret Loading** (`scripts/cli.py`, `scripts/agent_pipeline.py`, `scripts/ai_router.py`, `scripts/research_framework/enhanced_pipeline.py`):
  - Fixed `finai draft` / `finai pipeline` `parse_args(argv)` crash, added `--interactive` / `--max-iter`, made `ai_router._load_secrets()` lazy (never mutating `os.environ` or invoking macOS Keychain at import time), fixed `finai doctor`, added `finai --version` (`-V`), `finai novelty`, `finai review --adversarial --panel`, and `finai lab --method`.
  - Fixed `enhanced_pipeline.py` `summary()` dict handling, offline `--allow-demo` run (skipping remote `AAPL` probe), `numeric_ledger.json` persistence, and automatic `PolicyGrounder` specification wiring.
  - Hardened `health_check.py` (`/v1` URL normalization), `setup_wizard.py`, `register_mcp_servers.py` (`datetime` backup fix & `.venv` fallback), `start_research.py`, `report_generator.py`, `workflow_viz_server.py`, and `journal_template.py`.
- **43-MCP Server Integrity & Honest Mock Governance** (`mcp_servers/`, `scripts/core/mock_data_governance.py`, `config/mcp_profiles.json`):
  - Fixed stdio startup `NameError` (`server = create_server()`) and key-before-mock ordering in `user_chinese_customs`, `user_cnrd`, `user_sipo`, and `user_third_party_esg`.
  - Unblocked live public IMF SDMX-JSON (`user_imf_data`) and OECD QNA (`user_oecd_data`) HTTP calls under `MCP_MOCK_MODE=disabled`, fixed `_SESSION` in `user_cryptocompare`, guarded optional `akshare`/`bs4`/`yfinance` imports cleanly across all 43 servers, populated `data_mode` in `SERVER_METADATA.json`, and expanded `KNOWN_MOCK_MCPS` (5 pure + 11 hybrid).
- **Secondary UI Surfaces** (`scripts/dashboard.py`, `scripts/core/dashboard_advanced.py`, `scripts/core/interactive_explorer.py`):
  - Fixed `render_tasks()` `col5` crash and replaced placeholder stubs with live file preview, cache telemetry, and 43-MCP inventory in `dashboard.py`; fixed numeric cost sorting & filtered DAG edges in `dashboard_advanced.py`; fixed `RegressionDiagnosticsExplorer.to_plotly_figure()` and implemented real pre-period DID slope t-tests in `interactive_explorer.py`; cross-linked **Empirical Lab Studio v2.5** across all three UIs.

### Changed
- **PEP 562 Lazy Public Exports & Claim-Ceiling Guardrails** (`scripts/research_framework/__init__.py`, `scripts/core/__init__.py`, `scripts/core/empirical_package.py`, `config/halt_rules/empirical_paper.yaml`, `.github/dependabot.yml`):
  - Converted `scripts.research_framework` to PEP 562 lazy `__getattr__` (cutting cold import time by >99% to `<0.2s`) and exported all v0.6 flagship engines across `scripts.research_framework` and `scripts.core`.
  - Enforced two-step $T \to M$ channel-effect doctrine and Sobel/Bootstrap share family deduplication across `empirical_package.py`, `SectionWritingAgent`, `llm_reviewer.py`, and `empirical_paper.yaml`, plus Dependabot `github-actions` grouping.
- **5-Way 18-Skill Sync, Refreshed `使用指南.md` & MkDocs Site** (`scripts/sync_skills.py`, `使用指南.md`, `USAGE_GUIDE.md`, `AGENTS.md`, `CLAUDE.md`, `mkdocs.yml`, `.github/workflows/docs.yml`):
  - Synchronized all 18 AI skills with zero drift across `knowledge/skills/`, `.claude/skills/`, `.github/skills/`, `.cursor/skills/`, and `.agents/skills/` (`python scripts/sync_skills.py --check`).
  - Overhauled `使用指南.md` (13 chapters), agent rules, README 36-harness tables, and `mkdocs.yml` + GitHub Pages deployment workflow.

## [0.6.0] - 2026-12-01

Ecosystem, UI, Documentation & Deep Research Skills release.

### Added
- **36-Platform IDE & AI Agent Harness One-Click Importer** (`scripts/core/ide_harness_setup.py`,
  `scripts/cli.py`, `docs/IDE_HARNESS_SETUP.md`):
  - Data-driven `HARNESS_REGISTRY` supporting **36 mainstream harnesses** across 4 categories:
    12 AI IDEs, 10 VSCode/editor extensions, 10 CLI coding agents, and 4 desktop MCP hosts
    (100% backward compatible with `cc`, `codex`, `wb`, `cursor`, `antigravity`/`反重力`).
  - Accurate JSON / TOML / YAML config serialization, schema-aware `mcp_key` mapping
    (`mcpServers`, `servers`, `context_servers`, `mcp_servers`, `extensions`, `mcp`,
    `amp.mcpServers`), non-destructive safe merge with `.bak` snapshots, and
    `finai setup-ide --list / --category / --detect / --target / --profile / --apply`.
- **Empirical Lab Studio v2.5 & Studio Hub UI Beautification** (`scripts/core/empirical_explorer_html.py`,
  `scripts/workflow_viz_server.py`):
  - Editorial-academic Research IDE aesthetics (100% offline, zero CDN) with warm-alabaster
    Light and deep slate-ink Dark themes (`data-theme` + `localStorage` + `prefers-color-scheme`).
  - Sticky command bar with project badge, Write-Gate traffic-light pill, Quick Export menu,
    5-card KPI bento ribbon, pill-tab transitions, theme-aware interactive SVGs with floating
    coef/SE/CI/p-value tooltips, and `@media print` academic stylesheet.
- **Flagship Bilingual Documentation Redesign** (`README.md`, `README_EN.md`, `docs/index.md`):
  - Dark/light adaptive Hero header, cohesive Shields.io badge strip, 6-dimension "Why FinAI?"
    comparison, Mermaid End-to-End Trustworthy Empirical Research Loop, 36-harness integration
    matrix, 3-step Quick Start, and SSOT-synced collapsible deep reference.
- **Deep Research Skills & `econ-review` Findings Ledger Upgrade** (`.cursor/skills/`,
  `.claude/skills/`, `scripts/core/llm_reviewer.py`):
  - Upgraded 8 core research skills (`fin-novelty-check`, `fin-data-acquisition`,
    `fin-experiment-design`, `fin-paper-draft`, `fin-paper-figure`, `fin-review-loop`,
    `fin-full-pipeline`, `fin-submit-check`) to wire v0.4/v0.5 engines and `econ-review` rigor.
  - Added structured `ReviewFinding` Findings Ledger, `PrioritizedFixItem` /
    `build_prioritized_fix_plan()`, and `render_referee_report_markdown()` (AER & 《经济研究》)
    in `scripts/core/llm_reviewer.py` with full backward compatibility.

## [0.5.0] - 2026-12-01

Major release delivering end-to-end verifiable academic research infrastructure across
3 waves plus one-click multi-IDE / Agent Harness onboarding.

### Added
- **Multi-IDE / Agent Harness One-Click Importer** (`scripts/core/ide_harness_setup.py`,
  `finai setup-ide` / `finai harness`, `docs/IDE_HARNESS_SETUP.md`):
  - Supports **Claude Code (`cc`)**, **OpenAI Codex (`codex`)**, **Windsurf / Workbench (`wb`)**,
    **Cursor (`cursor`)**, and **Antigravity / 反重力 (`agy` / `反重力`)** with `--target all`.
  - Dynamically reuses `scripts/register_mcp_servers.py` and `config/mcp_profiles.json`
    (zero hardcoded secrets), generates valid JSON/TOML configs, safely merges with existing
    user MCP servers, creates timestamped `.bak` backups on `--apply`, and defaults to
    `--dry-run` preview.
- **Wave 1 — Numeric Provenance, Claim-Citation Auditor, Studio v2 & Unified CLI** (#276):
  - Numeric provenance ledger (`scripts/core/numeric_provenance.py`), LaTeX macro compiler,
    and manuscript trace index (`scripts/core/manuscript_trace.py`) wired into `audit_manuscript`.
  - Verifiable claim-evidence-citation auditor (`scripts/core/citation_verifier.py`) with
    anti-DOI-hijacking and bilingual stance verification (`scripts/citation_stance.py`).
  - Empirical Lab Studio v2 (`scripts/core/empirical_explorer_html.py`), Panel Profiler
    (`scripts/core/panel_profiler.py`), Unified Studio Hub (`scripts/workflow_viz_server.py`),
    and flagship `finai lab` / `finai studio` / `finai audit` CLI commands.
- **Wave 2 — Causal Method Router, Structural DAG Auditor & Executable Adversarial Referee** (#277):
  - `CausalMethodRouter` (`scripts/research_framework/causal_router.py`) and structural
    Causal DAG auditor (`scripts/core/causal_dag_auditor.py`) hooked into `EnhancedPipeline`.
  - Executable adversarial referee with 8 empirical attacks (`scripts/core/adversarial_referee.py`)
    and interactive R&R Workbench (`scripts/core/rr_workbench.py`) with dedicated Studio v2 tabs.
- **Wave 3 — DSL/PPI++ Debiased Text Econometrics, Schema-Aware Catalog & Structured Novelty** (#278):
  - PPI++ and DSL debiased text-as-data econometrics (`scripts/research_framework/dsl_ppi_econometrics.py`)
    and Chinese clause matching improvements in `scripts/core/text_data_pipeline.py`.
  - Schema-aware empirical data catalog (`scripts/core/empirical_catalog.py`), anti-proxy-laundering
    guards, canonical policy grounder (`scripts/core/policy_grounder.py` + `canonical_policies.json`),
    and write-gate hooks in `scripts/core/empirical_package.py`.
  - Structured 5-tuple bilingual novelty & positioning engine (`scripts/core/novelty_engine.py`).

## [0.4.0] - 2026-11-28

Top-journal AER / 《经济研究》 econometrics, publication visualization suite,
and fail-closed write-gate hardening (#275).

### Added
- **AER / 《经济研究》 publication visualization suite** (`scripts/research_framework/empirical_figures.py`,
  `scripts/plot_utils.py`, `scripts/core/plotstyle_validator.py`) with CJK font routing and
  offline HTML empirical explorer (`scripts/core/empirical_explorer_html.py`).
- **Top-journal referee rubrics, LaTeX templates & AEA replication package generator**
  (`scripts/core/replication_package.py`, `scripts/core/llm_reviewer.py`, `scripts/journal_template.py`).
- **Pure-Python staggered DID, joint event study, and Jiang / Romano-Wolf multiple testing**
  with corrected TWFE, Oster bounds, and wild cluster bootstrap (WCR) implementations.

### Fixed
- Enforced fail-closed write-gate, lazy `scripts/core/__init__.py` exports, offline
  `audit_guard.py --offline` mode, and `requirements-ci-lock.txt` security upgrades (#273, #275).

## [0.3.1] - 2026-09-16

Patch on the `0.3` line. GitHub Latest stayed at `v0.3.0` after the write-gate
follow-ups; this tag is the current stable.

### Added
- Write-gate **inference floor** on core packages: staggered DID as a baseline
  column, few-cluster SE, pre-trend sensitivity (#229).
- English manuscript audit for H1-rejected / non-claim memos, plus
  `_same_construct` measure affixes so `财政支出` vs `财政支出份额` count as
  one channel (#219 #220 #229).

### Changed
- `facts_before_reg` is optional (WRITE_GATE §48.3); an empty slot no longer
  needs a dropped reason (#230).
- Patch/minor lock refresh; pin `pydantic-core==2.46.5` to match
  `pydantic==2.13.5` so CI install resolves (#223 #230).

### Fixed
- Cross-platform pytest-log artifact names unique per Python version (#222).
- CodeQL `init` + `analyze` bumped together to 4.38.0 (#229).
- URL host checks use `urlsplit().hostname`; tabular lint regex no longer
  ReDoS (#231).

## [0.3.0] - 2026-09-08

First stable release on the `0.x` line. The `v1.0.0` / `v1.0.1` tags from
2026-07-08 are historical: versioning was restarted at `0.2.0a0` for a clean
PyPI Trusted Publishing lineage, so `0.3.0` is the latest release even though
it sorts below `1.0.1`.

### Added
- **Empirical package + write-gate** (`scripts/core/empirical_package.py`, #204 #205
  #213 #214): a policy-DID draft is a *package* — gold slots (structure facts →
  stepwise → tighter compare → robust matrix → T→M mechanism table → sample flow),
  `variable_jobs` with a job attached to *this* Y, mechanism channels disjoint from
  the control battery, and a retellable `story` page. The writing pre-gate is a
  five-way conjunction (significant main ∧ jobs ∧ live T→M ∧ clean figures ∧ story);
  mechanism methods are counted by inference family, M ≠ Y, and「H1 被拒绝」fails.
  `enhanced_pipeline` step 2b now runs the gold-slot tables and writes
  `GOLD_TABLES.md` + `empirical_package.json`; `audit_guard` check 26 verifies the
  empirics → writing hand-off. CLI: `python -m scripts.core.empirical_package
  questions|scaffold|audit`.
- **Local empirical data root** (`FINAI_EMPIRICAL_DATA_ROOT`, #187): universal and
  cached fetchers read local panels before MCP/CLI; TOPIC hard-gaps are recorded in
  `SKIPPED_CONFIG.md` (`--block-on-topic-gaps` to refuse the run).
- **Empirics explore mode** (`enhanced_pipeline --explore [--panel]`, #188):
  multi-estimator + comprehensive robustness inside FinAI instead of freestyle
  `run_real_*.py` scripts.
- **Repository visual system** (#189 #190): hero/banner assets, redesigned Quick
  Demo, architecture diagrams regenerated from the version SSOT.
- `tests/test_orchestrator_hitl_resume.py`: regression coverage for post-exec HITL,
  approve→continue, reject→rerun+feedback, pending no-op, final-stage approve.
- `tests/test_empirical_package.py`: 22 tests for the package contract, write-gate
  conjunction, manuscript audit, and the Stage 6 → Stage 7 search path.

### Changed
- **Fail-closed Mock handling** (#192): synthetic/demo data is never substituted
  silently; Quick Demo states its data source up front.
- **LLM judge scores** (#201 #202) are parsed from the prompt schema instead of
  regex-guessing the free text.
- Dependencies: patch-and-minor lock refresh (#198 #206); GitHub Actions
  `codeql-action` 4.37.9 (init + analyze bumped together, #203 #211 #212),
  `docker/setup-buildx-action` 4.3.0 (#210), `actions/stale` 11 (#163),
  `codecov/codecov-action` 7 (#164).

### Fixed
- **`pipeline.run_did` Frisch–Waugh bug**: the within-transform demeaned y and the
  controls but left the DID interaction on its original scale (and pooled OLS had
  no intercept), so the coefficient was not the TWFE estimate. The interaction is
  now demeaned with the rest of the design and a constant is added; new
  `tests/test_run_did_fwl.py` checks equality with the dummy-variable (LSDV)
  estimate to 1e-8. `gold_tables` already residualised the whole matrix locally.
- **TokenBucketRateLimiter per-server collisions**: replaced `hash()`-slot
  buckets with exact per-server dict keys so `rate_limit_per_server` no longer
  flakes under PYTHONHASHSEED / xdist (CI `test_per_server_rate_limit`).
- **Writing pre-gate compat**: stop inventing `baseline_p=1.0` for
  `negative_result_handler` on the writing track (always blocked). Soft-skip
  unless real baseline stats are present in writing/refinement payloads;
  keep fail-closed for manuscript/reference/data_source import failures.
- **Deprecated CLI modes**: `research_framework/pipeline.py` accepts
  `data|analysis|draft|lit-review|novelty-check|regression` again as aliases
  that print an actionable redirect and exit 2 (DeprecationWarning; no silent
  reimplementation). Makefile `validate-novelty` and lit-review docs updated.
- **Dual-track docs**: clarified writing (`agent_pipeline`) vs empirical demo
  (`research_framework/pipeline.py`) vs production empirics (`enhanced_pipeline` /
  `modern_did`) in `ARCHITECTURE.md` §0, `AGENTS.md`, `api_reference.md`,
  `README.md`, `CLAUDE.md`; removed dead CLI modes (`data`/`analysis`/`draft`/
  `lit-review`) from argparse and examples.
- **NoveltyGate real search**: `_check_novelty` now queries Semantic Scholar +
  OpenAlex via `literature_download`, filters by `lookback_years`, soft-boosts
  top journals, scores token Jaccard; LLM heuristic only when search is down
  (documented in report `search_status`).
- **Writing pre-gate data_source_checker**: fixed wrong import
  `scripts.research_framework.data_source_checker` → `scripts.data_source_checker`;
  added `check_data_sources()` adapter; gate reports are normalized to dicts;
  failures are fail-closed (`passed=False`) instead of silent greenlight.
- **HITL post-exec + resume semantics**: `AgentOrchestrator` previously called
  `HITLGate.hold()` *before* `agent.run()`, so gated stages often never executed;
  `resume_pipeline` also clamped/skipped incorrectly. Gates now hold **after**
  real agent output (with `stage_result` in gate content). Approve continues from
  the next step; reject re-runs the same stage with `prior_rejection_feedback`;
  resume while still PENDING is a no-op (fail-closed). Prior stage results are
  carried via `_resume_stage_results`.
- **PDF / post-run bookkeeping dead path**: end-to-end TeX/PDF generation and
  provenance/HITL bookkeeping lived under `_auto_generate_arch_diagrams` after
  `return arch_paths` (unreachable). Moved into `AgentPipeline.run()` (and
  mirrored on successful `resume_pipeline`), skipped while HITL-paused.
- **Agent-host entry robustness**: isolation / non-interactive hosts previously had no
  fail-closed FinAI entry when LLM was missing and Mock was forbidden, so agents
  freestyled outside the official pipeline. Added `scripts/agent_host_entry.py` and
  `scripts/core/agent_host_report.py` to write canonical `output/SKIPPED_CONFIG.md` +
  `output/FINAL.md`, wired the same artifacts into `agent_pipeline` exit code 4, and
  documented the protocol in `AGENTS.md` / `fin-full-pipeline` skill.

## [0.2.0a1] - 2026-08-07

### Fixed
- Corrected maintainer docs: `audit_guard` check count 17→25, MCP directory count 50→43, and primary entry documented as `agent_pipeline.py` (not `agent.py`).
- Fixed `Makefile` `pipeline-lit` target (removed nonexistent `--stage lit`; points to `literature_download.py`).

### Changed
- Cleared stale PyPI publish workflow waits for mismatched GitHub tags (`v1.0.0`/`v1.0.1`/`v0.2.0-alpha`) that would have uploaded wrong/conflicting package versions.
- Bumped package version to `0.2.0a1` for a clean Trusted Publishing release aligned with `pyproject.toml`.

### Fixed (audit_fix_2026_07_12, carried in tree)
- **T001**: Removed mechanism tests from `scripts/us_esg_regression.py` that
  constructed `cds_proxy`, `rating_proxy`, and `analyst_cov_proxy` as linear
  functions of treatment variables (endless tautology — would mechanically
  re-state the baseline DID coefficient). Table 5 now outputs an "Omitted"
  notice with reference to future work using genuine IBES / TRACE / S&P data.
- **T002**: `SyntheticControlEngine.sig` no longer returns heuristic stars
  based on raw RMSPE ratio thresholds. New `.sig` reads permutation p-value
  from `inference()`. Legacy heuristic preserved as `.rmspe_ratio_sig`.
- **T003**: Added `T_post < 5` warning to `process_data()` in
  `scripts/us_esg_regression.py` per Roth & Sant'Anna (2023, *Biometrika*).
  Table 3 tablenotes updated with explicit "illustrative, not definitive" caveat.
- **T004**: Fixed `pyproject.toml` `force-include` paths. Previous config
  referenced `finai_research_workflow/<dir>` (nonexistent source), causing
  hatchling to fail with `Forced include not found`. Now correctly points to
  actual source directories (`config`, `templates`, `knowledge`, `mcp_servers`).
- **T005**: Added `examples/_template/` skeleton (5 markdown files + README)
  for users to bootstrap new research projects. Updated `.gitignore` to allow
  template through.
- **T006**: Added synthetic test fixtures (`data/sample/`): 250-obs ESG panel,
  300-obs staggered DID panel, 5-entry BibTeX. README documents they are
  for offline testing only.
- **T007**: Added 2 Jupyter notebooks (`notebooks/00_quickstart.ipynb`,
  `notebooks/01_did_lab.ipynb`) with Angrist-Pischke MHE Ch.4 walk-through.
- **T008**: Added `scripts/generate_fixtures.py` for reproducible fixture
  generation. Defaults seed=42 for deterministic output.
- **T009**: Fixed `README_EN.md` Zenodo DOI badge (`PENDING` → `21262689`)
  and removed duplicate "Architecture overview" entry.
- **T010**: Aligned `README_EN.md` structure with `README.md` — added
  "Why FinAI Research Workflow?", expanded Quality Gates, added comparison
  table with alternatives.

### Added
- 16 regression tests across 3 new files:
  - `tests/test_us_esg_regression_t001_audit.py` (7 tests, T001)
  - `tests/test_synthetic_control_t002_audit.py` (8 tests, T002)
  - `tests/test_us_esg_t003_shortpanel.py` (6 tests + 1 skipped, T003)

## [0.2.0a0] - 2026-07-11

### Added

- `mcp_servers/_shared/_version.py`: single source of truth for APP_VERSION/APP_NAME,
  reads from top-level `pyproject.toml` (skips `mcp_servers/pyproject.toml` sub-package)
- 3 GitHub Discussion seed posts (#135 release announcement, #136 ideas/arXiv
  auto-submit, #137 Q&A install) for community seeding
- `audit_guard.py` Check 16: scans 260+ scripts/**/*.py files for hardcoded
  `vX.Y.Z` version drift from `[project].version`
- `tests/test_version_drift.py`: 14 regression tests covering CLI banner, MCP
  servers (sec_edgar/cryptocompare/newsapi), `gen_architecture_diagrams.py`
- GitHub Description updated with accurate numbers (43 MCP, 47 methods, 30 templates)
- 3 GitHub Discussion templates + 4 kinds of category defaults enabled

### Fixed

- `scripts/cli.py` banner: was hardcoded `v1.0.0`, now dynamic from pyproject
- `scripts/cli.py` `version_cmd`: fallback `"1.0.0"` → 5-tier resolution
  (pyproject → importlib.metadata → "0.0.0+unknown")
- `mcp_servers/user_sec_edgar/server.py`: `APP_VERSION = "1.0.0"` → dynamic
- `mcp_servers/user_cryptocompare/server.py`: same fix
- `mcp_servers/user_newsapi/server.py`: same fix
- `scripts/gen_architecture_diagrams.py`: header() default `version="v1.0.0"`
  → dynamic; inline "v1.0.0 标签" → dynamic
- `README.md`: "~20 种计量方法" / "~30 Econometric Methods" → "47" (truth)
- `tests/test_research_directions_advanced.py`: stale docstring "all 12" → 13
- `.gitignore`: added MANUAL_TASKS.md (local-only runbook)

### Changed

- This is a pre-release (`alpha`) tag — used during the Star Audit follow-up
  phase. Next stable will be `0.3.0` once DemO GIF + topics + awesome-list
  promotion complete.

## [1.0.1] - 2026-07-08

### Fixed

- Trigger Zenodo webhook for DOI minting. The v1.0.0 release did not auto-archive
  on Zenodo because the GitHub integration toggle was enabled after the release
  was created. This patch release forces a fresh GitHub → Zenodo webhook cycle
  and re-archives the same v1.0.0 source tree (no code changes).

## [1.0.0] - 2026-07-08

### Added

- 8,048 pytest tests across 398 test files (32.2% coverage baseline)
- 47 econometric methods (DID, IV, RDD, PSM, GMM, modern staggered DID variants,
  synthetic control, synthetic DID, panel quantile, interactive fixed effects,
  triple-diff, local projections, spatial regression, ...)
- 43 MCP data-source servers (OpenAlex, ArXiv, Semantic Scholar, NBER, SEC EDGAR,
  Tushare, yfinance, FRED, World Bank, IMF, OECD, Eastmoney reports, ...)
- 30 journal templates (经济研究 / 金融研究 / JF / JFE / RFS / JPE / Econometrica / ...)
- 17 AI skills for Claude Code, Cursor, GitHub Copilot
- GitHub Discussions enabled with 6 default categories
- Smoke tests for `scripts/start_research.py` (0% → 70.5% coverage on entry point)
- Dependabot configuration for Python ecosystem security updates

### Fixed

- `scripts/research_framework/volatility_models.py::VolatilitySpillover.diebold_yilmaz`:
  four silent bugs (statsmodels API drift, shape mismatch, pandas `applymap`
  deprecation, `.loc` slice) caused the main spillover path to silently fall back
  to a correlation-based approximation. All four fixed; main path now produces
  correct diebold-yilmaz spillover indices.
- `pyproject.toml`: pytest/pytest-cov upper bounds widened to match the locked
  versions that dependabot already resolved.

### Changed

- Repository renamed from `FinAI-Research-Workflow` to `finai-research`. Old URL
  permanently 301-redirects to new URL. PyPI package name `finai-research-workflow`
  is intentionally unchanged to preserve `pip install` ergonomics.

### Known Limitations

- All LLM-generated outputs (papers, reviews, design docs) **require human
  verification before submission**. Hallucinated citations and inappropriate
  statistical claims are possible.
- Windows is a secondary platform; macOS and Ubuntu are primary tested targets.