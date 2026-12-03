"""CourseLens — vector store.

Chunks from every modality (audio, youtube, pdf text/figures) share one embedder,
and each carries metadata that powers citations and deep links.

Two collections, in the same Chroma folder:
  • "courselens", the demo library: shared, every visitor reads all of it.
  • "uploads", every browser's private uploads: each chunk is tagged with the
    library_id of the browser that added it, and a read only sees its own tag.
One collection for all uploads, not one per browser: Chroma keeps each queried
collection's index in memory for good (measured: about 4 MB per browser), and
Render's free plan has 512 MB. One shared index stayed flat at 100 browsers.

No library_id (None) means the demo alone: the eval harness, the MCP server and
the Streamlit app work on that, exactly as before. api/main.py gives each browser
its id. Checks are `is None`, never truthiness: a bad id such as "" then lands in
uploads, readable by no one, instead of in the demo that everyone reads.
"""
import os

from chromadb.errors import NotFoundError
from fastembed import TextEmbedding
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from backend.config import CHROMA_DIR, COLLECTION_NAME, EMBED_MODEL_NAME, TOP_K, UPLOADS_COLLECTION


class FastEmbedEmbeddings(Embeddings):
    """all-MiniLM-L6-v2 via fastembed (ONNX Runtime) instead of PyTorch.

    Same model, same vectors: measured cosine similarity 1.0 against the
    sentence-transformers output, including for chunks already in the store, so
    no re-indexing was needed. Dropping PyTorch took peak memory from ~540 MB to
    a size that fits a 512 MB free host, and shrank the Docker image by ~2 GB."""

    def __init__(self, model_name):
        # fastembed's default cache is the OS temp dir, which macOS clears on
        # reboot (a 90 MB re-download). Keep it with the other model caches.
        cache = os.environ.get("FASTEMBED_CACHE_PATH") or os.path.expanduser("~/.cache/fastembed")
        self.model = TextEmbedding(model_name, cache_dir=cache)

    def embed_documents(self, texts):
        return [v.tolist() for v in self.model.embed(list(texts))]

    def embed_query(self, text):
        return self.embed_documents([text])[0]


# Shared embedder — the same instance embeds stored chunks and the query, so both
# live in one vector space.
embeddings = FastEmbedEmbeddings(EMBED_MODEL_NAME)

# The demo library: a persistent collection, created empty if missing.
vectorstore = Chroma(
    collection_name=COLLECTION_NAME,
    persist_directory=CHROMA_DIR,
    embedding_function=embeddings,
)


def _uploads():
    """The uploads collection, created if missing. Same Chroma client and embedder
    as the demo, so distances from the two compare directly."""
    return Chroma(collection_name=UPLOADS_COLLECTION, client=vectorstore._client,
                  embedding_function=vectorstore.embeddings)


def _find_uploads():
    """The uploads collection, or None before anyone has uploaded. Reads use this,
    so browsing alone never adds a collection."""
    try:
        vectorstore._client.get_collection(UPLOADS_COLLECTION)
    except NotFoundError:
        return None
    return _uploads()


def _readable(library_id):
    """What this caller may read, as (collection, filter) pairs: all of the demo,
    and the uploads tagged with its own library_id. Every read below goes through
    here, so no read can skip the filter."""
    pairs = [(vectorstore, None)]
    uploads = _find_uploads() if library_id is not None else None
    if uploads is not None:
        pairs.append((uploads, {"library_id": library_id}))
    return pairs


def _and_where(condition, where):
    """A Chroma filter for `condition` that also keeps the caller's own `where`."""
    return condition if where is None else {"$and": [condition, where]}


def _clean_metadata(meta):
    """Chroma rejects None metadata values — drop those keys entirely."""
    return {k: v for k, v in meta.items() if v is not None}


# Embedding is the memory peak of ingestion. A long PDF can produce hundreds of
# chunks, and embedding them in one call spikes RAM well past what a small hosted
# instance (Streamlit Cloud ≈ 1 GB, already holding PyTorch) can absorb. Batching
# keeps the peak flat and costs nothing in speed.
EMBED_BATCH = 64


def add_chunks(chunks, library_id=None):
    """Add chunk dicts to the uploads collection, tagged with this browser's
    library_id, or to the demo library when library_id is None.

    Each chunk is {"text": str, "metadata": dict}. Returns the number added.
    """
    tag = {} if library_id is None else {"library_id": library_id}
    docs = [
        Document(page_content=c["text"], metadata=_clean_metadata({**c["metadata"], **tag}))
        for c in chunks
        if c["text"].strip()
    ]
    if not docs:
        return 0
    target = vectorstore if library_id is None else _uploads()
    for i in range(0, len(docs), EMBED_BATCH):
        target.add_documents(docs[i:i + EMBED_BATCH])
    return len(docs)


def similarity_search(query, k=TOP_K, library_id=None):
    """Return the k chunks nearest the query, from the demo and this browser's own
    uploads. Each collection gives its k nearest with their distance; the merged
    list is sorted nearest first and cut back to k."""
    hits = []
    for store, where in _readable(library_id):
        hits += store.similarity_search_with_score(query, k=k, filter=where)
    hits.sort(key=lambda hit: hit[1])
    return [doc for doc, _distance in hits[:k]]


def has_documents(library_id=None):
    """True if the caller can read at least one chunk."""
    return any(store.get(where=where, limit=1, include=[])["ids"]
               for store, where in _readable(library_id))


def doc_hash_exists(h, library_id=None):
    """True if a chunk with this content hash is already readable by the caller —
    used to make ingestion idempotent (re-adding the same file is a no-op). Another
    browser's uploads don't count, so an upload never reveals what others added."""
    for store, where in _readable(library_id):
        try:
            if store.get(where=_and_where({"doc_hash": h}, where), limit=1, include=[])["ids"]:
                return True
        except Exception:
            pass
    return False


def get_all(library_id=None, include=("metadatas",)):
    """Every chunk the caller can read, demo first: {field: [values]} for each
    field in `include` ("metadatas", "documents")."""
    out = {field: [] for field in include}
    for store, where in _readable(library_id):
        data = store.get(where=where, include=list(include))
        for field in include:
            out[field] += data.get(field) or []
    return out


def list_sources(library_id=None):
    """Distinct source names the caller can read (for the 'not in your library'
    message, so the user sees what IS covered)."""
    try:
        names = {m.get("source_name") for m in get_all(library_id)["metadatas"] if m}
        return sorted(n for n in names if n)
    except Exception:
        return []
