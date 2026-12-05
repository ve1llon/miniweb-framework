from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol


@dataclass
class Request:
    method: str
    path: str
    params: dict[str, str]
    json: object
    query: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class Response:
    data: object
    status: int = 200
    headers: dict[str, str] = field(default_factory=dict)


class HTMLResponse:
    def __init__(self, html: str, status: int = 200, headers: dict[str, str] | None = None):
        self.body = html.encode("utf-8")
        self.status = status
        self.headers = dict(headers or {})


class HTTPError(Exception):
    def __init__(self, status: int, message: str, headers: dict[str, str] | None = None):
        super().__init__(message)
        self.status = status
        self.headers = headers or {}


Handler = Callable[[Request], Response | HTMLResponse]


class Router(Protocol):
    def route(self, method: str, pattern: str) -> Callable[[Handler], Handler]: ...

    def resolve(self, method: str, path: str) -> tuple[Handler, dict[str, str]]: ...


class MessageCodec(Protocol):
    def make_request(
        self, method: str, path: str, params: dict[str, str], body: bytes,
        query_string: str = "",
    ) -> Request: ...

    def encode(self, response: Response) -> bytes: ...
