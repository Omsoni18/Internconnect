"""Every Indian state, district, city, town and village: type-to-search API for forms and the map.

Places live in ``core.City`` (curated major cities + the GeoNames gazetteer, see
``import_india_places``). Search is a prefix match on an indexed UPPER(name).
"""
from django.core.cache import cache
from django.db.models import Case, F, IntegerField, Value, When
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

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
        out = sorted(set(City.objects.values_list("state", flat=True).distinct()))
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
        limit = max(1, min(int(qp.get("limit", 20)), 50))
    except ValueError:
        limit = 20
    if len(q) < 2 and not (state and district):
        raise ValidationError({"q": "Type at least 2 letters of the place name."})
    qs = City.objects.all()
    if q:
        qs = qs.filter(name__istartswith=q)
    if state:
        qs = qs.filter(state__iexact=state)
    if district:
        qs = qs.filter(district__iexact=district)
    if qp.get("kind") in City.Kind.values:
        qs = qs.filter(kind=qp["kind"])
    if qp.get("major") in ("1", "true"):
        qs = qs.filter(is_major=True)
    rank = Case(*[When(kind=k, then=Value(v)) for k, v in KIND_RANK.items()], default=Value(9),
                output_field=IntegerField())
    exact = Case(When(name__iexact=q, then=Value(0)), default=Value(1), output_field=IntegerField()) if q else Value(0)
    qs = qs.annotate(_exact=exact, _rank=rank).order_by(
        "_exact", "-is_major", "_rank", F("population").desc(nulls_last=True), "name")
    return _cached(Response({"results": [place_json(c) for c in qs[:limit]]}), 60 * 60)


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
        out = sorted(d for d in set(City.objects.filter(state__iexact=state).exclude(district="")
                                    .values_list("district", flat=True).distinct()) if d)
        cache.set(key, out, 60 * 60)
    return _cached(Response({"state": state, "results": out}), 60 * 60)
