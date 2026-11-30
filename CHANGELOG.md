# Changelog

[English README](README.md) · [简体中文 README](README_zh.md) · [Architecture](docs/architecture.md) · [MCP Tools](docs/mcp-tools.md)

All notable changes to `ai-teams` are documented here. The format is inspired by [Keep a Changelog](https://keepachangelog.com/), and versions follow [Semantic Versioning](https://semver.org/). Newest first.

## [Unreleased] — Planned Roadmap (v2.7+)

### Planned

- Windows PowerShell parity wrapper (`.agents/scripts/agy-exec.ps1`) if expanding beyond WSL:Ubuntu workflows.
- Pluggable external CLI adapter (e.g., Codex CLI) consuming `claude_handoff` packets natively and per-session token/cost summaries across `claude` and `agy` in `workspace-brief.md`.

## [v2.6.1] — Current

### Changed

- Retired all 4 `.agents/agents/*.md` custom agents to avoid the `4x` custom-agent quota multiplier on `agy >= 1.5.17` (`antigravity-cli#1890`), replacing them with progressive `.agents/skills/fallback-execute/SKILL.md` and `.agents/skills/fallback-verify/SKILL.md` paired with `1x` built-in `self`/`research` subagents. The multiplier is Google's intentional billing policy (maintainer confirmed in #1890) and this project merely stays on the `1x` default/built-in agents; its scope follows Google's official statement (a user reported no `4x` on an Enterprise Plus project). Existing projects upgrading MUST re-run `init-ai-team.sh` / `init-ai-team.ps1` with `--force` / `-Force` to refresh `GEMINI.md` and remove legacy `.agents/agents/*.md`, otherwise the old rules and agents keep triggering `4x`.
- `init-ai-team.sh` / `init-ai-team.ps1` now auto-clean all 6 legacy/retired `.agents/agents/*.md` files (and an emptied `.agents/agents/` dir) on `--force` / `-Force`, and print a `[WARN]` about the `4x` quota risk when legacy custom agents remain on non-force runs; that warning also notes that an existing `GEMINI.md` or `.agents/skills/` may be stale until refreshed with `--force` / `-Force`.
- GEMINI.md and both fallback skills now also forbid `define_subagent` custom subagent types (their billing as custom agents is undocumented by Google) and restrict subagents to the built-in `self` / `research` / `image-generator` types.
- Added regression tests asserting `agy` CLI args never contain `--agent*` and that `GEMINI.md` bans `define_subagent`, locking in the `1x` quota guard.
- Bumped the plugin manifest, MCP `SERVER_INFO`, Docker image label, generated installers, docs, and badges to `v2.6.1`.

## [v2.6.0]

### Changed

- Retired all 4 `.agents/agents/*.md` custom agents to eliminate the `4x` custom-agent quota multiplier on `agy >= 1.5.17` (`antigravity-cli#1890`), replacing them with progressive `.agents/skills/fallback-execute/SKILL.md` and `.agents/skills/fallback-verify/SKILL.md` paired with `1x` built-in `self`/`research` subagents.
- `init-ai-team.sh` / `init-ai-team.ps1` now auto-clean all 6 legacy/retired `.agents/agents/*.md` files (and an emptied `.agents/agents/` dir) on `--force` / `-Force`, and print a `[WARN]` about the `4x` quota risk when legacy custom agents remain on non-force runs.
- Bumped the plugin manifest, MCP `SERVER_INFO`, Docker image label, generated installers, docs, and badges to `v2.6.0`.

## [v2.5.2]

### Fixed

- Headless `agy_verify`/`agy_plan` read-only Bash auto-denial by passing `--dangerously-skip-permissions` alongside `--mode plan [--sandbox]` when `allow_bash=true` (guarded by host snapshots and surfacing `stderr` on empty outputs).

### Changed

- Raised default turn budgets (`CLAUDE_MAX_TURNS=40`, `CLAUDE_VERIFY_MAX_TURNS=25`), prioritized `error_subtype` messages ahead of noisy `stderr`, and cached `session_id` on `error_max_turns` for `session_mode="resume"`.
- Upgraded `opus-verifier` to `model: flash` with strict anti-fabrication/job-polling guardrails, added `-B` to `mcp_config.json`, and enforced valid-path `plan_file` checks in `claude-executor.md`.

## [v2.5.1]

### Added

- Project-level **Claude CLI `--effort` parameterization** defaulting to `"high"` for both `CLAUDE_EFFORT` (`claude_execute*`) and `CLAUDE_VERIFY_EFFORT` (`claude_verify`), exposed `effort` / `--effort` / `-Effort` overrides across MCP schemas, `claude_runner.py`, and `.agents/scripts/claude-exec.ps1` (preserving unset `""` semantics to inherit `~/.claude/settings.json`), while keeping `AGY_EFFORT=""`.

## [v2.5.0]

### Added

- Added the **11th MCP tool `agy_execute`** (`gemini-4-hydrogen-xhigh`) and `state.json["last_error"]` / `Interrupted Run Recovery` for seamless incremental recovery when Claude hits limits.

### Changed

- Relocated wrapper scripts to `.agents/scripts/`, added auto `git init` (`--no-git-init`) + idempotent `.gitignore` block (hiding `.agents/` and `GEMINI.md`) + `--force` cleanup in initializers, and retired `neon-planner.md` (4 agents).

## [v2.4.1]

### Changed

- Re-routed the default workflow: Desktop App Neon native planning, `agy_verify` (`gemini-4-carbon-high`, `AGY_EFFORT=""`) primary cross-vendor verify, parallel `claude_verify` (`opus`) on major/high-risk changes.

## [v2.4.0]

### Added

- WSL:Ubuntu dual-account relay with `agy_runner.py` (`agy_healthcheck`, `agy_plan` clarify-resume + host `.agents/plans/` save, parallel `agy_verify`), RWLock concurrency, `open_issues_by_source` double-blind isolation, UTF-8 runtime state preservation, `healthcheck` `stdin=DEVNULL` hardening, and strict empty-string MCP validation.

## [v2.3.0]

### Added

- Carbon migration, workspace-keyed hot sessions, non-invasive Git tree checkpoints, external drift delta, L1/L2/L3 progressive state, `claude_handoff`, turn-scoped `diff_scope`, and CLI `--rollback`.

## [v2.2]

### Added

- Local `.agents/state/` continuity cache and independent **Opus 5.5** (`claude_verify`) blind verification.

## [v2.1]

### Added

- Pure-ASCII English kit with user-language reply rule and one-click initializers.

## [v2.0]

### Added

- Host-side MCP stdio server, per-workspace mutex, async jobs, and full process-group tree cancellation.

---

[English README](README.md) · [简体中文 README](README_zh.md) · [Contributing](CONTRIBUTING.md) · [License](LICENSE)
