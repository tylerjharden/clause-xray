import type { ClauseRecord } from "@/lib/types";

export const SUBQ_URL = "https://api.subq.ai/v1/chat/completions";
export const SUBQ_MODEL = "subq-savant-1.4";
export const SUBQ_TEMPERATURE = 1 as const;
export const SUBQ_REASONING = "high" as const;
export const MAX_SOLICITATION_CHARS = 500_000;

const RESPONSE_FORMAT = {
  type: "json_schema",
  json_schema: {
    name: "clause_findings",
    strict: true,
    schema: {
      type: "object",
      additionalProperties: false,
      required: ["findings"],
      properties: {
        findings: {
          type: "array",
          items: {
            type: "object",
            additionalProperties: false,
            required: ["id", "kind", "title", "summary", "clauses"],
            properties: {
              id: { type: "string" },
              kind: {
                type: "string",
                enum: ["conflict", "class_deviation", "flowdown", "silent_ibr"],
              },
              title: { type: "string" },
              summary: { type: "string" },
              clauses: {
                type: "array",
                items: {
                  type: "object",
                  additionalProperties: false,
                  required: ["number", "quote"],
                  properties: {
                    number: { type: "string" },
                    quote: { type: "string" },
                  },
                },
              },
            },
          },
        },
      },
    },
  },
} as const;

export function redact(text: string, secret: string): string {
  if (!secret) return text;
  return text.split(secret).join("[redacted]");
}

export function clauseAppendix(clauses: ClauseRecord[]): string {
  return clauses.map((clause) => `${clause.number} ${clause.title}\n${clause.text}`).join("\n\n");
}

export function chatBody(solicitation: string, appendix: string) {
  if (SUBQ_TEMPERATURE !== 1) {
    throw new Error("Savant 1.4 accepts temperature 1 only");
  }
  return {
    model: SUBQ_MODEL,
    temperature: SUBQ_TEMPERATURE,
    reasoning_effort: SUBQ_REASONING,
    max_tokens: 4096,
    response_format: RESPONSE_FORMAT,
    messages: [
      {
        role: "system",
        content:
          "Quote only text that appears in the user message. Return findings for cross-clause conflicts, class deviations, flowdowns, and incorporated-by-reference duties that the clause title does not state.",
      },
      {
        role: "user",
        content: `SOLICITATION\n${solicitation}\n\nCLAUSE TEXT\n${appendix}`,
      },
    ],
  };
}
