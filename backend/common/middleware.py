"""Adds standard HTTP security headers (CSP, X-Frame-Options, nosniff) to every response."""

DOCS_CSP = (
    "default-src 'self' https://unpkg.com; "
    "style-src 'self' 'unsafe-inline' https://unpkg.com; "
    "script-src 'self' 'unsafe-inline' https://unpkg.com; "
    "img-src 'self' data: https:;"
)
DEFAULT_CSP = "default-src 'self'; frame-ancestors 'none';"


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault("X-Content-Type-Options", "nosniff")
        response.setdefault("X-Frame-Options", "DENY")
        response.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        response.setdefault("Content-Security-Policy", DOCS_CSP if request.path.startswith("/api/v1/docs") else DEFAULT_CSP)
        return response
