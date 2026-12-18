"""Two sequential Safe Patch swaps with a shared authenticated recovery journal."""
from contextlib import ExitStack
import os
from time import monotonic
from uuid import uuid4

from codeguard.core.orchestrator import Outcome
from codeguard.modules import safe_patch as sp, testguard as tg
from codeguard.modules.coordinated import source
from codeguard.modules.repository_repair import check_layout, signature
from codeguard.storage import AuditEvent
from codeguard.verification import evidence as ev


def observe(root, path, journal):
    sp.check(sp.load(path) == journal and len(journal['items']) == 2)
    identity = tuple(journal['root'])
    sp.check(tg.identity(root) == identity)
    states = []
    for item in journal['items']:
        sp.policy(item['file'])
        sp.validate_parent(root, item)
        sp.check(item['root'] == journal['root'])
        sp.original(path, item)
        mark = sp.stamp(root / item['file'])
        if mark == item['before'] or mark == item.get('restored'):
            states.append(0)
        else:
            sp.check(mark == item.get('after') and mark[-1] == item['wanted'])
            states.append(1)
    check_layout(root, identity, stage=journal.get('stage'))
    snap = tg.capture(root, identity)
    sp.check(not snap.omitted and snap.digest == journal['snapshots'][states[0]+2*states[1]])
    return states


def change(root, path, journal, index, data, expected, expires, restore=False):
    def guard():
        sp.check(observe(root, path, journal) == expected and monotonic() < expires)
        if not restore:
            sp.check(ev.policy() == journal['policy']
                     and ev.fingerprint(os.getenv('CODEGUARD_TESTGUARD_IMAGE')) == journal['image'])

    with ExitStack() as stack:
        for item in journal['items']:
            stack.enter_context(sp.pinned(root, item['root'], item['file']))
        guard()
        sp.swap(root, path, journal['items'][index], data, guard, restore, journal=journal)
        expected[index] = int(not restore)
        guard()


def rollback(root, path, journal, confirm, log):
    states = observe(root, path, journal)
    items = journal['items']
    if not any(states):
        sp.finish(path, journal, 'ORIGINAL')
        return 'INCONCLUSIVE', 'Both originals verified. No outstanding writes.', None
    preview = '\n'.join(f"{i['file']} {i['wanted']} -> {i['before'][-1]}"
                        for i, changed in zip(items, states) if changed)
    expires = monotonic() + 120
    if confirm('ROLLBACK changed files from verified backups?\n' + preview) is not True:
        return 'INCONCLUSIVE', 'Rollback declined. Unverified changes remain. Use patch-recover.', None
    log('PATCH_RESTORE_APPROVED')
    for index in (1, 0):
        if states[index]:
            change(root, path, journal, index, sp.original(path, items[index]), states, expires, True)
    sp.check(observe(root, path, journal) == [0, 0])
    log('PATCH_RESTORED')
    sp.finish(path, journal, 'RESTORED')
    return 'FAILED', 'Patch failed. Both original files verified.', 'RESTORED'


def publish(store, sid, bindings, facts, rows, final, scope, report, approve, confirm, log, diff, deadline):
    import json
    root, path = store.project, sp.location(store)
    updated, checks, lines = json.loads(final)
    sp.check(len(bindings) == 2 and [b[0] for b in bindings] == facts['pair']
             and len(set(facts['pair'])) == 2 and checks == scope['checks']
             and lines == list(scope['assertions'].values())
             and ev.fingerprint([updated, []]) == facts['candidate']
             and ev.fingerprint([rows, []]) == facts['base']
             and [p for p, _ in updated] == [p for p, _ in rows]
             and all(a == b for a, b in zip(rows, updated) if a[0] not in facts['pair']))
    passed = report['attempts'][-1]['result']
    sp.check(passed['status'] == 'PASSED' and passed['results'] == ['PASS']*len(checks)
             and passed['exit'] == 0 and 'cleanup_unknown' not in passed)
    items, originals, candidates = [], [], []
    for index, (file, before, identity, parents) in enumerate(bindings):
        sp.policy(file)
        old, new = [source(group, file) for group in (rows, updated)]
        a, b = [signature(s.replace('\r\n', '\n')) for s in (old, new)]
        sp.check(a[0] == b[0] and a[1] != b[1] and before[-1] == sp.digest(old.encode())
                 == facts['before'][index] and sp.digest(new.encode()) == facts['after'][index])
        items.append(dict(file=file, before=before, wanted=facts['after'][index],
                          parents=parents, root=identity, sid=uuid4().hex))
        originals.append(old.encode())
        candidates.append(new.encode())
    journal = dict(format='pair-1', sid=sid, items=items, root=bindings[0][2],
                   snapshots=[facts['base'], *facts['trials']], policy=facts['policy'],
                   image=facts['image'], binding=facts['patch'])
    if not approve('APPLY both sequentially? Two private backups, fresh Docker post-check, '
                   'separate rollback approval. Partial visibility possible.\n'
                   + ascii(str(root)) + '\n' + facts['patch'] + '\n' + diff):
        return 'CANCELLED', 'Application declined.', None
    log('PATCH_APPROVED')
    for item, data in zip(items, originals):
        with open(sp.backup(path, item), 'xb', opener=lambda p, f: os.open(p, f, 0o600)) as stream:
            sp.write(stream, data)
        sp.check(sp.original(path, item) == data)
    sp.sync(path.parent)
    log('PATCH_BACKUP')
    sp.check(not os.path.lexists(path))
    sp.save(path, journal)
    states = [0, 0]
    expires = min(deadline, monotonic()+30)
    report['post'] = dict(status='INCOMPLETE')
    try:
        for index in (0, 1):
            change(root, path, journal, index, candidates[index], states, expires)
        log('PATCH_APPLIED')
        post = tg.execute(final, scope['image'], len(checks), discovery='pair')
        sp.check(post == passed and observe(root, path, journal) == [1, 1]
                 and ev.policy() == facts['policy'] and monotonic() < deadline
                 and os.getenv('CODEGUARD_TESTGUARD_IMAGE') == scope['image'])
        report['post'] = post
    except (Exception, KeyboardInterrupt):
        log('PATCH_FAILED')
        state, note, kind = rollback(root, path, journal, confirm, log)
        if kind:
            facts['states'] = ['RESTORED' if s else 'UNCHANGED' for s in states]
        return state, note, kind
    log('PATCH_PASSED')
    sp.finish(path, journal, 'VERIFIED')
    facts['states'] = ['APPLIED']*2
    return 'COMPLETED', 'Both files applied and retested.', 'APPLIED'


def resume(store, root, path, journal, confirm):
    sp.check(root == store.project)
    states = observe(root, path, journal)
    active = store.list_sessions(status='CREATED')
    if active:
        sp.check(len(active) == 1 and active[0].session_id in (journal['sid'], journal.get('resume')))
        if confirm('Confirm previous patch process stopped and close interrupted audit?') is not True:
            return Outcome('CANCELLED', reason='Session unchanged.')
        store.recover_interrupted(active[0].session_id)
    sid = store.start_session()

    def log(kind):
        store.append_event(AuditEvent(session_id=sid, kind=kind))

    try:
        log('PATCH_RESUME')
        sp.check(observe(root, path, journal) == states)
        journal['resume'] = sid
        sp.save(path, journal)
        stage = journal.get('stage')
        if stage and os.path.lexists(root / stage[0]):
            if confirm('Remove verified interrupted staging file ' + stage[0] + '?') is not True:
                store.finish_session(sid, 'CANCELLED')
                return Outcome('CANCELLED', sid, 'Staging file retained.')
            sp.check(observe(root, path, journal) == states and sp.stamp(root / stage[0]) == stage[1])
            (root / stage[0]).unlink()
            sp.sync(root)
        if journal.get('state') == 'VERIFIED' and states == [1, 1]:
            sp.finish(path, journal, 'VERIFIED')
            state, note = 'COMPLETED', 'Previously verified pair present.'
        else:
            state, note, kind = rollback(root, path, journal, confirm, log)
            if kind or not any(states):
                state = 'COMPLETED'
        store.finish_session(sid, state)
        return Outcome('SUCCESS' if state == 'COMPLETED' else state, sid, note)
    except (Exception, KeyboardInterrupt):
        store.finish_session(sid, 'CONFLICT')
        raise
