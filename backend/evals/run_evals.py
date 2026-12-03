"""CourseLens — V4 evaluation harness.

Turns the known test corpus into real numbers. On a hand-labeled gold set it
measures three things and runs the grader ON-vs-OFF ablation:

  • retrieval hit-rate@5  — deterministic: is the correct source in the top-5
                            retrieved chunks? (timestamp overlap ±60s / page ±1)
  • answer keyword match  — cheap correctness sanity check
  • groundedness          — LLM-as-judge: is every claim supported by the context?
                            (imperfect — the judge is itself an LLM — but standard)

Off-corpus questions check the refusal path (does the grader decline instead of
hallucinating?).

PREREQS
  1. Ingest the test corpus first so the collection is populated:
         python -m backend.evals.run_evals --ingest
     (or upload test_dataset/audio/*.mp3 and test_dataset/slides/*.pdf in the app)
  2. Set GROQ_API_KEY (.env).

RUN
     python -m backend.evals.run_evals            # both modes, cached (same as --full)
     python -m backend.evals.run_evals --grader on
     python -m backend.evals.run_evals --no-cache
     python -m backend.evals.run_evals --quick    # 6 questions, grader ON, no cache

Results are printed and written to backend/evals/results.md (paste into README).
--quick never writes results.md: it compares against it and exits 0 ok, 1 a metric
dropped, 2 stopped early at the Groq rate limit. With FAKE_LLM=1 nothing is written
to results.md or .cache.json, in any mode.
"""
import argparse
import hashlib
import json
import os
import sys
from collections import defaultdict

import groq
from langchain_core.messages import HumanMessage, SystemMessage

from backend import graph as G
from backend.config import FAKE_LLM, TOP_K
from backend.retry import call_with_retry
from backend.store import similarity_search

HERE = os.path.dirname(os.path.abspath(__file__))
GOLD = os.path.join(HERE, "gold.jsonl")
CACHE = os.path.join(HERE, ".cache.json")
RESULTS = os.path.join(HERE, "results.md")

# --quick: two audio questions, slide text, a figure, an obvious refusal (OOC1) and
# a near-miss refusal (OOC4: A* sounds like the graph lecture but isn't in it).
QUICK_IDS = ["A1", "D3", "C1", "C4", "OOC1", "OOC4"]

WIRING_BANNER = ("FAKE_LLM=1: wiring check only. Answers are canned, so these numbers "
                 "say nothing about quality, and drops are not flagged.")

JUDGE_PROMPT = (
    "You are a strict groundedness judge. Given CONTEXT and an ANSWER, decide whether "
    "EVERY factual claim in the answer is supported by the context. If any claim is "
    "unsupported, it is NOT grounded. A refusal ('I couldn't find...') counts as "
    "grounded. Respond with ONLY a JSON object: "
    '{"grounded": true or false, "reason": "<one short sentence>"}'
)


# ── PURE HELPERS (unit-tested offline) ───────────────────────────────────────
def _retrieval_hit(metas, gold):
    """Is the expected source present in the retrieved chunk metadatas, with the
    timestamp/page landing where we expect?"""
    name = gold["expected_source_name"]
    stype = gold["expected_source_type"]
    for m in metas:
        if m.get("source_name") != name:
            continue
        if stype in ("audio", "youtube"):
            ts = m.get("ts_start")
            te = m.get("ts_end", ts)
            if ts is None:
                continue
            if te is None:
                te = ts
            lo, hi = gold["expected_ts_range"]
            if ts <= hi + 60 and te >= lo - 60:   # overlap within ±60s tolerance
                return True
        else:  # pdf_text / pdf_figure — require the right stream and near page
            if m.get("source_type") != stype:
                continue
            pg = m.get("page")
            if pg is not None and abs(pg - gold["expected_page"]) <= 1:
                return True
    return False


def _keyword_hit(answer, keywords):
    """True if ANY expected keyword appears in the answer (case-insensitive)."""
    a = answer.lower()
    return any(k.lower() in a for k in (keywords or []))


# Phrases that signal a decline — the grader's refusal template plus the ways the
# generator declines in its own words (its prompt says "say so honestly"). If only
# the template counted, grader-off refusal accuracy would be 0% by construction
# instead of by measurement.
_REFUSAL_MARKERS = (
    "couldn't find", "could not find",
    "not in your materials", "not in the context", "not in the provided context",
    "doesn't contain", "does not contain", "don't contain", "do not contain",
    "cannot answer", "can't answer", "unable to answer", "unable to find",
    "cannot provide", "can't provide", "unable to provide",
    "no information", "not covered", "isn't covered", "not cover", "not mention",
    "not mentioned", "isn't mentioned", "is not mentioned",
    "don't have information", "do not have information",
)


def _is_refusal(answer):
    """Did the system decline (in any phrasing)? A curly ’ counts as a straight '."""
    a = answer.lower().replace("\u2019", "'")
    return any(m in a for m in _REFUSAL_MARKERS)


def _parse_groundedness(raw):
    """Parse the judge's JSON. Conservative: unparseable → not grounded."""
    try:
        import re
        obj = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
        return bool(obj["grounded"])
    except Exception:
        return False


def _pct(xs):
    xs = list(xs)
    return 100.0 * sum(1 for x in xs if x) / len(xs) if xs else 0.0


def _summarize(rows):
    """Aggregate row dicts into overall + per-modality metrics."""
    corpus = [r for r in rows if not r.get("refusal_case")]
    refusals = [r for r in rows if r.get("refusal_case")]
    by_mod = defaultdict(list)
    for r in corpus:
        by_mod[r["modality"]].append(r)
    out = {
        "n": len(corpus),
        "hit_rate": _pct(r["hit"] for r in corpus),
        "keyword": _pct(r["kw"] for r in corpus),
        "grounded": _pct(r["grounded"] for r in corpus),
        "refusal_acc": _pct(r["refusal"] for r in refusals) if refusals else None,
        "per_modality": {
            mod: {
                "n": len(rs),
                "hit_rate": _pct(r["hit"] for r in rs),
                "keyword": _pct(r["kw"] for r in rs),
                "grounded": _pct(r["grounded"] for r in rs),
            }
            for mod, rs in sorted(by_mod.items())
        },
    }
    return out


# Metric rows as (label in results.md, key in a summary). _markdown writes them and
# _baseline reads them back, so the two can't drift apart.
METRICS = [
    ("Retrieval hit-rate@5", "hit_rate"),
    ("Answer keyword match", "keyword"),
    ("Groundedness (LLM-judge)", "grounded"),
    ("Refusal accuracy (off-corpus)", "refusal_acc"),
]


def _markdown(summaries):
    """summaries: {mode_label: summary_dict}. Build a comparison markdown report."""
    lines = ["# CourseLens — Eval Results", ""]
    lines.append("| Metric | " + " | ".join(summaries) + " |")
    lines.append("|---|" + "---|" * len(summaries))

    def row(label, key, fmt="{:.0f}%"):
        cells = []
        for s in summaries.values():
            v = s.get(key)
            cells.append("—" if v is None else fmt.format(v))
        lines.append(f"| {label} | " + " | ".join(cells) + " |")

    for label, key in METRICS:
        row(label, key)
    lines.append("| Corpus questions (n) | " +
                 " | ".join(str(s["n"]) for s in summaries.values()) + " |")

    # Per-modality (use the first mode's breakdown for the modality list).
    lines += ["", "### Per-modality hit-rate@5", "",
              "| Modality | " + " | ".join(summaries) + " |",
              "|---|" + "---|" * len(summaries)]
    mods = sorted({m for s in summaries.values() for m in s["per_modality"]})
    for mod in mods:
        cells = []
        for s in summaries.values():
            pm = s["per_modality"].get(mod)
            cells.append("—" if not pm else f"{pm['hit_rate']:.0f}% (n={pm['n']})")
        lines.append(f"| {mod} | " + " | ".join(cells) + " |")

    # Ablation callout.
    if "grader ON" in summaries and "grader OFF" in summaries:
        on, off = summaries["grader ON"], summaries["grader OFF"]
        lines += ["", "### Ablation — corrective-RAG grader",
                  f"- Groundedness: **{off['grounded']:.0f}% → {on['grounded']:.0f}%** "
                  f"({on['grounded']-off['grounded']:+.0f} pts) with the grader on.",
                  f"- Off-corpus refusal accuracy: "
                  f"**{(off['refusal_acc'] or 0):.0f}% → {(on['refusal_acc'] or 0):.0f}%**."]
    lines.append("")
    return "\n".join(lines)


def _baseline(path):
    """The grader-ON column of results.md's metric table, as {key: percent or None}.
    Empty when the file or that column is missing: then there is nothing to compare."""
    if not os.path.exists(path):
        return {}
    keys = dict(METRICS)                                  # label -> summary key
    col, out = None, {}
    with open(path) as f:
        for line in f:
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if cells[0] == "Metric":                      # header of the metric table
                col = cells.index("grader ON") if "grader ON" in cells else None
            elif col is not None and cells[0] in keys:
                value = cells[col].rstrip("%")
                out[keys[cells[0]]] = None if value == "—" else float(value)
    return out


def _fmt(v):
    return "—" if v is None else f"{v:.0f}%"


def _compare(before, after, flag_drops=True):
    """The --quick table: Metric | Before | After | Change. A metric that went down is
    marked DROP unless flag_drops is False (FAKE_LLM). Returns (table, dropped labels)."""
    lines = ["| Metric | Before (results.md, grader ON) | After | Change |",
             "|---|---|---|---|"]
    drops = []
    for label, key in METRICS:
        b, a = before.get(key), after.get(key)
        change = "—"
        if flag_drops and a is not None and b is not None:
            change = f"{a - b:+.0f} pts"
            if a < b:
                change += " ⚠️ DROP"
                drops.append(label)
        lines.append(f"| {label} | {_fmt(b)} | {_fmt(a)} | {change} |")
    return "\n".join(lines), drops


# ── CACHE ────────────────────────────────────────────────────────────────────
def _load_cache():
    if os.path.exists(CACHE):
        try:
            return json.load(open(CACHE))
        except Exception:
            return {}
    return {}


def _save_cache(cache):
    json.dump(cache, open(CACHE, "w"))


def _ck(mode, tag, question):
    return hashlib.sha1(f"{mode}|{tag}|{question}".encode()).hexdigest()[:16]


def _cached(cache, use_cache, key, compute):
    """cache[key] if reading is allowed, else compute() and save it. cache=None turns
    caching off completely: nothing is read and .cache.json is never written."""
    if cache is not None and use_cache and key in cache:
        return cache[key]
    value = compute()
    if cache is not None:
        cache[key] = value
        _save_cache(cache)
    return value


# ── RUN ──────────────────────────────────────────────────────────────────────
def _load_gold():
    with open(GOLD) as f:
        return [json.loads(line) for line in f if line.strip()]


def _judge_groundedness(answer, context):
    # Give the judge the FULL retrieved context (top-5 chunks ≈ 6 KB — well within
    # the model's window). Truncating it would flag answers as ungrounded merely
    # because their supporting chunk fell past the cutoff. 12000 chars is a
    # safety cap, not an expected truncation point.
    raw = call_with_retry(lambda: G.llm.invoke([
        SystemMessage(content=JUDGE_PROMPT),
        HumanMessage(content=f"CONTEXT:\n{context[:12000]}\n\nANSWER:\n{answer}"),
    ])).content
    return _parse_groundedness(raw)


def _answer(g, question, key):
    """Ask the graph (the expensive LLM part); keep only what scoring needs."""
    r = G.get_response(question, thread_id=f"eval-{key}", graph_override=g)
    return {"answer": r["answer"], "context": r["context"]}


def run(grader_on, cache, use_cache=True, only_ids=None):
    """Evaluate one mode. Returns (summary, interrupted). A Groq rate limit stops
    the pass gracefully with partial results rather than crashing. With a cache,
    progress is saved, so a later re-run resumes cheaply. cache=None (--quick, or any
    FAKE_LLM run): no caching at all. only_ids: just these gold questions (--quick)."""
    mode = "on" if grader_on else "off"
    g = G.build_graph(grader_on)
    rows = []
    interrupted = False
    for gold in _load_gold():
        if only_ids is not None and gold["id"] not in only_ids:
            continue
        q = gold["question"]
        print(f"  {gold['id']:5s} ", end="", flush=True)   # live progress
        try:
            rk = _ck(mode, "resp", q)
            resp = _cached(cache, use_cache, rk, lambda: _answer(g, q, rk))
            answer, context = resp["answer"], resp["context"]

            if gold.get("expected") == "refusal":
                refused = _is_refusal(answer)
                print(f"refusal={'✓' if refused else '✗'}", flush=True)
                rows.append({"id": gold["id"], "refusal_case": True, "refusal": refused})
                continue

            # Retrieval hit-rate is deterministic and grader-independent.
            metas = [d.metadata for d in similarity_search(q, k=TOP_K)]
            hit = _retrieval_hit(metas, gold)
            kw = _keyword_hit(answer, gold.get("answer_keywords"))

            gk = _ck(mode, "gnd", q)
            grounded = _cached(cache, use_cache, gk,
                               lambda: _judge_groundedness(answer, context))

            print(f"hit={'✓' if hit else '✗'} kw={'✓' if kw else '✗'} "
                  f"grounded={'✓' if grounded else '✗'}", flush=True)
            rows.append({"id": gold["id"], "modality": gold["expected_source_type"],
                         "hit": hit, "kw": kw, "grounded": grounded})
        except groq.RateLimitError as e:
            print("\n  ⚠️  Groq rate limit reached — stopping this pass with partial "
                  "results.\n      Re-run when it resets (a full run resumes from its cache).",
                  flush=True)
            print(f"      {str(e)[:110]}", flush=True)
            interrupted = True
            break
    return _summarize(rows), interrupted


def quick():
    """--quick: grader ON, the QUICK_IDS questions only, no cache, results.md untouched.
    Prints Before (results.md) vs After and returns the exit code:
    0 ok, 1 a metric dropped, 2 stopped early at the Groq rate limit."""
    print(f"\n=== Quick eval: grader ON, {' '.join(QUICK_IDS)} ===")
    if FAKE_LLM:
        print(WIRING_BANNER)
    after, interrupted = run(True, cache=None, only_ids=QUICK_IDS)
    before = _baseline(RESULTS)
    table, drops = _compare(before, after, flag_drops=not FAKE_LLM)
    print("\n" + table)
    print(f"\nAfter = {after['n']} corpus questions + the refusal checks from this run. "
          "Before = the last full run.")
    if not before:
        print("No grader-ON baseline in results.md, so nothing was compared.")
    if interrupted:
        print("Stopped early at the Groq rate limit: the numbers are partial.")
        return 2
    if drops:
        print("Dropped: " + ", ".join(drops))
        return 1
    return 0


def _ingest_test_corpus():
    """Convenience: ingest test_dataset audio + slides so the harness has data."""
    from backend.config import PROJECT_DIR
    from backend.ingest.dispatch import ingest_file
    root = os.path.join(PROJECT_DIR, "test_dataset")
    files = [os.path.join(root, "audio", "lecture_graph_algorithms.mp3"),
             os.path.join(root, "audio", "me_at_the_zoo.mp3"),
             os.path.join(root, "audio", "lecture_data_structures.mp3"),
             os.path.join(root, "slides", "sorting_algorithms_slides.pdf"),
             os.path.join(root, "slides", "data_structures_slides.pdf")]
    for f in files:
        if os.path.exists(f):
            print(f"ingesting {os.path.basename(f)} …")
            n = ingest_file(f, os.path.basename(f))
            print("  already ingested — skipped" if n is None else f"  {n} chunks")


def main():
    ap = argparse.ArgumentParser()
    size = ap.add_mutually_exclusive_group()
    size.add_argument("--quick", action="store_true",
                      help=f"{len(QUICK_IDS)} questions, grader ON, no cache; "
                           "compare with results.md and never write it")
    size.add_argument("--full", action="store_true",
                      help="every gold question (the default when neither is given)")
    ap.add_argument("--grader", choices=["on", "off", "both"], default="both")
    ap.add_argument("--no-cache", action="store_true")
    ap.add_argument("--ingest", action="store_true",
                    help="ingest the test corpus first, then evaluate")
    args = ap.parse_args()
    if args.quick and (args.grader != "both" or args.no_cache):
        ap.error("--quick always runs grader ON without the cache; drop --grader/--no-cache")

    if args.ingest:
        _ingest_test_corpus()
    if args.quick:
        sys.exit(quick())

    # FAKE_LLM answers are canned: keep them out of the real cache (cache=None).
    cache = None if FAKE_LLM else _load_cache()
    use_cache = not args.no_cache
    modes = {"on": [True], "off": [False], "both": [True, False]}[args.grader]

    summaries = {}
    interrupted_any = False
    for grader_on in modes:
        label = "grader ON" if grader_on else "grader OFF"
        print(f"\n=== Evaluating: {label} ===")
        summaries[label], interrupted = run(grader_on, cache, use_cache)
        interrupted_any = interrupted_any or interrupted

    report = _markdown(summaries)
    if interrupted_any:
        report += ("\n> ⚠️ A pass stopped early at the Groq daily token limit, so some "
                   "numbers are partial. Re-run when the limit resets — the cache makes "
                   "it cheap (completed questions are reused).\n")
    if FAKE_LLM:   # ...and out of results.md, which is the real baseline
        print(f"\n{WIRING_BANNER}\n\n{report}\nresults.md not written (FAKE_LLM=1).")
        return
    with open(RESULTS, "w") as f:
        f.write(report)
    print("\n" + report)
    print(f"\nWritten to {RESULTS}")


if __name__ == "__main__":
    main()
