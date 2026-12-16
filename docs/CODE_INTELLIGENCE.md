# Code Intelligence · Feature 15

From a clean feature/code-intelligence branch based on 2aca3aa, use the existing trusted Windows virtual environment and dashboard dependencies. Run each check only if its predecessor succeeds.

```powershell
Expand-Archive -LiteralPath "$HOME\Downloads\CodeGuardAI-Feature15.zip" -DestinationPath . -Force
git status --short --untracked-files=all
git diff --check
python -m pytest -q -rs tests/test_code_intelligence.py tests/test_dashboard_intelligence.py tests/test_repository_doctor.py tests/test_dashboard_doctor.py
python -m pytest -q -rs
npm --prefix dashboard run build
python -m dashboard.server
```

Keep the local dashboard URL private. In Repository Doctor choose Analyze code. Inventory refreshes as part of analysis. Check component filters, file search and entry evidence. Inventory-only scans clear source results. Reanalyze after changes. Check an empty root, a JS-only component, and a disposable Python fixture with a main guard, FastAPI alias, malformed sibling and a relative import. Remove an import in the fixture and reanalyze. Confirm the edge disappears. Never run inspected code. Start CodeGuard only from its trusted installation.

## Contract

`codeguard.modules.code_intelligence.inspect_code(root, expected)` takes the controller root and startup device/inode pair. The authorized bodyless POST /api/code-intelligence shares the existing loopback host, origin, bearer token and operation lock. No browser path, query or body. Bad requests return 400, denied requests 403, busy 409, unexpected failures 500. Ordinary state refresh never scans. An abandoned request can leave the bounded worker finishing under lock.

The immutable Intelligence v1 response embeds fresh Inventory v1, coverage status, file counts, entries, imports, gaps, omissions and limitations. Evidence has a relative component and path, optional line (filename evidence has none), rule, static status, optional binding line, module, local target and conditional flag. A scoped import may depend on a branch or function call. Local means a unique static file candidate in the same component. From-imports may resolve to the containing module without proving a symbol exists. External or unknown does not establish package installation. Dynamic calls omit arguments. No cloud, persistence, score or execution authority.

## Bounds and limitations

Two bounded passes share pinned directory and opened-file checks. Each walk allows depth 4 and 2,000 entries. The source pass allows 200 Python files, 128 KiB each and 2 MiB total. It excludes hidden, generated, dependency and private paths using conservative name rules. Keep sensitive data out of names. The trusted host runs a fixed isolated standard-library worker with bytecode writes disabled, a 10 second timeout, 256 MiB address-space limit on Linux or process memory job limit on Windows x64, and no target imports. Unsupported limits fail closed. Each file has token nesting, AST depth and node caps of 80, 100 and 30,000. Up to 4,000 worker events plus omission markers and 2,000 import edges. Worker failure can omit the remaining batch. Partial coverage can hide alternate candidates. Only UTF-8 Python syntax supported by the running interpreter is analyzed.

Entry rules recognize module-level main guards, __main__.py filenames and direct module-level FastAPI assignments with simple import aliases. Factories, complex rebinding, conditional aliases, import hooks, runtime path changes, cross-component resolution and re-exports may be missed. Other stacks retain inventory support. Scans are snapshots without atomicity across concurrent changes. No inferred runtime behavior, dependency health, test outcome or readiness. Windows and Linux require separate verification.
