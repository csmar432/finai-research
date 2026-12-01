# fin-paper-draft — 论文正文写作

根据 `PAPER_OUTLINE.md` 大纲和 `REFINED_DESIGN.md` 研究设计，生成完整的论文正文草稿（英文/中文），覆盖 Introduction 到 Conclusion 所有章节。

## 功能

### 章节覆盖

| 章节 | 中文期刊 | 英文期刊 |
|------|---------|---------|
| Abstract | 摘要 | Abstract |
| Introduction | 引言 | Introduction |
| Literature & Hypotheses | 文献综述与假说 | Literature Review + Hypotheses Development |
| Data & Methodology | 数据与研究设计 | Data & Methodology |
| Empirical Results | 实证结果 | Empirical Results |
| Robustness | 稳健性检验 | Robustness Checks |
| Conclusion | 结论 | Conclusion |
| References | 参考文献 | References |

### LaTeX 输出与 v0.4/v0.5 零幻觉写作契约

- **顶刊模板**：`AER`（`templates/latex/aer.tex`）与《经济研究》（`templates/latex/jingji_yanjiu.tex`）等 30 套模板
- **零数值幻觉宏绑定**：`NumericLedger`（`scripts/core/numeric_provenance.py`）通过 `\empval{}` 绑定实证数值，杜绝手抄漂移
- **反 DOI 劫持核验**：`ClaimCitationAuditor` / `CitationVerifier`（`scripts/core/citation_verifier.py`）核查 DOI、撤稿与主张一致性
- **AEA Data Editor 复现包**：`scripts/core/replication_package.py`（`generate_aea_readme`）生成 `README.md` 与 SHA-256 校验清单

### 核心脚本

- `scripts/research_framework/report_generator.py` — LaTeX 报告生成
- `scripts/journal_template.py` — 期刊模板系统（AER / 经济研究 / JF / JFE / RFS）
- `scripts/core/numeric_provenance.py` — `NumericLedger` (`\empval{}`)
- `scripts/core/citation_verifier.py` — `ClaimCitationAuditor` / `CitationVerifier`
- `scripts/core/replication_package.py` — AEA Data Editor 复现包生成

## 输出

各章节 `.tex` 文件：
- `introduction.tex`
- `literature.tex`
- `methodology.tex`
- `results.tex`
- `conclusion.tex`
- `references.bib`

## 调用方式

```
"帮我写Introduction部分，关于DID方法研究关税对A股企业创新的影响"
```
