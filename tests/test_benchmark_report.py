import unittest

from benchmarks.report import CASES, render, summarize


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.rows = [(name, "PASS", i*1_000_000) for i, (_, name) in enumerate(CASES, 1)]

    def test_nearest_rank(self):
        overall = summarize(self.rows)["overall"]
        self.assertEqual((overall["p50_ms"], overall["p95_ms"], overall["total_ms"]), (10, 19, 210))

    def test_failures_in_denominator(self):
        for i, status in enumerate(("ERROR", "MISMATCH", "BLOCKED")):
            self.rows[i] = (self.rows[i][0], status, 0)
        report = summarize(self.rows)
        self.assertEqual(report["overall"]["success_pct"], 85)
        self.assertEqual(report["groups"]["ask"]["success_pct"], 50)
        self.assertEqual(report["overall"]["failures"], dict(ERROR=1, MISMATCH=1, BLOCKED=1))

    def test_reject_partial_or_duplicate(self):
        for rows in ([], self.rows[:-1], self.rows[::-1], [self.rows[1]] + self.rows[1:]):
            with self.assertRaises(ValueError):
                summarize(rows)

    def test_strict_values(self):
        for value in (True, -1, 2**63, "private", float("nan")):
            with self.assertRaises(ValueError):
                summarize([(self.rows[0][0], "PASS", value)] + self.rows[1:])
        with self.assertRaises(ValueError):
            summarize([(self.rows[0][0], "private", 1)] + self.rows[1:])

    def test_languages(self):
        self.rows[0] = (self.rows[0][0], "ERROR", 1)
        for language, label in (("English", "passed"), ("Hindi", "सफल"), ("Hinglish", "pass hue")):
            text = render(summarize(self.rows), language)
            for part in (label, "19/20", "definition_en | ERROR", "LIVE PUBLICATION BLOCKED"):
                self.assertIn(part, text)
