#!/bin/sh
# Look for key-shaped strings in what /ship-feature is about to ship.
# Prints only file names and commit hashes, never the matching line, so a key can't
# end up in the transcript. Exit 0: nothing found. Exit 1: something found.
# Exit 2: couldn't check. Run from the repo root, after `git fetch origin`.

# GitHub tokens (ghp_, gho_, ... and github_pat_), Groq keys (gsk_), and sk- keys
# (OpenAI, Anthropic). Each needs 20+ key characters after the prefix, so a pattern
# that only mentions a prefix, like this file or the tests, doesn't match. sk- must
# start a word, so kebab-case text like ask-the-reviewer-... doesn't match either.
PATTERN='gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}|gsk_[A-Za-z0-9]{20,}|(^|[^A-Za-z0-9])sk-[A-Za-z0-9_-]{20,}'

# Without origin/main, checks 3 and 4 would quietly check nothing, so refuse instead.
if ! git rev-parse --verify --quiet origin/main >/dev/null; then
    echo "find_keys: no origin/main here; run git fetch origin first" >&2
    exit 2
fi

found=0

# 1. Files in the working tree, new untracked files included (ignored ones aren't).
#    git grep exits 0 on a match, 1 on none, and more than 1 if git itself failed.
git grep --untracked -lIE "$PATTERN"
case $? in
    0) found=1 ;;
    1) ;;
    *) exit 2 ;;
esac

# 2. Files staged for the next commit, in case the staged copy differs from the tree.
#    `|| exit 2`: if git fails, stop rather than report "nothing found".
staged=$(git diff --cached --name-only -G"$PATTERN") || exit 2
[ -n "$staged" ] && echo "$staged" && found=1

# 3. Commits not yet on origin/main, even if a later commit removed the key again:
#    the push would still publish it.
history=$(git log origin/main..HEAD --format=%h --name-only -G"$PATTERN") || exit 2
[ -n "$history" ] && echo "$history" && found=1

# 4. The messages of those same commits: a key pasted into a commit message ships too.
#    -E makes --grep use the same extended regex; --format=%h prints only the hash.
messages=$(git log origin/main..HEAD -E --grep="$PATTERN" --format=%h) || exit 2
[ -n "$messages" ] && echo "$messages" && found=1

exit $found
