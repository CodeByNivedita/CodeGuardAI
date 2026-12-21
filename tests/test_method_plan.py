import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from codeguard.modules import method_plan as mp
from scripts.method_demo import FILES, TEST


class Plans(unittest.TestCase):
    def test_chain(self):
        result = mp.Index(FILES).report(TEST, 7)
        plan = result['plan']
        self.assertEqual(plan['status'], 'REVIEW')
        self.assertEqual(plan['operators'], ['Eq'])
        self.assertEqual(plan['related_tests'], ['tests/test_order.py::TestOrder::test_zero'])
        self.assertEqual([c['symbol'] for c in plan['candidates']], [
            'shop/order.py::Order::total', 'shop/order.py::Order::net', 'shop/mathops.py::subtract'])
        self.assertEqual(plan['candidates'][-1]['inspect_lines'], [2])
        self.assertNotIn('amount + discount', json.dumps(result))

    def test_ambiguous(self):
        for extra in ('def subtract(a,b): pass', 'from x import *'):
            with self.assertRaises(ValueError):
                mp.Index({**FILES, 'shop/mathops.py': FILES['shop/mathops.py'] + extra})
        with self.assertRaises(ValueError):
            mp.Index({**FILES, 'shop.py': ''})

    def test_selector(self):
        index = mp.Index(FILES)
        for key, line in [(TEST, 8), ('../../bad.py::test_x', 0), (TEST, -1),
                          ('shop/mathops.py::subtract', 0), ('', 2)]:
            with self.assertRaises(ValueError):
                index.report(key, line)

    def test_multiple(self):
        index = mp.Index({'test_n.py': 'def f(): return 1\ndef test_a():\n    assert f()\n    assert False\n'})
        with self.assertRaises(ValueError):
            index.report('test_n.py::test_a')
        self.assertEqual(index.report('test_n.py::test_a', 4)['plan']['status'], 'INCONCLUSIVE')

    def test_cycle_and_alias(self):
        files = {'ops.py': 'def a(): return b()\ndef b(): return a()',
                 'test_ops.py': 'import ops as x\ndef test_a(): assert x.a()'}
        plan = mp.Index(files).report('test_ops.py::test_a')['plan']
        self.assertEqual([x['depth'] for x in plan['candidates']], [0, 1])

    def test_unknown(self):
        for src in ['def test_a(obj): assert obj.value()', 'def test_a(): assert missing()',
                    'def test_a(): assert 1, fake()', 'def test_a(): assert (lambda: 4)()']:
            plan = mp.Index({'test_a.py': src})
            try:
                result = plan.report('test_a.py::test_a')
            except ValueError:
                continue
            self.assertEqual(result['plan']['status'], 'INCONCLUSIVE')

    def test_same_method_names(self):
        files = {'test_m.py': 'class A:\n    def f(self): return 1\nclass B:\n    def f(self): return 2\ndef test_x(): assert B().f()'}
        self.assertEqual(mp.Index(files).report('test_m.py::test_x')['plan']['candidates'][0]['symbol'],
                         'test_m.py::B::f')

    def test_paths_and_limits(self):
        for files in ({'../f.py': ''}, {'bad.py': 'x=0\n'*17000}, {}):
            with self.assertRaises(ValueError):
                mp.Index(files)

    def test_snapshot(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            for path, code in FILES.items():
                p = root/path
                p.parent.mkdir(exist_ok=True)
                p.write_bytes(code.encode())
            marker = root/'unexpected'
            (root/'never.py').write_text("open('unexpected','w')\nraise RuntimeError()")
            before = mp.inspect(root)
            self.assertFalse(marker.exists())
            with self.assertRaises(ValueError):
                mp.inspect(root, TEST, snapshot='0'*64)
            snap = mp.tg.capture(root, mp.tg.identity(root))
            self.assertEqual(before['snapshot'], snap.digest)
            with patch.object(mp.tg, 'capture', side_effect=[snap, None]):
                with self.assertRaises(ValueError):
                    mp.inspect(root)


def test_cli(tmp_path, monkeypatch):
    from typer.testing import CliRunner
    from codeguard.cli import app

    for path, text in FILES.items():
        target = tmp_path/path
        target.parent.mkdir(exist_ok=True)
        target.write_bytes(text.encode())
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    overview = runner.invoke(app, ['repair-plan'])
    assert overview.exit_code == 0, overview.output
    snap = json.loads(overview.stdout)['snapshot']
    flags = ['repair-plan', '--test', TEST, '--snapshot', snap, '--line', '7']
    result = runner.invoke(app, flags)
    assert result.exit_code == 0, result.output
    assert json.loads(result.stdout)['plan']['status'] == 'REVIEW'
    (tmp_path/'shop/mathops.py').write_bytes(b'raise RuntimeError()')
    assert runner.invoke(app, flags).exit_code == 1
