"""Explicit two-file repair. No project imports, model commands or implicit writes."""
import ast
import base64
import json
from difflib import unified_diff
from time import monotonic

from codeguard.modules import impact, retry, linked_rules
from codeguard.core.orchestrator import Outcome
from codeguard.modules import testguard as tg, safe_patch as sp
from codeguard.modules.discovery import inspect_fixture, require
from codeguard.modules.repository_repair import TOPICS, signature, parse
from codeguard.storage import AuditEvent
from codeguard.verification import evidence as ev

GOAL = TOPICS['discount limit'][2]
ROLES = ('helper', 'caller')


def inspect(root, identity):
    scope, payload = inspect_fixture(root, identity, GOAL)
    caller = scope['file']
    helper = scope.get('imports', {}).get(caller)
    targets = [helper, caller]
    require(helper and helper != caller and set(scope['owners'].values()) == set(targets))
    require({p for p in scope['files'] if not p.startswith('tests/')
             and not p.endswith('/__init__.py')} == set(targets))
    rows = json.loads(payload)[0]
    impact.crosscheck(rows, scope, targets)
    dependency(source(rows, caller).replace('\r\n', '\n'))
    for path in targets:
        sp.policy(path)
        require(list(scope['owners'].values()).count(path) >= 2)
    return scope, payload, targets


def source(rows, path):
    return base64.b64decode(dict(rows)[path], validate=True).decode('ascii')


def dependency(text):
    """Require a static flow from the imported helper to the caller result."""
    fn, _, call = parse(text)
    require(call is not None)
    derived = set()
    for stmt in fn.body[:-1]:
        if stmt.value is call or any(isinstance(n, ast.Name) and n.id in derived
                                     for n in ast.walk(stmt.value)):
            derived.add(stmt.targets[0].id)
    require(any(isinstance(n, ast.Name) and n.id in derived for n in ast.walk(fn.body[-1])))


def variants(payload, targets, reply):
    rows, checks, lines = json.loads(payload)
    require(set(reply) == set(ROLES) and len(set(targets)) == 2)
    diff, replacements = [], {}
    for role, path in zip(ROLES, targets):
        expr = reply[role]
        require(expr.isascii() and expr.isprintable() and len(expr) <= 320)
        raw = source(rows, path)
        old = raw.replace('\r\n', '\n')
        header, before = signature(old)
        new = header + '\n    return ' + expr + '\n'
        prefix, after = signature(new)
        if role == 'caller':
            dependency(new)
        require(prefix == header and before != after)
        data = new.replace('\n', '\r\n') if '\r\n' in raw else new
        require(len(data) <= 2048)
        replacements[path] = base64.b64encode(data.encode()).decode()
        diff.extend(unified_diff(old.splitlines(), new.splitlines(), 'a/'+path, 'b/'+path, lineterm=''))
    trials = []
    for selected in ([targets[0]], [targets[1]], targets):
        changed = [[p, replacements[p] if p in selected else value] for p, value in rows]
        trials.append(json.dumps([changed, checks, lines]).encode())
    return trials, '\n'.join(diff)


def snapshot(payload):
    return ev.fingerprint([json.loads(payload)[0], []])


def run(controller, identity, language, stage, guard, confirm, progress, mode=None, *, linked=False, local_rules=False):
    store = controller.store
    try:
        store.migrate()
        sid = store.start_session()
    except Exception:
        return Outcome('INCONCLUSIVE', reason='Audit unavailable.')
    deadline = monotonic() + 300
    report = {}

    def log(kind):
        store.append_event(AuditEvent(session_id=sid, kind=kind))

    def end(state, note, kind=None):
        store.finish_session(sid, state)
        if kind:
            try:
                report['proof'] = ev.persist(store, sid, kind, facts, report)
            except (Exception, KeyboardInterrupt):
                state, note = 'INCONCLUSIVE', note + ' Proof unavailable.'
        return Outcome('SUCCESS' if state == 'COMPLETED' else state, sid, note,
                       stdout=json.dumps(report, indent=2) + ('\n'+diff if kind else ''))

    try:
        from codeguard.modules import pair_patch
        if local_rules:
            require(linked and mode is None and guard is None and stage in ('proposal', 'apply'))
        else:
            require(stage in ('diagnose', 'proposal', 'apply') and (stage == 'diagnose' or guard))
        require(mode in (None, 'local', 'langgraph'))
        graph = None
        if mode == 'langgraph':
            try:
                graph = retry.compile_graph()
            except Exception:
                return end('DENIED', 'Private LangGraph unavailable. No fallback.')
        root = tg.canonicalize_root(controller.root)
        rules = ev.policy()
        log('RECOVERY')
        from codeguard.modules import advanced
        read = advanced.inventory if linked else inspect
        inventory = read(root, identity)
        scope, payload, pool = inventory
        bound = {p: sp.bind(root, p, store) for p in pool}
        targets = pool
        checks = scope['checks']
        rows, _, lines = json.loads(payload)
        require(snapshot(payload) == scope['snapshot'])
        report.update(checks=checks, base=scope['snapshot'])
        label = {'English': 'Two-file discount', 'Hindi': 'दो फ़ाइलों की छूट',
                 'Hinglish': 'Dono files ka discount'}[language]
        if linked:
            label = advanced.LABELS[language]
            progress(label + ' | selecting from assertion failures')
        else:
            progress(label + ' | ' + ' -> '.join(reversed(targets)))

        def current():
            if monotonic() >= deadline:
                raise TimeoutError
            sp.check(read(root, identity) == inventory and ev.policy() == rules
                     and {p: sp.bind(root, p, store) for p in pool} == bound)

        def approve(prompt):
            current()
            question = {'Hindi': 'इस चरण की अनुमति दें?', 'Hinglish': 'Is step ko approve karein?',
                        'English': 'Approve this step?'}[language]
            accepted = confirm(prompt + '\n' + question)
            current()
            return accepted is True

        def trial(data):
            current()
            result = tg.execute(data, scope['image'], len(checks), discovery='pair')
            current()
            if ('cleanup_unknown' in result or len(result.get('results', [])) != len(checks)
                    or not result.get('python') or not result.get('pytest')):
                raise RuntimeError
            retry.exact(result, len(checks))
            return result

        log('TESTGUARD')
        if not approve(label + ' | Run all checks twice? Trusted disposable Docker only. '
                       '30s/run, 256 MiB, 0.5 CPU, 32 processes, no network or mounts. '
                       '300s session. No cloud or edits.\n' + json.dumps(scope)):
            return end('CANCELLED', 'Diagnosis declined.')
        log('TESTGUARD_APPROVED')
        base = trial(payload)
        if base['status'] != 'PAIR_LOCATED' or base['exit'] != 1 or trial(payload) != base:
            return end('INCONCLUSIVE', 'Two stable failures required.')
        failed = [c for c, r in zip(checks, base['results']) if r == 'ASSERT']
        if linked:
            scope, targets = advanced.select(scope, rows, failed)
            progress(label + ' | ' + ' -> '.join(reversed(targets)))
        report['targets'] = targets
        bindings = [bound[p] for p in targets]
        require(len(failed) == 2 and {scope['owners'][c] for c in failed} == set(targets)
                and base['results'].count('PASS') == len(checks)-2)
        log('TESTGUARD_COMPLETE')
        log('RECOVERY_REPRODUCED')
        report['failures'] = {c: scope['assertions'][c] for c in failed}
        progress(json.dumps(report['failures']))
        if stage == 'diagnose':
            return end('COMPLETED', label + ' | Failures reproduced twice.')
        packet = {role: source(rows, p).replace('\r\n', '\n') for role, p in zip(ROLES, targets)}
        packet.update(rule=advanced.RULE if linked else 'Round percentage down, then cap discount at limit.',
                      failures=[dict(role=ROLES[targets.index(scope['owners'][c])],
                                     args=scope['inputs'][c], wanted=scope['expected_values'][c])
                                for c in failed])
        if linked:
            controls = [
                [ROLES[targets.index(scope['owners'][c])], scope['inputs'][c], scope['expected_values'][c]]
                for c in checks if c not in failed and scope['owners'][c] in targets
            ]
            packet['rule'] += (
                ' Trace both failures with each edit separately and together before answering. '
                'For conditional returns first try changing only the incorrect branch. '
                'Check the exact output on the failing input, including all offsets. '
                'Keep existing thresholds unless contradicted. Preserve these passing '
                '[role, inputs, expected] examples in all three runs: ' + json.dumps(controls)
            )
        inferred = None
        if linked:
            try:
                inferred = linked_rules.infer(rows, targets, scope)
            except ValueError:
                if local_rules:
                    return end('DENIED', 'No matching local rule. No cloud fallback.')
            if inferred and not local_rules:
                packet['rule'] += (' Local checks indicate round up for positive divisors, '
                                   'preserve the entire conditional predicate and its true branch, '
                                   'and use the helper result unchanged for the false branch.')
        history, seen = [], set()
        for attempt in range(1, 3 if mode else 2):
            if local_rules:
                if not approve('Local integer rules only. No model or charge. Review inferred '
                               'rounding and conditional for nonnegative counts and positive capacities.\n'
                               + json.dumps(inferred)):
                    return end('CANCELLED', 'Local proposal declined.')
                log('FIX_CONSENT')
                log('FIX_ACCEPTED')
                expressions = inferred
            else:
                if not approve('OpenAI | One paid proposal. Only this data is sent.\n' + json.dumps(packet)):
                    return end('CANCELLED', 'Provider declined.')
                log('FIX_CONSENT')
                current()
                reply, error = guard.recover(packet, language, audit=(store, sid), consent=True)
                current()
                if error:
                    return end('BUDGET_EXHAUSTED' if error == 'budget_exhausted' else 'INCONCLUSIVE',
                               'Provider stopped.')
                expressions = reply.model_dump()
            trials, diff = variants(payload, targets, expressions)
            if linked:
                advanced.check_edits(trials[-1], targets)
            pair = tuple(ast.dump(ast.parse(expressions[r].strip(), mode='eval')) for r in ROLES)
            require(pair not in seen)
            seen.add(pair)
            hashes = list(map(snapshot, trials))
            require(len(set(hashes + [scope['snapshot']])) == 4)
            binding = ev.fingerprint([scope, bindings, hashes, rules, base, sid, attempt, history])
            if not approve('Run helper only, caller only and both in three fresh Docker runs?\n'
                           + binding + '\n' + diff):
                return end('CANCELLED', 'Candidate checks declined.')
            log('RECOVERY_APPROVED')
            results = []
            for index, data in enumerate(trials):
                result = trial(data)
                retry.exact(result, len(checks), base)
                results.append(result)
                if index < 2:
                    expected = ['ASSERT' if c in failed and scope['owners'][c] != targets[index]
                                else 'PASS' for c in checks]
                    if result['results'] != expected or result['status'] != 'LOCATED':
                        if not linked:
                            return end('INCONCLUSIVE', 'Candidate rejected at Docker run ' + str(index+1))
                        mismatches = [c for c, got, want in zip(checks, result['results'], expected)
                                      if got != want]
                        note = f'Docker run {index+1} ({ROLES[index]} only) {result["status"]}'
                        progress(note + ' | unexpected results: ' + json.dumps(mismatches))
                        # Only an unchanged, exact pair of known assertions is retryable.
                        if attempt != 1 or not mode or result != base:
                            return end('INCONCLUSIVE', note + ' | stopped without applying.')
                        check, = [c for c in failed if scope['owners'][c] == targets[index]]
                        position = checks.index(check)
                        feedback = retry.Feedback(ROLES[index], position, lines[position])
                        break
            item = dict(binding=binding, trials=hashes, outcome=result['status'],
                        evidence=ev.fingerprint(results), packet=ev.fingerprint(packet))
            history.append(item)
            single = index < 2
            if not single and result['status'] == 'PASSED':
                if graph is not None:
                    current()
                    require(retry.decide(graph, attempt, 'passed') == 'stop')
                    current()
                break
            if single:
                item.update(rejected_run=index+1, executed=hashes[:index+1])
                label = feedback.role + '-only'
            else:
                if not mode or attempt != 1 or result['status'] != 'LOCATED':
                    return end('INCONCLUSIVE', 'Candidate rejected at Docker run 3 | ' + result['status'])
                feedback = retry.remaining(result, scope, failed, targets)
                ev.validate_pair(payload, trials, targets, scope, base, results, feedback.position)
                label = 'combined'
            if not approve('Repeat ' + label + ' Docker check once? ' + binding + ' | '
                           + feedback.role + ' assertion line ' + str(feedback.line)):
                return end('CANCELLED', 'Confirmation declined.')
            log('PAIR_CONFIRM_APPROVED')
            repeated = trial(trials[index])
            require(repeated == result)
            item.update(confirmation=ev.fingerprint(repeated), remaining=feedback.position)
            current()
            require(retry.decide(graph, attempt, 'confirmed') == 'retry')
            current()
            log('RECOVERY_RETRYABLE')
            packet = dict(packet, remaining=feedback.role, rejected=expressions)
            if single:
                packet['rule'] += (
                    f' Docker confirmed twice that the {feedback.role}-only edit still fails '
                    f'for arguments {scope["inputs"][check]}, expected {scope["expected_values"][check]}. '
                    'Recompute the return value. Correct that expression and preserve the other '
                    'expression if it already passed its isolated trial.'
                )
            progress('Confirmed original assertion. One proposal remaining.')
        else:
            return end('INCONCLUSIVE', 'Retry exhausted.')
        log('RECOVERY_VERIFIED')
        final = trials[-1]
        new = json.loads(final)[0]
        before, after = [[sp.digest(source(group, p).encode()) for p in targets] for group in (rows, new)]
        require([p for (p, a), (q, b) in zip(rows, new) if a != b] == sorted(targets)
                and [p for p, _ in new] == list(scope['files'])
                and json.loads(final)[1:] == [checks, lines])
        ev.validate_pair(payload, trials, targets, scope, base, results)
        if local_rules:
            linked_rules.verify(payload, trials, targets, scope)
        facts = dict(format=ev.FORMAT, nested=True, root=ev.fingerprint(identity), policy=rules,
                     base=scope['snapshot'], candidate=hashes[-1], before=before, after=after,
                     pair=targets, states=['ORIGINAL']*2, patch=binding, trials=hashes,
                     tests=ev.fingerprint([r for r in rows if r[0] not in targets]),
                     config=ev.fingerprint(scope), checks=len(checks), assertion_line=report['failures'],
                     runner=scope['runner'], image=ev.fingerprint(scope['image']), python=base['python'],
                     pytest=base['pytest'], baseline='PAIR_LOCATED_TWICE', candidate_result='PASSED',
                     attempts=attempt, history=history, mode=linked_rules.MODE if local_rules else mode, results=ev.fingerprint([base, base, *results]))
        report.update(attempts=[*history[:-1], dict(result=results[-1])], patch=dict(before=before, after=after))
        current()
        if stage == 'proposal':
            return end('COMPLETED', 'Both changes verified. Proposal only.', 'PROPOSAL')
        with sp.exclusive(store):
            state, note, kind = pair_patch.publish(store, sid, bindings, facts, rows, final,
                                                   scope, report, approve, confirm, log, diff, deadline)
        return end(state, note, kind)
    except (Exception, KeyboardInterrupt) as exc:
        state = ('INTERRUPTED' if isinstance(exc, KeyboardInterrupt) else
                 'CONFLICT' if isinstance(exc, FileExistsError) else
                 'DENIED' if isinstance(exc, (ValueError, SyntaxError)) else 'INCONCLUSIVE')
        try:
            if stage == 'apply' and sp.location(store).exists():
                return end(state, 'Possible partial application. Preserve both files and use patch-recover.')
            return end(state, 'Pair stopped. Check scope, runtime and pending patch-recover journal.')
        except Exception:
            return Outcome('INCONCLUSIVE', sid, 'Audit incomplete. Inspect pending patch.')
