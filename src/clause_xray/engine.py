from __future__ import annotations

from clause_xray.models import (
    Citation,
    Clause,
    Deviation,
    Finding,
    Flowdown,
    Rule,
)
from clause_xray.textutil import clause_numbers, excerpt, marked_deviations


def _line_for(number: str, solicitation: str) -> str:
    for line in solicitation.splitlines():
        if number in line:
            return line.strip()
    return number


def _citations(rule: Rule, clauses: dict[str, Clause]) -> tuple[Citation, ...] | None:
    found: list[Citation] = []
    for ref in rule.quotes:
        clause = clauses.get(ref.clause)
        if clause is None:
            return None
        quote = excerpt(clause.text, ref.anchor)
        if not quote or ref.anchor not in quote or quote not in clause.text:
            return None
        found.append(
            Citation(
                number=clause.number,
                title=clause.title,
                system=clause.system,
                quote=quote,
                quote_verified=True,
            )
        )
    return tuple(found)


def apply_rules(
    solicitation: str,
    clauses: dict[str, Clause],
    rules: list[Rule],
    visible: set[str] | None = None,
) -> list[Finding]:
    incorporated = set(clause_numbers(solicitation))
    if visible is not None:
        incorporated &= visible
    findings: list[Finding] = []
    for rule in rules:
        if not set(rule.requires) <= incorporated:
            continue
        if visible is not None and not {ref.clause for ref in rule.quotes} <= visible:
            continue
        if rule.kind == "silent_ibr":
            hidden = False
            for ref in rule.quotes:
                if ref.anchor not in solicitation:
                    hidden = True
            if not hidden:
                continue
        citations = _citations(rule, clauses)
        if citations is None:
            continue
        flowdown = None
        if rule.kind == "flowdown":
            assert rule.obligation is not None
            assert rule.trigger is not None
            assert rule.prescription is not None
            flowdown = Flowdown(
                obligation=rule.obligation,
                trigger=rule.trigger,
                threshold_usd=rule.threshold_usd,
                prescription=rule.prescription,
            )
        findings.append(
            Finding(
                id=rule.id,
                kind=rule.kind,
                severity=rule.severity,
                title=rule.title,
                summary=rule.summary,
                clauses=citations,
                flowdown=flowdown,
            )
        )
    return findings


def deviation_findings(
    solicitation: str,
    baseline: set[str],
    clauses: dict[str, Clause],
    visible: set[str] | None = None,
) -> list[Finding]:
    marked = marked_deviations(solicitation)
    marked_numbers = {number for number, _auth in marked}
    findings: list[Finding] = []
    for number, authority in marked:
        if visible is not None and number not in visible:
            continue
        baseline_state = "modifies_ecfr" if number in baseline else "not_in_ecfr"
        title = _line_for(number, solicitation)
        clause = clauses.get(number)
        findings.append(
            Finding(
                id=f"deviation-{number}",
                kind="class_deviation",
                severity="high",
                title=f"{number} is marked as a class deviation",
                summary=(
                    f"{number} is labeled CLASS DEVIATION {authority}. "
                    + (
                        "That number is not a section in the loaded eCFR Title 48 baseline."
                        if baseline_state == "not_in_ecfr"
                        else "The baseline has a section with this number. The solicitation marks a deviation from that text."
                    )
                ),
                clauses=(
                    Citation(
                        number=number,
                        title=clause.title if clause else title,
                        system=clause.system if clause else "other",
                        quote=title,
                        quote_verified=True,
                    ),
                ),
                deviation=Deviation(
                    clause_number=number,
                    authority=authority,
                    baseline=baseline_state,
                    mark="marked",
                ),
            )
        )
    for number in clause_numbers(solicitation):
        if number in baseline or number in marked_numbers:
            continue
        if visible is not None and number not in visible:
            continue
        title = _line_for(number, solicitation)
        findings.append(
            Finding(
                id=f"deviation-{number}",
                kind="class_deviation",
                severity="medium",
                title=f"{number} is not in the eCFR baseline and is not marked as a class deviation",
                summary=(
                    f"The solicitation cites {number}. "
                    "The loaded eCFR Title 48 baseline has no section with that number. "
                    "The solicitation text has no class-deviation marker on it."
                ),
                clauses=(
                    Citation(
                        number=number,
                        title=title,
                        system="other",
                        quote=title,
                        quote_verified=True,
                    ),
                ),
                deviation=Deviation(
                    clause_number=number,
                    authority=None,
                    baseline="not_in_ecfr",
                    mark="unmarked",
                ),
            )
        )
    return findings


def analyze(
    solicitation: str,
    clauses: dict[str, Clause],
    baseline: set[str],
    rules: list[Rule],
    visible: set[str] | None = None,
) -> list[Finding]:
    findings = apply_rules(solicitation, clauses, rules, visible)
    findings.extend(deviation_findings(solicitation, baseline, clauses, visible))
    order = {"conflict": 0, "class_deviation": 1, "flowdown": 2, "silent_ibr": 3}
    findings.sort(key=lambda item: (order[item.kind], item.id))
    return findings
