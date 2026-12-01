import hmac
from urllib.parse import urlparse

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}

# Public, session-less endpoints that are submitted by a native HTML form
# (the browser cannot attach a custom header to those). They do not use the
# logged-in session, so there is no authenticated action to forge. They are
# still protected by the same-origin check below.
HEADER_TOKEN_EXEMPT_PATHS = {"/submit-application"}


def _same_origin(request) -> bool:
    """Reject cross-site browser requests using Origin (or Referer) when present."""
    source = request.headers.get("origin") or request.headers.get("referer")
    if not source:
        return True  # non-browser clients (curl, server-to-server) send neither
    host = urlparse(source).netloc.lower()
    return host == request.headers.get("host", "").lower()


class CSRFMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        if request.method in SAFE_METHODS:
            return await call_next(request)

        # Defence in depth: a browser request coming from another site is refused.
        if not _same_origin(request):
            return JSONResponse(
                {"detail": "CSRF check failed: cross-site request blocked"},
                status_code=403,
            )

        if request.url.path in HEADER_TOKEN_EXEMPT_PATHS:
            return await call_next(request)

        # SessionMiddleware must run before this middleware.
        session = request.scope.get("session")
        if session is None:
            return JSONResponse({"detail": "Session unavailable"}, status_code=500)

        expected_token = session.get("csrf_token")
        supplied_token = request.headers.get("X-CSRF-Token")

        if (
            not expected_token
            or not supplied_token
            or not hmac.compare_digest(str(expected_token), str(supplied_token))
        ):
            return JSONResponse(
                {"detail": "CSRF token missing or invalid"},
                status_code=403,
            )

        return await call_next(request)