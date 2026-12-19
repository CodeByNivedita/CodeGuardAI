# PushGuard local preview · Features 30 and 31

From a trusted installation at a supported repository root, use the exact checked-out branch.

    codeguard scan --branch demo
    codeguard push --dry-run --branch demo --language Hinglish
    python -m scripts.pushguard_demo

The first command returns zero only for a completed local scan without findings.
The second always exits 3. Omitting --dry-run also blocks. Neither command invokes Git,
updates tracking refs, contacts a provider, stages, commits, requests credentials or authorizes publication.
The demo builds disposable Git objects with a simulated scanner. No settings are required for the demo.

## Trust inputs

The operator must independently approve CODEGUARD_PUSH_ORIGIN (exact HTTPS GitHub URL
ending in .git), CODEGUARD_GITLEAKS and CODEGUARD_GITLEAKS_RULES (absolute local files
outside the project), CODEGUARD_GITLEAKS_SHA256 and CODEGUARD_GITLEAKS_RULES_SHA256
(lowercase SHA-256 from independently reviewed release and policy material).
Never generate trusted hashes from the files being checked. Use a trusted Windows
environment, protected installation and private temp directory. Do not load a repository .env.
No automatic setup. The only accepted TOML is an [extend] section with useDefault = true.
Review the embedded rules of the exact pinned binary. Requires Windows and Python 3.11+
for live scanning. The fixed stdin adapter expects support for --ignore-gitleaks-allow,
JSON [] on stdout for no matches and exit 42 for findings. Unsupported formats, warnings,
missing settings, partial writes and timeouts block. A live compatible binary is unverified.
The adapter uses a suspended process, Windows job, bounded readers, fresh working directory
and restricted environment. Output is discarded after classification. Detection is best effort.
For any suspected exposure review history privately, unstage sensitive files and rotate credentials.

## Scope

Only simple SHA-1 repositories with loose local refs and objects, explicit origin fetch mapping,
basic core settings, optional matching branch tracking, ASCII paths, index v2 and optional TREE
cache are supported. Strict configuration rejects helpers, includes, overrides and other sections.
The existing command allowlist stays unchanged. Git metadata is read directly and checked for
links and object integrity. No working tree fallback. No support for packed refs, merges in range,
shallow stores, worktrees, submodules, LFS pointers, binary data or advanced index features.
The main development checkout may be outside these limits. Never alter its settings to pass.

Up to 32 linear outgoing commits, 256 files per tree, 512 objects, 4 MiB decoded objects,
256 KiB per input, 128 distinct nonempty scanner inputs, 30 seconds total and 5 seconds
per launch plus cleanup. Scans outgoing commit metadata, paths and full trees, then the
complete index. Removed paths are also checked. Renames count as removal and addition.
Identical inputs reuse a verdict. INDEX changed counts staged differences from HEAD.
OUTGOING changed counts distinct paths touched since the local origin tracking ref.
The opaque digest binds local root, destination, base, tip, index, scan identity, policy
version and report. Re-reading detects observed drift, not all concurrent filesystem races.
Remote freshness is unknown. Suggestions are advisory and never applied.

Optional --session-id on the preview invokes ProofGuard verification. A current APPLIED
receipt covers its tested Python scope only. Proposal, restored, stale and missing receipts
cannot establish release evidence. No current repair receipt binds the entire Git history,
so release remains blocked in every case. Final approval and publication remain future work.

## Verification

Run python -m pytest -q -rs tests/test_push_scan.py tests/test_push_preview.py
and python -m scripts.pushguard_demo, then the existing full regression with trusted
Windows child runtime settings. No live scanner, publication or paid provider is needed.

## Features 32 and 33 · local checks only

Use a trusted installed CLI outside the fixture, with a private Windows TEMP outside
the repository. Never run project-supplied entry points. Use only previously approved
pins and a reviewed Gitleaks release. The scanner verifies the executable and exact
default-extension TOML before launch, before resume and after capture. Each live scan
first checks ordinary stdin and a synthetic random API key carrying gitleaks:allow.
The latter must still trigger detection. This probe assumes compatible embedded
rules. It cannot establish complete rule coverage or prove every byte was consumed.
The adapter expects UTF-8 JSON [] on exit 0 or a nonempty array with RuleID strings
on exit 42. Output transformations, failed readers, incomplete writes, warnings,
unexpected exits, truncation or deadline violations can cause conservative rejection.
A failed probe is unavailable, never a clean scan. Two extra processes share the
30-second budget. No live release or scanner version was validated in this batch.

Use the approved TestGuard image ID in CODEGUARD_TESTGUARD_IMAGE. Independently
review the exact committed source, full test list and local origin before approval.
Compare HEAD and tree IDs against the reviewed revision. The scope fingerprint is
SHA-256 of the ordered JSON array of node IDs with compact separators. Example:

    codeguard candidate-check --branch demo --checks test_demo.py::test_sum --language Hinglish
    codeguard candidate-check --branch demo --checks test_demo.py::test_sum --session-id SESSION_ID

Use comma-separated node IDs without spaces. The first command scans, asks for
interactive approval, rechecks, runs the complete committed fixture once through
TestGuard and rechecks again. The second re-scans and verifies the existing local
HMAC receipt and completed audit sequence without running Docker or granting consent.
A nonzero result means no usable match. Check for leftover disposable containers
privately if Docker cleanup or interruption is uncertain. Use English, Hindi or
Hinglish for approval and the local-only notice. Status codes remain in English.

At least one outgoing commit is required. Only regular 100644 Python trees with
simple identifiers, no conftest, no excluded source names, at most 200 files,
128 KiB each and 2 MiB total are eligible. Existing scan limits also apply.
The index must match the full tip tree. No unstaged file is exported. All
1–32 expected pytest nodes must run and pass. TestGuard adds its own pytest.ini.
Only reviewed trusted fixtures are eligible. Code executing alongside pytest could
interfere with its reports. No independent protection against a malicious fixture,
compromised local account, modified installation or hostile Docker daemon is claimed.

Private candidate sidecars bind the project and Git metadata, destination, branch,
tracking base, tip, tree, raw index, commit history, payload, checks, policy sources,
scanner pins and verdict, image and worker, audit approval, Python/pytest versions
and test results. The report checks configured runtime identity, not a fresh
container. Index refreshes can invalidate a receipt. Repair receipts remain
separate and never satisfy this check. Push preview still blocks every publication.
Tracking freshness is unknown. No new shell permission, provider request or push.

Offline validation from the trusted source checkout:

    python -m scripts.pushguard_demo
    python -m scripts.candidate_demo
    python -m pytest -q -rs tests/test_scanner_contract.py tests/test_candidate_evidence.py
    python -m pytest -q -rs

The second demo uses a trusted Git on PATH to create disposable local objects and
refs in a temporary directory. Scanner and test outcomes are simulated. No live
receipt is produced. Receipt roundtrip tests use a distinct simulation format.
