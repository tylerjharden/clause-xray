#!/usr/bin/env python3
"""X1 step 1b: targeted extractive repair for quotes the deterministic court
could not place verbatim in any source. Each call sees ONLY the cited
clause/section text (<=10K tokens) and must return an exact substring or null.
Every repaired quote is re-verified with a strict normalized substring check."""
from __future__ import annotations
import argparse, json, re, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import maps_rag_harness as h
import maps_scorer as ms
import subq_client as sq

CAP = 10000
PROMPT = """You are verifying a citation in a federal contract compliance analysis. Below is the ONLY source text you may use, followed by a finding whose supporting quote could not be found verbatim in the source.

<SOURCE label="{label}">
{text}
</SOURCE>

<FINDING category="{cat}" field="{field}">
{finding}
</FINDING>

<UNVERIFIED_QUOTE>
{quote}
</UNVERIFIED_QUOTE>

Task: return the shortest contiguous passage, copied character-for-character from SOURCE, that supports the finding (prefer the passage the unverified quote was trying to reproduce). Do not fix typos, do not join non-adjacent text, do not use ellipses, do not add or drop words. If SOURCE contains no passage that supports the finding, return null.

Return ONLY one JSON object: {{"quote": "<exact substring of SOURCE>"}} or {{"quote": null}}"""

def cap(t):
    ids = h.ENC.encode(t, disallowed_special=())
    return t if len(ids) <= CAP else h.ENC.decode(ids[:CAP])

def maps_windows(maps, nums, w=2500):
    spans = []
    for n in nums:
        for m in re.finditer(r"(?<![\d.])" + re.escape(n) + r"(?![\d])", maps):
            spans.append((max(0, m.start() - w), min(len(maps), m.end() + w)))
    spans.sort(); merged = []
    for a, b in spans:
        if merged and a <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], b))
        else:
            merged.append((a, b))
    return "\n[...]\n".join(maps[a:b] for a, b in merged)

def find_finding(an, cat, q):
    for f in an.get(cat) or []:
        if q in json.dumps(f, ensure_ascii=False) or any(v == q for v in f.values()):
            return f
    return {}

def main():
    ap = argparse.ArgumentParser()
    for x in ("--far", "--dfars", "--maps", "--court", "--cached-dir", "--out"):
        ap.add_argument(x, required=True)
    ap.add_argument("--workers", type=int, default=6)
    a = ap.parse_args()
    far, dfars, maps = h.read(a.far), h.read(a.dfars), h.read(a.maps)
    secs = {**h.sections(far, "FAR"), **h.sections(dfars, "DFARS")}
    court = json.loads(Path(a.court).read_text())
    targets = [r for r in court["rows"] if r["run"].startswith(("full_context_maps_run_", "fair_rag_maps_run_"))
               and r["any"] in ("lenient", "no")]
    jobs = []
    for r in targets:
        rec = json.loads((Path(a.cached_dir) / (r["run"] + ".json")).read_text())
        f = find_finding(rec["analysis"], r["category"], r["quote"])
        if r["declared_source"] == "MAPS":
            label, text = "MAPS solicitation W15P7T-26-R-A006 Amend 0013 (windows around the cited clause numbers)", maps_windows(maps, list(dict.fromkeys(r["nums"])))
        else:
            nums = list(dict.fromkeys(r["reg"] or r["nums"]))
            got = [n for n in nums if n in secs]
            label = "%s section(s) %s (eCFR 2026-12-10)" % ("/".join(sorted({secs[n]["src"] for n in got})) or r["declared_source"], ", ".join(got))
            text = "\n\n".join(secs[n]["text"] for n in got)
        text = cap(text)
        fd = {k: v for k, v in f.items() if not (isinstance(v, str) and v == r["quote"])}
        p = PROMPT.format(label=label, text=text, cat=r["category"], field=r["field"],
                          finding=json.dumps(fd, ensure_ascii=False, indent=1), quote=r["quote"])
        jobs.append((r, label, text, p))

    def go(j):
        r, label, text, p = j
        res = sq.call(p, max_tokens=16000, reasoning_effort="high", timeout=900)
        parsed = h.parse_json(res.get("content")) if res.get("ok") else None
        newq = parsed.get("quote") if isinstance(parsed, dict) else None
        ok_src = bool(newq) and ms.norm(newq) in ms.norm(text)
        return {"run": r["run"], "category": r["category"], "index": r["index"], "field": r["field"],
                "declared_source": r["declared_source"], "before_any": r["any"], "nums": r["nums"],
                "context_label": label, "context_o200k": h.ntok(text), "prompt_o200k_local": h.ntok(p),
                "old_quote": r["quote"], "new_quote": newq, "strict_in_context": ok_src,
                "usage": res.get("usage"), "latency_s": res.get("latency_s"), "finish_reason": res.get("finish_reason"),
                "http_ok": res.get("ok"), "attempts": res.get("attempts")}
    with ThreadPoolExecutor(a.workers) as ex:
        out = list(ex.map(go, jobs))
    Path(a.out).write_text(json.dumps(out, indent=1, ensure_ascii=False))
    for o in out:
        print(o["run"][-14:], o["category"][:12], o["field"], o["before_any"], "->", "STRICT" if o["strict_in_context"] else ("NULL" if o["new_quote"] is None else "FAIL"), o["usage"], o["latency_s"])

if __name__ == "__main__":
    main()
