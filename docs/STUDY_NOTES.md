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
