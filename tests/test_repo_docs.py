"""Stdlib-only validation of repository documentation, CI config, and attributes."""

from __future__ import annotations

import importlib.util
import json
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
HAS_YAML = importlib.util.find_spec("yaml") is not None

MARKDOWN_FILES = sorted(
    [p for p in REPO_ROOT.glob("README*.md")]
    + [
        REPO_ROOT / "CHANGELOG.md",
        REPO_ROOT / "CONTRIBUTING.md",
        REPO_ROOT / ".github" / "PULL_REQUEST_TEMPLATE.md",
    ]
    + sorted((REPO_ROOT / "docs").glob("*.md"))
)

SCHEME_RE = re.compile(r"^(?:[a-zA-Z][a-zA-Z0-9+.-]*:|//)")
LINK_RE = re.compile(r"!?\[[^\]]*\]\(([^)]+)\)")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
FENCE_RE = re.compile(r"^\s*(```|~~~)")
INLINE_CODE_RE = re.compile(r"`[^`]*`")

QUICK_START_POSIX = "./.agents/scripts/"
QUICK_START_WINDOWS = ".\\.agents\\scripts\\"
# CJK form of "quick start" used by README_zh.md headings; kept as code points so
# this source file stays pure ASCII.
QUICK_START_CJK = chr(0x5FEB) + chr(0x901F) + chr(0x4E0A) + chr(0x624B)


def _read_utf8(path: Path) -> str:
    return path.read_bytes().decode("utf-8")


def _strip_code(text: str) -> str:
    """Remove fenced code blocks and inline code spans (links there are illustrative)."""
    out: list[str] = []
    in_fence = False
    for line in text.splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        out.append(INLINE_CODE_RE.sub("", line))
    return "\n".join(out)


def _slugify(text: str) -> str:
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = text.replace("`", "")
    text = text.strip().lower()
    text = re.sub(r"[^\w\- ]", "", text, flags=re.UNICODE)
    return text.replace(" ", "-")


def _anchors(text: str) -> set[str]:
    slugs: set[str] = set()
    counts: dict[str, int] = {}
    in_fence = False
    for line in text.splitlines():
        if FENCE_RE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        match = HEADING_RE.match(line)
        if not match:
            continue
        slug = _slugify(match.group(2))
        counts[slug] = counts.get(slug, 0) + 1
        slugs.add(slug)
        if counts[slug] > 1:
            slugs.add(f"{slug}-{counts[slug] - 1}")
    return slugs


def _split_target(raw: str) -> str:
    target = raw.strip()
    if target.startswith("<") and ">" in target:
        return target[1 : target.index(">")]
    parts = target.split()
    return parts[0] if parts else target


class MarkdownLinkTests(unittest.TestCase):
    def test_markdown_files_exist(self) -> None:
        self.assertTrue(MARKDOWN_FILES, "no markdown files discovered")
        for path in MARKDOWN_FILES:
            self.assertTrue(path.is_file(), f"missing markdown file: {path}")

    def test_slugify_preserves_inline_code(self) -> None:
        self.assertEqual(
            _slugify("Why `CLAUDE_STRICT_MCP_CONFIG=1` Matters"),
            "why-claude_strict_mcp_config1-matters",
        )
        cjk_heading = (
            "\u4f7f\u7528 `CLAUDE_STRICT_MCP_CONFIG=1` \u7684\u6ce8\u610f\u4e8b\u9879"
        )
        self.assertEqual(
            _slugify(cjk_heading),
            "\u4f7f\u7528-claude_strict_mcp_config1-\u7684\u6ce8\u610f\u4e8b\u9879",
        )

    def test_relative_links_and_fragments_resolve(self) -> None:
        for path in MARKDOWN_FILES:
            if not path.is_file():
                continue
            text = _read_utf8(path)
            for match in LINK_RE.finditer(_strip_code(text)):
                target = _split_target(match.group(1))
                if not target or SCHEME_RE.match(target):
                    continue
                if target.startswith("#"):
                    anchor = target[1:]
                    self.assertIn(
                        anchor,
                        _anchors(text),
                        f"{path}: missing anchor #{anchor}",
                    )
                    continue
                path_part, _, fragment = target.partition("#")
                if path_part.startswith("/"):
                    resolved = REPO_ROOT / path_part.lstrip("/")
                else:
                    resolved = (path.parent / path_part).resolve()
                self.assertTrue(
                    resolved.exists(),
                    f"{path}: broken relative link {target!r} -> {resolved}",
                )
                if fragment and resolved.is_file() and resolved.suffix.lower() == ".md":
                    self.assertIn(
                        fragment,
                        _anchors(_read_utf8(resolved)),
                        f"{path}: missing anchor #{fragment} in {resolved}",
                    )


class QuickStartTests(unittest.TestCase):
    def _quick_start_blocks(self, text: str) -> list[list[str]]:
        lines = text.splitlines()
        start = None
        level = 0
        in_fence = False
        for index, line in enumerate(lines):
            if FENCE_RE.match(line):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            match = HEADING_RE.match(line)
            if match and (
                "quick start" in match.group(2).lower()
                or QUICK_START_CJK in match.group(2)
            ):
                start = index + 1
                level = len(match.group(1))
                break
        if start is None:
            return []
        block_lines = lines[start:]
        end = len(block_lines)
        in_fence = False
        for index, line in enumerate(block_lines):
            if FENCE_RE.match(line):
                in_fence = not in_fence
                continue
            if in_fence:
                continue
            match = HEADING_RE.match(line)
            if match and len(match.group(1)) <= level:
                end = index
                break
        section = block_lines[:end]

        blocks: list[list[str]] = []
        current: list[str] | None = None
        for line in section:
            if FENCE_RE.match(line):
                if current is None:
                    current = []
                else:
                    blocks.append(current)
                    current = None
                continue
            if current is not None:
                current.append(line)
        return blocks

    def test_quick_start_runs_cd_before_wrappers(self) -> None:
        checked_files = 0
        for name in ("README.md", "README_zh.md"):
            path = REPO_ROOT / name
            if not path.is_file():
                continue
            checked_files += 1
            blocks = self._quick_start_blocks(_read_utf8(path))
            self.assertGreaterEqual(
                len(blocks), 2, f"{name}: expected at least 2 Quick Start code blocks"
            )
            for block in blocks:
                saw_cd = False
                for line in block:
                    stripped = line.strip()
                    if stripped.lower().startswith("cd "):
                        saw_cd = True
                    if stripped.startswith(QUICK_START_POSIX) or stripped.startswith(
                        QUICK_START_WINDOWS
                    ):
                        self.assertTrue(
                            saw_cd,
                            f"{name}: {stripped!r} must be preceded by a 'cd ' line",
                        )
        self.assertGreater(checked_files, 0, "README Quick Start not found")


class YamlConfigTests(unittest.TestCase):
    def _assert_clean_text(self, path: Path) -> str:
        text = _read_utf8(path)
        self.assertNotIn("\t", text, f"{path}: tabs are not allowed")
        self.assertNotIn("/discussions", text, f"{path}: /discussions is not allowed")
        return text

    def test_issue_templates(self) -> None:
        template_dir = REPO_ROOT / ".github" / "ISSUE_TEMPLATE"
        files = sorted(template_dir.glob("*.yml"))
        self.assertTrue(files, "no issue templates found")
        for path in files:
            text = self._assert_clean_text(path)
            if path.name == "config.yml":
                self.assertIn("blank_issues_enabled", text)
                self.assertIn("contact_links", text)
            else:
                for key in ("name:", "description:", "body:"):
                    self.assertIn(key, text, f"{path}: missing required key {key}")
            if HAS_YAML:
                import yaml  # type: ignore

                data = yaml.safe_load(text)
                self.assertIsInstance(data, dict, f"{path}: not a YAML mapping")
                if path.name != "config.yml":
                    self.assertIsInstance(
                        data.get("body"), list, f"{path}: body must be a list"
                    )

    def test_ci_workflow(self) -> None:
        path = REPO_ROOT / ".github" / "workflows" / "ci.yml"
        self.assertTrue(path.is_file(), "missing .github/workflows/ci.yml")
        text = self._assert_clean_text(path)
        for key in ("name:", "on:", "jobs:"):
            self.assertIn(key, text, f"ci.yml: missing required key {key}")
        for needle in (
            "pull_request",
            "push",
            "ubuntu-latest",
            "macos-latest",
            "windows-latest",
            "3.12",
            "3.9",
            "PYTHONDONTWRITEBYTECODE",
            "build_installers.py --check",
            "unittest discover",
            "docker build",
            "__pycache__",
        ):
            self.assertIn(needle, text, f"ci.yml: missing {needle!r}")
        if HAS_YAML:
            import yaml  # type: ignore

            data = yaml.safe_load(text)
            self.assertIsInstance(data, dict, "ci.yml: not a YAML mapping")
            self.assertIn("jobs", data)
            self.assertIsInstance(data["jobs"], dict)


class GitAttributesTests(unittest.TestCase):
    def test_gitattributes_entries(self) -> None:
        path = REPO_ROOT / ".gitattributes"
        self.assertTrue(path.is_file(), "missing .gitattributes")
        text = _read_utf8(path)
        self.assertNotIn("\t", text)
        entries = [
            line.strip()
            for line in text.splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        self.assertTrue(entries, ".gitattributes has no entries")

        def has(prefix: str, fragment: str) -> bool:
            return any(
                entry.startswith(prefix) and fragment in entry for entry in entries
            )

        self.assertTrue(has("scripts/init-ai-team.sh", "linguist-generated"))
        self.assertTrue(has("scripts/init-ai-team.ps1", "linguist-generated"))
        self.assertTrue(has(".agents/plugins/claude-executor/*.py", "linguist-"))
        self.assertTrue(has("docs/**", "linguist-documentation"))


class GlamaAndDockerTests(unittest.TestCase):
    def test_glama_json_valid(self) -> None:
        path = REPO_ROOT / "glama.json"
        self.assertTrue(path.is_file(), "missing glama.json")
        data = json.loads(path.read_bytes().decode("utf-8"))
        self.assertEqual(
            data["$schema"], "https://glama.ai/mcp/schemas/server.json"
        )
        self.assertIsInstance(data.get("maintainers"), list)
        self.assertIn("risingsunabc-byte", data["maintainers"])

    def test_dockerfile_valid(self) -> None:
        path = REPO_ROOT / "Dockerfile"
        self.assertTrue(path.is_file(), "missing Dockerfile")
        text = _read_utf8(path)
        text.encode("ascii")
        self.assertNotIn("\t", text, "Dockerfile: tabs are not allowed")
        for needle in (
            "FROM python:3.12-slim",
            "PYTHONDONTWRITEBYTECODE=1",
            "PYTHONUNBUFFERED=1",
            "USER mcp",
            "mcp_server.py",
            "claude_runner.py",
            "agy_runner.py",
            'CMD ["python3", "-B", "/app/.agents/plugins/claude-executor/mcp_server.py"]',
        ):
            self.assertIn(needle, text, f"Dockerfile: missing {needle!r}")
        self.assertIn(
            'org.opencontainers.image.licenses="Apache-2.0"',
            text,
            "Dockerfile: license label must be Apache-2.0 (matches LICENSE)",
        )
        self.assertNotIn(
            'org.opencontainers.image.licenses="MIT"',
            text,
            "Dockerfile: MIT license label is not allowed (LICENSE is Apache-2.0)",
        )
        plugin_path = (
            REPO_ROOT / ".agents" / "plugins" / "claude-executor" / "plugin.json"
        )
        plugin_version = json.loads(plugin_path.read_bytes().decode("utf-8"))["version"]
        self.assertIn(
            f'org.opencontainers.image.version="{plugin_version}"',
            text,
            "Dockerfile: image version label must match plugin.json version",
        )
        self.assertNotIn("EXPOSE", text, "Dockerfile: EXPOSE is not allowed")

    def test_dockerignore_keeps_plugin_sources(self) -> None:
        path = REPO_ROOT / ".dockerignore"
        self.assertTrue(path.is_file(), "missing .dockerignore")
        lines = [
            line.strip()
            for line in _read_utf8(path).splitlines()
            if line.strip() and not line.strip().startswith("#")
        ]
        for entry in (
            ".git",
            "__pycache__",
            "**/__pycache__",
            "**/*.pyc",
            "**/*.pyo",
            ".agents/state",
            ".agents/agents",
            ".agents/skills",
        ):
            self.assertIn(entry, lines, f".dockerignore: missing {entry!r}")
        forbidden = {
            ".agents",
            ".agents/",
            ".agents/plugins",
            ".agents/plugins/",
            "LICENSE",
            "README.md",
        }
        for entry in lines:
            self.assertNotIn(
                entry, forbidden, f".dockerignore: must not ignore {entry!r}"
            )


class ZeroCustomAgentQuotaTests(unittest.TestCase):
    """Guard the v2.6.0 zero-4x-custom-agent architecture (antigravity-cli#1890)."""

    SKILLS = (
        (".agents/skills/fallback-execute/SKILL.md", "---\nname: fallback-execute\n"),
        (".agents/skills/fallback-verify/SKILL.md", "---\nname: fallback-verify\n"),
    )

    def test_no_custom_agent_definitions(self) -> None:
        agents_dir = REPO_ROOT / ".agents" / "agents"
        self.assertFalse(
            agents_dir.exists(),
            f"{agents_dir} must not exist (custom agents trigger 4x quota)",
        )

    def test_fallback_skills_are_ascii_frontmatter(self) -> None:
        for rel, prefix in self.SKILLS:
            path = REPO_ROOT / rel
            self.assertTrue(path.is_file(), f"missing {rel}")
            text = _read_utf8(path)
            text.encode("ascii")
            self.assertNotIn("\t", text, f"{rel}: tabs are not allowed")
            normalized = text.replace("\r\n", "\n")
            self.assertTrue(normalized.startswith(prefix), f"{rel}: invalid frontmatter")

    def test_rules_and_builder_stay_ascii(self) -> None:
        for rel in ("GEMINI.md", "scripts/build_installers.py"):
            path = REPO_ROOT / rel
            self.assertTrue(path.is_file(), f"missing {rel}")
            text = _read_utf8(path)
            text.encode("ascii")
            self.assertNotIn("\t", text, f"{rel}: tabs are not allowed")

    def test_gemini_rules_ban_define_subagent(self) -> None:
        text = _read_utf8(REPO_ROOT / "GEMINI.md")
        self.assertIn(
            "define_subagent",
            text,
            "GEMINI.md must forbid define_subagent custom subagent types",
        )



if __name__ == "__main__":
    unittest.main()
