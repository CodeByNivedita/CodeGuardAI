"""Two disposable projects. Real Docker, offline model, explicit approvals."""
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from codeguard.modules import testguard as tg
from codeguard.modules.recovery import recover
from scripts.recovery_demo import ARGS, SOURCE, TESTS, fake_response, fixture, offline


def confirm(message):
    print(message)
    return sys.stdin.isatty() and input('Type YES to approve: ') == 'YES'


def run(fault):
    print('Disposable project. Offline model. Real Docker. Fault injection:', fault)
    with TemporaryDirectory() as temp:
        root = Path(temp) / 'project'
        agent = fixture(root)
        target = root / 'calc.py'
        fixed = SOURCE.replace('-', '+')
        planner = offline(lambda *_: fake_response(fixed))
        execute = tg.execute
        states = []

        def observe(payload, image, size):
            proof = execute(payload, image, size)
            states.append(proof['status'])
            print('Docker check', len(states), proof['status'])
            if len(states) == 3:
                if target.read_bytes() != fixed.encode():
                    raise RuntimeError('Applied bytes differ')
                if fault and proof['status'] == 'PASSED':
                    print('Injecting loss of post-check evidence after a real Docker pass.')
                    return dict(status='INCONCLUSIVE')
            return proof

        print(SOURCE, TESTS, sep='\n')
        with patch.object(tg, 'execute', observe):
            out = recover(agent, planner, *ARGS, confirm=confirm, apply=True)
        print(out.status, out.reason)
        if (states != ['REPRODUCED', 'PASSED', 'PASSED']
                or out.status != ('FAILED' if fault else 'SUCCESS')
                or target.read_bytes() != (SOURCE if fault else fixed).encode()
                or (root / 'test_calc.py').read_bytes() != TESTS.encode()
                or (agent.store.directory / (out.session_id + '.bak')).read_bytes() != SOURCE.encode()
                or not (agent.store.directory / (out.session_id + '.receipt')).is_file()):
            raise SystemExit('Demo incomplete. No real project was targeted.')
        print('ROLLBACK VERIFIED' if fault else 'APPLICATION VERIFIED')


if __name__ == '__main__':
    run(False)
    run(True)
