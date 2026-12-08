#!/bin/sh
# Container start-up: secret -> migrations -> demo data -> server.
set -e

# No secret supplied? Generate one for this run (never committed anywhere).
# Tokens issued before a restart stop working; set SECRET_KEY in .env to keep them.
if [ -z "$SECRET_KEY" ]; then
  SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(32))")
  export SECRET_KEY
  echo "SECRET_KEY not set: generated a temporary one for this container."
fi

echo "Applying database migrations..."
alembic upgrade head

echo "Seeding demo data (safe to repeat)..."
python seed.py

echo "Starting API on :8000"
exec python -m uvicorn main:app --host 0.0.0.0 --port 8000