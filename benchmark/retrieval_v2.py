#!/usr/bin/env python3
"""Retrieval v2 for Clause X-Ray Fair RAG (generic; no solicitation-specific rules).

Starts from a v1 retrieval (cited sections + prescriptions + reranked) and adds:
  1. Cross-reference walker: FAR/DFARS section numbers referenced inside
     retrieved section text (any reference, not only "As prescribed in"),
     1 hop from the seed set, and a 2nd hop only for sections referenced by
     >= HOP2_MIN_REFS distinct hop-1/seed sections. Per-section token cap.
  2. Subpart siblings: for each prescription section, add the immediately
     preceding and following sections in the same subpart.
  3. FAR/DFARS supplement mirror: DFARS 2PP.x supplements FAR PP.x; for each seed
     section add its counterpart in the other regulation when it exists.
  4. UCF structural rule: if the solicitation contains Section L or Section M
     evaluation text, add the core FAR Part 15 source-selection sections
     (15.101 family, 15.304, 15.305).
Offline only; no model calls.
"""
from __future__ import annotations
import argparse, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import maps_rag_harness as h

HOP2_MIN_REFS = 2
EXTRA_BUDGET = 150000  # extra reg tokens; filled in rule priority order
MAX_SECTION_TOKENS = 8000
UCF_SECTIONS = ("15.101", "15.101-1", "15.101-2", "15.304", "15.305")
UCF_L = re.compile(r"\bSECTION\s+L\b|INSTRUCTIONS,\s+CONDITIONS,?\s+AND\s+NOTICES\s+TO\s+OFFERORS", re.I)
UCF_M = re.compile(r"\bSECTION\s+M\b|EVALUATION\s+FACTORS\s+FOR\s+AWARD", re.I)

def key(n):
    a, b = n.split("."); b, _, c = b.partition("-")
    return (int(a), int(b), int(c or 0))

def subpart(n):
    a, b = n.split("."); b = b.split("-")[0]
    return a + "." + (b[:-2] if len(b) == 4 else b[:-1])

def refs_in(text, secs, self_num):
    out = set()
    for m in h.REF.finditer(text):
        n = m.group(1)
        if n != self_num and n in secs:
            out.add(n)
    return out

def expand(secs, maps, seed, prescriptions):
    seed = set(seed); added = {}
    tok = {n: h.ntok(secs[n]["text"]) for n in secs}
    ok = lambda n: tok[n] <= MAX_SECTION_TOKENS
    # 1. cross-reference walker
    hop1 = {}
    for s in seed:
        for r in refs_in(secs[s]["text"], secs, s):
            if r not in seed and ok(r):
                hop1.setdefault(r, set()).add(s)
    for r, src in hop1.items():
        added[r] = {"rule": "xref_hop1", "from": sorted(src)[:5]}
    cnt = {}
    for s in set(hop1):
        for r in refs_in(secs[s]["text"], secs, s):
            if r not in seed and r not in added and ok(r):
                cnt.setdefault(r, set()).add(s)
    for r, src in cnt.items():
        if len(src) >= HOP2_MIN_REFS:
            added[r] = {"rule": "xref_hop2", "from": sorted(src)[:5]}
    # 2. subpart siblings of prescription sections
    order = sorted(secs, key=key)
    pos = {n: i for i, n in enumerate(order)}
    for p in prescriptions:
        if p not in pos:
            continue
        for j in (pos[p] - 1, pos[p] + 1):
            if 0 <= j < len(order):
                s = order[j]
                if subpart(s) == subpart(p) and s not in seed and s not in added and ok(s):
                    added[s] = {"rule": "prescription_sibling", "from": [p]}
    # 3. supplement mirror
    for s in list(seed):
        a_, rest = s.split(".", 1)
        a_ = int(a_)
        if a_ in (52, 252):
            continue
        m = (str(a_ + 200) if a_ < 100 else str(a_ - 200)) + "." + rest
        if m in secs and m not in seed and m not in added and ok(m):
            added[m] = {"rule": "supplement_mirror", "from": [s]}
    # 4. UCF Section L/M rule
    ucf = bool(UCF_L.search(maps)) and bool(UCF_M.search(maps))
    if ucf:
        for s in UCF_SECTIONS:
            if s in secs and s not in seed:
                added[s] = {"rule": "ucf_section_lm", "from": []}
    for n in added:
        added[n]["tokens"] = tok[n]; added[n]["src"] = secs[n]["src"]
    # budget: priority ucf > sibling > mirror > hop1 (more referrers first) > hop2
    pri = {"ucf_section_lm": 0, "prescription_sibling": 1, "supplement_mirror": 2, "xref_hop1": 3, "xref_hop2": 4}
    nref = {r: len(s) for r, s in hop1.items()}
    ranked = sorted(added, key=lambda n: (pri[added[n]["rule"]], -nref.get(n, 0), added[n]["tokens"]))
    kept, used, dropped = {}, 0, {}
    for n in ranked:
        if used + added[n]["tokens"] <= EXTRA_BUDGET:
            kept[n] = added[n]; used += added[n]["tokens"]
        else:
            dropped[n] = added[n]
    return kept, ucf, dropped

def main():
    ap = argparse.ArgumentParser()
    for x in ("--far", "--dfars", "--maps", "--v1", "--out"):
        ap.add_argument(x, required=True)
    ap.add_argument("--check", default="", help="comma-separated section numbers to report presence for")
    a = ap.parse_args()
    far, dfars, maps = h.read(a.far), h.read(a.dfars), h.read(a.maps)
    secs = {**h.sections(far, "FAR"), **h.sections(dfars, "DFARS")}
    v1 = json.loads(Path(a.v1).read_text())
    g = [r["num"] for r in v1["guaranteed"]]; p = [r["num"] for r in v1["prescriptions"]]; k = [r["num"] for r in v1["reranked_selected"]]
    seed = [n for n in dict.fromkeys(g + p + k) if n in secs]
    added, ucf, dropped = expand(secs, maps, seed, p)
    v1_tok = sum(h.ntok(secs[n]["text"]) for n in seed)
    by_rule = {}
    for n, d in added.items():
        b = by_rule.setdefault(d["rule"], {"count": 0, "tokens": 0}); b["count"] += 1; b["tokens"] += d["tokens"]
    chosen = set(seed) | set(added)
    far_txt = "\n\n".join(secs[n]["text"] for n in sorted(chosen, key=key) if secs[n]["src"] == "FAR")
    dfars_txt = "\n\n".join(secs[n]["text"] for n in sorted(chosen, key=key) if secs[n]["src"] == "DFARS")
    ctx = ("<FAR_RETRIEVED_SECTIONS>\n" + far_txt + "\n</FAR_RETRIEVED_SECTIONS>\n<DFARS_RETRIEVED_SECTIONS>\n" + dfars_txt
           + "\n</DFARS_RETRIEVED_SECTIONS>\n<MAPS>\n" + maps + "\n</MAPS>\n\n" + h.TASK)
    checks = {c: ("v1" if c in seed else (added[c]["rule"] if c in added else ("over_budget:" + dropped[c]["rule"] if c in dropped else "absent"))) for c in a.check.split(",") if c}
    out = {"v1_sections": len(seed), "v1_reg_tokens": v1_tok, "added_sections": len(added), "added_tokens": sum(d["tokens"] for d in added.values()),
           "by_rule": by_rule, "extra_budget": EXTRA_BUDGET, "dropped_over_budget": len(dropped), "dropped_tokens": sum(d["tokens"] for d in dropped.values()), "ucf_rule_fired": ucf, "v2_sections": len(chosen),
           "v2_reg_tokens": v1_tok + sum(d["tokens"] for d in added.values()), "v2_prompt_o200k_local_est": h.ntok(ctx),
           "checks": checks, "added": dict(sorted(added.items(), key=lambda x: key(x[0])))}
    Path(a.out).write_text(json.dumps(out, indent=1))
    print(json.dumps({k: v for k, v in out.items() if k != "added"}, indent=1))
    for c in checks:
        if c in added: print(c, added[c])

if __name__ == "__main__":
    main()
