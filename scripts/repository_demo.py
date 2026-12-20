"""Interactive shell demo. Real Docker, optional paid provider, temp files only."""
import json
from codeguard.core.orchestrator import Orchestrator
from codeguard.verification import evidence
from scripts.recovery_demo import fake_response

SOURCE = """from billing.rates import percentage

def capped_discount(amount, rate, limit):
    discount = percentage(amount, rate)
    return discount
"""
FIXED = SOURCE.rstrip() + ' if discount <= limit else limit\n'
TARGET = 'billing/pricing.py'
TEST = 'tests/test_pricing.py'
FILES = {
    TARGET: SOURCE,
    'billing/__init__.py': '',
    'billing/rates.py': 'def percentage(amount, rate):\n    return amount * rate // 100\n',
    TEST: """from billing.pricing import capped_discount

def test_above():
    assert capped_discount(510, 10, 50) == 50

def test_at():
    assert capped_discount(500, 10, 50) == 50

def test_below():
    assert capped_discount(490, 10, 50) == 49

def test_zero():
    assert capped_discount(0, 10, 50) == 0
""",
    'tests/test_rates.py': """from billing.rates import percentage

def test_round_down():
    assert percentage(199, 10) == 19
"""
}


def fixture(root):
    for name, text in FILES.items():
        path = root / name
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(text.encode())
    return Orchestrator(root, directory=root.parent / 'audit')


def response(code=FIXED):
    return fake_response(code).replace(b'Subtraction ki jagah addition chahiye.',
                                       b'Discount can exceed the limit.')


def main():
    import argparse
    from contextlib import ExitStack
    from pathlib import Path
    from tempfile import TemporaryDirectory
    from unittest.mock import patch

    from codeguard.cli import _cloud_settings, _interactive, _print_outcome
    from codeguard.llm import Settings, provider
    from codeguard.modules import testguard as tg
    from codeguard.modules.intelligent_shell import interact

    parser = argparse.ArgumentParser()
    parser.add_argument('mode', choices=['proposal', 'apply', 'rollback'], nargs='?', default='proposal')
    parser.add_argument('--live', action='store_true', help='Use configured paid OpenAI after consent')
    args = parser.parse_args()
    if not _interactive():
        raise SystemExit('Use an interactive PowerShell terminal.')
    with TemporaryDirectory() as temp, ExitStack() as stack:
        root = Path(temp) / 'project'
        controller = fixture(root)
        target = root / TARGET
        if args.live:
            settings = _cloud_settings(True)
            print('LIVE OpenAI. Paid provider calls require approval.')
        else:
            settings = Settings(model='offline', cloud=True, input_rate=1, output_rate=1)
            stack.enter_context(patch.object(provider, 'complete', return_value=response()))
            print('SIMULATED OpenAI. Shared approval text mentions cost. No provider calls.')
        print('REAL Docker. Temporary project and audit removed on exit.')
        print('Rollback mode simulates lost evidence after a real post-check.' if args.mode == 'rollback'
              else 'Mode: ' + args.mode)
        print('Enter these lines one at a time. Review each prompt before typing its code.')
        print('ask Why might discount limit fail?')
        print('do discount limit ka bug diagnose karo aur verified fix dikhao' if args.mode == 'proposal'
              else 'do apply the verified fix for discount limit')
        print('ask Why might discount limit fail?')
        print('exit')
        outcomes, runs = [], []
        execute = tg.execute

        def observe(*a, **kw):
            proof = execute(*a, **kw)
            runs.append((proof['status'], target.read_bytes()))
            if args.mode == 'rollback' and len(runs) == 4 and proof['status'] == 'PASSED':
                print('Simulating loss of post-check evidence. Review rollback separately.')
                return dict(status='INCONCLUSIVE')
            return proof

        def display(outcome):
            outcomes.append(outcome)
            _print_outcome(outcome)

        stack.enter_context(patch.object(tg, 'execute', observe))
        code = interact(settings, controller, _interactive, display)
        if code or len(outcomes) != 3 or any(
                o.session_id or 'unconfirmed' not in o.reason for o in outcomes[::2]):
            raise SystemExit('Check Ask / Do / Ask sequence.')
        result = outcomes[1]
        states = ['LOCATED', 'REPRODUCED', 'PASSED']
        if args.mode != 'proposal':
            states.append('PASSED')
        kind = dict(proposal='PROPOSAL', apply='APPLIED', rollback='RESTORED')[args.mode]
        if ([s for s, _ in runs] != states or any(b != SOURCE.encode() for _, b in runs[:3])
                or not result.session_id or TEST + '::test_above' not in result.stdout
                or result.status != ('FAILED' if args.mode == 'rollback' else 'SUCCESS')):
            raise SystemExit('Unexpected evidence. Inspect the runs.')
        for name, text in FILES.items():
            wanted = runs[-1][1] if name == TARGET and args.mode == 'apply' else text.encode()
            if (root / name).read_bytes() != wanted:
                raise SystemExit('File mismatch.')
        proof = evidence.verify(controller, result.session_id)
        if proof.status != 'SUCCESS' or json.loads(proof.stdout)['kind'] != kind:
            raise SystemExit('Proof verification failed.')
        print(kind, 'VERIFIED | SHELL RESUMED | PROTECTED FILES UNCHANGED')
        if input('Append newline to disposable test to verify stale proof? Type YES: ') == 'YES':
            with (root / TEST).open('ab') as stream:
                stream.write(b'\n')
            if evidence.verify(controller, result.session_id).status != 'CONFLICT':
                raise SystemExit('Stale proof was not rejected.')
            print('STALE PROOF REJECTED')


if __name__ == '__main__':
    main()
