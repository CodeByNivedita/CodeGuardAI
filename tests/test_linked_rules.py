"""Local rules must not create provider usage or authorize a project mutation on their own."""
import base64
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from codeguard.modules import coordinated, linked_rules, testguard as tg
from codeguard.verification import evidence
from codeguard.verification.session_summary import summary
from scripts import advanced_demo as demo


class LocalRules(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / 'project'
        self.ctrl = demo.fixture(self.root)
        self.enterContext(patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE='sha256:'+'a'*64))
        self.enterContext(patch.object(evidence, 'FORMAT', 'offline.rules.test'))
        self.worker = self.enterContext(patch.object(tg, 'execute', side_effect=demo.worker))

    def repair(self, approve=lambda _: True, stage='apply', guard=None):
        return coordinated.run(self.ctrl, tg.identity(self.root), 'Hinglish', stage, guard,
                               approve, lambda _: None, linked=True, local_rules=True)

    def check_original(self):
        for p, text in demo.FILES.items():
            self.assertEqual((self.root/p).read_bytes(), text.encode())

    def test_apply(self):
        out = self.repair()
        self.assertEqual(out.status, 'SUCCESS', out.reason)
        self.assertEqual(self.worker.call_count, 6)
        record = json.loads(evidence.verify(self.ctrl, out.session_id).stdout)
        self.assertEqual(record['proposal_source'], linked_rules.MODE)
        self.assertEqual(record['usage'], [])
        self.assertEqual(record['post_check'], 'PASSED')
        self.assertIn(demo.FIX['caller'], (self.root/demo.CALLER).read_text())
        self.assertIn(demo.FIX['helper'], (self.root/demo.HELPER).read_text())
        with self.assertRaises(ValueError):
            evidence.audit(self.ctrl.store, out.session_id, 'APPLIED', 1, True)

    def test_proposal(self):
        out = self.repair(stage='proposal')
        self.assertEqual(summary(self.ctrl, out.session_id)['kind'], 'PROPOSAL')
        self.assertEqual(self.worker.call_count, 5)
        self.check_original()

    def test_decline_write(self):
        self.assertNotEqual(self.repair(lambda p: not p.startswith('APPLY')).status, 'SUCCESS')
        self.assertEqual(self.worker.call_count, 5)
        self.check_original()

    def test_decline_local(self):
        self.assertNotEqual(self.repair(lambda p: not p.startswith('Local integer')).status, 'SUCCESS')
        self.assertEqual(self.worker.call_count, 2)
        self.check_original()

    def test_no_provider(self):
        self.assertNotEqual(self.repair(guard=object()).status, 'SUCCESS')
        self.worker.assert_not_called()

    def test_control_conflict(self):
        path = self.root/'tests/test_storage.py'
        path.write_text(path.read_text().replace('== 5', '== 6'))
        self.assertNotEqual(self.repair().status, 'SUCCESS')
        self.assertEqual(self.worker.call_count, 2)

    def test_rollback(self):
        def fail(*args, **kwargs):
            if self.worker.call_count == 6:
                return dict(status='TIMEOUT')
            return demo.worker(*args, **kwargs)
        self.worker.side_effect = fail
        out = self.repair()
        self.assertEqual(summary(self.ctrl, out.session_id)['kind'], 'RESTORED')
        self.check_original()

    def test_real_warehouse_inputs(self):
        a, b = 'warehouse/packing.py', 'warehouse/storage.py'
        rows = [[path, base64.b64encode(text.encode()).decode()] for path, text in (
            (a, 'def boxes_required(units, capacity):\n    return units // capacity\n'),
            (b, 'from warehouse.packing import boxes_required\n\ndef storage_slots(units, capacity):\n'
                '    boxes = boxes_required(units, capacity)\n    return boxes + 1 if boxes > 3 else 0\n'))]
        scope = dict(owners=dict(enumerate([a]*3+[b]*3)), inputs=dict(enumerate(
            [[11,5],[10,5],[0,5],[10,5],[25,5],[0,5]])), expected_values=dict(enumerate([3,2,0,2,6,0])))
        result = linked_rules.infer(rows, [a,b], scope)
        self.assertEqual(result['helper'], '(units + capacity - 1) // capacity')
        self.assertEqual(result['caller'], 'boxes + 1 if boxes > 3 else boxes')
        scope['inputs'][0][1] = 0
        with self.assertRaises(ValueError):
            linked_rules.infer(rows, [a,b], scope)
