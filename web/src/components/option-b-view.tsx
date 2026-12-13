import { formatRatio, formatTokens } from "@/lib/format";
import type { GoldScore, OptionB, OptionBArm, OptionBOverlap, QuoteStats } from "@/lib/types";

const TH = "py-2 pr-3 text-right font-medium";
const TD = "py-2 pr-3 text-right font-mono tabular-nums";

function pct(value: number | null | undefined): string {
  return value === null || value === undefined ? "n/a" : formatRatio(value);
}

function one(value: number | undefined): string {
  return value === undefined ? "n/a" : value.toFixed(1);
}

function ci(range: number[]): string {
  return formatRatio(range[0]) + " to " + formatRatio(range[1]);
}

function Table({ head, rows, min = "48rem" }: { head: string[]; rows: (string | number)[][]; min?: string }) {
  return (
    <div className="mt-4 overflow-x-auto">
      <table className="w-full border-collapse text-left text-xs" style={{ minWidth: min }}>
        <thead>
          <tr className="border-b border-border text-muted">
            {head.map((h, i) => (
              <th key={h} className={i === 0 ? "py-2 pr-3 font-medium" : TH}>
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={String(row[0])} className="border-b border-border/70 align-top">
              {row.map((cell, i) =>
                i === 0 ? (
                  <th key={i} scope="row" className="py-2 pr-3 text-left font-medium [overflow-wrap:anywhere]">
                    {cell}
                  </th>
                ) : (
                  <td key={i} className={TD}>
                    {cell}
                  </td>
                ),
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function quoteCells(q: QuoteStats): string[] {
  return [
    q.null + " / " + q.quotes + " (" + pct(q.null_rate) + ")",
    pct(q.declared_strict) + " / " + pct(q.declared_lenient),
    pct(q.any_strict) + " / " + pct(q.any_lenient),
  ];
}

function armRows(arms: (OptionBArm | Omit<OptionBArm, "id">)[]): (string | number)[][] {
  return arms.map((arm) => [
    arm.label + " (n=" + arm.n + ")",
    formatTokens(Math.round(arm.mean.prompt_tokens)),
    formatTokens(Math.round(arm.mean.reasoning_tokens)),
    one(arm.mean.true_conflicts),
    one(arm.mean.notes),
    one(arm.mean.class_deviations),
    one(arm.mean.flowdowns),
    one(arm.mean.silent_ibr),
    ...quoteCells(arm.quotes),
  ]);
}

const ARM_HEAD = [
  "Arm",
  "Prompt tokens",
  "Reasoning tokens",
  "True conflicts",
  "Notes",
  "Class deviations",
  "Flowdowns",
  "Silent IBR",
  "Null quotes",
  "Declared strict / lenient",
  "Any-source strict / lenient",
];

function OverlapRows({ overlap }: { overlap: { by_clause_number: OptionBOverlap; by_finding_class: OptionBOverlap } }) {
  const pairs = Object.keys(overlap.by_finding_class).filter((key) => key.includes("__vs__"));
  return (
    <Table
      head={["Pair", "Union Jaccard (clause / class)", "Consensus Jaccard (clause / class)", "Left consensus in right union", "Right consensus in left union"]}
      rows={pairs.map((pair) => {
        const c = overlap.by_clause_number[pair];
        const k = overlap.by_finding_class[pair];
        return [
          pair.replace("__vs__", " vs "),
          (c.jaccard_union ?? 0).toFixed(3) + " / " + (k.jaccard_union ?? 0).toFixed(3),
          (c.jaccard_consensus ?? 0).toFixed(3) + " / " + (k.jaccard_consensus ?? 0).toFixed(3),
          pct(c.recall_a_consensus_in_b_union) + " / " + pct(k.recall_a_consensus_in_b_union),
          pct(c.recall_b_consensus_in_a_union) + " / " + pct(k.recall_b_consensus_in_a_union),
        ];
      })}
    />
  );
}

function goldRow(label: string, g: GoldScore): (string | number)[] {
  return [
    label,
    g.runs.map((r) => formatRatio(r.recall)).join(", "),
    formatRatio(g.mean_recall),
    formatRatio(g.pooled_recall) + " (" + ci(g.pooled_recall_ci95) + ")",
    formatRatio(g.union_recall) + " (" + ci(g.union_ci95) + ")",
    formatRatio(g.consensus_recall) + " (" + ci(g.consensus_ci95) + ")",
    pct(g.mean_precision_planted_anchored),
    g.mean_recall_incl_notes == null ? "-" : formatRatio(g.mean_recall_incl_notes),
  ];
}

export function OptionBView({ data }: { data: OptionB }) {
  const r = data.x1.repair;
  const v2 = data.x3.retrieval_v2 as Record<string, number>;
  const m = data.x3.manifest as Record<string, string | number>;
  return (
    <div className="mt-10">
      <h3 className="font-display text-2xl">Grounding, same-prompt baselines, a held-out solicitation, and planted defects</h3>

      <h4 className="mt-6 font-display text-lg">Deterministic quote court and extractive repair</h4>
      <p className="mt-2 max-w-3xl text-sm leading-6 text-muted">
        Every quote is checked against the FAR, DFARS, and solicitation text. Declared source uses the source the model named.
        Any-source finds the quote in whichever text contains it. Quotes that no text contains verbatim get one repair call each.
        That call sees only the cited section (at most {formatTokens(r.max_context_tokens)} tokens) and must return an exact
        substring or null. {r.targets} quotes, {r.calls} calls, {formatTokens(r.prompt_tokens)} prompt tokens: {r.strict} now
        match strictly, {r.not_strict} still does not, {r.null} became null. Rates exclude null quotes.
      </p>
      <Table
        head={["Arm", "Null quotes", "Declared strict / lenient", "Any-source strict / lenient", "After court and repair"]}
        rows={data.x1.arms.map((a) => [a.label, ...quoteCells(a), a.after_strict === null ? "not repaired" : pct(a.after_strict) + " / " + pct(a.after_lenient)])}
      />

      <h4 className="mt-8 font-display text-lg">Same prompt, same effort</h4>
      <p className="mt-2 max-w-3xl text-sm leading-6 text-muted">
        The naive BM25 baseline was rebuilt from its published constraints and run three times at k=20 and three times at k=100
        with the same prompt, reasoning effort high, and max_tokens 64,000 as the n=3 arms. Earlier n=1 runs used an older
        prompt and are listed separately.
      </p>
      <Table head={ARM_HEAD} rows={armRows(data.x2.arms)} min="64rem" />
      <OverlapRows overlap={data.x2.overlap} />
      <details className="mt-3">
        <summary className="cursor-pointer text-xs text-muted">Older prompt (n=1, not directly comparable)</summary>
        <Table head={ARM_HEAD} rows={armRows(data.x2.legacy)} min="64rem" />
      </details>

      <h4 className="mt-8 font-display text-lg">Held-out solicitation {data.x3.solicitation}</h4>
      <p className="mt-2 max-w-3xl text-sm leading-6 text-muted">
        A public Army solicitation from SAM.gov, {formatTokens(Number(m.o200k_tokens))} tokens, citing{" "}
        {String(m.distinct_clause_numbers_52_252)} FAR and DFARS clauses. The prompt names no solicitation. Fair RAG v2 adds
        cross-reference, sibling, supplement, and Section L/M rules to the retrieval: {v2.v1_sections} sections became{" "}
        {v2.v2_sections} ({formatTokens(v2.v2_reg_tokens)} regulation tokens).
      </p>
      <Table head={ARM_HEAD} rows={armRows(data.x3.arms)} min="64rem" />
      <OverlapRows overlap={data.x3.overlap} />

      <h4 className="mt-8 font-display text-lg">Planted-defect gold set</h4>
      <p className="mt-2 max-w-3xl text-sm leading-6 text-muted">
        {data.x5.gold_defects} known defects planted into a copy of the MAPS text by a deterministic script: superseded edition
        dates, contradicted thresholds, waived mandatory flowdowns, and conflicting class deviation numbers. A finding counts
        when it cites the planted clause and contains the planted value. Precision is over findings that cite a planted clause.
        Intervals are exact 95% Clopper-Pearson.
      </p>
      <Table
        head={["Arm", "Recall per run", "Mean recall", "Pooled recall (95% CI)", "Union (95% CI)", "Consensus >=2/3 (95% CI)", "Precision", "Mean recall incl. notes"]}
        rows={data.x5.arms.map((a) => goldRow(a.label + " (n=" + a.n + ")", a.gold))}
        min="60rem"
      />
      <Table head={ARM_HEAD} rows={armRows(data.x5.arms)} min="64rem" />
      <details className="mt-3">
        <summary className="cursor-pointer text-xs text-muted">Planted defects and hits per arm (out of 3 runs)</summary>
        <Table
          head={["Defect", "Clause", "Type", "Planted value", ...data.x5.arms.map((a) => a.label)]}
          rows={data.x5.defects.map((d) => [
            d.defect_id,
            d.clause_number,
            d.defect_type.split("_").join(" "),
            d.marker,
            ...data.x5.arms.map((a) => String(a.gold.per_defect_hits[d.defect_id] ?? 0)),
          ])}
          min="48rem"
        />
      </details>
    </div>
  );
}
