# Mock Data Policy（零静默模拟数据与 Fail-Closed 治理规范）

> **更新版本**: 2026-12-01 (`v0.6.0+`)
> **生效范围**: 实证与写作全链路（`allow_synthetic=False`）+ 全部含演示/快照回退分支的 **17 个 MCP 服务器**
> **默认状态**: **全局禁用（Fail-Closed，`MCP_MOCK_MODE=disabled`）**

---

## 1. 科研诚信设计初衷

在经济与金融实证研究中，未加声明的模拟数据（Mock Data）或静态硬编码快照一旦混入回归表或文献综述，将造成致命的学术不端风险。因此 FinAI 在两个层面实施严格的 **Fail-Closed（失败即阻断，绝不静默回退）** 治理：

1. **Python 实证与数据拉取层**：`UniversalDataFetcher`、`CachedDataFetcher` 与 `finai lab` 默认 `allow_synthetic=False`（无真实面板且未显式加 `--allow-demo` 时立即非零退出报错）。
2. **MCP 服务器层（`mcp_mock_helper.py` + `scripts/core/mock_data_governance.py`）**：凡无实时 API、缺少必需 API Key 欲回退演示数据、或仅存静态年鉴快照的工具分支，统一受 `check_mock_permission()` 守卫拦截。

---

## 2. 受 `MCP_MOCK_MODE` 管控的服务器分类

| 类别 | 涉及服务器 | 默认 `MCP_MOCK_MODE=disabled` 下的行为 |
|---|---|---|
| **纯静态演示 / 年鉴快照（5 个）** | `user-nber-wp`、`user-bea-data`、`user-csmar`、`user-macro-datas`、`user-wuhan-stats` | **直接拒绝执行**，提示改用真实公开源（OpenAlex / Fed / 本地真实 CSMAR 面板） |
| **需 Key 专业库（4 个）** | `user-sipo`、`user-chinese-customs`、`user-cnrd`、`user-third-party-esg` | **先检查 API Key**：已配 Key 则正常请求真实接口；未配 Key 时拒绝返回模拟数据 |
| **实时公开 API 断网兜底（2 个）** | `user-imf-data`、`user-oecd-data` | **优先执行真实 IMF / OECD SDMX-JSON 请求**；仅当外部网络不可达欲回退示例值时触发拦截 |
| **混合终端/行情源（6 个）** | `user-eastmoney-bond`、`user-eastmoney-fund`、`user-eastmoney-option`、`user-eodhd`、`user-macro-ceic`、`user-wind` | 真实公开行情工具正常执行；需机构终端授权的模拟子工具默认拒绝执行 |

*(此外，`user-yfinance` 在未安装 `yfinance` 包时同样遵循 Fail-Closed 拒绝静默伪造数据。)*

---

## 3. `MCP_MOCK_MODE` 三档控制模式

| 环境变量取值 | 行为说明 | 允许使用场景 |
|---|---|---|
| `disabled`（**默认**） | 拒绝一切模拟/静态演示返回，输出清晰错误原因与真实替代建议 | **所有正式学术研究、实证回归、论文草稿与投稿包生成** |
| `confirm` | 返回二次确认提示，要求调用方显式确认知晓模拟数据属性 | 受控交互式调试 |
| `allow` | 允许返回演示数据，但强制附带 `_mock` / `MOCK DATA` 水印标签 | **仅限纯软件流程演示、课堂教学与 CI 冒烟测试** |

命令行显式演示示例（不污染正式项目）：

```bash
# 实证实验室零数据冒烟体验（显式传入 --allow-demo 并隔离输出目录）
finai lab --topic "碳排放权交易与企业绿色创新" --allow-demo --output-dir ./output/demo_lab

# 正式学术研究（保持默认，严禁设置 MCP_MOCK_MODE=allow）
unset MCP_MOCK_MODE
finai lab --panel data/firm_panel.csv --topic "碳排放权交易与企业绿色创新"
```

---

## 4. 真实数据替代路径速查

| 研究需求 | 推荐真实合规路径 |
|---|---|
| NBER / 顶刊工作论文检索 | `user-openalex`（4亿+ 论文）、`user-arxiv`、`user-semantic-scholar` |
| 美国与全球宏观序列 | `user-fed-data`、`user-wb-data`、`user-imf-data`、`user-oecd-data` |
| 中国上市公司微观财务与治理 | 将机构导出的真实 CSMAR / Wind / CNRDS 面板放入 `data/`（或设 `FINAI_EMPIRICAL_DATA_ROOT`），或配置 `TUSHARE_TOKEN` 使用 `user-tushare` |
| 中国专利与海关微观明细 | 将真实 IPC 绿色专利 / 海关 HS 面板放入本地实证库（通过 `EmpiricalCatalog` 加载），或配置对应 API Key |
