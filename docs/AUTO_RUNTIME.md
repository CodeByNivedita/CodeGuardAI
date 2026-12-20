# Auto Mode: one consent and bounded isolated verification

Auto Mode is an opt-in checkbox in GitHub repository tasks (Fix Bug, Add Feature, Refactor and full-archive Generate Tests). Local tasks remain manual. One explicit approval covers the visible AI context, up to 3 proposals, candidate staging, and up to 4 isolated test-suite runs. A rejected syntax/source proposal may retry once, and a failed candidate test suite may retry once. The planner's existing time, token, cost and call limits still apply.

Runtime verification compares the original pinned archive and the candidate using the exact same test runner. If the Windows archive importer rejects a filename, Auto Mode may download the commit ZIP to memory, validate bounded Linux paths and extract only in the offline disposable Linux container. It never extracts unsupported names into the host. The candidate overlay is still changed files only when the original import was partial.

Supported runtime runners: root package.json with npm test; Python tests/ using pytest. Existing test scripts execute only after explicit Auto Mode approval, in a pinned Docker Desktop image, no host mounts, no network, read-only container root, disposable limited tmpfs, unprivileged user, caps dropped, resource limits, deadline, and cleanup. Only public GitHub archive bytes are passed into the container. No Docker socket, local repo credentials, host files or AI key are mounted. Tests may mutate their disposable container copy. Tests' own exit statuses are not proof of issue-specific behavior; existing suite pass is reported as such. A missing suite, dependencies, image identity, timed-out or failed run never claims verified success.

## Node runtime setup (Express and similar)
Prepare a cache specifically for a reviewed public repository manifest. Obtain the official Node base digest independently (from a trusted registry/official source; verify the image identity). For example, inspect official manifest:
```powershell
docker buildx imagetools inspect node:22-bookworm-slim
```
Review the registry digest and platform, and run the supplied script with that digest, exact imported commit and repository:
```powershell
.\scripts\prepare_auto_node.ps1 -Repository 'expressjs/express' -Commit '<40-hex imported commit>' -NodeBaseDigest 'sha256:<verified digest>'
```
Review the package manifest and explicitly approve BUILD, then enroll the newly built runtime with TRUST after reviewing its image ID and descriptor. The cache build may download dependencies; lifecycle scripts are disabled. Test runs use offline npm install with scripts disabled and never download packages. A missing lockfile may mean dependencies are resolved from current cache metadata; this is not a reproducibility guarantee. Cache preparation is a separate user-authorized operation, not a model-generated command. If the image inspect descriptor is absent the runtime deliberately refuses to enroll.
Run dashboard.launch in the same terminal. Existing trusted Python TestGuard image and descriptor settings are reused for Python; arbitrary missing Python dependencies are not installed automatically. Do not regenerate pins from an image during a test to bypass mismatch.

## Results
The candidate and changes.diff are stored locally with SHA256 evidence; runtime-evidence.json records baseline/candidate run status and bounded output, plus image identity and archive hash when available. A successful suite exit is labeled EXISTING RUNTIME TESTS PASSED, not proof of the original issue. An explicit new regression test is still needed to demonstrate an untested bug. No automatic source overwrite, commit, PR or push occurs. Existing planner budget can stop retries early. Close-before-approval cancels; after approval the bounded run may finish even if the tab closes. No automatic retry on unknown container cleanup. Only approve trusted repositories and inspect model output and runtime evidence before using a candidate.
