# MCP 工具、模型路由与 CLI

[首页](../README_zh.md) · [English](mcp-tools.md) · [架构与内部机制](architecture_zh.md) · [English Architecture](architecture.md) · [Universal MCP](universal-mcp_zh.md) · [English Universal MCP](universal-mcp.md)

运行 `ai-teams` 所需的全部信息：哪个阶段由哪个模型负责、11 个 MCP 工具、`mcp_config.json` 默认配置与环境变量覆写、终端独立 CLI 测试、初始化/升级行为，以及 Antigravity 启动验证清单。

## 模型路由与 11 个 MCP 工具

| 阶段 / 角色 | 配置文件 / 工具 | 账号 / 模型 | 实际职责 |
| :--- | :--- | :--- | :--- |
| **1. 主规划与协调** | `GEMINI.md` / Desktop 主窗口 | 账号 A（`Gemini 4 Neon`） | 原生规划、人机对话、调度 MCP 与双盲结论汇总 |
| **1. 按需规划分担** | `agy_plan` / `.agents/scripts/agy-exec.sh` | 账号 B（读 `agy` settings.json 或 `AGY_PLAN_MODEL`） | 按需运行 `agy --mode plan --sandbox` 承担超大仓库规划 |
| **2. 默认执行** | `claude_execute*` / `.agents/scripts/claude-exec.*` | 本地 `claude`（`sonnet` -> Sonnet 5.5） | 无确认写代码（`workspace` 热会话 + 外部漂移感知） |
| **2. Tier-2 兜底执行** | `agy_execute` / `.agents/scripts/agy-exec.sh --execute` | 账号 B（`AGY_EXECUTE_MODEL=gemini-4-hydrogen-xhigh`） | Claude 触及限流/故障时从断点**增量接续**（`"agy:workspace"` + 写锁） |
| **2. Tier-3 兜底执行** | `.agents/skills/fallback-execute/SKILL.md` | 账号 A 内置 `self`（`flash`，`1x`） | Gemini 4 Hydrogen（仅当 `claude` 与 `agy` 双离线时启用） |
| **3. 一检主盲审** | `agy_verify` / `.agents/scripts/agy-exec.sh --verify` | 账号 B（`AGY_VERIFY_MODEL=gemini-4-carbon-high`） | 日常单轮跨厂商只读盲审（共享读锁，来源 `agy`） |
| **3. 二检并行 / 兜底** | `claude_verify` / `.agents/scripts/claude-exec.* --verify` | 本地 `claude`（`opus` -> Opus 5.5） | 重大改动并行独立二检盲审；`agy` 不可用时顶替一检（来源 `claude`） |
| **3. UI / 双离线兜底** | `.agents/skills/fallback-verify/SKILL.md` | 账号 A 内置 `self` / `research`（`pro`，`1x`） | 浏览器 UI 实测或双 CLI 均故障时的降级验收 |

| MCP 工具 | 适用场景 | 核心机制 |
| :--- | :--- | :--- |
| `claude_healthcheck` | Claude CLI 零消耗预检 | 检查 `claude` 路径、版本、`~/.claude`、Strict MCP 与工作区状态 |
| `claude_execute` | 小中任务（<= 2 分钟） | 同步快通道（`150s`/`165s`）；`"workspace"` 热会话 + 外部漂移 |
| `claude_execute_start` | 重型长耗时任务 | 异步后台启动（最长 `1800s`），返回 `job_id` |
| `claude_execute_status` | 长轮询异步进度 | 统一查询 `claude_execute_start` 及 `agy_plan` / `agy_execute` / `agy_verify`（`async_mode=true`） |
| `claude_execute_cancel` | 中止活跃任务 | 整树强杀 Claude 或 Agy 子进程并释放 RWLock |
| `claude_verify` | 重大改动二检 / `agy` 降级兜底 | 共享读锁；全新只读 Opus 审计（`diff_scope`: `last_run` / `workspace`）；来源 `claude` |
| `claude_handoff` | 跨代理交接 / 中断恢复 / 检索 | 零 LLM 只读生成 UTF-8 交接包（`continue` 含 `Interrupted Run Recovery`、`fix_review`、`new_plan`）+ L1/L2/L3 检索 |
| `agy_healthcheck` | Agy CLI 零消耗预检 | 检查 `agy` 路径、版本、`~/.gemini/antigravity-cli/settings.json`、一检/兜底执行/规划默认配置与工作区状态 |
| `agy_plan` | 账号 B 按需只读规划分担 | 共享读锁；热会话 `planner:workspace`；`NEED_CLARIFICATION` / `READY` / `BLOCKED`；宿主安全写入 `save_plan_file`；支持 `async_mode=true` |
| `agy_verify` | 账号 B 跨厂商主一检盲审 | 共享读锁；全新 `agy --mode plan`（默认 `gemini-4-carbon-high`，绝不 `--resume`）；分源记入 `open_issues_by_source["agy"]`；支持 `async_mode=true` |
| `agy_execute` | Tier-2 兜底接续执行 | 独占写锁；账号 B 无头执行（默认 `gemini-4-hydrogen-xhigh`，`"agy:workspace"`）；读取 `last_error` 增量续接；支持 `async_mode=true` |

> [mcp_config.json](../.agents/plugins/claude-executor/mcp_config.json) 使用 `python3 -B` 启动 `mcp_server.py`（零 `__pycache__`），默认配置 `CLAUDE_MODEL=sonnet`、`CLAUDE_EFFORT=high`、`CLAUDE_MAX_TURNS=40`、`CLAUDE_VERIFY_MODEL=opus`、`CLAUDE_VERIFY_EFFORT=high`、`CLAUDE_VERIFY_MAX_TURNS=25`，并将 `AGY_VERIFY_MODEL` 设为 `"gemini-4-carbon-high"`、`AGY_EXECUTE_MODEL` 设为 `"gemini-4-hydrogen-xhigh"`，`AGY_PLAN_MODEL` 与 `AGY_EFFORT` 留空（实测 `agy 1.5.18` 的模型名已内置档位）。如需省去 `--effort` 并改读 `~/.claude/settings.json`，可将 `CLAUDE_EFFORT` / `CLAUDE_VERIFY_EFFORT` 置为 `""`；如需跟随账号 B `settings.json`，可将相应 `AGY_*_MODEL` 置为 `""`；也可在单次调用时覆写 `model` 或 `effort`。

## 与 Claude Code、Cursor 等 MCP 客户端配合使用

Antigravity 并非唯一客户端。`mcp_server.py` 是标准的逐行 JSON-RPC 2.0 stdio 服务器，因此 **Claude Code CLI、Cursor、Windsurf 与通用 MCP 客户端**都可以直接注册并暴露同样的 11 个工具。唯一区别是：通用客户端需要指向 `mcp_server.py` 的绝对路径，而非 Antigravity 的 `${PLUGIN_ROOT}`。

```bash
# Claude Code CLI 一行注册
claude mcp add ai-teams -- python3 -B /abs/path/to/your-project/.agents/plugins/claude-executor/mcp_server.py
```

可直接复制的 `.mcp.json` / `.cursor/mcp.json` / `mcpServers` 片段、Windows `python` 写法、推荐的低门槛组合以及 `CLAUDE_STRICT_MCP_CONFIG=1` 递归防护说明：**[universal-mcp_zh.md](universal-mcp_zh.md)**（English：[universal-mcp.md](universal-mcp.md)）。

## 终端独立 CLI 测试

**macOS / Linux / WSL2（原生 Shell）：**

```bash
# Claude CLI 入口（统一位于 .agents/scripts/）
./.agents/scripts/claude-exec.sh --healthcheck --workspace .
./.agents/scripts/claude-exec.sh --workspace . --plan-file .agents/plans/01-auth.md --model sonnet --effort high --timeout 600
./.agents/scripts/claude-exec.sh --workspace . --plan-file .agents/plans/01-auth.md --verify --verify-cmd "pytest -q"
./.agents/scripts/claude-exec.sh --workspace . --plan-file .agents/plans/01-auth.md --verify --diff-scope workspace
./.agents/scripts/claude-exec.sh --session-mode resume --plan "Fix Opus review item 1"
./.agents/scripts/claude-exec.sh --handoff --workspace . --handoff-mode continue --max-bytes 3072
./.agents/scripts/claude-exec.sh --handoff --workspace . --search "verify_token"
./.agents/scripts/claude-exec.sh --workspace . --rollback

# Antigravity CLI 入口（账号 B，macOS / Linux / WSL2 —— 默认一检盲审 / 兜底执行 / 按需规划）
./.agents/scripts/agy-exec.sh --healthcheck --workspace .
./.agents/scripts/agy-exec.sh --workspace . --verify --plan-file .agents/plans/01-auth.md --diff-scope last_run --verify-cmd "pytest -q"
./.agents/scripts/agy-exec.sh --workspace . --verify --model gemini-4-neon-xhigh --diff-scope workspace --verify-cmd "pytest -q"
./.agents/scripts/agy-exec.sh --workspace . --execute --plan-file .agents/plans/01-auth.md --verify-cmd "pytest -q"
./.agents/scripts/agy-exec.sh --workspace . --plan --request "Design auth module" --save-plan-file .agents/plans/01-auth.md
```

**Windows PowerShell：**

```powershell
# Claude CLI 入口（统一位于 .agents\scripts\）
.\.agents\scripts\claude-exec.ps1 -Healthcheck -Workspace .
.\.agents\scripts\claude-exec.ps1 -Workspace . -PlanFile .agents\plans\01-auth.md -Model sonnet -Effort high -Timeout 600
.\.agents\scripts\claude-exec.ps1 -Workspace . -PlanFile .agents\plans\01-auth.md -Verify -DiffScope workspace
.\.agents\scripts\claude-exec.ps1 -Handoff -Workspace . -HandoffMode fix_review -MaxBytes 3072
.\.agents\scripts\claude-exec.ps1 -Rollback -Workspace .
```

**CLI 退出码：**

- `--verify`：`0 = PASS`、`2 = BLOCKED`、`3 = FAIL`、`1 = ERROR / read_only_violation`
- `--execute`：`0 = DONE`、`2 = BLOCKED`、`1 = ERROR / BUSY`
- `--plan`：`0 = READY`、`2 = NEED_CLARIFICATION | BLOCKED`、`1 = ERROR`

`--rollback` 仅限 CLI 使用（不是 MCP 工具）。若二进制不在默认目录，可在 [mcp_config.json](../.agents/plugins/claude-executor/mcp_config.json) 的 `env` 中配置 `"CLAUDE_BIN"` 或 `"AGY_BIN"`。

## 初始化新项目或一键升级已有项目

```bash
# macOS / Linux / WSL2（原生 Shell）—— 自动部署 10 个受管文件到 .agents/ 与 GEMINI.md，幂等维护 .gitignore，非 Git 目录自动 `git init`
./scripts/init-ai-team.sh /path/to/your-project               # 新项目初始化（已存在受管文件会跳过）
./scripts/init-ai-team.sh /path/to/your-project --force       # 已有项目原地升级并清理旧版遗留文件（绝不覆盖已有 .gitignore 与业务 scripts/）
./scripts/init-ai-team.sh /path/to/your-project --no-git-init # 跳过自动 git init
./scripts/init-ai-team.sh --help
```

```powershell
# Windows PowerShell（部署 9 个受管文件、自动设 "command": "python"、维护 .gitignore 并按需 `git init`）
.\scripts\init-ai-team.ps1 -TargetDir "C:\path\to\your-project"
.\scripts\init-ai-team.ps1 -TargetDir "C:\path\to\your-project" -Force
.\scripts\init-ai-team.ps1 -TargetDir "C:\path\to\your-project" -NoGitInit
```

> 说明：初始化脚本绝不会在目标项目根目录新建 `scripts/`，封装脚本统一位于 `.agents/scripts/`；`# >>> ai-teams (managed) >>>`（忽略 `.agents/` 与 `GEMINI.md`）会幂等写入 `.gitignore`，即使加了 `--force` / `-Force` 也绝不覆盖你原有的 `.gitignore` 规则，并会清理全部 6 个已退役的 `.agents/agents/*.md` 自定义代理以及旧路径 `scripts/claude-exec.*` / `scripts/agy-exec.sh`（仅当 `.agents/agents` 或 `scripts/` 完全为空时才移除空目录，从而保留你自己的自定义代理）；非强制升级时会打印 `[WARN]` 提醒 `4x` 额度风险（`antigravity-cli#1890`）。

## 启动后验证 Checklist（Antigravity Desktop App）

1. 打开项目 -> 左侧栏 **Skills & Customizations**：
   - **Rules** 下确认已加载 `GEMINI.md`；
   - **Skills** 下确认可按需使用 `fallback-execute` 与 `fallback-verify`，并在 **Custom Agents** 下确认不再残留任何 `ai-teams` 旧版自定义代理（全部以 `1x` 标准额度运行）。
   *(注：Antigravity 的 Plugins 面板通常只展示 `Global` 全局插件，项目工作区插件会在 MCP Servers 后台自动激活。)*
2. 打开 **Additional Options (...) -> MCP Servers**（升级旧项目后建议点击刷新或重载窗口），确认 `claude-executor` 已连接并包含全部 **11 个工具**：`claude_healthcheck`、`claude_execute`、`claude_execute_start`、`claude_execute_status`、`claude_execute_cancel`、`claude_verify`、`claude_handoff`、`agy_healthcheck`、`agy_plan`、`agy_verify`、`agy_execute`。
3. 推荐左下角选 **Gemini 4 Neon**（账号 A），先跑一次 `claude_healthcheck`（确认 `default_effort: "high"`、`default_verify_effort: "high"`）与 `agy_healthcheck`（确认 `ok: true` 且包含 `default_verify_model: "gemini-4-carbon-high"`、`default_execute_model: "gemini-4-hydrogen-xhigh"`），即可直接对话开发！

---

[首页](../README_zh.md) · [English](mcp-tools.md) · [架构与内部机制](architecture_zh.md) · [English Architecture](architecture.md) · [Universal MCP](universal-mcp_zh.md) · [English Universal MCP](universal-mcp.md)
