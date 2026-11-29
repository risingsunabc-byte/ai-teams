"""Tests for the installer generator and the self-extracting installer scripts."""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILD = REPO_ROOT / "scripts" / "build_installers.py"

SH_MANAGED = [
    "GEMINI.md",
    ".agents/agents/claude-executor.md",
    ".agents/agents/hydrogen-executor.md",
    ".agents/agents/opus-verifier.md",
    ".agents/agents/carbon-verifier.md",
    ".agents/plugins/claude-executor/plugin.json",
    ".agents/plugins/claude-executor/mcp_config.json",
    ".agents/plugins/claude-executor/claude_runner.py",
    ".agents/plugins/claude-executor/agy_runner.py",
    ".agents/plugins/claude-executor/mcp_server.py",
    ".agents/scripts/claude-exec.sh",
    ".agents/scripts/agy-exec.sh",
]

PS1_MANAGED = [
    "GEMINI.md",
    ".agents/agents/claude-executor.md",
    ".agents/agents/hydrogen-executor.md",
    ".agents/agents/opus-verifier.md",
    ".agents/agents/carbon-verifier.md",
    ".agents/plugins/claude-executor/plugin.json",
    ".agents/plugins/claude-executor/mcp_config.json",
    ".agents/plugins/claude-executor/claude_runner.py",
    ".agents/plugins/claude-executor/agy_runner.py",
    ".agents/plugins/claude-executor/mcp_server.py",
    ".agents/scripts/claude-exec.ps1",
]


def _run_build(*args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-B", str(BUILD), *args],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        env=env,
    )


def _extract_head_tree(dest: Path) -> None:
    archive = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "archive", "HEAD"],
        capture_output=True,
        check=True,
    ).stdout
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
        if hasattr(tarfile, "data_filter"):
            tar.extractall(str(dest), filter="data")
        else:
            tar.extractall(str(dest))


def _git_commit_all(root: Path) -> None:
    subprocess.run(["git", "init", "-q"], cwd=str(root), check=True)
    for key, value in (
        ("user.name", "ai-teams test"),
        ("user.email", "ai-teams-test@example.com"),
        ("core.autocrlf", "false"),
        ("commit.gpgsign", "false"),
    ):
        subprocess.run(["git", "config", key, value], cwd=str(root), check=True)
    subprocess.run(["git", "add", "-A"], cwd=str(root), check=True)
    subprocess.run(
        ["git", "commit", "-q", "-m", "snapshot"], cwd=str(root), check=True
    )


class BuildInstallerDriftTests(unittest.TestCase):
    def test_check_against_repo_head(self) -> None:
        result = _run_build("--check", "--git-ref", "HEAD")
        self.assertEqual(
            result.returncode, 0, msg=result.stdout + result.stderr
        )
        self.assertIn("init-ai-team.sh", result.stdout)
        self.assertIn("init-ai-team.ps1", result.stdout)

    def test_roundtrip_and_drift_detection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _extract_head_tree(root)
            _git_commit_all(root)

            check = _run_build("--repo-root", str(root), "--check")
            self.assertEqual(check.returncode, 0, msg=check.stdout + check.stderr)

            gemini = root / "GEMINI.md"
            gemini.write_text(
                gemini.read_text(encoding="utf-8") + "\nDRIFT-MARKER\n",
                encoding="utf-8",
            )
            drifted = _run_build("--repo-root", str(root), "--check")
            self.assertEqual(drifted.returncode, 1)
            self.assertIn("drift", (drifted.stdout + drifted.stderr).lower())

            regenerated = _run_build("--repo-root", str(root))
            self.assertEqual(
                regenerated.returncode, 0, msg=regenerated.stdout + regenerated.stderr
            )
            recheck = _run_build("--repo-root", str(root), "--check")
            self.assertEqual(recheck.returncode, 0, msg=recheck.stdout + recheck.stderr)

    def test_sh_delimiter_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _extract_head_tree(root)
            gemini = root / "GEMINI.md"
            gemini.write_text(
                gemini.read_text(encoding="utf-8")
                + "\nEOF_AI_TEAM_TEMPLATE\n",
                encoding="utf-8",
            )
            result = _run_build("--repo-root", str(root), "--check")
            self.assertEqual(result.returncode, 2)
            self.assertIn("heredoc terminator", result.stderr)

    def test_ps1_delimiter_guard(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _extract_head_tree(root)
            gemini = root / "GEMINI.md"
            gemini.write_text(
                gemini.read_text(encoding="utf-8") + "\n'@\n",
                encoding="utf-8",
            )
            result = _run_build("--repo-root", str(root), "--check")
            self.assertEqual(result.returncode, 2)
            self.assertIn("column 0", result.stderr)

    def test_generated_sh_is_executable(self) -> None:
        if os.name == "nt":
            self.skipTest("POSIX mode bit not applicable on Windows")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _extract_head_tree(root)
            result = _run_build("--repo-root", str(root))
            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            mode = (root / "scripts" / "init-ai-team.sh").stat().st_mode
            self.assertTrue(mode & 0o111, "generated sh installer must be executable")


@unittest.skipIf(os.name == "nt", "POSIX installer cannot run on Windows")
class PosixInstallerTests(unittest.TestCase):
    def _install(self, target: Path, *extra: str) -> subprocess.CompletedProcess:
        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        return subprocess.run(
            ["bash", str(REPO_ROOT / "scripts" / "init-ai-team.sh"), str(target), *extra],
            capture_output=True,
            text=True,
            env=env,
            cwd=str(target.parent),
        )

    def test_installs_all_managed_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "project"
            result = self._install(target)
            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            for rel in SH_MANAGED:
                self.assertTrue((target / rel).is_file(), f"missing {rel}")
            for rel in (
                ".agents/scripts/claude-exec.sh",
                ".agents/scripts/agy-exec.sh",
            ):
                self.assertTrue(
                    (target / rel).stat().st_mode & 0o111, f"{rel} must be executable"
                )
            self.assertTrue((target / ".git").is_dir(), "auto git init expected")
            gitignore = (target / ".gitignore").read_text(encoding="utf-8")
            self.assertIn("# >>> ai-teams (managed) >>>", gitignore)

    def test_gitignore_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "project"
            self.assertEqual(self._install(target).returncode, 0)
            self.assertEqual(self._install(target, "--force").returncode, 0)
            content = (target / ".gitignore").read_text(encoding="utf-8")
            self.assertEqual(content.count("# >>> ai-teams (managed) >>>"), 1)

    def test_no_git_init(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "project"
            result = self._install(target, "--no-git-init")
            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            self.assertFalse((target / ".git").exists())

    def test_force_cleanup_retired_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "project"
            target.mkdir(parents=True)
            retired = [
                ".agents/agents/neon-planner.md",
                ".agents/agents/argon-verifier.md",
                "scripts/claude-exec.sh",
                "scripts/agy-exec.sh",
            ]
            for rel in retired:
                path = target / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("retired\n", encoding="utf-8")
            result = self._install(target, "--force")
            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            for rel in retired:
                self.assertFalse((target / rel).exists(), f"{rel} should be removed")
            self.assertFalse((target / "scripts").exists(), "empty legacy dir removed")


def _powershell() -> str | None:
    return shutil.which("pwsh") or shutil.which("powershell")


@unittest.skipUnless(_powershell(), "PowerShell (pwsh/powershell) not available")
class PowerShellInstallerTests(unittest.TestCase):
    def _install(self, target: Path, *extra: str) -> subprocess.CompletedProcess:
        shell = _powershell()
        assert shell is not None
        return subprocess.run(
            [
                shell,
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(REPO_ROOT / "scripts" / "init-ai-team.ps1"),
                "-TargetDir",
                str(target),
                *extra,
            ],
            capture_output=True,
            text=True,
            cwd=str(target.parent),
        )

    def test_installs_all_managed_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "project"
            result = self._install(target)
            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            for rel in PS1_MANAGED:
                self.assertTrue((target / rel).is_file(), f"missing {rel}")
            config = (target / ".agents/plugins/claude-executor/mcp_config.json").read_text(
                encoding="utf-8"
            )
            self.assertIn('"command": "python"', config)
            self.assertTrue((target / ".git").is_dir())

    def test_gitignore_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "project"
            self.assertEqual(self._install(target).returncode, 0)
            self.assertEqual(self._install(target, "-Force").returncode, 0)
            content = (target / ".gitignore").read_text(encoding="utf-8")
            self.assertEqual(content.count("# >>> ai-teams (managed) >>>"), 1)

    def test_no_git_init(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "project"
            result = self._install(target, "-NoGitInit")
            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            self.assertFalse((target / ".git").exists())

    def test_force_cleanup_retired_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "project"
            target.mkdir(parents=True)
            retired = [
                ".agents/agents/neon-planner.md",
                ".agents/agents/argon-verifier.md",
                "scripts/claude-exec.ps1",
            ]
            for rel in retired:
                path = target / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text("retired\n", encoding="utf-8")
            result = self._install(target, "-Force")
            self.assertEqual(result.returncode, 0, msg=result.stdout + result.stderr)
            for rel in retired:
                self.assertFalse((target / rel).exists(), f"{rel} should be removed")
            self.assertFalse((target / "scripts").exists(), "empty legacy dir removed")


if __name__ == "__main__":
    unittest.main()
