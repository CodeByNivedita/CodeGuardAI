import unittest
from unittest.mock import patch

from scripts.rehearsal_demo import sandbox, r, d, c


class ChangeReview(unittest.TestCase):
    def test_groups_and_zero(self):
        before = {"lost.md": 1, "cli.py": 2}
        after = {"test_x.py": 3, "cli.py": 4}
        self.assertEqual(d.breakdown(before, after),
                         {"docs": [0, 1, 0], "tests": [1, 0, 0], "cli": [0, 0, 1]})
        for lang, labels in r.LABELS.items():
            message = r.summary(dict(changes=[0]*3, groups=d.breakdown(before, before),
                                     checks=2, commits=3), lang)
            self.assertIn(labels[-1], message)
            self.assertIn(labels[2] + " 2", message)

    def test_private_refusal(self):
        with sandbox() as (args, _, _):
            for lang in r.TEXT:
                seen = []
                self.assertEqual(r._review(*args, lang, "accept", seen.append), "DECLINED")
                self.assertIn("tests [0, 0, 1]", seen[0])
                self.assertIn(r.LABELS[lang][3], seen[0])
                self.assertLess(len(seen[0]), 1200)
                for secret in (args[2], "test_demo.py", "demo@example", "assert", "INDEX", d.ORIGIN):
                    self.assertNotIn(secret, seen[0])
            self.assertFalse(list(args[0].store.directory.glob("rehearse-*")))

    def test_incomplete_scan_and_index(self):
        with sandbox() as (args, git, _):
            seen = []
            with patch.object(c, "scan", side_effect=TimeoutError):
                self.assertEqual(r._review(*args, "English", "accept", seen.append), "BLOCKED")
            git("add", "--", "test_demo.py")
            self.assertEqual(r._review(*args, "English", "accept", seen.append), "BLOCKED")
            self.assertFalse(seen)

    def test_changed_breakdown_burns(self):
        with sandbox() as (args, _, _):
            with patch.object(d, "breakdown", side_effect=[{"tests": [0, 0, 1]}, {"py": [0, 0, 1]}]):
                self.assertEqual(r._review(*args, "English", "accept", lambda _: True), "BLOCKED")
            self.assertEqual(len(list(args[0].store.directory.glob("*.spent"))), 1)
