import unittest

from miniweb import HTTPError, PathRouter, Response


def health(request):
    return Response({"status": "ok"})


def top(request):
    return Response(request.params)


class RouterTests(unittest.TestCase):
    def setUp(self):
        self.router = PathRouter()
        self.router.route("GET", "/health")(health)
        self.router.route("POST", "/words/top/<limit>")(top)

    def test_static(self):
        self.assertEqual(self.router.resolve("GET", "/health"), (health, {}))

    def test_decorator_returns_original_function(self):
        calls = []

        @self.router.route("GET", "/new")
        def custom(request):
            calls.append(request)
            return Response({})

        handler, _ = self.router.resolve("GET", "/new")
        self.assertIs(handler, custom)
        self.assertEqual(calls, [])
        handler("request")
        self.assertEqual(calls, ["request"])

    def test_limit_is_string_and_query_is_ignored(self):
        result = self.router.resolve("POST", "/words/top/2?limit=9")
        self.assertEqual(result, (top, {"limit": "2"}))

    def test_validation_belongs_to_handler(self):
        for limit in ("0", "-1", "abc"):
            self.assertEqual(self.router.resolve("POST", "/words/top/" + limit),
                             (top, {"limit": limit}))

    def test_unknown_path_and_segment_boundaries(self):
        for path in ("/missing", "/words/top", "/words/top/", "/words/top/2/more",
                     "/health/", "/Health", "health"):
            with self.subTest(path=path), self.assertRaises(HTTPError) as error:
                self.router.resolve("GET", path)
            self.assertEqual(error.exception.status, 404)

    def test_wrong_method(self):
        with self.assertRaises(HTTPError) as error:
            self.router.resolve("GET", "/words/top/2")
        self.assertEqual(error.exception.status, 405)
        self.assertEqual(error.exception.headers, {"Allow": "POST"})

    def test_two_methods_and_allow(self):
        self.router.route("GET", "/words/top/<count>")(health)
        path = "/words/top/3"
        self.assertEqual(self.router.resolve("GET", path), (health, {"count": "3"}))
        self.assertEqual(self.router.resolve("POST", path), (top, {"limit": "3"}))
        with self.assertRaises(HTTPError) as error:
            self.router.resolve("PUT", path)
        self.assertEqual(error.exception.headers, {"Allow": "GET, POST"})

    def test_static_wins_in_both_registration_orders(self):
        routes = [("/items/<id>", top), ("/items/new", health)]
        for order in (routes, routes[::-1]):
            router = PathRouter()
            for path, handler in order:
                router.route("GET", path)(handler)
            self.assertEqual(router.resolve("GET", "/items/new"), (health, {}))

    def test_allow_belongs_to_selected_path(self):
        self.router.route("GET", "/words/top/all")(health)
        with self.assertRaises(HTTPError) as error:
            self.router.resolve("POST", "/words/top/all")
        self.assertEqual(error.exception.headers, {"Allow": "GET"})

    def test_duplicate_does_not_overwrite_handler(self):
        for path in ("/words/top/<limit>", "/words/top/<n>"):
            with self.assertRaises(ValueError):
                self.router.route("post", path)(health)
        self.assertIs(self.router.resolve("POST", "/words/top/2")[0], top)

    def test_bad_templates(self):
        for path in ("relative", "/<>", "/<x", "/<1>", "/a<x>", "/<x>/<x>", "/a?q"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                self.router.route("GET", path)(health)

    def test_instances_are_independent(self):
        with self.assertRaises(HTTPError):
            PathRouter().resolve("GET", "/health")

    def test_params_are_independent(self):
        _, first = self.router.resolve("POST", "/words/top/2")
        first.clear()
        self.assertEqual(self.router.resolve("POST", "/words/top/2")[1], {"limit": "2"})

    def test_root(self):
        self.router.route("GET", "/")(health)
        self.assertEqual(self.router.resolve("GET", "/"), (health, {}))

    def test_decode_after_splitting(self):
        self.router.route("GET", "/<a>/<b>")(top)
        self.assertEqual(self.router.resolve("GET", "/%D0%BA/a%2Fb")[1],
                         {"a": "к", "b": "a/b"})
