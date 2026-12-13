from __future__ import annotations

from clause_xray.models import Clause, Finding


def quote_in_clause(quote: str, clause: Clause) -> bool:
    return bool(quote) and quote in clause.text


def finding_quotes_hold(finding: Finding, clauses: dict[str, Clause], solicitation: str) -> bool:
    if not finding.clauses:
        return False
    for citation in finding.clauses:
        if not citation.quote_verified or not citation.quote:
            return False
        if finding.kind == "class_deviation":
            if citation.quote not in solicitation:
                return False
            continue
        clause = clauses.get(citation.number)
        if clause is None or citation.quote not in clause.text:
            return False
    return True
