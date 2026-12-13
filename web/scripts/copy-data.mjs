import { copyFileSync, existsSync, mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const webRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const repoRoot = resolve(webRoot, "..");
const source = resolve(repoRoot, "data");
const dest = resolve(webRoot, "src/data");

if (!existsSync(resolve(source, "analysis.json"))) {
  if (existsSync(resolve(dest, "analysis.json"))) {
    process.stdout.write("using committed web/src/data\n");
    process.exit(0);
  }
  process.stderr.write("data/analysis.json is missing\n");
  process.exit(1);
}

mkdirSync(dest, { recursive: true });
const files = [
  "analysis.json",
  "clauses.json",
  "rules.json",
  "budget.json",
  "baseline_numbers.json",
  "maps-live-benchmark.json",
];
for (const name of files) {
  copyFileSync(resolve(source, name), resolve(dest, name));
}
copyFileSync(
  resolve(source, "solicitations/maps-exhibit.txt"),
  resolve(dest, "maps-exhibit.txt"),
);
process.stdout.write("copied data into web/src/data\n");
