import base64
import unittest
from codeguard.modules.impact import index


def build(**files):
    return index([(p+'.py', base64.b64encode(s.encode()).decode()) for p, s in files.items()])


class ImpactTests(unittest.TestCase):
    def test_aliases(self):
        files = {'pkg/a': 'def f(): pass', 'b': 'from pkg.a import f as g\ndef h(): g()',
                 'tests/test_b': 'import b as z\ndef test_it(): z.h()', 'other': 'def q(): pass'}
        m = build(**files)
        self.assertEqual(m, build(**dict(reversed(list(files.items())))))
        self.assertEqual(m['tests']['pkg/a.py'], ['tests/test_b.py'])
        self.assertEqual(m['impact']['other.py'], [])
        self.assertIn(('b.py', 'pkg/a.py', 'f'), m['calls'])
        self.assertFalse(m['issues'])

    def test_uncertain(self):
        m = build(a='import b', b='import a\ndef x(): unknown()', c='def f(): pass\ndef f(): pass')
        self.assertTrue({'cycle', 'unresolved dynamic call', 'ambiguous definition'} <= set(m['issues']))

    def test_limits(self):
        with self.assertRaises(ValueError):
            build(**{str(i): '' for i in range(201)})

    def test_no_execution(self):
        self.assertIn('unsupported statement', build(x='raise RuntimeError()')['issues'])
