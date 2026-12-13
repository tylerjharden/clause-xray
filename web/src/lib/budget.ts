export type PlanningBudget = {
  window_tokens: number;
  far_tokens: number;
  dfars_tokens: number;
  solicitation_tokens: number;
};

export type GaugeSegment = {
  id: "far" | "dfars" | "solicitation" | "headroom";
  label: string;
  tokens: number;
};

export function planningTotals(budget: PlanningBudget) {
  const loaded = budget.far_tokens + budget.dfars_tokens + budget.solicitation_tokens;
  const headroom = budget.window_tokens - loaded;
  return { loaded, headroom };
}

export function gaugeSegments(budget: PlanningBudget): GaugeSegment[] {
  const { headroom } = planningTotals(budget);
  return [
    { id: "far", label: "FAR", tokens: budget.far_tokens },
    { id: "dfars", label: "DFARS", tokens: budget.dfars_tokens },
    { id: "solicitation", label: "Solicitation", tokens: budget.solicitation_tokens },
    { id: "headroom", label: "Headroom", tokens: headroom },
  ];
}
