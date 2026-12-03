"""Eval-harness scoring logic — the metrics must be right or the numbers lie."""
import sys

import pytest
from langchain_core.documents import Document

import backend.evals.run_evals as E
import backend.graph as G
from backend.dev_llm import FakeLLM


# ── retrieval hit scoring ────────────────────────────────────────────────────
AUDIO_GOLD = {"expected_source_name": "lec", "expected_source_type": "audio",
              "expected_ts_range": [38, 57]}


def test_audio_hit_on_overlap():
    metas = [{"source_name": "lec", "source_type": "audio", "ts_start": 40, "ts_end": 55}]
    assert E._retrieval_hit(metas, AUDIO_GOLD)


def test_audio_hit_within_tolerance():
    # ±60s tolerance: a chunk starting 50s after the range still counts.
    metas = [{"source_name": "lec", "source_type": "audio", "ts_start": 100, "ts_end": 110}]
    assert E._retrieval_hit(metas, AUDIO_GOLD)


def test_audio_miss_far_away():
    metas = [{"source_name": "lec", "source_type": "audio", "ts_start": 300, "ts_end": 310}]
    assert not E._retrieval_hit(metas, AUDIO_GOLD)


def test_wrong_source_misses():
    metas = [{"source_name": "other", "source_type": "audio", "ts_start": 40, "ts_end": 55}]
    assert not E._retrieval_hit(metas, AUDIO_GOLD)


PAGE_GOLD = {"expected_source_name": "sl", "expected_source_type": "pdf_text",
             "expected_page": 1}


def test_page_hit_with_tolerance():
    assert E._retrieval_hit([{"source_name": "sl", "source_type": "pdf_text", "page": 2}], PAGE_GOLD)


def test_wrong_stream_misses():
    # A figure chunk must not satisfy a pdf_text expectation.
    assert not E._retrieval_hit([{"source_name": "sl", "source_type": "pdf_figure", "page": 1}], PAGE_GOLD)


# ── answer scoring ───────────────────────────────────────────────────────────
def test_keyword_hit_any_match_case_insensitive():
    assert E._keyword_hit("Runs in O(E log V) time", ["log v"])
    assert not E._keyword_hit("nothing relevant", ["prim"])


def test_refusal_detection():
    assert E._is_refusal("I couldn't find anything in your materials that answers that.")
    assert not E._is_refusal("The answer is 42.")


def test_refusal_detection_catches_generator_phrasings():
    # The grader-off baseline declines in its own words — that must count as a
    # refusal too, or the ablation compares against a strawman.
    assert E._is_refusal("The provided context does not contain information about France.")
    assert E._is_refusal("I cannot answer that based on the course materials.")
    assert E._is_refusal("The capital of France is not mentioned in the context.")
    # Real grader-off outputs observed in eval runs — must count as refusals:
    assert E._is_refusal("The provided context does not mention the capital of France.")
    assert E._is_refusal("Therefore, I cannot provide an answer to this question.")
    # From the Phase 9 full run: gpt-oss-120b writes curly apostrophes (’).
    assert E._is_refusal("I’m sorry, but the course materials you provided don’t contain "
                         "any information about the capital of France.")
    assert E._is_refusal("I’m sorry, but the time complexity of the A* search algorithm "
                         "isn’t covered in the provided course materials.")
    assert not E._is_refusal("Dijkstra’s algorithm runs in O(E log V) time.")   # fold alone


def test_groundedness_parse_is_conservative():
    assert E._parse_groundedness('{"grounded": true, "reason": "ok"}') is True
    assert E._parse_groundedness("garbage") is False   # unparseable → NOT grounded


# ── aggregation ──────────────────────────────────────────────────────────────
ROWS = [
    {"id": "A1", "modality": "audio", "hit": True, "kw": True, "grounded": True},
    {"id": "C1", "modality": "pdf_text", "hit": True, "kw": False, "grounded": True},
    {"id": "C4", "modality": "pdf_figure", "hit": False, "kw": True, "grounded": False},
    {"id": "OOC1", "refusal_case": True, "refusal": True},
]


def test_summarize_overall_and_per_modality():
    s = E._summarize(ROWS)
    assert s["n"] == 3
    assert round(s["hit_rate"]) == 67
    assert s["refusal_acc"] == 100.0
    assert set(s["per_modality"]) == {"audio", "pdf_text", "pdf_figure"}


def test_markdown_report_contains_ablation():
    s = E._summarize(ROWS)
    md = E._markdown({"grader ON": s, "grader OFF": s})
    assert "Retrieval hit-rate@5" in md
    assert "Ablation" in md and "Per-modality" in md


# ── --quick (Phase 4) ────────────────────────────────────────────────────────
def test_quick_ids_exist_and_cover_every_kind():
    gold = {g["id"]: g for g in E._load_gold()}
    assert set(E.QUICK_IDS) <= set(gold)
    kinds = {gold[i].get("expected_source_type", "refusal") for i in E.QUICK_IDS}
    assert kinds == {"audio", "pdf_text", "pdf_figure", "refusal"}


def test_baseline_reads_back_the_grader_on_column(tmp_path):
    on, off = E._summarize(ROWS), E._summarize(ROWS[:1])   # different numbers per column
    path = tmp_path / "results.md"
    path.write_text(E._markdown({"grader ON": on, "grader OFF": off}))
    assert E._baseline(str(path)) == {key: round(on[key]) for _, key in E.METRICS}


def test_committed_results_md_still_parses():
    # If results.md's layout changed, --quick would silently compare against nothing.
    assert set(E._baseline(E.RESULTS)) == {key for _, key in E.METRICS}


def test_missing_baseline_is_empty(tmp_path):
    assert E._baseline(str(tmp_path / "missing.md")) == {}


FULL = {"hit_rate": 100.0, "keyword": 100.0, "grounded": 100.0, "refusal_acc": 100.0}


def test_compare_flags_only_the_metric_that_dropped():
    after = dict(FULL, keyword=75.0, refusal_acc=None)     # None: no refusal rows ran
    table, drops = E._compare(FULL, after)
    assert drops == ["Answer keyword match"]
    assert "-25 pts ⚠️ DROP" in table and table.count("DROP") == 1


def test_compare_never_flags_under_fake_llm():
    table, drops = E._compare(FULL, dict(FULL, refusal_acc=0.0), flag_drops=False)
    assert drops == [] and "DROP" not in table


def test_cache_none_never_reads_or_writes(monkeypatch):
    saved = []
    monkeypatch.setattr(E, "_save_cache", saved.append)
    assert E._cached(None, True, "k", lambda: "fresh") == "fresh"
    assert saved == []


def test_cache_hit_and_no_cache_recompute(monkeypatch):
    monkeypatch.setattr(E, "_save_cache", lambda cache: None)
    cache = {"k": "old"}
    assert E._cached(cache, True, "k", lambda: "new") == "old"     # hit: no recompute
    assert E._cached(cache, False, "k", lambda: "new") == "new"    # --no-cache recomputes
    assert cache["k"] == "new"                                     # and still saves, as before


def offline_quick(monkeypatch, tmp_path, fake):
    """quick() end to end with FakeLLM, fake retrieval and temp results.md/cache paths.
    Returns (exit code, results.md text before, results.md text after)."""
    docs = [Document(page_content="Dijkstra runs in O(E log V).",
                     metadata={"source_name": "lec", "source_type": "audio", "ts_start": 40})]
    monkeypatch.setattr(G, "llm", FakeLLM())
    monkeypatch.setattr(G, "similarity_search", lambda q, k, library_id=None: docs)
    monkeypatch.setattr(E, "similarity_search", lambda q, k: docs)
    monkeypatch.setattr(E, "FAKE_LLM", fake)
    before = open(E.RESULTS).read()
    results = tmp_path / "results.md"
    results.write_text(before)
    monkeypatch.setattr(E, "RESULTS", str(results))
    monkeypatch.setattr(E, "CACHE", str(tmp_path / "cache.json"))
    return E.quick(), before, results.read_text()


def test_quick_fake_run_exits_0_and_writes_nothing(monkeypatch, tmp_path):
    code, before, after = offline_quick(monkeypatch, tmp_path, fake=True)
    assert code == 0
    assert after == before                                  # results.md untouched
    assert not (tmp_path / "cache.json").exists()           # no cache written


def test_quick_real_mode_exits_1_on_a_drop(monkeypatch, tmp_path):
    # FakeLLM's grader always says "relevant", so off-corpus questions get answered:
    # refusal accuracy falls from 100% to 0%. Without FAKE_LLM that is a drop.
    code, before, after = offline_quick(monkeypatch, tmp_path, fake=False)
    assert code == 1 and after == before


def test_quick_stopped_at_the_rate_limit_exits_2(monkeypatch):
    monkeypatch.setattr(E, "FAKE_LLM", False)
    monkeypatch.setattr(E, "run", lambda *a, **k: (E._summarize(ROWS), True))
    assert E.quick() == 2


@pytest.mark.parametrize("argv", [["--quick", "--full"], ["--quick", "--grader", "off"],
                                  ["--quick", "--no-cache"]])
def test_quick_rejects_flags_it_would_ignore(monkeypatch, argv):
    monkeypatch.setattr(sys, "argv", ["run_evals", *argv])
    with pytest.raises(SystemExit) as e:
        E.main()
    assert e.value.code == 2                                # argparse usage error
