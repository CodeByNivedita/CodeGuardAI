# Features 28 and 29

In the existing Smart Terminal shell, use an exact, case-sensitive top-level function name.

| Evidence | English | Hindi | Hinglish |
|---|---|---|---|
| Definition | ask definition: fee | ask परिभाषा दिखाओ: fee | ask definition dikhao: fee |
| Direct call sites | ask callers: fee | ask कौन कॉल करता है: fee | ask kaun call karta hai: fee |
| Associated tests | ask relevant tests: fee | ask संबंधित टेस्ट: fee | ask relevant tests dikhao: fee |

These requests are local. The existing Do workflows, provider packets, approval gates,
ProofGuard and rollback receive no retrieval data or new permissions. Other Ask
phrases retain their previous routing, which may include cloud when enabled.
Use the forms above. The demonstration uses a temporary project.

## Evidence

SourceReader exclusions and identity checks apply. Limits are 200 Python files,
128 KiB each, 2 MiB total, 50,000 AST nodes, 2,000 file edges, 4,096 records,
160-character relative paths and ten selected records. Ask accepts 256 printable
characters. Identifiers must pass the repository privacy filter and ASCII grammar
(up to 64 characters). Keep identifiers free of sensitive data. Heuristics cannot
detect every secret. No source snippets or docstrings are returned.

The shared impact index resolves absolute local imports and aliases. Definitions
span the entire function. Calls span the call expression and name its enclosing
function. Multiple calls on the same lines collapse into one citation per caller
and target. Tests are test_ functions under tests/ or in test_ files reached by
reverse call links. Distance counts the shortest static path, including indirect
links. A visited set bounds cycles. Import cycles are flagged. A link cannot prove
execution, coverage, correctness or actual runtime behavior. Missing links,
ambiguous names, incomplete reads, unsupported syntax and unresolved dispatch
cause abstention. Even unrelated unsupported modules can block the request.
This supports small function-based projects, not general Python applications.

The retrieval module exposes retrieve(root, expected, query, mode='search',
adapter='local'). Supply the identity from the trusted active project. Search
ranks the exact definition first, then case-insensitive symbol substrings, then
imports and direct or indirect callers by proximity. Ties use relative path,
line range and symbol. Ask uses the stricter definition, callers or tests mode.
Counts distinguish out-of-scope records from truncated results. validate(root,
expected, selection) recomputes the complete selection and snapshot digest.
Validation is point-in-time. Recheck before reusing any retained selection.

Explicit adapter='langchain' returns a tuple of LangChain Core Documents with
citation labels and metadata. It uses the data class only, with no Runnable,
tracing callbacks, embedding service or stored index. Tracing environment flags
or missing/incompatible imports stop the request. Default operation needs no
LangChain. No automatic installation. The adapter test verifies parity offline.

## Windows checks from the checkout

Run the focused tests and disposable offline demonstration first.

```powershell
& .\.venv\Scripts\python.exe -m pytest -q -rs tests/test_retrieval.py tests/test_grounded.py tests/test_impact.py tests/test_smart_terminal.py tests/test_terminal_repair.py tests/test_retry_pair.py tests/test_coordinated.py tests/test_proof_guard.py tests/test_safe_patch.py
if ($LASTEXITCODE) { throw 'Focused checks failed' }
& .\.venv\Scripts\python.exe -X utf8 -m scripts.retrieval_demo
if ($LASTEXITCODE) { throw 'Demo failed' }
```

For full regression use the existing approved runtime in the child process only.
Do not print pins or regenerate them. Review skips and warnings locally.

```powershell
@'
import os, subprocess, sys
from pathlib import Path
from codeguard.core.orchestrator import Orchestrator, _runtime
config, _ = _runtime(Orchestrator(Path.cwd()).store)
env = dict(os.environ, CODEGUARD_TEST_RUNTIME=str(Path(config.trusted_git_executable).parent),
           CODEGUARD_TEST_GIT_SHA256=config.trusted_git_sha256,
           CODEGUARD_TEST_DLL_SHA256=config.trusted_git_dependencies_sha256)
sys.exit(subprocess.call([sys.executable, '-m', 'pytest', '-q', '-rs'], env=env))
'@ | & .\.venv\Scripts\python.exe -
if ($LASTEXITCODE) { throw 'Regression stopped' }
git diff --check
git status --short
```

Review new files as well as the tracked diff before staging. No dashboard changes.
