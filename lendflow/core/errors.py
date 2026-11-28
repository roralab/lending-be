"""The one error shape every API response uses.

Ported from the Java `error` package (`ApiException`, `ApiErrorBody`, `RestExceptionHandler`).
The body is always ``{ "error": { "code", "message", "fields"?, "details"? } }`` so the frontend
can switch on a stable ``code`` and show ``message`` verbatim.
"""

from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from lendflow.core.messages import MSG, msg

log = logging.getLogger(__name__)


class ApiException(Exception):
    """A deliberate, client-facing error: an HTTP status, a stable code, and a fixed message."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        fields: dict[str, str] | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.fields = fields
        self.details = details

    # --- Constructors mirroring the Java factory methods ---

    @classmethod
    def of(cls, status_code: int, code: str, message: str) -> ApiException:
        return cls(status_code, code, message)

    @classmethod
    def code_(cls, status_code: int, code: str, **placeholders: object) -> ApiException:
        """Use the message registered under the same name as the code (the usual case)."""
        return cls(status_code, code, msg(code, **placeholders))

    @classmethod
    def validation(cls, fields: dict[str, str]) -> ApiException:
        first = next(iter(fields.values()))
        return cls(422, "VALIDATION", first, fields=fields)

    @classmethod
    def conflict(cls, code: str) -> ApiException:
        return cls(409, code, msg(code))

    @classmethod
    def invalid_transition(cls, current_status: str) -> ApiException:
        return cls(
            409, "INVALID_TRANSITION", msg("INVALID_TRANSITION"), details={"status": current_status}
        )

    @classmethod
    def not_found(cls, what: str) -> ApiException:
        return cls(404, "NOT_FOUND", f"{what} not found.")

    def with_details(self, extra: dict[str, Any]) -> ApiException:
        return ApiException(
            self.status_code, self.code, self.message, fields=self.fields, details=extra
        )

    def body(self) -> dict[str, Any]:
        error: dict[str, Any] = {"code": self.code, "message": self.message}
        if self.fields is not None:
            error["fields"] = self.fields
        if self.details is not None:
            error["details"] = self.details
        return {"error": error}


def _error_body(
    code: str,
    message: str,
    fields: dict[str, str] | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    error: dict[str, Any] = {"code": code, "message": message}
    if fields is not None:
        error["fields"] = fields
    if details is not None:
        error["details"] = details
    return {"error": error}


def install_error_handlers(app: FastAPI) -> None:
    """Register handlers that turn every raised error into the shared shape."""

    @app.exception_handler(ApiException)
    async def _on_api(_: Request, exc: ApiException) -> JSONResponse:
        return JSONResponse(status_code=exc.status_code, content=exc.body())

    @app.exception_handler(RequestValidationError)
    async def _on_validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Collapse FastAPI/Pydantic errors into field -> first-message, matching the Java shape.
        fields: dict[str, str] = {}
        for err in exc.errors():
            location = [str(part) for part in err.get("loc", ()) if part not in ("body", "query")]
            key = ".".join(location) or "body"
            fields.setdefault(key, err.get("msg", "Invalid value."))
        first = next(iter(fields.values()), MSG["SERVER"])
        return JSONResponse(
            status_code=422, content=_error_body("VALIDATION", first, fields=fields)
        )

    @app.exception_handler(StarletteHTTPException)
    async def _on_http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        mapped = {
            status.HTTP_401_UNAUTHORIZED: ("UNAUTHORIZED", msg("UNAUTHORIZED")),
            status.HTTP_403_FORBIDDEN: ("FORBIDDEN", msg("FORBIDDEN")),
            status.HTTP_404_NOT_FOUND: ("NOT_FOUND", msg("NOT_FOUND")),
            status.HTTP_429_TOO_MANY_REQUESTS: ("RATE_LIMITED", "Too many requests. Slow down."),
        }.get(exc.status_code)
        if mapped is not None:
            code, message = mapped
            return JSONResponse(status_code=exc.status_code, content=_error_body(code, message))
        detail = exc.detail if isinstance(exc.detail, str) else "The request could not be read."
        return JSONResponse(status_code=exc.status_code, content=_error_body("BAD_REQUEST", detail))

    @app.exception_handler(Exception)
    async def _on_unexpected(_: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled error", exc_info=exc)
        return JSONResponse(status_code=500, content=_error_body("INTERNAL", msg("SERVER")))
