"""Review-only recovery for small, trusted arithmetic fixtures."""
import ast
import base64
import hashlib
import json
import re
from difflib import unified_diff
from time import monotonic

from codeguard.core.orchestrator import Outcome
from codeguard.llm.advice import safe
from codeguard.llm.repair import LANGUAGES
from codeguard.modules import testguard as tg
from codeguard.modules.safe_fix import comparison
from codeguard.storage import AuditEvent


def signature(text):
    # Keep the entire function header immutable. No calls, attributes or globals.
    if (not safe(text) or len(text) > 1800 or not text.isascii()
            or not re.fullmatch(r'def [a-zA-Z]\w*\([a-zA-Z][\w, ]*\):\n +return [\w +*/%()<>!=-]+\n?', text)
            or '**' in text or '__' in text):
        raise ValueError
    tree = ast.parse(text)
    fn, = tree.body
    ret, = fn.body
    args = [a.arg for a in fn.args.args]
    if (not isinstance(ret, ast.Return) or len(set(args)) != len(args)
            or fn.name.startswith('test_') or len(list(ast.walk(tree))) > 48):
        raise ValueError
    for node in ast.walk(ret.value):
        if not isinstance(node, (ast.BinOp, ast.UnaryOp, ast.Name, ast.Load, ast.Constant,
                                 ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod,
                                 ast.USub, ast.UAdd, ast.Compare, ast.Lt, ast.LtE, ast.Gt,
                                 ast.GtE, ast.Eq, ast.NotEq)):
            raise ValueError
        if isinstance(node, ast.Name) and node.id not in args:
            raise ValueError
        if isinstance(node, ast.Constant) and (type(node.value) is not int or abs(node.value) > 9999):
            raise ValueError
    return text.splitlines()[0], ast.dump(ret.value)


def recover(controller, planner, file, target, line, protect, goal, language, *, confirm, apply=False, progress=lambda message: None):
    store = controller.store
    try:
        store.migrate()
        sid = store.start_session()
    except Exception:
        return Outcome('INCONCLUSIVE', reason='Audit unavailable.')
    deadline = monotonic() + 300
    report = {'attempts': []}

    def log(kind):
        store.append_event(AuditEvent(session_id=sid, kind=kind))

    def finish_proof(state, note, kind, facts, suffix=''):
        store.finish_session(sid, state)
        try:
            receipt = evidence.persist(store, sid, kind, facts, report)
        except (Exception, KeyboardInterrupt):
            return Outcome('INCONCLUSIVE', sid, note + ' Proof unavailable. Inspect before retrying.',
                           stdout=json.dumps(report, indent=2))
        report['proof'] = dict(kind=kind, sha256=receipt)
        return Outcome('SUCCESS' if state == 'COMPLETED' else state, sid,
                       note + ' Local proof recorded.',
                       stdout=json.dumps(report, indent=2) + suffix)

    def end(state, note):
        store.finish_session(sid, state)
        return Outcome('SUCCESS' if state == 'COMPLETED' else state, sid, note,
                       stdout=json.dumps(report, ensure_ascii=False, indent=2))

    try:
        from codeguard.verification import evidence
        rules = evidence.policy()
        log('RECOVERY')
        from codeguard.modules import general_repair as gr, repair_context as rc
        automatic = file is None
        general = automatic and goal == gr.GOAL
        validate = signature
        nested = False
        if automatic:
            from codeguard.modules.discovery import inspect_fixture
            if (language not in LANGUAGES or not safe(goal) or len(goal) > 300
                    or (apply and planner is None)):
                return end('DENIED', 'Check goal, language and repair settings.')
            root = tg.canonicalize_root(controller.root)
            identity = tg.identity(root)
            progress('Scanning reviewed fixture without importing it...')
            def inspect_scope():
                return gr.inventory(root, identity) if general else inspect_fixture(root, identity, goal)

            inventory = inspect_scope()
            scope, request = inventory
            nested = 'owners' in scope
            from codeguard.modules.repository_repair import TOPICS
            if not nested and goal in (v[2] for v in TOPICS.values()):
                return end('DENIED', 'Requested package operation unavailable.')
            if nested:
                from codeguard.modules.repository_repair import signature as validate
            report['discovery'] = scope

            def unchanged():
                if monotonic() >= deadline:
                    raise TimeoutError
                if inspect_scope() != inventory:
                    raise FileExistsError

            log('TESTGUARD')
            preview = ('Trusted fixture only. Approve discovery and one confirmation run '
                       'of these same checks in disposable Docker? Each run: 30 s, 256 MiB, '
                       '0.5 CPU, 32 processes. No network, mounts or model charges. '
                       'Any paid request or edit needs separate consent. Session: 300 s.\n'
                       + json.dumps(scope, indent=2))
            if confirm(preview) is not True:
                return end('CANCELLED', 'Discovery declined.')
            log('TESTGUARD_APPROVED')
            progress('Running discovery in TestGuard...')
            unchanged()
            found = tg.execute(request, scope['image'], len(scope['checks']), discovery=True)
            report['observation'] = found
            unchanged()
            rows = found.get('results', [])
            if ('cleanup_unknown' in found or found['status'] != 'LOCATED'
                    or found.get('exit') != 1 or len(rows) != len(scope['checks'])
                    or rows.count('ASSERT') != 1 or rows.count('PASS') != len(rows)-1):
                log('TESTGUARD_INCOMPLETE')
                return end('INTERRUPTED' if found['status'] == 'INTERRUPTED' else 'INCONCLUSIVE',
                           'No unique assertion with passing controls. See observation.')
            log('TESTGUARD_COMPLETE')
            target = scope['checks'][rows.index('ASSERT')]
            if general:
                scope = gr.select(scope, target)
                report['discovery'] = scope
            file = scope['file']
            if nested and scope['owners'][target] != file:
                return end('DENIED', 'Failure outside requested module. No repair attempted.')
            line = scope['assertions'][target]
            protected = [c for c in scope['checks'] if c != target]
            protect = ','.join(protected)
            progress(f'Confirming {target} at line {line} with {len(protected)} protected checks...')
        if (not protect or language not in LANGUAGES or not safe(goal) or len(goal) > 300
                or (not nested and not re.fullmatch('[A-Za-z][A-Za-z0-9_]*[.]py', file))
                or file.lower().startswith('test_') or file.lower().endswith('_test.py')):
            return end('DENIED', 'Check goal, language, implementation and protected tests.')
        if not automatic:
            root = tg.canonicalize_root(controller.root)
            identity = tg.identity(root)

        def read():
            return tg.review(root, identity, target, line, protect)

        plan = read()
        manifest, paths, payload = plan
        if automatic and (any(manifest[k] != scope[k] for k in ('snapshot', 'image', 'runner'))
                          or paths != scope['files'] or manifest['checks'] != [target, *protected]):
            raise FileExistsError
        files, checks, _ = json.loads(payload)
        if not nested and set(paths) != {file, *(c.split('::')[0] for c in checks)}:
            return end('DENIED', 'Use one implementation and only the reviewed test files.')
        index = paths.index(file)
        original = base64.b64decode(files[index][1], validate=True).decode('ascii')
        source = original.replace('\r\n', '\n')
        if general:
            function = scope['function']
            snippet, return_line = gr.region(source, function)
            initial = ast.dump(gr.functions(source)[function].body[-1].value)
        else:
            header, initial = validate(source)
        seen = {initial}
        report.update(manifest, file=file)

        if apply:
            from codeguard.modules.safe_patch import bind, publish
            binding = bind(root, file, store)

        def current():
            if nested:
                from codeguard.modules.repository_repair import check_layout
                check_layout(root, identity)
            if read() != plan or (apply and bind(root, file, store) != binding):
                raise FileExistsError
            if monotonic() >= deadline:
                raise TimeoutError

        def approve(preview):
            current()
            accepted = confirm(preview)
            current()
            return accepted is True

        log('TESTGUARD')
        if not automatic and not approve('Run all reviewed tests in disposable Docker? Trusted fixtures only. '
                       'No network or host mounts. 30 s, 256 MiB.\n'
                       + json.dumps(dict(manifest, files=paths), indent=2)):
            return end('CANCELLED', 'Baseline declined.')
        log('TESTGUARD_APPROVED')
        current()
        proof = tg.execute(payload, manifest['image'], len(checks))
        report['baseline'] = proof
        current()
        if 'cleanup_unknown' in proof or proof['status'] not in ('PASSED', 'REPRODUCED'):
            log('TESTGUARD_INCOMPLETE')
            return end('INTERRUPTED' if proof['status'] == 'INTERRUPTED' else 'INCONCLUSIVE',
                       'Baseline incomplete.')
        log('TESTGUARD_COMPLETE')
        expected = ['EXPECTED'] + ['PASS'] * (len(checks)-1)
        if (proof['status'] != 'REPRODUCED' or proof['results'] != expected or proof['exit'] != 1):
            return end('INCONCLUSIVE', 'Required failure was not reproduced.')
        if automatic:
            if any(found[k] != proof[k] for k in ('python', 'pytest')):
                return end('INCONCLUSIVE', 'Runtime changed between runs.')
            report['diagnosis'] = dict(failure='AssertionError', target=target, line=line,
                                       protected=protected, function=scope['function'],
                                       expected=scope['expected_values'][target],
                                       implementation=(snippet if general else source).splitlines()[-1].strip(),
                                       summary='Returned value failed the expected equality twice.')
            if general:
                context = rc.context(scope, target, gr.functions(source)[function])
                report['diagnosis'].update(**context, module=file, return_line=return_line,
                                           localization='Direct import and assertion frame, cause unconfirmed')
            progress(json.dumps(report['diagnosis']))
            current()
            if planner is None:
                log('RECOVERY_REPRODUCED')
                return end('COMPLETED', 'Failure confirmed. Local diagnosis only.')
        log('RECOVERY_REPRODUCED')
        packet = dict(source=source, expected=goal, assertion_line=line, failure='AssertionError')
        if nested:
            packet.update(arguments=scope['inputs'][target], wanted=scope['expected_values'][target])
        if general:
            packet.update(source=snippet, selection='direct-function-v1', evidence=context)
        if not general and not approve('OpenAI: up to two paid proposals. Retry includes prior return expression '
                       'and unchanged failure. No test files sent.\n' + json.dumps(packet, ensure_ascii=False)):
            return end('CANCELLED', 'Cloud declined.')
        if not general:
            log('FIX_CONSENT')
        for attempt in (1, 2):
            current()
            if general:
                if not approve(rc.review(packet)):
                    return end('CANCELLED', 'Paid proposal declined.')
                log('FIX_CONSENT')
                current()
            progress(f'Requesting proposal {attempt}...')
            current()
            candidate, error = planner.recover(packet, language, audit=(store, sid), consent=True)
            current()
            if error:
                return end('BUDGET_EXHAUSTED' if error == 'budget_exhausted' else 'INCONCLUSIVE',
                           'Provider stopped.')
            if general:
                proposed, expr = gr.edit(source, function, candidate.code)
                candidate = candidate.model_copy(update={'code': proposed})
            else:
                new_header, expr = validate(candidate.code)
                if new_header != header:
                    return end('DENIED', 'Repeated or unsupported edit.')
            if expr in seen or not safe(candidate.cause):
                return end('DENIED', 'Repeated or unsupported edit.')
            seen.add(expr)
            code = candidate.code
            if '\r\n' in original:
                code = code.replace('\n', '\r\n')
            files[index][1] = base64.b64encode(code.encode()).decode()
            digest = hashlib.sha256(json.dumps([files, []], separators=(',', ':')).encode()).hexdigest()
            data = json.dumps([files, checks, line]).encode()
            diff = '\n'.join(unified_diff(source.splitlines(), candidate.code.splitlines(),
                                          'a/'+file, 'b/'+file, lineterm=''))
            review = comparison(source, candidate)
            preview = dict(attempt=attempt, hypothesis=review['cause'], snapshot=digest,
                           original=manifest['snapshot'], checks=checks, image=manifest['image'])
            if not approve('Run this exact candidate in fresh TestGuard Docker?\n'
                           + json.dumps(preview, ensure_ascii=False) + '\n' + diff):
                return end('CANCELLED', 'Candidate declined.')
            log('RECOVERY_APPROVED')
            current()
            progress('Checking candidate against all reviewed tests...')
            current()
            result = tg.execute(data, manifest['image'], len(checks))
            report['attempts'].append(dict(snapshot=digest, result=result))
            current()
            if ('cleanup_unknown' in result or any(result.get(k) != proof[k] for k in ('pytest','python'))):
                return end('INTERRUPTED' if result['status'] == 'INTERRUPTED' else 'INCONCLUSIVE',
                           'Runtime or cleanup unconfirmed.')
            if (result['status'] == 'PASSED' and result['results'] == ['PASS'] * len(checks)
                    and result['exit'] == 0):
                facts = evidence.build(plan, data, report, identity, rules)
                log('RECOVERY_VERIFIED')
                current()
                if apply:
                    state, note = publish(root, store, sid, binding, plan, data, digest,
                                          result, current, confirm, log, report, language, deadline)
                    if state == 'COMPLETED':
                        return finish_proof(state, note, 'APPLIED', facts)
                    if state == 'FAILED' and 'post' in report:
                        return finish_proof(state, note, 'RESTORED', facts)
                    return end(state, note)
                return finish_proof('COMPLETED', 'Protected checks passed. Proposal only.',
                                    'PROPOSAL', facts, '\n' + preview['hypothesis'] + '\n' + diff)
            if (result['status'] != 'REPRODUCED' or result['results'] != expected or result['exit'] != 1):
                return end('INCONCLUSIVE', 'Candidate rejected. See protected results.')
            if general and attempt == 2:
                break
            if general:
                packet['feedback'] = rc.retry_feedback(result, len(checks))
            log('RECOVERY_RETRYABLE')
            packet['failed_return'] = candidate.code.splitlines()[return_line-1 if general else -1]
        return end('FAILED', 'Both proposals reproduced the failure.')
    except (Exception, KeyboardInterrupt) as exc:
        state = {KeyboardInterrupt: 'INTERRUPTED', FileExistsError: 'CONFLICT',
                 TimeoutError: 'BUDGET_EXHAUSTED', ValueError: 'DENIED',
                 SyntaxError: 'DENIED'}.get(type(exc), 'INCONCLUSIVE')
        try:
            if isinstance(exc, (ValueError, SyntaxError)):
                return end('DENIED', 'Unsupported or ambiguous scope, settings or edit. Check package imports, tests and goal.')
            note = 'Stopped. Check snapshot, proposal, deadline and audit.'
            if apply:
                note += ' Inspect workspace and run patch-recover if a patch is pending.'
            return end(state, note)
        except Exception:
            return Outcome('INCONCLUSIVE', sid, 'Audit incomplete.')
