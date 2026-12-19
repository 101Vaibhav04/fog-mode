"""Local dev server: serves the web UI and forwards /api/* to the Lambda-shaped API handler.

    python -m fogmode.devserver            # http://127.0.0.1:8000
    uvicorn fogmode.devserver:app --reload

Needs the dev extras (fastapi, uvicorn). Not used in the cloud deployment.
"""

from __future__ import annotations

import logging
import mimetypes
import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.staticfiles import StaticFiles

from .config import get_services
from .handlers import api, feed_poller
from .models import State
from .timeutil import now_ist

ROOT = Path(__file__).resolve().parents[2]
WEB_DIR = Path(os.environ.get("FOGMODE_WEB_DIR", ROOT / "web"))
os.environ.setdefault("FOGMODE_DATA_FILE", str(ROOT / ".fogmode" / "local-db.json"))
TICK_SECONDS = float(os.environ.get("FOGMODE_TICK_SECONDS", "60"))

# Pin the types the browser checks strictly (on Windows the registry can map .js to text/plain,
# and then the service worker is refused).
mimetypes.add_type("application/manifest+json", ".webmanifest")
mimetypes.add_type("text/javascript", ".js")
mimetypes.add_type("text/css", ".css")
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("font/woff2", ".woff2")

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("fogmode.devserver")


def _ticker(stop: threading.Event) -> None:
    """Local stand-in for the scheduler service: emit TripCheckDue for live trips every tick."""
    svc = get_services()
    while not stop.wait(TICK_SECONDS):
        try:
            polled = feed_poller.handler()
            if polled.get("polled"):
                log.info("RailRadar: %d request(s), %s left this month", polled["polled"], polled.get("remaining"))
            n = svc.scheduler.tick(now_ist())
            if n:
                log.info("scheduler tick: checked %d live trip(s)", n)
        except Exception:
            log.exception("scheduler tick failed")


@asynccontextmanager
async def lifespan(app: FastAPI):
    svc = get_services()
    # Schedules live in memory locally: re-register unfinished live trips after a restart.
    for trip in svc.repo.list_trips("live"):
        if trip.state not in State.TERMINAL:
            from datetime import timedelta

            svc.scheduler.schedule_trip_checks(trip.trip_id, trip.leg2.sched_dep + timedelta(minutes=30))
    stop = threading.Event()
    thread = threading.Thread(target=_ticker, args=(stop,), daemon=True, name="fogmode-ticker")
    thread.start()
    log.info("Fog Mode dev server ready. Data file: %s", os.environ.get("FOGMODE_DATA_FILE"))
    log.info("Real train data (RailRadar): %s", "ON" if svc.railradar else "off (no RAILRADAR_API_KEY in .env)")
    yield
    stop.set()


app = FastAPI(title="Fog Mode (local)", lifespan=lifespan)


@app.api_route("/api/{path:path}", methods=["GET", "POST", "DELETE", "OPTIONS"])
async def proxy(request: Request, path: str) -> Response:
    body = (await request.body()).decode("utf-8") or None
    event = {
        "httpMethod": request.method,
        "path": f"/api/{path}",
        "queryStringParameters": dict(request.query_params) or None,
        "headers": dict(request.headers),
        "body": body,
        "isBase64Encoded": False,
    }
    result = await run_in_threadpool(api.handler, event, None)
    return Response(
        content=result["body"] if result["statusCode"] != 204 else b"",
        status_code=result["statusCode"],
        headers={k: v for k, v in result["headers"].items() if k.lower() != "content-type"},
        media_type=result["headers"].get("Content-Type", "application/json"),
    )


if WEB_DIR.exists():
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")


def main() -> None:
    import uvicorn

    uvicorn.run(
        "fogmode.devserver:app",
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8000")),
    )


if __name__ == "__main__":
    main()
