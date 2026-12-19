"""Disposable Docker demo using the existing offline Planner transport."""
import json
import secrets
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from codeguard.modules.terminal_repair import route
from codeguard.security.inventory import identity
from codeguard.verification.evidence import verify
from scripts import pair_demo as pair
from scripts.recovery_demo import offline

FIRST = dict(pair.FIX, caller='limit if discount > limit + 1 else discount')


def fixture(root):
    agent = pair.fixture(root)
    test = pair.repo.TEST
    (root / test).write_bytes(pair.FILES[test].replace('510', '519').encode())
    return agent


def main():
    if not sys.stdin.isatty():
        raise SystemExit('Interactive terminal required.')

    def approve(prompt):
        code = secrets.token_hex(3)
        print(prompt)
        return input('Real Docker, simulated provider. Approve with ' + code + ': ') == code

    with TemporaryDirectory() as tmp:
        root = Path(tmp) / 'project'
        agent = fixture(root)
        replies = iter([FIRST, pair.FIX])
        planner = offline(lambda *_: pair.response(json.dumps(next(replies))))
        args = root, identity(root), agent, planner, approve, print
        print('Disposable files and audit deleted on exit. Ten Docker runs. No paid calls.')
        for name in sorted(pair.FILES):
            print(name, (root / name).read_text())
        print(route('repo ka impact dikhao', False, *args).reason)
        result = route(pair.APPLY + ' retry ke saath', True, *args)
        print(result.status, result.reason)
        if result.status != 'SUCCESS':
            raise SystemExit('Stopped without verified application.')
        proof = verify(agent, result.session_id)
        if (proof.status != 'SUCCESS' or json.loads(proof.stdout)['kind'] != 'APPLIED'
                or json.loads(proof.stdout)['attempts'] != 2
                or (root / pair.TARGET).read_text() != pair.repo.FIXED
                or (root / pair.HELPER).read_text() != pair.repo.FILES[pair.HELPER]):
            raise SystemExit('Missing two-attempt proof.')
        print('RETRY VERIFIED | TWO ATTEMPTS | APPLIED | PROOF VERIFIED')


if __name__ == '__main__':
    main()
