import json
import math
from urllib.parse import parse_qs
from .contracts import HTTPError, Request, Response


def _reject_constant(value: str) -> object:
    raise ValueError(f"Invalid JSON constant: {value}")


def _finite_float(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("JSON number exceeds the finite float range")
    return number


class JSONCodec:

    def make_request(
        self, method: str, path: str, params: dict[str, str], body: bytes,
        query_string: str = "",
    ) -> Request:
        data = None
        if body:
            try:
                data = json.loads(
                    body.decode("utf-8"),
                    parse_constant=_reject_constant,
                    parse_float=_finite_float,
                )
            except (UnicodeDecodeError, ValueError, RecursionError) as error:
                raise HTTPError(400, "Invalid JSON") from error
        # A handler may change its parameters without changing router state.
        return Request(
            method, path, dict(params), data,
            query=parse_qs(query_string, keep_blank_values=True),
        )

    def encode(self, response: Response) -> bytes:
        """Encode only data; the transport sends status and headers separately."""
        return json.dumps(
            response.data,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        ).encode("utf-8")
