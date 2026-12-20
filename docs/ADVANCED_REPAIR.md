# Repository map, linked repair and test previews

Use the reviewed checkout on a disposable copy of a trusted project. The
checkout, secrets, runtime files and private audit store belong outside that
copy. Run from the project directory. With the current CLI installed use
`codeguard`, or use the isolated checkout launcher below on Windows.

```powershell
$cg = 'C:\Users\DeLL\CodeGuardAI'
$python = "$cg\.venv\Scripts\python.exe"
$entry = 'import sys; sys.path.insert(0,sys.argv.pop(1)); from codeguard.cli import app; app()'
& $python -I -B -c $entry $cg repo-map
```

Replace repo-map with one command below. Start with diagnosis. For live
operations review the approved TestGuard identity independently and configure
the existing image setting. No command enrolls trust, installs dependencies,
changes Git settings, publishes or pushes.

## 66. Local structure

`repo-map` prints JSON with Python paths, module functions, top-level classes
and methods, imports, transitive dependents, potential related tests and
resolvable calls. Package-relative imports are mapped conservatively. Calls
and issues come from the existing static impact engine. Dynamic dispatch,
star imports, nested imports and ambiguous names can yield incomplete
associations. The map measures no coverage. Inspect the limitations field.
The existing snapshot limits apply (200 files, 128 KiB each, 2 MiB total).
Omitted or unstable inputs, unsupported names and parse errors stop the map.
It never imports target code. Keep project metadata private.

## 67. A linked helper and caller

- `agent "do diagnose linked tests"`
- `agent "do fix linked tests" --cloud`
- `agent "do apply verified linked fix" --cloud --apply`
- `agent "do linked fix apply karo" --cloud --apply`

All three stages have English, Hindi and Hinglish phrases in advanced.FORMS.
Use an interactive terminal. Each command starts a fresh run. Ask cannot
execute repairs. Two stable failing assertions must identify distinct modules
connected by a direct import. Each needs a passing control with other inputs.
The caller must consume the helper result. The selected pair is not tied
to a business topic. Extra reviewed modules and tests stay protected.

The existing package grammar applies. Use lowercase packages, empty
__init__.py files, up to eight implementation modules with one unannotated
integer function each, simple assignments and a final return. A caller may
import one helper using an absolute from-import and call it in an assignment.
Use tests/test_*.py with one absolute from-import per test file, zero-argument
tests and one direct equality assertion against literal values per test.
No project config, caches, fixtures, third-party imports or executable hooks.
See scripts/advanced_demo.py for an example. A map can cover more projects than
the repair engine. Unsupported cases stop without a host execution fallback.

Only the selected return expressions can change. Review source and examples
before consenting to each paid request. Up to two proposals are possible
under the existing retry policy. The helper-only and caller-only trials must
each resolve exactly their own failure. The combined trial must pass every
check before final approval. Two sequential swaps are not atomic as a pair.
The existing journal, backup, post-check and separate restore consent apply.
If interrupted, inspect patch-recover before continuing. ProofGuard binds
these rules. Older receipts may become stale after upgrading. Retain them.

## 68. One proposed regression test

Start from a passing suite. Give a target path and function name.

- `generate-test packing/storage.py::slots --linked --cloud` for the package grammar
- `generate-test shop/pricing.py::final_price --cloud` for the general single-function mode

Existing examples must use integers and leave room for another test within
the 32-check and 33-file limits. Review the paid request containing the target,
its direct helper if applicable, numeric examples and mutation description.
The model can return only a fresh integer argument vector and expected integer
in the range -9999 to 9999. CodeGuard builds a fixed pytest function locally.
Review the expectation against the actual requirements before approving.

A new file is added only to a disposable snapshot. All original checks must
stay green. Where supported, a separate Docker run changes one comparison
or arithmetic operator in the final return and reports whether the new case
catches it. A surviving mutation or an already covered mutation is reported
honestly. One mutation does not prove general correctness. Review the preview
before manually retaining it. This command never writes a project file,
approves a repair, or issues a patch receipt.

## Offline verification

From the CodeGuard checkout run `python -B -m scripts.advanced_demo`.
The mock provider, worker and approvals operate on a temporary warehouse.
The demo checks proof isolation and preview behavior. Live Docker, generation,
Gitleaks and integrated PushGuard checks require separate evidence.

## Optional supervised local rules for integer pairs

Use `linked-local` to preview or `linked-local --apply` for an explicit
application review. This separate path never calls a provider. It requires
the same real TestGuard baseline, three isolated candidate checks, individual
consent, journal, post-application checks and rollback protections. Decline
any request whose assumptions do not match the domain. There is no automatic
fallback between local and cloud proposals.

The narrow rule recognizes a two-argument floor division feeding an offset
conditional. It assumes nonnegative counts and a positive divisor. Existing
examples must witness a remainder, an offset branch and a low branch that
needs the helper value. Both the original and rounded helper must be
compatible with the corrected caller on the caller's examples. The
candidate preserves the threshold and high branch. Tests are finite and do
not establish behavior for invalid inputs. Where the template matches, the
cloud planner also receives guidance on the inferred constraints for review.

A local receipt has proposal_source local-integer-rules-v1 and zero usage
events. It is not evidence of a successful AI generation. A cloud pair
still requires a usage event for every approved proposal. A linked cloud
retry may confirm a single-edit failure only when the exact original
pair of failures and all controls are reproduced unchanged, with explicit
confirmation and a new paid-call approval. A new regression blocks it.
