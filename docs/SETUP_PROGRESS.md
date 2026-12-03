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
| 7 | GitHub MCP + Playwright MCP | done; token read from the Keychain by a `headersHelper`; both servers live in Claude Code (GitHub read-only, Playwright checked against the fake app, deny rule holds), zero Groq | `575f251`, follow-up `4d5436f` |
| 8 | `/ship-feature` skill + `docs/CLAUDE_WORKFLOW.md` | done; dry run passed, its findings fixed; shipped through `/ship-feature` as PR #1 (CI passed), merged with a merge commit, Render deploy live | `82f7761`, follow-up `af94408`, merged as `7644497` |
| 9 | Ship one real feature end to end: private uploads per browser | built; all checks passed; reviewer OK TO COMMIT twice; full eval run once, then re-scored from its cache (zero Groq) after a scorer fix; shipped through `/ship-feature` as PR #2 and its review follow-up as PR #3 (CI passed on both), both merged with merge commits, Render deploy live (`v7.1-web`) | `87b35e8`, follow-up `137737b`, merged as `b4925b4`; review follow-up `2f9fee9` and `da3b21e`, merged as `bde6cc9` |
| — | Final: cheat sheet, summary, resume bullets, interview Q&A | done; `docs/CHEAT_SHEET.md` and `docs/INTERVIEW_PREP.md`, every number traced to its source (measured, or marked as an estimate); shipped through `/ship-feature` as PR #4 (CI passed), merged with a merge commit | `788d1c5` (with `139500e`), merged as `a85d59e` |

## Baseline (Phase 0)

- Offline checks: `ruff check backend frontend api tests` → all passed;
  `pytest -q` → 75 passed.
- One `ask()` (first turn, grader on, answerable): **2 Groq calls**, about
  1.4k input tokens; measured live at 1,546–2,437 total tokens.
- One full eval run (`python -m backend.evals.run_evals`, both grader modes):
  **139 Groq calls** expected (up to 191 worst case), about **97k input tokens**,
  roughly **105k–165k tokens in total**. Details in `docs/STUDY_NOTES.md`.

## Decisions

- **Private uploads (2026-12-03, Phase 9):** your resume, uploaded on the live site, showed
  up on a friend's laptop: every visitor shared one Chroma collection. Your call: "Private
  per browser". A random id in an HttpOnly cookie, uploads visible only to that browser,
  the 5 demo sources shared with everyone, no login, no new dependency.
- **One `uploads` collection, filtered (2026-12-03, Phase 9):** not one collection per
  browser. Measured on a copy of the store: per-browser collections cost about 4 MB each,
  never released (+500 MB at 100 browsers, on a 512 MB plan); Chroma's LRU cache setting
  didn't help in 1.5.9; one filtered collection stayed flat (+139 MB at 100).
- **Push policy (2026-12-03):** keep phase commits local until Phase 8; nothing
  is pushed to `main` before then, so Render doesn't redeploy.
- **Shipping (2026-12-03, Phase 8):** from Phase 8 on, changes reach GitHub only through
  `/ship-feature` (the bundled `/ship` reserves that name): a branch, your yes, a PR. It
  never merges; you merge on GitHub, and that is the deploy. The 12 setup commits plus
  Phase 8 go out the same way, as the live check. Merge that PR with "Create a merge
  commit", so the hashes in this file stay valid.
- **Phase 7 servers (2026-12-03):** add both `github` and `playwright` to `.mcp.json`.
  GitHub authenticates with a fine-grained, read-only PAT for this repo only (not the
  `gh` login token, which can write to every repo). Playwright runs headless.
- **GitHub token source (2026-12-03, Phase 7 follow-up):** a `headersHelper`
  (`scripts/github_mcp_headers.sh`) reads the PAT from the Keychain on each connect.
  This replaces `${GITHUB_PERSONAL_ACCESS_TOKEN}` exported from `~/.zshrc`, because the
  desktop app passed `PATH` from the shell but not other exports such as `ZSH`
  (checked), so the export wouldn't reach Claude Code.
- **429 retry rule (2026-12-03):** the Phase 3 "retry at most 2 times, then a clear
  message" behaviour is dev-only, behind a flag that is off by default. With no
  flag, `call_with_retry` keeps its current 5 attempts.

## Next session: do first

- **Open the session in the `CourseLens` folder** (not `~/VSCode`). Project
  settings, the hook, skills, `CLAUDE.md` and `.mcp.json` load from the folder the
  session starts in.
- **GitHub token: done (2026-12-03).** In the Keychain as `courselens-github-mcp`;
  with the pre-filled 90 days it expires around 2027-03-03. The steps below are for
  replacing it then. The form can be pre-filled from GitHub's documented URL
  parameters: `github.com/settings/personal-access-tokens/new?name=courselens-mcp-readonly&expires_in=90&actions=read&contents=read&issues=read&pull_requests=read`
  (the repository still has to be picked by hand).
- **To create or replace the GitHub token (you, not Claude):**
  1. github.com/settings/personal-access-tokens/new → fine-grained token. Name it
     `courselens-mcp-readonly`, pick an expiry (30–90 days), resource owner
     `Tanmay-Singh-24`, **Only select repositories → `courselens`**.
  2. Repository permissions, all **Read-only**: Actions, Contents, Issues, Pull
     requests (Metadata is added automatically).
  3. Store it in the macOS Keychain. `-w` at the end makes it prompt (twice, hidden),
     so the token never sits in shell history:
     `security add-generic-password -a "$USER" -s courselens-github-mcp -w`
     Wrong value? `security delete-generic-password -s courselens-github-mcp`, then
     add it again.
  4. Nothing else: no `~/.zshrc` line and no app restart. `.mcp.json`'s
     `headersHelper` reads the Keychain item each time `github` connects. A session
     started before `.mcp.json` changed still has the old config, so start a new one.
- **Phase 7 follow-up checks: all passed** (2026-12-03, see the section below).
  If `github` ever fails to connect, run `sh scripts/github_mcp_headers.sh >/dev/null`
  in a terminal (exit 0 means the Keychain item is readable), then send its header to
  the endpoint from a scratch probe that prints only the status code. That tells a
  token problem from a helper or trust problem.
- **The setup build is complete.** Phases 0–9 and the Final shipped as PRs #1 to #4.
- **Next: ship the README update (zero Groq).** Type `/ship-feature` on
  `docs/readme-v7.1` (cut from `main` at `a85d59e`). It holds:
  - the README brought up to v7.1 (private uploads, the Claude Code docs, the web UI's
    instrumentation as it really is);
  - this record;
  - PR #4's two nits.

  Wait for the PR's green check before merging (PR #3 and #4 were merged before CI
  finished), then merge with "Create a merge commit".
- **Done: PR #4 merged (section below).**
- **Done: the Final (section below).**
- **Done: PR #3 merged and deployed (section below).**
- **Done: PR #2 merged and deployed (section below).**
- **Done: ship Phase 9.** `/ship-feature` ran every check (zero Groq), the reviewer said
  OK TO COMMIT on `origin/main...HEAD`, and after your yes it pushed `feat/private-uploads`
  and opened PR #2.
- **Done: Phase 8 follow-up (you typed both commands; zero Groq).**
  1. **Done (section below).** `/ship-feature dry-run`: expect the three checks;
     `/eval fake`, because the setup commits touch `backend/config.py`, `graph.py`,
     `retry.py`, `dev_llm.py`, `ingest/` and `evals/run_evals.py`; no UI check (nothing
     in `web/` or `api/`); the reviewer on `origin/main...HEAD`; `find_keys.sh` exit 0;
     and a proposed branch name. No branch, commit, push or PR.
  2. `/ship-feature`: it creates the branch, resets local `main` to `origin/main`, asks
     "Push … and open this PR?", and on your yes pushes and opens the PR, then reads CI
     once. Render does nothing until you merge (with "Create a merge commit").
  3. Record both results here; Phase 7's pattern applies (a follow-up section).

## Final shipped (2026-12-03)

- `/ship-feature` (real run): branch `docs/final-wrapup`, 2 commits (`139500e`,
  `788d1c5`), pushed after your yes. The reviewer said OK TO COMMIT with 2 cosmetic
  nits. Zero Groq.
- PR: https://github.com/Tanmay-Singh-24/courselens/pull/4
- You merged with "Create a merge commit" at 17:42:52Z: merge commit `a85d59e` (parents
  `bde6cc9` and `788d1c5`), so every phase hash in this file is still valid.
- CI (`test`): as with PR #3, the merge came before the PR's run had finished. That run
  passed at 17:43:18Z, and the run on `main` for `a85d59e` passed at 17:44:15Z.
- `/api/health` at 17:44:00Z: `ok`, build `v7.1-web`. Nothing deployed changed, but the
  merge still redeploys the same app, and like every deploy, that clears visitors'
  uploads. That check came 68 s after the merge, so it may have reached the old
  instance.
- Cleanup: you deleted the four merged branches, locally and on GitHub, and restored
  `chroma_store/` to the committed demo.
- PR #4's two nits, fixed on `docs/readme-v7.1`: `docs/STUDY_NOTES.md`'s Final
  "What could go wrong" rewrapped, and the resume sub-item in `docs/INTERVIEW_PREP.md`
  starts lowercase like the others.

## Final (2026-12-03): cheat sheet and interview prep

- **What:**
  - `docs/CHEAT_SHEET.md`, one page: the app in four lines, commands with their Groq
    cost, one line per phase, the numbers to remember, locks versus instructions, and
    the Never list.
  - `docs/INTERVIEW_PREP.md`: a summary, resume bullets (long and short), and 14
    interview questions, each answer ending with the files to open.
  - A "Final" section in `docs/STUDY_NOTES.md`, and a layout line in `CLAUDE.md`.
- **Sources:**
  - Eval numbers from `backend/evals/results.md`, and the gold-set breakdown from the
    README.
  - In this file: costs from "Baseline", memory from "Decisions", and the 19 guards from
    "Phase 9 follow-up".
  - The test counts from `pytest -q` and `tests/test_private_library.py`.

  Nothing new was measured, and no number was rounded up. The full eval's 139 calls
  is Phase 0's estimate, and the docs say so.
- **Checks on the docs themselves:**
  - Every function the answers name was grepped in the code: `grade`,
    `_route_after_grade`, `make_llm`, `_is_refusal`, `_readable`, `library_id`, `media`
    and `search`, plus `MAX_RETRIEVAL_ATTEMPTS` and `BUILD`.
  - Every file path they name exists.
  - The study notes' new line ranges were printed and match.
- **Reviewer, first pass: FIX FIRST.** It fact-checked every claim against the code and
  these records.
  - **Two blockers:**
    - The full eval's 139 calls was called "measured", but it is Phase 0's estimate.
    - "GitHub access is read-only" was listed as a lock, though only the MCP server is
      read-only: `git` and `gh` push, and `gh` could merge.
  - **Should-fixes:**
    - "2 calls" holds only for a first answerable question.
    - The 50% refusal score had a second cause, a phrasing with no marker.
    - Two tests use two `TestClient`s each.
    - 3 of the 19 guards had no test until PR #2's review.
    - 4 MB × 100 isn't the +500 MB measured.
    - QUOTA_GUARD acts in `retry.py`.
    - Playwright on the fake app is an instruction.
    - The sources were listed incompletely, and five answers had no "Show:" line.
  - **Eight nits.**

  All were fixed, and `docs/INTERVIEW_PREP.md` was rewritten whole.
- **Reviewer, second pass: OK TO COMMIT.** Its four nits (the test-count sources, a
  split "Show:" line, one first-person resume line, "where it was measured") are done.
- **Offline:** ruff All checks passed, pytest 210 passed.
- **Groq:** zero.

## Phase 9 follow-up shipped (2026-12-03)

- `/ship-feature` (real run): branch `docs/phase9-followups`, 2 commits (`2f9fee9`,
  `da3b21e`), pushed after your yes. Zero Groq.
- PR: https://github.com/Tanmay-Singh-24/courselens/pull/3
- The reviewer said OK TO COMMIT with no blockers or should-fixes and 5 nits (below).
- You merged with "Create a merge commit" at 17:14:23Z: merge commit `bde6cc9` (parents
  `b4925b4` and `da3b21e`), so every phase hash in this file is still valid.
- CI (`test`): the merge came before the PR's run had finished. It then passed at
  17:15:10Z, and the run on `main` for `bde6cc9` passed at 17:15:30Z. Next time, wait
  for the green check: a merge before it lands untested code on the live app.
- Render redeployed the same app: everything in the PR is outside the Docker image.
  Like every deploy, it reset the disk, which clears visitors' uploads. `/api/health`
  at 17:16:13Z: `ok`, build `v7.1-web`.
- The second review's 5 nits, fixed on `docs/final-wrapup`:
  - Two lines that were still about 140 characters, `README.md` (Docker section) and
    this file's "Stale pointers" bullet, are now wrapped. The first round's rewrap had
    only moved the README overflow to the next line.
  - The Secure cookie sentence in "Phase 9 shipped" now gives the reason: uvicorn
    trusts proxy headers only from 127.0.0.1.
  - The redeploy note became the bullet above.
  - `STUDY_NOTES.md` Phase 9 item 10 now says "a real PDF and an audio file … with
    only the model calls stubbed". The audio bytes are fake.
  - The new test's two joined asserts are four separate asserts now, so a failure
    names figures or audio. Every later test moved down two lines; the two the study
    notes cite are now 195 and 276.
- Optional cleanup, three local branches already merged into `main`:

  ```
  git branch -d chore/claude-code-setup feat/private-uploads docs/phase9-followups
  ```

## Phase 9 shipped (2026-12-03)

- `/ship-feature` (real run): branch `feat/private-uploads`, 2 commits, pushed after your
  yes. PR: https://github.com/Tanmay-Singh-24/courselens/pull/2
- CI (`test`): **success**, 16:55:29Z.
- You merged with "Create a merge commit" at 17:05:43Z: merge commit `b4925b4` (parents
  `7644497` and `137737b`), so every phase hash in this file is still valid.
- Render deployed `main` (live by 17:06:52Z). `/api/health`: `ok`, build `v7.1-web`.
- Live checks, read-only and zero Groq:
  - `/api/health` sets no cookie.
  - `/api/library` sets `cl_library` as HttpOnly, SameSite=Lax, one year, and Secure.
    Secure shows the app reads Render's `X-Forwarded-Proto: https` itself
    (`api/main.py:68`): uvicorn trusts proxy headers only from 127.0.0.1, so it still
    sees the request as plain http.
  - The library lists the 5 demo sources and nothing else.
  - `/media/concept_cache.json` is now a 404.
- Optional cleanup: the merged local branch, `git branch -d feat/private-uploads`.

## Phase 9 follow-up (2026-12-03): the shipping review's should-fixes

`/ship-feature`'s reviewer said OK TO COMMIT on PR #2 and left these, done on the local
branch `docs/phase9-followups`. Zero Groq.
- **Stale pointers:** 87b35e8 shifted 20 file:line pointers in `docs/STUDY_NOTES.md`
  (Phases 0, 3, 6 and 7) into `api/main.py`, `graph.py` and `config.py`. Each new
  number was printed from the code before it was written. The Phase 6 sentence "the
  same query `graph.retrieve` runs" now says that holds when no browser id is given.
- **A missing test:** `test_an_uploads_files_land_in_its_own_folder` runs a real PDF (with
  a figure) and an audio file through `dispatch` and the ingestors, with only captioning
  and transcription stubbed. It checks that both files land in the browser's own folder,
  none in the public `figures/` or `audio/`, and that the stored citation paths point
  there. The folder is handed on five times: twice in `dispatch.py` (already guarded by
  `test_upload_media_goes_to_the_browsers_own_folder`) and three times inside the
  ingestors (`audio.py:198`, `pdf.py:249`, `pdf.py:194`). Dropping it at any of those
  three fails the new test (checked), which makes 16 + 3 = 19 guards.
- **Nits:** why the app sees plain http on Render (uvicorn trusts proxy headers only
  from `FORWARDED_ALLOW_IPS`, default 127.0.0.1; checked in 0.49.0; it does not "run
  without `--proxy-headers`"); the MCP server's `library` says "demo library"; the
  README says 210 tests, not 75, and warns that a Docker volume from before v7.1 keeps
  its uploads in the shared demo collection.
- **Checks:**
  - ruff All checks passed, `py_compile` ok, pytest 210 passed (run again after the
    review's fixes).
  - The new test's guard was checked by dropping the folder at each of the three
    ingestor hand-offs, one at a time: each run failed, and the files were restored.
  - `reviewer` on the uncommitted diff: OK TO COMMIT, no blockers. Its should-fix (this
    file's Phase 9 row still said "committed locally") and its nits (name the three
    hand-offs, count the pointers, rewrap two long lines, say "demo library" in the MCP
    `search` docstring too) are done.

## Phase 9 checks (2026-12-03): private uploads per browser

- **The bug:** you uploaded your resume on the live site and saw it on a friend's laptop.
  Cause: one shared collection for every visitor (`backend/store.py`). Two more leaks
  rode along: `/media/concept_cache.json` served the concepts and names of everyone's
  uploads, and the duplicate check said "already in your library" for someone else's
  file. The resume itself was already gone (the Phase 8 deploy reset Render's disk), and
  it was never in git: no file name and no "resume" text in any committed
  `chroma.sqlite3`.
- **The fix:** design and file:line walk-through in `docs/STUDY_NOTES.md`, Phase 9. Files:
  `api/main.py`, `backend/store.py`, `backend/config.py` (+ `BUILD = "v7.1-web"`),
  `backend/graph.py`, `backend/ingest/{dispatch,audio,pdf}.py`, `backend/concept_map.py`,
  one line in `web/index.html` ("Private to this browser."), `media_store/uploads/` in
  `.gitignore` and `.dockerignore`, README roadmap, CLAUDE.md. Unchanged:
  `requirements.txt`, `Dockerfile`, `render.yaml`.
- **Offline:** ruff → All checks passed; `py_compile` → ok; `pytest -q` → **209 passed**
  (189 + 20 in `tests/test_private_library.py`).
- **Guards really tested:** 16 guards broken one at a time (the filter, the tag, the
  write target, the dedup filter, `get_all`'s filter, the search filter, both `/media`
  branches, `Secure`, `/api/ask` passing the id, the thread prefix, the refusal's
  sources, the Course Map's sources, the upload folder, the hashed folder name, the
  fail-closed `is None`). A test failed every time, after one tightening (the refusal
  test first checked only Bob).
- **Same demo path:** with no id, search returned exactly the old
  `vectorstore.similarity_search` result on all 29 gold questions.
- **`/eval fake`:** exit 0; `results.md` and `gold.jsonl` unchanged.
- **UI check** (`courselens-fake` + Playwright, zero Groq), run on both designs: the
  library listed the 5 demo sources and "Private to this browser."; a PDF uploaded in
  the Playwright browser appeared there; a starter question gave a `[FAKE_LLM]` answer
  citing `lecture graph algorithms @ 0:00`; a question about the PDF was answered from it
  with a `private check p.1` citation. A client with no cookie, and one with a made-up
  but well-formed id, saw only the 5 demo sources, and a search for the PDF's text found
  only demo passages. The test upload and its index folder were deleted afterwards.
- **Reviewer, first pass: OK TO COMMIT.** Should-fixes taken: a memo race in `_related`
  made reachable by per-browser label sets; tests for Course Map and refusal isolation;
  `..` tests that never reached the server (now call `M.media` directly) plus symlink
  cases; memory on 512 MB (measured, which changed the design, see Decisions); README.
  Not taken: the `__Host-` cookie prefix, because `onrender.com` is on the Public Suffix
  List (line 15856 of publicsuffix.org's list), so other `*.onrender.com` sites can't set
  our cookie.
- **Reviewer, second pass (on the filtered design): OK TO COMMIT.** Taken: two comments
  left from the first design, `is None` checks so a bad id fails closed, a search test
  where another browser's chunk is the nearest, `_also` renamed `_and_where`.
- **Full eval (the one allowed run; your yes, with `--no-cache`):** `run_evals --full
  --no-cache`, dev flags unset. **Exit 0**, no rate-limit stop. The Phase 0 estimate is
  about 139 Groq calls; the harness prints no total. The eval reads the demo only
  (`library_id=None`), so it measures the same library as before.

  | Metric | grader ON | grader OFF |
  |---|---|---|
  | Retrieval hit-rate@5 | 100% | 100% |
  | Answer keyword match | 100% | 100% |
  | Groundedness (LLM-judge) | 96% (was 100%) | 100% |
  | Refusal accuracy (off-corpus) | 100% | 50% as first scored; 100% after the scorer fix |

  Two findings, neither from this phase (retrieval is unchanged):
  - **D2, grader ON, judged not grounded.** The context says "Collisions are commonly
    handled by chaining." The answer adds what chaining is ("each bucket holds a list…"),
    which is model knowledge, not the lecture. A strict but fair verdict.
  - **OOC1, OOC2, OOC4, grader OFF, counted as not refused.** All three did refuse ("I’m
    sorry, but the course materials … don’t contain …"). `_is_refusal`
    (`backend/evals/run_evals.py:106-121`) looks for `don't contain` with a straight
    apostrophe; `openai/gpt-oss-120b` writes a curly one, and OOC4's "isn’t covered in
    the provided course materials" matches no marker at all. A scorer bug.
- **Scorer fix and re-score (your call: "Fix scorer, re-score"):** `_is_refusal` now
  turns a curly ’ into a straight ' before matching, and "isn't covered" is a marker
  (`backend/evals/run_evals.py:112, 118-120`, same 449 lines, so earlier pointers into the
  file still hold). `test_refusal_detection_catches_generator_phrasings` gains this run's
  OOC1 and OOC4 answers word for word; it fails without the fold. Then `run_evals --full`
  **with** the cache and a dummy `GROQ_API_KEY`, so a missing answer would have failed
  instead of spending: exit 0, no errors, `.cache.json` SHA-256 unchanged (every answer
  and verdict came from this run's cache). **Zero Groq calls.** Result: refusal 100% in
  both modes; everything else as in the table. `results.md` is that re-scored file,
  never edited by hand; D2's 96% stays, as measured.

## Phase 8 shipped (2026-12-03)

- `/ship-feature` (real run): branch `chore/claude-code-setup`, 13 commits, pushed after
  your yes. PR: https://github.com/Tanmay-Singh-24/courselens/pull/1
- CI (`test`): **success**, 14:35:10Z.
- You merged with "Create a merge commit" at 14:37:24Z: merge commit `7644497`, so every
  phase hash in this file is still valid.
- Render deployed `main` (live 14:39:30Z). `/api/health`: `ok`, build `v7.0-web`. The
  live library had the 5 demo sources, and nothing else, since the deploy reset the disk.
- Optional cleanup: the merged local branch, `git branch -d chore/claude-code-setup`.

## Phase 8 follow-up: dry run (2026-12-03)

All zero Groq. You typed `/ship-feature dry-run`; Claude ran it as written.

- **What ships:** on `main`, 13 commits ahead of `origin/main` (Phases 0–8), 35 files.
  Left out: the two `chroma_store/` binaries from local test runs. Nothing else was
  uncommitted.
- **Offline:** ruff → All checks passed; `py_compile` → ok; `pytest -q` → 187 passed.
- **`/eval fake`** (the commits touch `backend/config.py`, `graph.py`, `retry.py`,
  `dev_llm.py`, `ingest/` and `evals/`): **exit 0** under the "wiring check only"
  banner. Retrieval hit-rate 100%; keyword match 50% and refusal 0% come from the canned
  answers (open question 5). `results.md` and `.cache.json` SHA-256 unchanged,
  `.llm_cache/` absent. UI check skipped: nothing in `web/` or `api/`.
- **Reviewer on `origin/main...HEAD`: OK TO COMMIT**, no blockers. With no flag set,
  every `backend/` path behaves as before; the image still gets `backend/`, `api/`,
  `web/` and the demo library; no commit touches `chroma_store/`, `.env`, the eval
  files, `requirements.txt`, `Dockerfile` or `render.yaml`, and no message has a
  Co-Authored-By line.
- **Key scan:** `find_keys.sh` → exit 0.
- **Would use:** branch `chore/claude-code-setup`; no new commit (nothing uncommitted);
  PR title "Claude Code setup: phases 0–8 (hooks, Groq safeguards, evals, reviewer, MCP,
  /ship-feature)".
- **Fixed before the real run (your call: "Fix them first"):**
  - Should-fix: Phase 0's `graph.py` and `run_evals.py` pointers, and Phase 3's
    `run_evals.py` ones, still pointed at the code before Phases 3 and 4 moved it
    (`graph.py` +21 lines). All updated, and each new target line was printed to check
    it. `api/main.py:90-112`, `config.py:107` and `ci.yml:33-40` were still right.
  - Nit: `backend/config.py:117-118` said `FAKE_LLM` blocks "ingestion"; it blocks
    Whisper and figure captions only. Comment-only, same line count.
  - Nit: under `--quick` the rate-limit message said "Progress is cached"; now it says a
    full run resumes from its cache. The `run()` docstring too. Same line count, so
    Phase 4's pointers into `run_evals.py` didn't move.
  - Nit: `find_keys.sh` didn't scan commit messages, though the skill said "every
    commit". Added check 4 (`git log -E --grep`, hashes only) and 2 tests (one with the
    key at the start of the message). Deleting the new line failed both; restored, same
    SHA-256.
- **Checks after the fixes:** ruff → All checks passed; `py_compile` → ok; `pytest -q` →
  **189 passed** (187 + 2); `find_keys.sh` with check 4 → exit 0 on this repo.
- **Reviewer on the fixes: OK TO COMMIT**, no blockers. Taken: "Three scans" → "Four" in
  the Phase 8 notes, this bullet, "checks 3 and 4" in the script's comment, "or any
  FAKE_LLM run" in the `run()` docstring (`main()` passes `cache=None` then too), `run()`
  ends at line 356, the message test compares its output with the commit's own hash, and
  a wrap fix in the Next list.

## Phase 8 checks (2026-12-03)

All zero Groq. Your decisions this session: the name `/ship-feature`, the skill never
merges (you do; a merge into `main` is the deploy), and the 12 local setup commits go out
through the skill on a branch with a PR, as the live check.

- **Docs checked first** (code.claude.com/docs/en/skills): the bundled `ship`,
  `ship-local` and `steward` win over a project skill of the same name, and Claude Code
  doesn't load ours (open question 3, closed). `disable-model-invocation: true` keeps the
  description out of context and blocks the Skill tool. `allowed-tools` pre-approves for
  the invoking turn and restricts nothing. `$ARGUMENTS` carries the mode.
- **Built:** `.claude/skills/ship-feature/SKILL.md`; `scripts/find_keys.sh` (key scan of
  the tree, the staged files and unpushed commits; names only; exit 2 when it can't
  check); `tests/test_ship_skill.py` (3) and `tests/test_find_keys.py` (10);
  `docs/CLAUDE_WORKFLOW.md`; `CLAUDE.md` (layout, a Ship line, the `dry-run` name, the
  push rule, the Secrets rule points at the script); the reviewer's description says
  `/ship-feature`.
- **Offline:** ruff → All checks passed; `py_compile` → ok; `pytest -q` → **187 passed**
  (174 + 13).
- **The guards can fail** (each file restored from a copy, SHA-256 the same):
  `disable-model-invocation: false`, `name: ship`, and `ruff check *` (or `Bash(git push
  *)`) in `allowed-tools` each failed their `test_ship_skill.py` test. In
  `find_keys.sh`: deleting the history scan failed
  `test_a_key_removed_by_a_later_commit_is_still_found`; disabling the `origin/main`
  guard failed `test_without_origin_main_it_refuses_instead_of_passing`; `-l` → `-n`
  (prints the line) failed all 4 then-existing `test_an_untracked_key_…` cases; dropping
  the `sk-` word-start failed `test_a_clean_repo_passes` (the kebab-case line); dropping
  all three git-error exits failed `test_a_broken_git_makes_it_refuse_instead_of_passing`.
  Dropping only the first one didn't: checks 2 and 3 read the same corrupt index and exit
  2 anyway, so the test covers the script as a whole.
- **Live lock:** a Skill-tool call for `ship-feature` (with `dry-run`, so a broken lock
  couldn't change anything) was refused: "cannot be used with Skill tool due to
  disable-model-invocation". It found the skill by name, so the new skill loaded in this
  session without a restart.
- **Key scan facts:** `git diff -G` and `git log -G` take extended regex (`{20,}` works;
  checked in a scratch repo, where the regex source alone didn't match). An `sk-` key at
  the start of a line, added and then removed, was found in history. On this repo, after
  `git fetch`, the script exits 0, which covers the 12 unpushed commits.
- **Facts found:** the repo is **public**; CI runs on `pull_request` and on push to `main`;
  Render deploys only `main` (`render.yaml:11-13`); merge, squash and rebase merges are all
  allowed; `gh` is logged in as `Tanmay-Singh-24`; `/api/health`'s `build` is the
  hand-set `BUILD = "v7.0-web"` (`backend/config.py:20`), not a commit stamp.
- **Reviewer, first pass: FIX FIRST.** The blocker: with only commits ahead of
  `origin/main` (exactly the planned live check), "nothing uncommitted, skip step 6"
  skipped creating the branch, so the push would have failed. Fixed: on `main` it always
  branches, then `git branch -f main origin/main`; it commits only when there are files
  to commit. Should-fixes taken: the history scan (a key added then removed still ships),
  `git status -uall` (a folder showed as one line and would be staged whole), `sk-` in
  the pattern, `gh pr view` before the question, "dry-run changes nothing" was untrue
  (fetch, `chroma_store/`, `.playwright-mcp/`), and four overstated rows in the workflow
  doc (the hook isn't a pure lock, the deny rule covers Node-side code only, `github` is
  hosted, the dev-flag code does ship). Nits taken: exact `allowed-tools` (`ruff check *`
  would pre-approve `--fix`), `retry.py` and `dev_llm.py` in the eval triggers, a
  single-quoted PR title. Not taken: pinning PyYAML (same pattern as Phase 5's test).
- **Reviewer, second pass: OK TO COMMIT**, no blockers. Its two nits, both taken: `sk-`
  must start a word (`ask-the-reviewer-…` matched), and a failing git now gives exit 2
  instead of a quiet pass.
- **`chroma_store/`:** pytest changed `chroma.sqlite3` and `data_level0.bin` again. Not
  committed.
- **Not checked yet:** `/ship-feature dry-run` and a real `/ship-feature`, both typed by
  you. That's the follow-up (above).

## Phase 7 follow-up checks (2026-12-03): live in Claude Code

All zero Groq. A new session started in this folder, so it loaded the current
`.mcp.json`.

- **Check 1, servers connect:** `courselens`, `github` and `playwright` showed as
  "still connecting", then connected by themselves. No approval prompt reached this
  session.
- **Check 2, tool lists:** Claude Code listed **28** `mcp__github__*` tools and **24**
  `mcp__playwright__*` tools. A ToolSearch for create, push, merge, update, delete or
  write found only read tools. The GitHub server offers 29 (a scratch probe built from
  `.mcp.json` like Claude Code; it printed names, annotations and status codes, never
  the token): every one has `readOnlyHint: true`, and the one Claude Code leaves out is
  `ui_get`, which carries `_meta.ui.visibility: ["app"]` (data for MCP Apps UIs, not
  for the model). That explains the gap between the previous session's 29 and the 28
  listed here.
- **Check 3, GitHub reads:** `get_me` → login `Tanmay-Singh-24`. `list_commits` on
  `Tanmay-Singh-24/courselens` → newest `a9ba559` ("Course Map: keep the stats line
  clear…", 2026-11-15), matching that the phase commits aren't pushed yet. Actions
  `list_workflow_runs` → `total_count` 16, newest run #16 (`CI`, push to `main`,
  success).
- **Check 4, Playwright through Claude Code:** `courselens-fake` started with the
  desktop app's preview tool. `browser_navigate` to `http://localhost:8000` showed the
  5 demo sources and the 4 starter questions. Clicking "What is the time complexity of
  Dijkstra's algorithm?" sent `POST /api/ask` → 200, and the page showed `[FAKE_LLM]
  Welcome to lecture 3 …` with a `lecture graph algorithms @ 0:00` citation and the
  trace "0.01s · 0 tokens". `.llm_cache/` was absent before and after. Browser closed,
  server stopped.
- **Check 5, deny rule:** `mcp__playwright__browser_run_code_unsafe` isn't in this
  session's tools at all: ToolSearch `select:` for it → "No matching deferred tools
  found", and a keyword search for "run code unsafe" returned other Playwright tools.
  The 0.0.86 server offers 25 tools (Phase 7 probe) and Claude Code lists 24, the
  missing one being exactly that tool. So the rule stops it before Claude can even
  try a call. (That the deny rule is the cause is inferred from the count; the rule
  wasn't switched off to confirm it.)
- **Offline:** ruff → All checks passed; `py_compile` → ok; `pytest -q` → **174
  passed**.
- **Snag:** the first probe failed with `CERTIFICATE_VERIFY_FAILED` (the venv's
  python.org Python doesn't use the macOS certificate store). Passing `certifi`'s CA
  bundle to `urlopen` fixed it. Scratch only; the repo's one `urllib` call (the
  `Dockerfile` healthcheck) is plain http to localhost, so it can't hit this.
- **Reviewer:** **OK TO COMMIT**, no blockers; no token value anywhere, every
  STUDY_NOTES file:line still right. Should-fix taken: this file wrongly said nothing
  in the repo uses `urllib` (the `Dockerfile` healthcheck does). Nits taken: say what
  the probe printed, mark the deny-rule cause as inferred, "checked against the fake
  app" instead of "fake-only" (nothing stops Playwright opening the live site), and
  clearer wording and wrapping in the Phase 7 notes.
- **`chroma_store/`:** pytest and the local server changed `chroma.sqlite3` and
  `data_level0.bin`, as before. Not committed.

## Phase 7 follow-up (2026-12-03): token from the Keychain

All zero Groq. Your decision this session: `headersHelper` instead of `~/.zshrc`.

- **Free check at session start:** with no token anywhere, `courselens` and
  `playwright` connected and only `github` failed (`400`, "Authorization header is
  badly formatted"). So the no-token check passed; an unexpanded `${VAR}` doesn't
  break the rest of the config.
- **Why `~/.zshrc` was dropped:** compared variable *names* (never values) in the
  running processes. `~/.zshrc` exports `ZSH` and prepends a Ruby gems folder to
  `PATH`. The Claude app process has neither; the Claude Code process it starts has
  the `PATH` entry but not `ZSH`. So `PATH` was seen to arrive and other exports
  weren't, and an exported token wouldn't reach `${GITHUB_PERSONAL_ACCESS_TOKEN}`.
- **Docs checked word for word** (code.claude.com/docs/en/mcp.md, "Use dynamic headers
  for custom authentication"): the command prints a JSON object of string pairs, runs
  in a shell with a 10 s limit on every connect and reconnect, and is never cached;
  dynamic headers override static ones with the same name; for a project `.mcp.json`
  a relative path resolves from the project folder; credential-named variables
  (`TOKEN`, `KEY`, …) are removed from its environment, so read from a credential
  store; it runs only after this exact folder's trust dialog is accepted (a parent's
  trust doesn't count). `~/.claude.json` has `hasTrustDialogAccepted: true` for this
  folder.
- **Changed:** `scripts/github_mcp_headers.sh` (new: read the Keychain item, exit 1
  with a message on stderr if it's missing or empty, else print the `Authorization`
  header); `.mcp.json` (no static `Authorization`; `"headersHelper": "sh
  scripts/github_mcp_headers.sh"`); `tests/test_mcp_config.py` (the helper is the only
  token source; a stand-in `security` checks its output and its failure);
  `CLAUDE.md`, this file and `docs/STUDY_NOTES.md`.
- **Offline:** ruff → All checks passed; `py_compile` → ok; `pytest -q` → **174
  passed** (172 − 1 replaced + 3 new). With no Keychain item, the real helper printed
  `github MCP: could not read a token from the Keychain item 'courselens-github-mcp'`
  and exited `1`; `security` exits `44` for a missing item, which the stub copies.
- **Review:** the reviewer said OK TO COMMIT, no blockers. Its should-fix doubted two
  "what could go wrong" claims; both are word for word in mcp.md and errors.md, so
  they stay, now with their sources. Nits taken: the stub test's `PATH` is only the
  stub's folder (the real `security` can't run and print a real token in a failure
  diff) with a 10 s timeout; a clearer helper message (a locked or denied item gives it
  too); `test_no_token_is_written_in_config_or_helper`; "passed `PATH` but not `ZSH`"
  instead of "copies only `PATH`"; a shorter interview answer. Rechecked after:
  ruff, `py_compile`, 174 passed.
- **The new guards can fail:** a static `Authorization` header put back in `.mcp.json`
  → `test_github_takes_its_token_from_the_keychain_helper` failed; the helper's
  `exit 1` removed → `test_helper_fails_loudly_without_a_keychain_item` failed. Both
  files restored from copies, SHA-256 the same.
- **Token stored:** you created it from the pre-filled link and pasted it into the
  `security add-generic-password` prompt (the first try said "passwords don't match",
  the second went through). Checked without printing it: the item exists, `github_pat_`
  prefix, 93 characters, only `[A-Za-z0-9_]`; the helper's output is valid JSON.
- **Real-token probe** (a scratch script: `.mcp.json`'s static headers merged with the
  helper's output, like Claude Code; prints status codes and names only):
  REST `/user` → `200`, login `Tanmay-Singh-24`; REST Actions runs on `courselens` →
  `200`, `total_count` 16; MCP `initialize` → `200`, `github-mcp-server`; MCP
  `tools/list` → `200`, **29 tools, no write tools** (`actions_get`, `get_me`,
  `list_commits`, `pull_request_read`, `search_code`, …).
- **Not checked in that session:** `github` connecting inside Claude Code. Reconnecting
  it there failed, because a session keeps the `.mcp.json` it started with. The next
  session checked it (section above).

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
3. **Resolved in Phase 8.** **`/ship` name.** The skills docs say the bundled `ship`,
   `ship-local` and `steward` win and a project skill with that name isn't loaded, so
   the skill is `/ship-feature`. The reviewer's description now says so.
4. **Resolved (README update, 2026-12-03): the README line is fixed.** **README
   drift.** The README said every query appends to `query_log.csv` and shows its
   retrieval-attempt count, but only the legacy Streamlit UI does either; the FastAPI
   app shows latency and tokens and never logs. The README now says exactly that.
   Logging from `api/main.py` was not added: it's a live-app change, and still yours
   to ask for.
5. **Resolved in Phase 4, as proposed.** **Fake evals vs the real baseline.** FakeLLM's grader always says
   "relevant", so under `FAKE_LLM=1` off-corpus questions get answered and refusal
   accuracy reads 0%. If `/eval` compares a fake run with the real `results.md`, it
   will report false drops, and a `/ship` dry run would stop at step 3. Proposal:
   `/eval` labels a FAKE_LLM run "wiring check only" and skips the drop comparison.
6. **Resolved in Phase 9.** **Stale eval cache.** The full run used `--no-cache`, so
   every answer and verdict is fresh. `.cache.json` now holds this run's results.
7. **Resolved in Phase 9, option (a).** **Refusal scorer missed curly apostrophes.**
   Grader-OFF refusal read 50% because `_is_refusal` didn't recognise `don’t contain`
   or "isn’t covered", though all three answers refused. Fixed with a test, then
   re-scored from the run's cache with zero Groq calls (Phase 9 checks).
