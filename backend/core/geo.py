"""Place search and turn-by-turn routes for the map, proxied through the API.

Why proxy instead of calling the services from the browser:
- one place to rate-limit and cache (the free OpenStreetMap services allow ~1 request/second),
- providers that need a secret key can be swapped in via environment variables,
- the browser never talks to third parties directly (simpler CSP, no user IPs shared).

Defaults: Photon (komoot) for search, FOSSGIS OSRM (routing.openstreetmap.de) for routes.
Both are free community services meant for moderate use; for heavy traffic point
GEOCODER_URL / ROUTER_URL at your own Photon / OSRM servers or a paid provider.
"""
import hashlib
import json
import logging
import urllib.error
import urllib.parse
import urllib.request

from django.conf import settings
from django.core.cache import cache
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle

logger = logging.getLogger(__name__)
INDIA_BBOX = (68.0, 6.0, 97.5, 37.6)  # west, south, east, north
MODES = {"car", "two_wheeler", "bike", "foot", "transit"}
# With GOOGLE_MAPS_API_KEY these modes use Google (live traffic, two-wheeler routes, public transport);
# the rest (and everything without a key) use the free OSRM server.
GOOGLE_MODES = {"car": "DRIVE", "two_wheeler": "TWO_WHEELER", "transit": "TRANSIT"}
GOOGLE_ROUTES_URL = "https://routes.googleapis.com/directions/v2:computeRoutes"
GOOGLE_FIELDS = ",".join([
    "routes.distanceMeters", "routes.duration", "routes.staticDuration", "routes.polyline.geoJsonLinestring",
    "routes.legs.steps.distanceMeters", "routes.legs.steps.staticDuration", "routes.legs.steps.travelMode",
    "routes.legs.steps.navigationInstruction", "routes.legs.steps.transitDetails",
])
VEHICLE = {"BUS": "bus", "INTERCITY_BUS": "bus", "TROLLEYBUS": "bus", "SUBWAY": "metro", "METRO_RAIL": "metro",
           "HEAVY_RAIL": "train", "COMMUTER_TRAIN": "train", "RAIL": "train", "HIGH_SPEED_TRAIN": "train",
           "LONG_DISTANCE_TRAIN": "train", "TRAM": "tram", "LIGHT_RAIL": "tram", "MONORAIL": "metro",
           "FERRY": "ferry", "SHARE_TAXI": "shared taxi"}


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


@api_view(["GET"])
@permission_classes([AllowAny])
@throttle_classes([GeoThrottle])
def search(request):
    q = (request.query_params.get("q") or "").strip()[:120]
    if len(q) < 3:
        return Response({"results": []})
    params = {"q": q, "limit": 6, "lang": "en", "bbox": ",".join(map(str, INDIA_BBOX))}
    near = request.query_params.get("near")
    if near:
        lat, lng = _coord(near, "near")
        params.update({"lat": lat, "lon": lng})
    url = f"{settings.GEOCODER_URL}?{urllib.parse.urlencode(params)}"

    def run():
        data = _fetch(url)
        results = []
        for f in data.get("features", [])[:6]:
            p, (lng_, lat_) = f.get("properties", {}), f["geometry"]["coordinates"][:2]
            name = p.get("name") or " ".join(filter(None, [p.get("housenumber"), p.get("street")])) or p.get("city")
            if not name:
                continue
            results.append({"name": name, "label": _label(p), "lat": lat_, "lng": lng_,
                            "type": p.get("osm_value") or p.get("type") or ""})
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
    o = _coord(request.query_params.get("from"), "from")
    d = _coord(request.query_params.get("to"), "to")
    mode = request.query_params.get("mode", "car")
    if mode not in MODES:
        raise ValidationError({"mode": "Use car, bike, foot or transit."})
    if mode in GOOGLE_MODES and (settings.GOOGLE_MAPS_API_KEY or mode != "car"):
        try:
            return _google(o, d, mode)
        except GeoUnavailable:
            # Google refused (invalid/demo key, billing off, quota) or is down: road modes fall back
            # to the free router so directions keep working; transit has no free equivalent.
            if mode == "transit":
                raise
            logger.warning("google routes unavailable; falling back to OSRM for %s", mode)
            resp = _osrm(o, d, "car")
            resp.data = {**resp.data, "mode": mode, "fallback": True}
            return resp
    return _osrm(o, d, mode)


def _osrm(o, d, mode):
    coords = f"{o[1]},{o[0]};{d[1]},{d[0]}"
    url = settings.ROUTER_URL.format(mode=mode, coords=coords) + "?overview=full&geometries=geojson&steps=true"

    def run():
        data = _fetch(url)
        if data.get("code") != "Ok" or not data.get("routes"):
            return {"error": "No route found between these points."}
        r = data["routes"][0]
        steps = []
        for leg in r.get("legs", []):
            for s in leg.get("steps", []):
                steps.append({"instruction": _instruction(s), "distance_m": round(s.get("distance", 0)),
                              "duration_s": round(s.get("duration", 0)),
                              "type": s.get("maneuver", {}).get("type", ""),
                              "modifier": s.get("maneuver", {}).get("modifier", "")})
        return {"distance_m": round(r["distance"]), "duration_s": round(r["duration"]), "mode": mode,
                "geometry": r["geometry"], "steps": steps}

    result = _cached(url, 60 * 30, run)
    if "error" in result:
        raise ValidationError({"detail": result["error"]})
    return Response(result)


# ------------------------------------------------------------------ public transport (Google Routes API)

def _secs(v):
    try:
        return round(float(str(v or "0s").rstrip("s")))
    except ValueError:
        return 0


def _transit_step(st):
    td = st.get("transitDetails")
    if not td:
        text = (st.get("navigationInstruction") or {}).get("instructions") or "Walk"
        return {"instruction": text, "distance_m": st.get("distanceMeters", 0), "duration_s": _secs(st.get("staticDuration")),
                "type": "walk", "modifier": ""}
    line = td.get("transitLine", {})
    vehicle = VEHICLE.get((line.get("vehicle") or {}).get("type", ""), "transit")
    name = line.get("nameShort") or line.get("name") or vehicle.title()
    stops = td.get("stopDetails", {})
    dep = (stops.get("departureStop") or {}).get("name", "")
    arr = (stops.get("arrivalStop") or {}).get("name", "")
    n = td.get("stopCount")
    text = f"Take {vehicle} {name}" + (f" towards {td['headsign']}" if td.get("headsign") else "")
    text += f" from {dep}" if dep else ""
    text += f" to {arr}" if arr else ""
    text += f" ({n} stop{'s' if n != 1 else ''})" if n else ""
    return {"instruction": text, "distance_m": st.get("distanceMeters", 0), "duration_s": _secs(st.get("staticDuration")),
            "type": vehicle, "modifier": "", "line": name, "line_color": line.get("color", ""),
            "departure_time": (td.get("localizedValues") or {}).get("departureTime", {}).get("time", {}).get("text", "")}


def _nav_step(st):
    nav = st.get("navigationInstruction") or {}
    man = (nav.get("maneuver") or "").lower()
    kind = "depart" if man == "depart" else "roundabout" if "roundabout" in man else "turn"
    return {"instruction": nav.get("instructions") or "Continue", "distance_m": st.get("distanceMeters", 0),
            "duration_s": _secs(st.get("staticDuration")), "type": kind, "modifier": man.replace("_", " ")}


def _google(o, d, mode):
    if not settings.GOOGLE_MAPS_API_KEY:
        raise ValidationError({"mode": "This travel mode isn't enabled on this site."})
    # Round to ~100 m and to the current 10-minute window so nearby requests share the cache.
    import time
    window = int(time.time() // 600)
    key = f"g:{mode}:{round(o[0], 3)},{round(o[1], 3)}:{round(d[0], 3)},{round(d[1], 3)}:{window}"
    body = {
        "origin": {"location": {"latLng": {"latitude": o[0], "longitude": o[1]}}},
        "destination": {"location": {"latLng": {"latitude": d[0], "longitude": d[1]}}},
        "travelMode": GOOGLE_MODES[mode], "polylineEncoding": "GEO_JSON_LINESTRING", "languageCode": "en-IN",
        "units": "METRIC",
    }
    if mode != "transit":
        body["routingPreference"] = "TRAFFIC_AWARE"  # live traffic for car / two-wheeler

    def run():
        req = urllib.request.Request(GOOGLE_ROUTES_URL, data=json.dumps(body).encode(), method="POST", headers={
            "Content-Type": "application/json", "X-Goog-Api-Key": settings.GOOGLE_MAPS_API_KEY,
            "X-Goog-FieldMask": GOOGLE_FIELDS})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                data = json.load(r)
        except Exception as exc:
            logger.warning("google routes error: %s", exc)
            raise GeoUnavailable()
        routes = data.get("routes") or []
        if not routes:
            return {"error": "No public transport route found. Try another starting point or travel mode."
                    if mode == "transit" else "No route found between these points."}
        r = routes[0]
        raw = [st for leg in r.get("legs", []) for st in leg.get("steps", [])]
        if mode != "transit":
            steps = [_nav_step(st) for st in raw]
            steps.append({"instruction": "Arrive at your destination", "distance_m": 0, "duration_s": 0,
                          "type": "arrive", "modifier": ""})
            total, static = _secs(r.get("duration")), _secs(r.get("staticDuration"))
            return {"distance_m": r.get("distanceMeters", 0), "duration_s": total, "mode": mode,
                    "traffic_delay_s": max(0, total - static) if static else 0, "live_traffic": True,
                    "geometry": (r.get("polyline") or {}).get("geoJsonLinestring")
                    or {"type": "LineString", "coordinates": [[o[1], o[0]], [d[1], d[0]]]},
                    "steps": steps, "attribution": "Directions © Google"}
        steps = [_transit_step(st) for st in raw]
        # Merge consecutive walking steps into one line for readability.
        merged = []
        for st in steps:
            if merged and st["type"] == "walk" and merged[-1]["type"] == "walk":
                merged[-1]["distance_m"] += st["distance_m"]
                merged[-1]["duration_s"] += st["duration_s"]
                continue
            merged.append(st)
        for st in merged:
            if st["type"] == "walk" and st["instruction"] and not st["instruction"].lower().startswith("walk"):
                st["instruction"] = f"Walk: {st['instruction']}"
        return {"distance_m": r.get("distanceMeters", 0), "duration_s": _secs(r.get("duration")), "mode": "transit",
                "geometry": (r.get("polyline") or {}).get("geoJsonLinestring")
                or {"type": "LineString", "coordinates": [[o[1], o[0]], [d[1], d[0]]]},
                "steps": merged, "attribution": "Directions © Google"}

    result = _cached(key, 60 * 10, run)
    if "error" in result:
        raise ValidationError({"detail": result["error"]})
    return Response(result)
