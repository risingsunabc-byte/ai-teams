# Universal MCP: Use ai-teams from Any MCP Client

[Home](../README.md) · [简体中文](universal-mcp_zh.md) · [MCP Tools & CLI](mcp-tools.md) · [中文 MCP Tools](mcp-tools_zh.md) · [Architecture](architecture.md) · [中文架构](architecture_zh.md)

`.agents/plugins/claude-executor/mcp_server.py` is a **standard newline-delimited JSON-RPC 2.0 MCP stdio server** implemented entirely against the Python 3 standard library (`0` `pip` / `npm` dependencies, launched with `python3 -B` so it never writes `__pycache__`). Any MCP-compatible client that can spawn a subprocess and exchange JSON-RPC over stdin/stdout can drive it — on **macOS, Linux, WSL2, and Windows** — not only the Antigravity Desktop App.

Logs are written to stderr and every stdout line is a complete JSON-RPC message, so generic clients can talk to the server without adapters.

## One Server, 11 Tools

The same process exposes the full toolset to every client:

- **Execution:** `claude_execute`, `claude_execute_start`, `claude_execute_status`, `claude_execute_cancel`
- **Verification:** `claude_verify` (Opus secondary audit) and `agy_verify` (primary cross-vendor audit)
- **Failover:** `agy_execute` (Account B incremental recovery)
- **Planning:** `agy_plan` (Account B plan offload)
- **Continuity:** `claude_handoff` (zero-LLM packets + L1/L2/L3 search)
- **Preflight:** `claude_healthcheck`, `agy_healthcheck`

## Key Difference: `${PLUGIN_ROOT}` vs. an Absolute Path

Antigravity's `.agents/plugins/claude-executor/mcp_config.json` points at the server with `${PLUGIN_ROOT}`:

```json
{
  "mcpServers": {
    "claude-executor": {
      "command": "python3",
      "args": ["-B", "${PLUGIN_ROOT}/mcp_server.py"]
    }
  }
}
```

Antigravity expands `${PLUGIN_ROOT}` from the plugin directory. **Universal MCP clients do not understand that variable.** For Claude Code, Cursor, Windsurf, and generic clients, point `command`/`args` directly at the absolute path of `mcp_server.py` on disk. If you are running from a clone of this repository instead of an installed target project, substitute the clone path, e.g. `/abs/path/to/ai-teams/.agents/plugins/claude-executor/mcp_server.py`.

## Claude Code CLI

Register the server once from a shell:

```bash
# Project scope (default is local scope; use --scope project to write .mcp.json)
claude mcp add ai-teams -- python3 -B /abs/path/to/your-project/.agents/plugins/claude-executor/mcp_server.py

# Add environment overrides with -e (repeatable) before the `--` separator
claude mcp add ai-teams \
  -e AGY_VERIFY_MODEL=gemini-4-carbon-high \
  -e CLAUDE_MODEL=sonnet \
  -- python3 -B /abs/path/to/your-project/.agents/plugins/claude-executor/mcp_server.py

claude mcp list
```

If `ai-teams` is already registered, run `claude mcp remove ai-teams` first, then re-add it.

A project-level `.mcp.json` works too (checked into the target project, or kept local):

```json
{
  "mcpServers": {
    "ai-teams": {
      "command": "python3",
      "args": ["-B", "/abs/path/to/your-project/.agents/plugins/claude-executor/mcp_server.py"],
      "env": {
        "CLAUDE_MODEL": "sonnet",
        "CLAUDE_EFFORT": "high",
        "CLAUDE_STRICT_MCP_CONFIG": "1",
        "AGY_VERIFY_MODEL": "gemini-4-carbon-high",
        "AGY_EXECUTE_MODEL": "gemini-4-hydrogen-xhigh",
        "AGY_SANDBOX": "1"
      }
    }
  }
}
```

**Why Claude Code users want this:** inside a Claude Code session you gain `agy_verify` (cross-vendor blind audit by Gemini), `agy_execute` (quota failover when Claude is limited), `agy_plan` (offloaded planning), `claude_handoff` (portable packets for another agent), and the zero-cost `*_healthcheck` tools. Note that `claude_execute*` and `claude_verify` spawn a **nested** `claude` CLI; when you are already inside Claude Code, prefer the `agy_*` tools for cross-vendor work and call `claude_execute*` from your own wrapper scripts.

## Cursor

Create `.cursor/mcp.json` in the project (or `~/.cursor/mcp.json` for all projects):

```json
{
  "mcpServers": {
    "ai-teams": {
      "command": "python3",
      "args": ["-B", "/abs/path/to/your-project/.agents/plugins/claude-executor/mcp_server.py"],
      "env": {
        "AGY_VERIFY_MODEL": "gemini-4-carbon-high",
        "CLAUDE_STRICT_MCP_CONFIG": "1"
      }
    }
  }
}
```

- **macOS / Linux / WSL2:** use `"command": "python3"` as shown.
- **Windows:** use `"command": "python"` and a forward-slash absolute path such as `C:/path/to/your-project/.agents/plugins/claude-executor/mcp_server.py`.

Reload the MCP panel in Cursor and confirm the 11 tools appear.

## Windsurf & Generic MCP Clients

Windsurf reads `~/.codeium/windsurf/mcp_config.json`; most other clients accept the same standard `mcpServers` map (some name the file `mcp.json` or expose it in a settings UI):

```json
{
  "mcpServers": {
    "ai-teams": {
      "command": "python3",
      "args": ["-B", "/abs/path/to/your-project/.agents/plugins/claude-executor/mcp_server.py"],
      "env": {
        "CLAUDE_STRICT_MCP_CONFIG": "1",
        "AGY_VERIFY_MODEL": "gemini-4-carbon-high",
        "AGY_EXECUTE_MODEL": "gemini-4-hydrogen-xhigh"
      }
    }
  }
}
```

Any client that supports stdio MCP servers and can pass `command`, `args`, and `env` will work unchanged. Override binaries with `CLAUDE_BIN` / `AGY_BIN` if they are not on the client's `PATH`.

## Antigravity IDE

You do **not** need any of the snippets above for Antigravity. It consumes the bundled plugin directly through `${PLUGIN_ROOT}`; one-command drop-in setup, defaults, and the startup checklist live in [mcp-tools.md](mcp-tools.md) (中文：[mcp-tools_zh.md](mcp-tools_zh.md)).

## Recommended Low-Friction Combinations

The reference topology — **two Antigravity accounts plus WSL2** — is one option, not a requirement. These combinations work with fewer moving parts:

| Setup | What you actually need | Why it is low-friction |
| :--- | :--- | :--- |
| **Native macOS / Linux / WSL2 shell** | Python 3.9+, Git, `claude`, and optionally `agy` | Runs natively; **WSL2 is not needed on macOS or Linux**, and wrappers live in `.agents/scripts/` |
| **Claude Code + Antigravity CLI (`agy`)** | `claude` and `agy` on `PATH` | Claude Code executes while `agy_verify` provides cross-vendor blind review (or the reverse) |
| **Single-account Antigravity + Claude Code** | One Antigravity account + one Claude subscription | Plan in Antigravity, execute in Claude Code, and fall back to `agy_execute` only when Claude is limited |
| **Pure standalone CLI** | Any POSIX shell + `claude` (optional `agy`) | No Desktop App and no MCP client: `./.agents/scripts/claude-exec.sh --handoff ...`, `agy-exec.sh --verify ...` |
| **Pluggable adapters (roadmap)** | Codex CLI / Gemini CLI / Aider / OpenCode | Consume zero-LLM `claude_handoff` packets natively; contributions welcome |

In short: **two Antigravity accounts are optional, and WSL2 is only relevant on Windows.** Pick the row that matches the tools you already pay for.

## Why `CLAUDE_STRICT_MCP_CONFIG=1` Matters

When `CLAUDE_STRICT_MCP_CONFIG` is truthy (the default, `1`), `claude_runner.py` passes `--strict-mcp-config` to every nested `claude` invocation. That makes nested sessions ignore user/project MCP configuration instead of loading it.

This is essential here: a `claude_execute` or `claude_verify` run launches a child `claude` process. Without strict mode, that child could load a global `ai-teams` registration — the same server that launched it — and recursively spawn more copies of `mcp_server.py`. Keep the variable at `1` in every client config (Antigravity sets it in `mcp_config.json`); set it to `0` only if you deliberately want nested Claude sessions to inherit your MCP servers.

## Related Documentation

- [mcp-tools.md](mcp-tools.md) — all 11 tool schemas, defaults, environment overrides, standalone CLI, and the Antigravity checklist.
- [architecture.md](architecture.md) — concurrency, blind-review isolation, and state handling.
- [../README.md](../README.md) — landing page and Quick Start.

---

[Home](../README.md) · [简体中文](universal-mcp_zh.md) · [MCP Tools & CLI](mcp-tools.md) · [中文 MCP Tools](mcp-tools_zh.md) · [Architecture](architecture.md) · [中文架构](architecture_zh.md)
