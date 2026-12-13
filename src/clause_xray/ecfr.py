from __future__ import annotations

import xml.etree.ElementTree as ET
from pathlib import Path

import httpx

from clause_xray.models import Clause, system_for
from clause_xray.textutil import normalize

ECFR_DATE = "2026-11-19"
TITLE = "48"


def full_xml_url(date: str, *, part: str | None = None, section: str | None = None) -> str:
    url = f"https://www.ecfr.gov/api/versioner/v1/full/{date}/title-{TITLE}.xml"
    if part and section:
        raise ValueError("pass part or section, not both")
    if part:
        return f"{url}?part={part}"
    if section:
        return f"{url}?section={section}"
    return url


def fetch_headers() -> dict[str, str]:
    return {"Accept": "application/xml", "Accept-Encoding": "gzip"}


def fetch_xml(url: str, dest: Path, client: httpx.Client | None = None) -> None:
    own = client is None
    http = client or httpx.Client(timeout=120, follow_redirects=True)
    try:
        response = http.get(url, headers=fetch_headers())
        response.raise_for_status()
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(response.content)
    finally:
        if own:
            http.close()


def parse_title48(path: Path) -> list[Clause]:
    root = ET.fromstring(path.read_text(encoding="utf-8"))
    clauses: list[Clause] = []
    for node in root.iter("DIV8"):
        number = node.attrib.get("N", "").strip()
        if not number:
            continue
        title = ""
        for child in node:
            if child.tag == "HEAD":
                title = normalize("".join(child.itertext()))
                break
        text = normalize("".join(node.itertext()))
        clauses.append(
            Clause(number=number, title=title or number, text=text, system=system_for(number))
        )
    return clauses
