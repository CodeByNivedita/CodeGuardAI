import base64
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from codeguard.modules import recovery as r
from scripts.recovery_demo import ARGS, SOURCE, TESTS, fake_response, fixture, offline


def result(rc=1, rows=('EXPECTED','PASS'), scope='MATCH'):
    from codeguard.execution.testguard import decode
    return decode(json.dumps([rc, scope, rows, '8.4.2', '3.13.18']).encode(), 2)


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'project'
        self.agent = fixture(self.root)
        self.codes = [SOURCE.replace('-', '+')]
        self.requests = []
        self.replies = [result(), result(0, ('PASS', 'PASS'))]
        for guard in (patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE='sha256:'+'a'*64),
                      patch.object(r.tg, 'execute', side_effect=self.replies)):
            self.execute = guard.start()
            self.addCleanup(guard.stop)

    def invoke(self, approve=lambda _: True, args=ARGS):
        def send(cfg, body, deadline):
            self.requests.append(body)
            return fake_response(self.codes.pop(0))
        return r.recover(self.agent, offline(send), *args, confirm=approve)

    def test_success(self):
        out = self.invoke()
        self.assertEqual(out.status, 'SUCCESS', out)
        self.assertIn('+    return a + b', out.stdout)
        self.assertNotIn(b'test_sum', self.requests[0])
        first, second = [json.loads(c.args[0]) for c in self.execute.call_args_list]
        self.assertEqual(first[1:], second[1:])
        self.assertEqual(first[0][1], second[0][1])
        self.assertEqual(base64.b64decode(second[0][0][1]), SOURCE.replace('-', '+').encode())
        self.assertEqual((self.root/'calc.py').read_bytes(), SOURCE.encode())
        self.assertEqual((self.root/'test_calc.py').read_bytes(), TESTS.encode())

    def test_retry(self):
        self.codes.insert(0, SOURCE.replace('a - b', 'a'))
        self.replies.insert(1, result())
        self.assertEqual(self.invoke().status, 'SUCCESS')
        self.assertIn(b'failed_return', self.requests[1])

    def test_retry_limit(self):
        self.codes.insert(0, SOURCE.replace('a - b', 'a'))
        self.replies[:] = [result()]*3
        self.assertEqual(self.invoke().status, 'FAILED')
        self.assertEqual(len(self.requests), 2)

    def test_not_reproduced(self):
        self.replies[0] = self.replies[1]
        self.assertEqual(self.invoke().status, 'INCONCLUSIVE')
        self.assertFalse(self.requests)

    def test_regression(self):
        self.replies[1] = result(1, ('PASS','OTHER'))
        self.assertEqual(self.invoke().status, 'INCONCLUSIVE')
        self.assertEqual(len(self.requests), 1)

    def test_cleanup(self):
        self.replies[1]['cleanup_unknown'] = 'container'
        self.assertEqual(self.invoke().status, 'INCONCLUSIVE')

    def test_stale(self):
        def approve(text):
            if 'fresh TestGuard' in text:
                (self.root/'test_calc.py').write_bytes(b'')
            return True
        self.assertEqual(self.invoke(approve).status, 'CONFLICT')
        self.assertEqual(self.execute.call_count, 1)

    def test_refusal(self):
        self.assertEqual(self.invoke(lambda _: False).status, 'CANCELLED')
        self.execute.assert_not_called()

    def test_cloud_denied(self):
        self.assertEqual(self.invoke(lambda p: 'OpenAI' not in p).status, 'CANCELLED')
        self.assertFalse(self.requests)

    def test_candidate_denied(self):
        self.assertEqual(self.invoke(lambda p: 'fresh TestGuard' not in p).status, 'CANCELLED')
        self.assertEqual(self.execute.call_count, 1)

    def test_privacy(self):
        self.assertEqual(self.invoke(args=(*ARGS[:4], 'password', 'Hindi')).status, 'DENIED')
        self.assertFalse(self.requests)

    def test_tamper(self):
        self.codes = [SOURCE + 'import pytest']
        self.assertEqual(self.invoke().status, 'DENIED')
        self.assertEqual(self.execute.call_count, 1)

    def test_budget(self):
        with patch.object(r, 'monotonic', side_effect=[0, 301, 302]):
            self.assertEqual(self.invoke().status, 'BUDGET_EXHAUSTED')
        self.execute.assert_not_called()

    def test_skipped(self):
        self.replies[1] = result(0, ('PASS','SKIPPED'))
        self.assertEqual(self.invoke().status, 'INCONCLUSIVE')

    def test_unchanged(self):
        self.codes = [SOURCE]
        self.assertEqual(self.invoke().status, 'DENIED')
        self.assertEqual(self.execute.call_count, 1)

    def test_runtime_changed(self):
        self.replies[1]['python'] = '3.14.0'
        self.assertEqual(self.invoke().status, 'INCONCLUSIVE')

    def test_interrupted(self):
        self.replies[1] = dict(status='INTERRUPTED')
        self.assertEqual(self.invoke().status, 'INTERRUPTED')

    def test_timeout(self):
        self.replies[0] = dict(status='TIMEOUT')
        self.assertEqual(self.invoke().status, 'INCONCLUSIVE')
        self.assertFalse(self.requests)

    def test_missing_protection(self):
        self.assertEqual(self.invoke(args=(*ARGS[:3], '', *ARGS[4:])).status, 'DENIED')
        self.execute.assert_not_called()

    def test_test_file(self):
        self.assertEqual(self.invoke(args=('test_calc.py', *ARGS[1:])).status, 'DENIED')
        self.execute.assert_not_called()

    def test_language(self):
        self.assertEqual(self.invoke(args=(*ARGS[:-1], 'Hindi')).status, 'SUCCESS')
        self.assertIn(b'Hindi', self.requests[0])

    def test_malformed_provider(self):
        self.codes = [None]
        self.assertEqual(self.invoke().status, 'INCONCLUSIVE')
        self.assertEqual(self.execute.call_count, 1)
