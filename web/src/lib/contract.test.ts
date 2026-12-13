import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import analysis from "@/data/analysis.json";
import live from "@/data/maps-live-benchmark.json";
import baseline from "@/data/baseline_numbers.json";
import budgetFile from "@/data/budget.json";
import clausesFile from "@/data/clauses.json";
import rulesFile from "@/data/rules.json";
import { gaugeSegments, planningTotals } from "@/lib/budget";
import { analyze } from "@/lib/engine";
import { findingVisible } from "@/lib/filters";
import { chatBody, redact, SUBQ_MODEL, SUBQ_TEMPERATURE } from "@/lib/live";
import type { Analysis, ClauseRecord, Rule } from "@/lib/types";

const bundle = analysis as Analysis;

describe("planning budget", () => {
  it("puts the remainder of the window in headroom", () => {
    const totals = planningTotals(bundle.budget);
    expect(totals.loaded).toBe(2_205_000);
    expect(totals.headroom).toBe(1_795_000);
    expect(totals.loaded + totals.headroom).toBe(bundle.budget.window_tokens);
    const segments = gaugeSegments(bundle.budget);
    expect(segments.reduce((sum, segment) => sum + segment.tokens, 0)).toBe(bundle.budget.window_tokens);
    expect(budgetFile.note.length).toBeGreaterThan(0);
  });
});

describe("local engine", () => {
  it("matches the committed exhibit findings quote for quote", () => {
    const exhibit = readFileSync(path.join(process.cwd(), "src/data/maps-exhibit.txt"), "utf8");
    const fresh = analyze(
      exhibit,
      clausesFile.clauses as ClauseRecord[],
      baseline as string[],
      rulesFile.rules as Rule[],
    );
    expect(fresh).toEqual(bundle.findings);
  });
});

describe("filters", () => {
  it("can show only mandatory flowdowns", () => {
    const selected = new Set(["mandatory_flowdown"]);
    const visible = bundle.findings.filter((finding) => findingVisible(finding, selected));
    expect(visible.length).toBeGreaterThan(0);
    expect(visible.every((finding) => finding.flowdown?.obligation === "mandatory")).toBe(true);
    expect(visible.some((finding) => finding.kind === "conflict")).toBe(false);
  });
});

describe("live request", () => {
  it("sends temperature 1 and strips the key from errors", () => {
    const body = chatBody("see 52.212-4", "52.212-4 text");
    expect(body.model).toBe(SUBQ_MODEL);
    expect(body.temperature).toBe(1);
    expect(SUBQ_TEMPERATURE).toBe(1);
    expect(body.reasoning_effort).toBe("high");
    const secret = "sk-test-secret-value";
    expect(redact(`401 ${secret} rejected`, secret)).not.toContain(secret);
    expect(JSON.stringify(body)).not.toContain(secret);
  });
});

describe("live MAPS benchmark", () => {
  it("reads the cached Savant 1.4 arms", () => {
    expect(live.model).toBe("subq-savant-1.4");
    expect(live.temperature).toBe(1);
    expect(live.arms.map((arm) => arm.id)).toEqual([
      "full_context",
      "fair_rag",
      "original_full_context",
      "naive_bm25_k20",
      "naive_bm25_k100",
    ]);
    const arms = Object.fromEntries(live.arms.map((arm) => [arm.id, arm]));
    const full = arms.full_context;
    expect(full.label).toBe("Full Context (n=3, updated prompt)");
    expect(full.n).toBe(3);
    expect(full.mean.prompt_tokens).toBe(2_214_239);
    expect(full.mean.true_conflicts).toBe(3);
    expect(full.mean.notes).toBe(9.3333);
    expect(full.conflicts_plus_notes).toEqual([11, 13]);
    expect(full.mean.class_deviations).toBe(16.3333);
    expect(full.mean.flowdowns).toBe(22);
    expect(full.mean.silent_ibr_traps).toBe(15);
    expect(full.mean.clause_verification_rate).toBe(1);
    expect(full.mean.quote_match_rate_strict).toBe(0.8842);
    expect(full.mean.quote_match_rate_lenient).toBe(0.9021);
    expect(full.mean.latency_s).toBe(760.2533);
    const rag = arms.fair_rag;
    expect(rag.label).toBe("Fair RAG + BAAI/bge-reranker-base (n=3, updated prompt)");
    expect(rag.mean.prompt_tokens).toBe(523_660);
    expect(rag.mean.true_conflicts).toBe(7);
    expect(rag.mean.notes).toBe(8);
    expect(rag.mean.class_deviations).toBe(14);
    expect(rag.mean.flowdowns).toBe(26.6667);
    expect(rag.mean.silent_ibr_traps).toBe(14);
    expect(rag.mean.clause_verification_rate).toBe(1);
    expect(rag.mean.quote_match_rate_strict).toBe(0.969);
    expect(rag.mean.quote_match_rate_lenient).toBe(0.9762);
    expect(rag.mean.latency_s).toBe(677.24);
    const original = arms.original_full_context;
    expect(original.label).toBe("Original Full Context (n=1, original prompt)");
    expect(original.mean.prompt_tokens).toBe(2_214_150);
    expect(original.mean.true_conflicts).toBe(9);
    expect(original.mean.notes).toBe(1);
    expect(original.mean.class_deviations).toBe(35);
    expect(original.mean.flowdowns).toBe(52);
    expect(original.mean.silent_ibr_traps).toBe(15);
    expect(original.mean.clause_verification_rate).toBe(0.9804);
    expect(original.mean.quote_match_rate_strict).toBe(0.6954);
    expect(original.mean.quote_match_rate_lenient).toBe(0.8609);
    expect(original.mean.latency_s).toBe(322.49);
    const k20 = arms.naive_bm25_k20;
    expect(k20.label).toBe("Naive BM25 baseline (k=20, n=1)");
    expect(k20.mean.prompt_tokens).toBe(23_506);
    expect(k20.mean.true_conflicts).toBe(2);
    expect(k20.mean.notes).toBe(0);
    expect(k20.mean.latency_s).toBe(419.49);
    const k100 = arms.naive_bm25_k100;
    expect(k100.label).toBe("Naive BM25 baseline (k=100, n=1)");
    expect(k100.mean.prompt_tokens).toBe(96_565);
    expect(k100.mean.true_conflicts).toBe(3);
    expect(k100.mean.quote_match_rate_strict).toBe(0.9836);
    expect(k100.mean.latency_s).toBe(479.75);
  });

  it("keeps true conflicts and notes apart", () => {
    const lists = live.conflict_lists;
    expect(lists.original_full_context.conflicts).toHaveLength(9);
    expect(lists.original_full_context.notes.map((item) => item.id)).toEqual(["C9"]);
    expect(lists.original_full_context.conflicts.map((item) => item.id)).not.toContain("C9");
    expect(lists.naive_bm25_k20.conflicts.map((item) => item.reg_clause)).toEqual(["52.244-6", "52.249-12"]);
    expect(lists.naive_bm25_k100.conflicts.map((item) => item.reg_clause)).toEqual([
      "52.204-8",
      "52.244-6",
      "52.223-23",
    ]);
    expect(live.naive_bm25_constraints.join(" ")).toContain("12,000-character");
    expect(live.naive_bm25_constraints.join(" ")).toContain("4 static category keyword queries");
  });

  it("reports overlap by clause number and by finding class", () => {
    const clause = live.overlap.by_clause_number;
    const cls = live.overlap.by_finding_class;
    const byClause = clause.cross_arm.fair_rag__vs__full_context;
    const byClass = cls.cross_arm.fair_rag__vs__full_context;
    expect(byClause.jaccard_union).toBe(0.3534);
    expect(byClause.jaccard_consensus).toBe(0.4559);
    expect(byClause.recall_of_fair_rag_consensus_by_full_context_union).toBe(0.7727);
    expect(byClause.recall_of_full_context_consensus_by_fair_rag_union).toBe(0.6364);
    expect(byClass.jaccard_union).toBe(0.5455);
    expect(byClass.jaccard_consensus).toBe(0.4894);
    expect(byClass.recall_of_fair_rag_consensus_by_full_context_union).toBe(0.8529);
    expect(byClass.recall_of_full_context_consensus_by_fair_rag_union).toBe(0.8333);
    expect(clause.within_arm_stability.full_context).toBe(0.4302);
    expect(clause.within_arm_stability.fair_rag).toBe(0.3825);
    expect(cls.within_arm_stability.full_context).toBe(0.5305);
    expect(cls.within_arm_stability.fair_rag).toBe(0.392);
    expect(cls.cross_arm.fair_rag__vs__naive_bm25_k20.recall_of_naive_bm25_k20_consensus_by_fair_rag_union).toBe(0.7778);
    expect(cls.cross_arm.fair_rag__vs__naive_bm25_k100.recall_of_naive_bm25_k100_consensus_by_fair_rag_union).toBe(0.92);
    expect(cls.cross_arm.full_context__vs__naive_bm25_k100.recall_of_full_context_consensus_by_naive_bm25_k100_union).toBe(0.4722);
  });

  it("states the caveats the numbers need", () => {
    expect(live.caveats.map((item) => item.id)).toEqual([
      "prompt-confound",
      "naive-constraints",
      "retrieval-misses",
      "same-clause-misses",
      "execution-notes",
      "unverified-numbers",
      "quote-shape",
      "warm-cache",
    ]);
    expect([...live.retrieval_misses].sort()).toEqual(["15.101-2", "15.305", "204.7503", "225.872-1", "232.501-1"]);
    expect(live.fair_rag_retrieval.sections_in_context).toBe(503);
    const text = live.caveats.map((item) => item.text).join(" ");
    expect(text).toContain("finish_reason=length");
    expect(text).toContain("1,800 s");
    const view = readFileSync(path.join(process.cwd(), "src/components/benchmark-view.tsx"), "utf8");
    expect(view).not.toContain("is not in these numbers");
  });
});

describe("key handling", () => {
  it("does not persist the key", () => {
    const files = [
      "src/components/analyze-panel.tsx",
      "src/app/api/analyze/route.ts",
      "src/lib/live.ts",
    ];
    for (const file of files) {
      const text = readFileSync(path.join(process.cwd(), file), "utf8");
      expect(text).not.toMatch(/localStorage|sessionStorage|document\.cookie/);
    }
  });
});
