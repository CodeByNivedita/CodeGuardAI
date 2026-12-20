import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from codeguard.modules import testguard as tg
from codeguard.modules.terminal_repair import route
from codeguard.verification import evidence
from scripts.recovery_demo import offline
from scripts.repository_demo import fixture, response, SOURCE, TARGET, TEST, FIXED, FILES

GOAL = 'discount limit ka bug diagnose karo aur verified fix dikhao'
APPLY = 'apply the verified fix for discount limit'


def result(status, first='PASS'):
    return dict(status=status, results=[first] + ['PASS'] * 4, python='3.13',
                pytest='8.4', exit=int(first != 'PASS'))


class RepositoryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'project'
        self.controller = fixture(self.root)
        self.target = self.root / TARGET
        self.sent = []
        self.reply = response()
        self.results = [result('LOCATED', 'ASSERT'), result('REPRODUCED', 'EXPECTED'),
                        result('PASSED'), result('PASSED')]
        self.enterContext(patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE='sha256:'+'a'*64))
        self.execute = self.enterContext(patch.object(tg, 'execute', side_effect=self.results))

    def invoke(self, text=GOAL, confirm=lambda _: True, execute=True):
        def send(cfg, body, deadline):
            self.sent.append(body)
            return self.reply

        return route(text, execute, self.root, tg.identity(self.root), self.controller,
                     offline(send), confirm, lambda _: None)

    def test_proposal_and_stale(self):
        out = self.invoke()
        self.assertEqual(out.status, 'SUCCESS', out)
        self.assertEqual(self.target.read_bytes(), SOURCE.encode())
        self.assertIn('+    return discount if', out.stdout)
        self.assertNotIn(b'test_above', self.sent[0])
        self.assertNotIn(b'amount * rate', self.sent[0])
        self.assertEqual(evidence.verify(self.controller, out.session_id).status, 'SUCCESS')
        (self.root / TEST).write_bytes(b'')
        self.assertEqual(evidence.verify(self.controller, out.session_id).status, 'CONFLICT')

    def test_apply(self):
        out = self.invoke(APPLY)
        self.assertEqual(out.status, 'SUCCESS', out)
        for name, source in FILES.items():
            self.assertEqual((self.root/name).read_bytes(), (FIXED if name == TARGET else source).encode())

    def test_rollback(self):
        self.results[-1] = dict(status='INCONCLUSIVE')
        out = self.invoke(APPLY)
        self.assertEqual(out.status, 'FAILED', out)
        self.assertEqual(self.target.read_bytes(), SOURCE.encode())
        self.assertIn('RESTORED', evidence.verify(self.controller, out.session_id).stdout)

    def test_hindi(self):
        self.assertEqual(self.invoke('छूट की सीमा की जाँच करो').status, 'SUCCESS')
        self.assertFalse(self.sent)

    def test_ask(self):
        self.assertIn('capped_discount', self.invoke('why discount limit bug', execute=False).reason)
        self.execute.assert_not_called()

    def test_negative(self):
        for phrase in ('do not fix discount limit', '"fix discount limit"', GOAL+' and push'):
            self.assertEqual(self.invoke(phrase).status, 'INVALID_INPUT')
        self.execute.assert_not_called()

    def test_decline(self):
        self.assertEqual(self.invoke(APPLY, lambda p: not p.startswith('APPLY')).status, 'CANCELLED')
        self.assertEqual(self.target.read_bytes(), SOURCE.encode())

    def test_import_attack(self):
        self.target.write_bytes(b'import os\n'+SOURCE.encode())
        self.assertEqual(self.invoke().status, 'DENIED')
        self.execute.assert_not_called()

    def test_ambiguous(self):
        (self.root/'billing/other.py').write_bytes(SOURCE.encode())
        (self.root/'tests/test_other.py').write_bytes(FILES[TEST].replace('pricing','other').encode())
        self.assertEqual(self.invoke().status, 'DENIED')
        self.execute.assert_not_called()

    def test_wrong_module(self):
        self.results[0]['results'].reverse()
        self.assertEqual(self.invoke().status, 'DENIED')
        self.assertFalse(self.sent)

    def test_provider_failure(self):
        self.reply = b'{}'
        self.assertEqual(self.invoke().status, 'INCONCLUSIVE')
        self.assertEqual(self.execute.call_count, 2)

    def test_reject_call(self):
        self.reply = response(SOURCE.replace('return discount', 'return eval(amount)'))
        self.assertEqual(self.invoke().status, 'DENIED')
        self.assertEqual(self.execute.call_count, 2)

    def test_parent_swap(self):
        def confirm(prompt):
            if prompt.startswith('APPLY'):
                folder = self.target.parent
                saved = self.root.parent/'saved'
                folder.rename(saved)
                folder.mkdir()
                for path in saved.iterdir():
                    path.rename(folder/path.name)
            return True
        self.assertEqual(self.invoke(APPLY, confirm).status, 'CONFLICT')
        self.assertEqual(self.target.read_bytes(), SOURCE.encode())

    def test_protected_drift(self):
        def confirm(prompt):
            if prompt.startswith('Run this exact'):
                (self.root/TEST).write_bytes(b'')
            return True
        self.assertEqual(self.invoke(APPLY, confirm).status, 'CONFLICT')
        self.assertEqual(self.execute.call_count, 2)

    def test_pending_resume(self):
        from codeguard.modules.safe_patch import resume
        self.results[-1] = dict(status='INCONCLUSIVE')
        out = self.invoke(APPLY, lambda msg: not msg.startswith('ROLLBACK'))
        self.assertEqual(out.status, 'INCONCLUSIVE')
        self.assertEqual(self.target.read_bytes(), FIXED.encode())
        self.assertEqual(resume(self.controller, lambda _: True).status, 'SUCCESS')
        self.assertEqual(self.target.read_bytes(), SOURCE.encode())

    def test_configuration(self):
        (self.root/'pytest.ini').write_bytes(b'[pytest]')
        self.assertEqual(self.invoke().status, 'DENIED')
        self.execute.assert_not_called()

    def test_crlf(self):
        self.target.write_bytes(SOURCE.replace('\n', '\r\n').encode())
        self.assertEqual(self.invoke(APPLY).status, 'SUCCESS')
        self.assertEqual(self.target.read_bytes(), FIXED.replace('\n', '\r\n').encode())

    def test_changed_assignment(self):
        self.reply = response(FIXED.replace('percentage(amount, rate)', 'percentage(rate, rate)'))
        self.assertEqual(self.invoke().status, 'DENIED')
        self.assertEqual(self.execute.call_count, 2)

    def test_shell_loop(self):
        import io
        from codeguard.llm import Settings, provider
        from codeguard.modules import intelligent_shell as shell
        settings = Settings(model='offline', cloud=True, input_rate=1, output_rate=1)
        lines = 'ask Why might discount limit fail?\ndo ' + GOAL + '\n' + 'ok\n'*3
        outcomes = []
        with patch('sys.stdin', io.StringIO(lines+'ask Why might discount limit fail?\nexit\n')), \
                patch.object(shell, 'secrets', token_hex=lambda _: 'ok'), \
                patch.object(shell.typer, 'echo'), patch.object(provider, 'complete', return_value=response()):
            self.assertEqual(shell.interact(settings, self.controller, lambda: True, outcomes.append), 0)
        self.assertEqual(len(outcomes), 3)
        self.assertIn('PROPOSAL', outcomes[1].stdout)
        self.assertIn('unconfirmed', outcomes[2].reason)
        self.assertEqual(self.execute.call_count, 3)
