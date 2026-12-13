from __future__ import annotations

import re

CLAUSE_NUMBER = re.compile(r"\b((?:52|252|552)\.\d{3}-\d+)\b")
DEVIATION = re.compile(
    r"\b((?:52|252|552)\.\d{3}-\d+)\s*\(\s*(?:CLASS\s+)?DEVIATION\s+([^)]+?)\s*\)",
    re.IGNORECASE,
)


def normalize(text: str) -> str:
    return " ".join(text.split())


def excerpt(text: str, anchor: str, limit: int = 420) -> str:
    start = text.find(anchor)
    if start < 0:
        return ""
    anchor_end = start + len(anchor)
    left = text.rfind(". ", 0, start)
    begin = 0 if left < 0 else left + 2
    if anchor_end - begin > limit:
        begin = start
    end = text.find(". ", anchor_end)
    end = len(text) if end < 0 else end + 1
    if end - begin > limit:
        end = begin + limit
    if end < anchor_end:
        end = anchor_end
    quote = text[begin:end].strip()
    if anchor not in quote:
        quote = text[start:anchor_end]
    return quote


def clause_numbers(text: str) -> list[str]:
    seen: list[str] = []
    for match in CLAUSE_NUMBER.finditer(text):
        number = match.group(1)
        if number not in seen:
            seen.append(number)
    return seen


def marked_deviations(text: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for match in DEVIATION.finditer(text):
        number = match.group(1)
        if number in seen:
            continue
        seen.add(number)
        found.append((number, normalize(match.group(2))))
    return found
