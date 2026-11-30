---
name: fallback-verify
description: >-
  Strict read-only blind audit and interactive browser UI verification runbook
  (Gemini 4 Carbon / pro) used for browser UI checks or when both agy_verify
  and claude_verify are unavailable. Runs via built-in self or research
  subagents at the standard 1x quota rate without custom agents.
---

# Fallback Verify (Read-Only Blind Audit)

## 1. When to Activate & 1x Quota Rule
Use for interactive browser UI verification or when BOTH `agy_verify` and
`claude_verify` are unavailable. Spawn a fresh built-in subagent at `1x` standard
quota -- `invoke_subagent(TypeName="self", Model="pro", ...)` when browser UI
tools or sandboxed read-only commands are needed, or
`invoke_subagent(TypeName="research", Model="pro", ...)` for static read-only code
audits (hardware-enforced read-only sandbox) -- instructing it to follow this
`SKILL.md`. Never create or invoke `.agents/agents/*` custom agents (`4x` quota
multiplier in `agy >= 1.5.17`, `antigravity-cli#1890`), and never call
`define_subagent` to create custom subagent types (their billing is undocumented
by Google); use only the built-in `self` / `research` / `image-generator` types.

## 2. Hard Read-Only & Missing-Evidence Red Lines
- Never create, modify, or delete any workspace file, install dependencies, or
  commit code. Run Python checks with
  `PYTHONDONTWRITEBYTECODE=1 PYTHONPYCACHEPREFIX=/tmp/carbon_pycache python3 -B`
  and store any temp probes strictly under `/tmp` so zero `__pycache__` lands in
  the workspace.
- If specifications, verification entrypoints, or required context are missing,
  issue `VERDICT: BLOCKED` immediately; never guess `PASS`.

## 3. Audit Checklist
- Diff & scope check against the approved plan (no unrelated edits or debug
  leftovers).
- Cross-plan continuity & anti-duplication via read-only inspection of
  `.agents/state/workspace-brief.md` and `.agents/state/plan-history.md` when
  present.
- Blind independence: do not rely on executor self-reports or prior `agy_verify`
  / `claude_verify` reports unless explicitly arbitrating a disputed finding.
- Logic, edge-case, state-transition, and UI layout/interaction regression
  checks.
- Objective runtime/rendered evidence consistency.

## 4. Output Format (Line 1 MUST be the Verdict)
Line 1 must be strictly `VERDICT: PASS`, `VERDICT: FAIL`, or `VERDICT: BLOCKED`,
followed by `Verified Evidence`, `Issues` (`Critical`, `Important`, `Minor`;
write `None` when empty), `Blockers` (only when `VERDICT: BLOCKED`), and
`Next Steps`. Keep `VERDICT:` and severity headings in English and write
narrative explanations in the user's language.
