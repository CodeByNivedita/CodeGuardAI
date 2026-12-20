import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from codeguard.core.orchestrator import Orchestrator
from codeguard.execution import testguard as runner
from codeguard.modules import testguard as module

TARGET = 'test_demo.py::test_bug'
IMAGE = 'sha256:' + 'a' * 64


def report(rc, scope, rows):
    return json.dumps([rc, scope, rows, '8.4.1', '3.12.1']).encode()


class GuardTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name) / 'project'
        root.mkdir()
        self.file = root / 'test_demo.py'
        self.file.write_bytes(b'def test_bug():\n    assert 2 == 3\n')
        self.agent = Orchestrator(root, directory=root.parent / 'audit')
        env = patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE=IMAGE)
        env.start()
        self.addCleanup(env.stop)

    def invoke(self, confirm=lambda _: True, protect=''):
        return module.baseline(self.agent, TARGET, 2, protect, confirm=confirm)

    def test_classification(self):
        for rc, scope, rows, expected in [
            (1,'MATCH',['EXPECTED','PASS'],'REPRODUCED'),
            (1,'MATCH',['EXPECTED','OTHER'],'UNRELATED_FAILURE'),
            (1,'MATCH',['OTHER'],'UNRELATED_FAILURE'),
            (0,'MATCH',['PASS'],'PASSED'),
            (1,'MATCH',['ERROR'],'SETUP_OR_TEARDOWN_ERROR'),
            (0,'MATCH',['SKIPPED'],'SKIPPED'),
            (5,'EMPTY',['MISSING'],'EMPTY'),
            (2,'COLLECTION',['MISSING'],'COLLECTION'),
            (1,'MISMATCH',['EXPECTED'],'MISMATCH'),
            (2,'MATCH',['EXPECTED'],'INTERRUPTED'),
            (0,'MATCH',['EXPECTED'],'INCONCLUSIVE'),
            (1,'MATCH',['MISSING'],'INCONCLUSIVE'),
        ]:
            with self.subTest(expected=expected):
                self.assertEqual(runner.decode(report(rc, scope, rows), len(rows))['status'], expected)

    def test_review_and_audit(self):
        before = self.file.read_bytes()
        call = Mock(side_effect=[Mock(returncode=0, stdout=report(1,'MATCH',['EXPECTED'])),
                                 Mock(returncode=0)])
        with patch.object(runner, 'docker_call', lambda op: op(call)):
            outcome = self.invoke()
        self.assertEqual(outcome.reason, 'REPRODUCED')
        self.assertEqual(outcome.status, 'SUCCESS')
        self.assertEqual(self.file.read_bytes(), before)
        self.assertEqual(list(self.agent.root.iterdir()), [self.file])
        events = self.agent.store.list_events(outcome.session_id)
        self.assertIn('TESTGUARD_APPROVED', [e.kind for e in events])
        flags = call.call_args_list[0].args[0]
        for flag in ['--network=none','--read-only','--pull=never','--cap-drop=ALL',IMAGE]:
            self.assertIn(flag, flags)
        self.assertNotIn(str(self.agent.root), str(flags))
        self.assertEqual(call.call_args.args[0][:2], ['rm','--force'])

    def test_decline_and_changes(self):
        with patch.object(module,'execute') as run:
            self.assertEqual(self.invoke(lambda _: False).status, 'APPROVAL_DECLINED')
            self.assertEqual(self.invoke(protect=TARGET).status, 'INCONCLUSIVE')
            def change(_):
                self.file.write_bytes(b'pass')
                return True
            self.assertEqual(self.invoke(change).status, 'CONFLICT')
            os.environ.pop('CODEGUARD_TESTGUARD_IMAGE')
            self.assertEqual(self.invoke().status, 'INCONCLUSIVE')
            run.assert_not_called()

    def test_cleanup_and_tooling(self):
        for proc, cleanup, expected in [
            (subprocess.TimeoutExpired('docker',30),0,'TIMEOUT'),
            (KeyboardInterrupt(),0,'INTERRUPTED'),
            (Mock(returncode=1),0,'INCONCLUSIVE'),
            (Mock(returncode=0, stdout=b'private text'),0,'INCONCLUSIVE'),
            (Mock(returncode=0, stdout=report(1,'MATCH',['EXPECTED'])),1,'INCONCLUSIVE'),
        ]:
            call = Mock(side_effect=[proc,Mock(returncode=cleanup)])
            with patch.object(runner,'docker_call',lambda op: op(call)):
                outcome = self.invoke()
            self.assertEqual(outcome.status, expected)
            self.assertNotIn('private text',outcome.stdout)
            self.assertEqual(call.call_count,2)
            if cleanup:
                self.assertIn('cleanup_unknown',outcome.stdout)
