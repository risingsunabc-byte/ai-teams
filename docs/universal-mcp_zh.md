# Universal MCP：在任意 MCP 客户端中使用 ai-teams

[首页](../README_zh.md) · [English](universal-mcp.md) · [MCP 工具与 CLI](mcp-tools_zh.md) · [English MCP Tools](mcp-tools.md) · [架构与内部机制](architecture_zh.md) · [English Architecture](architecture.md)

`.agents/plugins/claude-executor/mcp_server.py` 是一个**标准的逐行 JSON-RPC 2.0 MCP stdio 服务器**，完全基于 Python 3 标准库实现（`0` 个 `pip` / `npm` 依赖，使用 `python3 -B` 启动，绝不产生 `__pycache__`）。只要客户端能够拉起子进程并通过 stdin/stdout 收发 JSON-RPC，就能驱动它——**macOS、Linux、WSL2 与 Windows 全部适用**，并不局限于 Antigravity 桌面端。

日志全部写入 stderr，stdout 的每一行都是完整的 JSON-RPC 消息，因此通用客户端无需任何适配层即可直接对接。

## 一个服务器，11 个工具

同一个进程会向所有客户端暴露完整工具集：

- **执行：** `claude_execute`、`claude_execute_start`、`claude_execute_status`、`claude_execute_cancel`
- **盲审：** `claude_verify`（Opus 二检）与 `agy_verify`（跨厂商主一检）
- **兜底：** `agy_execute`（账号 B 增量续接）
- **规划：** `agy_plan`（账号 B 规划分担）
- **连续性：** `claude_handoff`（零 LLM 交接包 + L1/L2/L3 检索）
- **预检：** `claude_healthcheck`、`agy_healthcheck`

## 关键区别：`${PLUGIN_ROOT}` 与绝对路径

Antigravity 的 `.agents/plugins/claude-executor/mcp_config.json` 通过 `${PLUGIN_ROOT}` 指向服务器：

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

Antigravity 会根据插件目录自动展开 `${PLUGIN_ROOT}`。**通用 MCP 客户端并不认识这个变量。** 对 Claude Code、Cursor、Windsurf 以及通用客户端而言，请把 `command` / `args` 直接指向磁盘上 `mcp_server.py` 的绝对路径。如果你直接使用本仓库的克隆而非已部署的目标项目，请把前缀替换为克隆路径，例如 `/abs/path/to/ai-teams/.agents/plugins/claude-executor/mcp_server.py`。

## Claude Code CLI

在终端注册一次即可：

```bash
# 项目级注册（默认是 local 作用域；加 --scope project 会写入 .mcp.json）
claude mcp add ai-teams -- python3 -B /abs/path/to/your-project/.agents/plugins/claude-executor/mcp_server.py

# 通过 -e 追加环境变量覆写（可重复），必须放在 `--` 分隔符之前
claude mcp add ai-teams \
  -e AGY_VERIFY_MODEL=gemini-4-carbon-high \
  -e CLAUDE_MODEL=sonnet \
  -- python3 -B /abs/path/to/your-project/.agents/plugins/claude-executor/mcp_server.py

claude mcp list
```

若 `ai-teams` 已注册，先执行 `claude mcp remove ai-teams`，再重新添加。

也可以使用项目级 `.mcp.json`（可提交进目标项目，也可仅本地保留）：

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

**Claude Code 用户为什么需要它：** 在 Claude Code 会话里即可直接调用 `agy_verify`（由 Gemini 做跨厂商盲审）、`agy_execute`（Claude 限流时无缝兜底）、`agy_plan`（规划分担）、`claude_handoff`（交给其他代理的可移植交接包）以及零消耗的 `*_healthcheck` 预检。注意 `claude_execute*` 与 `claude_verify` 会再拉起一个**嵌套**的 `claude` CLI；如果你已经在 Claude Code 内，跨厂商工作优先使用 `agy_*` 工具，而把 `claude_execute*` 留给自己的封装脚本调用。

## Cursor

在项目内创建 `.cursor/mcp.json`（或放在 `~/.cursor/mcp.json` 对所有项目生效）：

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

- **macOS / Linux / WSL2：** 使用 `"command": "python3"`，与上面一致。
- **Windows：** 使用 `"command": "python"`，路径写成正斜杠形式，例如 `C:/path/to/your-project/.agents/plugins/claude-executor/mcp_server.py`。

在 Cursor 的 MCP 面板重新加载，确认 11 个工具均已出现。

## Windsurf 与通用 MCP 客户端

Windsurf 读取 `~/.codeium/windsurf/mcp_config.json`；其他大多数客户端也接受同样标准的 `mcpServers` 映射（有的文件名为 `mcp.json`，有的在设置界面中配置）：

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

任何支持 stdio MCP 服务器、能够传入 `command`、`args` 与 `env` 的客户端都可以原样使用。若二进制不在客户端的 `PATH` 中，可通过 `CLAUDE_BIN` / `AGY_BIN` 指定。

## Antigravity IDE

在 Antigravity 中无需上述任何片段：它会通过 `${PLUGIN_ROOT}` 直接加载内置插件。一条命令完成接入、默认配置与启动验证清单请参阅 [mcp-tools_zh.md](mcp-tools_zh.md)（English：[mcp-tools.md](mcp-tools.md)）。

## 推荐的低门槛组合

**双 Antigravity 账号 + WSL2** 只是参考拓扑，并非硬性要求。以下组合所需组件更少：

| 组合 | 实际需要 | 为什么更省事 |
| :--- | :--- | :--- |
| **macOS / Linux / WSL2 原生 Shell** | Python 3.9+、Git、`claude`，可选 `agy` | 原生运行；**macOS 与 Linux 完全不需要 WSL2**，封装脚本都在 `.agents/scripts/` |
| **Claude Code + Antigravity CLI（`agy`）** | `claude` 与 `agy` 均在 `PATH` | Claude Code 负责执行，`agy_verify` 负责跨厂商盲审（也可反过来） |
| **单账号 Antigravity + Claude Code** | 一个 Antigravity 账号 + 一个 Claude 订阅 | 在 Antigravity 规划、在 Claude Code 执行，仅在 Claude 限流时用 `agy_execute` 兜底 |
| **纯终端 CLI** | 任意 POSIX Shell + `claude`（可选 `agy`） | 无需桌面端也无需任何 MCP 客户端：`./.agents/scripts/claude-exec.sh --handoff ...`、`agy-exec.sh --verify ...` |
| **可插拔适配器（规划中）** | Codex CLI / Gemini CLI / Aider / OpenCode | 原生消费零 LLM 的 `claude_handoff` 交接包；欢迎贡献 |

一句话：**两个 Antigravity 账号是可选的，WSL2 只在 Windows 上有意义。** 选择与你现有工具/订阅匹配的那一行即可。

## 为什么 `CLAUDE_STRICT_MCP_CONFIG=1` 很重要

当 `CLAUDE_STRICT_MCP_CONFIG` 为真（默认值为 `1`）时，`claude_runner.py` 会给每一次嵌套 `claude` 调用加上 `--strict-mcp-config`，使子会话忽略用户/项目级 MCP 配置。

这一点至关重要：`claude_execute` 或 `claude_verify` 会拉起子 `claude` 进程。若没有严格模式，该子进程可能加载全局注册的 `ai-teams`——也就是拉起它的同一个服务器——从而递归地产生更多 `mcp_server.py` 副本。请在每个客户端配置中保持该变量为 `1`（Antigravity 已在 `mcp_config.json` 中设置）；只有当你确实希望嵌套 Claude 会话继承你的 MCP 服务器时，才设为 `0`。

## 相关文档

- [mcp-tools_zh.md](mcp-tools_zh.md) —— 11 个工具的完整 Schema、默认值、环境变量覆写、独立 CLI 与 Antigravity 验证清单。
- [architecture_zh.md](architecture_zh.md) —— 并发控制、盲审隔离与状态机制。
- [../README_zh.md](../README_zh.md) —— 中文首页与快速上手。

---

[首页](../README_zh.md) · [English](universal-mcp.md) · [MCP 工具与 CLI](mcp-tools_zh.md) · [English MCP Tools](mcp-tools.md) · [架构与内部机制](architecture_zh.md) · [English Architecture](architecture.md)
