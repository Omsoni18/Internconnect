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
- **Phase 2:** a coordinate display (map centre, click to copy).

### Layers
- **Done:** Standard, Light, Dark and Satellite (hybrid, with roads), 3D tilt with buildings, company pins and other offices (OSM places).
- **Phase 2:** an opportunity heatmap, weighted by open internships and jobs.
- **Unavailable:** terrain (needs an elevation tile source), transit lines (no GTFS for India), cycling layer (no cycle-tile source) and live traffic (no traffic provider).

### Search
- **Done:**
  - company name search
  - city, town and village search (5.5 lakh GeoNames places)
  - address and PIN search via Photon
  - nearby search (PostGIS)
  - radius filters
  - category and industry filters
  - word-start and accent-insensitive matching
- **Done:** 5, 10, 25, 50 and 100 km radius options.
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
- **Missing:** distance measurement, and a QR code for company locations.
- **Unavailable until configured:** weather and air quality (need an API key), offline maps, AI natural-language search, and in-map street view (needs a Mapillary token).

## Phases

1. **Directions and navigation (this phase):** route comparison, share links, live in-app navigation with voice, rerouting and arrival, and step locations in the API.
2. **Discovery:** recent searches, 5 and 100 km radii, coordinate display, a density heatmap of our own listings, and nearby colleges, coworking, libraries, PGs and stations from OSM.
3. **Saved and personal:** favourite companies, lists with notes, recently viewed, saved routes, and home and college locations.
4. **Contributions and reviews:** suggest a company, branch or correction, review photos, and extra rating dimensions.
5. **Routing extras:** multiple stops, search along a route, and route preferences when a router that supports them is configured.
