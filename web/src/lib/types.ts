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

export type LiveRun = {
  run: number;
  file: string;
  max_tokens: number;
  finish_reason: string;
  prompt_tokens: number;
  completion_tokens: number;
  reasoning_tokens: number;
  cached_tokens: number;
  latency_s: number;
  ttfb_content_s: number | null;
  true_conflicts: number;
  notes: number;
  conflicts_plus_notes: number;
  class_deviations: number;
  flowdowns: number;
  silent_ibr: number;
  findings_excluding_notes: number;
  clauses_cited: number;
  clauses_verified: number;
  clause_verification_rate: number;
  quotes_nonnull: number;
  quotes_null: number;
  quotes_strict: number;
  quotes_lenient: number;
  quotes_not_found: number;
  quotes_wrong_source: number;
  quote_strict_rate: number;
  quote_lenient_rate: number;
};

export type LiveArmMetric =
  | "prompt_tokens"
  | "completion_tokens"
  | "reasoning_tokens"
  | "latency_s"
  | "true_conflicts"
  | "notes"
  | "class_deviations"
  | "flowdowns"
  | "silent_ibr_traps"
  | "findings_excluding_notes"
  | "clause_verification_rate"
  | "quote_match_rate_strict"
  | "quote_match_rate_lenient";

export type LiveArm = {
  id: string;
  label: string;
  description: string;
  prompt_version: "original" | "updated";
  n: number;
  mean: Record<LiveArmMetric, number>;
  range: Record<LiveArmMetric, number[]>;
  conflicts_plus_notes: number[];
  runs: LiveRun[];
};

export type LiveConflict = {
  id: string;
  reg_clause: string;
  maps_clauses: string[];
  why: string;
  reg_quote_null: boolean;
  maps_quote_null: boolean;
};

export type LiveConflictList = {
  conflicts: LiveConflict[];
  notes: LiveConflict[];
};

export type LiveOverlapPair = {
  jaccard_union: number;
  jaccard_consensus: number;
  mean_pairwise_run_jaccard: number;
  [recall: string]: number;
};

export type LiveOverlap = {
  within_arm_stability: Record<string, number>;
  cross_arm: Record<string, LiveOverlapPair>;
  fair_rag_vs_full_context_by_category: Record<string, LiveOverlapPair>;
};

export type LiveCrosswalkRow = {
  run: number;
  id: string;
  reg_clause: string[];
  maps_clauses: string[];
  found_same_clause: boolean;
  found_same_part: boolean;
  why_head: string;
};

export type LiveRetrieval = {
  chunking: string;
  pool_sections: Record<string, number>;
  cited_sections: number;
  cited_tokens: number;
  prescription_sections: number;
  prescription_tokens: number;
  reranked_sections: number;
  reranked_tokens: number;
  candidate_pool_sections: number;
  pairs_scored: number;
  reranker: string;
  reranker_library: string;
  sections_in_context: number;
};

export type LiveBenchmark = {
  schema_version: number;
  solicitation: string;
  amendment: string;
  model: string;
  temperature: number;
  window_tokens: number;
  sources: string[];
  method: Record<string, string>;
  arms: LiveArm[];
  naive_bm25_constraints: string[];
  fair_rag_retrieval: LiveRetrieval;
  overlap: {
    by_clause_number: LiveOverlap;
    by_finding_class: LiveOverlap;
  };
  crosswalk: {
    full_context_vs_fair_rag: LiveCrosswalkRow[];
    fair_rag_vs_full_context: LiveCrosswalkRow[];
  };
  retrieval_misses: string[];
  conflict_lists: Record<string, LiveConflictList>;
  caveats: { id: string; text: string }[];
  option_b?: OptionB;
};

export type QuoteStats = {
  quotes: number;
  null: number;
  null_rate: number | null;
  declared_strict: number | null;
  declared_lenient: number | null;
  any_strict: number | null;
  any_lenient: number | null;
};

export type OptionBArm = {
  id: string;
  label: string;
  n: number;
  mean: Record<string, number>;
  runs: Record<string, number | null>[];
  quotes: QuoteStats;
};

export type OptionBOverlap = Record<string, Record<string, number | null>>;

export type GoldScore = {
  mean_recall: number;
  pooled_recall: number;
  pooled_recall_ci95: number[];
  union_recall: number;
  union_ci95: number[];
  consensus_recall: number;
  consensus_ci95: number[];
  mean_precision_planted_anchored: number | null;
  mean_recall_incl_notes?: number;
  union_recall_incl_notes?: number;
  per_defect_hits: Record<string, number>;
  runs: { run: string; recall: number; recall_ci95: number[]; precision_planted_anchored: number | null; found: string[] }[];
};

export type OptionB = {
  schema: number;
  x1: {
    arms: (QuoteStats & { label: string; after_strict: number | null; after_lenient: number | null })[];
    repair: Record<string, number>;
  };
  x2: { arms: OptionBArm[]; overlap: { by_clause_number: OptionBOverlap; by_finding_class: OptionBOverlap }; legacy: (Omit<OptionBArm, "id">)[] };
  x3: {
    solicitation: string;
    manifest: Record<string, unknown>;
    retrieval_v2: Record<string, unknown>;
    arms: OptionBArm[];
    overlap: { by_clause_number: OptionBOverlap; by_finding_class: OptionBOverlap };
  };
  x5: {
    gold_defects: number;
    types: Record<string, number>;
    arms: (OptionBArm & { gold: GoldScore })[];
    defects: { defect_id: string; clause_number: string; defect_type: string; reg_citation: string; marker: string }[];
  };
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
