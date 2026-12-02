#!/usr/bin/env bash
# PostToolUse hook (wired in .claude/settings.json). After Claude edits a Python
# file in this repo, lint that file and run the offline tests. On a failure, print
# the problems to stderr and exit 2: Claude Code then shows them to Claude.

cd "$CLAUDE_PROJECT_DIR" || exit 0

# Claude Code sends the tool call as JSON on stdin; take the edited file's path.
file=$(jq -r '.tool_input.file_path // empty')

# Only Python files inside this repo; anything else is none of our business.
case "$file" in
  "$CLAUDE_PROJECT_DIR"/*.py) ;;
  *) exit 0 ;;
esac

# A dummy key, like CI: tests are offline, and this hook can never spend real Groq quota.
export GROQ_API_KEY=dummy_hook_key
unset FAKE_LLM LLM_CACHE QUOTA_GUARD   # tests check default behaviour; dev flags mustn't leak in

if ! out=$(venv/bin/ruff check "$file" 2>&1); then
  echo "ruff failed on $file:" >&2
  echo "$out" | tail -40 >&2
  exit 2
fi

# --disable-warnings keeps the 40 lines Claude sees on the failures, not on library warnings.
if ! out=$(venv/bin/python -m pytest -q --disable-warnings 2>&1); then
  echo "pytest failed after editing $file:" >&2
  echo "$out" | tail -40 >&2
  exit 2
fi
