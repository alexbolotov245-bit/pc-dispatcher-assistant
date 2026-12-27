"""Request correlation without logging message bodies or personal data."""
from contextvars import ContextVar
from uuid import UUID, uuid4
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

request_id = ContextVar("request_id", default="")


def correlation_id():
    return request_id.get() or str(uuid4())


def install_trace(app):
    @app.middleware("http")
    async def trace(req: Request, call_next):
        try:
            value = str(UUID(req.headers.get("X-Request-ID", "")))
        except ValueError:
            value = str(uuid4())
        token = request_id.set(value)
        try:
            response = await call_next(req)
            response.headers["X-Request-ID"] = value
            return response
        finally:
            request_id.reset(token)

    @app.exception_handler(HTTPException)
    async def http_error(req, exc):
        detail = exc.detail if isinstance(exc.detail, str) else "Request failed"
        code = {400:"invalid_request", 401:"unauthorized", 403:"forbidden",
                409:"conflict", 503:"dependency_unavailable"}.get(exc.status_code, "http_error")
        return JSONResponse(status_code=exc.status_code, content={
            "detail": detail, "error": {"code": code, "message": detail,
            "retryable": exc.status_code == 503, "request_id": correlation_id()}})
