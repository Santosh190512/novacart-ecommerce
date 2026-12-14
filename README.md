# NovaCart — Full-Stack E-Commerce Platform (SDE-1 Core)

A clean, production-minded full-stack E-Commerce platform built with **Django REST Framework**, **PostgreSQL 16**, **Redis 7**, **Celery**, **Nginx**, **Docker**, and **React + Tailwind CSS v4** — engineered around **SDE-1 Core System Design, DBMS, API Design, LLD, Security, Caching, and CI/CD fundamentals**.

## Documentation
- **[PROJECT.md](./PROJECT.md)** — Complete architecture guide, 12-phase SDE-1 implementation map, folder structure, and REST API reference.
- **[CLASS_DIAGRAM.md](./CLASS_DIAGRAM.md)** — Dedicated UML Class Diagrams for database models and LLD design patterns (Strategy, Factory, Adapter, Decorator, Singleton, Repository, Observer).
- **Interactive Swagger UI** — `http://localhost:8000/api/v1/docs/` (OpenAPI 3.0 spec at `/api/v1/schema/`).

## Tech Stack
- **Backend:** Python 3.10+, Django 5.2, Django REST Framework, SimpleJWT, Gunicorn, WhiteNoise
- **Database:** PostgreSQL 16 (B-Tree, Composite, Partial, Covering `INCLUDE`, GIN indexes), PgBouncer
- **Cache & Queue:** Redis 7 (`django-redis`, LRU eviction, RDB+AOF), Celery Worker & Beat
- **Frontend:** React 19, React Router v7, Vite 6, Tailwind CSS v4, Vitest
- **Infra & CI:** Nginx L7 Reverse Proxy & Load Balancer, Docker Compose, GitHub Actions CI

---

## Quick Start (Local Development)

```bash
# 1. Configure environment variables
cp .env.example .env
cp frontend/.env.example frontend/.env

# 2. Start PostgreSQL 16 & Redis 7
docker compose up -d

# 3. Run Backend (Django)
cd backend
python -m venv venv
# Windows: .\venv\Scripts\activate   |   Linux/Mac: source venv/bin/activate
pip install -r requirements/dev.txt
python manage.py migrate
python manage.py seed_demo_data
python manage.py runserver

# 4. Run Celery Worker (optional, new terminal)
celery -A config worker --loglevel=info

# 5. Run Frontend (React + Vite, new terminal)
cd frontend
npm install
npm run dev
```

## Full Production Stack (Local Docker Compose)

```bash
docker compose -f docker-compose.prod.yml up --build
```

Runs Nginx L7 Load Balancer (`port 80`) -> 2 stateless Gunicorn API instances (`api_1`, `api_2`) -> PgBouncer -> PostgreSQL 16, Redis 7, Celery Worker, Celery Beat, and React SPA Frontend.

---

## Free Cloud Deployment Guide (Vercel + Render + Neon + Upstash)

This repository is pre-configured with `render.yaml` and `frontend/vercel.json` for zero-cost cloud deployment:

1. **Database — [Neon.tech](https://neon.tech) (Free PostgreSQL 16):**
   - Create a free project and copy the **Pooled Connection String** (`postgres://...?sslmode=require`).
2. **Cache — [Upstash](https://upstash.com) (Free Redis):**
   - Create a free Redis database and copy the `rediss://default:...@...upstash.io:6379` URL.
3. **Backend — [Render](https://render.com) (Free Docker Web Service):**
   - Click **New -> Blueprint** and select your GitHub repository (`render.yaml` is auto-detected).
   - Fill in `DATABASE_URL` (Neon), `REDIS_URL` (Upstash), and `CORS_ALLOWED_ORIGINS` (your Vercel URL).
   - Render automatically runs migrations, seeds 8 demo hardware products (`AUTO_SEED_DEMO_DATA=True`), serves Swagger UI at `/api/v1/docs/`, and monitors `/api/v1/health/`.
4. **Frontend — [Vercel](https://vercel.com) (Free SPA Hosting):**
   - Import the same GitHub repository, set **Root Directory** to `frontend`.
   - Add environment variable: `VITE_API_BASE_URL=https://<your-render-service>.onrender.com/api/v1`.
   - Deploy (`frontend/vercel.json` handles React Router SPA rewrites automatically).
   - Finally, update `CORS_ALLOWED_ORIGINS` on Render to your live `https://<your-app>.vercel.app` URL.
