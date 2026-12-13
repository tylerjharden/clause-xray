import { readFileSync } from "node:fs";
import path from "node:path";

import { Workbench } from "@/components/workbench";
import analysis from "@/data/analysis.json";
import budget from "@/data/budget.json";
import type { Analysis } from "@/lib/types";

export default function Page() {
  const exhibit = readFileSync(path.join(process.cwd(), "src/data/maps-exhibit.txt"), "utf8");
  return <Workbench analysis={analysis as Analysis} exhibit={exhibit} budgetNote={budget.note} />;
}
