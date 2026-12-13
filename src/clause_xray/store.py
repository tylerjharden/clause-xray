from __future__ import annotations

import json
import re
from pathlib import Path

from clause_xray.ecfr import parse_title48
from clause_xray.models import Clause, system_for
from clause_xray.textutil import normalize

EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")

FULL_TEXT_NUMBERS = (
    "3.1004",
    "25.1101",
    "52.203-13",
    "52.204-21",
    "52.212-4",
    "52.215-2",
    "52.222-50",
    "52.225-1",
    "52.225-5",
    "252.204-7012",
    "252.204-7020",
    "252.204-7021",
    "252.227-7013",
    "252.227-7014",
    "252.227-7015",
)
EXCERPT_CHARS = 400


def redact_addresses(text: str) -> str:
    return EMAIL.sub("[address omitted]", text)


def clause_dict(clause: Clause, *, full: bool) -> dict[str, str]:
    text = clause.text if full else clause.text[:EXCERPT_CHARS]
    text = redact_addresses(text)
    return {
        "number": clause.number,
        "title": clause.title,
        "system": clause.system,
        "text": text,
    }


def write_indexes(xml_paths: list[Path], clauses_path: Path, index_path: Path, numbers_path: Path) -> None:
    merged: dict[str, Clause] = {}
    for path in xml_paths:
        for clause in parse_title48(path):
            merged[clause.number] = clause
    missing = [number for number in FULL_TEXT_NUMBERS if number not in merged]
    if missing:
        raise SystemExit(f"XML is missing {', '.join(missing)}")
    full = [clause_dict(merged[number], full=True) for number in FULL_TEXT_NUMBERS]
    clauses_path.write_text(json.dumps({"clauses": full}, indent=2) + "\n", encoding="utf-8")
    index_rows = [
        clause_dict(clause, full=False)
        for _number, clause in sorted(merged.items())
    ]
    index_path.write_text(json.dumps({"clauses": index_rows}) + "\n", encoding="utf-8")
    numbers_path.write_text(
        json.dumps(sorted(merged)) + "\n",
        encoding="utf-8",
    )


def load_clause_file(path: Path) -> dict[str, Clause]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    clauses: dict[str, Clause] = {}
    for item in raw["clauses"]:
        number = item["number"]
        clauses[number] = Clause(
            number=number,
            title=item["title"],
            text=normalize(item["text"]),
            system=item.get("system") or system_for(number),
        )
    return clauses


def load_baseline_numbers(path: Path) -> set[str]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(raw, list):
        return set(raw)
    return {item["number"] for item in raw["clauses"]}


def load_index_rows(path: Path) -> list[dict[str, str]]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    return list(raw["clauses"])
