"use client";

import { useState } from "react";

import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { formatRatio, formatTokens } from "@/lib/format";
import type { Analysis, BenchmarkMethod, Finding } from "@/lib/types";

function MethodCard({ method }: { method: BenchmarkMethod }) {
  const rows = [
    ["Conflict recall", formatRatio(method.conflict_recall)],
    ["Citation accuracy", formatRatio(method.citation_accuracy)],
    ["Class-deviation handling", formatRatio(method.class_deviation_handling)],
    ["Index text tokens", formatTokens(method.context_tokens)],
    ["Share of 4,000,000", formatRatio(method.window_fraction)],
    ["Local median", `${method.latency.median_ms} ms`],
            ["Local range", `${method.latency.min_ms} to ${method.latency.max_ms} ms`],
    ["Errors", String(method.errors)],
  ];
  return (
    <Card className="min-w-0">
      <CardHeader>
        <CardTitle>{method.label}</CardTitle>
        <p className="text-sm text-muted">{method.reader}</p>
      </CardHeader>
      <CardContent>
        <dl>
          {rows.map(([label, value]) => (
            <div key={label} className="flex items-baseline justify-between gap-3 border-b border-border/70 py-1.5">
              <dt className="text-xs text-muted">{label}</dt>
              <dd className="text-right font-mono text-xs tabular-nums">{value}</dd>
            </div>
          ))}
        </dl>
      </CardContent>
    </Card>
  );
}

export function BenchmarkView({
  benchmark,
  findings,
  loadedTokens,
}: {
  benchmark: Analysis["benchmark"];
  findings: Finding[];
  loadedTokens: number;
}) {
  const keys = Object.keys(benchmark.by_k);
  const [k, setK] = useState(String(benchmark.primary_k));
  const slice = benchmark.by_k[k];
  const byId = new Map(findings.map((finding) => [finding.id, finding]));
  const questions = new Map(benchmark.tasks.map((task) => [task.id, task.question]));
  const missed = new Set(slice.misses.map((miss) => miss.finding));
  const hits = benchmark.tasks.filter((task) => task.expected.every((id) => !missed.has(id)));
  const full = benchmark.methods.find((method) => method.id === "full_context");
  const rag = benchmark.methods.find((method) => method.id === "rag_bm25");

  return (
    <section id="benchmark" className="scroll-mt-20">
      <h2 className="font-display text-3xl">Full context and top-k BM25</h2>
      <p className="mt-2 max-w-3xl text-sm leading-6 text-muted">{benchmark.limiter}</p>
      <p className="mt-2 max-w-3xl text-sm leading-6 text-muted">
        The cards are the primary k of {benchmark.primary_k}, {benchmark.repeats} alternating local runs.
        Index text tokens are the stored section text the reader saw, not the planning load of{" "}
        {formatTokens(loadedTokens)}. Savant 1.4 is not in these numbers.
      </p>
      <div className="mt-4 grid grid-cols-1 gap-3 lg:grid-cols-3">
        {full ? <MethodCard method={full} /> : null}
        {rag ? <MethodCard method={rag} /> : null}
        <Card className="min-w-0">
          <CardHeader>
            <CardTitle>Savant 1.4</CardTitle>
            <p className="text-sm text-muted">{benchmark.savant.provenance}</p>
          </CardHeader>
          <CardContent>
            <p className="text-sm leading-6">{benchmark.savant.note}</p>
            <p className="mt-2 font-mono text-xs text-muted [overflow-wrap:anywhere]">{benchmark.savant.path}</p>
          </CardContent>
        </Card>
      </div>
      <div className="mt-6 flex flex-wrap items-center gap-2">
        <span className="text-sm text-muted">Miss list at k</span>
        {keys.map((key) => (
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
      <p className="mt-3 text-sm text-muted">
        Conflict recall {formatRatio(slice.conflict_recall)} at this k. Class-deviation handling{" "}
        {formatRatio(slice.class_deviation_handling)}.
      </p>
      {hits.length > 0 ? (
        <ul className="mt-3 flex flex-col gap-2">
          {hits.map((task) => (
            <li key={task.id} className="text-sm leading-6">
              <span className="font-mono text-xs">{task.id}</span> stayed in the retrieved set. {task.question}
            </li>
          ))}
        </ul>
      ) : null}
      <ol className="mt-4 flex flex-col gap-3">
        {slice.misses.map((miss) => {
          const finding = byId.get(miss.finding);
          const quoted = finding ? [...new Set(finding.clauses.map((clause) => clause.number))] : [];
          const absent = quoted.filter((number) => !miss.retrieved.includes(number));
          return (
            <li key={`${k}-${miss.task}-${miss.finding}`} className="min-w-0 rounded-lg border border-border p-4">
              <p className="font-mono text-xs text-muted">{miss.finding}</p>
              <p className="mt-1 text-sm leading-6">{questions.get(miss.task)}</p>
              <p className="mt-1 text-sm leading-6">{finding?.title}</p>
              <p className="mt-2 text-sm leading-6 text-muted">{miss.reason}</p>
              {absent.length > 0 ? (
                <p className="mt-2 text-sm leading-6 [overflow-wrap:anywhere]">
                  Quoted clauses absent from this top {k}: {absent.join(", ")}
                </p>
              ) : null}
              <p className="mt-2 text-xs leading-5 text-muted [overflow-wrap:anywhere]">
                Retrieved: {miss.retrieved.join(", ")}
              </p>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
