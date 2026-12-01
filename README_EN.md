<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/hero-light.svg">
  <img alt="FinAI Research Workflow — Trustworthy Empirical Research OS" src="docs/assets/hero-light.svg" width="860">
</picture>

# FinAI Research Workflow

**The Trustworthy AI Research OS for Empirical Economics & Finance**
*From governed data panels, a 6-method causal engine, and Offline Empirical Lab Studio v2.5 — to `\empval{}` zero-drift drafting, executable red-team refereeing, and AEA replication packages.*

[简体中文](README.md) | **English**

[Quick Start](#-3-step-quick-start) · [Why FinAI](#-why-finai) · [Architecture](#-end-to-end-trustworthy-empirical-research-loop) · [36 IDEs](#-36-ide--agent-harness-ecosystem) · [Demo](#-quick-demo) · [Docs](docs/index.md)

[![CI](https://img.shields.io/github/actions/workflow/status/csmar432/finai-research/ci.yml?branch=main&label=CI&style=flat-square&logo=githubactions&logoColor=white)](https://github.com/csmar432/finai-research/actions)
[![GitHub Release](https://img.shields.io/github/v/release/csmar432/finai-research?style=flat-square&color=2563EB&logo=github)](https://github.com/csmar432/finai-research/releases)
[![PyPI](https://img.shields.io/pypi/v/finai-research-workflow?style=flat-square&color=0EA5E9&logo=pypi&logoColor=white)](https://pypi.org/project/finai-research-workflow/)
[![Python](https://img.shields.io/badge/Python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-3776AB?style=flat-square&logo=python&logoColor=white)](https://github.com/csmar432/finai-research)
[![License: MIT](https://img.shields.io/badge/License-MIT-F59E0B?style=flat-square)](LICENSE)
<br>
[![IDE & Harnesses](https://img.shields.io/badge/IDE%20%26%20Harnesses-36%20Supported-7C3AED?style=flat-square&logo=visualstudiocode&logoColor=white)](docs/IDE_HARNESS_SETUP.md)
[![Standards](https://img.shields.io/badge/Standards-AER%20%26%20%E3%80%8A%E7%BB%8F%E6%B5%8E%E7%A0%94%E7%A9%B6%E3%80%8B-059669?style=flat-square)](docs/ARCHITECTURE.md)
[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.21262689.svg)](https://doi.org/10.5281/zenodo.21262689)
[![Coverage](https://codecov.io/gh/csmar432/finai-research/branch/main/graph/badge.svg)](https://codecov.io/gh/csmar432/finai-research)
[![Open in Codespaces](https://img.shields.io/badge/Codespaces-Open-526ADF?style=flat-square&logo=github)](https://codespaces.new/csmar432/finai-research)

</div>

---

> [!IMPORTANT]
> **Academic Integrity & Fail-Closed Contract**: AI-generated causal identification strategies, statistical outputs, and citations **must** be independently verified by the researcher before submission. FinAI enforces **fail-closed data routing** — mock/synthetic data is disabled by default and requires explicit opt-in (`--allow-demo` / `allow_synthetic=True`). Three opt-in legal-risk MCP servers (`user-cnki`, `user-wanfang`, `user-chinese-literature`) are disabled by default; see [LEGAL_CONSENT.md](LEGAL_CONSENT.md).

---

## ✨ Why FinAI?

Generic LLM paper wrappers hallucinate coefficients, hijack DOIs, collapse identification into naive OLS, and offer superficial prose feedback. FinAI is engineered from the ground up for **AER / JF / JFE / RFS / 《经济研究》** empirical standards:

| Dimension | Generic LLM Paper Wrappers | FinAI Research Workflow (Trustworthy Empirical OS) |
|---|---|---|
| **Numeric Ledger** | Hand-copied or hallucinated coefficients, $t$-stats, and sample sizes | ✅ **`\empval{}` Zero-Hallucination Numeric Ledger**: every manuscript number binds directly to verified `empirical_package.json` outputs |
| **Citation Integrity** | Fabricated titles, mismatched years, and hijacked DOIs | ✅ **3-Layer Anti-DOI-Hijacking Auditor**: cross-verifies every reference against OpenAlex, CrossRef, and Semantic Scholar metadata |
| **Causal Identification** | Generic prose or naive two-way fixed effects OLS | ✅ **6-Method Causal Router + d-separation DAG**: routes staggered DID, IV/2SLS, RDD, Synthetic Control/SDID, Event Study & Panel GMM with backdoor/collider checks |
| **Adversarial Review** | Shallow text-only critique with no empirical falsification | ✅ **Executable Adversarial Referee #2**: runs live placebo tests, HonestDiD sensitivity, wild cluster bootstrap, and alternative specs to stress-test claims |
| **LLM Variable Debiasing** | Plugging raw LLM scores into regressions introduces measurement bias | ✅ **DSL / PPI++ Statistical Debiasing**: Design-based Supervised Learning & Prediction-Powered Inference for unbiased estimation with AI-coded variables |
| **Empirical Exploration** | Scattered one-off scripts and non-publication plots | ✅ **Offline Empirical Lab Studio v2.5**: Light/Dark interactive workbench for regression tables, event-study figures, robustness matrices & AEA replication export |

---

## 🏗️ End-to-End Trustworthy Empirical Research Loop

FinAI separates the **Empirical Track** and **Writing Track** via a machine-auditable empirical contract and human-in-the-loop (HITL) checkpoints:

```mermaid
flowchart LR
    A["1. Data Catalog & Policy Grounder\nLocal Panels First · 43 MCP · Fail-Closed"] --> B["2. finai lab 6-Method Causal Engine\nDID · IV · RDD · SDID · Event Study · GMM\n+ d-separation DAG & DSL/PPI++ Debiasing"]
    B --> C["3. Publication Viz & Studio v2.5\nOffline Lab Workbench · 300+ DPI Plots\nGOLD_TABLES.md + empirical_package.json"]
    C --> D["4. \empval{} Zero-Drift Drafting\n30 Top-Journal LaTeX Templates\n3-Layer Anti-DOI-Hijacking Auditor"]
    D --> E["5. Executable Red-Team Referee\nAdversarial Referee #2\nPlacebo · HonestDiD · Wild Bootstrap"]
    E -- "Identification / Robustness Failure" --> B
    E -- "Audit & HITL Approved" --> F["6. AEA Replication Package\nReproducible Code · Provenance · Submission PDF"]
```

---

## 🚀 3-Step Quick Start

### Step 1: Install FinAI

```bash
# Recommended: install from PyPI inside a virtual environment
python3 -m venv .venv && source .venv/bin/activate
pip install "finai-research-workflow[extras]"

# Configure at least one LLM provider (DeepSeek / OpenAI / Anthropic)
export DEEPSEEK_API_KEY="sk-xxxx"
```

<details>
<summary>Source install / Optional econometrics & web extras</summary>

```bash
# Source checkout (recommended for contributors)
git clone https://github.com/csmar432/finai-research.git && cd finai-research
pip install -e ".[extras]"
cp .env.example .env.local   # Add DEEPSEEK_API_KEY=sk-... to .env.local

# Optional: maintained econometrics backends (linearmodels, honestdid) & local web suite
pip install "finai-research-workflow[econometrics]"
pip install "finai-research-workflow[web]"
```

</details>

### Step 2: Connect Your IDE or Agent Harness

```bash
# Auto-detect locally installed IDEs & CLI agents (36 platforms supported)
finai setup-ide --detect

# Safe-merge MCP servers, research rules & skills (auto .bak backup, zero hardcoded secrets)
finai setup-ide --target all --profile academic --apply
finai doctor   # Verify environment, API keys, and local data root
```

### Step 3: Launch Empirical Lab Studio v2.5 or the Paper Pipeline

```bash
# Empirical track: run the 6-method causal engine + Offline Empirical Lab Studio v2.5
finai lab --panel data/firm_panel.csv --topic "Carbon trading and corporate green innovation"

# Zero-data smoke test (explicit --allow-demo opt-in; never pollutes real projects)
finai lab --topic "Carbon trading and corporate green innovation" --allow-demo --output-dir ./output/demo_lab
finai audit ./output/demo_lab/empirical_package.json

# Writing track: 8-stage HITL-governed manuscript drafting pipeline
finai-pipeline --topic "Carbon trading and corporate green innovation" --use-hitl
```

---

## 🔌 36 IDE & Agent Harness Ecosystem

FinAI integrates out-of-the-box with **36 AI IDEs, VSCode extensions, CLI agents, and desktop MCP hosts** using non-destructive safe-merge (preserving your existing MCP config, zero plaintext secrets, automatic `.bak` snapshots):

| Category | Supported Platforms (36) | Integration / Target Alias |
|---|---|---|
| **AI-Native IDEs (12)** | **Cursor** · **Windsurf / Workbench (`wb`)** · **Antigravity (`agy`)** · **Trae** · **Kiro** · **Qoder** · **Zed** · **JetBrains AI / Junie** · **MarsCode** · **CodeBuddy** · **PearAI** · **Void** | `finai setup-ide --target cursor\|wb\|agy\|... --apply` |
| **VSCode Extensions (10)** | **GitHub Copilot** · **Cline** · **Roo Code** · **Kilo Code** · **Continue** · **Augment Code** · **Amazon Q Developer** · **Tongyi Lingma** · **Baidu Comate** · **Sourcegraph Cody** | MCP JSON + `.github/copilot-instructions.md` / rules |
| **CLI Agents (10)** | **Claude Code (`cc`)** · **OpenAI Codex (`codex`)** · **Gemini CLI** · **OpenCode** · **Aider** · **Goose** · **Amp** · **Droid** · **OpenHands** · **Sweep / Devin CLI** | `CLAUDE.md` / `AGENTS.md` + `.mcp.json` / `.codex/config.toml` |
| **Desktop MCP Hosts (4)** | **Claude Desktop** · **Cherry Studio** · **LM Studio** · **Jan / ChatWise** | Standard MCP JSON export & safe-merge |

```bash
finai setup-ide --target cc --profile academic --apply           # Claude Code
finai setup-ide --target codex --profile academic --apply        # OpenAI Codex (TOML)
finai setup-ide --target antigravity --profile academic --apply  # Antigravity (AGY)
finai setup-ide --target all --profile academic --guide          # Print copy-paste snippets
```

> 📖 Full config paths, JSON/TOML snippets, and verification commands are documented in **[docs/IDE_HARNESS_SETUP.md](docs/IDE_HARNESS_SETUP.md)**.

---

## 🎬 Quick Demo

<div align="center">

![FinAI guided workflow preview](.github/demo/demo.gif)

</div>

> This guided interface walkthrough illustrates supported agent hosts, the research-brief checkpoint, decoupled writing and empirical tracks, fail-closed data routing, and verifiable delivery artifacts. It is intentionally **not** a live empirical run and contains no fabricated coefficients or citations. Regenerate deterministically via `python scripts/demo/gen_quick_demo.py`.

---

## 📚 Deep Reference

<details>
<summary><strong>📊 Verified Project Metrics & Engineering Quality (SSOT)</strong></summary>

All metrics are automatically verified from disk by `scripts/count_assets.py --sync-ssot` into [`scripts/PROJECT_NUMBERS.json`](scripts/PROJECT_NUMBERS.json):

| Metric | Value | Notes |
|---|---:|---|
| MCP data servers | **43** | 28 fully free, 12 API-key, 0 stub, 3 opt-in legal-risk (disabled by default) |
| Econometric method modules | **63** | 61/63 modules tested (96.83%); staggered DID, IV/2SLS, RDD, SDID, GMM, Causal Forest, DSL/PPI++ |
| Journal templates | **30** | JF, JFE, RFS, JAE, JFQA, JPE, Econometrica, 经济研究, 金融研究, 管理世界, 会计研究, 中国工业经济 |
| 18 AI Skills (multi-IDE) | **18** | Synced across `.claude/skills/`, `.cursor/skills/`, `.github/skills/`, `.agents/skills/` |
| Automated test suite | **701 test files** | 13,054 test functions · 7 CI jobs · Ubuntu + macOS + Windows matrix |
| Coverage | **60%** | Aggregate CI gate `fail-under=60`; critical research paths >80% |
| Deterministic audit guard | **26 checks** | `python scripts/audit_guard.py --offline` catches stale metrics, fake badges & version drift |

</details>

<details>
<summary><strong>🌐 43 MCP Data Servers & Profiles</strong></summary>

Choose a profile matching your hardware and data access (`python scripts/register_mcp_servers.py --profile academic --prune`):

| Profile | Servers | Startup | Memory | Best For |
|---|---:|---:|---:|---|
| `minimal` | 5 | ~1s | ~30 MB | Demos, teaching, lightweight laptops |
| `academic` (default) | 18 | ~4s | ~100 MB | PhD students & individual researchers (100% free legal sources) |
| `quant` | 30 | ~8s | ~180 MB | Quantitative & institutional desks (Tushare / Wind / CSMAR) |
| `full` | 43 | ~12s | ~220 MB | Power users with ≥16 GB RAM |

**Highlights**:
- **Equities & Filings**: `user-yfinance` (free), `user-sec-edgar` (10-K/10-Q/8-K, free), `user-tushare` (key), `user-eastmoney-reports` (free)
- **Global Macro**: `user-fed-data`, `user-wb-data`, `user-imf-data`, `user-oecd-data`, `user-province-stats`, `user-financial` (all free)
- **Academic Literature**: `user-openalex` (400M+ papers & citation graph), `user-arxiv`, `user-semantic-scholar`, `user-context7`

See [docs/tutorials/04-mcp-marketplace.md](docs/tutorials/04-mcp-marketplace.md) and [docs/MCP_SERVER_TIERING.md](docs/MCP_SERVER_TIERING.md) for the full catalog.

</details>

<details>
<summary><strong>🧠 8-Stage Research Pipeline & 18 AI Skills</strong></summary>

```text
Stage 0  Health Check       → finai doctor / scripts/health_check.py
Stage 1  Idea Generation    → fin-idea-discovery · fin-generate-idea (8–12 falsifiable ideas)
Stage 2  Literature Review  → fin-lit-review (OpenAlex / ArXiv / Semantic Scholar)
Stage 3  Novelty Check      → fin-novelty-check (5-Tuple structured novelty positioning)
Stage 4  Empirical Design   → fin-experiment-design (DID / IV / RDD / SDID + DAG checks)
Stage 5  Data Acquisition   → fin-data-acquisition (local panel → cache → 43 MCP, fail-closed)
Stage 6  Empirical Lab      → finai lab / enhanced_pipeline (gold tables + T→M channels + robustness)
Stage 6.5 Write-Gate Audit  → finai audit empirical_package.json
Stage 7  Paper Drafting     → fin-paper-plan · fin-paper-draft · fin-paper-figure · fin-paper-convert
Stage 8  Red-Team Review    → fin-review-loop · fin-submit-check (executable referee + submission checks)
```

Additional skills: `fin-full-pipeline` · `fin-paper-writing` · `fin-brief-generator` · `fin-ref-paper` · `fin-viz-launch` · `fin-arch-diagram`.

</details>

<details>
<summary><strong>📐 Numerical Correctness & Architecture Diagrams</strong></summary>

Beyond unit tests, `pytest tests/test_numerical_correctness.py -v` verifies econometric estimators recover known DGP ground truth (OLS, DID, IV/2SLS, Kleibergen-Paap F).

- **Writing Track**: ![Writing Track](.github/demo/06-writing-track.svg)
- **Fail-Closed Data Routing**: ![Data Routing](.github/demo/07-data-routing.svg)
- **Modern DID Selection**: ![Modern DID Selection](.github/demo/08-did-selection.svg)

</details>

<details>
<summary><strong>📖 Documentation & Ecosystem</strong></summary>

- **Full Chinese Manual**: [使用指南.md](使用指南.md) (13 chapters)
- **IDE & Harness Setup**: [docs/IDE_HARNESS_SETUP.md](docs/IDE_HARNESS_SETUP.md)
- **Architecture & Dual-Track Design**: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- **Tutorials**: [docs/tutorials/](docs/tutorials/) · **API Reference**: [docs/api_reference.md](docs/api_reference.md)
- **Mock Data Policy**: [docs/MOCK_DATA_POLICY.md](docs/MOCK_DATA_POLICY.md) · **Docker**: [docs/DOCKER_INSTALL.md](docs/DOCKER_INSTALL.md)
- **Complementary Ecosystem**: While libraries like [`dowhy`](https://github.com/py-why/dowhy), [`StatsPAI`](https://github.com/brycewang-stanford/StatsPAI), and [`diff-diff`](https://github.com/igerber/diff-diff) focus on causal algorithms, FinAI provides the **end-to-end empirical research workflow OS** uniting governed data, 63 econometric modules, 30 journal templates, `\empval{}` zero-drift drafting, and executable adversarial review.

</details>

---

## 📝 Citation, Maintainer & Contributing

If FinAI accelerates your empirical research, please ⭐ star the repository and cite:

```bibtex
@software{finai2026,
  title   = {FinAI Research Workflow: An End-to-End Trustworthy AI Pipeline for Economic and Financial Research},
  author  = {csmar432},
  year    = {2026},
  version = {0.6.1},
  doi     = {10.5281/zenodo.21262689},
  url     = {https://github.com/csmar432/finai-research}
}
```

- **Maintainer**: [@csmar432](https://github.com/csmar432) · [Issues](https://github.com/csmar432/finai-research/issues) · [Discussions](https://github.com/csmar432/finai-research/discussions) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md)
- **Sponsor**: [GitHub Sponsors](https://github.com/sponsors/csmar432) · [Afdian (爱发电)](https://afdian.net/a/finresearch)

---

<p align="center">
  <sub>MIT License · Built for rigorous empirical economists & financial researchers · 2026</sub>
</p>
