# FinAI Research Workflow 文档中心

<p align="center">
  <img src="assets/hero-light.svg" alt="FinAI Research Workflow — 可核验的经济金融实证研究工作流" width="840">
</p>

> **面向经济与金融实证研究的下一代可信 AI 研究操作系统**
> 集成本地面板优先的 **43** 个 MCP 数据源、6 类因果识别引擎（**63** 个计量方法模块）、离线 **Empirical Lab Studio v2.5**、`\empval{}` 零漂移 LaTeX 写作、3 层反 DOI 劫持审计、可执行对抗性审稿人 #2 与 AEA 复现包导出。

!!! info "学术诚信与零幻觉契约"
    AI 生成的因果识别策略、统计结果与参考文献 **必须** 由研究者独立核验后方可投稿。系统默认启用 **Fail-Closed 数据路由**（禁用静默 Mock 数据，详见 [数据溯源与 Mock 政策](MOCK_DATA_POLICY.md)）。

---

## 核心特性总览

| 核心支柱 | 关键能力 |
|---|---|
| **6 类因果路由 + d-separation DAG** | 覆盖现代交错 DID（CS / SunAb / BJS）、IV/2SLS、RDD、合成控制 SDID、事件研究与面板 GMM，共 **63** 个计量模块（61/63 含单元测试），支持 **DSL / PPI++** AI 标注变量统计去偏 |
| **离线 Empirical Lab Studio v2.5** | `finai lab` 自动编译单文件 Light/Dark 双主题交互工作台，一站式检视黄金回归表、多估计量平行趋势图、HonestDiD 敏感性滑块、Oster 边界与 `empirical_package.json` |
| **`\empval{}` 零漂移写作 + 反 DOI 劫持** | 正文全部回归系数、*t* 值与样本量绑定实证包账本；参考文献经 OpenAlex、CrossRef 与 Semantic Scholar 三层元数据核验；内置 **30** 种中英日德顶刊 LaTeX 模板 |
| **可执行对抗性审稿人 #2** | 自动运行安慰剂检验、HonestDiD 敏感性与 Wild Cluster Bootstrap 证伪压测，并配套 R&R 逐条回复工作台与 AEA 复现包导出 |
| **36 款 IDE & Agent Harness 生态** | 非破坏式安全合并接入 Claude Code、Codex、Cursor、Windsurf、Antigravity（反重力）、VSCode 扩展与桌面 MCP 宿主（自动生成 `.bak` 备份） |
| **43 个分层 MCP 数据源** | 28 个免 Key 开箱即用 + 12 个 API-Key 扩展 + 3 个 opt-in 合规风险源（默认禁用），覆盖 A 股、美股、全球宏观与 4 亿+ 学术文献 |

---

## 3 步快速开始

```bash
# 1. 安装（推荐在 Python 3.10 - 3.13 虚拟环境中执行）
python3 -m venv .venv && source .venv/bin/activate
pip install "finai-research-workflow[extras]"

# 2. 一键安全接入你的 IDE / Agent Harness（支持 36 款平台）
finai setup-ide --detect
finai setup-ide --target all --profile academic --apply
finai doctor

# 3. 启动离线实证实验室 Studio v2.5（或使用 --allow-demo 隔离目录体验）
finai lab --panel data/firm_panel.csv --topic "碳排放权交易与企业绿色创新"
finai audit ./output/empirical_package.json
```

---

## 双轨 8 阶段研究闭环

| 阶段 | 核心治理与模块 | CLI / AI Skills |
|---|---|---|
| **Stage 0 · 环境诊断** | 密钥、依赖、MCP 注册状态与本地数据根目录自检 | `finai doctor` · `scripts/health_check.py` |
| **Stage 1 · 选题澄清** | 5 轮交互式追问 + 早期数据可得性核查 | `fin-idea-discovery` · `fin-generate-idea` |
| **Stage 2 · 文献综述** | OpenAlex / ArXiv / Semantic Scholar 多源引文网络综述 | `fin-lit-review` · `fin-ref-paper` |
| **Stage 3 · 新颖性定位** | 5 元组 `(T, Y, I, S, K)` 查重矩阵与边际贡献界定 | `finai novelty` · `fin-novelty-check` |
| **Stage 4 · 因果与 DAG** | 6 类因果识别路由、同期政策排查与 d-separation 图审计 | `fin-experiment-design` |
| **Stage 5 · 数据获取** | Layer-0 本地面板优先 + 反代理变量洗白审计 + 43 MCP | `fin-data-acquisition` |
| **Stage 6 · 实证实验室** | 黄金表格 + 双族系 `T -> M` 渠道检验 + 19 项稳健性 + Studio v2.5 | `finai lab` · `fin-paper-figure` · `fin-viz-launch` |
| **Stage 6.5 · 写前门控** | 校验 `empirical_package.json` 完整性与显著性声明上限 | `finai audit output/empirical_package.json` |
| **Stage 7 · 零漂移成稿** | `\empval{}` 账本绑定 + 30 种顶刊模板 + 去 AI 腔质量门控 | `finai draft` · `fin-paper-plan` · `fin-paper-draft` · `fin-paper-writing` |
| **Stage 8 · 红队审稿与复现** | 可执行审稿人 #2 证伪压测 + R&R 工作台 + AEA 复现包 | `finai review --adversarial` · `fin-review-loop` · `fin-submit-check` |

---

## 文档导航

### 入门与环境接入

- **[36 款 IDE / Agent Harness 一键导入指南](IDE_HARNESS_SETUP.md)** — Claude Code、Codex、Cursor、Windsurf、Antigravity 等配置路径与验证步骤
- **[快速入门教程](tutorials/01-quickstart.md)** — 5 分钟完成环境配置与首次运行
- **[Docker 容器化部署](DOCKER_INSTALL.md)** — 跨平台可复现容器运行环境

### 实证研究与数据治理

- **[系统架构设计](ARCHITECTURE.md)** — 双轨解耦架构、Empirical Lab Studio v2.5 与写前门控契约
- **[研究方向系统](tutorials/03-research-directions.md)** — DID / IV / RDD / SDID 实证识别与稳健性设计
- **[MCP 工具市场](tutorials/04-mcp-marketplace.md)** · **[43 个 MCP 分层说明](MCP_SERVER_TIERING.md)** · **[外部数据源参考](external_data_sources.md)**
- **[金融研究报告](tutorials/02-financial-report.md)** · **[事件驱动研究](tutorials/05-event-driven-research.md)**

### 工程规范与参考

- **[去 AI 味学术写作规范](writing-guide/ANTI_AI_WRITING_GUIDE.md)** — 中英文顶刊学术表达与反套话规范
- **[Python API 参考](api_reference.md)** — 核心治理引擎与计量模块接口
- **[数据溯源与 Mock 政策](MOCK_DATA_POLICY.md)** — Fail-Closed 数据路由规范
- **[学术引用指南](CITATION_GUIDE.md)** — Zenodo DOI（`10.5281/zenodo.21262689`）与 BibTeX 引用格式
- **[常见问题解答](FAQ.md)** · **[演进路线图](ROADMAP.md)** — 环境排障速查与版本演进规划

---

## 内置研究方向速览

| 研究方向 | 典型政策冲击 / 制度背景 | 常用计量方法 |
|---|---|---|
| **绿色金融** | 绿色金融改革创新试验区 | CS / SunAb 交错 DID + 面板 GMM |
| **碳经济学** | 全国碳排放权交易市场启动 | CS DID + 合成双重差分 (SDID) |
| **数字金融** | 数字人民币试点 / 宽带中国战略 | 面板 GMM + 断点回归 (RDD) |
| **ESG 与可持续发展** | MSCI 评级纳入 / ESG 强制披露指引 | PSM-DID + DSL/PPI++ 去偏 |
| **公司金融** | 全面股票发行注册制改革 | Bacon 分解 + 事件研究法 |
| **行为金融** | 交易制度与涨跌幅限制调整 | Fama-MacBeth + 高频波动率估计 |
| **金融科技** | 金融科技监管沙盒试点 | IV/2SLS + 双族系渠道检验 |
| **宏观与房地产金融** | 货币政策传导 / 限购限贷调控 | Panel VAR / 三重差分 (DDD) |
| **国际与政治经济金融** | 汇率制度改革 / 关税与产业政策 | 合成控制 (SCM) + 交互固定效应 |

---

## 相关链接

- **GitHub 仓库**：[csmar432/finai-research](https://github.com/csmar432/finai-research)
- **PyPI 分发包**：[finai-research-workflow](https://pypi.org/project/finai-research-workflow/)
- **完整中文手册**：[使用指南.md](https://github.com/csmar432/finai-research/blob/main/使用指南.md)（13 章全流程参考）
