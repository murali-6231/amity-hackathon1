"""Centralized exception hierarchy and user-safe error formatting for CASEWEAVE v2."""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


class CaseweaveError(Exception):
    status_code: int = 400
    error_code: str = "CASEWEAVE_ERROR"

    def __init__(self, message: str, detail: str | None = None, status_code: int | None = None):
        super().__init__(message)
        self.message = message
        self.detail = detail
        if status_code is not None:
            self.status_code = status_code


class NotFoundError(CaseweaveError):
    status_code = 404
    error_code = "NOT_FOUND"


class AuthenticationError(CaseweaveError):
    status_code = 401
    error_code = "AUTHENTICATION_REQUIRED"


class ValidationError(CaseweaveError):
    status_code = 422
    error_code = "VALIDATION_ERROR"


class ResourceLimitError(CaseweaveError):
    status_code = 413
    error_code = "RESOURCE_LIMIT_EXCEEDED"


class VaultIntegrityError(CaseweaveError):
    status_code = 409
    error_code = "VAULT_INTEGRITY_ERROR"


class ConflictError(CaseweaveError):
    status_code = 409
    error_code = "CONFLICT"


class ArchiveSecurityError(CaseweaveError):
    status_code = 400
    error_code = "ARCHIVE_SECURITY_BLOCK"


def sanitize_error_message(exc: Exception) -> str:
    if isinstance(exc, CaseweaveError):
        return exc.message
    msg = str(exc).strip()
    if not msg:
        return f"Unexpected {type(exc).__name__} occurred during processing."
    return msg.splitlines()[0][:300]


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(CaseweaveError)
    async def _cw_handler(_request: Request, exc: CaseweaveError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={"error": exc.error_code, "message": exc.message, "detail": exc.detail},
        )

    @app.exception_handler(RequestValidationError)
    async def _val_handler(_request: Request, exc: RequestValidationError) -> JSONResponse:
        issues = [
            f"{'.'.join(str(p) for p in err.get('loc', []))}: {err.get('msg', 'Invalid input')}"
            for err in exc.errors()[:5]
        ]
        return JSONResponse(
            status_code=422,
            content={
                "error": "REQUEST_VALIDATION_ERROR",
                "message": "Please check the fields entered and try again.",
                "detail": "; ".join(issues),
            },
        )

    @app.exception_handler(Exception)
    async def _unhandled(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content={
                "error": "INTERNAL_SERVER_ERROR",
                "message": "An unexpected processing issue occurred. Original evidence remains intact.",
                "detail": sanitize_error_message(exc),
            },
        )
