# 43 个 MCP 服务器分层与真实数据模式透明指南

> **更新日期**: 2026-12-01 (`v0.6.1`)
> **有效 MCP 目录总数**: **43 个**（位于 `mcp_servers/user_*/`，不含 `_shared/` 与 `__pycache__/`）
> **核心目标**: 消除平铺配置负担，诚实透明披露每一个服务器的**真实联网模式（Live API / 本地核验数据 / 需 Key 授权 / 静态演示快照）**，并提供正确的 `finai setup-ide` 与 `register_mcp_servers.py --profile` 命令。

---

## 1. 一键启用方式（4 档官方 Profile）

FinAI 使用 `config/mcp_profiles.json` 中的 **4 档 Profile** 管理服务器注册（**注意：`register_mcp_servers.py` 使用 `--profile` 参数，不存在旧版 `--tier`、`--server` 或 `--validate` 参数**）：

| Profile | 涵盖服务器数 | 启动耗时 | 内存占用 | 适用人群 | 推荐启用命令 |
|---|---:|---:|---:|---|---|
| `minimal` | 5 | ~1s | ~30 MB | 轻量笔记本 / 文献与本地工具体验 | `finai setup-ide --target all --profile minimal --apply` |
| `academic`（默认） | 15 | ~4s | ~100 MB | 硕博研究生与个人学者（全免费合规实时源） | `finai setup-ide --target all --profile academic --apply` |
| `quant` | 29 | ~8s | ~180 MB | 量化与机构研究者（含 Tushare / Wind / CSMAR 等） | `finai setup-ide --target all --profile quant --apply` |
| `full` | 40（共 43 目录，+3 opt-in） | ~12s | ~220 MB | 重度用户（除 3 个法律风险源外的全部 40 个活跃服务器） | `finai setup-ide --target all --profile full --apply` |

也可直接使用底层注册脚本管理经典 `.cursor/mcp.json`：

```bash
# 查看全部 43 个 MCP 目录的当前发现与注册状态
python scripts/register_mcp_servers.py --list

# 预览将写入的学术档位配置（不修改磁盘）
python scripts/register_mcp_servers.py --profile academic --dry-run

# 注册 academic 档位并清理不在该档位中的冗余项（自动备份原 mcp.json）
python scripts/register_mcp_servers.py --profile academic --prune
```

---

## 2. 全量 43 个 MCP 服务器真实数据模式分类（科研诚信透明披露）

为彻底杜绝“把静态演示数据误当成实时 API 写入论文”，FinAI 默认全局开启 **`MCP_MOCK_MODE=disabled`（Fail-Closed）**，并将全部 43 个服务器按真实数据行为透明划分为五类：

### 🟢 A 类：免 Key 实时公开 API 与本地确定性工具（20 个 — 开箱即用）

无需任何付费密钥即可返回真实外部 API 数据或执行本地确定性任务，适合直接用于学术研究：

| 服务器 ID | 数据源 / 后端 | 典型研究用途 | 依赖提示 |
|---|---|---|---|
| `user-openalex` | OpenAlex REST API | 全球 **4亿+** 学术论文元数据与引文网络 | 免 Key |
| `user-arxiv` | arXiv API | 经济学/金融学/CS 预印本检索 | 免 Key |
| `user-semantic-scholar` | Semantic Scholar API | 论文检索、TLDR 与高被引筛选 | 免 Key（配 Key 可提速） |
| `user-context7` | Context7 索引 | 论文与技术文档全文检索 | 免 Key |
| `user-wb-data` | World Bank API | 全球 200+ 经济体宏观发展指标 | 免 Key |
| `user-imf-data` | IMF SDMX-JSON API | 国际货币基金组织宏观与金融序列 | 免 Key（网络异常时默认 Fail-Closed） |
| `user-oecd-data` | OECD QNA SDMX-JSON API | OECD 成员国季度国民账户与经济指标 | 免 Key（网络异常时默认 Fail-Closed） |
| `user-fed-data` | 美联储公开数据 / FRED | 美国利率、通胀、就业与货币序列 | 免 Key（可选 `FRED_API_KEY`） |
| `user-sec-edgar` | SEC EDGAR API | 美股上市公司 10-K / 10-Q / 8-K 原文 | 免 Key |
| `user-yfinance` | Yahoo Finance | 美股/港股/ETF 行情、财报与期权链 | 需安装 `yfinance`（未装时 Fail-Closed） |
| `user-financial` | akshare + World Bank | 中国宏观（GDP/CPI/M2/PMI）与跨国指标 | 需安装 `akshare` |
| `user-eastmoney-reports` | 东方财富公开接口 | A 股券商研报、个股新闻、分析师排行 | 需安装 `akshare` |
| `user-enhanced-finance` | 公开外汇/航运/商品接口 | 外汇汇率、BDI 波罗的海干散货指数、大宗商品 | 需安装 `akshare` |
| `user-hubei-stats` | 公开统计接口 | 湖北省宏观与区域经济指标 | 需安装 `akshare` |
| `user-province-stats` | `data/national_province_data_2026.json` | 中国 31 省年度核验统计面板 | 本地核验数据集 |
| `user-macro-stats` | 公开宏观统计工具 | 基础宏观序列查询与转换 | 免 Key |
| `user-cryptocompare` | CryptoCompare 免费层 | BTC / ETH 等加密资产行情与历史序列 | 免 Key（可选 Key 提额） |
| `user-pandas-mcp` | 本地 Pandas 引擎 | 面板清洗、合并与描述性统计 | 本地确定性工具 |
| `user-latex-mcp` | 本地 LaTeX 检查器 | `.tex` 语法、宏包与环境平衡校验 | 本地确定性工具 |
| `user-filesystem-mcp` | 本地受控文件系统 | 研究输出与数据目录安全读写 | 本地确定性工具 |
| `user-playwright-mcp` | 本地 Playwright 浏览器 | 动态网页公开公告辅助采集 | 需安装 `playwright` |

*(注：以上含 17 个数据/文献源 + 4 个本地研究工具 = 21 个免 Key 真实可用服务器。)*

---

### 🔑 B 类：需配置 API Key 的真实外部接口（8 个）

配置对应环境变量（写入 `.env.local`）后即可拉取真实生产数据：

| 服务器 ID | 所需环境变量 | 用途说明 | 无 Key 时行为 |
|---|---|---|---|
| `user-tushare` | `TUSHARE_TOKEN` | A 股日线、财务三表、融资融券、指数 | 显式提示缺少 Token |
| `user-brave-search` | `BRAVE_SEARCH_API_KEY` | 中英文网页与政策文件检索 | 显式提示缺少 Key |
| `user-newsapi` | `NEWSAPI_API_KEY` | 全球财经新闻标题与正文摘要检索 | 显式提示缺少 Key |
| `user-e2b-mcp` | `E2B_API_KEY` | 云端隔离沙箱代码执行 | 显式提示缺少 Key |
| `user-sipo` | `SIPO_API_KEY` | 中国专利检索接口 | 默认 `MCP_MOCK_MODE=disabled` 拒绝模拟回退 |
| `user-chinese-customs` | `CUSTOMS_API_KEY` | 中国海关进出口贸易接口 | 默认 `MCP_MOCK_MODE=disabled` 拒绝模拟回退 |
| `user-cnrd` | `CNRDS_API_KEY` | CNRDS 中国研究数据服务接口 | 默认 `MCP_MOCK_MODE=disabled` 拒绝模拟回退 |
| `user-third-party-esg` | `SYNTAO_KEY` / ESG Key | 第三方企业 ESG 评级接口 | 默认 `MCP_MOCK_MODE=disabled` 拒绝模拟回退 |

---

### 🟡 C 类：混合接口（部分工具走 `akshare`/API，部分子工具含受控演示分支，6 个）

`user-eastmoney-bond`、`user-eastmoney-fund`、`user-eastmoney-option`、`user-eodhd`（需 `EODHD_API_KEY`）、`user-macro-ceic`、`user-wind`：部分基础行情工具调用真实接口，其余需机构终端授权的子工具默认受 `check_mock_permission()` 拦截，绝不静默返回假数据。

---

### 🟠 D 类：纯静态快照或教学演示源（5 个 — 默认禁用模拟输出！）

以下 5 个服务器不含实时外部 API 调用，在默认 `MCP_MOCK_MODE=disabled` 下调用会直接返回拒绝提示，**严禁用于正式论文实证**（详见 [MOCK_DATA_POLICY.md](MOCK_DATA_POLICY.md)）：

| 服务器 ID | 实际内容性质 | 正式研究推荐替代方案 |
|---|---|---|
| `user-nber-wp` | 教学演示硬编码示例条目 | 改用 **`user-openalex`** / **`user-arxiv`** / **`user-semantic-scholar`** |
| `user-bea-data` | 静态年度宏观示例数字 | 改用 **`user-fed-data`** / **`user-wb-data`** / **`user-oecd-data`** |
| `user-csmar` | CSMAR 字段结构演示表 | 将高校机构下载的真实 CSMAR `.csv`/`.dta` 放入 `data/`（Layer-0 优先） |
| `user-macro-datas` | 地方公报静态快照与网址导航 | 改用 `user-province-stats` / `user-financial` 或上传官方年鉴面板 |
| `user-wuhan-stats` | 武汉市统计年鉴静态快照 | 上传完整地级市统计年鉴面板至 `data/macro/` |

---

### 🔴 E 类：默认禁用的法律/反爬风险 Opt-In 源（3 个）

- `user-cnki`、`user-wanfang`、`user-chinese-literature`：因目标站点服务条款禁止自动化抓取，**在全部 4 档 Profile（含 `full`）中默认均不注册**。详情与合规替代路径请查阅根目录 [LEGAL_CONSENT.md](https://github.com/csmar432/finai-research/blob/main/LEGAL_CONSENT.md)。

---

## 3. 数字核对闭环

`21 (免 Key 真实源与工具) + 8 (需 Key 真实源) + 6 (混合受控源) + 5 (静态演示源) + 3 (Opt-In 风险禁用源) = 43 个 MCP 服务器目录`。

验证命令：

```bash
python scripts/count_assets.py
python scripts/mcp_schema_check.py
```
