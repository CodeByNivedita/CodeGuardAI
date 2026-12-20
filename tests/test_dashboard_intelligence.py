import tempfile
import unittest
from pathlib import Path
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import patch

try:
    import httpx
    from fastapi.testclient import TestClient
except ImportError as exc:
    raise unittest.SkipTest("Dashboard tests require FastAPI and httpx") from exc
from dashboard import server

URL = "/api/code-intelligence"
HEADERS = {"origin": server.ORIGIN, "authorization": "Bearer demo"}


class DashboardTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        app = server.create_app(SimpleNamespace(root=self.root), "demo")
        self.client = TestClient(app, base_url=server.ORIGIN)
        self.addCleanup(self.client.close)

    def test_boundary(self):
        with patch.object(server, "inspect_code") as inspect:
            for headers, query, body in [({"origin": "invalid"}, "", ""), ({"host": "bad"}, "", ""),
                                         ({"authorization": "bad"}, "", ""), ({}, "?path=x", ""),
                                         ({}, "", "{}")]:
                response = self.client.post(URL + query, headers={**HEADERS, **headers}, content=body)
                self.assertIn(response.status_code, (400, 403))
            self.client.get("/api/state", headers=HEADERS)
            inspect.assert_not_called()

    def test_rescan(self):
        p = self.root / "run.py"
        p.write_text("import foo")
        self.assertEqual(self.client.post(URL, headers=HEADERS).json()["imports"][0]["module"], "foo")
        p.unlink()
        self.assertEqual(self.client.post(URL, headers=HEADERS).json()["imports"], [])

    def test_error(self):
        with patch.object(server, "inspect_code", side_effect=RuntimeError("private")):
            r = self.client.post(URL, headers=HEADERS)
            self.assertEqual(r.status_code, 500)
            self.assertNotIn("private", r.text)

    def test_shared_lock(self):
        start, finish = Event(), Event()

        def hold(*args):
            start.set()
            finish.wait(5)

        with patch.object(server, "inspect_code", hold):
            worker = Thread(target=self.client.post, args=(URL,), kwargs={"headers": HEADERS})
            worker.start()
            try:
                self.assertTrue(start.wait(3))
                self.assertEqual(self.client.post("/api/inventory", headers=HEADERS).status_code, 409)
            finally:
                finish.set()
                worker.join()

    def test_cancelled_wait_retains_worker_lock(self):
        import asyncio
        from starlette.requests import Request

        async def check():
            start, finish = Event(), Event()

            def hold(*args):
                start.set()
                finish.wait(5)

            async def receive():
                return {"type": "http.request", "body": b"", "more_body": False}

            def request():
                return Request({"type": "http", "path": URL, "method": "POST",
                                "query_string": b"", "headers": []}, receive)

            endpoint = next(route.endpoint for route in self.client.app.routes
                            if getattr(route, "path", "") == URL)
            with patch.object(server, "inspect_code", hold):
                task = asyncio.create_task(endpoint(request()))
                try:
                    self.assertTrue(await asyncio.to_thread(start.wait, 3))
                    task.cancel()
                    with self.assertRaises(asyncio.CancelledError):
                        await task
                    self.assertEqual((await endpoint(request())).status_code, 409)
                finally:
                    finish.set()

        asyncio.run(check())
        self.assertEqual(self.client.post(URL, headers=HEADERS).status_code, 200)
