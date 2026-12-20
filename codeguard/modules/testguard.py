"""Explicit test execution consent, separate from syntax checks."""
import json
import os
import re

from codeguard.core.context import canonicalize_root
from codeguard.core.orchestrator import Outcome
from codeguard.execution.sandbox_snapshot import capture
from codeguard.execution.testguard import NODE, RUNNER, execute
from codeguard.security.inventory import identity
from codeguard.storage.models import AuditEvent


def review(root, expected, target, line, protect):
    image = os.environ.get('CODEGUARD_TESTGUARD_IMAGE', '')
    if not re.fullmatch(r'sha256:[a-f0-9]{64}', image):
        raise ValueError('Missing test image')
    checks = [target] + (protect.split(',') if protect else [])
    if (not 0 < line <= 131072 or len(checks) > 32 or len(set(checks)) != len(checks)
            or any(len(c) > 200 or not NODE.fullmatch(c) for c in checks)):
        raise ValueError('Invalid check set')
    snap = capture(root, expected)
    if snap.omitted or not snap.paths or any(p.endswith('/conftest.py') or p == 'conftest.py'
                                              for p in snap.paths):
        raise ValueError('Incomplete scope')
    manifest = dict(snapshot=snap.digest, checks=checks, expected_line=line,
                    image=image, runner=RUNNER)
    payload = json.dumps([list(zip(snap.paths, json.loads(snap.contents))), checks, line]).encode()
    return manifest, snap.paths, payload


def baseline(controller, target, line, protect='', *, confirm):
    store = controller.store
    try:
        store.migrate()
        sid = store.start_session()
    except Exception:
        return Outcome('INCONCLUSIVE', reason='Audit unavailable.')

    def record(kind):
        store.append_event(AuditEvent(session_id=sid, kind='TESTGUARD' + kind))

    def finish(status, reason, evidence=''):
        state = {'APPROVAL_DECLINED': 'CANCELLED', 'SUCCESS': 'COMPLETED',
                 'TIMEOUT': 'FAILED'}.get(status, status)
        store.finish_session(sid, state)
        return Outcome(status, sid, reason, stdout=evidence)

    try:
        record('')
        root = canonicalize_root(controller.root)
        expected = identity(root)

        def read():
            return review(root, expected, target, line, protect)

        plan = read()
        manifest, paths, payload = plan
        preview = ('Execute reviewed Python code with pytest in disposable Docker?\n'
                   'Only approve trusted fixtures. All discovered tests will run.\n'
                   'No network/host mounts. 256 MiB, 0.5 CPU, 32 processes, 30 s.\n'
                   + json.dumps(dict(manifest, files=paths), indent=2))
        if confirm(preview) is not True:
            return finish('APPROVAL_DECLINED', 'No tests executed.')
        if read() != plan:
            return finish('CONFLICT', 'Scope changed. Review again.')
        record('_APPROVED')
        result = execute(payload, manifest['image'], len(manifest['checks']))
        if read() != plan:
            result = dict(status='CONFLICT', **{k: v for k, v in result.items()
                                               if k == 'cleanup_unknown'})
        label = result['status']
        complete = label in ('PASSED', 'REPRODUCED')
        record('_COMPLETE' if complete else '_INCOMPLETE')
        status = 'SUCCESS' if complete else (
            label if label in ('TIMEOUT','INTERRUPTED','CONFLICT') else 'INCONCLUSIVE')
        return finish(status, label, json.dumps(dict(manifest, **result), sort_keys=True))
    except (Exception, KeyboardInterrupt) as error:
        try:
            if isinstance(error, KeyboardInterrupt):
                return finish('INTERRUPTED', 'TestGuard interrupted.')
            return finish('INCONCLUSIVE', 'Check trusted image, scope, checks, Docker and audit.')
        except Exception:
            return Outcome('INCONCLUSIVE', sid, 'Audit closure unconfirmed.')
