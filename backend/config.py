"""CourseLens — central configuration.

All tunables (model IDs, chunk sizes, paths, limits) live here so the rest of the
codebase imports from one place.

Groq model IDs verified against the live models API on 2026-11-15. Re-verify
before relying on them: Groq retires models without warning. History so far:
llama-4-scout (vision) retired 2026-06; llama-3.3-70b-versatile (text) and
qwen3.6-27b (vision) retired by 2026-11, replaced by gpt-oss-120b and qwen3.8-27b.
"""
import hashlib
import os

from dotenv import load_dotenv

# Bumped whenever backend behaviour changes. Streamlit re-executes the entry
# script on every interaction but keeps already-imported modules in sys.modules,
# so a redeploy can leave fresh UI code calling a stale backend. Surfacing this
# in the UI makes "is the new code actually live?" answerable at a glance instead
# of inferred from symptoms.
BUILD = "v7.1-web"   # v7.1: uploads are private to the browser that added them

# ── PATHS ──────────────────────────────────────────────────────────────────
HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT_DIR = os.path.dirname(HERE)
CHROMA_DIR = os.path.join(PROJECT_DIR, "chroma_store")
MEDIA_DIR = os.path.join(PROJECT_DIR, "media_store")
AUDIO_DIR = os.path.join(MEDIA_DIR, "audio")
FIGURES_DIR = os.path.join(MEDIA_DIR, "figures")
# Media from private uploads: media_store/uploads/<upload_folder(library_id)>/.
UPLOADS_DIR = os.path.join(MEDIA_DIR, "uploads")

# Load a local .env so CLI entry points (the eval harness, scripts, tests) pick up
# GROQ_API_KEY too — not just the Streamlit app. Harmless when absent (e.g. on
# Streamlit Cloud, where the frontend injects secrets); load_dotenv does not
# override variables already present in the environment.
load_dotenv(os.path.join(PROJECT_DIR, ".env"))

# ── MODELS ─────────────────────────────────────────────────────────────────
WHISPER_MODEL = "whisper-large-v3"          # audio transcription
TEXT_MODEL = "openai/gpt-oss-120b"         # rewrite, grade, generate
VISION_MODEL = "qwen/qwen3.8-27b"           # figure captioning (image input)
EMBED_MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"  # local, via fastembed (ONNX)

# ── RETRIEVAL / CHUNKING ───────────────────────────────────────────────────
COLLECTION_NAME = "courselens"     # the shared demo library
UPLOADS_COLLECTION = "uploads"     # every browser's private uploads, tagged by library_id
CHUNK_CHARS = 1000            # target transcript chunk size (characters)
CHUNK_OVERLAP = 100          # overlap for PDF text splitting
TOP_K = 5                     # chunks retrieved per query

# ── PDF FIGURES ────────────────────────────────────────────────────────────
# Skip tiny/decorative raster images (logos, rules, icons); caption only real
# figures. Groq caps base64 images at 4 MB — we downscale before sending.
MIN_FIGURE_PX = 150          # minimum width AND height to be treated as a figure
MAX_FIGURE_DIM = 1600        # downscale longest side to this before captioning

# ── AUDIO PIPELINE ─────────────────────────────────────────────────────────
# Groq's transcription endpoint caps upload size (free tier ~25 MB). We convert
# to 16 kHz mono FLAC (Groq-recommended, shrinks files a lot) and split anything
# still over the cap into fixed time windows.
WHISPER_MAX_BYTES = 24 * 1024 * 1024   # 24 MB, safety margin under the 25 MB cap
# 5-minute windows: measured ~9.5 MB of FLAC for real speech (10 min ran ~19 MB
# — too close to the cap), and smaller requests fail/retry cheaply.
SEGMENT_SECONDS = 300
# Uploading a ~20 MB piece and transcribing many minutes of audio comfortably
# exceeds the Groq SDK's 60 s default timeout (observed: APITimeoutError on a
# 15-minute lecture). Give transcription calls room; retries stay on top.
WHISPER_TIMEOUT_S = 300
WHISPER_MAX_RETRIES = 3

# ── FEATURE FLAGS ──────────────────────────────────────────────────────────
# yt-dlp is blocked from datacenter IPs, so YouTube ingestion is a local-only
# bonus — disable it in hosted deploys via ENABLE_YOUTUBE=0.
ENABLE_YOUTUBE = os.environ.get("ENABLE_YOUTUBE", "1") == "1"

# Figure captioning needs the vision model, which is the least reliable thing we
# call (frequent 503s under load). It is best-effort: a PDF's text always ingests
# even when captioning fails. Set ENABLE_FIGURE_CAPTIONS=0 to skip it entirely —
# an operational escape hatch when the vision model is having a bad day.
ENABLE_FIGURE_CAPTIONS = os.environ.get("ENABLE_FIGURE_CAPTIONS", "1") == "1"
# After this many figures in a row fail, stop calling the vision model for the
# rest of the document. Without it, a 20-figure paper during an outage means
# 20 × (retries + backoff) of the user watching a spinner.
FIGURE_FAILURE_STREAK = 2
# Captioning retries less than generation: it's optional work, so failing fast
# and keeping the text matters more than eventually succeeding.
FIGURE_CAPTION_ATTEMPTS = 3
# Each vision call costs ~30s of provider latency, so a figure-heavy paper (a
# 68-page arXiv PDF has 7-15) turns ingestion into a multi-minute wait. Cap the
# figures we describe per document: the text is always fully indexed, and the
# first handful of figures carries most of the value.
MAX_FIGURES_PER_DOC = 6
# The qwen vision models reason by default: left alone it spends ~350 tokens thinking before
# a ~40-token caption, and we throw the reasoning away. Disabling it cuts tokens
# ~9x (measured) — real savings against a 100k/day free-tier budget.
VISION_REASONING_EFFORT = "none"
VISION_MAX_TOKENS = 300
# A single vision request must not hang: bound it, and let our own retry layer be
# the ONLY retry layer. The SDK retries internally by default, which multiplies
# with ours (3 attempts x 3 SDK tries = 9 requests per figure) and turns a slow
# provider into an ingestion that looks frozen.
VISION_TIMEOUT_S = 45
# Hard ceiling on time spent describing figures in one document. Whatever is
# captioned by then is kept, the rest is skipped, and ingestion always finishes.
FIGURE_TIME_BUDGET_S = 150

# Corrective-RAG grader (V3). Toggleable so the V4 eval harness can measure
# grader-on vs grader-off (the ablation that quantifies its value).
ENABLE_GRADER = os.environ.get("ENABLE_GRADER", "1") == "1"
MAX_RETRIEVAL_ATTEMPTS = 2   # grade → reformulate → retry cap (avoid loops + cost)

# Cap the conversation history sent to the LLM each turn. The graph state keeps
# the full conversation (add_messages appends forever), so without a cap long
# study sessions get slower and costlier every turn and eventually overflow the
# context window. 10 messages ≈ 5 Q&A turns — plenty for resolving references.
MAX_HISTORY_MESSAGES = 10

# ── DEV-ONLY GROQ SAFEGUARDS ───────────────────────────────────────────────
# All off by default. The live app never sets them, so it behaves exactly as before.
# FAKE_LLM=1: canned replies instead of Groq (backend/dev_llm.py); Whisper and figure
# captions are blocked (no fake for them), a PDF's text still ingests. Zero Groq calls.
FAKE_LLM = os.environ.get("FAKE_LLM", "0") == "1"
# LLM_CACHE=1: answer a request seen before (same model, params and messages) from
# .llm_cache/ instead of calling Groq again.
LLM_CACHE = os.environ.get("LLM_CACHE", "0") == "1"
LLM_CACHE_DIR = os.path.join(PROJECT_DIR, ".llm_cache")
# QUOTA_GUARD=1: on a 429, retry at most QUOTA_GUARD_RETRIES times, then stop with
# "Groq quota hit, try again later" instead of the normal 5 attempts.
QUOTA_GUARD = os.environ.get("QUOTA_GUARD", "0") == "1"
QUOTA_GUARD_RETRIES = 2


def upload_folder(library_id):
    """Folder name under UPLOADS_DIR for one browser's upload media. A hash of the
    library id, not the id itself: the folder shows up in media URLs, and the id is
    the cookie value that opens the library, so it must never appear in a URL."""
    return hashlib.sha256(library_id.encode()).hexdigest()[:32]


def media_relpath(path):
    """Path to store in chunk metadata: relative to media_store/ so the library
    survives machine moves and redeploys (absolute paths rot the moment the
    project directory changes)."""
    return os.path.relpath(path, MEDIA_DIR)


def resolve_media_path(path):
    """Absolute path to a stored media file, given metadata that may hold a
    relative path (current format) or an absolute path from the machine that
    ingested it (legacy format — re-rooted onto this machine's media_store/).
    Returns None for empty input; existence is the caller's check."""
    if not path:
        return None
    if not os.path.isabs(path):
        return os.path.join(MEDIA_DIR, path)
    if os.path.exists(path):
        return path
    parts = path.replace("\\", "/").split("/")
    if "media_store" in parts:
        tail = parts[parts.index("media_store") + 1:]
        if tail:
            return os.path.join(MEDIA_DIR, *tail)
    return path


def seconds_to_timestamp(seconds):
    """Format seconds as M:SS (or H:MM:SS past an hour) for display + citations."""
    seconds = int(seconds or 0)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
