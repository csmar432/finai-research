# 论文-研报工作流 · FinAI Research Workflow (`CLAUDE.md`)

> **版本与质量状态**：`v0.6.1` · 7 组跨平台 CI（Ubuntu / macOS / Windows）· `audit_guard.py` **26/26** 确定性完整性门禁通过 · `sync_skills.py --check` 5 大宿主技能目录零漂移。
>
> **适用宿主（36 款）**：Claude Code (`cc`) · OpenAI Codex (`codex`) · Cursor · Windsurf (`wb`) · Antigravity / 反重力 (`agy`) · GitHub Copilot · Cline · Roo · Trae · Kiro · Zed · Goose · OpenCode · Claude Desktop · Cherry Studio 等 **36 款 IDE / 扩展 / CLI Agent / 桌面 MCP 客户端**（一键导入：`finai setup-ide --target all --profile academic --apply`）。
>
> ⚠️ **学术诚信与零幻觉契约**：本系统生成的因果识别方案、回归结果与参考文献**必须**经研究者独立核验后方可投稿。全局默认启用 **Fail-Closed 数据路由**（禁用静默 Mock/合成数据，仅在用户显式传入 `--allow-demo` / `allow_synthetic=True` 时启用并打标）。

---

## 一句话定位

**"面向《经济研究》/ AER / JF / JFE 实证标准的下一代可信 AI 研究操作系统：从本地面板优先治理、6 类因果识别引擎与离线 Empirical Lab Studio v2.5，到 `\empval{}` 零漂移 LaTeX 写作、3 层反 DOI 劫持审计、可执行对抗性审稿人 #2 与 AEA 复现包。"**

---

## 快速开始（统一 `finai` CLI）

既可在对话中直接用自然语言描述研究问题，也可通过统一 `finai` CLI 执行：

```bash
# 1. 环境诊断与 36 款 IDE 安全接入（自动 .bak 备份，零明文密钥）
finai doctor
finai setup-ide --detect
finai setup-ide --target cc --profile academic --apply

# 2. 实证轨：6 类因果识别引擎 + 离线 Empirical Lab Studio v2.5 + 写稿门控
finai lab --panel data/firm_panel.csv --topic "碳排放权交易对企业绿色创新的影响"
# （无面板时显式体验演示模式：finai lab --topic "..." --allow-demo --output-dir ./output/demo_lab）
finai audit ./output/empirical_package.json
finai studio ./output/empirical_explorer.html

# 3. 选题澄清、5-Tuple 新颖性定位与写作/红队审稿轨
python scripts/start_research.py --topic "碳排放权交易对企业绿色创新的影响"
finai novelty --topic "碳排放权交易对企业绿色创新的影响"
python scripts/agent_pipeline.py --topic "碳排放权交易对企业绿色创新的影响" --use-hitl
finai review --draft output/fin-manuscript/draft_v1/main.tex --venue "经济研究" --adversarial --panel data/firm_panel.csv
```

---

## 交互式对话启动协议（首次对话必须执行）

```text
用户打开对话
    ↓
① 问候 + 5 项核心能力简介（固定礼仪，不跳过）
    ↓
② 后台快速诊断：finai doctor 或 python scripts/health_check.py --json
    ↓
③ MCP 状态核查：python scripts/register_mcp_servers.py --list
    ↓
  ┌─ 可选 API Key 缺失 → 简短提示受限数据源（不阻塞）
  ├─ LLM Key 缺失 → 提示在 .env.local 配置 DEEPSEEK_API_KEY（纯实证轨仍可离线运行）
  └─ MCP 未注册 → 提示运行 `finai setup-ide --target cc --profile academic --apply`
    ↓
④ 等待用户给出研究方向（严禁未经确认自动启动流水线）
    ↓
⑤ 双轨推进（勿混用实证轨与写作轨）：
   · 实证轨：finai lab / python -m scripts.research_framework.enhanced_pipeline → 产出 GOLD_TABLES.md + empirical_package.json + Studio v2.5
   · 门控审计：finai audit output/empirical_package.json
   · 写作轨：start_research.py（5轮澄清）→ agent_pipeline.py --use-hitl（大纲/文献/初稿人工门控）
```

> **Agent-host 非交互隔离协议**：若宿主指令要求“不询问、不等待、禁止 Mock”，必须调用 `python scripts/agent_host_entry.py --topic "..."`；若遇缺配置非 0 退出并写出 `output/SKIPPED_CONFIG.md` + `output/FINAL.md`，立即停止，严禁自建平行流水线或编造系数/引用。

---

## 核心能力全景

### 1. 数据治理与 MCP 数据源（43个服务器目录）

> **优先级铁律（Layer-0 Local Panel First）**：
> `1. 本地实证库 FINAI_EMPIRICAL_DATA_ROOT 与项目 data/ 面板`（经 `EmpiricalCatalog` + `ProxyLaunderingAuditor` 反代理洗白审计） → `2. 本地缓存` → `3. 43个MCP服务器目录实时接口` → `4. Fail-Closed 报错终止（默认禁用模拟数据）`。
>
> **分类统计**：43 个 MCP 目录中，28 个免 Key 免费，12 个需 API Key，3 个为 opt-in 法律风险源（`user-cnki` / `user-wanfang` / `user-chinese-literature`，默认禁用）。部分含静态快照或无 Key 演示分支的服务器（如 `user-nber-wp`、`user-bea-data`、`user-csmar`）在默认 `MCP_MOCK_MODE=disabled` 下自动拒绝返回模拟数据。

| 你要什么 | 推荐真实数据源 / MCP | 说明 |
|---|---|---|
| 企业微观实证面板 | `FINAI_EMPIRICAL_DATA_ROOT` / `data/` | **最高优先**：本地 CSMAR / Wind / CNRDS / 海关 / 专利面板 |
| 学术论文与引文图谱 | `user-openalex`（4亿+）、`user-arxiv`、`user-semantic-scholar`、`user-context7` | 免费实时学术 API |
| A 股行情/财务/研报 | `user-tushare`（需 `TUSHARE_TOKEN`）、`user-eastmoney-reports`（免费） | 严禁用国家宏观指标冒充企业微观财务 |
| 美股行情与 SEC 财报 | `user-yfinance`、`user-sec-edgar`（10-K/10-Q/8-K） | 免费公开接口 |
| 中国与全球宏观指标 | `user-financial`、`user-fed-data`、`user-wb-data`、`user-imf-data`、`user-oecd-data` | 免费实时统计接口 |
| 中国省市统计 | `user-province-stats`、`user-hubei-stats` | 本地核验统计数据集 / 实时接口 |
| 外汇/大宗/加密货币 | `user-enhanced-finance`、`user-cryptocompare` | 免费市场数据 |
| 新闻与网页搜索 | `user-brave-search`（需 Key）、`user-newsapi`（需 Key） | 政策与财经新闻检索 |
| 研究工具链 | `user-pandas-mcp`、`user-latex-mcp`、`user-filesystem-mcp`、`user-playwright-mcp`、`user-e2b-mcp` | 数据处理、LaTeX 检查与沙箱执行 |

### 2. 因果识别与计量方法（约63种独立实现，AER / JF / 《经济研究》标准）

- **6 类因果自动路由 + DAG 审计**：`CausalMethodRouter`（`causal_router.py`）自动路由现代交错 DID / IV-2SLS / RDD / 合成双重差分 SDID / 事件研究 / 动态面板 GMM；`CausalDAGAuditor`（`causal_dag_auditor.py`）基于 `d-separation` 自动拦截坏控制（Bad Control）与碰撞偏误（Collider Bias）。
- **现代交错 DID 家族**（`modern_did.py`）：Callaway-Sant'Anna (2021)、Sun-Abraham (2021)、Borusyak-Jaravel-Spinks (2024)、Goodman-Bacon (2021) 权重分解、dCdH、Rambachan-Roth (2023) `HonestDiD` 敏感性边界（可选扩展 `pip install "finai-research-workflow[econometrics]"`）。
- **合成控制、断点与面板结构**：合成控制 SCM（`synthetic_control.py`）、合成 DID（`synthetic_did.py`）、三重差分 DDD（`triple_diff_did.py`）、局部投影 LP-DID（`local_projections_did.py`）、精确/模糊 RDD（`rdd.py`）、面板 IV / 系统 GMM / Fama-MacBeth（`iv_panel.py`）、交互固定效应（`interactive_fixed_effects.py`）、面板门槛（`panel_threshold_regression.py`）、面板分位数（`panel_quantile_regression.py`）、空间计量 SAR/SEM/SDM（`spatial_regression.py`）。
- **LLM 标注变量统计学去偏**（`dsl_ppi_econometrics.py`）：`DSLEstimator`（Design-based Supervised Learning）与 `PPIRegressor`（PPI++）配合 `StratifiedAuditSampler`，消除大模型文本打分直接入模导致的测量误差偏误。
- **19 类自动化稳健性检验**（`robustness_runner.py`）：涵盖平行趋势、安慰剂置换、Wild Cluster Bootstrap（小聚类必跑）、PSM-DID、熵平衡、高维交互固定效应、Oster $\delta$ 边界等。

### 3. 零漂移写作、Studio v2.5 与可执行红队审稿

- **离线交互工作台 Empirical Lab Studio v2.5**（`empirical_explorer_html.py`）：Light/Dark 双主题界面、5 卡 KPI 顶栏、交互式 SVG 图表悬停探针与一键 LaTeX/JSON 导出。
- **`\empval{}` 零数值幻觉账本**（`numeric_provenance.py` + `manuscript_trace.py`）：正文所有统计量通过宏绑定 `empirical_package.json`，杜绝手抄漂移。
- **3 层反 DOI 劫持与立场核验**（`citation_verifier.py` + `citation_stance.py`）：交叉核验 OpenAlex + CrossRef + Semantic Scholar 元数据、撤稿状态与引文主张一致性。
- **30 种中英日德顶刊模板 + 7 大出版级图表**：覆盖 AER / QJE / JPE / Econometrica / JF / JFE / RFS 与《经济研究》《金融研究》《管理世界》《会计研究》《中国工业经济》等，配 `pub_styles.py` 灰度安全预设与 `replication_package.py` AEA 复现包。
- **可执行对抗性审稿人 #2 + R&R 工作台**：`AdversarialRefereeAgent`（8 项实证证伪压测）+ `LLMReviewer`（`econ-review` 证据锚定台账 Findings Ledger 与 P0/P1/P2 修复计划，严格分离 Referee Report 与 Editing Comments）+ `RRWorkbench` 点对点回复信导出。

---

## 项目结构

```text
scripts/
├── cli.py                         # 统一 `finai` CLI 入口
├── agent_pipeline.py              # 写作轨主入口（带 HITL 门控）
├── agent_host_entry.py            # 非交互隔离槽位入口（Fail-Closed）
├── research_framework/            # 计量与实证执行层（63个模块）
│   ├── enhanced_pipeline.py       # 生产级实证流水线（黄金表格 + 实证包）
│   ├── causal_router.py           # 6 类因果识别路由器
│   ├── modern_did.py              # 现代交错 DID 与 HonestDiD
│   ├── dsl_ppi_econometrics.py    # LLM 标注变量 DSL / PPI++ 去偏
│   ├── pub_styles.py & empirical_figures.py # 顶刊灰度安全样式与 7 大实证图
│   └── robustness_runner.py       # 19 类自动化稳健性检验
├── core/                          # 核心治理与编排层（119个顶层非测试模块 + agents/）
│   ├── ide_harness_setup.py       # 36 款 IDE / Agent Harness 安全配置合并
│   ├── empirical_catalog.py & policy_grounder.py # 本地目录、反代理洗白与政策核查
│   ├── novelty_engine.py          # 5-Tuple (T,Y,I,S,K) 结构化新颖性引擎
│   ├── causal_dag_auditor.py      # d-separation 后门与坏控制/碰撞审计
│   ├── empirical_package.py       # 实证包写稿门控
│   ├── empirical_explorer_html.py # Empirical Lab Studio v2.5 生成器
│   ├── numeric_provenance.py      # NumericLedger (`\empval{}`)
│   ├── citation_verifier.py & citation_stance.py # 3 层反 DOI 劫持与立场审计
│   ├── adversarial_referee.py & rr_workbench.py  # 可执行红队审稿与 R&R 工作台
│   └── llm_reviewer.py            # econ-review Findings Ledger & Fix Plan
└── research_directions/           # 领域研究模板（14个 Python 模块 + directions.yaml）

mcp_servers/                       # 43个MCP服务器目录
knowledge/skills/                  # 18 个扁平技能真相源（镜像至 .claude/skills 与 .github/skills）
.cursor/skills/                    # 18 个操作型 SKILL.md 真相源（镜像至 .agents/skills）
```

---

## 关键入口脚本

| 脚本 / 命令 | 功能 |
|---|---|
| `finai setup-ide --target all --profile academic --apply` | 一键安全接入 36 款 IDE / Agent Harness |
| `finai doctor` / `scripts/health_check.py` | 系统环境、密钥与本地数据目录诊断 |
| `finai lab` / `scripts/research_framework/enhanced_pipeline.py` | 实证生产主入口（6 类因果路由 + 黄金表格 + Studio v2.5） |
| `finai audit` / `scripts/core/empirical_package.py` | 实证包写稿门控审计 |
| `finai novelty` / `scripts/core/novelty_engine.py` | 5-Tuple 结构化新颖性与定位矩阵 |
| `finai review --adversarial` | `econ-review` 问题台账 + 可执行红队审稿 #2 |
| `scripts/register_mcp_servers.py --list` | 列出 43 个 MCP 服务器注册状态 |
| `scripts/sync_skills.py --check` | 校验 5 大宿主目录全部 18 个 Skills 零漂移 |
| `scripts/audit_guard.py --offline` | 运行 26 项确定性项目完整性审计 |

---

## 可用技能（18个，5 路目录零漂移同步）

技能同时维护于 `knowledge/skills/` → `.claude/skills/`、`.github/skills/`（扁平 `.md`）以及 `.cursor/skills/` → `.agents/skills/`（`<name>/SKILL.md` 目录格式）：

| 技能 | 功能 |
|---|---|
| `fin-full-pipeline` | 端到端流水线编排（含隔离槽位协议） |
| `fin-idea-discovery` | 研究想法发现 + 数据前置可行性验证 |
| `fin-lit-review` | 多源系统性文献综述与引文网络 |
| `fin-generate-idea` | 8–12 个可证伪候选想法排序 |
| `fin-novelty-check` | 5-Tuple $(T,Y,I,S,K)$ 新颖性查重与 `NOVELTY_POSITIONING.md` |
| `fin-experiment-design` | 6 类因果路由 + `CausalDAGAuditor` + DSL/PPI++ 去偏设计 |
| `fin-data-acquisition` | 本地实证库优先 + 反代理洗白 + 政策重叠核查 + 43 MCP |
| `fin-paper-writing` | 多章节写作编排与去 AI 味语言质量门控 |
| `fin-paper-draft` | `\empval{}` 零漂移正文生成 + 3 层反 DOI 劫持 + AEA 复现包 |
| `fin-paper-plan` | 30 种期刊模板结构化大纲与段落质量门槛 |
| `fin-paper-figure` | 灰度安全出版图表（≥300 DPI）+ Empirical Lab Studio v2.5 |
| `fin-paper-convert` | LaTeX 编译与匿名版/arXiv/Word 多版本导出 |
| `fin-review-loop` | `econ-review` Findings Ledger + 可执行红队审稿 #2 + R&R 工作台 |
| `fin-submit-check` | 投稿前自动化门禁与十大核查清单 |
| `fin-brief-generator` | 生成结构化研究上下文 `FIN_BRIEF.md` |
| `fin-ref-paper` | BibTeX 参考文献管理与元数据校验 |
| `fin-viz-launch` | 自然语言 → 学术统计图表 |
| `fin-arch-diagram` | 研究/系统架构图、流程图与 CONSORT 层次图（graphviz / matplotlib） |

---

## 36 款多宿主目录映射说明

| 目录 / 文件 | 适用工具 | 说明 |
|---|---|---|
| `CLAUDE.md` + `.mcp.json` + `.claude/skills/` | Claude Code / Claude Desktop | 18 个扁平技能 + 命令配置 |
| `AGENTS.md` + `.codex/config.toml` + `.agents/skills/` | OpenAI Codex / Antigravity / Amp / Cherry Studio / LM Studio / Jan & ChatWise | `< 32 KiB` 主入口 + 18 个 `SKILL.md` 目录 |
| `.cursor/rules/*.mdc` + `.cursor/skills/` | Cursor IDE | 角色规则 + 18 个原生 `SKILL.md` 目录 |
| `.github/copilot-instructions.md` + `.github/skills/` | GitHub Copilot / VS Code | Copilot 指令 + 18 个扁平技能 |
| `finai setup-ide --list` | 其余全部 36 款 IDE / 扩展 / CLI | Windsurf / Trae / Kiro / Zed / Cline / Roo / Goose / OpenCode / Aider 等一键生成 |
