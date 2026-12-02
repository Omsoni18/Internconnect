#!/bin/sh
# Container entrypoint for Render / Railway.
set -e
python manage.py migrate --noinput
python manage.py check --deploy --fail-level ERROR
# Admin account from ADMIN_EMAIL/ADMIN_PASSWORD + close expired listings (no shell needed).
python manage.py bootstrap || true
# Real offices for the map (OpenStreetMap). IMPORT_OSM_CITIES="all" or "Pune,Bengaluru".
# Runs in the background on every boot but only fetches cities not imported yet, so an import
# cut short by a restart or a busy Overpass server resumes where it stopped.
if [ -n "$IMPORT_OSM_CITIES" ]; then
  if [ "$IMPORT_OSM_CITIES" = "all" ]; then set -- --all-cities; else
    set --; IFS=','; for c in $IMPORT_OSM_CITIES; do set -- "$@" --city "$(echo "$c" | xargs)"; done; unset IFS; fi
  (python manage.py import_osm_places "$@" --missing-only 2>&1 | sed 's/^/[osm-import] /' &)
  echo "OSM import (missing cities only) started in the background"
fi
exec gunicorn config.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-2}" \
  --timeout 60 \
  --forwarded-allow-ips="*" \
  --access-logfile -
