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
    full = payload["runs"]["full_context"]
    assert full["model"] == "subq-savant-1.4"
    assert full["temperature"] == 1
    assert full["prompt_tokens"] == 2_214_150
    assert full["cached_tokens"] == 2_214_144
    assert full["http_status"] == 200
    assert full["finish_reason"] == "stop"
    assert full["findings"] == 112
    assert full["conflicts"] == 10
    assert full["class_deviation_rows"] == 35
    assert full["class_deviation_clauses"] == 48
    assert full["flowdowns"] == 52
    assert full["silent_ibr"] == 15
    assert (full["clauses_verified"], full["clauses_cited"]) == (150, 153)
    assert (full["quotes_strict"], full["quotes_nonnull"]) == (106, 153)
    assert full["quote_strict_rate"] == 0.6928
    assert full["quote_lenient_rate"] == 0.8562
    assert full["unverified_clause_numbers"] == ["252.235-8015", "252.240-1", "52.232-7006"]
    k20 = payload["runs"]["rag_k20"]
    assert k20["prompt_tokens"] == 23_506
    assert k20["findings"] == 43
    assert k20["conflicts"] == 2
    assert k20["class_deviation_rows"] == 12
    assert k20["flowdowns"] == 19
    assert k20["silent_ibr"] == 10
    assert (k20["clauses_verified"], k20["clauses_cited"]) == (57, 57)
    assert (k20["quotes_strict"], k20["quotes_nonnull"], k20["quotes_null"]) == (46, 46, 11)
    k100 = payload["runs"]["rag_k100"]
    assert k100["prompt_tokens"] == 96_565
    assert k100["findings"] == 47
    assert k100["conflicts"] == 3
    assert k100["class_deviation_rows"] == 13
    assert k100["class_deviation_clauses"] == 14
    assert (k100["clauses_verified"], k100["clauses_cited"]) == (65, 65)
    assert (k100["quotes_strict"], k100["quotes_nonnull"]) == (60, 61)
    assert k100["quote_strict_rate"] == 0.9836
    assert [item["reg_clause"] for item in payload["rag_conflicts"]["20"]] == ["52.244-6", "52.249-12"]
    assert [item["reg_clause"] for item in payload["rag_conflicts"]["100"]] == [
        "52.204-8",
        "52.244-6",
        "52.223-23",
    ]
    assert all(item["rag_matched"] is False for item in payload["full_conflicts"])
    assert payload["coverage"]["20"]["conflicts"]["shared"] == 0
    assert payload["coverage"]["100"]["conflicts"]["shared"] == 0
    caveat_ids = [item["id"] for item in payload["caveats"]]
    assert caveat_ids == ["unverified-numbers", "quote-shape", "warm-cache", "rag-only"]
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
