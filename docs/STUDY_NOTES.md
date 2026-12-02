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
1. The browser posts to `/api/ask` → `api/main.py:90-112` calls `get_response`.
2. `get_response` (`backend/graph.py:247-269`) runs the LangGraph graph and adds up
   tokens across every LLM call with `get_usage_metadata_callback`
   (`graph.py:256-259`).
3. `rewrite_query` (`graph.py:114-125`) skips the LLM on the first turn: with one
   message there is nothing to resolve. Follow-up turns cost one extra call.
4. `retrieve` (`graph.py:128-148`) is local: fastembed + Chroma, no Groq.
5. `grade` (`graph.py:151-162`) is one Groq call.
6. `_route_after_grade` (`graph.py:192-198`): relevant → `generate` (one call);
   not relevant → `rewrite_retry` (one call) and back to retrieve, at most
   `MAX_RETRIEVAL_ATTEMPTS = 2` (`backend/config.py:107`); then `no_answer`
   (`graph.py:183-189`), which is canned text with no LLM call.

So a first-turn answerable question = **2 calls** (grade + generate). An
off-corpus question = **3 calls** (grade, retry, grade).

**One full eval run** (`python -m backend.evals.run_evals`)
1. `main()` defaults to `--grader both` (`backend/evals/run_evals.py:308, 319`),
   so all 29 gold questions run twice: grader on, then grader off.
2. Per question, `run()` (`run_evals.py:233-286`) calls `get_response` (line 250).
   Refusal cases stop there (lines 256-260).
3. The retrieval hit check is local (`run_evals.py:263-264`). The groundedness
   judge is one more Groq call per corpus question (`run_evals.py:221-230`).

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
pass cleanly on `RateLimitError` and keeps progress (`run_evals.py:279-285`), and
we ask before any real run.

### 6. Self-check
**Q1. Why does the first question in a chat skip the rewrite call?**
<details><summary>Answer</summary>

`rewrite_query` checks `len(history) == 1` (`backend/graph.py:119`). With only one
message there is no "it" or "that" to resolve, so the question itself is the search
query and no LLM call is needed.
</details>

**Q2. An off-corpus question with the grader on makes 3 Groq calls. Why no
generate call?**
<details><summary>Answer</summary>

Grade says "not relevant" → `rewrite_retry` → grade says "not relevant" again →
attempts reached `MAX_RETRIEVAL_ATTEMPTS = 2` → `no_answer` returns fixed text
built from the library list, with no LLM call (`backend/graph.py:183-198`).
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
1. **Flags** (`backend/config.py:115-127`): each is `os.environ.get(NAME, "0") == "1"`,
   the same pattern as the existing `ENABLE_*` flags. Unset means off, and Render never
   sets them.
2. **One place picks the model** (`backend/graph.py:41-59`, `make_llm`):
   - `FAKE_LLM` (line 44): return `FakeLLM()`, no Groq client at all.
   - `QUOTA_GUARD` (line 48): `ChatGroq(..., max_retries=0)`, because the SDK
     silently retries twice and that would multiply with our retries.
   - `LLM_CACHE` (line 53): wrap the real model in `CachedLLM`.
   - No flags: `ChatGroq(model=TEXT_MODEL, temperature=0)`, the exact line that was
     there before. `backend/dev_llm.py` is imported only inside the `if`s, so the
     live app never loads it.
   Every LLM step uses `graph.llm`: rewrite, grade, retry, generate, the eval judge
   (`run_evals.py:226`) and Course Map concepts (`concept_map.py:31-33`). So this one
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
   same type, so the eval harness's graceful stop (`run_evals.py:279`) and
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
gracefully and keeps partial results (`run_evals.py:279`), and `friendly_message`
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
   `test_quick_ids_exist_and_cover_every_kind` (`tests/test_eval_harness.py:103`)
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
(`test_quick_fake_run_exits_0_and_writes_nothing`, `tests/test_eval_harness.py:173`).
</details>
