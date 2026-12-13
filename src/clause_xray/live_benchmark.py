"""Compact view of the cached Savant 1.4 MAPS runs.

The cached files keep the full completions. This module copies the checked
counts and the conflict texts the benchmark page shows, and it refuses to
write the view when the summary and the run files disagree.
"""

from __future__ import annotations

import json
from pathlib import Path

CATEGORIES = (
    ("cross_clause_conflicts", "conflicts"),
    ("class_deviations_non_ecfr", "class_deviations"),
    ("flowdown_matrix", "flowdowns"),
    ("silent_ibr_traps", "silent_ibr"),
)
RUNS = {
    "full_context": "full_context_maps_run.json",
    "rag_k20": "rag_baseline_maps_run.json",
    "rag_k100": "rag_baseline_maps_run_k100.json",
}
LABELS = {
    "full_context": "Full context",
    "rag_k20": "BM25 k=20",
    "rag_k100": "BM25 k=100",
}
KS = {"rag_k20": 20, "rag_k100": 100}


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _conflict(row: dict, check: dict | None) -> dict:
    item = {
        "id": row["id"],
        "reg_clause": row.get("reg_clause") or "",
        "maps_clauses": list(row.get("maps_clauses") or []),
        "why": row.get("why_conflict") or "",
        "reg_quote_null": row.get("reg_quote") is None,
        "maps_quote_null": row.get("maps_quote") is None,
    }
    if check is not None:
        item["quotes"] = check["quotes_verified"]
        item["rag_matched"] = bool(check["rag_has_same_clause_conflict"])
    return item


def _card(run_id: str, run: dict, summary_run: dict, deviation_clauses: int) -> dict:
    if run["model"] != "subq-savant-1.4" or run["temperature"] != 1:
        raise ValueError(f"{run_id} is not subq-savant-1.4 at temperature 1")
    if run["http_status"] != 200 or run["finish_reason"] != "stop" or run["stream"] is not True:
        raise ValueError(f"{run_id} is not a finished streaming call")
    if run["usage"]["prompt_tokens"] != summary_run["usage"]["prompt_tokens"]:
        raise ValueError(f"{run_id} prompt tokens disagree")
    if run["latency_s"] != summary_run["latency_s"]:
        raise ValueError(f"{run_id} latency disagrees")
    categories = summary_run["categories"]
    for key, _name in CATEGORIES:
        if len(run["analysis"][key]) != categories[key]["findings"]:
            raise ValueError(f"{run_id} {key} count disagrees")
    totals = summary_run["totals"]
    counts = totals["quote_status_counts"]
    return {
        "id": run_id,
        "label": LABELS[run_id],
        "k": KS.get(run_id),
        "model": run["model"],
        "temperature": run["temperature"],
        "stream": True,
        "http_status": run["http_status"],
        "finish_reason": run["finish_reason"],
        "prompt_tokens": run["usage"]["prompt_tokens"],
        "completion_tokens": run["usage"]["completion_tokens"],
        "reasoning_tokens": run["usage"]["reasoning_tokens"],
        "cached_tokens": run["usage"]["cached_tokens"],
        "latency_s": run["latency_s"],
        "ttfb_content_s": run["ttfb_content_s"],
        "findings": totals["findings"],
        "conflicts": categories["cross_clause_conflicts"]["findings"],
        "class_deviation_rows": categories["class_deviations_non_ecfr"]["findings"],
        "class_deviation_clauses": deviation_clauses,
        "flowdowns": categories["flowdown_matrix"]["findings"],
        "silent_ibr": categories["silent_ibr_traps"]["findings"],
        "clauses_cited": totals["clause_numbers_cited"],
        "clauses_verified": totals["clause_numbers_verified"],
        "citation_rate": totals["verified_citation_rate"],
        "quotes_nonnull": totals["quotes_nonnull"],
        "quotes_null": totals["quotes_null"],
        "quotes_strict": counts.get("strict", 0),
        "quotes_lenient": counts.get("lenient", 0),
        "quotes_not_found": totals["quote_not_found_count"],
        "quotes_wrong_source": totals["quote_wrong_source_count"],
        "quote_strict_rate": totals["verified_quote_match_rate_strict_normalized"],
        "quote_lenient_rate": totals["verified_quote_match_rate_incl_lenient_and_segments"],
        "unverified_clause_numbers": [
            item["number"] for item in summary_run["unverified_clause_numbers"]
        ],
    }


def _coverage(block: dict) -> dict:
    out = {}
    for key, name in CATEGORIES:
        row = block["clause_coverage_by_category"][key]
        out[name] = {
            "full": row["full_unique_clauses"],
            "rag": row["rag_unique_clauses"],
            "shared": row["both"],
            "only_full": row["only_full"],
            "only_rag": row["only_rag"],
        }
    return out


def _n(value: int) -> str:
    return f"{value:,}"


def _caveats(full: dict, k20: dict, k100: dict, rag20: list[dict], rag100: list[dict]) -> list[dict]:
    numbers = ", ".join(full["unverified_clause_numbers"])
    rag20_clauses = ", ".join(item["reg_clause"] for item in rag20)
    rag100_clauses = ", ".join(item["reg_clause"] for item in rag100)
    return [
        {
            "id": "unverified-numbers",
            "text": (
                f"Full context cites {len(full['unverified_clause_numbers'])} clause numbers "
                "that are not a section heading in the FAR or DFARS text used for this check "
                f"and do not appear in the MAPS text: {numbers}."
            ),
        },
        {
            "id": "quote-shape",
            "text": (
                "A quote counts as strict when it is a substring of the named source after "
                "whitespace and dash normalization. "
                f"Full context has {full['quotes_strict']} strict matches out of "
                f"{full['quotes_nonnull']} non-null quotes. "
                f"{full['quotes_lenient']} more match only after non-alphanumerics are removed, "
                "which is how a table line reassembled across a break still counts. "
                f"{full['quotes_not_found']} were not found, and {full['quotes_wrong_source']} "
                "were found only in a different corpus than the one named. "
                f"RAG k=20 left {k20['quotes_null']} quotes null and matched "
                f"{k20['quotes_strict']} of {k20['quotes_nonnull']} non-null quotes strictly."
            ),
        },
        {
            "id": "warm-cache",
            "text": (
                "The calls streamed. Cached prompt tokens were "
                f"{_n(full['cached_tokens'])} of {_n(full['prompt_tokens'])} for full context, "
                f"{_n(k20['cached_tokens'])} of {_n(k20['prompt_tokens'])} for k=20, and "
                f"{_n(k100['cached_tokens'])} of {_n(k100['prompt_tokens'])} for k=100. "
                f"The recorded times ({full['latency_s']} s, {k20['latency_s']} s, "
                f"{k100['latency_s']} s) are warm-cache completions after that streaming "
                "switch, not a cold load of the corpus. First content arrived at "
                f"{full['ttfb_content_s']} s, {k20['ttfb_content_s']} s, and "
                f"{k100['ttfb_content_s']} s."
            ),
        },
        {
            "id": "rag-only",
            "text": (
                f"RAG k=20 reported {len(rag20)} conflicts that are not in the full-context "
                f"conflict list: {rag20_clauses}. None of them share a clause with full "
                f"context's {full['conflicts']} conflicts. RAG k=100 reported {len(rag100)} "
                f"conflicts ({rag100_clauses}), also with no shared conflict clause."
            ),
        },
    ]


def build_live_benchmark(root: Path) -> dict:
    cached = root / "benchmark" / "cached"
    summary = _read(cached / "comparison_summary.json")
    runs = {key: _read(cached / name) for key, name in RUNS.items()}
    compared = summary["full_vs_rag"]
    full_dev = compared["rag_k20"]["clause_coverage_by_category"]["class_deviations_non_ecfr"]
    full_dev_100 = compared["rag_k100"]["clause_coverage_by_category"]["class_deviations_non_ecfr"]
    if full_dev["full_unique_clauses"] != full_dev_100["full_unique_clauses"]:
        raise ValueError("full-context deviation clause count disagrees across k")
    cards = {
        "full_context": _card(
            "full_context",
            runs["full_context"],
            summary["runs"]["full_context"],
            full_dev["full_unique_clauses"],
        ),
        "rag_k20": _card(
            "rag_k20",
            runs["rag_k20"],
            summary["runs"]["rag_k20"],
            compared["rag_k20"]["clause_coverage_by_category"]["class_deviations_non_ecfr"][
                "rag_unique_clauses"
            ],
        ),
        "rag_k100": _card(
            "rag_k100",
            runs["rag_k100"],
            summary["runs"]["rag_k100"],
            compared["rag_k100"]["clause_coverage_by_category"]["class_deviations_non_ecfr"][
                "rag_unique_clauses"
            ],
        ),
    }
    full_rows = {row["id"]: row for row in compared["rag_k20"]["rows"]}
    full_rows_100 = {row["id"]: row for row in compared["rag_k100"]["rows"]}
    if set(full_rows) != set(full_rows_100):
        raise ValueError("full-context conflict ids differ between k=20 and k=100")
    if any(row["rag_has_same_clause_conflict"] for row in full_rows.values()):
        raise ValueError("k=20 matched a full-context conflict")
    if any(row["rag_has_same_clause_conflict"] for row in full_rows_100.values()):
        raise ValueError("k=100 matched a full-context conflict")
    full_conflicts = [
        _conflict(row, full_rows[row["id"]])
        for row in runs["full_context"]["analysis"]["cross_clause_conflicts"]
    ]
    rag20 = [_conflict(row, None) for row in runs["rag_k20"]["analysis"]["cross_clause_conflicts"]]
    rag100 = [_conflict(row, None) for row in runs["rag_k100"]["analysis"]["cross_clause_conflicts"]]
    if len(rag20) != cards["rag_k20"]["conflicts"] or len(rag100) != cards["rag_k100"]["conflicts"]:
        raise ValueError("RAG conflict count disagrees")
    for label, block in (("20", compared["rag_k20"]), ("100", compared["rag_k100"])):
        shared = block["clause_coverage_by_category"]["cross_clause_conflicts"]["both"]
        if shared != 0:
            raise ValueError(f"k={label} shares conflict clauses with full context")
    return {
        "schema_version": 1,
        "solicitation": "W15P7T-26-R-A006",
        "amendment": "0013",
        "model": "subq-savant-1.4",
        "temperature": 1,
        "window_tokens": 4_000_000,
        "sources": [
            "benchmark/cached/full_context_maps_run.json",
            "benchmark/cached/rag_baseline_maps_run.json",
            "benchmark/cached/rag_baseline_maps_run_k100.json",
            "benchmark/cached/comparison_summary.json",
        ],
        "runs": cards,
        "full_conflicts": full_conflicts,
        "rag_conflicts": {"20": rag20, "100": rag100},
        "coverage": {
            "20": _coverage(compared["rag_k20"]),
            "100": _coverage(compared["rag_k100"]),
        },
        "caveats": _caveats(cards["full_context"], cards["rag_k20"], cards["rag_k100"], rag20, rag100),
    }


def dumps(payload: dict) -> str:
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def write_view(root: Path) -> Path:
    payload = build_live_benchmark(root)
    path = root / "data" / "maps-live-benchmark.json"
    path.write_text(dumps(payload), encoding="utf-8")
    return path
