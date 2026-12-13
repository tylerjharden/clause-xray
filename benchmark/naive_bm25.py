#!/usr/bin/env python3
"""Naive BM25 baseline, rebuilt from its published constraints, run under the
same updated prompt (maps_rag_harness.TASK), reasoning_effort="high", and
max_tokens=64000 as the n=3 Full Context and Fair RAG arms.

Constraints kept from the published naive baseline:
  * 4 static category keyword queries (verbatim from the cached k=20 record)
  * ~1,000-token line-aligned chunks (chars/4 estimate) over a pooled FAR+DFARS+MAPS index
  * custom BM25 (k1=1.5, b=0.75), no reranker, no per-clause retrieval
  * k=20 = top 5 per query, k=100 = top 25 per query
  * plus the first 12,000 characters of the MAPS solicitation
The original builder script was not preserved, so chunk boundaries and scores
are not byte-identical to the n=1 legacy runs.
"""
from __future__ import annotations
import argparse, collections, datetime as dt, json, math, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import maps_rag_harness as h
import subq_client as sq

QUERIES = {
 "conflicts": "order of precedence clauses conflict inconsistency solicitation contract schedule 52.215-8 52.214-? deviation supersedes controlling incorporated by reference clause date version conflict",
 "class_deviations": "class deviation DFARS 2026-O0038 2022-O0001 deviation clause prescribed Army DoD deviation replaces clause system for award management maintenance 52.204-7 252.204",
 "flowdown": "subcontracts flowdown include this clause in all subcontracts exceeding threshold simplified acquisition threshold subcontractor flow down paragraph 252.204-7012 52.204-21 252.225-7001 52.222-50",
 "ibr_traps": "incorporated by reference full text clause cybersecurity covered defense information NIST SP 800-171 CMMC 252.204-7021 Section 889 telecommunications 52.204-25 supply chain representation certification",
}
TOK = re.compile(r"[a-z0-9]+(?:[.\-][a-z0-9]+)*")
HEADER_CHARS = 12000

def chunk(srcs: dict, limit: int = 1000):
    out = []
    for s in ("FAR", "DFARS", "MAPS"):
        cur, n = [], 0.0
        for line in srcs[s].split("\n"):
            t = len(line) / 4
            if cur and n + t > limit:
                out.append((s, "\n".join(cur))); cur, n = [], 0.0
            cur.append(line); n += t
        if cur:
            out.append((s, "\n".join(cur)))
    return out

class BM25:
    def __init__(self, docs, k1=1.5, b=0.75):
        self.docs = [TOK.findall(d.lower()) for d in docs]
        self.N = len(self.docs); self.avg = sum(map(len, self.docs)) / self.N
        self.df = collections.Counter(w for d in self.docs for w in set(d))
        self.tf = [collections.Counter(d) for d in self.docs]; self.k1, self.b = k1, b
    def top(self, q, k):
        qs = TOK.findall(q.lower()); sc = []
        for i, tf in enumerate(self.tf):
            L = len(self.docs[i]); s = 0.0
            for w in qs:
                if w in tf:
                    idf = math.log((self.N - self.df[w] + 0.5) / (self.df[w] + 0.5) + 1)
                    s += idf * tf[w] * (self.k1 + 1) / (tf[w] + self.k1 * (1 - self.b + self.b * L / self.avg))
            sc.append(s)
        order = sorted(range(self.N), key=lambda i: -sc[i])[:k]
        return [(i, round(sc[i], 3)) for i in order]

def build(far, dfars, maps, per_query):
    ch = chunk({"FAR": far, "DFARS": dfars, "MAPS": maps})
    bm = BM25([t for _, t in ch])
    picked, meta = [], []
    for qn, q in QUERIES.items():
        for i, s in bm.top(q, per_query):
            meta.append({"query": qn, "chunk": i, "source": ch[i][0], "bm25": s, "o200k": h.ntok(ch[i][1]),
                         "first_line": ch[i][1].split("\n")[0][:120]})
            if i not in picked:
                picked.append(i)
    blocks = "\n\n".join("[chunk %d | %s]\n%s" % (i, ch[i][0], ch[i][1]) for i in picked)
    pre = ("The material below is NOT the complete FAR, DFARS, or MAPS solicitation. It contains %d BM25-retrieved "
           "~1,000-token chunks from a pooled FAR + DFARS + MAPS index (4 category queries, top %d each) and the first "
           "12,000 characters of the MAPS solicitation.\n" % (len(picked), per_query))
    prompt = (pre + "<RETRIEVED_CHUNKS>\n" + blocks + "\n</RETRIEVED_CHUNKS>\n<MAPS_SOLICITATION_HEADER_EXCERPT>\n"
              + maps[:HEADER_CHARS] + "\n</MAPS_SOLICITATION_HEADER_EXCERPT>\n\n" + h.TASK)
    return prompt, {"pool_chunks": len(ch), "per_query": per_query, "unique_chunks": len(picked), "chunks": meta,
                    "queries": QUERIES, "header_chars": HEADER_CHARS}

def main():
    ap = argparse.ArgumentParser()
    for a in ("--far", "--dfars", "--maps", "--out-dir"):
        ap.add_argument(a, required=True)
    ap.add_argument("--k", type=int, choices=(20, 100), required=True)
    ap.add_argument("--run", type=int, required=True)
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    far, dfars, maps = h.read(a.far), h.read(a.dfars), h.read(a.maps)
    prompt, ret = build(far, dfars, maps, a.k // 4)
    rec = {"arm": "naive_bm25_k%d_v2" % a.k, "run": a.run, "model": sq.MODEL, "temperature": 1, "max_tokens": 64000,
           "reasoning_effort": "high", "prompt_version": "updated (maps_rag_harness.TASK)", "prompt_chars": len(prompt),
           "prompt_o200k_tokens_local": h.ntok(prompt), "retrieval": ret,
           "started_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")}
    if a.dry:
        print(json.dumps({k: v for k, v in rec.items() if k != "retrieval"}), ret["pool_chunks"], ret["unique_chunks"]); return
    r = sq.call(prompt, max_tokens=64000, reasoning_effort="high", timeout=1800, max_attempts=3)
    rec.update({k: r.get(k) for k in ("finish_reason", "response_id", "usage", "latency_s", "reasoning_present", "attempts", "request", "content")})
    rec["http_status"] = 200 if r.get("ok") else None
    rec["analysis"] = h.parse_json(r.get("content")) if r.get("ok") else None
    out = Path(a.out_dir) / ("naive_bm25_k%d_v2_run_%d.json" % (a.k, a.run))
    out.write_text(json.dumps(rec, indent=1))
    print("wrote", out, rec["finish_reason"], rec["usage"], rec["latency_s"], "parsed", rec["analysis"] is not None)

if __name__ == "__main__":
    main()
