# CG-14 | PushGuard preview

Run `python -B -m scripts.guidance_demo` for a temporary Git fixture with a simulated
scanner. It demonstrates separate staged and outgoing changes and a finding in an
intermediate commit. No real scanner or Docker evidence is generated.

For an independently configured supported fixture (see PUSHGUARD.md), use
`codeguard push --dry-run --branch demo --language Hinglish`. English and Hindi
are also supported. Exit 3 is intentional. Review suggestions manually.

* OUTGOING changed counts distinct touched paths across all local commits after
  the tracking base. The summary compares that base to HEAD. Reverting a change
  removes its net guidance while intermediate commits still undergo scanning.
* INDEX compares HEAD to the index. Only this scope can produce a suggested
  subject. Working tree edits are ignored. Long subjects use action totals with
  separate details. Counts refer to paths, including mode changes. Renames
  normally appear as removal plus addition under the reader's case-folded keys.
* Root README changes are reported separately. CLI, setup, tests, Python and
  Markdown hints use filename conventions. Review whether the examples,
  installation steps or links actually need edits. Unknown types get no
  documentation prompt. No intent, correctness or test results are inferred.
* Findings, sensitive paths, failed or unavailable scans, cancellation and
  snapshot drift suppress guidance across both scopes. Existing proof and
  history blockers remain visible on completed previews. No edits, staging,
  provider calls or publication are authorized. Tracking data may be stale.
* Candidate rules hash pushguard.py. Old candidate receipts become stale and
  require fresh independently authorized verification. Repair policy is unchanged.
  Real pinned Gitleaks and integrated Docker verification remain pending.

Run `python -m pytest -q -rs tests/test_commit_guidance.py tests/test_readme_guidance.py`
and the full regression with existing approved test runtime and live opt-ins disabled.
