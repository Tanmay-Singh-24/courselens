"""Guards for .mcp.json, the Playwright deny rule and the fake-mode app (Phase 7), offline.

These read the config files as JSON and check the promises the docs make: no token
in .mcp.json or its header helper, GitHub's token only from the Keychain helper,
GitHub read-only, Playwright pinned and isolated, its unsafe tool denied, and the
app Playwright tests against can't reach real Groq.
"""
import json
import os
import re
import subprocess

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HELPER = "scripts/github_mcp_headers.sh"


def read(path):
    with open(os.path.join(REPO_ROOT, path)) as f:
        return f.read()


SERVERS = json.loads(read(".mcp.json"))["mcpServers"]


def test_every_server_has_a_known_type():
    # Claude Code reads an entry with no type as stdio, so an http entry without one breaks.
    for name, entry in SERVERS.items():
        assert entry.get("type") in ("stdio", "http"), name


def test_no_token_is_written_in_config_or_helper():
    # GitHub token prefixes (classic, OAuth, fine-grained) and Groq's key prefix.
    for path in (".mcp.json", HELPER):
        assert not re.search(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_|gsk_", read(path)), path


def test_github_takes_its_token_from_the_keychain_helper():
    github = SERVERS["github"]
    assert github["headersHelper"] == f"sh {HELPER}"    # runs from the project folder
    assert "Authorization" not in github["headers"]    # the helper is its only source


def run_helper(tmp_path, fake_security):
    # The stand-in `security` is the only command on PATH: the real Keychain is unreachable.
    stub = tmp_path / "security"
    stub.write_text("#!/bin/sh\n" + fake_security + "\n")
    stub.chmod(0o755)
    return subprocess.run(["/bin/sh", os.path.join(REPO_ROOT, HELPER)],
                          env={"PATH": str(tmp_path)}, capture_output=True, text=True,
                          timeout=10)    # Claude Code's own limit for a helper


def test_helper_prints_one_bearer_header(tmp_path):
    result = run_helper(tmp_path, "echo fake-token-123")
    assert result.returncode == 0
    assert json.loads(result.stdout) == {"Authorization": "Bearer fake-token-123"}


def test_helper_fails_loudly_without_a_keychain_item(tmp_path):
    result = run_helper(tmp_path, "exit 44")    # what `security` returns for a missing item
    assert result.returncode == 1
    assert result.stdout == ""                    # no half-built header reaches GitHub
    assert "courselens-github-mcp" in result.stderr


def test_github_is_read_only():
    github = SERVERS["github"]
    assert github["url"] == "https://api.githubcopilot.com/mcp/"
    assert github["headers"]["X-MCP-Readonly"] == "true"     # write tools are never offered


def test_playwright_is_pinned_headless_and_isolated():
    args = SERVERS["playwright"]["args"]
    packages = [a for a in args if a.startswith("@playwright/mcp@")]
    assert len(packages) == 1, args
    assert re.fullmatch(r"@playwright/mcp@\d+\.\d+\.\d+", packages[0])    # not @latest
    assert "--headless" in args and "--isolated" in args


def test_playwright_unsafe_tool_is_denied():
    deny = json.loads(read(".claude/settings.json"))["permissions"]["deny"]
    assert "mcp__playwright__browser_run_code_unsafe" in deny


def test_servers_that_run_the_app_are_fake_only():
    assert SERVERS["courselens"]["env"]["FAKE_LLM"] == "1"
    [app] = json.loads(read(".claude/launch.json"))["configurations"]   # exactly one
    assert "FAKE_LLM=1" in app["runtimeArgs"]
    assert "GROQ_API_KEY=dummy_fake_llm_only" in app["runtimeArgs"]     # beats .env's key
