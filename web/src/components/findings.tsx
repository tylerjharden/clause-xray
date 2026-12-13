"use client";

import { useMemo, useState } from "react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { FILTERS, findingVisible, type FilterId } from "@/lib/filters";
import { formatDollars } from "@/lib/format";
import type { Finding } from "@/lib/types";

const KIND_LABEL: Record<Finding["kind"], string> = {
  conflict: "Conflict",
  class_deviation: "Class deviation",
  flowdown: "Flowdown",
  silent_ibr: "Silent IBR",
};

const SYSTEM_LABEL: Record<Finding["clauses"][number]["system"], string> = {
  far: "FAR",
  dfars: "DFARS",
  gsam: "GSAM",
  other: "Solicitation",
};

const BASELINE_LABEL = {
  not_in_ecfr: "not in the loaded eCFR baseline",
  modifies_ecfr: "a deviation from the baseline text of this number",
} as const;

const MARK_LABEL = {
  marked: "Marked as a class deviation",
  unmarked: "No class-deviation marker on the citation",
} as const;

export function Findings({
  findings,
  provenance,
  quotesChecked,
  quotesFailed,
}: {
  findings: Finding[];
  provenance: string;
  quotesChecked: number;
  quotesFailed: number;
}) {
  const [selected, setSelected] = useState<Set<FilterId>>(
    () => new Set(FILTERS.map((filter) => filter.id)),
  );
  const [openId, setOpenId] = useState<string | null>(findings[0]?.id ?? null);
  const visible = useMemo(
    () => findings.filter((finding) => findingVisible(finding, selected)),
    [findings, selected],
  );

  function toggle(id: FilterId) {
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }

  return (
    <section id="findings" className="scroll-mt-20">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <h2 className="font-display text-3xl">Findings</h2>
        <p className="text-sm text-muted">
          {provenance}. Quotes checked {quotesChecked}, failed {quotesFailed}.
        </p>
      </div>
      <div className="mt-4 flex flex-wrap gap-2">
        {FILTERS.map((filter) => {
          const on = selected.has(filter.id);
          return (
            <Button
              key={filter.id}
              type="button"
              size="sm"
              variant={on ? "default" : "outline"}
              aria-pressed={on}
              onClick={() => toggle(filter.id)}
            >
              {filter.label}
            </Button>
          );
        })}
      </div>
      <ol className="mt-4 flex flex-col gap-3">
        {visible.map((finding) => {
          const open = openId === finding.id;
          return (
            <li key={finding.id}>
              <Card>
                <CardHeader>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="warn">{KIND_LABEL[finding.kind]}</Badge>
                    <Badge>{finding.severity}</Badge>
                    <span className="font-mono text-xs text-muted">{finding.id}</span>
                  </div>
                  <CardTitle>{finding.title}</CardTitle>
                </CardHeader>
                <CardContent>
                  <p className="text-sm leading-6">{finding.summary}</p>
                  {finding.flowdown ? (
                    <p className="mt-2 text-sm leading-6 text-muted">
                      {finding.flowdown.obligation === "mandatory" ? "Mandatory" : "Conditional"} flowdown
                      under {finding.flowdown.prescription}.{" "}
                      {finding.flowdown.trigger.endsWith(".")
                        ? finding.flowdown.trigger
                        : `${finding.flowdown.trigger}.`}{" "}
                      {finding.flowdown.threshold_usd == null
                        ? "This rule records no separate dollar threshold."
                        : `The recorded threshold is ${formatDollars(finding.flowdown.threshold_usd)}.`}
                    </p>
                  ) : null}
                  {finding.deviation ? (
                    <p className="mt-2 text-sm leading-6 text-muted">
                      {MARK_LABEL[finding.deviation.mark]}. Baseline status:{" "}
                      {BASELINE_LABEL[finding.deviation.baseline]}.
                      {finding.deviation.authority
                        ? ` Authority ${finding.deviation.authority}.`
                        : " No deviation authority is printed on the citation."}
                    </p>
                  ) : null}
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    className="mt-3"
                    aria-expanded={open}
                    onClick={() => setOpenId(open ? null : finding.id)}
                  >
                    {open ? "Hide citations" : "Show citations"}
                  </Button>
                  {open ? (
                    <div className="mt-3 grid grid-cols-1 gap-3 md:grid-cols-2">
                      {finding.clauses.map((clause, index) => (
                        <figure
                          key={`${clause.number}-${index}`}
                          className="min-w-0 border-l-2 border-primary bg-accent/60 p-3"
                        >
                          <figcaption className="flex flex-wrap items-baseline gap-2">
                            <span className="font-mono text-sm">{clause.number}</span>
                            <Badge
                              variant={
                                clause.system === "dfars" ? "dfars" : clause.system === "far" ? "far" : "default"
                              }
                            >
                              {SYSTEM_LABEL[clause.system]}
                            </Badge>
                            {clause.quote_verified ? (
                              <span className="text-xs text-ok">quote in corpus</span>
                            ) : (
                              <span className="text-xs text-danger">quote not in corpus</span>
                            )}
                          </figcaption>
                          {clause.title !== clause.quote ? (
                            <p className="mt-1 text-xs leading-5 text-muted [overflow-wrap:anywhere]">
                              {clause.title}
                            </p>
                          ) : null}
                          <blockquote className="mt-2 text-sm leading-6 [overflow-wrap:anywhere]">
                            {clause.quote}
                          </blockquote>
                        </figure>
                      ))}
                    </div>
                  ) : null}
                </CardContent>
              </Card>
            </li>
          );
        })}
      </ol>
      {visible.length === 0 ? (
        <p className="mt-4 text-sm text-muted">No findings match these filters.</p>
      ) : null}
    </section>
  );
}
