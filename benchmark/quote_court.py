#!/usr/bin/env python3
"""Deterministic quote court.

Scores every quote in a Clause X-Ray MAPS run against FAR + DFARS + MAPS text.
Two views per quote:
  declared  - the source the model named (scorer semantics, unchanged)
  any       - source resolved by substring search over all three corpora
Statuses: strict (normalized substring), lenient (alnum-only substring or every
ellipsis segment found), no, null. Notes are excluded like the scorer does.
No model calls.
"""
from __future__ import annotations
import argparse, collections, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import maps_scorer as ms

def any_source(c, q):
    if q is None or not str(q).strip():
        return "null", None
    q = str(q); nq, lq = ms.norm(q), ms.lenient(q)
    for s in ("MAPS", "FAR", "DFARS"):
        if nq in c.n[s]:
            return "strict", s
    for s in ("MAPS", "FAR", "DFARS"):
        if lq and lq in c.l[s]:
            return "lenient", s
    segs = [x.strip() for x in re.split(r"\[?\s*(?:\.\.\.|\u2026)\s*\]?", q)]
    segs = [x for x in segs if len(x.split()) >= 3]
    if segs and (len(segs) > 1 or segs[0] != q.strip()):
        if all(any(ms.norm(g) in c.n[s] or ms.lenient(g) in c.l[s] for s in c.raw) for g in segs):
            return "lenient", "segments"
    return "no", None

def court(c, rec, run_label):
    ex = ms.extract(rec.get("analysis") or {})
    rows = []
    for cat in ms.CATS:
        for i, it in enumerate(ex[cat]):
            for field, q, src in it["quotes"]:
                d = c.quote(q, src)
                a, where = any_source(c, q)
                rows.append({"run": run_label, "category": cat, "index": i, "field": field,
                             "declared_source": src, "declared": "lenient" if d in ("lenient", "segments") else d,
                             "declared_raw": d, "any": a, "found_in": where, "nums": it["nums"], "reg": it.get("reg", []),
                             "quote": q})
    return rows

def summarize(rows):
    n = len(rows); nn = [r for r in rows if r["any"] != "null"]
    k = len(nn)
    dc = collections.Counter(r["declared"] for r in nn)
    ac = collections.Counter(r["any"] for r in nn)
    return {"quotes_total": n, "null": n - k, "null_rate": round((n - k) / n, 4) if n else None, "nonnull": k,
            "declared_strict": round(dc["strict"] / k, 4) if k else None,
            "declared_lenient": round((dc["strict"] + dc["lenient"]) / k, 4) if k else None,
            "any_strict": round(ac["strict"] / k, 4) if k else None,
            "any_lenient": round((ac["strict"] + ac["lenient"]) / k, 4) if k else None,
            "declared_counts": dict(dc), "any_counts": dict(ac),
            "declared_nonstrict_nonnull": k - dc["strict"], "any_nonstrict_nonnull": k - ac["strict"]}

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--far", required=True); ap.add_argument("--dfars", required=True); ap.add_argument("--maps", required=True)
    ap.add_argument("--run", action="append", required=True, help="label=path")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    c = ms.Corpus(a.far, a.dfars, a.maps)
    out = {"runs": {}, "rows": []}
    for spec in a.run:
        lab, p = spec.split("=", 1)
        rows = court(c, json.loads(Path(p).read_text()), lab)
        out["runs"][lab] = summarize(rows); out["rows"] += rows
    Path(a.out).write_text(json.dumps(out, indent=1))
    for lab, s in out["runs"].items():
        print(lab, json.dumps({k: v for k, v in s.items() if k not in ("declared_counts", "any_counts")}))

if __name__ == "__main__":
    main()
