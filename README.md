<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/hero-light.svg">
  <img alt="FinAI Research Workflow — 可核验的经济金融实证研究工作流" src="docs/assets/hero-light.svg" width="860">
</picture>

# FinAI Research Workflow · 论文-研报工作流

**面向经济与金融实证研究的下一代可信 AI 研究操作系统**
*从数据治理、6 类因果识别引擎与离线实证实验室，到 `\empval{}` 零幻觉写作、可执行红队审稿与 AEA 复现包*

**简体中文** | [English](README_EN.md)

[快速开始](#-3-步快速上手) · [核心优势](#-为什么选择-finai) · [架构总览](#-端到端可信实证研究闭环) · [36 款 IDE 生态](#-36-款-ide--agent-harness-一键接入) · [实证实验室](#-快速演示) · [完整文档](使用指南.md)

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
> **学术诚信与零幻觉契约**：AI 生成的因果识别策略、统计结果与参考文献**必须**由研究者独立核验后方可投稿。FinAI 默认采用 **Fail-Closed 数据路由**（禁用 Mock/合成数据，仅在用户显式授权 `--allow-demo` / `allow_synthetic=True` 时启用并强制打标）。3 个涉及合规风险的中文文献抓取 MCP（`user-cnki` / `user-wanfang` / `user-chinese-literature`）默认禁用，详见 [LEGAL_CONSENT.md](LEGAL_CONSENT.md)。

---

## ✨ 为什么选择 FinAI？

通用大模型写论文常面临**“编造系数、伪造 DOI、计量方法退化为简单 OLS、审稿意见流于表面”**四大痛点。FinAI 专为《经济研究》/ AER / JF / JFE 顶刊实证标准打造：

| 核心维度 | 通用 LLM / 套壳写作工具 | FinAI Research Workflow（可信实证 OS） |
|---|---|---|
| **数值防幻觉账本** | 文本中手抄或臆造系数、$t$ 值与样本量 | ✅ **`\empval{}` 零漂移数值账本**：正文所有数字绑定已验证的 `empirical_package.json`，杜绝文本与回归表不一致 |
| **参考文献反劫持审计** | 频繁幻觉论文标题、年份与伪造 DOI | ✅ **3 层反 DOI 劫持审计器**：OpenAlex + CrossRef + Semantic Scholar 交叉核验元数据，拦截伪造/错配引用 |
| **因果识别与计量引擎** | 退化为通用描述或单一 TWFE OLS | ✅ **6 类因果路由 + d-separation DAG**：自动判定并执行现代交错 DID / IV-2SLS / RDD / 合成控制 SDID / 事件研究 / 面板 GMM，含后门/对撞路径检验 |
| **审稿与稳健性验证** | 仅输出空泛文字建议，无法跑数证伪 | ✅ **可执行对抗性审稿人 #2**：直接运行安慰剂检验、HonestDiD 敏感性、Wild Bootstrap 与替代设定，用代码证伪薄弱结论 |
| **LLM 标注变量去偏** | 直接将 LLM 打分塞入回归导致测量误差偏误 | ✅ **DSL / PPI++ 统计学去偏**：集成 Design-based Supervised Learning 与 Prediction-Powered Inference，消除 AI 变量估计偏误 |
| **交互式实证探索** | 静态脚本堆砌、图表粗糙难以复用 | ✅ **离线 Empirical Lab Studio v2.5**：本地 Light/Dark 双主题交互看板一键浏览回归表、平行趋势图、稳健性矩阵与 AEA 复现包 |

---

## 🏗️ 端到端可信实证研究闭环

FinAI 将「实证轨」与「写作轨」解耦并通过**结构化实证契约 + 人工门控（HITL）**串联，确保每一行结论都可追溯至真实数据与可执行代码：

```mermaid
flowchart LR
    A["1. Data Catalog & Policy Grounder\n本地面板优先 · 43 MCP · Fail-Closed 路由"] --> B["2. finai lab 6-Method Causal Engine\nDID · IV · RDD · SDID · Event Study · GMM\n+ d-separation DAG & DSL/PPI++ 去偏"]
    B --> C["3. Publication Viz & Studio v2.5\n离线实证实验室 · 300+ DPI 顶刊图表\nGOLD_TABLES.md + empirical_package.json"]
    C --> D["4. \empval{} Zero-Drift Drafting\n30 种中英日德顶刊 LaTeX 模板\n3 层反 DOI 劫持引用审计"]
    D --> E["5. Executable Red-Team Referee\n可执行对抗性审稿 #2\n安慰剂 · HonestDiD · 稳健性压测"]
    E -- "发现识别漏洞 / 稳健性不足" --> B
    E -- "审计与人工门控通过" --> F["6. AEA Replication Package\n可复现脚本 · 数据溯源清单 · 投稿级 PDF"]
```

---

## 🚀 3 步快速上手

### 第 1 步：安装 FinAI

```bash
# 推荐：PyPI 一键安装（建议在虚拟环境中执行）
python3 -m venv .venv && source .venv/bin/activate
pip install "finai-research-workflow[extras]"

# 配置至少一个 LLM API Key（DeepSeek / OpenAI / Anthropic 均可）
export DEEPSEEK_API_KEY="sk-xxxx"
```

<details>
<summary>源码安装 / Debian·Ubuntu PEP 668 / 可选计量与 Web 扩展</summary>

```bash
# 源码安装（推荐贡献者或需要自定义脚本的研究者）
git clone https://github.com/csmar432/finai-research.git && cd finai-research
pip install -e ".[extras]"
cp .env.example .env.local   # 在 .env.local 中填写 DEEPSEEK_API_KEY=sk-...

# 可选：现代计量扩展（linearmodels / honestdid）与本地 Web 套件（FastAPI / Streamlit）
pip install "finai-research-workflow[econometrics]"
pip install "finai-research-workflow[web]"

# Debian/Ubuntu 系统 Python 若遇 PEP 668 提示，请使用上方 venv 或追加 --break-system-packages
```

</details>

### 第 2 步：一键接入你的 AI IDE / Agent Harness

```bash
# 自动检测本机已安装的 IDE / CLI Agent（支持 36 款平台）
finai setup-ide --detect

# 一键安全导入 MCP 数据源 + 学术规范 + Skills（默认 --dry-run 预览，加 --apply 写入并自动生成 .bak 备份）
finai setup-ide --target all --profile academic --apply
finai doctor   # 诊断环境变量、密钥与本地数据根目录
```

### 第 3 步：启动实证实验室或论文流水线

```bash
# 实证轨：用自己的面板数据启动 6 类因果引擎 + 离线 Empirical Lab Studio v2.5
finai lab --panel data/firm_panel.csv --topic "碳排放权交易与企业绿色创新"

# 零数据快速体验（显式授权 --allow-demo 演示数据，绝不污染真实项目）
finai lab --topic "碳排放权交易与企业绿色创新" --allow-demo --output-dir ./output/demo_lab
finai audit ./output/demo_lab/empirical_package.json

# 写作轨：8 阶段带人工门控（HITL）的论文草稿流水线
finai-pipeline --topic "碳排放权交易与企业绿色创新" --use-hitl
```

---

## 🔌 36 款 IDE & Agent Harness 一键接入

FinAI 原生适配 **36 款主流 AI IDE、VSCode 扩展、CLI Agent 与桌面 MCP 宿主**。所有配置采用**非破坏式安全合并**（保留原有 MCP、零明文密钥硬编码、自动 `.bak` 备份）：

| 生态类别 | 已支持平台（36 款） | 接入方式 / 命令别名 |
|---|---|---|
| **AI 原生 IDE（12）** | **Cursor** · **Windsurf / Workbench (`wb`)** · **Antigravity / 反重力 (`agy`)** · **Trae** · **Kiro** · **Qoder** · **Zed** · **JetBrains AI / Junie** · **MarsCode** · **CodeBuddy** · **PearAI** · **Void** | `finai setup-ide --target cursor\|wb\|反重力\|... --apply` |
| **VSCode 扩展（10）** | **GitHub Copilot** · **Cline** · **Roo Code** · **Kilo Code** · **Continue** · **Augment Code** · **Amazon Q Developer** · **通义灵码 (Lingma)** · **文心快码 (Comate)** · **Sourcegraph Cody** | MCP JSON + `.github/copilot-instructions.md` / 项目规则 |
| **CLI Agent（10）** | **Claude Code (`cc`)** · **OpenAI Codex (`codex`)** · **Gemini CLI** · **OpenCode** · **Aider** · **Goose** · **Amp** · **Droid** · **OpenHands** · **Sweep / Devin CLI** | `CLAUDE.md` / `AGENTS.md` + `.mcp.json` / `.codex/config.toml` |
| **桌面 MCP 宿主（4）** | **Claude Desktop** · **Cherry Studio** · **LM Studio** · **Jan / ChatWise** | 标准 MCP JSON 一键导出与合并 |

```bash
finai setup-ide --target cc --profile academic --apply      # Claude Code
finai setup-ide --target codex --profile academic --apply   # OpenAI Codex (TOML)
finai setup-ide --target 反重力 --profile academic --apply  # Antigravity / 反重力
finai setup-ide --target all --profile academic --guide     # 输出各平台配置片段
```

> 📖 完整配置文件路径、JSON/TOML 片段与分平台验证步骤见 **[docs/IDE_HARNESS_SETUP.md](docs/IDE_HARNESS_SETUP.md)**。

---

## 🎬 快速演示

<div align="center">

![FinAI guided workflow preview](.github/demo/demo.gif)

</div>

> 上述引导预览展示了受支持的 Agent 宿主、研究简报门控、双轨解耦架构、Fail-Closed 数据路由与可核验交付包（非真实实证跑数，不含任何虚构系数或引用）。可通过 `python scripts/demo/gen_quick_demo.py` 确定性重新生成，视觉契约见 [`.github/demo/README.md`](.github/demo/README.md)。

---

## 📚 深度参考（按需展开）

<details>
<summary><strong>📊 项目资产与工程质量快照（SSOT 自动核验）</strong></summary>

所有数字由 `scripts/count_assets.py --sync-ssot` 从磁盘实时核验并写入 [`scripts/PROJECT_NUMBERS.json`](scripts/PROJECT_NUMBERS.json)：

| 维度 | 实测数量 | 说明 |
|---|---:|---|
| **MCP 数据源目录** | **43** | 28 个免 Key 免费开箱即用 · 12 个需 API Key · 0 Stub · 3 个 opt-in 风险源默认禁用 |
| **计量方法模块** | **63** | 61/63 模块具备单元测试（96.83%）；覆盖现代交错 DID、IV/2SLS、RDD、SDID、GMM、空间计量、因果森林、DSL/PPI++ 等 |
| **中英日德期刊模板** | **30** | JF / JFE / RFS / JAE / JFQA / JPE / Econometrica / 经济研究 / 金融研究 / 管理世界 / 会计研究 / 中国工业经济等 |
| **AI 研究技能 (Skills)** | **18** | 同步覆盖 `.claude/skills/`、`.cursor/skills/`、`.github/skills/`、`.agents/skills/` |
| **自动化测试套件** | **698 个测试文件 / 13,054 个测试函数** | 7 组 CI Job · Ubuntu + macOS + Windows 三平台矩阵 · 覆盖率门槛 **60%**（核心路径 >80%） |
| **审计防幻觉守卫** | **26 项确定性检查** | `python scripts/audit_guard.py` 自动拦截虚假徽章、版本号漂移与过期数据 |

</details>

<details>
<summary><strong>🌐 43 个 MCP 数据源与 4 档 Profile 配置</strong></summary>

支持按硬件与账号权限选择 Profile（`python scripts/register_mcp_servers.py --profile academic --prune`）：

| Profile | 数量 | 启动耗时 | 内存占用 | 适用人群 |
|---|---:|---:|---:|---|
| `minimal` | 5 | ~1s | ~30 MB | 教学演示 / 轻量笔记本 |
| `academic`（默认） | 18 | ~4s | ~100 MB | 硕博研究生 / 个人学者（全免费合规数据源） |
| `quant` | 30 | ~8s | ~180 MB | 量化 / 机构研究者（含 Tushare / Wind / CSMAR） |
| `full` | 43 | ~12s | ~220 MB | 重度用户（全量数据源，建议 RAM ≥ 16 GB） |

**核心覆盖**：
- **A 股与研报**：`user-tushare`（需 Token）、`user-financial`（免费）、`user-eastmoney-reports`（免费）
- **美股与 SEC**：`user-yfinance`（免费）、`user-sec-edgar`（10-K/10-Q/8-K 免费）、`user-eodhd`（需 Key）
- **全球宏观**：`user-fed-data`、`user-wb-data`、`user-imf-data`、`user-oecd-data`、`user-province-stats`（均免费）
- **学术文献**：`user-openalex`（4 亿+ 论文与引文图谱）、`user-arxiv`、`user-semantic-scholar`、`user-context7`

完整清单见 [docs/tutorials/04-mcp-marketplace.md](docs/tutorials/04-mcp-marketplace.md) 与 [docs/MCP_SERVER_TIERING.md](docs/MCP_SERVER_TIERING.md)。

</details>

<details>
<summary><strong>🧠 8 阶段研究流水线与 18 个 AI Skills</strong></summary>

```text
Stage 0  Health Check       → finai doctor / scripts/health_check.py
Stage 1  Idea Generation    → fin-idea-discovery · fin-generate-idea（8–12 个可证伪候选选题）
Stage 2  Literature Review  → fin-lit-review（OpenAlex / ArXiv / Semantic Scholar 多源文献综述）
Stage 3  Novelty Check      → fin-novelty-check（5-Tuple 结构化新颖性查重与边际贡献定位）
Stage 4  Empirical Design   → fin-experiment-design（DID/IV/RDD/SDID 识别与 DAG 设定）
Stage 5  Data Acquisition   → fin-data-acquisition（本地面板优先 → 缓存 → 43 MCP，Fail-Closed）
Stage 6  Empirical Lab      → finai lab / enhanced_pipeline（黄金表格 + T→M 机制 + 稳健性）
Stage 6.5 Write-Gate Audit  → finai audit empirical_package.json（实证包契约审计）
Stage 7  Paper Drafting     → fin-paper-plan · fin-paper-draft · fin-paper-figure · fin-paper-convert
Stage 8  Red-Team Review    → fin-review-loop · fin-submit-check（可执行对抗性审稿 + 投稿核验）
```

其他辅助技能：`fin-full-pipeline` · `fin-paper-writing` · `fin-brief-generator` · `fin-ref-paper` · `fin-viz-launch` · `fin-arch-diagram`。

</details>

<details>
<summary><strong>🗺️ 详细架构图（写作轨 / 数据路由 / 现代 DID 选择）</strong></summary>

- **双轨治理架构**：![Architecture Diagram](.github/demo/architecture-diagram.svg)
- **写作轨与人工门控**：![Writing Track](.github/demo/06-writing-track.svg)
- **Fail-Closed 数据路由**：![Data Routing](.github/demo/07-data-routing.svg)
- **现代交错 DID 估计量选择**：![Modern DID Selection](.github/demo/08-did-selection.svg)

详见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

</details>

<details>
<summary><strong>💻 跨平台支持（macOS / Linux / Windows）与常用命令</strong></summary>

- **macOS / Linux**：原生支持（`./run.sh`），Linux 中文绘图建议安装 `fonts-noto-cjk`。
- **Windows 10/11**：支持全部核心脚本、43 个 MCP 与 pytest 套件（`run.bat`）；`event_monitor.py` 自动降级为 `--interval 300` 轮询模式，密钥管理使用跨平台 `scripts/keychain_manager.py`。
- **常用命令**：
  ```bash
  python scripts/start_research.py --topic "碳排放权交易与企业绿色创新"      # 5 轮交互式选题澄清
  python scripts/journal_template.py --generate JFE output/paper.tex         # 生成期刊 LaTeX 模板
  python scripts/demo_research_report.py --stock 000001.SZ                   # 机构级金融研报演示
  python scripts/audit_guard.py --offline                                    # 离线项目完整性审计
  ```

</details>

<details>
<summary><strong>📖 文档索引、教程与生态定位</strong></summary>

| 文档 | 内容 |
|---|---|
| [使用指南.md](使用指南.md) | 13 章完整中文手册（安装、工作流、数据源、计量方法、论文写作、FAQ） |
| [docs/IDE_HARNESS_SETUP.md](docs/IDE_HARNESS_SETUP.md) | 36 款 IDE / Agent Harness 一键导入与验证指南 |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 双轨架构、实证契约与数据路由设计 |
| [docs/tutorials/](docs/tutorials/) | 5 篇分步实战教程（快速入门 / 金融研报 / 研究方向 / MCP 市场 / 事件驱动） |
| [docs/MOCK_DATA_POLICY.md](docs/MOCK_DATA_POLICY.md) | 零静默 Mock 政策与数据溯源规范 |
| [docs/DOCKER_INSTALL.md](docs/DOCKER_INSTALL.md) · [docs/api_reference.md](docs/api_reference.md) | Docker 部署与 Python API 参考 |

**生态互补**：[`dowhy`](https://github.com/py-why/dowhy)、[`StatsPAI`](https://github.com/brycewang-stanford/StatsPAI)、[`diff-diff`](https://github.com/igerber/diff-diff) 等工具聚焦算法层；FinAI 聚焦**经济金融实证研究全流程操作系统层**，将本地面板/MCP 数据治理、63 个计量模块、30 种期刊模板、`\empval{}` 零漂移写作与可执行审稿整合为单一可审计闭环。

</details>

---

## 📝 引用、维护与致谢

如果 FinAI 帮助了你的研究，欢迎点亮 ⭐ Star！在学术论文中引用本项目：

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

- **维护者**：[@csmar432](https://github.com/csmar432) · [Issues](https://github.com/csmar432/finai-research/issues) · [Discussions](https://github.com/csmar432/finai-research/discussions) · [安全披露](SECURITY.md) · [贡献指南](CONTRIBUTING.md)
- **赞助支持**：[GitHub Sponsors](https://github.com/sponsors/csmar432) · [爱发电](https://afdian.net/a/finresearch)
- **致谢**：5 轮交互式澄清设计参考 [Night Owl Research Agent](https://github.com/GRIND-Lab-Core/night_owl_research_agent)，多智能体架构受 [PaperOrchestra](https://github.com/google-research/paper-orchestra) 启发。

<details>
<summary>📈 Star History</summary>

[![Star History Chart](https://api.star-history.com/svg?repos=csmar432/finai-research&type=Timeline)](https://star-history.com/#csmar432/finai-research&Timeline)

</details>

---

<p align="center">
  <sub>MIT License · Built for rigorous empirical economists & financial researchers · 2026</sub>
</p>
