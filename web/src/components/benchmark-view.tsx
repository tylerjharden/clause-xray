"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { OptionBView } from "@/components/option-b-view";
import { formatRatio, formatTokens } from "@/lib/format";
import type {
  LiveArm,
  LiveBenchmark,
  LiveConflict,
  LiveOverlap,
  LiveOverlapPair,
} from "@/lib/types";

const SHORT: Record<string, string> = {
  full_context: "Full Context (n=3)",
  fair_rag: "Fair RAG + reranker (n=3)",
  original_full_context: "Original Full Context (n=1)",
  naive_bm25_k20: "Naive BM25 (k=20)",
  naive_bm25_k100: "Naive BM25 (k=100)",
};

const PAIR_ORDER = [
  "fair_rag__vs__full_context",
  "fair_rag__vs__original_full_context",
  "fair_rag__vs__naive_bm25_k20",
  "fair_rag__vs__naive_bm25_k100",
  "full_context__vs__naive_bm25_k100",
] as const;

const NAIVE_KEYS = ["naive_bm25_k20", "naive_bm25_k100"] as const;
const NAIVE_BUTTON: Record<(typeof NAIVE_KEYS)[number], string> = {
  naive_bm25_k20: "k=20",
  naive_bm25_k100: "k=100",
};

function mean(arm: LiveArm, value: number): string {
  return arm.n === 1 ? String(value) : value.toFixed(1);
}

function ratio3(value: number): string {
  return (Math.round(value * 1000 + 1e-9) / 1000).toFixed(3);
}

function percent0(value: number): string {
  return String(Math.round(value * 100)) + "%";
}

function armLabel(id: string): string {
  return SHORT[id] ?? id;
}

function splitPair(pair: string): [string, string] {
  const [left, right] = pair.split("__vs__");
  return [left, right];
}

function recall(value: LiveOverlapPair, owner: string, other: string): number {
  return value["recall_of_" + owner + "_consensus_by_" + other + "_union"];
}

function ArmsTable({ arms }: { arms: LiveArm[] }) {
  return (
    <div className="mt-4 overflow-x-auto">
      <table className="w-full min-w-[56rem] border-collapse text-left text-xs">
        <thead>
          <tr className="border-b border-border text-muted">
            <th className="py-2 pr-3 font-medium">Arm</th>
            <th className="py-2 pr-3 text-right font-medium">Prompt tokens</th>
            <th className="py-2 pr-3 text-right font-medium">True conflicts</th>
            <th className="py-2 pr-3 text-right font-medium">Notes</th>
            <th className="py-2 pr-3 text-right font-medium">Class deviations</th>
            <th className="py-2 pr-3 text-right font-medium">Flowdowns</th>
            <th className="py-2 pr-3 text-right font-medium">Silent IBR</th>
            <th className="py-2 pr-3 text-right font-medium">Clause verified</th>
            <th className="py-2 pr-3 text-right font-medium">Strict / lenient quotes</th>
            <th className="py-2 text-right font-medium">Latency</th>
          </tr>
        </thead>
        <tbody>
          {arms.map((arm) => (
            <tr key={arm.id} className="border-b border-border/70 align-top">
              <th scope="row" className="py-2 pr-3 text-left font-medium [overflow-wrap:anywhere]">
                {arm.label}
              </th>
              <td className="py-2 pr-3 text-right font-mono tabular-nums">{formatTokens(arm.mean.prompt_tokens)}</td>
              <td className="py-2 pr-3 text-right font-mono tabular-nums">{mean(arm, arm.mean.true_conflicts)}</td>
              <td className="py-2 pr-3 text-right font-mono tabular-nums">{mean(arm, arm.mean.notes)}</td>
              <td className="py-2 pr-3 text-right font-mono tabular-nums">{mean(arm, arm.mean.class_deviations)}</td>
              <td className="py-2 pr-3 text-right font-mono tabular-nums">{mean(arm, arm.mean.flowdowns)}</td>
              <td className="py-2 pr-3 text-right font-mono tabular-nums">{mean(arm, arm.mean.silent_ibr_traps)}</td>
              <td className="py-2 pr-3 text-right font-mono tabular-nums">{formatRatio(arm.mean.clause_verification_rate)}</td>
              <td className="py-2 pr-3 text-right font-mono tabular-nums">
                {formatRatio(arm.mean.quote_match_rate_strict)} / {formatRatio(arm.mean.quote_match_rate_lenient)}
              </td>
              <td className="py-2 text-right font-mono tabular-nums">{Math.round(arm.mean.latency_s)} s</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="mt-2 text-xs text-muted">
        Arms with n=3 show means over three runs. Arms with n=1 show the single run.
      </p>
    </div>
  );
}

function RunDetails({ arm }: { arm: LiveArm }) {
  return (
    <Card className="min-w-0">
      <CardHeader>
        <CardTitle>{arm.label}</CardTitle>
        <p className="text-sm text-muted">{arm.description}</p>
      </CardHeader>
      <CardContent>
        <dl>
          {[
            ["Conflicts plus notes", arm.conflicts_plus_notes[0] === arm.conflicts_plus_notes[1]
              ? String(arm.conflicts_plus_notes[0])
              : arm.conflicts_plus_notes[0] + " to " + arm.conflicts_plus_notes[1] + " per run"],
            ["Completion tokens (mean)", formatTokens(Math.round(arm.mean.completion_tokens))],
            ["Reasoning tokens (mean)", formatTokens(Math.round(arm.mean.reasoning_tokens))],
            ["Prompt", arm.prompt_version],
            ["Runs", String(arm.n)],
          ].map(([label, value]) => (
            <div key={label} className="flex items-baseline justify-between gap-3 border-b border-border/70 py-1.5">
              <dt className="text-xs text-muted">{label}</dt>
              <dd className="text-right font-mono text-xs tabular-nums [overflow-wrap:anywhere]">{value}</dd>
            </div>
          ))}
        </dl>
        <details className="mt-3">
          <summary className="cursor-pointer text-xs text-muted">Per-run counts</summary>
          <ol className="mt-2 flex flex-col gap-1 text-xs">
            {arm.runs.map((run) => (
              <li key={run.run} className="font-mono tabular-nums [overflow-wrap:anywhere]">
                run {run.run}: {run.true_conflicts} conflicts, {run.notes} notes, {run.class_deviations} deviations,{" "}
                {run.flowdowns} flowdowns, {run.silent_ibr} silent IBR, {run.clauses_verified}/{run.clauses_cited} clauses,{" "}
                {run.quotes_strict}/{run.quotes_nonnull} strict quotes, {run.latency_s} s, {run.finish_reason}
              </li>
            ))}
          </ol>
        </details>
      </CardContent>
    </Card>
  );
}

function OverlapTable({ title, overlap }: { title: string; overlap: LiveOverlap }) {
  return (
    <div className="mt-6 min-w-0">
      <h4 className="font-display text-lg">{title}</h4>
      <div className="mt-2 overflow-x-auto">
        <table className="w-full min-w-[40rem] border-collapse text-left text-xs">
          <thead>
            <tr className="border-b border-border text-muted">
              <th className="py-2 pr-3 font-medium">Pair</th>
              <th className="py-2 pr-3 text-right font-medium">Union Jaccard</th>
              <th className="py-2 pr-3 text-right font-medium">Consensus Jaccard</th>
              <th className="py-2 pr-3 text-right font-medium">First consensus in second union</th>
              <th className="py-2 text-right font-medium">Second consensus in first union</th>
            </tr>
          </thead>
          <tbody>
            {PAIR_ORDER.map((pair) => {
              const [left, right] = splitPair(pair);
              const value = overlap.cross_arm[pair];
              return (
                <tr key={pair} className="border-b border-border/70">
                  <th scope="row" className="py-2 pr-3 text-left font-medium">
                    {armLabel(left)} vs {armLabel(right)}
                  </th>
                  <td className="py-2 pr-3 text-right font-mono tabular-nums">{ratio3(value.jaccard_union)}</td>
                  <td className="py-2 pr-3 text-right font-mono tabular-nums">{ratio3(value.jaccard_consensus)}</td>
                  <td className="py-2 pr-3 text-right font-mono tabular-nums">{percent0(recall(value, left, right))}</td>
                  <td className="py-2 text-right font-mono tabular-nums">{percent0(recall(value, right, left))}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      <p className="mt-2 text-xs text-muted">
        Run-to-run stability (mean pairwise Jaccard): Full Context {ratio3(overlap.within_arm_stability.full_context)}, Fair RAG{" "}
        {ratio3(overlap.within_arm_stability.fair_rag)}.
      </p>
    </div>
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
                {item.maps_clauses.length > 0 ? ". " + item.maps_clauses.join(", ") : ""}
              </summary>
              <div className="mt-3 text-sm leading-6">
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
  const [naive, setNaive] = useState<(typeof NAIVE_KEYS)[number]>("naive_bm25_k20");
  const fullArm = live.arms.find((arm) => arm.id === "full_context");
  const ragArm = live.arms.find((arm) => arm.id === "fair_rag");
  const original = live.conflict_lists.original_full_context;
  const naiveList = live.conflict_lists[naive];
  const walk = live.crosswalk.full_context_vs_fair_rag;
  const retrieval = live.fair_rag_retrieval;
  if (!fullArm || !ragArm) {
    return null;
  }

  return (
    <section id="benchmark" className="scroll-mt-20">
      <h2 className="font-display text-3xl">Full context, retrieval, and a naive baseline on Army MAPS</h2>
      <p className="mt-2 max-w-3xl text-sm leading-6 text-muted">
        {live.solicitation} amendment {live.amendment}. {live.model} at temperature {live.temperature}. Full Context sent the
        complete FAR, DFARS, and solicitation ({formatTokens(fullArm.mean.prompt_tokens)} prompt tokens). Fair RAG sent the
        complete solicitation plus {retrieval.cited_sections} cited sections, {retrieval.prescription_sections} prescription
        sections, and {retrieval.reranked_sections} sections reranked by {retrieval.reranker} (
        {formatTokens(ragArm.mean.prompt_tokens)} prompt tokens). The naive BM25 runs were the first baseline and are labelled
        as such. Every call streamed and finished with HTTP 200. The gauge above is the planning budget, not these calls.
      </p>
      <ArmsTable arms={live.arms} />
      <h3 className="mt-8 font-display text-xl">Naive BM25 baseline constraints</h3>
      <ul className="mt-3 flex list-disc flex-col gap-1 pl-5 text-sm leading-6">
        {live.naive_bm25_constraints.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
      <div className="mt-6 grid grid-cols-1 gap-3 lg:grid-cols-3">
        {live.arms
          .filter((arm) => arm.id === "full_context" || arm.id === "fair_rag" || arm.id === "original_full_context")
          .map((arm) => (
            <RunDetails key={arm.id} arm={arm} />
          ))}
      </div>
      <h3 className="mt-8 font-display text-xl">Overlap between arms</h3>
      <p className="mt-2 max-w-3xl text-sm leading-6 text-muted">
        Overlap is scored two ways: by clause number, and by finding class (category plus regulation part). Consensus means a
        finding present in at least two of three runs, or the single run for n=1 arms.
      </p>
      <OverlapTable title="By clause number" overlap={live.overlap.by_clause_number} />
      <OverlapTable title="By finding class" overlap={live.overlap.by_finding_class} />
      <h3 className="mt-8 font-display text-xl">Caveats</h3>
      <ol className="mt-3 flex list-decimal flex-col gap-3 pl-5 text-sm leading-6">
        {live.caveats.map((caveat) => (
          <li key={caveat.id}>{caveat.text}</li>
        ))}
      </ol>
      <h3 className="mt-8 font-display text-xl">Full Context conflicts against Fair RAG</h3>
      <ol className="mt-3 flex flex-col gap-2">
        {walk.map((row) => (
          <li key={row.run + "-" + row.id} className="min-w-0 rounded-lg border border-border p-4 text-sm leading-6">
            <span className="font-mono text-xs">
              run {row.run} {row.id}
            </span>{" "}
            {row.reg_clause.join(", ")}. {row.maps_clauses.join(", ")}
            <span className="block text-xs text-muted">
              same clause in Fair RAG: {row.found_same_clause ? "yes" : "no"}. Same part: {row.found_same_part ? "yes" : "no"}.
            </span>
          </li>
        ))}
      </ol>
      <ConflictList
        title={original.conflicts.length + " true conflicts in the original full-context run"}
        items={original.conflicts}
      />
      {original.notes.length > 0 ? (
        <ConflictList
          title={original.notes.length + " note moved out of the conflict count"}
          items={original.notes}
        />
      ) : null}
      <div className="mt-6 flex flex-wrap items-center gap-2">
        <span className="text-sm text-muted">Naive BM25 baseline</span>
        {NAIVE_KEYS.map((key) => (
          <Button
            key={key}
            type="button"
            size="sm"
            variant={key === naive ? "default" : "outline"}
            aria-pressed={key === naive}
            onClick={() => setNaive(key)}
          >
            {NAIVE_BUTTON[key]}
          </Button>
        ))}
      </div>
      <ConflictList
        title={naiveList.conflicts.length + " conflicts in the " + armLabel(naive) + " run"}
        items={naiveList.conflicts}
      />
      {live.option_b ? <OptionBView data={live.option_b} /> : null}
    </section>
  );
}
