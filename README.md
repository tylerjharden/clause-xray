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

The Army MAPS comparison is separate. `benchmark/cached/` holds three Savant 1.4 completions for W15P7T-26-R-A006 amendment 0013: full FAR plus full DFARS plus the solicitation, BM25 k=20, and BM25 k=100. `comparison_summary.json` records the quote and clause-number checks. `clause-xray benchmark-view` writes `data/maps-live-benchmark.json` from those files. `benchmark/cached/savant-1.4.sample.json` is only a schema sample.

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

Savant 1.4 on Army MAPS amendment 0013. One streaming call each, temperature 1, HTTP 200, finish reason `stop`. Full context sent the FAR, the DFARS, and the solicitation.

| Run | Prompt tokens | Findings | Conflicts | Deviations | Flowdowns | Silent IBR | Clause numbers | Strict quotes | Finish |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Full context | 2,214,150 | 112 | 10 | 35 rows, 48 clauses | 52 | 15 | 150/153 (98.0%) | 106/153 (69.3%); lenient 85.6% | 322.49 s |
| BM25 k=20 | 23,506 | 43 | 2, none shared | 12 | 19 | 10 | 57/57 | 46/46 non-null; 11 null | 419.49 s |
| BM25 k=100 | 96,565 | 47 | 3, none shared | 13 rows, 14 clauses | 19 | 12 | 65/65 | 60/61 (98.4%); 2 null | 479.75 s |

Cached prompt tokens were 2,214,144 of 2,214,150 on the full-context call, 23,424 of 23,506 at k=20, and 96,512 of 96,565 at k=100. Those finish times are warm-cache streaming completions, not a cold load of the corpus. First content arrived at 44.5 s, 327.31 s, and 376.72 s.

Full context cites three numbers that are not in the FAR, DFARS, or MAPS text used for the check: `252.235-8015`, `252.240-1`, and `52.232-7006`. Of its 153 non-null quotes, 106 match strictly, 25 match only after non-alphanumerics are removed (a table line reassembled across a break), 18 were not found, and 4 were found in a different corpus than the one named. RAG k=20 left 11 quotes null and matched every non-null quote strictly.

RAG k=20 reported two conflicts the full-context conflict list does not: `52.244-6` under two deviations, and `52.249-12` personal-services termination against a performance work statement that excludes personal services. RAG k=100 reported three conflicts (`52.204-8`, `52.244-6`, `52.223-23`). None share a clause with the ten full-context conflicts.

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
