# 知识库

> 论文-研报工作流的知识管理和技能文档中心。

## 目录结构

```
knowledge/
├── skills/              # 扁平技能文档真相源（19个文件：18个技能.md + 1个README.md索引）
│   ├── README.md        # 总索引（本文件）
│   ├── fin-full-pipeline.md
│   ├── fin-idea-discovery.md
│   ├── fin-lit-review.md
│   ├── fin-generate-idea.md
│   ├── fin-novelty-check.md
│   ├── fin-experiment-design.md
│   ├── fin-paper-writing.md
│   ├── fin-paper-draft.md
│   ├── fin-paper-plan.md
│   ├── fin-paper-figure.md
│   ├── fin-paper-convert.md
│   ├── fin-review-loop.md
│   ├── fin-submit-check.md
│   ├── fin-data-acquisition.md
│   ├── fin-brief-generator.md
│   ├── fin-ref-paper.md
│   ├── fin-viz-launch.md
│   └── fin-arch-diagram.md
├── chapters/           # 论文章节模板（预留）
├── outlines/           # 研究大纲模板（预留）
└── papers/             # 参考论文（预留）
```

## 5 路技能同步体系（skills/）

FinAI 维护 **5 个零漂移同步的技能目录**，同时满足扁平 `.md` 与 `<name>/SKILL.md` 目录两种宿主规范（可通过 `python scripts/sync_skills.py` 一键同步，`python scripts/sync_skills.py --check` 零漂移校验）：

| 目录 | 角色 | 格式 | 适用工具 |
|---|---|---|---|
| `knowledge/skills/` | **扁平真相源（SSOT_DOCS）** | `<name>.md` | 统一索引与扁平镜像源 |
| `.claude/skills/` | 自动镜像 | `<name>.md` | Claude Code / Claude Desktop |
| `.github/skills/` | 自动镜像 | `<name>.md` | GitHub Copilot / VS Code |
| `.cursor/skills/` | **操作型真相源（SSOT_OPS）** | `<name>/SKILL.md` | Cursor IDE |
| `.agents/skills/` | 自动镜像 | `<name>/SKILL.md` | OpenAI Codex / Antigravity（反重力） / Sourcegraph Amp / Cherry Studio / LM Studio / Jan & ChatWise |

共计 **18** 个研究技能（在扁平目录中含本索引 `README.md` 共 19 个文件）。

### 18 个技能概览

| 类别 | 技能 | 功能 |
|------|------|------|
| **完整流程** | `fin-full-pipeline` | 端到端研究流水线 |
| **想法发现** | `fin-idea-discovery` | 从方向到可执行方案 |
| **文献综述** | `fin-lit-review` | 系统性文献搜索 + 引文网络 |
| | `fin-generate-idea` | 8-12 个想法生成 + 数据验证 |
| | `fin-novelty-check` | 5-Tuple $(T,Y,I,S,K)$ 结构化新颖性核验与定位矩阵 |
| **实证设计** | `fin-experiment-design` | 6 类因果路由（DID/IV/RDD/SDID/Event Study/GMM）+ DAG 审计 + DSL/PPI++ 去偏 |
| **数据获取** | `fin-data-acquisition` | 本地实证目录优先 + 反代理变量洗白 + 政策重叠核查 + 43 MCP |
| **论文写作** | `fin-paper-plan` | 大纲生成（30 种中英日德期刊模板 + 质量门槛） |
| | `fin-paper-draft` | `\empval{}` 零漂移正文生成 + 3 层反 DOI 劫持审计 + AEA 复现包 |
| | `fin-paper-writing` | 写作编排协调与语言质量门控 |
| **图表与架构图** | `fin-paper-figure` | 顶刊灰度安全图表（≥300 DPI）+ Empirical Lab Studio v2.5 |
| | `fin-viz-launch` | 自然语言 → 学术图表 |
| | `fin-arch-diagram` | 研究/系统架构图、流程图与 CONSORT 层次图（graphviz / matplotlib 双后端） |
| **格式输出** | `fin-paper-convert` | LaTeX 编译与匿名/arXiv/Word 多版本导出 |
| **质量保证** | `fin-review-loop` | `econ-review` Findings Ledger + 可执行对抗性审稿人 #2 + R&R 工作台 |
| | `fin-submit-check` | 投稿前自动化门禁与十大核查清单 |
| **辅助工具** | `fin-brief-generator` | 生成 `FIN_BRIEF.md` |
| | `fin-ref-paper` | BibTeX 参考文献管理 |

## 其他知识位置

| 知识类型 | 管理位置 | 说明 |
|---------|---------|------|
| 角色规则 | `.cursor/rules/*.mdc` | 分析师/研究员/论文助手规范（Cursor 专用）|
| Agent 定义 | `.cursor/agents/*.md` | literature-scout 等 Agent 行为定义（Cursor 专用）|
| 研究简报 | `FIN_BRIEF.md` | 每个项目的上下文起点 |
| 项目总入口 | `AGENTS.md` / `CLAUDE.md` | 36 款 IDE / Agent Harness 统一入口文档 |

## 知识管理原则

1. **零漂移同步** — 修改 `knowledge/skills/` 或 `.cursor/skills/` 后必须运行 `python scripts/sync_skills.py` 并通过 `--check` 验证
2. **工具无关** — 扁平文档使用通用 Markdown；操作型 `SKILL.md` 均具备标准 `name` + `description` YAML Frontmatter
3. **自然语言驱动** — 在各 IDE / CLI Agent 中直接用自然语言描述需求或使用 `Skill:` 语法触发
4. **上下文驱动** — Agent 通过研究输出文件（`output/`）与 `empirical_package.json` 契约传递上下文
