import { gaugeSegments, planningTotals, type PlanningBudget } from "@/lib/budget";
import { formatTokens } from "@/lib/format";

const SEGMENT_CLASS = {
  far: "bg-far",
  dfars: "bg-dfars",
  solicitation: "bg-solicitation",
  headroom: "bg-headroom",
} as const;

export function Gauge({
  budget,
  note,
  measured,
}: {
  budget: PlanningBudget;
  note: string;
  measured: {
    encoding: string;
    solicitation_tokens: number;
    clause_store_tokens: number;
    baseline_sections: number;
    ecfr_date: string;
  };
}) {
  const totals = planningTotals(budget);
  const segments = gaugeSegments(budget);
  return (
    <section id="context" className="scroll-mt-20">
      <h2 className="font-display text-3xl">Context window</h2>
      <p className="mt-2 max-w-3xl text-sm leading-6 text-muted">
        One FAR, one DFARS, and one solicitation inside a {formatTokens(budget.window_tokens)}-token window.{" "}
        {note}
      </p>
      <div
        className="mt-5 flex h-8 overflow-hidden rounded-md border border-border"
        role="img"
        aria-label={`Planning load ${formatTokens(totals.loaded)} of ${formatTokens(budget.window_tokens)} tokens`}
      >
        {segments.map((segment) => (
          <div
            key={segment.id}
            className={SEGMENT_CLASS[segment.id]}
            style={{ width: `${(segment.tokens / budget.window_tokens) * 100}%` }}
            title={`${segment.label} ${formatTokens(segment.tokens)}`}
          />
        ))}
      </div>
      <dl className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        {segments.map((segment) => (
          <div key={segment.id} className="min-w-0 rounded-md border border-border bg-card p-3">
            <dt className="flex items-center gap-2 text-xs text-muted">
              <span className={`size-2.5 rounded-sm ${SEGMENT_CLASS[segment.id]}`} aria-hidden />
              {segment.label}
            </dt>
            <dd className="mt-1 font-mono text-sm tabular-nums">{formatTokens(segment.tokens)}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-3 font-mono text-sm tabular-nums">
        {formatTokens(totals.loaded)} loaded · {formatTokens(totals.headroom)} headroom ·{" "}
        {formatTokens(budget.window_tokens)} window
      </p>
      <p className="mt-2 max-w-3xl text-sm leading-6 text-muted">
        Measured on this exhibit with {measured.encoding}: solicitation {formatTokens(measured.solicitation_tokens)}{" "}
        tokens, clause store {formatTokens(measured.clause_store_tokens)} tokens,{" "}
        {formatTokens(measured.baseline_sections)} baseline sections from eCFR Title 48 on {measured.ecfr_date}.
        Those counts are not the planning budget.
      </p>
    </section>
  );
}
