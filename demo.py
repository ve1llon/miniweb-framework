import argparse
import re
from collections import Counter
from miniweb import Application, HTTPError, JSONCodec, MessageCodec, PathRouter, Request, Response, Router


def create_app(router: Router | None = None, codec: MessageCodec | None = None) -> Application:
    app = Application(
        router=PathRouter() if router is None else router,
        codec=JSONCodec() if codec is None else codec,
    )

    @app.route("GET", "/health")
    def health(request: Request) -> Response:
        return Response({"status": "ok"})

    @app.route("POST", "/words/top/<limit>")
    def top_words(request: Request) -> Response:
        try:
            limit = int(request.params["limit"])
            if limit < 1:
                raise ValueError
        except ValueError as error:
            raise HTTPError(400, "limit must be a positive integer") from error

        if not isinstance(request.json, dict) or not isinstance(request.json.get("text"), str):
            raise HTTPError(400, "text must be a string")
        words = re.findall(r"[^\W_]+", request.json["text"].casefold())
        counts = Counter(words)
        return Response({"words": counts.most_common(min(limit, len(counts)))})

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    create_app().run(args.host, args.port)
