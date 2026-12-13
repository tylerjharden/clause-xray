# Clause X-Ray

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

`benchmark/` runs the same engine twice. Full context can see every incorporated clause. Top-k BM25 can see only the retrieved sections. The retrieval document for a section is its number, title, and the first 400 characters. Primary k is 8. k of 5 and 20 are recorded as well.

`benchmark/cached/savant-1.4.sample.json` matches the cache schema and is labeled `fixture`. Its metrics are null until a real completion replaces it.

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

Local readers on the exhibit, five alternating runs. Latency is the scorer plus the engine. It is not a model call. Index text tokens are the stored section text that reader saw, not the 2,205,000 planning load.

| Reader | Conflict recall | Citation accuracy | Class-deviation handling | Index text tokens | Local median | Errors |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Full context | 1.00 | 1.00 | 1.00 | 153,754 | 0.671 ms | 0 |
| BM25 k=5 | 0.00 |  | 1.00 |  |  |  |
| BM25 k=8 | 0.00 | 1.00 | 1.00 | 23,814 | 102.302 ms | 0 |
| BM25 k=20 | 0.25 |  | 1.00 |  |  |  |
| Savant 1.4 |  |  |  |  |  |  |

At k=8 the four conflict tasks miss because the retrieved set omits at least one clause the finding quotes. The marked deviation task, which names the clause, is retrieved. At k=20, conflict recall rises to 0.25. Citation accuracy stays 1.00 because both readers quote only text they were given. Savant 1.4 recall and latency stay blank until `benchmark/cached/savant-1.4.sample.json` is replaced with a completion whose `provenance` is `subq-savant-1.4`.

The measured exhibit is 1,704 tokens (`o200k_base`). The clause store is 43,700 tokens. The baseline index has 1,087 sections. Quote verification on the committed findings: 25 checked, 0 failed.

## License

MIT. Copyright Tyler Harden.
