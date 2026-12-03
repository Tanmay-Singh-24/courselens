# 🎓 CourseLens

![CI](https://github.com/Tanmay-Singh-24/courselens/actions/workflows/ci.yml/badge.svg)

**Chat with your whole course.** Ingest lecture recordings, slide PDFs, and their
figures into one searchable knowledge base, then ask questions and get grounded
answers where **every citation is actionable** — click a source and the audio
jumps to the exact moment, or the referenced figure appears inline.

CourseLens is a multimodal, *agentic* RAG study tool built with LangGraph — a
RAG backbone expanded to cross modalities and to cite its sources by timestamp.

**Highlights**
- 🎧 **Multimodal ingest** — audio, YouTube, and slide PDFs (incl. figures) in one knowledge base
- 🔗 **Actionable citations** — click to seek audio/video to the exact second, or view the cited figure inline
- 🧠 **Corrective-RAG grader** — grades retrieval relevance, retries with a reformulated query, and refuses deterministically instead of trusting the generator's judgment
- 📊 **Measured, not vibes** — an eval harness with retrieval hit-rate, groundedness, and a grader ablation
- 🗺️ **Course Map** — an interactive concept graph over your whole course, with bridges where two lectures meet
- 🔒 **Private uploads** — each browser sees the shared demo library plus only its own files, with no login
- ⚙️ **Instrumented** — per-query latency + token usage

> **Status: V7.1** — audio + PDF (text & figures) ingestion, a
> **corrective-RAG grader** (retry-then-refuse), an **eval harness** (hit-rate,
> groundedness, grader ablation), **per-query instrumentation** (latency + tokens),
> a **Course Map** concept graph, a responsive **web frontend** (FastAPI + plain
> JS) that replaced the original Streamlit UI, and **private uploads** per browser. See
> [`BUILD_PLAN.md`](BUILD_PLAN.md) for the roadmap, [`DEVLOG.md`](DEVLOG.md) for the
> build history, and [`PROJECT_OVERVIEW.md`](PROJECT_OVERVIEW.md) for a plain-language
> explanation.

---

## Architecture

```mermaid
flowchart TD
    subgraph Ingest["Ingest — multimodal → text"]
        A["Audio / YouTube"] -->|Whisper + timestamps| T1["Transcript chunks"]
        P["PDF"] --> T2["Page-text chunks"]
        P -->|figures → vision caption| T3["Figure-caption chunks"]
    end
    T1 --> E["MiniLM embeddings<br/>(fastembed, ONNX)"]
    T2 --> E
    T3 --> E
    E --> V[("ChromaDB")]

    subgraph Answer["Answer — agentic RAG (LangGraph)"]
        Q["Question"] --> RW["rewrite"] --> RT["retrieve top-5"] --> GR{"grade:<br/>relevant?"}
        GR -->|yes| GE["generate cited answer"]
        GR -->|no · retry| RW2["reformulate"] --> RT
        GR -->|no · give up| NF["refuse + list library"]
    end
    V --> RT
    GE --> UI["Actionable citations:<br/>audio seek · YouTube deep-link · inline figure"]
```

Two things are worth calling out honestly:

- **Ingest routing is plain code, not an "agent"** — it's file-extension matching.
- **The genuinely agentic layer is the corrective-RAG grader** (V3): after retrieval
  it judges relevance and, if the context doesn't answer the question, reformulates
  and retries (capped) — then refuses rather than hallucinating. Every LLM call in a
  turn (rewrite + grade + retries + generate) is metered for latency and tokens.

## Screenshots

> Add captures to `docs/` (`chat.png`, `course-map.png`), then uncomment the block
> below to render them. Worth capturing: a cited answer with the **Sources** audio
> player, an answer rendering a slide **figure inline**, the **Course Map**, and the
> **eval table**.

<!-- Uncomment once the images exist in docs/:
| Chat — deep-linked citations | Course Map |
|---|---|
| ![Cited answer with audio seeked to the moment](docs/chat.png) | ![Concept graph over the course](docs/course-map.png) |
-->


## Tech stack

- **LangGraph** — orchestrates rewrite → retrieve → generate as a stateful graph
- **Groq Whisper** (`whisper-large-v3`) — audio transcription with timestamps
- **Groq** (`openai/gpt-oss-120b`) — rewriting, generation, grading, eval judge
- **Groq vision** (`qwen/qwen3.8-27b`) — figure captioning so images are searchable
- **PyMuPDF** — PDF text + embedded-figure extraction
- **ChromaDB** + **fastembed** (`all-MiniLM-L6-v2` on ONNX Runtime, no PyTorch) — vector store
- **imageio-ffmpeg** — bundled ffmpeg for audio conversion/splitting (no system install)
- **yt-dlp** — YouTube audio extraction (local-only bonus)
- **FastAPI** + **uvicorn** — JSON API (`api/main.py`) that also serves the frontend
- **Plain HTML/CSS/JS** (`web/`, no build step) — chat UI and a custom canvas Course Map
- *(legacy)* **Streamlit** — the original UI, still runnable via `streamlit run frontend/app.py`

## Setup & run

**Prerequisites:** Python 3.10+, a free [Groq API key](https://console.groq.com).

```bash
python -m venv venv
source venv/bin/activate            # Windows: venv\Scripts\activate
pip install -r requirements.txt

cp .env.example .env                # then edit .env and set GROQ_API_KEY
uvicorn api.main:app --port 8000
```

Open http://localhost:8000. The repo ships a small demo library (three lectures,
two slide decks), so you can ask straight away. Add your own lecture (audio file,
PDF or, locally, a YouTube URL) in the sidebar. Answers cite their sources inline;
click a source card to play the audio from the exact cited moment or open the
cited figure.

**Course Map** tab: concepts cluster around the lecture or deck they come from.
Concepts taught in two sources sit between the clusters as split-colour nodes, and
bold purple **bridges** link related ideas across different sources. Click a concept
for related ideas, the passages where it comes up (playable), and a one-click
"Ask CourseLens about it".

The sidebar **Library** reads from the vector store: the demo library plus
everything you've uploaded in this browser, including after a page refresh or in a
later session. Uploads are private to the browser that added them. Each browser gets
a random id in an HttpOnly cookie, with no login, and another browser never sees
your files.

**API:** `GET /api/health`, `GET /api/library`, `POST /api/ask`, `POST /api/ingest`,
`POST /api/ingest/youtube`, `GET /api/course-map`, `GET /api/concept?name=`.
Interactive docs at `/docs`.

> ffmpeg is bundled via `imageio-ffmpeg`, so no separate install is needed. A
> 60–90 minute lecture is transcoded to FLAC and split automatically before
> transcription.

## Evaluation

CourseLens ships with an eval harness that turns the labeled test corpus into real
numbers — it doesn't just *work*, it's *measured*.

```bash
# ingest the test corpus, then evaluate (grader on vs off)
python -m backend.evals.run_evals --ingest
```

It reports, over a hand-labeled gold set ([`backend/evals/gold.jsonl`](backend/evals/gold.jsonl)):

- **Retrieval hit-rate@5** — is the correct source in the top-5 (timestamp ±60s / page ±1)?
- **Answer keyword match** — cheap correctness check
- **Groundedness** — LLM-as-judge: is every claim supported by the retrieved context?
- **Refusal accuracy** — do off-corpus questions get declined, not hallucinated?
- **Ablation** — the corrective-RAG grader **on vs off** on identical inputs

Results are written to `backend/evals/results.md`. The gold set covers **23 corpus
questions** (16 audio, 4 slide-text, 3 figure) plus **6 off-corpus** refusal checks —
3 blatant ("capital of France?") and 3 **topically-adjacent traps** (A\* search,
insertion sort, red-black trees: material the corpus is *near* but doesn't cover,
where a model is tempted to answer from its own knowledge).

**Current numbers** (full fresh run, 2026-12-03): retrieval hit-rate@5, keyword
match and refusal accuracy are **100% in both grader modes**; groundedness is
**100% with the grader off and 96% with it on**. The 96% is one question (D2): the
lecture only says collisions are "handled by chaining", and the answer went on to
explain chaining from the model's own knowledge, which the judge rightly flagged.
The corpus is small and clean — treat these as a regression floor, not a benchmark.

**Ablation — measured honestly:** an earlier version of this README claimed the
grader took off-corpus refusal accuracy from **0% → 100%**. Auditing showed that
number was an artifact of the metric: only the grader's exact refusal template
counted as a refusal, so the grader-off baseline — which declined in its own
words ("the provided context does not mention…") — was scored as hallucinating.
With honest refusal detection, the temperature-0 generator already declines every
off-corpus question, including the adjacent traps. What the grader actually buys
is **structural, not statistical**: a *deterministic* refusal path that doesn't
depend on the generator's judgment (or survive a model swap by luck), a bounded
reformulate-and-retry loop that can rescue marginal retrievals, and a refusal
message that tells the user what the library *does* cover.

## Tests & CI

The deterministic core — transcript chunking, grader parsing/routing, citation
filtering, eval scoring, concept-graph assembly, and the PDF figure pipeline
(vision stubbed), plus the HTTP API (routing, the media path guard, error
messages) — is covered by an **offline pytest suite** (210 tests, no API
calls, runs in seconds):

```bash
pytest -q
```

Every pull request and every push to `main` runs **lint (ruff) → compile → tests**
via GitHub Actions ([`ci.yml`](.github/workflows/ci.yml)); a
[`Jenkinsfile`](Jenkinsfile) defines the same gate for a Jenkins server.

## Developing with Claude Code

The repo carries a Claude Code setup that keeps an AI coding agent safe and cheap to
work with:
- **Rules:** project rules in [`CLAUDE.md`](CLAUDE.md).
- **A test gate:** lint and the test suite run after every Python edit Claude makes.
- **Review:** a read-only reviewer subagent.
- **Free testing:** a fake-LLM mode, so workflow tests make no Groq calls.
- **Tools:** an MCP server for the course library, plus GitHub's (read-only) and
  Playwright's.
- **Shipping:** a `/ship-feature` command that runs every check and stops at the pull
  request, because merging is the deploy.

Start with [`docs/CLAUDE_WORKFLOW.md`](docs/CLAUDE_WORKFLOW.md) (how it fits together)
and [`docs/CHEAT_SHEET.md`](docs/CHEAT_SHEET.md) (commands and numbers on one page).
[`docs/STUDY_NOTES.md`](docs/STUDY_NOTES.md) explains each piece.

## Instrumentation

Every answer in the web UI shows its **latency and total token usage** — cheap
observability for tuning and cost tracking. The legacy Streamlit UI also shows the
retrieval-attempt count and appends a row to `query_log.csv`; the web API doesn't log.

Per-turn cost is bounded: the conversation history sent to the model is capped
(`MAX_HISTORY_MESSAGES` in [`backend/config.py`](backend/config.py), default 10
messages ≈ 5 Q&A turns), so long study sessions don't get slower and costlier
with every question. The full conversation is still kept in the graph state.

## Deploy (Render — the live demo)

Free Docker hosting, no card. The image fits the 512 MB free tier because
embeddings run on ONNX Runtime (fastembed) instead of PyTorch.

1. On [render.com](https://render.com): **New → Blueprint**, pick this repo.
   [`render.yaml`](render.yaml) defines the service.
2. Paste your `GROQ_API_KEY` when asked. It's stored in Render, not in git.
3. Every push to `main` redeploys.
4. **Keep it awake:** free services sleep after 15 idle minutes. A free uptime
   monitor (e.g. UptimeRobot) requesting `https://<your-app>.onrender.com/api/health`
   every 5 minutes keeps it always on; Render's 750 free hours a month cover a
   full month of one service.

Uploads are private to the browser that added them and live on the container's disk,
so they reset on each redeploy; the demo library is built into the image and is always
there.

## Deploy (Docker)

Runs anywhere that runs containers (Render, Railway, Fly.io, Cloud Run).
The server listens on `$PORT` when the host sets it, else 8000.

```bash
docker build -t courselens .
docker run -p 8000:8000 -e GROQ_API_KEY=gsk_your_key \
  -v courselens-vectors:/app/chroma_store \
  -v courselens-media:/app/media_store courselens
```

The image ships the embedding model (no slow first boot) and the demo library. The
volumes persist uploads across restarts; without them the disk resets to the demo
library on every restart. A volume created before v7.1 still holds its uploads in the
shared demo collection, visible to every browser: start fresh volumes when upgrading.
A `HEALTHCHECK` polls `/api/health`. YouTube ingestion is off by default in containers
(datacenter IPs are blocked by YouTube); re-enable from a home IP with
`-e ENABLE_YOUTUBE=1`. ffmpeg is bundled through `imageio-ffmpeg`.

## Roadmap

| Version | Adds |
|---|---|
| **V1** ✅ | Audio → timestamped, deep-linked RAG |
| **V2** ✅ | PDF text + figures (vision captions, figures shown inline) |
| **V3** ✅ | Corrective-RAG grader (the honest agentic loop) |
| **V4** ✅ | Eval harness — hit-rate, groundedness, grader ablation |
| **V5** ✅ | Per-query instrumentation (latency + tokens) + deploy-ready |
| **V6** ✅ | Course Map — interactive concept graph over the library |
| **V7** ✅ | Web frontend (FastAPI + plain JS), rebuilt Course Map with cross-source bridges |
| **V7.1** ✅ | Private uploads: each browser sees the demo library plus only its own uploads (a random id in an HttpOnly cookie, no login) |

### Planned / future work

- **Persistent storage** — free container hosts have ephemeral disks; back the vector store
  with a hosted store (Chroma Cloud / Qdrant) so libraries survive restarts.
- **Delete an upload** — a button to remove your own files; today they stay until the
  disk resets.
- **Streaming answers** — token-by-token generation for snappier responses.
- **Video ingestion** — sample on-screen slide frames, not just the audio track.
- **Larger eval set + CI eval gate** — expand the gold set and fail the build if
  retrieval hit-rate or groundedness drops below a threshold.
- **Demo hardening** — request caching + a visible "free-tier daily limit" notice so a
  shared-key public demo degrades gracefully under load.
