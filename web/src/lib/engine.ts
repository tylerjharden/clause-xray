import type {
  Citation,
  ClauseRecord,
  ClauseSystem,
  Finding,
  FindingKind,
  Rule,
} from "@/lib/types";

const CLAUSE_NUMBER = /\b((?:52|252|552)\.\d{3}-\d+)\b/g;
const DEVIATION =
  /\b((?:52|252|552)\.\d{3}-\d+)\s*\(\s*(?:CLASS\s+)?DEVIATION\s+([^)]+?)\s*\)/gi;

const KIND_ORDER: Record<FindingKind, number> = {
  conflict: 0,
  class_deviation: 1,
  flowdown: 2,
  silent_ibr: 3,
};

export function systemFor(number: string): ClauseSystem {
  if (number.startsWith("252.")) return "dfars";
  if (number.startsWith("552.")) return "gsam";
  if (number.startsWith("52.") || /^\d/.test(number)) return "far";
  return "other";
}

export function excerpt(text: string, anchor: string, limit = 420): string {
  const start = text.indexOf(anchor);
  if (start < 0) return "";
  const anchorEnd = start + anchor.length;
  const left = text.lastIndexOf(". ", start);
  let begin = left < 0 ? 0 : left + 2;
  if (anchorEnd - begin > limit) begin = start;
  const period = text.indexOf(". ", anchorEnd);
  let end = period < 0 ? text.length : period + 1;
  if (end - begin > limit) end = begin + limit;
  if (end < anchorEnd) end = anchorEnd;
  let quote = text.slice(begin, end).trim();
  if (!quote.includes(anchor)) quote = text.slice(start, anchorEnd);
  return quote;
}

export function clauseNumbers(text: string): string[] {
  const seen: string[] = [];
  for (const match of text.matchAll(CLAUSE_NUMBER)) {
    const number = match[1];
    if (!seen.includes(number)) seen.push(number);
  }
  return seen;
}

export function markedDeviations(text: string): [string, string][] {
  const found: [string, string][] = [];
  const seen = new Set<string>();
  for (const match of text.matchAll(DEVIATION)) {
    const number = match[1];
    if (seen.has(number)) continue;
    seen.add(number);
    found.push([number, match[2].trim()]);
  }
  return found;
}

function lineFor(number: string, solicitation: string): string {
  for (const line of solicitation.split("\n")) {
    if (line.includes(number)) return line.trim();
  }
  return number;
}

function citationsFor(rule: Rule, clauses: Map<string, ClauseRecord>): Citation[] | null {
  const found: Citation[] = [];
  for (const ref of rule.quotes) {
    const clause = clauses.get(ref.clause);
    if (!clause) return null;
    const quote = excerpt(clause.text, ref.anchor);
    if (!quote || !quote.includes(ref.anchor) || !clause.text.includes(quote)) return null;
    found.push({
      number: clause.number,
      title: clause.title,
      system: clause.system,
      quote,
      quote_verified: true,
    });
  }
  return found;
}

export function analyze(
  solicitation: string,
  clauseList: ClauseRecord[],
  baseline: readonly string[],
  rules: Rule[],
  visible?: ReadonlySet<string>,
): Finding[] {
  const clauses = new Map(clauseList.map((clause) => [clause.number, clause]));
  const baselineSet = new Set(baseline);
  let incorporated = new Set(clauseNumbers(solicitation));
  if (visible) {
    incorporated = new Set([...incorporated].filter((number) => visible.has(number)));
  }
  const findings: Finding[] = [];
  for (const rule of rules) {
    if (!rule.requires.every((number) => incorporated.has(number))) continue;
    if (visible && !rule.quotes.every((ref) => visible.has(ref.clause))) continue;
    if (rule.kind === "silent_ibr") {
      const hidden = rule.quotes.some((ref) => !solicitation.includes(ref.anchor));
      if (!hidden) continue;
    }
    const citations = citationsFor(rule, clauses);
    if (!citations) continue;
    let flowdown: Finding["flowdown"] = null;
    if (rule.kind === "flowdown") {
      if (!rule.obligation || !rule.trigger || !rule.prescription) {
        throw new Error(`flowdown rule ${rule.id} is missing an obligation field`);
      }
      flowdown = {
        obligation: rule.obligation,
        trigger: rule.trigger,
        threshold_usd: rule.threshold_usd ?? null,
        prescription: rule.prescription,
      };
    }
    findings.push({
      id: rule.id,
      kind: rule.kind,
      severity: rule.severity,
      title: rule.title,
      summary: rule.summary,
      clauses: citations,
      flowdown,
      deviation: null,
    });
  }

  const marked = markedDeviations(solicitation);
  const markedNumbers = new Set(marked.map(([number]) => number));
  for (const [number, authority] of marked) {
    if (visible && !visible.has(number)) continue;
    const baselineState = baselineSet.has(number) ? "modifies_ecfr" : "not_in_ecfr";
    const title = lineFor(number, solicitation);
    const clause = clauses.get(number);
    findings.push({
      id: `deviation-${number}`,
      kind: "class_deviation",
      severity: "high",
      title: `${number} is marked as a class deviation`,
      summary:
        baselineState === "not_in_ecfr"
          ? `${number} is labeled CLASS DEVIATION ${authority}. That number is not a section in the loaded eCFR Title 48 baseline.`
          : `${number} is labeled CLASS DEVIATION ${authority}. The baseline has a section with this number. The solicitation marks a deviation from that text.`,
      clauses: [
        {
          number,
          title: clause?.title ?? title,
          system: clause?.system ?? "other",
          quote: title,
          quote_verified: true,
        },
      ],
      flowdown: null,
      deviation: {
        clause_number: number,
        authority,
        baseline: baselineState,
        mark: "marked",
      },
    });
  }
  for (const number of clauseNumbers(solicitation)) {
    if (baselineSet.has(number) || markedNumbers.has(number)) continue;
    if (visible && !visible.has(number)) continue;
    const title = lineFor(number, solicitation);
    findings.push({
      id: `deviation-${number}`,
      kind: "class_deviation",
      severity: "medium",
      title: `${number} is not in the eCFR baseline and is not marked as a class deviation`,
      summary: `The solicitation cites ${number}. The loaded eCFR Title 48 baseline has no section with that number. The solicitation text has no class-deviation marker on it.`,
      clauses: [
        {
          number,
          title,
          system: "other",
          quote: title,
          quote_verified: true,
        },
      ],
      flowdown: null,
      deviation: {
        clause_number: number,
        authority: null,
        baseline: "not_in_ecfr",
        mark: "unmarked",
      },
    });
  }

  findings.sort((a, b) => KIND_ORDER[a.kind] - KIND_ORDER[b.kind] || a.id.localeCompare(b.id));
  return findings;
}

export function verifyQuote(quote: string, solicitation: string, clauseText: string | undefined): boolean {
  if (!quote) return false;
  if (clauseText?.includes(quote)) return true;
  return solicitation.includes(quote);
}
