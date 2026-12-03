"""CourseLens — ingestion dispatch.

Plain file-type routing (NOT an agent — just extension matching) that sends each
input to the right ingestor, then stores the resulting chunks.
"""
import os
import hashlib

from backend.config import UPLOADS_DIR, upload_folder
from backend.store import add_chunks, doc_hash_exists
from backend.ingest.audio import build_audio_chunks
from backend.ingest.pdf import build_pdf_chunks

AUDIO_EXTS = {".mp3", ".m4a", ".wav", ".flac", ".aac", ".ogg", ".opus", ".mp4"}


def _file_hash(path):
    digest = hashlib.sha1()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _media_dir(library_id, kind):
    """Where an upload's `kind` ("audio" or "figures") files go: the browser's own
    folder, or None (the ingestor's default, the demo folder) without a library_id."""
    if library_id is None:
        return None
    return os.path.join(UPLOADS_DIR, upload_folder(library_id), kind)


def ingest_file(path, filename, warnings=None, library_id=None):
    """Route an uploaded file by extension and store its chunks.
    Returns the chunk count, or None if this exact content (same bytes) is
    already in the library — the caller can tell a duplicate apart from a file
    that genuinely produced no chunks.

    `warnings` (optional list) collects non-fatal problems the caller may want to
    show the user, e.g. PDF figures skipped because the vision model was busy.

    `library_id` is the browser that uploaded it: chunks go to the uploads
    collection tagged with it, and media to its own folder. None means the shared
    demo library.
    """
    ext = os.path.splitext(filename)[1].lower()
    source_name = os.path.splitext(os.path.basename(filename))[0]
    h = _file_hash(path)
    if doc_hash_exists(h, library_id):
        return None                    # already ingested — don't duplicate chunks
    if ext in AUDIO_EXTS:
        chunks = build_audio_chunks(path, source_name, _media_dir(library_id, "audio"))
    elif ext == ".pdf":
        chunks = build_pdf_chunks(path, source_name, warnings, _media_dir(library_id, "figures"))
    else:
        raise NotImplementedError(f"'{ext}' isn't a supported file type.")
    for c in chunks:
        c["metadata"]["doc_hash"] = h
    return add_chunks(chunks, library_id)


def ingest_youtube(url, library_id=None):
    """Ingest a YouTube URL's audio into this browser's library (None: the demo);
    idempotent per URL. Returns the chunk count, or None if the URL was already
    ingested. Nothing goes to media_store/: citations link to YouTube itself."""
    h = "yt:" + url
    if doc_hash_exists(h, library_id):
        return None
    from backend.ingest.youtube import build_youtube_chunks
    chunks = build_youtube_chunks(url)
    for c in chunks:
        c["metadata"]["doc_hash"] = h
    return add_chunks(chunks, library_id)
