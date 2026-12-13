"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { formatRatio, formatTokens } from "@/lib/format";
import type { LiveBenchmark, LiveConflict, LiveRun } from "@/lib/types";

const COVERAGE = [
  ["conflicts", "Conflicts"],
  ["class_deviations", "Class deviations"],
  ["flowdowns", "Flowdowns"],
  ["silent_ibr", "Silent IBR"],
] as const;

const QUOTE_LABEL: Record<string, string> = {
  strict: "matched",
  lenient: "matched after stripping punctuation",
  no: "not found",
  wrong_source: "found in another corpus",
  null: "null",
};

function quoteLabel(status: string): string {
  return QUOTE_LABEL[status] ?? status;
}

function deviationLine(run: LiveRun): string {
  if (run.class_deviation_rows === run.class_deviation_clauses) {
    return String(run.class_deviation_rows);
  }
  return `${run.class_deviation_rows} rows, ${run.class_deviation_clauses} unique clauses`;
}

function RunCard({ run, windowTokens }: { run: LiveRun; windowTokens: number }) {
  const rows = [
    ["Prompt tokens", formatTokens(run.prompt_tokens)],
    ["Window share", formatRatio(run.prompt_tokens / windowTokens)],
    ["Cached prompt tokens", formatTokens(run.cached_tokens)],
    ["Findings", String(run.findings)],
    ["Conflicts", String(run.conflicts)],
    ["Class deviations", deviationLine(run)],
    ["Flowdowns", String(run.flowdowns)],
    ["Silent IBR", String(run.silent_ibr)],
    ["Clause numbers", `${run.clauses_verified}/${run.clauses_cited}`],
    ["Citation rate", formatRatio(run.citation_rate)],
    ["Strict quotes", `${run.quotes_strict}/${run.quotes_nonnull}`],
    ["Strict rate", formatRatio(run.quote_strict_rate)],
    ["Lenient rate", formatRatio(run.quote_lenient_rate)],
    ["Null quotes", String(run.quotes_null)],
    ["Finish", `${run.latency_s} s`],
    ["First content", `${run.ttfb_content_s} s`],
    ["HTTP", `${run.http_status} ${run.finish_reason}`],
  ];
  return (
    <Card className="min-w-0">
      <CardHeader>
        <CardTitle>{run.label}</CardTitle>
        <p className="text-sm text-muted">
          {run.model}, temperature {run.temperature}, one streaming call
        </p>
      </CardHeader>
      <CardContent>
        <dl>
          {rows.map(([label, value]) => (
            <div key={label} className="flex items-baseline justify-between gap-3 border-b border-border/70 py-1.5">
              <dt className="text-xs text-muted">{label}</dt>
              <dd className="text-right font-mono text-xs tabular-nums [overflow-wrap:anywhere]">{value}</dd>
            </div>
          ))}
        </dl>
      </CardContent>
    </Card>
  );
}

function ConflictList({
  title,
  items,
}: {
  title: string;
  items: LiveConflict[];
}) {
  return (
    <div className="mt-6">
      <h3 className="font-display text-xl">{title}</h3>
      <ol className="mt-3 flex flex-col gap-2">
        {items.map((item) => (
          <li key={item.id} className="min-w-0 rounded-lg border border-border p-4">
            <details>
              <summary className="cursor-pointer text-sm leading-6 [overflow-wrap:anywhere]">
                <span className="font-mono text-xs">{item.id}</span> {item.reg_clause}
                {item.maps_clauses.length > 0 ? `. ${item.maps_clauses.join(", ")}` : ""}
              </summary>
              <div className="mt-3 text-sm leading-6">
                {item.quotes ? (
                  <p className="text-muted">
                    MAPS quote {quoteLabel(item.quotes.maps_quote)}. Regulation quote{" "}
                    {quoteLabel(item.quotes.reg_quote)}.
                  </p>
                ) : null}
                {item.reg_quote_null ? <p className="text-muted">The regulation quote is null.</p> : null}
                {item.maps_quote_null ? <p className="text-muted">The MAPS quote is null.</p> : null}
                <p className="mt-2">{item.why}</p>
              </div>
            </details>
          </li>
        ))}
      </ol>
    </div>
  );
}

export function BenchmarkView({ live }: { live: LiveBenchmark }) {
  const [k, setK] = useState<"20" | "100">("20");
  const full = live.runs.full_context;
  const coverage = live.coverage[k];
  const ragConflicts = live.rag_conflicts[k];

  return (
    <section id="benchmark" className="scroll-mt-20">
      <h2 className="font-display text-3xl">Full context and BM25 on Army MAPS</h2>
      <p className="mt-2 max-w-3xl text-sm leading-6 text-muted">
        {live.solicitation} amendment {live.amendment}. {live.model} at temperature {live.temperature}.
        Full context sent the FAR, the DFARS, and the solicitation ({formatTokens(full.prompt_tokens)} prompt
        tokens). The BM25 runs sent retrieved excerpts. Each call streamed and finished with HTTP{" "}
        {full.http_status} {full.finish_reason}. The gauge above is the planning budget, not these calls.
      </p>
      <div className="mt-4 grid grid-cols-1 gap-3 lg:grid-cols-3">
        <RunCard run={full} windowTokens={live.window_tokens} />
        <RunCard run={live.runs.rag_k20} windowTokens={live.window_tokens} />
        <RunCard run={live.runs.rag_k100} windowTokens={live.window_tokens} />
      </div>
      <h3 className="mt-8 font-display text-xl">Caveats</h3>
      <ol className="mt-3 flex list-decimal flex-col gap-3 pl-5 text-sm leading-6">
        {live.caveats.map((caveat) => (
          <li key={caveat.id}>{caveat.text}</li>
        ))}
      </ol>
      <div className="mt-6 flex flex-wrap items-center gap-2">
        <span className="text-sm text-muted">Clause overlap at k</span>
        {(["20", "100"] as const).map((key) => (
          <Button
            key={key}
            type="button"
            size="sm"
            variant={key === k ? "default" : "outline"}
            aria-pressed={key === k}
            onClick={() => setK(key)}
          >
            {key}
          </Button>
        ))}
      </div>
      <dl className="mt-3">
        {COVERAGE.map(([key, label]) => {
          const row = coverage[key];
          return (
            <div key={key} className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 border-b border-border/70 py-1.5">
              <dt className="text-sm">{label}</dt>
              <dd className="font-mono text-xs tabular-nums">
                unique clauses: full {row.full}, rag {row.rag}, shared {row.shared}
              </dd>
            </div>
          );
        })}
      </dl>
      <ConflictList
        title={`${full.conflicts} full-context conflicts, none shared at k=${k}`}
        items={live.full_conflicts}
      />
      <ConflictList
        title={`${ragConflicts.length} conflicts only in the k=${k} run`}
        items={ragConflicts}
      />
    </section>
  );
}
