# Maps, search and routing

InternConnect uses an open-source mapping stack. **No Google Maps APIs or keys** are involved.

| Layer | Technology | Where | Configured by |
|---|---|---|---|
| Map rendering | MapLibre GL JS 5 (vector, WebGL) | browser | — |
| Street data / tiles | OpenStreetMap data via OpenFreeMap styles (Standard = `liberty`, Light = `positron`, Dark = `dark`) | browser → tile CDN | `VITE_MAP_STYLE_STREETS`, `VITE_MAP_STYLE_LIGHT`, `VITE_MAP_STYLE_DARK` (Vercel) |
| Satellite (optional) | Esri World Imagery raster + boundaries/labels | browser → Esri | `VITE_MAP_SATELLITE_TILES`, `VITE_MAP_SATELLITE_LABELS`, `VITE_MAP_SATELLITE_ATTRIBUTION` |
| Place / address search | Photon (`/api`), India only, biased to the user's location or else Gujarat | API proxy `/api/v1/geo/search/` | `GEOCODER_URL`, `GEOCODER_BIAS` (Render) |
| Reverse geocoding | Photon (`/reverse`) | API proxy `/api/v1/geo/reverse/` | `REVERSE_GEOCODER_URL` |
| Routes | OSRM: `car` (drive / two-wheeler), `bike` (cycle), `foot` (walk), with up to 2 alternatives | API proxy `/api/v1/geo/route/` | `ROUTER_URL` with `{mode}` and `{coords}` |
| Geographic queries | PostgreSQL + PostGIS (`geography`, GiST indexes) | database | migration `core.0004_postgis` |
| Real offices not yet on InternConnect | OpenStreetMap via Overpass (ODbL) | `import_osm_places` command | `OVERPASS_URL`, `IMPORT_OSM_CITIES` |

## What the map does

- **Desktop:** full-height map with a left discovery panel (search, field / type / hiring filters, Near me, 5–100 km radius, another city, result list). The selected company opens a preview card (logo, verified badge, industry, rating and review count, address, distance, internships and jobs tabs, photos, full profile, directions, share).
- **Mobile:** full-screen map, search on top, swipe-up bottom sheet, and a **List view / Map view** toggle.
- **Controls:** zoom, compass (rotate; drag with two fingers or right-click), pitch / 3D buildings, current location, full screen, scale, reset view, map style (Standard / Light / Dark / Satellite), clustered markers that split into individual pins as you zoom.
- **Synchronised results:** filters and radius change both the list and the markers. Radius, nearest-first ordering and viewport filtering are done by the API with PostGIS, not in the browser. Your position is sent rounded to about 100 m.
- **Directions:** choose a start (your location or any searched place), then Drive / Cycle / Walk. The route is drawn on the map with distance, duration, turn-by-turn steps and alternative routes when OSRM finds them. Durations are typical times **without live traffic**. "Start navigation in your maps app" hands off to the phone's maps app (Android `geo:` link, Apple Maps on iOS) or to OpenStreetMap's route planner on desktop.

## Production limits (important)

The defaults are free community services with fair-use policies. They're fine for launch and light traffic, **not** as unlimited production infrastructure:

| Service | Policy | What to do before heavy traffic |
|---|---|---|
| OpenFreeMap tiles | Free, no key, no hard limit; donation-funded | Fine to keep; or switch `VITE_MAP_STYLE_*` to a paid provider (MapTiler, Stadia, Protomaps self-hosted). |
| Photon (photon.komoot.io) | Fair use, a few requests/second | Self-host Photon (Docker image + India extract) or use a paid Photon-compatible provider; set `GEOCODER_URL` / `REVERSE_GEOCODER_URL`. |
| FOSSGIS OSRM (routing.openstreetmap.de) | Fair use, no SLA | Run OSRM with the India extract (`osrm-backend` Docker, one instance per profile) and set `ROUTER_URL`. |
| Esri imagery | Attribution required; for commercial use create an ArcGIS Location Platform account and use your keyed URL | Set `VITE_MAP_SATELLITE_TILES`. |
| Overpass | Shared public servers | The import runs once and then monthly; point `OVERPASS_URL` at your own instance for frequent refreshes. |

The API caches searches for 24 hours and routes for 30 minutes, and rate-limits each user (`THROTTLE_GEO`, default `30/min`). That keeps load on the community services low. The public Nominatim endpoint is not used.

Attribution "© OpenStreetMap contributors" is shown on every map and route, as the ODbL licence requires.

## Self-hosting checklist (when you outgrow the free services)

1. **OSRM:** download `india-latest.osm.pbf` from Geofabrik, then `osrm-extract -p car.lua`, `osrm-partition`, `osrm-customize`, `osrm-routed --algorithm mld`. Repeat for `bicycle.lua` and `foot.lua`. Set `ROUTER_URL=https://osrm.example.in/{mode}/route/v1/driving/{coords}` and map `{mode}` (car, bike, foot) to each instance in your reverse proxy.
2. **Photon:** run `komoot/photon` with an India import and set `GEOCODER_URL=https://photon.example.in/api/`, `REVERSE_GEOCODER_URL=https://photon.example.in/reverse`.
3. **Tiles:** Protomaps (single PMTiles file on R2) or OpenMapTiles; set `VITE_MAP_STYLE_*`.

## Office data: why it comes from GitHub Actions

Public Overpass servers don't reliably answer cloud machines (on Render and on GitHub runners requests were refused with 406 or timed out). So the **OSM offices** workflow (`.github/workflows/osm-offices.yml`) downloads Geofabrik's India extract on a GitHub runner, keeps only offices, hospitals, works and hotels with osmium, and cuts out every major city and commits them to `backend/data/osm/` (one `.json.gz` per city plus `manifest.json`). On boot, `start.sh` imports from that folder with `import_osm_places --from-dir data/osm`, which needs no network. When a newer download lands (new `generated_at` in the manifest), every city is refreshed from it once.

- Run it now: GitHub → Actions → **OSM offices** → Run workflow. It also runs on the 1st of each month.
- Progress on the live server: `GET /api/v1/status/data/` (`office_import_now`, `office_cities_done`, `version`).
- Without the files, the server falls back to querying Overpass directly (`OVERPASS_URL`).
