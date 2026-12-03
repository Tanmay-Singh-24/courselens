# CourseLens interview prep

The summary of the project, resume bullets, and the questions you're likely to get, with
answers drawn from this repo. Every number here was measured in this repo, or is marked
as an estimate. The sources:
- **Eval:** `backend/evals/results.md` and the README.
- **Costs, memory and guards:** `docs/SETUP_PROGRESS.md`.
- **Test counts:** `docs/SETUP_PROGRESS.md` (75, 210) and the isolation tests (21).

Quote the numbers only as they're written there. The quick reference is
`docs/CHEAT_SHEET.md`.

## Summary

**CourseLens** is a multimodal RAG study tool, live at https://courselens.onrender.com. It
turns lecture recordings, YouTube videos and slide PDFs, including their figures, into
one searchable library. Answers cite their sources, and a citation is actionable: click
it and the audio jumps to the cited second, or the cited figure opens inline. A
corrective-RAG grader decides whether the retrieved context really answers the question,
retries once with a reformulated query, and otherwise refuses and says what the library
does cover. An eval harness measures retrieval, groundedness and refusals, with the
grader switched on and off. It runs on Render's free 512 MB plan.

**The Claude Code setup (Phases 0–9)** made the project safe to change quickly with an
AI coding agent:
- **Measure first (0):** what the tests and evals do today, and what Groq costs.
- **Rules (1):** `CLAUDE.md`, with the budget and the checks.
- **A test gate (2):** lint and tests after every edit, reported back to the agent.
- **Free development (3, 4):** a fake model, a reply cache and a quota guard, so workflow
  tests cost nothing; a 6-question eval for quick regression checks.
- **Review (5):** a read-only reviewer subagent whose Bash is locked down by a hook.
- **Tools (6, 7):** an MCP server for the app's own library, GitHub's MCP server
  (read-only) and Playwright's.
- **Shipping (8):** a `/ship-feature` skill that runs every check, scans for keys, and
  opens a PR only after a yes. It never merges, because a merge to `main` is the deploy.
- **A real feature (9):** a privacy bug on the live site, fixed and shipped end to end
  through that pipeline.

The offline test suite went from 75 tests to 210, and CI runs it on every PR.

## Resume bullets

Pick 2–4. Each one is something you can defend for five minutes.

- Built and deployed **CourseLens**, a multimodal RAG study tool (LangGraph, ChromaDB,
  FastAPI, Groq Whisper and vision models). It ingests lecture audio, YouTube and slide
  PDFs with figures, and answers with citations that jump to the exact timestamp, page or
  figure. It runs on a 512 MB free host by embedding with ONNX Runtime (fastembed)
  instead of PyTorch.
- Added a **corrective-RAG grader** and an **eval harness**:
  - the grader grades the context, reformulates and retries once, then gives a
    deterministic refusal if the context still doesn't answer;
  - the gold set is hand-labelled: 23 corpus and 6 off-corpus questions;
  - it measures hit-rate@5, LLM-judged groundedness and refusal accuracy, with and
    without the grader. The last full run scored 100% hit-rate@5 and 96–100%
    groundedness;
  - found and corrected two artifacts in refusal scoring. One counted only the
    grader's own refusal wording. The other missed curly apostrophes and one phrasing.
- Fixed a **privacy leak** on the live site, where visitors could see each other's
  uploads:
  - a random per-browser id in an HttpOnly cookie, with every uploaded chunk tagged by it;
  - one filtered vector collection, chosen after measuring memory: a collection per user
    cost +500 MB at 100 browsers on a 512 MB host, one filtered collection +139 MB;
  - hashed media folders and path-checked file serving;
  - 21 tests, with each of 19 guards broken on purpose to prove a test catches it.
- Set up an **AI-assisted development workflow** with Claude Code:
  - project rules, and a lint-and-test hook after every edit;
  - a read-only reviewer subagent with an allowlist-based command guard;
  - a custom MCP server for zero-cost retrieval checks, plus GitHub's MCP server
    (read-only) and Playwright's;
  - dev-only fake-model, cache and quota flags;
  - a human-started ship skill that runs checks, review and a key scan before opening a
    PR.

  The offline suite grew from 75 to 210 tests, with CI on every PR.

**Short version** (two lines):
- Built and deployed a multimodal RAG study tool (LangGraph, ChromaDB, FastAPI, Groq)
  with timestamp- and figure-level citations, a corrective-RAG grader, and an eval
  harness with a grader ablation.
- Developed it with an AI coding agent under guardrails I designed: a test hook, a
  read-only reviewer, a custom MCP server, zero-cost fake-model testing, and a ship skill
  that stops at the PR.

## Interview questions

### 1. Walk me through CourseLens.

A student drops in a lecture recording or a slide deck. Audio goes through Whisper with
timestamps, PDF text is split page by page into chunks, and figures are captioned by a
vision model so they're searchable too. Everything is embedded locally and stored in
Chroma. A question goes through a LangGraph flow: rewrite it, retrieve the top 5 chunks,
grade whether they answer it, then generate an answer with citations. Each citation is a
link to the second of audio, the page or the figure.
*Show:* `backend/graph.py`, `backend/ingest/`, the live site.

### 2. What's agentic about it?

Only the grader. After retrieval, a model call judges whether the context answers the
question. If not, the graph reformulates the query and retries once. If the context
still doesn't answer it, the graph refuses with a fixed message that lists what the
library covers. Ingest routing is just file-extension matching, and I say so in the
README, because calling a switch statement an agent would be dishonest.
*Show:* `grade` and `_route_after_grade` in `backend/graph.py`, `MAX_RETRIEVAL_ATTEMPTS`
in `backend/config.py`.

### 3. How do you know the answers are good?

There's an eval harness over a hand-labelled gold set: 23 questions answered by the
corpus (16 audio, 4 slide text, 3 figures) and 6 that aren't, 3 of them near-miss traps
like A* search. It measures whether the right source is in the top 5, whether the answer
has the expected keywords, whether every claim is grounded (an LLM judge), and whether
off-corpus questions are refused. It runs everything with the grader on and off. The
corpus is small and clean, so I treat the numbers as a regression floor, not a
benchmark.
*Show:* `backend/evals/run_evals.py`, `gold.jsonl`, `results.md`.

### 4. Tell me about a time a metric misled you.

Twice.
- **The ablation claim:** the README once claimed the grader took refusal accuracy from
  0% to 100%. When I audited it, only the grader's exact refusal template counted as a
  refusal, so the generator declining in its own words scored as hallucinating.
- **The 50% refusal score:** later, a full run showed 50% refusal with the grader off.
  The answers had refused. But the model now writes a curly apostrophe in "don’t", and
  the scorer only matched a straight one; one more answer used a phrasing ("isn’t
  covered") that matched no marker at all. I fixed both, with a test built from the real
  answers. Then I re-scored from the run's cache, so it cost no extra API calls.

I never edited the results file by hand.
*Show:* `_is_refusal` in `backend/evals/run_evals.py`, the README's "Ablation" section.

### 5. Tell me about a production bug you fixed.

A file I uploaded on the live site showed up on a friend's laptop. Every visitor shared
one vector collection. I also found that a media URL served the names and concepts of
everyone's uploads, and that the duplicate check told one visitor about another's files.
- **The fix:** each browser gets a random id in an HttpOnly cookie, and every uploaded
  chunk is tagged with it. Every read of the uploads goes through one function,
  `_readable`, which returns the shared demo plus only that id's chunks. Upload media
  goes to a folder named by a hash of the id, so the id never appears in a URL.
- **Shipping and checking it:** I shipped it as a PR with CI. After the deploy I
  confirmed live that a fresh browser sees only the demo.

*Show:* `backend/store.py` (`_readable`), `api/main.py` (`library_id`, `media`),
`tests/test_private_library.py`.

### 6. Why one shared collection with a filter, and not one per user?

I measured both on a copy of the store, with 100 browsers:
- **A collection per browser:** +500 MB. Chroma kept each queried collection's index in
  memory, about 4 MB more for each browser, and never released it. That's on a 512 MB
  host. Its LRU cache setting didn't change that in the version I use.
- **One filtered collection:** +139 MB, nearly all of it the first load.

The cost is that isolation now depends on every read of the uploads going through the
filter. That's why there's a single read function, and a test for each read path.
*Show:* `_readable` in `backend/store.py`, "Decisions" in `docs/SETUP_PROGRESS.md`.

### 7. Why a cookie and not a login?

A study tool for a demo doesn't need accounts, and a login brings passwords, resets and a
database. The cookie is random (uuid4), HttpOnly so scripts can't read it, SameSite=Lax,
and Secure behind HTTPS. The trade-off is that the cookie is the only key: clear it and
the uploads become unreachable, and anyone with the same browser profile sees them. One
detail: uvicorn doesn't trust Render's proxy headers by default, so the app reads
`X-Forwarded-Proto` itself to decide on Secure, and I confirmed the Secure flag on the
live cookie.
*Show:* `library_id` in `api/main.py`; in `tests/test_private_library.py`,
`test_the_cookie_is_secure_behind_an_https_proxy`.

### 8. How did you test that the isolation really works?

The tests play two browsers, Alice and Bob, and check that neither sees the other's
uploads anywhere:
- the library, search and answers;
- refusals and the Course Map;
- the duplicate check, media URLs and conversation memory.

Two of them use two FastAPI `TestClient`s, each with its own cookie jar.

Then I broke each guard on purpose, one at a time, and checked that a test failed:
- **16 guards** went first: the filter, the tag, the write target, the media checks, the
  Secure flag and so on. When the refusal test didn't fail at first, because it only
  checked one browser, I tightened it.
- **3 more** came from the review of the PR: dropping the upload's folder inside the
  ingestors had no test at all. A new test now fails for each of them, which makes 19.

*Show:* `tests/test_private_library.py`.

### 9. How do you work with an AI coding agent without losing control?

By deciding what's a lock and what's an instruction.
- **Locks hold no matter what the agent decides.** The reviewer has no edit tools and a
  command guard. The GitHub MCP server is read-only. The ship skill can only be started
  by me.
- **Instructions it follows, backed by the permission prompt:** fix what the test hook
  reports, ask before spending API calls, never merge.

I wrote that split down, including where something is only an instruction. For example,
the agent pushes branches and opens PRs with `git` and the `gh` CLI, and `gh` could
technically merge.
*Show:* `docs/CLAUDE_WORKFLOW.md`, section 4.

### 10. How did you keep API costs near zero while building all this?

Three dev-only switches, all off in production. With none set, `make_llm()` returns the
exact production chat model.
- **`FAKE_LLM`:** canned replies that the real parsers accept. It also blocks Whisper
  and the vision model.
- **`LLM_CACHE`:** replays any request it has seen before (same model, params and
  messages).
- **`QUOTA_GUARD`:** stops after two retries on a rate limit.

Every workflow test, MCP check and UI check ran on the fake model. The one real full eval
was announced with its estimated cost (about 139 calls) and run once.
*Show:* `make_llm` in `backend/graph.py`, `backend/dev_llm.py`, `backend/retry.py`.

### 11. What's MCP, and why did you write your own server?

MCP is a standard way for an AI app to call tools in a separate process. My server gives
Claude Code three tools over the course library: list the sources, show the raw chunks
retrieval returns for a query with their distances, and run the full question flow. The
last one refuses unless the server started with the fake model. So the agent can check
retrieval for any question for free, instead of guessing or spending API calls.
*Show:* `mcp_server/server.py`, `.mcp.json`.

### 12. How do you keep secrets out of the repo?

- **Where keys live:** the Groq key only in `.env` or the shell. The GitHub token only in
  the macOS Keychain: a small helper script reads it when the MCP connection opens, so
  the config file never holds it.
- **Before a push:** a scan checks the working tree, the staged files and every unpushed
  commit and commit message, because a key added and then deleted is still in history.
  It prints file names and commit hashes, never the matching line.
- **Tests:** they cover the scan in throwaway repos, and check that no token appears in
  the config.

*Show:* `scripts/find_keys.sh`, `tests/test_find_keys.py`, `tests/test_mcp_config.py`.

### 13. How did you make a reviewer agent that really can't change anything?

It has no edit tools, and a hook runs before every shell command it tries. The hook
allows only six read-only git subcommands, and only commands made of plain characters.
When I tested it, the reviewer itself found a hole: brace expansion let `git diff` write
a file. Testing turned up a second, zsh process substitution. So I switched from a
blocklist to a character allowlist. If the guard script crashes, the command is blocked,
not allowed.
*Show:* `scripts/reviewer_guard.py`, `tests/test_reviewer_guard.py`.

### 14. What's weak, and what would you do next?

- **Uploads:**
  - The cookie is the only key to a library.
  - There's no "delete my upload" button.
  - Uploads disappear on every redeploy, because Render's free disk resets.
- **Eval:** the gold set is small, so 100% means "no regressions", not "great".
- **Merging:** "never merge" is an instruction, not a lock. A narrower token for `gh`
  would make it one.
- **Next:**
  - a delete button and persistent storage for uploads;
  - a larger, harder gold set;
  - real accounts if this ever has users.

*Show:* "What could go wrong" in each `docs/STUDY_NOTES.md` section.
