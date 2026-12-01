# How to Cite FinAI Research Workflow

> **Recommended citation styles for academic papers**.
> If you used FinAI in a published paper or working paper, please cite it via the Zenodo DOI below.
>
> Last updated: 2026-12-01 (`v0.6.1`)

---

## 1. BibTeX (most common)

```bibtex
@software{finai_research_workflow_2026,
  author    = {{csmar432}},
  title     = {{FinAI Research Workflow: An End-to-End Trustworthy AI Pipeline for Economic and Financial Research}},
  year      = {2026},
  month     = dec,
  version   = {0.6.1},
  url       = {https://github.com/csmar432/finai-research},
  doi       = {10.5281/zenodo.21262689},
  note      = {43 MCP data servers, 63 econometric method modules, 18 AI skills, 30 journal templates, 36 IDE/agent harnesses}
}
```

> **Note**: Zenodo DOI is permanently registered at `10.5281/zenodo.21262689`.
> Each GitHub Release automatically archives a versioned snapshot on Zenodo.

## 2. APA (7th edition)

```text
csmar432. (2026). FinAI Research Workflow (Version 0.6.1) [Computer software]. Zenodo.
https://doi.org/10.5281/zenodo.21262689
```

## 3. Chicago (Author-Date)

```text
csmar432. 2026. "FinAI Research Workflow." Version 0.6.1.
https://github.com/csmar432/finai-research (DOI: 10.5281/zenodo.21262689).
```

## 4. MLA (9th edition)

```text
csmar432. "FinAI Research Workflow." Version 0.6.1, 2026,
https://github.com/csmar432/finai-research.
```

## 5. IEEE

```text
[1] csmar432, "FinAI Research Workflow: An End-to-End Trustworthy AI Pipeline
    for Economic and Financial Research," Version 0.6.1, 2026.
    [Online]. Available: https://github.com/csmar432/finai-research
```

## 6. GB/T 7714（中国国家标准，适用于中文学术期刊）

```text
csmar432. FinAI Research Workflow: An End-to-End Trustworthy AI Pipeline for
Economic and Financial Research (Version 0.6.1)[CP/OL]. (2026-12-01).
https://github.com/csmar432/finai-research. DOI: 10.5281/zenodo.21262689.
```

---

## Citation Style Selection

| Venue | Recommended style |
|---|---|
| 经济研究 / 金融研究 / 管理世界 | GB/T 7714 + 脚注注明软件版本与模块 |
| AER / Journal of Finance / JFE / RFS | Chicago Author-Date + version + DOI/URL |
| NeurIPS / ICML / AAAI | BibTeX + version + commit hash |
| arXiv preprint | BibTeX (`@software` entry) + Zenodo DOI |
| 内部工作论文 (Working paper) / 政策报告 | APA + version + access date |

---

## What to Include in Citations

1. **Version number** (e.g., `0.6.1`) — critical for reproducibility
2. **Zenodo DOI (`10.5281/zenodo.21262689`) & GitHub URL**
3. **Commit hash** (optional, recommended in replication README)
4. **Key modules used** (in footnote, optional) — e.g.,
   "Staggered DID estimation and HonestDiD bounds were verified using `ModernDiDEngine` and `NumericLedger` in FinAI Research Workflow v0.6.1."

---

## Citing Specific Modules

```bibtex
@misc{finai_modern_did,
  author = {{csmar432}},
  title  = {{ModernDiDEngine: Callaway-Sant'Anna, Sun-Abraham, Borusyak-Jaravel-Spinks,
             Goodman-Bacon, and HonestDiD Estimators}},
  year   = {2026},
  url    = {https://github.com/csmar432/finai-research/blob/main/scripts/research_framework/modern_did.py},
  note   = {Part of FinAI Research Workflow v0.6.1}
}
```

---

## License

FinAI Research Workflow is released under the **MIT License**.
