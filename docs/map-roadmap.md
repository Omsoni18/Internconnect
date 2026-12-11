# Map platform: audit and phased plan

The audit of the repository was done on 5 December 2026, against the "Google Maps-style platform" and "multiple route directions and navigation" specifications.
Everything here uses the existing stack: MapLibre, OpenFreeMap vector tiles, Esri imagery, Photon, OSRM (FOSSGIS), Nominatim outlines, PostGIS and Django REST Framework. No Google map data, design or paid APIs are used.

Status labels:
- **Done**: in the code, with tests.
- **Partial**: some of the feature exists.
- **Missing**: buildable with what we have.
- **Unavailable**: needs a data provider we don't have. These are never faked.

## Audit

### Map interface
- **Done:** zoom, pan, rotate and compass (NavigationControl), full screen, scale bar, and current location with clear permission-denied messages.
- **Done:** map/list toggle, mobile bottom sheet, desktop sidebar plus map, custom company pins with logo and open-roles badge, clustering, selected pin state, preview panel, loading/slow/failed states and empty list states.
- **Done:** results follow the map viewport (OpenStreetMap offices loaded by bounds).
- **Done:** a coordinate display (map centre, click to copy).
- **Done (Phase 6):** right-click / long-press menu (What's here, Directions to here, Search around here, Measure, Copy coordinates, Share this location, Street view), `?at=lat,lng` share links, and the last map position restored on the device.

### Layers
- **Done:** Standard, Light, Dark and Satellite (hybrid, with roads), 3D tilt with buildings, company pins and other offices (OSM places).
- **Phase 2:** an opportunity heatmap, weighted by open internships and jobs.
- **Done (Phase 6):** a Layers panel with descriptions, legends and opacity: opportunity heatmap and Terrain (hill shading + 3D relief from Mapzen terrain tiles on AWS Open Data, free, no key).
- **Unavailable:** transit lines (no GTFS for India), cycling layer (no cycle-tile source) and live traffic (no traffic provider). The Layers panel lists them as not available.

### Search
- **Done:**
  - company name search
  - city, town and village search (5.5 lakh GeoNames places)
  - address and PIN search via Photon
  - nearby search (PostGIS)
  - radius filters
  - category and industry filters
  - word-start and accent-insensitive matching
- **Done:** a distance slider (any, 1, 2, 5, 10, 15, 25, 50 or 100 km) that filters companies, and up to 25 km also the Nearby places.
- **Done:** searched-area border from OpenStreetMap (Nominatim): the area around the point, or else the named place nearby. When OpenStreetMap has only a point, the map draws an approximate circle sized to the place (village 1.5 km, town 4 km, city 10 km, district 30 km) and says so. A Border button hides or shows it. Google Maps data and satellite tracing aren't used: Google's terms don't allow taking its data onto another map, and imagery doesn't show administrative borders.
- **Phase 2:** recent searches (stored only on the device, with a Clear button).

### Company details
- **Done:**
  - company preview: logo, verification, rating, industry, address, distance, website, open roles, directions, profile link and share
  - full profile tabs: Overview, Internships, Jobs, Reviews, Photos, Locations
  - branches, with listings tied to a branch

### Directions
- **Done:**
  - car, bike and foot routes through OSRM, with up to 2 real alternatives
  - turn-by-turn steps
  - typical (not live) travel times, labelled as such
  - links out to an external navigation app
- **Phase 1:**
  - route comparison cards with fastest and shortest labels from the real numbers, plus main roads
  - in-app navigation: GPS only during a session, next turn, remaining distance, ETA, progress, voice, off-route rerouting and arrival
  - route share links
- **Missing:** multiple stops (OSRM supports waypoints) and search along a route.
- **Unavailable:**
  - Transit directions (no timetable data).
  - Avoid tolls, highways or ferries. The public FOSSGIS OSRM server doesn't advertise `exclude` classes, so the options stay hidden. If you run your own OSRM with exclude classes, set `ROUTER_URL`.
  - Live traffic. OSRM has none, and none is ever shown.

### Nearby
- **Done:** companies, internships and jobs near me, with 10–50 km radii, plus OSM offices.
- **Phase 2:** colleges, coworking spaces, libraries, hostels and stations from OpenStreetMap, using the same monthly import. PG accommodation is rarely tagged in OpenStreetMap, so it isn't listed separately.

### Reviews
- **Done:**
  - ratings and written reviews
  - company responses, "helpful" votes and reporting
  - moderation
  - verified experience (only applicants with a real application can review)
  - one review per company per student
  - Turnstile bot check
- **Missing:** review photos, and separate learning and work-environment ratings.

### Saved
- **Done:** saved internships and jobs.
- **Missing:** favourite companies, custom lists, recently viewed, saved routes and notes.

### Location and privacy
- **Done:** browser geolocation only on request, manual place selection, and a preferred city and radius in student preferences. Nothing is stored server-side.
- **Missing:** a home and college location preference.
- **Phase 1:** navigation tracks GPS only between Start and Exit, and nothing is sent anywhere except route requests.

### Contributions
- **Done:** claim an office (PlaceClaim, with admin approval), and company verification with admin review.
- **Missing:** suggest a missing company, a location correction or a branch, and report incorrect info. The generic `core.Report` model can be reused for this.

### Advanced
- **Done:** satellite and 3D buildings. Street-level imagery opens Google Street View or Mapillary through a link.
- **Done (Phase 6):** distance and area measurement (tap points; Undo, Clear, Area).
- **Missing:** a QR code for company locations.
- **Unavailable until configured:** weather and air quality (need an API key), offline maps, AI natural-language search, and in-map street view (needs a Mapillary token).

## Phases (all in pull request #11)

1. **Directions and navigation (done):** route comparison cards with fastest and shortest labels from real numbers and main roads, a share link, and live in-app navigation. Navigation covers next turn, time and distance left, arrival time, progress, a heading-up camera, voice, off-route rerouting, arrival, and the denied-permission state. GPS is used only while navigating.
2. **Discovery (done):**
   - recent searches (on the device, with Clear) and a map-centre coordinate display
   - an opportunity heatmap
   - nearby colleges, coworking spaces, libraries, hostels and stations from OpenStreetMap (`core.Amenity`, `/api/v1/geo/amenities/`, imported monthly by the OSM job)
3. **Saved and personal (done):**
   - favourite companies with notes
   - lists with notes (company, internship/job or any place), with a read-only share link
   - saved routes, home and college starting points, and recently viewed companies (on the device)
   - all synced through the student's account
4. **Contributions and reviews (done):**
   - suggest a missing company, a new branch, a location fix or wrong information, moderated by admins (Staff > Map suggestions). An approved location fix moves the office pin.
   - up to 4 workplace photos per review
   - the per-topic ratings already existed
5. **Routing extras (done):** up to 3 stops (one route, since OSRM has no alternatives with stops) and companies hiring along a route (PostGIS on the route line, 0.5–5 km).

6. **Map tools and smart search (done):**
   - right-click / long-press menu, dropped pins named from the nearest address, `?at=` share links, last map position remembered
   - measuring tool: distance (great-circle) and area
   - Layers panel: heatmap with opacity and legend, Terrain with shading, nearby-place legend, unavailable layers explained
   - smart search in the map box: "paid pharmacy internships in Vadodara", "Python internships within 10 km", "marketing jobs for freshers near me". A rule-based parser turns the sentence into the Internships/Jobs page filters, so every result comes from the database. No AI service is called.
   - voice search where the browser supports it (Chrome, Edge); the site's Permissions-Policy now allows the microphone for this site only
   - weather and air quality card (Open-Meteo) on a selected company, place or dropped pin. Off until `WEATHER_ENABLED=True`: Open-Meteo's free API is for non-commercial use; a commercial site needs their paid plan or a self-hosted Open-Meteo (`WEATHER_URL`, `AIR_QUALITY_URL`).

7. **City limits (done):** OpenStreetMap has many Indian cities (e.g. Vadodara) only as a point. For 25 cities the map draws the municipal corporation limit from DataMeet's Municipal Spatial Data (CC BY 4.0; credited on the map and in the Layers panel), built by `scripts/build_city_outlines.py` into `backend/data/city_outlines.geojson`. Some limits are older than recent expansions (Vadodara's is before 2020). Google's borders are not used: its terms forbid copying its data.

8. **Administrative borders (stage 1: Gujarat):**
   - Data: `scripts/build_admin_areas.py` turns the OpenStreetMap boundary relations from the monthly "OSM offices" job into `backend/data/osm/admin_areas.json.gz`; `import_admin_areas` loads it into `core.AdminArea` (PostGIS `geom` + GiST index) on boot. Each area stores source, licence, verification (community / municipal), dataset version, LGD code when tagged, and parents.
   - Coverage: states and districts for all of India; talukas (admin_level 6), city limits (8) and wards (9) for Gujarat only (`DETAIL_STATES` in the workflow adds more states). Plus DataMeet municipal limits for 25 cities.
   - API: `/geo/areas/?level=&bbox=` (outlines), `/geo/areas/<id>/` (type, parents, km², sub-areas, companies / internships / jobs inside, coverage), `/geo/areas/coverage/`; `area=<id>` filters `/companies/map/` and `/internships/` with PostGIS ST_Intersects.
   - Map: separate line and label layers per level with zoom bands (states always; districts from z5.5, talukas z8, city limits z9.5, wards z12.5), hover tint and an orange selected outline via feature-state, an area panel with "Show companies here" and links to Internships / Jobs filtered to the area. The Layers panel switches borders off.
   - Not yet: nationwide talukas, village and locality borders (not loaded: too many for this stage), vector tiles (GeoJSON by viewport is enough at this size).

9. **Official borders: Survey of India (stage 2):**
   - Source: the Survey of India's free Administrative Boundary Data Base (https://surveyofindia.gov.in/pages/administrative-boundary-data-base-abdb-): states, districts and sub-districts for all of India (1:50,000, harmonised with the Registrar General's census boundaries, with LGD codes), and villages for every state it has published (27 states and UTs as of December 2026). Data © Survey of India; credited on the map, in the Layers panel and on every village card.
   - Workflow "Survey of India borders" (monthly, or Actions → Run workflow): downloads the files (resuming when the government server cuts the connection), reprojects them with GDAL, and builds
     - `backend/data/soi/admin_areas.json.gz` (states, districts, sub-districts) through a pull request. `import_admin_areas` loads it together with the OpenStreetMap file: the official levels replace OpenStreetMap's, OpenStreetMap still supplies city limits and wards, and every area's parents are worked out from the borders.
     - `villages.pmtiles` (vector tiles, about 6 lakh villages and urban units), attached to the repository's `soi-villages` release. Villages are far too many for the free database, so `/geo/tiles/villages/{z}/{x}/{y}.pbf` reads single tiles out of that file with HTTP range requests (`VILLAGE_TILES_URL`).
   - Map: village borders from zoom 11, names from zoom 13; a tap shows the village's name, type (rural / urban / partly urban), sub-district, district, state and LGD code. Searching a village outlines its official border (red dashed line) instead of a circle.
   - Not covered by the Survey's free data: city limits and urban wards (the village files mark urban units but not municipal limits), and villages in the states the Survey hasn't published yet (Arunachal Pradesh, Assam, Himachal Pradesh, Jammu and Kashmir, Ladakh, Manipur, Meghalaya, Mizoram, Nagaland). Those keep the OpenStreetMap or built-up outlines.

### Still unavailable (no provider configured; never faked)
- **Routing:** transit directions, live traffic, and avoiding tolls, highways or ferries.
- **Map layers:** terrain and cycling/transit layers.
- **Other data services:** offline maps, an AI model for open-ended questions (smart search covers filter-style requests), and in-map street view (needs a Mapillary token). Weather is built but off until switched on (see Phase 6).
- **Live location sharing:** not built. It needs a consent and expiry design first.

### Known data limits
- Amenities appear after the monthly OSM job has run once with this change: GitHub → Actions → OSM offices → Run workflow, then merge its pull request.
- "Along this route" counts only companies with an exact office pin (head office or branch). Companies placed only at their city centre are left out on purpose.
