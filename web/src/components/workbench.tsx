"use client";

import { useState } from "react";

import { AnalyzePanel } from "@/components/analyze-panel";
import { BenchmarkView } from "@/components/benchmark-view";
import { Findings } from "@/components/findings";
import { Gauge } from "@/components/gauge";
import { ThemeToggle } from "@/components/theme-toggle";
import baselineFile from "@/data/baseline_numbers.json";
import clausesFile from "@/data/clauses.json";
import rulesFile from "@/data/rules.json";
import type { Analysis, ClauseRecord, Finding, Rule } from "@/lib/types";

const NAV = [
  ["context", "Context"],
  ["findings", "Findings"],
  ["benchmark", "Benchmark"],
  ["analyze", "Analyze"],
] as const;

export function Workbench({
  analysis,
  exhibit,
  budgetNote,
}: {
  analysis: Analysis;
  exhibit: string;
  budgetNote: string;
}) {
  const [view, setView] = useState({
    provenance: "Cached exhibit. Local clause engine, not Savant 1.4.",
    findings: analysis.findings,
    quotesChecked: analysis.verification.quotes_checked,
    quotesFailed: analysis.verification.quotes_failed,
  });

  return (
    <div className="mx-auto flex w-full max-w-6xl min-w-0 flex-col gap-14 px-4 py-6">
      <header className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <p className="font-mono text-xs uppercase tracking-wide text-muted">Title 48, one window</p>
          <h1 className="font-display text-4xl leading-tight sm:text-5xl">Clause X-Ray</h1>
          <p className="mt-2 max-w-2xl text-sm leading-6">
            {analysis.solicitation.agency}. {analysis.solicitation.number} amendment{" "}
            {analysis.solicitation.amendment}. {analysis.solicitation.note}
          </p>
        </div>
        <ThemeToggle />
      </header>
      <nav className="flex flex-wrap gap-x-4 gap-y-2 text-sm" aria-label="Sections">
        {NAV.map(([id, label]) => (
          <a key={id} href={`#${id}`} className="underline decoration-border underline-offset-4">
            {label}
          </a>
        ))}
      </nav>
      <Gauge
        budget={analysis.budget}
        note={budgetNote}
        measured={{ ...analysis.measured, ecfr_date: analysis.source.ecfr_date }}
      />
      <Findings
        key={view.provenance}
        findings={view.findings}
        provenance={view.provenance}
        quotesChecked={view.quotesChecked}
        quotesFailed={view.quotesFailed}
      />
      <BenchmarkView
        benchmark={analysis.benchmark}
        findings={analysis.findings}
        loadedTokens={analysis.budget.loaded_tokens}
      />
      <AnalyzePanel
        exhibit={exhibit}
        clauses={clausesFile.clauses as ClauseRecord[]}
        baseline={baselineFile as string[]}
        rules={rulesFile.rules as Rule[]}
        onFindings={(result: {
          provenance: string;
          findings: Finding[];
          quotesChecked: number;
          quotesFailed: number;
        }) => setView(result)}
      />
    </div>
  );
}
