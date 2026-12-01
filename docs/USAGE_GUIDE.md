# 论文-研报工作流 · 快速参考（v0.6+）

> 本文件是项目一页式快速参考卡。完整权威手册见根目录 [使用指南.md](https://github.com/csmar432/finai-research/blob/main/%E4%BD%BF%E7%94%A8%E6%8C%87%E5%8D%97.md)（718 行，13 章）或 [README.md](https://github.com/csmar432/finai-research/blob/main/README.md)。

---

## 1. 统一 `finai` CLI 与高频命令

```bash
# 环境自检与 36 款 IDE / Agent Harness 一键接入（自动生成 .bak 备份）
finai doctor
finai setup-ide --detect
finai setup-ide --target all --profile academic --apply

# 实证轨：6 类因果识别引擎 + 离线 Empirical Lab Studio v2.5 + 写稿门控审计
finai lab --panel data/firm_panel.csv --topic "碳排放权交易与企业绿色创新"
finai lab --topic "碳排放权交易与企业绿色创新" --allow-demo --output-dir ./output/demo_lab
finai audit ./output/demo_lab/empirical_package.json
finai studio ./output/demo_lab/empirical_explorer.html

# 写作与审稿轨：5 轮选题澄清 / 5-Tuple 新颖性 / HITL 写稿 / 可执行对抗性审稿人 #2
python scripts/start_research.py --topic "碳排放权交易与企业绿色创新"
finai novelty --topic "碳排放权交易与企业绿色创新"
finai draft --topic "碳排放权交易与企业绿色创新" --venue "经济研究" --use-hitl
finai review --draft output/fin-manuscript/draft_v1/main.tex --venue "经济研究" --adversarial --panel data/firm_panel.csv

# 期刊模板（30 种）与项目完整性门禁（26 项）
python scripts/journal_template.py --list
python scripts/journal_template.py --generate "经济研究" output/paper.tex
python scripts/sync_skills.py --check
python scripts/audit_guard.py --offline
```

## 2. 全部 18 个 AI Skills 速查（5 路目录零漂移同步）

| 技能 | 用途 | 触发示例 |
|---|---|---|
| `fin-full-pipeline` | 端到端研究闭环（含隔离槽位协议） | `Skill: fin-full-pipeline "关税与A股创新"` |
| `fin-idea-discovery` | 研究方向探索与数据前置核验 | `Skill: fin-idea-discovery "数字金融"` |
| `fin-generate-idea` | 8–12 个可证伪候选想法生成 | `Skill: fin-generate-idea "绿色信贷"` |
| `fin-lit-review` | 多源系统性文献综述 | `Skill: fin-lit-review "碳排放权 DID"` |
| `fin-novelty-check` | 5-Tuple $(T,Y,I,S,K)$ 新颖性与定位矩阵 | `Skill: fin-novelty-check "研究标题"` |
| `fin-experiment-design` | 6 类因果路由 + DAG 审计 + DSL/PPI++ | `Skill: fin-experiment-design "研究主题"` |
| `fin-data-acquisition` | 本地实证库优先 + 反代理洗白 + 43 MCP | `Skill: fin-data-acquisition "研究主题"` |
| `fin-paper-plan` | 30 种顶刊结构化大纲与段落质量门槛 | `Skill: fin-paper-plan "FIN_BRIEF.md"` |
| `fin-paper-draft` | `\empval{}` 零漂移正文 + 反 DOI 劫持 + AEA 包 | `Skill: fin-paper-draft "PAPER_OUTLINE.md"` |
| `fin-paper-writing` | 多章节一致性与去 AI 味语言门控 | `Skill: fin-paper-writing "PAPER_OUTLINE.md"` |
| `fin-paper-figure` | 灰度安全出版图表 + Studio v2.5 | `Skill: fin-paper-figure "FIGURE_PLAN.md"` |
| `fin-viz-launch` | 自然语言 → ≥300 DPI 学术统计图 | `Skill: fin-viz-launch "画平行趋势图"` |
| `fin-arch-diagram` | PPT/论文系统架构图与流程图（graphviz） | `Skill: fin-arch-diagram "系统双轨架构"` |
| `fin-paper-convert` | LaTeX 编译与匿名版/arXiv/Word 导出 | `Skill: fin-paper-convert "draft_v1/"` |
| `fin-review-loop` | `econ-review` 问题台账 + 可执行红队审稿 + R&R | `Skill: fin-review-loop "draft_v1/"` |
| `fin-submit-check` | 投稿前自动化门禁与十大检查清单 | `Skill: fin-submit-check "draft_v1/"` |
| `fin-brief-generator` | 生成 `FIN_BRIEF.md` 研究简报 | `Skill: fin-brief-generator "研究主题"` |
| `fin-ref-paper` | BibTeX 参考文献管理与核验 | `Skill: fin-ref-paper "references.bib"` |

## 3. 数据获取优先级（Fail-Closed）

```text
Layer 0 (最高优先) → 本地实证库 FINAI_EMPIRICAL_DATA_ROOT 与项目 data/ 面板（反代理变量洗白）
Layer 1           → 本地 DuckDB / SQLite 已验证缓存
Layer 2–5         → 43 个 MCP 实时接口（OpenAlex 4亿+ / ArXiv / Semantic Scholar / Tushare / yfinance / SEC / FRED / WB / IMF / OECD）
Layer 6 (需显式授权) → --allow-demo / MCP_MOCK_MODE=allow 演示数据（默认 disabled，严禁用于论文）
```

## 4. 6 类因果路由与 63 个计量模块速查

```text
多期/交错政策冲击 → Callaway-Sant'Anna / Sun-Abraham / Borusyak + HonestDiD (modern_did.py)
单一处理单元/少对照 → 合成控制 SCM / 合成双重差分 SDID (synthetic_control.py / synthetic_did.py)
内生解释变量       → 面板 IV-2SLS / LIML / Jackknife IV (iv_panel.py)
动态滞后因变量     → Arellano-Bond / Blundell-Bond 系统 GMM (iv_panel.py)
连续分组跑分断点   → 精确/模糊 RDD + CCT 带宽 + McCrary 检验 (rdd.py)
LLM 文本打分变量   → DSL / PPI++ 人工审计样本统计学去偏 (dsl_ppi_econometrics.py)
```

---

> 完整文档：[论文写作工作流使用指南](https://github.com/csmar432/finai-research/blob/main/%E4%BD%BF%E7%94%A8%E6%8C%87%E5%8D%97.md)（718 行，13 章）
