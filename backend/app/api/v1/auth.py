"""POST /api/v1/auth/login and GET /api/v1/auth/me"""

from typing import Annotated, Literal, cast

from fastapi import APIRouter, Depends

from app.api.dependencies import (
    CurrentUser,
    get_authentication_service,
    get_client_ip_address,
)
from app.schemas.auth import LoginRequest, LoginResponse, UserResponse
from app.services.authentication_service import AuthenticationService

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=LoginResponse, operation_id="login")
def login(
    login_request: LoginRequest,
    authentication_service: Annotated[AuthenticationService, Depends(get_authentication_service)],
    client_ip_address: Annotated[str | None, Depends(get_client_ip_address)],
) -> LoginResponse:
    """Exchange email and password for a short-lived access token."""
    result = authentication_service.login(
        email=login_request.email,
        password=login_request.password.get_secret_value(),
        ip_address=client_ip_address,
    )
    return LoginResponse(
        access_token=result.access_token, expires_in_seconds=result.expires_in_seconds
    )


@router.get("/me", response_model=UserResponse, operation_id="get_current_user")
def read_current_user(current_user: CurrentUser) -> UserResponse:
    """The authenticated user, with the role as currently stored in the database."""
    return UserResponse(
        user_id=current_user.user_id,
        email=current_user.email,
        role=cast(Literal["admin", "researcher", "viewer"], current_user.role),
    )
