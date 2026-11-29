"""Shared, dependency-free test helpers and standalone mock CLI programs.

The mock CLIs are written to a temporary ``bin`` directory and driven through
the ``CLAUDE_BIN`` / ``AGY_BIN`` environment variables. Each mock is a small
standalone Python program plus a platform wrapper (POSIX shell script or a
Windows ``.cmd`` shim) so the real runner code under test resolves them exactly
like the production CLIs.
"""

from __future__ import annotations

import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

MOCK_CLAUDE_VERSION = "2.1.332 (Claude Code)"
MOCK_AGY_VERSION = "1.5.20"

MOCK_CLAUDE_SOURCE = '''import json
import os
import sys
from pathlib import Path


def main():
    argv = sys.argv[1:]
    if not argv:
        return 1
    scenario_path = argv[0]
    args = argv[1:]
    try:
        scenario = json.loads(Path(scenario_path).read_text(encoding="utf-8"))
    except Exception:
        scenario = {}

    if "--version" in args:
        sys.stdout.write(str(scenario.get("version", "2.1.332 (Claude Code)")) + "\\n")
        return 0

    try:
        stdin_data = sys.stdin.read()
    except Exception:
        stdin_data = ""
    joined = "\\n".join(args)
    mode = (
        "verify"
        if "VERDICT:" in joined or "VERDICT:" in stdin_data
        else "execute"
    )
    cfg = scenario.get(mode)
    if not isinstance(cfg, dict):
        cfg = {}

    log_file = scenario.get("log_file")
    if log_file:
        try:
            with open(log_file, "a", encoding="utf-8") as handle:
                handle.write(
                    json.dumps({"mode": mode, "argv": args, "cwd": os.getcwd()}) + "\\n"
                )
        except OSError:
            pass

    default_result = (
        "VERDICT: PASS\\nVerified evidence: mock audit clean.\\n"
        if mode == "verify"
        else "STATUS: DONE\\nMock execution complete.\\n"
    )
    result = cfg.get("result", default_result)
    is_error = bool(cfg.get("is_error", False))
    subtype = cfg.get("subtype", "error_during_execution" if is_error else "success")
    exit_code = int(cfg.get("exit_code", 0))

    for action in cfg.get("actions", []):
        if not isinstance(action, dict):
            continue
        kind = action.get("type")
        if kind in ("write_file", "mutate_file"):
            target = Path(action.get("path", ""))
            target.parent.mkdir(parents=True, exist_ok=True)
            content = action.get("content", "")
            if kind == "mutate_file" and action.get("append") and target.exists():
                content = target.read_text(encoding="utf-8") + content
            target.write_text(content, encoding="utf-8")
        elif kind == "delete_file":
            try:
                Path(action.get("path", "")).unlink()
            except OSError:
                pass
        elif kind == "fail_rate_limit":
            is_error = True
            subtype = "error_during_execution"
            result = action.get(
                "result", "API Error: 429 rate limit exceeded; quota exhausted."
            )
            exit_code = int(action.get("exit_code", 1))
            break
        elif kind == "verify_pass":
            result = action.get("result", "VERDICT: PASS\\nVerified evidence: ok.\\n")
        elif kind == "verify_fail":
            result = action.get(
                "result",
                "VERDICT: FAIL\\nIssues:\\n- Critical: mock failure\\n",
            )

    payload = {
        "type": "result",
        "subtype": subtype,
        "is_error": is_error,
        "result": result,
        "session_id": scenario.get("session_id", "mock-session-0001"),
        "num_turns": int(cfg.get("num_turns", 1)),
        "total_cost_usd": 0.0,
    }
    sys.stdout.write(json.dumps(payload) + "\\n")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
'''

MOCK_AGY_SOURCE = '''import json
import os
import sys
from pathlib import Path


def detect_mode(args):
    prompt = ""
    for arg in args:
        if arg.startswith("-p="):
            prompt = arg[3:]
    if "VERDICT:" in prompt or "Antigravity CLI Verifier" in prompt:
        return "verify"
    if (
        "STATUS: NEED_CLARIFICATION" in prompt
        or "Antigravity CLI Planner" in prompt
    ):
        return "plan"
    return "execute"


def main():
    argv = sys.argv[1:]
    if not argv:
        return 1
    scenario_path = argv[0]
    args = argv[1:]
    try:
        scenario = json.loads(Path(scenario_path).read_text(encoding="utf-8"))
    except Exception:
        scenario = {}

    if "--version" in args:
        sys.stdout.write(str(scenario.get("version", "1.5.20")) + "\\n")
        return 0

    mode = detect_mode(args)
    if mode == "plan":
        if "--resume" in args:
            cfg = scenario.get("plan_resume") or scenario.get("plan_first") or {}
        else:
            cfg = scenario.get("plan_first") or {}
    else:
        cfg = scenario.get(mode)
    if not isinstance(cfg, dict):
        cfg = {}

    log_file = scenario.get("log_file")
    if log_file:
        try:
            with open(log_file, "a", encoding="utf-8") as handle:
                handle.write(
                    json.dumps(
                        {"mode": mode, "argv": args, "cwd": os.getcwd()}
                    )
                    + "\\n"
                )
        except OSError:
            pass

    default_result = {
        "plan": "STATUS: READY\\nScope: mock plan.\\n",
        "verify": "VERDICT: PASS\\nVerified evidence: mock audit clean.\\n",
        "execute": "STATUS: DONE\\nMock agy execution complete.\\n",
    }[mode]
    response = cfg.get("response", default_result)
    is_error = bool(cfg.get("is_error", False))
    exit_code = int(cfg.get("exit_code", 0))

    for action in cfg.get("actions", []):
        if not isinstance(action, dict):
            continue
        kind = action.get("type")
        if kind in ("write_file", "mutate_file"):
            target = Path(action.get("path", ""))
            target.parent.mkdir(parents=True, exist_ok=True)
            content = action.get("content", "")
            if kind == "mutate_file" and action.get("append") and target.exists():
                content = target.read_text(encoding="utf-8") + content
            target.write_text(content, encoding="utf-8")
        elif kind == "delete_file":
            try:
                Path(action.get("path", "")).unlink()
            except OSError:
                pass

    payload = {
        "status": "ERROR" if is_error else "SUCCESS",
        "conversation_id": scenario.get(
            "conversation_id", "conv-mock-%s" % mode
        ),
        "response": response,
        "num_turns": int(cfg.get("num_turns", 1)),
        "duration_seconds": 0.05,
        "usage": {"input_tokens": 11, "output_tokens": 22},
    }
    if is_error:
        payload["error"] = {"message": response}
    sys.stdout.write(json.dumps(payload) + "\\n")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
'''


def init_temp_git_repo(tmp_dir: Path) -> Path:
    """Initialize a clean git repo with a committed seed file and local identity."""
    tmp_dir = Path(tmp_dir)
    tmp_dir.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=str(tmp_dir), check=True)
    settings = [
        ("user.name", "ai-teams test"),
        ("user.email", "ai-teams-test@example.com"),
        ("core.autocrlf", "false"),
        ("commit.gpgsign", "false"),
    ]
    for key, value in settings:
        subprocess.run(
            ["git", "config", key, value], cwd=str(tmp_dir), check=True
        )
    (tmp_dir / "app.py").write_text('print("hello")\n', encoding="utf-8")
    subprocess.run(["git", "add", "-A"], cwd=str(tmp_dir), check=True)
    subprocess.run(
        ["git", "commit", "-q", "-m", "seed"], cwd=str(tmp_dir), check=True
    )
    return tmp_dir


def _posix_wrapper(
    bin_dir: Path, name: str, script_path: Path, scenario_path: Path
) -> Path:
    wrapper = bin_dir / name
    command = "#!/bin/sh\nexec {python} -B {script} {scenario} \"$@\"\n".format(
        python=shlex.quote(sys.executable),
        script=shlex.quote(str(script_path)),
        scenario=shlex.quote(str(scenario_path)),
    )
    wrapper.write_text(command, encoding="utf-8")
    wrapper.chmod(0o755)
    return wrapper


def _windows_wrapper(
    bin_dir: Path, name: str, script_path: Path, scenario_path: Path
) -> Path:
    wrapper = bin_dir / (name + ".cmd")
    command = (
        '@echo off\r\n"{python}" -B "{script}" "{scenario}" %*\r\n'.format(
            python=sys.executable,
            script=str(script_path),
            scenario=str(scenario_path),
        )
    )
    wrapper.write_bytes(command.encode("utf-8"))
    return wrapper


def _write_mock(
    bin_dir: Path, name: str, source: str, scenario_file: Path
) -> Path:
    bin_dir = Path(bin_dir)
    bin_dir.mkdir(parents=True, exist_ok=True)
    script_path = bin_dir / ("mock_" + name + ".py")
    script_path.write_text(source, encoding="utf-8")
    scenario_path = Path(scenario_file).resolve()
    if os.name == "nt":
        return _windows_wrapper(bin_dir, "mock_" + name, script_path, scenario_path)
    return _posix_wrapper(bin_dir, name, script_path, scenario_path)


def create_mock_claude(bin_dir: Path, scenario_file: Path) -> Path:
    """Create an executable mock ``claude`` CLI driven by a scenario JSON file."""
    return _write_mock(bin_dir, "claude", MOCK_CLAUDE_SOURCE, scenario_file)


def create_mock_agy(bin_dir: Path, scenario_file: Path) -> Path:
    """Create an executable mock ``agy`` CLI driven by a scenario JSON file."""
    return _write_mock(bin_dir, "agy", MOCK_AGY_SOURCE, scenario_file)


def write_scenario(path: Path, scenario: dict) -> Path:
    """Serialize a scenario dict to ``path`` as UTF-8 JSON."""
    Path(path).write_text(json.dumps(scenario, indent=2), encoding="utf-8")
    return Path(path)


def repo_root() -> Path:
    """Return the repository root for this test package."""
    return Path(__file__).resolve().parent.parent


def plugin_dir() -> Path:
    """Return the claude-executor plugin directory."""
    return repo_root() / ".agents" / "plugins" / "claude-executor"
