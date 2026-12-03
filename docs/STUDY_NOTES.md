# Study notes — Claude Code setup

One section per phase. Each section: what it is, why, how it works (with file and
line pointers), a one-sentence interview answer, one thing that could go wrong, and
two self-check questions.

---

## Phase 0 — Baseline: how the app runs and what Groq costs

### 1. What it is
A read-only look at the repo before changing anything. It answers two questions:
how do tests and evals run today, and how many Groq calls and tokens does one
question, and one full eval run, use?

### 2. Why we added it
The free Groq tier is the scarcest resource in this project. Every later safeguard
(fake LLM, cache, quick eval, "full eval once only") is sized by these numbers.

### 3. How it works, step by step

**One question (`ask`)**
1. The browser posts to `/api/ask` → `api/main.py:122-144` calls `get_response`.
2. `get_response` (`backend/graph.py:275-301`) runs the LangGraph graph and adds up
   tokens across every LLM call with `get_usage_metadata_callback`
   (`graph.py:288-291`).
3. `rewrite_query` (`graph.py:136-147`) skips the LLM on the first turn: with one
   message there is nothing to resolve. Follow-up turns cost one extra call.
4. `retrieve` (`graph.py:156-176`) is local: fastembed + Chroma, no Groq.
5. `grade` (`graph.py:179-190`) is one Groq call.
6. `_route_after_grade` (`graph.py:220-226`): relevant → `generate` (one call);
   not relevant → `rewrite_retry` (one call) and back to retrieve, at most
   `MAX_RETRIEVAL_ATTEMPTS = 2` (`backend/config.py:111`); then `no_answer`
   (`graph.py:211-217`), which is canned text with no LLM call.

So a first-turn answerable question = **2 calls** (grade + generate). An
off-corpus question = **3 calls** (grade, retry, grade).

**One full eval run** (`python -m backend.evals.run_evals`)
1. `main()` defaults to `--grader both` (`backend/evals/run_evals.py:400, 408`),
   so all 29 gold questions run twice: grader on, then grader off.
2. Per question, `run()` (`run_evals.py:311-356`) calls `get_response` through
   `_answer` (line 327; the call itself is at line 307). Refusal cases stop there
   (lines 330-334).
3. The retrieval hit check is local (`run_evals.py:337-338`). The groundedness
   judge is one more Groq call per corpus question (`run_evals.py:293-302`).

| | per corpus question (23) | per refusal question (6) | total calls |
|---|---|---|---|
| grader ON | grade + generate + judge = 3 | grade + retry + grade = 3 | 87 |
| grader OFF | generate + judge = 2 | generate = 1 | 52 |
| **both** | | | **139** (worst case 191) |

**Tokens.** I ran the real retrieval for all 29 questions offline (dummy key, no
Groq) and measured the exact prompt text: context is 1,350–3,011 characters, about
700 input tokens per grade/generate/judge call (chars ÷ 4). Input for a full run is
about **97k tokens** (58.8k grader on, 37.9k grader off). `openai/gpt-oss-120b`
also spends output tokens on reasoning; live asks measured 1,546–2,437 tokens
against ~1,400 input, so output is roughly 65–500 tokens per call. Total for one
full run: **about 105k–165k tokens**. One ask: about **1.5k–2.5k tokens**.

**Tests today:** `pytest -q` (75 offline tests, dummy key) and
`ruff check backend frontend api tests`, the same gate CI runs
(`.github/workflows/ci.yml:33-40`).

### 4. Interview answer (one sentence)
"A full eval is 29 gold questions in two grader modes, about 139 Groq calls and
100k+ tokens, so I measured it offline first and treat it as a once-only budget
item, while one question costs 2 calls and about 2k tokens."

### 5. What could go wrong
The estimate could be off: chars ÷ 4 is approximate, and reasoning output varies.
Groq also caps tokens per minute (8K listed for this model), and the harness
doesn't pace itself, so a run can hit 429s. Handling: the harness already stops a
pass cleanly on `RateLimitError` and keeps progress (`run_evals.py:349-355`), and
we ask before any real run.

### 6. Self-check
**Q1. Why does the first question in a chat skip the rewrite call?**
<details><summary>Answer</summary>

`rewrite_query` checks `len(history) == 1` (`backend/graph.py:141`). With only one
message there is no "it" or "that" to resolve, so the question itself is the search
query and no LLM call is needed.
</details>

**Q2. An off-corpus question with the grader on makes 3 Groq calls. Why no
generate call?**
<details><summary>Answer</summary>

Grade says "not relevant" → `rewrite_retry` → grade says "not relevant" again →
attempts reached `MAX_RETRIEVAL_ATTEMPTS = 2` → `no_answer` returns fixed text
built from the library list, with no LLM call (`backend/graph.py:211-226`).
</details>

---

## Phase 1 — CLAUDE.md

### 1. What it is
`CLAUDE.md` is a plain Markdown file at the repo root that Claude Code reads into
its context at the start of every session. It holds the facts and rules Claude must
follow in this repo: what the app is, where things live, how to check work, and
what costs money.

### 2. Why we added it
Each phase runs in a fresh session, and a fresh session knows nothing about this
repo. Without the file I'd re-explain the layout, the test commands and the Groq
rules every time, and one forgotten rule could burn the daily quota.

### 3. How it works, step by step
1. **Loading.** At launch Claude Code reads `CLAUDE.md` from the working directory
   and every directory above it (official docs: code.claude.com/docs/en/memory). No
   frontmatter, just Markdown. The docs say to keep it under 200 lines; ours is
   under 60.
2. **What it says, by section** (`CLAUDE.md`; sections named, since lines shift):
   - top paragraph: what CourseLens is and where it's live
   - `## Layout`: one line per folder or key file
   - `## Checks`: the exact offline commands, the same three CI runs
   - `## Evals`: the full eval command, its cost, and "at most once"
   - `## Groq budget`: ask before any real call; what calls Groq and what doesn't
   - `## Rules`: explain-every-line, secrets, dependencies, live app, docs-first config
   - `## Setup build`: the per-phase routine and the study-notes format
3. **Ignore entries.** `.dockerignore` (the "Claude Code setup and dev tooling"
   block) lists `.claude/`, `.mcp.json`, `mcp_server/`, `.llm_cache/` (Phase 2
   added `scripts/`). `.gitignore:26` lists `.llm_cache/`. `CLAUDE.md`
   itself was already kept out of the image by the `*.md` line in `.dockerignore`.
4. **Why the live app can't change.** The image only gets what the `Dockerfile`
   copies (`Dockerfile:24, 32-38`: requirements, `backend/`, `api/`, `web/`,
   `chroma_store/`, `media_store/`). None of the new files are in those paths.

### 4. Interview answer (one sentence)
"CLAUDE.md is the project's standing instructions for Claude Code, covering the
layout, the exact check commands and the Groq budget rules, loaded automatically
every session and kept short so it actually gets followed."

### 5. What could go wrong
It goes stale. For example, it says `--quick` and `FAKE_LLM` aren't built yet, and
that stops being true in Phases 3 and 4. A stale or contradictory line is worse than
none, because Claude may follow the wrong one. Handling: every phase that adds a
command updates `CLAUDE.md`, and each phase's check re-runs every command it lists.

### 6. Self-check
**Q1. Why does CLAUDE.md say `venv/bin/python -m pytest -q` instead of just
`pytest -q`?**
<details><summary>Answer</summary>

Claude Code's shell doesn't activate the virtual environment. Calling the venv's own
Python runs the tests with the packages installed for this project, not whatever
`pytest` happens to be on the PATH.
</details>

**Q2. The Dockerfile never copies `.claude/`. Why add it to `.dockerignore`
anyway?**
<details><summary>Answer</summary>

Two reasons. `.dockerignore` decides what is sent to Docker as build context, so it
keeps dev files out of the build entirely. It's also a safety net: if someone later
writes `COPY . .`, dev config and caches still won't end up in the live image.
</details>

---

## Phase 2 — After-edit hook (ruff + pytest)

### 1. What it is
A hook is a shell command Claude Code runs automatically at a fixed point. Ours
runs right after Claude edits or writes a Python file: it lints that file and runs
the offline test suite, and if either fails, Claude sees the failure.

### 2. Why we added it
Claude used to find out it broke something only when someone remembered to run the
tests. Now every `.py` edit is checked within about two seconds, so mistakes get
fixed while the change is still fresh. It's the same gate CI runs, moved to the
moment of the edit.

### 3. How it works, step by step
1. **Wiring** (`.claude/settings.json`): under `hooks` → `PostToolUse`, the matcher
   `"Edit|Write"` picks the two file-editing tools. The command is
   `"$CLAUDE_PROJECT_DIR"/scripts/after_edit.sh`, with a 120-second timeout and a
   status message shown while it runs. (Format checked against
   code.claude.com/docs/en/hooks.)
2. **Input.** Claude Code passes the tool call as JSON on stdin. The edited file
   is `tool_input.file_path`, always an absolute path.
3. **The script** (`scripts/after_edit.sh`):
   - line 6: move to the repo root so `venv/` paths work
   - line 9: `jq` pulls the file path out of the JSON
   - lines 12-15: skip anything that isn't a `.py` file inside this repo (exit 0)
   - line 18: dummy Groq key, so the hook can never spend real quota
   - line 19: unset the Phase 3 dev flags, so the tests always check default behaviour
   - lines 21-25: `ruff check` on just the edited file; on failure, print the
     last 40 lines to stderr and exit 2
   - lines 28-32: the full `pytest -q` suite; on failure, the same
4. **Exit codes** (from the docs): for PostToolUse, exit 2 means "show stderr to
   Claude; the tool already ran". Exit 0 shows Claude nothing. The hook can't undo
   the edit, it can only report.

### 4. Interview answer (one sentence)
"A PostToolUse hook runs ruff on the edited file and the offline pytest suite after
every Python edit Claude makes, and exits 2 on failure so the error goes straight
back to Claude to fix, which is the CI gate moved to the moment of the edit."

### 5. What could go wrong
During a change that spans several files, the tests can fail halfway through simply
because the change isn't finished, so Claude sees "failures" it already expects.
That's acceptable: PostToolUse can't block, it only reports, and the final edit's
run shows the real state. The other risk is the hook not loading at all (see
below), which looks exactly like "everything passed". Handling: the first `.py`
edit in a new session should show the hook's status message.

### 6. Self-check
**Q1. Why does the script exit 2 on failure and not 1?**
<details><summary>Answer</summary>

For PostToolUse, Claude Code only shows Claude the hook's stderr when the exit code
is 2. Exit 1 counts as a non-blocking hook error: the user sees a notice, but Claude
doesn't get the ruff or pytest output, so it couldn't fix anything.
</details>

**Q2. Why lint only the edited file, but run the whole test suite?**
<details><summary>Answer</summary>

A lint error lives in the file that was changed, so checking one file is enough and
fast. A behaviour change can break a test anywhere: changing
`seconds_to_timestamp` in `backend/config.py` broke a test in
`tests/test_config_and_store.py`. The suite takes about a second, so running all of
it is cheap.
</details>

---

## Phase 3 — Groq safeguards (FAKE_LLM, LLM_CACHE, QUOTA_GUARD)

### 1. What it is
Three switches, read from environment variables, that change how the app talks to
Groq during development only. `FAKE_LLM=1` swaps Groq for canned replies,
`LLM_CACHE=1` replays saved replies for identical requests, and `QUOTA_GUARD=1`
gives up quickly with a plain message when Groq says "too many requests" (429).

### 2. Why we added it
Groq's free tier is the scarcest thing in this project. Testing the workflow (hooks,
MCP server, `/ship`) must cost nothing, re-running the same eval must not pay twice,
and when the quota runs out a dev run should say so in one sentence instead of
backing off for minutes.

### 3. How it works, step by step
1. **Flags** (`backend/config.py:119-131`): each is `os.environ.get(NAME, "0") == "1"`,
   the same pattern as the existing `ENABLE_*` flags. Unset means off, and Render never
   sets them.
2. **One place picks the model** (`backend/graph.py:42-60`, `make_llm`):
   - `FAKE_LLM` (line 45): return `FakeLLM()`, no Groq client at all.
   - `QUOTA_GUARD` (line 49): `ChatGroq(..., max_retries=0)`, because the SDK
     silently retries twice and that would multiply with our retries.
   - `LLM_CACHE` (line 54): wrap the real model in `CachedLLM`.
   - No flags: `ChatGroq(model=TEXT_MODEL, temperature=0)`, the exact line that was
     there before. `backend/dev_llm.py` is imported only inside the `if`s, so the
     live app never loads it.
   Every LLM step uses `graph.llm`: rewrite, grade, retry, generate, the eval judge
   (`run_evals.py:298`) and Course Map concepts (`concept_map.py:31-33`). So this one
   choice covers all of them.
3. **FakeLLM** (`backend/dev_llm.py:18-43`): `invoke()` looks at the system prompt
   to see which step is calling, and replies in the format that step parses: grader
   JSON, judge JSON, a concept array, the question itself for rewrites, and for
   generate it echoes the top retrieved chunk with its citation label (line 39). So
   citations, the grader route and the whole graph run for real; only the words are
   fake.
4. **CachedLLM** (`dev_llm.py:46-75`): `cache_key` hashes the model name, its params
   (temperature, max_tokens, reasoning_effort) and every message with sha256. If
   `.llm_cache/<key>.json` exists (line 68), return it; otherwise call Groq and save
   the reply. Changing any of those is a miss. That fixes the old eval cache's flaw:
   it ignored the model. **Proof that a hit never touches the network**
   (`tests/test_dev_safeguards.py:131-152`): a real `ChatGroq` gets a fake HTTP layer
   (`httpx.MockTransport`) that records every request it is asked to send. The first
   call sends one `POST /openai/v1/chat/completions`; the identical repeat sends none.
   A one-off demo through the real flag (`LLM_CACHE=1` → `make_llm()`) printed
   "network requests sent: 1" then "0"; with `LLM_CACHE=0` it printed 1 then 1.
5. **QUOTA_GUARD** (`backend/retry.py:55-59`): inside `call_with_retry`, a
   `RateLimitError` on attempt index 2 (the third try) is re-raised as a new
   `RateLimitError` with the message "Groq quota hit, try again later". It keeps the
   same type, so the eval harness's graceful stop (`run_evals.py:349`) and
   `errors.friendly_message` still recognise it. Other errors keep the normal 5
   attempts. Whisper's SDK retries are also turned off in guard mode
   (`ingest/audio.py:46`).
6. **FAKE_LLM blocks what it can't fake** (`ingest/audio.py:38`, `ingest/pdf.py:50`):
   Whisper and vision raise a clear `RuntimeError` instead of calling Groq. A PDF still
   ingests its text, because figure captioning is best-effort. So `FAKE_LLM=1` means
   zero Groq calls, full stop.
7. **Tests** (`tests/test_dev_safeguards.py`, 21 tests): each fake reply goes through
   the real parser of its step, the whole graph runs with FakeLLM, the cache hits
   (with zero network requests), misses and survives a restart, the guard stops after
   exactly 3 calls, and with no
   flags `make_llm()` equals the old `ChatGroq` in all 22 settings.

### 4. Interview answer (one sentence)
"I added three dev-only environment flags: a prompt-aware fake LLM so workflow tests
cost zero tokens, a cache keyed on model, params and exact messages so repeat runs
are free, and a quota guard that stops after two 429 retries with a plain message,
all behind one `make_llm()` factory that returns the exact production model when no
flag is set."

### 5. What could go wrong
FakeLLM recognises steps by phrases in their prompts ("relevance grader", "JSON
array"...). If someone rewords a prompt, the fake falls through to a generic reply.
Handling: each fake test feeds the real prompt constant to the fake and the reply to
the real parser, so rewording a prompt fails a test, and the after-edit hook shows it
at once. A second risk: under `FAKE_LLM`, opening the Course Map for a *new* source
would save fake concepts into the committed `media_store/concept_cache.json`. Check
`git diff` before committing after any fake run.

### 6. Self-check
**Q1. With no flags set, how do we know the live app's model didn't change?**
<details><summary>Answer</summary>

`test_no_flags_builds_the_same_groq_model` builds a `ChatGroq` with the exact old
line and compares all 22 settings with what `make_llm()` returns. We also checked that
with no flags `backend.dev_llm` is never imported. (Bonus: that test first failed
because `ChatGroq` stores `temperature=0` as `1e-08`. The hook caught my wrong
assumption, not a bug in the app.)
</details>

**Q2. Why re-raise a `RateLimitError` in guard mode instead of a new exception
class?**
<details><summary>Answer</summary>

Existing code already handles `RateLimitError`: the eval harness stops a pass
gracefully and keeps partial results (`run_evals.py:349`), and `friendly_message`
turns it into a user sentence. A new class would slip past those handlers and crash
the harness. Same type, clearer message.
</details>

---

## Phase 4 — Quick eval (`--quick`) and the `/eval` skill

### 1. What it is
`run_evals --quick` runs 6 of the 29 gold questions with the grader on and compares
the numbers with the last full run in `results.md`, without writing anything. The
`/eval [quick|fake|full]` skill is a written procedure that tells Claude how to run
each mode, what it costs, and when to ask the user first.

### 2. Why we added it
A full eval is about 139 Groq calls, a once-only budget item. A change to retrieval
or a prompt still needs a quality check, so `--quick` gives one for 18 calls, and
`FAKE_LLM=1 --quick` checks the wiring for free. The skill makes "state the cost, wait
for a yes" part of the procedure itself, and Phase 8's `/ship` can call it.

### 3. How it works, step by step
1. **Which questions** (`backend/evals/run_evals.py:54`): `QUICK_IDS` picks two audio
   questions (A1, D3), slide text (C1), a figure (C4), an obvious refusal (OOC1) and a
   near-miss refusal (OOC4: A* sounds like the graph lecture but isn't in it).
   `test_quick_ids_exist_and_cover_every_kind` (`tests/test_eval_harness.py:109`)
   fails if an ID is renamed or a kind goes missing.
2. **Flags** (`main`, `run_evals.py:402-419`): `--quick` and `--full` sit in an
   argparse mutually exclusive group, so passing both is a usage error. `--quick` with
   `--grader` or `--no-cache` is refused (line 414) instead of silently ignored.
   No flag still means the old full run.
3. **No cache at all** (`_cached`, line 275): `cache=None` means nothing is read and
   `.cache.json` is never written. That matters because the old cache key is only
   mode + question: a cached answer would hide the very code change we're checking.
   `run()` (line 311) uses `_cached` for both the answer and the judge, and
   `only_ids` (line 321) skips the other questions.
4. **Before vs After** (`quick`, line 359): `_baseline` (line 217) reads the
   grader-ON column of `results.md`'s metric table. `_compare` (line 239) prints
   Metric | Before | After | Change and marks any metric that went down as DROP.
   Both use one `METRICS` list (line 167), the same one `_markdown` writes from, so
   the writer and the reader can't drift apart.
5. **Exit codes** (`quick`): 2 if a Groq rate limit stopped the run (partial numbers
   aren't worth comparing), else 1 if anything dropped, else 0. A script or `/ship`
   can act on the number without reading the text.
6. **FAKE_LLM** (lines 364, 422, 439): a fake run prints the "wiring check only"
   banner, never flags drops, and never touches `.cache.json` or `results.md`, in
   quick or full mode. Canned answers can't be mistaken for real results.
7. **The skill** (`.claude/skills/eval/SKILL.md`): the folder name gives the command
   `/eval`, and `$ARGUMENTS` carries the mode. With no
   `disable-model-invocation`, Claude can also run it on its own when the
   `description` matches. The body has a cost table; quick and full need a clear yes
   in chat; it explains the exit codes and never edits `gold.jsonl` or `results.md`.
   (Format checked against code.claude.com/docs/en/skills.)

### 4. Interview answer (one sentence)
"I added a 6-question quick eval that compares against the last full run's baseline
without touching the cache or results file, exits 0, 1 or 2 so automation can act on
it, and wrapped it in an `/eval` skill that states the Groq cost and waits for approval
before spending anything real."

### 5. What could go wrong
`--quick` compares a 4-question subset with a 23-question average. While the baseline
is 100% this is clean: any miss is a real regression for that question. If the
baseline ever drops below 100%, a quick run could show a "drop" or a "gain" just
because it picked easier or harder questions. With only 4 corpus questions, one miss
moves a metric by 25 points. Handling: the per-question ✓/✗ lines show which
question failed, and the skill says to name the question, not just the percentage.

### 6. Self-check
**Q1. Why does `--quick` skip `.cache.json` when the full run uses it?**
<details><summary>Answer</summary>

The cache key is mode + question (`_ck`, `run_evals.py:271`), not the code or the
prompt. After a change, a cached answer would come from the old code, so the quick
run would "pass" without testing the change. The full run keeps the cache so it can
resume after a rate-limit stop.
</details>

**Q2. Under `FAKE_LLM=1`, refusal accuracy reads 0%. Why isn't that flagged as a
drop?**
<details><summary>Answer</summary>

FakeLLM's grader always answers "relevant", so off-corpus questions get answered
instead of refused. That's a property of the fake, not a regression. Flagging it would
make every fake run exit 1, and a `/ship` dry run would stop for nothing. So fake runs
call `_compare(..., flag_drops=False)` and print a banner that the numbers mean nothing
(`test_quick_fake_run_exits_0_and_writes_nothing`, `tests/test_eval_harness.py:179`).
</details>

---

## Phase 5 — Read-only reviewer subagent

### 1. What it is
A subagent is a separate Claude with its own instructions and its own short tool
list. The main session hands it a task and gets a report back. Ours, `reviewer`,
reviews the uncommitted diff against the CLAUDE.md rules and ends with
`VERDICT: FIX FIRST` or `OK TO COMMIT`. It can't change anything: it has no edit
tools, and a hook blocks every Bash command except one read-only git command.

### 2. Why we added it
A second look before every commit, at zero Groq cost, that checks this project's own
rules (Groq calls go through `make_llm()`, no keys, nothing from `chroma_store/`, a
test for new behaviour), not just generic style. It must be read-only so a review
can never change what it is reviewing, and so Phase 8's `/ship` can run it without
anyone watching.

### 3. How it works, step by step
1. **The agent file** (`.claude/agents/reviewer.md`; format checked against
   code.claude.com/docs/en/sub-agents):
   - line 4, `tools: Read, Grep, Glob, Bash`: no Edit, Write or NotebookEdit, so it
     can't edit files, and no `Agent`, so it can't start subagents of its own.
   - line 5, `model: inherit`: it runs on the session's model.
   - lines 6-13: a PreToolUse hook with matcher `Bash`, so the guard runs before every
     Bash command the reviewer tries. It applies only while this subagent runs.
   - lines 16-23 say what Bash may do. Section 1 (line 28) finds the change, section 2
     (line 38) has the nine checks, and section 3 (line 77) is the fixed report shape.
     Lines 54-57: report a secret's file, line and kind, never its value.
   - Custom subagents get the CLAUDE.md files but not the conversation, so the task
     prompt must say what to review.
2. **Why keep Bash, and why a hook** (code.claude.com/docs/en/sub-agents). Without
   Bash it can't run `git diff`, so it can't see the change. But nothing else limits
   Bash for a subagent:
   - the docs' own code-reviewer example can change files through Bash;
   - a `disallowedTools` entry like `Bash(git push *)` removes the whole Bash tool;
   - `permissionMode` is ignored when the main session runs in auto, acceptEdits or
     bypassPermissions mode, and we run auto.
   So a hook is the one thing that limits what Bash can do.
3. **Hook wiring** (lines 11-13; code.claude.com/docs/en/hooks): exec form. `command`
   is the venv's Python and `args` is the guard script. With `args`, Claude Code fills
   in `${CLAUDE_PROJECT_DIR}` and runs it with no shell. A PreToolUse hook that exits 2
   blocks the call, and its stderr is the reason the reviewer sees. Any other non-zero
   exit code, or a hook that can't start, is a non-blocking error, so the command runs.
   `onFailure: block` (Claude Code v2.1.295+) blocks in those cases too: fail closed.
4. **The guard** (`scripts/reviewer_guard.py`):
   - line 15: only `git diff`, `log`, `show`, `status`, `grep` and `ls-files`.
   - line 22, `SAFE_CHARS`: an allowlist. A command may contain only letters, digits,
     spaces, quotes and `- _ . / : = @ ~ , + %`. Everything else is blocked:
     `; & | < > $`, backtick and newline (chain, redirect, substitute), `{ }` (brace
     expansion), `( )` (zsh's `=(cmd)`), globs and `\`.
   - line 27 and `is_unsafe_option` (lines 37-43): `--output` makes git write a file,
     `--ext-diff` runs an external program, and `git grep -O` opens the matches in a
     program. git accepts `--op` as short for `--open-files-in-pager` and `-nO` as
     `-n -O`, so the guard blocks any word starting with `--op` and any single-dash
     word containing `O`. `git diff`, `log` and `show` reject shortened options like
     `--outp=` (checked on git 2.54.0), so the exact `--output` prefix is enough there.
   - `is_allowed` (lines 46-56): the allowlist, then `shlex.split` (unbalanced quotes
     block), then the first word must be `git`, the second an allowed subcommand, and
     no word may be an unsafe option.
   - `main` (lines 59-69): reads the JSON on stdin. Any error while reading or
     checking exits 2. Allowed exits 0. Otherwise it prints the reason and exits 2.
5. **Why an allowlist: the reviewer found a hole in its own guard.** The first version
   listed the dangerous characters (`; & | < > $`, backtick, newline). During live
   check 3 the reviewer pointed out that `git diff --{output=out.txt,stat}` contains
   none of them, and zsh, the shell the Bash tool uses, expands it to
   `--output=out.txt --stat`. I proved it: the guard allowed it, and git wrote a
   338-byte file. `git status =(touch x)` was a second hole: zsh's `=(…)` ran `touch`.
   Listing what is safe, not what is dangerous, also blocks the tricks nobody has
   thought of yet.
6. **Search.** This Claude Code build has no Grep or Glob tools (the reviewer got
   "No such tool available"), so the guard also allows `git grep` and `git ls-files`.
7. **Tests** (`tests/test_reviewer_guard.py`, 44 tests): 11 allowed reads (line 20),
   27 blocked writes and tricks, including both zsh holes (line 34), 4 tests that run
   the script the way Claude Code does, with JSON on stdin and the exit code checked
   (lines 85-103), and 2 tests on the agent file's YAML (lines 111-124). The YAML tests
   can't prove that Claude Code honours those fields. The live checks do.
8. **When Claude Code reads these files.** A brand-new `.claude/agents/` folder wasn't
   visible in the session that created it: three tries, one after a 60 s wait, all
   said "Agent type 'reviewer' not found". The next session listed it at startup.
   Also, the agent's instructions and CLAUDE.md are read when the session starts.
   After I edited them, the reviewer in the same session still had the old text. The
   guard script runs fresh on every call, so guard fixes took effect at once.

### 4. Interview answer (one sentence)
"I added a read-only reviewer subagent that checks each diff against the project's
own rules before a commit, and since nothing else can limit a subagent's Bash, a
PreToolUse hook allows only one read-only git command built from an allowlist of
plain characters, with `onFailure: block` so a crashed guard blocks rather than
lets the command through."

### 5. What could go wrong
The hook lives in the agent file's frontmatter, and the docs say a project subagent's
frontmatter hooks run only if this exact folder is trusted (trusting a parent folder
isn't enough). If it isn't trusted, the hook is skipped silently, with only a
debug-log entry, and the reviewer gets unrestricted Bash while everything looks
normal. Handling: live check 1 is the proof that it runs here: `touch` was blocked
with the guard's own message, and the file doesn't exist. Re-run that probe after
cloning into a new folder. A second trap: check 2 (rename the guard away) passed for
the wrong reason. Python exits 2 when it can't open a script, and 2 means "block", so
that check said nothing about `onFailure`. A stub guard that crashes with exit 1 did
test it.

### 6. Self-check
**Q1. Why not just leave Bash out of `tools`?**
<details><summary>Answer</summary>

Without Bash the reviewer can't run `git diff` or `git status`, so it can't see what
changed. Read shows a file, not what changed in it since the last commit. And Claude
Code has no other way to allow only some Bash commands for a subagent: a
`disallowedTools` pattern removes all of Bash, and `permissionMode` is ignored in
auto mode. So we keep Bash and guard it with a hook.
</details>

**Q2. What happens if `venv/bin/python` is missing, for example on a fresh clone?**
<details><summary>Answer</summary>

The hook can't start. By default that is a non-blocking error, so the Bash command
would run unguarded. `onFailure: block` turns it into a block, so the reviewer just
can't use Bash until the venv exists. The `onFailure` path was proved live with a stub
guard that crashes with exit 1: "failed; blocking because onFailure is "block"". The
missing interpreter itself wasn't tested.
</details>

---

## Phase 6 — CourseLens MCP server

### 1. What it is
MCP (Model Context Protocol) is a standard way for an AI app to call tools that live
in a separate process. `mcp_server/server.py` is a small MCP server that gives Claude
Code three tools over this repo's course library: `library` (what's in it), `search`
(the chunks retrieval returns for a query, with distances) and `ask` (the whole
question graph, fake model only). Claude Code starts it from `.mcp.json` and sees the
tools as `mcp__courselens__library`, `mcp__courselens__search` and
`mcp__courselens__ask`.

### 2. Why we added it
To see what retrieval returns for a question, Claude used to write a throwaway Python
snippet every time. Now it's one typed tool call. `search` shows the raw top-k chunks,
the thing that decides answer quality, at zero Groq. `ask` runs the whole graph for
free under `FAKE_LLM`, which Phase 8's `/ship` dry runs need. It's also a concrete
answer to "have you built an MCP server?"

### 3. How it works, step by step
1. **The SDK.** `requirements-dev.txt` pins `mcp==2.3.0`, the official Python SDK
   (v2 API: `MCPServer`, `server.py:14`). It's dev-only: the image installs
   `requirements.txt` alone (`Dockerfile:24-25`), and `.dockerignore` already lists
   `mcp_server/` and `.mcp.json`. CI installs both files (`ci.yml:31`) so the new tests
   run there.
2. **`.mcp.json`** (format checked against code.claude.com/docs/en/mcp): under
   `mcpServers`, the `courselens` entry is `type: stdio`, `command: venv/bin/python`,
   `args: ["-m", "mcp_server.server"]`, `env: {"FAKE_LLM": "1"}`. Claude Code starts
   that process and sends JSON-RPC messages over its stdin and stdout. `env` sets
   `FAKE_LLM` for the server process only, never for Claude Code or the web app.
3. **Tools.** `@server.tool()` turns a type-hinted function into a tool. The hints
   become its JSON schema (`query: str, k: int = TOP_K` → `query` required, `k`
   defaults to 5) and the docstring becomes the description Claude reads.
   - `library` (`server.py:30-44`): sources, chunk counts and types. The same loop as
     `api/main.py`'s `library()`, copied so the live app's code isn't touched.
   - `search` (`server.py:47-60`): `similarity_search_with_score` on the demo, the
     query `graph.retrieve` runs when no browser id is given (`graph.py:158`, via
     `store.similarity_search`), plus the distance (lower = closer). `k` is clamped
     to 1-10 (line 54); an empty query is refused (line 53).
   - `ask` (`server.py:63-81`): line 68 refuses unless `FAKE_LLM` is set. That's the
     same value, read once at import (`config.py:123`), that `make_llm` used to pick
     `FakeLLM` (`graph.py:45`), so if the check passes, the model is fake. Each call
     gets a fresh thread (line 74).
4. **`ToolError` vs a crash.** Raising `ToolError` is an expected failure: Claude gets
   `is_error: true` and my message. Any other exception counts as a crash: Claude sees
   only "Error executing tool X", and the traceback goes to the server's log.
5. **stdout belongs to the protocol.** Over stdio, every line on stdout must be a
   JSON-RPC message. While it serves, the SDK points the process's stdout at stderr
   and keeps a private copy for its own messages, so a stray `print` inside a tool
   misses the wire. What runs before that is the risk: importing the backend
   (fastembed, Chroma, LangChain). `test_server_prints_nothing_to_stdout` starts the
   server with stdin already closed, so it imports everything, serves nothing and
   exits, and asserts its stdout is empty.
6. **Sync tools.** The SDK runs a plain `def` tool in a worker thread
   (`anyio.to_thread.run_sync`), so a slow search doesn't block the message loop.
7. **Tests** (`tests/test_mcp_server.py`, 11 tests). Nine talk to the server in-process
   through the SDK's own `Client(S.server)`, with a stub store or a stub
   `get_response`: tool list and schema, library counts, labels and rounding, the `k`
   clamp, the empty query, the `ask` refusal (its stub fails the test if the graph is
   reached), the `ask` reply shape, a blank question, and a fresh thread per call.
   Two start the real process: one calls `ask` over stdio with `FAKE_LLM=1` and a
   dummy key, the way `.mcp.json` does (line 150), and one checks stdout (line 160).
8. **When Claude Code sees it.** The session that created `.mcp.json` didn't load it
   (a ToolSearch for "courselens" found nothing), the same as the new agent in Phase 5.
   A project-scoped server also needs a one-time approval in an interactive session.
   `claude mcp reset-project-choices` undoes that choice. The next session in this
   folder loaded it by itself ("still connecting", then connected) with no approval
   prompt, so any earlier choice is stored outside the repo. All three tools then
   worked live, with zero Groq.
9. **The reviewer caught a false claim.** My first stdio test said it proved "nothing
   but protocol messages reaches stdout". The reviewer pointed out that the SDK's
   client logs a line that isn't JSON and carries on, so the tool call still passes. Its
   suggested fix, a `message_handler` that collects those errors, didn't work either.
   A probe server that printed `stray banner` first: the client logged "Failed to parse
   JSONRPC message", but the handler got nothing (the line arrives while the client is
   still connecting). So the stdout test reads the process's stdout directly. The same
   probe through it: `stdout=b'stray banner\n'`, while the real server gives `b''`.

### 4. Interview answer (one sentence)
"I wrote a small stdio MCP server that exposes my RAG app's library and raw retrieval
to Claude Code as typed tools, so the agent can check what retrieval returns for any
question at zero API cost, and the one tool that runs the full LLM graph refuses to
run unless the server started with a fake model."

### 5. What could go wrong
Something prints to stdout while the server starts up: a stray `print`, or a library
banner at import. The client then reads a line that isn't JSON-RPC. The Python SDK's
client logs it and carries on, so tool calls still look fine. How Claude Code's own
client reacts isn't documented, and the failure would show up far from its cause.
Handling: `test_server_prints_nothing_to_stdout` fails on any byte of startup stdout.
A second, easier one: a fresh clone without `pip install -r requirements-dev.txt`
fails with `ModuleNotFoundError: mcp`, the server shows as failed in `/mcp`, and pytest
can't collect the test file.

### 6. Self-check
**Q1. `.mcp.json` already sets `FAKE_LLM=1`. Why check it again inside `ask`?**
<details><summary>Answer</summary>

Config can be bypassed: someone starts `venv/bin/python -m mcp_server.server` by hand,
or edits `.mcp.json`. The check in code keeps "this tool can never spend Groq" true
whatever starts the server. `test_ask_refuses_without_fake_llm` proves the graph is
never reached when the flag is off.
</details>

**Q2. Why does `search` return distances when the app never uses them?**
<details><summary>Answer</summary>

Retrieval has no relevance floor. It always returns the top k, even for an off-corpus
question (see `_cited_sources` in `backend/graph.py`). The distance shows how close the
best chunk really is. In the live check, "What is a priority queue?" got a
graph-algorithms lecture at distance 1.184. That's a near miss the grader has to catch,
and exactly what you'd look at when tuning retrieval.
</details>

---

## Phase 7 — GitHub MCP + Playwright MCP

### 1. What it is
Two ready-made MCP servers added next to `courselens` in `.mcp.json`. `github` is
GitHub's own hosted server: Claude Code calls it over HTTPS to read this repo's code,
commits, issues, pull requests and Actions runs, read-only. `playwright` is
Microsoft's browser server: Claude Code starts it with `npx`, and it drives a headless
Chrome (open a page, read it, type, click, take a screenshot). Tools show up as
`mcp__github__…` and `mcp__playwright__…`.

### 2. Why we added it
Phase 8's `/ship` needs to see the outside world. CI results live on GitHub, and the
only way to know the web UI still works is to use it. Without these, Claude shells out
to `gh` and parses text, or can't check the UI at all. With them, "did CI pass?" and
"does asking a question still render a cited answer?" are typed tool calls. Neither
spends Groq: GitHub is a different API, and Playwright points at the fake-mode app.

### 3. How it works, step by step
1. **The GitHub entry** (`.mcp.json:11-19`) is `type: http` with a `url`, not a
   command, because GitHub runs the server. Claude Code would read an entry without
   `type` as stdio, so `test_every_server_has_a_known_type` (`tests/test_mcp_config.py:25`)
   checks it.
2. **The token never touches the repo or the environment.** `"headersHelper": "sh
   scripts/github_mcp_headers.sh"` (line 18) is a command Claude Code runs on every
   connect, from the project folder. The script reads the Keychain item with `security
   find-generic-password -s courselens-github-mcp -w` (`scripts/github_mcp_headers.sh:9`)
   and prints `{"Authorization": "Bearer …"}` (line 16). Claude Code merges that into
   the static headers. A missing or empty item exits `1` with a message on stderr and
   prints nothing (lines 10-13), so no half-built header goes to GitHub.
   The first version used `"Bearer ${GITHUB_PERSONAL_ACCESS_TOKEN}"` with an `export`
   in `~/.zshrc`. That fails in the desktop app: it passed `PATH` from the shell but
   not other exports such as `ZSH` (the follow-up checked the running processes). A
   helper couldn't read that variable either: Claude Code removes credential-named
   variables from a project helper's environment, and its docs say to read from a
   credential store. The helper only runs once this exact folder is trusted. Tests: line 31 fails on anything shaped like a
   GitHub or Groq key in `.mcp.json` or the script; line 37 makes the helper the only
   source of `Authorization`; lines 53 and 59 run the script against a stand-in
   `security` (never the real Keychain) and check the header, then the failure.
3. **Read-only twice over.** The token is fine-grained: this one repo, read-only
   permissions. Separately, `X-MCP-Readonly: true` (line 15) makes the server leave out
   every write tool, so Claude never even sees `create_pull_request`. Checked live: the
   server offers 29 tools, every one marked `readOnlyHint: true`, and Claude Code lists
   28. The one it leaves out, `ui_get`, is marked `_meta.ui.visibility: ["app"]`: it
   feeds MCP Apps UIs, not the model.
   `X-MCP-Toolsets` (line 16) limits it to context, repos, issues, pull_requests and
   actions. Fewer tools means less of Claude's context spent on tool descriptions.
4. **The Playwright entry** (`.mcp.json:20-31`): `npx -y @playwright/mcp@0.0.86`.
   `-y` skips npx's "install?" prompt. The version is pinned, so a new release can't
   change behaviour under us (`test_playwright_is_pinned_headless_and_isolated`, line
   72). `--browser chrome` uses the installed Chrome, so there's no browser download.
   `--headless` means no window. `--isolated` keeps the profile in memory: no cookies
   or logins survive between sessions. `--output-dir` sends snapshots and unnamed
   screenshots to `.playwright-mcp/`, which is in `.gitignore` and `.dockerignore`.
5. **The deny rule** (`.claude/settings.json:3`). `browser_run_code_unsafe` runs
   arbitrary Playwright code in the server's Node process; Playwright's own docs call
   it RCE-equivalent. The server still offers it (25 tools in the probe), but Claude
   Code leaves denied tools out of what Claude is given: a live session listed 24
   Playwright tools, and ToolSearch couldn't find this one, so a call can't even be
   attempted (inferred from the count; the rule wasn't switched off to confirm). Deny
   rules use the `mcp__<server>__<tool>` name; the exact tool name came from the real
   0.0.86 server's tool list, so the rule can't silently match nothing. Line 80 of the test keeps the
   rule from being dropped.
6. **A fake-mode app to test against** (`.claude/launch.json`). `courselens-fake` runs
   `env FAKE_LLM=1 GROQ_API_KEY=dummy_fake_llm_only venv/bin/uvicorn api.main:app
   --port 8000`. `load_dotenv` doesn't override variables that are already set
   (`backend/config.py:37`), so the dummy key wins over `.env`, and `FAKE_LLM` makes
   every model call fake. Typing a question through Playwright gave a `[FAKE_LLM]`
   answer with "0 tokens" in the trace. `test_servers_that_run_the_app_are_fake_only`
   (line 85) fails if either argument is removed, or if `courselens` loses its
   `FAKE_LLM`. Fake mode isn't side-effect free, though: a PDF's text still ingests, and
   a Course Map over a new source writes fake concepts to
   `media_store/concept_cache.json`, a committed file. Don't commit those.
7. **Where files land.** Playwright may only write inside the workspace (the repo).
   An unnamed screenshot goes to `.playwright-mcp/`, but a named one resolves against
   the repo root, so `shot.png` would sit next to `README.md`. `../x.png` is refused
   ("outside allowed roots"). Hence the `CLAUDE.md` rule: leave screenshots unnamed,
   or put them under `.playwright-mcp/`.
8. **What the image gets:** nothing. `.mcp.json`, `.claude/`, `tests/` and
   `.playwright-mcp/` are all in `.dockerignore`, and nothing in `requirements.txt`,
   the `Dockerfile` or `render.yaml` changed. `npx` caches its package in `~/.npm`,
   outside the repo.

### 4. Interview answer (one sentence)
"I wired GitHub's hosted MCP server and Playwright's MCP server into the project
config so the agent can read CI and PRs and click through the real UI. GitHub is
read-only with a repo-scoped token read from the macOS Keychain at connect time, and
Playwright is pinned, isolated and pointed at a fake-model copy of the app by
default, so neither writes to GitHub and UI checks spend no LLM quota."

### 5. What could go wrong
The helper never runs. Claude Code runs a project `headersHelper` only after this
exact folder's trust dialog is accepted (a parent folder's trust doesn't count).
Until then it connects with the static headers alone (mcp.md, "Trust a folder before
its headersHelper runs"), GitHub sees no token, and `github` shows as failed. Signs:
`github` fails in `/mcp`, but `sh scripts/github_mcp_headers.sh >/dev/null` exits `0`
in a terminal. Handling: open the session in this folder and accept the trust dialog.
A second one: the PAT expires (fine-grained tokens have an end date). Weeks later
GitHub answers `401`, Claude Code re-runs the helper and retries once, then reports
"rejected the credential from its headersHelper" (both in mcp.md and errors.md). Fix:
replace the Keychain item (`delete-generic-password`, then `add-generic-password`) and
reconnect from `/mcp`.

### 6. Self-check
**Q1. The token is already read-only. Why also send `X-MCP-Readonly: true`?**
<details><summary>Answer</summary>

They protect different things. The token limits what GitHub will allow. The header
limits what Claude is shown: without it, the server lists write tools like
`create_pull_request`, Claude may try them, and each try fails with a permission error
mid-task. It also covers the day someone swaps in a broader token, such as the `gh`
login token, which can write to every repo. `test_github_is_read_only` fails if the
header is set to anything but `"true"`.
</details>

**Q2. The Playwright tests pass, but a teammate's Claude saves `before.png` and it
shows up in `git status`. Why, and what's the fix?**
<details><summary>Answer</summary>

`--output-dir` only applies to files Playwright names itself. An explicit filename
resolves against the workspace root, the repo, so `before.png` lands next to
`README.md`, which isn't ignored. The probe showed it: `phase7_fake_answer.png`
appeared in the repo root. The fix is the `CLAUDE.md` rule: leave screenshots
unnamed, or name them `.playwright-mcp/before.png`, which is gitignored.
</details>

---

## Phase 8 — `/ship-feature` skill + `docs/CLAUDE_WORKFLOW.md`

### 1. What it is
`/ship-feature` is a project skill: a written procedure that takes a finished change
through the offline checks, a free eval or UI check when the change needs one, the
`reviewer` subagent and a key scan (`scripts/find_keys.sh`). Then it commits the change on
a branch and, after a yes in chat, pushes the branch and opens a pull request.
`/ship-feature dry-run` runs every check with no branch, commit, push or PR.
`docs/CLAUDE_WORKFLOW.md` is the one-page map of the whole setup: what loads, the path
from an idea to the live app, the Groq cost of each step, and what stops each mistake.

### 2. Why we added it
Phases 2–7 built the pieces (hook, safeguards, `/eval`, reviewer, MCP servers). Without
one procedure that runs them in order, every ship depends on remembering each step, and
the review or the key check is the easy one to skip. The skill fixes the order and turns
the risky step, publishing to a public repo, into a question you answer. It stops at the
PR because in this repo a merge into `main` is the deploy.

### 3. How it works, step by step
1. **The name** (folder `.claude/skills/ship-feature/`). The command name is the folder
   name. `ship` was the plan, but the skills docs say the bundled `/ship`, `ship-local`
   and `/steward` win over a project skill of the same name, and Claude Code doesn't load
   ours at all. `test_its_name_is_not_reserved` (`tests/test_ship_skill.py:36`) keeps
   it that way.
2. **Only you can start it** (`SKILL.md:4`, `disable-model-invocation: true`). Claude
   doesn't see the description, and the Skill tool refuses the call. Checked live: a
   Skill-tool call came back "cannot be used with Skill tool due to
   disable-model-invocation". `test_only_the_user_can_start_it` (line 31).
3. **Pre-approved: only the three checks** (`SKILL.md:5`). `allowed-tools` lets ruff,
   `py_compile` and pytest run without a permission prompt for that turn, word for word
   as `CLAUDE.md` writes them. A wildcard like `ruff check *` would also pre-approve
   `ruff check --fix`, which edits files. `allowed-tools` grants and never restricts, so
   `git push` and `gh` keep their permission prompt on top of the chat question.
   `test_only_the_offline_checks_are_pre_approved` (line 41) reads the commands
   from `CLAUDE.md`, so the two can't drift.
4. **What ships** (section 1, line 17): the branch's commits not on `origin/main` plus
   uncommitted changes. `git status --short -uall` lists each new file, not just its
   folder. `chroma_store/`, `media_store/`, `.env` and stray files (probes, screenshots)
   are left out, and the report says so.
5. **Checks** (sections 2–4, lines 30–56): the three offline checks; `/eval fake`
   only if retrieval, prompts, the grader, the model path or the harness changed;
   Playwright on `courselens-fake` only if `web/` or `api/` changed; the `reviewer` on
   the uncommitted changes and `origin/main...HEAD`, stopping on `FIX FIRST`.
6. **Keys** (section 5, line 57; `scripts/find_keys.sh`). One pattern (line 11): GitHub,
   Groq and `sk-` keys, each with 20+ key characters, so a regex that only mentions a
   prefix doesn't match, and `sk-` must start a word, so `ask-the-reviewer-…` doesn't
   either. Four scans: `git grep --untracked -lIE` for the working tree with new files
   (line 23), `git diff --cached --name-only -G` for staged copies (line 32), `git log
   origin/main..HEAD --name-only -G` for unpushed commits (line 37), and `git log -E
   --grep` for their messages (line 42). The history scan matters because a key added in
   one commit and deleted in the next is still published by the push. All four print
   names or hashes, never the line. The script fails closed: no
   `origin/main` (line 14) or a git error gives exit 2, never a quiet "nothing found".
   `tests/test_find_keys.py` runs the real script in throwaway repos, with fake keys built
   at run time so the test file itself holds none. **The dry run ends here** (line 66).
7. **Branch and commit** (section 6, line 68). On `main`, `git switch -c <branch>`
   takes uncommitted work and local commits along, then `git branch -f main origin/main`
   points local `main` back at GitHub's. Nothing is lost, because the commits are on the
   branch, and a squash merge later can't leave local `main` diverged. Files are staged by
   name, never `git add -A` (it would sweep in `chroma_store/`), and the scan runs again
   on what's staged before the commit.
8. **Push, PR, CI** (sections 7–8, lines 79 and 94). `gh pr view` first, so a second
   run knows it's updating an open PR. It shows the commits, `git diff --stat` and the PR
   text, asks once, then runs `git push -u origin <branch>` and `gh pr create`. The
   `github` MCP server stays read-only: `git` and `gh` do the writing, and MCP reads CI
   once. It never merges, pushes `main` or force-pushes (line 109). You click Merge,
   and that push to `main` makes Render redeploy (`render.yaml:11-13`).

### 4. Interview answer (one sentence)
"I wrote a `/ship-feature` skill that only a human can start: it runs lint, compile and
tests, a free fake-model eval or headless UI check when relevant, a read-only reviewer
subagent and a tested key scan over the tree, the index and unpushed history, then
commits on a branch and asks before pushing and opening the PR, and stops there because
in this repo a merge to `main` is the deploy."

### 5. What could go wrong
"Never merges" is an instruction, not a lock. `gh` is logged in with a token that can
merge, so a Claude that ignored the skill could run `gh pr merge` and deploy. What stands
in the way today is the instruction, the permission prompt on `gh`, and you reading the
command before you approve it. `docs/CLAUDE_WORKFLOW.md` section 4 says so instead of
calling it a lock. A deny rule for `gh pr merge` would be a speed bump (`gh api` can merge
too); a narrower token for `gh` would be a real lock.

### 6. Self-check
**Q1. Why can't the skill be called `/ship`, and how would you notice?**
<details><summary>Answer</summary>

The desktop app bundles `/ship` (and `ship-local`, `/steward`), and the skills docs say a
bundled skill with a reserved name wins: Claude Code doesn't load the project skill at
all. You'd notice because typing `/ship` runs the app's own procedure, not ours. The
folder is `ship-feature`, and `test_its_name_is_not_reserved` fails if the folder or a
`name:` field is set to a reserved name.
</details>

**Q2. The working tree is clean. Why does `find_keys.sh` also scan `git log
origin/main..HEAD`?**
<details><summary>Answer</summary>

A push sends every commit, not just the final files. If one commit added a key and the
next deleted it, the tree and the net diff look clean, but the key is in the first commit
on GitHub, where a public repo shows it to anyone. `git log -G` matches lines added or
removed in each commit, so it names that commit and the file.
`test_a_key_removed_by_a_later_commit_is_still_found` fails without that line (checked by
deleting it).
</details>

## Phase 9 — Private uploads per browser (the real feature, shipped end to end)

### 1. What it is
Every browser now has its own private library on top of the shared demo. Upload a PDF
or a lecture on your laptop and only that browser sees it: in the library list, in
answers and citations, in the Course Map and in refusals. A friend's laptop still sees
the 5 demo sources and nothing else. There is no login: the server gives each browser a
random id in a cookie, and that id is the key to its uploads.

### 2. Why we added it
A real bug. You uploaded your resume on the live site and then saw it in the library
on a friend's laptop. Before this phase, `backend/store.py` had one Chroma collection
that every upload went into and every visitor read from. Two more leaks came with it:
`/media/concept_cache.json` served the concepts and source names of everyone's uploads,
and the duplicate check told a second visitor "already in your library" for a file
someone else had uploaded. (The resume itself was gone already: Render's disk resets on
every deploy, and it was never in git.)

### 3. How it works, step by step
1. **The cookie** (`api/main.py:48-71`). `library_id()` reads the `cl_library` cookie.
   If it is missing, or isn't exactly 32 lowercase hex characters (line 49, what
   `uuid4().hex` produces), the server makes a new `uuid.uuid4().hex` (line 65): 122
   random bits, so it can't be guessed. `set_cookie` (line 69) marks it `HttpOnly` (page
   scripts can't read it), `SameSite=Lax`, a one-year `Max-Age`, and `Secure` when the
   browser used https. Render ends HTTPS at its proxy, and uvicorn trusts proxy headers
   only from 127.0.0.1 by default, so the app sees plain http; line 68 reads the proxy's
   `X-Forwarded-Proto` header instead. Every endpoint that reads or writes the library
   takes the id with `Depends(library_id)` (lines 108, 123, 149, 168, 204, 225).
   `/api/health` doesn't, so Render's health check gets no cookie.
2. **One gate for every read** (`backend/store.py:80-88`). There are two collections:
   `courselens` (the demo, `config.py:46`) and `uploads` (`config.py:47`).
   `_readable(library_id)` returns what a caller may read as (collection, filter)
   pairs: the whole demo with no filter, and `uploads` with `{"library_id": id}` (line
   87). Every read goes through it: `similarity_search` (128), `has_documents` (139),
   `doc_hash_exists` (145, which joins its `doc_hash` condition with the caller's
   filter in `_and_where`, line 91), `get_all` (158) and `list_sources` (169). Chroma's
   equality filter never matches a chunk without that field, so an untagged chunk
   can't leak either.
3. **Writes are tagged** (`add_chunks`, line 108). With an id, each chunk gets
   `library_id` in its metadata (line 114) and goes to `uploads` (line 122). Without
   one, it goes to the demo, which is how `run_evals --ingest` rebuilds it. The checks
   are `is None`, not truthiness: a bad id like `""` lands in `uploads` where no
   browser can read it, never in the demo that everyone reads
   (`test_a_bad_id_never_writes_into_the_shared_demo`).
4. **Merging two searches** (lines 128-136). Each collection returns its k nearest
   chunks with their distance. Both use the same embedder and Chroma's default L2
   distance (the demo's index says `space: l2`), so the distances compare directly:
   concatenate, sort, keep k. With no id there is one collection, so the result is
   exactly the old `vectorstore.similarity_search` (checked: 29/29 gold questions).
5. **Reads never create anything** (`_find_uploads`, line 70). A visitor who only reads
   adds no collection; `uploads` appears with the first upload.
6. **The graph** (`backend/graph.py`). `get_response(..., library_id)` (line 275) puts
   the id in the run config next to `thread_id` (line 286). The `retrieve` and
   `no_answer` nodes take a `config` parameter, and LangGraph passes it in;
   `_library_id(config)` (line 150) reads it. The browser picks its own `thread_id`, so
   line 285 prefixes it with the library id: a conversation, which holds text from
   private uploads, is only found again by its own browser.
7. **Media files** (`backend/config.py:134`, `backend/ingest/dispatch.py:25`). An
   upload's audio and figures go to `media_store/uploads/<sha256 of id, 32 chars>/`.
   The folder name shows up in citation URLs, so it is a hash: a shared link can't be
   turned back into the cookie. `/media` (`api/main.py:237-255`) resolves the path
   first (so `../` and symlinks are judged by where they really point), then serves
   only the demo's `audio/` and `figures/` (line 250) or the caller's own uploads
   folder (line 253). Everything else is a 404, including `concept_cache.json`.
8. **The Course Map** (`backend/concept_map.py:52, 135`) builds over the same readable
   chunks. The concept cache stays one server-side file keyed by content hash, which
   no URL serves.
9. **Why one shared `uploads` collection, not one per browser.** The first version gave
   each browser its own `lib_<id>` collection: isolation by construction. The
   reviewer asked about memory, so we measured on a copy of the store: each queried
   collection kept its index in memory, about 4 MB per browser, never released (+500 MB
   at 100 browsers; Render's plan has 512 MB). Chroma's LRU cache setting made no
   difference in 1.5.9 (+517 MB). One filtered collection stayed flat (+139 MB at 100,
   nearly all of it the first load). The cost is that isolation now depends on a
   filter, which is why every read is forced through `_readable`.
10. **Tests** (`tests/test_private_library.py`, 21 tests). A throwaway Chroma folder and
    a 4-number keyword embedder make distances predictable, so the search test (line 91)
    can put Alice's chunk nearest to Bob's query and check that Bob still doesn't get
    it. Two `TestClient`s are two browsers with separate cookie jars (line 195). The
    `..` case calls `M.media` directly (line 276), because an HTTP client tidies `../`
    away before sending. One test (line 144) runs a real PDF and an audio file through
    dispatch and the ingestors, with only the model calls stubbed, and checks where the
    files land. We broke each guard on purpose (19 of them, one at a time), and a test
    failed every time.

### 4. Interview answer (one sentence)
"Visitors could see each other's uploads because the app had one shared vector
collection, so I gave each browser a random id in an HttpOnly cookie, tagged every
uploaded chunk with it, and sent every read through one function that combines the
shared demo with only that id's chunks; I chose a filtered shared collection over a
collection per user after measuring about 4 MB of RAM per collection on a 512 MB host."

### 5. What could go wrong
The cookie is the only key. Anyone with access to the same browser profile sees the
library, and clearing cookies loses access for good: the uploads stay on the server,
unreachable, until Render's next restart wipes them. There is no "delete my upload"
button yet. And isolation now rests on one rule in code: every read goes through
`_readable`. A future function that opens the `uploads` collection directly
(`vectorstore._client.get_collection("uploads")`) would skip the filter, and only a
test for that new path would catch it.

### 6. Self-check
**Q1. Why is the uploads media folder named by a hash of the library id instead of the
id itself?**
<details><summary>Answer</summary>

The folder name appears in every citation URL the browser gets (`/media/uploads/<folder>/
audio/…`), and URLs get copied, shared and screenshotted. The id is the cookie value
that opens the library, so if it were in the URL, sharing one citation link would hand
over the whole library. A SHA-256 hash can be computed from the id (that's how `/media`
checks ownership) but not reversed. `test_the_library_id_is_never_in_a_media_url`
fails if `upload_folder` returns the id.
</details>

**Q2. Why does `library_id()` look at `X-Forwarded-Proto` before deciding on the Secure
flag, and what breaks if it always set `Secure=True`?**
<details><summary>Answer</summary>

Render terminates HTTPS at its proxy and forwards plain http. Uvicorn only trusts proxy
headers from `FORWARDED_ALLOW_IPS`, which defaults to 127.0.0.1 (checked in uvicorn
0.49.0), so `request.url.scheme` is always `http` on Render; the proxy's
header says what the browser used. If `Secure` were always on, a browser on plain http
(the test client, or a local run on another hostname) would never send the cookie back,
get a new id on every request, and lose its uploads immediately.
`test_a_new_browser_gets_a_random_httponly_cookie_once` checks the plain-http case, and
`test_the_cookie_is_secure_behind_an_https_proxy` checks the Render case.
</details>

## Final — Cheat sheet and interview prep

### 1. What it is
Two short documents built from everything above:
- **`docs/CHEAT_SHEET.md`:** one page to glance at. It covers the app in four lines,
  every command with its Groq cost, each phase's piece in one line, the numbers to
  remember, locks versus instructions, and the Never list.
- **`docs/INTERVIEW_PREP.md`:** a summary of the app and the setup, resume bullets (a
  long and a short set), and 14 interview questions. Each answer is drawn from this
  repo and ends with a "Show:" line naming the files to open.

### 2. Why we added it
These notes run to about 1,000 lines, grouped by phase, while interviews ask by topic:
"how do you evaluate it?", "tell me about a bug". The two new docs regroup the same
facts by the question you'll hear, at a length you can reread in ten minutes. They add
no new facts; they point back here for the why.

### 3. How it works, step by step
1. **Sources:** every number is copied from where it was recorded, and an estimate is
   called one. The sources:
   - **Eval:** the numbers come from `backend/evals/results.md`, and the gold-set
     breakdown from the README.
   - **`docs/SETUP_PROGRESS.md`:** the Phase 0 costs come from "Baseline", the memory
     numbers from "Decisions", and the 19 guards from "Phase 9 follow-up".
   - **Tests:** the count is today's `pytest -q` (210).

   The full eval's 139 calls is Phase 0's estimate: the harness prints no total. The
   first draft called it measured, and the review caught that.
2. **Pointers by name, not line:** the answers name functions (`_readable`, `make_llm`,
   `_is_refusal`, `grade`), not line numbers. Phase 9's 87b35e8 shifted 20 line pointers
   in these notes, and a resume prep doc shouldn't rot the same way. Each name was
   grepped in the code before it was written.
3. **The cheat sheet** (`docs/CHEAT_SHEET.md:20-34`) puts each command next to its Groq
   calls, so "is this free?" is answered where you look up the command. Its phase table
   (`docs/CHEAT_SHEET.md:36-49`) is one line per phase.
4. **Honesty rules carried over:** the grader is the only agentic part, and ingest
   routing is said to be plain code (`docs/INTERVIEW_PREP.md:97-105`). Both metric
   artifacts are told as findings (`docs/INTERVIEW_PREP.md:118-131`). "Never merge" is
   called an instruction, not a lock, and only the GitHub MCP server is called
   read-only, since `gh` pushes and could merge (`docs/INTERVIEW_PREP.md:191-203`). The
   weak spots get their own answer (`docs/INTERVIEW_PREP.md:251-265`).
5. **Resume bullets** (`docs/INTERVIEW_PREP.md:41-83`): each has a number you can
   explain and a story behind it in the Q&A, so a follow-up question leads somewhere.

### 4. Interview answer (one sentence)
"I kept a phase-by-phase study log while building the setup, then condensed it into a
one-page cheat sheet and a Q&A doc where every number traces back to a measured result,
or a marked estimate, in the repo, so I can defend each claim on my resume with a file
to open."

### 5. What could go wrong
The numbers go stale. A new full eval rewrites `results.md`, a new test changes the
count, a new phase changes the table, and the cheat sheet would still say 96% and 210.
A stale number on a resume is worse than a missing one, because an interviewer can
check it against the repo. Handling: each number's source is listed, so
updating means re-reading one file. When `results.md` or the test count changes, update
both docs in the same PR.

### 6. Self-check
**Q1. Why do the interview answers name functions instead of giving file:line
pointers like the rest of these notes?**
<details><summary>Answer</summary>

Line numbers move whenever code above them changes: Phase 9's first commit shifted 20
pointers in these notes, and fixing them took a follow-up PR. A function name survives
edits around it and still leads straight to the code with a search. These notes keep
line pointers because they explain code line by line; the prep docs only need to tell
you which file to open.
</details>

**Q2. An interviewer says "your eval shows 100%, so it's perfect?" What do you
answer, using this repo?**
<details><summary>Answer</summary>

No. The gold set is 23 corpus questions and 6 off-corpus ones over a small, clean demo
library, so 100% means "no regressions on these questions", a floor rather than a
benchmark (README, "Current numbers"). Groundedness with the grader on is 96%, and the
one miss (D2) is real: the answer explained chaining beyond what the lecture says. Two
earlier results were scorer artifacts: the README's ablation section tells the first
(a 0%→100% claim), and the Phase 9 full eval found the second (a 50% refusal score).
</details>
