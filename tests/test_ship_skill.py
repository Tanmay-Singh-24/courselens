"""The /ship-feature skill's frontmatter: who can start it and what it pre-approves.

Offline: these read .claude/skills/ship-feature/SKILL.md and nothing else. The body
is instructions for Claude, so it isn't tested here; the reviewer reads it.
"""
import re
from pathlib import Path

import yaml  # PyYAML, installed with langchain-core and chromadb (requirements.txt)

ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / ".claude" / "skills" / "ship-feature"

# Bundled Claude Code skills that win over a project skill with the same name
# (code.claude.com/docs/en/skills, "Resolve skills that share a name").
RESERVED_NAMES = {"ship", "ship-local", "steward"}


def claude_md_checks():
    """The Lint, Compile and Tests commands, exactly as CLAUDE.md's Checks list them."""
    text = (ROOT / "CLAUDE.md").read_text()
    return [re.search(rf"^- {label}: `([^`]+)`", text, re.M).group(1)
            for label in ("Lint", "Compile", "Tests")]


def frontmatter():
    """The YAML between the first two `---` lines of SKILL.md."""
    return yaml.safe_load((SKILL_DIR / "SKILL.md").read_text().split("---", 2)[1])


def test_only_the_user_can_start_it():
    # It pushes and opens a PR, so Claude must never start it on its own.
    assert frontmatter()["disable-model-invocation"] is True


def test_its_name_is_not_reserved():
    # The command name is `name`, or the folder name when `name` is absent.
    assert frontmatter().get("name", SKILL_DIR.name) not in RESERVED_NAMES


def test_only_the_offline_checks_are_pre_approved():
    # Exact commands, no wildcard: `ruff check *` would also pre-approve `--fix`.
    # Nothing that pushes, opens a PR or spends Groq may skip the permission prompt.
    allowed = frontmatter()["allowed-tools"]
    rules = re.findall(r"\w+\([^)]*\)", allowed)  # each Tool(pattern) rule
    assert " ".join(rules) == allowed  # nothing left over that the regex missed
    assert rules == [f"Bash({command})" for command in claude_md_checks()]
