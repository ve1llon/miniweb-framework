import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

from demo_dashboard import create_dashboard
from miniweb import HTMLResponse
from tests.test_integration import request, running


class DashboardTests(unittest.TestCase):
    def test_dashboard_returns_html_and_head_reports_same_size(self):
        with running(create_dashboard()) as address:
            status, headers, body = request(address, "GET", "/demo")
            head_status, head, head_body = request(address, "HEAD", "/demo")
        self.assertEqual(status, 200)
        self.assertEqual(head_status, 200)
        self.assertIn("Табло запросов", body.decode("utf-8"))
        self.assertEqual(headers["Content-Type"], "text/html; charset=utf-8")
        self.assertEqual(int(headers["Content-Length"]), len(body))
        self.assertEqual(head["Content-Length"], headers["Content-Length"])
        self.assertEqual(head_body, b"")

    def test_html_response_preserves_status_and_custom_headers(self):
        app = create_dashboard()

        @app.route("GET", "/page")
        def page(req):
            return HTMLResponse("<p>Ёж</p>", 201, {
                "X-Demo": "page", "Content-Length": "1", "content-type": "text/plain",
            })

        with running(app) as address:
            status, headers, body = request(address, "GET", "/page")
        self.assertEqual(status, 201)
        self.assertEqual(body, "<p>Ёж</p>".encode())
        self.assertEqual(headers.get_all("Content-Length"), [str(len(body))])
        self.assertEqual(headers.get_all("Content-Type"), ["text/html; charset=utf-8"])
        self.assertEqual(headers["X-Demo"], "page")

    def test_demo_405_keeps_json_and_allow(self):
        with running(create_dashboard()) as address:
            status, headers, body = request(address, "GET", "/words/top/2")
        self.assertEqual(status, 405)
        self.assertEqual(headers["Allow"], "POST")
        self.assertEqual(headers.get_content_type(), "application/json")
        self.assertIn("error", json.loads(body))

    def test_parallel_demo_and_reset(self):
        entered, release = Event(), Event()

        def wait(seconds):
            self.assertEqual(seconds, 5)
            entered.set()
            if not release.wait(5):
                raise TimeoutError("Test did not release the slow handler")

        with running(create_dashboard()) as address, patch("demo_dashboard.sleep", wait):
            with ThreadPoolExecutor(max_workers=1) as client:
                slow = client.submit(request, address, "GET", "/demo/slow?run=one")
                try:
                    self.assertTrue(entered.wait(2))
                    _, _, body = request(address, "GET", "/demo/state")
                    self.assertEqual(json.loads(body), {"active": True, "run": "one"})
                    self.assertEqual(request(address, "GET", "/demo/slow?run=two")[0], 409)
                    self.assertEqual(request(address, "GET", "/health")[0], 200)
                    self.assertFalse(slow.done())
                finally:
                    release.set()
                self.assertEqual(slow.result(timeout=3)[0], 200)
            _, _, body = request(address, "GET", "/demo/state")
            self.assertEqual(json.loads(body), {"active": False, "run": None})
            self.assertEqual(request(address, "GET", "/demo/slow?run=next")[0], 200)
