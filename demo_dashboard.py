import argparse
from time import sleep
from pathlib import Path
from threading import Lock
from demo import create_app
from miniweb import Application, HTMLResponse, HTTPError, Request, Response

PAGE = Path(__file__).with_name("demo_assets") / "dashboard.html"


def create_dashboard() -> Application:
    app = create_app()
    page = PAGE.read_text(encoding="utf-8")
    lock = Lock()
    active_run = None

    @app.route("GET", "/demo")
    @app.route("HEAD", "/demo")
    def dashboard(request: Request) -> HTMLResponse:
        return HTMLResponse(page)

    @app.route("GET", "/demo/slow")
    def slow(request: Request) -> Response:
        nonlocal active_run
        with lock:
            if active_run is not None:
                raise HTTPError(409, "Демонстрация уже запущена")
            active_run = request.query.get("run", [""])[0]
        try:
            sleep(5)
            return Response({"waited_seconds": 5})
        finally:
            with lock:
                active_run = None

    @app.route("GET", "/demo/state")
    def state(request: Request) -> Response:
        with lock:
            run = active_run
        return Response({"active": run is not None, "run": run}, headers={"Cache-Control": "no-store"})

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    create_dashboard().run(args.host, args.port)
