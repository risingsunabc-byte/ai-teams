"""Tests for agy_runner: parsing, CLI args, save-plan validation, and POSIX E2E."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = REPO_ROOT / ".agents" / "plugins" / "claude-executor"
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PLUGIN_DIR))

from tests.mock_cli import (  # noqa: E402
    MOCK_AGY_VERSION,
    create_mock_agy,
    create_mock_claude,
    init_temp_git_repo,
    write_scenario,
)
import agy_runner  # noqa: E402
import claude_runner  # noqa: E402


class _EnvMixin(unittest.TestCase):
    def setUp(self) -> None:
        self._saved_env = dict(os.environ)
        for key in list(os.environ):
            if key.startswith("CLAUDE_") or key.startswith("AGY_"):
                del os.environ[key]
        os.environ["PYTHONDONTWRITEBYTECODE"] = "1"

    def tearDown(self) -> None:
        os.environ.clear()
        os.environ.update(self._saved_env)


class AgyParsingTests(unittest.TestCase):
    def test_parse_agy_output_success(self) -> None:
        payload = {
            "status": "SUCCESS",
            "response": "VERDICT: PASS\nok",
            "conversation_id": "c1",
            "num_turns": 2,
            "duration_seconds": 1.5,
            "usage": {"input_tokens": 3},
        }
        parsed = agy_runner.parse_agy_output(json.dumps(payload))
        self.assertTrue(parsed["parsed_json"])
        self.assertFalse(parsed["is_error"])
        self.assertEqual(parsed["response"], "VERDICT: PASS\nok")
        self.assertEqual(parsed["conversation_id"], "c1")
        self.assertEqual(parsed["num_turns"], 2)
        self.assertEqual(parsed["usage"], {"input_tokens": 3})

    def test_parse_agy_output_error_status(self) -> None:
        parsed = agy_runner.parse_agy_output(
            json.dumps({"status": "ERROR", "response": "boom", "error": "quota"})
        )
        self.assertTrue(parsed["is_error"])
        self.assertEqual(parsed["error_detail"], "quota")

    def test_parse_agy_output_line_scan_fallback(self) -> None:
        stdout = 'warning: noise\n{"status": "SUCCESS", "response": "hi"}\n'
        parsed = agy_runner.parse_agy_output(stdout)
        self.assertTrue(parsed["parsed_json"])
        self.assertEqual(parsed["response"], "hi")

    def test_parse_plan_status(self) -> None:
        self.assertEqual(agy_runner.parse_plan_status("STATUS: READY\nx"), "READY")
        self.assertEqual(
            agy_runner.parse_plan_status("**STATUS: NEED_CLARIFICATION**\nQ"),
            "NEED_CLARIFICATION",
        )
        self.assertEqual(agy_runner.parse_plan_status("STATUS: BLOCKED"), "BLOCKED")
        self.assertIsNone(agy_runner.parse_plan_status("no marker here"))


class AgyCliArgTests(unittest.TestCase):
    def test_never_disables_slash_commands(self) -> None:
        args = agy_runner._build_agy_cli_args(
            prompt_text="/slash", timeout_seconds=10, mode="plan"
        )
        self.assertNotIn("--disable-slash-commands", args)

    def test_slash_prompt_is_prefixed(self) -> None:
        args = agy_runner._build_agy_cli_args(
            prompt_text="/do thing", timeout_seconds=10, mode="plan"
        )
        self.assertEqual(args[-1], "-p=## Request\n\n/do thing")

    def test_allow_bash_toggles_skip_permissions(self) -> None:
        with_bash = agy_runner._build_agy_cli_args(
            prompt_text="plan", timeout_seconds=10, mode="plan", allow_bash=True
        )
        without_bash = agy_runner._build_agy_cli_args(
            prompt_text="plan", timeout_seconds=10, mode="plan", allow_bash=False
        )
        self.assertIn("--dangerously-skip-permissions", with_bash)
        self.assertNotIn("--dangerously-skip-permissions", without_bash)
        self.assertIn("--mode", with_bash)
        self.assertEqual(with_bash[with_bash.index("--mode") + 1], "plan")

    def test_execute_omits_mode(self) -> None:
        args = agy_runner._build_agy_cli_args(
            prompt_text="execute", timeout_seconds=10, mode="execute"
        )
        self.assertNotIn("--mode", args)
        self.assertIn("--dangerously-skip-permissions", args)

    def test_never_emits_custom_agent_flags(self) -> None:
        # antigravity-cli#1890: --agent/--agents bill at the 4x custom-agent rate.
        for mode in ("plan", "execute"):
            for allow_bash in (True, False):
                for model in ("", "gemini-4-carbon-high"):
                    for effort in ("", "high"):
                        for resume_conv_id in (None, "conv-abc123"):
                            args = agy_runner._build_agy_cli_args(
                                prompt_text="do the work",
                                timeout_seconds=30,
                                model=model,
                                effort=effort,
                                resume_conv_id=resume_conv_id,
                                mode=mode,
                                allow_bash=allow_bash,
                            )
                            offending = [
                                arg for arg in args if arg.startswith("--agent")
                            ]
                            self.assertEqual(
                                offending,
                                [],
                                msg=(
                                    "custom-agent flag leaked "
                                    f"(mode={mode}, allow_bash={allow_bash}): {args}"
                                ),
                            )


class SavePlanValidationTests(unittest.TestCase):
    def test_accepts_plan_inside_plans_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            target, rel, err = agy_runner._validate_save_plan_file(
                ws, ".agents/plans/01-test.md"
            )
            self.assertIsNone(err)
            self.assertEqual(rel, ".agents/plans/01-test.md")
            assert target is not None
            self.assertEqual(target.name, "01-test.md")

    def test_rejects_parent_escape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            _, _, err = agy_runner._validate_save_plan_file(Path(tmp), "../escape.md")
            self.assertIsNotNone(err)

    def test_rejects_absolute_outside_path(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ws = root / "ws"
            ws.mkdir()
            outside = root / "outside.md"
            _, _, err = agy_runner._validate_save_plan_file(ws, str(outside))
            self.assertIsNotNone(err)

    def test_rejects_directory_target(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp)
            (ws / ".agents" / "plans" / "adir").mkdir(parents=True)
            _, _, err = agy_runner._validate_save_plan_file(
                ws, ".agents/plans/adir"
            )
            self.assertIsNotNone(err)
            self.assertIn("directory", err)

    def test_rejects_symlink_escape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ws = root / "ws"
            plans = ws / ".agents" / "plans"
            plans.mkdir(parents=True)
            outside = root / "outside"
            outside.mkdir()
            try:
                os.symlink(str(outside), str(plans / "escape"), target_is_directory=True)
            except (OSError, NotImplementedError, AttributeError):
                self.skipTest("symlink creation unavailable on this platform")
            _, _, err = agy_runner._validate_save_plan_file(
                ws, ".agents/plans/escape/x.md"
            )
            self.assertIsNotNone(err)


@unittest.skipIf(os.name == "nt", "mock agy E2E requires POSIX wrapper")
class AgyEndToEndTests(_EnvMixin):
    def _setup(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        ws = init_temp_git_repo(root / "project")
        scenario = write_scenario(root / "scenario.json", {})
        binary = create_mock_agy(root / "bin", scenario)
        os.environ["AGY_BIN"] = str(binary)
        return root, ws, scenario

    def test_healthcheck(self) -> None:
        root, ws, scenario = self._setup()
        write_scenario(scenario, {"version": MOCK_AGY_VERSION})
        res = agy_runner.agy_healthcheck(workspace_dir=str(ws))
        self.assertTrue(res["ok"], msg=json.dumps(res))
        self.assertEqual(res["version"], MOCK_AGY_VERSION)

    def test_plan_clarification_then_resume_ready(self) -> None:
        root, ws, scenario = self._setup()
        write_scenario(
            scenario,
            {
                "conversation_id": "conv-mock-plan",
                "plan_first": {
                    "response": "STATUS: NEED_CLARIFICATION\nWhich auth flow?\n"
                },
                "plan_resume": {
                    "response": "STATUS: READY\nScope: add auth.\n"
                },
            },
        )
        first = agy_runner.agy_plan(
            workspace_dir=str(ws),
            request="Add auth",
            save_plan_file=".agents/plans/01-auth.md",
            timeout_seconds=30,
        )
        self.assertEqual(first["status"], "NEED_CLARIFICATION", msg=json.dumps(first))
        self.assertIsNone(first["saved_plan_file"])

        second = agy_runner.agy_plan(
            workspace_dir=str(ws),
            request="Use OAuth device flow",
            save_plan_file=".agents/plans/01-auth.md",
            session_mode="resume",
            timeout_seconds=30,
        )
        self.assertEqual(second["status"], "READY", msg=json.dumps(second))
        self.assertEqual(second["saved_plan_file"], ".agents/plans/01-auth.md")
        saved = (ws / ".agents" / "plans" / "01-auth.md").read_text(encoding="utf-8")
        self.assertTrue(saved.startswith("STATUS: READY"))

    def test_verify_clean_workspace_has_no_state(self) -> None:
        root, ws, scenario = self._setup()
        write_scenario(
            scenario, {"verify": {"response": "VERDICT: PASS\nclean\n"}}
        )
        res = agy_runner.agy_verify(
            workspace_dir=str(ws), plan="audit", timeout_seconds=30
        )
        self.assertEqual(res["status"], "PASS", msg=json.dumps(res))
        self.assertFalse((ws / ".agents" / "state").exists())

    def test_verify_read_only_mutation_detected(self) -> None:
        root, ws, scenario = self._setup()
        write_scenario(
            scenario,
            {
                "verify": {
                    "actions": [
                        {
                            "type": "write_file",
                            "path": "sneaky.txt",
                            "content": "x\n",
                        }
                    ],
                    "response": "VERDICT: PASS\n",
                }
            },
        )
        res = agy_runner.agy_verify(
            workspace_dir=str(ws), plan="audit", timeout_seconds=30
        )
        self.assertTrue(res["read_only_violation"], msg=json.dumps(res))
        self.assertEqual(res["status"], "ERROR")

    def test_open_issues_by_source_isolation(self) -> None:
        root, ws, scenario = self._setup()
        (ws / ".agents" / "state").mkdir(parents=True, exist_ok=True)
        write_scenario(
            scenario,
            {
                "verify": {
                    "response": "VERDICT: FAIL\nIssues:\n- Critical: agy issue\n"
                }
            },
        )
        agy_res = agy_runner.agy_verify(
            workspace_dir=str(ws), plan="audit", timeout_seconds=30
        )
        self.assertEqual(agy_res["status"], "FAIL", msg=json.dumps(agy_res))
        state = json.loads(
            (ws / ".agents" / "state" / "state.json").read_text(encoding="utf-8")
        )
        self.assertTrue(state["open_issues_by_source"].get("agy"))

        claude_scenario = write_scenario(
            root / "claude_scenario.json",
            {"verify": {"result": "VERDICT: PASS\nclean\n"}},
        )
        claude_bin = create_mock_claude(root / "claude_bin", claude_scenario)
        os.environ["CLAUDE_BIN"] = str(claude_bin)
        claude_res = claude_runner.verify_plan(
            workspace_dir=str(ws), plan="audit", timeout_seconds=30
        )
        self.assertEqual(claude_res["status"], "PASS", msg=json.dumps(claude_res))

        state = json.loads(
            (ws / ".agents" / "state" / "state.json").read_text(encoding="utf-8")
        )
        self.assertEqual(state["open_issues_by_source"].get("claude"), [])
        self.assertTrue(
            state["open_issues_by_source"].get("agy"),
            "agy FAIL issues must be preserved after claude PASS",
        )

    def test_cross_executor_failover_clears_last_error(self) -> None:
        root, ws, _scenario = self._setup()
        claude_scenario = write_scenario(
            root / "claude_scenario.json",
            {
                "execute": {
                    "actions": [
                        {
                            "type": "mutate_file",
                            "path": "app.py",
                            "content": "# partial\n",
                            "append": True,
                        },
                        {"type": "fail_rate_limit"},
                    ]
                }
            },
        )
        claude_bin = create_mock_claude(root / "claude_bin", claude_scenario)
        os.environ["CLAUDE_BIN"] = str(claude_bin)
        failed = claude_runner.execute_plan(
            workspace_dir=str(ws), plan="edit app.py", timeout_seconds=30
        )
        self.assertEqual(failed["status"], "ERROR", msg=json.dumps(failed))
        state_path = ws / ".agents" / "state" / "state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertIsInstance(state.get("last_error"), dict)

        agy_scenario = write_scenario(
            root / "agy_scenario.json",
            {"execute": {"response": "STATUS: DONE\nFinished remaining edits.\n"}},
        )
        agy_bin = create_mock_agy(root / "agy_bin", agy_scenario)
        os.environ["AGY_BIN"] = str(agy_bin)
        done = agy_runner.agy_execute(
            workspace_dir=str(ws), plan="continue the edit", timeout_seconds=30
        )
        self.assertEqual(done["status"], "DONE", msg=json.dumps(done))
        state = json.loads(state_path.read_text(encoding="utf-8"))
        self.assertIsNone(state.get("last_error"))


if __name__ == "__main__":
    unittest.main()
