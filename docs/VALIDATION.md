# PushGuard local validation, Features 36 and 37

Run from a trusted checkout in a fresh Windows terminal using the existing environment.
Use a private local TEMP outside the checkout. Trust the installed code, OS, clock,
operator, local Docker Desktop engine and storage. No external destination is contacted.
Keep private approvals, pins and logs off chat and out of Git.

## Offline regression

Run python -B -m scripts.validation_demo. It constructs real loose Git objects and
a v2 index, mocks scanner, Docker and approvals, then verifies production format
rejection with all other inputs unchanged. Run python -m pytest -q -rs with
the existing approved test runtime. Include test_scanner_contract for malformed
reports, test_candidate_evidence for history/index and receipt changes, test_destination
for target drift and test_rehearsal for expiry, replay, uncertain outcomes and audit failure.
Keep live switches unset during offline runs.

## Scanner operator check

Run python -B -m codeguard.verification.compatibility. Use the existing four
CODEGUARD_GITLEAKS settings documented in PUSHGUARD.md and set
CODEGUARD_GITLEAKS_VERSION to the independently approved exact 8.x.y release
number. Never derive trusted values from the installed files. Review that release's
embedded rules independently. Only the existing default extension policy is accepted.
The fixed version command runs suspended under Windows Job containment with a
five-second limit. Production probes require a clean report and a fresh synthetic
finding even with an allow comment. The overall decision deadline is 20 seconds.
Cleanup may take longer. Unsupported flags, output, stderr warnings or time limits
can prevent verification. Do not relax parsing to obtain a pass. An inconclusive
stage identifies where verification stopped, not the underlying cause.
CODEGUARD_VERIFY_SCANNER=1 opts into the Windows unittest in test_compatibility.
A successful probe does not establish detector coverage.

## Disposable integration

Run python -B -m scripts.validate_candidate as a standalone process only.
It sets its own temporary directory and fixed fictional origin for that process.
Supply CODEGUARD_TESTGUARD_IMAGE (config Id) and CODEGUARD_TESTGUARD_DESCRIPTOR
(manifest descriptor digest), each in sha256 form from independently reviewed
original build evidence. Never use inspection as the trust source. The operator
is responsible for provenance. Missing descriptor support blocks this flow.
Review the fixed test_demo.py addition assertion in the script before approving.
DOCKER consents to local inspection and isolated TestGuard execution. Both values
must match before execution and after candidate success. No mounts, network or pulls.
An authenticated local receipt and fresh scan must match the separate bare fixture.
REHEARSE authorizes one simulation only within 60 seconds. Other responses decline.
The target is local and synthetic. The script removes temporary audit and repository
data on normal exit. Inspect private temporary storage after abnormal interruption.

Only SCANNER_OBSERVED_PASS indicates both real scanner controls completed in the
operator diagnostic. Exit zero for integration requires SIMULATED_ACCEPTED after
the real local test and receipt checks. Only the final rehearsal is simulated in
this path. PENDING indicates missing prerequisites. DECLINED, CANCELLED, BLOCKED,
UNKNOWN and inconclusive results never authorize retries or release. Review privately
before starting a fresh run. No durable release evidence, transport, changes to
policy, new dependencies or publication authority are provided.
