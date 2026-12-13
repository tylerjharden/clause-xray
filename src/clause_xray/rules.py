from __future__ import annotations

import json
from pathlib import Path

from clause_xray.models import KINDS, OBLIGATIONS, SEVERITIES, QuoteRef, Rule


def load_rules(path: Path) -> list[Rule]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    rules: list[Rule] = []
    for item in raw["rules"]:
        kind = item["kind"]
        severity = item["severity"]
        if kind not in KINDS or severity not in SEVERITIES:
            raise ValueError(f"bad rule {item.get('id')}")
        obligation = item.get("obligation")
        if obligation is not None and obligation not in OBLIGATIONS:
            raise ValueError(f"bad obligation on {item['id']}")
        if kind == "flowdown" and (obligation is None or not item.get("trigger") or not item.get("prescription")):
            raise ValueError(f"{item['id']} needs obligation, trigger, and prescription")
        rules.append(
            Rule(
                id=item["id"],
                kind=kind,
                severity=severity,
                title=item["title"],
                summary=item["summary"],
                requires=tuple(item["requires"]),
                quotes=tuple(QuoteRef(clause=q["clause"], anchor=q["anchor"]) for q in item["quotes"]),
                obligation=obligation,
                trigger=item.get("trigger"),
                threshold_usd=item.get("threshold_usd"),
                prescription=item.get("prescription"),
            )
        )
    return rules
