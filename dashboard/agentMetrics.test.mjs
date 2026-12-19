import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import {parseRun} from "./src/agentMetrics.ts";

const input = readFileSync(0, "utf8").replace(/^\uFEFF/, "");
const raw = JSON.parse(input);
const run = parseRun(input);
assert.equal(run.all.total, 20);
assert.equal(run.all.passed, raw.overall.passed);
assert.equal(run.all.p95, raw.overall.p95_ms);
assert.equal(run.all.p50, raw.overall.p50_ms);
assert.deepEqual(run.groups.map(g => g.total), [6,4,6,4]);
for (const change of [
  r => r.cases.pop(), r => r.cases.reverse(), r => r.cases[0].elapsed_ns = -1,
  r => r.cases[0].status = "private", r => r.cases[1] = r.cases[0],
  r => r.publication = "READY", r => r.mode = "LIVE", r => r.overall.passed = 25,
]) {
  const modified = structuredClone(raw);
  change(modified);
  assert.throws(() => parseRun(JSON.stringify(modified)));
}
assert.throws(() => parseRun(" ".repeat(65537)));
raw.cases.forEach((r, i) => { r.elapsed_ns = (i+1)*1e6; r.status = i ? "PASS" : "ERROR"; });
raw.overall.passed = 19;
raw.overall.failed = 1;
raw.note = "private marker";
const mixed = parseRun(JSON.stringify(raw));
assert.equal(mixed.all.p50, 10);
assert.equal(mixed.all.p95, 19);
assert.equal(mixed.failures.length, 1);
assert(!JSON.stringify(mixed).includes("private marker"));
console.log("Dashboard metrics checks passed");
