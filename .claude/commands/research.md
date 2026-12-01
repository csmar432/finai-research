# research — 启动双轨可信实证研究流程

description: 启动经济金融领域研究工作流（选题澄清 → 实证实验室 Studio v2.5 → 写稿门控 → `\empval{}` 论文草稿 → 可执行红队审稿）

# arguments

- `<topic>`: 研究主题（中文或英文均可）

# 描述

启动 FinAI Research Workflow 的双轨研究流程（实证轨与写作轨通过 `empirical_package.json` 契约衔接）：

```bash
# 1. 选题 5 轮澄清（锁定 research_profile.json）
python scripts/start_research.py --topic "<topic>"

# 2. 实证轨：6 类因果识别引擎 + 离线 Empirical Lab Studio v2.5 + 写稿门控审计
finai lab --panel data/firm_panel.csv --topic "<topic>"
finai audit output/empirical_package.json

# 3. 写作与红队审稿轨（HITL 人工门控）
python scripts/agent_pipeline.py --topic "<topic>" --use-hitl
finai review --draft output/fin-manuscript/draft_v1/main.tex --adversarial --panel data/firm_panel.csv
```

# 示例

```text
/research 关税政策对A股出口型企业创新的影响
/research Carbon trading and corporate green innovation in Chinese A-shares
/research ESG mandatory disclosure and cost of capital
```

# 端到端阶段

1. **文献综述与新颖性定位** — OpenAlex（4亿+）/ arXiv / Semantic Scholar 检索 + `finai novelty` 5-Tuple $(T,Y,I,S,K)$ 矩阵
2. **因果识别与 DAG 审计** — `CausalMethodRouter`（DID / IV / RDD / SDID / Event Study / GMM）+ `CausalDAGAuditor` 坏控制拦截
3. **本地优先数据获取** — Layer-0 本地面板优先 + 反代理洗白 + **43 个 MCP 服务器**（Fail-Closed 零静默 Mock）
4. **实证实验室与稳健性** — **63 个计量方法模块**、19 类稳健性检验、DSL/PPI++ 去偏与离线 **Empirical Lab Studio v2.5**
5. **零漂移写作** — `\empval{}` 数值账本 + 3 层反 DOI 劫持核验 + **30 种期刊 LaTeX 模板**（AER / JF / JFE / RFS / 《经济研究》等）
6. **可执行对抗性审稿** — `econ-review` Findings Ledger + 8 项实证证伪压测 + `RRWorkbench` 回复信与 AEA 复现包

# 环境要求

- Python 3.10+（推荐 3.12）
- 28 个免费 MCP 数据源开箱即用（通过 `finai setup-ide --target cc --profile academic --apply` 接入）
- LaTeX（中文期刊建议使用 `xelatex`）
