# ADR-0009: Authenticate before reading upload bodies; limit body size in middleware

**Status:** Accepted (M2c)

## Context
File upload is the largest attack surface so far. With the usual FastAPI pattern (declaring `UploadFile` as a parameter), the framework parses the entire multipart body, spooling it to memory and disk, before it runs dependencies such as authentication. An unauthenticated client could therefore force the server to receive and buffer a very large body before getting a 401. Declared sizes can also be false, and a chunked body has no declared size at all.

## Decision
1. The upload handler declares no body parameters. It takes the raw `Request`, lets the authentication and role dependencies run first, and only then calls `request.form(max_files=1, max_fields=5)`. The multipart schema is documented through `openapi_extra`, so Swagger and the generated contract still show the file picker.
2. A pure-ASGI `RequestBodyLimitMiddleware` enforces size limits before buffering: a declared Content-Length above the limit is refused at once, and the byte count of a streamed body is tracked so an oversized or falsely-declared body is cut off when it crosses the limit. The upload path gets the file limit plus a 1 MiB envelope; all other routes get a 1 MiB default.
3. The storage layer enforces the exact file limit again while streaming to disk (defence in depth).
4. Files are stored under generated names behind a `FileStorage` interface, so a cloud implementation can replace the local one without touching the service.

## Alternatives
- Reverse proxy limits only: necessary in production but not available in local development or tests; the application must protect itself.
- Declaring `UploadFile` parameters: simpler code, but buffers before authentication.
- Third-party ASGI size-limit packages: no clear advantage for ~80 lines we fully test.

## Consequences
+ Anonymous callers cannot make the server buffer large bodies. + Limits are tested at the unit and HTTP levels.
- The size check runs before authentication, so an oversized request gets 413 even without a token. This reveals nothing sensitive.
- The handler is a little more code than the framework default, and request-body parsing errors (Starlette answers 400) are translated to the contract's 422 by hand.
