import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name):
    spec = importlib.util.spec_from_file_location(name, ROOT / "benchmark" / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_clopper_pearson_known_values():
    pg = _load("planted_gold")
    assert pg.clopper_pearson(10, 20) == [0.272, 0.728]
    assert pg.clopper_pearson(0, 20) == [0.0, 0.1684]
    assert pg.clopper_pearson(20, 20) == [0.8316, 1.0]


def test_gold_match_needs_clause_and_marker():
    pg = _load("planted_gold")
    gold = {"clause_number": "52.219-14", "marker": "85 percent", "planted_snippet": "x" * 30}
    hit = pg.findings({"cross_clause_conflicts": [{"solicitation_clauses": ["52.219-14"], "why_conflict": "85 percent vs 50 percent"}]})
    wrong_clause = pg.findings({"cross_clause_conflicts": [{"solicitation_clauses": ["52.219-9"], "why_conflict": "85 percent"}]})
    no_marker = pg.findings({"cross_clause_conflicts": [{"solicitation_clauses": ["52.219-14"], "why_conflict": "limit differs"}]})
    assert pg.match(hit[0], gold)
    assert not pg.match(wrong_clause[0], gold)
    assert not pg.match(no_marker[0], gold)


def test_gold_spec_is_twenty_distinct_clauses():
    pg = _load("planted_gold")
    ids = [d[0] for d in pg.DATES] + [d[0] for d in pg.H_INSERTS]
    clauses = [d[1] for d in pg.DATES] + [d[1] for d in pg.H_INSERTS]
    assert len(ids) == 20 and len(set(ids)) == 20
    assert len(set(clauses)) == 20


def test_option_b_summary_shape():
    path = ROOT / "benchmark" / "cached" / "option_b" / "summary.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data) >= {"x1", "x2", "x3", "x5"}
    assert data["x5"]["gold_defects"] == 20
    for arm in data["x5"]["arms"]:
        assert arm["n"] == 3
        assert 0 <= arm["gold"]["mean_recall"] <= 1
    for arm in data["x2"]["arms"] + data["x3"]["arms"]:
        assert arm["n"] == 3
