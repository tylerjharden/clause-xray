export type FindingKind = "conflict" | "class_deviation" | "flowdown" | "silent_ibr";
export type Severity = "high" | "medium" | "low";
export type Obligation = "mandatory" | "conditional";
export type ClauseSystem = "far" | "dfars" | "gsam" | "other";
export type BaselineState = "not_in_ecfr" | "modifies_ecfr";
export type DeviationMark = "marked" | "unmarked";

export type Citation = {
  number: string;
  title: string;
  system: ClauseSystem;
  quote: string;
  quote_verified: boolean;
};

export type Flowdown = {
  obligation: Obligation;
  trigger: string;
  threshold_usd: number | null;
  prescription: string;
};

export type Deviation = {
  clause_number: string;
  authority: string | null;
  baseline: BaselineState;
  mark: DeviationMark;
};

export type Finding = {
  id: string;
  kind: FindingKind;
  severity: Severity;
  title: string;
  summary: string;
  clauses: Citation[];
  flowdown: Flowdown | null;
  deviation: Deviation | null;
};

export type Rule = {
  id: string;
  kind: FindingKind;
  severity: Severity;
  title: string;
  summary: string;
  requires: string[];
  quotes: { clause: string; anchor: string }[];
  obligation?: Obligation | null;
  trigger?: string | null;
  threshold_usd?: number | null;
  prescription?: string | null;
};

export type ClauseRecord = {
  number: string;
  title: string;
  system: ClauseSystem;
  text: string;
};

export type Budget = {
  window_tokens: number;
  far_tokens: number;
  dfars_tokens: number;
  solicitation_tokens: number;
  loaded_tokens: number;
  headroom_tokens: number;
};

export type Analysis = {
  schema_version: number;
  provenance: string;
  exhibit: boolean;
  solicitation: {
    number: string;
    amendment: string;
    title: string;
    agency: string;
    exhibit: boolean;
    note: string;
  };
  source: {
    ecfr_title: string;
    ecfr_date: string;
    parts: string[];
    prescriptions: string[];
  };
  budget: Budget;
  measured: {
    encoding: string;
    solicitation_tokens: number;
    clause_store_tokens: number;
    baseline_sections: number;
  };
  verification: {
    quotes_checked: number;
    quotes_failed: number;
  };
  findings: Finding[];
  benchmark: Benchmark;
};

export type BenchmarkMiss = {
  task: string;
  finding: string;
  retrieved: string[];
  reason: string;
};

export type BenchmarkMethod = {
  id: string;
  label: string;
  reader: string;
  k?: number;
  recall: number;
  conflict_recall: number;
  citation_accuracy: number;
  class_deviation_handling: number;
  context_tokens: number;
  window_fraction: number;
  latency: {
    runs: number;
    median_ms: number;
    min_ms: number;
    max_ms: number;
  };
  errors: number;
};

export type Benchmark = {
  encoding: string;
  primary_k: number;
  repeats: number;
  tasks: { id: string; question: string; expected: string[] }[];
  by_k: Record<
    string,
    {
      recall: number;
      conflict_recall: number;
      class_deviation_handling: number;
      misses: BenchmarkMiss[];
    }
  >;
  methods: BenchmarkMethod[];
  full_context_ids: string[];
  limiter: string;
  savant: {
    provenance: string;
    path: string;
    metrics: null | Record<string, unknown>;
    note: string;
  };
};
