import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from importlib.util import find_spec

from codeguard.execution.testguard import decode
from codeguard.modules import retry, testguard as tg
from codeguard.modules.terminal_repair import route
from codeguard.verification import evidence as ev
from codeguard.llm import Settings
from codeguard.llm.planner import Planner
from scripts import retry_demo as demo

pair = demo.pair
REQUEST = 'fix two-file discount with retry'


class RetryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / 'project'
        self.agent = demo.fixture(self.root)
        self.original = {p: (self.root/p).read_bytes() for p in pair.FILES}
        self.sent, self.runs = [], []
        self.second = pair.FIX
        self.change = {}
        self.env = patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE='sha256:'+'a'*64)
        self.env.start()
        self.addCleanup(self.env.stop)
        worker = patch.object(tg, 'execute', self.execute)
        worker.start()
        self.addCleanup(worker.stop)

    def execute(self, payload, image, size, *, discovery):
        self.runs.append(payload)
        n = len(self.runs)
        names = self.change.get(n, {1: ('above', 'round_down'), 2: ('above', 'round_down'),
                                    3: ('above',), 4: ('round_down',), 5: ('above',),
                                    6: ('above',), 7: ('above',), 8: ('round_down',)}.get(n, ()))
        rows = ['ASSERT' if c.endswith(names) else 'PASS' for c in json.loads(payload)[1]]
        return decode(json.dumps([int(bool(names)), 'MATCH', rows, '8.4', '3.13']), size, discovery)

    def invoke(self, request=REQUEST, approve=lambda _: True, budget=2, do=True):
        def send(settings, body, deadline):
            self.sent.append(body)
            return pair.response(json.dumps(demo.FIRST if len(self.sent) == 1 else self.second))
        planner = Planner(Settings(cloud=True, model='offline', max_calls=budget, input_rate=1,
                                   output_rate=1), send=send)
        return route(request, do, self.root, tg.identity(self.root), self.agent, planner,
                     approve, lambda _: None)

    def unchanged(self):
        self.assertEqual(self.original, {p: (self.root/p).read_bytes() for p in pair.FILES})

    def test_proposal(self):
        out = self.invoke()
        self.assertEqual(out.status, 'SUCCESS', out)
        self.assertEqual(len(self.runs), 9)
        self.assertEqual(self.runs[4], self.runs[5])
        self.assertEqual(len(self.sent), 2)
        self.assertNotIn(b'tests/', self.sent[1])
        self.assertNotIn(b'test_above', self.sent[1])
        self.assertIn(b'remaining', self.sent[1])
        self.unchanged()
        proof = ev.verify(self.agent, out.session_id)
        self.assertEqual(json.loads(proof.stdout)['attempts'], 2)
        path = ev.receipt(self.agent.store, out.session_id)
        path.write_bytes(path.read_bytes().replace(b'LOCATED', b'CHANGED'))
        self.assertNotEqual(ev.verify(self.agent, out.session_id).status, 'SUCCESS')

    def test_apply(self):
        out = self.invoke(pair.APPLY+' retry ke saath')
        self.assertEqual(out.status, 'SUCCESS', out)
        self.assertEqual(len(self.runs), 10)
        self.assertEqual(ev.verify(self.agent, out.session_id).status, 'SUCCESS')

    def test_rollback(self):
        self.change[10] = ('above',)
        out = self.invoke(pair.APPLY+' retry ke saath')
        self.assertEqual(out.status, 'FAILED', out)
        self.unchanged()
        self.assertEqual(ev.verify(self.agent, out.session_id).status, 'SUCCESS')

    def test_budget(self):
        self.assertEqual(self.invoke(budget=1).status, 'BUDGET_EXHAUSTED')
        self.assertEqual(len(self.sent), 1)

    def test_default_stops(self):
        self.assertNotEqual(self.invoke('fix two-file discount').status, 'SUCCESS')
        self.assertEqual(len(self.runs), 5)

    def test_control(self):
        self.change[5] = ('zero',)
        self.assertNotEqual(self.invoke().status, 'SUCCESS')
        self.assertEqual(len(self.runs), 5)

    def test_unstable(self):
        self.change[6] = ()
        self.assertNotEqual(self.invoke().status, 'SUCCESS')
        self.assertEqual(len(self.sent), 1)

    def test_duplicate(self):
        self.second = dict(demo.FIRST, helper='(amount * rate // 100)')
        self.assertNotEqual(self.invoke().status, 'SUCCESS')
        self.assertEqual(len(self.runs), 6)

    def test_exhausted(self):
        self.change[9] = ('above',)
        self.assertNotEqual(self.invoke().status, 'SUCCESS')
        self.assertEqual(len(self.sent), 2)
        self.unchanged()

    def test_denial(self):
        self.assertEqual(self.invoke(approve=lambda p: 'remaining' not in p).status, 'CANCELLED')
        self.assertEqual(len(self.sent), 1)

    def test_changed(self):
        def approve(prompt):
            if 'Repeat combined' in prompt:
                (self.root / pair.HELPER).write_bytes(b'')
            return True
        self.assertNotEqual(self.invoke(approve=approve).status, 'SUCCESS')
        self.assertEqual(len(self.sent), 1)

    def test_local(self):
        for phrase in ('show repository impact', 'repo ka impact dikhao', 'प्रभाव दिखाओ'):
            self.assertIn(pair.repo.TEST, self.invoke(phrase, do=False).reason)
        self.invoke(REQUEST, do=False)
        self.assertFalse(self.sent or self.runs)

    def test_replayed_transition(self):
        choose = retry.decide

        def twice(*args):
            self.assertEqual(choose(*args), choose(*args))
            return choose(*args)

        with patch.object(retry, 'decide', twice):
            out = self.invoke(pair.APPLY+' retry ke saath')
        self.assertEqual(out.status, 'SUCCESS')
        self.assertEqual(len(self.sent), 2)
        self.assertEqual(len(self.runs), 10)
        events = self.agent.store.list_events(out.session_id)
        self.assertEqual(sum(e.kind == 'PATCH_APPLIED' for e in events), 1)

    def test_hindi(self):
        self.assertEqual(self.invoke('दो फ़ाइलों की छूट की गलती ठीक करो दोबारा प्रयास सहित').status,
                         'SUCCESS')

    def test_unsafe_link(self):
        try:
            (self.root/'alias.py').symlink_to(self.root/pair.HELPER)
        except OSError:
            self.skipTest('symlink unavailable')
        self.assertIn('unavailable', self.invoke('show repository impact', do=False).reason)
        self.assertNotEqual(self.invoke().status, 'SUCCESS')
        self.assertFalse(self.sent or self.runs)

    def test_graph_fail_closed(self):
        with patch.dict(os.environ, LANGSMITH_TRACING='true'):
            self.assertEqual(self.invoke(REQUEST+' langgraph').status, 'DENIED')
        self.assertFalse(self.sent or self.runs)

    @unittest.skipUnless(find_spec('langgraph'), 'optional graph absent')
    def test_real_graph(self):
        graph = retry.compile_graph()
        self.assertEqual(retry.decide(graph, 2, 'confirmed'), 'stop')
        self.assertEqual(self.invoke(REQUEST+' langgraph').status, 'SUCCESS')
        self.assertEqual(len(self.sent), 2)
