"""Bounded, local HMAC receipts. No execution, repair or release authority."""
import base64
import json
import os
import re
from hashlib import sha256
from pathlib import Path

from codeguard.core.orchestrator import Outcome
from codeguard.modules import safe_patch as sp, testguard as tg

FORMAT = 'codeguard.repair.v2'
STATES = {'PROPOSAL': 'COMPLETED', 'APPLIED': 'COMPLETED', 'RESTORED': 'FAILED'}


def require(ok):
    if not ok:
        raise ValueError('Invalid evidence')


def fingerprint(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(',', ':'),
                             allow_nan=False).encode('ascii')).hexdigest()


def policy():
    # Bind the installed repair rules and Docker adapter, never project modules.
    package = Path(__file__).resolve().parents[1]
    names = ('modules/repair_context', 'modules/windows_rename', 'modules/linked_rules', 'modules/advanced', 'modules/general_repair', 'modules/unified_agent', 'modules/impact', 'modules/retry', 'modules/coordinated', 'modules/pair_patch', 'llm/repair', 'modules/recovery', 'modules/discovery', 'modules/safe_patch',
             'modules/repository_repair', 'llm/planner', 'modules/terminal_repair',
             'modules/testguard', 'execution/testguard', 'execution/sandbox',
             'execution/sandbox_snapshot', 'verification/evidence')
    return fingerprint({n: sp.digest((package / (n + '.py')).read_bytes().replace(
        b'\r\n', b'\n')) for n in names})


def receipt(store, sid):
    require(isinstance(sid, str) and re.fullmatch('[0-9a-f]{32}', sid))
    return sp.location(store).with_name('proof-' + sid + '.json')


def audit(store, sid, kind, attempts, pair=False, *, rule_mode=False, general=False):
    session = store.get_session(sid)
    require(session.status == STATES[kind])
    rows = store.list_events(sid, limit=200)
    events = [e.kind for e in rows]
    require(2 <= len(rows) < 200 and events[0] == 'START' and events[-1] == 'END')
    sequence = ['RECOVERY', 'TESTGUARD_APPROVED', 'TESTGUARD_COMPLETE',
                'RECOVERY_REPRODUCED', 'FIX_CONSENT']
    if general:
        require(not pair and not rule_mode and attempts in (1, 2))
        require(events.count('USAGE') == events.count('FIX_CONSENT') == attempts
                and events.count('RECOVERY_RETRYABLE') == attempts-1)
        sequence.append('USAGE')
    if attempts == 2:
        sequence += ['RECOVERY_APPROVED']
        if pair:
            sequence += ['PAIR_CONFIRM_APPROVED']
        sequence += ['RECOVERY_RETRYABLE']
        if general:
            sequence += ['FIX_CONSENT', 'USAGE']
        if pair:
            sequence += ['FIX_CONSENT']
    if rule_mode:
        require(pair and attempts == 1 and events.count('FIX_ACCEPTED') == 1
                and events.count('FIX_CONSENT') == 1 and 'USAGE' not in events
                and 'PAIR_CONFIRM_APPROVED' not in events and 'RECOVERY_RETRYABLE' not in events)
        sequence.append('FIX_ACCEPTED')
    elif pair:
        require('FIX_ACCEPTED' not in events)
        sequence.insert(sequence.index('FIX_CONSENT') + 1, 'USAGE')
        if attempts == 2:
            sequence.append('USAGE')
        require(events.count('USAGE') == attempts)
        require(events.count('FIX_CONSENT') == attempts and
                events.count('PAIR_CONFIRM_APPROVED') == events.count('RECOVERY_RETRYABLE') == attempts-1)
    sequence += ['RECOVERY_APPROVED', 'RECOVERY_VERIFIED']
    if kind != 'PROPOSAL':
        sequence += ['PATCH_APPROVED', 'PATCH_BACKUP']
        if not pair or kind == 'APPLIED':
            sequence += ['PATCH_APPLIED']
        sequence += (['PATCH_PASSED'] if kind == 'APPLIED' else
                     ['PATCH_FAILED', 'PATCH_RESTORE_APPROVED', 'PATCH_RESTORED'])
    cursor = iter(events)
    require(all(event in cursor for event in sequence))
    require(events.count('RECOVERY_APPROVED') == attempts)
    if kind == 'PROPOSAL':
        require(not any(e.startswith('PATCH_') for e in events))
    usage = [e.usage for e in rows if e.usage is not None]
    return dict(events=fingerprint([e.model_dump() for e in rows]),
                session=fingerprint(session.model_dump()), finished_ms=session.updated_at,
                approvals=[[e.sequence, e.kind] for e in rows
                           if e.kind.endswith('_APPROVED') or e.kind == 'FIX_CONSENT'],
                usage=[u.model_dump() for u in usage])


def build(plan, data, report, identity, rules):
    """Rebuild both content digests and validate exact single-file replacement."""
    manifest, paths, payload = plan
    old, checks, line = json.loads(payload)
    new, nodes, number = json.loads(data)
    require(checks == nodes == manifest['checks'] and line == number == manifest['expected_line'])
    require(len(checks) >= 2 and len(set(checks)) == len(checks))
    require([p for p, _ in old] == list(paths) and len(old) == len(new))
    index = paths.index(report['file'])
    require(all(row == new[i] for i, row in enumerate(old) if i != index))
    require(old[index][0] == new[index][0] and old[index] != new[index])
    require(all(c.split('::')[0] != report['file'] for c in checks))
    base, candidate = fingerprint([old, []]), fingerprint([new, []])
    require(base == manifest['snapshot'] and base != candidate)
    before, after = [sp.digest(base64.b64decode(rows[index][1], validate=True))
                     for rows in (old, new)]
    baseline = report['baseline']
    attempts = report['attempts']
    require(1 <= len(attempts) <= 2 and attempts[-1]['snapshot'] == candidate)
    require(baseline['status'] == 'REPRODUCED' and baseline['exit'] == 1
            and baseline['results'] == ['EXPECTED'] + ['PASS'] * (len(checks)-1))
    passed = attempts[-1]['result']
    require(passed['status'] == 'PASSED' and passed['exit'] == 0
            and passed['results'] == ['PASS'] * len(checks))
    for result in [baseline] + [a['result'] for a in attempts]:
        require('cleanup_unknown' not in result and all(
            result[k] == baseline[k] for k in ('python', 'pytest')))
    require(rules == policy())
    from codeguard.modules import general_repair as gr
    general = report.get('discovery', {}).get('request') == gr.GOAL
    if general:
        fields = gr.index({p: base64.b64decode(v, validate=True).decode('ascii').replace('\r\n', '\n')
                           for p, v in old})
        require(all(report['discovery'][key] == value for key, value in fields.items()))
        selected = gr.select(report['discovery'], checks[0])
        require(selected == report['discovery'])
        gr.validate_change(base64.b64decode(old[index][1], validate=True),
                           base64.b64decode(new[index][1], validate=True), selected['function'])
    nested = general or '/' in report['file']
    if nested:
        scope = report['discovery']
        require(scope['owners'][checks[0]] == report['file'] == scope['file']
                and set(scope['checks']) == set(checks) and scope['assertions'][checks[0]] == line)
    return dict(format=FORMAT, general=general, nested=nested, base=base, candidate=candidate, before=before, after=after,
                patch=fingerprint([report['file'], before, after]), root=fingerprint(identity),
                tests=fingerprint([row for i, row in enumerate(old) if i != index]),
                config=fingerprint([checks, line]), checks=len(checks), assertion_line=line,
                runner=manifest['runner'], image=fingerprint(manifest['image']), policy=rules,
                python=passed['python'], pytest=passed['pytest'], baseline='REPRODUCED',
                candidate_result='PASSED', attempts=len(attempts),
                results=fingerprint([report.get('observation'), baseline, attempts]))


def validate_pair(payload, trials, targets, scope, baseline, results, remaining=None):
    """Independently reconstruct both ablations and the exact approved union."""
    from codeguard.modules.repository_repair import signature
    rows, checks, lines = json.loads(payload)
    require(len(targets) == len(set(targets)) == 2 and len(results) == len(trials) == 3)
    require(checks == scope['checks'] and lines == [scope['assertions'][c] for c in checks])
    require(fingerprint([rows, []]) == scope['snapshot'] and len(rows) == len(dict(rows)))
    require(targets[1] == scope['file'] and scope['imports'][targets[1]] == targets[0])
    final = json.loads(trials[-1])[0]
    require([p for p, _ in rows] == [p for p, _ in final] == list(scope['files']))
    for path in targets:
        sp.policy(path)
        a, b = [signature(base64.b64decode(dict(group)[path], validate=True).decode(
            'ascii').replace('\r\n', '\n')) for group in (rows, final)]
        require(a[0] == b[0] and a[1] != b[1])
    require(baseline['status'] == 'PAIR_LOCATED' and baseline['exit'] == 1
            and 'cleanup_unknown' not in baseline and len(baseline['results']) == len(checks))
    failures = [c for c, r in zip(checks, baseline['results']) if r == 'ASSERT']
    require(len(failures) == 2 and {scope['owners'][c] for c in failures} == set(targets)
            and baseline['results'].count('PASS') == len(checks)-2)
    if scope.get('linked'):
        from codeguard.modules import advanced
        selected, pair = advanced.select(scope, rows, failures)
        require(selected == scope and pair == targets)
        advanced.check_edits(trials[-1], targets)
    if remaining is not None:
        require(0 <= remaining < len(checks) and checks[remaining] in failures)
    for i, selected in enumerate((targets[:1], targets[1:], targets)):
        expected = [new if old[0] in selected else old for old, new in zip(rows, final)]
        require(json.loads(trials[i]) == [expected, checks, lines])
        result = results[i]
        located = i < 2 or remaining is not None
        require(result['results'] == ['ASSERT' if (c in failures and scope['owners'][c] not in selected)
                                      or (i == 2 and checks.index(c) == remaining)
                                      else 'PASS' for c in checks])
        require(result['exit'] == int(located) and 'cleanup_unknown' not in result
                and result['status'] == ('LOCATED' if located else 'PASSED')
                and all(result[k] == baseline[k] for k in ('python', 'pytest')))


def current(store, record):
    root = store.project
    identity = tg.identity(root)
    require(record['root'] == fingerprint(identity))
    require(record['policy'] == policy() and record['runner'] == tg.RUNNER)
    require(record['image'] == fingerprint(os.environ.get('CODEGUARD_TESTGUARD_IMAGE')))
    require(not os.path.lexists(sp.location(store)))
    if 'pair' in record:
        require(len(record['pair']) == len(set(record['pair'])) == len(record['states']) == 2)
        allowed = {'PROPOSAL': {'ORIGINAL'}, 'APPLIED': {'APPLIED'},
                   'RESTORED': {'RESTORED', 'UNCHANGED'}}[record['kind']]
        require(set(record['states']) <= allowed)
        if record['kind'] == 'RESTORED':
            require('RESTORED' in record['states'])
    if record['nested']:
        from codeguard.modules.repository_repair import check_layout
        check_layout(root, identity)
    snap = tg.capture(root, identity)
    wanted = record['candidate'] if record['kind'] == 'APPLIED' else record['base']
    require(not snap.omitted and snap.digest == wanted and tg.identity(root) == identity)


def persist(store, sid, kind, evidence, report):
    from codeguard.modules.linked_rules import MODE
    record = dict(evidence, sid=sid, project=store.project_key, kind=kind,
                  audit=audit(store, sid, kind, evidence['attempts'], 'pair' in evidence,
                              general=evidence.get('general', False), rule_mode=evidence.get('mode') == MODE))
    if kind != 'PROPOSAL':
        require(report['patch']['before'] == record['before']
                and report['patch']['after'] == record['after'])
        if kind == 'APPLIED':
            require(report['post'] == report['attempts'][-1]['result'])
        record.update(post=fingerprint(report['post']),
                      post_check='PASSED' if kind == 'APPLIED' else 'NOT_VERIFIED')
    current(store, record)
    path = receipt(store, sid)
    require(not os.path.lexists(path) and not os.path.lexists(path.with_suffix('.key')))
    sealed = sp.seal(path, record, create=True)
    require(len(sealed) < 8192)
    with open(path, 'xb', opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
        sp.write(stream, sealed)
    sp.sync(path.parent)
    require(sp.load(path) == record)
    return fingerprint(record)


def verify(controller, sid):
    """Check a historical record against the observed workspace without rerunning tests."""
    try:
        store = controller.store
        path = receipt(store, sid)
        record = sp.load(path)
        kind = record['kind']
        if record.get('format') == 'codeguard.repair.v1':
            return Outcome('CONFLICT', sid, 'Earlier proof policy. Reverify.')
        require(record['format'] == FORMAT and record['sid'] == sid and kind in STATES
                and record['project'] == store.project_key and controller.root == store.project)
        from codeguard.modules.linked_rules import MODE
        require(record['audit'] == audit(store, sid, kind, record['attempts'], 'pair' in record,
                                          general=record.get('general', False), rule_mode=record.get('mode') == MODE))
    except Exception:
        return Outcome('INCONCLUSIVE', reason='Proof missing, invalid or audit unavailable.')
    try:
        current(store, record)
    except Exception:
        return Outcome('CONFLICT', sid, 'Proof stale or current scope unavailable. Reverify.')
    summary = {k: record[k] for k in ('format', 'kind', 'base', 'candidate', 'patch', 'tests',
               'config', 'policy', 'checks', 'assertion_line', 'baseline', 'candidate_result',
               'python', 'pytest', 'attempts')}
    if 'pair' in record:
        if record.get('mode') == MODE:
            summary['proposal_source'] = MODE
        summary.update(pair=record['pair'], states=record['states'], trials=record['trials'])
    summary.update(receipt=fingerprint(record), post_check=record.get('post_check', 'NOT_RUN'),
                   approvals=record['audit']['approvals'], finished_ms=record['audit']['finished_ms'],
                   usage=record['audit']['usage'])
    meaning = {'PROPOSAL': 'Base matches. Candidate tested separately, not applied.',
               'APPLIED': 'Applied snapshot matches the successful post-check.',
               'RESTORED': 'Original snapshot matches. Patch failed verification and was restored.'}
    return Outcome('SUCCESS', sid, 'Local proof matches. ' + meaning[kind]
                   + ' No fresh test run or release authorization.', stdout=json.dumps(summary, indent=2))
