from __future__ import annotations

MARKED_NUMBER = "252.299-9001"
MARKED_AUTHORITY = "EXHIBIT-DEV-001"
UNMARKED_NUMBER = "52.299-99"

HEADER = """\
Marketplace for the Acquisition of Professional Services (MAPS)
Solicitation W15P7T-26-R-A006, Amendment 0013
Agency: Department of the Army, Army Contracting Command, Aberdeen Proving Ground

This file is an exhibit for the local clause engine. It is not the official
Amend 0013 PDF. The official solicitation is posted on SAM.gov. Clause text
quoted by the engine comes from eCFR Title 48 as of 2026-11-19, except the
two exhibit-only citations at the end of this file.

The lines below incorporate clauses by reference. The solicitation states the
clause number and title. It does not restate the clause body.
"""

GOLD = (
    "52.212-4",
    "52.204-21",
    "52.215-2",
    "52.222-50",
    "52.225-1",
    "52.225-5",
    "52.203-13",
    "252.204-7012",
    "252.204-7020",
    "252.204-7021",
    "252.227-7013",
    "252.227-7014",
    "252.227-7015",
)

PUBLIC_MAPS_CITATIONS = (
    "52.242-15",
    "52.246-2",
    "52.246-3",
    "52.246-4",
    "52.246-6",
    "52.246-9",
    "52.246-16",
    "252.204-7006",
    "252.223-7003",
    "252.232-7003",
    "252.232-7006",
)


def render_exhibit(titles: dict[str, str], extra_numbers: list[str]) -> str:
    lines = [HEADER.rstrip(), "", "CLAUSES INCORPORATED BY REFERENCE", ""]
    seen: set[str] = set()
    for number in (*GOLD, *PUBLIC_MAPS_CITATIONS, *extra_numbers):
        if number in seen:
            continue
        seen.add(number)
        title = titles.get(number, number)
        lines.append(f"{number}  {title}")
    lines.extend(
        [
            "",
            "EXHIBIT-ONLY CITATIONS",
            "",
            (
                f"{MARKED_NUMBER} (CLASS DEVIATION {MARKED_AUTHORITY}) "
                "Invoice submission under this exhibit."
            ),
            (
                "The contractor shall submit invoices for this exhibit clause "
                "only through the system named in the order."
            ),
            f"{UNMARKED_NUMBER}  Exhibit citation with no class-deviation marker.",
            "",
        ]
    )
    return "\n".join(lines) + "\n"
