<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/hero-light.svg">
  <img alt="FinAI Research Workflow — 可核验的经济金融实证研究工作流" src="docs/assets/hero-light.svg" width="880">
</picture>

<h1>FinAI Research Workflow · 论文-研报工作流</h1>

<p>
  <strong>面向经济与金融实证研究的下一代可信 AI 研究操作系统</strong><br>
  <em>从本地面板治理、6 类因果识别引擎与离线实证实验室，到 <code>\empval{}</code> 零漂移写作、可执行红队审稿与 AEA 复现包</em>
</p>

<p>
  <strong>简体中文</strong> &nbsp;|&nbsp; <a href="README_EN.md">English</a>
</p>

<p>
  <a href="#quick-start">快速开始</a> ·
  <a href="#why-finai">核心优势</a> ·
  <a href="#architecture">双轨闭环架构</a> ·
  <a href="#studio-v25">实证实验室 Studio v2.5</a> ·
  <a href="#ide-ecosystem">36 款 IDE 生态</a> ·
  <a href="#mcp-catalog">43 个数据源与指标</a> ·
  <a href="使用指南.md">完整手册</a>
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
  <a href="https://codecov.io/gh/csmar432/finai-research"><img src="https://codecov.io/gh/csmar432/finai-research/branch/main/graph/badge.svg" alt="Coverage"></a>
  <a href="https://codespaces.new/csmar432/finai-research"><img src="https://img.shields.io/badge/Codespaces-Open-526ADF?style=flat-square&logo=github" alt="Open in Codespaces"></a>
</p>

</div>

---

> **学术诚信与零幻觉契约**：AI 生成的因果识别策略、统计结果与参考文献 **必须** 由研究者独立核验后方可投稿。FinAI 默认采用 **Fail-Closed 数据路由**（禁用静默 Mock/合成数据，仅在用户显式传入 `--allow-demo` 或 `allow_synthetic=True` 时启用并强制打标）。3 个涉及合规风险的中文文献抓取源（`user-cnki`、`user-wanfang`、`user-chinese-literature`）默认禁用，启用前请阅读 [LEGAL_CONSENT.md](LEGAL_CONSENT.md)。

---

<a id="why-finai"></a>

## ✨ 为什么选择 FinAI？

通用大模型直接写论文常面临 **「编造回归系数、伪造或劫持 DOI、计量设定退化为简单 OLS、审稿意见无法跑数证伪」** 四大痛点。FinAI 专为《经济研究》、*AER*、*JF*、*JFE*、*RFS* 等中英文顶刊实证规范打造：

| 核心维度 | 通用 LLM / 套壳写作工具 | FinAI Research Workflow（可信实证研究 OS） |
|---|---|---|
| **数值防幻觉账本** | 手抄或臆造系数、*t* 值与样本量，正文与表格脱节 | **`\empval{}` 零漂移数值账本**：正文全部统计量直接绑定经审计的 `empirical_package.json`，杜绝表文不一致 |
| **引用反劫持审计** | 频繁虚构论文标题、错配年份与伪造 DOI | **3 层反 DOI 劫持审计器**：跨 OpenAlex、CrossRef 与 Semantic Scholar 交叉核验元数据与引文立场 |
| **因果识别与计量** | 退化为描述性文字或朴素双向固定效应 OLS | **6 类因果路由 + d-separation DAG**：覆盖交错 DID、IV/2SLS、RDD、SDID、事件研究与面板 GMM，自动检验坏控制与对撞路径 |
| **对抗性红队审稿** | 仅输出空泛文字建议，无法验证稳健性 | **可执行对抗性审稿人 #2**：自动运行安慰剂检验、HonestDiD 敏感性、Wild Cluster Bootstrap 与替代设定压测 |
| **AI 文本变量去偏** | 直接将 LLM 文本打分放入回归引发测量偏误 | **DSL / PPI++ 统计去偏**：内置 Design-based Supervised Learning 与 Prediction-Powered Inference 修正估计偏误 |
| **离线交互实证台** | 散乱一次性脚本，图表缺少顶刊版式与复现清单 | **Empirical Lab Studio v2.5**：离线双主题工作台一站式浏览黄金回归表、平行趋势图、稳健性矩阵与 AEA 复现包 |

---

<a id="architecture"></a>

## 🏗️ 端到端双轨实证研究闭环

FinAI 将 **实证轨（Empirical Track）** 与 **写作轨（Writing Track）** 解耦，并通过 **结构化实证契约（`empirical_package.json`）与人工门控（HITL）** 串联，确保每一处因果论断均可追溯至真实面板与可复现代码：

<p align="center">
  <img src=".github/demo/architecture-v06-zh.svg" alt="FinAI 双轨 8 阶段可信实证研究架构图" width="920">
</p>

| 阶段 | 核心模块与门控机制 | CLI 入口 / 对应 AI Skill |
|---|---|---|
| **Stage 0 · 环境诊断** | API 密钥、Python 依赖、MCP 连通性与本地数据根目录自检 | `finai doctor` · `scripts/health_check.py` |
| **Stage 1 · 选题澄清** | 5 轮交互式苏格拉底追问 + 早期本地/公开数据可得性核查 | `fin-idea-discovery` · `fin-generate-idea` |
| **Stage 2 · 文献综述** | OpenAlex / Semantic Scholar / ArXiv 多源检索与引文网络构建 | `fin-lit-review` · `fin-ref-paper` |
| **Stage 3 · 新颖性定位** | 5 元组 `(T, Y, I, S, K)` 结构化查重矩阵与边际贡献界定 | `finai novelty` · `fin-novelty-check` |
| **Stage 4 · 因果与 DAG** | 6 类识别方法路由、同期政策干扰排查与 d-separation 图审计 | `fin-experiment-design` |
| **Stage 5 · 数据获取** | Layer-0 本地面板优先 + 反代理变量洗白审计 + 43 个 MCP | `fin-data-acquisition` |
| **Stage 6 · 实证实验室** | 黄金回归表 + 双族系 `T -> M` 渠道检验 + 19 项稳健性 + Studio v2.5 | `finai lab` · `fin-paper-figure` · `fin-viz-launch` |
| **Stage 6.5 · 写前门控** | 检验 `empirical_package.json` 完整性与主效应显著性声明上限 | `finai audit output/empirical_package.json` |
| **Stage 7 · 零漂移成稿** | `\empval{}` 宏绑定 + 30 种顶刊 LaTeX 模板 + 去 AI 腔质量门控 | `finai draft` · `fin-paper-plan` · `fin-paper-draft` · `fin-paper-writing` |
| **Stage 8 · 红队审稿与复现** | 可执行审稿人 #2 八维证伪压测 + R&R 工作台 + AEA 复现包导出 | `finai review --adversarial` · `fin-review-loop` · `fin-submit-check` |

> 完整 18 个跨平台同步技能还包括：`fin-full-pipeline`（全流程编排）、`fin-brief-generator`（研究简报生成）、`fin-arch-diagram`（学术机制图绘制）与 `fin-paper-convert`（匿名审稿 / arXiv / Word 导出）。

---

<a id="studio-v25"></a>

## 🔬 离线实证实验室（Studio v2.5）与引导演示

`finai lab` 在完成因果估计与稳健性压测后，自动生成单文件离线交互工作台 **Empirical Lab Studio v2.5**（支持 Light / Dark 学术主题切换、多估计量平行趋势对比、HonestDiD 敏感性滑块、Oster 边界与因果 DAG 检查器）：

<p align="center">
  <img src=".github/demo/studio-v25-preview.svg" alt="Empirical Lab Studio v2.5 交互式实证工作台预览" width="920">
</p>

<p align="center">
  <img src=".github/demo/demo.gif" alt="FinAI guided workflow preview" width="920">
</p>

> 上述引导演示依次展示 `finai setup-ide --detect`（36 款 IDE/Harness 扫描）、`finai lab`（6 类因果路由 + 现代 DID / HonestDiD / Oster 边界）、`finai audit`（写前门控 `PASS` 与 `\empval{}` 零漂移账本）以及 **Studio v2.5** 明暗双主题切换（界面导览示意，不含任何真实回归结论或虚构引用；可通过 `python scripts/demo/gen_quick_demo.py` 确定性重生成，详见 [`.github/demo/README.md`](.github/demo/README.md)）。

---

<a id="quick-start"></a>

## 🚀 3 步快速上手

### 第 1 步：安装环境与配置密钥

```bash
# 推荐：在虚拟环境中从 PyPI 安装（支持 Python 3.10 - 3.13）
python3 -m venv .venv && source .venv/bin/activate
pip install "finai-research-workflow[extras]"

# 或从源码安装（适合二次开发与自定义计量脚本）
# git clone https://github.com/csmar432/finai-research.git && cd finai-research && pip install -e ".[extras]"

# 配置至少一个大模型 API Key（支持 DeepSeek / OpenAI / Anthropic 等）
export DEEPSEEK_API_KEY="sk-xxxx"
```

### 第 2 步：一键接入你的 AI IDE 或 Agent Harness

```bash
# 自动扫描本机已安装的 IDE 与 CLI Agent（支持 36 款平台）
finai setup-ide --detect

# 非破坏式安全合并 MCP 数据源、学术规则与 18 个 Skills（自动创建 .bak 备份）
finai setup-ide --target all --profile academic --apply
finai doctor
```

### 第 3 步：运行实证实验室与零漂移写作轨

```bash
# A. 实证轨：用本地真实面板启动 6 类因果引擎 + 离线 Studio v2.5
finai lab --panel data/firm_panel.csv --topic "碳排放权交易与企业绿色创新"

# （可选）零数据快速冒烟体验：显式声明 --allow-demo 隔离输出，绝不污染正式目录
finai lab --topic "碳排放权交易与企业绿色创新" --allow-demo --output-dir ./output/demo_lab
finai audit ./output/demo_lab/empirical_package.json

# B. 写作与审稿轨：带人工门控（HITL）起草论文并执行对抗性审稿压测
finai draft --topic "碳排放权交易与企业绿色创新" --venue "经济研究" --use-hitl
finai review --draft output/fin-manuscript/draft_v1/main.tex --venue "经济研究" --adversarial --panel data/firm_panel.csv
```

---

<a id="ide-ecosystem"></a>

## 🔌 36 款 IDE & Agent Harness 一键接入

FinAI 原生适配 **36 款主流 AI IDE、VSCode 扩展、CLI Agent 与桌面 MCP 宿主**。所有配置写入均采用 **非破坏式安全合并**（保留用户既有 MCP 配置、零明文密钥硬编码、自动生成 `.bak` 快照）：

| 生态类别 | 已支持平台（共 36 款） | 一键接入示例 / 配置载体 |
|---|---|---|
| **AI 原生 IDE（12）** | **Cursor** · **Windsurf (`wb`)** · **Antigravity / 反重力 (`agy`)** · **Trae** · **Kiro** · **Qoder** · **Zed** · **JetBrains AI / Junie** · **MarsCode** · **CodeBuddy** · **PearAI** · **Void** | `finai setup-ide --target cursor --apply` |
| **VSCode 扩展（10）** | **GitHub Copilot** · **Cline** · **Roo Code** · **Kilo Code** · **Continue** · **Augment Code** · **Amazon Q Developer** · **通义灵码** · **文心快码** · **Sourcegraph Cody** | MCP JSON + `.github/copilot-instructions.md` |
| **CLI Agent（10）** | **Claude Code (`cc`)** · **OpenAI Codex (`codex`)** · **Gemini CLI** · **OpenCode** · **Aider** · **Goose** · **Amp** · **Droid** · **OpenHands** · **Sweep / Devin CLI** | `CLAUDE.md` / `AGENTS.md` + `.mcp.json` / `.codex/config.toml` |
| **桌面 MCP 宿主（4）** | **Claude Desktop** · **Cherry Studio** · **LM Studio** · **Jan / ChatWise** | 标准 MCP JSON 安全导出与合并 |

```bash
finai setup-ide --target cc --profile academic --apply      # Claude Code
finai setup-ide --target codex --profile academic --apply   # OpenAI Codex (TOML)
finai setup-ide --target 反重力 --profile academic --apply  # Antigravity / 反重力
finai setup-ide --target all --profile academic --guide     # 打印各平台配置片段
```

> 分平台配置文件路径、JSON/TOML 片段与排障指南详见 [docs/IDE_HARNESS_SETUP.md](docs/IDE_HARNESS_SETUP.md)。

---

<a id="mcp-catalog"></a>

## 🌐 43 个 MCP 数据源与 SSOT 工程指标

### 按需分档的 4 类 MCP Profile

通过 `python scripts/register_mcp_servers.py --profile academic --prune` 按机器内存与数据权限灵活切换：

| Profile | 启用数量 | 启动耗时 | 内存占用 | 适用场景与核心数据源 |
|---|---:|---:|---:|---|
| `minimal` | 5 | ~1s | ~30 MB | 课堂教学演示与轻量笔记本环境 |
| `academic`（默认） | 15 | ~4s | ~100 MB | 高校师生与个人学者（100% 免 Key 合规公开源：OpenAlex / FRED / 世行 / SEC / 东财研报等） |
| `quant` | 29 | ~8s | ~180 MB | 机构与量化团队（含 `user-tushare`、CSMAR/Wind 本地桥接、EODHD 等） |
| `full` | 40（共 43 目录） | ~12s | ~220 MB | 工作站全量合规源开启（建议内存 >= 16 GB；3 个风险源默认禁用，需显式 opt-in） |

完整目录与免 Key 明细见 [docs/tutorials/04-mcp-marketplace.md](docs/tutorials/04-mcp-marketplace.md) 与 [docs/MCP_SERVER_TIERING.md](docs/MCP_SERVER_TIERING.md)。

### 实时核验的项目工程指标（SSOT）

以下指标均由 `python scripts/count_assets.py --sync-ssot` 从磁盘自动清点并同步至 [`scripts/PROJECT_NUMBERS.json`](scripts/PROJECT_NUMBERS.json)：

| 核验维度 | 实测数值 | 口径说明 |
|---|---:|---|
| **MCP 数据源目录** | **43** | 28 个免 Key 开箱即用 · 12 个需 API Key · 0 Stub · 3 个合规风险源默认禁用 |
| **计量方法模块** | **63** | 61/63 模块含独立单元测试（96.83%），涵盖交错 DID、IV/2SLS、RDD、SDID、GMM、因果森林与 DSL/PPI++ |
| **中英日德期刊模板** | **30** | 覆盖《经济研究》《金融研究》《管理世界》《中国工业经济》及 *AER* / *JF* / *JFE* / *RFS* / *Econometrica* 等 |
| **跨平台 AI Skills** | **18** | 5 路零漂移同步（`knowledge/skills` · `.cursor/skills` · `.claude/skills` · `.github/skills` · `.agents/skills`） |
| **自动化测试规模** | **701 个测试文件** | 共 13,097 个测试函数 · Ubuntu / macOS / Windows 跨平台 CI 矩阵 · 覆盖率门控 **60%**（核心治理路径 >80%） |
| **确定性防幻觉守卫** | **26 项检查** | `python scripts/audit_guard.py --offline` 自动拦截版本号漂移、失效徽章与统计反模式 |

---

<a id="docs"></a>

## 📖 文档导航、跨平台支持与生态定位

| 文档入口 | 核心内容 |
|---|---|
| [使用指南.md](使用指南.md) | 13 章完整中文手册（环境配置、双轨流水线、43 数据源、63 计量模块、写作与审稿规范） |
| [docs/IDE_HARNESS_SETUP.md](docs/IDE_HARNESS_SETUP.md) | 36 款 IDE 与 CLI Agent 一键导入、配置文件路径与验证清单 |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | 双轨解耦架构、`empirical_package.json` 写门控契约与数据路由设计 |
| [docs/tutorials/](docs/tutorials/) | 5 篇分步实战教程（快速入门、金融研报、研究方向设计、MCP 工具市场、事件驱动研究） |
| [docs/MOCK_DATA_POLICY.md](docs/MOCK_DATA_POLICY.md) | Fail-Closed 零静默 Mock 政策与多层数据溯源规范 |
| [docs/DOCKER_INSTALL.md](docs/DOCKER_INSTALL.md) · [docs/api_reference.md](docs/api_reference.md) | Docker 容器化隔离部署与 Python 核心 API 参考 |
| [docs/FAQ.md](docs/FAQ.md) · [docs/ROADMAP.md](docs/ROADMAP.md) | 常见问题排障速查与版本演进路线图 |

- **跨平台支持**：原生支持 **macOS**、**Linux**（`./scripts/run.sh`，中文出版级绘图建议安装 `fonts-noto-cjk`）与 **Windows 10/11**（`scripts\run.bat`，事件监听自动切换轮询模式，凭证存取接入跨平台 `scripts/keychain_manager.py`）。
- **生态互补定位**：[`dowhy`](https://github.com/py-why/dowhy)、[`StatsPAI`](https://github.com/brycewang-stanford/StatsPAI)、[`diff-diff`](https://github.com/igerber/diff-diff) 等优秀开源库聚焦因果推断算法层；FinAI 聚焦 **经济金融实证研究全生命周期操作系统层**，将本地面板治理、计量路由、顶刊图表、`\empval{}` 零漂移 LaTeX 成稿与可执行红队审稿整合为可审计闭环。

---

## 📝 引用、维护与致谢

如果 FinAI 对你的学术研究或研报工作有所帮助，欢迎点亮 Star 并在论文中引用：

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

- **维护与社区**：[@csmar432](https://github.com/csmar432) · [Issues](https://github.com/csmar432/finai-research/issues) · [Discussions](https://github.com/csmar432/finai-research/discussions) · [安全策略](SECURITY.md) · [贡献指南](CONTRIBUTING.md)
- **赞助支持**：[GitHub Sponsors](https://github.com/sponsors/csmar432) · [爱发电](https://afdian.net/a/finresearch)
- **学术致谢**：5 轮交互式选题澄清受 [Night Owl Research Agent](https://github.com/GRIND-Lab-Core/night_owl_research_agent) 启发，多智能体写作协同架构参考 [PaperOrchestra](https://github.com/google-research/paper-orchestra)。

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
