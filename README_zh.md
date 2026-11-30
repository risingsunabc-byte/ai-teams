[English](README.md) | **简体中文**

# ai-teams — 面向 Antigravity 与 Claude Code 的多智能体协同开发与跨厂商双盲代码审查

![Version](https://img.shields.io/badge/version-v2.6.0-blue)
[![License](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
![MCP](https://img.shields.io/badge/MCP-11_Tools_%C2%B7_JSON--RPC_2.0-6f42c1)
![Python 3](https://img.shields.io/badge/Python_3-Zero_Dependencies-2ea44f)
![Platforms](https://img.shields.io/badge/platform-macOS_%7C_Linux_%7C_WSL2_%7C_Windows_PowerShell-informational)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](CONTRIBUTING.md)
[![CI](https://github.com/risingsunabc-byte/ai-teams/actions/workflows/ci.yml/badge.svg)](https://github.com/risingsunabc-byte/ai-teams/actions/workflows/ci.yml)
[![Glama MCP Server](https://glama.ai/mcp/servers/risingsunabc-byte/ai-teams/badges/score.svg)](https://glama.ai/mcp/servers/risingsunabc-byte/ai-teams)

> **别让 AI 自己批改自己的作业；写到一半触及限流也不再停摆。**

**`ai-teams`** 是一个**零外部依赖的 Model Context Protocol (MCP) 服务器、`GEMINI.md` 规则套件与多智能体编程工作流**，将 **Google Antigravity IDE（`agy` CLI）** 与 **Anthropic Claude Code CLI（`claude`）** 编排为一支自动化的 **规划 -> 执行 -> 跨厂商双盲代码审查 -> 限流自动切换** 工程团队。一条开箱即用的安装命令，即可在 **macOS、Linux、WSL2（原生 Shell）与 Windows PowerShell** 上把需求规划、无人值守编码、独立的跨模型代码审查与中断任务的断点增量续接，跨账号、跨厂商地自动路由——macOS 与 Linux 均为原生运行，**无需 WSL2**。同一个零依赖服务器也是**通用 MCP 服务器**：可从 Antigravity IDE、Claude Code CLI、Cursor、Windsurf 或纯终端驱动（[接入指南](docs/universal-mcp_zh.md)）。

> **v2.6.0 核心更新：** 规避 Antigravity `4x` 自定义代理额度倍率消耗（`antigravity-cli#1890`）：退役全部 `.agents/agents/*.md` 自定义代理，改用渐进式 `.agents/skills/`（`fallback-execute`、`fallback-verify`）搭配 `1x` 标准额度的内置 `self`/`research` 子代理。该倍率是 Google 有意的计费策略（维护者在 #1890 中确认），本项目只是保持在 `1x` 默认 / 内置代理上；倍率的适用范围以 Google 官方说明为准（有用户反馈 Enterprise Plus 项目未出现 `4x`）。已有项目升级时必须使用 `--force` / `-Force` 重新运行 `init-ai-team.sh` / `init-ai-team.ps1`，以刷新 `GEMINI.md` 并移除旧的 `.agents/agents/*.md`，否则旧规则与旧代理仍会触发 `4x`；`init-ai-team.*` 在非强制升级时也会给出提醒 —— 详见 [CHANGELOG.md](CHANGELOG.md)。

## 单模型开发 vs. ai-teams

| 维度 | 单模型开发 | `ai-teams` |
| :--- | :--- | :--- |
| **代码审查** | 同一个模型给自己打分，自评盲区无从暴露 | 日常改动由 Google Gemini（`agy_verify`）只读盲审；重大 / 高危变更在共享读锁下**并行追加互不可见**的 `claude_verify`（`opus`）二检 |
| **限流与中断** | 订阅触及 5 小时用量上限，功能开发直接停摆 | 账号 B `agy_execute`（`gemini-4-hydrogen-xhigh`）依据 `last_error` 从已落盘的部分改动**增量续接**，零消耗主 IDE 额度 |
| **Token 与上下文成本** | 每次重试都重新灌入完整对话历史 | 热 `--resume` 会话、`<= 2 KB` 的 L1 工作区简报与 L1/L2/L3 分层缓存，以及零 LLM 的 `claude_handoff` 交接包 |
| **Git 安全与回滚** | 检查点风险高，容易留下隐藏提交 | 临时 `GIT_INDEX_FILE` 树快照 + 仅限 CLI 的 `--rollback`；`.git/index` 全程不被改动 |
| **体积与接入成本** | 需要安装多个包与编排服务 | 基于 Python 3 标准库的 11 个工具（`0` 个 `pip` / `npm` 依赖），一条命令非侵入式接入 |

## 为什么选择 ai-teams？

- **跨厂商双盲审查，拒绝自评自审：** 日常改动由 Google Gemini（`agy_verify`）只读盲审；重大 / 高危 / PR 变更在共享读锁下**并行**运行 `agy_verify` + `claude_verify`（Claude Opus），两个审查方互不可见。
- **限流自动切换与断点增量续接：** 当 Claude 中途触及频率限制、5 小时用量上限或服务故障时，`last_error` 与已落盘的部分改动（`Interrupted Run Recovery`）让账号 B（`agy_execute`）从磁盘现状增量补完，零消耗主 IDE 额度。
- **零依赖 Python 3 MCP 服务器（11 个工具）：** 完全基于标准库实现（`0` 个 `pip` / `npm` 依赖），由宿主侧通过 stdio 直接拉起，免除 IDE 沙盒弹窗，并具备按工作区隔离的 RWLock 并发控制与子进程树整体终止能力。
- **省 Token 的会话连续性：** 热 `--resume` 会话、外部改动自动漂移注入、`<= 2 KB` 的 L1 工作区简报与 L1/L2/L3 分层状态，以及零 LLM 的 `claude_handoff` 交接包。
- **一条命令非侵入式接入：** `init-ai-team.sh` / `init-ai-team.ps1` 可在数秒内初始化或升级任意仓库；封装脚本统一收敛于 `.agents/scripts/`，幂等 `.gitignore` 托管块确保 `.agents/` 与 `GEMINI.md` 不进入业务提交。
- **适配任意 MCP 客户端：** 同一个零依赖 `mcp_server.py` 可运行在 Antigravity IDE、Claude Code CLI、Cursor、Windsurf 与通用 stdio 客户端中 —— 详见 [docs/universal-mcp_zh.md](docs/universal-mcp_zh.md)。

## 系统架构

```mermaid
flowchart LR
    U["开发者 (macOS / Linux / WSL2)"] --> A["Desktop App 账号 A (Neon 主规划与协调官)"]
    A -->|原生落盘| P[".agents/plans/*.md"]
    A --> M["MCP Server (mcp_server.py, 11 个工具)"]
    M -->|工作线程 + 读写锁| CR["Claude Runner (claude_runner.py)"]
    M -->|工作线程 + 读写锁| AR["Agy Runner (agy_runner.py)"]
    CR -->|写锁独占| SC["Claude CLI (claude_execute, 热会话 --resume)"]
    AR -->|写锁独占, Tier-2 兜底| AE["agy CLI 账号 B (agy_execute: hydrogen-xhigh)"]
    AR -->|读锁共享| AV["agy CLI 账号 B (agy_verify 一检: carbon-high)"]
    CR -->|读锁共享| OC["Claude CLI (claude_verify 重大改动二检: opus)"]
    AR -.->|读锁共享, 按需| AP["agy CLI 账号 B (agy_plan 规划分担)"]
    AR -.->|STATUS READY 宿主限定写入| P
    A -.->|UI / 双 CLI 均离线降级| CV["内置 self/research + Skills (桌面 Tier-3 / UI 1x)"]
    CR <-->|临时 GIT_INDEX_FILE 树| G["工作区与 Git 树 (不改动 .git/index)"]
    CR <-->|L1/L2/L3 + last_error + 会话索引| L[".agents/state/ (已 gitignore)"]
    AR <-->|agy:workspace + planner:workspace + 验收| L
```

- **账号 A —— Desktop App（`Gemini 4 Neon`）：** 原生规划与方案落盘（`.agents/plans/*.md`）、高频人机对齐、MCP 编排、双盲结论合并去重与最终汇总。
- **本地 `claude` CLI（`claude_execute*` / `claude_verify`）：** 以 `sonnet`（`Sonnet 5.5`）在 `"workspace"` 热会话上无人值守写代码；重大 / 高危变更时并行运行只读 `opus`（`Opus 5.5`）二检，并在 `agy` 不可用时自动顶替主审。
- **账号 B —— 本地 `agy` CLI（`agy_*` MCP 工具）：** 通过 `agy_verify`（`gemini-4-carbon-high`）承担日常跨厂商一检盲审，通过 `agy_execute`（`gemini-4-hydrogen-xhigh`）提供 Tier-2 兜底执行，并可按需 `agy_plan` 分担超大仓库扫描。

并发控制、盲审隔离与状态机制的深入剖析：**[docs/architecture_zh.md](docs/architecture_zh.md)**。

### 任务如何流转

1. **规划（账号 A）：** Antigravity Neon 澄清需求并输出 Delta Plan 或 `.agents/plans/<nn>-<topic>.md`；超大仓库扫描可按需交给 `agy_plan`。
2. **执行（Claude）：** `claude_execute` / `claude_execute_start` 在 `"workspace"` 热会话上无人值守实现计划，并自动感知外部漂移。
3. **盲审（Gemini，可选 + Opus）：** `agy_verify` 对每轮增量只读盲审；里程碑再并行追加互不可见的 `claude_verify`。
4. **恢复与迭代：** Claude 限流时由 `agy_execute` 从磁盘现状增量补完；盲审打回则回到 `claude_execute` 修复，最多 3 轮。

## 30 秒快速上手

**前置条件：**

- **Python 3.9+** 与 **Git**
- **Claude Code CLI**（`claude` 已在 `PATH` 中）
- **Google Antigravity 桌面端** + **`agy` CLI**（macOS / Linux / WSL2 原生运行；**macOS 与 Linux 无需 WSL2**）
- **Windows PowerShell** 支持完整的 Claude 工作流；`.agents/scripts/` 下的独立封装脚本也可直接在任意终端运行

| 平台 | 初始化脚本 | Claude 工作流（`claude_execute*`、`claude_verify`、`claude_handoff`、`--rollback`） | 账号 B（`agy_plan`、`agy_verify`、`agy_execute`） |
| :--- | :--- | :--- | :--- |
| **macOS / Linux / WSL2（原生 Shell）** | `scripts/init-ai-team.sh` | `.agents/scripts/claude-exec.sh` | `.agents/scripts/agy-exec.sh` |
| **Windows PowerShell** | `scripts/init-ai-team.ps1` | `.agents/scripts/claude-exec.ps1` | 通过 MCP 工具调用（暂未提供 PowerShell `agy-exec.ps1`） |

```bash
# macOS / Linux / WSL2 — 克隆仓库、部署到目标项目、进入项目目录，然后执行零消耗预检
git clone https://github.com/risingsunabc-byte/ai-teams.git
./ai-teams/scripts/init-ai-team.sh /path/to/your-project
cd /path/to/your-project
./.agents/scripts/claude-exec.sh --healthcheck --workspace .
./.agents/scripts/agy-exec.sh --healthcheck --workspace .
```

```powershell
# Windows PowerShell — 克隆仓库、部署到目标项目、进入项目目录，然后执行 Claude 预检
git clone https://github.com/risingsunabc-byte/ai-teams.git
.\ai-teams\scripts\init-ai-team.ps1 -TargetDir "C:\path\to\your-project"
cd "C:\path\to\your-project"
.\.agents\scripts\claude-exec.ps1 -Healthcheck -Workspace .
```

`--force` / `-Force` 原地升级、`--no-git-init` / `-NoGitInit`、独立 CLI 用法、退出码与启动验证清单，请参阅 **[docs/mcp-tools_zh.md](docs/mcp-tools_zh.md)**。

> **只想用终端？** 所有能力都提供 `.agents/scripts/` 下的独立 CLI 入口；桌面端对于盲审、执行与规划分担均为可选。

## 通用 MCP 服务器（适配任意客户端）

`.agents/plugins/claude-executor/mcp_server.py` 是基于 Python 3 标准库的**逐行 JSON-RPC 2.0 MCP stdio 服务器**——没有 `pip` 安装，也没有平台锁定。与 Antigravity `${PLUGIN_ROOT}` 配置的关键区别是：通用客户端直接指向 `mcp_server.py` 的绝对路径。

| 客户端 | 接入方式 |
| :--- | :--- |
| **Antigravity IDE** | 通过 `scripts/init-ai-team.*` 一条命令部署插件（见 [docs/mcp-tools_zh.md](docs/mcp-tools_zh.md)） |
| **Claude Code CLI** | `claude mcp add ai-teams -- python3 -B /abs/path/to/mcp_server.py`（也支持项目级 `.mcp.json`） |
| **Cursor** | `.cursor/mcp.json` -> 标准 `mcpServers` 条目 |
| **Windsurf / 通用 MCP 客户端** | 同一份 `mcpServers` JSON，`command` + `args` + `env` |
| **纯终端** | `.agents/scripts/claude-exec.sh` / `agy-exec.sh`，完全不需要 MCP 客户端 |

完整的可复制配置、低门槛组合（**无需**两个 Antigravity 账号，macOS/Linux 也无需 WSL2）以及 `CLAUDE_STRICT_MCP_CONFIG=1` 递归防护说明：**[docs/universal-mcp_zh.md](docs/universal-mcp_zh.md)**。

## 11 个 MCP 工具一览

| 工具 | 用途 |
| :--- | :--- |
| `claude_healthcheck` | Claude CLI 零消耗预检：路径、版本、`~/.claude`、Strict MCP、活跃任务与工作区状态 |
| `claude_execute` | 小中任务同步执行（默认 `150s`、上限 `165s`），`"workspace"` 热会话 + 外部漂移注入 |
| `claude_execute_start` | 重型长耗时任务异步启动（默认 `900s`、最长 `1800s`），返回 `job_id` |
| `claude_execute_status` | 统一轮询 `claude_execute_start` 及 `agy_plan` / `agy_execute` / `agy_verify`（`async_mode=true`）等异步任务 |
| `claude_execute_cancel` | 中止任意 Claude 或 Agy 任务，整树强杀子进程并释放 RWLock |
| `claude_verify` | 共享读锁；全新只读 Opus 二检盲审（`diff_scope`: `last_run` / `workspace`），来源 `claude` |
| `claude_handoff` | 零 LLM 只读生成 UTF-8 交接包（`continue` 含 `Interrupted Run Recovery`、`fix_review`、`new_plan`）+ L1/L2/L3 检索 |
| `agy_healthcheck` | Agy CLI 零消耗预检：路径、版本、`~/.gemini/antigravity-cli/settings.json`、一检 / 兜底执行 / 规划默认配置 |
| `agy_plan` | 账号 B 按需只读规划分担：共享读锁、热会话 `planner:workspace`、`STATUS: READY` 时宿主安全写入 `.agents/plans/` |
| `agy_verify` | 账号 B 跨厂商主一检盲审：全新只读 `agy --mode plan`（`gemini-4-carbon-high`，无 `--resume`），来源 `agy` |
| `agy_execute` | Claude 限流 / 故障时的 Tier-2 兜底执行：独占写锁、`gemini-4-hydrogen-xhigh`、读取 `last_error` 增量续接 |

完整的 Schema、默认配置、环境变量覆写与 CLI 参数：**[docs/mcp-tools_zh.md](docs/mcp-tools_zh.md)**。

## 文档导航

| 文档 | 内容 |
| :--- | :--- |
| [docs/architecture_zh.md](docs/architecture_zh.md) | 运行时并发、核心原理、路由矩阵、接力时序、Swarm / Teamwork 组合玩法与安全护栏 |
| [docs/mcp-tools_zh.md](docs/mcp-tools_zh.md) | 模型路由、11 个 MCP 工具、`mcp_config.json` 默认值、独立 CLI、初始化升级与启动清单 |
| [docs/universal-mcp_zh.md](docs/universal-mcp_zh.md) | 任意 MCP 客户端接入指南（Claude Code、Cursor、Windsurf 等） |
| [CHANGELOG.md](CHANGELOG.md) | 从 v2.0 到 v2.6.0 的全部已交付里程碑与 v2.7+ 规划 |
| [CONTRIBUTING.md](CONTRIBUTING.md) | 仓库结构、设计原则、本地验证方式与高价值贡献方向 |
| [README.md](README.md) | English landing page |
| [docs/architecture.md](docs/architecture.md) | Architecture & internal design (English) |
| [docs/mcp-tools.md](docs/mcp-tools.md) | MCP tools, CLI, setup (English) |
| [docs/universal-mcp.md](docs/universal-mcp.md) | Universal MCP setup (English) |

## 后续规划与参与贡献

自动化安装器生成器（`scripts/build_installers.py`）与跨平台 CI 均已落地，当前**第一优先级**的开放贡献是：

- **可插拔外部 CLI 适配器** —— Codex CLI、Gemini CLI、Aider 或 OpenCode 的原生 runner，直接消费零 LLM 的 `claude_handoff` 交接包。**如果你正在使用上述工具或订阅，我们非常欢迎你的加入！**
- **Windows `agy-exec.ps1` 对等支持**，把账号 B 工作流扩展到 POSIX 封装脚本之外。
- **Token / 成本统计**，在 `workspace-brief.md` 中汇总 `claude` 与 `agy` 双引擎消耗。
- **纯 CLI / 单账号示例**，帮助用户在没有 Antigravity 桌面端的情况下运行（现有组合见 [docs/universal-mcp_zh.md](docs/universal-mcp_zh.md)）。

请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)，再到 [github.com/risingsunabc-byte/ai-teams/issues](https://github.com/risingsunabc-byte/ai-teams/issues) 提交问题或建议。

## 许可证

基于 **Apache License 2.0** 发布 —— 详见 [LICENSE](LICENSE)。

**关键词：** `Google Antigravity` · `Antigravity CLI (agy)` · `Claude Code CLI` · `Model Context Protocol (MCP Server)` · `GEMINI.md` · `多智能体编程` · `AI 编程团队` · `跨模型双盲代码审查` · `Anthropic Claude (Sonnet / Opus)` · `Google Gemini` · `限流自动切换` · `通用 MCP` · `macOS / Linux / WSL2 / Windows PowerShell`
