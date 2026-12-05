import json
import unittest
from unittest.mock import patch

from demo import create_app
from miniweb import Application, HTTPError, JSONCodec, PathRouter, Request, Response
from tests.test_integration import request, running


class JSONCodecTests(unittest.TestCase):
    def setUp(self):
        self.codec = JSONCodec()

    def test_empty_body_and_request_fields(self):
        params = {"limit": "2"}
        req = self.codec.make_request("POST", "/words/top/2", params, b"")
        self.assertIsInstance(req, Request)
        self.assertEqual((req.method, req.path), ("POST", "/words/top/2"))
        self.assertEqual(req.params, params)
        self.assertIsNone(req.json)
        req.params["limit"] = "3"
        self.assertEqual(params, {"limit": "2"})

    def test_json_values(self):
        for value in [{"text": "кот"}, [1, "ёж"], "строка", 42, 1.5, True, False, None]:
            with self.subTest(value=value):
                body = json.dumps(value, ensure_ascii=False).encode("utf-8")
                self.assertEqual(self.codec.make_request("POST", "/", {}, body).json, value)

    def test_invalid_input_is_a_client_error(self):
        for body in [
            b"{", b"\xff", b" \n\t", b"{} {}", b'{"x":1,}', b"NaN",
            b"Infinity", b"-Infinity", b'{"x":NaN}', b"1e9999",
            b'{"text":"\x00"}', '{"x":1}'.encode("utf-16"),
            b"\xef\xbb\xbf{}",
        ]:
            with self.subTest(body=body[:40]):
                with self.assertRaises(HTTPError) as caught:
                    self.codec.make_request("POST", "/", {}, body)
                self.assertEqual(caught.exception.status, 400)
                self.assertEqual(str(caught.exception), "Invalid JSON")

    def test_decoder_recursion_error_is_a_client_error(self):
        # The nesting depth that triggers RecursionError varies by Python build.
        with patch("miniweb.json_codec.json.loads", side_effect=RecursionError):
            with self.assertRaises(HTTPError) as caught:
                self.codec.make_request("POST", "/", {}, b"[[0]]")
        self.assertEqual(caught.exception.status, 400)
        self.assertEqual(str(caught.exception), "Invalid JSON")

    def test_encode_cyrillic_as_utf8_bytes(self):
        response = Response({"words": [["кот", 3], ["спит", 2]]}, 201, {"X-Test": "yes"})
        body = self.codec.encode(response)
        self.assertEqual(body, '{"words":[["кот",3],["спит",2]]}'.encode("utf-8"))
        self.assertGreater(len(body), len(body.decode("utf-8")))
        self.assertEqual(response.status, 201)
        self.assertEqual(response.headers, {"X-Test": "yes"})

    def test_encode_json_values(self):
        for value in [None, [], "ёж", 42, True, {"ok": False}]:
            with self.subTest(value=value):
                self.assertEqual(json.loads(self.codec.encode(Response(value))), value)

    def test_invalid_response_data_is_rejected(self):
        for value in [float("nan"), float("inf"), {"x": float("-inf")}, object(), {1, 2}]:
            with self.subTest(value=value):
                with self.assertRaises((TypeError, ValueError)):
                    self.codec.encode(Response(value))

    def test_response_headers_are_independent(self):
        first, second = Response({}), Response({})
        first.headers["X-Test"] = "yes"
        self.assertEqual(second.headers, {})


class JSONHTTPTests(unittest.TestCase):
    def setUp(self):
        self.codec = JSONCodec()
        self.app = create_app(codec=self.codec)

    def test_default_and_explicit_codec(self):
        self.assertIs(self.app.codec, self.codec)
        self.assertIsInstance(create_app().codec, JSONCodec)

    def test_query_is_independent_of_path_params_and_json(self):
        app = Application(PathRouter(), self.codec)

        @app.route("POST", "/words/top/<limit>")
        def echo(req):
            return Response({"params": req.params, "query": req.query, "json": req.json})

        with running(app) as address:
            status, _, body = request(
                address, "POST", "/words/top/2?limit=5&text=query",
                json.dumps({"text": "body"}).encode("utf-8"),
            )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), {
            "params": {"limit": "2"}, "query": {"limit": ["5"], "text": ["query"]},
            "json": {"text": "body"},
        })

    def test_empty_body_and_utf8_headers(self):
        @self.app.route("GET", "/message")
        def message(req):
            self.assertIsNone(req.json)
            return Response({"message": "Привет, ёж!"}, 201, {
                "X-Test": "yes", "Content-Type": "text/plain", "Content-Length": "1",
            })

        with running(self.app) as address:
            status, headers, body = request(address, "GET", "/message")
        self.assertEqual(status, 201)
        self.assertEqual(headers["X-Test"], "yes")
        self.assertEqual(headers.get_all("Content-Type"), ["application/json; charset=utf-8"])
        self.assertEqual(headers.get_all("Content-Length"), [str(len(body))])
        self.assertIn("Привет, ёж!".encode("utf-8"), body)
        self.assertGreater(len(body), len(body.decode("utf-8")))

if __name__ == "__main__":
    unittest.main()
