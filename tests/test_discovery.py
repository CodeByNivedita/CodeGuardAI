import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from codeguard.execution.testguard import decode, WORKER
from codeguard.modules import testguard as tg
from codeguard.modules.discovery import discover
from scripts.recovery_demo import SOURCE, TESTS, fixture, offline, fake_response


def observed(rows=('ASSERT', 'PASS'), scope='MATCH', rc=1, discovery=True):
    return decode(json.dumps([rc, scope, rows, '8.4.1', '3.12.2']).encode(), len(rows), discovery)


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'project'
        self.agent = fixture(self.root)
        self.testfile = self.root / 'test_calc.py'
        self.target = self.root / 'calc.py'
        self.sent = []
        self.prompts = []
        self.passed = observed(['PASS', 'PASS'], rc=0)
        self.baseline = observed(['EXPECTED','PASS'], discovery=False)
        self.results = [observed(), self.baseline, self.passed, self.passed]
        for ctx in (patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE='sha256:'+'a'*64),
                    patch.object(tg, 'execute', side_effect=self.results)):
            self.execute = ctx.start()
            self.addCleanup(ctx.stop)

    def invoke(self, approve=lambda _: True, apply=False, cloud=True):
        def send(cfg, body, deadline):
            self.sent.append(body)
            return fake_response(SOURCE.replace('-', '+'))

        def consent(text):
            self.prompts.append(text)
            return approve(text)

        return discover(self.agent, 'Addition sahi karo', 'Hinglish', confirm=consent,
                        planner=offline(send) if cloud else None, apply=apply)

    def test_proposal(self):
        out = self.invoke()
        self.assertEqual(out.status, 'SUCCESS', out)
        self.assertIn('"line": 4', out.stdout)
        self.assertIn('test_calc.py::test_zero', out.stdout)
        self.assertEqual(len(self.prompts), 3)
        self.assertEqual(self.execute.call_count, 3)
        self.assertNotIn(b'test_sum', self.sent[0])
        self.assertNotIn(b'assert add', self.sent[0])
        self.assertEqual(self.target.read_bytes(), SOURCE.encode())
        self.assertEqual(self.testfile.read_bytes(), TESTS.encode())

    def test_second_failure_location(self):
        self.testfile.write_text(TESTS.replace('== 5', '== 1').replace('== 4', '== 2'))
        self.results[0] = observed(['PASS', 'ASSERT'])
        out = self.invoke(cloud=False)
        self.assertEqual(out.status, 'SUCCESS', out)
        self.assertEqual(json.loads(out.stdout)['diagnosis']['line'], 7)
        self.assertEqual(json.loads(self.execute.call_args.args[0])[1][0], 'test_calc.py::test_zero')
        self.assertFalse(self.sent)

    def test_apply(self):
        out = self.invoke(apply=True)
        self.assertEqual(out.status, 'SUCCESS', out)
        self.assertEqual(self.target.read_bytes(), SOURCE.replace('-', '+').encode())
        self.assertEqual(self.execute.call_count, 4)

    def test_decline_apply(self):
        self.invoke(lambda p: not p.startswith('APPLY'), apply=True)
        self.assertEqual(self.execute.call_count, 3)
        self.assertEqual(self.target.read_bytes(), SOURCE.encode())

    def test_denial(self):
        self.assertEqual(self.invoke(lambda _: False).status, 'CANCELLED')
        self.execute.assert_not_called()

    def test_cloud_declined(self):
        self.assertEqual(self.invoke(lambda p: 'OpenAI' not in p).status, 'CANCELLED')
        self.assertFalse(self.sent)

    def test_stale(self):
        def mutate(_):
            self.target.write_bytes(SOURCE.replace('-', '+').encode())
            return True
        self.assertEqual(self.invoke(mutate).status, 'CONFLICT')
        self.execute.assert_not_called()

    def test_runtime(self):
        self.results[1] = dict(self.baseline, python='3.13.2')
        self.assertEqual(self.invoke().status, 'INCONCLUSIVE')
        self.assertFalse(self.sent)

    def test_expiry(self):
        with patch('codeguard.modules.recovery.monotonic', side_effect=[0, 301]):
            self.assertEqual(self.invoke().status, 'BUDGET_EXHAUSTED')
        self.execute.assert_not_called()

    def test_unsupported(self):
        self.testfile.write_text('import os\n' + TESTS)
        self.assertEqual(self.invoke().status, 'DENIED')
        self.execute.assert_not_called()

    def test_ambiguous(self):
        (self.root / 'extra.py').write_text(SOURCE)
        self.assertEqual(self.invoke().status, 'DENIED')
        self.execute.assert_not_called()

    def test_stop_cases(self):
        cases = [self.passed, observed(['ASSERT', 'ASSERT']), observed(scope='MISMATCH'),
                 observed(['SKIPPED', 'ASSERT']), observed(['ERROR', 'PASS']),
                 dict(status='TIMEOUT'), dict(observed(), cleanup_unknown='container')]
        self.execute.side_effect = cases
        for case in cases:
            with self.subTest(case=case):
                self.assertEqual(self.invoke().status, 'INCONCLUSIVE')
        self.assertFalse(self.sent)

    def test_languages(self):
        for language, goal in [('English','Fix addition'), ('Hindi','जोड़ ठीक करो')]:
            self.execute.side_effect = [observed(), self.baseline]
            out = discover(self.agent, goal, language, confirm=lambda _: True)
            self.assertEqual(out.status, 'SUCCESS', out)

    def test_protocol(self):
        compile(WORKER, '<worker>', 'exec')
        with self.assertRaises(ValueError):
            observed(discovery=False)
        with self.assertRaises(ValueError):
            observed(['EXPECTED','PASS'])

    def test_approved_rollback(self):
        self.results[-1] = dict(status='INCONCLUSIVE')
        out = self.invoke(apply=True)
        self.assertEqual(out.status, 'FAILED', out)
        self.assertTrue(self.prompts[-1].startswith('ROLLBACK'))
        self.assertEqual(self.target.read_bytes(), SOURCE.encode())

    def test_candidate_denial(self):
        out = self.invoke(lambda p: 'exact candidate' not in p)
        self.assertEqual(out.status, 'CANCELLED')
        self.assertEqual(self.execute.call_count, 2)
        self.assertEqual(self.target.read_bytes(), SOURCE.encode())

    def test_image_change(self):
        def change(_):
            os.environ['CODEGUARD_TESTGUARD_IMAGE'] = 'sha256:' + 'b'*64
            return True
        self.assertEqual(self.invoke(change).status, 'CONFLICT')
        self.execute.assert_not_called()

    def test_no_single_test(self):
        self.testfile.write_text(TESTS.split('def test_zero')[0])
        self.assertEqual(self.invoke().status, 'DENIED')
        self.execute.assert_not_called()

    def test_multiple_controls_and_renamed_source(self):
        self.target.rename(self.root / 'maths.py')
        self.testfile.write_text(TESTS.replace('calc', 'maths') +
                                 '\ndef test_extra():\n    assert add(-1, 0) == -1\n')
        self.execute.side_effect = [observed(['ASSERT','PASS','PASS']),
                                    observed(['EXPECTED','PASS','PASS'], discovery=False)]
        out = self.invoke(cloud=False)
        self.assertEqual(out.status, 'SUCCESS', out)
        report = json.loads(out.stdout)
        self.assertEqual(report['file'], 'maths.py')
        self.assertEqual(len(report['diagnosis']['protected']), 2)

    def test_worker_transport(self):
        from unittest.mock import Mock
        from codeguard.execution import testguard as runner
        raw = json.dumps([1,'MATCH',['PASS','ASSERT'],'8.4.1','3.12.2']).encode()
        call = Mock(side_effect=[Mock(returncode=0, stdout=raw), Mock(returncode=0)])
        with patch.object(runner, 'docker_call', lambda operation: operation(call)):
            proof = runner.execute(b'[]', 'sha256:'+'a'*64, 2, discovery=True)
        self.assertEqual(proof['status'], 'LOCATED')
        flags = call.call_args_list[0].args[0]
        self.assertEqual(flags[-1], WORKER)
        self.assertIn('--network=none', flags)
        self.assertEqual(call.call_args.args[0][:2], ['rm','--force'])
