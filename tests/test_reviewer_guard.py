"""The read-only `reviewer` subagent: its Bash guard and its agent file.

Offline. `is_allowed` is a pure function. The script tests run the guard the way
Claude Code does: the tool call goes in as JSON on stdin, and the exit code decides.
"""
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml  # PyYAML, installed with langchain-core and chromadb (requirements.txt)

from scripts import reviewer_guard as G

ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / "scripts" / "reviewer_guard.py"
AGENT = ROOT / ".claude" / "agents" / "reviewer.md"

READS = [
    "git status",
    "git status --short",
    "git diff",
    "git diff --cached",
    "git diff --stat main...HEAD",
    'git diff -- "backend/graph.py"',
    "git log --oneline -5",
    "git show HEAD:backend/graph.py",
    "git grep -n make_llm",
    'git grep -n "def make_llm" -- backend',
    "git ls-files backend",
]

WRITES_OR_TRICKS = [
    "touch probe.txt",                 # not git at all
    "rm -rf backend",
    "git commit -m x",                 # git, but a subcommand that writes
    "git checkout -- backend/graph.py",
    "git -C /tmp diff",                # options before the subcommand
    "git diff > out.txt",              # redirect
    "git diff | head",                 # pipe
    "git status; rm x",                # second command
    "git status && rm x",
    "git log $(rm x)",                 # command substitution
    "git log `rm x`",
    "git status\nrm x",                # newline starts a second command
    "git diff --output=out.txt",       # git itself writes the file
    "git diff --output out.txt",
    "git diff --ext-diff",             # runs an external diff program
    "GIT_EXTERNAL_DIFF=x git diff",    # env prefix: first word isn't git
    'git diff "unclosed',              # unparseable quoting
    "git",
    "",
    "git diff --{output=out.txt,stat}",  # brace expansion: --output=out.txt --stat
    "git diff --{ext-diff,stat}",
    "git status =(touch x)",           # zsh process substitution runs touch
    "git diff *(e:'touch x':)",        # zsh glob qualifier runs code
    "git grep -O make_llm",            # opens the matches in a pager program
    "git grep -nOvim make_llm",        # the same, bundled with -n
    "git grep --open-files-in-pager=vim make_llm",
    "git grep --op=vim make_llm",      # git accepts the shortened option
]


@pytest.mark.parametrize("command", READS)
def test_read_only_git_commands_are_allowed(command):
    assert G.is_allowed(command)


@pytest.mark.parametrize("command", WRITES_OR_TRICKS)
def test_everything_else_is_blocked(command):
    assert not G.is_allowed(command)


def run_guard(stdin_text):
    return subprocess.run(
        [sys.executable, str(GUARD)], input=stdin_text, capture_output=True, text=True
    )


def bash_call(command):
    return json.dumps({"tool_name": "Bash", "tool_input": {"command": command}})


def test_script_exits_0_for_a_git_read():
    result = run_guard(bash_call("git status"))
    assert result.returncode == 0
    assert result.stderr == ""


def test_script_exits_2_with_a_reason_for_a_write():
    result = run_guard(bash_call("touch probe.txt"))
    assert result.returncode == 2
    assert "read-only" in result.stderr


def test_script_blocks_input_it_cannot_read():
    assert run_guard("not json").returncode == 2


def test_script_blocks_a_command_that_is_not_text():
    stdin_text = json.dumps({"tool_name": "Bash", "tool_input": {"command": 5}})
    assert run_guard(stdin_text).returncode == 2


def agent_frontmatter():
    """The YAML between the first two `---` lines of the agent file."""
    return yaml.safe_load(AGENT.read_text().split("---", 2)[1])


def test_agent_has_only_read_tools_and_bash():
    tools = {t.strip() for t in agent_frontmatter()["tools"].split(",")}
    # No Edit/Write/NotebookEdit (no file edits) and no Agent (no nested subagents).
    assert tools == {"Read", "Grep", "Glob", "Bash"}


def test_agent_guards_bash_and_fails_closed():
    meta = agent_frontmatter()
    assert meta["name"] == "reviewer"
    [entry] = meta["hooks"]["PreToolUse"]  # unpacking also asserts exactly one
    assert entry["matcher"] == "Bash"
    [hook] = entry["hooks"]  # exactly one hook
    assert hook["args"] == ["${CLAUDE_PROJECT_DIR}/scripts/reviewer_guard.py"]
    assert hook["onFailure"] == "block"
