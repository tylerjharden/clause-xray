#!/usr/bin/env python3
"""Generic Clause X-Ray benchmark runner for any federal solicitation.

Arms:
  full     complete FAR + complete DFARS + complete solicitation
  fair_v2  complete solicitation + retrieval v1 sections (cited, prescriptions,
           reranked) + retrieval v2 additions (xref walker, prescription
           siblings, supplement mirror, UCF Section L/M rule)
Every call sends reasoning_effort="high" and max_tokens=64000. The prompt has
no solicitation-specific text; the solicitation is named only by --sol-label.
"""
from __future__ import annotations
import argparse, datetime as dt, json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import maps_rag_harness as h
import subq_client as sq

MAX_TOKENS = 64000
REASONING_EFFORT = "high"

TASK = """You are a federal government contracts compliance analyst. The materials above are (1) FAR (48 CFR Ch.1, eCFR 2026-12-10), (2) DFARS (48 CFR Ch.2, eCFR 2026-12-10), and (3) the solicitation "{label}" as extracted text. Regulation excerpts may be partial. Analyze the solicitation against the regulations and return ONLY one JSON object (no markdown fences, no prose outside JSON) with exactly these keys:

{{
 "cross_clause_conflicts": [ {{"id": "C1", "solicitation_clauses": ["clause numbers as they appear in the solicitation"], "reg_clause": "FAR/DFARS section number", "reg_source": "FAR|DFARS", "solicitation_quote": "VERBATIM text copied from the solicitation", "reg_quote": "VERBATIM text copied from the FAR/DFARS", "why_conflict": "...", "resolution_precedence": "which controls and why (cite order-of-precedence clause)"}} ],
 "class_deviations_non_ecfr": [ {{"solicitation_clause": "e.g. 252.204-7012 or 52.204-xx", "title_as_written": "...", "deviation_id": "deviation number as written in the solicitation", "baseline_ecfr_clause": "section in the eCFR text, or null if none", "difference_vs_ecfr": "...", "solicitation_quote": "VERBATIM from the solicitation", "ecfr_quote": "VERBATIM from FAR/DFARS or null"}} ],
 "flowdown_matrix": [ {{"clause": "number", "title": "...", "type": "mandatory|conditional", "trigger_or_threshold": "...", "flowdown_paragraph_reference": "e.g. 52.204-21(c)", "source": "FAR|DFARS|SOLICITATION", "quote": "VERBATIM flowdown language"}} ],
 "silent_ibr_traps": [ {{"clause": "number", "source": "FAR|DFARS|SOLICITATION", "quote": "VERBATIM text", "trap": "obligation that is incorporated by reference and easy to miss", "risk": "high|medium"}} ],
 "notes": [ {{"id": "N1", "clauses": ["clause numbers"], "observation": "informational point that is NOT a conflict"}} ],
 "limitations": "what you could not verify from the supplied text"
}}

Rules: (a) Every quote MUST be copied character-for-character from the supplied text; if you cannot quote exactly, use null rather than paraphrase. (b) Every clause number must exist in the supplied text. (c) Cap lists at 25 conflicts, 25 class deviations, 30 flowdown rows, 15 silent-IBR traps, 10 notes; prefer the highest-impact, most precise findings. (d) Focus on precedence traps: clauses where the solicitation text, a class deviation, or an incorporated clause version/date, dollar threshold, or percentage contradicts or silently overrides the eCFR baseline. (e) "cross_clause_conflicts" must contain ONLY genuine textual conflicts. If you examine a clause pair and find no textual conflict, do NOT put it in "cross_clause_conflicts"; put any informational observation in "notes" instead."""

KEYMAP = {"solicitation_clauses": "maps_clauses", "solicitation_quote": "maps_quote", "solicitation_clause": "maps_clause",
          "title_as_written": "maps_title_as_written"}

def to_scorer_schema(an):
    """Map generic keys onto the scorer's internal names (internal corpus label 'MAPS' = the solicitation)."""
    if not isinstance(an, dict):
        return an
    out = {}
    for cat, v in an.items():
        if isinstance(v, list):
            rows = []
            for f in v:
                if isinstance(f, dict):
                    g = {KEYMAP.get(k, k): x for k, x in f.items()}
                    if g.get("source") == "SOLICITATION":
                        g["source"] = "MAPS"
                    rows.append(g)
                else:
                    rows.append(f)
            out[cat] = rows
        else:
            out[cat] = v
    return out

def key(n):
    a, b = n.split("."); b, _, c = b.partition("-")
    return (int(a), int(b), int(c or 0))

def full_prompt(far, dfars, sol, label):
    return ("<FAR_ECFR_TITLE48_CHAPTER1>\n" + far + "\n</FAR_ECFR_TITLE48_CHAPTER1>\n<DFARS_ECFR_TITLE48_CHAPTER2>\n" + dfars
            + "\n</DFARS_ECFR_TITLE48_CHAPTER2>\n<SOLICITATION>\n" + sol + "\n</SOLICITATION>\n\n" + TASK.format(label=label))

def fair_prompt(far, dfars, sol, label, v1, v2):
    secs = {**h.sections(far, "FAR"), **h.sections(dfars, "DFARS")}
    chosen = ({r["num"] for r in v1["guaranteed"]} | {r["num"] for r in v1["prescriptions"]}
              | {r["num"] for r in v1["reranked_selected"]} | set(v2["added"]))
    chosen = {n for n in chosen if n in secs}
    far_txt = "\n\n".join(secs[n]["text"] for n in sorted(chosen, key=key) if secs[n]["src"] == "FAR")
    dfars_txt = "\n\n".join(secs[n]["text"] for n in sorted(chosen, key=key) if secs[n]["src"] == "DFARS")
    pre = ("The FAR and DFARS blocks below are NOT the complete regulations. They contain every FAR/DFARS section cited in the "
           "solicitation, the prescription section of each cited clause, reranked related sections, sections referenced by "
           "those sections, neighboring sections in the same subpart, and FAR/DFARS supplement counterparts, each split on "
           "section boundaries. The solicitation block is complete.\n")
    p = (pre + "<FAR_RETRIEVED_SECTIONS>\n" + far_txt + "\n</FAR_RETRIEVED_SECTIONS>\n<DFARS_RETRIEVED_SECTIONS>\n" + dfars_txt
         + "\n</DFARS_RETRIEVED_SECTIONS>\n<SOLICITATION>\n" + sol + "\n</SOLICITATION>\n\n" + TASK.format(label=label))
    return p, sorted(chosen, key=key)

def main():
    ap = argparse.ArgumentParser()
    for x in ("--far", "--dfars", "--sol", "--sol-label", "--out", "--tag"):
        ap.add_argument(x, required=True)
    ap.add_argument("--arm", choices=("full", "fair_v2"), required=True)
    ap.add_argument("--run", type=int, required=True)
    ap.add_argument("--v1"); ap.add_argument("--v2")
    ap.add_argument("--timeout", type=int, default=1800)
    a = ap.parse_args()
    far, dfars, sol = h.read(a.far), h.read(a.dfars), h.read(a.sol)
    chosen = None
    if a.arm == "full":
        prompt = full_prompt(far, dfars, sol, a.sol_label)
    else:
        prompt, chosen = fair_prompt(far, dfars, sol, a.sol_label, json.loads(Path(a.v1).read_text()), json.loads(Path(a.v2).read_text()))
    rec = {"benchmark": a.tag, "arm": a.arm, "run": a.run, "model": sq.MODEL, "temperature": 1, "max_tokens": MAX_TOKENS,
           "reasoning_effort": REASONING_EFFORT, "prompt": "generic v2", "prompt_chars": len(prompt),
           "prompt_o200k_tokens_local": h.ntok(prompt), "started_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    if chosen is not None:
        rec["retrieved_sections"] = chosen
    print("start", a.tag, a.arm, a.run, rec["prompt_o200k_tokens_local"], flush=True)
    final = None
    for attempt in range(3):
        r = sq.call(prompt, max_tokens=MAX_TOKENS, reasoning_effort=REASONING_EFFORT, timeout=a.timeout, max_attempts=6)
        rec.setdefault("calls", []).append({k: r.get(k) for k in ("ok", "finish_reason", "usage", "latency_s", "attempts")})
        an = h.parse_json(r.get("content")) if r.get("ok") else None
        if an is not None:
            final = r; break
    if final:
        rec.update({k: final.get(k) for k in ("finish_reason", "response_id", "usage", "latency_s", "reasoning_present", "content")})
        rec["http_status"] = 200
        rec["analysis_raw_schema"] = "generic"
        rec["analysis"] = to_scorer_schema(h.parse_json(final["content"]))
    else:
        rec["failed"] = True
    Path(a.out).write_text(json.dumps(rec, indent=1, ensure_ascii=False))
    print("wrote", a.out, rec.get("finish_reason"), rec.get("usage"), rec.get("latency_s"), "failed" if not final else "ok", flush=True)

if __name__ == "__main__":
    main()
