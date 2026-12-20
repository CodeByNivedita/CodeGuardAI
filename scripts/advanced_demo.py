"""Offline simulation on a temporary warehouse. No model, Docker or host project imports."""
import base64
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from codeguard.core.orchestrator import Orchestrator
from codeguard.execution.testguard import decode
from codeguard.modules import advanced, generated_checks, testguard as tg, unified_agent
from codeguard.verification import evidence
from codeguard.verification.session_summary import summary, render
from scripts.recovery_demo import offline, fake_response

HELPER = 'packing/cartons.py'
CALLER = 'packing/storage.py'
TARGET = CALLER + '::slots'
FIX = dict(helper='(units + size - 1) // size', caller='boxes + 1 if boxes > 3 else boxes')
CASE = dict(arguments=[6, 2], expected=3)
FILES = {
    'packing/__init__.py': '',
    HELPER: 'def cartons(units, size):\n    return units // size\n',
    CALLER: ('from packing.cartons import cartons\n\ndef slots(units, size):\n'
             '    boxes = cartons(units, size)\n    return boxes + 1 if boxes > 3 else 0\n'),
    'packing/spares.py': 'def spare(n):\n    return n + 1\n',
    'tests/test_cartons.py': ('from packing.cartons import cartons\n\n'
                              'def test_partial():\n    assert cartons(5, 2) == 3\n\n'
                              'def test_exact():\n    assert cartons(4, 2) == 2\n'),
    'tests/test_storage.py': ('from packing.storage import slots\n\n'
                              'def test_small():\n    assert slots(2, 2) == 1\n\n'
                              'def test_large():\n    assert slots(8, 2) == 5\n'),
    'tests/test_spares.py': 'from packing.spares import spare\n\ndef test_spare():\n    assert spare(1) == 2\n'
}


def fixture(root):
    for name, text in FILES.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode())
    return Orchestrator(root, directory=root.parent / 'audit')


def response(value):
    body = json.loads(fake_response('unused'))
    body['choices'][0]['message']['content'] = json.dumps(value)
    return json.dumps(body).encode()


def worker(payload, image, size, *, discovery):
    rows, tests, lines = json.loads(payload)
    files = {p: base64.b64decode(data).decode().replace('\r\n', '\n') for p, data in rows}
    failed = set()
    if files[HELPER] == FILES[HELPER]:
        failed.add('test_partial')
    if files[CALLER] == FILES[CALLER]:
        failed.add('test_small')
    if 'boxes >= 3' in files[CALLER]:
        failed.add('test_generated_boundary')
    results = ['ASSERT' if c.split('::')[1] in failed else 'PASS' for c in tests]
    return decode(json.dumps([int(bool(failed)), 'MATCH', results, '8.4', '3.13']), size, discovery)


def main():
    print('OFFLINE SIMULATION | scripted provider, worker and consent | LIVE PUBLICATION BLOCKED')
    with TemporaryDirectory() as folder, patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE='sha256:'+'a'*64):
        root = Path(folder).resolve() / 'warehouse'
        agent = fixture(root)
        print('Static dependent tests:', advanced.repository_map(root)['files'][HELPER]['related_tests'])
        with patch.object(tg, 'execute', side_effect=worker) as runner, patch.object(
                evidence, 'FORMAT', 'offline.advanced.demo.v1'):
            _, out = unified_agent.run(agent, 'do linked fix apply karo', cloud=True, apply=True,
                                       guard_factory=lambda: offline(lambda *_: response(FIX)),
                                       confirm=lambda _: True, progress=print)
            report = summary(agent, out.session_id)
            print(render(report))
            if out.status != 'SUCCESS' or report['kind'] != 'APPLIED' or runner.call_count != 6:
                raise SystemExit('Simulation stopped: ' + out.reason)
            result = generated_checks.propose(agent, TARGET, offline(lambda *_: response(CASE)),
                                               lambda _: True, linked=True)
            print(result.status, result.reason, result.stdout)
            if result.status != 'SUCCESS' or runner.call_count != 9 or 'Only the new' not in result.reason:
                raise SystemExit('Generated test simulation failed')
            for p, text in FILES.items():
                if p not in (HELPER, CALLER) and (root/p).read_bytes() != text.encode():
                    raise SystemExit('Unexpected change')
        if summary(agent, out.session_id)['proof'] != 'INCONCLUSIVE':
            raise SystemExit('Proof isolation failed')
        print('Production reader rejected simulation. Test preview only.')


if __name__ == '__main__':
    main()
