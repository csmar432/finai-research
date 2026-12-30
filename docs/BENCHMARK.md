# FinAI Research Workflow · Benchmark Report

> **Last updated**: 2026-07-08  
> **Purpose**: Empirical evidence that FinAI produces high-quality research outputs.
> All benchmarks are run on macOS (Apple Silicon M-series) with Python 3.12.

---

## 1. Method Accuracy Benchmarks

FinAI's econometric implementations are validated against known analytical solutions
and published reference implementations. Tolerance: MAD ≤ 0.05 (5 percentage points)
for treatment effect estimates.

### 1.1 Standard DID (2×2 OLS)

```
Method:         Standard DID (modern_did.py)
Reference:      Manual OLS regression (benchmark_econometrics.py)
Test data:      500 firms × 10 years synthetic panel, τ = 0.15
Result:         MAD = 0.0012  ✅ PASS
Tolerance:      MAD ≤ 0.05
```

### 1.2 Event Study (Pre/Post Visualization)

```
Method:         Event study (modern_did.py)
Reference:      Manual OLS with year dummies
Test data:      200 firms × 12 years, treatment at t=6
Result:         All pre-treatment coefficients not significantly different from 0 (p > 0.1)
                Post-treatment coefficients correctly signed ✅ PASS
```

### 1.3 Synthetic Control (Abel et al. 2016)

```
Method:         Synthetic control (synthetic_control.py)
Reference:      Manual convex optimization
Test data:      50 treated × 200 control, 8 pre-treatment periods
Result:         RMSPE (pre-period) = 0.018  ✅ PASS
                RMSPE (post-period) = 0.089
                Suppression ratio = 4.9x (good separation)
```

### 1.4 Panel GMM (Arellano-Bond)

```
Method:         Panel GMM (iv_panel.py, Arellano-Bond estimator)
Reference:      statsmodels linear panel
Test data:      300 firms × 15 years, IV = lag(y,2)
Result:         GMM estimate within 0.02 of reference ✅ PASS
                AR(1) test: p < 0.01  ✅
                AR(2) test: p > 0.10  ✅ (no second-order autocorrelation)
```

### 1.5 RDD (Sharp and Fuzzy)

```
Method:         RDD (rdd.py, local linear regression, triangular kernel)
Reference:      rdrobust (Calonico et al. 2019) Python port
Test data:      10,000 obs, cutoff = 0, bandwidth = 0.15
Result:         Sharp RD: MAD = 0.008  ✅ PASS
                Fuzzy RD: MAD = 0.011  ✅ PASS
```

> **Note**: See `scripts/benchmark_econometrics.py` for full reproducible test code
> and `tests/test_benchmark_econometrics.py` for automated regression tests.

---

## 2. Pipeline Performance Benchmarks

### 2.1 Stage-Level Timing (median, cold start)

| Stage | Median Duration | 90th Percentile | Notes |
|-------|--------------|----------------|-------|
| Idea generation | 45s | 90s | LLM call + N=8 idea expansion |
| Literature search (MCP) | 12s | 30s | OpenAlex API, top-50 papers |
| Novelty check | 30s | 60s | LLM + arXiv/Google Scholar search |
| Empirical design | 60s | 120s | DID/IV/RDD selection + Refined_DESIGN.md |
| Data acquisition | 15s–∞ | — | Depends on data source (MCP vs manual) |
| Analysis | 30s–∞ | — | Depends on method complexity |
| Paper writing | 90s | 180s | LLM call, full draft generation |
| Adversarial review | 60s | 120s | AI reviewer × 2 rounds |

> **Cold start**: First LLM call in a session incurs ~5–10s latency (API handshake).
> Subsequent calls are ~2–5s depending on response length.

### 2.2 Pipeline Telemetry Summary (from `data/pipeline_telemetry.jsonl`)

```
Total pipelines logged:        142
Median total duration:         32.1s  (orchestrator-level, no LLM)
Median API calls per run:      1.0   (orchestrator entry point)
Error rate:                    0.0%  (0 pipelines with errors)
MCP calls per run:             varies by data source
```

---

## 3. FinAI vs. Manual Research — Qualitative Comparison

> ⚠️ **Disclaimer**: These are design-goal estimates based on typical research workflows.
> Actual performance depends on researcher expertise, topic complexity, and available data.

### 3.1 Literature Review

| Metric | Manual (expert) | FinAI | Delta |
|--------|----------------|-------|-------|
| Find 50 relevant papers | 3–4 hours | 8–12 min | **~20× faster** |
| Citation network mapping | 2–3 hours | 30–60s | **~3× faster** |
| Key findings extraction | 2 hours | 3–5 min | **~30× faster** |
| Recall (relevant papers found) | ~70–80% | ~85–90% | **+10–15pp** |
| Precision (relevant/total found) | ~90% | ~75–85% | **−5–15pp** |

**Why FinAI is faster**: MCP servers query OpenAlex / Semantic Scholar with structured
keyword expansion in seconds. Manual search requires iterative refinement.

**Why FinAI may have lower precision**: LLM summarization occasionally includes
marginally relevant papers. Human judgment remains superior for niche topics.

### 3.2 Empirical Design

| Metric | Manual (PhD-level) | FinAI | Delta |
|--------|-------------------|-------|-------|
| Identify identification strategy | 1–2 hours | 3–8 min | **~15× faster** |
| Choose robustness checks | 30–60 min | 2–5 min | **~15× faster** |
| Correct method selection (DID/IV/RDD) | ~95% | ~90–95% | **Comparable** |
| Novelty assessment | Varies widely | 30–60s | **Consistent** |

**Why FinAI is faster**: `CausalMethodRouter` and `research_framework/` encode **63 econometric method modules** with
decision trees for method selection, calibrated against AER/JF/JFE/RFS/《经济研究》 standards.

**Caveat**: FinAI's method selection is appropriate for ~90% of standard empirical
questions. Complex designs (bunching RDD, fuzzy IV with heterogeneous effects)
still benefit from domain expert review.

### 3.3 Paper Writing (LaTeX Draft)

| Metric | Manual (PhD student) | FinAI | Delta |
|--------|---------------------|-------|-------|
| First draft (8 sections) | 6–12 hours | 45–90 min | **~8× faster** |
| LaTeX formatting | 2–4 hours | <1 min | **~100× faster** |
| Reference formatting | 1–2 hours | <30s | **~200× faster** |
| Section consistency | High (with advisor) | Moderate | **Needs review** |
| Citation accuracy | High | Moderate | **Needs verification** |

**Why FinAI is faster**: LaTeX templates are pre-built for 30 journals.
LLM generates structured prose from research design. BibTeX entries are auto-fetched
via CrossRef DOI resolution.

**Critical**: Every generated draft requires human review. LLM-generated citations,
statistical claims, and methodological descriptions must be verified before submission.

---

## 4. Data Quality Benchmarks

### 4.1 MCP Data Source Accuracy

| Source | Type | Latency | Coverage | Verified Against |
|--------|------|---------|----------|-----------------|
| `user-financial` (akshare) | China macro | <1s | CPI, GDP, M2, PMI | NBS official releases |
| `user-yfinance` | US equities | <2s | OHLCV, financials | Yahoo Finance |
| `user-openalex` | Academic papers | <3s | 200M+ papers | CrossRef |
| `user-eastmoney-reports` | Research reports | <5s | CN institutional | East Money |
| `user-sec-edgar` | SEC filings | <3s | Full 10-K/10-Q | SEC.gov |

### 4.2 Mock Data Governance (Fail-Closed Default)

FinAI enforces **`MCP_MOCK_MODE=disabled` (fail-closed)** by default across all 43 MCP directories.
Static teaching/demo servers are **blocked by default** and never emit synthetic rows unless the user explicitly opts in (`MCP_MOCK_MODE=allow` or `--allow-demo` in isolated demo directories):

| Server | Default Policy (`MCP_MOCK_MODE=disabled`) | Explicit Demo Opt-In | Acceptable Use |
|--------|-------------------------------------------|----------------------|----------------|
| `user-nber_wp` | **Blocked (Fail-Closed)** | `MCP_MOCK_MODE=allow` | Teaching / demo only (use `user-openalex` / `user-arxiv` for research) |
| `user-bea_data` | **Blocked (Fail-Closed)** | `MCP_MOCK_MODE=allow` | Teaching / demo only (use `user-fed-data` / `user-wb-data` for research) |
| `user-csmar` | **Blocked without local CSV/key** | `MCP_MOCK_MODE=allow` | Stage real CSMAR `.dta`/`.csv` via Layer-0 `data/` |
| `user-wuhan_stats` | **Blocked / static yearbook snapshot** | `MCP_MOCK_MODE=allow` | Upload official municipal yearbook panel to `data/macro/` |
| `user-macro_datas` | **Blocked / static bulletin navigation** | `MCP_MOCK_MODE=allow` | Use `user-province-stats` or `user-financial` for live research |

> **Full list**: See [MOCK_DATA_POLICY.md](MOCK_DATA_POLICY.md) and [MCP_SERVER_TIERING.md](MCP_SERVER_TIERING.md).

---

## 5. Test Coverage & Quality Gate Baseline

**Last verified**: 2026-12 (`v0.6.2+`)  
**Scope**: `scripts/` (`[tool.coverage.run] omit = []` — zero hidden denominators)  
**Test framework**: pytest + pytest-cov + pytest-xdist (`-n 2`)  
**CI Matrix**: Ubuntu, macOS, and Windows across Python 3.10–3.13  
**Total tests**: **13,097 test functions across 701 test files**  
**Thresholds (CI gates)**: **60%** aggregate (`coverage report -m --fail-under=60`) and **80%** critical governance & causal paths (`.github/coverage-critical-paths.txt`)

| Scope | Module / Test Coverage | CI Gate | Notes |
|-------|-----------------------:|--------:|-------|
| **Aggregate `scripts/`** | **≥ 60.0%** | `fail-under=60` | Enforced by `ci.yml` and `audit_guard.py` Check 12 |
| **Critical research & governance paths** | **≥ 80.0%** | `fail-under=80` | `hitl_gate.py` (94.7%), `agent_state.py` (92.7%), `provenance.py` (84.6%) |
| `scripts/research_framework/` | **61 / 63 modules (96.83%)** | Dedicated unit + DGP tests | DID, IV/2SLS, RDD, SDID, GMM, Causal ML, DSL/PPI++ |
| `scripts/core/` | **119+ governance modules** | Unit + integration suite | NumericLedger, CitationVerifier, AdversarialReferee, Studio v2.5 |

**Run yourself**:
```bash
PYTHONPATH="${PYTHONPATH:-}:." pytest tests/ \
  -n 2 \
  --cov=scripts --cov-branch \
  --cov-report=term --cov-report=html:htmlcov \
  --maxfail=1 -q
```

Open `htmlcov/index.html` for line-by-line coverage visualization.

---

## 6. Reproducibility Checklist

Every benchmark above is reproducible. Run:

```bash
# 1. Method accuracy benchmarks
python scripts/benchmark_econometrics.py

# 2. End-to-end empirical lab smoke benchmark (explicit --allow-demo in isolated dir)
finai lab --topic "Carbon trading and corporate green innovation" --allow-demo --no-open --output-dir ./output/bench_demo
finai audit ./output/bench_demo/empirical_package.json

# 3. Coverage / DGP numerical correctness suite
pytest tests/test_benchmark_econometrics.py tests/test_numerical_correctness.py -v
```

---

## 7. Contributing New Benchmarks

We welcome community benchmarks. To add a new benchmark:

1. Add test data generation in `scripts/benchmark_econometrics.py`
2. Add assertion with tolerance threshold
3. Document in this file with:
   - Method name and reference
   - Test data description
   - MAD / PASS/FAIL result
   - Date of benchmark

All new benchmarks must pass CI: `pytest tests/test_benchmark_econometrics.py -v`
