"""CourseLens MCP server (Phase 6): lets Claude Code look inside the course library.

Three tools over stdio, none of which can spend Groq quota:
- library: every source in the demo library, with its chunk count and types
- search:  the chunks retrieval returns for a query, nearest first, with distances
- ask:     the whole question graph, but only under FAKE_LLM=1 (canned replies)

Dev-only: .dockerignore keeps this folder out of the image, so Render never runs it.
Claude Code starts it from .mcp.json; by hand: venv/bin/python -m mcp_server.server
"""
import uuid
from collections import defaultdict

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from backend.config import FAKE_LLM, TOP_K
from backend.graph import _label, get_response
from backend.store import vectorstore

MAX_K = 10   # ten ~1,000-character chunks is plenty for one look, and keeps replies small

server = MCPServer(
    "courselens",
    instructions="The CourseLens course library. library and search are local and free. "
                 "ask is fake-only (FAKE_LLM=1): it checks the wiring, never answer quality.",
)


@server.tool()
def library() -> dict:
    """List every source in the CourseLens demo library with its chunk count and types.
    Local Chroma read, no Groq."""
    data = vectorstore.get(include=["metadatas"])
    by_name = defaultdict(lambda: {"chunks": 0, "types": set()})
    for meta in data.get("metadatas", []):
        if meta and meta.get("source_name"):
            entry = by_name[meta["source_name"]]
            entry["chunks"] += 1
            entry["types"].add(meta.get("source_type"))
    return {"sources": [
        {"name": name, "chunks": e["chunks"], "types": sorted(t for t in e["types"] if t)}
        for name, e in sorted(by_name.items())
    ]}


@server.tool()
def search(query: str, k: int = TOP_K) -> dict:
    """The top-k demo-library chunks for a query, nearest first: what the grader and the
    answer step see when no browser id is given. distance is Chroma's (lower = closer).
    k is capped at 10. Local, no Groq."""
    if not query.strip():
        raise ToolError("Give a search query.")
    k = max(1, min(k, MAX_K))
    hits = vectorstore.similarity_search_with_score(query, k=k)
    return {"query": query, "results": [
        {"label": _label(doc.metadata), "source_type": doc.metadata.get("source_type"),
         "distance": round(score, 3), "text": doc.page_content}
        for doc, score in hits
    ]}


@server.tool()
def ask(question: str) -> dict:
    """Run a question through the full graph (rewrite, retrieve, grade, generate).
    Fake-only: the model replies are canned (FAKE_LLM=1), so it costs zero Groq and
    shows the routing, sources and citations, never answer quality."""
    if not FAKE_LLM:
        raise ToolError("ask runs only when the server starts with FAKE_LLM=1, so it can "
                        "never spend Groq quota. Use the web app or /eval for real answers.")
    question = question.strip()   # the same cleanup /api/ask does
    if not question:
        raise ToolError("Ask a question first.")
    r = get_response(question, thread_id=str(uuid.uuid4()))   # a fresh thread every call
    return {
        "answer": r["answer"],
        "sources": [s["label"] for s in r["sources"]],
        "verdicts": r["verdicts"],
        "attempts": r["attempts"],
        "total_tokens": r["total_tokens"],
    }


if __name__ == "__main__":
    server.run()   # stdio: Claude Code writes requests to stdin and reads replies on stdout
