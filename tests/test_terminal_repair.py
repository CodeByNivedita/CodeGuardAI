"""Exercise the interactive loop with real discovery, audit and Safe Patch."""
import io
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from codeguard.llm import Settings, provider
from codeguard.modules import intelligent_shell as shell, testguard as tg
from codeguard.execution.testguard import decode
from scripts.recovery_demo import fixture, SOURCE, TESTS, fake_response


def proof(rows, rc=1, discovery=False):
    return decode(json.dumps([rc, 'MATCH', rows, '8.4.1', '3.12.2']).encode(), 2, discovery)


class TerminalTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'project'
        self.agent = fixture(self.root)
        self.file = self.root / 'calc.py'
        self.fixed = SOURCE.replace('-', '+')
        self.settings = Settings(model='offline', cloud=True, input_rate=1, output_rate=1)
        self.pass_run = proof(['PASS', 'PASS'], 0)
        self.steps = [proof(['ASSERT', 'PASS'], discovery=True), proof(['EXPECTED', 'PASS']),
                      self.pass_run, self.pass_run]
        self.start(patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE='sha256:'+'a'*64))
        self.run_tests = self.start(patch.object(tg, 'execute', side_effect=self.steps))
        self.send = self.start(patch.object(provider, 'complete', return_value=fake_response(self.fixed)))
        self.start(patch.object(shell, 'secrets', token_hex=lambda _: 'approve'))
        self.start(patch.object(shell.typer, 'echo'))

    def start(self, ctx):
        self.addCleanup(ctx.stop)
        return ctx.start()

    def session(self, lines):
        results = []
        with patch('sys.stdin', io.StringIO(lines + '\nask Why might addition fail?\nexit\n')):
            self.assertEqual(shell.interact(self.settings, self.agent, lambda: True, results.append), 0)
        self.assertIn('unconfirmed', results.pop().reason)
        self.assertEqual((self.root / 'test_calc.py').read_bytes(), TESTS.encode())
        return results

    def test_local(self):
        results = self.session('fix addition\nask जोड़ की गलती ठीक करो\nask addition ka bug fix karo')
        self.assertEqual([o.status for o in results], ['SUCCESS'] * 3)
        self.assertIn('2 assertions', results[0].reason)
        self.run_tests.assert_not_called()
        self.send.assert_not_called()
        self.assertFalse(self.agent.store.directory.exists() and
                         (self.agent.store.directory / 'history.db').exists())

    def test_no_escalation(self):
        lines = ['do ' + s for s in ('"fix addition"', 'do not fix addition', 'fix addition?',
                 'fix addition and git status', 'addition ka bug fix mat karo',
                 'जोड़ की गलती ठीक मत करो', 'fix addition; whoami', 'fix addition token123')]
        self.assertTrue(all(o.status == 'INVALID_INPUT' for o in self.session('\n'.join(lines))))
        self.send.assert_not_called()
        self.run_tests.assert_not_called()

    def test_diagnosis(self):
        out, = self.session('do जोड़ की जाँच करो\napprove')
        self.assertEqual(out.status, 'SUCCESS')
        self.assertIn('"line": 4', out.stdout)
        self.assertIn('test_zero', out.stdout)
        self.send.assert_not_called()

    def test_proposal(self):
        out, = self.session('do Addition ka bug diagnose karo aur verified fix dikhao' + '\napprove'*3)
        self.assertIn('+    return a + b', out.stdout)
        self.assertEqual(out.status, 'SUCCESS')
        self.assertNotIn(b'test_sum', self.send.call_args.args[1])
        self.assertEqual(self.file.read_bytes(), SOURCE.encode())

    def apply_patch(self, count=4):
        return self.session('do apply the verified fix for addition' + '\napprove'*count + '\n')[0]

    def test_apply(self):
        self.assertEqual(self.apply_patch().status, 'SUCCESS')
        self.assertEqual(self.file.read_bytes(), self.fixed.encode())

    def test_restore(self):
        self.steps[-1] = dict(status='INCONCLUSIVE')
        self.assertIn('restored', self.apply_patch(5).reason)
        self.assertEqual(self.file.read_bytes(), SOURCE.encode())

    def test_no_rollback_consent(self):
        self.steps[-1] = dict(status='INCONCLUSIVE')
        self.assertIn('patch-recover', self.apply_patch().reason)
        self.assertEqual(self.file.read_bytes(), self.fixed.encode())

    def test_decline_discovery(self):
        self.assertEqual(self.apply_patch(0).status, 'CANCELLED')
        self.run_tests.assert_not_called()

    def test_decline_provider(self):
        self.assertEqual(self.apply_patch(1).status, 'CANCELLED')
        self.send.assert_not_called()

    def test_decline_candidate(self):
        self.assertEqual(self.apply_patch(2).status, 'CANCELLED')
        self.assertEqual(self.run_tests.call_count, 2)

    def test_decline_apply(self):
        self.assertEqual(self.apply_patch(3).status, 'CANCELLED')
        self.assertEqual(self.file.read_bytes(), SOURCE.encode())

    def test_timeout(self):
        self.send.side_effect = TimeoutError('private')
        out = self.apply_patch(2)
        self.assertEqual(out.status, 'INCONCLUSIVE')
        self.assertNotIn('private', out.stdout)

    def test_budget(self):
        self.settings = self.settings.model_copy(update={'max_tokens': 1})
        self.assertEqual(self.apply_patch(2).status, 'BUDGET_EXHAUSTED')
        self.send.assert_not_called()

    def test_no_cloud(self):
        self.settings = None
        self.assertEqual(self.apply_patch(0).status, 'DENIED')
        self.run_tests.assert_not_called()

    def test_stale(self):
        def change(*args):
            self.file.write_bytes(self.fixed.encode())
            return fake_response(self.fixed)
        self.send.side_effect = change
        self.assertEqual(self.apply_patch(2).status, 'CONFLICT')

    def test_ambiguous(self):
        (self.root / 'extra.py').write_bytes(SOURCE.encode())
        self.assertEqual(self.apply_patch(0).status, 'DENIED')
        self.run_tests.assert_not_called()

    def test_provider_unavailable(self):
        self.send.side_effect = RuntimeError('sensitive')
        out = self.apply_patch(2)
        self.assertEqual(out.status, 'INCONCLUSIVE')
        self.assertNotIn('sensitive', out.reason + out.stdout)

    def test_interrupt(self):
        self.run_tests.side_effect = KeyboardInterrupt
        self.assertEqual(self.apply_patch(1).status, 'INTERRUPTED')
        self.send.assert_not_called()

    def test_wrong_code(self):
        out, = self.session('do fix addition\nyes')
        self.assertEqual(out.status, 'CANCELLED')
        self.run_tests.assert_not_called()

    def test_unsupported(self):
        self.file.write_bytes(b'print("not a fixture")\n')
        self.assertEqual(self.apply_patch(0).status, 'DENIED')
        self.run_tests.assert_not_called()

    def test_git_and_repository_routes(self):
        from codeguard.modules.terminal_repair import route
        for text in ['git status', 'project summary', 'local imports: fix.py', 'गिट की स्थिति बताओ']:
            self.assertIsNone(route(text, False, self.root, None, None, None, None, None))

    def test_provider_budget_shared(self):
        self.settings = self.settings.model_copy(update={'max_calls': 1})
        self.run_tests.side_effect = self.steps[:3] + self.steps[:2]
        first, second = self.session('do fix addition' + '\napprove'*3 +
                                     '\ndo fix addition' + '\napprove'*2)
        self.assertEqual((first.status, second.status), ('SUCCESS', 'BUDGET_EXHAUSTED'))
        self.send.assert_called_once()
