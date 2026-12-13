"use client";

import { useState } from "react";

import { Button } from "@/components/ui/button";
import { analyze, systemFor, verifyQuote } from "@/lib/engine";
import type { ClauseRecord, Finding, FindingKind, Rule } from "@/lib/types";

const KINDS = new Set<FindingKind>(["conflict", "class_deviation", "flowdown", "silent_ibr"]);

type LiveClause = { number: string; quote: string };
type LiveFinding = {
  id: string;
  kind: string;
  title: string;
  summary: string;
  clauses: LiveClause[];
};

export function AnalyzePanel({
  exhibit,
  clauses,
  baseline,
  rules,
  onFindings,
}: {
  exhibit: string;
  clauses: ClauseRecord[];
  baseline: string[];
  rules: Rule[];
  onFindings: (result: { provenance: string; findings: Finding[]; quotesChecked: number; quotesFailed: number }) => void;
}) {
  const [text, setText] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [status, setStatus] = useState("The key stays in this tab's memory. It is not written to storage.");
  const [busy, setBusy] = useState(false);

  function runLocal(source: string) {
    const findings = analyze(source, clauses, baseline, rules);
    const quotesChecked = findings.reduce((sum, finding) => sum + finding.clauses.length, 0);
    onFindings({
      provenance: "Local clause engine",
      findings,
      quotesChecked,
      quotesFailed: 0,
    });
    setStatus(`Local clause engine returned ${findings.length} findings. This is not a Savant 1.4 call.`);
  }

  async function runLive() {
    setBusy(true);
    setStatus("Calling SubQ Savant 1.4. The key is sent once with this request and is not stored.");
    try {
      const response = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ apiKey, solicitation: text }),
      });
      const payload = (await response.json()) as {
        error?: string;
        findings?: LiveFinding[];
      };
      if (!response.ok || payload.error) {
        setStatus(payload.error ?? "The live call failed.");
        return;
      }
      const clauseByNumber = new Map(clauses.map((clause) => [clause.number, clause]));
      const findings: Finding[] = [];
      for (const item of payload.findings ?? []) {
        if (!KINDS.has(item.kind as FindingKind)) continue;
        const citations = (item.clauses ?? []).map((clause) => {
          const stored = clauseByNumber.get(clause.number);
          const verified = verifyQuote(clause.quote, text, stored?.text);
          return {
            number: clause.number,
            title: stored?.title ?? clause.number,
            system: stored?.system ?? systemFor(clause.number),
            quote: clause.quote,
            quote_verified: verified,
          };
        });
        findings.push({
          id: item.id,
          kind: item.kind as FindingKind,
          severity: "medium",
          title: item.title,
          summary: item.summary,
          clauses: citations,
          flowdown: null,
          deviation: null,
        });
      }
      const quotesChecked = findings.reduce((sum, finding) => sum + finding.clauses.length, 0);
      const quotesFailed = findings.reduce(
        (sum, finding) => sum + finding.clauses.filter((clause) => !clause.quote_verified).length,
        0,
      );
      onFindings({
        provenance: "SubQ Savant 1.4, quotes checked against the upload and the bundled clause texts",
        findings,
        quotesChecked,
        quotesFailed,
      });
      setApiKey("");
      setStatus(
        `Savant 1.4 returned ${findings.length} findings. ${quotesFailed} quotes were not in the upload or the bundled clause texts. The call sent those texts, not a fresh FAR download. The key was cleared from this tab.`,
      );
    } catch {
      setStatus("The live call failed before a response arrived.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section id="analyze" className="scroll-mt-20">
      <h2 className="font-display text-3xl">Analyze a solicitation</h2>
      <p className="mt-2 max-w-3xl text-sm leading-6 text-muted">
        Leave the key blank to run the same local engine on pasted text. A live call uses your SubQ key for
        that request only. The benchmark above stays the committed exhibit run.
      </p>
      <label className="mt-4 block text-sm" htmlFor="solicitation">
        Solicitation text
      </label>
      <textarea
        id="solicitation"
        value={text}
        onChange={(event) => setText(event.target.value)}
        className="mt-1 min-h-40 w-full rounded-md border border-border bg-card p-3 text-sm leading-6"
        spellCheck={false}
      />
      <div className="mt-3 flex flex-wrap gap-2">
        <Button type="button" variant="outline" onClick={() => setText(exhibit)}>
          Load the MAPS exhibit
        </Button>
        <Button type="button" onClick={() => runLocal(text)} disabled={text.trim().length === 0}>
          Run local engine
        </Button>
      </div>
      <form
        className="mt-4"
        autoComplete="off"
        onSubmit={(event) => {
          event.preventDefault();
          if (!busy && apiKey.trim() && text.trim()) void runLive();
        }}
      >
        <label className="block text-sm" htmlFor="subq-key">
          SubQ API key
        </label>
        <input
          id="subq-key"
          type="password"
          name="subq-api-key"
          autoComplete="off"
          spellCheck={false}
          value={apiKey}
          onChange={(event) => setApiKey(event.target.value)}
          className="mt-1 w-full max-w-md rounded-md border border-border bg-card px-3 py-2 font-mono text-sm"
        />
        <div className="mt-3 flex flex-wrap gap-2">
          <Button type="submit" disabled={busy || apiKey.trim().length === 0 || text.trim().length === 0}>
            Run Savant 1.4
          </Button>
          <Button type="button" variant="ghost" onClick={() => setApiKey("")}>
            Clear key
          </Button>
        </div>
      </form>
      <p className="mt-3 max-w-3xl text-sm leading-6 text-muted" role="status">
        {status}
      </p>
    </section>
  );
}
