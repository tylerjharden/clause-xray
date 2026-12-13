#!/usr/bin/env python3
"""MAPS fair-baseline harness for Clause X-Ray.

Runs the MAPS solicitation analysis against SubQ subq-savant-1.4 (SSE streaming)
in two arms:

  full      Complete FAR + complete DFARS + complete MAPS solicitation.
  fair_rag  Complete MAPS solicitation + FAR/DFARS sections chosen by
            clause-boundary chunking, per-clause retrieval of every FAR/DFARS
            section cited in MAPS, the prescription section of each cited
            clause, BM25 candidate generation, and a cross-encoder reranker
            for the related (uncited) sections.

Both arms use the same task prompt and output schema. Every run is a real API
call; nothing is mocked. The API key is read from SUBQ_API_KEY and never
written anywhere.

Usage:
  python maps_rag_harness.py retrieve --far FAR.txt --dfars DFARS.txt --maps MAPS.txt --out retrieval.json
  python maps_rag_harness.py run --arm full --run 1 --far ... --dfars ... --maps ... --out-dir cached/
  python maps_rag_harness.py run --arm fair_rag --run 1 --retrieval retrieval.json --far ... --out-dir cached/

Requirements: requests, tiktoken, rank-bm25, fastembed (for the reranker).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import sys
import time
from pathlib import Path

import requests
import tiktoken

URL = "https://api.subq.ai/v1/chat/completions"
MODEL = "subq-savant-1.4"
TEMPERATURE = 1
MAX_TOKENS = 64000
# Sent explicitly on every call. The cached n=3 runs (2026-12-13) omitted this field and ran on the
# API default; a probe of explicit "high" vs omitted on small prompts showed no measurable difference.
REASONING_EFFORT = "high"
ENC = tiktoken.get_encoding("o200k_base")

LABELS = {
    "FAR": "FAR (eCFR 2026-12-10)",
    "DFARS": "DFARS (eCFR 2026-12-10)",
    "MAPS": "W15P7T-26-R-A006 Amend 0013",
}

# Same schema as the original MAPS run, plus an explicit "notes" array so that
# informational observations ("no textual conflict, but ...") are not counted
# as conflicts.
TASK = """You are a federal government contracts compliance analyst. The materials above are (1) FAR (48 CFR Ch.1, eCFR 2026-12-10), (2) DFARS (48 CFR Ch.2, eCFR 2026-12-10), and (3) Army solicitation W15P7T-26-R-A006, Amendment 0013 (the "MAPS" solicitation) as extracted text. Excerpts may be partial. Analyze the MAPS solicitation against the regulations and return ONLY one JSON object (no markdown fences, no prose outside JSON) with exactly these keys:

{
 "cross_clause_conflicts": [ {"id": "C1", "maps_clauses": ["clause numbers as they appear in MAPS"], "reg_clause": "FAR/DFARS section number", "reg_source": "FAR|DFARS", "maps_quote": "VERBATIM text copied from the MAPS solicitation", "reg_quote": "VERBATIM text copied from the FAR/DFARS", "why_conflict": "...", "resolution_precedence": "which controls and why (cite order-of-precedence clause)"} ],
 "class_deviations_non_ecfr": [ {"maps_clause": "e.g. 252.204-7012 or 52.204-xx", "maps_title_as_written": "...", "deviation_id": "e.g. 2026-O0038 as written in MAPS", "baseline_ecfr_clause": "section in the eCFR text, or null if none", "difference_vs_ecfr": "...", "maps_quote": "VERBATIM from MAPS", "ecfr_quote": "VERBATIM from FAR/DFARS or null"} ],
 "flowdown_matrix": [ {"clause": "number", "title": "...", "type": "mandatory|conditional", "trigger_or_threshold": "...", "flowdown_paragraph_reference": "e.g. 52.204-21(c)", "source": "FAR|DFARS|MAPS", "quote": "VERBATIM flowdown language"} ],
 "silent_ibr_traps": [ {"clause": "number", "source": "FAR|DFARS|MAPS", "quote": "VERBATIM text", "trap": "obligation that is incorporated by reference and easy to miss", "risk": "high|medium"} ],
 "notes": [ {"id": "N1", "clauses": ["clause numbers"], "observation": "informational point that is NOT a conflict"} ],
 "limitations": "what you could not verify from the supplied text"
}

Rules: (a) Every quote MUST be copied character-for-character from the supplied text; if you cannot quote exactly, use null rather than paraphrase. (b) Every clause number must exist in the supplied text. (c) Cap lists at 12 conflicts, 25 class deviations, 30 flowdown rows, 15 silent-IBR traps, 10 notes; prefer the highest-impact, most precise findings. (d) Focus on precedence traps: clauses where the solicitation text, a class deviation, or an incorporated clause version/date contradicts or silently overrides the eCFR baseline. (e) "cross_clause_conflicts" must contain ONLY genuine textual conflicts. If you examine a clause pair and find no textual conflict, do NOT put it in "cross_clause_conflicts"; put any informational observation in "notes" instead."""

HEADING = re.compile(r"^(\d{1,3}\.\d{3,4}(?:-\d+)?) (\S.*)$", re.M)
REF = re.compile(r"(?<![\d.])(\d{1,3}\.\d{3,4}(?:-\d{1,4})?)(?!\d)")
PRESCRIBED = re.compile(r"[Aa]s prescribed (?:in|at) ((?:\d{1,3}\.\d{3,4}(?:-\d+)?(?:\([a-z0-9]+\))*(?:,? (?:and |or )?)?)+)")
CITE_CONTEXT = re.compile(r"(FAR|DFARS?|subpart|section|part|clause)\W{0,6}$", re.I)
WORD = re.compile(r"[a-z0-9]+(?:[.\-][a-z0-9]+)*")


def read(path: str) -> str:
    return Path(path).read_text(encoding="utf-8", errors="replace")


def ntok(text: str) -> int:
    return len(ENC.encode(text, disallowed_special=()))


# ---------------------------------------------------------------- retrieval

def sections(text: str, src: str) -> dict[str, dict]:
    """Split eCFR text on section/clause headings (e.g. '52.204-21 Title.')."""
    ms = list(HEADING.finditer(text))
    out: dict[str, dict] = {}
    for i, m in enumerate(ms):
        end = ms[i + 1].start() if i + 1 < len(ms) else len(text)
        num = m.group(1)
        body = text[m.start():end].rstrip()
        if num in out:
            out[num]["text"] += "\n" + body
        else:
            out[num] = {"src": src, "num": num, "title": m.group(2)[:200], "text": body}
    return out


def words(s: str) -> list[str]:
    out = []
    for w in WORD.findall(s.lower()):
        out.append(w)
        if "." in w or "-" in w:
            out.extend(p for p in re.split(r"[.\-]", w) if p)
    return out


def maps_refs(maps: str) -> dict[str, dict]:
    refs: dict[str, dict] = {}
    for m in REF.finditer(maps):
        n = m.group(1)
        r = refs.setdefault(n, {"count": 0, "offsets": [], "cite_context": False})
        r["count"] += 1
        if len(r["offsets"]) < 3:
            r["offsets"].append(m.start())
        if CITE_CONTEXT.search(maps[max(0, m.start() - 30):m.start()]):
            r["cite_context"] = True
    return refs


def window(text: str, pos: int, w: int = 350) -> str:
    return re.sub(r"\s+", " ", text[max(0, pos - w):pos + w]).strip()


def build_retrieval(far: str, dfars: str, maps: str, reranker: str, top_k: int,
                    extra_budget: int, bm25_k: int, max_section_tokens: int) -> dict:
    from rank_bm25 import BM25Okapi
    from fastembed.rerank.cross_encoder import TextCrossEncoder

    secs = {**sections(far, "FAR"), **sections(dfars, "DFARS")}
    refs = maps_refs(maps)
    resolved = {n: r for n, r in refs.items() if n in secs}
    unresolved = sorted(n for n in refs if n not in secs)
    # Guaranteed: every cited 52.x / 252.x clause, plus other sections whose
    # citation in MAPS is preceded by FAR/DFARS/Subpart/section/part/clause.
    guaranteed = sorted(n for n, r in resolved.items()
                        if re.match(r"^(52|252)\.", n) or r["cite_context"])

    # Structural link: the "As prescribed in ..." section of every guaranteed clause.
    prescriptions = []
    for n in guaranteed:
        for m in PRESCRIBED.finditer(secs[n]["text"][:3000]):
            for x in re.findall(r"\d{1,3}\.\d{3,4}(?:-\d+)?", m.group(1)):
                if x in secs and x not in prescriptions and x not in guaranteed:
                    prescriptions.append(x)
    p_rows = [{"num": n, "source": secs[n]["src"], "title": secs[n]["title"], "tokens": ntok(secs[n]["text"])}
              for n in sorted(prescriptions)]
    p_skipped = [r["num"] for r in p_rows if r["tokens"] > max_section_tokens]
    p_rows = [r for r in p_rows if r["tokens"] <= max_section_tokens]

    ids = list(secs)
    bm = BM25Okapi([words(secs[i]["title"] + " " + secs[i]["text"]) for i in ids])

    queries: list[dict] = []
    for n, r in sorted(refs.items()):
        ctx = " ".join(window(maps, p) for p in r["offsets"][:2])
        title = secs[n]["title"] if n in secs else ""
        queries.append({"kind": "per_clause", "anchor": n, "text": (n + " " + title + " " + ctx).strip()})
    step = 2000
    for off in range(0, len(maps), step):
        seg = re.sub(r"\s+", " ", maps[off:off + step]).strip()
        if len(seg) > 200:
            queries.append({"kind": "maps_section_window", "anchor": "MAPS@%d" % off, "text": seg})

    gset = set(guaranteed) | {r["num"] for r in p_rows}
    pairs: dict[tuple[int, str], None] = {}
    for qi, q in enumerate(queries):
        scores = bm.get_scores(words(q["text"]))
        order = scores.argsort()[::-1]
        taken = 0
        for j in order:
            sid = ids[int(j)]
            if sid in gset:
                continue
            if scores[j] <= 0:
                break
            pairs[(qi, sid)] = None
            taken += 1
            if taken == bm25_k:
                break
    cand_ids = sorted({sid for _, sid in pairs})

    model = TextCrossEncoder(reranker)
    best: dict[str, tuple[float, int]] = {}
    by_query: dict[int, list[str]] = {}
    for qi, sid in pairs:
        by_query.setdefault(qi, []).append(sid)
    t0 = time.time()
    for qi, sids in by_query.items():
        q = queries[qi]["text"][:800]
        docs = [secs[s]["text"][:1200] for s in sids]
        for sid, sc in zip(sids, model.rerank(q, docs, batch_size=32)):
            if sid not in best or sc > best[sid][0]:
                best[sid] = (float(sc), qi)
    rerank_s = time.time() - t0

    ranked = sorted(best.items(), key=lambda kv: -kv[1][0])
    extras, used = [], 0
    for sid, (sc, qi) in ranked:
        t = ntok(secs[sid]["text"])
        if t > max_section_tokens or used + t > extra_budget:
            continue
        extras.append({"num": sid, "source": secs[sid]["src"], "title": secs[sid]["title"],
                       "rerank_score": round(sc, 4), "tokens": t,
                       "best_query_kind": queries[qi]["kind"], "best_query_anchor": queries[qi]["anchor"]})
        used += t
        if len(extras) == top_k:
            break

    g_rows = [{"num": n, "source": secs[n]["src"], "title": secs[n]["title"],
               "tokens": ntok(secs[n]["text"]), "maps_mentions": refs[n]["count"]} for n in guaranteed]
    return {
        "chunking": "clause/section boundary: one chunk per eCFR section heading (N.NNN or N.NNN-N) in FAR and DFARS",
        "pool_sections": {"FAR": sum(1 for s in secs.values() if s["src"] == "FAR"),
                           "DFARS": sum(1 for s in secs.values() if s["src"] == "DFARS")},
        "maps_numeric_refs_distinct": len(refs),
        "maps_refs_resolved_to_far_dfars_section": len(resolved),
        "maps_refs_unresolved": unresolved,
        "maps_refs_unresolved_note": "numbers in MAPS with no eCFR section (class-deviation clause numbers, paragraph-level or non-regulatory numbers); used only as BM25/rerank queries",
        "guaranteed_rule": "every cited 52.x/252.x clause, plus any other cited section whose MAPS mention is preceded by FAR/DFARS/subpart/section/part/clause",
        "guaranteed_count": len(g_rows),
        "guaranteed_tokens": sum(r["tokens"] for r in g_rows),
        "prescription_rule": "the section named in each guaranteed clause's 'As prescribed in ...' line, if <= max_section_tokens",
        "prescription_count": len(p_rows),
        "prescription_tokens": sum(r["tokens"] for r in p_rows),
        "prescriptions_skipped_over_token_cap": p_skipped,
        "candidate_generation": {"bm25": "rank_bm25.BM25Okapi over section title+text", "bm25_top_k_per_query": bm25_k,
                                 "queries_per_clause": sum(1 for q in queries if q["kind"] == "per_clause"),
                                 "queries_maps_windows": sum(1 for q in queries if q["kind"] == "maps_section_window"),
                                 "query_candidate_pairs": len(pairs), "candidate_pool_unique_sections": len(cand_ids)},
        "reranker": {"model": reranker, "library": "fastembed TextCrossEncoder (ONNX, CPU)",
                     "pair_input": "query[:800 chars] x section[:1200 chars] (fits the 512-token window)",
                     "score": "max cross-encoder score over all queries that retrieved the section",
                     "pairs_scored": len(pairs), "seconds": round(rerank_s, 1)},
        "selection": {"top_k": top_k, "extra_token_budget": extra_budget, "max_section_tokens": max_section_tokens,
                      "selected_count": len(extras), "selected_tokens": used},
        "guaranteed": g_rows,
        "prescriptions": p_rows,
        "reranked_selected": extras,
    }


def fair_rag_context(far: str, dfars: str, maps: str, retrieval: dict) -> str:
    secs = {**sections(far, "FAR"), **sections(dfars, "DFARS")}
    chosen = ({r["num"] for r in retrieval["guaranteed"]} | {r["num"] for r in retrieval["prescriptions"]}
              | {r["num"] for r in retrieval["reranked_selected"]})

    def key(n: str):
        a, b = n.split(".")
        b, _, c = b.partition("-")
        return (int(a), int(b), int(c or 0))

    far_txt = "\n\n".join(secs[n]["text"] for n in sorted(chosen, key=key) if secs[n]["src"] == "FAR")
    dfars_txt = "\n\n".join(secs[n]["text"] for n in sorted(chosen, key=key) if secs[n]["src"] == "DFARS")
    pre = ("The FAR and DFARS blocks below are NOT the complete regulations. They contain every FAR/DFARS section "
           "cited in the MAPS solicitation, the prescription section of each cited clause, and %d related sections "
           "selected by BM25 candidate generation and cross-encoder reranking, each split on section boundaries. "
           "The MAPS solicitation block is complete.\n" % len(retrieval["reranked_selected"]))
    return (pre + "<FAR_RETRIEVED_SECTIONS>\n" + far_txt + "\n</FAR_RETRIEVED_SECTIONS>\n<DFARS_RETRIEVED_SECTIONS>\n"
            + dfars_txt + "\n</DFARS_RETRIEVED_SECTIONS>\n<MAPS_SOLICITATION_W15P7T26RA006_AMEND_0013>\n" + maps
            + "\n</MAPS_SOLICITATION_W15P7T26RA006_AMEND_0013>\n\n" + TASK)


def full_context(far: str, dfars: str, maps: str) -> str:
    return ("<FAR_ECFR_TITLE48_CHAPTER1>\n" + far + "\n</FAR_ECFR_TITLE48_CHAPTER1>\n<DFARS_ECFR_TITLE48_CHAPTER2>\n"
            + dfars + "\n</DFARS_ECFR_TITLE48_CHAPTER2>\n<MAPS_SOLICITATION_W15P7T26RA006_AMEND_0013>\n" + maps
            + "\n</MAPS_SOLICITATION_W15P7T26RA006_AMEND_0013>\n\n" + TASK)


# ---------------------------------------------------------------- API

def usage_row(d: dict) -> dict:
    u = d.get("usage") or {}
    return {"prompt_tokens": u.get("prompt_tokens"), "completion_tokens": u.get("completion_tokens"),
            "reasoning_tokens": (u.get("completion_tokens_details") or {}).get("reasoning_tokens"),
            "cached_tokens": (u.get("prompt_tokens_details") or {}).get("cached_tokens"),
            "total_tokens": u.get("total_tokens")}


def stream_call(prompt: str, timeout: int) -> dict:
    key = os.environ["SUBQ_API_KEY"]
    body = {"model": MODEL, "messages": [{"role": "user", "content": prompt}], "temperature": TEMPERATURE,
            "max_tokens": MAX_TOKENS, "reasoning_effort": REASONING_EFFORT, "stream": True, "stream_options": {"include_usage": True}}
    rec: dict = {}
    t = time.time()
    try:
        r = requests.post(URL, headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
                          json=body, timeout=(60, timeout), stream=True)
        rec["http_status"] = r.status_code
        if r.status_code != 200:
            rec["error_body_head"] = r.text[:500]
        else:
            parts, first, last, reasoning = [], None, None, 0
            for line in r.iter_lines(decode_unicode=True):
                if time.time() - t > timeout:
                    rec["exception"] = "wall-clock deadline exceeded"
                    break
                if not line or line.startswith(":") or not line.startswith("data:"):
                    continue
                p = line[5:].strip()
                if p == "[DONE]":
                    break
                try:
                    d = json.loads(p)
                except ValueError:
                    continue
                if "error" in d:
                    rec["error"] = d["error"]
                if d.get("usage"):
                    last = d
                rec["response_id"] = d.get("id", rec.get("response_id"))
                for ch in d.get("choices") or []:
                    dl = ch.get("delta") or {}
                    if dl.get("content"):
                        if first is None:
                            first = time.time() - t
                        parts.append(dl["content"])
                    if dl.get("reasoning") or dl.get("reasoning_content"):
                        reasoning += 1
                    if ch.get("finish_reason"):
                        rec["finish_reason"] = ch["finish_reason"]
            rec["content"] = "".join(parts)
            rec["reasoning_present"] = reasoning > 0
            rec["ttfb_content_s"] = round(first, 2) if first else None
            if last:
                rec["usage"] = usage_row(last)
    except Exception as e:  # network errors are recorded and retried
        rec["exception"] = type(e).__name__ + ": " + str(e)[:300]
    rec["latency_s"] = round(time.time() - t, 2)
    return rec


def parse_json(content: str | None):
    if not content:
        return None
    s = re.sub(r"^\x60\x60\x60(?:json)?\s*", "", content.strip())
    s = re.sub(r"\s*\x60\x60\x60$", "", s)
    try:
        return json.loads(s)
    except ValueError:
        i, j = s.find("{"), s.rfind("}")
        try:
            return json.loads(s[i:j + 1])
        except ValueError:
            return None


def run_arm(args) -> None:
    far, dfars, maps = read(args.far), read(args.dfars), read(args.maps)
    retrieval = None
    if args.arm == "full":
        prompt = full_context(far, dfars, maps)
        desc = "Complete FAR + complete DFARS + complete MAPS Amend 0013"
    else:
        retrieval = json.loads(Path(args.retrieval).read_text())
        prompt = fair_rag_context(far, dfars, maps, retrieval)
        desc = ("Complete MAPS Amend 0013 + every FAR/DFARS section cited in MAPS + their prescription sections + "
                "%d reranked related sections (clause-boundary chunks)" % len(retrieval["reranked_selected"]))
    rec = {"arm": args.arm, "run": args.run, "endpoint": URL, "model": MODEL, "temperature": TEMPERATURE,
           "max_tokens": MAX_TOKENS, "reasoning_effort": REASONING_EFFORT, "stream": True, "context_description": desc, "corpus": LABELS,
           "prompt_chars": len(prompt), "prompt_o200k_tokens_local": ntok(prompt),
           "started_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "attempts": []}
    print("arm=%s run=%d local_tokens=%d" % (args.arm, args.run, rec["prompt_o200k_tokens_local"]), flush=True)
    final = None
    for attempt in range(1, args.max_attempts + 1):
        res = stream_call(prompt, args.timeout)
        analysis = parse_json(res.get("content"))
        rec["attempts"].append({"attempt": attempt, "http_status": res.get("http_status"), "latency_s": res.get("latency_s"),
                                "finish_reason": res.get("finish_reason"), "parsed": analysis is not None,
                                "exception": res.get("exception"), "error": res.get("error"),
                                "error_body_head": res.get("error_body_head")})
        print("  attempt", rec["attempts"][-1], flush=True)
        if res.get("http_status") == 200 and analysis is not None:
            final = res
            final["analysis"] = analysis
            break
        time.sleep(min(300, 30 * attempt))
    if final is None:
        rec["failed"] = True
    else:
        for k in ("http_status", "response_id", "finish_reason", "usage", "latency_s", "ttfb_content_s",
                  "reasoning_present", "content", "analysis"):
            rec[k] = final.get(k)
    if retrieval is not None:
        rec["retrieval"] = {k: v for k, v in retrieval.items() if k not in ("guaranteed", "prescriptions", "reranked_selected")}
        rec["retrieval"]["guaranteed_sections"] = [r["num"] for r in retrieval["guaranteed"]]
        rec["retrieval"]["prescription_sections"] = [r["num"] for r in retrieval["prescriptions"]]
        rec["retrieval"]["reranked_selected"] = retrieval["reranked_selected"]
    out = Path(args.out_dir) / ("%s_maps_run_%d.json" % ("full_context" if args.arm == "full" else "fair_rag", args.run))
    out.write_text(json.dumps(rec, indent=1, ensure_ascii=False))
    print("wrote", out.name, {k: rec.get(k) for k in ("http_status", "latency_s", "usage", "finish_reason")}, flush=True)


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("retrieve", "run"):
        p = sub.add_parser(name)
        p.add_argument("--far", required=True)
        p.add_argument("--dfars", required=True)
        p.add_argument("--maps", required=True)
    r = sub.choices["retrieve"]
    r.add_argument("--out", required=True)
    r.add_argument("--reranker", default="BAAI/bge-reranker-base")
    r.add_argument("--top-k", type=int, default=60)
    r.add_argument("--extra-budget", type=int, default=80000)
    r.add_argument("--bm25-k", type=int, default=8)
    r.add_argument("--max-section-tokens", type=int, default=8000)
    x = sub.choices["run"]
    x.add_argument("--arm", choices=("full", "fair_rag"), required=True)
    x.add_argument("--run", type=int, required=True)
    x.add_argument("--retrieval")
    x.add_argument("--out-dir", required=True)
    x.add_argument("--timeout", type=int, default=1800, help="wall-clock seconds per attempt")
    x.add_argument("--max-attempts", type=int, default=3)
    a = ap.parse_args(argv)
    if a.cmd == "retrieve":
        ret = build_retrieval(read(a.far), read(a.dfars), read(a.maps), a.reranker, a.top_k, a.extra_budget,
                              a.bm25_k, a.max_section_tokens)
        Path(a.out).write_text(json.dumps(ret, indent=1, ensure_ascii=False))
        print(json.dumps({k: ret[k] for k in ("guaranteed_count", "guaranteed_tokens", "candidate_generation",
                                                  "reranker", "selection")}, indent=1))
    else:
        if a.arm == "fair_rag" and not a.retrieval:
            sys.exit("--retrieval is required for --arm fair_rag")
        run_arm(a)


if __name__ == "__main__":
    main()
