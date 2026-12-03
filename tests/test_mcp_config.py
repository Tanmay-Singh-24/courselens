"""Guards for .mcp.json, the Playwright deny rule and the fake-mode app (Phase 7), offline.

These read the config files as JSON and check the promises the docs make: no token
in .mcp.json, GitHub read-only, Playwright pinned and isolated, its unsafe tool denied,
and the app Playwright tests against can't reach real Groq.
"""
import json
import os
import re

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def read(path):
    with open(os.path.join(REPO_ROOT, path)) as f:
        return f.read()


SERVERS = json.loads(read(".mcp.json"))["mcpServers"]


def test_every_server_has_a_known_type():
    # Claude Code reads an entry with no type as stdio, so an http entry without one breaks.
    for name, entry in SERVERS.items():
        assert entry.get("type") in ("stdio", "http"), name


def test_no_token_is_written_in_mcp_json():
    # GitHub token prefixes (classic, OAuth, fine-grained) and Groq's key prefix.
    assert not re.search(r"gh[pousr]_[A-Za-z0-9]{20,}|github_pat_|gsk_", read(".mcp.json"))


def test_github_takes_its_token_from_the_shell():
    headers = SERVERS["github"]["headers"]
    assert headers["Authorization"] == "Bearer ${GITHUB_PERSONAL_ACCESS_TOKEN}"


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
