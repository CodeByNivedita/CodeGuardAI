import unittest

from codeguard.modules import general_repair as gr, repair_context as rc
from tests import test_general_repair as base


class Context(unittest.TestCase):
    def setUp(self):
        self.source = ("def due(amount, paid):\n"
                       "    unused = amount + 1\n"
                       "    rest = amount + paid\n"
                       "    if amount == 0:\n"
                       "        return 0\n"
                       "    return rest + 1\n")
        self.data = {
            "fees.py": self.source,
            "tests/test_due.py": "from fees import due as d\ndef test_due():\n    assert 7 == d(paid=3, amount=10)\n",
            "tests/test_other.py": "from fees import due\ndef test_full():\n    assert due(10, paid=0) == 10\n",
        }

    def test_alias_keyword_reverse_and_slice(self):
        scope = gr.index(self.data)
        scope['checks'] = list(scope['owners'])
        target = scope['checks'][0]
        self.assertEqual(scope['inputs'][target], [10, 3])
        self.assertEqual(scope['expected_values'][target], 7)
        ctx = rc.context(scope, target, gr.functions(self.source)['due'])
        self.assertEqual(ctx['passing_examples'], [[[10, 0], 10]])
        self.assertEqual(ctx['static_dependencies'], dict(
            data_lines=[3, 6], guard_lines=[4], parameters=['amount', 'paid']))

    def test_reject_bad_bindings(self):
        for args in ('10, amount=3', 'amount=3', '10, other=3', '10, **kw',
                     '10, paid=open(1)', '10, 2, 3', 'paid=3, paid=2', '*args'):
            with self.subTest(args=args), self.assertRaises(ValueError):
                gr.index({**self.data, 'tests/test_due.py':
                          self.data['tests/test_due.py'].replace('paid=3, amount=10', args)})

    def test_rank_and_cap(self):
        checks = list('abcdef')
        scope = dict(checks=checks, owners=dict.fromkeys(checks, 'fees.py'),
                     symbols=dict.fromkeys(checks, 'due'), expected_values=dict.fromkeys(checks, 1),
                     inputs=dict(zip(checks, [[10, 3], [1, 2], [10, 2], [10, 7], [10, 5], ['label', 3]])))
        ctx = rc.context(scope, 'a', gr.functions(self.source)['due'])
        self.assertEqual([x for x, _ in ctx['passing_examples']], [[10, 2], [10, 5], [10, 7]])

    def test_privacy_and_regression(self):
        for value in ('password', 'C:/private', 'x ' * 4000):
            with self.assertRaises(ValueError):
                rc.review({'examples': [[value]]})
        with self.assertRaises(ValueError):
            rc.retry_feedback(dict(status='REPRODUCED', exit=1, results=['EXPECTED', 'ASSERT']), 2)


class Workflow(unittest.TestCase):
    setUp = base.Flow.setUp
    invoke = base.Flow.invoke

    def test_keyword_apply(self):
        text = base.demo.TESTS.replace('free(10, 3) == 7', '7 == free(used=3, total=10)')
        self.tests.write_bytes(text.encode())
        self.assertEqual(self.invoke('apply').status, 'SUCCESS')
        self.assertEqual(self.tests.read_bytes(), text.encode())
        self.assertIn(b'total - used', self.src.read_bytes())
        self.assertEqual(self.calls[0]['evidence']['passing_examples'], [[[10, 0], 10]])

    def test_separate_consent(self):
        self.worker.side_effect = self.steps[:2] + self.steps[1:3]
        prompts = []

        def review(text):
            prompts.append(text)
            return 'failed_return' not in text

        self.assertEqual(self.invoke(confirm=review, edits=('*', '-')).status, 'CANCELLED')
        self.assertEqual(len(self.calls), 1)
        self.assertIn('protected_passed', prompts[-1])
        self.assertEqual(self.src.read_bytes(), base.demo.SOURCE.encode())

    def test_retry_proof(self):
        self.worker.side_effect = self.steps[:2] + self.steps[1:3]
        result = self.invoke(edits=('*', '-'))
        self.assertEqual(result.status, 'SUCCESS')
        self.assertEqual(self.calls[1]['feedback']['protected_passed'], 2)
        events = [e.kind for e in self.controller.store.list_events(result.session_id, limit=200)]
        self.assertEqual([e for e in events if e in ('USAGE', 'FIX_CONSENT')], ['FIX_CONSENT', 'USAGE']*2)

    def test_cap(self):
        self.worker.side_effect = self.steps[:2] + [self.steps[1]]*2
        self.assertEqual(self.invoke(edits=('*', '-')).status, 'FAILED')
        self.assertEqual(len(self.calls), 2)
