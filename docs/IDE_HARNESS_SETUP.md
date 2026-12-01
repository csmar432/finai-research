# IDE / Agent Harness 一键导入指南 · Multi-IDE Setup Guide

> **1 分钟将 FinAI Research Workflow（MCP 数据源 + 研究规范 + AI Skills）一键导入到主流 AI 编程环境与 Agent Harness。**
> **Import FinAI Research Workflow (MCP data servers, research rules, and AI skills) into your preferred IDE / Agent Harness in 1 minute.**

支持以下 5 大主流平台 / Supported platforms:

| 平台 Platform | 命令行别名 Aliases | MCP 配置文件路径 MCP Config Path | 规则入口 Rules | 技能目录 Skills | 配置格式 |
|---|---|---|---|---|---|
| **Claude Code (CC)** | `cc`, `claude-code` | `.mcp.json`（项目级） / `~/.claude.json`（用户级） | `CLAUDE.md` | `.claude/skills/` | JSON |
| **OpenAI Codex** | `codex`, `openai-codex` | `.codex/config.toml`（项目级） / `~/.codex/config.toml`（用户级） | `AGENTS.md` | `.agents/skills/` | TOML |
| **Windsurf / Workbench (WB)** | `wb`, `windsurf`, `workbench` | `~/.codeium/windsurf/mcp_config.json`（全局） / `.windsurf/mcp_config.json`（项目级） | `.windsurfrules` / `.windsurf/rules/` | `.windsurf/rules/` | JSON |
| **Cursor** | `cursor` | `.cursor/mcp.json`（项目级） / `~/.cursor/mcp.json`（用户级） | `.cursor/rules/` | `.cursor/skills/` | JSON |
| **Antigravity / 反重力 (AGY)** | `antigravity`, `agy`, `反重力` | `~/.gemini/antigravity/mcp_config.json`（全局） / `.gemini/antigravity/mcp_config.json`（项目级） | `AGENTS.md` | `.agents/skills/` | JSON |

---

## 1. 通用一键命令 / Universal One-Liners

安全合并机制说明 / Safe-merge guarantees:
- **默认仅预览（`--dry-run`）**：不加 `--apply` 不会修改任何磁盘文件。
- **零密钥硬编码（Zero hardcoded secrets）**：所有 MCP 定义动态复用 `scripts/register_mcp_servers.py` 与 `config/mcp_profiles.json`，绝不写入明文 API Key。
- **非破坏式合并 + `.bak` 备份**：写入现有配置前自动生成带 UTC 时间戳的 `.bak` 备份，且**完整保留**你已有的其他无关 MCP 服务器配置。

```bash
# 1) 检测本机已安装的 IDE / Agent Harness
finai setup-ide --detect
# 别名等价：finai harness --detect

# 2) 预览变更（默认 --dry-run，不写文件）
finai setup-ide --target all --profile academic --dry-run

# 3) 一键安全写入（按需选择单个或 all）
finai setup-ide --target cc --profile academic --apply
finai setup-ide --target codex --profile academic --apply
finai setup-ide --target wb --profile academic --apply --write-rules
finai setup-ide --target cursor --profile academic --apply
finai setup-ide --target 反重力 --profile academic --apply
# 或一次性写入全部 5 个平台：
finai setup-ide --target all --profile academic --apply

# 4) 输出可复制粘贴的 Markdown 配置片段
finai setup-ide --target all --profile academic --guide
```

---

## 2. MCP 配置档位说明 / MCP Profiles

配置档位由 `config/mcp_profiles.json` 统一管理（默认排除 3 个需单独法律风险确认的 opt-in 数据源）：

| Profile | 适用场景 / Best For | 服务器数量 | 内存占用参考 |
|---|---|---|---|
| `minimal` | 快速体验、教学演示、低配机器 | ~5 | ~30 MB |
| `academic`（默认） | 硕博研究生、个人学术研究者（全免费合法数据源：OpenAlex / ArXiv / Semantic Scholar / NBER / FRED / World Bank / IMF / OECD / SEC EDGAR / yfinance / 东方财富研报等） | ~16 | ~100 MB |
| `quant` | 量化/机构研究（含 Tushare / Wind / CSMAR / 债基期权等） | ~30 | ~180 MB |
| `full` | 全部可发现合法数据源（不含 `cnki`/`wanfang`/`chinese-literature`） | ~40 | ~220 MB |

---

## 3. 分平台 1 分钟配置 / Per-Platform 1-Minute Setup

### 3.1 Claude Code (`cc` / `claude-code`)

- **规则与技能**：仓库根目录已自带 `CLAUDE.md` 与 `.claude/skills/`，在仓库目录启动 `claude` 即可自动识别。
- **导入 MCP**：

```bash
# 写入项目级 .mcp.json（推荐）
finai setup-ide --target cc --profile academic --apply

# 如需写入用户级 ~/.claude.json：
finai setup-ide --target cc --profile academic --scope user --apply
```

示例片段（`.mcp.json`）：

```json
{
  "mcpServers": {
    "openalex": {
      "command": "/path/to/finai-research/.venv/bin/python",
      "args": ["-c", "import asyncio, sys; sys.path.insert(0, '/path/to/finai-research/mcp_servers'); from user_openalex.server import main; asyncio.run(main())"],
      "env": {}
    }
  }
}
```

### 3.2 OpenAI Codex (`codex`)

- **规则与技能**：仓库根目录已自带 `AGENTS.md`（保持 < 32 KiB 预算），Codex 自动加载；技能目录为 `.agents/skills/`。
- **导入 MCP（TOML 格式）**：

```bash
# 写入项目级 .codex/config.toml（推荐）
finai setup-ide --target codex --profile academic --apply

# 如需写入用户级 ~/.codex/config.toml：
finai setup-ide --target codex --profile academic --scope user --apply
```

示例片段（`.codex/config.toml`）：

```toml
[mcp_servers.openalex]
command = "/path/to/finai-research/.venv/bin/python"
args = ["-c", "import asyncio, sys; sys.path.insert(0, '/path/to/finai-research/mcp_servers'); from user_openalex.server import main; asyncio.run(main())"]

[mcp_servers.openalex.env]
```

### 3.3 Windsurf / Workbench (`wb` / `windsurf` / `workbench`)

- **规则文件**：加 `--write-rules` 可自动生成仓库根目录 `.windsurfrules`（指引 Cascade 遵循 `AGENTS.md` 的学术诚实与 fail-closed 契约）。
- **导入 MCP**：

```bash
# 写入全局 ~/.codeium/windsurf/mcp_config.json 并生成 .windsurfrules
finai setup-ide --target wb --profile academic --apply --write-rules

# 如仅想写入工作区 .windsurf/mcp_config.json：
finai setup-ide --target wb --profile academic --scope workspace --apply --write-rules
```

### 3.4 Cursor (`cursor`)

- **规则与技能**：仓库已内置 `.cursor/rules/` 与 `.cursor/skills/`，用 Cursor 打开本仓库即可触发完整规则与 18 个技能。
- **导入 MCP**：

```bash
# 写入项目级 .cursor/mcp.json（推荐）
finai setup-ide --target cursor --profile academic --apply

# 如需写入用户级 ~/.cursor/mcp.json：
finai setup-ide --target cursor --profile academic --scope user --apply
```

### 3.5 Antigravity / 反重力 (`antigravity` / `agy` / `反重力`)

- **规则与技能**：Antigravity 自动读取仓库根目录 `AGENTS.md` 以及 `.agents/skills/`（同时支持 Antigravity Plugin/Skill 发现机制）。
- **导入 MCP**：

```bash
# 写入 ~/.gemini/antigravity/mcp_config.json（支持中文别名「反重力」或 agy）
finai setup-ide --target antigravity --profile academic --apply
# 或：
finai setup-ide --target 反重力 --profile academic --apply
# 或工作区级：
finai setup-ide --target agy --profile academic --scope workspace --apply
```

---

## 4. 验证安装 / Verification Steps

完成导入并重启/刷新对应 IDE 后，按顺序运行以下两条命令确认环境与实证流水线就绪：

```bash
# 1. 诊断环境变量、.env.local 与 LLM/API Key 来源
finai doctor

# 2. 运行一次端到端演示实证（--allow-demo 显式授权演示数据，不污染真实项目）
finai lab --topic "碳排放权交易与企业绿色创新" --allow-demo --no-open --output-dir ./output/demo_lab

# 3. 审计生成的实证包契约
finai audit ./output/demo_lab/empirical_package.json
```

> **提示 / Tip**：若 `finai doctor` 提示缺少 `DEEPSEEK_API_KEY`，请将 `.env.example` 复制为 `.env.local` 并填入你的 API Key（`.env.local` 已被 `.gitignore` 忽略，不会被提交）。
