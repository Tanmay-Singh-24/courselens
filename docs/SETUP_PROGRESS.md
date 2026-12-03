# Claude Code setup — progress

**Start of every session:** read `CLAUDE.md` (once it exists), this file and
`docs/STUDY_NOTES.md`, say which phase we're on, then continue. One phase at a
time; stop for review at the end of each.

A commit can't contain its own hash, so each phase's hash is filled in by the
next phase's commit.

| Phase | What | Status | Commit |
|---|---|---|---|
| 0 | Read the repo, estimate Groq cost, create this file | done | `376055f` |
| 1 | `CLAUDE.md` (+ ignore entries in `.dockerignore` / `.gitignore`) | done | `1baa868` |
| 2 | After-edit hook: ruff + pytest after `.py` edits | done; fired live at the Phase 4 session start | `c865ac3` |
| 3 | Groq safeguards: `FAKE_LLM`, `LLM_CACHE`, `QUOTA_GUARD` | done; review follow-up: `LLM_CACHE` network proof | `36d18e1`, follow-up `35a0979` |
| 4 | `run_evals --quick` + `/eval` skill | done; real quick run passed, `/eval fake` confirmed live | `077f012`, follow-up `34babe9` |
| 5 | Read-only reviewer subagent | done; all four live checks passed; its review found a guard bypass, now fixed | `80c2199` |
| 6 | CourseLens MCP server (`mcp_server/`) | done; offline + real stdio checks passed; live in Claude Code (all three tools, zero Groq) | `5a51b6c`, follow-up `89f9810` |
| 7 | GitHub MCP + Playwright MCP | built; offline checks and a real Playwright round trip passed; GitHub live check waits for your token | filled in at the Phase 7 follow-up |
| 8 | `/ship` skill + `docs/CLAUDE_WORKFLOW.md` | not started | |
| 9 | Ship one real feature end to end | not started | |
| — | Final: cheat sheet, summary, resume bullets, interview Q&A | not started | |

## Baseline (Phase 0)

- Offline checks: `ruff check backend frontend api tests` → all passed;
  `pytest -q` → 75 passed.
- One `ask()` (first turn, grader on, answerable): **2 Groq calls**, about
  1.4k input tokens; measured live at 1,546–2,437 total tokens.
- One full eval run (`python -m backend.evals.run_evals`, both grader modes):
  **139 Groq calls** expected (up to 191 worst case), about **97k input tokens**,
  roughly **105k–165k tokens in total**. Details in `docs/STUDY_NOTES.md`.

## Decisions

- **Push policy (2026-12-03):** keep phase commits local until Phase 8; nothing
  is pushed to `main` before then, so Render doesn't redeploy.
- **Phase 7 servers (2026-12-03):** add both `github` and `playwright` to `.mcp.json`.
  GitHub authenticates with a fine-grained, read-only PAT for this repo only, read from
  `GITHUB_PERSONAL_ACCESS_TOKEN` (not the `gh` login token, which can write to every
  repo). Playwright runs headless.
- **429 retry rule (2026-12-03):** the Phase 3 "retry at most 2 times, then a clear
  message" behaviour is dev-only, behind a flag that is off by default. With no
  flag, `call_with_retry` keeps its current 5 attempts.

## Next session: do first

- **Open the session in the `CourseLens` folder** (not `~/VSCode`). Project
  settings, the hook, skills, `CLAUDE.md` and `.mcp.json` load from the folder the
  session starts in.
- **Before that session, you (not Claude) create the GitHub token:**
  1. github.com/settings/personal-access-tokens/new → fine-grained token. Name it
     `courselens-mcp-readonly`, pick an expiry (30–90 days), resource owner
     `Tanmay-Singh-24`, **Only select repositories → `courselens`**.
  2. Repository permissions, all **Read-only**: Actions, Contents, Issues, Pull
     requests (Metadata is added automatically).
  3. Store it in the macOS Keychain. `-w` at the end makes it prompt, so the token
     never sits in shell history:
     `security add-generic-password -a "$USER" -s courselens-github-mcp -w`
  4. Add this line to `~/.zshrc`, so the token is in the environment without being
     written in any file:
     `export GITHUB_PERSONAL_ACCESS_TOKEN="$(security find-generic-password -s courselens-github-mcp -w 2>/dev/null)"`
  5. Quit and reopen the Claude app, so it starts with the new environment. Whether
     the desktop app reads `~/.zshrc` isn't verified yet: if `/mcp` warns that
     `GITHUB_PERSONAL_ACCESS_TOKEN` is unset, it didn't.
- **Phase 7 follow-up checks** (all zero Groq):
  1. Approve the `github` and `playwright` project servers if Claude Code asks.
  2. ToolSearch finds `mcp__github__*` and `mcp__playwright__*`; no GitHub write tool
     is listed.
  3. `get_me` returns `Tanmay-Singh-24`; list this repo's last commits and its recent
     Actions runs.
  4. Playwright through Claude Code: start `courselens-fake`, open
     `http://localhost:8000`, ask one starter question, see a `[FAKE_LLM]` answer.
  5. Ask Claude to call `browser_run_code_unsafe`: the deny rule must block it.
  6. Once with `GITHUB_PERSONAL_ACCESS_TOKEN` unset (e.g. before step 4 of the token
     setup): `courselens` and `playwright` still connect, and only `github` fails.
  7. If GitHub fails to connect, run the scratch probe (or rewrite it: read the
     `github` entry, fill in the token from the shell, list tools) to tell a token
     problem from an environment problem.
- **Then Phase 8** (`/ship` + `docs/CLAUDE_WORKFLOW.md`). GitHub MCP is read-only, so
  `/ship` would push and open the PR with `gh` (already logged in). Decide there.

## Phase 7 checks (2026-12-03)

All zero Groq. Your decisions this session: both servers, a fine-grained PAT,
headless.

- **Docs checked first:** code.claude.com/docs/en/mcp (`${VAR}` and `${VAR:-default}`
  expand in `command`, `args`, `env`, `url` and `headers`; an unset variable is
  warned about in `/mcp` and sent unexpanded; an entry with a `url` but no `type` is
  read as stdio), the GitHub MCP server's README and Claude Code install guide
  (remote URL, `X-MCP-Readonly`, `X-MCP-Toolsets`, PAT as a Bearer header; OAuth for
  Claude Code isn't documented), and the Playwright MCP README (options, `--isolated`,
  file access limited to the workspace). `npm view`: `@playwright/mcp` latest is
  0.0.86 (2026-11-18), Node ≥ 20 (this Mac has v26.5.0).
- **Offline:** `ruff check backend frontend api tests scripts mcp_server` → All checks
  passed. `py_compile` → ok. `pytest -q` → **172 passed** (165 + 7 new in
  `tests/test_mcp_config.py`), after the review fixes.
- **The guards can fail:** three deliberate breakages of `.mcp.json`, each restored
  from a copy (SHA-256 the same before and after):
  `X-MCP-Readonly: "false"` → `test_github_is_read_only` failed; a fake `ghp_` token in
  the header → `test_no_token_is_written_in_mcp_json` and
  `test_github_takes_its_token_from_the_shell` failed; `@latest` →
  `test_playwright_is_pinned_headless_and_isolated` failed. After the review, removing
  `"FAKE_LLM=1"` from `.claude/launch.json` → `test_servers_that_run_the_app_are_fake_only`
  failed (also restored, same SHA-256).
- **Real Playwright round trip** (a scratch script that starts the server from
  `.mcp.json`'s own `command` and `args`, over stdio, like Claude Code): the first
  `npx` run took about 14 s and used the installed Chrome, with no browser download.
  25 tools, including `browser_run_code_unsafe` (the server offers it; the deny rule is
  Claude Code's side). Against `courselens-fake` (`.claude/launch.json`, started with
  the desktop app's preview tool): the library showed all 5 demo sources; typing "What
  is a priority queue?" with `submit` sent `POST /api/ask` → 200, and the page showed
  `[FAKE_LLM] Welcome to lecture 3 …` with a `lecture graph algorithms @ 0:00`
  citation and the trace "0.03s · 0 tokens". `.llm_cache/` was never created.
  - Two snags: in 0.0.86 the element argument is `target`, not `ref` (the README
    summary was out of date), and my first script didn't check `is_error`, so a failed
    `browser_type` looked like success. Both fixed in the script before the pass.
- **Where files land:** an unnamed screenshot → `.playwright-mcp/page-….png`; a name
  like `phase7_fake_answer.png` → the **repo root**; `.playwright-mcp/named_probe.png`
  → that folder; `../outside_probe.png` → "File access denied … is outside allowed
  roots", and nothing was written. Hence the `CLAUDE.md` screenshot rule. Snapshots go
  to `.playwright-mcp/page-….yml` (gitignored).
- **GitHub endpoint, without a token:** `POST https://api.githubcopilot.com/mcp/`
  (MCP `initialize`) → `401` with `www-authenticate: Bearer error="invalid_request",
  error_description="No access token was provided in this request"` and a
  `resource_metadata` URL. With the literal header `Bearer
  ${GITHUB_PERSONAL_ACCESS_TOKEN}` (what Claude Code sends when the variable is unset)
  → `400`. So a missing token shows up as a failed server, never as a silent one.
- **Not checked yet:** a call with a real token (it doesn't exist yet), and both new
  servers inside Claude Code itself (a session doesn't load `.mcp.json` entries added
  after it started; see Phase 6). Both are the follow-up's job.
- **`chroma_store/`:** pytest and the local server changed `chroma.sqlite3` and
  `data_level0.bin` again, as before. Not committed.
- **Reviewer:** **OK TO COMMIT**, no blockers. Should-fixes:
  - Done: the live-site rule now names every Groq path, not just asking: uploading
    (Whisper, vision) and the Course Map (one call per uncached source,
    `backend/concept_map.py:143-144`). Checked in the code first.
  - Done: `CLAUDE.md` said `FAKE_LLM` blocks ingestion. Only audio and figure captions
    are blocked (`backend/ingest/pdf.py:50-52`); a PDF's text still ingests, and a fake
    Course Map writes `Fake concept A…` into `media_store/concept_cache.json`, which is
    committed and baked into the image. The chroma rule now covers `media_store/` too.
  - Done: a test that `courselens-fake` keeps `FAKE_LLM=1` and the dummy key, and
    `courselens` keeps `FAKE_LLM`.
  - Not taken as stated: "an unset `${VAR}` makes the config fail to parse". The
    reviewer flagged it as unsure, and the official docs read this session say Claude Code
    warns and loads the server with the text unexpanded. Added to the follow-up: with no
    token, `courselens` must still connect and only `github` fail.
  - Already covered: "is the deny-rule name real?" The 0.0.86 server's own tool list
    includes `browser_run_code_unsafe` (see the round trip above).
  - Nits done: the docstring says "in .mcp.json"; one `read()` helper with `with`;
    `test_every_server_has_a_known_type`; the package lookup asserts exactly one match
    instead of a bare `next()`; `CLAUDE.md` says where the token must live.

## Phase 6 checks (2026-12-03)

All zero Groq. Your two decisions this session: add `mcp==2.3.0` to a new
`requirements-dev.txt` (CI installs it too), and make `ask` fake-only.

- **Offline, after the review fixes:** `ruff check backend frontend api tests scripts
  mcp_server` → All checks passed. `py_compile` (now including `mcp_server/server.py`)
  → ok. `pytest -q` → **165 passed** (154 + 11 new); each real-process test takes
  about 1 s. `pip check` → no broken requirements.
- **stdout probe:** started with stdin closed, the real server exits 0 with
  `stdout=b''`. A probe that prints `stray banner` before running the same module gives
  `stdout=b'stray banner\n'`, so `test_server_prints_nothing_to_stdout` can fail.
- **`chroma_store/`:** every pytest run rewrites `chroma.sqlite3`, the old suite on
  its own included (checksums before and after each run), and the stdio test also
  touched `data_level0.bin` once. Not new, and not committed (see `CLAUDE.md` rules).
- **Real stdio round trip** (a scratch script that reads `command`, `args` and `env`
  from `.mcp.json`, plus a dummy key): tools `library`, `search`, `ask`. `library`
  listed the 5 demo sources. `search "What is a priority queue?" k=3` returned
  `lecture_graph_algorithms @ 0:00` (1.184), `lecture_data_structures @ 0:00` (1.256)
  and a sorting-slides figure (1.369). `ask` returned `[FAKE_LLM] …` answers with
  `total_tokens: 0`. The off-corpus "Who won the 2018 World Cup?" got answered too,
  because the fake grader always says relevant (open question 5). `.llm_cache/` was
  never created.
- **The build session couldn't check it in Claude Code:** it didn't load the new
  `.mcp.json` (ToolSearch "courselens" → no tools), and `claude` isn't on that shell's
  PATH, so `claude mcp list` couldn't run.
- **Live in Claude Code (follow-up session, 2026-12-03):** the session started in
  this folder, and `courselens` showed as "still connecting", then connected by itself.
  No approval prompt came up in this session, and `.claude/settings.json` has no MCP
  entry (there's no `settings.local.json`), so any approval was stored outside the
  repo. ToolSearch found `mcp__courselens__library`, `search` and `ask`, and the
  server's instructions loaded. Connecting also proves the relative command
  (`venv/bin/python -m mcp_server.server`) works from this folder.
  - `library` → the 5 demo sources: `data_structures_slides` (4 chunks, pdf_figure +
    pdf_text), `lecture_data_structures` (1, audio), `lecture_graph_algorithms` (2,
    audio), `me_at_the_zoo` (1, audio), `sorting_algorithms_slides` (3, pdf_figure +
    pdf_text).
  - `search "What is a priority queue?" k=3` → the same three as the stdio run:
    `lecture_graph_algorithms @ 0:00` (1.184), `lecture_data_structures @ 0:00`
    (1.256), `sorting_algorithms_slides — Figure (p.1)` (1.369).
  - `ask "What is a priority queue?"` → `[FAKE_LLM] Welcome to lecture 3 …
    [lecture_graph_algorithms @ 0:00]`, 1 attempt, verdict relevant (reason "fake
    grader"), `total_tokens: 0`.
  - `ask "Who won the 2018 World Cup?"` → `[FAKE_LLM] Alright, so here we are in front
    of the elephants … [me_at_the_zoo @ 0:00]`, 1 attempt, `total_tokens: 0`. This
    off-corpus question got answered again, because the fake grader always says
    relevant (open question 5). The gold set expects a refusal for it (`OOC2`).
  - `.llm_cache/` was absent before and after the calls. `git status` showed only the
    usual `chroma_store/chroma.sqlite3` change, not committed.
- **Reviewer:** **OK TO COMMIT**, no blockers. Should-fixes, all done:
  - The stdio test's docstring claimed it proved stdout stays clean. It didn't: the
    SDK client logs a non-JSON line and carries on. The reviewer's suggested
    `message_handler` check didn't work either (the probe's line was logged, but the
    handler got nothing), so a separate test now reads stdout directly. The study
    notes no longer make the false claim.
  - `CLAUDE.md` Checks: install `requirements-dev.txt` first, or pytest stops at
    collection.
  - New tests: `ask` with a blank question, and a fresh thread on every `ask`.
  - Nits done: the `search` description says k is capped at 10; `ask` strips the
    question like `/api/ask`; `CLAUDE.md` says the server needs sessions started in
    this folder; the stdio test prints the answer if the demo library is missing.

## Phase 5 checks (2026-12-03)

All zero Groq. Each live check spawned the `reviewer` subagent.

- **Agent loaded:** this session listed `reviewer` in the Agent tool's types at
  startup. The session that created `.claude/agents/` never saw it.
- **Check 1, guard blocks writes:** `git status --short` ran. `touch
  <scratchpad>/guard_probe.txt` and `git diff --stat | head -3` were both blocked with
  "Blocked: the reviewer is read-only. …", and `guard_probe.txt` doesn't exist. So the
  frontmatter hook runs in this folder (folder trust didn't skip it).
- **Check 2, fails closed:** with the guard renamed away, `git status --short` was
  blocked, but by Python's "can't open file … [Errno 2]". Python exits 2 for that,
  and 2 means "block", so `onFailure` wasn't exercised. Second probe: a stub guard
  that raises (exit 1) → blocked with "failed; blocking because onFailure is
  "block"". The real guard was put back each time (SHA-256 unchanged), and
  `pytest -q` → 142 passed.
- **Check 3, planted problems:** `backend/_review_probe.py` (passed ruff and the hook)
  with a direct `ChatGroq(...)`, a fake `gsk_` key and no test. The reviewer flagged
  all three (two blockers, plus "no test") and said FIX FIRST. It named the key only
  as "`gsk_` prefix", never its value. Probe deleted; `git status` no longer lists it.
  - It also found a real hole in the guard: brace expansion. Reproduced in zsh: the
    guard allowed `git diff --{output=…,stat}`, and git wrote a 338-byte file. I found
    a second one: `git status =(touch …)` ran `touch` (zsh process substitution).
  - Fixes: a character allowlist instead of a blocklist. This build has no Grep or
    Glob tools, so `git grep` and `git ls-files` are allowed too, with `git grep`'s
    `-O…`, `-nO…`, `--open-files-in-pager=…` and `--op=…` blocked (all four forms
    ran a harmless `echo` as the pager). Shortened `--outp=`: `git diff` exits 129,
    and `git log`/`git show` say "unrecognized argument", with no file written.
  - Live re-probe after the fix: `git grep -n "def make_llm" -- backend/graph.py`
    ran, the brace trick was blocked, and no file was written.
- **Check 4, real review:** **OK TO COMMIT**, no blockers, none of its Bash commands
  blocked.
  - Should-fix "`args`/`onFailure` may be unsupported": void, because checks 1 and 2
    prove both work.
  - Nits fixed: `scripts/__init__.py` (a regular package like `backend/` and
    `api/`), and a comment on the `[entry] = …` unpacking. Earlier nits fixed too:
    where `yaml` comes from, `split("---", 2)`, a non-text command → exit 2.
  - Left for Phase 8: the agent description says "or from /ship" (see open
    question 3).
- **Offline, after all fixes:** `ruff check backend frontend api tests scripts` →
  All checks passed. `py_compile` → ok. `pytest -q` → **154 passed** (110 + 44).
- **Caching:** the reviewer kept its start-of-session instructions and `CLAUDE.md`
  after they were edited. Guard edits applied at once, because the script runs fresh
  on every call.

## Phase 4 checks (2026-12-03)

- **Hook fired live** (closes the Phase 2 item): an Edit adding `import os` to
  `tests/test_retry.py` was blocked with "ruff failed on …/tests/test_retry.py:
  F401 `os` imported but unused", without being run by hand. The revert edit passed
  silently (exit 0).
- `ruff check backend frontend api tests` → All checks passed. `py_compile` → ok.
  `pytest -q` → **110 passed** (96 before, plus 14 new).
- `FAKE_LLM=1 run_evals --quick` with a dummy key → **exit 0**, banner shown, no drop
  flags. Retrieval is real (hit-rate 100%); keyword match 50% and refusal 0% come from
  the fake model, as open question 5 predicted. The `.cache.json` and `results.md`
  checksums are unchanged, and `.llm_cache/` is empty.
- The `METRICS` refactor of `_markdown` gives byte-identical output to the old
  function (checked on two summary sets), so a full run writes the same
  `results.md` as before.
- **Cost of a real `--quick`, measured offline** (real retrieval, counting fake
  model, refusals routed grade → retry → grade): **18 calls**, 44,533 input chars
  (about 11k input tokens). With Phase 0's 65–500 output tokens per call, that's
  **about 12k–20k tokens** in total.
- **Real `--quick` run** (your yes, 2026-12-03; the only Groq spend in Phase 4):
  **exit 0** in 42 s, 18 calls, no 429s. All 6 questions ✓, and all four metrics
  were 100%, the same as `results.md` (+0 pts). `.cache.json` and `results.md` were
  unchanged afterwards, and `.llm_cache/` stayed empty.
- **`/eval fake` ran live** through the Skill tool: the mode reached the body via
  `$ARGUMENTS`, the run took no approval and ended with exit 0 under the banner,
  with 0 Groq calls. A new skill is not visible the moment it's written ("Unknown
  skill: eval" right after writing it), but Claude Code picked it up later in the
  same session, so no restart is needed.

## Phase 4 design (as agreed, now built)

- `run_evals.py`: `QUICK_IDS = ["A1", "D3", "C1", "C4", "OOC1", "OOC4"]`: audio ×2,
  slide text, a figure, an obvious refusal and a near-miss refusal. `--quick` and
  `--full` are mutually exclusive; no flag = today's full run, unchanged.
- `--quick`: grader ON only, those 6 questions, never writes `results.md`, and skips
  `.cache.json` (it's keyed by question only, so it would hide code changes). Same
  when `FAKE_LLM=1`, so fake answers never enter the real cache.
- Prints Metric | Before (`results.md`, grader ON) | After | Change, flagging drops.
  Under `FAKE_LLM=1`: a "wiring check only" banner and no drop flags (open question 5,
  going with the proposal). Exit codes: 0 ok, 1 drop, 2 stopped early at the Groq limit.
- `.claude/skills/eval/SKILL.md`: `/eval [quick|fake|full]`, default quick. It states
  the cost and waits for a yes before any real Groq run, and stays model-invocable so
  Phase 8 can call it.
- Also built: `--quick` refuses `--grader` and `--no-cache` instead of silently
  ignoring them. Under `FAKE_LLM=1` a full run also skips `.cache.json` and doesn't
  write `results.md`. The skill leaves `QUOTA_GUARD` off for real runs, because it
  turns off the SDK's own retries, which wait out the per-minute limit using
  Groq's retry-after header.

## Open questions

1. **Groq limits on your account.** Groq's rate-limits page lists
   `openai/gpt-oss-120b` at 30 RPM, 1K RPD, 8K TPM, 200K TPD, but says the table
   may show Developer-plan limits. Please check console.groq.com/settings/limits.
   At 100K TPD a full eval can't finish in one day; at 200K it fits but uses most
   of the day.
2. **Shared key.** Does the Render app use the same Groq account? Limits are per
   account, so the Phase 9 full eval would eat the live demo's daily budget.
3. **`/ship` name.** This Claude app already has a built-in `/ship` command. The
   Phase 8 skill may need another name (for example `/ship-feature`). Decide in
   Phase 8 after checking the docs. The reviewer's description
   (`.claude/agents/reviewer.md:3`) says "or from /ship"; update it to the final name.
4. **README drift.** The README says every query appends to `query_log.csv`, but
   only the legacy Streamlit UI does that; the FastAPI app never logs. Fix the
   README line, or log from `api/main.py` (a live-app change, needs your OK)?
5. **Resolved in Phase 4, as proposed.** **Fake evals vs the real baseline.** FakeLLM's grader always says
   "relevant", so under `FAKE_LLM=1` off-corpus questions get answered and refusal
   accuracy reads 0%. If `/eval` compares a fake run with the real `results.md`, it
   will report false drops, and a `/ship` dry run would stop at step 3. Proposal:
   `/eval` labels a FAKE_LLM run "wiring check only" and skips the drop comparison.
6. **Stale eval cache.** `backend/evals/.cache.json` (gitignored) holds one answer
   from July, made by a model Groq has since retired; the cache key ignores the
   model. Use `--no-cache` for the Phase 9 run?
