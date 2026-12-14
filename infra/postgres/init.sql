-- =============================================================================
-- NovaCart PostgreSQL Production Initialization: Observability & Least Privilege
-- =============================================================================
-- Executed automatically on fresh PostgreSQL volume initialization in
-- docker-compose.prod.yml, or can be applied manually to an existing DB.
-- =============================================================================

-- 1. Slow Query Monitoring Extension (Phase 6 & Phase 9)
CREATE EXTENSION IF NOT EXISTS pg_stat_statements;

-- 2. Least-Privilege Application Role (Phase 9: Security)
-- In production, run schema migrations with an owner role and run Django web/worker
-- traffic with this restricted role (no SUPERUSER, no CREATEDB, no DROP TABLE).
DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'novacart_app') THEN
        CREATE ROLE novacart_app LOGIN PASSWORD 'change_me_in_prod_app_role';
    END IF;
END
$$;

GRANT CONNECT ON DATABASE ecommerce_db TO novacart_app;
GRANT USAGE ON SCHEMA public TO novacart_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO novacart_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO novacart_app;

ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO novacart_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public
    GRANT USAGE, SELECT ON SEQUENCES TO novacart_app;

-- 3. Role-Level Safety Timeouts (protects DB even behind PgBouncer!)
ALTER ROLE novacart_app SET statement_timeout = '15s';
ALTER ROLE novacart_app SET lock_timeout = '5s';
ALTER ROLE novacart_app SET idle_in_transaction_session_timeout = '30s';

-- =============================================================================
-- Production Troubleshooting Queries (Keep handy for Ops & Interviews!)
-- =============================================================================
-- Top 10 slowest queries by mean execution time:
--   SELECT calls, round(mean_exec_time::numeric, 2) AS mean_ms,
--          round(total_exec_time::numeric, 2) AS total_ms, left(query, 120) AS sql
--   FROM pg_stat_statements ORDER BY mean_exec_time DESC LIMIT 10;
--
-- Active blocking locks (Lock Storm diagnosis):
--   SELECT pid, state, wait_event_type, wait_event, now() - query_start AS duration, left(query, 100)
--   FROM pg_stat_activity WHERE state != 'idle' ORDER BY duration DESC;
--
-- Table bloat / dead tuples needing VACUUM:
--   SELECT relname, n_live_tup, n_dead_tup, last_autovacuum
--   FROM pg_stat_user_tables ORDER BY n_dead_tup DESC;
