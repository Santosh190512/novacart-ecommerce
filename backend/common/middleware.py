"""
Security Headers Middleware (Phase 26 — Web Security).

Attaches defense-in-depth HTTP security headers to every response:
- X-Content-Type-Options: nosniff (prevents MIME-sniffing XSS)
- X-Frame-Options: DENY (prevents Clickjacking)
- Referrer-Policy: strict-origin-when-cross-origin
- Permissions-Policy: disables unused browser sensors
- Content-Security-Policy: strict default-src 'self' for APIs (relaxed only for Swagger UI docs)
"""


class SecurityHeadersMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault("X-Content-Type-Options", "nosniff")
        response.setdefault("X-Frame-Options", "DENY")
        response.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")

        if request.path.startswith("/api/v1/docs"):
            response.setdefault(
                "Content-Security-Policy",
                "default-src 'self' https://unpkg.com; style-src 'self' 'unsafe-inline' https://unpkg.com; "
                "script-src 'self' 'unsafe-inline' https://unpkg.com; img-src 'self' data: https:;",
            )
        else:
            response.setdefault("Content-Security-Policy", "default-src 'self'; frame-ancestors 'none';")
        return response
