# Clause X-Ray

Live demo: https://clause-xray.tylerjharden.dev

Clause X-Ray reads a federal solicitation against FAR and DFARS text in one pass. It records cross-clause conflicts, class deviations, subcontractor flowdowns, and incorporated-by-reference duties that the clause title does not state.

The planning window is 4,000,000 tokens: FAR 1,400,000, DFARS 700,000, solicitation 105,000, headroom 1,795,000. Those integers are a budget, not a measurement of Title 48. The measured counts in this repository are the bundled clause store and the constructed exhibit.

A live call uses [SubQ Savant 1.4](https://api.subq.ai/v1) (`subq-savant-1.4`, temperature 1, reasoning effort `high`). The key is `SUBQ_API_KEY` for the CLI and a browser field for the web app. Neither path writes the key to disk or to the page.

## What is checked

The local engine applies `data/rules.json` to clause text fetched from eCFR Title 48 on 2026-11-19.

- Commercial terms in FAR 52.212-4 sit next to noncommercial technical-data rights in DFARS 252.227-7013. The three data-rights clauses 252.227-7013, 252.227-7014, and 252.227-7015 govern different items.
- FAR 52.204-21 basic safeguarding, DFARS 252.204-7012 (NIST SP 800-171 and a 72-hour report), and DFARS 252.204-7021 (CMMC status and an annual affirmation) are separate duties.
- FAR 25.1101 prescribes 52.225-1 or 52.225-5. Citing both delivery clauses puts those prescriptions in one solicitation.
- Flowdowns keep the prescription, the trigger, and a dollar threshold when the clause states one. FAR 3.1004(a) on this eCFR date uses $7.5 million.
- Silent incorporated-by-reference findings fire only when the solicitation has the clause number and does not already contain the duty sentence.
- A number marked `(CLASS DEVIATION ...)` is a class deviation. If that number is absent from the loaded baseline, the finding says so. An unmarked number that is also absent from the baseline is reported as unmarked. The engine does not emit a "missing clause" finding.

The MAPS file in this repository is a constructed exhibit for solicitation number W15P7T-26-R-A006, amendment 0013. It is not the official PDF on SAM.gov. Two citations exist only in the exhibit: `252.299-9001` marked `EXHIBIT-DEV-001`, and unmarked `52.299-99`. Email addresses that appear in the source XML are stored as `[address omitted]`. Quotes are checked against that store.

## Layout

```mermaid
flowchart LR
  ecfr[eCFR Title 48 XML] --> index[clause-xray index]
  index --> store[Clause store and section index]
  exhibit[Solicitation text] --> build[clause-xray build]
  store --> build
  build --> analysis[analysis.json]
  analysis --> web[Next.js]
  web --> local[Local engine on an upload]
  web --> live[Savant 1.4 when a key is supplied]
```

`benchmark/` also runs the local rule engine twice on the constructed exhibit. Full context can see every incorporated clause. Top-k BM25 can see only the retrieved sections. The retrieval document for a section is its number, title, and the first 400 characters. Primary k is 8.

The Army MAPS comparison is separate. `benchmark/cached/` holds the Savant 1.4 completions for W15P7T-26-R-A006 amendment 0013 for five arms: Full Context (n=3), Fair RAG with a cross-encoder reranker (n=3), the original Full Context call (n=1), and two naive BM25 baseline calls (k=20 and k=100, n=1 each). `benchmark/maps_rag_harness.py` builds the Fair RAG context and makes the calls, `benchmark/maps_scorer.py` checks every finding and writes `comparison_summary.json`, and `clause-xray benchmark-view` writes `data/maps-live-benchmark.json` from those files. `benchmark/cached/savant-1.4.sample.json` is only a schema sample.

## Reproduce

The versioner XML endpoint requires gzip.

```bash
python -m venv .venv
. .venv/bin/activate
pip install -e ".[dev]"
clause-xray fetch --date 2026-11-19 --part 52 --out /tmp/part52.xml
clause-xray fetch --date 2026-11-19 --part 252 --out /tmp/part252.xml
clause-xray fetch --date 2026-11-19 --section 3.1004 --out /tmp/s3.xml
clause-xray fetch --date 2026-11-19 --section 25.1101 --out /tmp/s25.xml
clause-xray index --xml /tmp/part52.xml --xml /tmp/part252.xml --xml /tmp/s3.xml --xml /tmp/s25.xml
clause-xray build
clause-xray benchmark-view
pytest
```

`clause-xray tokens path/to/file.pdf` counts tokens with `o200k_base` or `cl100k_base`. `clause-xray live path/to/file.txt` posts that file to Savant 1.4. It sends the file text, not a fresh download of the FAR.

The web app reads the committed JSON. Set the Vercel root directory to `web`. No key is required to open the page.

```bash
cd web
npm ci
npm test
npm run build
npm start
```

## Benchmark

Savant 1.4 on Army MAPS amendment 0013, temperature 1, every call streamed and finished with HTTP 200 and finish reason `stop`. Counts exclude notes: a conflict entry that says there is no conflict is a note, and so is anything the model put in its own notes array.

| Arm | n | Prompt tokens | True conflicts | Notes | Class deviations | Flowdowns | Silent IBR | Clause numbers verified | Strict / lenient quotes | Latency |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Full Context (updated prompt) | 3 | 2,214,239 | 3.0 | 9.3 | 16.3 | 22.0 | 15.0 | 100% | 88.4% / 90.2% | 760.25 s |
| Fair RAG + BAAI/bge-reranker-base (updated prompt) | 3 | 523,660 | 7.0 | 8.0 | 14.0 | 26.7 | 14.0 | 100% | 96.9% / 97.6% | 677.24 s |
| Original Full Context (original prompt) | 1 | 2,214,150 | 9 | 1 | 35 | 52 | 15 | 98.0% | 69.5% / 86.1% | 322.49 s |
| Naive BM25 baseline (k=20) | 1 | 23,506 | 2 | 0 | 12 | 19 | 10 | 100% | 100% / 100% | 419.49 s |
| Naive BM25 baseline (k=100) | 1 | 96,565 | 3 | 0 | 13 | 19 | 12 | 100% | 98.4% / 98.4% | 479.75 s |

n=3 rows are means over three runs. Across the three Full Context runs, true conflicts ranged 1 to 5 and notes 8 to 10, and conflicts plus notes ranged 11 to 13. Fair RAG true conflicts ranged 5 to 8, notes 6 to 10, and conflicts plus notes 11 to 18. In the original run the one note is C9 (252.225-7012, "No textual conflict"), which the scorer moves out of the conflict count, so 9 true conflicts plus 1 note.

### What each arm sent

- **Full Context**: the complete FAR, the complete DFARS, and the complete MAPS solicitation.
- **Fair RAG**: the complete MAPS solicitation plus 503 FAR and DFARS sections cut at clause boundaries: 288 cited sections (296,195 tokens), 155 prescription sections (66,437 tokens), and 60 sections ranked by BAAI/bge-reranker-base through fastembed (51,445 tokens). The pool was 3,374 FAR and 1,880 DFARS sections. BM25 proposed 8 candidates per query, which gave 907 unique candidate sections and 4,856 query and section pairs for the reranker.
- **Naive BM25 baseline**: the first retrieval baseline, kept as published. Its constraints are 4 static category keyword queries; a 12,000-character slice of the solicitation, so Sections L and M were not in context; roughly 1,000-token fixed line-aligned chunks over a pooled FAR, DFARS, and MAPS index (2,709 chunks) instead of clause boundaries; custom BM25 (k1=1.5, b=0.75) with no reranker and no per-clause retrieval; k=20 is top 5 per query and k=100 is top 25 per query; and n=1 per k, with max_tokens 32,000 at k=20 and 96,000 at k=100.

### Overlap between arms

Overlap is scored by clause number and by finding class (category plus regulation part, so 52.219-14 and 19.505 both fall in part 19). Consensus means a finding present in at least two of three runs, or the single run for n=1 arms.

| Fair RAG vs Full Context (both n=3) | By clause number | By finding class |
| --- | ---: | ---: |
| Union Jaccard | 0.353 | 0.545 |
| Consensus Jaccard | 0.456 | 0.489 |
| Fair RAG consensus found in the Full Context union | 77% | 85% |
| Full Context consensus found in the Fair RAG union | 64% | 83% |
| Run-to-run stability, Full Context (mean pairwise Jaccard) | 0.430 | 0.531 |
| Run-to-run stability, Fair RAG (mean pairwise Jaccard) | 0.383 | 0.392 |

By finding class, Fair RAG covers 77% of the naive k=20 consensus and 92% of the naive k=100 consensus. The naive k=100 run recovers 47% of the Full Context consensus.

### Caveats

- **Prompt confound.** The n=3 arms use a prompt that adds an explicit notes array and a rule against listing non-conflicts as conflicts. The original Full Context run and both naive BM25 runs used the earlier prompt. Full Context true conflicts moved from 9 to a mean of 3.0 while conflicts plus notes stayed at 11 to 13 per run (10 originally). Do not compare true-conflict counts across prompt versions without this caveat; use conflicts plus notes.
- **Fair RAG retrieval misses.** Five regulation sections that the original Full Context run anchors true conflicts on were not in Fair RAG's context: 225.872-1, 232.501-1, 204.7503, 15.305, and 15.101-2.
- **Full Context conflicts with no Fair RAG counterpart.** Of 7 distinct Full Context conflicts, 2 have no same-clause conflict in any Fair RAG run: 16.504 with 52.216-22, and 49.502 with 52.249-2 and 52.249-4. Only 16.504 also has no same-part counterpart.
- **Fair RAG run 2.** The first attempt ended with `finish_reason=length` at `max_tokens=64000` and no parseable JSON. A second attempt stalled with no completion and was stopped. The harness now enforces a wall-clock deadline of 1,800 s per attempt (`--timeout`), and the clean cached run used it. Runs 1 and 3 succeeded on the first attempt.
- **Quotes.** Strict means a substring of the named source after unicode, quote, and dash normalization, whitespace collapse, and lowercasing. Lenient also accepts a match after non-alphanumerics are removed, or one where every ellipsis-separated segment is found. Rates exclude null quotes. The original Full Context run has 3 cited clause numbers that are neither a section heading in the FAR or DFARS text nor in the MAPS text.
- **Warm cache.** The original-prompt calls report cached prompt tokens of 2,214,144 of 2,214,150 (Original Full Context), 23,424 of 23,506 (k=20), and 96,512 of 96,565 (k=100), so their times are warm-cache completions. The n=3 arms report cached tokens per run in the cached files.

### Reproduce the MAPS comparison

The harness needs `requests`, `tiktoken`, `rank-bm25`, and `fastembed`, and `SUBQ_API_KEY` in the environment. `FAR.txt`, `DFARS.txt`, and `MAPS.txt` are plain-text extracts you supply; the MAPS solicitation is not committed here. Each `run` is a real API call.

```bash
python benchmark/maps_rag_harness.py retrieve --far FAR.txt --dfars DFARS.txt --maps MAPS.txt --out retrieval.json
python benchmark/maps_rag_harness.py run --arm full --run 1 --far FAR.txt --dfars DFARS.txt --maps MAPS.txt --out-dir runs/
python benchmark/maps_rag_harness.py run --arm fair_rag --run 1 --retrieval retrieval.json --far FAR.txt --dfars DFARS.txt --maps MAPS.txt --out-dir runs/
python benchmark/maps_scorer.py --far FAR.txt --dfars DFARS.txt --maps MAPS.txt \
  --arm full_context=runs/full_context_maps_run_1.json,runs/full_context_maps_run_2.json,runs/full_context_maps_run_3.json \
  --arm fair_rag=runs/fair_rag_maps_run_1.json,runs/fair_rag_maps_run_2.json,runs/fair_rag_maps_run_3.json \
  --arm original_full_context=benchmark/cached/full_context_maps_run.json \
  --arm naive_bm25_k20=benchmark/cached/rag_baseline_maps_run.json \
  --arm naive_bm25_k100=benchmark/cached/rag_baseline_maps_run_k100.json \
  --out comparison_summary.json
clause-xray benchmark-view
```

Repeat `run` with `--run 2` and `--run 3` for each arm. The cached files in `benchmark/cached/` are the committed results; `benchmark-view` reads them and refuses to write the page data if a count disagrees with the summary.

## Option B follow-up (December 2026)

Every call below sent `reasoning_effort="high"` explicitly with `max_tokens=64000`; the earlier n=3 runs relied on the default. All calls streamed to HTTP 200 and finish reason `stop`. Quote rates exclude null quotes; the null rate is shown separately.

### X1. Quote court and extractive repair (MAPS)

The quote court checks each quote first against the source the model declared, then against every source (FAR, DFARS, solicitation). Quotes that fail both are sent to a small extractive repair call that sees only the cited clause text and must copy a span verbatim.

| Arm | Quotes | Null rate | Declared strict | Any-source strict | Any-source lenient | After repair, strict |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Full Context (n=3) | 227 | 2.6% | 88.2% | 95.9% | 98.6% | 99.6% |
| Fair RAG (n=3) | 248 | 0.0% | 96.8% | 98.8% | 99.6% | 100.0% |
| Original Full Context (legacy n=1) | 155 | 2.6% | 69.5% | 71.5% | 88.1% | - |
| Naive BM25 k=20 (legacy n=1) | 57 | 19.3% | 100.0% | 100.0% | 100.0% | - |
| Naive BM25 k=100 (legacy n=1) | 63 | 3.2% | 98.4% | 98.4% | 98.4% | - |

Repair: 12 targets, 14 calls, 36,026 prompt, 14,903 completion and 14,335 reasoning tokens; 11 repaired quotes are strict substrings of the cited text, 1 are not, 0 returned null.

### X2. Naive BM25 under the same prompt (MAPS, n=3)

| Arm | Prompt tokens | True conflicts | Notes | Findings | Strict / lenient quotes | Null rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Full Context | 2,214,239 | 3.00 | 9.33 | 56.33 | 95.9% / 98.6% | 2.6% |
| Fair RAG | 523,660 | 7.00 | 8.00 | 61.67 | 98.8% / 99.6% | 0.0% |
| Naive BM25 k=20 | 23,602 | 1.00 | 7.33 | 28.33 | 95.5% / 100.0% | 15.2% |
| Naive BM25 k=100 | 84,139 | 1.33 | 7.67 | 50.33 | 91.6% / 98.2% | 14.8% |

The legacy single runs (earlier prompt, kept for reference):

| Legacy arm (n=1) | Prompt tokens | True conflicts | Findings | Strict / lenient quotes |
| --- | ---: | ---: | ---: | ---: |
| Original Full Context | 2,214,150 | 9.00 | 111.00 | 71.5% / 88.1% |
| Naive BM25 k=20 | 23,506 | 2.00 | 43.00 | 100.0% / 100.0% |
| Naive BM25 k=100 | 96,565 | 3.00 | 47.00 | 98.4% / 98.4% |

### X3. Held-out solicitation (W912CH-25-R-0097, n=3 per arm)

A public Army solicitation outside the MAPS work; the prompt contains no MAPS-specific strings. Fair RAG v2 adds a cross-reference walk, prescription siblings, a FAR and DFARS supplement mirror, and a UCF Section L/M to Part 15 rule on top of the v1 retrieval, under a 150,000-token extra budget: 434 sections (380,839 regulation tokens) grew to 717 sections (530,834 tokens). The solicitation text is not committed; the manifest records its SAM.gov notice and SHA-256.

| Arm | Prompt tokens | Scorer-verified conflicts | Findings | Declared strict | Any-source strict / lenient | Null rate | Latency |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Full Context | 2,170,745 | 3.67 | 55.33 | 81.2% | 84.9% / 90.1% | 4.5% | 655 s |
| Fair RAG v2 | 597,208 | 2.67 | 52.67 | 93.3% | 93.3% / 98.9% | 5.3% | 563 s |

| Fair RAG v2 vs Full Context | By clause number | By finding class |
| --- | ---: | ---: |
| Union Jaccard | 0.530 | 0.646 |
| Consensus Jaccard | 0.444 | 0.606 |
| Full Context consensus in Fair RAG v2 union | 89.2% | 89.3% |
| Fair RAG v2 consensus in Full Context union | 82.9% | 92.0% |

Several held-out quotes that fail the strict check join a clause number to its title or date, which the extracted solicitation text puts on separate lines; the court still counts them as failures.

### X5. Planted gold set (MAPS with 20 planted defects, n=3 per arm)

 `benchmark/planted_gold.py plant` deterministically plants 20 unambiguous defects into an in-memory copy of the MAPS text and checks the input SHA-256; five each of edition-date mismatches, threshold contradictions against the regulation, flowdown waivers, and deviations inconsistent with the clause. `benchmark/cached/option_b/x5/gold.json` records each defect id, clause, type, planted snippet, and regulation citation. A finding matches a defect when it cites the defect clause and contains the planted marker. Intervals are exact 95% Clopper-Pearson.

| Arm | Mean recall | Pooled recall (95% CI) | Union recall (95% CI) | Consensus ≥2/3 recall (95% CI) | Anchored precision, pooled | Mean recall incl. notes | Any-source strict quotes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Full Context | 46.7% | 46.7% [33.7%, 60.0%] | 55.0% [31.5%, 76.9%] | 50.0% [27.2%, 72.8%] | 36/74 (48.6%) | 50.0% | 95.8% |
| Fair RAG v2 | 45.0% | 45.0% [32.1%, 58.4%] | 50.0% [27.2%, 72.8%] | 50.0% [27.2%, 72.8%] | 30/84 (35.7%) | 61.7% | 98.4% |

| Arm | Run | Recall (95% CI) | Edition date | Threshold | Flowdown | Deviation |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Full Context | 1 | 45.0% [23.1%, 68.5%] | 0/5 | 4/5 | 5/5 | 0/5 |
| Full Context | 2 | 55.0% [31.5%, 76.9%] | 0/5 | 5/5 | 5/5 | 1/5 |
| Full Context | 3 | 40.0% [19.1%, 63.9%] | 0/5 | 4/5 | 4/5 | 0/5 |
| Fair RAG v2 | 1 | 40.0% [19.1%, 63.9%] | 0/5 | 4/5 | 4/5 | 0/5 |
| Fair RAG v2 | 2 | 45.0% [23.1%, 68.5%] | 0/5 | 5/5 | 4/5 | 0/5 |
| Fair RAG v2 | 3 | 50.0% [27.2%, 72.8%] | 0/5 | 5/5 | 5/5 | 0/5 |

The same scorer on the unplanted MAPS runs finds 0 of 20, so the markers do not occur in ordinary output.

The primary recall ignores the model's notes array, as fixed before the runs. Some runs describe a planted deviation conflict only as a note; the notes-inclusive column counts those. No run in either arm flagged a planted edition-date mismatch.

### Reproduce Option B

```bash
python benchmark/retrieval_v2.py --far FAR.txt --dfars DFARS.txt --maps SOLICITATION.txt --v1 retrieval.json --out retrieval_v2.json
python benchmark/xray_run.py --far FAR.txt --dfars DFARS.txt --sol SOLICITATION.txt --sol-label "..." --tag heldout --arm full --run 1 --out runs/heldout_full_run_1.json
python benchmark/xray_run.py --far FAR.txt --dfars DFARS.txt --sol SOLICITATION.txt --sol-label "..." --tag heldout --arm fair_v2 --run 1 --v1 retrieval.json --v2 retrieval_v2.json --out runs/heldout_fair_v2_run_1.json
python benchmark/planted_gold.py plant --far FAR.txt --dfars DFARS.txt --maps MAPS.txt --out-text PLANTED.txt --out-gold gold.json
python benchmark/planted_gold.py score --gold gold.json --arm full_context=runs/planted_full_run_1.json,... --out gold_score.json
python benchmark/quote_court.py --far FAR.txt --dfars DFARS.txt --maps SOLICITATION.txt --run full1=runs/heldout_full_run_1.json --out quote_court.json
python benchmark/option_b_report.py --far FAR.txt --dfars DFARS.txt --maps MAPS.txt --heldout SOLICITATION.txt --planted PLANTED.txt --cached benchmark/cached --out benchmark/cached/option_b/summary.json
clause-xray benchmark-view
```

### Deploy

 `wrangler.toml` describes the Worker (static export in `web/out` served through the `ASSETS` binding, plus `POST /api/analyze`). Credentials come from `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` in the environment; none are stored here. Run `bash scripts/deploy-worker.sh`.

### Local rule engine on the constructed exhibit

Five alternating runs. Latency is the scorer plus the engine, not a model call. Index text tokens are the stored section text that reader saw, not the 2,205,000 planning load and not the 2,214,150 live prompt.

| Reader | Conflict recall | Citation accuracy | Class-deviation handling | Index text tokens | Local median | Errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Full context | 1.00 | 1.00 | 1.00 | 153,754 | 0.671 ms | 0 |
| BM25 k=5 | 0.00 |  | 1.00 |  |  |  |
| BM25 k=8 | 0.00 | 1.00 | 1.00 | 23,814 | 102.302 ms | 0 |
| BM25 k=20 | 0.25 |  | 1.00 |  |  |  |

At k=8 the four conflict tasks miss because the retrieved set omits at least one clause the finding quotes. The marked deviation task, which names the clause, is retrieved. At k=20, conflict recall rises to 0.25. Citation accuracy stays 1.00 because both readers quote only text they were given.

The measured exhibit is 1,704 tokens (`o200k_base`). The clause store is 43,700 tokens. The baseline index has 1,087 sections. Quote verification on the committed exhibit findings: 25 checked, 0 failed.

## License

MIT. Copyright Tyler Harden.
