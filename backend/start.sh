#!/bin/sh
# Container entrypoint for Render / Railway.
set -e
python manage.py migrate --noinput
python manage.py check --deploy --fail-level ERROR
# Admin account from ADMIN_EMAIL/ADMIN_PASSWORD + close expired listings (no shell needed).
python manage.py bootstrap || true
# Real offices for the map (OpenStreetMap). IMPORT_OSM_CITIES="all" or "Pune,Bengaluru".
# Runs in the background once the table is empty, so the site comes up immediately.
if [ -n "$IMPORT_OSM_CITIES" ]; then
  if [ "$(python manage.py shell -c 'from companies.models import CompanyPlace as P; print(P.objects.exists())' 2>/dev/null | tail -1)" = "False" ]; then
    if [ "$IMPORT_OSM_CITIES" = "all" ]; then set -- --all-cities; else
      set --; IFS=','; for c in $IMPORT_OSM_CITIES; do set -- "$@" --city "$(echo "$c" | xargs)"; done; unset IFS; fi
    (python manage.py import_osm_places "$@" > /tmp/osm-import.log 2>&1 &)
    echo "OSM import started in the background"
  fi
fi
exec gunicorn config.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-2}" \
  --timeout 60 \
  --forwarded-allow-ips="*" \
  --access-logfile -
