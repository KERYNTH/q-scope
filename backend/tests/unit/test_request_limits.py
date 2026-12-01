import re
from collections.abc import Iterator

from fastapi.testclient import TestClient
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

from app.core.errors import ErrorCode
from app.core.request_limits import BodyLimitRule, RequestBodyLimitMiddleware

DEFAULT_LIMIT = 100
UPLOAD_LIMIT = 1000


def build_client() -> tuple[TestClient, list[int]]:
    handled_sizes: list[int] = []

    async def echo_size(request: Request) -> JSONResponse:
        body = await request.body()
        handled_sizes.append(len(body))
        return JSONResponse({"size": len(body)})

    application = Starlette(
        routes=[
            Route("/anything", echo_size, methods=["POST"]),
            Route("/upload", echo_size, methods=["POST"]),
        ]
    )
    application.add_middleware(
        RequestBodyLimitMiddleware,
        rules=[BodyLimitRule(re.compile(r"/upload"), UPLOAD_LIMIT, ErrorCode.FILE_TOO_LARGE)],
        default_limit_bytes=DEFAULT_LIMIT,
    )
    return TestClient(application), handled_sizes


def chunked(total_bytes: int) -> Iterator[bytes]:
    """A body with no Content-Length (sent chunked), like a client that streams."""
    for _ in range(total_bytes // 10):
        yield b"x" * 10


def test_body_within_the_limit_is_passed_through() -> None:
    client, handled = build_client()
    response = client.post("/anything", content=b"x" * DEFAULT_LIMIT)
    assert response.status_code == 200 and handled == [DEFAULT_LIMIT]


def test_declared_length_over_the_limit_is_refused_before_the_handler_runs() -> None:
    client, handled = build_client()
    response = client.post("/anything", content=b"x" * (DEFAULT_LIMIT + 1))
    assert response.status_code == 413
    assert response.headers["content-type"].startswith("application/problem+json")
    assert response.json()["error_code"] == "REQUEST_TOO_LARGE"
    assert handled == []


def test_streamed_body_without_content_length_is_cut_off_when_it_exceeds_the_limit() -> None:
    client, handled = build_client()
    response = client.post("/anything", content=chunked(500))
    assert response.status_code == 413
    assert handled == []


def test_a_false_content_length_cannot_smuggle_a_larger_body() -> None:
    client, handled = build_client()
    response = client.post("/anything", content=b"x" * 500, headers={"content-length": "10"})
    # The server/client stack may reject the mismatch itself; if the app is reached, the
    # middleware must still cut the body off. Either way the handler must not see 500 bytes.
    assert 500 not in handled
    assert response.status_code in {400, 413}


def test_rule_for_a_path_overrides_the_default_limit_and_uses_its_error_code() -> None:
    client, handled = build_client()
    assert client.post("/upload", content=b"x" * 900).status_code == 200
    too_big = client.post("/upload", content=b"x" * 1001)
    assert too_big.status_code == 413
    assert too_big.json()["error_code"] == "FILE_TOO_LARGE"
    assert handled == [900]


def test_limits_do_not_apply_to_bodyless_requests() -> None:
    client, handled = build_client()
    assert client.post("/anything").status_code == 200 and handled == [0]
