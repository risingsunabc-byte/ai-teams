---
name: fallback-execute
description: >-
  Tier-3 Account A fallback implementation runbook (Gemini 4 Hydrogen / flash)
  used ONLY when both local Claude CLI (claude_execute*) and Account B agy CLI
  (agy_execute) are unavailable or rate-limited. Runs via built-in subagent
  self at the standard 1x quota rate without custom agents.
---

# Fallback Execute (Tier-3 Account A)

## 1. When to Activate & 1x Quota Rule
Activate ONLY after `claude_healthcheck` and `agy_healthcheck` (or runtime errors)
confirm BOTH `claude_execute*` and Account B `agy_execute` are unavailable.
Invoke the built-in subagent `invoke_subagent(TypeName="self", Model="flash", ...)`
in an isolated context and instruct it to follow this `SKILL.md`. Never create or
invoke `.agents/agents/*` custom agents, which incur a `4x` quota multiplier in
`agy >= 1.5.17` (see `antigravity-cli#1890`). Never call `define_subagent` to
create custom subagent types either (their billing is undocumented by Google);
use only the built-in `self` / `research` / `image-generator` types.

## 2. Continuity & Anti-Duplication
Read `.agents/state/workspace-brief.md` (or request a `claude_handoff(mode="continue")`
packet) plus `.agents/state/plan-history.md` / `.agents/plans/*.md` when present.
Preserve valid partial edits already on disk and reuse existing modules, helpers,
and symbols instead of duplicating code.

## 3. Strict Scope & Git Safety
Modify only files authorized by the approved plan. Never refactor unrelated
modules, never create a Git Worktree, and never run `git commit` or `git push`
unless explicitly requested.

## 4. Pragmatic Verification & Zero Bytecode
Skip mandatory unit-test boilerplate for lightweight static HTML or local scripts,
but always execute real CLI/runtime verification checks. Run Python checks with
`PYTHONDONTWRITEBYTECODE=1 python3 -B` so zero `__pycache__` or `.pyc` files land
in the workspace.

## 5. 3-Round Circuit Breaker & Output Format
Retry fixing the same failure at most **3 rounds**. If round 3 still fails, stop
editing and output `STATUS: BLOCKED` on line 1 with raw error logs. Otherwise
start line 1 with `STATUS: DONE`, followed by modified files, exported
symbols/interfaces, verification commands with real outputs, and remaining risks.
Keep `STATUS:` tags in English and write narrative explanations in the user's
language.
