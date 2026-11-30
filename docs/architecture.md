# Architecture & Internal Design

[Home](../README.md) · [简体中文](architecture_zh.md) · [MCP Tools & CLI](mcp-tools.md) · [中文 MCP Tools](mcp-tools_zh.md) · [Universal MCP](universal-mcp.md) · [中文 Universal MCP](universal-mcp_zh.md)

This document is the deep technical reference behind the [English landing page](../README.md): runtime concurrency, the six core mechanisms, planning workflows, hybrid Antigravity `/swarm` / `/teamwork` playbooks, multilingual behavior, repository layout, and safety guardrails.

## System Architecture

```mermaid
flowchart LR
    U["Operator (macOS / Linux / WSL2)"] --> A["Desktop App Account A (Neon Planner & Coordinator)"]
    A -->|Native Plan Save| P[".agents/plans/*.md"]
    A --> M["MCP Server (mcp_server.py, 11 Tools)"]
    M -->|Worker Threads + RWLock| CR["Claude Runner (claude_runner.py)"]
    M -->|Worker Threads + RWLock| AR["Agy Runner (agy_runner.py)"]
    CR -->|Exclusive Write Lock| SC["Claude CLI (claude_execute, Warm --resume)"]
    AR -->|Exclusive Write Lock, Tier-2 Fallback| AE["agy CLI Account B (agy_execute: hydrogen-xhigh)"]
    AR -->|Shared Read Lock| AV["agy CLI Account B (agy_verify Primary: carbon-high)"]
    CR -->|Shared Read Lock| OC["Claude CLI (claude_verify Secondary: opus)"]
    AR -.->|Shared Read Lock, On-Demand| AP["agy CLI Account B (agy_plan Offload)"]
    AR -.->|STATUS READY Confined Write| P
    A -.->|UI / Dual-CLI Outage| CV["Built-in self/research + Skills (Desktop Tier-3 / UI 1x)"]
    CR <-->|Temp GIT_INDEX_FILE Trees| G["Workspace & Git Trees (No .git/index Mutated)"]
    CR <-->|L1/L2/L3 + last_error + session-index| L[".agents/state/ (Gitignored)"]
    AR <-->|agy:workspace + planner:workspace + verify| L
```

### Runtime Concurrency & Process Isolation

- **Host-side MCP stdio (zero sandbox friction):** Antigravity (or any MCP client) spawns `mcp_server.py` directly on the host machine — macOS, Linux, or WSL2 — outside the terminal sandbox, so both local `~/.claude` and `~/.gemini/antigravity-cli` work natively without interactive prompts. The same server is portable to Claude Code, Cursor, and other stdio clients; see [universal-mcp.md](universal-mcp.md).
- **Per-workspace RWLock (`JobManager`):** Write operations (`claude_execute`, `claude_execute_start`, `agy_execute`, CLI `--rollback`) acquire an exclusive write lock; read-only operations (`claude_verify`, `agy_plan`, `agy_verify`) acquire shared read locks — letting **`agy_verify` and `claude_verify` run concurrently** in double-blind mode while blocking any concurrent write (`status: "BUSY"`, `active_job_id`).
- **Unified async polling & cancellation:** When deep scans, fallback runs, or large audits need > `165s`, `claude_execute_start` as well as `agy_plan`, `agy_execute`, and `agy_verify` with `async_mode: true` return `STARTED` + `job_id` and share `claude_execute_status` / `claude_execute_cancel` (OS process-group `SIGTERM -> SIGKILL` across the full child tree).
- **Empty-string input validation:** Explicit `""` passed to `mode` or `diff_scope` returns a validation error (`isError: true`) instead of silently falling back to defaults.

## Core Principles & Internal Mechanisms

### 1. Dual-Account & Multi-Engine Quota Economics

- **Account A (Desktop App):** Handles native codebase planning, fluent human-in-the-loop alignment, MCP orchestration, double-blind deduplication, and browser UI verification.
- **Account B (`agy` CLI):** Absorbs **routine primary cross-vendor blind auditing** via `agy_verify` (default `AGY_VERIFY_MODEL="gemini-4-carbon-high"`), **Tier-2 fallback execution** via `agy_execute` (default `AGY_EXECUTE_MODEL="gemini-4-hydrogen-xhigh"`, omitting `--mode` and keeping `AGY_EFFORT=""` because `agy 1.5.18` model slugs already encode reasoning tiers such as `-high`/`-xhigh`), plus **optional on-demand `agy_plan`** offloading for huge repo scans.
- **Local `claude` CLI:** Primary unattended code executor (`sonnet`) and parallel secondary double-blind auditor (`opus`) on major/milestone/high-risk changes (as well as primary audit fallback if `agy` is down).
- **Strictly `1x` quota (no custom-agent tax):** `ai-teams` runs entirely on the `1x` Default/Built-in Agents -- `GEMINI.md` rules, progressive `.agents/skills/*`, and `agy -p` without `--agent` -- plus built-in `self`/`research` subagents for isolated Account A context, sidestepping the `4x` custom-agent quota multiplier in `agy >= 1.5.17` (`antigravity-cli#1890`). That multiplier is Google's intentional billing policy (maintainer confirmed in #1890); `ai-teams` merely stays on the `1x` default/built-in agents, and the multiplier's scope follows Google's official statement (a user reported no `4x` on an Enterprise Plus project).

### 2. Optional `agy_plan` Offload: Clarify-Resume Loop & Safe Host Persistence

When offloading a large repository scan or conserving Account A quota via optional `agy_plan`, headless CLI agents cannot pop up interactive dialogs mid-turn, so `agy_plan` enforces a strict structured contract:

1. **Verified `agy 1.5.18` CLI invocation:** Passes `--mode plan --output-format json --print-timeout <N>s --sandbox -p=<prompt>` (with optional `--model`, `--effort`, `--resume`). Notice `--disable-slash-commands` is intentionally **omitted** because in `agy 1.5.18` disabling slash commands disables `--mode plan`; instead, every prompt starts with a Markdown `## ...` header so it never starts with `/`. Prompt size is automatically capped under `96,000` UTF-8 bytes so Linux/WSL2 `ARG_MAX` limits are never tripped.
2. **Warm planner session (`planner:workspace`) & external drift:** Subsequent requests reuse `conversation_id` under `session_key="planner:workspace"` and inject `External Workspace Changes Since Your Last Turn` whenever files changed externally between planning turns.
3. **Structured status protocol (line 1, fail-closed):**
   - `STATUS: NEED_CLARIFICATION` (at most 3 targeted questions) -> Account A relays questions to the operator -> operator replies -> Account A resumes via `agy_plan(session_mode="resume", ...)` until ready.
   - `STATUS: READY` -> ready plan (2-5 line delta for small updates, or step-by-step plan for larger features).
   - `STATUS: BLOCKED` -> missing specs, files, or access checklist.
4. **Strict read-only + host-managed `save_plan_file`:** During `agy` execution, `_snapshot_workspace()` guards the entire repository (`read_only_violation: true` fails immediately). Only when `STATUS: READY` completes cleanly with zero mutations does **host Python** atomically write optional `save_plan_file`, and `_validate_save_plan_file()` guarantees paths stay strictly inside `.agents/plans/` (rejecting `..`, outside files, or symlink escapes).

### 3. Hot-Session Continuity, External Drift & Interrupted-Run Recovery (`claude_execute*` -> `agy_execute`)

- **Workspace-keyed hot sessions (`"workspace"` / `"agy:workspace"`):** Sequential small updates and new `plan_file` inputs stay on one warm Claude `--resume` session (`"workspace"`, `rotated_plan_changed` is removed), while Account B `agy_execute` keeps its own isolated warm bucket (`"agy:workspace"`). Rotation happens only on TTL (`3600s`), `30` cumulative turns, `session_mode: "fresh"`, or a custom `session_key`, with `fallback_fresh` auto-recovery if an upstream session expires.
- **Non-invasive Git tree checkpoints (`pre_run_tree` / `post_run_tree`):** Captured via throwaway `GIT_INDEX_FILE` temp indexes excluding `.agents/state/` and respecting `.gitignore` — zero changes to `.git/index`, zero hidden commits/branches.
- **Incremental continuation after Claude failure:** If `claude_execute*` hits a rate limit, quota exhaustion, or mid-run error (`ERROR`) on a workspace with state or partial disk edits (`run_changed_files`), the host records `state.json["last_error"]` without clobbering the previous successful `checkpoint`, and renders `## Interrupted Run Recovery` in `workspace-brief.md` + `claude_handoff(mode="continue")`. **`agy_execute`** (`gemini-4-hydrogen-xhigh`) resumes **incrementally** from the files already on disk, clears `last_error` on `DONE`, and archives `runs/exec-agy-*.md`; once Claude recovers, Claude's next `--resume` automatically receives `agy_execute`'s changes via `External Workspace Changes Since Your Last Turn`.

### 4. L1 / L2 / L3 Progressive Local State & Zero-LLM Portable Handoff (`claude_handoff`)

| Tier | File(s) | Retention / Byte Budget | Contents & Purpose |
| :--- | :--- | :--- | :--- |
| **L1** | `state.json` + `workspace-brief.md` | Brief strictly `<= 2048` bytes (UTF-8) | Checkpoint (`goal`, `status`, `plan_file`, `session_key`, `pre_run_tree`, `post_run_tree`, `verdicts`), `last_error` recovery info (if interrupted), active artifact & symbol map (Python/JS/TS/Go/Rust, deleted files auto-pruned), and source-isolated `open_issues_by_source` + merged `open_issues` |
| **L2** | `plan-history.md` | Rolling cap of `10` entries | Compact 4-line ledger entries with `Details:` L3 pointers. Cold/rotated runs inject **L1 + latest 2 L2 entries** (`<= 3072` bytes) |
| **L3** | `runs/<run_id>.md` | Rolling cap of `20` files | Full execution (`exec-*.md` / `exec-agy-*.md`) and verification (`verify-*.md` / `verify-agy-*.md`) logs — **0 prompt tokens** unless read or matched by `claude_handoff` |
| **Index** | `session-index.json` | Keyed by `session_key` | Separate buckets for `"workspace"` (Claude), `"agy:workspace"` (`agy_execute`), and `"planner:workspace"` (`agy_plan`) |

Zero-LLM MCP tool **`claude_handoff`** (strictly read-only; never creates `.agents/state/`) renders budgeted UTF-8 packets (`512..12288` bytes, default `3072`) for `mode: "continue" | "fix_review" | "new_plan"` (including `## Interrupted Run Recovery` when `last_error` is active) plus case-insensitive `search_query` across L1/L2/L3.

### 5. Tiered Cross-Vendor Blind Verification & Source-Isolated State (`agy_verify` + `claude_verify`)

- **Tiered trigger policy:**
  - *Trivial edits* (typos, comments, formatting): skip formal verifier; run quick syntax/build check.
  - *Normal / incremental updates:* **`agy_verify`** (`AGY_VERIFY_MODEL="gemini-4-carbon-high"`, `AGY_EFFORT=""`) with default **`diff_scope: "last_run"`** (diffs current temp-index tree against `pre_run_tree`, including new untracked files and excluding older pre-existing dirty files; falls back to `"workspace"` if non-git/no checkpoint and returns `resolved_diff_scope`; pass `async_mode=true` for large diffs that could exceed `150s`). This gives automatic cross-vendor auditing without spending Account A quota.
  - *Major changes / milestones / pre-commit / pre-PR / high-risk / user-requested double checks:* Launch **`agy_verify` + `claude_verify` (`opus`) in parallel** under RWLock shared read locks (optionally override `agy_verify(model="gemini-4-neon-xhigh")` when deepest Gemini reasoning is desired), mutually blind (neither sees executor self-reports or the other verifier's report), and deduplicate findings in the main session (Account A). After an interrupted fallback recovery handoff across executors (`claude_execute` -> `agy_execute`), pass `diff_scope="workspace"` so both partial and resumed edits are audited together.
  - *Outages & browser UI:* If `agy` is unavailable/rate-limited, fall back to **`claude_verify`** (`opus`); for interactive browser UI checks or dual-CLI outages, spawn an isolated Account A built-in subagent (`invoke_subagent(TypeName="self", Model="pro")` for browser UI/sandbox checks or `TypeName="research", Model="pro"` for static read-only audits) following `.agents/skills/fallback-verify/SKILL.md`.
- **Source-isolated `open_issues_by_source`:** Both `agy_verify` (`source="agy"`) and `claude_verify` (`source="claude"`) **never create `.agents/state/`** on a clean workspace. Only when `.agents/state/` already exists and `read_only_violation` is `False` does host Python update `open_issues_by_source[source]`, rebuild deduplicated `open_issues` (`[agy]` / `[claude]` prefixed whenever both sources have active issues), set `checkpoint.status="done"` only when no active issues remain, and archive `runs/verify-*.md`.

### 6. Safe CLI-Only Rollback (`--rollback` / `-Rollback`)

Rollback stays strictly **CLI-only** (never an MCP tool): requires Git repo root, acquires RWLock write lock, restores `M`/`D`/`T` files from `pre_run_tree` via a throwaway temp index and deletes run-added `A` files + emptied subdirs while preserving `.git/index`, `.agents/state/`, and gitignored files (e.g. `.env`), then invalidates matching sessions and sets checkpoint `rolled_back`.

## Planning Methodology & Workflows

### Task Sizing & Routing Matrix

| Task Class | Planner & Format | Executor & Session Policy | Verifier Policy |
| :--- | :--- | :--- | :--- |
| **Tiny 1-2 line wording fix** | Skip planner or minimal check | Direct main-session edit (or `claude_execute`) | Quick syntax/build check |
| **Small incremental update** | **Antigravity Neon** -> 2-5 line delta plan (no file needed) | **`claude_execute`** (`session_key="workspace"`, `session_mode="auto"`) | **`agy_verify`** (`gemini-4-carbon-high`, `diff_scope="last_run"`) |
| **Multi-step feature** | **Antigravity Neon** (`.agents/plans/<nn>-<topic>.md`) or optional `agy_plan` offload | **`claude_execute`** / `claude_execute_start` (`plan_file=...`) | **`agy_verify`** per step (`last_run`), parallel **`claude_verify`** (`opus`) at milestone (`workspace`) |
| **Ambiguous requirements** | **Antigravity Neon** asks <= 3 questions directly (or `agy_plan` `NEED_CLARIFICATION`) | Wait for user confirmation & approval | Tiered per risk |
| **Fix round after `FAIL`** | Reference active `open_issues_by_source` | **`claude_execute`** (or `agy_execute` if limited, `session_mode="resume"`, max 3 rounds) | Re-verify failing source(s) (`agy_verify` / `claude_verify`) |
| **Major / high-risk / pre-commit / PR** | **Antigravity Neon** (`STATUS: READY`) + security DoD | **`claude_execute`** | **Parallel double-blind:** `agy_verify` (`carbon-high` or `neon-xhigh`) + `claude_verify` (`opus`, `diff_scope="workspace"`) |
| **Claude quota limit / dual outage / UI** | Native Neon / `claude_handoff(mode="continue")` | **Tier-2:** **`agy_execute`** (`gemini-4-hydrogen-xhigh`); **Tier-3:** built-in `self` subagent + `.agents/skills/fallback-execute` | `diff_scope="workspace"` after cross-executor recovery; `claude_verify`; for outage/UI built-in `self`/`research` + `.agents/skills/fallback-verify` |

### Dual-Account Relay Sequence

```mermaid
sequenceDiagram
    actor User as Developer
    participant A as Account A Desktop App (Neon)
    participant MCP as MCP Server (RWLock)
    participant Claude as Claude CLI (Execute / Secondary Verify)
    participant Agy as Account B agy CLI (Execute / Verify / Opt Plan)

    User->>A: Request feature or update
    opt Optional huge-repo offload via agy_plan
        A->>MCP: agy_plan(workspace_dir, request) [Read Lock]
        MCP->>Agy: --mode plan --sandbox --output-format json -p=...
        Agy-->>A: Questions or STATUS: READY
    end
    A-->>User: Present plan (delta or .agents/plans/*.md) for approval
    User-->>A: Approve
    A->>MCP: claude_execute(plan, scope, verify_cmds) [Write Lock]
    MCP->>Claude: Warm --resume + external drift
    alt Claude succeeds
        Claude-->>MCP: STATUS: DONE + verification output
    else Claude hits quota limit / outage
        Claude-->>MCP: STATUS: ERROR (last_error + partial files saved)
        A->>MCP: claude_handoff(mode="continue") + agy_execute [Write Lock]
        MCP->>Agy: --dangerously-skip-permissions --sandbox -m gemini-4-hydrogen-xhigh
        Agy-->>MCP: STATUS: DONE (incremental recovery, last_error cleared)
    end
    alt Normal Incremental Update
        A->>MCP: agy_verify(plan, diff_scope="last_run") [Read Lock]
        MCP->>Agy: Read-only audit (gemini-4-carbon-high, no --resume)
        Agy-->>MCP: VERDICT: PASS or FAIL (source=agy)
    else Major / Milestone / Cross-Executor Recovery
        par Parallel Cross-Vendor Blind Audits
            A->>MCP: agy_verify(plan, diff_scope="workspace") [Read Lock]
            A->>MCP: claude_verify(plan, diff_scope="workspace") [Read Lock]
            MCP->>Agy: Read-only primary audit (carbon-high / optional neon-xhigh)
            MCP->>Claude: Read-only secondary audit (opus)
            Agy-->>MCP: VERDICT: PASS or FAIL (source=agy)
            Claude-->>MCP: VERDICT: PASS or FAIL (source=claude)
        end
    end
    A-->>User: Merged evidence, verdicts & final report
```

## Combining ai-teams with Antigravity Swarm and Teamwork

Antigravity's built-in `/swarm` and `/teamwork` are **single-account, in-platform** multi-agent orchestrators (excelling at high-concurrency module fan-out and multi-hour autonomous builds), whereas `ai-teams` is a **cross-vendor, multi-account relay** focused on quota efficiency, isolated cross-model blind review, and warm-session incremental iteration. They complement each other well when run in **sequential phases**.

### Quick Comparison: `ai-teams` vs. `/swarm` vs. `/teamwork`

| Dimension | `ai-teams` (This Project) | Antigravity `/swarm` | Antigravity `/teamwork` |
| :--- | :--- | :--- | :--- |
| **Core Role** | Cross-engine relay (`Plan -> Execute -> Blind Audit -> Fix`) | Parallel worker swarm splitting one task into independent pieces | Long-horizon autonomous project team (hours to days) |
| **Accounts & Quota** | **Multi-account / cross-vendor:** offloads coding to local Claude CLI and routine audits/failover to Account B `agy` | **Single account (`Quota Heavy`):** all workers and verifiers draw from the active Antigravity account | **Single account:** all milestone builders and critics draw from the active Antigravity account |
| **Collaboration Topology** | Single-writer RWLock + concurrent read-only auditors; state handed off via `.agents/state/` | Multi-writer parallel worktrees (`share` / `branch`) coordinated over a shared message board | Scope interview -> milestone breakdown -> autonomous builders + Critic / Challenger / Auditor |
| **Verification Style** | **Strict cross-vendor double-blind:** auditors never see executor self-reports or each other; host snapshots enforce `read_only_violation` | Collaborative verification on a public message board (verifiers see briefs and worker posts) | Built-in multi-role critique and acceptance auditing inside the Antigravity platform |
| **Best Fit** | Daily 80% iteration, strict cross-vendor blind review, quota conservation, external CLI failover | Fast parallel sprint across 3-8 non-overlapping modules when quota is plentiful | 0-to-1 greenfield builds or repo-wide migrations requiring long unattended runs |

### Three Practical Hybrid Playbooks

**Playbook 1: `/swarm` Parallel Sprint -> `ai-teams` Double-Blind Audit & Low-Cost Fix Loop (Most Common)**
*Best for:* Medium-to-large features that split cleanly into 3-6 independent modules (e.g., UI, API, tests, docs) where you want parallel speed plus strict cross-vendor sign-off without burning primary quota on follow-up bug fixes.

1. **Phase 1 (Parallel Build):** Open a dedicated `/swarm` conversation to implement independent modules concurrently and merge them back into the main workspace — **do not `git commit` yet**.
2. **Phase 2 (Cross-Vendor Double-Blind Sign-Off):** After `/swarm` finishes and merges, switch to a normal conversation (outside `/swarm`) and prompt:
   > "`/swarm` changes are merged into the workspace (uncommitted). Run `agy_verify` (use `async_mode=true` for large diffs) and `claude_verify` in parallel with `diff_scope="workspace"` to perform a cross-vendor double-blind audit focusing on cross-module contracts, edge cases, and regressions, then deduplicate and summarize both reports."
3. **Phase 3 (Low-Cost Fix Loop):** If either auditor reports `FAIL`, **do not re-open `/swarm`** — fix items sequentially via `claude_execute` (local Claude quota), re-verify with `agy_verify`, and then commit.

**Playbook 2: `agy_plan` Blueprint -> `/swarm` Parallel Build -> `ai-teams` Contract Audit**
*Best for:* Large, unfamiliar repositories where upfront exploration would consume heavy Account A quota or cause `/swarm` workers to collide on shared files.

1. **Phase 1 (Offloaded Blueprint):** In a normal conversation, let Account B map the repository read-only:
   > "Use `agy_plan` to scan the repo read-only, split the requirement into modules with non-overlapping file ownership and explicit interface contracts, and save the approved plan to `.agents/plans/01-feature.md`."
2. **Phase 2 (Contract-Driven `/swarm`):** Once you approve `.agents/plans/01-feature.md`, start a separate `/swarm` conversation:
   > "`/swarm` Implement `.agents/plans/01-feature.md` in parallel strictly following its module boundaries and interface contracts (one worker per module). Merge everything back into the workspace without committing."
3. **Phase 3 (Blueprint-Backed Double-Blind Audit):** Return to a normal conversation and pass both `plan_file=".agents/plans/01-feature.md"` and `diff_scope="workspace"` to `agy_verify` + `claude_verify` to verify completeness and contract fidelity.

**Playbook 3: `/teamwork` 0-to-1 Bootstrap -> `ai-teams` 1-to-N Daily Maintenance**
*Best for:* Greenfield projects or large migrations that need an autonomous initial scaffold followed by lightweight, quota-frugal daily iteration.

1. **Phase 1:** Run `/teamwork` through its scope interview to deliver and `git commit` the initial 0-to-1 architecture.
2. **Phase 2:** Handle all subsequent features and bug fixes in regular conversations using `ai-teams` (`Neon plan -> claude_execute warm session -> agy_verify`). Whenever you later drop back into `/swarm` for another batch refactor, `claude_execute`'s automatic `external_drift_injected` delta ensures the warm session picks up every external disk change cleanly.

### Four Rules to Avoid Pitfalls

1. **Keep `/swarm` and `ai-teams` in separate conversations:** `/swarm` coordinator instructions require delegating all technical work to swarm workers, which conflicts with `GEMINI.md`'s main-session `claude_execute` routing. Run `/swarm` in its own chat; switch to a regular chat for `ai-teams` audits and fixes.
2. **Never write concurrently across systems:** The MCP server's RWLock serializes `claude_execute` and `agy_execute` against each other, but cannot lock native `/swarm` or `/teamwork` workers. Always wait until native workers stop and merge before invoking `ai-teams`.
3. **Audit native edits with `diff_scope="workspace"` before committing:** The default `diff_scope="last_run"` diffs against the last `claude_execute` checkpoint, which does not cover edits made by `/swarm` or `/teamwork`. Keep merged changes uncommitted and pass `diff_scope="workspace"` (if already committed, pass the base range such as `git diff <base>..HEAD` via `extra_context` so read-only auditors can inspect it).
4. **Use `async_mode=true` on large merged diffs:** A `/swarm` merge touching dozens of files can exceed `agy_verify`'s `150s` sync window; pass `async_mode=true` and poll with `claude_execute_status`.

## Multilingual Team Support

All rules (`GEMINI.md`), workspace skills (`.agents/skills/*/SKILL.md`), Python modules, and shell/PowerShell wrappers are written in **pure ASCII English** to minimize prompt tokens and avoid locale/encoding hazards. Meanwhile, `GEMINI.md` and every agent prompt enforce a **user-language reply rule**: structured machine tags (`STATUS: READY|NEED_CLARIFICATION|DONE|BLOCKED`, `VERDICT: PASS|FAIL|BLOCKED`) stay in English while explanations match the teammate's language, and runtime `.agents/state/` files preserve UTF-8 multilingual summaries cleanly.

## Directory Structure

The **`ai-teams` repository** contains documentation frontage, cross-platform CI, an offline test suite, and installer tooling that never get copied into target projects:

```text
ai-teams/                                        # This repository (docs + tooling)
├── .gitattributes                               # Linguist: generated installers, .agents/ Python/CLI, docs
├── .github/
│   ├── ISSUE_TEMPLATE/
│   │   ├── config.yml                           # Issue chooser links (docs only)
│   │   ├── bug_report.yml                       # Bug report issue form
│   │   └── feature_request.yml                  # Feature request issue form
│   ├── workflows/
│   │   └── ci.yml                               # Cross-platform CI (ubuntu/macos/windows, Python 3.9/3.12)
│   └── PULL_REQUEST_TEMPLATE.md                 # PR checklist (deps, ASCII, installer sync)
├── GEMINI.md                                    # Dual-account 4-step rules, routing, continuity & guardrails
├── LICENSE                                      # Apache License 2.0
├── README.md                                    # English landing page
├── README_zh.md                                 # Simplified Chinese landing page
├── CHANGELOG.md                                 # Release history (Keep a Changelog style)
├── CONTRIBUTING.md                              # Contributor guide, verification & high-impact areas
├── docs/
│   ├── architecture.md                          # This document (English)
│   ├── architecture_zh.md                       # 架构与内部机制（中文）
│   ├── mcp-tools.md                             # Tools, CLI, init/upgrade, checklist (English)
│   ├── mcp-tools_zh.md                          # MCP 工具、CLI、初始化与验证清单（中文）
│   ├── universal-mcp.md                         # Any-client MCP setup: Claude Code, Cursor, Windsurf (English)
│   └── universal-mcp_zh.md                      # 任意 MCP 客户端接入指南（中文）
├── .agents/                                     # Deployed into target projects (managed)
│   ├── skills/
│   │   ├── fallback-execute/SKILL.md            # Tier-3 Account A built-in self executor runbook (1x)
│   │   └── fallback-verify/SKILL.md             # Read-only UI / dual-outage audit runbook (1x)
│   ├── plans/                                   # Optional saved plans (Desktop App or agy_plan save_plan_file)
│   ├── scripts/                                 # Deployed inside .agents/scripts/ to never collide with repo scripts/
│   │   ├── claude-exec.sh                       # macOS / Linux / WSL2 Claude execute/verify/handoff/rollback CLI
│   │   ├── claude-exec.ps1                      # Windows PowerShell Claude execute/verify/handoff/rollback CLI
│   │   └── agy-exec.sh                          # macOS / Linux / WSL2 standalone agy verify/execute/plan CLI wrapper
│   ├── state/                                   # Auto-created local continuity cache (gitignored via *)
│   │   ├── .gitignore                           # Ignores all runtime cache files (*)
│   │   ├── state.json                           # L1 checkpoint, last_error, artifacts, open_issues_by_source
│   │   ├── workspace-brief.md                   # L1 compact UTF-8 workspace brief (<= 2KB)
│   │   ├── plan-history.md                      # L2 rolling ledger (latest 10 compact entries)
│   │   ├── runs/                                # L3 full logs (exec-*.md, exec-agy-*.md, verify-*.md; cap 20)
│   │   └── session-index.json                   # Hot session index ('workspace', 'agy:workspace', 'planner:workspace')
│   └── plugins/
│       └── claude-executor/
│           ├── plugin.json                      # Antigravity plugin manifest (v2.6.0)
│           ├── mcp_config.json                  # MCP stdio entrypoint (AGY_VERIFY_MODEL + AGY_EXECUTE_MODEL)
│           ├── claude_runner.py                 # RWLock, git tree checkpoints, L1/L2/L3, Claude runner/verifier
│           ├── agy_runner.py                    # Account B agy CLI primary verifier, fallback executor & planner
│           └── mcp_server.py                    # Non-blocking multi-threaded MCP server (11 tools)
├── tests/                                       # Repo-only offline test suite (mock claude/agy binaries, no network)
│   ├── __init__.py                              # Package marker for unittest discovery
│   ├── mock_cli.py                              # Fake claude/agy CLI generator + scenario helpers
│   ├── test_agy_runner.py                       # Agy parsing, CLI args, plan validation, end-to-end runs
│   ├── test_build_installers.py                 # Byte-exact installer drift and POSIX/PowerShell parity tests
│   ├── test_claude_runner.py                    # Claude runner: RWLock, execute/verify, rollback, healthcheck
│   ├── test_mcp_server.py                       # MCP JSON-RPC initialize/ping/tools list & call tests
│   └── test_repo_docs.py                        # Markdown links/anchors, Quick Start cd, YAML, gates
└── scripts/                                     # Repo-only tooling; never copied into target projects
    ├── init-ai-team.sh                          # macOS / Linux / WSL2 initializer & upgrader (10 files + Git/.gitignore)
    ├── init-ai-team.ps1                         # Windows PowerShell initializer & upgrader (9 files + Git/.gitignore)
    └── build_installers.py                      # Regenerates both installers from .agents/ + GEMINI.md; --check detects drift
```

Only the managed set — `.agents/**` and `GEMINI.md`, plus the idempotent `.gitignore` block and an optional `git init` — is written into a target project. `README*.md`, `CHANGELOG.md`, `CONTRIBUTING.md`, `docs/`, `.github/`, `scripts/init-ai-team.*`, `scripts/build_installers.py`, and `tests/` stay in this repository.

## Engineering & Safety Guardrails

1. **Dual-layer read-only guarantees (`claude_verify`, `agy_plan`, `agy_verify`):** Snapshots the workspace before/after every CLI run (`read_only_violation: true` fails immediately), suppresses Python bytecode (`PYTHONDONTWRITEBYTECODE=1`), and never creates `.agents/state/` during clean-repo verification.
2. **Clean execution mode separation:** `agy_verify` (`allow_bash=true`) and `agy_plan` run with `--mode plan --dangerously-skip-permissions [--sandbox]` so read-only Bash checks succeed without confirmation denial (omitting `--dangerously-skip-permissions` when `allow_bash=false`), backed by host directory snapshots (`read_only_violation`); only `agy_execute` omits `--mode` under RWLock write exclusivity and `allowed_files`.
3. **Path confinement on `save_plan_file`:** `agy` CLI itself never writes files; host Python validates `save_plan_file` resolves strictly inside `<workspace>/.agents/plans/` (blocking traversal and symlinks) and writes only when `STATUS: READY` with zero mutations.
4. **Self-fix cap & no fabrication:** Max 3 auto-fix rounds per failure; missing specs/entrypoints return `BLOCKED` immediately.

---

[Home](../README.md) · [简体中文](architecture_zh.md) · [MCP Tools & CLI](mcp-tools.md) · [中文 MCP Tools](mcp-tools_zh.md) · [Universal MCP](universal-mcp.md) · [中文 Universal MCP](universal-mcp_zh.md)
