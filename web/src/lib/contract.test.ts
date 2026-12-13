import { readFileSync } from "node:fs";
import path from "node:path";

import { describe, expect, it } from "vitest";

import analysis from "@/data/analysis.json";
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
