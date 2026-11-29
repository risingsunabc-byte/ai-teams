"""End-to-end stdio tests for the non-blocking MCP server."""

from __future__ import annotations

import json
import os
import queue
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PLUGIN_DIR = REPO_ROOT / ".agents" / "plugins" / "claude-executor"
sys.path.insert(0, str(REPO_ROOT))

from tests.mock_cli import (  # noqa: E402
    create_mock_claude,
    init_temp_git_repo,
    write_scenario,
)

TOOL_NAMES = {
    "agy_execute",
    "agy_healthcheck",
    "agy_plan",
    "agy_verify",
    "claude_execute",
    "claude_execute_cancel",
    "claude_execute_start",
    "claude_execute_status",
    "claude_handoff",
    "claude_healthcheck",
    "claude_verify",
}


class McpSession:
    def __init__(self, env: dict) -> None:
        self.proc = subprocess.Popen(
            [sys.executable, "-B", str(PLUGIN_DIR / "mcp_server.py")],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            bufsize=1,
            env=env,
        )
        self.queue: "queue.Queue[str | None]" = queue.Queue()
        self.reader = threading.Thread(target=self._read_loop, daemon=True)
        self.reader.start()

    def _read_loop(self) -> None:
        assert self.proc.stdout is not None
        for line in self.proc.stdout:
            self.queue.put(line)
        self.queue.put(None)

    def send(self, message: dict) -> None:
        assert self.proc.stdin is not None
        self.proc.stdin.write(json.dumps(message) + "\n")
        self.proc.stdin.flush()

    def recv(self, timeout: float = 30.0) -> dict:
        item = self.queue.get(timeout=timeout)
        if item is None:
            raise EOFError("MCP server closed stdout unexpectedly")
        return json.loads(item)

    def close(self) -> None:
        try:
            if self.proc.stdin is not None:
                self.proc.stdin.close()
        except OSError:
            pass
        try:
            self.proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.proc.wait(timeout=10)
        self.reader.join(timeout=5)
        for stream in (self.proc.stdout, self.proc.stderr):
            try:
                if stream is not None:
                    stream.close()
            except OSError:
                pass


class McpServerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._saved_env = dict(os.environ)
        for key in list(os.environ):
            if key.startswith("CLAUDE_") or key.startswith("AGY_"):
                del os.environ[key]
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.ws = init_temp_git_repo(root / "project")
        scenario = write_scenario(root / "scenario.json", {})
        self.claude_bin = create_mock_claude(root / "bin", scenario)
        self.env = dict(os.environ)
        self.env["PYTHONDONTWRITEBYTECODE"] = "1"
        self.env["CLAUDE_BIN"] = str(self.claude_bin)
        self.session = McpSession(self.env)

    def tearDown(self) -> None:
        self.session.close()
        self.tmp.cleanup()
        os.environ.clear()
        os.environ.update(self._saved_env)

    def test_initialize(self) -> None:
        self.session.send(
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {"protocolVersion": "2024-11-05"},
            }
        )
        msg = self.session.recv()
        self.assertEqual(msg["id"], 1)
        self.assertEqual(msg["result"]["protocolVersion"], "2024-11-05")
        self.assertEqual(msg["result"]["serverInfo"]["name"], "claude-executor")

    def test_notification_produces_no_response(self) -> None:
        self.session.send(
            {"jsonrpc": "2.0", "method": "notifications/initialized"}
        )
        self.session.send({"jsonrpc": "2.0", "id": 2, "method": "ping"})
        msg = self.session.recv()
        self.assertEqual(msg["id"], 2)
        self.assertEqual(msg["result"], {})

    def test_ping(self) -> None:
        self.session.send({"jsonrpc": "2.0", "id": 3, "method": "ping"})
        msg = self.session.recv()
        self.assertEqual(msg["id"], 3)
        self.assertEqual(msg["result"], {})

    def test_tools_list_names(self) -> None:
        self.session.send({"jsonrpc": "2.0", "id": 4, "method": "tools/list"})
        msg = self.session.recv()
        names = {tool["name"] for tool in msg["result"]["tools"]}
        self.assertEqual(names, TOOL_NAMES)

    def test_tools_call_healthcheck(self) -> None:
        self.session.send(
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "claude_healthcheck",
                    "arguments": {"workspace_dir": str(self.ws)},
                },
            }
        )
        msg = self.session.recv()
        result = msg["result"]
        self.assertFalse(result["isError"])
        payload = json.loads(result["content"][0]["text"])
        self.assertTrue(payload["ok"], msg=json.dumps(payload))

    def test_tools_call_handoff_invalid_mode_is_error(self) -> None:
        self.session.send(
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {
                    "name": "claude_handoff",
                    "arguments": {
                        "workspace_dir": str(self.ws),
                        "mode": "",
                    },
                },
            }
        )
        msg = self.session.recv()
        result = msg["result"]
        self.assertTrue(result["isError"])
        payload = json.loads(result["content"][0]["text"])
        self.assertFalse(payload["ok"])

    def test_unknown_method_returns_error(self) -> None:
        self.session.send({"jsonrpc": "2.0", "id": 7, "method": "bogus/method"})
        msg = self.session.recv()
        self.assertEqual(msg["error"]["code"], -32601)


if __name__ == "__main__":
    unittest.main()
