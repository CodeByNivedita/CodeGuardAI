"""Aggregate only complete, ordered observations with fixed labels."""
from collections import Counter

from benchmarks.scenarios import CASES

STATES = ("PASS", "MISMATCH", "ERROR", "BLOCKED")


def metrics(rows):
    times = sorted(row["elapsed_ns"] for row in rows)
    n = len(times)
    counts = Counter(row["status"] for row in rows)

    def percentile(p):
        return round(times[(p*n + 99)//100 - 1] / 1_000_000, 6)

    return dict(total=n, passed=counts["PASS"], failed=n-counts["PASS"],
                success_pct=round(100*counts["PASS"]/n, 2),
                failures={key: counts[key] for key in STATES[1:]},
                total_ms=round(sum(times)/1_000_000, 6),
                p50_ms=percentile(50), p95_ms=percentile(95))


def summarize(observations):
    if type(observations) is not list or len(observations) != len(CASES):
        raise ValueError("Incomplete suite")
    rows = []
    for case, item in zip(CASES, observations):
        if type(item) is not tuple or len(item) != 3:
            raise ValueError("Invalid observation")
        name, state, elapsed = item
        if not (type(name) is str and name == case[1] and type(state) is str
                and state in STATES and type(elapsed) is int and 0 <= elapsed < 2**63):
            raise ValueError("Invalid observation")
        rows.append(dict(group=case[0], case=name, status=state, elapsed_ns=elapsed))
    groups = {group: metrics([r for r in rows if r["group"] == group])
              for group in dict.fromkeys(group for group, _ in CASES)}
    return dict(schema="codeguard.offline.v1", mode="OFFLINE_SIMULATION",
                publication="BLOCKED", pinned_scanner="PENDING", integrated_docker="PENDING",
                overall=metrics(rows), groups=groups, cases=rows)


def render(report, language):
    heading, passed, failed, timing = {
        "English": ("Offline simulation", "passed", "failed", "case time"),
        "Hinglish": ("Offline simulation", "pass hue", "fail hue", "case ka samay"),
        "Hindi": ("ऑफ़लाइन अभ्यास", "सफल", "विफल", "समय"),
    }[language]
    lines = [heading + " | LIVE PUBLICATION BLOCKED | Gitleaks + Docker PENDING"]
    for group, row in [*report["groups"].items(), ("TOTAL", report["overall"])]:
        lines.append(f"{group} | {passed} {row['passed']}/{row['total']} ({row['success_pct']}%)"
                     f" | {failed} {row['failed']} | {timing} p50 {row['p50_ms']:.3f} ms"
                     f" p95 {row['p95_ms']:.3f} ms | sum {row['total_ms']:.3f} ms")
    for row in report["cases"]:
        if row["status"] != "PASS":
            lines.append(row["case"] + " | " + row["status"])
    return "\n".join(lines)
