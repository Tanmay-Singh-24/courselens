# CourseLens

Multimodal RAG study tool. It ingests lecture audio, YouTube and slide PDFs (with
figures) into one Chroma store, then answers questions with citations that jump to
the exact timestamp, page or figure. Live at https://courselens.onrender.com
(Render free plan, Docker, auto-deploys on every push to `main`).

## Layout
- `backend/graph.py`: the question flow (LangGraph): rewrite → retrieve → grade → generate, retry once, or refuse
- `backend/config.py`: every setting and feature flag, including the Groq model IDs
- `backend/store.py`: Chroma vector store and local fastembed embeddings. The demo collection `courselens` is shared; every browser's uploads go to one `uploads` collection, each chunk tagged with its `library_id`, and a read sees the demo plus its own tag. `library_id=None` (eval harness, MCP server, Streamlit) means the demo alone
- `backend/retry.py`: the one retry helper used by every Groq call
- `backend/dev_llm.py`: dev-only fake chat model and reply cache (loaded only when `FAKE_LLM` or `LLM_CACHE` is set)
- `backend/ingest/`: audio (Whisper), PDF text and figures (vision captions), YouTube
- `backend/concept_map.py`: Course Map concepts
- `backend/evals/`: eval harness `run_evals.py`, gold set `gold.jsonl`, last results `results.md`
- `.claude/`: `settings.json` (hook wiring, and a deny rule for Playwright's `browser_run_code_unsafe`), skills in `skills/` (`/eval`, `/ship-feature`), the read-only `reviewer` subagent in `agents/`, `launch.json` (`courselens-fake`: the web app on port 8000 with `FAKE_LLM=1` and a dummy Groq key)
- `scripts/`: hook scripts (`after_edit.sh`, the reviewer's Bash guard `reviewer_guard.py`), `github_mcp_headers.sh` (the `github` server's `headersHelper`) and `find_keys.sh` (`/ship-feature`'s key scan: tree, staged files, unpushed commits and their messages; prints names and hashes, never the line)
- `.mcp.json`: three project MCP servers, all dev-only:
  - `courselens` (`mcp_server/server.py`, stdio, started with `FAKE_LLM=1`). Tools: `library`, `search` (local retrieval with distances) and `ask` (refuses unless `FAKE_LLM=1`). Its command uses relative paths, so start sessions in this folder
  - `github`: GitHub's hosted server, read-only (`X-MCP-Readonly`), toolsets context, repos, issues, pull_requests, actions. The token comes from the macOS Keychain (item `courselens-github-mcp`): on each connect Claude Code runs `scripts/github_mcp_headers.sh` as the `headersHelper`, only once this folder is trusted. Not from an environment variable: the desktop app passed `PATH` from your shell but not other `~/.zshrc` exports such as `ZSH`, so an exported token wouldn't arrive
  - `playwright`: `@playwright/mcp@0.0.86` via npx, headless, isolated profile, uses the installed Chrome. Output goes to `.playwright-mcp/` (gitignored)
- `tests/test_mcp_config.py`: guards `.mcp.json` (no token in it or the helper, GitHub's token only from the Keychain helper, GitHub read-only, Playwright pinned), the helper's output and its failure without a Keychain item (with a stand-in `security`, never the real Keychain), the deny rule, and `FAKE_LLM` on `courselens` and `courselens-fake`
- `tests/test_ship_skill.py`: guards `/ship-feature`'s frontmatter (only the user can start it, its name isn't one the bundled skills reserve, only the three Checks commands below are pre-approved, word for word)
- `tests/test_find_keys.py`: runs `scripts/find_keys.sh` in throwaway git repos (a key in a new file, a staged copy, a commit that a later commit undid, or a commit message is found and never printed; no `origin/main` → exit 2)
- `requirements-dev.txt`: dev-only packages (the `mcp` SDK). CI installs it; the Docker image doesn't
- `api/main.py`: FastAPI JSON API; also serves `web/`. Each browser gets a random library id in an HttpOnly cookie (`cl_library`), with no login. `/media` serves the demo's `audio/` and `figures/`, plus only the caller's own `uploads/<hash of id>/`
- `web/`: plain HTML/CSS/JS frontend, no build step
- `frontend/app.py`: old Streamlit UI, not deployed
- `tests/`: offline pytest suite
- `chroma_store/`, `media_store/`: the demo library, committed and baked into the Docker image
- `docs/SETUP_PROGRESS.md`, `docs/STUDY_NOTES.md`: progress and study notes for the Claude Code setup
- `docs/CLAUDE_WORKFLOW.md`: how the setup fits together, from an idea to the live app, with the Groq cost of each step
- `docs/CHEAT_SHEET.md`, `docs/INTERVIEW_PREP.md`: the Final's one-page cheat sheet, and its summary, resume bullets and interview Q&A

## Checks (offline, run any time)
- First time in a venv: `venv/bin/pip install -r requirements-dev.txt` (the MCP tests import `mcp`; without it pytest stops at collection)
- Tests: `venv/bin/python -m pytest -q`
- Lint: `venv/bin/ruff check backend frontend api tests scripts mcp_server`
- Compile: `venv/bin/python -m py_compile backend/*.py backend/ingest/*.py backend/evals/run_evals.py frontend/app.py api/main.py mcp_server/server.py`
- CI (`.github/workflows/ci.yml`) runs the same three with a dummy Groq key.
- A hook (`.claude/settings.json` → `scripts/after_edit.sh`) runs ruff on the file and the full pytest suite after every `.py` edit. If it reports a failure, fix it before moving on.
- Review: before committing, ask the `reviewer` subagent to review the uncommitted changes. It is read-only (its Bash is limited to `git diff/log/show/status/grep/ls-files`), costs no Groq, and ends with `VERDICT: FIX FIRST` or `OK TO COMMIT`.
- Ship: `/ship-feature [dry-run]` (`.claude/skills/ship-feature/SKILL.md`) runs the three checks, a fake eval or a UI check when the change needs one, the reviewer and `scripts/find_keys.sh`, then commits on a branch and, after the user's yes, pushes it and opens a PR. `dry-run` runs every check with no branch, commit, push or PR. Only the user can start it (`disable-model-invocation`). It is not `/ship`: the bundled `/ship` reserves that name. It never merges: a merge into `main` redeploys Render, so the user merges.

## Evals (these call real Groq)
- Full run: `venv/bin/python -m backend.evals.run_evals` (both grader modes, about 139 Groq calls and 105k–165k tokens). At most once in the whole setup build (Phase 9), and only after the user says yes.
- Quick run: `venv/bin/python -m backend.evals.run_evals --quick` (6 questions, grader ON, 18 Groq calls, about 12k–20k tokens). Compares with `results.md` and never writes it or `.cache.json`. Exit 0 ok, 1 a metric dropped, 2 stopped at the Groq limit.
- Free wiring check: `FAKE_LLM=1 venv/bin/python -m backend.evals.run_evals --quick` (zero Groq; its numbers mean nothing).
- `/eval [quick|fake|full]` (`.claude/skills/eval/SKILL.md`) runs these and asks before any real Groq run.
- Never edit `backend/evals/gold.jsonl` or `backend/evals/results.md` to make a check pass. A mismatch is a finding: report it.

## Groq budget
- Groq's free tier is the only funded API, and its limits are per account (the live app shares them).
- Before running anything that calls real Groq, tell the user the estimated number of calls and wait for an OK.
- Calls Groq: `/api/ask` (2 calls, about 2k tokens for a first question), ingestion (Whisper, vision captions), the Course Map for sources without cached concepts, the eval harness.
- No Groq: retrieval, `/api/library`, `/api/concept`, `/api/health`, the test suite, every `courselens` MCP tool, every `github` MCP tool, and Playwright against `courselens-fake`.
- Playwright on the live site: look, don't act. Asking a question (2 Groq calls), uploading (Whisper or vision calls) or opening the Course Map (one call per source without cached concepts) can all spend Groq, and each needs an OK. For UI checks, start `courselens-fake` (`.claude/launch.json`) and point Playwright at `http://localhost:8000`.
- Dev flags (`backend/config.py`), all off by default and never set on Render:
  - `FAKE_LLM=1`: canned replies, zero Groq calls (audio and figure captions are blocked; a PDF's text still ingests). Use it for all workflow testing: hooks, MCP, `/ship-feature dry-run`. Its answers and scores only prove the wiring works, never quality.
  - `LLM_CACHE=1`: an identical request (model + params + messages) is answered from `.llm_cache/`. Delete that folder to reset.
  - `QUOTA_GUARD=1`: on a 429, retry at most 2 times, then stop with "Groq quota hit, try again later".

## Rules
- Explain every line: the user must be able to explain every file in an interview, each line in one sentence. Simple beats clever. Small files, one job each.
- Secrets: `GROQ_API_KEY` lives only in `.env` or the shell; the GitHub MCP token lives only in the macOS Keychain (setup in `docs/SETUP_PROGRESS.md`). Never print or commit them; check `git diff --cached` for keys before every commit (`sh scripts/find_keys.sh` covers that and more). `.mcp.json` and `scripts/github_mcp_headers.sh` never hold a token value: the helper reads it from the Keychain at connect time.
- Playwright screenshots: leave them unnamed, or name them `.playwright-mcp/<name>.png`. A bare name like `shot.png` lands in the repo root.
- Dependencies: ask before adding any. Dev-only packages go in `requirements-dev.txt`, never `requirements.txt`.
- The live app must behave exactly as before. Don't change `requirements.txt`, `Dockerfile` or `render.yaml` without approval. Never add torch, transformers or sentence-transformers (Render's 512 MB memory cap).
- Before writing Claude Code config (CLAUDE.md, hooks, skills, subagents, `.mcp.json`), check the current official docs for the exact format.
- Local runs modify files in `chroma_store/` (the first upload adds the `uploads` collection there), and a Course Map can change `media_store/concept_cache.json` (fake concepts in fake mode; in real mode, also the concepts of a private upload, keyed by content hash and served to no one); don't commit those changes unless the demo library was rebuilt on purpose. Upload media goes to the gitignored `media_store/uploads/`.
- Commit messages have no Co-Authored-By line.
- Ingest routing is plain code, not an agent; the corrective-RAG grader is the agentic part. Keep docs honest about that.

## Setup build (phases 0–9)
- Session start: read this file, `docs/SETUP_PROGRESS.md` and `docs/STUDY_NOTES.md`, say which phase we're on, then continue.
- One phase at a time. A phase is done only when its checks ran and passed; show the real output.
- Phase end: commit locally, add the phase to `docs/STUDY_NOTES.md`, update `docs/SETUP_PROGRESS.md`, report, then stop for review.
- Pushing (from Phase 8): only through `/ship-feature`, on a branch with a PR. Never push to `main` directly.
- Each study-notes section has: what it is, why, how it works (with file:line), a one-sentence interview answer, one thing that could go wrong, and two self-check questions with answers in `<details>`.
- "Explain X like I'm new": explain with this repo's own code.
