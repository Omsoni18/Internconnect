"""Administrative borders for the map: states, districts, talukas, city limits and wards.

GET /geo/areas/?level=district&bbox=w,s,e,n   GeoJSON outlines of one or more levels in view
GET /geo/areas/<id>/                          one area: type, parents, size, sub-areas, opportunities
GET /geo/areas/coverage/                      which levels exist, and for which states

States, districts and sub-districts come from the Survey of India (official), city limits and
wards from OpenStreetMap (ODbL) and DataMeet municipal data (CC BY 4.0), imported by
``import_admin_areas``; each area carries its source, licence, verification and dataset version.
Nothing is generated: where a level has no data the API says so (``coverage``).
"""
import json

from django.db import connection
from django.db.models import Count, Exists, OuterRef, Q
from django.shortcuts import get_object_or_404
from rest_framework.decorators import api_view, permission_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from .models import AdminArea, DataImport

LEVELS = list(AdminArea.Level.values)
LEVEL_LABEL = dict(AdminArea.Level.choices)
# Largest bounding box (in square degrees) each level may be asked for at once, so a far zoomed-out
# map never pulls every taluka or ward of the country.
MAX_BOX = {"state": 10_000, "district": 400, "subdistrict": 30, "municipality": 12, "ward": 2}
MAX_FEATURES = 1500


def _cache(resp, seconds):
    resp["Cache-Control"] = f"public, max-age={seconds}"
    return resp


def _bbox(raw):
    try:
        w, s, e, n = (float(x) for x in (raw or "").split(","))
    except ValueError:
        raise ValidationError({"bbox": "Use bbox=west,south,east,north."})
    if not (-180 <= w < e <= 180 and -90 <= s < n <= 90):
        raise ValidationError({"bbox": "Invalid bounding box."})
    return w, s, e, n


@api_view(["GET"])
@permission_classes([AllowAny])
def area_shapes(request):
    levels = [x for x in (request.query_params.get("level") or "state").split(",") if x]
    bad = [x for x in levels if x not in LEVELS]
    if bad:
        raise ValidationError({"level": f"Use: {', '.join(LEVELS)}."})
    w, s, e, n = _bbox(request.query_params.get("bbox") or "60,5,100,38")
    box = (e - w) * (n - s)
    levels = [lvl for lvl in levels if box <= MAX_BOX[lvl]]  # too far out for this level: skip it
    features, truncated = [], False
    if levels:
        with connection.cursor() as cur:
            cur.execute(
                "SELECT id, level, name, geojson FROM core_adminarea "
                "WHERE level = ANY(%s) AND geom && ST_MakeEnvelope(%s, %s, %s, %s, 4326) "
                "ORDER BY area_km2 DESC NULLS LAST LIMIT %s",
                [levels, w, s, e, n, MAX_FEATURES + 1])
            rows = cur.fetchall()
        truncated = len(rows) > MAX_FEATURES
        for pk, level, name, geo in rows[:MAX_FEATURES]:
            features.append(f'{{"type":"Feature","id":{pk},"properties":{json.dumps({"id": pk, "level": level, "name": name})},'
                            f'"geometry":{geo}}}')
    body = f'{{"type":"FeatureCollection","levels":{json.dumps(levels)},"truncated":{json.dumps(truncated)},' \
           f'"features":[{",".join(features)}]}}'
    from django.http import HttpResponse
    resp = HttpResponse(body, content_type="application/json")
    return _cache(resp, 60 * 60 * 6)


def _brief(a):
    return {"id": a.id, "name": a.name, "level": a.level, "level_label": LEVEL_LABEL[a.level]} if a else None


def companies_in_area(area_id):
    """Verified companies with their headquarters pin, a branch, or (without a pin) their city
    centre inside the area."""
    from companies.models import CompanyBranch, CompanyProfile
    from core.spatial import InArea, field_point
    branch_in = CompanyBranch.objects.filter(company=OuterRef("pk")).filter(InArea(field_point(), area_id))
    return (CompanyProfile.objects.filter(is_verified=True, is_suspended=False, user__is_active=True)
            .filter(Q(latitude__isnull=False, longitude__isnull=False) & Q(InArea(field_point(), area_id))
                    | Q(latitude__isnull=True, city__isnull=False) & Q(InArea(field_point("city__"), area_id))
                    | Q(Exists(branch_in))))


@api_view(["GET"])
@permission_classes([AllowAny])
def area_detail(request, pk):
    from internships.models import Internship
    a = get_object_or_404(AdminArea.objects.select_related("parent", "state", "district"), pk=pk)
    companies = companies_in_area(a.id)
    live = Internship.objects.live().filter(company__in=companies.values("pk"))
    roles = live.aggregate(internships=Count("id", filter=Q(kind="internship")), jobs=Count("id", filter=Q(kind="job")))
    children = list(AdminArea.objects.filter(parent=a).order_by("level", "name")[:400])
    # Which finer levels have data inside this area (so the map can say "wards not available yet").
    inside = AdminArea.objects.filter(Q(state=a) | Q(district=a) | Q(parent=a)) if a.level in ("state", "district") \
        else AdminArea.objects.filter(parent=a)
    have = set(inside.values_list("level", flat=True).distinct())
    finer = LEVELS[LEVELS.index(a.level) + 1:]
    return _cache(Response({
        "id": a.id, "name": a.name, "name_local": a.name_local, "level": a.level, "level_label": LEVEL_LABEL[a.level],
        "parent": _brief(a.parent), "state": _brief(a.state), "district": _brief(a.district),
        "area_km2": a.area_km2, "bbox": [a.west, a.south, a.east, a.north],
        "lgd_code": a.lgd_code, "wikidata": a.wikidata,
        "children": [_brief(c) for c in children],
        "coverage": {lvl: lvl in have for lvl in finer},
        "companies": companies.count(), "internships": roles["internships"], "jobs": roles["jobs"],
        "source": a.source, "license": a.license, "verification": a.verification,
        "dataset_version": a.dataset_version, "updated_at": a.updated_at,
        "geometry": json.loads(a.geojson),
    }), 60 * 10)


@api_view(["GET"])
@permission_classes([AllowAny])
def area_coverage(request):
    counts = dict(AdminArea.objects.values_list("level").annotate(n=Count("id")).values_list("level", "n"))
    detail_states = list(AdminArea.objects.filter(level="state")
                         .filter(Exists(AdminArea.objects.filter(state=OuterRef("pk"), level="subdistrict")))
                         .order_by("name").values_list("name", flat=True))
    version = AdminArea.objects.order_by("-dataset_version").values_list("dataset_version", flat=True).first()
    # "stamp" changes with every import: the map adds it to its border requests, so browsers never
    # reuse border shapes (and area ids) from before an import.
    stamp = DataImport.objects.filter(key="admin-areas").values_list("note", flat=True).first() or ""
    return _cache(Response({"counts": {lvl: counts.get(lvl, 0) for lvl in LEVELS},
                            "detail_states": detail_states, "version": version, "stamp": stamp}), 60 * 5)
