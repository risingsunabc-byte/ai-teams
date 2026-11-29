# Contributing to ai-teams

[简体中文 README](README_zh.md) · [Architecture](docs/architecture.md) · [MCP Tools](docs/mcp-tools.md) · [Changelog](CHANGELOG.md)

> 中文提示：欢迎参与贡献！请先阅读 [README_zh.md](README_zh.md) 了解项目全貌；本指南中的验证命令与设计约束对所有贡献者一致适用。

Thanks for helping build `ai-teams` — a zero-dependency MCP server and rule kit that relays planning, execution, blind review, and quota failover between Google Antigravity and Anthropic Claude Code.

## Repository Layout

```text
.
├── .agents/
│   ├── plugins/claude-executor/     # Python MCP engine (stdlib only)
│   │   ├── mcp_server.py            # 11 MCP tools, worker threads, RWLock
│   │   ├── claude_runner.py         # Claude execute/verify, state, git checkpoints
│   │   ├── agy_runner.py            # agy verify/execute/plan, host-side plan saving
│   │   ├── mcp_config.json          # stdio entrypoint, model/env defaults
│   │   └── plugin.json              # Antigravity plugin manifest
│   ├── agents/                      # 4 custom agent prompts (executors + verifiers)
│   ├── scripts/                     # Deployed CLI wrappers (never repo-root scripts/)
│   └── state/                       # Runtime-only, gitignored continuity cache
├── GEMINI.md                        # Dual-account routing rules & guardrails
├── scripts/
│   ├── build_installers.py          # Regenerates both installers from .agents/ + GEMINI.md
│   ├── init-ai-team.sh              # macOS/Linux/WSL2 deployer (generated; do not edit)
│   └── init-ai-team.ps1             # Windows PowerShell deployer (generated; do not edit)
├── tests/                           # Offline unittest suite (mock claude/agy binaries)
├── docs/                            # architecture*.md, mcp-tools*.md, universal-mcp*.md
├── .github/                         # Cross-platform CI, issue forms, PR template
├── README.md / README_zh.md         # Landing pages (EN / 简体中文)
├── CHANGELOG.md
└── CONTRIBUTING.md
```

## Important Maintainer Note: Installer Sync

`scripts/init-ai-team.sh` and `scripts/init-ai-team.ps1` are **generated artifacts**, not hand-edited sources. `scripts/build_installers.py` embeds every managed file under `.agents/` plus `GEMINI.md` into both installers, and CI fails if the committed installers do not match the sources byte-for-byte.

After changing anything under `.agents/` or `GEMINI.md`, run from the repository root:

```bash
# Regenerate both installers in place
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build_installers.py

# Verify byte-exact parity (the same check CI runs)
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build_installers.py --check

# If local IDE toggles left unrelated .agents/agents/*.md files dirty, compare against the committed tree
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build_installers.py --check --git-ref HEAD
```

## Core Design Principles

1. **Zero external Python dependencies.** `claude_runner.py`, `agy_runner.py`, and `mcp_server.py` must run on the Python 3 standard library (Python 3.9+). No `pip install`, no `npm`, no vendored wheels.
2. **Pure ASCII English at rest, multilingual at runtime.** Rules, prompts, Python modules, and shell/PowerShell wrappers are written in pure ASCII English to minimize prompt tokens and avoid locale/encoding hazards. Runtime `.agents/state/` files must preserve UTF-8 multilingual summaries, and every prompt must enforce the user-language reply rule (machine tags stay English; explanations match the user's language).
3. **Non-invasive Git handling.** Checkpoints use throwaway `GIT_INDEX_FILE` temp indexes. Never mutate `.git/index`, never create hidden commits or branches, always respect `.gitignore`.
4. **Strict read-only verification guards.** `claude_verify`, `agy_plan`, and `agy_verify` snapshot the workspace before/after each run and fail closed with `read_only_violation`; clean workspaces must never gain `.agents/state/` or `__pycache__`.

## Local Verification Before Opening a PR

Run these from the repository root and include the results in your PR description:

```bash
# 1. Python syntax (stdlib only, in-memory compile() so zero __pycache__ is written)
PYTHONDONTWRITEBYTECODE=1 python3 -B -c "import pathlib, sys; [compile(pathlib.Path(p).read_bytes(), p, 'exec') for p in sys.argv[1:]]" .agents/plugins/claude-executor/*.py scripts/build_installers.py tests/*.py

# 2. Installer drift check (byte-exact generated templates)
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build_installers.py --check
# Use --git-ref HEAD when local IDE toggles left .agents/agents/*.md dirty:
# PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build_installers.py --check --git-ref HEAD

# 3. Offline test suite (mock claude/agy binaries, no network)
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p "test_*.py" -v

# 4. Shell syntax for every POSIX wrapper and installer
bash -n scripts/init-ai-team.sh .agents/scripts/claude-exec.sh .agents/scripts/agy-exec.sh

# 5. Standalone zero-cost preflight from the repository root (or replace '.' with a scratch project path)
PYTHONDONTWRITEBYTECODE=1 ./.agents/scripts/claude-exec.sh --healthcheck --workspace .
PYTHONDONTWRITEBYTECODE=1 ./.agents/scripts/agy-exec.sh --healthcheck --workspace .
```

If you touch Markdown, also verify that every relative link and `#anchor` resolves (GitHub slug rules: lowercase, punctuation stripped, spaces to hyphens, CJK characters retained).

## High-Impact Areas Seeking Contributors

- **Pluggable external CLI adapters (top priority)** — Codex CLI, Gemini CLI, Aider, or OpenCode runners that consume `claude_handoff` packets natively. If you already use those tools or subscriptions, we especially want to hear from you.
- **Windows `agy-exec.ps1` parity** — Account B verify/execute/plan support beyond the POSIX wrappers.
- **Token/cost summaries** — per-session `claude` + `agy` usage rendered into `workspace-brief.md`.
- **Pure CLI / single-account examples** — help users run without the Antigravity Desktop App; see [docs/universal-mcp.md](docs/universal-mcp.md) for the combinations that already work.

The automated installer builder (`scripts/build_installers.py`) and the offline mock-CLI CI suite are already in place — extend the existing `tests/test_*.py` files rather than duplicating them.

Open an issue at [github.com/risingsunabc-byte/ai-teams/issues](https://github.com/risingsunabc-byte/ai-teams/issues) before starting anything large, so we can agree on the interface first.

## License

By contributing, you agree that your contributions are licensed under the **Apache License 2.0** — see [LICENSE](LICENSE).
