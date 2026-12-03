"""scripts/find_keys.sh: the key scan /ship-feature runs before it commits and pushes.

Offline. Each test builds a throwaway git repo in tmp_path, with a pretend
origin/main, and runs the real script in it. Fake keys are built at run time, so
this file holds no key-shaped string for the scan to find.
"""
import os
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "find_keys.sh"

# A key body long enough to match (the script wants 20+ characters).
BODY = "a" * 30

# Leave the user's own git config out (signing, hooks), and give commits an author.
GIT_ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
           "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}


def git(repo, *args):
    """Run one git command in the throwaway repo; fail the test if it fails."""
    subprocess.run(["git", *args], cwd=repo, env=GIT_ENV, check=True, capture_output=True)


def scan(repo):
    """Run the real script in `repo` the way the skill does."""
    return subprocess.run(["sh", str(SCRIPT)], cwd=repo, env=GIT_ENV,
                          capture_output=True, text=True, timeout=30)


@pytest.fixture
def repo(tmp_path):
    """A repo with one commit, and origin/main pointing at it (as after a fetch)."""
    git(tmp_path, "init", "-q")
    (tmp_path / "README.md").write_text("demo\n")
    git(tmp_path, "add", "README.md")
    git(tmp_path, "commit", "-q", "-m", "base")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    return tmp_path


def test_a_clean_repo_passes(repo):
    # A file that only mentions the pattern, like the script itself, is not a key.
    (repo / "pattern.py").write_text('PATTERN = r"gsk_[A-Za-z0-9]{20,}"\n')
    # Long kebab-case text after a word ending in "sk" is not an sk- key.
    (repo / "notes.md").write_text("ask-the-reviewer-before-committing-anything\n")
    result = scan(repo)
    assert (result.returncode, result.stdout) == (0, "")


# The last case has the key at the very start of the line.
@pytest.mark.parametrize("line", ["KEY = gsk_", "KEY = ghp_", "KEY = github_pat_",
                                  "KEY = sk-", "sk-"])
def test_an_untracked_key_is_named_but_never_printed(repo, line):
    (repo / "leak.txt").write_text(f"{line}{BODY}\n")
    result = scan(repo)
    assert result.returncode == 1
    assert "leak.txt" in result.stdout
    assert BODY not in result.stdout + result.stderr


def test_a_staged_key_is_found_after_the_file_is_cleaned(repo):
    # The staged copy has the key, the working tree no longer does.
    (repo / "leak.txt").write_text(f"KEY = gsk_{BODY}\n")
    git(repo, "add", "leak.txt")
    (repo / "leak.txt").write_text("KEY = removed\n")
    result = scan(repo)
    assert (result.returncode, result.stdout.strip()) == (1, "leak.txt")


def test_a_key_removed_by_a_later_commit_is_still_found(repo):
    # The push would publish both commits, so the first one still leaks the key.
    (repo / "leak.txt").write_text(f"KEY = ghp_{BODY}\n")
    git(repo, "add", "leak.txt")
    git(repo, "commit", "-q", "-m", "add key")
    (repo / "leak.txt").write_text("KEY = removed\n")
    git(repo, "commit", "-q", "-am", "remove key")
    result = scan(repo)
    assert result.returncode == 1
    assert "leak.txt" in result.stdout
    assert BODY not in result.stdout


@pytest.mark.parametrize("message", ["deploy key gsk_", "sk-"])
def test_a_key_in_a_commit_message_is_found_by_hash(repo, message):
    # The second case has the key at the very start of the message.
    git(repo, "commit", "-q", "--allow-empty", "-m", f"{message}{BODY}")
    result = scan(repo)
    head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=repo, env=GIT_ENV,
                          capture_output=True, text=True).stdout.strip()
    assert (result.returncode, result.stdout.strip()) == (1, head)  # its hash, nothing else
    assert BODY not in result.stdout + result.stderr


def test_a_broken_git_makes_it_refuse_instead_of_passing(repo):
    # A corrupt index makes git itself fail; "nothing found" would be a lie.
    (repo / ".git" / "index").write_bytes(b"not an index")
    assert scan(repo).returncode == 2


def test_without_origin_main_it_refuses_instead_of_passing(repo):
    git(repo, "update-ref", "-d", "refs/remotes/origin/main")
    result = scan(repo)
    assert result.returncode == 2
    assert "git fetch origin" in result.stderr
