# 快速入门（5分钟）

> 本教程帮助你在 5 分钟内完成安装、接入你的 AI IDE，并分别体验 FinAI 的**实证轨（Empirical Lab Studio v2.5）**与**写作轨（HITL 论文草稿流水线）**。

---

## 1. 前置条件与环境变量

- **Python 3.10+**（全面支持 Python 3.10 / 3.11 / 3.12 / 3.13，推荐 3.12）
- **LLM API Key**：在项目根目录 `.env.local` 中配置至少一个大模型密钥（纯实证回归轨无 LLM Key 也可离线运行）

```bash
cp .env.example .env.local
```

编辑 `.env.local`（已被 `.gitignore` 忽略，安全不泄露）：

```bash
# 推荐：DeepSeek（中文学术写作与代码性价比高）
DEEPSEEK_API_KEY=sk-你的真实Key

# 可选：挂载本地微观实证面板根目录（Layer-0 最高优先级）
FINAI_EMPIRICAL_DATA_ROOT=/path/to/your/panels
```

---

## 2. 安装依赖与一键接入 36 款 IDE

```bash
# 创建并激活虚拟环境
python3 -m venv .venv
source .venv/bin/activate  # macOS / Linux
# .venv\Scripts\activate   # Windows

# 安装核心包与常用数据源/仪表盘扩展（推荐！）
pip install -e ".[extras]"

# 可选：安装现代面板与敏感性计量扩展（linearmodels / honestdid）与开发测试工具
pip install -e ".[econometrics,dev]"

# 自动检测本机已安装的 IDE / CLI Agent，并安全合并写入 MCP 与 Skills（自动生成 .bak 备份）
finai setup-ide --detect
finai setup-ide --target all --profile academic --apply
finai doctor
```

---

## 3. 运行你的第一个研究闭环（双轨解耦架构）

FinAI 将**实证回归轨**与**论文写作轨**严格解耦，通过 `empirical_package.json` 契约衔接，杜绝大模型凭空编造回归数字：

### 轨道 A：实证实验室（6 类因果识别引擎 + Empirical Lab Studio v2.5）

```bash
# 1) 使用你自己的真实面板数据运行因果推断（输出至 ./output/）
finai lab --panel data/firm_panel.csv --topic "碳排放权交易对企业绿色创新的影响"

# （若暂未准备面板，可显式加 --allow-demo 体验隔离演示模式，绝不污染正式研究）
finai lab --topic "碳排放权交易对企业绿色创新的影响" --allow-demo --output-dir ./output/demo_lab

# 2) 运行写稿门控审计（核验主效应显著性、控制变量职务与平行趋势检验）
finai audit ./output/demo_lab/empirical_package.json

# 3) 在浏览器打开单文件离线交互看板 Empirical Lab Studio v2.5（支持 Light/Dark 切换）
finai studio ./output/demo_lab/empirical_explorer.html
```

### 轨道 B：论文写作与可执行红队审稿（输出至 `output/fin-manuscript/`）

```bash
# 1) 可选：5 轮渐进式选题澄清（锁定 research_profile.json）
python scripts/start_research.py --topic "碳排放权交易对企业绿色创新的影响"

# 2) 启动带人工门控（HITL）的写作轨流水线（检索文献 → 生成大纲 → \empval{} 绑定初稿 → 润色）
python scripts/agent_pipeline.py --topic "碳排放权交易对企业绿色创新的影响" --venue "经济研究" --use-hitl

# 3) 运行 econ-review 问题台账 + 可执行对抗性审稿人 #2
finai review --draft output/fin-manuscript/draft_v1/main.tex --venue "经济研究" --adversarial --panel data/firm_panel.csv
```

---

## 4. 在 AI IDE 对话框中直接使用

完成 `finai setup-ide` 后，也可直接在 Cursor、Claude Code、Codex、Windsurf、Antigravity（反重力）或 VS Code Copilot 中发送自然语言指令：

```text
帮我围绕“碳排放权交易试点对A股高耗能企业绿色发明专利的影响”做 5-Tuple 新颖性定位，并按《经济研究》标准设计交错 DID 与两步法机制检验方案。
```

---

## 5. 标准目录结构速览

```text
论文-研报工作流/
├── data/           ← 用户输入面板与外部数据目录（Layer-0 本地优先）
├── output/         ← 实证包、Studio v2.5 看板、论文草稿与审稿报告输出目录
├── papers/         ← 示例论文与金融研报输出目录
├── scripts/        ← 核心引擎（cli.py / core/ 119+ 模块 / research_framework/ 63 个计量模块）
├── mcp_servers/    ← 43 个 stdio MCP 数据与工具服务器
└── knowledge/      ← 18 个 AI 研究技能真相源（5 路目录零漂移同步）
```

---

## 下一步

- [36 款 IDE / Agent Harness 导入详解](../IDE_HARNESS_SETUP.md)
- [Tutorial 2: 金融研究报告写作](02-financial-report.md)
- [Tutorial 4: MCP 工具市场与分层](04-mcp-marketplace.md)
- [Python API 参考文档](../api_reference.md)
