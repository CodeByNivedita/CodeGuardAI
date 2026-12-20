# TestGuard | Feature 18

From the repository root use the existing Windows virtual environment. Run
`python -m pytest -q tests/test_testguard.py` and `python -m pytest -q -rs`.
For the live integration check run `python -m scripts.testguard_demo`.
Read each disposable fixture and approve individually with YES. Any other
answer stops. This check needs Docker Desktop Linux containers and a separate
CODEGUARD_TESTGUARD_IMAGE set to the independently approved immutable local
sha256 ID for a reviewed Linux image containing /usr/local/bin/python and
pytest 8.x, no declared volumes, startup hooks, plugins or custom pytest settings.
Do not derive trust from the image under test. No pull, install or host fallback.
The syntax-only image setting remains separate.

For a reviewed disposable directory containing only small Python fixtures,
invoke the installed CLI from that directory, e.g.
`codeguard test-guard test_demo.py::test_bug 2 --protect test_demo.py::test_other`.
Use a comma-separated list of additional node IDs, 32 total maximum.
The line is one-based and must match the innermost AssertionError in the
target file. A different failure on the same line cannot be distinguished.
Only plain module-level test functions in test_*.py are supported.
All collected tests run, including unexpected tests. The exact set must match.
Only the listed Python snapshot is sent. Hidden and ignored entries, data,
project configuration and host dependencies are outside scope. Reported
omissions and conftest.py block execution. Files are copied over stdin
into ephemeral tmpfs. The Docker client timeout is 30 seconds plus cleanup.
If cleanup is unknown inspect the reported container name in Docker Desktop.

JSON results follow the approved node order. Save this local output for
comparison, since audit history retains event kinds only. SUCCESS means a
complete baseline, either PASSED or REPRODUCED. Only REPRODUCED confirms
the expected failure with all other checks passing. Other failures, missing
checks, skips, setup errors, interruption and uncertain cleanup cannot confirm it.
No repair, patch application or verification of a fix occurs.

Use only reviewed, non-adversarial fixtures. In-process pytest code can alter
hooks or forge reports. Docker isolation does not authenticate evidence.
The decoder accepts at most 2048 bytes after Docker client capture.
The adapter buffers stdout, so this is not a hostile-output containment boundary.
The image ID fixes dependencies but time, randomness and test behavior can vary.
