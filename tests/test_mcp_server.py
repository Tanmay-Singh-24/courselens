"""CourseLens MCP server (mcp_server/server.py), offline.

Most tests talk to the server in-process through the SDK's own Client, with the
vector store and the graph replaced by stubs. The last one starts the real server as
a subprocess over stdio, exactly as Claude Code does, with FAKE_LLM=1 and a dummy key.
"""
import json
import os
import subprocess
import sys

import anyio
from langchain_core.documents import Document
from mcp import Client, StdioServerParameters

import mcp_server.server as S

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def call(target, tool, args=None):
    """Connect a client to the server, call one tool, return the result."""
    async def go():
        async with Client(target) as client:
            return await client.call_tool(tool, args or {})
    return anyio.run(go)


def payload(result):
    """A successful tool's reply, which the SDK sends as JSON text."""
    assert not result.is_error, result.content
    return json.loads(result.content[0].text)


def error_text(result):
    assert result.is_error
    return result.content[0].text


class FakeStore:
    """Stands in for the Chroma vectorstore: two sources, and remembers the k asked for."""

    def __init__(self):
        self.k = None

    def get(self, include):
        return {"metadatas": [
            {"source_name": "Lecture 1", "source_type": "audio"},
            {"source_name": "Lecture 1", "source_type": "audio"},
            {"source_name": "Slides", "source_type": "pdf"},
            {"source_name": "Slides", "source_type": "pdf_figure"},
            None,                                   # Chroma can return empty metadata
        ]}

    def similarity_search_with_score(self, query, k):
        self.k = k
        doc = Document(page_content="Stacks are LIFO.",
                       metadata={"source_name": "Lecture 1", "source_type": "audio",
                                 "ts_start": 75})
        return [(doc, 0.41234)]


def test_lists_exactly_the_three_tools():
    async def go():
        async with Client(S.server) as client:
            return (await client.list_tools()).tools
    tools = {t.name: t for t in anyio.run(go)}
    assert set(tools) == {"library", "search", "ask"}
    assert tools["search"].input_schema["required"] == ["query"]
    assert tools["search"].input_schema["properties"]["k"]["default"] == S.TOP_K


def test_library_counts_chunks_per_source(monkeypatch):
    monkeypatch.setattr(S, "vectorstore", FakeStore())
    assert payload(call(S.server, "library")) == {"sources": [
        {"name": "Lecture 1", "chunks": 2, "types": ["audio"]},
        {"name": "Slides", "chunks": 2, "types": ["pdf", "pdf_figure"]},
    ]}


def test_search_labels_results_and_rounds_distance(monkeypatch):
    monkeypatch.setattr(S, "vectorstore", FakeStore())
    out = payload(call(S.server, "search", {"query": "stack"}))
    assert out["results"] == [{"label": "Lecture 1 @ 1:15", "source_type": "audio",
                               "distance": 0.412, "text": "Stacks are LIFO."}]


def test_search_caps_k(monkeypatch):
    store = FakeStore()
    monkeypatch.setattr(S, "vectorstore", store)
    call(S.server, "search", {"query": "stack", "k": 500})
    assert store.k == S.MAX_K
    call(S.server, "search", {"query": "stack", "k": 0})
    assert store.k == 1


def test_search_rejects_an_empty_query(monkeypatch):
    monkeypatch.setattr(S, "vectorstore", FakeStore())
    assert "Give a search query" in error_text(call(S.server, "search", {"query": "  "}))


def test_ask_refuses_without_fake_llm(monkeypatch):
    def must_not_run(*a, **kw):
        raise AssertionError("ask reached the graph without FAKE_LLM")
    monkeypatch.setattr(S, "FAKE_LLM", False)
    monkeypatch.setattr(S, "get_response", must_not_run)
    assert "FAKE_LLM=1" in error_text(call(S.server, "ask", {"question": "What is a stack?"}))


def test_ask_under_fake_llm_returns_the_graph_result(monkeypatch):
    seen = {}

    def fake_response(question, thread_id):
        seen["question"] = question
        return {"answer": "[FAKE_LLM] LIFO [Lecture 1 @ 1:15]",
                "sources": [{"label": "Lecture 1 @ 1:15"}],
                "verdicts": [{"relevant": True, "reason": "fake grader"}],
                "attempts": 1, "total_tokens": 0, "context": "unused", "latency_s": 0.1}
    monkeypatch.setattr(S, "FAKE_LLM", True)
    monkeypatch.setattr(S, "get_response", fake_response)
    out = payload(call(S.server, "ask", {"question": "What is a stack?"}))
    assert seen["question"] == "What is a stack?"
    assert out == {"answer": "[FAKE_LLM] LIFO [Lecture 1 @ 1:15]",
                   "sources": ["Lecture 1 @ 1:15"],
                   "verdicts": [{"relevant": True, "reason": "fake grader"}],
                   "attempts": 1, "total_tokens": 0}


def test_ask_rejects_a_blank_question(monkeypatch):
    monkeypatch.setattr(S, "FAKE_LLM", True)
    assert "Ask a question first" in error_text(call(S.server, "ask", {"question": " "}))


def test_each_ask_gets_a_fresh_thread(monkeypatch):
    threads = []

    def fake_response(question, thread_id):
        threads.append(thread_id)
        return {"answer": "a", "sources": [], "verdicts": [], "attempts": 1, "total_tokens": 0}
    monkeypatch.setattr(S, "FAKE_LLM", True)
    monkeypatch.setattr(S, "get_response", fake_response)
    call(S.server, "ask", {"question": "one"})
    call(S.server, "ask", {"question": "two"})
    assert len(set(threads)) == 2      # no memory carried from one ask to the next


SERVER_ENV = {"FAKE_LLM": "1", "GROQ_API_KEY": "dummy_key_for_offline_tests"}


def test_real_server_over_stdio_with_fake_llm():
    """The real process, the way .mcp.json starts it: proves the module path works
    and ask costs zero tokens."""
    params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.server"],
                                   cwd=REPO_ROOT, env=SERVER_ENV)
    out = payload(call(params, "ask", {"question": "What is a stack?"}))
    assert out["answer"].startswith("[FAKE_LLM]"), out["answer"]   # needs the demo library
    assert out["total_tokens"] == 0


def test_server_prints_nothing_to_stdout():
    """stdout carries the protocol, so a stray print would corrupt it. While serving,
    the SDK points stdout at stderr; this covers what runs before that (every import).
    With stdin already closed, the server imports everything, then exits at once.
    (The SDK client only logs a stray line and carries on, so a tool call can't show it.)"""
    result = subprocess.run([sys.executable, "-m", "mcp_server.server"],
                            stdin=subprocess.DEVNULL, capture_output=True, cwd=REPO_ROOT,
                            env={**os.environ, **SERVER_ENV}, timeout=120)
    assert result.returncode == 0, result.stderr[-500:]
    assert result.stdout == b""
