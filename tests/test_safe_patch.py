import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from codeguard.modules import safe_patch as sp
from codeguard.modules.recovery import recover
from scripts.recovery_demo import ARGS, SOURCE, TESTS, fake_response, fixture, offline

OLD = SOURCE.encode()
NEW = OLD.replace(b'-', b'+')
PASS = dict(status='PASSED', results=['PASS', 'PASS'], exit=0, python='3.13', pytest='8.4')
FAIL = dict(PASS, status='REPRODUCED', results=['EXPECTED', 'PASS'], exit=1)


class PatchTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'project'
        self.agent = fixture(self.root)
        self.target = self.root / 'calc.py'
        self.store = self.agent.store
        self.responses = [FAIL, PASS, PASS]
        self.env = patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE='sha256:'+'a'*64)
        self.env.start()
        self.addCleanup(self.env.stop)
        self.prompts = []

    def invoke(self, approve=lambda _: True):
        def ask(text):
            self.prompts.append(text)
            return approve(text)
        planner = offline(lambda *_: fake_response(NEW.decode()))
        with patch.object(sp.tg, 'execute', side_effect=self.responses) as execute:
            self.execute = execute
            return recover(self.agent, planner, *ARGS, confirm=ask, apply=True)

    def tearDown(self):
        self.assertEqual((self.root / 'test_calc.py').read_bytes(), TESTS.encode())

    def test_success(self):
        out = self.invoke()
        self.assertEqual(out.status, 'SUCCESS', out)
        self.assertEqual(self.target.read_bytes(), NEW)
        self.assertEqual(self.execute.call_args_list[1], self.execute.call_args_list[2])
        self.assertEqual(next(self.store.directory.glob('*.bak')).read_bytes(), OLD)
        self.assertIn(repr(NEW), self.prompts[-1])
        self.assertIn('PATCH_PASSED', [e.kind for e in self.store.list_events(out.session_id)])
        self.assertNotIn('return a', out.stdout)
        self.assertFalse(sp.location(self.store).exists())

    def test_cancel(self):
        self.assertEqual(self.invoke(lambda m: not m.startswith('APPLY')).status, 'CANCELLED')
        self.assertEqual(self.target.read_bytes(), OLD)
        self.assertFalse(list(self.store.directory.glob('*.bak')))

    def test_failed(self):
        self.responses[-1] = FAIL
        self.assertEqual(self.invoke().status, 'FAILED')
        self.assertEqual(self.target.read_bytes(), OLD)
        self.assertTrue(self.prompts[-1].startswith('ROLLBACK'))

    def test_timeout(self):
        self.responses[-1] = dict(status='TIMEOUT')
        self.test_restoration()

    def test_restoration(self):
        if self.responses[-1] == PASS:
            self.responses[-1] = dict(PASS, cleanup_unknown='container')
        self.assertEqual(self.invoke().status, 'FAILED')
        self.assertEqual(self.target.read_bytes(), OLD)

    def test_resume(self):
        self.responses[-1] = FAIL
        self.assertEqual(self.invoke(lambda m: not m.startswith('ROLLBACK')).status, 'INCONCLUSIVE')
        self.assertEqual(self.target.read_bytes(), NEW)
        self.assertEqual(sp.resume(self.agent, lambda _: True).status, 'SUCCESS')
        self.assertEqual(self.target.read_bytes(), OLD)
        self.assertEqual(sp.resume(self.agent, lambda _: True).status, 'CONFLICT')

    def test_stale(self):
        def ask(m):
            if m.startswith('APPLY'):
                self.target.write_bytes(b'newer')
            return True
        self.assertEqual(self.invoke(ask).status, 'CONFLICT')
        self.assertEqual(self.target.read_bytes(), b'newer')

    def test_rollback_race(self):
        self.responses[-1] = FAIL
        def ask(m):
            if m.startswith('ROLLBACK'):
                self.target.write_bytes(b'newer')
            return True
        self.assertEqual(self.invoke(ask).status, 'CONFLICT')
        self.assertEqual(self.target.read_bytes(), b'newer')

    def test_backup_failure(self):
        with patch.object(sp, 'original', side_effect=OSError):
            self.assertNotEqual(self.invoke().status, 'SUCCESS')
        self.assertEqual(self.target.read_bytes(), OLD)

    def test_interrupt(self):
        real = sp.swap
        def crash(*args):
            real(*args)
            raise KeyboardInterrupt
        with patch.object(sp, 'swap', crash):
            self.assertEqual(self.invoke().status, 'INTERRUPTED')
        self.assertEqual(self.target.read_bytes(), NEW)
        self.assertEqual(sp.resume(self.agent, lambda _: True).status, 'SUCCESS')
        self.assertEqual(self.target.read_bytes(), OLD)

    def test_tamper(self):
        self.responses[-1] = FAIL
        self.invoke(lambda m: not m.startswith('ROLLBACK'))
        next(self.store.directory.glob('*.bak')).write_bytes(b'bad')
        self.assertEqual(sp.resume(self.agent, lambda _: True).status, 'CONFLICT')
        self.assertEqual(self.target.read_bytes(), NEW)

    def test_hardlink(self):
        os.link(self.target, self.root.parent / 'alias')
        self.assertNotEqual(self.invoke().status, 'SUCCESS')
        self.assertEqual(self.target.read_bytes(), OLD)

    def test_expiry(self):
        with patch.object(sp, 'monotonic', side_effect=[1, 100]):
            self.assertNotEqual(self.invoke().status, 'SUCCESS')
        self.assertEqual(self.target.read_bytes(), OLD)

    def test_journal_tampering(self):
        self.responses[-1] = FAIL
        self.invoke(lambda m: not m.startswith('ROLLBACK'))
        path = sp.location(self.store)
        path.write_bytes(path.read_bytes().replace(b'calc.py', b'evil.py'))
        self.assertEqual(sp.resume(self.agent, lambda _: True).status, 'CONFLICT')
        self.assertEqual(self.target.read_bytes(), NEW)

    def test_crlf(self):
        self.target.write_bytes(OLD.replace(b'\n', b'\r\n'))
        self.assertEqual(self.invoke().status, 'SUCCESS')
        self.assertEqual(self.target.read_bytes(), NEW.replace(b'\n', b'\r\n'))

    def test_lock(self):
        def ask(m):
            if m.startswith('APPLY'):
                self.busy = sp.resume(self.agent, lambda _: True)
            return True
        self.assertEqual(self.invoke(ask).status, 'SUCCESS')
        self.assertEqual(self.busy.status, 'CONFLICT')

    def test_replaced_with_same_bytes(self):
        def ask(m):
            if m.startswith('APPLY'):
                new = self.root / '.new'
                new.write_bytes(OLD)
                os.replace(new, self.target)
            return True
        self.assertEqual(self.invoke(ask).status, 'CONFLICT')
        self.assertEqual(self.target.read_bytes(), OLD)

    def test_change_protected_check(self):
        def ask(m):
            if m.startswith('APPLY'):
                (self.root / 'extra.py').write_bytes(b'x = 1')
            return True
        self.assertEqual(self.invoke(ask).status, 'CONFLICT')
        self.assertEqual(self.target.read_bytes(), OLD)

    def test_unpublished(self):
        with patch.object(sp, 'replace', side_effect=PermissionError):
            self.assertNotEqual(self.invoke().status, 'SUCCESS')
        self.assertEqual(self.target.read_bytes(), OLD)
        self.assertEqual(sp.resume(self.agent, lambda _: False).status, 'SUCCESS')

    def test_stopped_session(self):
        self.responses[-1] = FAIL
        with patch.object(self.store, 'finish_session', side_effect=OSError):
            self.invoke(lambda m: not m.startswith('ROLLBACK'))
        self.assertEqual(sp.resume(self.agent, lambda _: False).status, 'CANCELLED')
        self.assertEqual(sp.resume(self.agent, lambda _: True).status, 'SUCCESS')
        self.assertEqual(self.target.read_bytes(), OLD)

    def test_crash_after_receipt(self):
        with patch.object(self.store, 'finish_session', side_effect=OSError):
            self.invoke()
        self.assertEqual(sp.resume(self.agent, lambda _: True).status, 'INTERRUPTED')
        self.assertEqual(self.target.read_bytes(), NEW)
        self.assertFalse(self.store.list_sessions(status='CREATED'))
