"""Tests for claude_runner: locks, healthcheck, execute, verify, rollback, handoff."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = REPO_ROOT / ".agents" / "plugins" / "claude-executor"
sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(PLUGIN_DIR))

from tests.mock_cli import (  # noqa: E402
    MOCK_CLAUDE_VERSION,
    create_mock_claude,
    init_temp_git_repo,
    write_scenario,
)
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


class JobManagerLockTests(_EnvMixin):
    def _register(self, workspace: str, mode: str):
        return claude_runner.JOB_MANAGER.register_job(
            workspace_dir=workspace,
            model="sonnet",
            permission_mode="bypassPermissions",
            max_turns=1,
            timeout_seconds=30,
            is_async=False,
            lock_mode=mode,
        )

    def test_write_blocks_concurrent_writes_and_reads(self) -> None:
        ws = "/tmp/ai-teams-lock-write"
        writer, conflict = self._register(ws, "write")
        self.assertIsNotNone(writer)
        self.assertIsNone(conflict)
        assert writer is not None
        try:
            second, conflict2 = self._register(ws, "write")
            self.assertIsNone(second)
            self.assertEqual(conflict2, writer.job_id)
            reader, conflict3 = self._register(ws, "read")
            self.assertIsNone(reader)
            self.assertEqual(conflict3, writer.job_id)
        finally:
            claude_runner.JOB_MANAGER.finish_job(writer, {"status": "DONE"})

    def test_multiple_readers_share_and_block_writer(self) -> None:
        ws = "/tmp/ai-teams-lock-read"
        r1, e1 = self._register(ws, "read")
        r2, e2 = self._register(ws, "read")
        self.assertIsNotNone(r1)
        self.assertIsNotNone(r2)
        self.assertIsNone(e1)
        self.assertIsNone(e2)
        assert r1 is not None and r2 is not None
        try:
            writer, conflict = self._register(ws, "write")
            self.assertIsNone(writer)
            self.assertIn(conflict, {r1.job_id, r2.job_id})
        finally:
            claude_runner.JOB_MANAGER.finish_job(r1, {"status": "PASS"})
            claude_runner.JOB_MANAGER.finish_job(r2, {"status": "PASS"})

    def test_finish_job_releases_lock(self) -> None:
        ws = "/tmp/ai-teams-lock-release"
        writer, _ = self._register(ws, "write")
        assert writer is not None
        claude_runner.JOB_MANAGER.finish_job(writer, {"status": "DONE"})
        again, conflict = self._register(ws, "write")
        self.assertIsNotNone(again)
        self.assertIsNone(conflict)
        assert again is not None
        claude_runner.JOB_MANAGER.finish_job(again, {"status": "DONE"})


class HealthcheckTests(_EnvMixin):
    def test_healthcheck_with_mock_binary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ws = init_temp_git_repo(root / "project")
            scenario = write_scenario(
                root / "scenario.json", {"version": MOCK_CLAUDE_VERSION}
            )
            binary = create_mock_claude(root / "bin", scenario)
            os.environ["CLAUDE_BIN"] = str(binary)
            res = claude_runner.healthcheck(workspace_dir=str(ws))
            self.assertTrue(res["ok"], msg=json.dumps(res))
            self.assertEqual(res["version"], MOCK_CLAUDE_VERSION)
            self.assertEqual(res["default_effort"], "high")
            self.assertTrue(res["default_model"])
            self.assertEqual(res["default_verify_model"], "opus")


class ExecutePlanTests(_EnvMixin):
    def _setup(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        ws = init_temp_git_repo(root / "project")
        return root, ws

    def _mock(self, root: Path, scenario: dict) -> Path:
        sc = write_scenario(root / "scenario.json", scenario)
        binary = create_mock_claude(root / "bin", sc)
        os.environ["CLAUDE_BIN"] = str(binary)
        return binary

    def test_execute_populates_state_and_handoff(self) -> None:
        root, ws = self._setup()
        self._mock(
            root,
            {
                "execute": {
                    "actions": [
                        {
                            "type": "write_file",
                            "path": "hello.py",
                            "content": "print('hi')\n",
                        }
                    ],
                    "result": "STATUS: DONE\nCreated hello.py.\n",
                }
            },
        )
        index_before = (ws / ".git" / "index").read_bytes()
        res = claude_runner.execute_plan(
            workspace_dir=str(ws),
            plan="Create hello.py",
            timeout_seconds=30,
        )
        self.assertEqual(res["status"], "DONE", msg=json.dumps(res))
        self.assertTrue((ws / "hello.py").is_file())
        self.assertEqual((ws / ".git" / "index").read_bytes(), index_before)

        state_dir = ws / ".agents" / "state"
        for name in (
            "state.json",
            "workspace-brief.md",
            "plan-history.md",
            "session-index.json",
        ):
            self.assertTrue((state_dir / name).is_file(), f"missing state file {name}")
        brief = (state_dir / "workspace-brief.md").read_bytes()
        self.assertLessEqual(len(brief), 2048)
        self.assertTrue(list((state_dir / "runs").glob("exec-*.md")))

        for mode in ("continue", "fix_review", "new_plan"):
            packet = claude_runner.build_handoff_packet(
                workspace_dir=str(ws), mode=mode, search_query="hello.py"
            )
            self.assertTrue(packet["ok"], msg=json.dumps(packet))
            self.assertEqual(packet["mode"], mode)
            self.assertIn(f"# Handoff Packet ({mode})", packet["handoff_markdown"])
            self.assertEqual(packet["search_query"], "hello.py")

    def test_interrupted_run_records_last_error(self) -> None:
        root, ws = self._setup()
        self._mock(
            root,
            {
                "execute": {
                    "actions": [
                        {
                            "type": "mutate_file",
                            "path": "app.py",
                            "content": "# partial edit\n",
                            "append": True,
                        },
                        {"type": "fail_rate_limit"},
                    ]
                }
            },
        )
        res = claude_runner.execute_plan(
            workspace_dir=str(ws),
            plan="Partially edit app.py",
            timeout_seconds=30,
        )
        self.assertEqual(res["status"], "ERROR", msg=json.dumps(res))
        state = json.loads(
            (ws / ".agents" / "state" / "state.json").read_text(encoding="utf-8")
        )
        self.assertIsInstance(state.get("last_error"), dict)
        packet = claude_runner.build_handoff_packet(
            workspace_dir=str(ws), mode="continue"
        )
        self.assertTrue(packet["ok"], msg=json.dumps(packet))
        self.assertIn("## Interrupted Run Recovery", packet["handoff_markdown"])


class VerifyPlanTests(_EnvMixin):
    def _setup(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        ws = init_temp_git_repo(root / "project")
        return root, ws

    def _mock(self, root: Path, scenario: dict) -> Path:
        sc = write_scenario(root / "scenario.json", scenario)
        binary = create_mock_claude(root / "bin", sc)
        os.environ["CLAUDE_BIN"] = str(binary)
        return binary

    def test_clean_verify_does_not_create_state(self) -> None:
        root, ws = self._setup()
        self._mock(root, {"verify": {"result": "VERDICT: PASS\nAll good.\n"}})
        res = claude_runner.verify_plan(
            workspace_dir=str(ws), plan="Audit", timeout_seconds=30
        )
        self.assertEqual(res["status"], "PASS", msg=json.dumps(res))
        self.assertFalse((ws / ".agents" / "state").exists())

    def test_read_only_mutation_detected(self) -> None:
        root, ws = self._setup()
        self._mock(
            root,
            {
                "verify": {
                    "actions": [
                        {
                            "type": "write_file",
                            "path": "sneaky.txt",
                            "content": "mutated during verify\n",
                        }
                    ],
                    "result": "VERDICT: PASS\n",
                }
            },
        )
        res = claude_runner.verify_plan(
            workspace_dir=str(ws), plan="Audit", timeout_seconds=30
        )
        self.assertTrue(res["read_only_violation"], msg=json.dumps(res))
        self.assertEqual(res["status"], "ERROR")


class RollbackTests(_EnvMixin):
    def test_rollback_restores_tree(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        ws = init_temp_git_repo(root / "project")
        (ws / ".gitignore").write_text(".env\n", encoding="utf-8")
        (ws / "a.py").write_text("a = 1\n", encoding="utf-8")
        (ws / "b.py").write_text("b = 2\n", encoding="utf-8")
        subprocess.run(["git", "add", "-A"], cwd=str(ws), check=True)
        subprocess.run(
            ["git", "commit", "-q", "-m", "files"], cwd=str(ws), check=True
        )
        (ws / ".env").write_text("SECRET=1\n", encoding="utf-8")

        scenario = write_scenario(
            root / "scenario.json",
            {
                "execute": {
                    "actions": [
                        {
                            "type": "mutate_file",
                            "path": "a.py",
                            "content": "a = 999\n",
                        },
                        {"type": "delete_file", "path": "b.py"},
                        {
                            "type": "write_file",
                            "path": "new.py",
                            "content": "new = True\n",
                        },
                    ],
                    "result": "STATUS: DONE\nEdits applied.\n",
                }
            },
        )
        binary = create_mock_claude(root / "bin", scenario)
        os.environ["CLAUDE_BIN"] = str(binary)

        exec_res = claude_runner.execute_plan(
            workspace_dir=str(ws), plan="Edit files", timeout_seconds=30
        )
        self.assertEqual(exec_res["status"], "DONE", msg=json.dumps(exec_res))
        self.assertEqual((ws / "a.py").read_text(encoding="utf-8"), "a = 999\n")
        self.assertFalse((ws / "b.py").exists())
        self.assertTrue((ws / "new.py").exists())

        index_before = (ws / ".git" / "index").read_bytes()
        res = claude_runner.rollback_last_run(str(ws), session_key="workspace")
        self.assertTrue(res["ok"], msg=json.dumps(res))
        self.assertEqual(res["status"], "ROLLED_BACK")
        self.assertEqual((ws / "a.py").read_text(encoding="utf-8"), "a = 1\n")
        self.assertEqual((ws / "b.py").read_text(encoding="utf-8"), "b = 2\n")
        self.assertFalse((ws / "new.py").exists())
        self.assertEqual((ws / ".env").read_text(encoding="utf-8"), "SECRET=1\n")
        self.assertEqual((ws / ".git" / "index").read_bytes(), index_before)
        self.assertTrue((ws / ".agents" / "state").is_dir())
        state = json.loads(
            (ws / ".agents" / "state" / "state.json").read_text(encoding="utf-8")
        )
        self.assertEqual(state["checkpoint"]["status"], "rolled_back")


if __name__ == "__main__":
    unittest.main()
