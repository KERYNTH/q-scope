"""Reject oversized request bodies before they are buffered.

A plain ASGI middleware (not BaseHTTPMiddleware) so it can count bytes as they arrive:
- A declared Content-Length above the limit is refused immediately.
- A body that is streamed or lies about its length is cut off as soon as it exceeds the limit.
"""

import re
from collections.abc import Awaitable, Callable, MutableMapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.core.errors import ErrorCode, build_problem_response

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]


@dataclass(frozen=True)
class BodyLimitRule:
    """A size limit for every request whose path matches `path_pattern`."""

    path_pattern: re.Pattern[str]
    maximum_bytes: int
    error_code: ErrorCode


class RequestBodyTooLargeError(Exception):
    """Raised inside the receive channel when a body exceeds its limit."""


class RequestBodyLimitMiddleware:
    def __init__(
        self,
        app: ASGIApp,
        *,
        rules: Sequence[BodyLimitRule],
        default_limit_bytes: int,
    ) -> None:
        self._app = app
        self._rules = list(rules)
        self._default_rule = BodyLimitRule(
            re.compile(r".*"), default_limit_bytes, ErrorCode.REQUEST_TOO_LARGE
        )

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        rule = self._rule_for(scope["path"])
        declared_length = _declared_content_length(scope)
        if declared_length is not None and declared_length > rule.maximum_bytes:
            await self._respond_too_large(rule, scope, receive, send)
            return

        received_bytes = 0
        response_started = False

        async def limited_receive() -> Message:
            nonlocal received_bytes
            message = await receive()
            if message["type"] == "http.request":
                received_bytes += len(message.get("body", b""))
                if received_bytes > rule.maximum_bytes:
                    raise RequestBodyTooLargeError
            return message

        async def tracking_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self._app(scope, limited_receive, tracking_send)
        except RequestBodyTooLargeError:
            if not response_started:
                await self._respond_too_large(rule, scope, receive, send)

    def _rule_for(self, path: str) -> BodyLimitRule:
        for rule in self._rules:
            if rule.path_pattern.fullmatch(path):
                return rule
        return self._default_rule

    @staticmethod
    async def _respond_too_large(
        rule: BodyLimitRule, scope: Scope, receive: Receive, send: Send
    ) -> None:
        response = build_problem_response(
            413,
            rule.error_code,
            "Request body too large",
            detail=f"The maximum size for this request is {rule.maximum_bytes} bytes.",
        )
        await response(scope, receive, send)


def _declared_content_length(scope: Scope) -> int | None:
    for name, value in scope.get("headers", []):
        if name == b"content-length":
            try:
                return int(value)
            except ValueError:
                return None
    return None
