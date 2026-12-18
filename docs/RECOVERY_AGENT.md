# Recovery Agent · Feature 19

Base caad53b, CLI only. Run from a disposable, reviewed project using the existing trusted CodeGuard CLI and TestGuard environment. Never run this against untrusted repositories. Keep the audit database outside the fixture. No install, shell, Git write, application or rollback action is exposed.

## Verify from the CodeGuard checkout

Use your existing virtual environment. Keep the independently verified CODEGUARD_TESTGUARD_IMAGE value private. If missing, restore the approved setting from your own trusted records before the live demo. Do not infer trust from the local image. No SafeFix image change is needed.

```powershell
python -m pytest -q tests/test_recovery.py tests/test_testguard.py tests/test_safe_fix.py
python -m pytest -q -rs
python -m codeguard.cli recovery-agent --help
python -m scripts.recovery_demo
```

The demo creates a temporary project and real audit database, uses a fixed offline response through Planner and runs real Docker twice. The generic cloud prompt is simulated only in this script. Review the shown files and approve each step with YES. Expect EXPECTED/PASS then PASS/PASS, two distinct snapshot hashes, a proposed diff and byte-for-byte unchanged originals. A missing image, daemon or consent must stop verification. Do not share raw image IDs.

## Paid use

Use only non-sensitive inputs. From a reviewed fixture containing the two files printed by the demo, using the existing configured model, rates and API key, run

```powershell
codeguard recovery-agent calc.py test_calc.py::test_sum 4 test_calc.py::test_zero "Return the sum of the two integers" --language Hinglish --cloud
```

Arguments are implementation filename, target pytest node, assertion line, comma-separated protected nodes, and a short expected behavior. The goal can appear in shell history. English, Hindi and Hinglish select the hypothesis language. Existing Ask/Do and dashboard paths remain unchanged.

## Boundaries and evidence

Only one top-level ASCII Python implementation with a two-line function and one arithmetic or comparison return expression is supported. No annotations, imports, calls, attributes or extra Python modules. The exact header is frozen. TestGuard discovers all tests and requires an exact check set. Use small integer fixtures. The model sees only filtered source, goal, assertion type and line, plus the previous failed return on retry. Review the preview for sensitive information. Filters cannot detect every secret.

The baseline must reproduce the specified assertion with every protected check passing. TestGuard uses SandboxGuard's Docker adapter with a pinned local image, no host mounts or network and a fresh container per run. Each candidate requires separate consent. Only the same failure with all protected checks still passing permits a second proposal. The existing Planner enforces usage limits. A five-minute deadline gates new work. A running operation may finish later.

The CLI reports digests, runner, check order, versions, results and the verified proposal. SQLite holds event labels and usage, excluding source and model text. A conflict, unexpected result, timeout, audit or cleanup uncertainty stops success. Inspect any cleanup_unknown container locally. No test can prove general correctness. Same-line assertions can have different causes, pytest runs in-process and reports can be forged, and Docker output is buffered before decoding. Use reviewed fixtures only.
