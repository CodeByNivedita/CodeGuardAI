import os
import sys
import unittest
from dataclasses import replace
from importlib.util import find_spec
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from codeguard.modules import retrieval as repo
from codeguard.security.inventory import identity
from codeguard.security.source_reader import EACH


class Retrieval(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.pin = identity(self.root)
        (self.root / 'a.py').write_text('def fee(x):\n    return x\n')
        (self.root / 'b.py').write_text('from a import fee as cost\ndef total(x):\n    return cost(x)\n')
        (self.root / 'test_b.py').write_text('import b as z\ndef test_it():\n    assert z.total(1)\n')
        (self.root / 'other.py').write_text('def unrelated(): pass\n')

    def get(self, name='fee', **kwargs):
        return repo.retrieve(self.root, self.pin, name, **kwargs)

    def test_aliases_and_proximity(self):
        result = self.get()
        self.assertEqual(result, self.get())
        self.assertEqual([r.kind for r in result.records], ['definition', 'import', 'call', 'call'])
        self.assertEqual(result.records[-1].target, ('b.py', 'total'))
        self.assertNotIn('other.py', repr(result))

    def test_lexical(self):
        self.assertEqual(self.get('tot').records[0].symbol, 'total')

    def test_cycles(self):
        (self.root / 'a.py').write_text('import b\ndef fee(x): return b.total(x)')
        self.assertTrue(self.get().cycle)
        self.assertEqual(self.get(mode='tests').records[-1].distance, 2)

    def test_limits(self):
        for key in ('../a', 'a'*65, 'api_key', 'x\n'):
            with self.assertRaises(ValueError):
                self.get(key)
        # Track the configured per-file ceiling rather than a literal, so a
        # capacity change cannot silently stop this from testing the limit.
        (self.root / 'extra.py').write_text(' ' * (EACH + 1))
        with self.assertRaises(ValueError):
            self.get()

    def test_link(self):
        os.link(self.root / 'a.py', self.root / 'copy.py')
        with self.assertRaises(ValueError):
            self.get()

    def test_tampering_and_stale(self):
        old = self.get()
        with self.assertRaises(ValueError):
            repo.validate(self.root, self.pin, replace(old, records=old.records[:-1]))
        (self.root / 'other.py').write_text('def another(): pass')
        with self.assertRaises(ValueError):
            repo.validate(self.root, self.pin, old)

    def test_refuse_unresolved_bindings(self):
        for source in ('import missing', 'def f(): dynamic()', 'def x(cost): pass\nfrom a import fee as cost',
                       'def password(): pass', 'def fee(): pass', 'def broken('):
            (self.root / 'other.py').write_text(source)
            with self.assertRaises(ValueError):
                self.get()

    def test_optional_missing(self):
        with patch.dict(sys.modules, {'langchain_core.documents': None}):
            self.get()
            with self.assertRaises(ValueError):
                self.get(adapter='langchain')

    def test_trace_refused(self):
        with patch.dict(os.environ, LANGSMITH_TRACING='true'):
            with self.assertRaises(ValueError):
                self.get(adapter='langchain')

    @unittest.skipUnless(find_spec('langchain_core'), 'LangChain Core absent')
    def test_document_parity(self):
        result = self.get()
        with patch.dict(os.environ, LANGCHAIN_TRACING='', LANGCHAIN_TRACING_V2='',
                        LANGSMITH_TRACING='', LANGSMITH_TRACING_V2=''), patch(
                            'socket.socket.connect', side_effect=AssertionError):
            docs = self.get(adapter='langchain')
        self.assertEqual([d.page_content for d in docs], [r.label() for r in result.records])
        self.assertTrue(all(d.metadata['snapshot'] == result.digest for d in docs))
