"""CourseLens — HTTP API and web frontend.

One process: JSON endpoints under /api, ingested media under /media, and the static
frontend in web/ at /. The RAG pipeline itself lives in backend/; this file
translates between HTTP and those functions, and gives each browser its own
private library (a random id in a cookie; see library_id below).

Run:  uvicorn api.main:app --port 8000
"""
import os
import re
import tempfile
import uuid
from collections import defaultdict

from fastapi import Depends, FastAPI, File, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from backend.concept_map import build_concept_map, relate_concepts
from backend.config import (BUILD, ENABLE_YOUTUBE, MEDIA_DIR, PROJECT_DIR, resolve_media_path,
                            upload_folder)
from backend.errors import friendly_message
from backend.graph import _label, get_response
from backend.ingest.dispatch import AUDIO_EXTS, ingest_file, ingest_youtube
from backend.store import embeddings, get_all, has_documents, similarity_search

WEB_DIR = os.path.join(PROJECT_DIR, "web")
UPLOAD_EXTS = AUDIO_EXTS | {".pdf"}

app = FastAPI(title="CourseLens", version=BUILD)


class AskRequest(BaseModel):
    question: str
    thread_id: str | None = None


class YoutubeRequest(BaseModel):
    url: str


# ── private libraries ────────────────────────────────────────────────────────
# No login: each browser gets a random library id in a cookie, and that id is the
# only key to its uploads. uuid4 has 122 random bits, so it can't be guessed, and
# HttpOnly keeps page scripts from reading it.
LIBRARY_COOKIE = "cl_library"
LIBRARY_ID = re.compile(r"[0-9a-f]{32}")      # exactly what uuid4().hex produces
COOKIE_MAX_AGE = 60 * 60 * 24 * 365           # a year; Render's disk forgets uploads sooner


def _cookie_id(request):
    """The library id in this request's cookie, or None if it's missing or malformed.
    Checked strictly: it is the filter that keeps uploads apart, so only a value
    this server could have issued is accepted."""
    value = request.cookies.get(LIBRARY_COOKIE, "")
    return value if LIBRARY_ID.fullmatch(value) else None


def library_id(request: Request, response: Response):
    """This browser's library id. A new browser (or a bad cookie) gets a fresh one."""
    lib = _cookie_id(request)
    if lib is None:
        lib = uuid.uuid4().hex
        # Render ends HTTPS at its proxy, so this app sees plain http; the proxy's
        # X-Forwarded-Proto header says what the browser actually used.
        https = request.headers.get("x-forwarded-proto", request.url.scheme) == "https"
        response.set_cookie(LIBRARY_COOKIE, lib, max_age=COOKIE_MAX_AGE,
                            httponly=True, samesite="lax", secure=https)
    return lib


# ── helpers ──────────────────────────────────────────────────────────────────
def media_url(stored):
    """Browser URL for a stored media path, or None if the file is gone. Metadata may
    hold a relative path (current) or another machine's absolute path (legacy)."""
    path = resolve_media_path(stored)
    if not path or not os.path.isfile(path):
        return None
    rel = os.path.relpath(os.path.realpath(path), os.path.realpath(MEDIA_DIR))
    if rel.startswith(".."):
        return None
    return "/media/" + rel.replace(os.sep, "/")


def source_json(s):
    """One citation, shaped for the frontend: what it is and how to open it."""
    return {
        "label": s.get("label"),
        "source_name": s.get("source_name"),
        "source_type": s.get("source_type"),
        "ts_start": s.get("ts_start"),
        "page": s.get("page"),
        "youtube_url": s.get("youtube_url"),
        "media_url": media_url(s.get("audio_path") or s.get("figure_image_path")),
    }


# ── library ──────────────────────────────────────────────────────────────────
@app.get("/api/health")
def health():
    return {"status": "ok", "build": BUILD, "has_documents": has_documents(),
            "youtube": ENABLE_YOUTUBE}


@app.get("/api/library")
def library(lib: str = Depends(library_id)):
    by = defaultdict(lambda: {"types": set(), "chunks": 0})
    for m in get_all(lib)["metadatas"]:
        if m and m.get("source_name"):
            entry = by[m["source_name"]]
            entry["chunks"] += 1
            entry["types"].add(m.get("source_type"))
    return {"sources": [
        {"name": name, "chunks": e["chunks"], "types": sorted(t for t in e["types"] if t)}
        for name, e in sorted(by.items())
    ]}


# ── ask ──────────────────────────────────────────────────────────────────────
@app.post("/api/ask")
def ask(req: AskRequest, lib: str = Depends(library_id)):
    question = req.question.strip()
    if not question:
        raise HTTPException(400, "Ask a question first.")
    thread_id = req.thread_id or str(uuid.uuid4())
    if not has_documents(lib):
        return {"answer": "Your library is empty. Add a lecture or slide deck first.",
                "sources": [], "verdicts": [], "attempts": 0, "latency_s": 0,
                "total_tokens": 0, "thread_id": thread_id}
    try:
        r = get_response(question, thread_id=thread_id, library_id=lib)
    except Exception as e:
        raise HTTPException(503, friendly_message(e))
    return {
        "answer": r["answer"],
        "sources": [source_json(s) for s in r["sources"]],
        "verdicts": r["verdicts"],
        "attempts": r["attempts"],
        "latency_s": round(r["latency_s"], 2),
        "total_tokens": r["total_tokens"],
        "thread_id": thread_id,
    }


# ── ingestion ────────────────────────────────────────────────────────────────
@app.post("/api/ingest")
def ingest(file: UploadFile = File(...), lib: str = Depends(library_id)):
    name = file.filename or "upload"
    ext = os.path.splitext(name)[1].lower()
    if ext not in UPLOAD_EXTS:
        raise HTTPException(415, f"{name}: unsupported file type. Use audio or a PDF.")
    with tempfile.NamedTemporaryFile(delete=False, suffix=ext) as tmp:
        tmp.write(file.file.read())
        tmp_path = tmp.name
    warnings = []
    try:
        n = ingest_file(tmp_path, name, warnings, library_id=lib)
    except Exception as e:
        raise HTTPException(502, friendly_message(e, name))
    finally:
        os.unlink(tmp_path)
    return {"name": name, "chunks": n or 0, "duplicate": n is None, "warnings": warnings}


@app.post("/api/ingest/youtube")
def ingest_yt(req: YoutubeRequest, lib: str = Depends(library_id)):
    if not ENABLE_YOUTUBE:
        raise HTTPException(400, "YouTube import is turned off on this server.")
    try:
        n = ingest_youtube(req.url.strip(), library_id=lib)
    except Exception as e:
        raise HTTPException(502, friendly_message(e, "YouTube video"))
    return {"name": req.url, "chunks": n or 0, "duplicate": n is None, "warnings": []}


# ── course map ───────────────────────────────────────────────────────────────
_related_memo = {}
# A bridge claims "these two lectures connect here" and is drawn boldest, so it must
# clear a higher bar than a same-source link. Measured on the demo library: cross-
# source pairs below ~0.38 were noise (BubbleSort/Stacks, Hash Tables/In-Place
# Sorting); above it they were real (Priority queue/Queues, BSTs/Kruskal's).
BRIDGE_MIN = 0.38


def _related(labels):
    """Similarity links between concept labels. Uses the local embedding model, so it
    costs no API tokens; memoised for the last label set seen. Requests run in
    parallel threads, and browsers with uploads have different label sets, so another
    request may clear the memo at any moment: return the local result, never a
    second read of the memo."""
    key = tuple(labels)
    links = _related_memo.get(key)
    if links is None:
        vectors = embeddings.embed_documents(list(labels)) if labels else []
        links = relate_concepts(list(labels), vectors)
        _related_memo.clear()
        _related_memo[key] = links
    return links


@app.get("/api/course-map")
def course_map(lib: str = Depends(library_id)):
    if not has_documents(lib):
        return {"nodes": [], "links": [], "sources": []}
    try:
        nodes, edges, cmap = build_concept_map(library_id=lib)
    except Exception as e:
        raise HTTPException(503, friendly_message(e, "Course Map"))

    links = [{"source": a, "target": b, "kind": "shared", "weight": 1.0} for a, b in edges]
    for a, b, sim in _related(sorted(n["id"] for n in nodes)):
        cross = not (set(cmap[a]) & set(cmap[b]))
        if cross and sim < BRIDGE_MIN:
            continue
        links.append({"source": a, "target": b, "kind": "bridge" if cross else "related",
                      "weight": sim})
    sources = sorted({s for n in nodes for s in n["sources"]})
    return {"nodes": [{"id": n["id"], "sources": n["sources"]} for n in nodes],
            "links": links, "sources": sources}


@app.get("/api/concept")
def concept(name: str, lib: str = Depends(library_id)):
    """Where a concept shows up: nearest passages by local retrieval (no LLM call)."""
    passages = []
    for d in similarity_search(name, k=4, library_id=lib):
        m = d.metadata
        passages.append({**source_json({**m, "label": _label(m)}),
                         "text": d.page_content[:320].strip()})
    return {"name": name, "passages": passages}


# ── media + frontend ─────────────────────────────────────────────────────────
# Folders under media_store/ that every visitor may fetch: the demo library's media.
PUBLIC_MEDIA = {"audio", "figures"}


@app.get("/media/{path:path}")
def media(path: str, request: Request):
    """An audio or figure file from the demo library or this browser's own uploads.
    Anything else (another browser's uploads, concept_cache.json) is a 404."""
    root = os.path.realpath(MEDIA_DIR)
    full = os.path.realpath(os.path.join(root, path))
    if not full.startswith(root + os.sep) or not os.path.isfile(full):
        raise HTTPException(404, "Not found")
    # Checked on the resolved path, so "../" or a symlink can't reach another folder.
    parts = os.path.relpath(full, root).split(os.sep)
    if parts[0] in PUBLIC_MEDIA:
        return FileResponse(full)
    lib = _cookie_id(request)
    if lib and parts[:2] == ["uploads", upload_folder(lib)]:
        return FileResponse(full)
    raise HTTPException(404, "Not found")


class RevalidatingStatic(StaticFiles):
    """Frontend files with Cache-Control: no-cache. Browsers otherwise reuse a
    cached app.js after a redeploy, so visitors run old code against a new API.
    no-cache still lets them keep the file; they just confirm it (a cheap 304)."""

    def file_response(self, *args, **kwargs):
        resp = super().file_response(*args, **kwargs)
        resp.headers["Cache-Control"] = "no-cache"
        return resp


app.mount("/", RevalidatingStatic(directory=WEB_DIR, html=True), name="web")
