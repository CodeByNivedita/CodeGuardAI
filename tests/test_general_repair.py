import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from codeguard.modules import general_repair as gr, unified_agent as agent
from scripts import general_repair_demo as demo


class Contract(unittest.TestCase):
    def test_languages(self):
        for forms in gr.FORMS.values():
            for phrase, stage in zip(forms, ("diagnose", "proposal", "apply")):
                self.assertEqual(agent.classify("do " + phrase)[0], stage)
                self.assertEqual(agent.classify(phrase)[0], "ask")
        with self.assertRaises(ValueError):
            agent.classify("do fix failing tests and push")

    def test_flat(self):
        code = "def prefix(s: str):\n    return s[1:]\n"
        checks = """from labels import prefix
def test_a():
    assert prefix("abcd") == "ab"
def test_b():
    assert prefix("") == ""
"""
        data = gr.index({"labels.py": code, "test_labels.py": checks})
        data["checks"] = list(data["owners"])
        self.assertEqual(gr.select(data, data["checks"][0])["function"], "prefix")
        gr.validate_change(code.encode(), code.replace("1:", ":2").encode(), "prefix")
        for bad in ("# coding: utf-7\n" + checks, checks.replace("labels", "unknown"),
                    checks.replace("abcd", "x").replace('prefix("x")', 'prefix(open("x"))')):
            with self.assertRaises(ValueError):
                gr.index({"labels.py": code, "test_labels.py": bad})

    def test_edit_boundary(self):
        src = demo.SOURCE.replace("\n", "\r\n").encode()
        fixed = src.replace(b"+ used", b"- used")
        gr.validate_change(src, fixed, "remaining")
        for bad in (src, fixed.replace(b"+ 1", b"- 1"), fixed.replace(b"int", b"str"),
                    fixed.replace(b"total - used", b"open(total)"), fixed.replace(b"\r", b""),
                    fixed.replace(b"total - used", b"7")):
            with self.assertRaises(ValueError):
                gr.validate_change(src, bad, "remaining")

    def test_demo(self):
        self.assertEqual(demo.demo(False), 0)


class Flow(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "project"
        self.controller = demo.fixture(self.root)
        self.src = self.root / "warehouse/slots.py"
        self.tests = self.root / "tests/test_slots.py"
        self.calls = []
        self.steps = [demo.observation("ASSERT", True), demo.observation("EXPECTED"),
                      demo.observation("PASS"), demo.observation("PASS")]
        self.enterContext(patch.dict(os.environ, CODEGUARD_TESTGUARD_IMAGE="sha256:"+"a"*64))
        self.enterContext(patch.object(demo.evidence, "FORMAT", "offline.general.test.v1"))
        self.worker = self.enterContext(patch.object(demo.testguard, "execute", side_effect=self.steps))

    def invoke(self, stage="proposal", confirm=lambda _: True, edits=("-",)):
        def send(cfg, body, deadline):
            self.calls.append(json.loads(json.loads(body)["messages"][1]["content"]))
            return demo.fake_response(gr.region(demo.SOURCE, "remaining")[0].replace("+", edits[len(self.calls)-1]))
        phrase = gr.FORMS["English"][("diagnose", "proposal", "apply").index(stage)]
        return agent.run(self.controller, "do "+phrase, cloud=stage != "diagnose", apply=stage == "apply",
                         confirm=confirm, guard_factory=lambda: demo.offline(send))[1]

    def test_diagnose(self):
        self.assertEqual(self.invoke("diagnose").status, "SUCCESS")
        self.assertEqual(self.worker.call_count, 2)
        self.assertFalse(self.calls)

    def test_retry(self):
        self.worker.side_effect = self.steps[:2] + self.steps[1:3]
        self.assertEqual(self.invoke(edits=("*", "-")).status, "SUCCESS")
        self.assertEqual(self.calls[1]["failed_return"].strip(), "return total * used")
        self.assertEqual(self.calls[0]["arguments"], [10, 3])
        self.assertNotIn("next_slot", str(self.calls))
        self.assertNotIn("test_partial", str(self.calls))
        self.assertEqual(self.src.read_bytes(), demo.SOURCE.encode())

    def test_no_control(self):
        self.tests.write_bytes(demo.TESTS.split("def test_empty")[0].encode())
        self.worker.side_effect = [demo.decode(b'[1,"MATCH",["PASS","ASSERT"],"8.4","3.13"]', 2, True)]
        self.assertNotEqual(self.invoke().status, "SUCCESS")
        self.assertFalse(self.calls)

    def test_cancel(self):
        answers = iter([True, True, True, False])
        self.assertNotEqual(self.invoke("apply", lambda _: next(answers)).status, "SUCCESS")
        self.assertEqual(self.worker.call_count, 3)
        self.assertEqual(self.src.read_bytes(), demo.SOURCE.encode())

    def test_restore(self):
        self.worker.side_effect = self.steps[:3] + [self.steps[1]]
        self.assertNotEqual(self.invoke("apply").status, "SUCCESS")
        self.assertEqual(self.worker.call_count, 4)
        self.assertEqual(self.src.read_bytes(), demo.SOURCE.encode())

    def test_changed(self):
        def change(_):
            self.tests.write_bytes(b"")
            return True
        self.assertNotEqual(self.invoke(confirm=change).status, "SUCCESS")
        self.worker.assert_not_called()

    def test_multiple(self):
        self.worker.side_effect = [demo.decode(b'[1,"MATCH",["ASSERT","ASSERT","PASS"],"8.4","3.13"]', 3, True)]
        self.assertNotEqual(self.invoke().status, "SUCCESS")
        self.assertFalse(self.calls)
