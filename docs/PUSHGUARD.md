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
