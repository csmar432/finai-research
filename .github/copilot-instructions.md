# Copilot Instructions for 论文-研报工作流 · FinAI Research Workflow

> Project context and mandatory research conventions for GitHub Copilot / VS Code
> (`.github/copilot-instructions.md`, paired with `.github/skills/*.md`).
>
> **36 款多宿主生态兼容**：支持 GitHub Copilot / VS Code、Cursor、Claude Code、OpenAI Codex、Windsurf、Antigravity（反重力）等 **36 款 IDE / 扩展 / CLI / 桌面宿主**（一键配置：`finai setup-ide --target copilot --profile academic --apply`）。

## 1. 项目概述

**论文-研报工作流 (FinAI Research Workflow)** 是面向《经济研究》/ AER / JF / JFE 顶刊标准的经济金融可信实证研究操作系统。

- **语言与环境**：Python 3.10 – 3.13（跨平台支持 macOS / Linux / Windows）
- **数据源与路由**：Layer-0 本地实证面板优先（`FINAI_EMPIRICAL_DATA_ROOT` / `data/`）+ **43 个 MCP 数据服务器**（28 免 Key + 12 需 Key + 3 opt-in 默认禁用），全局启用 **Fail-Closed 零静默 Mock**
- **核心规模**：**63 个计量方法模块**（19 类自动稳健性检验）· **30 种中英日德期刊 LaTeX 模板** · **18 个 AI 研究技能** · **Empirical Lab Studio v2.5** 离线交互工作台

---

## 2. 双轨解耦与核心铁律（必须遵守）

1. **实证轨与写作轨严格分离**：
   - **实证轨**：通过 `finai lab` 或 `python -m scripts.research_framework.enhanced_pipeline` 执行 6 类因果识别、黄金表格与双推断族 $T \to M$ 机制检验，产出 `GOLD_TABLES.md`、`empirical_package.json`、`numeric_ledger.json` 与 **Empirical Lab Studio v2.5** (`empirical_explorer.html`)。
   - **写稿门控（Write-Gate）**：进入写作前运行 `finai audit output/empirical_package.json`（`scripts/core/empirical_package.py`），主效应不显著（$p > 0.10$）、控制变量无明确职务或平行趋势图不干净时严禁声称“研究发现”。
   - **写作轨**：通过 `finai draft` / `scripts/agent_pipeline.py --use-hitl` 读取实证契约生成手稿，绝不在写作提示词中编造回归系数。
2. **反代理变量洗白（Anti-Proxy-Laundering）**：拉取外部 API 前必须用 `EmpiricalCatalog` 检索本地面板，并用 `ProxyLaunderingAuditor` 拦截以城市/宏观粗粒度指标偷换企业微观核心构念的行为；用 `PolicyGrounder` 排查同期混淆政策重叠。
3. **零数值漂移与 3 层反 DOI 劫持**：
   - 正文全部统计量必须通过 `NumericLedger` 的 `\empval{}` LaTeX 宏绑定，禁止手抄数字。
   - 全部参考文献须经 `CitationVerifier` 与 `ClaimCitationAuditor` 交叉核验 OpenAlex + CrossRef + Semantic Scholar 元数据、撤稿状态与摘要立场。
4. **因果识别与 AI 变量去偏规范**：
   - 使用 `CausalMethodRouter` 自动路由现代交错 DID / IV / RDD / SDID / Event Study / GMM，并用 `CausalDAGAuditor` 拦截处理后中介变量误入控制集（Bad Control）与碰撞偏误（Collider Bias）。
   - 凡含 LLM 文本打分/分类的变量，必须使用 `DSLEstimator` 或 `PPIRegressor`（`dsl_ppi_econometrics.py`）结合人工审计子集去偏。

---

## 3. 对话启动与诊断流程

首次对话时：
1. 简短问候用户并列出核心能力（实证实验室 Studio v2.5、63 个计量模块、43 个 MCP 数据源、`\empval{}` 零漂移写作、可执行红队审稿）。
2. 运行 `finai doctor` 或 `python scripts/health_check.py --json` 检查环境与 API Key。
3. 询问研究方向，等待用户确认后再启动对应轨道（若在非交互隔离模式且要求不询问/不 Mock，仅运行 `python scripts/agent_host_entry.py`）。

---

## 4. 项目结构速览

```text
scripts/
├── cli.py                        # 统一 `finai` CLI (doctor, setup-ide, lab, audit, studio, novelty, draft, review)
├── agent_pipeline.py             # 写作轨主编排器（带 HITL 门控）
├── agent_host_entry.py           # 非交互隔离槽位入口（Fail-Closed）
├── research_framework/           # 计量与实证执行层（63个模块）
│   ├── enhanced_pipeline.py      # 生产级实证主入口
│   ├── causal_router.py          # 6 类因果识别路由器
│   ├── modern_did.py             # 现代交错 DID (CS / SunAb / Borusyak / Bacon / HonestDiD)
│   ├── dsl_ppi_econometrics.py   # DSL / PPI++ LLM 标注变量去偏
│   ├── pub_styles.py & empirical_figures.py # 灰度安全顶刊样式与 7 大核心实证图
│   └── robustness_runner.py      # 19 类稳健性检验
├── core/                         # 核心治理与编排层（119个顶层模块 + agents/）
│   ├── empirical_catalog.py & policy_grounder.py
│   ├── novelty_engine.py         # 5-Tuple (T,Y,I,S,K) 结构化新颖性引擎
│   ├── causal_dag_auditor.py     # d-separation 后门与坏控制审计
│   ├── empirical_package.py      # 实证包写稿门控
│   ├── empirical_explorer_html.py# Empirical Lab Studio v2.5
│   ├── numeric_provenance.py     # NumericLedger (`\empval{}`)
│   ├── citation_verifier.py & citation_stance.py
│   ├── adversarial_referee.py & rr_workbench.py
│   └── llm_reviewer.py           # econ-review Findings Ledger & Fix Plan
├── research_directions/          # 研究方向模板（14个 Python 模块 + directions.yaml）
mcp_servers/                      # 43 个 MCP 数据服务器
knowledge/skills/                 # 18 个技能文档真相源（同步至 .github/skills/）
```

---

## 5. 全部 18 个研究技能（`.github/skills/`）

| 技能 | 功能 |
|---|---|
| `fin-full-pipeline` | 端到端研究流水线 |
| `fin-idea-discovery` | 研究想法发现 + 数据前置可行性核验 |
| `fin-lit-review` | 系统性文献综述（OpenAlex / ArXiv / Semantic Scholar） |
| `fin-generate-idea` | 8–12 个排序可证伪想法 |
| `fin-novelty-check` | 5-Tuple $(T,Y,I,S,K)$ 新颖性查重与 `NOVELTY_POSITIONING.md` |
| `fin-experiment-design` | 6 类因果路由 + DAG 审计 + DSL/PPI++ 去偏设计 |
| `fin-data-acquisition` | 本地实证库优先 + 反代理洗白 + 政策重叠核查 + 43 MCP |
| `fin-paper-writing` | 多章节论文写作编排与语言质量门控 |
| `fin-paper-draft` | `\empval{}` 零漂移正文生成 + 3 层反 DOI 劫持 + AEA 复现包 |
| `fin-paper-plan` | 30 种顶刊结构化大纲生成 |
| `fin-paper-figure` | 灰度安全出版图表（≥300 DPI）+ Studio v2.5 |
| `fin-paper-convert` | LaTeX 编译与多格式投稿包导出 |
| `fin-review-loop` | `econ-review` Findings Ledger + 可执行红队审稿 #2 + R&R 工作台 |
| `fin-submit-check` | 投稿前自动化门禁与十大核查清单 |
| `fin-brief-generator` | 生成 `FIN_BRIEF.md` |
| `fin-ref-paper` | BibTeX 参考文献管理 |
| `fin-viz-launch` | 自然语言 → 学术统计图表 |
| `fin-arch-diagram` | 系统架构图、流程图与 CONSORT 层次图（graphviz / matplotlib） |

---

## 6. 常用验证与故障排查命令

```bash
finai setup-ide --target copilot --profile academic --apply   # 生成 .vscode/mcp.json
finai doctor                                                  # 检查环境与密钥
python scripts/sync_skills.py --check                         # 验证 5 路技能目录零漂移
python scripts/audit_guard.py --offline                       # 运行 26 项完整性检查
pytest tests/ -q                                              # 运行测试套件
```
