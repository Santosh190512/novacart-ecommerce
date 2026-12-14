# NovaCart — Project Architecture & SDE-1 Core Guide

> **Note:** All UML Class Diagrams (Domain Models + LLD Design Patterns) are kept separately in **[CLASS_DIAGRAM.md](./CLASS_DIAGRAM.md)**.

---

## 1. High-Level Architecture

```mermaid
flowchart LR
    Browser["React SPA (Vite / Tailwind v4)"] --> Nginx["Nginx L7 Reverse Proxy & LB\n(least_conn, rate limits, keepalive)"]
    Nginx --> API1["Gunicorn api_1\n(Stateless Django API)"]
    Nginx --> API2["Gunicorn api_2\n(Stateless Django API)"]
    API1 --> PgBouncer["PgBouncer\n(Transaction Pool)"]
    API2 --> PgBouncer
    PgBouncer --> Postgres[("PostgreSQL 16\nACID, Row Locks, Indexes")]
    API1 --> Redis[("Redis 7\nCache-Aside, Rate Limits, Broker")]
    API2 --> Redis
    Redis --> CeleryWorker["Celery Worker\n(Emails, Invoices, Reports, DLQ)"]
    CeleryBeat["Celery Beat\n(Periodic Jobs)"] --> Redis
    CeleryWorker --> PgBouncer
```

---

## 2. SDE-1 Core Roadmap -> Code Implementation Map

| Phase | Core Topics Implemented | Exact Project Files |
| :--- | :--- | :--- |
| **1. System Design Basics** | Stateless APIs (`api_1`, `api_2`), Horizontal Scaling, ACID Transactions, Dual-ID (`id` + UUID `public_id`) | `docker-compose.prod.yml`, `backend/common/models.py` |
| **2. Networking** | REST APIs, HTTP Methods & Status Codes, Keep-Alive (`keepalive 32`), Connection Pooling (`CONN_MAX_AGE` + PgBouncer), CORS, Reverse Proxy, Signed Webhooks | `infra/nginx/nginx.conf`, `backend/config/settings/base.py`, `backend/apps/orders/views.py` |
| **4. Load Balancing (Basic)** | Nginx L7 `least_conn` LB + passive failover, Health Checks (`/api/v1/health/`, `/nginx-health`), Rate Limiting (Token Bucket + Sliding Window), Retries + Exponential Backoff | `infra/nginx/nginx.conf`, `backend/common/throttling.py`, `backend/apps/orders/payments.py` |
| **5. DB Fundamentals 🔥** | 1:1 / 1:N / M:N schema, 3NF + intentional snapshots, Check & Partial Unique Constraints, `transaction.atomic()`, Pessimistic Locking (`select_for_update`), Optimistic Locking (`version` CAS), Deadlock prevention (sorted IDs), Connection Pooling, N+1 prevention, `EXPLAIN ANALYZE` | `backend/apps/*/models.py`, `backend/apps/orders/repositories.py`, `backend/benchmark_db.py` |
| **6. DB Internals** | B-Tree, Composite Indexes, Partial Index (`idx_prod_instock_partial`), Covering Index (`INCLUDE` `idx_prod_active_price_cover`), GIN JSONB & Full-Text Search Indexes | `backend/apps/catalog/models.py`, `backend/benchmark_db.py` |
| **9. Caching** | Cache-Aside, TTL + Jitter (Avalanche), Sentinel Null (Penetration), Short Mutex Lock (Stampede), Post-Commit Invalidation (`transaction.on_commit`), HTTP `ETag` / `304`, Hit Ratio Metrics | `backend/common/caching.py`, `backend/apps/catalog/views.py`, `backend/common/views.py` |
| **10. Redis** | Strings (cache), Hashes (user stats & Token Bucket), Sorted Sets (Sliding Window), Lists (Celery broker), RDB + AOF persistence, `allkeys-lru` eviction, Graceful Fallback (`IGNORE_EXCEPTIONS=True`) | `docker-compose.yml`, `backend/common/throttling.py`, `backend/apps/orders/tasks.py` |
| **11. Celery & Queues** | Producer-Consumer async emails/invoices/reports, Celery Worker & Beat, Exponential Backoff + Jitter, Soft/Hard Time Limits, Idempotent Tasks (`OutboxMessage`), At-Least-Once (`acks_late`), Dead-Letter Queue (`dead_letter`) | `backend/config/celery.py`, `backend/apps/orders/tasks.py` |
| **18. API Design 🔥** | REST `/api/v1/`, Offset & Cursor Pagination, Filtering/Sorting/Search, OpenAPI 3.0 + Swagger UI (`/api/v1/docs/`), JWT Auth, RBAC, Idempotency Keys, Signed Payment Webhooks, Multipart File Uploads | `backend/common/openapi.py`, `backend/common/pagination.py`, `backend/common/permissions.py`, `backend/apps/catalog/views.py`, `backend/apps/orders/views.py` |
| **21. LLD 🔥** | OOP, Composition, SOLID, Dependency Injection, **Strategy** (Payments & Coupons), **Factory**, **Adapter** (Razorpay & Stripe), **Decorator** (Retry + Logging), **Singleton** (Gateway Registry), **Repository**, **Observer** (Order Events) | `backend/apps/orders/payments.py`, `pricing.py`, `repositories.py`, `observers.py`, [CLASS_DIAGRAM.md](./CLASS_DIAGRAM.md) |
| **26. Security** | PBKDF2 password hashing, JWT Auth, RBAC, IDOR prevention (`public_id` + ownership filter), Secrets in `.env`, SQLi-safe ORM, CORS, Security Headers Middleware (`CSP`, `X-Frame-Options`, `nosniff`), HMAC-SHA256 webhook verification | `backend/common/middleware.py`, `backend/config/settings/prod.py`, `infra/postgres/init.sql` |
| **29. Performance** | N+1 prevention (`select_related` / `prefetch_related`), Covering/Partial/Composite indexes, Redis caching, Keyset cursor pagination, Celery async I/O offloading, Gunicorn `gthread` workers | `backend/gunicorn.conf.py`, `backend/measure_cache_perf.py`, `backend/benchmark_db.py` |
| **30 & 31. Linux + Docker** | Multi-stage Dockerfiles (non-root user), Docker Compose (dev & prod), Persistent Volumes, Gunicorn WSGI, Nginx Reverse Proxy | `backend/Dockerfile`, `frontend/Dockerfile`, `docker-compose.yml`, `docker-compose.prod.yml` |
| **32. CI/CD (Basic)** | GitHub Actions CI running Django checks, migration drift check (`makemigrations --check`), backend test suite, frontend Vitest & Vite build; Dev vs Prod settings separation | `.github/workflows/ci.yml`, `backend/config/settings/{base,dev,prod}.py` |

---

## 3. Clean Folder Structure

```text
E Commerce website/
├── .github/workflows/ci.yml        # GitHub Actions CI (Backend + Frontend)
├── .env.example                    # Safe environment variable template
├── docker-compose.yml              # Local dev stack (Postgres 16 + Redis 7)
├── docker-compose.prod.yml         # Full prod stack (Nginx, api_1, api_2, PgBouncer, Postgres, Redis, Celery, Frontend)
├── README.md                       # Quick start & project overview
├── PROJECT.md                      # This architecture & SDE-1 guide
├── CLASS_DIAGRAM.md                # Dedicated UML Class Diagrams (Models + LLD Patterns)
├── infra/
│   ├── nginx/nginx.conf            # L7 Reverse Proxy, LB (least_conn), keepalive, rate limits
│   ├── pgbouncer/pgbouncer.ini     # Transaction-mode PostgreSQL connection pooler
│   ├── postgres/init.sql           # pg_stat_statements & least-privilege DB role
│   └── scripts/backup_and_verify.ps1
├── backend/
│   ├── Dockerfile                  # Multi-stage Python 3.10 image (non-root + Gunicorn)
│   ├── gunicorn.conf.py            # Gunicorn gthread workers & graceful draining
│   ├── manage.py
│   ├── benchmark_db.py             # EXPLAIN ANALYZE & N+1 benchmark script
│   ├── measure_cache_perf.py       # Cold vs warm Redis cache latency benchmark
│   ├── config/                     # Celery, WSGI/ASGI, Root URLs, settings/{base,dev,prod}.py
│   ├── common/
│   │   ├── caching.py              # Cache-Aside, TTL jitter, Sentinel null, Stampede lock, ETag/304
│   │   ├── middleware.py           # Security Headers Middleware (CSP, X-Frame-Options, nosniff)
│   │   ├── models.py               # Abstract TimeStampedModel (id + UUID public_id + timestamps)
│   │   ├── openapi.py              # OpenAPI 3.0.3 schema (/api/v1/schema/) & Swagger UI (/api/v1/docs/)
│   │   ├── pagination.py           # Offset & Cursor (Keyset) Pagination
│   │   ├── permissions.py          # RBAC permissions (IsAdminRoleOrReadOnly, IsAdminRoleOnly)
│   │   ├── throttling.py           # Scoped Throttles + Sliding Window (ZSET) + Token Bucket (Hash)
│   │   └── views.py                # Admin Ops Metrics (/api/v1/ops/metrics/)
│   └── apps/
│       ├── users/                  # User, UserProfile (1:1), Address (1:N), JWT Auth
│       ├── catalog/                # Category, Product (Covering/Partial/GIN indexes), ProductImage upload
│       ├── cart/                   # Persistent User & Guest Cart + Guest Cart Merge
│       └── orders/
│           ├── models.py           # Order, OrderItem, PaymentTransaction, PaymentWebhookEvent, OutboxMessage
│           ├── payments.py         # Strategy, Adapter (Razorpay/Stripe), Decorator, Factory, Singleton
│           ├── pricing.py          # Pricing & Coupon Discount Strategy Engine (WELCOME10, SAVE20)
│           ├── repositories.py     # Repository Pattern (Pessimistic + Optimistic Locking)
│           ├── observers.py        # Observer Pattern (Post-commit async notifications & invoices)
│           ├── services.py         # Atomic checkout, 2-step payment, signed webhooks, cancellation
│           ├── tasks.py            # Celery tasks, Beat jobs, Outbox Relay & Dead-Letter Queue
│           └── views.py / urls.py  # REST API views & routes
└── frontend/                       # React 19 + Vite 6 + Tailwind CSS v4 Storefront + Vitest
```

---

## 4. Payment & Checkout Flow (New Multi-Gateway Architecture)

1. **Atomic Order Placement (`POST /api/v1/orders/`):**
   - Validates `Idempotency-Key` to prevent duplicate orders on retries.
   - Applies optional coupon (`WELCOME10` = 10% off up to \$50; `SAVE20` = \$20 off orders >= \$100) via `OrderPricingCalculator`.
   - Locks products in ascending ID order (`select_for_update()`), decrements stock, clears cart, and writes `OutboxMessage` atomically.
2. **Step 1 — Payment Intent (`POST /api/v1/orders/<public_id>/payment-intent/`):**
   - Supports `mock_card`, `upi`, `razorpay`, and `stripe` via `PaymentGatewayFactory`.
   - Persists an idempotent `PaymentTransaction(status=INITIATED)` and returns gateway session data (UPI intent URI, Razorpay order ID, Stripe client secret, or Mock session).
3. **Step 2 — Verification (`POST /api/v1/orders/<public_id>/pay/`):**
   - Verifies card CVV, UPI VPA format, Razorpay `HMAC-SHA256(order_id|payment_id, secret)`, or Stripe `pi_*` outside DB row locks, wrapped by `RetryAndLoggingGatewayDecorator`.
   - Marks `Order` as `PAID`, records `PaymentTransaction(status=SUCCEEDED)`, and triggers `OrderEventDispatcher` observers (status email + async tax invoice).
4. **Signed Asynchronous Webhooks (`POST /api/v1/orders/webhooks/payment/<provider>/`):**
   - Authenticates incoming webhook payloads via HMAC-SHA256 signature headers (`X-Webhook-Signature` / `X-Razorpay-Signature` / `Stripe-Signature`).
   - Deduplicates retries atomically via `PaymentWebhookEvent(event_id=...)`.

---

## 5. REST API Reference (`/api/v1/`)

| Method | Endpoint | Auth / RBAC | Purpose |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/health/` | Public | PostgreSQL + Redis + Instance hostname health check |
| `GET` | `/api/v1/docs/` | Public | Interactive Swagger UI (spec at `/api/v1/schema/`) |
| `GET` | `/api/v1/ops/metrics/` | Admin | Redis hit ratio/memory, Celery queues, Outbox & Payments |
| `POST` | `/api/v1/auth/register/`, `/login/`, `/refresh/` | Public (`AuthRateThrottle`) | Registration, JWT login, token refresh |
| `GET/PATCH` | `/api/v1/auth/me/` | Authenticated | Current user profile |
| `CRUD` | `/api/v1/users/addresses/` | Authenticated | User shipping addresses (atomic default guard) |
| `GET/POST` | `/api/v1/catalog/categories/` | Public Read / Admin Write | Cached category list & creation |
| `GET/POST` | `/api/v1/catalog/products/` | Public Read / Admin Write | Search, filter, sort, `?pagination=offset\|cursor`, `?search_mode=fulltext` |
| `POST` | `/api/v1/catalog/products/<slug>/images/` | Admin | Multipart product image upload (<= 5 MB, Pillow validated) |
| `GET/POST` | `/api/v1/cart/`, `/cart/items/`, `/cart/clear/`, `/cart/merge/` | Session or Auth | Persistent cart & login cart merge |
| `GET/POST` | `/api/v1/orders/` | Authenticated (`OrderRateThrottle`) | Order history & atomic idempotent checkout |
| `GET` | `/api/v1/orders/<public_id>/` | Owner / Admin (IDOR-safe) | Full order, items, and payment attempts |
| `POST` | `/api/v1/orders/<public_id>/payment-intent/` | Owner / Admin | Create payment gateway intent (idempotent) |
| `POST` | `/api/v1/orders/<public_id>/pay/` | Owner / Admin | Verify payment via Card / UPI / Razorpay / Stripe |
| `POST` | `/api/v1/orders/webhooks/payment/<provider>/` | HMAC-SHA256 Signature | Signed idempotent payment webhook receiver |
| `POST` | `/api/v1/orders/<public_id>/cancel/` | Owner / Admin | Cancel order, restore stock & refund if paid |
| `PATCH` | `/api/v1/orders/<public_id>/status/` | Admin | Update fulfillment status (supports optimistic `expected_version`) |
| `GET/POST` | `/api/v1/orders/<public_id>/invoice/` | Owner / Admin | Retrieve or enqueue async tax invoice |
| `GET/POST` | `/api/v1/orders/reports/` | Admin (`ReportRateThrottle`) | Sync or async Celery sales analytics |
| `GET/POST` | `/api/v1/orders/outbox/`, `/outbox/<id>/replay/` | Admin | Inspect & replay failed/pending outbox events |

---

## 6. Verification & Test Commands

```bash
# Backend System Check & Migrations
python backend/manage.py check
python backend/manage.py migrate

# Run Full Backend Automated Test Suite
python backend/manage.py test apps common --verbosity=2

# Run Frontend Unit Tests & Production Build
cd frontend
npm test -- --run
npm run build

# Validate Production Docker Compose Stack
docker compose -f docker-compose.prod.yml config --quiet
```
