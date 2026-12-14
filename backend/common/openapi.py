"""
OpenAPI 3.0.3 Schema & Interactive Swagger UI Views (Phase 18 — API Design & Documentation).

Zero extra dependencies: exposes machine-readable OpenAPI JSON at `/api/v1/schema/`
and an interactive Swagger UI explorer at `/api/v1/docs/`.
"""
from django.http import HttpResponse, JsonResponse


def build_openapi_schema(base_url: str = "/api/v1") -> dict:
    """Returns the complete OpenAPI 3.0.3 specification for the NovaCart REST API."""
    return {
        "openapi": "3.0.3",
        "info": {
            "title": "NovaCart E-Commerce REST API",
            "version": "1.0.0",
            "description": (
                "SDE-1 Core Full-Stack E-Commerce API featuring JWT Auth & RBAC, "
                "Catalog Search/Pagination/Caching, Atomic Row-Locked Checkout, "
                "Multi-Gateway Payments (Card, UPI, Razorpay, Stripe), HMAC-SHA256 Webhooks, "
                "and Celery Async Tasks."
            ),
        },
        "servers": [{"url": base_url, "description": "API v1"}],
        "components": {
            "securitySchemes": {
                "BearerAuth": {
                    "type": "http",
                    "scheme": "bearer",
                    "bearerFormat": "JWT",
                }
            }
        },
        "paths": {
            "/health/": {
                "get": {
                    "tags": ["System"],
                    "summary": "Health Check (PostgreSQL + Redis + Instance Hostname)",
                    "responses": {"200": {"description": "Healthy"}, "503": {"description": "Database degraded"}},
                }
            },
            "/ops/metrics/": {
                "get": {
                    "tags": ["System"],
                    "summary": "Admin Operational Metrics (Redis hit ratio, Celery queues, Outbox & Payments)",
                    "security": [{"BearerAuth": []}],
                    "responses": {"200": {"description": "Metrics snapshot"}, "403": {"description": "Admin only"}},
                }
            },
            "/auth/register/": {
                "post": {
                    "tags": ["Authentication"],
                    "summary": "Register user + profile atomically and issue JWT tokens",
                    "responses": {"201": {"description": "Registered"}, "400": {"description": "Validation error"}},
                }
            },
            "/auth/login/": {
                "post": {
                    "tags": ["Authentication"],
                    "summary": "Authenticate via email & password and issue JWT tokens",
                    "responses": {"200": {"description": "Authenticated"}, "401": {"description": "Invalid credentials"}},
                }
            },
            "/auth/refresh/": {
                "post": {
                    "tags": ["Authentication"],
                    "summary": "Refresh JWT access token",
                    "responses": {"200": {"description": "New access token"}},
                }
            },
            "/auth/me/": {
                "get": {"tags": ["Authentication"], "summary": "Get current user profile", "security": [{"BearerAuth": []}], "responses": {"200": {"description": "Profile"}}},
                "patch": {"tags": ["Authentication"], "summary": "Update current user profile", "security": [{"BearerAuth": []}], "responses": {"200": {"description": "Updated"}}},
            },
            "/users/addresses/": {
                "get": {"tags": ["Users"], "summary": "List user addresses", "security": [{"BearerAuth": []}], "responses": {"200": {"description": "Address list"}}},
                "post": {"tags": ["Users"], "summary": "Create shipping address (row-locked default guard)", "security": [{"BearerAuth": []}], "responses": {"201": {"description": "Created"}}},
            },
            "/catalog/categories/": {
                "get": {"tags": ["Catalog"], "summary": "List categories (Redis Cache-Aside + ETag)", "responses": {"200": {"description": "Category list"}}},
                "post": {"tags": ["Catalog"], "summary": "Create category (Admin RBAC)", "security": [{"BearerAuth": []}], "responses": {"201": {"description": "Created"}}},
            },
            "/catalog/products/": {
                "get": {
                    "tags": ["Catalog"],
                    "summary": "List/Search/Filter products (Offset or ?pagination=cursor, ?search_mode=fulltext)",
                    "parameters": [
                        {"name": "q", "in": "query", "schema": {"type": "string"}},
                        {"name": "category", "in": "query", "schema": {"type": "string"}},
                        {"name": "min_price", "in": "query", "schema": {"type": "number"}},
                        {"name": "max_price", "in": "query", "schema": {"type": "number"}},
                        {"name": "in_stock", "in": "query", "schema": {"type": "boolean"}},
                        {"name": "sort", "in": "query", "schema": {"type": "string", "enum": ["newest", "oldest", "price_asc", "price_desc", "name_asc", "name_desc"]}},
                        {"name": "pagination", "in": "query", "schema": {"type": "string", "enum": ["offset", "cursor"]}},
                    ],
                    "responses": {"200": {"description": "Paginated product catalog"}},
                },
                "post": {"tags": ["Catalog"], "summary": "Create product (Admin RBAC)", "security": [{"BearerAuth": []}], "responses": {"201": {"description": "Created"}}},
            },
            "/catalog/products/{slug}/images/": {
                "post": {
                    "tags": ["Catalog"],
                    "summary": "Upload product image file (multipart/form-data, <= 5MB, Admin RBAC)",
                    "security": [{"BearerAuth": []}],
                    "parameters": [{"name": "slug", "in": "path", "required": True, "schema": {"type": "string"}}],
                    "responses": {"201": {"description": "Image uploaded"}},
                }
            },
            "/cart/": {
                "get": {"tags": ["Cart"], "summary": "Get active user/guest cart with server totals", "responses": {"200": {"description": "Active cart"}}},
            },
            "/cart/items/": {
                "post": {"tags": ["Cart"], "summary": "Add product to cart with stock validation", "responses": {"201": {"description": "Item added"}}},
            },
            "/cart/merge/": {
                "post": {"tags": ["Cart"], "summary": "Merge anonymous guest cart into authenticated user cart", "security": [{"BearerAuth": []}], "responses": {"200": {"description": "Merged"}}},
            },
            "/orders/": {
                "get": {"tags": ["Orders"], "summary": "List user orders (Admin sees all)", "security": [{"BearerAuth": []}], "responses": {"200": {"description": "Paginated orders"}}},
                "post": {
                    "tags": ["Orders"],
                    "summary": "Place order atomically (select_for_update + coupon strategy + Idempotency-Key)",
                    "security": [{"BearerAuth": []}],
                    "parameters": [{"name": "Idempotency-Key", "in": "header", "required": False, "schema": {"type": "string"}}],
                    "responses": {"201": {"description": "Order created"}, "200": {"description": "Idempotent replay"}},
                },
            },
            "/orders/{public_id}/payment-intent/": {
                "post": {
                    "tags": ["Payments"],
                    "summary": "Create gateway payment intent (mock_card, upi, razorpay, stripe)",
                    "security": [{"BearerAuth": []}],
                    "parameters": [{"name": "public_id", "in": "path", "required": True, "schema": {"type": "string", "format": "uuid"}}],
                    "responses": {"201": {"description": "Payment intent created"}},
                }
            },
            "/orders/{public_id}/pay/": {
                "post": {
                    "tags": ["Payments"],
                    "summary": "Verify payment via gateway strategy / HMAC-SHA256 signature",
                    "security": [{"BearerAuth": []}],
                    "parameters": [{"name": "public_id", "in": "path", "required": True, "schema": {"type": "string", "format": "uuid"}}],
                    "responses": {"200": {"description": "Payment verified"}, "400": {"description": "Declined or invalid signature"}},
                }
            },
            "/orders/webhooks/payment/{provider}/": {
                "post": {
                    "tags": ["Payments"],
                    "summary": "Receive signed payment gateway webhook (HMAC-SHA256 + idempotent event_id)",
                    "parameters": [
                        {"name": "provider", "in": "path", "required": True, "schema": {"type": "string", "enum": ["razorpay", "stripe", "mock_card"]}},
                        {"name": "X-Webhook-Signature", "in": "header", "required": True, "schema": {"type": "string"}},
                    ],
                    "responses": {"200": {"description": "Webhook processed"}, "401": {"description": "Invalid HMAC signature"}},
                }
            },
            "/orders/{public_id}/cancel/": {
                "post": {
                    "tags": ["Orders"],
                    "summary": "Cancel order, restock inventory atomically & refund if paid",
                    "security": [{"BearerAuth": []}],
                    "parameters": [{"name": "public_id", "in": "path", "required": True, "schema": {"type": "string", "format": "uuid"}}],
                    "responses": {"200": {"description": "Order cancelled"}},
                }
            },
            "/orders/{public_id}/status/": {
                "patch": {
                    "tags": ["Orders"],
                    "summary": "Admin update order status (supports Optimistic Locking expected_version -> 409)",
                    "security": [{"BearerAuth": []}],
                    "parameters": [{"name": "public_id", "in": "path", "required": True, "schema": {"type": "string", "format": "uuid"}}],
                    "responses": {"200": {"description": "Updated"}, "409": {"description": "Optimistic lock conflict"}},
                }
            },
            "/orders/{public_id}/invoice/": {
                "get": {"tags": ["Orders"], "summary": "Retrieve order tax invoice (IDOR-protected)", "security": [{"BearerAuth": []}], "responses": {"200": {"description": "Invoice"}}},
                "post": {"tags": ["Orders"], "summary": "Enqueue async Celery invoice generation", "security": [{"BearerAuth": []}], "responses": {"202": {"description": "Queued"}}},
            },
        },
    }


def openapi_schema_view(request):
    """GET /api/v1/schema/ -> Machine-readable OpenAPI 3.0.3 JSON specification."""
    return JsonResponse(build_openapi_schema())


def swagger_ui_view(request):
    """GET /api/v1/docs/ -> Interactive Swagger UI powered by /api/v1/schema/."""
    html = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>NovaCart API — Swagger UI</title>
  <link rel="stylesheet" href="https://unpkg.com/swagger-ui-dist@5/swagger-ui.css" />
</head>
<body>
  <div id="swagger-ui"></div>
  <script src="https://unpkg.com/swagger-ui-dist@5/swagger-ui-bundle.js"></script>
  <script>
    window.onload = () => {
      SwaggerUIBundle({
        url: '/api/v1/schema/',
        dom_id: '#swagger-ui',
        deepLinking: true
      });
    };
  </script>
</body>
</html>"""
    return HttpResponse(html, content_type="text/html")
