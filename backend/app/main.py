
"""ASGI application: JSON API under /api, static single-page frontend everywhere else."""
import logging
from pathlib import Path
from contextlib import asynccontextmanager

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.responses import FileResponse, JSONResponse, Response
from starlette.routing import Route

from . import db, routes_auth, routes_cases, routes_doctor, routes_hospital, routes_nearby, routes_history, routes_device  # noqa: F401  (registers routes)
from .web import ROUTES

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
logging.basicConfig(level=logging.INFO)

# The map (MapLibre from unpkg + free OpenFreeMap tiles) is the only third-party code/data the browser loads.
# The search services (Nominatim, Overpass) are called by the server, so the browser needs no access to them.
CSP = ("default-src 'self'; "
       "img-src 'self' data: blob: https://tiles.openfreemap.org; "
       "style-src 'self' 'unsafe-inline' https://unpkg.com; "
       "script-src 'self' https://unpkg.com; "
       "worker-src blob:; "
       "font-src 'self' data: https://tiles.openfreemap.org; "
       "connect-src 'self' https://tiles.openfreemap.org; "
       "object-src 'self'; frame-src 'self'; base-uri 'self'; form-action 'self'; frame-ancestors 'self'")


class SecurityHeaders:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)

        async def wrapped(msg):
            if msg["type"] == "http.response.start":
                h = msg.setdefault("headers", [])
                for k, v in (("content-security-policy", CSP), ("x-content-type-options", "nosniff"),
                             ("referrer-policy", "strict-origin-when-cross-origin"), ("x-frame-options", "SAMEORIGIN")):
                    if not any(x[0].lower() == k.encode() for x in h):
                        h.append((k.encode(), v.encode()))
            await send(msg)

        await self.app(scope, receive, wrapped)


async def spa(request):
    rel = request.path_params.get("path", "")
    p = (FRONTEND / rel).resolve()
    if rel and FRONTEND.resolve() in p.parents and p.is_file():
        return FileResponse(p, headers={"Cache-Control": "no-cache"})
    return FileResponse(FRONTEND / "index.html", headers={"Cache-Control": "no-cache"})


async def api_404(request):
    return JSONResponse({"error": "Not found."}, status_code=404)


@asynccontextmanager
async def lifespan(app):
    try:
        yield
    finally:
        db.shutdown()


def create_app():
    db.init()
    routes = list(ROUTES) + [
        Route("/api/{rest:path}", api_404),
        Route("/{path:path}", spa),
        Route("/", spa),
    ]
    return Starlette(
        routes=routes,
        middleware=[Middleware(SecurityHeaders)],
        lifespan=lifespan,
    )


app = create_app()
