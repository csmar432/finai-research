"""LLM-based Academic Paper Reviewer — calibrated against human judgments.

Inspired by AI Scientist's Automated Reviewer (69% balanced accuracy).

Evaluates papers along 6 dimensions:
    1. Methodology Rigor (1-10)
    2. Novelty / Contribution (1-10)
    3. Clarity & Presentation (1-10)
    4. Reproducibility (1-10)
    5. Significance / Impact (1-10)
    6. Overall Recommendation (1-10)

Calibration:
    - Reviewer prompt matches real conference review forms
    - Supports calibration dataset for measuring balanced accuracy
    - Outputs structured JSON for programmatic analysis

Usage:
    reviewer = LLMReviewer()
    review = reviewer.review(paper_content=paper_text, venue="CVPR", language="en")
    print(f"Recommendation: {review.overall_recommendation}")
    print(f"Methodology: {review.scores['methodology_rigor'].score}/10")
"""

from __future__ import annotations

import json
import logging
import re
import sys
import time
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

from scripts.core._bootstrap import bootstrap

bootstrap()

import numpy as np

if TYPE_CHECKING:
    import pandas as pd

logger = logging.getLogger(__name__)

__all__ = [
    "LLMReviewer",
    "ReviewResult",
    "ReviewScore",
    "ReviewFinding",
    "PrioritizedFixItem",
    "CalibrationResult",
    "CalibrationDataset",
    "VENUE_CONFIGS",
    "build_prioritized_fix_plan",
    "render_referee_report_markdown",
    "run_adversarial_falsification",
]

# ─── Venue Configurations ────────────────────────────────────────────────────


VENUE_CONFIGS: dict[str, dict[str, Any]] = {
    # ── ML/AI ──────────────────────────────────────────────────────────────
    "CVPR": {
        "name": "CVPR",
        "threshold_accept": 7.0,
        "threshold_borderline": 5.0,
        "domain": "Computer Vision",
        "focus": "novel methods, empirical evaluation",
        "language": "en",
    },
    "NeurIPS": {
        "name": "NeurIPS",
        "threshold_accept": 7.0,
        "threshold_borderline": 5.0,
        "domain": "Machine Learning",
        "focus": "theoretical depth, empirical rigor",
        "language": "en",
    },
    "ICLR": {
        "name": "ICLR",
        "threshold_accept": 7.0,
        "threshold_borderline": 5.0,
        "domain": "ML/AI",
        "focus": "clarity, significance, reproducibility",
        "language": "en",
    },
    "ACL": {
        "name": "ACL",
        "threshold_accept": 7.0,
        "threshold_borderline": 5.0,
        "domain": "NLP",
        "focus": "linguistic insight, empirical evaluation",
        "language": "en",
    },
    "EMNLP": {
        "name": "EMNLP",
        "threshold_accept": 7.0,
        "threshold_borderline": 5.0,
        "domain": "NLP",
        "focus": "empirical evidence, scientific rigor",
        "language": "en",
    },
    # ── Top Economics & Finance Journals ─────────────────────────────────────
    "AER": {
        "name": "American Economic Review",
        "threshold_accept": 7.5,
        "threshold_borderline": 5.5,
        "domain": "Economics",
        "focus": "causal identification, economic magnitude, mechanism rigor, falsification, AEA data/code transparency",
        "language": "en",
        "rubric": "econ_en",
    },
    "QJE": {
        "name": "Quarterly Journal of Economics",
        "threshold_accept": 7.5,
        "threshold_borderline": 5.5,
        "domain": "Economics",
        "focus": "first-order economic question, sharp causal identification, economic magnitude, mechanism clarity",
        "language": "en",
        "rubric": "econ_en",
    },
    "JPE": {
        "name": "Journal of Political Economy",
        "threshold_accept": 7.5,
        "threshold_borderline": 5.5,
        "domain": "Economics",
        "focus": "economic theory-empirics integration, identification rigor, welfare/magnitude analysis",
        "language": "en",
        "rubric": "econ_en",
    },
    "Econometrica": {
        "name": "Econometrica",
        "threshold_accept": 7.5,
        "threshold_borderline": 5.5,
        "domain": "Econometrics and Economic Theory",
        "focus": "formal identification, econometric theory rigor, finite-sample inference, empirical validation",
        "language": "en",
        "rubric": "econ_en",
    },
    "JF": {
        "name": "Journal of Finance",
        "threshold_accept": 7.5,
        "threshold_borderline": 5.5,
        "domain": "Finance",
        "focus": "asset pricing or corporate finance contribution, causal identification, economic significance, robustness",
        "language": "en",
        "rubric": "econ_en",
    },
    "JFE": {
        "name": "Journal of Financial Economics",
        "threshold_accept": 7.0,
        "threshold_borderline": 5.0,
        "domain": "Finance",
        "focus": "economic intuition, identification strategy, economic magnitude, robustness",
        "language": "en",
        "rubric": "econ_en",
    },
    "RFS": {
        "name": "Review of Financial Studies",
        "threshold_accept": 7.0,
        "threshold_borderline": 5.0,
        "domain": "Finance",
        "focus": "theoretical contribution, identification, sample quality, mechanism tests",
        "language": "en",
        "rubric": "econ_en",
    },
    # ── Chinese Economics & Finance Journals ─────────────────────────────────
    "经济研究": {
        "name": "经济研究",
        "threshold_accept": 7.0,
        "threshold_borderline": 5.0,
        "domain": "经济学",
        "focus": "中国问题与理论创新、因果识别策略、经济显著性、机制检验与稳健性",
        "language": "zh",
        "rubric": "econ_zh",
    },
    "管理世界": {
        "name": "管理世界",
        "threshold_accept": 7.0,
        "threshold_borderline": 5.0,
        "domain": "管理学",
        "focus": "理论贡献、政策与实践意义、识别规范、机制与稳健性",
        "language": "zh",
        "rubric": "econ_zh",
    },
    "金融研究": {
        "name": "金融研究",
        "threshold_accept": 7.0,
        "threshold_borderline": 5.0,
        "domain": "金融学",
        "focus": "实证规范、金融学边际贡献、内生性处理、机制与稳健性检验",
        "language": "zh",
        "rubric": "econ_zh",
    },
    # ── Generic fallback ─────────────────────────────────────────────────────
    "ML": {
        "name": "Machine Learning",
        "threshold_accept": 7.0,
        "threshold_borderline": 5.0,
        "domain": "ML/AI",
        "focus": "novelty, rigor, reproducibility",
        "language": "en",
    },
}

# ─── Review Prompts ─────────────────────────────────────────────────────────


_REVIEWER_PROMPT_EN = """You are a {venue_name} program committee member reviewing paper #{paper_number}.

TASK: Provide a rigorous, fair, and constructive review.

PAPER TO REVIEW:
---
{paper_content}
---

SCORING INSTRUCTIONS:
Rate each dimension from 1 (very poor) to 10 (exceptional). Be critical but constructive.

DIMENSIONS:
1. Methodology Rigor (1-10): Are the methods technically sound? Correct? Appropriate for the research question? Is the identification strategy valid?
2. Novelty / Contribution (1-10): What is the original contribution? How much does it advance the field? Is it a genuine advance over prior work?
3. Clarity & Presentation (1-10): Is the paper well-written, well-organized, and easy to follow? Are figures and tables informative?
4. Reproducibility (1-10): Are sufficient details provided (code, data, hyperparameters) to reproduce the results?
5. Significance / Impact (1-10): How impactful are the findings for the {domain} community? Will it influence future research or practice?
6. Overall (1-10): Taking all factors into account, your overall recommendation score.

RECOMMENDATION THRESHOLDS:
- 9-10: Strong Accept (top 10% of submissions — publish as-is or minor fixes)
- 7-8: Accept (solid contribution, clearly above acceptance bar)
- 5-6: Borderline (interesting but needs significant revisions)
- 3-4: Reject (serious flaws or limited contribution)
- 1-2: Strong Reject (fundamentally flawed)

IMPORTANT GUIDELINES:
- Focus on the research quality, not surface-level writing issues
- Consider the expected bar for {venue_name}: {focus}
- Look for: sound methodology, genuine novelty, adequate experiments, proper baselines
- Check: Are claims supported by evidence? Are comparisons to baselines fair?
- DEDUCTION CRITERIA: missing ablation studies, unfair comparisons, unclear experiments,
  lack of statistical significance, missing robustness checks

OUTPUT FORMAT: Return ONLY a valid JSON object (no markdown, no explanation outside JSON):
{{
  "scores": {{
    "methodology_rigor": {{"score": 7.0, "confidence": 0.85, "reasoning": "1-2 sentences"}},
    "novelty": {{"score": 6.5, "confidence": 0.80, "reasoning": "1-2 sentences"}},
    "clarity": {{"score": 7.5, "confidence": 0.90, "reasoning": "1-2 sentences"}},
    "reproducibility": {{"score": 6.0, "confidence": 0.75, "reasoning": "1-2 sentences"}},
    "significance": {{"score": 7.0, "confidence": 0.82, "reasoning": "1-2 sentences"}},
    "overall": {{"score": 7.0, "confidence": 0.88, "reasoning": "1-2 sentences"}}
  }},
  "overall_recommendation": "Accept",
  "summary": "3-5 sentence summary of the paper's strengths and weaknesses",
  "strengths": ["strength 1", "strength 2", "strength 3"],
  "weaknesses": ["weakness 1", "weakness 2", "weakness 3"],
  "detailed_feedback": "Full review text, 2-3 paragraphs",
  "confidence": 0.85,
  "metadata": {{"venue": "{venue_name}", "paper_number": {paper_number}}}
}}
"""

_REVIEWER_PROMPT_ZH = """你是{venue_name}的程序委员会审稿人，审阅第 {paper_number} 篇论文。

任务：对论文进行严格、公正、建设性的评审。

待审评论文:
---
{paper_content}
---

评分标准（1-10分）:
1. 方法论严谨性 (1-10): 方法是否技术严谨？识别策略是否有效？
2. 创新性与贡献 (1-10): 原创贡献是什么？对领域有多大推进？
3. 表达清晰度 (1-10): 论文写作是否清晰、组织是否合理？
4. 可复现性 (1-10): 是否提供了足够细节（代码、数据、超参数）？
5. 学术意义与影响 (1-10): 研究发现对{domain}领域的意义？
6. 综合评分 (1-10): 综合所有因素的整体评分

推荐等级:
- 9-10: 强烈接收（top 10%）
- 7-8: 接收（明显超过接收标准）
- 5-6: 边缘（有趣但需要重大修改）
- 3-4: 拒绝（有严重缺陷或贡献有限）
- 1-2: 强烈拒绝（根本性缺陷）

输出格式（仅返回JSON，无其他内容）:
{{
  "scores": {{
    "methodology_rigor": {{"score": 7.0, "confidence": 0.85, "reasoning": "1-2句话说明"}},
    "novelty": {{"score": 6.5, "confidence": 0.80, "reasoning": "1-2句话说明"}},
    "clarity": {{"score": 7.5, "confidence": 0.90, "reasoning": "1-2句话说明"}},
    "reproducibility": {{"score": 6.0, "confidence": 0.75, "reasoning": "1-2句话说明"}},
    "significance": {{"score": 7.0, "confidence": 0.82, "reasoning": "1-2句话说明"}},
    "overall": {{"score": 7.0, "confidence": 0.88, "reasoning": "1-2句话说明"}}
  }},
  "overall_recommendation": "接收",
  "summary": "3-5句话总结论文的优缺点",
  "strengths": ["优点1", "优点2", "优点3"],
  "weaknesses": ["缺点1", "缺点2", "缺点3"],
  "detailed_feedback": "详细评审意见，2-3段",
  "confidence": 0.85,
  "metadata": {{"venue": "{venue_name}", "paper_number": {paper_number}, "language": "zh"}}
}}
"""

_REVIEWER_PROMPT_ECON_EN = """You are an anonymous referee for {venue_name} evaluating manuscript #{paper_number}.

TASK: Write a rigorous, constructive, top-journal economics/finance referee report.

MANUSCRIPT TO REVIEW:
---
{paper_content}
---

ECONOMICS & FINANCE REFEREE RUBRIC (rate each dimension 1-10):
1. Methodology Rigor (1-10) — Identification & Threats:
   - Is the causal identification strategy (DID / staggered DID, IV, RDD, structural model) credible?
   - Are key identifying assumptions tested (joint pre-trend F-test, pre-trend power / HonestDiD sensitivity, IV exclusion restriction and first-stage F-stat, RDD density/bandwidth checks, Oster coefficient stability)?
   - Are standard errors clustered at the appropriate level (with wild cluster bootstrap or randomization inference when treated clusters are few)?
2. Novelty / Contribution (1-10) — Marginal Economic Contribution:
   - Does the paper answer a first-order question in {domain} and clearly advance prior literature?
   - Are claims strictly bounded by what the empirical design identifies?
3. Clarity & Presentation (1-10) — Economic Magnitude vs. Statistical Significance:
   - Beyond p-values, does the paper interpret economic magnitude (% of pre-treatment mean, 1-SD impact, welfare/MDE)?
   - Are mechanism tests and heterogeneity analyses theoretically grounded, free of post-treatment bad controls (e.g., two-step T->M or baseline moderation rather than endogenous M in Y), and adjusted for multiple hypothesis testing (Romano-Wolf / FDR) where appropriate?
4. Reproducibility (1-10) — Replication & Data Transparency:
   - Does the manuscript meet AEA Data & Code Availability standards: clear data provenance, sample construction/attrition flow, variable definitions, software/seed documentation, and replication package readiness?
5. Significance / Impact (1-10) — Robustness, Falsification & Policy/Field Impact:
   - Are falsification and robustness exercises thorough (in-time/in-space placebo tests, heterogeneity-robust staggered DID estimators such as Sun-Abraham / Callaway-Sant'Anna / BJS imputation / stacked DID, alternative outcomes and sample windows)?
   - How important are the findings for {domain} scholarship and policy?
6. Overall (1-10): Your overall editorial assessment for {venue_name}.

EDITORIAL RECOMMENDATION SCALE:
- 9-10: Strong Accept (clear top-journal publication, minor editorial polish only)
- 7-8: Accept (solid top-journal contribution, ready or minor revision)
- 5-6: Borderline (promising, requires major revision / Revise and Resubmit)
- 3-4: Reject (serious identification, magnitude, or contribution flaws)
- 1-2: Strong Reject (fundamentally flawed identification or unsupported claims)

IMPORTANT REFEREE STANDARDS FOR {venue_name} ({focus}):
- Distinguish sharply between causal identification and mere correlation.
- Penalize: unaddressed pre-trends, negative-weight TWFE in staggered settings without heterogeneity-robust estimators, unclustered SEs, bad-control mediation, missing economic magnitude, selective reporting, or opaque data construction.
- EVIDENCE-GROUNDED FINDINGS LEDGER & ZERO UNVERIFIED CLAIMS:
  * Anchor every substantive finding to an exact section, equation, table, or figure (never invent quotes, table cells, or DOIs).
  * Classify severity conservatively: `fatal` (can invalidate or make uninterpretable a central claim), `major` (can change a headline conclusion/interpretation but has a feasible repair), or `minor` (noncentral reporting/disclosure/exposition issue).
  * Separate substantive referee findings (`findings`) from mechanical/copyediting/notation comments (`editing_comments`).
  * Record explicit `verification_status` (`verified`, `supported`, `partially_supported`, `in_conflict`, `inconclusive_from_text`, `bounded`) and provide a concrete, proportionate `recommended_fix` plus an observable `resolved_when` criterion.

OUTPUT FORMAT: Return ONLY a valid JSON object (no markdown, no explanation outside JSON):
{{
  "scores": {{
    "methodology_rigor": {{"score": 7.0, "confidence": 0.85, "reasoning": "1-2 sentences on identification & threats"}},
    "novelty": {{"score": 6.5, "confidence": 0.80, "reasoning": "1-2 sentences on economic contribution"}},
    "clarity": {{"score": 7.5, "confidence": 0.90, "reasoning": "1-2 sentences on economic magnitude, mechanisms & exposition"}},
    "reproducibility": {{"score": 6.5, "confidence": 0.80, "reasoning": "1-2 sentences on data provenance & AEA replication readiness"}},
    "significance": {{"score": 7.0, "confidence": 0.82, "reasoning": "1-2 sentences on robustness, falsification & impact"}},
    "overall": {{"score": 7.0, "confidence": 0.88, "reasoning": "1-2 sentences overall editorial judgment"}}
  }},
  "overall_recommendation": "Accept",
  "summary": "3-5 sentence referee summary covering research question, identification, main magnitude, and key reservation",
  "strengths": ["strength 1", "strength 2", "strength 3"],
  "weaknesses": ["major comment 1", "major comment 2", "minor comment 1"],
  "detailed_feedback": "Structured referee report: (1) Identification & Threats, (2) Economic Magnitude & Inference, (3) Mechanism & Heterogeneity Rigor, (4) External Validity & Robustness/Falsification, (5) Data & Replication Transparency.",
  "findings": [
    {{
      "finding_id": "F1",
      "severity": "major",
      "category": "identification",
      "title": "Consequence-centered one-line diagnosis",
      "anchor": "Table 2, Col. (3) / Eq. (1)",
      "evidence_type": "table_cell",
      "evidence": "Exact quote or unquoted reviewer observation grounded in the manuscript",
      "concern": "What the current evidence establishes, where it stops, and how that changes the claim",
      "verification_status": "verified",
      "recommended_fix": "Minimum proportionate repair (plus one decisive check if broader claim is retained)",
      "resolved_when": "Observable condition that closes this finding"
    }}
  ],
  "editing_comments": [
    {{
      "finding_id": "E1",
      "severity": "minor",
      "category": "editing",
      "title": "Mechanical notation or copyediting issue",
      "anchor": "Section 3.2, para. 2",
      "evidence_type": "quote",
      "evidence": "Short verbatim excerpt or notation inconsistency",
      "concern": "Why the notation/exposition is ambiguous",
      "verification_status": "verified",
      "recommended_fix": "Exact replacement or notation alignment",
      "resolved_when": "Notation matches Table 1 and Eq. (1)"
    }}
  ],
  "confidence": 0.85,
  "metadata": {{"venue": "{venue_name}", "paper_number": {paper_number}, "rubric": "econ_en"}}
}}
"""

_REVIEWER_PROMPT_ECON_ZH = """你是《{venue_name}》的匿名审稿专家，正在审阅第 {paper_number} 号匿名投稿。

任务：按照国内经济学与金融学顶级期刊标准，撰写严谨、客观、建设性的匿名审稿意见。

待审稿件内容：
---
{paper_content}
---

经济学/金融学匿名审稿评分维度（1-10分）：
1. 方法论严谨性 (1-10) —— 识别策略与内生性威胁：
   - 因果识别策略是否可信（双重差分/交错DID的平行趋势联合检验与事前趋势敏感性分析、工具变量的排他性约束与弱工具变量 F 检验、断点回归操纵检验、遗漏变量偏误与 Oster 系数稳定性检验）？
   - 标准误是否在合理层级聚类（如企业或城市层面；当处理组聚类数较少时是否采用野靴带 Wild Cluster Bootstrap 或随机化推断）？
2. 创新性与贡献 (1-10) —— 理论创新与边际贡献：
   - 选题是否紧扣{domain}领域重要理论或中国现实问题？边际贡献是否清晰界定？结论表述是否严守实证结果边界？
3. 表达清晰度 (1-10) —— 经济显著性、机制与异质性严谨性：
   - 除统计显著性外，是否充分讨论经济幅度（占处理前均值百分比、标准差变动影响、最小可检测效应 MDE）？
   - 机制检验是否避免将受处理影响的机制变量直接放入主回归造成的“坏控制”偏误（如优先采用江艇两步法 T->M 或事前基期调节效应），机制渠道是否独立于控制变量？异质性分组是否有理论依据并注意多重假设检验（Romano-Wolf / FDR）？
4. 可复现性 (1-10) —— 数据透明度与复现规范：
   - 数据来源（如 CSMAR、Wind、统计年鉴等）、样本筛选与剔除流程、核心变量构造与缩尾处理是否透明？是否具备完整的复现包与随机种子说明？
5. 学术意义与影响 (1-10) —— 稳健性、证伪检验与政策启示：
   - 稳健性与证伪检验是否扎实（时间/空间/随机置换安慰剂检验、交错DID异质稳健估计量如 Sun-Abraham / Callaway-Sant'Anna / BJS 插补法 / Stacked DID、替换核心变量与样本窗口）？
6. 综合评分 (1-10)：结合《{venue_name}》定位（{focus}）给出的总体评价。

审稿结论建议等级：
- 9-10: 强烈接收（可直接录用或仅需文字微调）
- 7-8: 接收（达到期刊录用标准，小修后可发表）
- 5-6: 边缘（选题有价值但存在识别/机制/稳健性短板，建议大修或修改后再审）
- 3-4: 拒绝（存在严重识别缺陷、机制逻辑断裂或边际贡献不足）
- 1-2: 强烈拒绝（存在根本性方法错误或结论缺乏证据支撑）

重要审稿纪律：
- 严格区分因果识别与相关关系；重点核查平行趋势、交错DID负权重、坏控制中介检验、遗漏经济显著性、外部有效性边界以及数据口径不透明等问题。
- 证据锚定台账与零未核验主张：
  * 每条实质性意见必须锚定具体章节、公式或图表位置（严禁编造原文引文、表格数值或 DOI）。
  * 严重程度保守分级：`fatal`（足以否定核心因果结论的致命缺陷）、`major`（显著影响核心结论但存在可行修复路径）、`minor`（非核心披露/表述/规范问题）。
  * 严格分离实质性审稿意见（`findings`）与文字/符号/排版编辑意见（`editing_comments`）。
  * 明确标注 `verification_status`（`verified`/`supported`/`partially_supported`/`in_conflict`/`inconclusive_from_text`/`bounded`），并给出比例适当的 `recommended_fix` 与可观测验收条件 `resolved_when`。

输出格式（仅返回合法 JSON，不要附加 Markdown 代码块或任何额外说明）：
{{
  "scores": {{
    "methodology_rigor": {{"score": 7.0, "confidence": 0.85, "reasoning": "1-2句话评述识别策略、内生性威胁与标准误推断"}},
    "novelty": {{"score": 6.5, "confidence": 0.80, "reasoning": "1-2句话评述边际贡献与理论价值"}},
    "clarity": {{"score": 7.5, "confidence": 0.90, "reasoning": "1-2句话评述经济显著性、机制检验与行文规范"}},
    "reproducibility": {{"score": 6.5, "confidence": 0.80, "reasoning": "1-2句话评述数据来源、样本流程与可复现性"}},
    "significance": {{"score": 7.0, "confidence": 0.82, "reasoning": "1-2句话评述稳健性、证伪检验与政策启示"}},
    "overall": {{"score": 7.0, "confidence": 0.88, "reasoning": "1-2句话综合审稿结论"}}
  }},
  "overall_recommendation": "接收",
  "summary": "3-5句话概括本文研究问题、识别策略、主要发现及核心修改建议",
  "strengths": ["主要优点1", "主要优点2", "主要优点3"],
  "weaknesses": ["主要修改意见1", "主要修改意见2", "次要意见1"],
  "detailed_feedback": "分点撰写匿名审稿意见：（一）识别策略与内生性威胁；（二）经济显著性与统计推断；（三）机制检验与异质性分析；（四）稳健性、证伪检验与外部有效性；（五）数据透明度与复现规范。",
  "findings": [
    {{
      "finding_id": "F1",
      "severity": "major",
      "category": "identification",
      "title": "直指后果的一句话问题诊断",
      "anchor": "表2第(3)列 / 式(1)",
      "evidence_type": "table_cell",
      "evidence": "锚定稿件的原文摘录或审稿人核查记录",
      "concern": "现有证据支持到何处、逻辑缺口在哪、对核心结论的具体影响",
      "verification_status": "verified",
      "recommended_fix": "最小充分修复方案（若保留更强主张则给出决定性检验）",
      "resolved_when": "可观测的闭环验收标准"
    }}
  ],
  "editing_comments": [
    {{
      "finding_id": "E1",
      "severity": "minor",
      "category": "editing",
      "title": "符号口径或文字规范微调",
      "anchor": "第三节第2段",
      "evidence_type": "quote",
      "evidence": "原文表述或符号不一致处",
      "concern": "容易引发读者误读之处",
      "verification_status": "verified",
      "recommended_fix": "精确修改建议",
      "resolved_when": "正文符号与表1及式(1)完全一致"
    }}
  ],
  "confidence": 0.85,
  "metadata": {{"venue": "{venue_name}", "paper_number": {paper_number}, "language": "zh", "rubric": "econ_zh"}}
}}
"""

# ─── Data Classes ─────────────────────────────────────────────────────────────

_SEVERITY_ALIASES: dict[str, str] = {
    "fatal": "fatal",
    "critical": "fatal",
    "blocker": "fatal",
    "dispositive": "fatal",
    "p0": "fatal",
    "major": "major",
    "high": "major",
    "p1": "major",
    "minor": "minor",
    "low": "minor",
    "info": "minor",
    "editorial": "minor",
    "p2": "minor",
}

_SEVERITY_ORDER: dict[str, int] = {"fatal": 0, "major": 1, "minor": 2}
_SEVERITY_TO_PRIORITY: dict[str, str] = {"fatal": "P0", "major": "P1", "minor": "P2"}

_VALID_VERIFICATION_STATUSES: frozenset[str] = frozenset(
    {
        "verified",
        "supported",
        "partially_supported",
        "in_conflict",
        "inconclusive_from_text",
        "bounded",
        "unverified",
    }
)


def _normalize_severity(raw: Any, default: str = "major") -> str:
    text = str(raw or "").strip().lower()
    return _SEVERITY_ALIASES.get(text, default)


def _normalize_verification_status(raw: Any, default: str = "verified") -> str:
    text = str(raw or "").strip().lower()
    return text if text in _VALID_VERIFICATION_STATUSES else default


@dataclass
class ReviewFinding:
    """Evidence-grounded referee finding (inspired by econ-review Findings Ledger)."""

    finding_id: str
    severity: str = "major"
    category: str = "identification"
    anchor: str = ""
    verification_status: str = "verified"
    recommended_fix: str = ""
    title: str = ""
    evidence_type: str = "quote"
    evidence: str = ""
    concern: str = ""
    resolved_when: str = ""
    channel: str = "substantive"

    def __post_init__(self) -> None:
        self.severity = _normalize_severity(self.severity, default="major")
        self.verification_status = _normalize_verification_status(
            self.verification_status, default="verified"
        )
        ch = str(self.channel or "substantive").strip().lower()
        self.channel = "editing" if ch == "editing" or self.category.lower() == "editing" else "substantive"

    @property
    def priority_tier(self) -> str:
        return _SEVERITY_TO_PRIORITY.get(self.severity, "P1")

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(
        cls,
        data: Mapping[str, Any],
        *,
        default_id: str = "F1",
        default_channel: str = "substantive",
    ) -> ReviewFinding:
        return cls(
            finding_id=str(data.get("finding_id") or data.get("id") or default_id),
            severity=_normalize_severity(data.get("severity"), default="major"),
            category=str(data.get("category") or ("editing" if default_channel == "editing" else "identification")),
            anchor=str(data.get("anchor") or data.get("location") or ""),
            verification_status=_normalize_verification_status(
                data.get("verification_status"), default="verified"
            ),
            recommended_fix=str(
                data.get("recommended_fix") or data.get("fix") or data.get("suggestion") or ""
            ),
            title=str(data.get("title") or data.get("issue") or ""),
            evidence_type=str(data.get("evidence_type") or "quote"),
            evidence=str(data.get("evidence") or data.get("relevant_text") or ""),
            concern=str(data.get("concern") or ""),
            resolved_when=str(data.get("resolved_when") or ""),
            channel=str(data.get("channel") or default_channel),
        )


@dataclass
class PrioritizedFixItem:
    """Single actionable item in a severity-ordered Prioritized Fix Plan (P0/P1/P2)."""

    priority: str
    finding_id: str
    severity: str
    category: str
    anchor: str
    action: str
    resolved_when: str = ""
    channel: str = "substantive"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PrioritizedFixItem:
        sev = _normalize_severity(data.get("severity"), default="major")
        prio = str(data.get("priority") or _SEVERITY_TO_PRIORITY.get(sev, "P1")).upper()
        if prio not in ("P0", "P1", "P2"):
            prio = _SEVERITY_TO_PRIORITY.get(sev, "P1")
        return cls(
            priority=prio,
            finding_id=str(data.get("finding_id") or ""),
            severity=sev,
            category=str(data.get("category") or "identification"),
            anchor=str(data.get("anchor") or ""),
            action=str(data.get("action") or data.get("recommended_fix") or ""),
            resolved_when=str(data.get("resolved_when") or ""),
            channel=str(data.get("channel") or "substantive"),
        )


def build_prioritized_fix_plan(
    findings: Sequence[ReviewFinding],
    editing_comments: Sequence[ReviewFinding] = (),
) -> list[PrioritizedFixItem]:
    """Build a deterministic P0/P1/P2 fix plan ordered by severity then channel."""
    indexed: list[tuple[int, int, int, ReviewFinding]] = []
    combined = list(findings) + list(editing_comments)
    for idx, item in enumerate(combined):
        sev_rank = _SEVERITY_ORDER.get(item.severity, 1)
        ch_rank = 0 if item.channel == "substantive" else 1
        indexed.append((sev_rank, ch_rank, idx, item))
    indexed.sort(key=lambda row: (row[0], row[1], row[2]))

    plan: list[PrioritizedFixItem] = []
    for _, _, _, item in indexed:
        action = item.recommended_fix or item.title or item.concern or "Address finding and document revision."
        plan.append(
            PrioritizedFixItem(
                priority=item.priority_tier,
                finding_id=item.finding_id,
                severity=item.severity,
                category=item.category,
                anchor=item.anchor,
                action=action,
                resolved_when=item.resolved_when,
                channel=item.channel,
            )
        )
    return plan


@dataclass
class ReviewScore:
    score: float
    confidence: float
    reasoning: str

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class ReviewResult:
    scores: dict[str, ReviewScore]
    overall_score: float
    overall_recommendation: str
    summary: str
    strengths: list[str]
    weaknesses: list[str]
    detailed_feedback: str
    confidence: float
    metadata: dict[str, Any] = field(default_factory=dict)
    findings: list[ReviewFinding] = field(default_factory=list)
    editing_comments: list[ReviewFinding] = field(default_factory=list)
    prioritized_fix_plan: list[PrioritizedFixItem] = field(default_factory=list)

    def __post_init__(self) -> None:
        if (self.findings or self.editing_comments) and not self.prioritized_fix_plan:
            self.prioritized_fix_plan = build_prioritized_fix_plan(
                self.findings, self.editing_comments
            )

    def to_dict(self) -> dict:
        return {
            "scores": {k: v.to_dict() for k, v in self.scores.items()},
            "overall_score": self.overall_score,
            "overall_recommendation": self.overall_recommendation,
            "summary": self.summary,
            "strengths": self.strengths,
            "weaknesses": self.weaknesses,
            "detailed_feedback": self.detailed_feedback,
            "confidence": self.confidence,
            "metadata": self.metadata,
            "findings": [f.to_dict() for f in self.findings],
            "editing_comments": [e.to_dict() for e in self.editing_comments],
            "prioritized_fix_plan": [p.to_dict() for p in self.prioritized_fix_plan],
        }

    def render_markdown(
        self,
        *,
        venue: str | None = None,
        language: str | None = None,
        include_editing_comments: bool = True,
    ) -> str:
        """Render a clean Markdown referee report with Findings Ledger & Fix Plan."""
        return render_referee_report_markdown(
            self,
            venue=venue,
            language=language,
            include_editing_comments=include_editing_comments,
        )

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2)

    # Schema: required fields, valid ranges, allowed values
    REQUIRED_FIELDS = ["scores", "overall_recommendation"]
    VALID_RECOMMENDATIONS = {
        "Strong Accept", "Accept", "Borderline", "Weak Accept",
        "Reject", "Strong Reject",
        "Revise and Resubmit", "Major Revision", "Minor Revision",
        # Chinese equivalents
        "强烈接收", "接收", "边缘", "弱接收", "拒绝", "强烈拒绝",
        "修改后再审", "大修", "小修", "退修",
    }
    SCORE_MIN = 1.0
    SCORE_MAX = 10.0
    CONFIDENCE_MIN = 0.0
    CONFIDENCE_MAX = 1.0
    DIMENSION_KEYS = ["methodology_rigor", "novelty", "clarity",
                      "reproducibility", "significance", "overall"]

    def _validate_score(self, value: float, dim: str) -> tuple[float, list[str]]:
        """Clamp score to [1,10] and collect warnings."""
        warnings = []
        if value < self.SCORE_MIN:
            warnings.append(f"{dim}: {value:.2f} < {self.SCORE_MIN}, clamped")
            value = self.SCORE_MIN
        elif value > self.SCORE_MAX:
            warnings.append(f"{dim}: {value:.2f} > {self.SCORE_MAX}, clamped")
            value = self.SCORE_MAX
        return value, warnings

    def _validate_confidence(self, value: float) -> tuple[float, list[str]]:
        """Clamp confidence to [0,1] and collect warnings."""
        warnings = []
        if value < self.CONFIDENCE_MIN:
            warnings.append(f"confidence {value:.2f} < 0, clamped")
            value = self.CONFIDENCE_MIN
        elif value > self.CONFIDENCE_MAX:
            warnings.append(f"confidence {value:.2f} > 1, clamped")
            value = self.CONFIDENCE_MAX
        return value, warnings

    @classmethod
    def from_llm_response(cls, raw_text: str) -> ReviewResult:
        """Parse LLM's text output into structured ReviewResult with schema validation."""
        validation_warnings: list[str] = []

        # ── JSON extraction ────────────────────────────────────────────────────
        raw_text = raw_text.strip()

        json_match = re.search(r"```(?:json)?\s*(.*?)\s*```", raw_text, re.DOTALL)
        if json_match:
            raw_text = json_match.group(1)

        json_start = raw_text.find("{")
        json_end = raw_text.rfind("}") + 1
        if json_start != -1 and json_end > json_start:
            raw_text = raw_text[json_start:json_end]

        # ── JSON parse ────────────────────────────────────────────────────────────
        try:
            data = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            logger.warning(f"Failed to parse LLM review JSON: {exc}")
            return cls(
                scores={
                    k: ReviewScore(score=0.0, confidence=0.0, reasoning="Parse failed")
                    for k in cls.DIMENSION_KEYS
                },
                overall_score=0.0,
                overall_recommendation="Unknown (parse failed)",
                summary=raw_text[:500],
                strengths=[],
                weaknesses=["Failed to parse LLM response as JSON"],
                detailed_feedback=raw_text,
                confidence=0.0,
                metadata={"parse_error": str(exc)},
            )

        # ── Schema validation ──────────────────────────────────────────────────
        instance = cls.__new__(cls)

        # Required fields
        for field in cls.REQUIRED_FIELDS:
            if field not in data:
                validation_warnings.append(f"Missing required field: {field}")

        # Overall recommendation
        rec = data.get("overall_recommendation", "")
        if rec and rec not in cls.VALID_RECOMMENDATIONS:
            validation_warnings.append(
                f"Unrecognized recommendation '{rec}', expected one of {cls.VALID_RECOMMENDATIONS}"
            )

        # ── Parse scores ────────────────────────────────────────────────────────
        parsed_scores = {}
        raw_scores = data.get("scores", {})
        for dim in cls.DIMENSION_KEYS:
            s = raw_scores.get(dim, {})
            if isinstance(s, dict):
                score_val = float(s.get("score", 0.0))
                conf_val = float(s.get("confidence", 0.0))
                score_val, score_warnings = instance._validate_score(score_val, dim)
                conf_val, conf_warnings = instance._validate_confidence(conf_val)
                validation_warnings.extend(score_warnings)
                validation_warnings.extend(conf_warnings)
                parsed_scores[dim] = ReviewScore(
                    score=score_val,
                    confidence=conf_val,
                    reasoning=str(s.get("reasoning", "")),
                )
            elif isinstance(s, (int, float)):
                score_val, score_warnings = instance._validate_score(float(s), dim)
                validation_warnings.extend(score_warnings)
                parsed_scores[dim] = ReviewScore(
                    score=score_val, confidence=0.5, reasoning=""
                )
            else:
                parsed_scores[dim] = ReviewScore(
                    score=0.0, confidence=0.0, reasoning="Missing"
                )
                validation_warnings.append(f"Missing score for dimension: {dim}")

        # Clamp overall_score
        overall_score = float(data.get("overall_score", data.get("overall", {}).get("score", 0.0)))
        os_warnings = instance._validate_score(overall_score, "overall_score")
        overall_score = os_warnings[0]
        validation_warnings.extend(os_warnings[1])

        # Clamp confidence
        conf = float(data.get("confidence", 0.5))
        conf, conf_w = instance._validate_confidence(conf)
        validation_warnings.extend(conf_w)

        metadata = dict(data.get("metadata", {}))
        if validation_warnings:
            metadata["validation_warnings"] = validation_warnings

        raw_findings = data.get("findings") or []
        parsed_findings: list[ReviewFinding] = []
        if isinstance(raw_findings, list):
            for idx, item in enumerate(raw_findings, start=1):
                if isinstance(item, Mapping):
                    parsed_findings.append(
                        ReviewFinding.from_dict(
                            item,
                            default_id=f"F{idx}",
                            default_channel="substantive",
                        )
                    )

        raw_editing = data.get("editing_comments") or []
        parsed_editing: list[ReviewFinding] = []
        if isinstance(raw_editing, list):
            for idx, item in enumerate(raw_editing, start=1):
                if isinstance(item, Mapping):
                    parsed_editing.append(
                        ReviewFinding.from_dict(
                            item,
                            default_id=f"E{idx}",
                            default_channel="editing",
                        )
                    )

        raw_plan = data.get("prioritized_fix_plan") or []
        parsed_plan: list[PrioritizedFixItem] = []
        if isinstance(raw_plan, list) and raw_plan:
            for item in raw_plan:
                if isinstance(item, Mapping):
                    parsed_plan.append(PrioritizedFixItem.from_dict(item))
        elif parsed_findings or parsed_editing:
            parsed_plan = build_prioritized_fix_plan(parsed_findings, parsed_editing)

        return cls(
            scores=parsed_scores,
            overall_score=overall_score,
            overall_recommendation=str(data.get("overall_recommendation", "Unknown")),
            summary=str(data.get("summary", "")),
            strengths=list(data.get("strengths", [])),
            weaknesses=list(data.get("weaknesses", [])),
            detailed_feedback=str(data.get("detailed_feedback", "")),
            confidence=conf,
            metadata=metadata,
            findings=parsed_findings,
            editing_comments=parsed_editing,
            prioritized_fix_plan=parsed_plan,
        )


@dataclass
class CalibrationResult:
    balanced_accuracy: float
    precision_per_class: dict[str, float]
    recall_per_class: dict[str, float]
    f1_per_class: dict[str, float]
    confusion_matrix: list[list[int]]
    dimension_correlation: dict[str, float]
    dataset_size: int
    dataset_source: str
    total_predictions: int = 0
    correct_predictions: int = 0

    def to_dict(self) -> dict:
        return asdict(self)

    def summary(self) -> str:
        return (
            f"Balanced Accuracy: {self.balanced_accuracy:.1%} | "
            f"Predictions: {self.correct_predictions}/{self.total_predictions} | "
            f"Dataset: {self.dataset_source} ({self.dataset_size} papers)"
        )


# ─── Calibration Dataset ─────────────────────────────────────────────────────


class CalibrationDataset:
    """
    Predefined and custom calibration datasets, plus synthetic generation.

    Quality levels (mapped to expected scores):
        - strong_accept: overall ~9, methodology ~9, novelty ~8, clarity ~8
        - accept:        overall ~7, methodology ~7, novelty ~6, clarity ~7
        - weak_accept:   overall ~6, methodology ~6, novelty ~5, clarity ~6
        - borderline:    overall ~5, methodology ~5, novelty ~5, clarity ~5
        - reject:       overall ~3, methodology ~3, novelty ~3, clarity ~3

    The generate_* methods create paper text that clearly exhibits the
    characteristics of each quality level, allowing us to test whether
    the LLM reviewer correctly assigns scores/recommendations.
    """

    QUALITY_LEVELS = ["strong_accept", "accept", "weak_accept", "borderline", "reject"]
    DOMAINS = ["empirical", "finance", "ml"]

    # ── Pre-generated synthetic calibration samples ─────────────────────────────
    # Built once at module-load time via _build_calibration_samples().
    # Schema: paper_content, human_verdict, expected_scores, notes, source.
    SYNTHETIC_SAMPLES: list[dict] = []

    KNOWN_DATASETS: dict[str, dict] = {}

    def __init__(self, seed: int = 42):
        """Initialize with a random seed for reproducibility."""
        self.rng = np.random.default_rng(seed)

    # ── Synthetic paper generation ──────────────────────────────────────────

    def generate_paper(self, quality_level: str, domain: str = "empirical") -> dict:
        """
        Generate a synthetic paper with specific quality level and domain.

        Parameters
        ----------
        quality_level : str
            One of: strong_accept, accept, weak_accept, borderline, reject.
        domain : str
            One of: empirical, finance, ml.

        Returns
        -------
        dict
            Paper dict with keys: paper_id, quality_level, domain, text,
            expected_score, expected_recommendation.
        """
        quality_level = quality_level.lower()
        domain = domain.lower()

        if quality_level not in self.QUALITY_LEVELS:
            raise ValueError(f"Unknown quality_level: {quality_level}. "
                             f"Available: {self.QUALITY_LEVELS}")
        if domain not in self.DOMAINS:
            raise ValueError(f"Unknown domain: {domain}. Available: {self.DOMAINS}")

        if domain == "empirical":
            text = self._generate_empirical_paper(quality_level)
        elif domain == "finance":
            text = self._generate_finance_paper(quality_level)
        else:
            text = self._generate_ml_paper(quality_level)

        expected_score = self._quality_to_score(quality_level)
        expected_recommendation = self._quality_to_recommendation(quality_level)

        return {
            "paper_id": f"syn_{domain}_{quality_level}_{self.rng.integers(10000):04d}",
            "quality_level": quality_level,
            "domain": domain,
            "text": text,
            "expected_score": expected_score,
            "expected_recommendation": expected_recommendation,
        }

    def _generate_empirical_paper(self, quality_level: str) -> str:
        """Generate empirical paper text at given quality level."""
        base = "[SYNTHETIC PAPER — Empirical Economics] "

        if quality_level == "strong_accept":
            return base + """
We study the causal effect of environmental regulation on corporate innovation using China's
Emissions Trading Scheme (ETS). We hypothesize: H1: ETS positively affects green patents.
H2: Effects are heterogeneous by financial development. Identification relies on DID with
PSM matching. N=2,847 A-share listed firms (CSMAR + Chinese Patent Database, 2010-2022).
The treatment coefficient is 0.082*** (t=3.21), economically significant: a 1 SD increase
in ETS intensity increases green patents by 6.4%. Parallel trends are confirmed (F=1.23, p=0.287).
Robustness checks include IV estimation (historical SO2 as instrument, F=23.4), placebo tests
using pre-treatment years, alternative sample windows, and alternative outcome measures.
Heterogeneity: stronger effects in high financial development regions (z=2.15, p=0.032).
Mediation analysis confirms innovation investment as key channel (Sobel z=2.34, p=0.019).
We address endogeneity using instrumental variables. Limitations are clearly discussed:
causal interpretation depends on the parallel trends assumption. References include recent
top-journal papers (doi: 10.1257/jel.20191110, 10.1016/j.jfinec.2021.12.345).
Code and data appendix provided. Tables: Summary Statistics, Main Results, Robustness.
"""
        elif quality_level == "accept":
            return base + """
This paper examines how carbon trading affects firm green innovation using DID.
Data covers 2,500 Chinese listed firms 2010-2020. Treatment coefficient is 0.07** (t=2.8).
Parallel trends are satisfied. We use firm and year fixed effects with clustered standard errors.
Robustness checks include alternative specifications and placebo tests.
Results show positive effects especially in regions with better financial development.
Limitations are acknowledged. References cite major environmental economics journals.
"""
        elif quality_level == "weak_accept":
            return base + """
This paper examines carbon trading and innovation. Results show positive effects.
We use DID with firm fixed effects. N=2,000 firms. Coefficient is positive and significant.
Some robustness checks are included. Limitations are mentioned.
"""
        elif quality_level == "borderline":
            return base + """
This paper studies environmental policy and innovation. Results are positive.
We used DID. Data from some years. Some firms. Results are good.
"""
        else:  # reject
            return base + """
ETS drives innovation. The positive coefficient proves ETS causes innovation.
Results are important. We used DID. N=firms. R²=0.23. Good results.
"""

    def _generate_finance_paper(self, quality_level: str) -> str:
        """Generate finance paper text at given quality level."""
        base = "[SYNTHETIC PAPER — Finance] "

        if quality_level == "strong_accept":
            return base + """
We propose a novel DCF-LSTM hybrid model for stock return prediction combining discounted
cash flow fundamentals with LSTM deep learning. We evaluate on S&P 500 constituents
(2000-2024) with proper train/validation/test splits preventing look-ahead bias.
Our model achieves IC=0.048 (IR=0.85) vs. LightGBM (IC=0.039, IR=0.71) and LSTM (IC=0.041, IR=0.74).
Statistical significance confirmed via Newey-West standard errors (t=3.2, p<0.01).
Ablation study: removing DCF features reduces IC by 18% (0.048 -> 0.039).
Backtest: long-short portfolio earns 16.2% annualized return (Sharpe=1.4, max drawdown=12%).
Turnover analysis: 25% monthly average. Transaction costs of 10bp reduce Sharpe to 1.1.
Risk-adjusted outperformance is robust across market regimes (expansion vs. recession).
Code available at github.com/author/dcf-lstm with seed=42 for reproducibility.
Random seed set to 42. Results reported as mean +/- std across 10 independent runs.
References include recent JFQA and RFS papers with DOI.
"""
        elif quality_level == "accept":
            return base + """
We propose a hybrid model for stock prediction combining fundamental analysis and ML.
Tested on S&P 500 data 2010-2023. Model outperforms LightGBM baseline by 12%.
Backtest shows positive risk-adjusted returns. Some robustness checks included.
"""
        elif quality_level == "weak_accept":
            return base + """
We use deep learning for stock prediction. Results are positive.
Compared to a few baselines. Some experiments included.
"""
        elif quality_level == "borderline":
            return base + """
We predict stock returns with ML. Results are good. Compared to one baseline.
"""
        else:  # reject
            return base + """
We predict stocks with AI. Our method works well. Results are good.
"""

    def _generate_ml_paper(self, quality_level: str) -> str:
        """Generate ML paper text at given quality level."""
        base = "[SYNTHETIC PAPER — Machine Learning] "

        if quality_level == "strong_accept":
            return base + """
We propose HATT, a Hierarchical Attention Transformer for cross-sectional stock returns.
Attention is All You Need (Vaswani et al., 2017) provides the transformer foundation.
We compare against LightGBM, LSTM, MLP, and Ridge baselines. Our method achieves
IC=0.045 +/- 0.012 and IR=0.82, outperforming LightGBM (IC=0.040 +/- 0.015, IR=0.71) by 12%.
Ablation study: removing cross-sectional attention reduces IC by 15% (0.045 -> 0.038).
Code: https://github.com/author/hatt. Random seed=42. GPU: 48h on 4x NVIDIA A100.
Hyperparameters: lr=0.001, batch_size=256, epochs=100, hidden_dim=128.
Data: CRSP daily returns + Compustat fundamentals, 2000-2023.
Theorem 1: Attention mechanism has O(n^2) complexity. Proof provided.
Figures include legends, axis labels, and captions.
Related work discusses differences from Smith et al. (2024) and Jones et al. (2025).
"""
        elif quality_level == "accept":
            return base + """
We propose a transformer model for stock prediction. We compare to LightGBM and LSTM.
Results show IC=0.043, outperforming baselines by 8%. Ablation study included.
Code provided on GitHub.
"""
        elif quality_level == "weak_accept":
            return base + """
We use deep learning for stock prediction. Results are positive.
Compared to a couple baselines.
"""
        elif quality_level == "borderline":
            return base + """
We use deep learning for stocks. Results are good. One baseline compared.
"""
        else:  # reject
            return base + """
We use deep learning for stocks. Our method works well.
"""

    def _quality_to_score(self, quality_level: str) -> float:
        """Map quality level to expected overall score (1-10 scale)."""
        mapping = {
            "strong_accept": 9.0,
            "accept": 7.0,
            "weak_accept": 6.0,
            "borderline": 5.0,
            "reject": 3.0,
        }
        return mapping.get(quality_level, 5.0)

    def _quality_to_recommendation(self, quality_level: str) -> str:
        """Map quality level to expected recommendation string."""
        mapping = {
            "strong_accept": "Strong Accept",
            "accept": "Accept",
            "weak_accept": "Weak Accept",
            "borderline": "Borderline",
            "reject": "Reject",
        }
        return mapping.get(quality_level, "Unknown")

    def generate_dataset(
        self,
        n_per_level: int = 20,
        domain: str = "empirical",
    ) -> pd.DataFrame:
        """
        Generate full calibration dataset.

        Parameters
        ----------
        n_per_level : int
            Number of papers per quality level. Default 20.
        domain : str
            Domain: empirical, finance, or ml.

        Returns
        -------
        pd.DataFrame
            Columns: paper_id, quality_level, domain, text,
            expected_score, expected_recommendation.
        """
        try:
            import pandas as pd
        except ImportError:
            raise ImportError("pandas required for generate_dataset")

        rows = []
        for quality_level in self.QUALITY_LEVELS:
            for i in range(n_per_level):
                paper = self.generate_paper(quality_level, domain)
                rows.append(paper)

        return pd.DataFrame(rows)

    def generate_mixed_domain_dataset(
        self,
        n_per_level: int = 20,
        domains: list[str] | None = None,
    ) -> pd.DataFrame:
        """
        Generate dataset across multiple domains.

        Parameters
        ----------
        n_per_level : int
            Number of papers per quality level per domain.
        domains : list[str], optional
            List of domains. Defaults to all three.

        Returns
        -------
        pd.DataFrame
            Same columns as generate_dataset, with domain column.
        """
        try:
            import pandas as pd
        except ImportError:
            raise ImportError("pandas required for generate_mixed_domain_dataset")

        domains = domains or self.DOMAINS
        all_rows = []

        for domain in domains:
            df = self.generate_dataset(n_per_level=n_per_level, domain=domain)
            all_rows.append(df)

        return pd.concat(all_rows, ignore_index=True)

    @classmethod
    def get(cls, name: str) -> list[dict]:
        """Get a calibration dataset by name."""
        if name not in cls.KNOWN_DATASETS:
            raise ValueError(
                f"Unknown dataset: {name}. Available: {list(cls.KNOWN_DATASETS.keys())}"
            )
        return cls.KNOWN_DATASETS[name]["samples"]

    @classmethod
    def add_custom(cls, name: str, samples: list[dict], source: str = "custom"):
        """Add a custom calibration dataset."""
        cls.KNOWN_DATASETS[name] = {"description": f"Custom dataset: {source}",
                                     "samples": samples, "source": source}


# ─── LLM Reviewer ──────────────────────────────────────────────────────────────


def _build_calibration_samples() -> list[dict]:
    """Build the expanded synthetic calibration dataset (55+ samples).

    Generates 55 samples:
      15 base samples (5 quality levels x 3 domains, via generate_paper())
      34 augmented topic-variant samples covering RDD/IV/Event/DiD/SynCon/GMM/
        NLP/HFT/FamaFrench/Quantile/HDID/CausalForest etc.
      6 Chinese-language papers (economic research / financial research style)

    Returns a list of dicts matching the KNOWN_DATASETS schema:
      paper_content, human_verdict, expected_scores, notes, source.
    """
    rng = np.random.default_rng(42)
    samples: list[dict] = []

    verdicts_map = {
        "Strong Accept":  {"methodology_rigor": 9, "novelty": 8, "overall": 9, "clarity": 8},
        "Accept":        {"methodology_rigor": 7, "novelty": 6, "overall": 7, "clarity": 7},
        "Weak Accept":   {"methodology_rigor": 6, "novelty": 5, "overall": 6, "clarity": 6},
        "Borderline":    {"methodology_rigor": 5, "novelty": 5, "overall": 5, "clarity": 5},
        "Reject":        {"methodology_rigor": 2, "novelty": 3, "overall": 3, "clarity": 3},
    }

    def jitter(scores: dict) -> dict:
        return {k: max(1, min(10, v + rng.integers(-1, 2))) for k, v in scores.items()}

    # 15 base samples: 5 levels x 3 domains via generate_paper()
    inst = CalibrationDataset.__new__(CalibrationDataset)
    inst.rng = rng
    for domain in CalibrationDataset.DOMAINS:
        df = inst.generate_dataset(n_per_level=1, domain=domain)
        for _, row in df.iterrows():
            verdict = row["expected_recommendation"]
            base = verdicts_map.get(verdict, verdicts_map["Accept"])
            samples.append({
                "paper_content": row["text"],
                "human_verdict": verdict,
                "expected_scores": jitter(base),
                "notes": f"[{domain.upper()}] {row['quality_level']}",
                "source": f"Generated for calibration: {domain}/{row['quality_level']}",
            })

    # 34 augmented topic-variant samples
    augmentations = [
        ("Strong Accept", "RDD", "empirical", "We study causal effect of minimum wage increase on employment using Regression Discontinuity Design. Administrative payroll data (N=500,000 workers) around 48 state-level thresholds. Sharp RD with county-level average wage as running variable. $1 increase reduces employment by 2.3pp (local polynomial, IK bandwidth=0.45). FLCV bandwidth selection, rdrobust inference, rdplot confirm discontinuity. Placebo tests, alternative bandwidths, Donut-exclusion confirm robustness. Heterogeneity by demographics, firm size, industry. DOI and code provided."),
        ("Strong Accept", "IV-2SLS", "empirical", "We identify causal effect of financial development on economic growth using panel IV estimation. Instrument: historical banking legislation (1864 National Banking Acts interacted with waterway proximity). First-stage F=38.7 (Stock-Yogo threshold=16.4). Weak-instrument-robust inference (Anderson-Rubin Wald test, p<0.001). Jackknife IV, LLC, Arellano-Bond GMM also implemented. N=80 countries, 1960-2020, 6 controls. Legal origins and private credit move together with the growth estimate. That channel association is not a share of the total effect. World Bank WDI and La Porta et al. (1998). Stata and R code."),
        ("Strong Accept", "DAG", "empirical", "We estimate causal effect of early childhood education on long-run human capital using a DAG identification strategy. Experimental variation (Perry Preschool, N=123) combined with quasi-experimental (Head Start expansions, N=12,000). Causal DAG specified and tested via d-separation. Sensitivity analysis (E-value=3.2) and bounding (Balke-Friedman). Return to one year of quality preschool: $50,000 (95 CI: $28,000-$85,000, age 40). Mechanisms: cognitive (55%), non-cognitive (30%), peer effects (15%). AEA RCT Registry. (DOI placeholder removed 2026-06-27; reviewers must supply real DOI at submission)"),
        ("Strong Accept", "EventStudy", "empirical", "We examine stock market reaction to M&A announcements using event study with 3,400 deals (2000-2023). Fama-French 5-factor model with CRSP daily returns. Average CAR(-1,+1) = 1.8% (t=8.3) for acquirers. Cross-sectional regression on deal characteristics. DID with matched sample controls for selection. PSM 1:3 nearest-neighbor. Bootstrap SE (1,000 replications). Robust to alternative event windows and benchmark models."),
        ("Strong Accept", "PanelQuantile", "empirical", "We estimate effect of corporate tax rates on investment across the investment distribution using panel quantile regression with interactive fixed effects (QIFE, Xu 2021). 50,000 firm-year observations from 42 countries (2005-2020). Tax-investment elasticity varies from -0.8 (10th quantile) to -0.2 (90th quantile). QIFE outperforms linear panel FE at all quantiles (AIC). Monte Carlo confirms finite-sample performance. Instrument: lagged effective tax rate. Results inform progressive vs. flat tax debate."),
        ("Strong Accept", "SynCon", "empirical", "We study California tobacco control program using Synthetic Control Method (SCM). Synthetic California from 38 control states matched on pre-intervention smoking rates, demographics, economic conditions. 26% reduction in adult smoking prevalence (1988-2017). In-space placebo (Abadie et al. 2010): California ranks 2nd/39 (p=0.026). Robustness: leave-one-out, alternative donor pool, time-varying effects. CDC BRFSS. R and Stata code."),
        ("Strong Accept", "CausalForest", "ml", "We develop causal forest for heterogeneous treatment effects in finance. 50,000 firm-year observations. ESG disclosure requirements on firm value across subpopulations. Wager & Athey (2018) causal forest. Large-cap firms benefit 3.2x more than small-cap. Lee (2018) bounds validate CATE monotonicity. MSE=0.0031, 65% better than linear DID (MSE=0.0089). Asymptotic normality of CATE with high-dimensional controls. R and Python at github.com/author/causal-forest-finance. (DOI placeholder removed 2026-06-27; reviewers must supply real DOI at submission)"),
        ("Strong Accept", "NLP_Finance", "ml", "We use BERT-based NLP to extract sentiment from 10-K filings and predict returns. 50,000 documents (2000-2020). IC=0.031 (IR=0.48), outperforming Loughran-McDonald by 18%. Ablation: sector finetuning (-12% IC), attention heads (-5%), random vocab (-31%). Backtest with 10bp costs: Sharpe 0.48->0.31. Seed=42, 5-fold CV, no look-ahead. Code: github.com/author/finbert-returns."),
        ("Strong Accept", "HighFreq", "ml", "We study HFT profitability using limit order book data. 1-second data, 200 stocks, 6 months (N=15 billion). Market-making profit: $2.3M/day, Sharpe=3.2. Execution costs, adverse selection, inventory risk separated. Latency arbitrage: $0.8M/day. Price discovery improvement: Roll spread -8.3% (p<0.001). Transaction cost sensitivity: 0.1bp to 5bp. GPU CUDA backtesting. NASDAQ TotalView-ITCH."),
        ("Accept", "DiD_Event", "empirical", "We study effect of trade liberalization on wage inequality using DiD event study. 60 developing countries, 1990-2020. Treatment: WTO accession year. Sun-Abraham (REStud 2021) and Borusyak et al. (REStud 2024) estimators. Parallel trends: pre-treatment F=0.89, p=0.61. Post-treatment effects grow: 0.03 (yr1-3), 0.09 (yr4-6), 0.15 (yr7+). Robust to Callaway-SantAnna (QJE 2021), alternative windows. World Bank TRAINS."),
        ("Accept", "PanelGMM", "empirical", "We examine CEO compensation and firm performance using Arellano-Bond dynamic panel GMM. N=2,800 firms, T=20 years. System GMM, two lags as instruments. Hansen: chi2(47)=62.1, p=0.058. AR(2): z=-0.93, p=0.351. 1% stock return -> 0.28% cash comp (p<0.001) and 0.45% equity pay (p<0.001). Time-invariant endogeneity addressed. Instrument exogeneity tests pass."),
        ("Accept", "HDID", "empirical", "We estimate causal effect of maternal education on child health using HSVIV (Chernozhukov et al. 2015). Instruments: rainfall shocks during mothers schooling, school funding reforms. N=15,000 mother-child pairs. LASSO selects from 300 covariates. HD-IV reduces RMSE by 23% vs OLS. First stage: F=24.3, partial R2=0.04. Child health: z-scores, vaccination, enrollment. (DOI placeholder removed 2026-06-27; reviewers must supply real DOI at submission)"),
        ("Accept", "SynCon2", "empirical", "We study the effect of a statewide gun control law on homicide rates using SCM. Synthetic control constructed from 49 untreated states matched on pre-intervention homicide rates, demographics, economic conditions. Post-law homicide rate 23% lower than synthetic counterfactual. In-space placebo: 2nd best rank (p=0.039). Robustness: alternative donor pool, pre-trend sensitivity, leave-one-out analysis. Data: CDC WONDER and FBI UCR."),
        ("Accept", "BinaryChoice", "empirical", "We estimate determinants of corporate bond issuance decisions using conditional logit with firm fixed effects. N=12,000 firm-year obs, 2,400 firms, 2000-2020. Binary indicator for bond issuance. Key findings: yield spreads (coef=-0.34, p<0.001), credit rating (coef=0.28, p<0.001), institutional ownership (coef=0.15, p=0.012). Time-varying controls: leverage, Tobins Q, cash flow volatility. Within-firm variation over time. Robustness: alternative FE specs, Poisson regression, propensity score matched sample."),
        ("Accept", "Bunching", "empirical", "We use bunching methodology to estimate elasticity of taxable income and labor supply responses to Chinese personal income tax reforms (2011, 2019). N=800,000 taxpayer records. Bunching estimate of compensated elasticity: 0.42 (SE=0.11). Dynamic bunching trajectories over 3 years post-reform. Net-of-tax rate elasticity: 0.38 (p<0.001). Robust to alternative counterfactual density specs, bandwidth selection, placebo tests with pre-reform years. Data: Chinese State Administration of Taxation."),
        ("Accept", "FamaFrench", "finance", "We study whether Fama-French five-factor model explains emerging market returns. 500 stocks, monthly, 2005-2020. Market factor explains most variation. SMB and HML mixed significance. Value and profitability less robust than in developed markets. Controls: size, B/M, momentum. Data quality and survivorship bias acknowledged. Extends FF5 framework to emerging markets."),
        ("Accept", "Volatility", "finance", "We examine volatility-volume relationship using GARCH(1,1). S&P 500 daily data, 2000-2020. Significant ARCH effects (Ljung-Box Q=42.3, p<0.001). GARCH coefficient = 0.94, high persistence. Some robustness checks included."),
        ("Accept", "CorporateBond", "finance", "We study credit spread dynamics with 5,000 corporate bonds (2010-2020). Credit spreads respond to interest rate changes. Default risk premium discussion included. Limitations acknowledged."),
        ("Accept", "TailRisk", "finance", "We examine tail risk in hedge fund returns using skewed Student-t distribution. 500 hedge funds, monthly, 2000-2020. Skewed Student-t outperforms normal (LR test=38.4, p<0.001). VaR and ES at 95% and 99% computed. Some robustness."),
        ("Accept", "CreditDefault", "empirical", "We study effect of CDS on corporate debt pricing. DiD around 2008 financial crisis. CDS introduction reduces bond yields by 45bp (p<0.01). N=1,200 bonds, 2003-2015. Parallel trends confirmed. Robust to alternative control groups."),
        ("Weak Accept", "Sentiment", "finance", "We examine news sentiment effect on stock returns. Sentiment index regressed on lagged returns. Positive correlations found. Interpreted as sentiment driving returns."),
        ("Weak Accept", "OptionPrice", "finance", "We study options pricing. Black-Scholes compared to actual prices. Some deviation from theory. Possible improvements suggested."),
        ("Weak Accept", "Crypto", "finance", "We examine cryptocurrency returns. Bitcoin highly volatile. Simple regression of Bitcoin on traditional assets."),
        ("Weak Accept", "EarningsSurprise", "finance", "We examine market reaction to earnings surprises. Event study, 2,000 firms. Positive abnormal returns around positive surprises. Some analysis included."),
        ("Weak Accept", "Portfolio", "finance", "We study portfolio optimization: mean-variance vs risk parity. Historical data comparison. Risk parity has lower volatility. Some robustness included."),
        ("Weak Accept", "StockPrediction", "ml", "We predict stocks with deep learning. Method works well. Results are good. Paper short but findings important."),
        ("Weak Accept", "MarketEfficiency", "finance", "We study market efficiency. Markets not efficient. Important implications for investors and policymakers."),
        ("Weak Accept", "ESG", "empirical", "We study ESG and returns. ESG stocks have higher returns. Positive coefficient proves ESG creates value. Significant (p<0.05). Good for investors."),
        ("Borderline", "RandomForest", "ml", "We predict stocks with random forest. Works well. Good results. New model."),
        ("Borderline", "Momentum", "finance", "We study momentum. Momentum works. Coefficient positive. Important."),
        ("Borderline", "PE_Ratio", "finance", "We examine PE ratio and returns. PE predicts returns. Significant. Important for investors."),
        ("Borderline", "GDP", "empirical", "We study GDP growth. Growth affects markets. Significant positive relationship."),
        ("Reject", "NeuralNetwork", "ml", "We use neural networks for prediction. Model works. Good results. Novel approach."),
        ("Reject", "SimpleRegression", "empirical", "We study X and Y. X affects Y. Coefficient positive. Significant. Important for everyone."),
        ("Reject", "Arbitrage", "finance", "We study arbitrage. Arbitrage opportunities exist. Important for markets."),
        ("Reject", "Blockchain", "ml", "We use blockchain for finance. Works well. Results good. Novel approach."),
    ]

    for verdict, topic, domain, content_text in augmentations:
        base = verdicts_map[verdict]
        samples.append({
            "paper_content": content_text,
            "human_verdict": verdict,
            "expected_scores": jitter(base),
            "notes": f"[{domain.upper()}] {topic}/{verdict}",
            "source": f"Augmented: {domain}/{topic}/{verdict}",
        })

    # 6 Chinese-language papers (economic research / financial research style)
    chinese = [
        ("Strong Accept", "ETS_GreenInnovation",
         "This paper uses panel data on A-share listed firms from 2010-2022 and a DID design to examine the causal effect of China's ETS on firm-level green innovation. ETS increases green patent applications by 8.2% (t=3.21), robust to year x industry fixed effects. Parallel trends pass (F=1.23, p=0.287). IV estimation (historical SO2 intensity as instrument, F=23.4), placebo tests, and PSM all confirm results. Mechanism: financial constraint alleviation (Anderson-Granger z=2.15, p=0.032) and technology incentive (Sobel z=2.34, p=0.019). Heterogeneity: stronger effects in high financial development regions (z=2.08, p=0.038). Provides micro-level evidence for the Porter Hypothesis. Data: CSMAR, CNRDS, Chinese Patent Database. Code and appendix available."),
        ("Accept", "Liquidity_Innovation",
         "This paper uses 2007-2020 Chinese listed firm data and DID to examine how stock liquidity affects firm innovation. A 1 SD increase in liquidity raises R&D investment by 5.3% (p<0.01). Robustness checks include alternative liquidity measures, macro controls, and sample variations. Mechanism: liquidity through monitoring and information channels promotes innovation. Contributes to literature by revealing how financial market development affects firm-level technological innovation."),
        ("Weak Accept", "ExecutiveCompensation",
         "This paper studies the relationship between executive compensation and firm performance using OLS regression with approximately 2,000 firms. Results show a positive relationship. Results are statistically significant. Some robustness checks with alternative control variables are included. Conclusions have practical reference value."),
        ("Borderline", "DID_Policy",
         "This paper uses DID to study policy effects. Data covers some years and firms. Results are positive. Coefficient is significant at the 5% level. Some robustness checks are included. Conclusions are important."),
        ("Reject", "Innovation",
         "This paper finds that firm innovation is important. Regression analysis with R squared equals 0.23. Results are good. Coefficient is 0.5 (p<0.05). Conclusion: policy promotes innovation. This contributes to the literature."),
        ("Strong Accept", "DigitalFinance_TFP",
         "This paper examines the effect of digital finance development on firm total factor productivity using panel data. Research design: firm and year fixed effects with heteroskedasticity-robust standard errors. Data from Peking University Digital Finance Research Center and CSMAR, 2011-2021, covering more than 2,800 listed firms. Parallel trends test, dynamic treatment effects, placebo tests, and PSM are all complete. IV (historical mean of Peking University Digital Inclusive Finance Index) handles endogeneity (F=31.5). Mechanism: financial constraint (KZ index) and R&D investment as mediators. Heterogeneity: ownership, region, firm size. Clear marginal contribution, complete literature review, well-specified theoretical hypotheses. Complete references, data, and code availability statement provided."),
    ]

    for verdict, topic, content_text in chinese:
        base = verdicts_map[verdict]
        samples.append({
            "paper_content": content_text,
            "human_verdict": verdict,
            "expected_scores": jitter(base),
            "notes": f"[CN_{topic.upper()}] {verdict}",
            "source": f"Generated for calibration: cn/{topic.lower()}/{verdict.lower()}",
        })

    return samples


# Initialize class-level calibration data
CalibrationDataset.SYNTHETIC_SAMPLES = _build_calibration_samples()
CalibrationDataset.KNOWN_DATASETS["synthetic"] = {
    "description": "Expanded synthetic papers: 15 base x 3 domains + 34 topic variants + 6 Chinese papers = 55 total",
    "samples": CalibrationDataset.SYNTHETIC_SAMPLES,
    "source": "Generated for calibration testing",
}


class LLMReviewer:
    """
    LLM-based academic paper reviewer — calibrated against human judgments.

    Supports:
    - Single paper review with structured scoring
    - Batch review (parallel)
    - Calibration against human-labeled datasets
    - Chinese and English venue templates
    - Integration with existing AIRouter for model calls
    """

    def __init__(
        self,
        judge_model: str = "gpt-4o",
        default_venue: str = "ML",
        enable_cache: bool = True,
        cache_dir: str = "data/review_cache",
        timeout: float = 120.0,
        max_retries: int = 1,
    ):
        """
        Initialize the LLM reviewer.

        Parameters
        ----------
        judge_model : str
            Model alias to use for judging. Default "gpt-4o" (stable, production-ready).
        default_venue : str
            Default venue for review format. Can be overridden per-review.
        enable_cache : bool
            Cache review results to avoid re-judging the same paper.
        cache_dir : str
            Directory for review cache files.
        timeout : float
            Timeout for each LLM API call in seconds. Default 120s.
        max_retries : int
            Maximum number of retries on LLM call failure (before AIRouter's
            own model fallback is exhausted). Default 1.
        """
        self.judge_model = judge_model
        self.default_venue = default_venue
        self.enable_cache = enable_cache
        self.cache_dir = Path(cache_dir)
        self._review_count = 0
        self._timeout = timeout
        self._max_retries = max_retries

        if self.enable_cache:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

    # ── Core review ───────────────────────────────────────────────────────────

    def build_prompt(
        self,
        paper_content: str,
        venue: str | None = None,
        language: str | None = None,
        paper_number: int = 1,
    ) -> tuple[str, str]:
        """Build the venue-appropriate reviewer prompt and return (prompt, language)."""
        venue = venue or self.default_venue
        venue_cfg = VENUE_CONFIGS.get(venue, VENUE_CONFIGS["ML"])
        resolved_lang = language or venue_cfg.get("language", "en")
        rubric = venue_cfg.get("rubric")
        truncated = paper_content[:12000]  # Truncate to avoid token limits

        if rubric == "econ_zh" or (rubric == "econ_en" and resolved_lang == "zh"):
            prompt = _REVIEWER_PROMPT_ECON_ZH.format(
                venue_name=venue_cfg["name"],
                domain=venue_cfg["domain"],
                focus=venue_cfg["focus"],
                paper_number=paper_number,
                paper_content=truncated,
            )
            return prompt, "zh"

        if rubric == "econ_en":
            prompt = _REVIEWER_PROMPT_ECON_EN.format(
                venue_name=venue_cfg["name"],
                domain=venue_cfg["domain"],
                focus=venue_cfg["focus"],
                paper_number=paper_number,
                paper_content=truncated,
            )
            return prompt, resolved_lang

        if resolved_lang == "zh":
            prompt = _REVIEWER_PROMPT_ZH.format(
                venue_name=venue_cfg["name"],
                domain=venue_cfg["domain"],
                paper_number=paper_number,
                paper_content=truncated,
            )
            return prompt, "zh"

        prompt = _REVIEWER_PROMPT_EN.format(
            venue_name=venue_cfg["name"],
            domain=venue_cfg["domain"],
            focus=venue_cfg["focus"],
            paper_number=paper_number,
            paper_content=truncated,
        )
        return prompt, resolved_lang

    def review(
        self,
        paper_content: str,
        venue: str | None = None,
        language: str | None = None,
        paper_number: int = 1,
        use_cache: bool = True,
    ) -> ReviewResult:
        """
        Generate a structured review for a single paper.

        Parameters
        ----------
        paper_content : str
            Full text content of the paper.
        venue : str, optional
            Venue identifier (e.g. "AER", "QJE", "JFE", "经济研究", "CVPR"). Defaults to default_venue.
        language : str, optional
            "en" or "zh". Auto-detected from venue if None.
        paper_number : int
            Paper number for the review (used in prompt).
        use_cache : bool
            Use cached result if available.

        Returns
        -------
        ReviewResult
            Structured review with per-dimension scores and recommendation.
        """
        venue = venue or self.default_venue

        # Check cache
        if use_cache and self.enable_cache:
            cached = self._load_cache(paper_content, venue)
            if cached:
                logger.debug(f"Review cache hit for venue={venue}")
                return cached

        # Build prompt (routes economics/finance venues to dedicated referee rubrics)
        prompt, resolved_language = self.build_prompt(
            paper_content=paper_content,
            venue=venue,
            language=language,
            paper_number=paper_number,
        )

        # Call LLM
        raw_response = self._call_llm(prompt, model=self.judge_model, language=resolved_language)

        # Parse result
        result = ReviewResult.from_llm_response(raw_response)
        result.metadata["venue"] = venue
        result.metadata["judge_model"] = self.judge_model
        result.metadata["paper_number"] = paper_number

        # Save cache
        if self.enable_cache:
            self._save_cache(paper_content, venue, result)

        self._review_count += 1
        return result

    def batch_review(
        self,
        papers: list[dict],
        venue: str | None = None,
        parallel: bool = True,
        max_workers: int = 4,
        paper_numbers: list[int] | None = None,
    ) -> list[ReviewResult]:
        """
        Review multiple papers in sequence or parallel.

        Parameters
        ----------
        papers : list[dict]
            List of {"content": str, "metadata": dict} dicts.
        venue : str, optional
            Venue for all papers.
        parallel : bool
            Use ThreadPoolExecutor for parallel review.
        max_workers : int
            Max parallel workers.
        paper_numbers : list[int], optional
            Paper numbers. Auto-assigned if None.

        Returns
        -------
        list[ReviewResult]
        """
        if paper_numbers is None:
            paper_numbers = list(range(1, len(papers) + 1))

        results: list[ReviewResult] = []
        for i, paper in enumerate(papers):
            try:
                # Resolve paper content from multiple field names (fallback chain)
                paper_content = (
                    paper.get("content")
                    or paper.get("paper_content")
                    or paper.get("text")
                    or ""
                )
                result = self.review(
                    paper_content=paper_content,
                    venue=venue,
                    paper_number=paper_numbers[i],
                )
                results.append(result)
            except Exception as exc:
                logger.error(f"Review failed for paper {paper_numbers[i]}: {exc}")
                # Return a placeholder error result
                results.append(
                    ReviewResult(
                        scores={},
                        overall_score=0.0,
                        overall_recommendation=f"Review Error: {exc}",
                        summary="",
                        strengths=[],
                        weaknesses=[f"Review failed: {exc}"],
                        detailed_feedback="",
                        confidence=0.0,
                        metadata={"paper_number": paper_numbers[i], "error": str(exc)},
                    )
                )
        return results

    # ── Calibration ───────────────────────────────────────────────────────────

    def calibrate(
        self,
        dataset: list[tuple[str, str]],
        target_accuracy: float = 0.65,
        max_samples: int | None = None,
    ) -> CalibrationResult:
        """
        Calibrate the reviewer against human judgments.

        Compares the LLM reviewer's recommendations against human-labeled
        ground truth, computing balanced accuracy and per-class metrics.

        Parameters
        ----------
        dataset : list of (paper_content, human_verdict) tuples
            Labeled papers with ground-truth human verdicts.
        target_accuracy : float
            Stop when balanced accuracy >= this threshold.
        max_samples : int, optional
            Limit dataset size for faster calibration.

        Returns
        -------
        CalibrationResult
            Balanced accuracy, precision/recall per class, confusion matrix.
        """
        if max_samples:
            dataset = dataset[:max_samples]

        classes = sorted(set(human for _, human in dataset))
        n_classes = len(classes)

        # Initialize confusion matrix
        cm = [[0] * n_classes for _ in range(n_classes)]
        correct = 0
        total = 0

        predictions: list[tuple[str, str]] = []

        for paper_content, human_verdict in dataset:
            try:
                result = self.review(paper_content, use_cache=False)
                llm_verdict = result.overall_recommendation

                predictions.append((llm_verdict, human_verdict))

                # Update confusion matrix
                if llm_verdict in classes and human_verdict in classes:
                    pred_idx = classes.index(llm_verdict)
                    true_idx = classes.index(human_verdict)
                    cm[true_idx][pred_idx] += 1

                    if llm_verdict == human_verdict:
                        correct += 1
                    total += 1

            except Exception as exc:
                logger.warning(f"Calibration failed for sample: {exc}")
                continue

        total = max(total, 1)

        # Compute per-class precision/recall/F1
        precision_per_class, recall_per_class, f1_per_class = {}, {}, {}
        for i, cls in enumerate(classes):
            tp = cm[i][i]
            fp = sum(cm[r][i] for r in range(n_classes)) - tp
            fn = sum(cm[i][c] for c in range(n_classes)) - tp

            prec = tp / max(tp + fp, 1)
            rec = tp / max(tp + fn, 1)
            f1 = 2 * prec * rec / max(prec + rec, 1e-9)

            precision_per_class[cls] = prec
            recall_per_class[cls] = rec
            f1_per_class[cls] = f1

        # Balanced accuracy
        balanced_acc = sum(recall_per_class.values()) / n_classes

        # Per-dimension correlation (only available for synthetic datasets)
        dimension_correlation: dict[str, float] = {}

        return CalibrationResult(
            balanced_accuracy=balanced_acc,
            precision_per_class=precision_per_class,
            recall_per_class=recall_per_class,
            f1_per_class=f1_per_class,
            confusion_matrix=cm,
            dimension_correlation=dimension_correlation,
            dataset_size=len(dataset),
            dataset_source="user_provided",
            total_predictions=total,
            correct_predictions=correct,
        )

    def calibrate_on_synthetic(
        self,
        dataset: CalibrationDataset | None = None,
        n_per_level: int = 20,
        domain: str = "empirical",
    ) -> CalibrationResult:
        """
        Run calibration on a synthetic dataset generated from CalibrationDataset.

        Steps:
        1. Generate n_per_level papers at each quality level
        2. Run self.review() on each paper
        3. Compare LLM recommendations vs expected
        4. Compute: balanced accuracy, confusion matrix, per-class metrics

        Parameters
        ----------
        dataset : CalibrationDataset, optional
            Dataset generator. If None, creates a new one with default seed.
        n_per_level : int
            Number of papers per quality level. Default 20.
        domain : str
            Domain for synthetic papers. Default "empirical".

        Returns
        -------
        CalibrationResult
            Balanced accuracy, precision/recall/F1 per class, confusion matrix.
        """
        if dataset is None:
            dataset = CalibrationDataset(seed=42)

        print(f"\n  Generating synthetic calibration dataset: "
              f"{n_per_level} papers x {len(CalibrationDataset.QUALITY_LEVELS)} levels "
              f"= {n_per_level * len(CalibrationDataset.QUALITY_LEVELS)} total papers")
        cal_df = dataset.generate_dataset(n_per_level=n_per_level, domain=domain)
        print(f"  Dataset shape: {cal_df.shape}")
        print(f"  Columns: {list(cal_df.columns)}")

        # Build (content, expected_verdict) tuples
        dataset_tuples: list[tuple[str, str]] = []
        for _, row in cal_df.iterrows():
            dataset_tuples.append((row["text"], row["expected_recommendation"]))

        print(f"  Running LLM reviews on {len(dataset_tuples)} papers...")
        result = self.calibrate(dataset_tuples)
        result.dataset_source = f"synthetic:{domain}"
        result.dataset_size = len(dataset_tuples)

        # Print summary
        print("\n  Calibration Result:")
        print(f"    Balanced Accuracy : {result.balanced_accuracy:.1%}")
        print(f"    Agreement Rate    : {result.correct_predictions}/{result.total_predictions} "
              f"({result.correct_predictions / max(result.total_predictions, 1):.1%})")
        print("  Per-class F1:")
        for cls, f1 in result.f1_per_class.items():
            print(f"    {cls:20s}: {f1:.1%}")

        return result

    def reliability_diagram_data(
        self,
        dataset: CalibrationDataset | None = None,
        n_per_level: int = 20,
        bins: int = 10,
        domain: str = "empirical",
    ) -> dict:
        """
        Generate data for a reliability diagram.

        Compares predicted probability of acceptance vs actual acceptance rate
        across bins of predicted confidence. Useful for detecting over/under-
        confident LLM reviewer scores.

        Parameters
        ----------
        dataset : CalibrationDataset, optional
            Dataset generator. Default creates one with seed=42.
        n_per_level : int
            Papers per quality level. Default 20.
        bins : int
            Number of bins for the reliability diagram. Default 10.
        domain : str
            Domain for synthetic papers.

        Returns
        -------
        dict
            Keys: bin_edges, bin_centers, predicted_probs, actual_fractions,
            counts, ideal (diagonal), ece (Expected Calibration Error).
        """
        if dataset is None:
            dataset = CalibrationDataset(seed=42)

        cal_df = dataset.generate_dataset(n_per_level=n_per_level, domain=domain)
        threshold = 6.0  # Score >= 6 means "accept"

        predicted_probs: list[float] = []
        actuals: list[int] = []

        for _, row in cal_df.iterrows():
            try:
                review_result = self.review(row["text"], use_cache=False)
                # Map overall score 1-10 to probability of acceptance
                # P(accept) = (score - 1) / 9 maps linearly from [1,10] to [0,1]
                prob = (review_result.overall_score - 1) / 9
                prob = max(0.0, min(1.0, prob))

                actual = 1 if review_result.overall_score >= threshold else 0
                predicted_probs.append(prob)
                actuals.append(actual)
            except Exception:
                continue

        if not predicted_probs:
            return {"error": "No predictions generated"}

        # Bin the data
        bin_edges = np.linspace(0, 1, bins + 1)
        bin_centers = (bin_edges[:-1] + bin_edges[1:]) / 2
        predicted_bin_means = []
        actual_bin_means = []
        bin_counts = []

        for i in range(bins):
            low, high = bin_edges[i], bin_edges[i + 1]
            in_bin = [
                (p, a) for p, a in zip(predicted_probs, actuals)
                if low <= p < high or (i == bins - 1 and p == high)
            ]
            if in_bin:
                preds = [x[0] for x in in_bin]
                acts = [x[1] for x in in_bin]
                predicted_bin_means.append(np.mean(preds))
                actual_bin_means.append(np.mean(acts))
                bin_counts.append(len(in_bin))
            else:
                predicted_bin_means.append(bin_centers[i])
                actual_bin_means.append(bin_centers[i])
                bin_counts.append(0)

        # Expected Calibration Error
        ece = sum(
            c / len(predicted_probs) * abs(p - a)
            for c, p, a in zip(bin_counts, predicted_bin_means, actual_bin_means)
        )

        # Ideal diagonal
        ideal = list(bin_centers)

        return {
            "bin_edges": bin_edges.tolist(),
            "bin_centers": bin_centers.tolist(),
            "predicted_probs": predicted_bin_means,
            "actual_fractions": actual_bin_means,
            "counts": bin_counts,
            "ideal": ideal,
            "ece": float(ece),
            "total_samples": len(predicted_probs),
        }

    # ── Helper methods ───────────────────────────────────────────────────────

    def _call_llm(self, prompt: str, model: str, language: str) -> str:
        """Call the LLM via AIRouter with timeout and retry support."""
        import signal

        class TimeoutError(Exception):
            pass

        def _timeout_handler(signum, frame):
            raise TimeoutError(f"LLM call timed out after {self._timeout}s")

        last_error = None
        for attempt in range(self._max_retries + 1):
            try:
                # Set timeout alarm (Unix only)
                if hasattr(signal, "SIGALRM") and attempt == 0:
                    signal.signal(signal.SIGALRM, _timeout_handler)
                    signal.alarm(int(self._timeout))

                try:
                    from scripts.ai_router import AIRouter
                    router = AIRouter()
                    result = router.chat(
                        user_input=prompt,
                        model=model,
                        temperature=0.3,
                        max_tokens=4096,
                    )
                    return result.response
                finally:
                    if hasattr(signal, "SIGALRM") and attempt == 0:
                        signal.alarm(0)  # Cancel alarm
            except TimeoutError as exc:
                last_error = exc
                logger.warning(f"LLM call attempt {attempt + 1} timed out ({self._timeout}s)")
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                logger.warning(f"LLM call attempt {attempt + 1} failed: {exc}")

        # All attempts exhausted
        raise RuntimeError(
            f"LLM review call failed after {self._max_retries + 1} attempts. "
            f"Last error: {last_error}"
        ) from last_error

    def _cache_key(self, content: str, venue: str) -> str:
        """Generate a cache key for a paper review."""
        import hashlib
        key_str = f"{venue}:{content[:200]}"
        return hashlib.sha256(key_str.encode()).hexdigest()[:16]

    def _cache_path(self, content: str, venue: str) -> Path:
        return self.cache_dir / f"{venue}_{self._cache_key(content, venue)}.json"

    def _load_cache(self, content: str, venue: str) -> ReviewResult | None:
        """Load cached review if exists and not expired (7 days)."""
        cache_path = self._cache_path(content, venue)
        if not cache_path.exists():
            return None
        age_days = (time.time() - cache_path.stat().st_mtime) / 86400
        if age_days > 7:
            return None
        try:
            with open(cache_path) as f:
                data = json.load(f)
            findings = [
                ReviewFinding.from_dict(item, default_id=f"F{i}")
                for i, item in enumerate(data.get("findings", []), start=1)
                if isinstance(item, Mapping)
            ]
            editing = [
                ReviewFinding.from_dict(
                    item, default_id=f"E{i}", default_channel="editing"
                )
                for i, item in enumerate(data.get("editing_comments", []), start=1)
                if isinstance(item, Mapping)
            ]
            fix_plan = [
                PrioritizedFixItem.from_dict(item)
                for item in data.get("prioritized_fix_plan", [])
                if isinstance(item, Mapping)
            ]
            return ReviewResult(
                scores={
                    k: ReviewScore(**v) for k, v in data.get("scores", {}).items()
                },
                findings=findings,
                editing_comments=editing,
                prioritized_fix_plan=fix_plan,
                **{
                    k: v
                    for k, v in data.items()
                    if k not in ("scores", "findings", "editing_comments", "prioritized_fix_plan")
                },
            )
        except Exception as exc:
            logger.debug("Failed to load review cache %s: %s", cache_path, exc)
            return None

    def _save_cache(self, content: str, venue: str, result: ReviewResult):
        """Save review result to cache."""
        try:
            with open(self._cache_path(content, venue), "w") as f:
                json.dump(result.to_dict(), f, ensure_ascii=False, indent=2)
        except Exception as exc:
            logger.warning(f"Failed to save review cache: {exc}")

    # ── Comparison with rule-based checks ───────────────────────────────────

    def compare_with_rules(
        self,
        paper_content: str,
        rules_result: dict,
        venue: str | None = None,
    ) -> dict:
        """
        Compare LLM review with rule-based halt-rule check results.

        Useful for understanding where LLM and rules agree/disagree,
        which can guide calibration efforts.

        Parameters
        ----------
        paper_content : str
            The paper text.
        rules_result : dict
            Result from HaltRulesRegistry.validate(), e.g.
            {"passed": True, "violations": ["missing baseline comparison"]}
        venue : str, optional
            Venue for review format.

        Returns
        -------
        dict with comparison metrics:
            - llm_overall_score
            - rules_passed
            - agreement: whether LLM and rules agree on accept/reject
            - conflict_notes: where they disagree
        """
        review = self.review(paper_content, venue=venue, use_cache=False)

        threshold = VENUE_CONFIGS.get(venue or self.default_venue, VENUE_CONFIGS["ML"])
        llm_accept = review.overall_score >= threshold["threshold_accept"]
        rules_pass = rules_result.get("passed", True)

        return {
            "llm_overall_score": review.overall_score,
            "llm_recommendation": review.overall_recommendation,
            "llm_accept": llm_accept,
            "rules_passed": rules_pass,
            "rules_violations": rules_result.get("violations", []),
            "agreement": llm_accept == rules_pass,
            "conflict_notes": (
                "LLM and rules disagree: "
                f"LLM={'Accept' if llm_accept else 'Reject'}, "
                f"Rules={'Pass' if rules_pass else 'Fail'}"
                if llm_accept != rules_pass else
                "LLM and rules agree"
            ),
            "llm_scores": {k: v.score for k, v in review.scores.items()},
        }

    # ── Executable adversarial falsification delegation ─────────────────────

    def run_adversarial_falsification(
        self,
        df: Any,
        package: dict[str, Any] | None = None,
        *,
        design_type: str | None = None,
        spec: dict[str, Any] | None = None,
        include_attacks: list[str] | tuple[str, ...] | None = None,
        ledger: Any = None,
    ) -> Any:
        """Run executable econometric falsification attacks via ``AdversarialRefereeAgent``."""
        return run_adversarial_falsification(
            df,
            package,
            design_type=design_type,
            spec=spec,
            include_attacks=include_attacks,
            ledger=ledger,
        )


def _md_cell(value: Any) -> str:
    """Escape pipes and newlines for safe Markdown table cells."""
    return str(value or "").replace("\r\n", " ").replace("\n", " ").replace("|", "\\|").strip()


def _resolve_report_language(
    review: ReviewResult,
    venue: str | None = None,
    language: str | None = None,
) -> str:
    if language:
        return "zh" if str(language).lower().startswith("zh") else "en"
    meta_lang = str(review.metadata.get("language") or "").lower()
    if meta_lang:
        return "zh" if meta_lang.startswith("zh") else "en"
    resolved_venue = venue or str(review.metadata.get("venue") or "")
    cfg = VENUE_CONFIGS.get(resolved_venue)
    if cfg and cfg.get("language"):
        return str(cfg["language"])
    return "en"


def _effective_findings(review: ReviewResult) -> tuple[list[ReviewFinding], list[ReviewFinding]]:
    """Return substantive findings and editing comments, synthesizing from weaknesses if empty."""
    substantive = list(review.findings)
    editing = list(review.editing_comments)
    if not substantive and review.weaknesses:
        for idx, text in enumerate(review.weaknesses, start=1):
            substantive.append(
                ReviewFinding(
                    finding_id=f"F{idx}",
                    severity="major",
                    category="identification",
                    anchor="Manuscript (unspecified)",
                    verification_status="unverified",
                    recommended_fix=text,
                    title=text[:120],
                    evidence_type="absence_scope",
                    evidence=text,
                    concern=text,
                    channel="substantive",
                )
            )
    substantive.sort(key=lambda f: _SEVERITY_ORDER.get(f.severity, 1))
    editing.sort(key=lambda f: _SEVERITY_ORDER.get(f.severity, 2))
    return substantive, editing


def render_referee_report_markdown(
    review: ReviewResult,
    *,
    venue: str | None = None,
    language: str | None = None,
    include_editing_comments: bool = True,
) -> str:
    """Render an econ-review-grade Markdown referee report.

    Produces clearly separated sections:
      1. Referee Report (substantive evaluation & severity-ordered comments)
      2. Editing Comments (mechanical/notation/copyediting items, separated from substance)
      3. Findings Ledger (structured evidence-grounded table)
      4. Prioritized Fix Plan (P0 fatal / P1 major / P2 minor & editing)
    """
    lang = _resolve_report_language(review, venue=venue, language=language)
    resolved_venue = venue or str(review.metadata.get("venue") or "Journal")
    substantive, editing = _effective_findings(review)
    fix_plan = (
        list(review.prioritized_fix_plan)
        if review.prioritized_fix_plan
        else build_prioritized_fix_plan(substantive, editing)
    )
    all_ledger = substantive + editing

    lines: list[str] = []

    if lang == "zh":
        lines.append(f"# 匿名审稿意见书 — {resolved_venue}")
        lines.append("")
        lines.append(f"- **审稿结论建议**: {review.overall_recommendation}")
        lines.append(f"- **综合评分**: {review.overall_score:.1f} / 10.0")
        lines.append(f"- **审稿置信度**: {review.confidence:.2f}")
        lines.append("")

        if review.summary:
            lines.append("## 总体评价")
            lines.append("")
            lines.append(review.summary)
            lines.append("")

        if review.scores:
            lines.append("## 分维度评分")
            lines.append("")
            lines.append("| 维度 | 评分 | 置信度 | 评述 |")
            lines.append("|------|------|--------|------|")
            for dim, sc in review.scores.items():
                lines.append(
                    f"| {_md_cell(dim)} | {sc.score:.1f} | {sc.confidence:.2f} | {_md_cell(sc.reasoning)} |"
                )
            lines.append("")

        if review.strengths:
            lines.append("## 主要优点")
            lines.append("")
            for item in review.strengths:
                lines.append(f"- {item}")
            lines.append("")

        lines.append("## 实质性审稿意见（Referee Report）")
        lines.append("")
        if substantive:
            for item in substantive:
                heading = item.title or item.concern or item.recommended_fix or item.finding_id
                lines.append(
                    f"### [{item.finding_id}] ({item.severity.upper()} / {item.category}) {heading}"
                )
                lines.append("")
                if item.anchor:
                    lines.append(f"- **锚点位置**: {item.anchor}")
                if item.evidence:
                    lines.append(f"- **核验依据 ({item.evidence_type})**: {item.evidence}")
                if item.concern:
                    lines.append(f"- **核心关切**: {item.concern}")
                if item.recommended_fix:
                    lines.append(f"- **修改建议**: {item.recommended_fix}")
                if item.resolved_when:
                    lines.append(f"- **验收标准**: {item.resolved_when}")
                lines.append(f"- **核验状态**: `{item.verification_status}` | **状态**: [Pending]")
                lines.append("")
        elif review.detailed_feedback:
            lines.append(review.detailed_feedback)
            lines.append("")
        else:
            lines.append("暂无实质性问题记录。")
            lines.append("")

        if include_editing_comments:
            lines.append("## 文字与格式编辑意见（Editing Comments）")
            lines.append("")
            if editing:
                for item in editing:
                    heading = item.title or item.recommended_fix or item.finding_id
                    lines.append(f"- **[{item.finding_id}]** ({item.anchor or '全文'}): {heading}")
                    if item.recommended_fix and item.recommended_fix != heading:
                        lines.append(f"  - 修改建议: {item.recommended_fix}")
            else:
                lines.append("无独立文字或格式编辑意见。")
            lines.append("")

        lines.append("## 证据锚定问题台账（Findings Ledger）")
        lines.append("")
        lines.append("| 编号 | 严重程度 | 通道 | 维度 | 锚点 | 核验状态 | 建议修复 |")
        lines.append("|------|----------|------|------|------|----------|----------|")
        for item in all_ledger:
            lines.append(
                f"| {_md_cell(item.finding_id)} | {_md_cell(item.severity)} | "
                f"{_md_cell(item.channel)} | {_md_cell(item.category)} | "
                f"{_md_cell(item.anchor or '—')} | {_md_cell(item.verification_status)} | "
                f"{_md_cell(item.recommended_fix or item.title)} |"
            )
        lines.append("")

        lines.append("## 分级修改行动计划（Prioritized Fix Plan）")
        lines.append("")
        tier_headers_zh = [
            ("P0", "### P0 — 致命/否决性问题（投稿前必须解决）"),
            ("P1", "### P1 — 主要修改项（显著影响核心结论）"),
            ("P2", "### P2 — 次要问题与文字润色"),
        ]
        for tier, header in tier_headers_zh:
            tier_items = [p for p in fix_plan if p.priority == tier]
            if not tier_items:
                continue
            lines.append(header)
            lines.append("")
            for p in tier_items:
                anchor_txt = f" [{p.anchor}]" if p.anchor else ""
                done_txt = f" （验收标准：{p.resolved_when}）" if p.resolved_when else ""
                lines.append(
                    f"- [ ] **{p.finding_id}** ({p.category}){anchor_txt}: {p.action}{done_txt}"
                )
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"

    # English (AER / QJE / JPE / Econometrica / JF / JFE / RFS / general)
    lines.append(f"# Referee Report — {resolved_venue}")
    lines.append("")
    lines.append(f"- **Editorial Recommendation**: {review.overall_recommendation}")
    lines.append(f"- **Overall Score**: {review.overall_score:.1f} / 10.0")
    lines.append(f"- **Confidence**: {review.confidence:.2f}")
    lines.append("")

    if review.summary:
        lines.append("## Summary")
        lines.append("")
        lines.append(review.summary)
        lines.append("")

    if review.scores:
        lines.append("## Dimension Scores")
        lines.append("")
        lines.append("| Dimension | Score | Confidence | Reasoning |")
        lines.append("|-----------|-------|------------|-----------|")
        for dim, sc in review.scores.items():
            lines.append(
                f"| {_md_cell(dim)} | {sc.score:.1f} | {sc.confidence:.2f} | {_md_cell(sc.reasoning)} |"
            )
        lines.append("")

    if review.strengths:
        lines.append("## Strengths")
        lines.append("")
        for item in review.strengths:
            lines.append(f"- {item}")
        lines.append("")

    lines.append("## Substantive Referee Comments")
    lines.append("")
    if substantive:
        for item in substantive:
            heading = item.title or item.concern or item.recommended_fix or item.finding_id
            lines.append(
                f"### [{item.finding_id}] ({item.severity.upper()} / {item.category}) {heading}"
            )
            lines.append("")
            if item.anchor:
                lines.append(f"- **Anchor**: {item.anchor}")
            if item.evidence:
                lines.append(f"- **Evidence ({item.evidence_type})**: {item.evidence}")
            if item.concern:
                lines.append(f"- **Concern**: {item.concern}")
            if item.recommended_fix:
                lines.append(f"- **Suggestions**: {item.recommended_fix}")
            if item.resolved_when:
                lines.append(f"- **Resolved When**: {item.resolved_when}")
            lines.append(
                f"- **Verification**: `{item.verification_status}` | **Status**: [Pending]"
            )
            lines.append("")
    elif review.detailed_feedback:
        lines.append(review.detailed_feedback)
        lines.append("")
    else:
        lines.append("No substantive issues recorded.")
        lines.append("")

    if include_editing_comments:
        lines.append("## Editing Comments")
        lines.append("")
        if editing:
            for item in editing:
                heading = item.title or item.recommended_fix or item.finding_id
                lines.append(f"- **[{item.finding_id}]** ({item.anchor or 'Manuscript'}): {heading}")
                if item.recommended_fix and item.recommended_fix != heading:
                    lines.append(f"  - Suggested edit: {item.recommended_fix}")
        else:
            lines.append("No separate editing or copyediting comments.")
        lines.append("")

    lines.append("## Findings Ledger")
    lines.append("")
    lines.append("| ID | Severity | Channel | Category | Anchor | Verification | Recommended Fix |")
    lines.append("|----|----------|---------|----------|--------|--------------|-----------------|")
    for item in all_ledger:
        lines.append(
            f"| {_md_cell(item.finding_id)} | {_md_cell(item.severity)} | "
            f"{_md_cell(item.channel)} | {_md_cell(item.category)} | "
            f"{_md_cell(item.anchor or '—')} | {_md_cell(item.verification_status)} | "
            f"{_md_cell(item.recommended_fix or item.title)} |"
        )
    lines.append("")

    lines.append("## Prioritized Fix Plan")
    lines.append("")
    tier_headers_en = [
        ("P0", "### P0 — Fatal / Dispositive (Must Fix Before Submission)"),
        ("P1", "### P1 — Major Revisions (Material Impact on Headline Claims)"),
        ("P2", "### P2 — Minor & Editing Polish"),
    ]
    for tier, header in tier_headers_en:
        tier_items = [p for p in fix_plan if p.priority == tier]
        if not tier_items:
            continue
        lines.append(header)
        lines.append("")
        for p in tier_items:
            anchor_txt = f" [{p.anchor}]" if p.anchor else ""
            done_txt = f" (Resolved when: {p.resolved_when})" if p.resolved_when else ""
            lines.append(
                f"- [ ] **{p.finding_id}** ({p.category}){anchor_txt}: {p.action}{done_txt}"
            )
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def run_adversarial_falsification(
    df: Any,
    package: dict[str, Any] | None = None,
    *,
    design_type: str | None = None,
    spec: dict[str, Any] | None = None,
    include_attacks: list[str] | tuple[str, ...] | None = None,
    ledger: Any = None,
) -> Any:
    """Optional executable falsification helper delegating to ``AdversarialRefereeAgent``.

    100% backward compatible: lazily imports ``scripts.core.adversarial_referee`` only
    when invoked.
    """
    from scripts.core.adversarial_referee import AdversarialRefereeAgent

    agent = AdversarialRefereeAgent()
    return agent.run(
        df,
        package,
        design_type=design_type,
        spec=spec,
        include_attacks=include_attacks,
        ledger=ledger,
    )


# ─────────────────────────────────────────
# CLI entry point
# ─────────────────────────────────────────
def _cli() -> int:
    import argparse

    parser = argparse.ArgumentParser(
        prog="llm_reviewer.py",
        description=(
            "LLM-based paper reviewer. Reads a draft (.md/.tex/.txt) and emits a "
            "structured 6-dimension scorecard as JSON."
        ),
    )
    parser.add_argument("--draft", required=True, help="Path to draft file (.md/.tex/.txt)")
    parser.add_argument(
        "--venue", default="SSRN",
        help="Target venue (e.g. JF, JFE, 经济研究, 金融研究, SSRN). Default: SSRN",
    )
    parser.add_argument(
        "--language", default="en", choices=["en", "zh"],
        help="Draft language (default: en)",
    )
    parser.add_argument(
        "--output-json", default=None,
        help="Write the full review JSON to this path (default: stdout summary)",
    )
    parser.add_argument(
        "--no-llm", action="store_true",
        help="Disable LLM judging (use heuristic-only review; safe for CI without API key)",
    )
    args = parser.parse_args()

    draft_path = Path(args.draft)
    if not draft_path.is_file():
        print(f"ERROR: draft file not found: {draft_path}", file=sys.stderr)
        return 2
    paper_text = draft_path.read_text(encoding="utf-8", errors="replace")

    # When --no-llm is set, build a deterministic heuristic ReviewResult
    # directly. This avoids the LLM call and is safe for CI without API keys.
    if args.no_llm:
        from scripts.core.llm_reviewer import (  # type: ignore
            ReviewScore,
            ReviewResult,
        )
        # Crude heuristic: longer drafts score higher on rigor; novelty defaults
        # to a neutral 5/10; everything else is a function of length.
        word_count = len(paper_text.split())
        rigor = min(8, max(3, int(word_count / 1500) + 4))
        novelty = 5
        clarity = min(8, max(3, int(word_count / 2000) + 5))
        repro = 4
        significance = 5
        fit = 5
        scores = {
            "methodology_rigor": ReviewScore(score=rigor, confidence=0.3, reasoning=f"{word_count} words; heuristic."),
            "novelty": ReviewScore(score=novelty, confidence=0.3, reasoning="Heuristic (no LLM)."),
            "clarity": ReviewScore(score=clarity, confidence=0.3, reasoning=f"{word_count} words; heuristic."),
            "reproducibility": ReviewScore(score=repro, confidence=0.3, reasoning="Heuristic (no LLM)."),
            "significance": ReviewScore(score=significance, confidence=0.3, reasoning="Heuristic (no LLM)."),
            "fit": ReviewScore(score=fit, confidence=0.3, reasoning="Heuristic (no LLM)."),
        }
        avg = sum(s.score for s in scores.values()) / len(scores)
        review = ReviewResult(
            scores=scores,
            overall_score=avg,
            overall_recommendation=(
                "Accept" if avg >= 7 else "Reject" if avg < 4 else "Weak Accept"
            ),
            summary=f"Heuristic review of {word_count} words (no LLM invoked).",
            strengths=["--no-llm: heuristic only."],
            weaknesses=["--no-llm: did not invoke LLM; scores are placeholders."],
            detailed_feedback="",
            confidence=0.3,
            metadata={"mode": "no-llm-heuristic", "word_count": word_count, "venue": args.venue, "language": args.language},
        )
    else:
        reviewer = LLMReviewer(
            judge_model="gpt-4o",
            default_venue=args.venue,
            enable_cache=True,
        )
        review = reviewer.review(
            paper_content=paper_text,
            venue=args.venue,
            language=args.language,
        )
    payload = {
        "venue": getattr(review, "venue", args.venue),
        "language": getattr(review, "language", args.language),
        "overall_recommendation": review.overall_recommendation,
        "aggregate_score": getattr(review, "overall_score", None) or getattr(review, "aggregate_score", None),
        "scores": {
            k: {"score": v.score, "justification": v.reasoning}
            for k, v in review.scores.items()
        },
        "strengths": review.strengths,
        "weaknesses": review.weaknesses,
    }
    if args.output_json:
        Path(args.output_json).write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )
    print(json.dumps(payload, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(_cli())
