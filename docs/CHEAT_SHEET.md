# CourseLens cheat sheet

One page to glance at before an interview or a coding session. The workflow, step by
step, is in `docs/CLAUDE_WORKFLOW.md`. The why behind every piece, with file:line
pointers, is in `docs/STUDY_NOTES.md`.

## The app in four lines

- **What:** a multimodal RAG study tool. It ingests lecture audio, YouTube and slide PDFs
  (figures too) into one Chroma store and answers with citations that jump to the exact
  timestamp, page or figure. Live at https://courselens.onrender.com.
- **Question flow** (`backend/graph.py`, LangGraph): rewrite → retrieve top 5 → grade →
  generate. If the grade says "not relevant", reformulate and retry once; if it's still
  not relevant, refuse and list what the library does cover.
- **Agentic part:** only the corrective-RAG grader. Ingest routing is plain code
  (file-extension matching), not an agent.
- **Runs on 512 MB:** embeddings use fastembed (ONNX Runtime), not PyTorch. Never add
  torch, transformers or sentence-transformers.

## Commands

| What | Command | Groq calls |
|---|---|---|
| Tests | `venv/bin/python -m pytest -q` | 0 |
| Lint | `venv/bin/ruff check backend frontend api tests scripts mcp_server` | 0 |
| Compile | `venv/bin/python -m py_compile backend/*.py backend/ingest/*.py backend/evals/run_evals.py frontend/app.py api/main.py mcp_server/server.py` | 0 |
| Fake eval (wiring only) | `/eval fake` | 0 |
| Quick eval (6 questions) | `/eval quick` (asks first) | 18 |
| Full eval (29 questions, both grader modes) | `/eval full` (asks first) | about 139 (estimate; up to 191) |
| Key scan | `sh scripts/find_keys.sh` | 0 |
| Check every step, ship nothing | `/ship-feature dry-run` | 0 |
| Ship: branch, commit, PR after your yes | `/ship-feature` | 0 |
| Is the deploy live? | `https://courselens.onrender.com/api/health` (`build` = `BUILD` in `backend/config.py`) | 0 |
| One question on the live site | | 2 for a first answerable question; a follow-up or a retry adds calls |

## The pieces, one line each

| Phase | Piece | Where | In one line |
|---|---|---|---|
| 0 | Baseline | `docs/SETUP_PROGRESS.md` | Checked before changing anything: 75 tests; a first answerable question is 2 Groq calls, about 2k tokens (measured); a full eval about 139 calls (estimated, up to 191). |
| 1 | Project rules | `CLAUDE.md` | Layout, check commands, Groq budget and rules, loaded into every session. |
| 2 | After-edit hook | `.claude/settings.json`, `scripts/after_edit.sh` | ruff on the file plus the whole test suite after every `.py` edit; exit 2 sends the failure back to Claude. |
| 3 | Dev flags | `backend/config.py`, `backend/dev_llm.py`, `make_llm` in `backend/graph.py`, `backend/retry.py` | `FAKE_LLM` (canned replies), `LLM_CACHE` (replay identical requests), `QUOTA_GUARD` (stop after 2 retries on a 429). All off on Render. |
| 4 | Quick eval and `/eval` | `backend/evals/run_evals.py`, `.claude/skills/eval/` | 6 questions compared with the last full run; exit 0, 1 (a metric dropped) or 2 (rate limit). The skill states the cost and asks. |
| 5 | Reviewer subagent | `.claude/agents/reviewer.md`, `scripts/reviewer_guard.py` | Read-only review against `CLAUDE.md`; Bash limited to six git subcommands and a character allowlist; a crashed guard blocks. |
| 6 | CourseLens MCP server | `mcp_server/server.py` | `library`, `search` (raw retrieval with distances) and `ask` (fake model only). Free. |
| 7 | GitHub and Playwright MCP | `.mcp.json` | GitHub read-only, token from the macOS Keychain at connect time; Playwright pinned and headless, used against the fake app (an instruction, not a setting). |
| 8 | `/ship-feature` | `.claude/skills/ship-feature/` | Checks, review, key scan, branch, PR after a yes in chat. Only you can start it; it never merges. |
| 9 | Private uploads | `api/main.py`, `backend/store.py` | A random id in an HttpOnly cookie per browser; uploads tagged with it in one filtered collection. Shipped as PR #2 and #3. |

## Numbers to remember

- **Tests:** 75 offline tests at the start, 210 now, with CI on every PR and every push
  to `main`.
- **Eval:** 23 corpus questions (16 audio, 4 slide text, 3 figures) and 6 off-corpus
  ones (3 blatant, 3 near-miss traps). Last full run: hit-rate@5, keyword match and
  refusal 100% in both grader modes; groundedness 100% with the grader off, 96% with it
  on (one question, D2).
- **Two metric artifacts caught:**
  - An old "grader takes refusal from 0% to 100%" claim counted only the grader's own
    refusal template.
  - A 50% refusal score came from a scorer that missed curly apostrophes and one
    phrasing with no marker. Both are fixed.
- **Memory**, measured at 100 browsers:
  - A Chroma collection per browser: +500 MB, about 4 MB more per browser, never
    released.
  - One filtered collection: +139 MB, nearly all of it the first load.
- **Isolation tests:** 21 in `tests/test_private_library.py`. 19 guards were broken one
  at a time, and a test failed every time. The last 3 needed a new test, which PR #2's
  review asked for.

## Locks versus instructions

A lock holds whatever Claude decides. An instruction holds because Claude follows it.

- **Locks:**
  - the reviewer has no edit tools, and its Bash guard;
  - GitHub MCP is read-only;
  - the deny rule on Playwright's `browser_run_code_unsafe`;
  - `/ship-feature` can only be started by you.
- **Instructions:**
  - fix what the hook reports;
  - ask before spending Groq;
  - never merge. `gh` could merge, so this one rests on the instruction and the
    permission prompt.

## Never

- Spend real Groq without saying the number of calls and getting a yes.
- Print or commit a key: `GROQ_API_KEY` lives in `.env` or the shell, and the GitHub
  token lives in the Keychain.
- Edit `backend/evals/gold.jsonl` or `results.md` to make a check pass.
- Commit `chroma_store/` or `media_store/` changes from a local run.
- Push to `main`, force-push or merge from Claude. Merging is the deploy, and you do it.
