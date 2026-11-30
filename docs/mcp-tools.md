# MCP Tools, Model Routing & CLI

[Home](../README.md) · [简体中文](mcp-tools_zh.md) · [Architecture](architecture.md) · [中文架构](architecture_zh.md) · [Universal MCP](universal-mcp.md) · [中文 Universal MCP](universal-mcp_zh.md)

Everything you need to run `ai-teams`: which model handles which stage, all 11 MCP tools, `mcp_config.json` defaults and environment overrides, standalone CLI testing, initializer/upgrade behavior, and the Antigravity startup checklist.

## Model Routing & 11 MCP Tools

| Stage / Role | Config / Tool | Account / Model | Execution Engine |
| :--- | :--- | :--- | :--- |
| **1. Primary Planning & Coordinator** | `GEMINI.md` / Main Session | Account A (`Gemini 4 Neon`) | Native Desktop App planning, clarification, MCP & audit synthesis |
| **1. Optional Plan Offload** | `agy_plan` (MCP) / `.agents/scripts/agy-exec.sh` | Account B (`agy` settings.json or `AGY_PLAN_MODEL`) | On-demand `agy --mode plan --sandbox` for huge repo scans |
| **2. Primary Execution** | `claude_execute*` / `.agents/scripts/claude-exec.*` | Local `claude` (`sonnet` -> Sonnet 5.5) | Headless Claude CLI (warm `"workspace"` session + drift) |
| **2. Tier-2 Fallback Execution** | `agy_execute` (MCP) / `.agents/scripts/agy-exec.sh --execute` | Account B (`AGY_EXECUTE_MODEL=gemini-4-hydrogen-xhigh`) | Incremental recovery on Claude limit (`"agy:workspace"` + Write Lock) |
| **2. Tier-3 Fallback Execution** | `.agents/skills/fallback-execute/SKILL.md` | Account A built-in `self` (`flash`, `1x`) | Gemini 4 Hydrogen (only if BOTH `claude` and `agy` fail) |
| **3. Primary Blind Audit** | `agy_verify` (MCP) / `.agents/scripts/agy-exec.sh --verify` | Account B (`AGY_VERIFY_MODEL=gemini-4-carbon-high`) | Fresh read-only `agy --mode plan` (`diff_scope="last_run"`, Read Lock) |
| **3. Secondary Parallel / Agy Fallback** | `claude_verify` / `.agents/scripts/claude-exec.* --verify` | Local `claude` (`opus` -> Opus 5.5) | Fresh read-only Claude CLI (parallel on major changes; primary if `agy` down) |
| **3. UI / Dual-Outage Audit** | `.agents/skills/fallback-verify/SKILL.md` | Account A built-in `self` / `research` (`pro`, `1x`) | Gemini 4 Carbon (interactive browser UI or dual CLI outage) |

| MCP Tool | When to Use | Core Behavior |
| :--- | :--- | :--- |
| `claude_healthcheck` | Zero-cost Claude preflight | Checks `claude` binary, version, `~/.claude`, strict MCP, active jobs & workspace state |
| `claude_execute` | Small/medium edits (<= 2 min) | Sync (`150s` default, `165s` cap); warm `"workspace"` session + external drift |
| `claude_execute_start` | Heavy edits (`npm install`, bulk codegen) | Starts asynchronously (`1800s` max, `900s` default), returns `job_id` |
| `claude_execute_status` | Poll async jobs | Polls any async job from `claude_execute_start`, `agy_plan`, `agy_execute`, or `agy_verify` (`async_mode=true`) |
| `claude_execute_cancel` | Abort active jobs | Cancels any Claude or Agy job, kills child process tree, releases RWLock |
| `claude_verify` | Parallel secondary audit / Agy fallback | Shared read lock; fresh Opus audit on major/high-risk changes (`diff_scope`: `last_run` or `workspace`); source `claude` |
| `claude_handoff` | Agent switch / recovery / search | Zero-LLM read-only UTF-8 Markdown packet (`continue` incl. `Interrupted Run Recovery`, `fix_review`, `new_plan`) + L1/L2/L3 search |
| `agy_healthcheck` | Zero-cost Agy CLI preflight | Checks `agy` binary, `agy --version`, `~/.gemini/antigravity-cli/settings.json`, verify/execute/plan defaults & workspace state |
| `agy_plan` | On-demand Account B plan offload | Shared read lock; warm `planner:workspace` (`NEED_CLARIFICATION` / `READY` / `BLOCKED`), safe `.agents/plans/` write on `READY`, `async_mode` option |
| `agy_verify` | Primary cross-vendor blind audit | Shared read lock; fresh `agy --mode plan` (default `gemini-4-carbon-high`, no `--resume`), tracks issues under `source="agy"`, `async_mode` option |
| `agy_execute` | Tier-2 fallback on Claude quota/outage | Exclusive write lock; Account B execution (`gemini-4-hydrogen-xhigh`, `"agy:workspace"`), continues incrementally from `last_error`, `async_mode` option |

> [mcp_config.json](../.agents/plugins/claude-executor/mcp_config.json) launches `mcp_server.py` with `python3 -B` (zero `__pycache__`), sets `CLAUDE_MODEL=sonnet`, `CLAUDE_EFFORT=high`, `CLAUDE_MAX_TURNS=40`, `CLAUDE_VERIFY_MODEL=opus`, `CLAUDE_VERIFY_EFFORT=high`, `CLAUDE_VERIFY_MAX_TURNS=25`, `AGY_VERIFY_MODEL="gemini-4-carbon-high"`, and `AGY_EXECUTE_MODEL="gemini-4-hydrogen-xhigh"`, while leaving `AGY_PLAN_MODEL=""` and `AGY_EFFORT=""` (because `agy 1.5.18` model slugs already encode reasoning tiers). Set `CLAUDE_EFFORT=""` / `CLAUDE_VERIFY_EFFORT=""` to omit `--effort` and follow `~/.claude/settings.json`, set `AGY_VERIFY_MODEL=""` or `AGY_EXECUTE_MODEL=""` to follow Account B's `settings.json`, or pass `model` / `effort` per call.

## Using with Claude Code, Cursor & Other MCP Clients

Antigravity is not the only client. `mcp_server.py` is a standard newline-delimited JSON-RPC 2.0 stdio server, so **Claude Code CLI, Cursor, Windsurf, and generic MCP clients** can register it directly and expose the same 11 tools. The only difference is that universal clients point at the absolute path of `mcp_server.py` instead of Antigravity's `${PLUGIN_ROOT}`.

```bash
# Claude Code CLI one-liner
claude mcp add ai-teams -- python3 -B /abs/path/to/your-project/.agents/plugins/claude-executor/mcp_server.py
```

Copy-paste `.mcp.json` / `.cursor/mcp.json` / `mcpServers` snippets, Windows `python` variants, recommended low-friction combinations, and the `CLAUDE_STRICT_MCP_CONFIG=1` recursion guard: **[universal-mcp.md](universal-mcp.md)** (中文：[universal-mcp_zh.md](universal-mcp_zh.md)).

## Standalone CLI Testing

**macOS / Linux / WSL2 (Native Shell):**

```bash
# Claude CLI wrapper (under .agents/scripts/)
./.agents/scripts/claude-exec.sh --healthcheck --workspace .
./.agents/scripts/claude-exec.sh --workspace . --plan-file .agents/plans/01-auth.md --model sonnet --effort high --timeout 600
./.agents/scripts/claude-exec.sh --workspace . --plan-file .agents/plans/01-auth.md --verify --verify-cmd "pytest -q"
./.agents/scripts/claude-exec.sh --workspace . --plan-file .agents/plans/01-auth.md --verify --diff-scope workspace
./.agents/scripts/claude-exec.sh --session-mode resume --plan "Fix Opus review item 1"
./.agents/scripts/claude-exec.sh --handoff --workspace . --handoff-mode continue --max-bytes 3072
./.agents/scripts/claude-exec.sh --handoff --workspace . --search "verify_token"
./.agents/scripts/claude-exec.sh --workspace . --rollback

# Antigravity CLI wrapper (Account B, macOS / Linux / WSL2 — primary verify, fallback execute, or optional plan)
./.agents/scripts/agy-exec.sh --healthcheck --workspace .
./.agents/scripts/agy-exec.sh --workspace . --verify --plan-file .agents/plans/01-auth.md --diff-scope last_run --verify-cmd "pytest -q"
./.agents/scripts/agy-exec.sh --workspace . --verify --model gemini-4-neon-xhigh --diff-scope workspace --verify-cmd "pytest -q"
./.agents/scripts/agy-exec.sh --workspace . --execute --plan-file .agents/plans/01-auth.md --verify-cmd "pytest -q"
./.agents/scripts/agy-exec.sh --workspace . --plan --request "Design auth module" --save-plan-file .agents/plans/01-auth.md
```

**Windows PowerShell:**

```powershell
# Claude CLI wrapper (under .agents\scripts\)
.\.agents\scripts\claude-exec.ps1 -Healthcheck -Workspace .
.\.agents\scripts\claude-exec.ps1 -Workspace . -PlanFile .agents\plans\01-auth.md -Model sonnet -Effort high -Timeout 600
.\.agents\scripts\claude-exec.ps1 -Workspace . -PlanFile .agents\plans\01-auth.md -Verify -DiffScope workspace
.\.agents\scripts\claude-exec.ps1 -Handoff -Workspace . -HandoffMode fix_review -MaxBytes 3072
.\.agents\scripts\claude-exec.ps1 -Rollback -Workspace .
```

**CLI exit codes:**

- `--verify`: `0 = PASS`, `2 = BLOCKED`, `3 = FAIL`, `1 = ERROR / read_only_violation`
- `--execute`: `0 = DONE`, `2 = BLOCKED`, `1 = ERROR / BUSY`
- `--plan`: `0 = READY`, `2 = NEED_CLARIFICATION | BLOCKED`, `1 = ERROR`

`--rollback` is CLI-only (not an MCP tool). Override binaries via `"CLAUDE_BIN"` or `"AGY_BIN"` in [mcp_config.json](../.agents/plugins/claude-executor/mcp_config.json).

## Initializing & Upgrading Existing Projects

```bash
# macOS / Linux / WSL2 — writes 10 managed files into .agents/ + GEMINI.md, adds idempotent .gitignore block, auto runs `git init` if needed
./scripts/init-ai-team.sh /path/to/your-project               # New project (skips existing managed files)
./scripts/init-ai-team.sh /path/to/your-project --force       # In-place upgrade + cleanup retired/legacy files (never overwrites user .gitignore or scripts/)
./scripts/init-ai-team.sh /path/to/your-project --no-git-init # Skip automatic `git init`
./scripts/init-ai-team.sh --help
```

```powershell
# Windows PowerShell (writes 9 managed files, sets "command": "python", adds idempotent .gitignore block, auto runs `git init`)
.\scripts\init-ai-team.ps1 -TargetDir "C:\path\to\your-project"
.\scripts\init-ai-team.ps1 -TargetDir "C:\path\to\your-project" -Force
.\scripts\init-ai-team.ps1 -TargetDir "C:\path\to\your-project" -NoGitInit
```

> Note: Neither initializer creates a root `scripts/` directory in your target project — wrapper scripts live cleanly inside `.agents/scripts/`. Even with `--force` / `-Force`, the managed `.gitignore` block (`# >>> ai-teams (managed) >>>` hiding `.agents/` and `GEMINI.md`) is only appended once without overwriting your existing `.gitignore` rules; all 6 retired `.agents/agents/*.md` custom agents plus legacy `scripts/claude-exec.*` / `scripts/agy-exec.sh` are removed (an emptied `.agents/agents` or `scripts` dir is only deleted when completely empty, so your own custom agents are preserved), while non-force runs print a `[WARN]` about the `4x` quota risk (`antigravity-cli#1890`).

## Startup Checklist (Antigravity Desktop App)

1. Open the project -> left sidebar **Skills & Customizations**:
   - **Rules**: confirm `GEMINI.md` is loaded;
   - **Plugins**: check `~/.gemini` vs workspace plugin loading via MCP Servers (workspace plugins run even when the project Plugins panel shows only `Global` entries);
   - **Skills**: confirm `fallback-execute` and `fallback-verify` are available on demand, and under **Custom Agents** confirm no legacy `ai-teams` custom agents remain (everything runs at the `1x` standard quota rate).
2. Open **Additional Options (...) -> MCP Servers** (refresh/reload window after upgrading) and verify `claude-executor` exposes all **11 tools**: `claude_healthcheck`, `claude_execute`, `claude_execute_start`, `claude_execute_status`, `claude_execute_cancel`, `claude_verify`, `claude_handoff`, `agy_healthcheck`, `agy_plan`, `agy_verify`, `agy_execute`.
3. Select standalone **Gemini 4 Neon** in Account A's model picker, verify `claude_healthcheck` (`default_effort: "high"`, `default_verify_effort: "high"`) and `agy_healthcheck` (`ok: true`, `default_verify_model: "gemini-4-carbon-high"`, `default_execute_model: "gemini-4-hydrogen-xhigh"`), and start coding!

---

[Home](../README.md) · [简体中文](mcp-tools_zh.md) · [Architecture](architecture.md) · [中文架构](architecture_zh.md) · [Universal MCP](universal-mcp.md) · [中文 Universal MCP](universal-mcp_zh.md)
