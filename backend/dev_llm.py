"""CourseLens — dev-only stand-ins for the Groq chat model (Phase 3).

Imported only when FAKE_LLM=1 or LLM_CACHE=1 (see make_llm in backend/graph.py),
so the live app never loads this file. Both classes offer the one method the
pipeline uses: invoke(messages) -> AIMessage.
"""
import hashlib
import json
import os

from langchain_core.messages import AIMessage

from backend.config import LLM_CACHE_DIR

CONTEXT_MARKER = "Context from the course materials:\n"   # set by graph.generate


class FakeLLM:
    """FAKE_LLM=1: canned replies, no network, no tokens. It reads the system prompt
    to see which step is calling, and replies in the format that step parses."""

    model_name = "fake-llm"

    def invoke(self, messages):
        return AIMessage(content=_fake_reply(messages[0].content, messages[-1].content))


def _fake_reply(system, last):
    if "relevance grader" in system:                     # graph.grade
        return '{"relevant": true, "reason": "fake grader"}'
    if "groundedness judge" in system:                   # eval harness judge
        return '{"grounded": true, "reason": "fake judge"}'
    if "JSON array" in system:                           # Course Map concepts
        return '["Fake concept A", "Fake concept B", "Fake concept C", "Fake concept D"]'
    if "standalone search query" in system:              # graph.rewrite_query
        return last
    if "Rewrite the search query" in system:             # graph.rewrite_retry
        return last.splitlines()[0].removeprefix("Original question: ")
    if CONTEXT_MARKER in system:                         # graph.generate
        first_chunk = system.split(CONTEXT_MARKER, 1)[1].split("\n\n---\n\n")[0]
        label, _, text = first_chunk.partition("\n")
        return f"[FAKE_LLM] {text[:300]} {label}"        # echo the top chunk, cited
    return "[FAKE_LLM] canned reply"


def cache_key(llm, messages):
    """sha256 of the model, its params and every message: any change is a miss."""
    request = {
        "model": llm.model_name,
        "params": {p: getattr(llm, p, None)
                   for p in ("temperature", "max_tokens", "reasoning_effort")},
        "messages": [[m.type, m.content] for m in messages],
    }
    return hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()


class CachedLLM:
    """LLM_CACHE=1: wraps the real model. A request seen before is answered from
    .llm_cache/<key>.json; a new one goes to Groq and its reply is saved."""

    def __init__(self, llm, cache_dir=LLM_CACHE_DIR):
        self.llm = llm
        self.model_name = llm.model_name
        self.cache_dir = cache_dir

    def invoke(self, messages):
        path = os.path.join(self.cache_dir, cache_key(self.llm, messages) + ".json")
        if os.path.exists(path):
            with open(path) as f:
                return AIMessage(content=json.load(f)["content"])
        reply = self.llm.invoke(messages)
        os.makedirs(self.cache_dir, exist_ok=True)
        with open(path, "w") as f:
            json.dump({"content": reply.content}, f)
        return reply
