from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

FindingKind = Literal["conflict", "class_deviation", "flowdown", "silent_ibr"]
Severity = Literal["high", "medium", "low"]
Obligation = Literal["mandatory", "conditional"]
System = Literal["far", "dfars", "gsam", "other"]
BaselineState = Literal["not_in_ecfr", "modifies_ecfr"]
DeviationMark = Literal["marked", "unmarked"]

KINDS: tuple[FindingKind, ...] = (
    "conflict",
    "class_deviation",
    "flowdown",
    "silent_ibr",
)
SEVERITIES: tuple[Severity, ...] = ("high", "medium", "low")
OBLIGATIONS: tuple[Obligation, ...] = ("mandatory", "conditional")


def _never(value: object) -> None:
    raise AssertionError(f"unhandled variant: {value!r}")


def system_for(number: str) -> System:
    if number.startswith("252."):
        return "dfars"
    if number.startswith("552."):
        return "gsam"
    if number.startswith("52.") or number[:1].isdigit():
        return "far"
    return "other"


@dataclass(frozen=True)
class Clause:
    number: str
    title: str
    text: str
    system: System


@dataclass(frozen=True)
class QuoteRef:
    clause: str
    anchor: str


@dataclass(frozen=True)
class Rule:
    id: str
    kind: FindingKind
    severity: Severity
    title: str
    summary: str
    requires: tuple[str, ...]
    quotes: tuple[QuoteRef, ...]
    obligation: Obligation | None = None
    trigger: str | None = None
    threshold_usd: int | None = None
    prescription: str | None = None


@dataclass(frozen=True)
class Citation:
    number: str
    title: str
    system: System
    quote: str
    quote_verified: bool


@dataclass(frozen=True)
class Flowdown:
    obligation: Obligation
    trigger: str
    threshold_usd: int | None
    prescription: str


@dataclass(frozen=True)
class Deviation:
    clause_number: str
    authority: str | None
    baseline: BaselineState
    mark: DeviationMark


@dataclass(frozen=True)
class Finding:
    id: str
    kind: FindingKind
    severity: Severity
    title: str
    summary: str
    clauses: tuple[Citation, ...]
    flowdown: Flowdown | None = None
    deviation: Deviation | None = None

    def __post_init__(self) -> None:
        if self.kind == "flowdown":
            if self.flowdown is None or self.deviation is not None:
                raise ValueError(f"{self.id} flowdown payload")
            return
        if self.kind == "class_deviation":
            if self.deviation is None or self.flowdown is not None:
                raise ValueError(f"{self.id} deviation payload")
            return
        if self.kind == "conflict" or self.kind == "silent_ibr":
            if self.flowdown is not None or self.deviation is not None:
                raise ValueError(f"{self.id} extra payload")
            return
        _never(self.kind)


def citation_dict(item: Citation) -> dict[str, object]:
    return {
        "number": item.number,
        "title": item.title,
        "system": item.system,
        "quote": item.quote,
        "quote_verified": item.quote_verified,
    }


def finding_dict(item: Finding) -> dict[str, object]:
    flowdown = None
    if item.flowdown is not None:
        flowdown = {
            "obligation": item.flowdown.obligation,
            "trigger": item.flowdown.trigger,
            "threshold_usd": item.flowdown.threshold_usd,
            "prescription": item.flowdown.prescription,
        }
    deviation = None
    if item.deviation is not None:
        deviation = {
            "clause_number": item.deviation.clause_number,
            "authority": item.deviation.authority,
            "baseline": item.deviation.baseline,
            "mark": item.deviation.mark,
        }
    return {
        "id": item.id,
        "kind": item.kind,
        "severity": item.severity,
        "title": item.title,
        "summary": item.summary,
        "clauses": [citation_dict(clause) for clause in item.clauses],
        "flowdown": flowdown,
        "deviation": deviation,
    }
