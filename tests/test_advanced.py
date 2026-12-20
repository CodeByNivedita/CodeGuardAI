import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from codeguard.modules import advanced, generated_checks as gc, testguard as tg, unified_agent as agent
from codeguard.verification import evidence
from codeguard.verification.session_summary import summary
from scripts import advanced_demo as demo


class AdvancedTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / 'warehouse'
        self.ctrl = demo.fixture(self.root)
        self.enterContext(patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE='sha256:'+'a'*64))
        self.enterContext(patch.object(evidence, 'FORMAT', 'offline.advanced.test.v1'))
        self.worker = self.enterContext(patch.object(tg, 'execute', side_effect=demo.worker))
        self.sent = []
        self.prompts = []

    def model(self, value):
        def send(config, body, deadline):
            self.sent.append(json.loads(body)['messages'][1]['content'])
            return demo.response(value)
        return demo.offline(send)

    def approve(self, prompt):
        self.prompts.append(prompt)
        return True

    def repair(self, stage=1, response=demo.FIX, approve=None):
        return agent.run(self.ctrl, 'do '+advanced.FORMS['English'][stage], cloud=stage != 0,
                         apply=stage == 2, guard_factory=lambda: self.model(response),
                         confirm=approve or self.approve)[1]

    def files(self):
        return {p.relative_to(self.root).as_posix(): p.read_bytes() for p in self.root.rglob('*.py')}

    def green(self):
        for p, role in ((demo.HELPER, 'helper'), (demo.CALLER, 'caller')):
            text = demo.FILES[p].rsplit('    return ', 1)[0]+'    return '+demo.FIX[role]+'\n'
            (self.root/p).write_bytes(text.encode())

    def generate(self, value=demo.CASE, approve=None):
        return gc.propose(self.ctrl, demo.TARGET, self.model(value), approve or self.approve, linked=True)

    def test_read_only_map(self):
        (self.root/'packing/views.py').write_bytes(
            b"from .storage import slots\nclass View:\n    async def show(self): pass\nraise RuntimeError()\n")
        before = self.files()
        data = advanced.repository_map(self.root)['files']
        self.assertEqual(data['packing/views.py']['classes'][0]['methods'], ['show'])
        self.assertEqual(data['packing/views.py']['imports'], [demo.CALLER])
        self.assertIn('packing/views.py', data[demo.HELPER]['dependents'])
        self.assertIn('tests/test_storage.py', data[demo.HELPER]['related_tests'])
        self.assertEqual(before, self.files())
        self.worker.assert_not_called()

    def test_incomplete_map(self):
        (self.root/'config.py').write_bytes(b'')
        with self.assertRaises(ValueError):
            advanced.repository_map(self.root)

    def test_routes(self):
        for forms in advanced.FORMS.values():
            for phrase, stage in zip(forms, ('diagnose', 'proposal', 'apply')):
                self.assertEqual(agent.classify('do '+phrase)[0], stage)
                self.assertEqual(agent.classify(phrase)[0], 'ask')
        self.assertNotEqual(agent.run(self.ctrl, 'do apply verified linked fix', cloud=True)[1].status, 'SUCCESS')
        with self.assertRaises(ValueError):
            agent.classify('do fix linked tests and push')
        self.worker.assert_not_called()

    def test_diagnose(self):
        self.assertEqual(self.repair(0).status, 'SUCCESS')
        self.assertEqual(self.worker.call_count, 2)
        self.assertFalse(self.sent)

    def test_proposal(self):
        before = self.files()
        result = self.repair()
        self.assertEqual(result.status, 'SUCCESS', result.reason)
        self.assertEqual(summary(self.ctrl, result.session_id)['kind'], 'PROPOSAL')
        self.assertEqual(self.files(), before)
        self.assertEqual(self.worker.call_count, 5)
        rule = json.loads(self.sent[0])['rule']
        self.assertIn('["helper", [4, 2], 2]', rule)
        self.assertIn('["caller", [8, 2], 5]', rule)
        self.assertNotIn('[1], 2]', rule)
        self.assertNotIn('discount', self.sent[0])
        self.assertNotIn('test_', self.sent[0])
        self.assertNotIn('spare', self.sent[0])

    def test_apply_and_stale_proof(self):
        before = self.files()
        result = self.repair(2)
        self.assertEqual(result.status, 'SUCCESS', result.reason)
        self.assertEqual(self.worker.call_count, 6)
        self.assertEqual(summary(self.ctrl, result.session_id)['post_check'], 'PASSED')
        self.assertEqual({p for p, b in self.files().items() if before[p] != b}, {demo.HELPER, demo.CALLER})
        (self.root/'tests/test_spares.py').write_bytes(b'')
        self.assertEqual(summary(self.ctrl, result.session_id)['proof'], 'CONFLICT')

    def test_changing_project(self):
        def edit(prompt):
            (self.root/demo.HELPER).write_bytes(b'')
            return True
        self.assertNotEqual(self.repair(2, approve=edit).status, 'SUCCESS')
        self.worker.assert_not_called()

    def test_unrelated_failures(self):
        def unrelated(payload, image, size, *, discovery):
            checks = json.loads(payload)[1]
            rows = ['ASSERT' if c.endswith(('test_partial', 'test_spare')) else 'PASS' for c in checks]
            return demo.decode(json.dumps([1, 'MATCH', rows, '8.4', '3.13']), size, discovery)
        self.worker.side_effect = unrelated
        self.assertNotEqual(self.repair().status, 'SUCCESS')
        self.assertEqual(self.worker.call_count, 2)
        self.assertFalse(self.sent)

    def test_edit_boundaries(self):
        for expr in ['0', 'open(units)', 'units; pass', 'units\n    return size']:
            self.assertNotEqual(self.repair(response=dict(demo.FIX, helper=expr)).status, 'SUCCESS')
        self.assertEqual(self.worker.call_count, 8)

    def test_apply_declined(self):
        before = self.files()
        out = self.repair(2, approve=lambda p: 'APPLY both' not in p)
        self.assertNotEqual(out.status, 'SUCCESS')
        self.assertEqual(self.worker.call_count, 5)
        self.assertEqual(before, self.files())

    def test_post_failure_rollback(self):
        before = self.files()
        def post(*args, **kwargs):
            if self.worker.call_count == 6:
                return dict(status='TIMEOUT')
            return demo.worker(*args, **kwargs)
        self.worker.side_effect = post
        out = self.repair(2)
        self.assertEqual(self.worker.call_count, 6)
        self.assertEqual(self.files(), before)
        self.assertEqual(summary(self.ctrl, out.session_id)['kind'], 'RESTORED')

    def test_generated(self):
        self.green()
        before = self.files()
        out = self.generate()
        self.assertEqual(out.status, 'SUCCESS', out.reason)
        self.assertIn('Only the new', out.reason)
        self.assertIn('assert slots(6, 2) == 3', out.stdout)
        self.assertEqual(len(self.prompts), 3)
        self.assertNotIn('spare', self.sent[0])
        self.assertEqual(self.files(), before)
        self.assertEqual(self.worker.call_count, 3)
        self.assertNotEqual(summary(self.ctrl, out.session_id)['proof'], 'MATCH')
        orig, extra, mutant = [json.loads(c.args[0]) for c in self.worker.call_args_list]
        self.assertEqual(extra[0][:-1], orig[0])
        self.assertEqual(extra[1][:-1], orig[1])
        self.assertEqual(extra[2][:-1], orig[2])
        self.assertEqual(mutant[0][-1], extra[0][-1])

    def test_existing_failure_no_cloud(self):
        self.assertNotEqual(self.generate().status, 'SUCCESS')
        self.assertFalse(self.sent)
        self.assertEqual(self.worker.call_count, 1)

    def test_case_rejections(self):
        self.green()
        for case in (dict(arguments=[2, 2], expected=1), dict(arguments=[1], expected=1),
                     dict(demo.CASE, code='pass'), dict(demo.CASE, expected=True),
                     dict(demo.CASE, expected=10000), dict(demo.CASE, arguments=['open()', 0])):
            self.assertNotEqual(self.generate(case).status, 'SUCCESS')
        self.assertEqual(self.worker.call_count, 6)

    def test_cancel_cloud(self):
        self.green()
        out = self.generate(approve=lambda p: 'OpenAI' not in p)
        self.assertFalse(self.sent)
        self.assertEqual(self.worker.call_count, 1)
        self.assertNotEqual(out.status, 'SUCCESS')

    def test_case_stale(self):
        self.green()
        def edit(prompt):
            if 'expected behavior' in prompt:
                (self.root/demo.CALLER).write_bytes(b'')
            return True
        self.assertNotEqual(self.generate(approve=edit).status, 'SUCCESS')
        self.assertEqual(self.worker.call_count, 1)

    def test_malformed_worker(self):
        self.green()
        self.worker.return_value = {'status': 'PASSED'}
        self.worker.side_effect = None
        self.assertNotEqual(self.generate().status, 'SUCCESS')
        self.assertFalse(self.sent)

    def test_no_assumed_mutation_gain(self):
        self.green()
        def no_change(payload, image, size, *, discovery):
            return demo.decode(json.dumps([0, 'MATCH', ['PASS']*size, '8.4', '3.13']), size, discovery)
        self.worker.side_effect = no_change
        self.assertIn('missed', self.generate().reason)

    def test_single_function_mode(self):
        def green(payload, image, size, *, discovery):
            return demo.decode(json.dumps([0, 'MATCH', ['PASS']*size, '8.4', '3.13']), size, discovery)
        self.worker.side_effect = green
        from scripts.general_repair_demo import fixture, SOURCE
        root = self.root.parent/'flat'/'project'
        ctrl = fixture(root)
        (root/'warehouse/slots.py').write_bytes(SOURCE.replace('+ used', '- used').encode())
        out = gc.propose(ctrl, 'warehouse/slots.py::remaining',
                         self.model(dict(arguments=[8, 4], expected=4)), self.approve)
        self.assertEqual(out.status, 'SUCCESS', out.reason)
        self.assertNotIn('next_slot', self.sent[0])

    def isolated_retry(self, role='caller', deny='', drift=False, regression=False, twice=False):
        bad = dict(demo.FIX)
        bad[role] = ('boxes + 1 if boxes >= 2 else 0' if role == 'caller'
                     else 'units // size + 0')
        original = self.files()
        seen = []
        self.progress = []

        def run(payload, image, size, *, discovery):
            import base64
            rows, checks, _ = json.loads(payload)
            if any(bad[role] in base64.b64decode(value).decode() for _, value in rows):
                seen.append(payload)
                failed = ['test_partial', 'test_small']
                if drift and len(seen) == 2:
                    failed = ['test_partial']
                if regression:
                    failed = ['test_partial', 'test_spare']
                result = ['ASSERT' if n.split('::')[1] in failed else 'PASS' for n in checks]
                return demo.decode(json.dumps([1, 'MATCH', result, '8.4', '3.13']), size, discovery)
            return demo.worker(payload, image, size, discovery=discovery)

        def send(cfg, body, deadline):
            self.sent.append(json.loads(json.loads(body)['messages'][1]['content']))
            if twice and len(self.sent) == 2:
                return demo.response(dict(bad, caller=bad['caller'] + ' + 0'))
            return demo.response(bad if len(self.sent) == 1 else demo.FIX)

        def confirm(text):
            self.prompts.append(text)
            return not (deny == 'repeat' and text.startswith('Repeat ') or
                        deny == 'cloud' and text.startswith('OpenAI') and self.sent)

        self.worker.side_effect = run
        out = agent.run(self.ctrl, 'do linked fix apply karo', cloud=True, apply=True,
                        guard_factory=lambda: demo.offline(send), confirm=confirm,
                        progress=self.progress.append)[1]
        if out.status != 'SUCCESS':
            self.assertEqual(self.files(), original)
        if len(seen) >= 2:
            self.assertEqual(seen[0], seen[1])
        return out

    def test_caller_retry(self):
        out = self.isolated_retry()
        self.assertEqual(out.status, 'SUCCESS', out.reason)
        self.assertEqual(self.worker.call_count, 9)
        self.assertEqual(summary(self.ctrl, out.session_id)['attempts'], 2)
        self.assertEqual(self.sent[1]['remaining'], 'caller')
        self.assertIn('expected 1', self.sent[1]['rule'])
        self.assertNotIn('tests/', str(self.sent))
        self.assertTrue(any('Docker run 2' in p and 'test_small' in p for p in self.progress))

    def test_helper_retry(self):
        out = self.isolated_retry('helper')
        self.assertEqual(out.status, 'SUCCESS', out.reason)
        self.assertEqual(self.worker.call_count, 8)
        self.assertEqual(self.sent[1]['remaining'], 'helper')
        self.assertEqual(summary(self.ctrl, out.session_id)['post_check'], 'PASSED')

    def test_no_retry_for_new_failure(self):
        self.assertNotEqual(self.isolated_retry(regression=True).status, 'SUCCESS')
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.worker.call_count, 4)

    def test_no_retry_for_drift(self):
        self.assertNotEqual(self.isolated_retry(drift=True).status, 'SUCCESS')
        self.assertEqual(len(self.sent), 1)

    def test_decline_individual_confirmation(self):
        self.assertNotEqual(self.isolated_retry(deny='repeat').status, 'SUCCESS')
        self.assertEqual(self.worker.call_count, 4)
        self.assertEqual(len(self.sent), 1)

    def test_decline_second_invoice(self):
        self.assertNotEqual(self.isolated_retry(deny='cloud').status, 'SUCCESS')
        self.assertEqual(self.worker.call_count, 5)
        self.assertEqual(len(self.sent), 1)

    def test_retry_limit(self):
        self.assertNotEqual(self.isolated_retry(twice=True).status, 'SUCCESS')
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(self.worker.call_count, 7)
