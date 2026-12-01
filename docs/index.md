# FinAI Research Workflow 文档中心

> **面向经济与金融实证研究的下一代可信 AI 研究操作系统**
> 集成本地面板优先的 43 个 MCP 数据源、6 类因果识别引擎（63 个计量模块）、离线 Empirical Lab Studio v2.5、`\empval{}` 零幻觉 LaTeX 写作、3 层反 DOI 劫持审计、可执行对抗性审稿人 #2 与 AEA 复现包导出。

!!! info "学术诚信与零幻觉契约"
    AI 生成的因果识别策略、统计结果与参考文献必须由研究者独立核验后方可投稿。系统默认启用 **Fail-Closed 数据路由**（禁用静默 Mock 数据，详见 [数据溯源与 Mock 政策](MOCK_DATA_POLICY.md)）。

---

## 核心特性（v0.6 定位）

| 模块 | 核心能力 |
|---|---|
| **6 类因果路由 + d-separation DAG** | 覆盖现代交错 DID（CS / SunAb / Borusyak）、IV/2SLS、RDD、合成控制 SDID、事件研究与面板 GMM，共 **63** 个计量方法模块（61/63 含单元测试），并支持 **DSL / PPI++** LLM 标注变量去偏 |
| **离线 Empirical Lab Studio v2.5** | 通过 `finai lab` 启动本地 Light/Dark 双主题交互式实证工作台，一站式查看黄金回归表、平行趋势图、稳健性矩阵与 `empirical_package.json` 契约 |
| **`\empval{}` 零漂移写作 + 反 DOI 劫持** | 正文全部系数、$t$ 值与样本量绑定实证包账本；参考文献经 OpenAlex + CrossRef + Semantic Scholar 三层元数据交叉核验；支持 **30** 种中英日德顶刊模板 |
| **可执行红队审稿人 #2** | 不仅输出评审意见，更直接运行安慰剂检验、HonestDiD 敏感性与 Wild Bootstrap 压测薄弱结论 |
| **36 款 IDE & Agent Harness 生态** | 一键安全合并接入 Claude Code、Codex、Cursor、Windsurf、Antigravity（反重力）、VSCode 扩展与桌面 MCP 宿主 |
| **43 个 MCP 数据源** | 28 个免 Key 开箱即用 + 12 个 API-Key 扩展 + 3 个 opt-in 风险源（默认禁用），覆盖 A 股、美股、全球宏观与 4 亿+ 学术文献 |

---

## 3 步快速开始

```bash
# 1. 安装（推荐在虚拟环境中执行）
pip install "finai-research-workflow[extras]"

# 2. 一键接入你的 IDE / Agent Harness（支持 36 款平台，默认安全合并并生成 .bak 备份）
finai setup-ide --detect
finai setup-ide --target all --profile academic --apply
finai doctor

# 3. 启动离线实证实验室 Empirical Lab Studio v2.5（或用 --allow-demo 零数据体验）
finai lab --panel data/firm_panel.csv --topic "碳排放权交易与企业绿色创新"
finai audit ./output/empirical_package.json
```

---

## 端到端研究闭环

```text
Data Catalog & Policy Grounder (本地面板优先 · 43 MCP)
  → finai lab 6-Method Causal Engine (DID / IV / RDD / SDID / Event Study / GMM + DAG + DSL/PPI++)
  → Publication Viz & Empirical Lab Studio v2.5 (300+ DPI 图表 + empirical_package.json)
  → \empval{} Zero-Drift Drafting (30 顶刊 LaTeX 模板 + 3 层反 DOI 劫持审计)
  → Executable Red-Team Referee #2 (可执行稳健性压测 + 人工门控 HITL)
  → AEA Replication Package (复现脚本 + 数据溯源清单 + 投稿级 PDF)
```

---

## 文档导航

### 入门与环境接入
- **[36 款 IDE / Agent Harness 一键导入指南](IDE_HARNESS_SETUP.md)** — Claude Code / Codex / Cursor / Windsurf / Antigravity 等配置路径与验证步骤
- **[快速入门教程](tutorials/01-quickstart.md)** — 5 分钟完成环境配置与首次运行
- **[Docker 部署指南](DOCKER_INSTALL.md)** — 容器化隔离运行环境

### 实证研究与数据治理
- **[系统架构设计](ARCHITECTURE.md)** — 双轨架构、Empirical Lab Studio v2.5 与实证包写门控设计
- **[研究方向设计](tutorials/03-research-directions.md)** — DID / IV / RDD / SDID 实证识别与稳健性设计
- **[MCP 工具市场](tutorials/04-mcp-marketplace.md)** · **[MCP 分层说明](MCP_SERVER_TIERING.md)** · **[外部数据源参考](external_data_sources.md)**
- **[金融研究报告](tutorials/02-financial-report.md)** · **[事件驱动研究](tutorials/05-event-driven-research.md)**

### 工程规范与参考
- **[Python API 参考](api_reference.md)** — 核心模块与编程接口
- **[数据溯源与 Mock 政策](MOCK_DATA_POLICY.md)** — Fail-Closed 数据路由规范
- **[引用指南](CITATION_GUIDE.md)** — Zenodo DOI (`10.5281/zenodo.21262689`) 与学术引用格式

---

## 内置研究方向速览

| 研究方向 | 典型政策冲击 | 常用计量方法 |
|---|---|---|
| **绿色金融** | 绿色金融改革创新试验区 | CS / SunAb 交错 DID + GMM |
| **碳经济学** | 全国碳排放权交易市场启动 | CS DID + 合成双重差分 (SDID) |
| **数字金融** | 数字人民币 / 宽带中国试点 | 面板 GMM + RDD |
| **ESG 与可持续发展** | MSCI 评级纳入 / ESG 强制披露 | PSM-DID + DSL/PPI++ 去偏 |
| **企业金融** | 股票发行注册制改革 | Bacon 分解 + 事件研究 |
| **行为金融** | 交易机制 / 涨跌幅改革 | Fama-MacBeth + 高频波动 |
| **金融科技** | 金融科技监管沙盒试点 | IV/2SLS + 机制检验 |
| **宏观与房地产金融** | 货币政策传导 / 限购限贷政策 | Panel VAR / 三重差分 (DDD) |
| **国际与政治经济金融** | 汇率制度 / 关税与产业政策 | 合成控制 (SCM) + 交互固定效应 |

---

## 相关链接

- **GitHub 仓库**：[csmar432/finai-research](https://github.com/csmar432/finai-research)
- **PyPI 分发包**：[finai-research-workflow](https://pypi.org/project/finai-research-workflow/)
- **完整中文手册**：[使用指南.md](https://github.com/csmar432/finai-research/blob/main/使用指南.md)（13 章全流程参考）
