from __future__ import annotations

from pathlib import Path

import httpx
import pytest

from clause_xray.budget import load_budget
from clause_xray.ecfr import fetch_headers, full_xml_url, parse_title48
from clause_xray.engine import analyze
from clause_xray.load import load_solicitation
from clause_xray.models import Citation, Clause, Finding, Flowdown, QuoteRef, Rule
from clause_xray.retrieve import bm25_top
from clause_xray.subq import SubqError, chat_body, chat_completion, redact
from clause_xray.textutil import excerpt, marked_deviations
from clause_xray.tokens import count_tokens
from clause_xray.verify import finding_quotes_hold

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = Path(__file__).parent / "fixtures" / "title48_sample.xml"


def test_budget_headroom_is_the_remainder() -> None:
    budget = load_budget(ROOT / "data" / "budget.json")
    assert budget.window_tokens == 4_000_000
    assert budget.loaded_tokens == 1_400_000 + 700_000 + 105_000
    assert budget.headroom_tokens == budget.window_tokens - budget.loaded_tokens
    assert budget.headroom_tokens == 1_795_000


def test_parser_reads_div8_sections() -> None:
    clauses = parse_title48(FIXTURE)
    by_number = {clause.number: clause for clause in clauses}
    assert by_number["52.204-21"].system == "far"
    assert by_number["252.204-7012"].system == "dfars"
    assert "72 hours" in by_number["252.204-7012"].text
    assert by_number["52.204-21"].title.startswith("52.204-21")


def test_fetch_url_and_compression_header() -> None:
    assert full_xml_url("2026-11-19", part="52").endswith("title-48.xml?part=52")
    assert "section=25.1101" in full_xml_url("2026-11-19", section="25.1101")
    with pytest.raises(ValueError):
        full_xml_url("2026-11-19", part="52", section="52.212-4")
    assert fetch_headers()["Accept-Encoding"] == "gzip"


def test_token_counts_differ_by_encoding() -> None:
    text = "Clause X-Ray reads the FAR and the DFARS in one window."
    assert count_tokens(text, "o200k_base") == 14
    assert count_tokens(text, "cl100k_base") == 14
    assert count_tokens("①", "o200k_base") == 1
    assert count_tokens("①", "cl100k_base") == 2


def test_excerpt_is_a_verbatim_slice() -> None:
    text = "Alpha. Rapidly report means within 72 hours of discovery of any cyber incident. Omega."
    quote = excerpt(text, "Rapidly report means within 72 hours of discovery of any cyber incident.")
    assert quote in text
    assert quote.startswith("Rapidly report")


def test_excerpt_keeps_the_anchor_after_a_long_sentence() -> None:
    lead = ("A" * 500) + ". "
    anchor = "the covered system shall meet NIST SP 800-171"
    text = lead + anchor + ". The rest."
    quote = excerpt(text, anchor, limit=80)
    assert anchor in quote
    assert quote in text


def _rule() -> Rule:
    return Rule(
        id="conflict-sample",
        kind="conflict",
        severity="high",
        title="Sample conflict",
        summary="Both clauses are present.",
        requires=("52.212-4", "252.227-7013"),
        quotes=(
            QuoteRef("52.212-4", "Order of precedence."),
            QuoteRef("252.227-7013", "Unlimited rights means"),
        ),
    )


def _clauses() -> dict[str, Clause]:
    return {
        "52.212-4": Clause(
            "52.212-4",
            "52.212-4 Commercial terms",
            "Order of precedence. The schedule wins.",
            "far",
        ),
        "252.227-7013": Clause(
            "252.227-7013",
            "252.227-7013 Rights in technical data",
            "Unlimited rights means rights to use the technical data.",
            "dfars",
        ),
        "52.204-21": Clause(
            "52.204-21",
            "52.204-21 Basic Safeguarding",
            "The Contractor shall include the substance of this clause in subcontracts.",
            "far",
        ),
    }


def test_conflict_requires_both_clauses_and_keeps_verbatim_quotes() -> None:
    clauses = _clauses()
    solicitation = "52.212-4 Commercial terms\n252.227-7013 Rights in technical data\n"
    findings = analyze(solicitation, clauses, set(clauses), [_rule()])
    assert [item.id for item in findings] == ["conflict-sample"]
    assert findings[0].clauses[0].quote in clauses["52.212-4"].text
    assert finding_quotes_hold(findings[0], clauses, solicitation)
    missing = analyze("52.212-4 only\n", clauses, set(clauses), [_rule()])
    assert missing == []


def test_visible_set_hides_the_partner_clause() -> None:
    clauses = _clauses()
    solicitation = "52.212-4 Commercial terms\n252.227-7013 Rights in technical data\n"
    visible = analyze(solicitation, clauses, set(clauses), [_rule()], visible={"52.212-4"})
    assert visible == []


def test_class_deviation_is_not_treated_as_an_omission() -> None:
    solicitation = "\n".join(
        [
            "52.204-21 Basic Safeguarding",
            "252.299-9001 (CLASS DEVIATION EXHIBIT-DEV-001) Invoice submission under this exhibit.",
            "52.299-99 Exhibit citation with no class-deviation marker.",
        ]
    )
    assert marked_deviations(solicitation) == [("252.299-9001", "EXHIBIT-DEV-001")]
    findings = analyze(solicitation, _clauses(), {"52.204-21"}, [])
    by_id = {item.id: item for item in findings}
    assert "deviation-52.204-21" not in by_id
    marked = by_id["deviation-252.299-9001"]
    assert marked.kind == "class_deviation"
    assert marked.deviation is not None
    assert marked.deviation.mark == "marked"
    assert marked.deviation.baseline == "not_in_ecfr"
    unmarked = by_id["deviation-52.299-99"]
    assert unmarked.deviation is not None
    assert unmarked.deviation.mark == "unmarked"
    assert "omitted" not in unmarked.title.lower()
    assert finding_quotes_hold(marked, _clauses(), solicitation)


def test_silent_ibr_depends_on_the_body_being_absent() -> None:
    rule = Rule(
        id="silent-sample",
        kind="silent_ibr",
        severity="high",
        title="Hidden deadline",
        summary="The title does not state the deadline.",
        requires=("252.227-7013",),
        quotes=(QuoteRef("252.227-7013", "Unlimited rights means"),),
    )
    clauses = _clauses()
    hidden = "252.227-7013 Rights in technical data\n"
    shown = hidden + "Unlimited rights means rights to use the technical data.\n"
    assert [item.id for item in analyze(hidden, clauses, set(clauses), [rule])] == ["silent-sample"]
    assert analyze(shown, clauses, set(clauses), [rule]) == []


def test_flowdown_keeps_threshold_and_obligation() -> None:
    rule = Rule(
        id="flowdown-sample",
        kind="flowdown",
        severity="medium",
        title="Ethics flowdown",
        summary="Conditional.",
        requires=("52.204-21",),
        quotes=(QuoteRef("52.204-21", "The Contractor shall include the substance of this clause"),),
        obligation="conditional",
        trigger="Above the stated threshold.",
        threshold_usd=7_500_000,
        prescription="FAR 3.1004(a)",
    )
    findings = analyze("52.204-21 Basic Safeguarding\n", _clauses(), {"52.204-21"}, [rule])
    assert findings[0].flowdown is not None
    assert findings[0].flowdown.obligation == "conditional"
    assert findings[0].flowdown.threshold_usd == 7_500_000


def test_finding_rejects_a_mismatched_payload() -> None:
    with pytest.raises(ValueError):
        Finding(
            id="bad",
            kind="conflict",
            severity="high",
            title="Bad",
            summary="Bad",
            clauses=(),
            flowdown=Flowdown("mandatory", "all subs", None, "52.222-50(i)"),
        )


def test_bm25_returns_the_matching_document_within_k() -> None:
    docs = [
        ("52.212-4", "commercial products inspection acceptance terms"),
        ("252.227-7013", "unlimited rights technical data noncommercial"),
        ("52.246-2", "inspection of supplies fixed price"),
    ]
    assert bm25_top("commercial products inspection acceptance", docs, k=1) == ["52.212-4"]
    assert "252.227-7013" not in bm25_top("commercial products inspection acceptance", docs, k=1)


def test_subq_request_locks_temperature_and_redacts_the_key() -> None:
    body = chat_body([{"role": "user", "content": "ping"}])
    assert body["model"] == "subq-savant-1.4"
    assert body["temperature"] == 1
    assert body["reasoning_effort"] == "high"
    secret = "super-secret-value"
    transport = httpx.MockTransport(lambda request: httpx.Response(401, text=f"bad {secret}"))
    client = httpx.Client(transport=transport)
    with pytest.raises(SubqError) as caught:
        chat_completion([{"role": "user", "content": "ping"}], api_key=secret, client=client)
    assert secret not in str(caught.value)
    assert "401" in str(caught.value)
    assert redact(f"see {secret}", secret) == "see [redacted]"


def _pdf_bytes(text: str) -> bytes:
    stream = f"BT /F1 12 Tf 72 720 Td ({text}) Tj ET\n".encode("ascii")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Count 1 /Kids [3 0 R] >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode("ascii") + b" >>\nstream\n" + stream + b"endstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{index} 0 obj\n".encode("ascii") + body + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objects) + 1}\n".encode("ascii")
    out += b"0000000000 65535 f \n"
    for offset in offsets[1:]:
        out += f"{offset:010d} 00000 n \n".encode("ascii")
    out += (
        f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    ).encode("ascii")
    return bytes(out)


def test_pdf_loader_reads_page_text(tmp_path: Path) -> None:
    pdf = tmp_path / "clause.pdf"
    pdf.write_bytes(_pdf_bytes("52.212-4 Exhibit clause"))
    assert "52.212-4" in load_solicitation(pdf)


def test_citation_shape_is_constructed() -> None:
    citation = Citation("52.212-4", "title", "far", "Order of precedence.", True)
    assert citation.quote_verified is True
