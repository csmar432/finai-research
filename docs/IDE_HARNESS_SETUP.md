# IDE / Agent Harness 一键导入指南 · 36+ Multi-IDE Setup Guide

> **1 分钟将 FinAI Research Workflow（43 个 MCP 数据源 + 学术规范 + 18 个 AI Skills）一键导入到 36 款主流 AI IDE、编辑器扩展、CLI Agent 与桌面 MCP 客户端。**
> **Import FinAI Research Workflow (MCP data servers, research rules, and AI skills) into 36 mainstream AI IDEs, editor extensions, CLI coding agents, and desktop MCP hosts in 1 minute.**

---

## 1. 通用一键命令 / Universal One-Liners

安全合并机制说明 / Safe-merge guarantees:
- **默认仅预览（`--dry-run`）**：不加 `--apply` 不会修改任何磁盘文件。
- **零密钥硬编码（Zero hardcoded secrets）**：所有 MCP 定义动态复用 `scripts/register_mcp_servers.py` 与 `config/mcp_profiles.json`，绝不写入明文 API Key。
- **非破坏式合并 + `.bak` 备份**：支持 **JSON / TOML / YAML** 三种格式的安全合并；写入现有配置前自动生成带 UTC 时间戳的 `.bak` 备份，并**完整保留**你已有的无关顶层字段与其他 MCP 服务器。

```bash
# 1) 列出全部 36 款支持的 IDE / 扩展 / CLI / 桌面端（支持按类别筛选）
finai setup-ide --list
finai setup-ide --list --category ide
finai setup-ide --list --category extension
finai setup-ide --list --category cli
finai setup-ide --list --category desktop

# 2) 检测本机已安装的 IDE / Agent Harness（别名等价：finai harness --detect）
finai setup-ide --detect
finai harness --detect --category cli

# 3) 预览变更（默认 --dry-run，不写磁盘）
finai setup-ide --target cursor --profile academic --dry-run
finai setup-ide --target all --category ide --profile academic --dry-run

# 4) 一键安全写入（支持任意规范 ID、别名、中文别名或逗号分隔组合）
finai setup-ide --target cc --profile academic --apply
finai setup-ide --target codex --profile academic --apply
finai setup-ide --target wb --profile academic --apply --write-rules
finai setup-ide --target cursor --profile academic --apply
finai setup-ide --target 反重力 --profile academic --apply
finai setup-ide --target copilot,cline,roo --profile academic --apply
finai setup-ide --target goose,opencode,zed --profile academic --apply
finai setup-ide --target claude-desktop,cherry-studio,lm-studio --profile academic --apply

# 5) 导出可复制粘贴的 Markdown 配置指南（按类别分组）
finai setup-ide --target all --profile academic --guide
```

---

## 2. MCP 配置档位说明 / MCP Profiles

配置档位由 `config/mcp_profiles.json` 统一管理（默认排除 3 个需单独法律风险确认的 opt-in 数据源）：

| Profile | 适用场景 / Best For | 服务器数量 | 内存占用参考 |
|---|---|---|---|
| `minimal` | 快速体验、教学演示、低配机器 | 5 | ~30 MB |
| `academic`（默认） | 硕博研究生、个人学术研究者（全免费合法数据源：OpenAlex / ArXiv / Semantic Scholar / Context7 / FRED / World Bank / IMF / OECD / SEC EDGAR / yfinance / 东方财富研报等） | ~15–16 | ~100 MB |
| `quant` | 量化/机构研究（含 Tushare / Wind / CSMAR / 债基期权等） | ~29–30 | ~180 MB |
| `full` | 全部可发现合法数据源（40 个可注册目录；3 个法律风险源 `cnki`/`wanfang`/`chinese-literature` 默认排除，总计 43 个目录） | 40（总目录 43） | ~220 MB |

---

## 3. 全平台速查矩阵 / 36-Harness Quick-Reference Matrix

### 3.1 AI 原生 IDE · AI IDEs (`--category ide`, 12)

| 平台 Platform | 规范 ID & 别名 Aliases | 格式 & MCP Key | 工作区 / 用户级配置路径 | 规则入口 Rules | 技能目录 Skills |
|---|---|---|---|---|---|
| **Cursor** | `cursor` | `JSON` (`mcpServers`) | `.cursor/mcp.json` / `~/.cursor/mcp.json` | `.cursor/rules` | `.cursor/skills` |
| **Windsurf / Workbench (WB)** | `windsurf`, `wb`, `workbench`, `codeium` | `JSON` (`mcpServers`) | `.windsurf/mcp_config.json` / `~/.codeium/windsurf/mcp_config.json` | `.windsurfrules` | `.windsurf/rules` |
| **Antigravity / 反重力 (AGY)** | `antigravity`, `agy`, `反重力` | `JSON` (`mcpServers`) | `.gemini/antigravity/mcp_config.json` / `~/.gemini/antigravity/mcp_config.json` | `AGENTS.md` | `.agents/skills` |
| **Trae** | `trae`, `trae-ide` | `JSON` (`mcpServers`) | `.trae/mcp.json` / `~/.trae/mcp.json` | `.trae/rules/project_rules.md` | `.trae/rules` |
| **Kiro** | `kiro`, `aws-kiro` | `JSON` (`mcpServers`) | `.kiro/settings/mcp.json` / `~/.kiro/settings/mcp.json` | `.kiro/steering/finai.md` | `.kiro/steering` |
| **Qoder** | `qoder` | `JSON` (`mcpServers`) | `.qoder/mcp.json` / `~/.qoder/mcp.json` | `.qoder/rules/finai.md` | `.qoder/skills` |
| **Zed** | `zed`, `zed-editor` | `JSON` (`context_servers`) | `.zed/settings.json` / `~/.config/zed/settings.json` | `.rules` | `.zed` |
| **PearAI** | `pearai`, `pear` | `JSON` (`mcpServers`) | `.pearai/mcp.json` / `~/.pearai/mcp.json` | `.pearai/rules.md` | `.pearai/rules` |
| **Void** | `void`, `void-editor` | `JSON` (`mcpServers`) | `.void/mcp.json` / `~/.void/mcp.json` | `.voidrules` | `.void/rules` |
| **JetBrains AI / Junie** | `jetbrains`, `junie`, `idea`, `pycharm` | `JSON` (`mcpServers`) | `.junie/mcp.json` / `~/.config/JetBrains/mcp.json` | `.junie/guidelines.md` | `.junie` |
| **MarsCode / 豆包 MarsCode** | `marscode`, `doubao-marscode`, `豆包` | `JSON` (`mcpServers`) | `.marscode/mcp.json` / `~/.marscode/mcp.json` | `.marscode/rules.md` | `.marscode/rules` |
| **Tencent CodeBuddy** | `codebuddy`, `tencent-codebuddy` | `JSON` (`mcpServers`) | `.codebuddy/mcp.json` / `~/.codebuddy/mcp.json` | `.codebuddy/rules.md` | `.codebuddy/skills` |

### 3.2 编辑器扩展 · VS Code / Editor Extensions (`--category extension`, 10)

| 平台 Platform | 规范 ID & 别名 Aliases | 格式 & MCP Key | 工作区 / 用户级配置路径 | 规则入口 Rules | 技能目录 Skills |
|---|---|---|---|---|---|
| **GitHub Copilot / VS Code** | `copilot`, `vscode`, `github-copilot`, `vs-code` | `JSON` (`servers`) | `.vscode/mcp.json` / `~/.config/Code/User/mcp.json` | `.github/copilot-instructions.md` | `.github/skills`（仓库镜像）/ `.github/instructions` |
| **Cline** | `cline`, `claude-dev` | `JSON` (`mcpServers`) | `.cline/cline_mcp_settings.json` / `~/.cline/cline_mcp_settings.json` | `.clinerules` | `.clinerules` |
| **Roo Code** | `roo`, `roo-code`, `roocode` | `JSON` (`mcpServers`) | `.roo/mcp.json` / `~/.roo/mcp.json` | `.roorules` | `.roo/rules` |
| **Kilo Code** | `kilo`, `kilo-code`, `kilocode` | `JSON` (`mcpServers`) | `.kilocode/mcp.json` / `~/.kilocode/mcp.json` | `.kilocode/rules/finai.md` | `.kilocode/rules` |
| **Continue** | `continue`, `continue-dev` | `YAML` (`mcpServers`) | `.continue/config.yaml` / `~/.continue/config.yaml` | `.continuerules` | `.continue/rules` |
| **Augment Code** | `augment`, `augment-code`, `auggie` | `JSON` (`mcpServers`) | `.augment/mcp.json` / `~/.augment/settings.json` | `.augment-guidelines` | `.augment/rules` |
| **Amazon Q Developer** | `amazonq`, `amazon-q`, `q-developer` | `JSON` (`mcpServers`) | `.amazonq/mcp.json` / `~/.aws/amazonq/mcp.json` | `.amazonq/rules/finai.md` | `.amazonq/rules` |
| **Tongyi Lingma / 通义灵码** | `lingma`, `tongyi-lingma`, `通义灵码` | `JSON` (`mcpServers`) | `.lingma/mcp.json` / `~/.lingma/mcp.json` | `.lingma/rules/finai.md` | `.lingma/rules` |
| **Baidu Comate / 文心快码** | `comate`, `baidu-comate`, `文心快码` | `JSON` (`mcpServers`) | `.comate/mcp.json` / `~/.comate/mcp.json` | `.comate/rules.md` | `.comate/rules` |
| **Sourcegraph Cody** | `cody`, `sourcegraph-cody`, `supermaven` | `JSON` (`mcpServers`) | `.sourcegraph/mcp.json` / `~/.config/sourcegraph/mcp.json` | `.sourcegraph/cody.md` | `.sourcegraph` |

### 3.3 CLI 与自主 Agent · CLI & Autonomous Agent Harnesses (`--category cli`, 10)

| 平台 Platform | 规范 ID & 别名 Aliases | 格式 & MCP Key | 工作区 / 用户级配置路径 | 规则入口 Rules | 技能目录 Skills |
|---|---|---|---|---|---|
| **Claude Code (CC)** | `claude-code`, `cc`, `claude` | `JSON` (`mcpServers`) | `.mcp.json` / `~/.claude.json` | `CLAUDE.md` | `.claude/skills` |
| **OpenAI Codex** | `codex`, `openai-codex` | `TOML` (`mcp_servers`) | `.codex/config.toml` / `~/.codex/config.toml` | `AGENTS.md` | `.agents/skills` |
| **Gemini CLI** | `gemini-cli`, `gemini` | `JSON` (`mcpServers`) | `.gemini/settings.json` / `~/.gemini/settings.json` | `GEMINI.md` | `.gemini/skills` |
| **OpenCode** | `opencode`, `open-code` | `JSON` (`mcp`) | `opencode.json` / `~/.config/opencode/opencode.json` | `AGENTS.md` | `.opencode/skills` |
| **Aider** | `aider` | `YAML` (`mcp_servers`) | `.aider.conf.yml` / `~/.aider.conf.yml` | `CONVENTIONS.md` | `.aider` |
| **Block Goose** | `goose`, `block-goose` | `YAML` (`extensions`) | `.goose/config.yaml` / `~/.config/goose/config.yaml` | `.goosehints` | `.goose/recipes` |
| **Sourcegraph Amp** | `amp`, `ampcode` | `JSON` (`amp.mcpServers`) | `.amp/settings.json` / `~/.config/amp/settings.json` | `AGENTS.md` | `.agents/skills` |
| **Factory Droid** | `droid`, `factory`, `factory-droid` | `JSON` (`mcpServers`) | `.factory/mcp.json` / `~/.factory/mcp.json` | `AGENTS.md` | `.factory/skills` |
| **OpenHands** | `openhands`, `open-hands`, `opendevin` | `TOML` (`mcp_servers`) | `.openhands/config.toml` / `~/.openhands/config.toml` | `.openhands/microagents/repo.md` | `.openhands/microagents` |
| **Sweep / Devin CLI** | `devin`, `sweep` | `YAML` (`mcp_servers`) | `.devin/config.yaml` / `~/.config/devin/config.yaml` | `AGENTS.md` | `.devin/playbooks` |

### 3.4 桌面 MCP 客户端 · Desktop MCP Hosts (`--category desktop`, 4)

| 平台 Platform | 规范 ID & 别名 Aliases | 格式 & MCP Key | 工作区 / 用户级配置路径 | 规则入口 Rules | 技能目录 Skills |
|---|---|---|---|---|---|
| **Claude Desktop** | `claude-desktop`, `claudedesktop` | `JSON` (`mcpServers`) | `.claude-desktop/claude_desktop_config.json` / `~/Library/Application Support/Claude/claude_desktop_config.json` | `CLAUDE.md` | `.claude/skills` |
| **Cherry Studio** | `cherry-studio`, `cherrystudio`, `cherry` | `JSON` (`mcpServers`) | `.cherry-studio/mcp.json` / `~/.cherry-studio/mcp.json` | `AGENTS.md` | `.agents/skills` |
| **LM Studio** | `lm-studio`, `lmstudio`, `lms` | `JSON` (`mcpServers`) | `.lmstudio/mcp.json` / `~/.lmstudio/mcp.json` | `AGENTS.md` | `.agents/skills` |
| **Jan / ChatWise** | `chatwise`, `jan`, `jan-ai` | `JSON` (`mcpServers`) | `.chatwise/mcp.json` / `~/.chatwise/mcp.json` | `AGENTS.md` | `.agents/skills` |

---

## 4. 手动配置片段参考 / Manual Config Snippets by Schema

如果你希望手工粘贴而非自动合并，以下展示 6 种典型配置格式（均可通过 `finai setup-ide --target <id> --guide` 自动生成含真实路径的完整版本）：

### 4.1 标准 JSON (`mcpServers` — Claude Code / Cursor / Windsurf / Antigravity / Cline / Roo / Trae / Kiro / Claude Desktop 等)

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

### 4.2 VS Code / GitHub Copilot (`servers` — `.vscode/mcp.json`)

```json
{
  "servers": {
    "openalex": {
      "type": "stdio",
      "command": "/path/to/finai-research/.venv/bin/python",
      "args": ["-c", "import asyncio, sys; sys.path.insert(0, '/path/to/finai-research/mcp_servers'); from user_openalex.server import main; asyncio.run(main())"],
      "env": {}
    }
  }
}
```

### 4.3 Zed (`context_servers` — `~/.config/zed/settings.json`)

```json
{
  "context_servers": {
    "openalex": {
      "source": "custom",
      "command": "/path/to/finai-research/.venv/bin/python",
      "args": ["-c", "import asyncio, sys; sys.path.insert(0, '/path/to/finai-research/mcp_servers'); from user_openalex.server import main; asyncio.run(main())"],
      "env": {}
    }
  }
}
```

### 4.4 OpenCode (`mcp` — `opencode.json`)

```json
{
  "mcp": {
    "openalex": {
      "type": "local",
      "command": ["/path/to/finai-research/.venv/bin/python", "-c", "import asyncio, sys; sys.path.insert(0, '/path/to/finai-research/mcp_servers'); from user_openalex.server import main; asyncio.run(main())"],
      "environment": {},
      "enabled": true
    }
  }
}
```

### 4.5 TOML (`mcp_servers` — OpenAI Codex `.codex/config.toml` / OpenHands `.openhands/config.toml`)

```toml
[mcp_servers.openalex]
command = "/path/to/finai-research/.venv/bin/python"
args = ["-c", "import asyncio, sys; sys.path.insert(0, '/path/to/finai-research/mcp_servers'); from user_openalex.server import main; asyncio.run(main())"]

[mcp_servers.openalex.env]
```

### 4.6 YAML (`extensions` / `mcpServers` / `mcp_servers` — Block Goose / Continue / Aider / Devin CLI)

```yaml
# Block Goose (~/.config/goose/config.yaml)
extensions:
  openalex:
    type: stdio
    cmd: /path/to/finai-research/.venv/bin/python
    args:
      - -c
      - "import asyncio, sys; sys.path.insert(0, '/path/to/finai-research/mcp_servers'); from user_openalex.server import main; asyncio.run(main())"
    envs: {}
    enabled: true
```

---

## 5. 验证安装 / Verification Steps

完成导入并重启/刷新对应 IDE 或客户端后，按顺序运行以下命令确认环境与实证流水线就绪：

```bash
# 1. 诊断环境变量、.env.local 与 LLM/API Key 来源
finai doctor

# 2. 运行一次端到端演示实证（--allow-demo 显式授权演示数据，不污染真实项目）
finai lab --topic "碳排放权交易与企业绿色创新" --allow-demo --no-open --output-dir ./output/demo_lab

# 3. 审计生成的实证包契约
finai audit ./output/demo_lab/empirical_package.json
```

> **提示 / Tip**：若 `finai doctor` 提示缺少 `DEEPSEEK_API_KEY`，请将 `.env.example` 复制为 `.env.local` 并填入你的 API Key（`.env.local` 已被 `.gitignore` 忽略，不会被提交）。
