"""Run the actual shell on a temporary project. Docker is always real."""
import argparse
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from codeguard.cli import _cloud_settings, _interactive, _print_outcome
from codeguard.llm import Settings, provider
from codeguard.modules import testguard as tg
from codeguard.modules.intelligent_shell import interact
from scripts.recovery_demo import SOURCE, TESTS, fixture, fake_response


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['proposal', 'apply', 'rollback'], nargs='?', default='proposal')
    parser.add_argument('--live', action='store_true', help='Use configured paid OpenAI after consent')
    args = parser.parse_args()
    if not _interactive():
        raise SystemExit('Use an interactive PowerShell terminal.')
    with TemporaryDirectory() as temp, ExitStack() as stack:
        root = Path(temp) / 'project'
        controller = fixture(root)
        fixed = SOURCE.replace('-', '+')
        target = root / 'calc.py'
        if args.live:
            settings = _cloud_settings(True)
            print('LIVE OpenAI. Paid provider calls require approval.')
        else:
            settings = Settings(model='offline', cloud=True, input_rate=1, output_rate=1)
            stack.enter_context(patch.object(provider, 'complete', return_value=fake_response(fixed)))
            print('SIMULATED OpenAI. Shared approval text mentions cost. No provider calls.')
        print('REAL Docker. Temporary project and audit removed on exit.')
        print('Rollback mode simulates lost evidence after a real post-check.' if args.mode == 'rollback'
              else 'Mode: ' + args.mode)
        print('Enter these lines one at a time. Review each prompt before typing its code.')
        print('ask Why might addition fail?')
        print('do addition ka bug diagnose karo aur verified fix dikhao' if args.mode == 'proposal'
              else 'do apply the verified fix for addition')
        print('ask Why might addition fail?')
        print('exit')
        outcomes, runs = [], []
        execute = tg.execute

        def observe(*a, **kw):
            proof = execute(*a, **kw)
            runs.append((proof['status'], target.read_bytes()))
            if args.mode == 'rollback' and runs[-1] == ('PASSED', fixed.encode()):
                print('Simulating loss of post-check evidence. Review rollback separately.')
                return dict(status='INCONCLUSIVE')
            return proof

        def display(outcome):
            outcomes.append(outcome)
            _print_outcome(outcome)

        stack.enter_context(patch.object(tg, 'execute', observe))
        code = interact(settings, controller, _interactive, display)
        expected = fixed if args.mode == 'apply' else SOURCE
        if (code or len(outcomes) != 3 or
                any(o.session_id or 'unconfirmed' not in o.reason for o in outcomes[::2]) or
                target.read_bytes() != expected.encode() or
                (root / 'test_calc.py').read_bytes() != TESTS.encode()):
            raise SystemExit('Incomplete demo. Check the sequence and file evidence.')
        result = outcomes[1]
        states = ['LOCATED', 'REPRODUCED', 'PASSED']
        if args.mode != 'proposal':
            states.append('PASSED')
        if ([s for s, _ in runs] != states or any(b != SOURCE.encode() for _, b in runs[:3])
                or (len(runs) == 4 and runs[-1][1] != fixed.encode())
                or not result.session_id or 'test_calc.py::test_sum' not in result.stdout
                or 'test_calc.py::test_zero' not in result.stdout or '"line": 4' not in result.stdout
                or result.status != ('FAILED' if args.mode == 'rollback' else 'SUCCESS')
                or (args.mode == 'rollback' and 'restored' not in result.reason)
                or (args.mode == 'proposal' and '+    return a + b' not in result.stdout)):
            raise SystemExit('Exact example not verified. Inspect outcome, runtime and diff.')
        print(args.mode.upper(), 'VERIFIED | SHELL RESUMED | TEST FILE UNCHANGED')


if __name__ == '__main__':
    main()
