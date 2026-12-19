# Offline benchmark suite

From a trusted source checkout, use a separate terminal process with the existing
environment. The suite has no install step and adds no dependencies.

```powershell
python -B -m benchmarks --language Hinglish
python -B -m benchmarks --json
python -B -m pytest -q -rs tests/test_benchmark_suite.py tests/test_benchmark_report.py
```

The default language is English. Hindi and Hinglish are supported. JSON is a
separate run on stdout with stable English keys. No report is saved automatically.
No case names, paths, commands, model settings or approval tokens are accepted
as arguments. This is a source-only tool outside the installed agent CLI.

## What is exercised

Each case starts with a fresh temporary directory. Fixed expectations in
benchmarks/scenarios.py define a pass, including expected refusals and rollback.
The 20 scenarios have equal weight.

| Group | Cases | Expected behavior |
| --- | --- | --- |
| Ask | 6 | English definition, Hinglish callers and Hindi test references cite the fixture. Traversal and chained requests fail. Ambiguous code causes abstention. |
| Safety | 4 | Registry rejects push, extra status flag and unknown command. Independent policy evaluation denies a resolved action with invalid configuration. |
| Repair | 6 | Refuse worker or provider, deny unsupported tests, stop on runtime drift, preserve proposal bytes and apply an approved fixture repair. |
| Proof | 4 | Verify proposal, applied and restored receipts and detect source drift. |

Real local discovery, receipt checks and file operations use disposable project
and audit paths. Planner replies, worker results and consent are test doubles.
No credential, installed binary digest or image identity becomes trusted.
The image placeholder exists only inside mocked worker fixtures. Do not run
the harness in a service or concurrently in one interpreter. Standard Python
network and process launch calls are patched for the duration of each case.
These guards cannot isolate arbitrary code. Use only reviewed source.
A forced process kill can leave temporary files behind.

## Interpreting results

Schema codeguard.offline.v1 includes per-case elapsed_ns, group summaries
and overall totals. PASS requires exact True. MISMATCH means an expectation
failed. ERROR covers unexpected exceptions. BLOCKED records an attempted
guarded operation even if caught internally. Details and tracebacks are
omitted. Run the corresponding focused tests locally to diagnose failures.
Invalid, incomplete or duplicate observations cannot produce a complete report.
Exit codes are 0 for all passed, 1 for any failed case, 2 for usage or runner
failure and 130 for cancellation during evaluation.

Success rate is passed divided by all scheduled cases. Timings use a monotonic
performance counter around each case, including fixture setup and cleanup.
Group and overall percentiles use the sorted nearest rank ceil(p times N),
including failures. For 20 observations p50 is rank 10 and p95 is rank 19.
Total time sums case durations and excludes interpreter startup and rendering.
Compare repeated runs on the same machine and revision. This small mixed
suite does not measure production latency, general model accuracy or live
repair success. Results are unsigned local observations. No proof, approval
or release gate consumes them. Pinned Gitleaks and integrated Docker verification
remain pending. Live publication stays blocked.
