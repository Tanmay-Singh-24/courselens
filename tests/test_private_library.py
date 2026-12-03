"""Private libraries: each browser reads the demo library plus its own uploads, and
never another browser's.

Offline, and nothing here calls Groq. Importing the app opens the real store and
loads the embedder, but each test swaps in a throwaway Chroma folder with a tiny
keyword embedder, so no test reads or writes chroma_store/.
"""
import io
import os

import fitz  # PyMuPDF, to build small PDFs to upload
import pytest
from PIL import Image
from fastapi import HTTPException, Request
from fastapi.testclient import TestClient
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

import api.main as M
import backend.concept_map as C
import backend.graph as G
import backend.ingest.audio as audiomod
import backend.ingest.dispatch as D
import backend.ingest.pdf as pdfmod
import backend.store as S
from backend.config import UPLOADS_DIR, resolve_media_path, upload_folder
from backend.dev_llm import FakeLLM

ALICE, BOB = "a" * 32, "b" * 32    # two well-formed library ids
WORDS = ["graph", "sort", "tree"]


class KeywordEmbeddings(Embeddings):
    """One dimension per word in WORDS, plus a constant 1 so no vector is all zeros.
    Texts that repeat the same word end up close together."""

    def embed_documents(self, texts):
        return [[t.lower().count(w) for w in WORDS] + [1] for t in texts]

    def embed_query(self, text):
        return self.embed_documents([text])[0]


def chunk(text, source, doc_hash="h"):
    return {"text": text, "metadata": {"source_name": source, "doc_hash": doc_hash}}


def pdf_bytes(text):
    """A one-page PDF holding `text` (no images, so no figure captioning)."""
    doc = fitz.open()
    doc.new_page().insert_text((72, 72), text)
    return doc.tobytes()


def pdf_with_figure():
    """A one-page PDF with text and one figure big enough to be captioned."""
    png = io.BytesIO()
    Image.new("RGB", (600, 400), "white").save(png, format="PNG")
    doc = fitz.open()
    page = doc.new_page()
    page.insert_text((72, 72), "tree tree")
    page.insert_image(fitz.Rect(60, 120, 460, 420), stream=png.getvalue())
    return doc.tobytes()


def names(client):
    return [s["name"] for s in client.get("/api/library").json()["sources"]]


@pytest.fixture
def store(monkeypatch, tmp_path):
    """A demo library with one chunk, in tmp_path, in place of the real store."""
    demo = Chroma(collection_name="courselens", persist_directory=str(tmp_path / "chroma"),
                  embedding_function=KeywordEmbeddings())
    demo.add_texts(["graph graph graph: Dijkstra"],
                   metadatas=[{"source_name": "demo_graphs", "doc_hash": "demo"}])
    monkeypatch.setattr(S, "vectorstore", demo)
    return demo


# ── the store ────────────────────────────────────────────────────────────────
def test_reads_combine_the_demo_with_only_your_own_uploads(store):
    S.add_chunks([chunk("sort sort sort: merge sort", "alice_notes")], library_id=ALICE)
    S.add_chunks([chunk("tree tree: bob's notes", "bob_notes")], library_id=BOB)
    assert S.list_sources(ALICE) == ["alice_notes", "demo_graphs"]
    assert S.list_sources(BOB) == ["bob_notes", "demo_graphs"]
    assert S.list_sources() == ["demo_graphs"]          # no id: the demo alone


def test_search_merges_demo_and_own_uploads_nearest_first(store):
    # For the query "sort", Alice's chunk is the nearest of all three. Bob's search
    # must still skip it, and return his own chunk and the demo instead.
    S.add_chunks([chunk("sort sort", "alice_notes")], library_id=ALICE)
    S.add_chunks([chunk("sort tree tree", "bob_notes")], library_id=BOB)

    def search(lib):
        return [d.metadata["source_name"] for d in S.similarity_search("sort", k=2, library_id=lib)]

    assert search(ALICE) == ["alice_notes", "demo_graphs"]
    assert search(BOB) == ["bob_notes", "demo_graphs"]
    assert search(None) == ["demo_graphs"]


def test_reading_never_creates_a_collection(store):
    S.similarity_search("sort", library_id=BOB)
    S.has_documents(BOB)
    assert [c.name for c in store._client.list_collections()] == ["courselens"]


def test_a_bad_id_never_writes_into_the_shared_demo(store):
    S.add_chunks([chunk("tree", "odd_upload")], library_id="")
    assert S.list_sources() == ["demo_graphs"]


def test_duplicates_are_checked_against_what_you_can_read(store):
    S.add_chunks([chunk("tree", "alice_notes", doc_hash="h1")], library_id=ALICE)
    assert S.doc_hash_exists("h1", ALICE)
    assert not S.doc_hash_exists("h1", BOB)              # Alice's upload is invisible to Bob
    assert S.doc_hash_exists("demo", BOB)                # the demo counts for everyone


def test_upload_media_goes_to_the_browsers_own_folder(store, monkeypatch, tmp_path):
    folders = []

    def fake_audio(path, name, audio_dir):
        folders.append(audio_dir)
        return []

    def fake_pdf(path, name, warnings, figures_dir):
        folders.append(figures_dir)
        return []

    monkeypatch.setattr(D, "build_audio_chunks", fake_audio)
    monkeypatch.setattr(D, "build_pdf_chunks", fake_pdf)
    for i, (filename, lib) in enumerate([("talk.mp3", ALICE), ("deck.pdf", ALICE), ("demo.pdf", None)]):
        upload = tmp_path / filename
        upload.write_bytes(bytes([i]))                    # different bytes: no duplicates
        D.ingest_file(str(upload), filename, library_id=lib)
    mine = os.path.join(UPLOADS_DIR, upload_folder(ALICE))
    assert folders == [os.path.join(mine, "audio"), os.path.join(mine, "figures"), None]


def test_an_uploads_files_land_in_its_own_folder(store, monkeypatch, tmp_path):
    # The whole chain (dispatch → ingestor → file write), with only the model calls
    # stubbed. The public folders point at tmp_path too: if any step dropped the
    # folder, the files would land there, where /media serves them to everyone.
    monkeypatch.setattr(D, "UPLOADS_DIR", str(tmp_path / "uploads"))
    monkeypatch.setattr(pdfmod, "FIGURES_DIR", str(tmp_path / "public_figures"))
    monkeypatch.setattr(audiomod, "AUDIO_DIR", str(tmp_path / "public_audio"))
    monkeypatch.setattr(pdfmod, "_caption_image", lambda b64: "A tree diagram.")
    monkeypatch.setattr(audiomod, "transcribe_audio",
                        lambda path: [{"text": "sort sort", "ts_start": 0, "ts_end": 5}])
    (tmp_path / "deck.pdf").write_bytes(pdf_with_figure())
    (tmp_path / "talk.mp3").write_bytes(b"ID3 not really audio")
    D.ingest_file(str(tmp_path / "deck.pdf"), "deck.pdf", library_id=ALICE)
    D.ingest_file(str(tmp_path / "talk.mp3"), "talk.mp3", library_id=ALICE)

    mine = (tmp_path / "uploads" / upload_folder(ALICE)).resolve()
    assert len(os.listdir(mine / "figures")) == 1
    assert len(os.listdir(mine / "audio")) == 1
    assert not (tmp_path / "public_figures").exists()
    assert not (tmp_path / "public_audio").exists()
    stored = [m.get("figure_image_path") or m.get("audio_path") for m in S.get_all(ALICE)["metadatas"]]
    stored = [path for path in stored if path]          # the text chunks have no file
    assert len(stored) == 2
    assert all(os.path.realpath(resolve_media_path(path)).startswith(f"{mine}{os.sep}")
               for path in stored)                       # the citations point at that folder


def test_the_course_map_shows_only_your_own_uploads(store, monkeypatch, tmp_path):
    monkeypatch.setattr(C, "CACHE_PATH", str(tmp_path / "concept_cache.json"))
    monkeypatch.setattr(C, "_extract_concepts", lambda text: ["Sorting" if "sort" in text else "Graphs"])
    S.add_chunks([chunk("sort sort: merge sort", "alice_notes")], library_id=ALICE)

    def sources(lib):
        _nodes, _edges, cmap = C.build_concept_map(library_id=lib)
        return sorted({s for srcs in cmap.values() for s in srcs})

    assert sources(ALICE) == ["alice_notes", "demo_graphs"]
    assert sources(BOB) == ["demo_graphs"]


def test_a_refusal_lists_only_your_own_sources(store):
    S.add_chunks([chunk("sort sort: merge sort", "alice_notes")], library_id=ALICE)

    def refusal(lib):
        return G.no_answer({}, {"configurable": {"library_id": lib}})["messages"][0].content

    assert refusal(ALICE).endswith("alice_notes, demo_graphs.")
    assert refusal(BOB).endswith("demo_graphs.")


# ── the API: two browsers, two cookie jars ───────────────────────────────────
def test_two_browsers_never_see_each_others_uploads(store):
    alice, bob = TestClient(M.app), TestClient(M.app)
    r = alice.post("/api/ingest", files={"file": ("resume.pdf", pdf_bytes("tree tree tree"))})
    assert r.json()["chunks"] == 1
    assert names(alice) == ["demo_graphs", "resume"]
    assert names(bob) == ["demo_graphs"]
    passages = bob.get("/api/concept", params={"name": "tree"}).json()["passages"]
    assert [p["source_name"] for p in passages] == ["demo_graphs"]


def test_your_upload_is_not_a_duplicate_for_someone_else(store):
    alice, bob = TestClient(M.app), TestClient(M.app)
    upload = {"file": ("notes.pdf", pdf_bytes("sort sort"))}
    assert alice.post("/api/ingest", files=upload).json()["duplicate"] is False
    assert bob.post("/api/ingest", files=upload).json()["duplicate"] is False
    assert alice.post("/api/ingest", files=upload).json()["duplicate"] is True


def test_ask_answers_from_the_cookies_library(store, monkeypatch):
    calls = []

    def fake_response(question, thread_id, library_id=None):
        calls.append((thread_id, library_id))
        return {"answer": "ok", "sources": [], "verdicts": [], "attempts": 1,
                "latency_s": 0, "total_tokens": 0}

    monkeypatch.setattr(M, "get_response", fake_response)
    alice = TestClient(M.app, cookies={M.LIBRARY_COOKIE: ALICE})
    alice.post("/api/ask", json={"question": "sorting?", "thread_id": "t1"})
    assert calls == [("t1", ALICE)]


def test_a_new_browser_gets_a_random_httponly_cookie_once(store):
    browser = TestClient(M.app)
    cookie = browser.get("/api/library").headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie
    assert "secure" not in cookie       # plain http (local dev): a Secure cookie wouldn't come back
    assert M.LIBRARY_ID.fullmatch(browser.cookies[M.LIBRARY_COOKIE])
    assert "set-cookie" not in browser.get("/api/library").headers   # kept, not replaced


def test_a_malformed_cookie_is_replaced(store):
    browser = TestClient(M.app, cookies={M.LIBRARY_COOKIE: "../../etc"})
    new = browser.get("/api/library").headers["set-cookie"]      # "cl_library=<id>; ..."
    assert M.LIBRARY_ID.fullmatch(new.split(";")[0].split("=")[1])


def test_the_cookie_is_secure_behind_an_https_proxy(store):
    r = TestClient(M.app).get("/api/library", headers={"x-forwarded-proto": "https"})
    assert "secure" in r.headers["set-cookie"].lower()


# ── /media ───────────────────────────────────────────────────────────────────
@pytest.fixture
def media(monkeypatch, tmp_path):
    """A media_store/ with demo audio, one upload each for Alice and Bob, and the
    concept cache. Returns {name: path relative to media_store/}."""
    root = tmp_path / "media_store"
    files = {"demo": "audio/lec.mp3", "alice": f"uploads/{upload_folder(ALICE)}/audio/a.mp3",
             "bob": f"uploads/{upload_folder(BOB)}/audio/b.mp3", "cache": "concept_cache.json"}
    for rel in files.values():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(b"x")
    monkeypatch.setattr(M, "MEDIA_DIR", str(root))
    return files


def test_media_serves_only_the_demo_and_your_own_uploads(media):
    alice = TestClient(M.app, cookies={M.LIBRARY_COOKIE: ALICE})
    stranger = TestClient(M.app)
    assert alice.get(f"/media/{media['demo']}").status_code == 200
    assert alice.get(f"/media/{media['alice']}").status_code == 200
    assert alice.get(f"/media/{media['bob']}").status_code == 404
    assert alice.get(f"/media/{media['cache']}").status_code == 404
    assert stranger.get(f"/media/{media['alice']}").status_code == 404


def as_alice():
    return Request({"type": "http", "headers": [(b"cookie", f"{M.LIBRARY_COOKIE}={ALICE}".encode())]})


def test_dot_dot_cannot_step_into_another_browsers_folder(media):
    # Called directly: an HTTP client would tidy the "../" away before sending it.
    bob_via_alice = f"uploads/{upload_folder(ALICE)}/../{upload_folder(BOB)}/audio/b.mp3"
    with pytest.raises(HTTPException) as err:
        M.media(bob_via_alice, as_alice())
    assert err.value.status_code == 404
    # The same trick landing in Alice's own folder is fine: the resolved path is checked.
    assert M.media(f"audio/../{media['alice']}", as_alice()).status_code == 200


def test_a_symlink_cannot_point_into_another_browsers_folder(media, tmp_path):
    root = tmp_path / "media_store"
    (root / "audio" / "link.mp3").symlink_to(root / media["bob"])
    (root / "audio" / "bobdir").symlink_to(root / media["bob"].rsplit("/", 1)[0])
    alice = TestClient(M.app, cookies={M.LIBRARY_COOKIE: ALICE})
    assert alice.get("/media/audio/link.mp3").status_code == 404
    assert alice.get("/media/audio/bobdir/b.mp3").status_code == 404


def test_the_library_id_is_never_in_a_media_url():
    # The folder is a hash: a shared citation link can't be turned into the cookie.
    assert ALICE not in upload_folder(ALICE)


# ── the graph ────────────────────────────────────────────────────────────────
def fake_graph(monkeypatch, searched):
    """The real graph with FakeLLM, and a search that records whose library it read."""
    docs = [Document(page_content="Dijkstra runs in O(E log V).",
                     metadata={"source_name": "lec", "source_type": "audio", "ts_start": 40})]

    def fake_search(query, k, library_id=None):
        searched.append(library_id)
        return docs

    monkeypatch.setattr(G, "llm", FakeLLM())
    monkeypatch.setattr(G, "similarity_search", fake_search)
    return G.build_graph(True)


def test_the_graph_searches_the_asking_browsers_library(monkeypatch):
    searched = []
    G.get_response("Dijkstra?", "t1", graph_override=fake_graph(monkeypatch, searched),
                   library_id=ALICE)
    assert searched == [ALICE]


def test_conversations_are_kept_apart_per_browser(monkeypatch):
    g = fake_graph(monkeypatch, [])
    G.get_response("Dijkstra?", "t1", graph_override=g, library_id=ALICE)
    G.get_response("And BFS?", "t1", graph_override=g, library_id=BOB)   # same thread id
    for lib in (ALICE, BOB):
        state = g.get_state({"configurable": {"thread_id": f"{lib}:t1"}})
        assert len(state.values["messages"]) == 2      # one question, one answer each
    assert g.get_state({"configurable": {"thread_id": "t1"}}).values == {}
