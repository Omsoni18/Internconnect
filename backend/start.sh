#!/bin/sh
# Container entrypoint for Render / Railway.
set -e
python manage.py migrate --noinput
python manage.py check --deploy --fail-level ERROR
# Admin account from ADMIN_EMAIL/ADMIN_PASSWORD + close expired listings (no shell needed).
python manage.py bootstrap || true
# Every Indian city, town and village (GeoNames, ~5.5 lakh places) for the place search; runs once
# (no-op afterwards), then the office import below. Set IMPORT_INDIA_PLACES=0 to skip.
GAZETTEER=""
if [ "${IMPORT_INDIA_PLACES:-1}" != "0" ]; then
  GAZETTEER="python manage.py import_india_places --skip-if-done;"
fi
# Real offices for the map (OpenStreetMap). IMPORT_OSM_CITIES="all" or "Pune,Bengaluru".
# Runs in the background on every boot but only fetches cities not imported yet, so an import
# cut short by a restart or a busy Overpass server resumes where it stopped.
if [ -n "$IMPORT_OSM_CITIES" ]; then
  if [ "$IMPORT_OSM_CITIES" = "all" ]; then OSM_ARGS="--all-cities"; else
    OSM_ARGS=""; IFS=','; for c in $IMPORT_OSM_CITIES; do OSM_ARGS="$OSM_ARGS --city '$(echo "$c" | xargs)'"; done; unset IFS; fi
  # Public Overpass servers often don't answer free cloud hosts, so the offices are downloaded by
  # the "OSM offices" GitHub Action into data/osm/ and imported from there (no network needed).
  if [ -f data/osm/manifest.json ]; then OSM_ARGS="$OSM_ARGS --from-dir data/osm"; fi
fi
# Cloudflare R2: once the AWS_* values are set, test the bucket (result on /api/v1/status/data/).
if [ -n "$AWS_ACCESS_KEY_ID" ]; then
  (python manage.py check_storage 2>&1 | sed 's/^/[storage-check] /') &
fi
# One background job, one step at a time, so the free 512 MB instance isn't overloaded.
(
  sh -c "$GAZETTEER" 2>&1 | sed 's/^/[india-places] /'
  if [ -n "$IMPORT_OSM_CITIES" ]; then
    eval "python manage.py import_osm_places $OSM_ARGS --missing-only" 2>&1 | sed 's/^/[osm-import] /'
  fi
  # Colleges, coworking, libraries, hostels and stations (written by the same monthly OSM job);
  # a no-op when the file hasn't changed since the last import.
  if [ -f data/osm/amenities.json.gz ]; then
    python manage.py import_amenities --file data/osm/amenities.json.gz 2>&1 | sed 's/^/[amenities] /'
  fi
  # State, district, taluka, city and ward borders; a no-op when unchanged. The Survey of India's
  # official states, districts and sub-districts (data/soi) take the place of OpenStreetMap's.
  BORDER_FILES=""
  for f in data/osm/admin_areas.json.gz data/soi/admin_areas.json.gz; do
    [ -f "$f" ] && BORDER_FILES="$BORDER_FILES --file $f"
  done
  if [ -n "$BORDER_FILES" ]; then
    python manage.py import_admin_areas $BORDER_FILES 2>&1 | sed 's/^/[borders] /'
  fi
) &
echo "Background imports started (India places, then OpenStreetMap offices)"
exec gunicorn config.wsgi:application \
  --bind "0.0.0.0:${PORT:-8000}" \
  --workers "${WEB_CONCURRENCY:-2}" \
  --timeout 60 \
  --forwarded-allow-ips="*" \
  --access-logfile -
