# AGENTS.md — Canonical Agent Entry Point (36 IDEs & Agent Harnesses)

> **Purpose**: Canonical entry point for tools reading `AGENTS.md` (OpenAI Codex,
> Antigravity / 反重力, GitHub Copilot, Sourcegraph Amp, OpenCode, Factory Droid,
> Devin/Sweep, Cherry Studio, LM Studio, Jan/ChatWise, etc.), paired with
> `CLAUDE.md` (Claude Code) and `.cursor/rules/system-init.mdc` (Cursor IDE).
>
> **Size budget**: strictly under 32 KiB (Codex's `project_doc_max_bytes`).
> Defer deep reference to `使用指南.md` and `docs/`.

---

## Project: 论文-研报工作流 · FinAI Research Workflow

**One-liner:** Trustworthy empirical economics & finance AI OS — from governed panels and a 6-method causal engine to `\empval{}` zero-drift LaTeX manuscripts, executable red-team refereeing, and AEA replication packages.

Automates the dual-track 8-stage research workflow (idea → lit review → 5-tuple novelty → causal & DAG design → fail-closed data → empirical lab & Studio v2.5 → `\empval{}` draft → executable review) with **43 MCP data servers**, **63 econometric method modules** (`19` automated robustness checks), **30 journal templates**, **18 AI skills** (5-way synced), and **36 supported IDEs & agent harnesses**.

**Repo:** https://github.com/csmar432/finai-research  
**License:** MIT

---

## Quick Start

```bash
# 1. Install (Python 3.10–3.13)
pip install -e ".[extras]"                      # from source (recommended)
pip install "finai-research-workflow[extras]"   # from PyPI

# 2. Configure LLM & connect your IDE / CLI harness (36 platforms, safe-merge + .bak)
cp .env.example .env.local                      # set DEEPSEEK_API_KEY=sk-...
finai setup-ide --detect
finai setup-ide --target all --profile academic --apply
finai doctor

# 3a. Empirical Track: 6-Method Causal Engine + Offline Empirical Lab Studio v2.5
finai lab --panel data/firm_panel.csv --topic "Carbon trading and green innovation"
# (or zero-data demo with explicit opt-in: --allow-demo --output-dir ./output/demo_lab)
finai audit ./output/empirical_package.json
finai studio ./output/empirical_explorer.html

# 3b. Clarify + Writing Track (HITL-governed)
python scripts/start_research.py --topic "Carbon trading and green innovation"
finai draft --topic "Carbon trading and green innovation" --venue "经济研究" --use-hitl
finai review --draft output/fin-manuscript/draft_v1/main.tex --venue "经济研究" --adversarial --panel data/firm_panel.csv

# 3c. Agent-host / isolation slot (non-interactive, no Mock, fail-closed)
#     Writes output/SKIPPED_CONFIG.md + output/FINAL.md when blocked (e.g. no LLM).
#     Do NOT invent a parallel pipeline outside FinAI when this exits non-zero.
python scripts/agent_host_entry.py --topic "Carbon trading and green innovation"
```

---

## Agent-Host / Isolation Protocol

When a host agent is told **not to ask**, **not to wait**, and **not to use Mock**:

1. Prefer `python scripts/agent_host_entry.py` (reads `TOPIC.md` if `--topic` omitted).
2. If blocked (no LLM, missing topic, preflight refuse), **stop** after `output/SKIPPED_CONFIG.md` + `output/FINAL.md` are written (`exit 4` = LLM/config block; `exit 2` = bad/missing topic).
3. **Do not** freestyle a second research stack, fabricate citations/coefficients, or silently enable Mock.
4. Empirical work (`finai lab` / `enhanced_pipeline`) and writing (`agent_pipeline` / `finai draft`) are **separate tracks** connected via `empirical_package.json` — see `docs/ARCHITECTURE.md` §0.
5. Batch HITL off: default for `agent_host_entry`; or `FINAI_NO_HITL=1` / `--no-use-hitl` on other CLIs.
6. **Layer-0 local empirics first**: set `FINAI_EMPIRICAL_DATA_ROOT`. `EmpiricalCatalog`, `UniversalDataFetcher`, and `CachedDataFetcher` check local panels before MCP/API. Substituting city patents / overseas revenue / interest coverage for firm green patents / customs HS / bond spreads is **proxy laundering** (`ProxyLaunderingAuditor`) — forbidden.
7. **Deepen inside FinAI, don't fork outside**: use `finai lab` or `python -m scripts.research_framework.enhanced_pipeline --topic "..." --explore [--panel path]`.
8. **TOPIC integrity & delivery contract**: required artifacts are `FINAL.md` + `SKIPPED_CONFIG.md` (optional `--check-delivery` → `DELIVERY.md`). Use `--block-on-topic-gaps` to hard-stop on missing constructs.

---

## Dual-Track 8-Stage Pipeline

```text
Stage 0   Health Check       → finai doctor / python scripts/health_check.py
Stage 1   Idea Generation    → start_research.py (5-round clarify) / fin-idea-discovery
Stage 2   Literature Review  → scripts/literature_download.py + OpenAlex / ArXiv / SS MCP
Stage 3   Novelty Positioning→ finai novelty (StructuredNoveltyEngine 5-Tuple T,Y,I,S,K)
                               or scripts/agent_pipeline.py --novelty-check
Stage 4   Causal & DAG Design→ CausalMethodRouter (6 methods) + CausalDAGAuditor (d-separation)
                               + PolicyGrounder (concurrent policy overlap)
Stage 5   Data Acquisition   → EmpiricalCatalog + ProxyLaunderingAuditor + universal_data_fetcher.py
Stage 6   Empirical Lab      → finai lab / python -m scripts.research_framework.enhanced_pipeline
                               (gold tables + two-family T→M channels + 19 robustness checks
                                + DSL/PPI++ debiasing + Studio v2.5 + empirical_package.json)
Stage 6.5 Write-Gate Audit   → finai audit output/empirical_package.json
Stage 7   Zero-Drift Draft   → finai draft / agent_pipeline.py / report_generator.py 【Writing Track】
                               (NumericLedger \empval{} + 3-Layer ClaimCitationAuditor + 30 venues)
Stage 8   Red-Team Review    → finai review --adversarial (AdversarialRefereeAgent 8 attacks
                               + econ-review Findings Ledger + RRWorkbench + AEA replication_package)
```

HITL protocol (`AgentOrchestrator` / `AgentPipeline`):
1. Stage agent runs first; gate holds **after** output exists so human reviews real content.
2. `approve_step(stage)` then `resume_pipeline(paused)` → keep output, run next stage.
3. `reject_step(stage, feedback)` then `resume_pipeline(paused)` → re-run same stage with feedback.

---

## Key CLI & Script Entrypoints

| I want to... | Run this |
|---|---|
| Diagnose keys, deps & data root | `finai doctor` or `python scripts/health_check.py` |
| Connect 36 IDEs / CLI harnesses | `finai setup-ide --detect` / `finai setup-ide --target all --profile academic --apply` |
| Clarify topic (5 rounds) | `python scripts/start_research.py --topic "..."` |
| Evaluate 5-Tuple novelty matrix | `finai novelty --topic "..."` |
| Run 6-method causal lab + Studio v2.5 | `finai lab --panel data/panel.csv --topic "..." [--method auto]` |
| Open Offline Empirical Lab Studio v2.5 | `finai studio output/empirical_explorer.html` |
| Audit empirical package write-gate | `finai audit output/empirical_package.json` |
| Draft manuscript with HITL | `finai draft --topic "..." --venue "经济研究" --use-hitl` |
| Run executable red-team referee #2 | `finai review --draft output/main.tex --venue "AER" --adversarial --panel data/panel.csv` |
| Agent-host batch (fail-closed) | `python scripts/agent_host_entry.py --topic "..."` |
| List / generate 30 journal templates | `python scripts/journal_template.py --list` |
| Verify 5-way 18-skill zero drift | `python scripts/sync_skills.py --check` |
| Verify project integrity (26 checks) | `python scripts/audit_guard.py --offline` (26/26 checks) |

---

## Mandatory Conventions

1. **Layer-0 local panels & fail-closed provenance** — route through `EmpiricalCatalog` / `DataFetcher.fetch()` (`allow_synthetic=False`, `MCP_MOCK_MODE=disabled` by default). Mock/demo data requires explicit opt-in (`--allow-demo`) and must never enter manuscripts.
2. **3-layer verified citations** — verify references across OpenAlex, CrossRef, and Semantic Scholar via `CitationVerifier` & `ClaimCitationAuditor` (`citation_stance.py`). Never invent DOIs or cite retracted/hijacked works.
3. **`\empval{}` zero-drift numbers** — bind every manuscript coefficient, SE, $p$-value, and $N$ to `NumericLedger` (`numeric_provenance.py` + `manuscript_trace.py`).
4. **Causal DAG & statistical rigor** — check backdoor/bad-control/collider paths via `CausalDAGAuditor`; cluster SE at firm/treatment level; Webb wild cluster bootstrap when treated clusters < 50; HonestDiD ($\bar{M}$) & Oster ($\delta$) bounds; apply `DSLEstimator` / `PPIRegressor` whenever variables use LLM text labels.
5. **Empirical package before causal claims** — policy DID requires gold slots + live two-step $T \to M$ channels from $\ge 2$ distinct inference families (never Baron-Kenny post-treatment bad controls or Sobel share claims) + clean event-study figure. Do not write 「研究发现」 when `main_p > 0.10`; do not write 「H1 被拒绝」 / "H1 is rejected".
6. **Journals & replication** — 30 templates (`经济研究` / `AER` / `JF` / `JFE` / `RFS`, etc.) + AEA Data Editor `replication_package.py` manifest.

---

## File Layout (Skim-Level)

```text
scripts/
├── cli.py                   # Unified `finai` CLI (lab, setup-ide, audit, studio, review, doctor...)
├── agent_pipeline.py        # Writing track orchestrator (HITL gates)
├── agent_host_entry.py      # Non-interactive fail-closed agent-host entry
├── research_framework/      # 63 econometric method modules (CausalMethodRouter, modern_did, DSL/PPI++, pub_styles...)
├── core/                    # 119+ governance & agent modules (NumericLedger, CitationVerifier, AdversarialReferee, Studio v2.5...)
├── research_directions/     # 14 Python domain modules + directions.yaml
├── sync_skills.py           # 5-way skill mirror sync (`--check` zero-drift gate)
├── audit_guard.py           # 26-check deterministic project integrity guard
├── journal_template.py      # 30 EN/ZH/JP/DE journal LaTeX templates
└── register_mcp_servers.py  # 43 stdio MCP server profiles

mcp_servers/                 # 43 MCP directories (28 free + 12 keyed + 3 opt-in disabled by default)
knowledge/skills/            # 18 flat skill docs SSOT (-> .claude/skills & .github/skills)
.cursor/skills/              # 18 operational SKILL.md folders SSOT (-> .agents/skills)
docs/                        # MkDocs site, ARCHITECTURE.md, IDE_HARNESS_SETUP.md, tutorials/
```

---

## All 18 Skill Triggers

- `Skill: fin-full-pipeline` — end-to-end research workflow orchestration
- `Skill: fin-idea-discovery` — research direction discovery + early data feasibility check
- `Skill: fin-generate-idea` — 8–12 ranked falsifiable research ideas
- `Skill: fin-lit-review` — systematic multi-source literature review & citation graph
- `Skill: fin-novelty-check` — 5-Tuple $(T,Y,I,S,K)$ novelty check & `NOVELTY_POSITIONING.md`
- `Skill: fin-experiment-design` — 6-method causal routing, DAG audit & DSL/PPI++ debiasing
- `Skill: fin-data-acquisition` — Layer-0 catalog, anti-proxy-laundering, policy grounding & 43 MCP
- `Skill: fin-paper-plan` — structured outline across 30 journal templates + prose thresholds
- `Skill: fin-paper-draft` — `\empval{}` zero-drift LaTeX drafting, citation audit & AEA package
- `Skill: fin-paper-writing` — multi-section consistency & anti-AI-prose quality gate
- `Skill: fin-paper-figure` — grayscale-safe top-journal figures (≥300 DPI) & Studio v2.5
- `Skill: fin-viz-launch` — natural-language statistical chart launcher
- `Skill: fin-arch-diagram` — architecture, process-flow & CONSORT diagrams (graphviz/matplotlib)
- `Skill: fin-paper-convert` — LaTeX compilation & anonymous / arXiv / Word export
- `Skill: fin-review-loop` — `econ-review` Findings Ledger, Adversarial Referee #2 & R&R Workbench
- `Skill: fin-submit-check` — pre-submission automated audit & 10-category checklist
- `Skill: fin-brief-generator` — generate `FIN_BRIEF.md` context brief
- `Skill: fin-ref-paper` — BibTeX reference curation & metadata verification

---

## Cross-Platform & First-Touch Protocol

- **OS & Python**: macOS, Linux, and Windows supported across Python 3.10–3.13 (`event_monitor.py --interval 300` polling & `keychain_manager.py` work cross-platform).
- **Interactive First-Touch**: (1) Greet concisely & list top capabilities; (2) run `finai doctor` / `health_check.py` in background; (3) ask for research direction; (4) wait before starting the pipeline.

## Reference

- `使用指南.md` — Chinese full manual (718 lines, 13 chapters)
- `CLAUDE.md` — Claude Code detailed instructions
- `docs/IDE_HARNESS_SETUP.md` — 36 IDE & Agent Harness setup matrix
- `docs/ARCHITECTURE.md` — Dual-track & empirical contract architecture

> **CAUTION**: AI-generated causal identification strategies, statistical results,
> and citations MUST be independently verified by the human researcher before
> submission. The agent accelerates work, not replaces authorship.
