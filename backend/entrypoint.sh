#!/bin/sh
set -e

if [ "${RUN_MIGRATIONS:-True}" = "True" ]; then
  echo "[entrypoint] Applying database migrations..."
  python manage.py migrate --noinput
fi

if [ "${AUTO_SEED_DEMO_DATA:-False}" = "True" ]; then
  echo "[entrypoint] Ensuring demo catalog data is seeded..."
  python manage.py seed_demo_data
fi

exec "$@"
