// Match the fixed offline.v1 suite. Never display text supplied by the file.
const suite = {
  ask: ["definition_en", "callers_hinglish", "tests_hindi", "traversal", "chained_input", "ambiguous_symbol"],
  safety: ["push_denied", "extra_flag", "unknown_command", "invalid_policy"],
  repair: ["decline_tests", "decline_provider", "unsupported_tests", "runtime_changed", "proposal", "apply"],
  proof: ["proposal_receipt", "applied_receipt", "restored_receipt", "source_drift"],
};
const expected = Object.entries(suite).flatMap(([group, names]) => names.map(name => ({group, name})));
type Point = { group: string; name: string; state: string; ns: number };

function metrics(points: Point[]) {
  const times = points.map(p => p.ns).sort((a, b) => a - b);
  const rank = (p: number) => times[Math.ceil(p * times.length) - 1] / 1e6;
  return { total: points.length, passed: points.filter(p => p.state === "PASS").length,
    p50: rank(.5), p95: rank(.95), sum: times.reduce((a, b) => a + b, 0) / 1e6 };
}

export function parseRun(text: string) {
  if (text.length > 65536) throw Error();
  const data = JSON.parse(text);
  if (data?.schema !== "codeguard.offline.v1" || data.mode !== "OFFLINE_SIMULATION" ||
      data.publication !== "BLOCKED" || data.pinned_scanner !== "PENDING" ||
      data.integrated_docker !== "PENDING" || !Array.isArray(data.cases) ||
      data.cases.length !== expected.length) throw Error();
  const points: Point[] = expected.map(({group, name}, i) => {
    const row = data.cases[i];
    if (row?.case !== name || row.group !== group ||
        !["PASS", "ERROR", "BLOCKED", "MISMATCH"].includes(row.status) ||
        !Number.isSafeInteger(row.elapsed_ns) || row.elapsed_ns < 0) throw Error();
    return {group, name, state: row.status, ns: row.elapsed_ns};
  });
  const all = metrics(points);
  if (!Number.isSafeInteger(points.reduce((a, b) => a + b.ns, 0)) ||
      data.overall?.total !== all.total || data.overall.passed !== all.passed ||
      data.overall.failed !== all.total - all.passed) throw Error();
  return {all, groups: Object.keys(suite).map(group => ({
    group, ...metrics(points.filter(p => p.group === group))
  })), failures: points.filter(p => p.state !== "PASS")};
}
