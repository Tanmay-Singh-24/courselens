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
| 2 | After-edit hook: ruff + pytest after `.py` edits | done; live firing to confirm at next session start | `c865ac3` |
| 3 | Groq safeguards: `FAKE_LLM`, `LLM_CACHE`, `QUOTA_GUARD` | done (awaiting review) | filled in at Phase 4 |
| 4 | `run_evals --quick` + `/eval` skill | not started | |
| 5 | Read-only reviewer subagent | not started | |
| 6 | CourseLens MCP server (`mcp_server/`) | not started | |
| 7 | GitHub MCP + Playwright MCP | not started | |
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
- **429 retry rule (2026-12-03):** the Phase 3 "retry at most 2 times, then a clear
  message" behaviour is dev-only, behind a flag that is off by default. With no
  flag, `call_with_retry` keeps its current 5 attempts.

## Next session: do first

- **Open the session in the `CourseLens` folder** (not `~/VSCode`). Project
  settings, the hook and `CLAUDE.md` load from the folder the session starts in.
  The Claude app may ask you to trust the folder; hooks don't run until you do.
- **Confirm the Phase 2 hook fires live:** make a harmless `.py` edit and check that
  the status message "ruff + pytest after .py edit" appears. Phase 2's checks were
  run by piping the hook's JSON into the script, because this session started
  before `.claude/settings.json` existed.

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
   Phase 8 after checking the docs.
4. **README drift.** The README says every query appends to `query_log.csv`, but
   only the legacy Streamlit UI does that; the FastAPI app never logs. Fix the
   README line, or log from `api/main.py` (a live-app change, needs your OK)?
5. **Fake evals vs the real baseline (Phase 4).** FakeLLM's grader always says
   "relevant", so under `FAKE_LLM=1` off-corpus questions get answered and refusal
   accuracy reads 0%. If `/eval` compares a fake run with the real `results.md`, it
   will report false drops, and a `/ship` dry run would stop at step 3. Proposal:
   `/eval` labels a FAKE_LLM run "wiring check only" and skips the drop comparison.
6. **Stale eval cache.** `backend/evals/.cache.json` (gitignored) holds one answer
   from July, made by a model Groq has since retired; the cache key ignores the
   model. Use `--no-cache` for the Phase 9 run?
