import { NextResponse } from "next/server";

import clausesFile from "@/data/clauses.json";
import { chatBody, clauseAppendix, MAX_SOLICITATION_CHARS, redact, SUBQ_URL } from "@/lib/live";
import type { ClauseRecord } from "@/lib/types";

export async function POST(request: Request) {
  let body: { apiKey?: unknown; solicitation?: unknown };
  try {
    body = (await request.json()) as { apiKey?: unknown; solicitation?: unknown };
  } catch {
    return NextResponse.json({ error: "Send a JSON body." }, { status: 400 });
  }
  const apiKey = typeof body.apiKey === "string" ? body.apiKey.trim() : "";
  const solicitation = typeof body.solicitation === "string" ? body.solicitation : "";
  if (!apiKey) {
    return NextResponse.json({ error: "Add a SubQ API key to run a live call." }, { status: 400 });
  }
  if (solicitation.trim().length === 0 || solicitation.length > MAX_SOLICITATION_CHARS) {
    return NextResponse.json(
      { error: "The solicitation text is empty or longer than 500,000 characters." },
      { status: 400 },
    );
  }
  const appendix = clauseAppendix(clausesFile.clauses as ClauseRecord[]);
  try {
    const response = await fetch(SUBQ_URL, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${apiKey}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(chatBody(solicitation, appendix)),
    });
    const raw = await response.text();
    if (!response.ok) {
      return NextResponse.json({ error: redact(raw, apiKey).slice(0, 500) }, { status: 502 });
    }
    let content = "";
    try {
      const parsed = JSON.parse(raw) as { choices?: { message?: { content?: string } }[] };
      content = parsed.choices?.[0]?.message?.content ?? "";
    } catch {
      return NextResponse.json({ error: "Savant returned text that is not JSON." }, { status: 502 });
    }
    if (!content) {
      return NextResponse.json({ error: "Savant returned an empty message." }, { status: 502 });
    }
    let findings: unknown = [];
    try {
      const decoded = JSON.parse(content) as { findings?: unknown };
      findings = decoded.findings ?? [];
    } catch {
      return NextResponse.json({ error: "Savant returned text that is not JSON." }, { status: 502 });
    }
    return NextResponse.json({ findings });
  } catch (error) {
    const message = error instanceof Error ? error.message : "The SubQ request failed.";
    return NextResponse.json({ error: redact(message, apiKey) }, { status: 502 });
  }
}
