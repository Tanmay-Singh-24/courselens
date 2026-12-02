"""PreToolUse guard for the read-only `reviewer` subagent (.claude/agents/reviewer.md).

Claude Code runs this before every Bash command the reviewer tries, with the tool
call as JSON on stdin. Exit 0 lets the command run. Exit 2 blocks it, and the
stderr text is the reason the reviewer sees. The agent file also sets
`onFailure: block`, so if this script crashes or can't start, the command is
blocked too.
"""
import json
import shlex
import string
import sys

# The only git subcommands the reviewer needs. Each one only reads.
ALLOWED_SUBCOMMANDS = {"diff", "log", "show", "status", "grep", "ls-files"}

# The only characters a command may contain. Anything not listed is blocked, so a
# shell trick we didn't think of is blocked too. Left out on purpose:
# ; & | < > $ ` and newlines (chain, redirect or substitute a command), { } (brace
# expansion: --{output=f,stat} becomes --output=f --stat), ( ) (zsh's =(cmd) runs
# cmd), * ? [ ] ^ (globs) and \ (escapes).
SAFE_CHARS = set(string.ascii_letters + string.digits + " -_./:=@~,+%'\"")

# Long options that write a file (--output=FILE), run an external diff program
# (--ext-diff), or run a program on the matches (git grep --open-files-in-pager,
# which git also accepts shortened, down to --op).
UNSAFE_LONG_OPTIONS = ("--output", "--ext-diff", "--op")

REASON = (
    "Blocked: the reviewer is read-only. Bash may run one git diff, log, show, "
    "status, grep or ls-files command, written with only letters, digits, spaces, "
    "quotes and - _ . / : = @ ~ , + %, and without --output, --ext-diff or "
    "grep -O. Read files with the Read tool instead."
)


def is_unsafe_option(word: str) -> bool:
    """True for a git option that writes a file or runs another program."""
    if word.startswith(UNSAFE_LONG_OPTIONS):
        return True
    # git grep -O<pager> also runs a program, even bundled with other short
    # options (-nO). A short-option word starts with exactly one dash.
    return word.startswith("-") and not word.startswith("--") and "O" in word


def is_allowed(command: str) -> bool:
    """True only for one read-only git command and nothing else."""
    if any(ch not in SAFE_CHARS for ch in command):
        return False
    try:
        words = shlex.split(command)
    except ValueError:  # unbalanced quotes: we can't tell what would run
        return False
    if len(words) < 2 or words[0] != "git" or words[1] not in ALLOWED_SUBCOMMANDS:
        return False
    return not any(is_unsafe_option(word) for word in words[2:])


def main() -> int:
    try:
        command = json.load(sys.stdin)["tool_input"]["command"]
        allowed = is_allowed(command)
    except Exception:  # input we can't read or check: block rather than guess
        print("Blocked: the reviewer guard could not read the command.", file=sys.stderr)
        return 2
    if allowed:
        return 0
    print(REASON, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
