<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/hero-light.svg">
  <img alt="FinAI Research Workflow — Trustworthy Empirical Research OS" src="docs/assets/hero-light.svg" width="880">
</picture>

<h1>FinAI Research Workflow</h1>

<p>
  <strong>The Trustworthy AI Research OS for Empirical Economics &amp; Finance</strong><br>
  <em>From governed local panels, a 6-method causal engine, and Offline Empirical Lab Studio v2.5 — to <code>\empval{}</code> zero-drift manuscripts, executable red-team refereeing, and AEA replication packages</em>
</p>

<p>
  <a href="README.md">简体中文</a> &nbsp;|&nbsp; <strong>English</strong>
</p>

<p>
  <a href="#quick-start">Quick Start</a> ·
  <a href="#why-finai">Why FinAI</a> ·
  <a href="#architecture">Dual-Track Architecture</a> ·
  <a href="#studio-v25">Studio v2.5 &amp; Demo</a> ·
  <a href="#ide-ecosystem">36 IDEs &amp; Harnesses</a> ·
  <a href="#mcp-catalog">43 MCPs &amp; Metrics</a> ·
  <a href="docs/index.md">Docs</a>
</p>

<p>
  <a href="https://github.com/csmar432/finai-research/actions"><img src="https://img.shields.io/github/actions/workflow/status/csmar432/finai-research/ci.yml?branch=main&label=CI&style=flat-square&logo=githubactions&logoColor=white" alt="CI"></a>
  <a href="https://github.com/csmar432/finai-research/releases"><img src="https://img.shields.io/github/v/release/csmar432/finai-research?style=flat-square&color=2563EB&logo=github" alt="GitHub Release"></a>
  <a href=https://pypi.org/project/finai-research-workflow/ ><img src="https://img.shields.io/pypi/v/finai-research-workflow?style=flat-square&color=0EA5E9&logo=pypi&logoColor=white" alt="PyPI"></a>
  <a href="https://github.com/csmar432/finai-research"><img src="https://img.shields.io/badge/Python-3.10%20%7C%203.11%20%7C%203.12%20%7C%203.13-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10-3.13"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-F59E0B?style=flat-square" alt="License: MIT"></a>
  <br>
  <a href="docs/IDE_HARNESS_SETUP.md"><img src="https://img.shields.io/badge/IDE%20%26%20Harnesses-36%20Supported-7C3AED?style=flat-square&logo=visualstudiocode&logoColor=white" alt="36 IDEs & Harnesses"></a>
  <a href="docs/ARCHITECTURE.md"><img src="https://img.shields.io/badge/Standards-AER%20%26%20%E3%80%8A%E7%BB%8F%E6%B5%8E%E7%A0%94%E7%A9%B6%E3%80%8B-059669?style=flat-square" alt="Standards: AER & 经济研究"></a>
  <a href="https://doi.org/10.5281/zenodo.21262689"><img src="https://zenodo.org/badge/DOI/10.5281/zenodo.21262689.svg" alt="DOI"></a>
  <a href="https://codecov.io/gh/csmar432/finai-research"><img src="https://codecov.io/gh/csmar432/finai-research/branch/main/graph/badge.svg" alt="Codecov"></a>
  <a href="https://codespaces.new/csmar432/finai-research"><img src="https://img.shields.io/badge/Codespaces-Open-526ADF?style=flat-square&logo=github" alt="Open in Codespaces"></a>
</p>

</div>

---

> **Academic Integrity & Fail-Closed Contract**: AI-generated causal identification strategies, statistical outputs, and citations **must** be independently verified by the researcher before submission. FinAI enforces **fail-closed data routing** by default — mock/synthetic data is strictly disabled unless explicitly opted in via `--allow-demo` or `allow_synthetic=True`. Three opt-in legal-risk Chinese literature scrapers (`user-cnki`, `user-wanfang`, `user-chinese-literature`) are disabled by default; see [LEGAL_CONSENT.md](LEGAL_CONSENT.md).

---

<a id="why-finai"></a>

## ✨ Why FinAI?

Generic LLM paper wrappers hallucinate coefficients, hijack DOIs, collapse identification into naive OLS, and offer shallow prose-only feedback. FinAI is engineered from the ground up for **AER / JF / JFE / RFS / 《经济研究》** empirical standards:

| Dimension | Generic LLM Paper Wrappers | FinAI Research Workflow (Trustworthy Empirical OS) |
|---|---|---|
| **Numeric Ledger** | Hand-copied or hallucinated coefficients, *t*-stats, and sample sizes | **`\empval{}` Zero-Drift Numeric Ledger**: every manuscript number binds directly to verified `empirical_package.json` outputs |
| **Citation Integrity** | Fabricated titles, mismatched years, and hijacked DOIs | **3-Layer Anti-DOI-Hijacking Auditor**: cross-verifies every reference against OpenAlex, CrossRef, and Semantic Scholar metadata |
| **Causal Identification** | Generic prose or naive two-way fixed effects OLS | **6-Method Causal Router + d-separation DAG**: routes staggered DID, IV/2SLS, RDD, Synthetic Control/SDID, Event Study & Panel GMM with backdoor/collider checks |
| **Adversarial Review** | Superficial text critique with zero empirical falsification | **Executable Adversarial Referee #2**: runs live placebo tests, HonestDiD sensitivity, wild cluster bootstrap, and alternative specs to stress-test claims |
| **AI Variable Debiasing** | Plugging raw LLM text scores into regressions causes measurement bias | **DSL / PPI++ Statistical Debiasing**: built-in Design-based Supervised Learning & Prediction-Powered Inference for unbiased AI-coded variables |
| **Interactive Workbench** | Scattered one-off scripts and non-publication plots | **Offline Empirical Lab Studio v2.5**: Light/Dark interactive workbench for gold tables, event-study plots, robustness matrices & AEA replication export |

---

<a id="architecture"></a>

## 🏗️ End-to-End Dual-Track Empirical Loop

FinAI decouples the **Empirical Track** from the **Writing Track** via a machine-auditable contract (`empirical_package.json`) and human-in-the-loop (HITL) checkpoints so every causal claim traces back to governed data and executable code:

<p align="center">
  <img src=".github/demo/architecture-v06-en.svg" alt="FinAI Dual-Track 8-Stage Trustworthy Empirical Architecture" width="920">
</p>

| Stage | Core Governance & Engines | CLI Entrypoint / AI Skills |
|---|---|---|
| **Stage 0 · Health Check** | API keys, Python dependencies, MCP health & local data root verification | `finai doctor` · `scripts/health_check.py` |
| **Stage 1 · Idea Discovery** | 5-round Socratic clarification + early local/public data feasibility check | `fin-idea-discovery` · `fin-generate-idea` |
| **Stage 2 · Literature Review** | Multi-source synthesis & citation graph across OpenAlex, ArXiv & Semantic Scholar | `fin-lit-review` · `fin-ref-paper` |
| **Stage 3 · Novelty Check** | Structured 5-Tuple `(T, Y, I, S, K)` novelty matrix & marginal contribution positioning | `finai novelty` · `fin-novelty-check` |
| **Stage 4 · Causal & DAG** | 6-method causal router, concurrent policy grounding & d-separation DAG audit | `fin-experiment-design` |
| **Stage 5 · Data Acquisition** | Layer-0 local panels first + anti-proxy-laundering auditor + 43 MCP servers | `fin-data-acquisition` |
| **Stage 6 · Empirical Lab** | Gold tables + two-family `T -> M` channels + 19 robustness checks + Studio v2.5 | `finai lab` · `fin-paper-figure` · `fin-viz-launch` |
| **Stage 6.5 · Write-Gate Audit** | Enforces `empirical_package.json` completeness & claim-ceiling guardrails | `finai audit output/empirical_package.json` |
| **Stage 7 · Zero-Drift Draft** | `\empval{}` macro binding + 30 top-journal LaTeX templates + anti-AI-prose gate | `finai draft` · `fin-paper-plan` · `fin-paper-draft` · `fin-paper-writing` |
| **Stage 8 · Red-Team & AEA** | Executable Adversarial Referee #2 + R&R Workbench + AEA replication package | `finai review --adversarial` · `fin-review-loop` · `fin-submit-check` |

> Additional 5-way synced skills: `fin-full-pipeline` (end-to-end orchestration), `fin-brief-generator` (`FIN_BRIEF.md`), `fin-arch-diagram` (publication mechanism diagrams), and `fin-paper-convert` (anonymous / arXiv / Word export).

---

<a id="studio-v25"></a>

## 🔬 Offline Empirical Lab Studio v2.5 & Guided Walkthrough

After running causal estimation and robustness suites, `finai lab` compiles a zero-server offline HTML workbench — **Empirical Lab Studio v2.5** — featuring Light/Dark editorial themes, multi-estimator event-study overlays (Callaway-Sant'Anna, Sun-Abraham, Borusyak-Jaravel-Spiess), HonestDiD sensitivity scrubbers, Oster bounds, and interactive DAG inspection:

<p align="center">
  <img src=".github/demo/studio-v25-preview.svg" alt="Empirical Lab Studio v2.5 Interactive Workbench Preview" width="920">
</p>

<p align="center">
  <img src=".github/demo/demo.gif" alt="FinAI guided workflow preview" width="920">
</p>

> This guided interface walkthrough steps through `finai setup-ide --detect` (36 IDEs & harnesses), `finai lab` (6-method causal router + modern DID / HonestDiD / Oster bounds), `finai audit` (write-gate `PASS` + `\empval{}` zero-drift ledger), and **Studio v2.5** Light/Dark theme switching. It is intentionally **not** a live empirical claim and contains zero fabricated coefficients or citations (regenerate deterministically via `python scripts/demo/gen_quick_demo.py`; see [`.github/demo/README.md`](.github/demo/README.md)).

---

<a id="quick-start"></a>

## 🚀 3-Step Quick Start

### Step 1: Install FinAI & Configure an LLM Key

```bash
# Recommended: install from PyPI inside a virtual environment (Python 3.10 - 3.13)
python3 -m venv .venv && source .venv/bin/activate
pip install "finai-research-workflow[extras]"

# Or editable source checkout for contributors & custom econometric scripts:
# git clone https://github.com/csmar432/finai-research.git && cd finai-research && pip install -e ".[extras]"

# Configure at least one LLM provider (DeepSeek / OpenAI / Anthropic)
export DEEPSEEK_API_KEY="sk-xxxx"
```

### Step 2: Connect Your IDE or Agent Harness

```bash
# Auto-detect locally installed IDEs & CLI agents across 36 supported platforms
finai setup-ide --detect

# Non-destructive safe-merge of MCP servers, rules & 18 skills (auto .bak backup, zero hardcoded secrets)
finai setup-ide --target all --profile academic --apply
finai doctor
```

### Step 3: Run Empirical Lab Studio v2.5 & Zero-Drift Drafting

```bash
# A. Empirical Track: run the 6-method causal engine + Offline Studio v2.5 on your panel
finai lab --panel data/firm_panel.csv --topic "Carbon trading and corporate green innovation"

# (Optional) Zero-data smoke run: explicit --allow-demo opt-in inside an isolated directory
finai lab --topic "Carbon trading and corporate green innovation" --allow-demo --output-dir ./output/demo_lab
finai audit ./output/demo_lab/empirical_package.json

# B. Writing & Red-Team Track: HITL-governed LaTeX drafting + executable adversarial review
finai draft --topic "Carbon trading and corporate green innovation" --venue "AER" --use-hitl
finai review --draft output/fin-manuscript/draft_v1/main.tex --venue "AER" --adversarial --panel data/firm_panel.csv
```

---

<a id="ide-ecosystem"></a>

## 🔌 36 IDE & Agent Harness Ecosystem

FinAI integrates out-of-the-box with **36 AI IDEs, VSCode extensions, CLI agents, and desktop MCP hosts** via non-destructive safe-merge (preserving existing MCP servers, zero plaintext secrets, automatic `.bak` snapshots):

| Category | Supported Platforms (36 Total) | Setup Example / Config Surface |
|---|---|---|
| **AI-Native IDEs (12)** | **Cursor** · **Windsurf (`wb`)** · **Antigravity (`agy`)** · **Trae** · **Kiro** · **Qoder** · **Zed** · **JetBrains AI / Junie** · **MarsCode** · **CodeBuddy** · **PearAI** · **Void** | `finai setup-ide --target cursor --apply` |
| **VSCode Extensions (10)** | **GitHub Copilot** · **Cline** · **Roo Code** · **Kilo Code** · **Continue** · **Augment Code** · **Amazon Q Developer** · **Tongyi Lingma** · **Baidu Comate** · **Sourcegraph Cody** | MCP JSON + `.github/copilot-instructions.md` |
| **CLI Agents (10)** | **Claude Code (`cc`)** · **OpenAI Codex (`codex`)** · **Gemini CLI** · **OpenCode** · **Aider** · **Goose** · **Amp** · **Droid** · **OpenHands** · **Sweep / Devin CLI** | `CLAUDE.md` / `AGENTS.md` + `.mcp.json` / `.codex/config.toml` |
| **Desktop MCP Hosts (4)** | **Claude Desktop** · **Cherry Studio** · **LM Studio** · **Jan / ChatWise** | Standard MCP JSON export & safe-merge |

```bash
finai setup-ide --target cc --profile academic --apply           # Claude Code
finai setup-ide --target codex --profile academic --apply        # OpenAI Codex (TOML)
finai setup-ide --target antigravity --profile academic --apply  # Antigravity (AGY)
finai setup-ide --target all --profile academic --guide          # Print copy-paste snippets
```

> Full platform config paths, JSON/TOML snippets, and verification steps are documented in [docs/IDE_HARNESS_SETUP.md](docs/IDE_HARNESS_SETUP.md).

---

<a id="mcp-catalog"></a>

## 🌐 43 MCP Data Servers & Verified SSOT Metrics

### Tiered MCP Profiles

Select a profile tailored to your hardware and data credentials (`python scripts/register_mcp_servers.py --profile academic --prune`):

| Profile | Servers | Startup | Memory | Best For & Core Coverage |
|---|---:|---:|---:|---|
| `minimal` | 5 | ~1s | ~30 MB | Classroom demos & lightweight laptops |
| `academic` (default) | 15 | ~4s | ~100 MB | PhD students & faculty (100% free no-key sources: OpenAlex, FRED, World Bank, SEC EDGAR, ArXiv) |
| `quant` | 29 | ~8s | ~180 MB | Quantitative & institutional desks (`user-tushare`, CSMAR/Wind local bridges, EODHD) |
| `full` | 40 (of 43) | ~12s | ~220 MB | Workstations with >= 16 GB RAM (40 active compliant servers; 3 opt-in legal-risk sources disabled by default) |

See [docs/tutorials/04-mcp-marketplace.md](docs/tutorials/04-mcp-marketplace.md) and [docs/MCP_SERVER_TIERING.md](docs/MCP_SERVER_TIERING.md) for the complete server catalog.

### Verified Engineering Metrics (SSOT)

All repository metrics are deterministically audited from disk by `python scripts/count_assets.py --sync-ssot` into [`scripts/PROJECT_NUMBERS.json`](scripts/PROJECT_NUMBERS.json):

| Metric | Value | Notes |
|---|---:|---|
| MCP data servers | **43** | 28 fully free, 12 API-key, 0 stub, 3 opt-in legal-risk (disabled by default) |
| Econometric method modules | **63** | 61/63 modules unit-tested (96.83%); staggered DID, IV/2SLS, RDD, SDID, GMM, Causal Forest, DSL/PPI++ |
| Journal templates | **30** | *AER*, *JF*, *JFE*, *RFS*, *JAE*, *JFQA*, *JPE*, *Econometrica*, 经济研究, 金融研究, 管理世界, 中国工业经济 |
| 18 AI Skills (multi-IDE) | **18** | 5-way zero-drift sync across `knowledge/skills/`, `.cursor/skills/`, `.claude/skills/`, `.github/skills/`, `.agents/skills/` |
| Automated test suite | **704 test files** | 13,097 test functions · 7 CI jobs · Ubuntu + macOS + Windows matrix + DGP numerical correctness tests |
| Coverage | **60%** | Aggregate CI gate (`fail-under=60`); critical governance paths >80% |
| Deterministic audit guard | **26 checks** | `python scripts/audit_guard.py --offline` blocks stale metrics, broken badges & version drift |

---

<a id="docs"></a>

## 📖 Documentation, Cross-Platform Support & Ecosystem

| Resource | Description |
|---|---|
| [使用指南.md](使用指南.md) | Complete 13-chapter Chinese manual (setup, dual-track workflow, data governance, econometrics, LaTeX) |
| [docs/IDE_HARNESS_SETUP.md](docs/IDE_HARNESS_SETUP.md) | Setup & verification matrix for all 36 supported IDEs and CLI agent harnesses |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Dual-track architecture, `empirical_package.json` write-gate contract & fail-closed data routing |
| [docs/tutorials/](docs/tutorials/) | 5 hands-on tutorials (Quickstart, Equity Research Report, Research Directions, MCP Marketplace, Event-Driven) |
| [docs/MOCK_DATA_POLICY.md](docs/MOCK_DATA_POLICY.md) | Zero-silent-mock policy & cryptographic data provenance standards |
| [docs/DOCKER_INSTALL.md](docs/DOCKER_INSTALL.md) · [docs/api_reference.md](docs/api_reference.md) | Reproducible Docker deployment & Python API reference |
| [docs/USAGE_GUIDE.md](docs/USAGE_GUIDE.md) · [docs/FAQ.md](docs/FAQ.md) · [docs/ROADMAP.md](docs/ROADMAP.md) | English usage guide, troubleshooting FAQ & project roadmap |

- **Cross-Platform Support**: Runs natively on **macOS**, **Linux** (`./scripts/run.sh`; install `fonts-noto-cjk` for CJK plots), and **Windows 10/11** (`scripts\run.bat`; automatic polling fallback in `event_monitor.py` and cross-platform secret storage via `scripts/keychain_manager.py`).
- **Complementary Ecosystem**: Libraries such as [`dowhy`](https://github.com/py-why/dowhy), [`StatsPAI`](https://github.com/brycewang-stanford/StatsPAI), and [`diff-diff`](https://github.com/igerber/diff-diff) excel at individual causal estimators; FinAI provides the **full-lifecycle empirical research OS** connecting governed panels, 63 econometric modules, 30 journal templates, `\empval{}` zero-drift drafting, and executable red-team review.

---

## 📝 Citation, Maintainer & Contributing

If FinAI accelerates your empirical research, please star the repository and cite:

```bibtex
@software{finai2026,
  title   = {FinAI Research Workflow: An End-to-End Trustworthy AI Pipeline for Economic and Financial Research},
  author  = {csmar432},
  year    = {2026},
  version = {0.6.4},
  doi     = {10.5281/zenodo.21262689},
  url     = {https://github.com/csmar432/finai-research}
}
```

- **Maintainer & Community**: [@csmar432](https://github.com/csmar432) · [Issues](https://github.com/csmar432/finai-research/issues) · [Discussions](https://github.com/csmar432/finai-research/discussions) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md)
- **Sponsor**: [GitHub Sponsors](https://github.com/sponsors/csmar432) · [Afdian (爱发电)](https://afdian.net/a/finresearch)
- **Acknowledgments**: 5-round Socratic topic clarification is inspired by [Night Owl Research Agent](https://github.com/GRIND-Lab-Core/night_owl_research_agent); multi-agent manuscript orchestration draws inspiration from [PaperOrchestra](https://github.com/google-research/paper-orchestra).

<details>
<summary><strong>📈 Star History</strong></summary>

<p align="center">
  <a href="https://star-history.com/#csmar432/finai-research&Timeline"><img src="https://api.star-history.com/svg?repos=csmar432/finai-research&type=Timeline" alt="Star History Chart" width="760"></a>
</p>
</details>

---

<p align="center">
  <sub>MIT License · Built for rigorous empirical economists &amp; financial researchers · 2026</sub>
</p>
