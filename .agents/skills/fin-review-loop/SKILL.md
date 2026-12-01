---
name: fin-review-loop
description: 经济金融论文的对抗性review循环。对草稿进行多轮严格评审，检查实证严谨性、方法正确性、理论贡献和写作质量，给出可操作的修改建议。（AI review 不能替代同行评审，草稿必须经研究者核实后投稿。）
trigger: "review|评审|审稿|检查论文"
version: 1.0.0
created: 2026-06-13
tags: [paper, review, adversarial, quality]
---

# fin-review-loop

经济金融论文的顶刊级对抗性评审与 R&R 闭环工作流。融合 `econ-review` 顶级经济学匿名审稿方法论与 FinAI v0.5 可执行证伪攻击引擎（`AdversarialRefereeAgent`）及回复信工作台（`RRWorkbench`）。（AI review 不能替代同行评审，草稿必须经研究者核实后投稿。）

## econ-review 顶刊审稿核心纪律（强制执行）

1. **先重构后批判（Reconstruct Before Critique）**：先准确重构论文的经济学对象、核心主张、识别假设与证据链，再按实际研究设计激活审计维度，禁止套用机械清单。
2. **六大核心审计维度**：
   - **Identification（识别策略）**：平行趋势/交错 DID 负权重、IV 排他性与弱工具变量、RDD 操纵与带宽、bad-control/collider、同期混淆政策。
   - **Inference（统计推断）**：聚类层级匹配、小聚类野靴带（Wild Cluster Bootstrap）或随机化推断、多重假设检验（Romano-Wolf / FDR）、样本选择与损耗。
   - **Economic Magnitude（经济显著性）**：除 $p$ 值外必须核查处理前均值占比、1-SD 影响、福利/MDE 与基准可比性。
   - **External Validity（外部有效性）**：样本边界、局部估计量（LATE/ATT）外推限制与结论边界校准。
   - **Mechanism（机制严谨性）**：严禁将处理后中介变量作为控制变量放入主回归；核查江艇两步法 $T \to M$、基期调节与竞争性解释排除。
   - **Replication（复现与数据透明）**：数据源溯源、样本筛选流、变量定义、随机种子与 AEA Data Editor 复现包完备度。
3. **证据锚定问题台账（Evidence-Grounded Findings Ledger）与零未核验主张（Zero Unverified Claims）**：
   - 每条发现必须落库为结构化 `ReviewFinding`：`finding_id`、`severity`（`fatal` / `major` / `minor`）、`category`、`anchor`（精确到章节/公式/表列/图号/代码行）、`evidence_type`、`evidence`、`verification_status`（`verified` / `supported` / `partially_supported` / `in_conflict` / `inconclusive_from_text` / `bounded`）、`recommended_fix` 与 `resolved_when`。
   - 严禁编造原文引文、表格数字、DOI 或心算数值差异；无法核验时必须如实标注 `inconclusive_from_text` 或 `bounded`。
4. **审稿意见与文字编辑严格分离（Referee Report vs Editing Comments）**：
   - 实质性科学问题（识别、推断、经济幅度、机制、外部有效性、复现）归入 **Referee Report**；语法、符号一致性、排版与风格微调归入独立的 **Editing Comments**，禁止混排。
5. **分级修改行动计划（Prioritized Fix Plan）**：
   - 按 `P0 (fatal)` → `P1 (major)` → `P2 (minor & editing)` 严格排序，每条附可观测闭环验收条件。

## v0.5 可执行证伪攻击 + R&R 工作台

```python
from scripts.core.llm_reviewer import (
    LLMReviewer,
    ReviewFinding,
    build_prioritized_fix_plan,
    render_referee_report_markdown,
)
from scripts.core.adversarial_referee import AdversarialRefereeAgent
from scripts.core.rr_workbench import (
    attach_adversarial_results,
    parse_llm_reviewer_json,
    write_rr_bundle,
)

# 1. 顶刊匿名审稿（AER / QJE / JFE / 经济研究）+ 结构化 Findings Ledger 与 Markdown 审稿报告
reviewer = LLMReviewer(enable_cache=False)
review = reviewer.review(paper_content=draft_text, venue="AER")  # 或 "经济研究"
report_md = render_referee_report_markdown(review, venue="AER")

# 2. AdversarialReferee: 运行 8 项可执行计量证伪攻击（而非纸上谈兵）
adv_report = AdversarialRefereeAgent().run(df=panel_df, package=empirical_pkg)

# 3. RRWorkbench: 解析审稿意见、挂载可执行证伪结果、导出点对点 R&R 回复信（Markdown + LaTeX）
comments = parse_llm_reviewer_json(review.to_dict())
comments = attach_adversarial_results(comments, adv_report)
write_rr_bundle(comments, output_dir="output/fin-review/rr_round_1/")
```

## 触发条件

- 关键词: `review` `评审` `审稿` `检查论文` `对抗性review` `论文检查`
- Skill语法: `Skill: fin-review-loop`

## 评分维度与权重

| 维度 | 权重 | 通过阈值 |
|------|------|---------|
| 新颖性 (Novelty) | 30% | >= 6.0 |
| 实证严谨性 (Empirical Rigour) | 30% | >= 6.0 |
| 文献覆盖 (Literature Coverage) | 15% | >= 5.0 |
| 写作清晰 (Writing Clarity) | 15% | >= 5.0 |
| 学术影响 (Academic Impact) | 10% | >= 5.0 |

> 其中"写作清晰"维度必须包含 AI 味检测：全文不得出现 AI 典型句式
> （详见 `docs/writing-guide/ANTI_AI_WRITING_GUIDE.md`），
> 结论段必须包含底气要素（具体数字/经济规模/机制描述/对比发现之一）。

## 评审难度级别

- `standard`: 模拟标准学术审稿人
- `strict`: 模拟顶刊审稿人 (JF/JFE 级别)
- `nightmare`: 模拟严苛批评型审稿人 (如被拒稿后的防御性检查)

## 评审难度示例

### standard
- 发现问题时会给出温和建议
- 接受主流方法选择
- 关注核心贡献是否清晰

### strict
- 要求所有实证细节完备
- 质疑识别策略的每一步
- 检查文献是否覆盖最新顶刊

### nightmare
- 预设论文会被拒，准备攻击
- 寻找方法论上的致命缺陷
- 模拟最严格的匿名审稿人

## 停止条件 (立即终止评审并报告用户)

满足以下任一条件时，立即停止评审：
- **新颖性 < 6.0** → 建议重新评估研究定位
- **实证严谨性 < 6.0** → 必须修复实证问题才能继续
- **已达到最大评审轮次 (4轮)**

## 评审流程

### 第一步：解析论文

1. 读取 `output/fin-manuscript/` 下的所有 `.tex` 文件
2. 提取论文结构：Introduction, Literature Review, Data, Methodology, Results, Conclusion
3. 如文件不存在，扫描项目根目录和 `papers/` 目录

### 第二步：诊断性检查

自动运行以下检查：

```
□ 平行趋势检验结果是否存在
□ 稳健性检验 >= 6 种
□ 异质性分析是否包含
□ 机制分析是否包含
□ 参考文献是否包含近3年顶刊论文
□ 变量定义表是否完整
□ 数据来源是否标注
□ 实证方法选择是否合理
```

### 第三步：逐维度评分

对每个维度进行 1-10 分评分，并说明理由：

| 维度 | 评分 | 理由 |
|------|------|------|
| 新颖性 | X | 边际贡献是什么？与现有文献区别？ |
| 实证严谨性 | X | 识别策略是否合理？数据是否可靠？ |
| 文献覆盖 | X | 是否覆盖最新顶刊？经典文献？ |
| 写作清晰 | X | 逻辑是否清晰？论证是否连贯？ |
| 学术影响 | X | 对该领域的潜在影响？引用潜力？ |

### 第四步：生成逐节反馈

为论文每个章节生成具体、可操作的反馈：

```
### Introduction
- 问题: 边际贡献描述不够具体
- 建议: 明确说明与X论文的区别，本文的增量贡献是什么

### Data & Methodology
- 问题: 平行趋势图缺少统计显著性标注
- 建议: 在图中标注pre-treatment各期系数的置信区间

### Results
- 问题: 基准回归系数解读不够严谨
- 建议: 添加经济显著性解释（1个标准差变动对应Y变化X%）
```

### 第五步：识别审稿人攻击点

识别论文中最可能被审稿人攻击的弱点：

```
## 审稿人攻击点
1. [高风险] 审稿人会质疑平行趋势假设——需要pre-trends test p值
2. [中风险] 样本期间选择——为何选择2012-2022年？
3. [低风险] 稳健性检验中未包含安慰剂检验
```

### 第六步：生成修订计划

生成 `REVISION_PLAN.md`，按优先级列出修复项：

```markdown
# 修订计划 — Round N

## 优先级 P0 (必须修复)
1. [实证] 添加平行趋势检验的p值到图中
2. [实证] 补充安慰剂检验

## 优先级 P1 (强烈建议)
1. [写作] 明确边际贡献表述
2. [文献] 补充近3年JF/JFE论文引用

## 优先级 P2 (可选优化)
1. [写作] 优化摘要结构
2. [格式] 检查参考文献格式
```

### 第七步：等待用户确认修订

```
[CHECKPOINT] 评审完成。请确认：
1. 接受修订计划 → 开始修订
2. 修改修订计划 → 告知修改内容
3. 终止评审 → 记录当前状态
```

### 第八步：重复评审

修订完成后，重新运行评审流程。重复直到通过所有阈值或达到停止条件。

## 输出格式

```markdown
# Review Report — Round N

## Overall Score: X/10 (WEIGHTED)

## Dimension Scores
| Dimension | Score | Pass? |
|-----------|-------|-------|
| Novelty | 7.5 | ✅ |
| Rigour | 6.0 | ✅ |
| Literature | 7.0 | ✅ |
| Clarity | 6.5 | ✅ |
| Impact | 7.0 | ✅ |

## Diagnostic Checks
| Check | Status |
|-------|--------|
| Parallel trends test | ✅ |
| Robustness >= 6 types | ✅ |
| Heterogeneity analysis | ✅ |
| Mechanism analysis | ✅ |
| Recent top-journal refs | ✅ |

## Section-by-Section Feedback

### Introduction
- Issue: 边际贡献描述不够具体
- Suggestion: 明确说明与X论文的区别

### Data & Methodology
- Issue: 平行趋势图缺少统计显著性标注
- Suggestion: 在图中标注pre-treatment各期系数的置信区间

## Reviewer Attack Vectors
1. [HIGH RISK] 审稿人会质疑平行趋势假设——需要pre-trends test p-value
2. [MEDIUM RISK] 样本期间选择——为何选择2012-2022年？

## PASS/FAIL/REVISION NEEDED
```

## 输出文件

- `output/fin-review/REVIEW_REPORT_ROUND_N.md` — 本轮评审报告
- `output/fin-review/REVISION_PLAN.md` — 修订计划

## 依赖项

- `scripts/research_framework/modern_did.py` — DID诊断工具
- `scripts/research_framework/robustness_runner.py` — 稳健性检验运行器
- `scripts/journal_template.py` — 期刊格式验证

## 约束

1. 每轮评审必须完整执行所有8个步骤
2. 停止条件满足时必须立即报告，不得继续评审
3. 反馈必须具体、可操作，避免泛泛而谈
4. 攻击点识别必须基于真实审稿人行为模式
5. 修订计划必须标注优先级 (P0/P1/P2)
