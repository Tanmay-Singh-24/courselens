"""Dev-only Groq safeguards (Phase 3): FAKE_LLM, LLM_CACHE, QUOTA_GUARD.

Fully offline. Each fake reply is fed to the REAL parser of the step that asked
for it, so a prompt change that breaks the fake shows up here.
"""
import groq
import httpx
import pytest
from langchain_core.documents import Document
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_groq import ChatGroq

import backend.graph as G
from backend import retry as R
from backend.concept_map import EXTRACT_PROMPT, _parse_concepts
from backend.config import TEXT_MODEL
from backend.dev_llm import CachedLLM, FakeLLM, cache_key
from backend.evals.run_evals import JUDGE_PROMPT, _parse_groundedness
from backend.ingest import audio, pdf


def ask_fake(system, human):
    return FakeLLM().invoke([SystemMessage(content=system), HumanMessage(content=human)]).content


# ── FAKE_LLM: each step gets a reply it can parse ───────────────────────────
def test_fake_grader_reply_parses():
    verdict = G._parse_grade(ask_fake(G.GRADER_PROMPT, "Question: q\n\nRetrieved context:\nx"))
    assert verdict == {"relevant": True, "reason": "fake grader"}   # parsed, not the fallback


def test_fake_judge_reply_parses():
    assert _parse_groundedness(ask_fake(JUDGE_PROMPT, "CONTEXT:\nx\n\nANSWER:\ny")) is True


def test_fake_concepts_parse():
    assert len(_parse_concepts(ask_fake(EXTRACT_PROMPT, "lecture text"))) == 4


def test_fake_rewrite_returns_latest_question():
    assert ask_fake(G.REWRITE_PROMPT, "and DFS?") == "and DFS?"


def test_fake_retry_returns_original_question():
    human = "Original question: What is BFS?\nPrevious query that failed: bfs\nNew query:"
    assert ask_fake(G.RETRY_PROMPT, human) == "What is BFS?"


def test_fake_answer_echoes_and_cites_the_top_chunk():
    system = (f"{G.SYSTEM_PROMPT}\n\nContext from the course materials:\n"
              "[lec @ 0:10]\nBFS uses a queue.\n\n---\n\n[slides p.2]\nother")
    answer = ask_fake(system, "What does BFS use?")
    assert answer.startswith("[FAKE_LLM]")
    assert "BFS uses a queue." in answer and "[lec @ 0:10]" in answer
    assert "other" not in answer


def test_fake_llm_runs_the_whole_graph_offline(monkeypatch):
    docs = [Document(page_content="Dijkstra runs in O(E log V).",
                     metadata={"source_name": "lec", "source_type": "audio", "ts_start": 40})]
    monkeypatch.setattr(G, "llm", FakeLLM())
    monkeypatch.setattr(G, "similarity_search", lambda q, k, library_id=None: docs)
    r = G.get_response("How fast is Dijkstra?", thread_id="fake-1",
                       graph_override=G.build_graph(True))
    assert "O(E log V)" in r["answer"] and "[lec @ 0:40]" in r["answer"]
    assert r["attempts"] == 1 and r["total_tokens"] == 0     # nothing was spent


# ── make_llm: no flags = exactly the old model ──────────────────────────────
def flags(monkeypatch, fake=False, cache=False, guard=False):
    monkeypatch.setattr(G, "FAKE_LLM", fake)
    monkeypatch.setattr(G, "LLM_CACHE", cache)
    monkeypatch.setattr(G, "QUOTA_GUARD", guard)


def test_no_flags_builds_the_same_groq_model(monkeypatch):
    flags(monkeypatch)
    llm = G.make_llm()
    old = ChatGroq(model=TEXT_MODEL, temperature=0)    # the line make_llm replaced
    skip = {"client", "async_client"}                  # live connection objects
    assert type(llm) is ChatGroq
    assert llm.model_dump(exclude=skip) == old.model_dump(exclude=skip)   # every setting


def test_fake_flag_builds_ask_fake(monkeypatch):
    flags(monkeypatch, fake=True, cache=True)       # FAKE_LLM wins over the cache
    assert isinstance(G.make_llm(), FakeLLM)


def test_cache_flag_wraps_groq(monkeypatch):
    flags(monkeypatch, cache=True)
    llm = G.make_llm()
    assert isinstance(llm, CachedLLM) and type(llm.llm) is ChatGroq


def test_quota_guard_turns_off_sdk_retries(monkeypatch):
    flags(monkeypatch, guard=True)
    assert G.make_llm().max_retries == 0


# ── LLM_CACHE ────────────────────────────────────────────────────────────────
class CountingLLM:
    """Stands in for Groq: counts calls, replies 'reply 1', 'reply 2', ..."""

    def __init__(self, model_name="m", temperature=0):
        self.model_name, self.temperature, self.calls = model_name, temperature, 0

    def invoke(self, messages):
        self.calls += 1
        return AIMessage(content=f"reply {self.calls}")


MSGS = [SystemMessage(content="sys"), HumanMessage(content="question")]


def test_cache_hit_skips_the_model(tmp_path):
    inner = CountingLLM()
    cached = CachedLLM(inner, cache_dir=str(tmp_path))
    assert cached.invoke(MSGS).content == "reply 1"
    assert cached.invoke(MSGS).content == "reply 1"   # second time from disk
    assert inner.calls == 1


def test_cache_survives_a_restart(tmp_path):
    CachedLLM(CountingLLM(), cache_dir=str(tmp_path)).invoke(MSGS)
    fresh = CountingLLM()
    assert CachedLLM(fresh, cache_dir=str(tmp_path)).invoke(MSGS).content == "reply 1"
    assert fresh.calls == 0


def groq_over_fake_network(requests):
    """A real ChatGroq whose HTTP layer is fake: each request is recorded in
    `requests` and answered with a canned Groq reply. Nothing leaves the machine."""
    def handle(request):
        requests.append(request.url.path)
        return httpx.Response(200, json={
            "id": "fake", "object": "chat.completion", "created": 0, "model": TEXT_MODEL,
            "choices": [{"index": 0, "finish_reason": "stop",
                         "message": {"role": "assistant", "content": f"reply {len(requests)}"}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})
    client = httpx.Client(transport=httpx.MockTransport(handle))
    return ChatGroq(model=TEXT_MODEL, temperature=0, api_key="dummy", http_client=client)


def test_repeat_identical_call_makes_zero_network_requests(tmp_path):
    requests = []
    cached = CachedLLM(groq_over_fake_network(requests), cache_dir=str(tmp_path))
    first = cached.invoke(MSGS)
    assert requests == ["/openai/v1/chat/completions"]   # first call: one request
    second = cached.invoke(MSGS)
    assert len(requests) == 1                            # identical repeat: none
    assert second.content == first.content == "reply 1"


def test_any_change_is_a_cache_miss():
    base = cache_key(CountingLLM(), MSGS)
    assert cache_key(CountingLLM(model_name="other"), MSGS) != base
    assert cache_key(CountingLLM(temperature=0.7), MSGS) != base
    assert cache_key(CountingLLM(), [SystemMessage(content="sys"),
                                     HumanMessage(content="question!")]) != base


# ── QUOTA_GUARD ──────────────────────────────────────────────────────────────
def api_error(status):
    request = httpx.Request("POST", "https://api.groq.com/openai/v1/chat/completions")
    response = httpx.Response(status_code=status, request=request, json={})
    cls = groq.RateLimitError if status == 429 else groq.InternalServerError
    return cls("boom", response=response, body=None)


def count_calls(status, fail_times=99):
    """A function that raises `status` `fail_times` times, then returns 'ok'."""
    calls = []

    def fn():
        calls.append(1)
        if len(calls) <= fail_times:
            raise api_error(status)
        return "ok"
    return fn, calls


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(R.time, "sleep", lambda s: None)


def test_guard_stops_after_two_retries_with_a_plain_message(monkeypatch):
    monkeypatch.setattr(R, "QUOTA_GUARD", True)
    fn, calls = count_calls(429)
    with pytest.raises(groq.RateLimitError, match="^Groq quota hit, try again later$"):
        R.call_with_retry(fn)
    assert len(calls) == 3                            # 1 try + 2 retries


def test_guard_recovers_if_the_429_clears(monkeypatch):
    monkeypatch.setattr(R, "QUOTA_GUARD", True)
    fn, calls = count_calls(429, fail_times=2)
    assert R.call_with_retry(fn) == "ok" and len(calls) == 3


def test_guard_leaves_other_errors_alone(monkeypatch):
    monkeypatch.setattr(R, "QUOTA_GUARD", True)
    fn, calls = count_calls(503)
    with pytest.raises(groq.InternalServerError):
        R.call_with_retry(fn)
    assert len(calls) == R.DEFAULT_ATTEMPTS


def test_without_guard_a_429_keeps_the_normal_five_attempts(monkeypatch):
    monkeypatch.setattr(R, "QUOTA_GUARD", False)
    fn, calls = count_calls(429)
    with pytest.raises(groq.RateLimitError, match="^boom$"):   # original error, unchanged
        R.call_with_retry(fn)
    assert len(calls) == R.DEFAULT_ATTEMPTS == 5


# ── FAKE_LLM blocks the Groq calls it can't fake ─────────────────────────────
@pytest.mark.parametrize("module", [audio, pdf])
def test_fake_llm_blocks_whisper_and_vision(monkeypatch, module):
    monkeypatch.setattr(module, "FAKE_LLM", True)
    monkeypatch.setattr(module, "_groq_client", None)
    with pytest.raises(RuntimeError, match="FAKE_LLM=1 blocks real Groq calls"):
        module._client()
