from __future__ import annotations

import json
import re
from pathlib import Path

import jsonschema

from clause_xray.cli import build_analysis
from clause_xray.public_scan import scan_tree

ROOT = Path(__file__).resolve().parents[1]
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")


def _committed() -> dict:
    return json.loads((ROOT / "data" / "analysis.json").read_text(encoding="utf-8"))


def test_fresh_run_matches_committed_findings() -> None:
    exhibit = (ROOT / "data" / "solicitations" / "maps-exhibit.txt").read_text(encoding="utf-8")
    fresh = build_analysis(exhibit, repeats=1)
    committed = _committed()
    schema = json.loads((ROOT / "schema" / "analysis.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(fresh, schema)
    jsonschema.validate(committed, schema)
    assert fresh["verification"]["quotes_failed"] == 0
    assert [item["id"] for item in fresh["findings"]] == [item["id"] for item in committed["findings"]]
    fresh_misses = [item["finding"] for item in fresh["benchmark"]["by_k"]["8"]["misses"]]
    committed_misses = [item["finding"] for item in committed["benchmark"]["by_k"]["8"]["misses"]]
    assert fresh_misses == committed_misses


def test_benchmark_relationship_is_the_measured_one() -> None:
    benchmark = _committed()["benchmark"]
    methods = {item["id"]: item for item in benchmark["methods"]}
    full = methods["full_context"]
    rag = methods["rag_bm25"]
    assert full["recall"] == 1
    assert full["conflict_recall"] == 1
    assert full["citation_accuracy"] == 1
    assert full["class_deviation_handling"] == 1
    assert full["errors"] == 0
    assert rag["conflict_recall"] == 0
    assert rag["class_deviation_handling"] == 1
    assert rag["citation_accuracy"] == 1
    assert rag["errors"] == 0
    assert benchmark["by_k"]["20"]["conflict_recall"] > benchmark["by_k"]["8"]["conflict_recall"]
    assert benchmark["savant"]["provenance"] == "fixture"
    assert benchmark["savant"]["metrics"] is None


def test_budget_integers_add_up() -> None:
    budget = _committed()["budget"]
    assert budget["loaded_tokens"] == (
        budget["far_tokens"] + budget["dfars_tokens"] + budget["solicitation_tokens"]
    )
    assert budget["headroom_tokens"] == budget["window_tokens"] - budget["loaded_tokens"]
    assert budget["loaded_tokens"] == 2_205_000
    assert budget["headroom_tokens"] == 1_795_000


def test_savant_cache_is_a_labeled_fixture() -> None:
    raw = json.loads(
        (ROOT / "benchmark" / "cached" / "savant-1.4.sample.json").read_text(encoding="utf-8")
    )
    schema = json.loads((ROOT / "schema" / "savant-cache.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(raw, schema)
    assert raw["provenance"] == "fixture"
    assert raw["model"] == "subq-savant-1.4"
    assert raw["temperature"] == 1
    assert raw["metrics"] is None
    assert raw["response"] is None


def test_live_maps_benchmark_matches_the_cached_runs() -> None:
    from clause_xray.live_benchmark import build_live_benchmark, dumps

    payload = build_live_benchmark(ROOT)
    committed = (ROOT / "data" / "maps-live-benchmark.json").read_text(encoding="utf-8")
    assert dumps(payload) == committed
    assert "/workspace/" not in committed
    assert payload["schema_version"] == 2
    assert payload["model"] == "subq-savant-1.4"
    assert payload["temperature"] == 1
    arms = {arm["id"]: arm for arm in payload["arms"]}
    assert list(arms) == [
        "full_context",
        "fair_rag",
        "original_full_context",
        "naive_bm25_k20",
        "naive_bm25_k100",
    ]
    assert arms["naive_bm25_k20"]["label"] == "Naive BM25 baseline (k=20, n=1)"
    assert arms["naive_bm25_k100"]["label"] == "Naive BM25 baseline (k=100, n=1)"
    assert [arm["n"] for arm in arms.values()] == [3, 3, 1, 1, 1]
    for arm in arms.values():
        for run in arm["runs"]:
            assert run["finish_reason"] == "stop"

    full = arms["full_context"]["mean"]
    assert full["prompt_tokens"] == 2_214_239
    assert full["true_conflicts"] == 3
    assert full["notes"] == 9.3333
    assert arms["full_context"]["conflicts_plus_notes"] == [11, 13]
    assert full["class_deviations"] == 16.3333
    assert full["flowdowns"] == 22
    assert full["silent_ibr_traps"] == 15
    assert full["clause_verification_rate"] == 1
    assert full["quote_match_rate_strict"] == 0.8842
    assert full["quote_match_rate_lenient"] == 0.9021
    assert full["latency_s"] == 760.2533

    rag = arms["fair_rag"]["mean"]
    assert rag["prompt_tokens"] == 523_660
    assert rag["true_conflicts"] == 7
    assert rag["notes"] == 8
    assert rag["class_deviations"] == 14
    assert rag["flowdowns"] == 26.6667
    assert rag["silent_ibr_traps"] == 14
    assert rag["clause_verification_rate"] == 1
    assert rag["quote_match_rate_strict"] == 0.969
    assert rag["quote_match_rate_lenient"] == 0.9762
    assert rag["latency_s"] == 677.24

    original = arms["original_full_context"]["mean"]
    assert original["prompt_tokens"] == 2_214_150
    assert original["true_conflicts"] == 9
    assert original["notes"] == 1
    assert original["class_deviations"] == 35
    assert original["flowdowns"] == 52
    assert original["silent_ibr_traps"] == 15
    assert original["clause_verification_rate"] == 0.9804
    assert original["quote_match_rate_strict"] == 0.6954
    assert original["quote_match_rate_lenient"] == 0.8609
    assert original["latency_s"] == 322.49

    k20 = arms["naive_bm25_k20"]["mean"]
    assert (k20["prompt_tokens"], k20["true_conflicts"], k20["notes"]) == (23_506, 2, 0)
    assert (k20["class_deviations"], k20["flowdowns"], k20["silent_ibr_traps"]) == (12, 19, 10)
    assert (k20["quote_match_rate_strict"], k20["latency_s"]) == (1, 419.49)
    k100 = arms["naive_bm25_k100"]["mean"]
    assert (k100["prompt_tokens"], k100["true_conflicts"], k100["notes"]) == (96_565, 3, 0)
    assert (k100["class_deviations"], k100["flowdowns"], k100["silent_ibr_traps"]) == (13, 19, 12)
    assert (k100["quote_match_rate_strict"], k100["latency_s"]) == (0.9836, 479.75)

    lists = payload["conflict_lists"]
    assert len(lists["original_full_context"]["conflicts"]) == 9
    assert [item["id"] for item in lists["original_full_context"]["notes"]] == ["C9"]
    assert "C9" not in [item["id"] for item in lists["original_full_context"]["conflicts"]]
    assert [item["reg_clause"] for item in lists["naive_bm25_k20"]["conflicts"]] == [
        "52.244-6",
        "52.249-12",
    ]
    assert [item["reg_clause"] for item in lists["naive_bm25_k100"]["conflicts"]] == [
        "52.204-8",
        "52.244-6",
        "52.223-23",
    ]
    constraints = " ".join(payload["naive_bm25_constraints"])
    assert "4 static category keyword queries" in constraints
    assert "12,000-character" in constraints

    by_clause = payload["overlap"]["by_clause_number"]
    by_class = payload["overlap"]["by_finding_class"]
    clause = by_clause["cross_arm"]["fair_rag__vs__full_context"]
    klass = by_class["cross_arm"]["fair_rag__vs__full_context"]
    assert (clause["jaccard_union"], clause["jaccard_consensus"]) == (0.3534, 0.4559)
    assert clause["recall_of_fair_rag_consensus_by_full_context_union"] == 0.7727
    assert clause["recall_of_full_context_consensus_by_fair_rag_union"] == 0.6364
    assert (klass["jaccard_union"], klass["jaccard_consensus"]) == (0.5455, 0.4894)
    assert klass["recall_of_fair_rag_consensus_by_full_context_union"] == 0.8529
    assert klass["recall_of_full_context_consensus_by_fair_rag_union"] == 0.8333
    assert by_clause["within_arm_stability"] == {"full_context": 0.4302, "fair_rag": 0.3825}
    assert by_class["within_arm_stability"]["full_context"] == 0.5305
    assert by_class["within_arm_stability"]["fair_rag"] == 0.392
    pairs = by_class["cross_arm"]
    assert pairs["fair_rag__vs__naive_bm25_k20"]["recall_of_naive_bm25_k20_consensus_by_fair_rag_union"] == 0.7778
    assert pairs["fair_rag__vs__naive_bm25_k100"]["recall_of_naive_bm25_k100_consensus_by_fair_rag_union"] == 0.92
    assert (
        pairs["full_context__vs__naive_bm25_k100"]["recall_of_full_context_consensus_by_naive_bm25_k100_union"]
        == 0.4722
    )

    assert sorted(payload["retrieval_misses"]) == ["15.101-2", "15.305", "204.7503", "225.872-1", "232.501-1"]
    assert payload["fair_rag_retrieval"]["sections_in_context"] == 503
    walk = payload["crosswalk"]["full_context_vs_fair_rag"]
    assert len(walk) == 7
    assert sorted(row["reg_clause"][0] for row in walk if not row["found_same_clause"]) == ["16.504", "49.502"]
    assert [row["reg_clause"][0] for row in walk if not row["found_same_part"]] == ["16.504"]
    caveat_ids = [item["id"] for item in payload["caveats"]]
    assert caveat_ids == [
        "prompt-confound",
        "naive-constraints",
        "retrieval-misses",
        "same-clause-misses",
        "execution-notes",
        "unverified-numbers",
        "quote-shape",
        "warm-cache",
    ]
    web = ROOT / "web" / "src" / "data" / "maps-live-benchmark.json"
    assert web.read_text(encoding="utf-8") == committed


def test_web_copy_matches_the_analysis_bundle() -> None:
    web = ROOT / "web" / "src" / "data" / "analysis.json"
    assert web.is_file()
    assert json.loads(web.read_text(encoding="utf-8")) == _committed()


def test_published_files_carry_no_inboxes_or_banned_phrases() -> None:
    assert scan_tree(ROOT) == []
    for path in (ROOT / "data").rglob("*"):
        if path.suffix.lower() not in {".json", ".txt"}:
            continue
        assert EMAIL.search(path.read_text(encoding="utf-8")) is None
