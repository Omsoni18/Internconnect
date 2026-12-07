"""Every Indian state, district, city, town and village: type-to-search API for forms and the map.

Places live in ``core.City`` (curated major cities + the GeoNames gazetteer, see
``import_india_places``). Search is a prefix match on an indexed UPPER(name).
"""
import os

from django.conf import settings
from django.core.cache import cache
from django.db.models import Case, F, IntegerField, Value, When
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from . import turnstile
from .models import City

KIND_RANK = {City.Kind.CITY: 0, City.Kind.TOWN: 1, City.Kind.LOCALITY: 2, City.Kind.VILLAGE: 3}


def place_json(c):
    return {"id": c.id, "name": c.name, "district": c.district, "state": c.state, "kind": c.kind,
            "label": str(c), "population": c.population, "is_major": c.is_major,
            "lat": float(c.latitude), "lng": float(c.longitude)}


def states():
    """All states and union territories that have places (cached: the set rarely changes)."""
    out = cache.get("geo:states")
    if out is None:
        # order_by() drops City's default ordering by name: with it, DISTINCT ran over (state, name),
        # i.e. every one of ~550,000 places, which made the first page load take minutes after a restart.
        out = sorted(City.objects.order_by("state").values_list("state", flat=True).distinct())  # Python order, as before
        cache.set("geo:states", out, 60 * 60)
    return out


def _cached(resp, seconds):
    from accounts.api import _public_cache
    return _public_cache(resp, seconds)


@api_view(["GET"])
@permission_classes([AllowAny])
def search(request):
    """Places whose name starts with ``q`` (≥ 2 letters), best matches first: exact name, then
    cities, towns, localities, villages, then by population. Optional state / district / kind filters.
    Without ``q``, ``state`` + ``district`` lists that district's places."""
    qp = request.query_params
    q = (qp.get("q") or "").strip()[:60]
    state, district = (qp.get("state") or "").strip(), (qp.get("district") or "").strip()
    try:
        limit = max(1, min(int(qp.get("limit", 20)), 100))
        offset = max(0, min(int(qp.get("offset", 0)), 100_000))
    except ValueError:
        limit, offset = 20, 0
    if len(q) < 2 and not (state and district):
        raise ValidationError({"q": "Type at least 2 letters of the place name."})
    base = City.objects.all()
    if state:
        base = base.filter(state__iexact=state)
    if district:
        base = base.filter(district__iexact=district)
    if qp.get("kind") in City.Kind.values:
        base = base.filter(kind=qp["kind"])
    if qp.get("major") in ("1", "true"):
        base = base.filter(is_major=True)
    qs = base.filter(name__istartswith=q) if q else base
    rank = Case(*[When(kind=k, then=Value(v)) for k, v in KIND_RANK.items()], default=Value(9),
                output_field=IntegerField())
    exact = Case(When(name__iexact=q, then=Value(0)), default=Value(1), output_field=IntegerField()) if q else Value(0)
    order = ("_exact", "-is_major", "_rank", F("population").desc(nulls_last=True), "name")
    if not q:  # browsing a district: cities and towns first, then A-Z
        order = ("_exact", "_rank", "name")
    rows = list(qs.annotate(_exact=exact, _rank=rank).order_by(*order)[offset:offset + limit])
    if q and not offset and len(rows) < limit:
        # Also match a later word: "mumbai" -> "Navi Mumbai", "nagar" -> "Ram Nagar".
        more = (base.filter(name__icontains=f" {q}").exclude(pk__in=[c.pk for c in rows])
                .annotate(_rank=rank).order_by("-is_major", "_rank", F("population").desc(nulls_last=True), "name"))
        rows += list(more[: limit - len(rows)])
    out = {"results": [place_json(c) for c in rows]}
    if not q:
        out["count"] = qs.count()
    return _cached(Response(out), 60 * 60)


@api_view(["GET"])
@permission_classes([AllowAny])
def detail(request, pk):
    return _cached(Response(place_json(get_object_or_404(City, pk=pk))), 60 * 60 * 24)


@api_view(["GET"])
@permission_classes([AllowAny])
def state_list(request):
    return _cached(Response({"results": states()}), 60 * 60)


@api_view(["GET"])
@permission_classes([AllowAny])
def district_list(request):
    state = (request.query_params.get("state") or "").strip()
    if not state:
        raise ValidationError({"state": "Choose a state."})
    key = f"geo:districts:{state.lower()}"
    out = cache.get(key)
    if out is None:
        out = sorted(d for d in City.objects.filter(state__iexact=state).exclude(district="").order_by("district")
                     .values_list("district", flat=True).distinct() if d)
        cache.set(key, out, 60 * 60)
    return _cached(Response({"state": state, "results": out}), 60 * 60)


@api_view(["GET"])
@permission_classes([AllowAny])
def data_status(request):
    """Progress of the background reference-data imports (no personal data): India places and
    OpenStreetMap offices. Lets the owner check the imports without opening the server logs."""
    from companies.models import CompanyPlace
    from .models import DataImport
    notes = {d.key: {"note": d.note, "at": d.finished_at} for d in DataImport.objects.all()}
    majors = City.objects.filter(is_major=True)
    resp = Response({
        "places": City.objects.count(),
        "places_import": notes.get("geonames-in") and {"finished": True, **notes["geonames-in"]}
        or notes.get("geonames-in-progress") or {"finished": False, "note": "not started"},
        "offices": CompanyPlace.objects.filter(is_hidden=False).count(),
        "office_cities_done": majors.filter(osm_imported_at__isnull=False).count(),
        "office_cities_total": majors.count(),
        "office_import_now": notes.get("osm-progress"),
        "office_import_last_error": notes.get("osm-last-error"),
        "version": (os.environ.get("RENDER_GIT_COMMIT") or "")[:7] or None,
        # Which Cloudflare features are on (no secrets, just yes/no and the last bucket check).
        "turnstile": turnstile.enabled(),
        "weather": settings.WEATHER_ENABLED,
        "storage": {"backend": "s3" if settings.USE_S3 else "local disk",
                    "check": notes.get("storage-check")},
    })
    resp["Cache-Control"] = "no-store"
    return resp


# ------------------------------------------------------------------ nearby amenities

@api_view(["GET"])
@permission_classes([AllowAny])
def amenities(request):
    """Colleges, coworking spaces, libraries, hostels and stations from OpenStreetMap.

    Either ``bbox=west,south,east,north`` (map viewport, at most ~1.5° across) or
    ``near=lat,lng&radius_km=5..100`` (sorted nearest first, with distance_km). ``kinds`` filters
    by type (comma-separated). At most 300 results.
    """
    from core.models import Amenity
    from core.spatial import DistanceKm, DWithin, InEnvelope, field_point, parse_point, parse_radius, point

    qs = Amenity.objects.all()
    kinds = [k for k in (request.query_params.get("kinds") or "").split(",") if k]
    if kinds:
        bad = set(kinds) - set(Amenity.Kind.values)
        if bad:
            raise ValidationError({"kinds": f"Unknown: {', '.join(sorted(bad))}."})
        qs = qs.filter(kind__in=kinds)
    bbox, near = request.query_params.get("bbox"), request.query_params.get("near")
    if near:
        try:
            lat, lng = parse_point(near)
            km = parse_radius(request.query_params.get("radius_km"), default=10)
        except ValueError as exc:
            raise ValidationError({"near": str(exc) or "Use lat,lng inside India."})
        here = point(lat, lng)
        qs = qs.filter(DWithin(field_point(), here, km)).annotate(distance_km=DistanceKm(field_point(), here)).order_by("distance_km")
    elif bbox:
        try:
            w, s, e, n = (float(x) for x in bbox.split(","))
        except ValueError:
            raise ValidationError({"bbox": "Use west,south,east,north."})
        if not (w < e and s < n) or (e - w) > 1.5 or (n - s) > 1.5:
            return Response({"results": [], "zoom_in": True})
        qs = qs.filter(InEnvelope(field_point(), w, s, e, n))
    else:
        raise ValidationError({"detail": "Give bbox= or near=."})
    rows = []
    for a in qs[:300]:
        row = {"id": a.pk, "kind": a.kind, "kind_label": a.get_kind_display(), "name": a.name, "address": a.address,
               "website": a.website, "lat": float(a.latitude), "lng": float(a.longitude)}
        if near:
            row["distance_km"] = round(a.distance_km, 2)
        rows.append(row)
    return Response({"results": rows, "zoom_in": False})
