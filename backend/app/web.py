"""Tiny routing layer on Starlette: auth, role checks, CSRF header, uniform JSON errors."""
import inspect
import logging

from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

from . import db
from .security import read_token

log = logging.getLogger("medimaging")
ROUTES: list[Route] = []


class ApiError(Exception):
    def __init__(self, status: int, msg: str):
        self.status, self.msg = status, msg


def client_ip(request) -> str:
    return request.client.host if request.client else "?"


def audit(request, user, action, entity=None, entity_id=None):
    db.run("INSERT INTO audit_logs(actor_id,action,entity,entity_id,ip,created_at) VALUES(?,?,?,?,?,?)",
           (user["id"] if user else None, action, entity, str(entity_id) if entity_id is not None else None,
            client_ip(request) if request else None, db.now()))


def auth_user(request):
    tok = request.cookies.get("session")
    data = read_token(tok) if tok else None
    if not data:
        return None
    u = db.one("SELECT id,email,role,is_active FROM users WHERE id=?", (int(data["sub"]),))
    return u if u and u["is_active"] else None


def route(path, methods=("GET",), roles=None, public=False):
    def deco(fn):
        async def endpoint(request):
            try:
                user = None
                if not public:
                    user = auth_user(request)
                    if not user:
                        raise ApiError(401, "Authentication required.")
                    if roles and user["role"] not in roles:
                        raise ApiError(403, "Not permitted for your role.")
                if request.method not in ("GET", "HEAD", "OPTIONS") and request.headers.get("x-requested-with") != "medimaging":
                    raise ApiError(403, "Missing request header.")
                if inspect.iscoroutinefunction(fn):
                    res = await fn(request, user)
                else:
                    res = await run_in_threadpool(fn, request, user)
                return res if isinstance(res, Response) else JSONResponse(res)
            except ApiError as e:
                return JSONResponse({"error": e.msg}, status_code=e.status)
            except Exception:
                log.exception("Unhandled error on %s", request.url.path)
                return JSONResponse({"error": "Internal server error."}, status_code=500)

        ROUTES.append(Route(path, endpoint, methods=list(methods)))
        return fn
    return deco


def jbody(request_json):
    if not isinstance(request_json, dict):
        raise ApiError(400, "Invalid JSON body.")
    return request_json


async def read_json(request):
    try:
        return jbody(await request.json())
    except ApiError:
        raise
    except Exception:
        raise ApiError(400, "Invalid JSON body.")


def clean(v, maxlen=2000):
    if v is None:
        return None
    v = str(v).strip()
    return v[:maxlen] if v else None


def page_args(request, default=10, maxn=50):
    try:
        page = max(1, int(request.query_params.get("page", 1)))
        size = min(maxn, max(1, int(request.query_params.get("page_size", default))))
    except ValueError:
        raise ApiError(400, "Invalid pagination.")
    return page, size
