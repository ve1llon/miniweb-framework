"""Acceptance tests over real loopback connections; no external dependencies."""

import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from http.client import HTTPConnection
from threading import Event, Thread

from demo import create_app
from miniweb import Application, JSONCodec, PathRouter, Response


@contextmanager
def running(app):
    with app.make_server(port=0) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        try:
            yield server.server_address
        finally:
            server.shutdown()
            thread.join(timeout=3)
            if thread.is_alive():
                raise RuntimeError("Server failed to stop")


def request(address, method, path, body=None):
    connection = HTTPConnection(*address, timeout=4)
    try:
        connection.request(method, path, body=body, headers={"Content-Type": "application/json"})
        response = connection.getresponse()
        return response.status, response.headers, response.read()
    finally:
        connection.close()


def json_bytes(data):
    return json.dumps(data, ensure_ascii=False).encode("utf-8")


class ServiceTests(unittest.TestCase):
    def setUp(self):
        self.app = create_app()

    def test_health(self):
        with running(self.app) as address:
            status, _, body = request(address, "GET", "/health?probe=1")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {"status": "ok"})

    def test_top_words_and_response_headers(self):
        payload = json_bytes({"text": "кот спит кот ест кот спит"})
        with running(self.app) as address:
            status, headers, body = request(address, "POST", "/words/top/2", payload)
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "application/json")
        self.assertEqual(int(headers["Content-Length"]), len(body))
        self.assertEqual(json.loads(body), {"words": [["кот", 3], ["спит", 2]]})

    def test_tokenization_and_ties(self):
        with running(self.app) as address:
            for text, expected in [
                ("Ёж, кот! КОТ и ёж.", [["ёж", 2], ["кот", 2], ["и", 1]]),
                ("... ", []),
            ]:
                with self.subTest(text=text):
                    status, _, body = request(
                        address, "POST", "/words/top/10", json_bytes({"text": text})
                    )
                    self.assertEqual(status, 200)
                    self.assertEqual(json.loads(body)["words"], expected)

    def test_bad_requests(self):
        valid = json_bytes({"text": "пример"})
        cases = [
            ("2", b"{"), ("2", b"\xff"), ("0", valid), ("abc", valid),
            ("2", b""), ("2", b"null"), ("2", b"{}"), ("2", b'{"text":1}'),
        ]
        with running(self.app) as address:
            for limit, payload in cases:
                with self.subTest(limit=limit, payload=payload):
                    status, _, body = request(address, "POST", "/words/top/" + limit, payload)
                    self.assertEqual(status, 400)
                    self.assertTrue(json.loads(body)["error"])

    def test_unknown_path(self):
        with running(self.app) as address:
            status, _, body = request(address, "GET", "/missing")
        self.assertEqual(status, 404)
        self.assertTrue(json.loads(body)["error"])

    def test_method_not_allowed(self):
        with running(self.app) as address:
            status, headers, body = request(address, "GET", "/words/top/2")
        self.assertEqual(status, 405)
        self.assertEqual(headers["Allow"], "POST")
        self.assertTrue(json.loads(body)["error"])

    def test_new_route(self):
        @self.app.route("GET", "/custom")
        def custom(req):
            return Response({"method": req.method, "path": req.path}, status=201)

        with running(self.app) as address:
            status, _, body = request(address, "GET", "/custom")
        self.assertEqual(status, 201)
        self.assertEqual(json.loads(body), {"method": "GET", "path": "/custom"})

    def test_separate_application_with_two_parameters(self):
        app = Application(router=PathRouter(), codec=JSONCodec())

        @app.route(method="GET", pattern="/teams/<team>/users/<user>")
        def user(req):
            return Response({"params": req.params, "query": req.query})

        with running(app) as address:
            status, _, body = request(address, "GET", "/teams/red/users/42?user=7")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {
            "params": {"team": "red", "user": "42"},
            "query": {"user": ["7"]},
        })

    def test_injected_router_and_allow(self):
        router = PathRouter()
        app = create_app(router=router)
        self.assertIs(app.router, router)

        @app.route("GET", "/books/<id>")
        @app.route("POST", "/books/<id>")
        def book(req):
            return Response({"method": req.method, "id": req.params["id"]})

        with running(app) as address:
            for method in ("GET", "POST"):
                status, _, body = request(address, method, "/books/17")
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body), {"method": method, "id": "17"})
            status, headers, body = request(address, "DELETE", "/books/17")
        self.assertEqual(status, 405)
        self.assertEqual(headers["Allow"], "GET, POST")
        self.assertTrue(json.loads(body)["error"])

    def test_concurrent_requests(self):
        entered, release = Event(), Event()

        @self.app.route("GET", "/wait")
        def wait_for_release(req):
            entered.set()
            if not release.wait(5):
                raise RuntimeError("Timed out waiting for the test client")
            return Response({"done": True})

        with running(self.app) as address, ThreadPoolExecutor(max_workers=1) as client:
            slow = client.submit(request, address, "GET", "/wait")
            try:
                self.assertTrue(entered.wait(2), "First handler did not start")
                status, _, body = request(address, "GET", "/health")
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(body), {"status": "ok"})
                self.assertFalse(slow.done())
            finally:
                release.set()
            self.assertEqual(slow.result(timeout=3)[0], 200)

    def test_port_is_released(self):
        with running(self.app) as address:
            self.assertEqual(request(address, "GET", "/health")[0], 200)
        with self.app.make_server(*address) as rebound:
            self.assertEqual(rebound.server_address, address)
