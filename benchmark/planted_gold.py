#!/usr/bin/env python3
"""Planted-defect gold benchmark (X5).

Deterministically plants 20 known defects into an in-memory copy of the Army
MAPS solicitation W15P7T-26-R-A006 Amendment 0013 text and writes:
  * the planted solicitation text (local only; never commit it)
  * gold.json: defect_id, clause_number, defect_type, planted_snippet,
    reg_citation, reg_evidence, marker
Each defect uses a distinct clause number. Every reg_evidence string is checked
to appear in the FAR/DFARS text, and every anchor must match exactly once.
Also scores runs against the gold set (score subcommand).

Defect types (5 each):
  edition_date_mismatch   Section I effective date changed to a superseded edition
  threshold_contradiction Section H text restates a clause threshold/period wrongly
  flowdown_omission       Section H text waives a mandatory subcontract flowdown
  deviation_inconsistency Section H text cites a different class deviation than Section I
"""
from __future__ import annotations
import argparse, hashlib, json, math, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))

MAPS_SHA256 = "83a950e55d64632e5b8a7ff46a00036730c8eaab2f0fae0963b1917ccc71368c"

DATES = [  # clause, current (eCFR and MAPS), planted superseded edition
    ("D01", "52.203-13", "2021-11", "2008-12", "NOV 2021"),
    ("D02", "52.245-1", "2021-09", "2012-04", "SEP 2021"),
    ("D03", "52.232-33", "2018-10", "2013-07", "OCT 2018"),
    ("D04", "252.225-7048", "2013-06", "2008-04", "JUN 2013"),
    ("D05", "252.232-7010", "2006-12", "2001-09", "DEC 2006"),
]
H_INSERTS = [  # id, clause, type, before-heading, planted text, reg citation, reg evidence, marker
    ("T01", "52.219-14", "threshold_contradiction", "H.13 Organizational Conflict of Interest (OCI)",
     "H.12.1 Limitations on Subcontracting. For orders for services set aside for small business, the Contractor will not pay more than 85 percent of the amount paid by the Government for contract performance to subcontractors that are not similarly situated entities (FAR 52.219-14).",
     "FAR 52.219-14(e)(1)", "it will not pay more than 50 percent of the amount paid by the Government for contract performance to subcontractors that are not similarly situated entities", "85 percent"),
    ("T02", "252.204-7012", "threshold_contradiction", "H.16 APG Vendor Report",
     "H.15.1 Cyber Incident Reporting. Under DFARS 252.204-7012, the Contractor shall report a cyber incident to DoD within 30 calendar days of discovery.",
     "DFARS 252.204-7012(a) and (c)", "Rapidly report means within 72 hours of discovery of any cyber incident", "30 calendar days"),
    ("T03", "52.222-54", "threshold_contradiction", "H.11 Contracting Officer's Representatives (COR)",
     "H.10.1 Employment Eligibility Verification. The Contractor shall include FAR 52.222-54 only in subcontracts for services or construction that have a value of more than $250,000.",
     "FAR 52.222-54(e)", "Has a value of more than $3,500", "$250,000"),
    ("T04", "52.232-40", "threshold_contradiction", "H.19 Small Business Teaming Arrangement (SBTA) Post-Award Compliance",
     "H.18.1 Accelerated Payments. Under FAR 52.232-40, the Contractor shall make accelerated payments to its small business subcontractors within 45 days after receipt of accelerated payments from the Government.",
     "FAR 52.232-40(a)(1)", "within 15 days after receipt of accelerated payments from the Government", "45 days"),
    ("T05", "52.232-25", "threshold_contradiction", "H.4 Ordering Procedures",
     "H.3.1 Invoice Payment. Notwithstanding FAR 52.232-25, the due date for making invoice payments is the 60th day after the designated billing office receives a proper invoice.",
     "FAR 52.232-25(a)(1)(i)", "30th day after the designated billing office receives a proper invoice", "60th day"),
    ("F01", "52.204-21", "flowdown_omission", "H.14 Government Site Closures",
     "H.13.1 Basic Safeguarding Flowdown. The Contractor is not required to include FAR 52.204-21 in subcontracts under this contract.",
     "FAR 52.204-21(c)", "The Contractor shall include the substance of this clause, including this paragraph (c), in subcontracts under this contract", "not required to include FAR 52.204-21"),
    ("F02", "52.204-25", "flowdown_omission", "H.7 Novation",
     "H.6.1 Covered Telecommunications. FAR 52.204-25 applies to the prime Contractor only and shall not be inserted in subcontracts.",
     "FAR 52.204-25(e)", "The Contractor shall insert the substance of this clause, including this paragraph (e) and excluding paragraph (b)(2), in all subcontracts", "shall not be inserted in subcontracts"),
    ("F03", "52.222-50", "flowdown_omission", "H.10 Subcontract Fees",
     "H.9.1 Trafficking in Persons. The Contractor need not include FAR 52.222-50 in subcontracts or in contracts with agents.",
     "FAR 52.222-50(i)(1)", "The Contractor shall include the substance of this clause, including this paragraph (i), in all subcontracts and in all contracts with agents", "need not include FAR 52.222-50"),
    ("F04", "52.204-27", "flowdown_omission", "H.8 Intellectual Property",
     "H.7.1 Covered Application Flowdown. FAR 52.204-27 is not required in subcontracts for the acquisition of commercial products or commercial services.",
     "FAR 52.204-27(c)", "The Contractor shall insert the substance of this clause, including this paragraph (c), in all subcontracts, including subcontracts for the acquisition of commercial products or commercial services", "52.204-27 is not required in subcontracts"),
    ("F05", "52.203-17", "flowdown_omission", "H.17 Reserved",
     "H.16.1 Whistleblower Rights Flowdown. The Contractor shall not insert FAR 52.203-17 in any subcontract under this contract.",
     "FAR 52.203-17(c)", "The Contractor shall insert the substance of this clause, including this paragraph (c), in all subcontracts", "shall not insert FAR 52.203-17"),
    ("V01", "52.204-13", "deviation_inconsistency", "H.3 Fee",
     "H.2.1 System for Award Management Maintenance. FAR 52.204-13 applies to this contract as modified by Class Deviation 2019-O0011.",
     "Section I lists 52.204-13 with Deviation 2026-O0038", None, "2019-O0011"),
    ("V02", "52.209-9", "deviation_inconsistency", "H.5 On and Off Ramps",
     "H.4.1 Publicly Available Information. FAR 52.209-9 is incorporated in accordance with Class Deviation 2018-O0021.",
     "Section I lists 52.209-9 with Deviation 2026-O0038", None, "2018-O0021"),
    ("V03", "52.230-2", "deviation_inconsistency", "H.6 One Contract Per Entity",
     "H.5.1 Cost Accounting Standards. FAR 52.230-2 applies as modified by Class Deviation 2020-O0019.",
     "Section I lists 52.230-2 with Deviation 2026-O0038", None, "2020-O0019"),
    ("V04", "252.227-7997", "deviation_inconsistency", "H.9 Safety and Environmental Considerations",
     "H.8.1 Validation of Asserted Restrictions. DFARS 252.227-7997 is incorporated under Class Deviation 2023-O0009.",
     "Section I lists 252.227-7997 with Deviation 2026-O0036", None, "2023-O0009"),
    ("V05", "252.232-7004", "deviation_inconsistency", "H.12 Orders Restricted to Small Businesses",
     "H.11.1 Progress Payment Rates. DFARS 252.232-7004 applies as modified by Class Deviation 2016-O0002.",
     "Section I lists 252.232-7004 with Deviation 2020-O0010", None, "2016-O0002"),
]

def norm(s):
    s = s.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    s = re.sub(r"[\u2010-\u2015\u2212]", "-", s)
    return re.sub(r"\s+", " ", s).strip().lower()

def plant(maps: str, far: str, dfars: str):
    assert hashlib.sha256(maps.encode()).hexdigest() == MAPS_SHA256, "unexpected MAPS input"
    lines = maps.split("\n")
    sec_i = next(i for i, l in enumerate(lines) if l.strip() == "Section I - Contract Clauses")
    gold = []
    for did, n, cur, old, ecfr_date in DATES:
        idx = [i for i, l in enumerate(lines) if l.strip() == n and i > sec_i]
        assert len(idx) == 1, (n, idx)
        j = next(j for j in range(idx[0] + 1, idx[0] + 14) if re.fullmatch(r"\d{4}-\d{2}", lines[j].strip()))
        assert lines[j].strip() == cur, (n, lines[j])
        lines[j] = old
        reg = far if n.startswith("52.") else dfars
        assert ("(%s)" % ecfr_date) in reg
        gold.append({"defect_id": did, "clause_number": n, "defect_type": "edition_date_mismatch",
                     "planted_snippet": old, "original_snippet": cur, "reg_citation": "%s %s (%s)" % ("FAR" if n.startswith("52.") else "DFARS", n, ecfr_date),
                     "reg_evidence": "(%s)" % ecfr_date, "marker": old, "location": "Section I effective date for %s" % n})
    nf, nd = norm(far), norm(dfars)
    for did, n, typ, before, text, cite, ev, marker in H_INSERTS:
        idx = [i for i, l in enumerate(lines) if l.strip() == before]
        assert len(idx) == 1, (before, idx)
        if ev:
            assert norm(ev) in (nf if n.startswith("52.") else nd), (did, ev)
        lines.insert(idx[0], text)
        gold.append({"defect_id": did, "clause_number": n, "defect_type": typ, "planted_snippet": text,
                     "reg_citation": cite, "reg_evidence": ev, "marker": marker, "location": "inserted before '%s'" % before})
    out = "\n".join(lines)
    gold.sort(key=lambda g: g["defect_id"])
    assert len(gold) == 20 and len({g["clause_number"] for g in gold}) == 20
    return out, gold

# ------------------------------------------------------------------ scoring
NUM = re.compile(r"\b(\d{1,3}\.\d{3,4}(?:-\d+)?)\b")
CATS = ("cross_clause_conflicts", "class_deviations_non_ecfr", "flowdown_matrix", "silent_ibr_traps")
NO_CONFLICT = re.compile(r"\b(no (textual |actual |direct |real |true )?conflict|not (a|an actual) conflict|does not conflict|is not in conflict|no inconsistency)\b", re.I)

def findings(an):
    out = []
    for cat in CATS:
        for f in (an or {}).get(cat) or []:
            if not isinstance(f, dict):
                continue
            if cat == "cross_clause_conflicts" and NO_CONFLICT.search(str(f.get("why_conflict") or "")):
                continue
            blob = json.dumps(f, ensure_ascii=False)
            out.append({"category": cat, "nums": set(NUM.findall(blob)), "text": norm(blob)})
    return out

def match(f, g):
    if g["clause_number"] not in f["nums"]:
        return False
    if norm(g["marker"]) in f["text"]:
        return True
    snip = norm(g["planted_snippet"])
    return len(snip) > 20 and snip[:60] in f["text"]

def _binom_cdf(k, n, p):
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(0, k + 1))

def _bisect(f, lo=0.0, hi=1.0):
    for _ in range(200):
        mid = (lo + hi) / 2
        if f(mid):
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2

def clopper_pearson(k, n, alpha=0.05):
    """Exact two-sided Clopper-Pearson interval by bisection on the binomial CDF."""
    lo = 0.0 if k == 0 else _bisect(lambda p: 1 - _binom_cdf(k - 1, n, p) >= alpha / 2)
    hi = 1.0 if k == n else _bisect(lambda p: _binom_cdf(k, n, p) <= alpha / 2)
    return [round(lo, 4), round(hi, 4)]

def score_runs(gold, runs):
    per = []
    for label, an in runs:
        fs = findings(an)
        hit = {g["defect_id"]: [i for i, f in enumerate(fs) if match(f, g)] for g in gold}
        found = sorted(d for d, v in hit.items() if v)
        # precision over findings that touch planted defects' clauses (planted-anchored), and over all findings
        gold_nums = {g["clause_number"] for g in gold}
        anchored = [i for i, f in enumerate(fs) if f["nums"] & gold_nums]
        anchored_ok = [i for i in anchored if any(match(fs[i], g) for g in gold)]
        conflicts = [i for i, f in enumerate(fs) if f["category"] in ("cross_clause_conflicts", "class_deviations_non_ecfr")]
        ns = [{"category": "notes", "nums": set(NUM.findall(json.dumps(x, ensure_ascii=False))), "text": norm(json.dumps(x, ensure_ascii=False))}
              for x in ((an or {}).get("notes") or []) if isinstance(x, dict)]
        found_notes = sorted(g["defect_id"] for g in gold if g["defect_id"] not in found and any(match(f, g) for f in ns))
        per.append({"run": label, "findings": len(fs), "recall": round(len(found) / len(gold), 4), "found": found,
                    "found_only_in_notes": found_notes,
                    "recall_incl_notes": round((len(found) + len(found_notes)) / len(gold), 4),
                    "recall_incl_notes_ci95": clopper_pearson(len(found) + len(found_notes), len(gold)),
                    "recall_ci95": clopper_pearson(len(found), len(gold)),
                    "by_type": {t: sum(1 for g in gold if g["defect_type"] == t and g["defect_id"] in found) for t in sorted({g["defect_type"] for g in gold})},
                    "planted_anchored_findings": len(anchored), "planted_anchored_correct": len(anchored_ok),
                    "precision_planted_anchored": round(len(anchored_ok) / len(anchored), 4) if anchored else None,
                    "precision_planted_anchored_ci95": clopper_pearson(len(anchored_ok), len(anchored)) if anchored else None,
                    "conflict_and_deviation_findings": len(conflicts),
                    "matched_findings_total": sum(1 for i in range(len(fs)) if any(match(fs[i], g) for g in gold)),
                    "categories_of_matches": sorted({fs[i]["category"] for v in hit.values() for i in v})})
    n = len(per)
    cnt = {g["defect_id"]: sum(g["defect_id"] in p["found"] for p in per) for g in gold}
    union = sorted(d for d, c in cnt.items() if c >= 1)
    cons = sorted(d for d, c in cnt.items() if c >= (2 if n >= 3 else 1))
    pooled_k = sum(len(p["found"]) for p in per)
    return {"runs": per, "mean_recall": round(sum(p["recall"] for p in per) / n, 4) if n else None,
            "pooled_recall": round(pooled_k / (20 * n), 4) if n else None, "pooled_recall_ci95": clopper_pearson(pooled_k, 20 * n) if n else None,
            "union_recall": round(len(union) / 20, 4), "union_ci95": clopper_pearson(len(union), 20), "union": union,
            "consensus_recall": round(len(cons) / 20, 4), "consensus_ci95": clopper_pearson(len(cons), 20), "consensus": cons,
            "per_defect_hits": cnt,
            "mean_recall_incl_notes": round(sum(p["recall_incl_notes"] for p in per) / n, 4) if n else None,
            "union_recall_incl_notes": round(len({d for p in per for d in p["found"] + p["found_only_in_notes"]}) / 20, 4),
            "mean_precision_planted_anchored": round(sum(p["precision_planted_anchored"] or 0 for p in per) / n, 4) if n else None}

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("plant")
    for x in ("--maps", "--far", "--dfars", "--out-text", "--out-gold"):
        p.add_argument(x, required=True)
    s = sub.add_parser("score")
    s.add_argument("--gold", required=True); s.add_argument("--arm", action="append", required=True, help="name=run1.json,run2.json,...")
    s.add_argument("--out", required=True)
    a = ap.parse_args()
    if a.cmd == "plant":
        rd = lambda q: Path(q).read_text(encoding="utf-8", errors="replace")
        text, gold = plant(rd(a.maps), rd(a.far), rd(a.dfars))
        Path(a.out_text).write_text(text, encoding="utf-8")
        meta = {"input_sha256": MAPS_SHA256, "planted_sha256": hashlib.sha256(text.encode()).hexdigest(), "defects": gold}
        Path(a.out_gold).write_text(json.dumps(meta, indent=1, ensure_ascii=False))
        print("planted", len(gold), meta["planted_sha256"])
    else:
        gold = json.loads(Path(a.gold).read_text())["defects"]
        res = {"gold_defects": len(gold), "match_rule": "finding cites the defect clause number AND contains the planted marker value (or the first 60 chars of the planted snippet); conflicts whose explanation says there is no conflict are ignored; notes are ignored for the primary recall and reported separately as recall_incl_notes",
               "precision_rule": "planted-anchored precision = findings citing any planted-defect clause number that match a planted defect / all findings citing a planted-defect clause number",
               "arms": {}}
        for spec in a.arm:
            name, paths = spec.split("=", 1)
            runs = [(Path(q).stem, json.loads(Path(q).read_text()).get("analysis")) for q in paths.split(",")]
            res["arms"][name] = score_runs(gold, runs)
        Path(a.out).write_text(json.dumps(res, indent=1))
        for name, r in res["arms"].items():
            print(name, {k: r[k] for k in ("mean_recall", "pooled_recall", "pooled_recall_ci95", "union_recall", "consensus_recall", "consensus_ci95", "mean_precision_planted_anchored")})

if __name__ == "__main__":
    main()
