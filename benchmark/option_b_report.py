#!/usr/bin/env python3
"""Build benchmark/cached/option_b/summary.json from the Option B cached runs.

Needs the plain-text corpora (not committed): FAR, DFARS, MAPS, the held-out
solicitation, and the planted MAPS copy (regenerate it with planted_gold.py).
The page reads only the summary this script writes.
"""
from __future__ import annotations
import argparse, collections, json, statistics as st, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import maps_scorer as ms
import quote_court as qc
import planted_gold as pg

def load(p):
    return json.loads(Path(p).read_text())

def pooled(rows):
    nn = [r for r in rows if r["any"] != "null"]; k = len(nn)
    r4 = lambda a: round(a / k, 4) if k else None
    return {"quotes": len(rows), "null": len(rows) - k, "null_rate": round((len(rows) - k) / len(rows), 4) if rows else None,
            "declared_strict": r4(sum(r["declared"] == "strict" for r in nn)),
            "declared_lenient": r4(sum(r["declared"] in ("strict", "lenient") for r in nn)),
            "any_strict": r4(sum(r["any"] == "strict" for r in nn)),
            "any_lenient": r4(sum(r["any"] in ("strict", "lenient") for r in nn))}

def court_rows(corpus, files):
    rows = []
    for f in files:
        rows += qc.court(corpus, load(f), Path(f).stem)
    return rows

def arm_metrics(corpus, files):
    per = []
    for f in files:
        rec = load(f)
        res, _ = ms.score_run(corpus, rec)
        c = res["categories"]
        per.append({"prompt_tokens": rec["usage"]["prompt_tokens"], "reasoning_tokens": rec["usage"].get("reasoning_tokens") or 0,
                    "completion_tokens": rec["usage"]["completion_tokens"], "latency_s": rec.get("latency_s"),
                    "true_conflicts": res["true_conflicts"], "notes": res["notes"],
                    "class_deviations": c["class_deviations_non_ecfr"]["findings"], "flowdowns": c["flowdown_matrix"]["findings"],
                    "silent_ibr": c["silent_ibr_traps"]["findings"], "findings": res["totals"]["findings_excluding_notes"],
                    "clause_verification_rate": res["totals"]["clause_verification_rate"]})
    m = {k: round(st.mean(p[k] for p in per), 4) for k in per[0] if per[0][k] is not None}
    return {"n": len(files), "mean": m, "runs": per}

def overlap(corpus, arms):
    """Union / consensus Jaccard and consensus recall by clause number and finding class."""
    sets = {}
    for name, files in arms.items():
        runs = [ms.sets_for(ms.score_run(corpus, load(f))[1]) for f in files]
        sets[name] = runs
    out = {}
    names = list(arms)
    for dim in ("clauses", "classes"):
        d = {}
        for i, a in enumerate(names):
            for b in names[i + 1:]:
                ua = set().union(*[r[dim]["all"] for r in sets[a]]); ub = set().union(*[r[dim]["all"] for r in sets[b]])
                need = lambda runs: 2 if len(runs) >= 3 else 1
                ca = {x for x in ua if sum(x in r[dim]["all"] for r in sets[a]) >= need(sets[a])}
                cb = {x for x in ub if sum(x in r[dim]["all"] for r in sets[b]) >= need(sets[b])}
                d[a + "__vs__" + b] = {"jaccard_union": ms.jac(ua, ub), "jaccard_consensus": ms.jac(ca, cb),
                                       "recall_a_consensus_in_b_union": round(len(ca & ub) / len(ca), 4) if ca else None,
                                       "recall_b_consensus_in_a_union": round(len(cb & ua) / len(cb), 4) if cb else None}
        for a in names:
            rs = sets[a]
            pairs = [ms.jac(rs[i][dim]["all"], rs[j][dim]["all"]) for i in range(len(rs)) for j in range(i + 1, len(rs))]
            d[a + "__stability"] = {"mean_pairwise_jaccard": ms.mean(pairs)}
        out["by_clause_number" if dim == "clauses" else "by_finding_class"] = d
    return out

def main():
    ap = argparse.ArgumentParser()
    for x in ("--far", "--dfars", "--maps", "--heldout", "--planted", "--cached", "--out"):
        ap.add_argument(x, required=True)
    a = ap.parse_args()
    C = Path(a.cached); O = C / "option_b"
    maps_c = ms.Corpus(a.far, a.dfars, a.maps)
    held_c = ms.Corpus(a.far, a.dfars, a.heldout)
    plant_c = ms.Corpus(a.far, a.dfars, a.planted)
    fc = [C / ("full_context_maps_run_%d.json" % i) for i in (1, 2, 3)]
    fr = [C / ("fair_rag_maps_run_%d.json" % i) for i in (1, 2, 3)]
    rep = [O / "x1_repaired" / ("%s_maps_run_%d.json" % (p, i)) for p in ("full_context", "fair_rag") for i in (1, 2, 3)]
    out = {"schema": 1}
    # X1
    rr = load(O / "x1_repair_results.json")
    x1 = {"arms": []}
    for lab, before, after in (("Full Context (n=3)", fc, rep[:3]), ("Fair RAG (n=3)", fr, rep[3:])):
        b = court_rows(maps_c, before); af = court_rows(maps_c, after)
        row = {"label": lab, **pooled(b)}
        pa = pooled(af); row["after_strict"] = pa["any_strict"]; row["after_lenient"] = pa["any_lenient"]
        row["declared_nonstrict"] = sum(1 for r in b if r["any"] != "null" and r["declared"] != "strict")
        row["unplaceable"] = sum(1 for r in b if r["any"] in ("lenient", "no"))
        x1["arms"].append(row)
    for lab, files in (("Original Full Context (legacy n=1)", [C / "full_context_maps_run.json"]),
                       ("Naive BM25 k=20 (legacy n=1)", [C / "rag_baseline_maps_run.json"]),
                       ("Naive BM25 k=100 (legacy n=1)", [C / "rag_baseline_maps_run_k100.json"])):
        x1["arms"].append({"label": lab, **pooled(court_rows(maps_c, files)), "after_strict": None, "after_lenient": None})
    calls = len(rr) + sum(1 for o in rr if o.get("fallback_maps"))
    u = lambda o, k: ((o.get("usage") or {}).get(k) or 0) + (((o.get("first_pass") or {}).get("usage") or {}).get(k) or 0)
    x1["repair"] = {"targets": len(rr), "calls": calls, "prompt_tokens": sum(u(o, "prompt_tokens") for o in rr),
                    "completion_tokens": sum(u(o, "completion_tokens") for o in rr), "reasoning_tokens": sum(u(o, "reasoning_tokens") for o in rr),
                    "max_context_tokens": max(max(o["context_o200k"], (o.get("first_pass") or {}).get("context_o200k", 0)) for o in rr),
                    "strict": sum(o["strict_in_context"] for o in rr), "null": sum(o["new_quote"] is None for o in rr),
                    "not_strict": sum((not o["strict_in_context"]) and o["new_quote"] is not None for o in rr)}
    out["x1"] = x1
    # X2
    nk = {k: [O / "x2" / ("naive_bm25_k%d_v2_run_%d.json" % (k, i)) for i in (1, 2, 3)] for k in (20, 100)}
    arms2 = {"full_context": fc, "fair_rag": fr, "naive_bm25_k20_v2": nk[20], "naive_bm25_k100_v2": nk[100]}
    labels2 = {"full_context": "Full Context", "fair_rag": "Fair RAG", "naive_bm25_k20_v2": "Naive BM25 k=20", "naive_bm25_k100_v2": "Naive BM25 k=100"}
    out["x2"] = {"arms": [{"id": k, "label": labels2[k], **arm_metrics(maps_c, v), "quotes": pooled(court_rows(maps_c, v))} for k, v in arms2.items()],
                 "overlap": overlap(maps_c, arms2),
                 "legacy": [{"label": lab, **arm_metrics(maps_c, [C / f]), "quotes": pooled(court_rows(maps_c, [C / f]))}
                            for lab, f in (("Original Full Context", "full_context_maps_run.json"), ("Naive BM25 k=20", "rag_baseline_maps_run.json"),
                                           ("Naive BM25 k=100", "rag_baseline_maps_run_k100.json"))]}
    for arm in out["x2"]["arms"] + out["x2"]["legacy"]:
        for r in arm["runs"]:
            r.pop("latency_s", None)
    # X3
    hf = [O / "x3" / ("heldout_full_run_%d.json" % i) for i in (1, 2, 3)]
    hr = [O / "x3" / ("heldout_fair_v2_run_%d.json" % i) for i in (1, 2, 3)]
    v2 = load(O / "x3" / "retrieval_v2_heldout.json")
    out["x3"] = {"solicitation": "W912CH-25-R-0097", "manifest": load(O / "x3" / "heldout_manifest.json"),
                 "retrieval_v2": {k: v2[k] for k in ("v1_sections", "v1_reg_tokens", "added_sections", "added_tokens", "by_rule", "ucf_rule_fired", "v2_sections", "v2_reg_tokens")},
                 "arms": [{"id": "full_context", "label": "Full Context", **arm_metrics(held_c, hf), "quotes": pooled(court_rows(held_c, hf))},
                          {"id": "fair_rag_v2", "label": "Fair RAG v2", **arm_metrics(held_c, hr), "quotes": pooled(court_rows(held_c, hr))}],
                 "overlap": overlap(held_c, {"full_context": hf, "fair_rag_v2": hr})}
    # X5
    ok = lambda f: f.exists() and all(c.get("ok") for c in load(f)["calls"][-1:])
    pf = [f for f in (O / "x5" / ("planted_full_run_%d.json" % i) for i in (1, 2, 3)) if ok(f)]
    pr = [f for f in (O / "x5" / ("planted_fair_v2_run_%d.json" % i) for i in (1, 2, 3)) if ok(f)]
    gold = load(O / "x5" / "gold.json")
    sc = {name: pg.score_runs(gold["defects"], [(Path(f).stem, load(f)["analysis"]) for f in files]) for name, files in (("full_context", pf), ("fair_rag_v2", pr))}
    out["x5"] = {"gold_defects": len(gold["defects"]), "types": dict(collections.Counter(d["defect_type"] for d in gold["defects"])),
                 "planted_sha256": gold["planted_sha256"], "input_sha256": gold["input_sha256"],
                 "arms": [{"id": k, "label": "Full Context" if k == "full_context" else "Fair RAG v2", **arm_metrics(plant_c, files),
                           "quotes": pooled(court_rows(plant_c, files)), "gold": sc[k]} for k, files in (("full_context", pf), ("fair_rag_v2", pr))],
                 "defects": [{k: d[k] for k in ("defect_id", "clause_number", "defect_type", "reg_citation", "marker")} for d in gold["defects"]]}
    Path(a.out).write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n")
    print("wrote", a.out)

if __name__ == "__main__":
    main()
