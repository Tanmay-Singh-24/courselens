# Working on CourseLens with Claude Code

A one-page map of the Claude Code setup: what loads when a session starts, how a change
gets from an idea to the live app, what each step costs in Groq, and what stops each
mistake. The rules themselves live in `CLAUDE.md`; this page shows how they fit together.

## 1. What loads when a session starts

Open the session in the `CourseLens` folder. Project settings, skills, the subagent and
`.mcp.json` load from the folder the session starts in.

| File | What Claude gets from it | Phase |
|---|---|---|
| `CLAUDE.md` | The rules, the check commands and the Groq budget | 1 |
| `.claude/settings.json` | The after-edit hook (ruff + pytest after every `.py` edit) and the deny rule for Playwright's `browser_run_code_unsafe` | 2, 7 |
| `.claude/skills/eval/SKILL.md` | `/eval [quick\|fake\|full]`: run the evals, cost first | 4 |
| `.claude/agents/reviewer.md` | The `reviewer` subagent: read-only review of a diff | 5 |
| `.mcp.json` | Three MCP servers: `courselens` (library and search), `github` (read-only), `playwright` | 6, 7 |
| `.claude/launch.json` | `courselens-fake`: the web app on port 8000 with `FAKE_LLM=1` | 7 |
| `.claude/skills/ship-feature/SKILL.md` | `/ship-feature [dry-run]`: checks, review, key scan (`scripts/find_keys.sh`), branch, push, PR | 8 |

## 2. From an idea to the live app

```mermaid
flowchart TD
    A["Plan the change"] --> B["Edit code"]
    B -->|"hook: ruff + pytest"| B
    B --> C["Look: courselens search,<br/>Playwright on courselens-fake"]
    C --> D["/eval fake<br/>(/eval quick on your yes)"]
    D --> E["/ship-feature dry-run"]
    E --> F["/ship-feature"]
    F -->|"your yes"| G["Branch pushed, PR open"]
    G --> H["CI runs on the PR<br/>(read through github MCP)"]
    H -->|"you click Merge"| I["Render redeploys main"]
    I --> J["/api/health"]
```

1. **Plan.** Say what should change. For anything over a few lines, ask for a plan first.
2. **Edit.** After every `.py` edit the hook (`scripts/after_edit.sh`) runs ruff on the
   file and the whole pytest suite. A failure comes back to Claude straight away, and
   `CLAUDE.md` says to fix it before moving on.
3. **Look.** `mcp__courselens__search` shows the raw chunks retrieval returns for a
   question. For a UI change, start `courselens-fake` and use Playwright on
   `http://localhost:8000`. Both are free.
4. **Eval.** If retrieval, a prompt, the grader or ingestion changed, run `/eval fake`
   (free, proves the wiring) and, if you want a quality number, `/eval quick` (18 Groq
   calls, it asks first).
5. **Dry run.** `/ship-feature dry-run` runs everything `/ship-feature` checks
   (offline checks, eval or UI check when relevant, the reviewer, the key scan) with no
   branch, commit, push or PR. It says which branch name, commit message and PR title it
   would use. Like any local run, its checks may touch `chroma_store/`.
6. **Ship.** `/ship-feature` runs the same checks. If you're on `main`, it moves the work
   to a new branch and points local `main` back at `origin/main`. It commits, then asks
   "Push `<branch>` and open this PR?". On your yes it pushes the branch with `git` and
   opens the PR with `gh`, then reads CI once through the `github` MCP server. Running it
   again on the same branch pushes to the same PR.
7. **Merge (you).** On GitHub, once CI is green. Merging into `main` is the deploy:
   Render rebuilds the Docker image and replaces the live app. Claude never merges. If
   docs cite this branch's commit hashes, as `docs/SETUP_PROGRESS.md` does, pick "Create
   a merge commit": squash and rebase give the commits new hashes.
8. **After the merge.** Render's dashboard shows when the deploy finishes. Then
   `https://courselens.onrender.com/api/health` (free) should answer `"status": "ok"`.
   Its `build` field is `BUILD` in `backend/config.py`, set by hand, so it only changes
   when someone bumps it. Locally, `git switch main && git pull` before the next change.

`/ship-feature` can't be started by Claude: `disable-model-invocation: true` hides it
from Claude, so only you typing it runs it. It's not called `/ship` because the
desktop app's bundled `/ship` reserves that name, and a project skill called `ship`
isn't loaded at all.

## 3. What each step costs in Groq

| Step | Groq calls |
|---|---|
| Editing, the hook, the test suite, ruff | 0 |
| `courselens` MCP: `library`, `search`, `ask` (`ask` refuses unless `FAKE_LLM=1`) | 0 |
| Playwright against `courselens-fake` | 0 |
| `/eval fake` | 0 |
| `/eval quick` | 18 (about 12k–20k tokens), asks first |
| `/eval full` | 139 (about 105k–165k tokens), once in the setup build, asks first |
| The `reviewer` subagent | 0 |
| `/ship-feature` (both modes) | 0, unless you ask it for a real `/eval quick` |
| `github` MCP, CI (dummy key, offline tests) | 0 |
| The live site: a question, an upload, the Course Map | 2 per question; Whisper or vision per upload; 1 per source without cached concepts |

Groq's free tier is per account and the live app shares it, so every real call is
announced with its count before it runs.

## 4. What stops each mistake

Some of these are locks, which hold whatever Claude decides. The rest are instructions,
which Claude follows, backed by the permission prompt.

| Mistake | What stops it | Kind |
|---|---|---|
| A broken edit stays in | The after-edit hook runs ruff + pytest after every Edit and Write and shows Claude any failure; fixing it is a `CLAUDE.md` rule. An edit made through Bash skips the hook, but CI runs the same checks on the PR | Lock (the checks run) + instruction (fix it) |
| The reviewer edits what it reviews | No Edit or Write tools; `scripts/reviewer_guard.py` blocks every Bash command but one read-only git command | Lock |
| Claude writes to GitHub through MCP | Fine-grained read-only token, and `X-MCP-Readonly: true` hides write tools | Lock |
| Playwright runs code in Node on your Mac | Deny rule on `browser_run_code_unsafe` (page JavaScript through `browser_evaluate` is still allowed) | Lock |
| A key gets pushed | `scripts/find_keys.sh` (tree, staged files, unpushed commits and their messages; tested in `tests/test_find_keys.py`) runs in `/ship-feature` steps 5 and 6; the reviewer checks too | Scan, run by instruction |
| Claude starts `/ship-feature` by itself | `disable-model-invocation: true` (the Skill tool refuses it) | Lock |
| A push or PR without your OK | `/ship-feature` asks in chat. Push and `gh` aren't in its `allowed-tools`, so in the default permission mode, and unless your own settings allow them, the permission prompt still applies | Instruction + prompt |
| Claude merges (deploys) | `/ship-feature`'s Never list and this page. `gh` is logged in with a token that could merge, so this is not a lock. A deny rule for `gh pr merge` would be a speed bump (`gh api` can merge too); a narrower token for `gh` would be a lock | Instruction |
| Real Groq spent by accident | `CLAUDE.md` and `/eval` ask first; `FAKE_LLM=1` for every workflow test | Instruction + flag |

## 5. Where each piece runs

- **Only on your Mac:** the hook, both skills, the reviewer, the `courselens` and
  `playwright` MCP servers, the venv, `.llm_cache/` and `.playwright-mcp/`. The `github`
  server is GitHub's own (`https://api.githubcopilot.com/mcp/`); only the connection and
  its `headersHelper` run here.
- **GitHub Actions** (`.github/workflows/ci.yml`): ruff, `py_compile` and pytest with a
  dummy Groq key, on every push to `main` and every pull request.
- **Render:** the Docker image. `.dockerignore` leaves out `.claude/`, `.mcp.json`,
  `mcp_server/`, `scripts/`, `tests/`, `docs/` and `.github/`, so none of the Claude
  Code tooling reaches the live app. The Phase 3 dev-flag code in `backend/`
  (`dev_llm.py`, the flags in `config.py`) does ship, switched off. Only a merge into
  `main` redeploys it.

## 6. When something goes wrong

- **`/ship-feature` isn't in the `/` menu:** a new skill can take a moment to show up.
  If it still doesn't, start a new session in this folder.
- **The hook reports a failure:** fix it before the next edit. The message names the
  ruff rule or the failing test.
- **The reviewer says `FIX FIRST`:** `/ship-feature` stops before committing. Fix the
  blockers, then run it again.
- **CI fails on the PR:** read the failing job's log with the `github` MCP server
  (`get_job_logs`), fix it, and run `/ship-feature` again. It pushes to the same branch
  and the PR picks the fix up.
- **`github` MCP fails to connect:** run `sh scripts/github_mcp_headers.sh >/dev/null`
  in a terminal. Exit 0 means the Keychain token is readable, so look at folder trust or
  token expiry next (`docs/SETUP_PROGRESS.md`, "Next session: do first").
