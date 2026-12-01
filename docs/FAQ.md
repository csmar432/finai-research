# FAQ & 故障排查指南（v0.6+）

> 本文档汇总「论文-研报工作流 · FinAI Research Workflow」安装、36 款 IDE 接入、数据源治理、63 个计量模块、`\empval{}` 论文写作与测试诊断中的常见问题。
> 最后更新：2026-12-01

---

## 目录

1. [安装、Python 版本与多宿主接入](#1-安装python-版本与多宿主接入)
2. [API Key 与 LLM 配置问题](#2-api-key-与-llm-配置问题)
3. [MCP 数据服务器与 Fail-Closed 策略](#3-mcp-数据服务器与-fail-closed-策略)
4. [本地面板、反代理洗白与数据获取](#4-本地面板反代理洗白与数据获取)
5. [因果推断、稳健性与 Studio v2.5](#5-因果推断稳健性与-studio-v25)
6. [零漂移写作、LaTeX 编译与反 DOI 劫持](#6-零漂移写作latex-编译与反-doi-劫持)
7. [对抗性审稿、测试套件与性能调优](#7-对抗性审稿测试套件与性能调优)

---

## 1. 安装、Python 版本与多宿主接入

### Q1：支持哪些 Python 版本与操作系统？`pip install` 报缺包怎么办？

FinAI 全面支持 **Python 3.10、3.11、3.12、3.13**，跨平台兼容 **macOS、Linux 与 Windows 10/11**。推荐使用虚拟环境安装 `extras` 依赖组：

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[extras]"          # 源码开发安装（推荐）
# 或从 PyPI 安装：pip install "finai-research-workflow[extras]"

# 可选：现代面板与敏感性计量扩展（linearmodels / honestdid）
pip install -e ".[econometrics]"
```

### Q2：运行脚本提示 `ModuleNotFoundError: No module named 'scripts'`？

在仓库根目录执行 `pip install -e ".[extras]"` 即可注册 `finai` 命令并自动配置包路径；或临时设置 `PYTHONPATH="$(pwd)"`。

### Q3：如何把 FinAI 一键接入 Claude Code、Codex、Cursor、Windsurf 或反重力（Antigravity）？

使用 `finai setup-ide`（支持全部 **36 款** IDE、VSCode 扩展、CLI Agent 与桌面客户端，默认 `--dry-run` 预览，加 `--apply` 非破坏式安全合并并自动生成 `.bak` 备份）：

```bash
finai setup-ide --detect
finai setup-ide --target all --profile academic --apply
finai doctor
```

---

## 2. API Key 与 LLM 配置问题

### Q4：提示未检测到可用 LLM API Key（如 `DEEPSEEK_API_KEY`）？

将 `.env.example` 复制为 `.env.local`（已被 `.gitignore` 忽略，不会泄露密钥），填入任一支持的 LLM Key：

```bash
cp .env.example .env.local
# 在 .env.local 中设置：
DEEPSEEK_API_KEY=sk-your-key
# 或 OPENAI_API_KEY / ANTHROPIC_API_KEY
```

运行 `finai doctor` 验证密钥已被正确识别。注意：**即使未配置 LLM Key，纯离线实证引擎 `finai lab` 与写稿门控 `finai audit` 依然可以正常运行**。

### Q5：没有 `TUSHARE_TOKEN` 能做中国 A 股企业实证研究吗？

可以，但必须遵守**反代理变量洗白规范**：
1. **推荐方案（Layer-0 本地面板优先）**：将高校/课题组下载的 CSMAR、Wind 或 CNRDS 面板文件（CSV / `.dta` / Parquet）放入 `data/` 目录或挂载至环境变量 `FINAI_EMPIRICAL_DATA_ROOT`，直接通过 `finai lab --panel data/your_panel.csv` 分析。
2. **免费公开接口补充**：安装 `pip install -e ".[extras]"` 后使用 `akshare` 个股公开报表或 `user-eastmoney-reports` 研报数据。
3. **严禁事项**：严禁用国家/省份宏观指标（如 `user-wb-data` / `user-imf-data`）或城市级汇总指标冒充企业微观被解释变量。

---

## 3. MCP 数据服务器与 Fail-Closed 策略

### Q6：MCP 服务器需要手动 `uvicorn` 或 `docker-compose up` 启动端口吗？

**不需要！** FinAI 的 43 个 MCP 服务器全部采用标准 **stdio（标准输入输出）协议**，由你的 IDE 或 CLI Agent 在调用工具时按需自动拉起子进程（不存在 `mcp_servers/docker-compose.yml`）。若需检查或更新注册状态：

```bash
python scripts/register_mcp_servers.py --list
finai setup-ide --target cursor --profile academic --apply
python scripts/mcp_schema_check.py
```

（若你希望在隔离的根级容器环境中运行整个工作流，可参考根目录 `docker-compose.yml` 与 `docs/DOCKER_INSTALL.md`。）

### Q7：为什么调用 `user-nber-wp`、`user-bea-data` 或未配 Key 的 `user-csmar`/`user-sipo` 会返回“模拟数据已被禁用”？

这是 FinAI 的 **P0 科研诚信保护机制（Fail-Closed）**。默认 `MCP_MOCK_MODE=disabled` 会拦截一切内置静态快照或无 Key 模拟演示分支，防止伪造或过时快照混入学术论文：
- 检索真实工作论文与期刊文献，请使用 **`user-openalex`（4亿+ 论文）**、**`user-arxiv`**、**`user-semantic-scholar`** 与 **`user-context7`**。
- 获取真实美国与全球宏观序列，请使用 **`user-fed-data`**、**`user-wb-data`**、**`user-imf-data`** 与 **`user-oecd-data`**。
- 仅在纯软件流程演示时，才可显式设置 `MCP_MOCK_MODE=allow` 或 `finai lab --allow-demo`。

---

## 4. 本地面板、反代理洗白与数据获取

### Q8：`ProxyLaunderingAuditor` 报错拦截了我的变量映射怎么办？

当研究主题声称检验“企业绿色发明专利”、“企业出口产品质量（海关 HS 级）”或“企业债券信用利差”，但输入列实际为地级市专利总数、海外业务收入占比或利息保障倍数时，`ProxyLaunderingAuditor` 会判定为**代理变量洗白（Proxy Laundering）**并阻断因果声称。请补充真实细粒度面板数据，或将论文题目与假说诚实收敛至当前数据所能支撑的构念层级。

---

## 5. 因果推断、稳健性与 Studio v2.5

### Q9：交错 DID 为什么不能只报告传统双向固定效应（TWFE）？

在分批试点政策（Staggered Adoption）下，若处理效应随时间或队列异质，传统静态 TWFE 会因“早期处理组充当晚期处理组对照”产生负权重偏误甚至符号反转。运行 `finai lab`（底层 `modern_did.py`）会自动并列估计 **Callaway-Sant'Anna (2021)**、**Sun-Abraham (2021)**、**Borusyak-Jaravel-Spinks (2024)**，输出 Goodman-Bacon 权重分解与 Rambachan-Roth `HonestDiD` 敏感性边界。

### Q10：如何在本地查看交互式回归表、平行趋势图和稳健性曲线？

`finai lab` 运行完成后会在输出目录生成单文件离线工作台 `empirical_explorer.html`（**Empirical Lab Studio v2.5**，支持 Light/Dark 主题切换、5 卡 KPI 顶栏与 SVG 悬停数值探针）：

```bash
finai studio output/empirical_explorer.html
```

### Q11：论文中包含大模型（LLM）打分构建的文本指标，如何避免审稿人质疑测量误差？

使用 `scripts/research_framework/dsl_ppi_econometrics.py` 中的 `StratifiedAuditSampler` 抽取少量人工精标金标准子集（如 200–500 条），再调用 `DSLEstimator`（Design-based Supervised Learning）或 `PPIRegressor`（PPI++）计算无偏点估计与有效标准误。

---

## 6. 零漂移写作、LaTeX 编译与反 DOI 劫持

### Q12：如何保证修改回归模型后，LaTeX 正文里的数字不会与表格不一致？

使用 `NumericLedger`（`scripts/core/numeric_provenance.py`）导出 `numeric_macros.tex`，在正文中一律用 `\empval{main_did_beta}` 等宏引用统计量，并在投稿前运行：

```bash
finai audit output/empirical_package.json
python scripts/paper_language_checker.py output/fin-manuscript/draft_v1/main.tex
```

### Q13：中文期刊模板（如《经济研究》）编译乱码或缺包怎么办？

中文期刊模板采用 `ctexart` 文档类与 UTF-8 编码，请使用 **XeLaTeX** 编译：

```bash
xelatex main.tex && bibtex main && xelatex main.tex && xelatex main.tex
```

macOS 推荐安装 `brew install --cask mactex-no-gui`（或 `tectonic`），Ubuntu/Debian 推荐安装 `texlive-xetex texlive-lang-chinese fonts-noto-cjk`。

### Q14：如何核查 `.bib` 参考文献是否存在伪造 DOI、撤稿论文或引文张冠李戴？

使用 `CitationVerifier` 与 `ClaimCitationAuditor`（`scripts/core/citation_verifier.py`）对 `.bib` 与 `.tex` 执行 OpenAlex + CrossRef + Semantic Scholar 三层交叉核验。

---

## 7. 对抗性审稿、测试套件与性能调优

### Q15：如何在投稿前模拟顶刊审稿人 #2 对论文和数据进行双重压测？

运行统一审稿命令，同时生成 `econ-review` 证据锚定问题台账（Findings Ledger + P0/P1/P2 修复计划）与 8 项可执行实证证伪压测报告：

```bash
finai review --draft output/fin-manuscript/draft_v1/main.tex --venue "经济研究" --adversarial --panel data/firm_panel.csv
```

### Q16：本地运行全量 pytest 测试套件（698 个测试文件）较慢或内存占用高怎么办？

推荐按模块或使用 `pytest-xdist` 并行分批执行：

```bash
# 快速运行核心门禁测试
pytest tests/test_cli.py tests/test_skills_and_econ_review_upgrade.py tests/test_ssot_consistency.py -q

# 并行执行全量测试（限制 worker 数量避免内存峰值）
pytest tests/ -n 4 -q --tb=short
```

---

## 常用诊断命令汇总

```bash
finai doctor                                  # 1. 全量环境、密钥与路径自检
finai setup-ide --detect                      # 2. 检测本机支持的 IDE / Agent Harness
python scripts/sync_skills.py --check         # 3. 校验 5 大宿主目录 18 个 Skills 零漂移
python scripts/audit_guard.py --offline       # 4. 运行 26 项项目完整性与防漂移检查
python scripts/mcp_schema_check.py            # 5. 验证 43 个 MCP 服务器工具 Schema
python scripts/journal_template.py --list     # 6. 查看全部 30 种中英日德期刊模板
```
