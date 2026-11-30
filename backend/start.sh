#!/bin/sh
# Container entrypoint for Render / Railway.
set -e
python manage.py migrate --noinput
python manage.py check --deploy --fail-level ERROR
exec gunicorn config.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-3}" \
  --timeout 60 \
  --forwarded-allow-ips="*" \
  --access-logfile -
