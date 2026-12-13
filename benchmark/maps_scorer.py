#!/usr/bin/env python3
"""Score MAPS benchmark runs for Clause X-Ray.

Checks every finding in each run against the on-disk corpus and compares arms.

  * Clause numbers: verified if the number is a section heading in the FAR or
    DFARS eCFR text, or appears anywhere in the MAPS solicitation text.
  * Quotes: 'strict' = substring after unicode/quote/dash normalization,
    whitespace collapse and lowercasing; 'lenient' = substring after dropping
    every non-alphanumeric character (PDF line-break/hyphen artifacts);
    'segments' = quote split on ellipses with every >=3-word segment found;
    'wrong_source' = found only in a different corpus than declared;
    'no' = not found anywhere.
  * Conflicts vs notes: an entry in cross_clause_conflicts whose explanation
    says there is no conflict (e.g. "No textual conflict") is moved to notes,
    together with anything the model put in its own "notes" array.
  * Overlap between runs and arms is reported two ways: by normalized clause
    number, and by finding class = (category, regulation part), where FAR
    52.2PP-x / DFARS 252.2PP-x / 2PP.x / PP.x all map to part PP so that the
    same issue is credited even when the anchor clause differs.

Usage:
  python maps_scorer.py --far FAR.txt --dfars DFARS.txt --maps MAPS.txt \
      --arm full_context=run1.json,run2.json,run3.json \
      --arm fair_rag=run1.json,run2.json,run3.json \
      --arm original_full_context=full_context_maps_run.json \
      --arm naive_bm25_k20=rag_baseline_maps_run.json \
      --arm naive_bm25_k100=rag_baseline_maps_run_k100.json \
      --out comparison_summary.json
"""
from __future__ import annotations

import argparse
import collections
import itertools
import json
import re
import statistics
import unicodedata
from pathlib import Path

LABELS = {"FAR": "FAR (eCFR 2026-12-10)", "DFARS": "DFARS (eCFR 2026-12-10)", "MAPS": "W15P7T-26-R-A006 Amend 0013"}
CATS = ("cross_clause_conflicts", "class_deviations_non_ecfr", "flowdown_matrix", "silent_ibr_traps")
NUM = re.compile(r"\b(\d{1,3}\.\d{3,4}(?:-\d+)?)\b")
NO_CONFLICT = re.compile(
    r"\b(no (textual |actual |direct |real |true )?conflict|not (a|an actual) conflict|does not conflict|"
    r"is not in conflict|no inconsistency|consistent with the (ecfr|far|dfars|baseline))\b", re.I)

NAIVE_BM25_CONSTRAINTS = [
    "4 static category keyword queries (conflicts, class deviations, flowdown, IBR traps)",
    "solicitation supplied only as a 12,000-character header slice (Section L starts near char 299,000 and Section M near char 424,000, so neither was in context)",
    "~1,000-token fixed line-aligned chunks over a pooled FAR+DFARS+MAPS index (2,709 chunks), not clause boundaries",
    "custom BM25 (k1=1.5, b=0.75), no reranker, no per-clause retrieval",
    "k=20 is top-5 per query; k=100 is top-25 per query (k=20 is a prefix of k=100)",
    "n=1 run per k; max_tokens 32000",
]


def fix(s: str) -> str:
    if "\u00e2\u0080" in s or "\u00c3" in s or "\u00c2" in s:
        try:
            s = s.encode("latin-1", errors="ignore").decode("utf-8", errors="ignore")
        except Exception:
            pass
    return s


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKC", fix(s))
    s = s.replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"[\u2010-\u2015\u2212]", "-", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def lenient(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", norm(s))


class Corpus:
    def __init__(self, far: str, dfars: str, maps: str):
        rd = lambda p: Path(p).read_text(encoding="utf-8", errors="replace")
        self.raw = {"FAR": rd(far), "DFARS": rd(dfars), "MAPS": rd(maps)}
        self.n = {k: norm(v) for k, v in self.raw.items()}
        self.l = {k: lenient(v) for k, v in self.raw.items()}
        self.heads = set()
        for k in ("FAR", "DFARS"):
            self.heads |= set(re.findall(r"^(\d{1,3}\.\d{3,4}(?:-\d+)?)\s", self.raw[k], re.M))
        self.maps_nums = set(NUM.findall(self.raw["MAPS"]))

    def clause_ok(self, n: str) -> bool:
        return n in self.heads or n in self.maps_nums

    def quote(self, q, src: str) -> str:
        if q is None or not str(q).strip():
            return "null"
        q = str(q)
        srcs = [src] if src in self.raw else (["FAR", "DFARS"] if src == "ECFR" else ["FAR", "DFARS", "MAPS"])
        nq, lq = norm(q), lenient(q)
        if any(nq in self.n[s] for s in srcs):
            return "strict"
        if lq and any(lq in self.l[s] for s in srcs):
            return "lenient"
        segs = [x.strip() for x in re.split(r"\[?\s*(?:\.\.\.|\u2026)\s*\]?", q)]
        segs = [x for x in segs if len(x.split()) >= 3]
        if segs and (len(segs) > 1 or segs[0] != q.strip()):
            if all(any(norm(g) in self.n[s] or lenient(g) in self.l[s] for s in srcs) for g in segs):
                return "segments"
        if any(nq in self.n[s] or (lq and lq in self.l[s]) for s in self.raw):
            return "wrong_source"
        return "no"


def nums(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, list):
        return [n for x in v for n in nums(x)]
    return NUM.findall(str(v))


def part_of(n: str) -> str:
    a, b = n.split(".")
    a = int(a)
    if a in (52, 252):
        p = int(b.split("-")[0]) - 200
    elif a >= 200:
        p = a - 200
    else:
        p = a
    return "part_%d" % p


def regsrc(x) -> str:
    return x if x in ("FAR", "DFARS") else "ECFR"


def extract(a: dict) -> dict:
    out = {c: [] for c in CATS}
    out["notes"] = []
    for f in a.get("cross_clause_conflicts") or []:
        item = {"nums": nums(f.get("maps_clauses")) + nums(f.get("reg_clause")), "reg": nums(f.get("reg_clause")),
                "maps": nums(f.get("maps_clauses")), "id": f.get("id"),
                "quotes": [("maps_quote", f.get("maps_quote"), "MAPS"),
                           ("reg_quote", f.get("reg_quote"), regsrc(f.get("reg_source")))],
                "text": " ".join(str(f.get(k) or "") for k in ("why_conflict", "resolution_precedence"))}
        if NO_CONFLICT.search(str(f.get("why_conflict") or "")):
            item["note_origin"] = "conflicts_array_states_no_conflict"
            out["notes"].append(item)
        else:
            out["cross_clause_conflicts"].append(item)
    for f in a.get("notes") or []:
        out["notes"].append({"nums": nums(f.get("clauses")), "reg": nums(f.get("clauses")), "maps": [], "id": f.get("id"),
                             "quotes": [], "text": str(f.get("observation") or ""), "note_origin": "model_notes_array"})
    for f in a.get("class_deviations_non_ecfr") or []:
        out["class_deviations_non_ecfr"].append({
            "nums": nums(f.get("maps_clause")) + nums(f.get("baseline_ecfr_clause")), "maps": nums(f.get("maps_clause")),
            "reg": nums(f.get("baseline_ecfr_clause")),
            "quotes": [("maps_quote", f.get("maps_quote"), "MAPS"), ("ecfr_quote", f.get("ecfr_quote"), "ECFR")]})
    for cat in ("flowdown_matrix", "silent_ibr_traps"):
        for f in a.get(cat) or []:
            src = f.get("source") if f.get("source") in ("FAR", "DFARS", "MAPS") else "ANY"
            out[cat].append({"nums": nums(f.get("clause")), "maps": [], "reg": nums(f.get("clause")),
                             "quotes": [("quote", f.get("quote"), src)]})
    return out


def rate(a: int, b: int):
    return round(a / b, 4) if b else None


def score_run(corpus: Corpus, rec: dict) -> tuple[dict, dict]:
    ex = extract(rec.get("analysis") or {})
    res = {"http_status": rec.get("http_status"), "finish_reason": rec.get("finish_reason"), "usage": rec.get("usage"),
           "latency_s": rec.get("latency_s"), "categories": {}}
    tot = collections.Counter()
    qtot = collections.Counter()
    for cat in CATS:
        cn = cv = 0
        cq = collections.Counter()
        for it in ex[cat]:
            for n in it["nums"]:
                cn += 1
                cv += corpus.clause_ok(n)
            for _, q, src in it["quotes"]:
                cq[corpus.quote(q, src)] += 1
        qn = sum(v for k, v in cq.items() if k != "null")
        res["categories"][cat] = {
            "findings": len(ex[cat]), "clause_numbers_cited": cn, "clause_numbers_verified": cv,
            "quotes_nonnull": qn, "quote_status_counts": dict(cq),
            "quote_match_rate_strict": rate(cq["strict"], qn),
            "quote_match_rate_lenient": rate(cq["strict"] + cq["lenient"] + cq["segments"], qn)}
        tot["findings"] += len(ex[cat]); tot["cn"] += cn; tot["cv"] += cv
        qtot.update(cq)
    qn = sum(v for k, v in qtot.items() if k != "null")
    res["true_conflicts"] = len(ex["cross_clause_conflicts"])
    res["notes"] = len(ex["notes"])
    res["notes_detail"] = [{"id": n.get("id"), "clauses": sorted(set(n["nums"])), "origin": n["note_origin"],
                            "text_head": n["text"][:200]} for n in ex["notes"]]
    res["totals"] = {
        "findings_excluding_notes": tot["findings"], "clause_numbers_cited": tot["cn"],
        "clause_numbers_verified": tot["cv"], "clause_verification_rate": rate(tot["cv"], tot["cn"]),
        "quotes_nonnull": qn, "quote_status_counts": dict(qtot),
        "quote_match_rate_strict": rate(qtot["strict"], qn),
        "quote_match_rate_lenient": rate(qtot["strict"] + qtot["lenient"] + qtot["segments"], qn)}
    return res, ex


def sets_for(ex: dict) -> dict:
    s = {"clauses": {}, "classes": {}}
    allc, allk = set(), set()
    for cat in CATS:
        c = {n for it in ex[cat] for n in it["nums"]}
        k = set()
        for it in ex[cat]:
            parts = {part_of(n) for n in it["nums"]} or {"unanchored"}
            k |= {cat + ":" + p for p in parts}
        s["clauses"][cat], s["classes"][cat] = c, k
        allc |= c; allk |= k
    s["clauses"]["all"], s["classes"]["all"] = allc, allk
    return s


def jac(a: set, b: set):
    return round(len(a & b) / len(a | b), 4) if (a | b) else None


def mean(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.mean(xs), 4) if xs else None


def agg(vals):
    vals = [v for v in vals if v is not None]
    if not vals:
        return None
    return {"mean": round(statistics.mean(vals), 4), "min": min(vals), "max": max(vals), "n": len(vals)}


def arm_sets(run_sets: list[dict], kind: str, cat: str) -> dict:
    ss = [r[kind][cat] for r in run_sets]
    cnt = collections.Counter(x for s in ss for x in s)
    need = 2 if len(ss) >= 3 else 1
    return {"union": set(cnt), "consensus": {x for x, c in cnt.items() if c >= need}, "runs": ss}


def overlap_block(arms: dict[str, list[dict]], kind: str) -> dict:
    out = {"within_arm_stability_mean_pairwise_jaccard": {}, "cross_arm": {}, "set_sizes": {}}
    keys = list(CATS) + ["all"]
    for arm, rs in arms.items():
        out["within_arm_stability_mean_pairwise_jaccard"][arm] = {
            c: (mean([jac(a[kind][c], b[kind][c]) for a, b in itertools.combinations(rs, 2)]) if len(rs) > 1 else None)
            for c in keys}
        out["set_sizes"][arm] = {c: {"per_run": [len(r[kind][c]) for r in rs],
                                     "union": len(arm_sets(rs, kind, c)["union"]),
                                     "consensus": len(arm_sets(rs, kind, c)["consensus"])} for c in keys}
    for a, b in itertools.permutations(arms, 2):
        if a > b:
            continue
        row = {}
        for c in keys:
            A, B = arm_sets(arms[a], kind, c), arm_sets(arms[b], kind, c)
            row[c] = {
                "jaccard_union": jac(A["union"], B["union"]),
                "jaccard_consensus": jac(A["consensus"], B["consensus"]),
                "mean_pairwise_run_jaccard": mean([jac(x, y) for x in A["runs"] for y in B["runs"]]),
                "recall_of_%s_consensus_by_%s_union" % (a, b): rate(len(A["consensus"] & B["union"]), len(A["consensus"])),
                "recall_of_%s_consensus_by_%s_union" % (b, a): rate(len(B["consensus"] & A["union"]), len(B["consensus"])),
                "only_%s_consensus" % a: sorted(A["consensus"] - B["union"])[:40],
                "only_%s_consensus" % b: sorted(B["consensus"] - A["union"])[:40],
            }
        out["cross_arm"]["%s__vs__%s" % (a, b)] = row
    return out


def conflict_crosswalk(arms_ex: dict[str, list[dict]], a: str, b: str) -> list[dict]:
    """For each conflict in arm a (any run), does arm b have a conflict on the same clause / same part?"""
    rows = []
    bconf = [it for ex in arms_ex[b] for it in ex["cross_clause_conflicts"]]
    bn = {n for it in bconf for n in it["nums"]}
    bp = {part_of(n) for n in bn}
    seen = set()
    for ri, ex in enumerate(arms_ex[a], 1):
        for it in ex["cross_clause_conflicts"]:
            key = (tuple(sorted(set(it["reg"]))), tuple(sorted(set(it["maps"]))))
            if key in seen:
                continue
            seen.add(key)
            ps = {part_of(n) for n in it["nums"]}
            rows.append({"run": ri, "id": it.get("id"), "reg_clause": sorted(set(it["reg"])), "maps_clauses": sorted(set(it["maps"])),
                         "found_by_%s_same_clause" % b: bool(set(it["nums"]) & bn),
                         "found_by_%s_same_part" % b: bool(ps & bp), "why_head": it["text"][:180]})
    return rows


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--far", required=True)
    ap.add_argument("--dfars", required=True)
    ap.add_argument("--maps", required=True)
    ap.add_argument("--arm", action="append", required=True, help="name=file1.json[,file2.json,...]")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    corpus = Corpus(a.far, a.dfars, a.maps)

    runs, arms_ex, arms_sets, meta = {}, {}, {}, {}
    for spec in a.arm:
        name, files = spec.split("=", 1)
        arms_ex[name], arms_sets[name], runs[name], meta[name] = [], [], [], []
        for i, f in enumerate(files.split(","), 1):
            rec = json.loads(Path(f).read_text())
            res, ex = score_run(corpus, rec)
            res["run"] = "%s_%d" % (name, i)
            res["file"] = Path(f).name
            res["prompt_o200k_tokens_local"] = rec.get("prompt_o200k_tokens_local")
            runs[name].append(res)
            arms_ex[name].append(ex)
            arms_sets[name].append(sets_for(ex))
            meta[name].append(rec.get("retrieval"))

    def u(r, k):
        return (r.get("usage") or {}).get(k)

    aggregates = {}
    for name, rs in runs.items():
        aggregates[name] = {
            "n_runs": len(rs),
            "prompt_tokens": agg([u(r, "prompt_tokens") for r in rs]),
            "completion_tokens": agg([u(r, "completion_tokens") for r in rs]),
            "reasoning_tokens": agg([u(r, "reasoning_tokens") for r in rs]),
            "latency_s": agg([r["latency_s"] for r in rs]),
            "true_conflicts": agg([r["true_conflicts"] for r in rs]),
            "notes": agg([r["notes"] for r in rs]),
            "class_deviations": agg([r["categories"]["class_deviations_non_ecfr"]["findings"] for r in rs]),
            "flowdowns": agg([r["categories"]["flowdown_matrix"]["findings"] for r in rs]),
            "silent_ibr_traps": agg([r["categories"]["silent_ibr_traps"]["findings"] for r in rs]),
            "findings_excluding_notes": agg([r["totals"]["findings_excluding_notes"] for r in rs]),
            "clause_verification_rate": agg([r["totals"]["clause_verification_rate"] for r in rs]),
            "quote_match_rate_strict": agg([r["totals"]["quote_match_rate_strict"] for r in rs]),
            "quote_match_rate_lenient": agg([r["totals"]["quote_match_rate_lenient"] for r in rs]),
            "conflict_quote_match_rate_strict": agg([r["categories"]["cross_clause_conflicts"]["quote_match_rate_strict"] for r in rs]),
        }

    crosswalks = {}
    names = list(runs)
    for x, y in itertools.permutations(names, 2):
        if x in ("full_context", "fair_rag") and y in ("full_context", "fair_rag", "naive_bm25_k100"):
            crosswalks["%s_conflicts_vs_%s" % (x, y)] = conflict_crosswalk(arms_ex, x, y)

    retrieval = next((m for m in meta.get("fair_rag", []) if m), None)
    if retrieval:
        retrieval = {k: v for k, v in retrieval.items() if k not in ("guaranteed_sections", "prescription_sections", "reranked_selected")}

    summary = {
        "corpus": LABELS,
        "model": "subq-savant-1.4",
        "method": {
            "clause_number_verification": "verified if the number is a section heading in the FAR or DFARS eCFR text, or appears anywhere in the MAPS text; numbers parsed with \\d{1,3}\\.\\d{3,4}(-\\d+)? so paragraph suffixes like (c)(3) are dropped.",
            "quote_verification": "strict = substring after unicode/quote/dash normalization, whitespace collapse, lowercasing; lenient = strict OR substring after removing all non-alphanumerics OR every ellipsis-separated segment found. Rates exclude null quotes.",
            "notes_vs_conflicts": "entries in cross_clause_conflicts whose why_conflict matches %s are counted as notes, plus anything in the model's own notes array. Totals and quote rates exclude notes." % NO_CONFLICT.pattern,
            "finding_class": "category + regulation part, e.g. cross_clause_conflicts:part_19 for 52.219-14, 19.505 or 252.219-7003. Findings with no clause number count as category:unanchored.",
            "consensus": "items present in >=2 of 3 runs for n=3 arms; the single run for n=1 arms.",
        },
        "arms": {
            "full_context": "complete FAR + complete DFARS + complete MAPS; n=3; prompt includes the notes array and the no-non-conflicts rule",
            "fair_rag": "complete MAPS + every cited FAR/DFARS section + their prescription sections + cross-encoder-reranked related sections, clause-boundary chunks; n=3; same prompt as full_context",
            "original_full_context": "the original published full-context run (n=1, prompt without the notes array, max_tokens 32000)",
            "naive_bm25_k20": "naive BM25 baseline, k=20",
            "naive_bm25_k100": "naive BM25 baseline, k=100",
        },
        "naive_bm25_baseline_constraints": NAIVE_BM25_CONSTRAINTS,
        "fair_rag_retrieval": retrieval,
        "aggregates": aggregates,
        "overlap_by_clause_number": overlap_block(arms_sets, "clauses"),
        "overlap_by_finding_class": overlap_block(arms_sets, "classes"),
        "conflict_crosswalks": crosswalks,
        "runs": runs,
    }
    Path(a.out).write_text(json.dumps(summary, indent=1, ensure_ascii=False))
    for name, g in aggregates.items():
        print(name, json.dumps({k: (v["mean"] if isinstance(v, dict) else v) for k, v in g.items()}))


if __name__ == "__main__":
    main()
