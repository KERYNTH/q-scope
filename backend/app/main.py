"""Application factory."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.core.config import get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging


def create_application() -> FastAPI:
    """Build the FastAPI app. A factory keeps tests isolated and configuration explicit."""
    settings = get_settings()
    configure_logging(settings.log_level)

    application = FastAPI(title="Q-Scope API", version="1.0.0")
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
