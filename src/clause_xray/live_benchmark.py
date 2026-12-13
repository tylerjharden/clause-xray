"""Compact view of the cached Savant 1.4 MAPS benchmark.

The cached files keep the full completions and the scorer output. This module
copies the checked counts, the overlap figures, and the conflict texts the
benchmark page shows, and it refuses to write the view when the summary and the
run files disagree.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

CATEGORIES = (
    ("cross_clause_conflicts", "conflicts"),
    ("class_deviations_non_ecfr", "class_deviations"),
    ("flowdown_matrix", "flowdowns"),
    ("silent_ibr_traps", "silent_ibr"),
)
ARMS = (
    {
        "id": "full_context",
        "label": "Full Context (n=3, updated prompt)",
        "prompt_version": "updated",
        "files": [f"full_context_maps_run_{i}.json" for i in (1, 2, 3)],
        "description": "Complete FAR, complete DFARS, and the complete MAPS solicitation.",
    },
    {
        "id": "fair_rag",
        "label": "Fair RAG + BAAI/bge-reranker-base (n=3, updated prompt)",
        "prompt_version": "updated",
        "files": [f"fair_rag_maps_run_{i}.json" for i in (1, 2, 3)],
        "description": (
            "The complete MAPS solicitation, every cited FAR and DFARS section, the "
            "prescription section each cited clause names, and cross-encoder reranked "
            "related sections, cut at clause boundaries."
        ),
    },
    {
        "id": "original_full_context",
        "label": "Original Full Context (n=1, original prompt)",
        "prompt_version": "original",
        "files": ["full_context_maps_run.json"],
        "description": "The first published full-context call, before the prompt gained a notes array.",
    },
    {
        "id": "naive_bm25_k20",
        "label": "Naive BM25 baseline (k=20, n=1)",
        "prompt_version": "original",
        "files": ["rag_baseline_maps_run.json"],
        "description": "The first retrieval baseline, top 5 chunks per query.",
    },
    {
        "id": "naive_bm25_k100",
        "label": "Naive BM25 baseline (k=100, n=1)",
        "prompt_version": "original",
        "files": ["rag_baseline_maps_run_k100.json"],
        "description": "The first retrieval baseline, top 25 chunks per query.",
    },
)
MEAN_KEYS = (
    "prompt_tokens",
    "completion_tokens",
    "reasoning_tokens",
    "latency_s",
    "true_conflicts",
    "notes",
    "class_deviations",
    "flowdowns",
    "silent_ibr_traps",
    "findings_excluding_notes",
    "clause_verification_rate",
    "quote_match_rate_strict",
    "quote_match_rate_lenient",
)
PAIRS = (
    "fair_rag__vs__full_context",
    "fair_rag__vs__original_full_context",
    "fair_rag__vs__naive_bm25_k20",
    "fair_rag__vs__naive_bm25_k100",
    "full_context__vs__original_full_context",
    "full_context__vs__naive_bm25_k20",
    "full_context__vs__naive_bm25_k100",
)
SECTION = re.compile(r"\d{1,3}\.\d{3,4}(?:-\d+)?")


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _n(value: int) -> str:
    return f"{value:,}"


def _conflict(row: dict) -> dict:
    return {
        "id": row["id"],
        "reg_clause": row.get("reg_clause") or "",
        "maps_clauses": list(row.get("maps_clauses") or []),
        "why": row.get("why_conflict") or "",
        "reg_quote_null": row.get("reg_quote") is None,
        "maps_quote_null": row.get("maps_quote") is None,
    }


def _run_card(arm: dict, index: int, entry: dict, raw: dict) -> dict:
    name = arm["files"][index]
    if raw["model"] != "subq-savant-1.4" or raw["temperature"] != 1:
        raise ValueError(f"{name} is not subq-savant-1.4 at temperature 1")
    if raw["http_status"] != 200 or raw["finish_reason"] != "stop" or raw["stream"] is not True:
        raise ValueError(f"{name} is not a finished streaming call")
    if entry["file"] != name:
        raise ValueError(f"{name} is not the file the summary scored")
    if raw["usage"]["prompt_tokens"] != entry["usage"]["prompt_tokens"]:
        raise ValueError(f"{name} prompt tokens disagree")
    if raw["latency_s"] != entry["latency_s"]:
        raise ValueError(f"{name} latency disagrees")
    totals = entry["totals"]
    counts = totals["quote_status_counts"]
    categories = entry["categories"]
    return {
        "run": index + 1,
        "file": name,
        "max_tokens": raw["max_tokens"],
        "finish_reason": raw["finish_reason"],
        "prompt_tokens": raw["usage"]["prompt_tokens"],
        "completion_tokens": raw["usage"]["completion_tokens"],
        "reasoning_tokens": raw["usage"]["reasoning_tokens"],
        "cached_tokens": raw["usage"]["cached_tokens"],
        "latency_s": raw["latency_s"],
        "ttfb_content_s": raw.get("ttfb_content_s"),
        "true_conflicts": entry["true_conflicts"],
        "notes": entry["notes"],
        "conflicts_plus_notes": entry["conflicts_plus_notes"],
        "class_deviations": categories["class_deviations_non_ecfr"]["findings"],
        "flowdowns": categories["flowdown_matrix"]["findings"],
        "silent_ibr": categories["silent_ibr_traps"]["findings"],
        "findings_excluding_notes": totals["findings_excluding_notes"],
        "clauses_cited": totals["clause_numbers_cited"],
        "clauses_verified": totals["clause_numbers_verified"],
        "clause_verification_rate": totals["clause_verification_rate"],
        "quotes_nonnull": totals["quotes_nonnull"],
        "quotes_null": counts.get("null", 0),
        "quotes_strict": counts.get("strict", 0),
        "quotes_lenient": counts.get("lenient", 0),
        "quotes_not_found": counts.get("no", 0),
        "quotes_wrong_source": counts.get("wrong_source", 0),
        "quote_strict_rate": totals["quote_match_rate_strict"],
        "quote_lenient_rate": totals["quote_match_rate_lenient"],
    }


def _arm_card(arm: dict, summary: dict, cached: Path) -> dict:
    entries = summary["runs"][arm["id"]]
    aggregate = summary["aggregates"][arm["id"]]
    if len(entries) != len(arm["files"]) or aggregate["n_runs"] != len(arm["files"]):
        raise ValueError(f"{arm['id']} run count disagrees")
    runs = [
        _run_card(arm, index, entry, _read(cached / name))
        for index, (name, entry) in enumerate(zip(arm["files"], entries))
    ]
    means = {key: aggregate[key]["mean"] for key in MEAN_KEYS}
    ranges = {key: [aggregate[key]["min"], aggregate[key]["max"]] for key in MEAN_KEYS}
    combined = [run["conflicts_plus_notes"] for run in runs]
    return {
        "id": arm["id"],
        "label": arm["label"],
        "description": arm["description"],
        "prompt_version": arm["prompt_version"],
        "n": len(runs),
        "mean": means,
        "range": ranges,
        "conflicts_plus_notes": [min(combined), max(combined)],
        "runs": runs,
    }


def _overlap_block(block: dict, with_only: bool = False) -> dict:
    out = {}
    for key, value in block.items():
        if key.startswith("only_") and not with_only:
            continue
        out[key] = value
    return out


def _overlap(summary: dict, key: str) -> dict:
    section = summary[key]
    within = {
        arm: values["all"]
        for arm, values in section["within_arm_stability_mean_pairwise_jaccard"].items()
        if values["all"] is not None
    }
    cross = {pair: _overlap_block(section["cross_arm"][pair]["all"]) for pair in PAIRS}
    categories = {
        name: _overlap_block(section["cross_arm"]["fair_rag__vs__full_context"][name])
        for name, _label in CATEGORIES
    }
    return {
        "within_arm_stability": within,
        "cross_arm": cross,
        "fair_rag_vs_full_context_by_category": categories,
        "set_sizes": {
            arm: {name: sizes[name] for name in (*(c for c, _ in CATEGORIES), "all")}
            for arm, sizes in section["set_sizes"].items()
        },
    }


def _crosswalk(rows: list[dict], other: str) -> list[dict]:
    return [
        {
            "run": row["run"],
            "id": row["id"],
            "reg_clause": row["reg_clause"],
            "maps_clauses": row["maps_clauses"],
            "found_same_clause": row[f"found_by_{other}_same_clause"],
            "found_same_part": row[f"found_by_{other}_same_part"],
            "why_head": row["why_head"],
        }
        for row in rows
    ]


def _retrieval(summary: dict, cached: Path) -> dict:
    meta = summary["fair_rag_retrieval"]
    detail = _read(cached / "fair_rag_retrieval.json")
    sent = {
        item["num"] for key in ("guaranteed", "prescriptions", "reranked_selected") for item in detail[key]
    }
    expected = meta["guaranteed_count"] + meta["prescription_count"] + meta["selection"]["selected_count"]
    if len(sent) != expected:
        raise ValueError("fair RAG sections overlap or the retrieval file disagrees with the summary")
    return {
        "chunking": meta["chunking"],
        "pool_sections": meta["pool_sections"],
        "cited_sections": meta["guaranteed_count"],
        "cited_tokens": meta["guaranteed_tokens"],
        "prescription_sections": meta["prescription_count"],
        "prescription_tokens": meta["prescription_tokens"],
        "reranked_sections": meta["selection"]["selected_count"],
        "reranked_tokens": meta["selection"]["selected_tokens"],
        "candidate_pool_sections": meta["candidate_generation"]["candidate_pool_unique_sections"],
        "pairs_scored": meta["reranker"]["pairs_scored"],
        "reranker": meta["reranker"]["model"],
        "reranker_library": meta["reranker"]["library"],
        "sections_in_context": len(sent),
        "_sent": sorted(sent),
    }


def _retrieval_misses(original: list[dict], sent: set[str]) -> list[str]:
    misses = []
    for row in original:
        match = SECTION.match(row["reg_clause"])
        if match and match.group(0) not in sent and match.group(0) not in misses:
            misses.append(match.group(0))
    return misses


def _caveats(
    arms: dict[str, dict],
    constraints: list[str],
    misses: list[str],
    n_conflicts: int,
    no_clause: list[dict],
    no_part: list[dict],
    notes: list[str],
) -> list[dict]:
    full = arms["full_context"]
    original = arms["original_full_context"]
    k20 = arms["naive_bm25_k20"]["runs"][0]
    k100 = arms["naive_bm25_k100"]["runs"][0]
    orig = original["runs"][0]
    low, high = full["conflicts_plus_notes"]
    wide = ", ".join(f"{row['reg_clause'][0]} / {', '.join(row['maps_clauses'])}" for row in no_clause)
    part = ", ".join(row["reg_clause"][0] for row in no_part)
    return [
        {
            "id": "prompt-confound",
            "text": (
                "The n=3 arms use a prompt that adds an explicit notes array and a rule against "
                "listing non-conflicts as conflicts. The original full-context run and both naive "
                "BM25 runs used the earlier prompt. Full Context true conflicts moved from "
                f"{original['mean']['true_conflicts']:g} to a mean of {full['mean']['true_conflicts']:.1f} "
                f"while conflicts plus notes stayed at {low} to {high} per run "
                f"({original['runs'][0]['conflicts_plus_notes']} originally). Do not compare "
                "true-conflict counts across prompt versions without this caveat; "
                "use conflicts plus notes."
            ),
        },
        {
            "id": "naive-constraints",
            "text": (
                "The naive BM25 runs were a first, deliberately simple baseline, not a tuned one: "
                + "; ".join(constraints)
                + ". Their gap to the other arms mixes retrieval quality with these limits."
            ),
        },
        {
            "id": "retrieval-misses",
            "text": (
                f"Fair RAG's context did not contain {len(misses)} regulation sections that the "
                f"original full-context run anchors true conflicts on: {', '.join(misses)}."
            ),
        },
        {
            "id": "same-clause-misses",
            "text": (
                f"Of {n_conflicts} distinct Full Context conflicts, {len(no_clause)} have no "
                f"same-clause counterpart in any Fair RAG run ({wide}). Only {len(no_part)} "
                f"({part}) also has no same-part counterpart."
            ),
        },
        {
            "id": "execution-notes",
            "text": " ".join(notes)
            + " The harness now enforces a wall-clock deadline of 1,800 s per attempt "
            "(--timeout in benchmark/maps_rag_harness.py), which the clean cached run used.",
        },
        {
            "id": "unverified-numbers",
            "text": (
                f"The original full-context run cites {orig['clauses_cited']} clause numbers. "
                f"{orig['clauses_verified']} are a section heading in the FAR or DFARS text used "
                "for this check or appear in the MAPS text; "
                f"{orig['clauses_cited'] - orig['clauses_verified']} are neither."
            ),
        },
        {
            "id": "quote-shape",
            "text": (
                "A quote counts as strict when it is a substring of the named source after "
                "unicode, quote, and dash normalization, whitespace collapse, and lowercasing. "
                "Lenient also accepts a match after non-alphanumerics are removed, or one where "
                "every ellipsis-separated segment is found. Rates exclude null quotes. The "
                f"original run has {orig['quotes_strict']} strict matches out of "
                f"{orig['quotes_nonnull']} non-null quotes, {orig['quotes_lenient']} more that match "
                f"only leniently, {orig['quotes_not_found']} not found, and "
                f"{orig['quotes_wrong_source']} found only in a different corpus than the one named. "
                f"Naive BM25 k=20 left {k20['quotes_null']} quotes null."
            ),
        },
        {
            "id": "warm-cache",
            "text": (
                "The original-prompt calls streamed. Cached prompt tokens were "
                f"{_n(orig['cached_tokens'])} of {_n(orig['prompt_tokens'])} for the original full "
                f"context, {_n(k20['cached_tokens'])} of {_n(k20['prompt_tokens'])} for k=20, and "
                f"{_n(k100['cached_tokens'])} of {_n(k100['prompt_tokens'])} for k=100. Their "
                f"recorded times ({orig['latency_s']} s, {k20['latency_s']} s, {k100['latency_s']} s) "
                "are warm-cache completions, not a cold load of the corpus. The n=3 arms reported "
                "cached prompt tokens per run in the cached files."
            ),
        },
    ]


def build_live_benchmark(root: Path) -> dict:
    cached = root / "benchmark" / "cached"
    summary = _read(cached / "comparison_summary.json")
    if summary["model"] != "subq-savant-1.4":
        raise ValueError("summary is not for subq-savant-1.4")
    arms_list = [_arm_card(arm, summary, cached) for arm in ARMS]
    arms = {arm["id"]: arm for arm in arms_list}
    if arms["original_full_context"]["mean"]["true_conflicts"] != 9:
        raise ValueError("original full context should keep nine true conflicts")
    if arms["original_full_context"]["mean"]["notes"] != 1:
        raise ValueError("original full context should keep one note")

    original_run = _read(cached / "full_context_maps_run.json")
    note_ids = {item["id"] for item in summary["runs"]["original_full_context"][0]["notes_detail"]}
    original_rows = original_run["analysis"]["cross_clause_conflicts"]
    conflict_lists = {
        "original_full_context": {
            "conflicts": [_conflict(row) for row in original_rows if row["id"] not in note_ids],
            "notes": [_conflict(row) for row in original_rows if row["id"] in note_ids],
        },
        "naive_bm25_k20": {
            "conflicts": [
                _conflict(row)
                for row in _read(cached / "rag_baseline_maps_run.json")["analysis"][
                    "cross_clause_conflicts"
                ]
            ],
            "notes": [],
        },
        "naive_bm25_k100": {
            "conflicts": [
                _conflict(row)
                for row in _read(cached / "rag_baseline_maps_run_k100.json")["analysis"][
                    "cross_clause_conflicts"
                ]
            ],
            "notes": [],
        },
    }
    for name, expected in (
        ("original_full_context", 9),
        ("naive_bm25_k20", 2),
        ("naive_bm25_k100", 3),
    ):
        if len(conflict_lists[name]["conflicts"]) != arms[name]["mean"]["true_conflicts"]:
            raise ValueError(f"{name} conflict list disagrees with the summary")
        if len(conflict_lists[name]["conflicts"]) != expected:
            raise ValueError(f"{name} conflict count changed")

    retrieval = _retrieval(summary, cached)
    sent = set(retrieval.pop("_sent"))
    misses = _retrieval_misses(conflict_lists["original_full_context"]["conflicts"], sent)

    walk = _crosswalk(summary["conflict_crosswalks"]["full_context_conflicts_vs_fair_rag"], "fair_rag")
    back = _crosswalk(summary["conflict_crosswalks"]["fair_rag_conflicts_vs_full_context"], "full_context")
    no_clause = [row for row in walk if not row["found_same_clause"]]
    no_part = [row for row in walk if not row["found_same_part"]]
    limits = {arm: [run["max_tokens"] for run in arms[arm]["runs"]] for arm in arms}
    constraints = [
        item
        for item in summary["naive_bm25_baseline_constraints"]
        if not item.startswith("n=1 run per k")
    ] + [
        "n=1 run per k; max_tokens "
        f"{_n(limits['naive_bm25_k20'][0])} at k=20 and {_n(limits['naive_bm25_k100'][0])} at k=100"
    ]
    notes = [
        summary["execution_notes"][0],
        "All runs use temperature 1. max_tokens was "
        f"{_n(limits['full_context'][0])} for the n=3 arms, {_n(limits['original_full_context'][0])} "
        f"for the original full-context call, {_n(limits['naive_bm25_k20'][0])} for naive BM25 k=20, "
        f"and {_n(limits['naive_bm25_k100'][0])} for naive BM25 k=100.",
    ]
    payload = {
        "schema_version": 2,
        "solicitation": "W15P7T-26-R-A006",
        "amendment": "0013",
        "model": summary["model"],
        "temperature": 1,
        "window_tokens": 4_000_000,
        "sources": [
            *(f"benchmark/cached/{name}" for arm in ARMS for name in arm["files"]),
            "benchmark/cached/fair_rag_retrieval.json",
            "benchmark/cached/comparison_summary.json",
        ],
        "method": summary["method"],
        "arms": arms_list,
        "naive_bm25_constraints": constraints,
        "fair_rag_retrieval": retrieval,
        "overlap": {
            "by_clause_number": _overlap(summary, "overlap_by_clause_number"),
            "by_finding_class": _overlap(summary, "overlap_by_finding_class"),
        },
        "crosswalk": {"full_context_vs_fair_rag": walk, "fair_rag_vs_full_context": back},
        "retrieval_misses": misses,
        "conflict_lists": conflict_lists,
        "caveats": _caveats(arms, constraints, misses, len(walk), no_clause, no_part, notes),
    }
    option_b = cached / "option_b" / "summary.json"
    if option_b.exists():
        payload["sources"].append("benchmark/cached/option_b/summary.json")
        payload["option_b"] = _read(option_b)
    return payload


def dumps(payload: dict) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def write_view(root: Path) -> Path:
    payload = build_live_benchmark(root)
    path = root / "data" / "maps-live-benchmark.json"
    path.write_text(dumps(payload), encoding="utf-8")
    return path
