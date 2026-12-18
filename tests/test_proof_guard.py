"""No network, Docker, shell commands or live credentials."""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codeguard.execution.testguard import decode
from codeguard.modules import testguard as tg
from codeguard.modules.discovery import discover
from codeguard.verification import evidence as ev
from scripts.recovery_demo import fixture, offline, fake_response, SOURCE, TESTS


def run_result(rows, code=1, locating=False):
    return decode(json.dumps([code, 'MATCH', rows, '8.4.2', '3.13.18']).encode(), 2, locating)


class ProofTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / 'project'
        self.agent = fixture(self.root)
        self.store = self.agent.store
        self.source = self.root / 'calc.py'
        self.test = self.root / 'test_calc.py'
        self.fixed = SOURCE.replace('-', '+')
        env = patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE='sha256:'+'a'*64)
        env.start()
        self.addCleanup(env.stop)

    def repair(self, mode='proposal', confirm=lambda _: True):
        passed = run_result(['PASS', 'PASS'], 0)
        runs = [run_result(['ASSERT', 'PASS'], locating=True),
                run_result(['EXPECTED', 'PASS']), passed,
                dict(status='INCONCLUSIVE') if mode == 'rollback' else passed]
        planner = offline(lambda *_: fake_response(self.fixed))
        with patch.object(tg, 'execute', side_effect=runs):
            out = discover(self.agent, 'Correct addition', confirm=confirm,
                           planner=planner if mode != 'diagnose' else None,
                           apply=mode in ('apply', 'rollback'))
        self.sid = out.session_id
        self.path = ev.receipt(self.store, self.sid)
        return out

    def check_report(self, expected='SUCCESS'):
        with patch.object(tg, 'execute') as run:
            out = ev.verify(self.agent, self.sid)
        run.assert_not_called()
        self.assertEqual(out.status, expected, out)
        return out

    def test_proposal(self):
        out = self.repair()
        self.assertEqual(out.status, 'SUCCESS')
        before = self.store.list_events(self.sid)
        data = json.loads(self.check_report().stdout)
        self.assertEqual(data['kind'], 'PROPOSAL')
        self.assertEqual(data['checks'], 2)
        self.assertEqual(data['assertion_line'], 4)
        self.assertEqual(data['post_check'], 'NOT_RUN')
        self.assertIn(data['receipt'], out.stdout)
        self.assertIn('FIX_CONSENT', str(data['approvals']))
        self.assertEqual(data['usage'][0]['input_tokens'], 50)
        self.assertEqual(before, self.store.list_events(self.sid))
        self.assertEqual(self.source.read_bytes(), SOURCE.encode())
        for text in ('return a', 'test_calc', 'test_sum', 'Correct addition', 'sha256:', str(self.root)):
            self.assertNotIn(text, self.path.read_text())

    def test_application(self):
        self.assertEqual(self.repair('apply').status, 'SUCCESS')
        data = json.loads(self.check_report().stdout)
        self.assertEqual((data['kind'], data['post_check']), ('APPLIED', 'PASSED'))
        self.assertEqual(self.source.read_bytes(), self.fixed.encode())
        self.source.write_bytes(SOURCE.encode())
        self.check_report('CONFLICT')

    def test_restore(self):
        self.assertEqual(self.repair('rollback').status, 'FAILED')
        data = json.loads(self.check_report().stdout)
        self.assertEqual((data['kind'], data['post_check']), ('RESTORED', 'NOT_VERIFIED'))
        self.assertEqual(self.source.read_bytes(), SOURCE.encode())

    def test_diagnosis(self):
        self.assertEqual(self.repair('diagnose').status, 'SUCCESS')
        self.assertFalse(self.path.exists())
        self.check_report('INCONCLUSIVE')

    def test_declined(self):
        self.assertEqual(self.repair(confirm=lambda _: False).status, 'CANCELLED')
        self.assertFalse(self.path.exists())

    def test_declined_rollback(self):
        self.repair('rollback', lambda text: not text.startswith('ROLLBACK'))
        self.assertFalse(self.path.exists())
        self.check_report('INCONCLUSIVE')

    def test_changed_source(self):
        self.repair()
        self.source.write_bytes(self.fixed.encode())
        self.check_report('CONFLICT')

    def test_changed_tests(self):
        self.repair()
        self.test.write_bytes(TESTS.replace('== 5', '== 4').encode())
        self.check_report('CONFLICT')

    def test_changed_runtime(self):
        self.repair()
        os.environ['CODEGUARD_TESTGUARD_IMAGE'] = 'sha256:'+'b'*64
        self.check_report('CONFLICT')

    def test_policy(self):
        self.repair()
        with patch.object(ev, 'policy', return_value='0'*64):
            self.check_report('CONFLICT')

    def test_pending_journal(self):
        self.repair()
        ev.sp.location(self.store).write_bytes(b'pending')
        self.check_report('CONFLICT')

    def test_modified_record(self):
        self.repair()
        self.path.write_bytes(self.path.read_bytes().replace(b'PROPOSAL', b'APPLIED'))
        self.check_report('INCONCLUSIVE')

    def test_missing_key(self):
        self.repair()
        self.path.with_suffix('.key').unlink()
        self.check_report('INCONCLUSIVE')

    def test_replayed_record(self):
        self.repair()
        first = self.path
        self.repair()
        for ext in ('.json', '.key'):
            shutil.copyfile(first.with_suffix(ext), self.path.with_suffix(ext))
        self.check_report('INCONCLUSIVE')

    def test_bad_sid(self):
        for sid in ('../x', 'a'*33, 'A'*32, '', None):
            self.assertEqual(ev.verify(self.agent, sid).status, 'INCONCLUSIVE')

    def test_deleted_session(self):
        self.repair()
        self.store.delete_session(self.sid)
        self.check_report('INCONCLUSIVE')

    def test_other_project(self):
        self.repair()
        self.agent = fixture(self.root.parent / 'different')
        self.check_report('INCONCLUSIVE')

    def test_audit_mismatch(self):
        self.repair()
        rows = self.store.list_events(self.sid)
        with patch.object(self.store, 'list_events', return_value=rows[:-1]):
            self.check_report('INCONCLUSIVE')

    def test_failure_after_publication(self):
        with patch.object(ev, 'persist', side_effect=OSError('secret')):
            out = self.repair('apply')
        self.assertEqual(out.status, 'INCONCLUSIVE')
        self.assertIn('Applied', out.reason)
        self.assertNotIn('secret', out.reason)
        self.assertEqual(self.source.read_bytes(), self.fixed.encode())
        self.check_report('INCONCLUSIVE')

    def test_candidate_digest(self):
        real = ev.build
        def corrupt(plan, data, report, identity, rules):
            report['attempts'][-1]['snapshot'] = '0'*64
            return real(plan, data, report, identity, rules)
        with patch.object(ev, 'build', side_effect=corrupt):
            self.assertNotEqual(self.repair('apply').status, 'SUCCESS')
        self.assertEqual(self.source.read_bytes(), SOURCE.encode())
        self.assertFalse(self.path.exists())

    def test_canonical(self):
        self.assertEqual(ev.fingerprint({'a': 1, 'b': 2}), ev.fingerprint({'b': 2, 'a': 1}))
        self.assertNotEqual(ev.fingerprint([1, 2]), ev.fingerprint([2, 1]))
