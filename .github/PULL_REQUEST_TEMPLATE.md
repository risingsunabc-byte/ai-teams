## Summary

<!-- What does this PR change, and why? -->

## Related Issue

<!-- e.g. Fixes #123 -->

## Type of Change

- [ ] Bug fix
- [ ] New feature
- [ ] Installer / upgrade behavior
- [ ] Documentation
- [ ] Tests / CI
- [ ] Refactor (no behavior change)

## Verification Performed

<!-- Paste real commands and short output summaries, not just "tests pass". -->

```text
PYTHONDONTWRITEBYTECODE=1 python3 -B -c "import pathlib, sys; [compile(pathlib.Path(p).read_bytes(), p, 'exec') for p in sys.argv[1:]]" .agents/plugins/claude-executor/*.py scripts/build_installers.py tests/*.py
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build_installers.py --check   # add --git-ref HEAD if local .agents/agents/*.md is dirty
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p "test_*.py" -v
bash -n scripts/init-ai-team.sh .agents/scripts/claude-exec.sh .agents/scripts/agy-exec.sh
PYTHONDONTWRITEBYTECODE=1 ./.agents/scripts/claude-exec.sh --healthcheck --workspace .
PYTHONDONTWRITEBYTECODE=1 ./.agents/scripts/agy-exec.sh --healthcheck --workspace .
```

## Contributor Checklist

- [ ] No new external Python dependencies (Python 3.9+ stdlib only).
- [ ] Rules, prompts, Python modules, and wrappers remain pure ASCII English; runtime state still preserves UTF-8 and honors the user-language reply rule.
- [ ] If `.agents/` or `GEMINI.md` changed, both installers were regenerated with `PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/build_installers.py` and `--check` reports no drift.
- [ ] `PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p "test_*.py" -v` passes locally.
- [ ] Git handling stays non-invasive (`GIT_INDEX_FILE` temp trees; no `.git/index` mutation).
- [ ] Read-only verifiers still fail closed on `read_only_violation`.
- [ ] Documentation updated if user-visible behavior changed (README, docs/, CHANGELOG).
- [ ] Relative links and anchors in touched Markdown resolve.
