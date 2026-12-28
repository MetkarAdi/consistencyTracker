"""Request correlation, JSON error responses and operational logs."""
import json
import logging
from contextvars import ContextVar
from datetime import datetime, timezone
from uuid import UUID, uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException

request_id = ContextVar("request_id", default=None)
log = logging.getLogger("app.requests")


class JsonLogFormatter(logging.Formatter):
    def format(self, record):
        entry = {"time": datetime.now(timezone.utc).isoformat(), "level": record.levelname,
                 "logger": record.name, "message": record.getMessage(), "request_id": request_id.get()}
        if record.exc_info:
            entry["traceback"] = self.formatException(record.exc_info)
        for key in ("endpoint", "status", "provider", "model", "job_id"):
            if hasattr(record, key):
                entry[key] = getattr(record, key)
        return json.dumps(entry, default=str)


def configure_logging():
    logger = logging.getLogger("app")
    if any(getattr(h, "consistency_json", False) for h in logger.handlers):
        return
    handler = logging.StreamHandler()
    handler.consistency_json = True
    handler.setFormatter(JsonLogFormatter())
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False


def error_response(status, detail, code):
    return JSONResponse(status_code=status, content={"detail": detail, "error": {
        "code": code, "message": detail, "request_id": request_id.get()}})


def install_error_handling(app: FastAPI):
    @app.middleware("http")
    async def correlate(request: Request, call_next):
        try:
            correlation = str(UUID(request.headers.get("x-request-id", "")))
        except ValueError:
            correlation = str(uuid4())
        token = request_id.set(correlation)
        try:
            try:
                response = await call_next(request)
            except SQLAlchemyError:
                log.exception("Database request failed", extra={"endpoint": request.url.path, "status": 503})
                response = error_response(503, "The database is temporarily unavailable. Please try again.", "database_unavailable")
            except Exception:
                log.exception("Unhandled request failure", extra={"endpoint": request.url.path, "status": 500})
                response = error_response(500, "The server could not complete the request. Please try again.", "internal_error")
            if response.status_code >= 400:
                log.warning("Request failed", extra={"endpoint": request.url.path, "status": response.status_code})
            response.headers["X-Request-ID"] = correlation
            return response
        finally:
            request_id.reset(token)

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        detail = exc.detail if isinstance(exc.detail, str) else "The request could not be completed."
        code = "ai_unavailable" if exc.status_code == 503 and detail.startswith("AI is unavailable") else "http_error"
        if exc.status_code >= 500 and code != "ai_unavailable":
            detail = "The server could not complete the request. Please try again."
        response = error_response(exc.status_code, detail, code)
        if exc.headers:
            response.headers.update(exc.headers)
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        return error_response(422, "Check the supplied fields and try again.", "validation_error")
