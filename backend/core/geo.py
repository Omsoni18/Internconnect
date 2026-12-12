"""Place search and turn-by-turn routes for the map, proxied through the API.

Why proxy instead of calling the services from the browser:
- one place to rate-limit and cache (the free OpenStreetMap services allow ~1 request/second),
- providers that need a secret key can be swapped in via environment variables,
- the browser never talks to third parties directly (simpler CSP, no user IPs shared).

Defaults: Photon (komoot) for search and reverse geocoding, FOSSGIS OSRM (routing.openstreetmap.de)
for car / bike / foot routes. No Google services are used.
Both are free community services meant for moderate use; for heavy traffic point
GEOCODER_URL / ROUTER_URL at your own Photon / OSRM servers or a paid provider.
"""
import functools
import hashlib
import json
import logging
import re
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from django.conf import settings
from django.core.cache import cache
from django.db import connection
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle

logger = logging.getLogger(__name__)
INDIA_BBOX = (68.0, 6.0, 97.5, 37.6)  # west, south, east, north
# OSRM profiles. The default FOSSGIS server (routing.openstreetmap.de) runs routed-car,
# routed-bike and routed-foot; a self-hosted OSRM needs one instance per profile (ROUTER_URL's
# {mode} placeholder picks it). No traffic data: durations are typical free-flow estimates.
MODES = {"car", "bike", "foot"}
MAX_STOPS = 3


class GeoThrottle(SimpleRateThrottle):
    scope = "geo"

    def get_cache_key(self, request, view):
        ident = request.user.pk if request.user.is_authenticated else self.get_ident(request)
        return self.cache_format % {"scope": self.scope, "ident": ident}


class GeoUnavailable(APIException):
    status_code = 503
    default_detail = "Maps service is busy. Please try again in a moment."


def _fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": f"InternConnect/1.0 (+{settings.FRONTEND_URL})",
                                               "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            return json.load(r)
    except urllib.error.HTTPError as exc:
        if exc.code == 400:  # OSRM answers 400 for "no route" style errors with a JSON body
            try:
                return json.load(exc)
            except Exception:
                pass
        logger.warning("geo service error %s for %s", exc.code, url.split("?")[0])
        raise GeoUnavailable()
    except Exception as exc:
        logger.warning("geo service unreachable: %s", exc)
        raise GeoUnavailable()


def _cached(key, seconds, fn):
    key = "geo:" + hashlib.sha256(key.encode()).hexdigest()
    hit = cache.get(key)
    if hit is not None:
        return hit
    value = fn()
    cache.set(key, value, seconds)
    return value


def _coord(raw, name):
    try:
        lat, lng = (float(x) for x in (raw or "").split(","))
    except ValueError:
        raise ValidationError({name: "Use lat,lng."})
    w, s, e, n = INDIA_BBOX
    if not (s <= lat <= n and w <= lng <= e):
        raise ValidationError({name: "Only places in India are supported."})
    return round(lat, 5), round(lng, 5)


# ------------------------------------------------------------------ search

def _label(p):
    street = " ".join(filter(None, [p.get("housenumber"), p.get("street")]))
    parts = [street, p.get("district") or p.get("locality"), p.get("city"), p.get("state")]
    seen, out = set(), []
    for part in parts:
        if part and part != p.get("name") and part not in seen:
            seen.add(part)
            out.append(part)
    return ", ".join(out)


_PLACE_AREA = {"city": "city", "town": "town", "village": "village", "hamlet": "village", "locality": "locality",
               "suburb": "locality", "neighbourhood": "locality", "quarter": "locality", "district": "district",
               "county": "district", "state_district": "district", "state": "state"}
# Photon's own level for boundaries (osm_value "administrative"): "district" there is a part of a city.
_PHOTON_LEVEL_AREA = {"city": "city", "county": "district", "state": "state", "district": "locality", "locality": "locality"}


def _area_kind(p):
    """Which kind of area a Photon result is (city, town, village, locality, district, state), or ""."""
    value, key = p.get("osm_value") or "", p.get("osm_key") or ""
    if key in ("place", "") and value in _PLACE_AREA:
        return _PLACE_AREA[value]
    if key == "boundary" or value == "administrative":
        return _PHOTON_LEVEL_AREA.get(p.get("type") or "", "")
    return ""


def _pincode(pin):
    """A 6-digit Indian PIN code -> the area it covers. Photon doesn't index postcodes well, so this
    asks Nominatim's structured postcode search (a full code only, never per keystroke: its usage
    policy forbids autocomplete), cached for 30 days."""
    url = f"{settings.BOUNDARY_URL.rstrip('/')}/search?" + urllib.parse.urlencode(
        {"postalcode": pin, "countrycodes": "in", "format": "jsonv2", "addressdetails": 1, "limit": 3})

    def run():
        out = []
        for hit in (_nominatim(url) or [])[:3]:
            try:
                lat_, lng_ = float(hit["lat"]), float(hit["lon"])
            except (KeyError, TypeError, ValueError):
                continue
            a = hit.get("address") or {}
            place = a.get("suburb") or a.get("city") or a.get("town") or a.get("village") or a.get("county") or ""
            out.append({"name": f"PIN {pin}" + (f" · {place}" if place else ""),
                        "label": ", ".join(x for x in (a.get("city") or a.get("town") or a.get("county"), a.get("state")) if x),
                        "lat": lat_, "lng": lng_, "type": "postcode", "area": "", "osm": ""})
        return out

    return _cached(url, 60 * 60 * 24 * 30, run)


@api_view(["GET"])
@permission_classes([AllowAny])
@throttle_classes([GeoThrottle])
def search(request):
    q = (request.query_params.get("q") or "").strip()[:120]
    if len(q) < 3:
        return Response({"results": []})
    if re.fullmatch(r"[1-9]\d{2}\s?\d{3}", q):
        return Response({"results": _pincode(q.replace(" ", ""))})
    params = {"q": q, "limit": 6, "lang": "en", "bbox": ",".join(map(str, INDIA_BBOX))}
    near = request.query_params.get("near")
    if near:
        lat, lng = _coord(near, "near")
        params.update({"lat": lat, "lon": lng})
    elif settings.GEOCODER_BIAS:
        # No user location: gently favour the home region (default Gujarat) within India.
        lat, lng = _coord(settings.GEOCODER_BIAS, "GEOCODER_BIAS")
        params.update({"lat": lat, "lon": lng, "zoom": 7, "location_bias_scale": 0.3})
    url = f"{settings.GEOCODER_URL}?{urllib.parse.urlencode(params)}"

    def run():
        data = _fetch(url)
        results = []
        for f in data.get("features", [])[:6]:
            p, (lng_, lat_) = f.get("properties", {}), f["geometry"]["coordinates"][:2]
            name = p.get("name") or " ".join(filter(None, [p.get("housenumber"), p.get("street")])) or p.get("city")
            if not name:
                continue
            osm = f"{(p.get('osm_type') or '')[:1].upper()}{p.get('osm_id') or ''}"
            results.append({"name": name, "label": _label(p), "lat": lat_, "lng": lng_,
                            "type": p.get("osm_value") or p.get("type") or "", "area": _area_kind(p),
                            "osm": osm if re.fullmatch(r"[NWR]\d+", osm) else ""})
        return results

    return Response({"results": _cached(url, 60 * 60 * 24, run)})


# ------------------------------------------------------------------ route

def _instruction(step):
    m = step.get("maneuver", {})
    kind, mod, name = m.get("type", ""), (m.get("modifier") or "").replace("_", " "), step.get("name") or ""
    onto = f" onto {name}" if name else ""
    if kind == "depart":
        return f"Head {_heading(m.get('bearing_after'))}" + (f" on {name}" if name else "")
    if kind == "arrive":
        return "Arrive at your destination" + (f", on the {mod}" if mod in ("left", "right") else "")
    if kind in ("roundabout", "rotary", "roundabout turn"):
        exit_ = m.get("exit")
        return f"At the roundabout, take the {_ordinal(exit_)} exit{onto}" if exit_ else f"Go through the roundabout{onto}"
    if kind in ("turn", "end of road"):
        if mod == "straight":
            return f"Continue straight{onto}"
        if mod == "uturn":
            return "Make a U-turn" + onto
        return f"Turn {mod}{onto}"
    if kind in ("on ramp", "off ramp"):
        return f"Take the ramp{(' on the ' + mod) if mod else ''}{onto}"
    if kind == "fork":
        return f"Keep {mod or 'ahead'} at the fork{onto}"
    if kind == "merge":
        return f"Merge{(' ' + mod) if mod else ''}{onto}"
    if kind in ("new name", "continue", "notification"):
        return f"Continue{(' ' + mod) if mod and mod != 'straight' else ''}{onto}"
    return f"Continue{onto}"


def _heading(b):
    if b is None:
        return "ahead"
    return ["north", "northeast", "east", "southeast", "south", "southwest", "west", "northwest"][int((b + 22.5) % 360 // 45)]


def _ordinal(n):
    return {1: "1st", 2: "2nd", 3: "3rd"}.get(n, f"{n}th")


@api_view(["GET"])
@permission_classes([AllowAny])
@throttle_classes([GeoThrottle])
def route(request):
    """Real road / path route between two points in India via OSRM, with up to 2 alternatives.

    Response: the best route's distance_m, duration_s, geometry (GeoJSON LineString) and steps,
    plus ``alternatives`` (same shape, without steps) when the router finds other reasonable routes.
    """
    o = _coord(request.query_params.get("from"), "from")
    d = _coord(request.query_params.get("to"), "to")
    mode = request.query_params.get("mode", "car")
    if mode not in MODES:
        raise ValidationError({"mode": "Use car, bike or foot."})
    # Up to 3 stops on the way: via=lat,lng;lat,lng
    via_raw = [v for v in (request.query_params.get("via") or "").split(";") if v.strip()]
    if len(via_raw) > MAX_STOPS:
        raise ValidationError({"via": f"Up to {MAX_STOPS} stops."})
    via = [_coord(v, "via") for v in via_raw]
    return _osrm(o, d, mode, via)


def _route(r, mode, with_steps):
    legs = r.get("legs", [])
    out = {"distance_m": round(r["distance"]), "duration_s": round(r["duration"]), "mode": mode,
           "geometry": r["geometry"], "summary": ""}
    names = [leg.get("summary", "") for leg in r.get("legs", []) if leg.get("summary")]
    out["summary"] = ", ".join(names)[:120]
    if with_steps:
        steps = []
        for leg_no, leg in enumerate(legs):
            for s in leg.get("steps", []):
                m = s.get("maneuver", {})
                loc = m.get("location") or [None, None]
                last_leg = leg_no == len(legs) - 1
                if (m.get("type") == "depart" and leg_no > 0):
                    continue  # leaving a stop: the next real manoeuvre follows
                text = _instruction(s) if (m.get("type") != "arrive" or last_leg) else f"Arrive at stop {leg_no + 1}"
                steps.append({"instruction": text, "distance_m": round(s.get("distance", 0)),
                              "duration_s": round(s.get("duration", 0)),
                              "type": m.get("type", ""), "modifier": m.get("modifier", ""),
                              "name": s.get("name") or s.get("ref") or "",
                              # where the manoeuvre happens [lng, lat]: used to say "in 300 m, turn left"
                              "location": [round(loc[0], 6), round(loc[1], 6)] if loc[0] is not None else None})
        out["steps"] = steps
        out["main_roads"] = _main_roads(steps)
    return out


def _main_roads(steps, limit=3):
    """Named roads covering the most distance on the route, longest first."""
    total = {}
    for s in steps:
        if s["name"]:
            total[s["name"]] = total.get(s["name"], 0) + s["distance_m"]
    return [name for name, _ in sorted(total.items(), key=lambda kv: -kv[1])[:limit]]


def _label_routes(routes):
    """Mark the fastest and the shortest route, from the router's own numbers (never invented)."""
    if len(routes) < 2:
        return
    fastest = min(range(len(routes)), key=lambda i: routes[i]["duration_s"])
    shortest = min(range(len(routes)), key=lambda i: routes[i]["distance_m"])
    for i, r in enumerate(routes):
        r["labels"] = (["fastest"] if i == fastest else []) + (["shortest"] if i == shortest else [])


def _osrm(o, d, mode, via=()):
    points = [o, *via, d]
    coords = ";".join(f"{p[1]},{p[0]}" for p in points)
    # OSRM only computes alternatives between two points; with stops there is exactly one route.
    url = (settings.ROUTER_URL.format(mode=mode, coords=coords)
           + f"?overview=full&geometries=geojson&steps=true&alternatives={'false' if via else '2'}")

    def run():
        data = _fetch(url)
        if data.get("code") != "Ok" or not data.get("routes"):
            return {"error": "No route found between these points."}
        best, *others = data["routes"][:3]
        result = _route(best, mode, with_steps=True)
        result["alternatives"] = [_route(r, mode, with_steps=True) for r in others]
        result["labels"] = []
        for r in result["alternatives"]:
            r["labels"] = []
        _label_routes([result, *result["alternatives"]])
        result["provider"] = "OSRM (OpenStreetMap data); typical times, no live traffic"
        result["stops"] = len(points) - 2
        result["legs"] = [{"distance_m": round(leg.get("distance", 0)), "duration_s": round(leg.get("duration", 0))}
                          for leg in best.get("legs", [])]
        return result

    result = _cached(url, 60 * 30, run)
    if "error" in result:
        raise ValidationError({"detail": result["error"]})
    return Response(result)


# ------------------------------------------------------------------ reverse geocoding

@api_view(["GET"])
@permission_classes([AllowAny])
@throttle_classes([GeoThrottle])
def reverse(request):
    """Nearest address for a point (Photon /reverse): used for "you are here" labels and pin pickers."""
    lat, lng = _coord(request.query_params.get("at"), "at")
    url = f"{settings.REVERSE_GEOCODER_URL}?{urllib.parse.urlencode({'lat': lat, 'lon': lng, 'lang': 'en', 'limit': 1})}"

    def run():
        feats = _fetch(url).get("features", [])
        if not feats:
            return None
        p = feats[0].get("properties", {})
        name = p.get("name") or " ".join(filter(None, [p.get("housenumber"), p.get("street")])) or p.get("city") or ""
        return {"name": name, "label": _label(p), "city": p.get("city") or p.get("county") or "",
                "state": p.get("state") or "", "postcode": p.get("postcode") or "", "lat": lat, "lng": lng}

    return Response({"result": _cached(url, 60 * 60 * 24, run)})


# ------------------------------------------------------------------ area outline

# Nominatim "zoom" = the address level of the area containing a point (OpenStreetMap admin levels).
BOUNDARY_ZOOM = {"state": 5, "district": 8, "city": 10, "town": 12, "village": 14, "locality": 14}
# When OpenStreetMap has no border at all, the map draws a circle of about this size, marked approximate.
APPROX_AREA_KM = {"state": None, "district": 30, "city": 10, "town": 4, "village": 1.5, "locality": 1.5}


def _nominatim(url):
    """Nominatim's usage policy allows at most 1 request/second from the whole app: wait for a slot."""
    import time
    for _ in range(20):
        if cache.add("geo:nominatim-slot", 1, timeout=1):
            break
        time.sleep(0.1)
    return _fetch(url)


@functools.lru_cache(maxsize=1)
def _city_outlines():
    """Municipal corporation limits for 25 Indian cities that OpenStreetMap has only as a point
    (built by scripts/build_city_outlines.py from DataMeet's Municipal Spatial Data, CC BY 4.0)."""
    path = Path(settings.BASE_DIR) / "data" / "city_outlines.geojson"
    try:
        return json.loads(path.read_text(encoding="utf-8"))["features"]
    except (OSError, ValueError, KeyError):
        return []


def _city_outline(name, lat, lng):
    for f in _city_outlines():
        p = f["properties"]
        w, s, e, n = p["bbox"]
        if any(_same_place(x, name) for x in p["names"]) and w - 0.05 <= lng <= e + 0.05 and s - 0.05 <= lat <= n + 0.05:
            return {"name": p["names"][0], "label": f"{p['names'][0]}, {p['state']}, India", "type": "city", "level": "city",
                    "bbox": p["bbox"], "geometry": f["geometry"], "source": p["source"]}
    return None


def _norm(name):
    return "".join(ch for ch in (name or "").lower() if ch.isalnum())


def _same_place(a, b):
    """'Kurla West' vs 'Kurla', 'Navi Mumbai' vs 'Navi Mumbai Municipal Corporation'."""
    a, b = _norm(a), _norm(b)
    return bool(a and b) and (a == b or a.startswith(b) or b.startswith(a))


def _area(data):
    geom = data.get("geojson") or {}
    if geom.get("type") not in ("Polygon", "MultiPolygon"):
        return None
    try:
        s, n, w, e = (float(x) for x in data["boundingbox"])
    except (KeyError, TypeError, ValueError):
        return None
    return {"name": data.get("name") or data.get("display_name", "").split(",")[0],
            "label": data.get("display_name", ""), "type": data.get("addresstype") or data.get("type") or "",
            "level": _level(data), "bbox": [w, s, e, n], "geometry": geom}


# What level an OpenStreetMap area is, from Nominatim's addresstype (or, failing that, place_rank):
# a city's own border must not be swapped for its district's, nor a district's for its state's.
_ADDRESS_LEVEL = {"state": "state", "union_territory": "state",
                  "state_district": "district", "district": "district",
                  "county": "subdistrict",  # Nominatim's name for India's admin_level 6 (taluka / tehsil)
                  "city": "city", "town": "city", "municipality": "city",
                  "village": "village", "hamlet": "village", "suburb": "village", "neighbourhood": "village",
                  "quarter": "village", "borough": "village", "city_district": "village", "locality": "village",
                  "isolated_dwelling": "village"}
_KIND_LEVEL = {"state": "state", "district": "district", "city": "city", "town": "city", "village": "village", "locality": "village"}


def _level(data):
    level = _ADDRESS_LEVEL.get(data.get("addresstype") or "")
    if level:
        return level
    try:
        rank = int(data.get("place_rank"))
    except (TypeError, ValueError):
        return ""
    return "state" if rank <= 9 else "district" if rank <= 13 else "city" if rank <= 17 else "village"


def _contains(area, lat, lng, slack=0.02):
    w, s, e, n = area["bbox"]
    return w - slack <= lng <= e + slack and s - slack <= lat <= n + slack


# Which imported border level (core.AdminArea) answers each searched kind.
_ADMIN_LEVEL_FOR_KIND = {"state": "state", "district": "district", "city": "municipality", "town": "municipality"}


def _india_outline():
    """India's outline: the imported states merged (official borders), simplified; cached a day."""
    hit = cache.get("geo:india-outline:v1")
    if hit is not None:
        return hit or None
    with connection.cursor() as cur:
        cur.execute("SELECT ST_AsGeoJSON(ST_SimplifyPreserveTopology(ST_Union(ST_Buffer(geom, 0.002)), 0.02), 4), "
                    "MIN(west), MIN(south), MAX(east), MAX(north) FROM core_adminarea WHERE level = 'state'")
        geo, w, s, e, n = cur.fetchone()
    result = {"name": "India", "label": "India", "type": "Country", "level": "country", "bbox": [w, s, e, n],
              "geometry": json.loads(geo), "source": "Survey of India (states merged)"} if geo else None
    cache.set("geo:india-outline:v1", result or {}, 60 * 60 * 24)
    return result


def _admin_area(kind, name, lat, lng):
    """The imported border (states, districts, talukas, city limits; see import_admin_areas) of the
    searched kind whose name matches and that contains the point."""
    from .models import AdminArea
    level = _ADMIN_LEVEL_FOR_KIND.get(kind)
    if not level or not name:
        return None
    with connection.cursor() as cur:
        cur.execute("SELECT id, name, geojson, west, south, east, north, source FROM core_adminarea WHERE level = %s "
                    "AND ST_Intersects(geom, ST_SetSRID(ST_MakePoint(%s, %s), 4326)) ORDER BY area_km2", [level, lng, lat])
        rows = cur.fetchall()
    for pk, aname, geo, w, s, e, n, source in rows:
        if _same_place(aname, name):
            return {"name": aname, "label": aname, "type": AdminArea.Level(level).label, "level": _KIND_LEVEL[kind],
                    "bbox": [w, s, e, n], "geometry": json.loads(geo), "source": source, "admin_area": pk}
    return None


# Built-up area: when OpenStreetMap has no border for a place (most villages and towns are mapped
# as a single point), its real extent on the ground is the land mapped around it as residential,
# commercial or industrial. Merged and outlined, that is the area people know as "the village".
BUILTUP_RADIUS_M = {"village": 1500, "locality": 1200, "town": 3500, "city": 9000}
BUILTUP_LANDUSE = "residential|commercial|retail|industrial"


def _builtup_area(kind, name, lat, lng):
    radius = BUILTUP_RADIUS_M.get(kind)
    if not radius:
        return None
    query = (f'[out:json][timeout:25];(way(around:{radius},{lat},{lng})["landuse"~"^({BUILTUP_LANDUSE})$"];);'
             "out geom 4000;")
    data = None
    for base in [u.strip() for u in settings.OVERPASS_URL.split(",") if u.strip()]:
        req = urllib.request.Request(f"{base}?" + urllib.parse.urlencode({"data": query}),
                                     headers={"User-Agent": f"InternConnect/1.0 (+{settings.FRONTEND_URL})"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.load(r)
            break
        except Exception as exc:  # busy or down: try the next server
            logger.warning("overpass unavailable for built-up area: %s", exc)
    if not data:
        return None
    polys = []
    for el in data.get("elements", []):
        pts = [(p["lon"], p["lat"]) for p in el.get("geometry") or []]
        if len(pts) >= 4 and pts[0] == pts[-1]:
            polys.append(json.dumps({"type": "Polygon", "coordinates": [pts]}))
    if not polys:
        return None
    # Merge blocks closer than ~120 m, keep the piece at (or nearest to) the place, smooth the edge.
    with connection.cursor() as cur:
        cur.execute(
            "WITH u AS (SELECT ST_Union(ST_Buffer(ST_MakeValid(ST_SetSRID(ST_GeomFromGeoJSON(x), 4326))::geography, 60)::geometry) g "
            "  FROM unnest(%s::text[]) x), "
            "parts AS (SELECT (ST_Dump(g)).geom p FROM u), "
            "pick AS (SELECT p FROM parts ORDER BY ST_Distance(p, ST_SetSRID(ST_MakePoint(%s, %s), 4326)) LIMIT 1), "
            "shape AS (SELECT ST_SimplifyPreserveTopology(ST_Buffer(p::geography, -30)::geometry, 0.00015) s FROM pick) "
            "SELECT ST_AsGeoJSON(s, 6), ST_XMin(s), ST_YMin(s), ST_XMax(s), ST_YMax(s), "
            "ST_Distance(s::geography, ST_SetSRID(ST_MakePoint(%s, %s), 4326)::geography) FROM shape",
            [polys, lng, lat, lng, lat])
        row = cur.fetchone()
    if not row or not row[0] or row[5] is None or row[5] > 1500:  # nothing built-up near the place itself
        return None
    geo, w, s, e, n, _dist = row
    return {"name": name, "label": f"{name} (built-up area)", "type": "built-up area", "level": _KIND_LEVEL[kind],
            "bbox": [round(w, 5), round(s, 5), round(e, 5), round(n, 5)], "geometry": json.loads(geo), "builtup": True,
            "source": "OpenStreetMap land use: the built-up area, not an official border"}


@api_view(["GET"])
@permission_classes([AllowAny])
@throttle_classes([GeoThrottle])
def boundary(request):
    """Outline (GeoJSON polygon) of the city, town, village, district or state at a point.

    ``at=lat,lng`` plus ``kind`` (city, town, village, locality, district, state) and, ideally, the
    searched ``name``. The border comes from OpenStreetMap (Nominatim): first the area of that level
    around the point; if that is missing or is a different place (a neighbouring suburb, the whole
    tehsil), the named place itself near the point. Only an area of the searched level counts: a
    city gets the city's border, never its district's. ``result`` is null when OpenStreetMap has no
    such border. Then, for a city, town, village or locality, its built-up area (OpenStreetMap land
    use, merged and outlined; marked ``builtup``). ``approx_km`` is kept for old clients.
    """
    lat, lng = _coord(request.query_params.get("at"), "at")
    kind = (request.query_params.get("kind") or "city").lower()
    if kind == "country":
        name = (request.query_params.get("name") or "").strip().lower()
        result = _india_outline() if name in ("india", "bharat", "भारत") else None
        return Response({"result": result, "approx_km": None})
    if kind not in BOUNDARY_ZOOM:
        raise ValidationError({"kind": f"Use one of: {', '.join(BOUNDARY_ZOOM)}."})
    name = (request.query_params.get("name") or "").strip()[:120]
    osm = (request.query_params.get("osm") or "").strip().upper()
    if osm and not re.fullmatch(r"[NWR]\d{1,12}", osm):
        raise ValidationError({"osm": "Use an OpenStreetMap id like R1950884."})
    base = settings.BOUNDARY_URL.rstrip("/")
    # Simplify big areas more (a state's full border is megabytes); ~90 m detail for towns and villages.
    threshold = {"state": 0.01, "district": 0.003}.get(kind, 0.0008)
    common = {"format": "jsonv2", "polygon_geojson": 1, "polygon_threshold": threshold, "accept-language": "en"}
    reverse_url = f"{base}/reverse?{urllib.parse.urlencode({'lat': lat, 'lon': lng, 'zoom': BOUNDARY_ZOOM[kind], **common})}"
    d = {"state": 3.0, "district": 0.8, "city": 0.25, "town": 0.25}.get(kind, 0.1)
    queries = [name] + ([f"{name} district"] if kind == "district" and "district" not in name.lower() else [])
    search_urls = [f"{base}/search?" + urllib.parse.urlencode({
        "q": q, "countrycodes": "in", "limit": 10, "bounded": 1,
        "viewbox": f"{lng - d},{lat + d},{lng + d},{lat - d}", **common}) for q in queries if q]
    want = _KIND_LEVEL[kind]

    lookup_url = f"{base}/lookup?" + urllib.parse.urlencode({"osm_ids": osm, **common}) if osm[:1] in ("W", "R") else ""

    def run():
        if lookup_url:
            # The exact area the user picked in search (a boundary relation or way): its real border.
            hits = _nominatim(lookup_url)
            area = _area(hits[0]) if isinstance(hits, list) and hits else None
            if area and _contains(area, lat, lng, slack=0.5):
                return area
        found = _area(_nominatim(reverse_url))
        if found and found["level"] == want and (not name or _same_place(found["name"], name)):
            return found
        # The reverse lookup gave nothing, another place, or another level (the district around a
        # city): look the place itself up by name nearby, at the level that was searched for.
        for url in search_urls:
            hits = _nominatim(url)
            for hit in hits if isinstance(hits, list) else []:
                area = _area(hit)
                if area and area["level"] == want and _same_place(area["name"], name) and _contains(area, lat, lng):
                    return area
        # Never show a different area's border (e.g. the district for a city): the map draws an
        # approximate circle instead.
        return None

    imported = _admin_area(kind, name, lat, lng)
    if imported:
        return Response({"result": imported, "approx_km": None})
    if kind in ("city", "town") and name:
        local = _city_outline(name, lat, lng)
        if local:
            return Response({"result": local, "approx_km": None})
    key = "v2|" + reverse_url + "|" + _norm(name) + "|" + osm  # v2: level-checked (older entries could be a district)
    try:
        result = _cached(key, 60 * 60 * 24 * 30, run)
    except GeoUnavailable:
        result = None
    if not result and kind in BUILTUP_RADIUS_M:
        # No border mapped: outline the place's built-up area instead of drawing a circle.
        result = _cached(f"builtup|{kind}|{lat:.4f},{lng:.4f}|{_norm(name)}", 60 * 60 * 24 * 30,
                         lambda: _builtup_area(kind, name or "This place", lat, lng))
    return Response({"result": result, "approx_km": None if result else APPROX_AREA_KM[kind]})


# ------------------------------------------------------------------ weather and air quality

# WMO weather interpretation codes (as used by Open-Meteo).
WEATHER_CODES = {0: "Clear sky", 1: "Mainly clear", 2: "Partly cloudy", 3: "Overcast", 45: "Fog", 48: "Fog",
                 51: "Light drizzle", 53: "Drizzle", 55: "Heavy drizzle", 56: "Freezing drizzle", 57: "Freezing drizzle",
                 61: "Light rain", 63: "Rain", 65: "Heavy rain", 66: "Freezing rain", 67: "Freezing rain",
                 71: "Light snow", 73: "Snow", 75: "Heavy snow", 77: "Snow grains", 80: "Light showers", 81: "Showers",
                 82: "Heavy showers", 85: "Snow showers", 86: "Snow showers", 95: "Thunderstorm", 96: "Thunderstorm with hail",
                 99: "Thunderstorm with hail"}


def _aqi_label(aqi):
    # US AQI bands.
    for top, label in ((50, "Good"), (100, "Moderate"), (150, "Unhealthy for sensitive groups"), (200, "Unhealthy"),
                       (300, "Very unhealthy")):
        if aqi <= top:
            return label
    return "Hazardous"


@api_view(["GET"])
@permission_classes([AllowAny])
@throttle_classes([GeoThrottle])
def weather(request):
    """Current weather and air quality at ``at=lat,lng`` from Open-Meteo, cached for 30 minutes.

    ``{"enabled": false}`` when WEATHER_ENABLED is off, so the map shows nothing rather than guessing.
    Air quality is optional: if that service fails, the weather is still returned.
    """
    if not settings.WEATHER_ENABLED:
        return Response({"enabled": False})
    lat, lng = _coord(request.query_params.get("at"), "at")
    lat, lng = round(lat, 2), round(lng, 2)  # ~1 km: shares the cache between nearby requests
    w_url = f"{settings.WEATHER_URL}?" + urllib.parse.urlencode({
        "latitude": lat, "longitude": lng, "timezone": "Asia/Kolkata",
        "current": "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,weather_code,wind_speed_10m"})
    a_url = f"{settings.AIR_QUALITY_URL}?" + urllib.parse.urlencode({
        "latitude": lat, "longitude": lng, "timezone": "Asia/Kolkata", "current": "us_aqi,pm2_5,pm10"})

    def run():
        cur = (_fetch(w_url) or {}).get("current") or {}
        if "temperature_2m" not in cur:
            raise GeoUnavailable()
        out = {"time": cur.get("time"), "temperature_c": cur.get("temperature_2m"), "feels_like_c": cur.get("apparent_temperature"),
               "humidity": cur.get("relative_humidity_2m"), "precipitation_mm": cur.get("precipitation"),
               "wind_kmh": cur.get("wind_speed_10m"), "code": cur.get("weather_code"),
               "summary": WEATHER_CODES.get(cur.get("weather_code"), ""), "air": None, "source": "Open-Meteo"}
        try:
            air = (_fetch(a_url) or {}).get("current") or {}
            if air.get("us_aqi") is not None:
                out["air"] = {"us_aqi": air["us_aqi"], "label": _aqi_label(air["us_aqi"]), "pm2_5": air.get("pm2_5"), "pm10": air.get("pm10")}
        except GeoUnavailable:
            pass
        return out

    return Response({"enabled": True, "result": _cached(w_url, 30 * 60, run)})
