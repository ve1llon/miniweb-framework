import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from .contracts import HTMLResponse, HTTPError, MessageCodec, Response, Router

LOGGER = logging.getLogger(__name__)
MAX_BODY_BYTES = 1024 * 1024


class Application:
    def __init__(self, router: Router, codec: MessageCodec):
        self.router = router
        self.codec = codec

    def route(self, method: str, pattern: str):
        return self.router.route(method, pattern)

    def make_server(self, host: str = "127.0.0.1", port: int = 8000):
        app = self

        class RequestHandler(BaseHTTPRequestHandler):
            def handle_request(self):
                app._serve(self)

            do_GET = do_POST = do_PUT = do_PATCH = do_DELETE = handle_request
            do_HEAD = do_OPTIONS = handle_request

        return ThreadingHTTPServer((host, port), RequestHandler)

    def run(self, host: str = "127.0.0.1", port: int = 8000):
        with self.make_server(host, port) as server:
            address, bound_port = server.server_address[:2]
            print(f"Serving on http://{address}:{bound_port}", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass

    @staticmethod
    def _read_body(http: BaseHTTPRequestHandler) -> bytes:
        if http.headers.get("Transfer-Encoding") is not None:
            raise HTTPError(501, "Transfer-Encoding is unsupported")
        lengths = http.headers.get_all("Content-Length", [])
        if not lengths:
            return b""
        value = lengths[0].strip()
        if len(lengths) != 1 or not value.isascii() or not value.isdecimal():
            raise HTTPError(400, "Invalid Content-Length")
        digits = value.lstrip("0") or "0"
        if len(digits) > len(str(MAX_BODY_BYTES)) or int(digits) > MAX_BODY_BYTES:
            raise HTTPError(413, "Request body is too large")
        size = int(digits)
        body = http.rfile.read(size)
        if len(body) != size:
            raise HTTPError(400, "Incomplete request body")
        return body

    def _dispatch(self, http: BaseHTTPRequestHandler) -> Response | HTMLResponse:
        path, _, query_string = http.path.partition("?")
        try:
            handler, params = self.router.resolve(http.command, path)
            request = self.codec.make_request(
                http.command, path, params, self._read_body(http),
                query_string=query_string,
            )
            return handler(request)
        except HTTPError as error:
            return Response({"error": str(error)}, error.status, error.headers)

    def _serve(self, http: BaseHTTPRequestHandler):
        content_type = "application/json; charset=utf-8"
        try:
            response = self._dispatch(http)
            if isinstance(response, HTMLResponse):
                payload = response.body
                content_type = "text/html; charset=utf-8"
            else:
                payload = self.codec.encode(response)
        except Exception:
            LOGGER.exception("Request processing failed")
            response = Response(None, 500)
            payload = b'{"error":"Internal Server Error"}'

        http.send_response(response.status)
        http.send_header("Content-Type", content_type)
        http.send_header("Content-Length", str(len(payload)))
        for key, value in response.headers.items():
            if key.lower() not in {"content-type", "content-length"}:
                http.send_header(key, value)
        http.end_headers()
        if http.command != "HEAD":
            http.wfile.write(payload)
