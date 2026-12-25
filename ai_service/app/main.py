"""Standalone inference service (Starlette/uvicorn). Backend talks to it over HTTP only."""
import hmac

from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from starlette.routing import Route

from common.settings import AI_TOKEN

from .models.base import registry
from .pipeline import analyze


def _authorized(request) -> bool:
    return hmac.compare_digest(request.headers.get("x-internal-token", ""), AI_TOKEN)


async def health(request):
    return JSONResponse({
        "status": "ok",
        "models": {
            "diagnosis": None if registry.diagnosis is None else {"name": registry.diagnosis.name, "version": registry.diagnosis.version},
            "urgency": None if registry.urgency is None else {"name": registry.urgency.name, "version": registry.urgency.version},
        },
    })


async def run(request):
    if not _authorized(request):
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    try:
        body = await request.json()
        result = await run_in_threadpool(analyze, str(body["case_id"]), body.get("files", []), body.get("case_context"))
    except Exception as exc:
        return JSONResponse({"error": f"analysis failed: {exc}"}, status_code=500)
    return JSONResponse(result.model_dump(mode="json"))


app = Starlette(routes=[Route("/v1/health", health), Route("/v1/analyze", run, methods=["POST"])])
