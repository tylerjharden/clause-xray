from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import jsonschema

from clause_xray.benchmark import run_benchmark, savant_fixture
from clause_xray.budget import load_budget
from clause_xray.ecfr import fetch_xml, full_xml_url
from clause_xray.engine import analyze
from clause_xray.exhibit import GOLD, PUBLIC_MAPS_CITATIONS, render_exhibit
from clause_xray.live_benchmark import write_view
from clause_xray.load import load_solicitation
from clause_xray.models import finding_dict
from clause_xray.rules import load_rules
from clause_xray.store import (
    load_baseline_numbers,
    load_clause_file,
    load_index_rows,
    write_indexes,
)
from clause_xray.subq import api_key_from_env, chat_completion, message_content
from clause_xray.textutil import CLAUSE_NUMBER, clause_numbers
from clause_xray.tokens import count_tokens
from clause_xray.verify import finding_quotes_hold

def _repo_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if (parent / "pyproject.toml").is_file() and (parent / "data").is_dir():
            return parent
    raise SystemExit("clause-xray did not find the checkout. Run it from an editable install.")


ROOT = _repo_root()
DATA = ROOT / "data"
SCHEMA = ROOT / "schema" / "analysis.schema.json"


def _titles(index_rows: list[dict[str, str]], clauses: dict) -> dict[str, str]:
    titles = {row["number"]: row["title"] for row in index_rows}
    for number, clause in clauses.items():
        titles[number] = clause.title
    return titles


def _extra_numbers(index_rows: list[dict[str, str]], limit: int = 40) -> list[str]:
    skip = set(GOLD) | set(PUBLIC_MAPS_CITATIONS)
    extras: list[str] = []
    for row in index_rows:
        number = row["number"]
        if number in skip or CLAUSE_NUMBER.fullmatch(number) is None:
            continue
        if not (number.startswith("52.2") or number.startswith("252.2")):
            continue
        if any(other != number for other in clause_numbers(row["title"])):
            continue
        extras.append(number)
        if len(extras) >= limit:
            break
    return extras


def build_analysis(solicitation: str, *, repeats: int = 5) -> dict:
    clauses = load_clause_file(DATA / "clauses.json")
    index_rows = load_index_rows(DATA / "baseline_index.json")
    baseline = load_baseline_numbers(DATA / "baseline_numbers.json")
    rules = load_rules(DATA / "rules.json")
    budget = load_budget(DATA / "budget.json")
    findings = analyze(solicitation, clauses, baseline, rules)
    failed = [
        item.id for item in findings if not finding_quotes_hold(item, clauses, solicitation)
    ]
    quotes_checked = sum(len(item.clauses) for item in findings)
    benchmark = run_benchmark(
        solicitation,
        clauses,
        baseline,
        rules,
        index_rows,
        budget,
        repeats=repeats,
    )
    measured_clause_tokens = count_tokens("\n".join(clause.text for clause in clauses.values()))
    return {
        "schema_version": 1,
        "provenance": "local-engine",
        "exhibit": True,
        "solicitation": {
            "number": "W15P7T-26-R-A006",
            "amendment": "0013",
            "title": "Marketplace for the Acquisition of Professional Services",
            "agency": "Department of the Army",
            "exhibit": True,
            "note": "Constructed exhibit using public eCFR clause text and the solicitation number. Not the official Amend 0013 PDF.",
        },
        "source": {
            "ecfr_title": "48",
            "ecfr_date": "2026-11-19",
            "parts": ["52", "252"],
            "prescriptions": ["3.1004", "25.1101"],
        },
        "budget": {
            "window_tokens": budget.window_tokens,
            "far_tokens": budget.far_tokens,
            "dfars_tokens": budget.dfars_tokens,
            "solicitation_tokens": budget.solicitation_tokens,
            "loaded_tokens": budget.loaded_tokens,
            "headroom_tokens": budget.headroom_tokens,
        },
        "measured": {
            "encoding": "o200k_base",
            "solicitation_tokens": count_tokens(solicitation),
            "clause_store_tokens": measured_clause_tokens,
            "baseline_sections": len(baseline),
        },
        "verification": {
            "quotes_checked": quotes_checked,
            "quotes_failed": len(failed),
        },
        "findings": [finding_dict(item) for item in findings],
        "benchmark": benchmark,
    }


def cmd_build(repeats: int) -> None:
    index_rows = load_index_rows(DATA / "baseline_index.json")
    clauses = load_clause_file(DATA / "clauses.json")
    exhibit = render_exhibit(_titles(index_rows, clauses), _extra_numbers(index_rows))
    exhibit_path = DATA / "solicitations" / "maps-exhibit.txt"
    exhibit_path.parent.mkdir(parents=True, exist_ok=True)
    exhibit_path.write_text(exhibit, encoding="utf-8")
    payload = build_analysis(exhibit, repeats=repeats)
    if payload["verification"]["quotes_failed"]:
        raise SystemExit("quote verification failed")
    out = DATA / "analysis.json"
    out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
    savant_fixture(ROOT / "benchmark" / "cached" / "savant-1.4.sample.json")
    jsonschema.validate(payload, json.loads(SCHEMA.read_text()))
    print(f"wrote {out.relative_to(ROOT)}")
    print(f"findings {len(payload['findings'])}")
    print(f"solicitation tokens {payload['measured']['solicitation_tokens']}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="clause-xray")
    sub = parser.add_subparsers(dest="command", required=True)

    fetch = sub.add_parser("fetch", help="Download one eCFR Title 48 XML part or section")
    fetch.add_argument("--date", default="2026-11-19")
    fetch.add_argument("--part")
    fetch.add_argument("--section")
    fetch.add_argument("--out", type=Path, required=True)

    index = sub.add_parser("index", help="Build the clause store from Title 48 XML files")
    index.add_argument("--xml", type=Path, action="append", required=True)

    build = sub.add_parser("build", help="Write the exhibit, analysis, and benchmark")
    build.add_argument("--repeats", type=int, default=5)

    tokens = sub.add_parser("tokens", help="Count tokens in a text or PDF file")
    tokens.add_argument("path", type=Path)
    tokens.add_argument("--encoding", default="o200k_base")

    sub.add_parser("benchmark-view", help="Write data/maps-live-benchmark.json from the cached runs")

    live = sub.add_parser("live", help="Send one solicitation file to SubQ Savant 1.4")
    live.add_argument("path", type=Path)
    live.add_argument("--max-tokens", type=int, default=4096)

    args = parser.parse_args(argv)
    if args.command == "fetch":
        url = full_xml_url(args.date, part=args.part, section=args.section)
        fetch_xml(url, args.out)
        print(f"wrote {args.out}")
        return
    if args.command == "index":
        write_indexes(
            args.xml,
            DATA / "clauses.json",
            DATA / "baseline_index.json",
            DATA / "baseline_numbers.json",
        )
        print(f"wrote {DATA / 'clauses.json'}")
        return
    if args.command == "build":
        cmd_build(args.repeats)
        return
    if args.command == "benchmark-view":
        path = write_view(ROOT)
        print(f"wrote {path.relative_to(ROOT)}")
        return
    if args.command == "tokens":
        text = load_solicitation(args.path)
        print(count_tokens(text, args.encoding))
        return
    if args.command == "live":
        text = load_solicitation(args.path)
        payload = chat_completion(
            [
                {
                    "role": "system",
                    "content": (
                        "Quote only text that appears in the user message. "
                        "Return JSON with a findings array."
                    ),
                },
                {"role": "user", "content": text},
            ],
            api_key=api_key_from_env(),
            max_tokens=args.max_tokens,
        )
        sys.stdout.write(message_content(payload))
        sys.stdout.write("\n")
        return
    raise SystemExit(f"unknown command {args.command}")
