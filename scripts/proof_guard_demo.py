"""Interactive, disposable ProofGuard check using real Docker and offline proposals."""
import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from codeguard.modules.discovery import discover
from codeguard.verification.evidence import verify
from scripts.recovery_demo import fixture, offline, fake_response, SOURCE, TESTS


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true', help='Offer separate temporary publication')
    options = parser.parse_args()
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        raise SystemExit('Interactive terminal required.')
    from codeguard.modules.intelligent_shell import _line
    from secrets import token_hex

    def interactive():
        return sys.stdin.isatty() and sys.stdout.isatty()

    def approve(preview):
        print('Real Docker. Offline model only. Temporary files only.')
        print(preview)
        token = token_hex(4)
        return _line(f'Type {token} to approve this step (Enter cancels): ', interactive) == token and interactive()

    with TemporaryDirectory() as folder:
        root = Path(folder) / 'project'
        agent = fixture(root)
        fixed = SOURCE.replace('-', '+')
        print('Temporary fixture and private audit will be removed on exit.')
        print('After verification this demo changes only a temporary test to check stale evidence.')
        print(SOURCE, TESTS, sep='\n')
        outcome = discover(agent, 'Correct the addition operation.', confirm=approve,
                           planner=offline(lambda *_: fake_response(fixed)),
                           progress=print, apply=options.apply)
        print(outcome.status, outcome.reason)
        if outcome.status != 'SUCCESS':
            raise SystemExit('Repair incomplete. No proof assumed.')
        result = verify(agent, outcome.session_id)
        print(result.status, result.reason, result.stdout)
        expected = 'APPLIED' if options.apply else 'PROPOSAL'
        test = root / 'test_calc.py'
        if (result.status != 'SUCCESS' or json.loads(result.stdout)['kind'] != expected
                or (root / 'calc.py').read_bytes() != (fixed if options.apply else SOURCE).encode()
                or test.read_bytes() != TESTS.encode()):
            raise SystemExit('Evidence or file check failed.')
        test.write_bytes(TESTS.replace('== 5', '== 6').encode())
        if verify(agent, outcome.session_id).status != 'CONFLICT':
            raise SystemExit('Expected stale evidence.')
        print('PROOFGUARD VERIFIED |', expected, '| CHANGED TEST REJECTED')


if __name__ == '__main__':
    main()
