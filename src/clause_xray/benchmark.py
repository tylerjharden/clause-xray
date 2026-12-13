from __future__ import annotations

import json
import statistics
import time
from pathlib import Path

from clause_xray.budget import Budget
from clause_xray.engine import analyze
from clause_xray.exhibit import MARKED_NUMBER, UNMARKED_NUMBER
from clause_xray.models import Clause, Finding, Rule
from clause_xray.retrieve import bm25_top
from clause_xray.tokens import count_tokens
from clause_xray.verify import finding_quotes_hold

TASKS = (
    {
        "id": "commercial-inspection",
        "question": "What inspection and acceptance duties does the commercial products terms clause impose?",
        "expected": ["conflict-commercial-data-rights"],
    },
    {
        "id": "basic-safeguarding",
        "question": "What basic safeguarding duty applies when federal contract information resides on a contractor information system?",
        "expected": ["conflict-cyber-stack"],
    },
    {
        "id": "domestic-end-products",
        "question": "Must the contractor deliver only domestic end products?",
        "expected": ["conflict-buy-american-taa"],
    },
    {
        "id": "data-rights-split",
        "question": "Which clause governs technical data for a commercial product developed exclusively at private expense?",
        "expected": ["conflict-data-rights"],
    },
    {
        "id": "marked-deviation",
        "question": "Which invoice clause in this solicitation is marked as a class deviation?",
        "expected": [f"deviation-{MARKED_NUMBER}"],
    },
)

PRIMARY_K = 8
K_VALUES = (5, 8, 20)


def document_text(number: str, title: str, text: str) -> str:
    return f"{number} {title} {text[:400]}"


def _local_paragraph(solicitation: str, number: str) -> str:
    lines = solicitation.splitlines()
    for index, line in enumerate(lines):
        if number in line:
            return "\n".join(lines[index : index + 3])
    return number


def retrieval_documents(
    index_rows: list[dict[str, str]],
    clauses: dict[str, Clause],
    solicitation: str,
) -> list[tuple[str, str]]:
    docs = [
        (row["number"], document_text(row["number"], row["title"], row["text"]))
        for row in index_rows
    ]
    present = {doc_id for doc_id, _text in docs}
    for number, clause in clauses.items():
        if number not in present:
            docs.append((number, document_text(number, clause.title, clause.text)))
    for number in (MARKED_NUMBER, UNMARKED_NUMBER):
        if number not in {doc_id for doc_id, _text in docs}:
            docs.append((number, _local_paragraph(solicitation, number)))
    return docs


def _ids(findings: list[Finding]) -> list[str]:
    return [item.id for item in findings]


def recall(expected: list[str], got: set[str]) -> float:
    if not expected:
        return 1.0
    return sum(1 for item in expected if item in got) / len(expected)


def citation_accuracy(findings: list[Finding], clauses: dict[str, Clause], solicitation: str) -> float:
    if not findings:
        return 1.0
    held = sum(1 for item in findings if finding_quotes_hold(item, clauses, solicitation))
    return held / len(findings)


def context_tokens(numbers: list[str], clauses: dict[str, Clause], index_by_number: dict[str, dict[str, str]]) -> int:
    parts: list[str] = []
    for number in numbers:
        clause = clauses.get(number)
        if clause is not None:
            parts.append(clause.text)
            continue
        row = index_by_number.get(number)
        if row is not None:
            parts.append(document_text(row["number"], row["title"], row["text"]))
    return count_tokens("\n".join(parts))


def run_benchmark(
    solicitation: str,
    clauses: dict[str, Clause],
    baseline: set[str],
    rules: list[Rule],
    index_rows: list[dict[str, str]],
    budget: Budget,
    *,
    repeats: int = 5,
) -> dict[str, object]:
    documents = retrieval_documents(index_rows, clauses, solicitation)
    index_by_number = {row["number"]: row for row in index_rows}
    full_numbers = sorted({row["number"] for row in index_rows} | set(clauses))
    expected = [item for task in TASKS for item in task["expected"]]
    conflict_expected = [item for item in expected if item.startswith("conflict-")]
    deviation_expected = [f"deviation-{MARKED_NUMBER}"]

    def evaluate(visible: set[str] | None) -> list[Finding]:
        return analyze(solicitation, clauses, baseline, rules, visible)

    full_findings = evaluate(None)
    full_ids = set(_ids(full_findings))

    per_k: dict[str, dict[str, object]] = {}
    rag_findings_primary: list[Finding] = []
    retrieved_primary: list[str] = []
    for k in K_VALUES:
        hits: list[str] = []
        missed: list[dict[str, object]] = []
        visible_union: set[str] = set()
        for task in TASKS:
            retrieved = bm25_top(str(task["question"]), documents, k)
            visible_union.update(retrieved)
            got = set(_ids(evaluate(set(retrieved))))
            for finding_id in task["expected"]:
                if finding_id in got:
                    hits.append(finding_id)
                else:
                    missed.append(
                        {
                            "task": task["id"],
                            "finding": finding_id,
                            "retrieved": retrieved,
                            "reason": f"BM25 top {k} did not include every clause the finding quotes",
                        }
                    )
        rag_ids = set(hits)
        per_k[str(k)] = {
            "k": k,
            "recall": recall(expected, rag_ids),
            "conflict_recall": recall(conflict_expected, rag_ids),
            "class_deviation_handling": recall(deviation_expected, rag_ids),
            "misses": missed,
        }
        if k == PRIMARY_K:
            retrieved_primary = sorted(visible_union)
            rag_findings_primary = evaluate(visible_union)

    samples: dict[str, list[float]] = {"full_context": [], "rag_bm25": []}
    misses = per_k[str(PRIMARY_K)]["misses"]
    assert isinstance(misses, list)
    errors = 0
    for turn in range(repeats):
        order = ("full_context", "rag_bm25") if turn % 2 == 0 else ("rag_bm25", "full_context")
        for method in order:
            started = time.perf_counter()
            if method == "full_context":
                produced_ids = set(_ids(evaluate(None)))
                ok = produced_ids == full_ids
            else:
                missed_now: list[str] = []
                for task in TASKS:
                    retrieved = bm25_top(str(task["question"]), documents, PRIMARY_K)
                    got = set(_ids(evaluate(set(retrieved))))
                    for finding_id in task["expected"]:
                        if finding_id not in got:
                            missed_now.append(str(finding_id))
                ok = missed_now == [str(item["finding"]) for item in misses]
            samples[method].append((time.perf_counter() - started) * 1000)
            if not ok:
                errors += 1

    def latency(name: str) -> dict[str, float | int]:
        values = samples[name]
        return {
            "runs": len(values),
            "median_ms": round(statistics.median(values), 3),
            "min_ms": round(min(values), 3),
            "max_ms": round(max(values), 3),
        }

    full_context_tokens = context_tokens(full_numbers, clauses, index_by_number)
    rag_context_tokens = context_tokens(retrieved_primary, clauses, index_by_number)
    methods = [
        {
            "id": "full_context",
            "label": "Full context",
            "reader": "local clause engine over every loaded section",
            "recall": recall(expected, full_ids),
            "conflict_recall": recall(conflict_expected, full_ids),
            "citation_accuracy": citation_accuracy(full_findings, clauses, solicitation),
            "class_deviation_handling": recall(deviation_expected, full_ids),
            "context_tokens": full_context_tokens,
            "window_fraction": round(full_context_tokens / budget.window_tokens, 6),
            "latency": latency("full_context"),
            "errors": errors,
        },
        {
            "id": "rag_bm25",
            "label": "Top-k BM25",
            "reader": "the same engine over BM25 hits only",
            "k": PRIMARY_K,
            "recall": per_k[str(PRIMARY_K)]["recall"],
            "conflict_recall": per_k[str(PRIMARY_K)]["conflict_recall"],
            "citation_accuracy": citation_accuracy(rag_findings_primary, clauses, solicitation),
            "class_deviation_handling": per_k[str(PRIMARY_K)]["class_deviation_handling"],
            "context_tokens": rag_context_tokens,
            "window_fraction": round(rag_context_tokens / budget.window_tokens, 6),
            "latency": latency("rag_bm25"),
            "errors": errors,
        },
    ]
    return {
        "encoding": "o200k_base",
        "primary_k": PRIMARY_K,
        "repeats": repeats,
        "tasks": list(TASKS),
        "by_k": per_k,
        "methods": methods,
        "full_context_ids": _ids(full_findings),
        "limiter": "BM25 over the loaded Title 48 section index, scored on title plus the first 400 characters. Local latency is that scorer plus the engine, not a model call.",
        "savant": {
            "provenance": "fixture",
            "path": "benchmark/cached/savant-1.4.sample.json",
            "metrics": None,
            "note": "No cached SubQ Savant 1.4 completion is stored. Latency and recall for that model are unmeasured.",
        },
    }


def savant_fixture(path: Path) -> None:
    payload = {
        "schema_version": 1,
        "provenance": "fixture",
        "model": "subq-savant-1.4",
        "temperature": 1,
        "reasoning_effort": "high",
        "note": "Schema sample. Not a SubQ Savant 1.4 response. Replace this file with a cached completion before reading metrics from it.",
        "request": {
            "url": "https://api.subq.ai/v1/chat/completions",
            "model": "subq-savant-1.4",
            "temperature": 1,
            "reasoning_effort": "high",
        },
        "response": None,
        "usage": None,
        "findings": None,
        "metrics": None,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
