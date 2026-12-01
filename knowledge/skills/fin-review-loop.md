# fin-review-loop — 对抗性 Review 循环

对草稿进行多轮严格评审，检查实证严谨性、方法正确性、理论贡献和写作质量，直到达到发表标准。

## 功能

### 评审维度

| 维度 | 权重 | 评分范围 |
|------|------|---------|
| 新颖性（Novelty）| 30% | 1-10 |
| 实证严谨性（Rigor）| 30% | 1-10 |
| 文献覆盖（Literature）| 15% | 1-10 |
| 写作清晰度（Clarity）| 15% | 1-10 |
| 学术影响（Impact）| 10% | 1-10 |

### 通过阈值

- 所有维度 ≥ 最低分
- 加权平均 ≥ 7.5
- 最多 4 轮

### 阻断条件

- 新颖性 < 6.0 → 立即停止，建议重做
- 实证严谨性 < 6.0 → 立即停止，必须修复

### Review 类型

| 类型 | 说明 |
|------|------|
| Standard | 标准学术评审 |
| Strict | 更严格的评判标准 |
| Nightmare | 模拟顶刊拒稿理由 |

### 评审模板

- 实证论文模板（DID/IV 重点）
- 中文期刊模板（假说推导、机制检验、政策启示）

## econ-review 顶刊审稿规范与 v0.5 可执行证伪

- **Evidence-Grounded Findings Ledger**（`ReviewFinding`）：严重程度 `fatal` / `major` / `minor`，精确锚点（章节/公式/表列/图号），`verification_status` 核验状态，具体 `recommended_fix` 与 `resolved_when`；**零未核验主张**。
- **Referee Report 与 Editing Comments 严格分离**：实质性方法/识别/推断/经济幅度/外部有效性/机制/复现意见与文字排版编辑意见分栏输出。
- **Prioritized Fix Plan**：`P0 (fatal)` → `P1 (major)` → `P2 (minor & editing)`，由 `scripts/core/llm_reviewer.py` 的 `build_prioritized_fix_plan` 与 `render_referee_report_markdown` 自动渲染（支持 `AER` 与 `经济研究`）。
- **AdversarialReferee**（`scripts/core/adversarial_referee.py`）：8 项可执行计量证伪攻击（事前趋势/HonestDiD、单聚类异常值、安慰剂置换等）。
- **RRWorkbench**（`scripts/core/rr_workbench.py`）：点对点 R&R 回复信（Markdown + LaTeX）。

## 输出

`output/fin-review/REVIEW_REPORT.md` — 包含：
- Referee Report（实质性审稿意见与分维度评分）
- Editing Comments（独立文字与格式意见）
- Findings Ledger（证据锚定问题台账）
- Prioritized Fix Plan（P0/P1/P2 行动计划）
- `RRWorkbench` 点对点回复信包（`output/fin-review/rr_round_*/`）

## 调用方式

```
"review一下我的关税政策论文草稿"
```
