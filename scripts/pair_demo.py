"""Real TestGuard and simulated provider, disposable project only."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

from codeguard.modules import testguard as tg
from codeguard.modules.terminal_repair import route
from codeguard.verification import evidence
from scripts import repository_demo as repo
from scripts.recovery_demo import offline, fake_response

HELPER = 'billing/rates.py'
TARGET = repo.TARGET
APPLY = 'two-file discount ka verified fix apply karo'
FIX = dict(helper='amount * rate // 100', caller='discount if discount <= limit else limit')
FILES = dict(repo.FILES)
FILES[HELPER] = FILES[HELPER].replace('amount * rate', '(amount * rate + 99)')
FILES['tests/test_rates.py'] += '\ndef test_exact():\n    assert percentage(200, 10) == 20\n'


def fixture(root):
    controller = repo.fixture(root)
    for p, text in FILES.items():
        (root / p).write_bytes(text.encode())
    return controller


def response(content=None):
    body = json.loads(fake_response('unused'))
    body['choices'][0]['message']['content'] = json.dumps(FIX) if content is None else content
    return json.dumps(body).encode()


def main():
    import secrets
    if not sys.stdin.isatty():
        raise SystemExit('Interactive terminal required.')

    def confirm(prompt):
        code = secrets.token_hex(3)
        print(prompt)
        return input('Simulated OpenAI, real Docker. Type ' + code + ' to approve this step: ') == code

    with TemporaryDirectory() as temp:
        root = Path(temp) / 'project'
        agent = fixture(root)
        print('Temporary project and audit deleted on exit. Six Docker runs. No paid calls.')
        for name, text in FILES.items():
            print(name, text)
        result = route(APPLY, True, root, tg.identity(root), agent,
                       offline(lambda *_: response()), confirm, print)
        print(result.status, result.reason)
        if result.status == 'CANCELLED':
            raise SystemExit('Approval declined. Demo cancelled.')
        if result.status != 'SUCCESS':
            raise SystemExit('Verification incomplete. Check TestGuard and approvals.')
        expected = dict(FILES)
        expected[HELPER] = repo.FILES[HELPER]
        expected[TARGET] = repo.FIXED
        if any((root / p).read_bytes() != text.encode() for p, text in expected.items()):
            raise SystemExit('Workspace mismatch.')
        proof = evidence.verify(agent, result.session_id)
        if proof.status != 'SUCCESS' or json.loads(proof.stdout)['kind'] != 'APPLIED':
            raise SystemExit('Proof unavailable.')
        print('PAIR VERIFIED | BOTH SINGLE EDITS INSUFFICIENT | CONTROLS PASSED | PROOF VERIFIED')


if __name__ == '__main__':
    main()
