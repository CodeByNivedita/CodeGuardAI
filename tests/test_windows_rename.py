import ctypes as c
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from codeguard.modules import safe_patch as sp
from codeguard.modules.windows_rename import move, rename_info


class RenameTests(unittest.TestCase):
    def test_utf16_padding_and_count(self):
        for path in [r'C:\Users\DeLL\CodeGuard-Warehouse\warehouse\packing.py',
                     *['x'*i + '.py' for i in range(1, 33)], 'unit_\U0001f4e6.py']:
            raw = path.encode('utf-16-le')
            for replace in [False, True]:
                obj = rename_info(path, replace=replace)
                offset = type(obj).name.offset
                self.assertEqual(offset, 20 if c.sizeof(c.c_void_p) == 8 else 12)
                self.assertEqual(obj.length, len(raw))
                self.assertEqual(obj.flags, 3 if replace else 0)
                self.assertIsNone(obj.root)
                self.assertEqual(bytes(obj.name), raw + b'\0\0')
                self.assertGreaterEqual(c.sizeof(obj), offset + len(raw) + 2)

    def test_invalid(self):
        for bad in ('', 'x\x00.txt', 'x' * 33000):
            with self.assertRaises(ValueError):
                rename_info(bad, replace=True)

    @unittest.skipUnless(os.name == 'nt', 'Native Windows rename')
    def test_real_rename_all_alignments(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            folder = root / 'warehouse'
            folder.mkdir()
            for i in range(8):
                target = folder / ('x'*i + 'packing.py')
                stage = root / '.cg-test'
                stage.write_bytes(b'candidate')
                target.write_bytes(b'original')
                mark = sp.stamp(stage)
                with sp.no_writers(target), sp.no_writers(stage):
                    with self.assertRaises(OSError):
                        move(stage, target, mark, replace=False)
                    self.assertEqual(sp.stamp(stage), mark)
                    sp.replace(stage, target, mark)
                self.assertEqual(sp.stamp(target), mark)
                self.assertFalse(stage.exists())
                self.assertEqual(list(folder.iterdir()), [target])
                target.unlink()

    @unittest.skipUnless(os.name == 'nt', 'Native Windows quarantine')
    def test_no_replace(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            path = root / 'packing.py\u3130\uf4bf\u028d'
            path.write_bytes(b'test')
            target = root / 'kept.bin'
            mark = sp.stamp(path)
            with sp.no_writers(path):
                move(path, target, mark, replace=False)
            self.assertEqual(sp.stamp(target), mark)
            self.assertFalse(path.exists())
