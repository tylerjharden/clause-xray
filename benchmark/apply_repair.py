#!/usr/bin/env python3
"""Apply X1 repairs: write repaired copies of the run files (originals untouched)."""
import json, copy, sys
from pathlib import Path
C, OUT = sys.argv[1], Path(sys.argv[2]); OUT.mkdir(parents=True, exist_ok=True)
res = json.load(open('x1/repair_results.json'))
by = {}
for o in res: by.setdefault(o['run'], []).append(o)
FIELD_ALIASES = {"maps_quote": "maps_quote", "reg_quote": "reg_quote", "ecfr_quote": "ecfr_quote", "quote": "quote"}
for run in ["full_context_maps_run_%d" % i for i in (1,2,3)] + ["fair_rag_maps_run_%d" % i for i in (1,2,3)]:
    rec = json.load(open(f"{C}/{run}.json")); an = rec["analysis"]; log = []
    for o in by.get(run, []):
        replaced = False
        for f in an.get(o["category"]) or []:
            if f.get(o["field"]) == o["old_quote"]:
                if o["strict_in_context"]:
                    f[o["field"]] = o["new_quote"]; act = "replaced_strict"
                elif o["new_quote"] is None:
                    f[o["field"]] = None; act = "set_null"
                else:
                    act = "kept_original_repair_not_strict"
                replaced = True; log.append({"category": o["category"], "field": o["field"], "action": act}); break
        if not replaced: log.append({"category": o["category"], "field": o["field"], "action": "NOT_FOUND"})
    rec["x1_repair_log"] = log
    (OUT / f"{run}.json").write_text(json.dumps(rec, indent=1, ensure_ascii=False))
    print(run, log)
