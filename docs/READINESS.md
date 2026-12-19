# PushGuard diagnostics and local reporting

From the trusted Windows checkout with its existing venv, run
`python -B -m codeguard.verification.readiness`. This reads environment syntax
only. No tool discovery, file inspection of configured paths, scanner launch,
Docker request, settings change or trust enrollment occurs. Exit 2 means
unsupported platform, missing or malformed inputs. Exit 0 means Windows and
all nine fields configured but unverified. Never use that exit as a release gate.

Use the existing approved records described in PUSHGUARD.md and VALIDATION.md.
The scanner executable and rules need absolute local paths outside the checkout,
independent lowercase SHA-256 values and an approved exact 8.x.y version.
Use the original reviewed build records for both image Id and descriptor.
Never fill missing values from local binaries, Docker inspection or demo data.
Use private local TEMP outside the checkout and a trusted SystemRoot.
Actual path resolution, rules, tool availability and identity remain unchecked.

## Offline checkpoint

Run `python -B -m scripts.readiness_demo` in a separate process. It uses synthetic
values, mock tools and mock approvals with real disposable local fixture files.
It checks rejection of a simulation receipt in production format. No result from
this demo is real scanner or Docker evidence. Run tests/test_readiness.py and
tests/test_redacted_report.py alongside the validation suite, then
`python -m pytest -q -rs` with the existing approved child runtime and opt-ins off.

## Operator-only validation

Only after independent provisioning, follow VALIDATION.md for the existing
`python -B -m scripts.validate_candidate` in a fresh standalone process.
The original DOCKER and REHEARSE reviews remain private and can contain
identifiers. Share only the fixed-label summary starting at LOCAL SUMMARY.
Never share prompts or raw logs. No new persistent record or report import exists.

Scanner controls cover identity, version and both probes together. Image checks
bracket the fresh candidate. Receipt authentication refers to the creation-time
readback. Bare target preflight checks both local target and historical receipt
together, without a fresh test. A failure there cannot identify which input changed.
Later rejection never converts earlier observations into current approval.
The final rehearsal is always simulated. Only SIMULATED_ACCEPTED with normal
fixture cleanup returns zero for the operator command. All other results exit 2.

SKIPPED gives no observation. PENDING indicates missing prerequisites or platform
support. DECLINED means consent was withheld. FAILED_OR_UNAVAILABLE includes
inconclusive checks. UNKNOWN means completion cannot be established, including
when candidate execution, container cleanup or receipt creation cannot be
distinguished after approval. Inspect private local state after interruption.
No automatic retry, release authority, remote freshness claim or transport.
Phase 5 remains open pending independent verification and release approval.
