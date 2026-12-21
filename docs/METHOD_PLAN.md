# Local Python repair planning

Run the trusted checkout against a project copy. Keep the checkout outside the
target and use isolated Python so target modules cannot override dependencies.

```powershell
$cg = 'C:\Users\DeLL\CodeGuardAI'
$entry = 'import sys; sys.path.insert(0,sys.argv.pop(1)); from codeguard.cli import app; app()'
& "$cg\.venv\Scripts\python.exe" -I -B -c $entry $cg repair-plan
& "$cg\.venv\Scripts\python.exe" -I -B -c $entry $cg repair-plan --test 'tests/test_order.py::TestOrder::test_discount' --line 7
```

Use the exact pytest node from a reviewed failure and the starting line of its
assert statement. Add --snapshot with the earlier map digest to reject changes.
The digest identifies local content only. It authenticates no test result.
The command checks the bounded Python snapshot twice. It never imports or
executes target modules, calls a model, creates a receipt or edits a file.
Output contains project identifiers. Keep reports local.

- F73 lists class definitions, qualified methods, lines and direct callers.
- F74 follows local aliases, simple relative imports, constructor bindings,
  self and cls, assignments and function chains. Cycles terminate.
- F75 selects a reported assertion and traces its potential inputs. If there
  are several assertions, specify --line. Failure reproduction is separate.
- F76 ranks inspection candidates by shortest call distance, identifies
  shared test dependencies and suggests human review steps. The order
  indicates proximity, not fault probability or permission to edit.

Exit 0 returns a map or reviewable plan. Exit 1 rejects invalid input,
ambiguous selection, unsupported syntax, exceeded bounds or stale snapshots.
Exit 2 returns an inconclusive plan with no candidates or detected limitations.
Issues anywhere in the snapshot can make a plan inconclusive.

Static analysis can miss or overestimate calls. Use simple straight-line
methods. Inheritance, decorators, runtime rebinding, monkey patches, closures,
dynamic dispatch, parametrized IDs, framework fixtures and complex control
flow are outside the supported model. Implicit constructors and attribute
effects are not fully modeled. No plan proves coverage or a root cause.
Class editing and execution policies remain unchanged.

Run python -B -m scripts.method_demo from the checkout for a static example.
The example assumes an assertion was reported. No test was run in Docker.
