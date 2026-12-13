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
