"""Application factory."""

import re

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.errors import ErrorCode, register_exception_handlers
from app.core.logging import configure_logging
from app.core.request_limits import BodyLimitRule, RequestBodyLimitMiddleware

# Room for the multipart envelope (boundaries, headers, other form fields) around the file bytes.
MULTIPART_ENVELOPE_BYTES = 1024 * 1024
UPLOAD_PATH_PATTERN = re.compile(r"/api/v1/datasets/[^/]+/upload")


def create_application() -> FastAPI:
    """Build the FastAPI app. A factory keeps tests isolated and configuration explicit."""
    settings = get_settings()
    configure_logging(settings.log_level)

    application = FastAPI(title="Q-Scope API", version="1.0.0")
    # Added before CORS so CORS wraps it and 413 responses still carry CORS headers.
    application.add_middleware(
        RequestBodyLimitMiddleware,
        rules=[
            BodyLimitRule(
                UPLOAD_PATH_PATTERN,
                settings.max_upload_bytes + MULTIPART_ENVELOPE_BYTES,
                ErrorCode.FILE_TOO_LARGE,
            )
        ],
        default_limit_bytes=settings.max_json_request_bytes,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.allowed_frontend_origin],
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Authorization", "Content-Type"],
    )
    register_exception_handlers(application)
    application.include_router(api_v1_router)
    return application


app = create_application()
