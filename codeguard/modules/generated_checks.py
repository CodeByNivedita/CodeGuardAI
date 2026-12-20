"""Only bounded integer data crosses the provider boundary. No filesystem patch."""
import ast
import base64
import json
import os
import re
from time import monotonic

from codeguard.core.orchestrator import Outcome
from codeguard.llm.advice import safe
from codeguard.modules import advanced, general_repair as gr, retry, safe_patch, testguard as tg
from codeguard.modules.coordinated import source
from codeguard.modules.discovery import require
from codeguard.modules.repository_repair import parse
from codeguard.storage import AuditEvent

SWAP = {'<=': '<', '>=': '>', '<': '<=', '>': '>=', '==': '!=', '!=': '==', '+': '-', '-': '+'}


def mutation(raw, fn):
    # Only mutate a single comparison or binary operation in the final return.
    for node in ast.walk(fn.body[-1].value):
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            left, right = node.left, node.comparators[0]
        elif isinstance(node, ast.BinOp):
            left, right = node.left, node.right
        else:
            continue
        lines = raw.splitlines(keepends=True)
        i, j = left.end_col_offset, right.col_offset
        line = lines[left.end_lineno-1]
        token = line[i:j].strip()
        if token in SWAP and left.end_lineno == right.lineno:
            lines[left.end_lineno-1] = line[:i] + line[i:j].replace(token, SWAP[token]) + line[j:]
            return ''.join(lines), token + ' to ' + SWAP[token]
    return None, 'none'


def prepare(plan, target, linked):
    scope, payload = plan[:2]
    rows, checks, _ = json.loads(payload)
    path, name = target.split('::')
    require(len(checks) < 32 and len(rows) < 33 and path in scope['owners'].values()
            and re.fullmatch('[A-Za-z][A-Za-z0-9_]*', name))
    raw = source(rows, path)
    text = raw.replace('\r\n', '\n')
    if linked:
        fn, link, _ = parse(text)
        require(fn.name == name)
        snippet = text
    else:
        fn = gr.functions(text)[name]
        snippet = gr.region(text, name)[0]
        link = None
    examples = [(scope['inputs'][c], scope['expected_values'][c]) for c in checks
                if scope['owners'][c] == path and (linked or scope['symbols'][c] == name)]
    require(examples and all(type(x) is int for args, value in examples for x in [*args, value]))
    mutant, change = mutation(raw, fn)
    if mutant:
        (parse if linked else gr.functions)(mutant.replace('\r\n', '\n'))
    helper = source(rows, link[0]).replace('\r\n', '\n') if link else '(none)'
    packet = ('Target function\n' + snippet + '\nImported helper\n' + helper +
              '\nExisting [arguments, expected] pairs\n' + json.dumps(examples) +
              '\nMutation of final return\n' + change)
    require(safe(packet) and len(packet) <= 4800)
    filename = 'tests/test_cg_boundary.py' if linked or '/' in path else 'test_cg_boundary.py'
    require(all(p.split('/')[-1] != 'test_cg_boundary.py' for p, _ in rows))
    return packet, examples, mutant, filename


def augment(payload, target, case, prepared):
    _, examples, mutant, filename = prepared
    rows, checks, lines = json.loads(payload)
    path, name = target.split('::')
    require(len(case.arguments) == len(examples[0][0]) and
            all(case.arguments != args for args, _ in examples) and
            all(type(n) is int and abs(n) <= 9999 for n in [*case.arguments, case.expected]))
    code = (f"from {path[:-3].replace('/', '.')} import {name}\n\n"
            "def test_generated_boundary():\n"
            f"    assert {name}({', '.join(map(str, case.arguments))}) == {case.expected}\n")
    require(safe(code))
    ast.parse(code)
    extra = filename + '::test_generated_boundary'
    require(tg.NODE.fullmatch(extra) and len(extra) <= 200)

    def encode(value):
        return base64.b64encode(value.encode('ascii')).decode('ascii')

    extra_row = [filename, encode(code)]
    expanded = json.dumps([rows + [extra_row], checks + [extra], lines + [4]]).encode()
    probe = None
    if mutant:
        probe_rows = [[p, encode(mutant) if p == path else value] for p, value in rows]
        probe = json.dumps([probe_rows + [extra_row], checks + [extra], lines + [4]]).encode()
    return code, expanded, probe


def propose(controller, target, planner, confirm, *, linked=False):
    store = controller.store
    try:
        store.migrate()
        sid = store.start_session()
    except Exception:
        return Outcome('INCONCLUSIVE', reason='Audit unavailable.')

    def log(kind):
        store.append_event(AuditEvent(session_id=sid, kind=kind))

    def end(state, reason, output=''):
        store.finish_session(sid, state)
        return Outcome('SUCCESS' if state == 'COMPLETED' else state, sid, reason, stdout=output)

    try:
        deadline = monotonic() + 300
        root = tg.canonicalize_root(controller.root)
        identity = tg.identity(root)
        inspect = advanced.inventory if linked else gr.inventory
        plan = inspect(root, identity)
        scope, payload = plan[:2]
        prepared = prepare(plan, target, linked)
        size = len(scope['checks'])

        def current():
            require(monotonic() < deadline and not os.path.lexists(safe_patch.location(store))
                    and tg.identity(root) == identity and inspect(root, identity) == plan)

        def approve(prompt):
            current()
            yes = confirm(prompt) is True
            current()
            return yes

        def trial(data, count, baseline=None):
            current()
            result = tg.execute(data, scope['image'], count, discovery='pair')
            current()
            retry.exact(result, count, baseline)
            return result

        log('TESTGUARD')
        if not approve('Run all existing tests in disposable Docker? Trusted projects only. '
                       '30 s/run, 256 MiB, no mounts or network. No writes to the project.\n'
                       + json.dumps(scope)):
            return end('CANCELLED', 'Baseline declined.')
        log('TESTGUARD_APPROVED')
        baseline = trial(payload, size)
        if baseline['status'] != 'PASSED':
            log('TESTGUARD_INCOMPLETE')
            return end('INCONCLUSIVE', 'Existing checks must pass before generating a case.')
        log('TESTGUARD_COMPLETE')
        if not approve('OpenAI | one paid request for integer test data. Review for privacy.\n' + prepared[0]):
            return end('CANCELLED', 'Cloud declined.')
        log('FIX_CONSENT')
        current()
        case, error = planner.generate_case(prepared[0], audit=(store, sid), consent=True)
        current()
        if error:
            return end('INCONCLUSIVE', 'Provider stopped or returned unsupported test data.')
        code, expanded, probe = augment(payload, target, case, prepared)
        prompt = 'Review expected behavior independently. Run expanded suite in Docker?\n' + code
        if probe:
            prompt += '\nAlso run this disposable mutant with the same tests?\n' + prepared[2]
        log('TESTGUARD')
        if not approve(prompt):
            return end('CANCELLED', 'Generated check declined.')
        log('TESTGUARD_APPROVED')
        green = trial(expanded, size+1, baseline)
        if green['status'] != 'PASSED':
            log('TESTGUARD_INCOMPLETE')
            return end('INCONCLUSIVE', 'Generated expectation not confirmed. No change.')
        note = 'No supported mutation.'
        if probe:
            red = trial(probe, size+1, baseline)
            if red['status'] not in ('PASSED', 'LOCATED', 'PAIR_LOCATED'):
                log('TESTGUARD_INCOMPLETE')
                return end('INCONCLUSIVE', 'Mutation check inconclusive.')
            if red['results'] == ['PASS']*size + ['ASSERT']:
                note = 'Only the new test detected this mutation.'
            elif red['results'][-1] == 'ASSERT':
                note = 'Mutation also detected by an existing test.'
            else:
                note = 'New test missed this mutation.'
        current()
        log('TESTGUARD_COMPLETE')
        return end('COMPLETED', f'{size+1} checks passed. {note} Preview only. No patch proof.',
                   prepared[3] + '\n' + code)
    except (Exception, KeyboardInterrupt):
        return end('INCONCLUSIVE', 'Stopped. Check target, snapshot, case, runtime and audit.')
