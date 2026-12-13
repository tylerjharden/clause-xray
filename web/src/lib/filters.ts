import type { Finding } from "@/lib/types";

export const FILTERS = [
  { id: "conflict", label: "Conflicts" },
  { id: "class_deviation", label: "Class deviations" },
  { id: "flowdown", label: "Flowdowns" },
  { id: "mandatory_flowdown", label: "Mandatory flowdowns" },
  { id: "silent_ibr", label: "Silent IBR risks" },
] as const;

export type FilterId = (typeof FILTERS)[number]["id"];

export function findingVisible(finding: Finding, selected: ReadonlySet<string>): boolean {
  if (finding.kind === "flowdown") {
    const allFlowdowns = selected.has("flowdown");
    const mandatoryOnly =
      selected.has("mandatory_flowdown") && finding.flowdown?.obligation === "mandatory";
    return allFlowdowns || mandatoryOnly;
  }
  return selected.has(finding.kind);
}
