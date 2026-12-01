"""Error model: RFC 9457 problem+json with stable error codes (see docs/api/openapi.yaml)."""

from enum import StrEnum

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

PROBLEM_MEDIA_TYPE = "application/problem+json"


class ErrorCode(StrEnum):
    """Stable machine-readable error codes. Mirrors ProblemDetails.error_code in the contract."""

    AUTHENTICATION_FAILED = "AUTHENTICATION_FAILED"
    TOKEN_EXPIRED = "TOKEN_EXPIRED"  # noqa: S105
    PERMISSION_DENIED = "PERMISSION_DENIED"
    RESOURCE_NOT_FOUND = "RESOURCE_NOT_FOUND"
    METHOD_NOT_ALLOWED = "METHOD_NOT_ALLOWED"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    FILE_TOO_LARGE = "FILE_TOO_LARGE"
    REQUEST_TOO_LARGE = "REQUEST_TOO_LARGE"
    UNSUPPORTED_FILE_TYPE = "UNSUPPORTED_FILE_TYPE"
    DATASET_STATE_CONFLICT = "DATASET_STATE_CONFLICT"
    JOB_ALREADY_ACTIVE = "JOB_ALREADY_ACTIVE"
    RATE_LIMITED = "RATE_LIMITED"
    QUERY_LIMIT_EXCEEDED = "QUERY_LIMIT_EXCEEDED"
    SERVICE_UNAVAILABLE = "SERVICE_UNAVAILABLE"
    INTERNAL_ERROR = "INTERNAL_ERROR"


class ApplicationError(Exception):
    """Raised by services; translated into a problem+json response."""

    def __init__(
        self,
        status_code: int,
        error_code: ErrorCode,
        title: str,
        detail: str | None = None,
        headers: dict[str, str] | None = None,
        invalid_fields: list[dict[str, str]] | None = None,
    ) -> None:
        super().__init__(title)
        self.status_code = status_code
        self.error_code = error_code
        self.title = title
        self.detail = detail
        self.headers = headers
        self.invalid_fields = invalid_fields


_DEFAULT_CODE_BY_STATUS = {
    400: ErrorCode.VALIDATION_FAILED,
    401: ErrorCode.AUTHENTICATION_FAILED,
    403: ErrorCode.PERMISSION_DENIED,
    404: ErrorCode.RESOURCE_NOT_FOUND,
    405: ErrorCode.METHOD_NOT_ALLOWED,
    422: ErrorCode.VALIDATION_FAILED,
    429: ErrorCode.RATE_LIMITED,
    503: ErrorCode.SERVICE_UNAVAILABLE,
}


def build_problem_response(
    status_code: int,
    error_code: ErrorCode,
    title: str,
    detail: str | None = None,
    invalid_fields: list[dict[str, str]] | None = None,
    headers: dict[str, str] | None = None,
) -> JSONResponse:
    """Build a problem+json response. Never include stack traces or internals."""
    body: dict[str, object] = {
        "type": f"https://q-scope.local/problems/{error_code.value.lower()}",
        "title": title,
        "status": status_code,
        "error_code": error_code.value,
    }
    if detail:
        body["detail"] = detail
    if invalid_fields:
        body["invalid_fields"] = invalid_fields
    return JSONResponse(
        status_code=status_code,
        content=body,
        media_type=PROBLEM_MEDIA_TYPE,
        headers=headers,
    )


def register_exception_handlers(application: FastAPI) -> None:
    """Attach handlers so every error leaves the API in the contract's problem format."""

    @application.exception_handler(ApplicationError)
    async def handle_application_error(_: Request, error: ApplicationError) -> JSONResponse:
        return build_problem_response(
            error.status_code,
            error.error_code,
            error.title,
            error.detail,
            invalid_fields=error.invalid_fields,
            headers=error.headers,
        )

    @application.exception_handler(StarletteHTTPException)
    async def handle_http_error(_: Request, error: StarletteHTTPException) -> JSONResponse:
        code = _DEFAULT_CODE_BY_STATUS.get(error.status_code, ErrorCode.INTERNAL_ERROR)
        return build_problem_response(
            error.status_code, code, str(error.detail), headers=dict(error.headers or {})
        )

    @application.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
        invalid_fields = [
            {"field_name": ".".join(str(part) for part in item["loc"]), "message": item["msg"]}
            for item in error.errors()
        ]
        return build_problem_response(
            422,
            ErrorCode.VALIDATION_FAILED,
            "Request validation failed",
            invalid_fields=invalid_fields,
        )
