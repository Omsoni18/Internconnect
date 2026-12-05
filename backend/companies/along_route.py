"""Companies hiring along a route: offices (head office or branch) within a few hundred metres to a
few kilometres of the route line, in the order you pass them. Uses PostGIS on the route geometry."""
from django.db.models import BooleanField, Count, FloatField, Func, Q, Value
from django.utils import timezone
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from core.geo import GeoThrottle
from core.media import media_url
from core.spatial import field_point

from .models import CompanyBranch, CompanyProfile

MAX_POINTS = 400


def _line_wkt(coords):
    if not isinstance(coords, list) or len(coords) < 2:
        raise ValidationError({"coordinates": "Send the route line as [[lng, lat], ...]."})
    if len(coords) > 5000:
        raise ValidationError({"coordinates": "Route too long."})
    step = max(1, len(coords) // MAX_POINTS)
    pts = coords[::step] + ([coords[-1]] if (len(coords) - 1) % step else [])
    out = []
    for p in pts:
        try:
            lng, lat = float(p[0]), float(p[1])
        except (TypeError, ValueError, IndexError):
            raise ValidationError({"coordinates": "Each point is [lng, lat]."})
        if not (6.0 <= lat <= 37.6 and 68.0 <= lng <= 97.5):
            raise ValidationError({"coordinates": "Only routes in India are supported."})
        out.append(f"{lng:.6f} {lat:.6f}")
    return f"LINESTRING({', '.join(out)})"


class _NearLine(Func):
    """ST_DWithin(point, line, metres) on geography: index-assisted."""
    output_field = BooleanField()

    def __init__(self, point, wkt, metres):
        super().__init__(point, Func(Value(wkt), function="ST_GeogFromText"), Value(float(metres)), function="ST_DWithin")


def _Along(point, wkt):
    """0..1 position of the point along the line (ST_LineLocatePoint on geometry)."""
    return Func(Func(Value(wkt), Value(4326), function="ST_GeomFromText"),
                Func(point, template="(%(expressions)s)::geometry"),
                function="ST_LineLocatePoint", output_field=FloatField())


class _Offset(Func):
    """Distance in km from the point to the line."""
    output_field = FloatField()

    def __init__(self, point, wkt):
        super().__init__(point, Func(Value(wkt), function="ST_GeogFromText"), function="ST_Distance")


@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([GeoThrottle])
def along_route(request):
    """POST {"coordinates": [[lng, lat], ...], "within_km": 1} -> companies with open roles near the route."""
    wkt = _line_wkt(request.data.get("coordinates"))
    try:
        km = float(request.data.get("within_km", 1))
    except (TypeError, ValueError):
        raise ValidationError({"within_km": "Use a number of kilometres."})
    if not 0.2 <= km <= 5:
        raise ValidationError({"within_km": "Between 0.2 and 5 km."})
    metres = km * 1000
    live = (Q(internships__status="published") & Q(internships__moderation="approved")
            & Q(internships__deadline__gte=timezone.localdate()))
    public = CompanyProfile.objects.filter(is_verified=True, is_suspended=False, user__is_active=True)

    hq = (public.filter(latitude__isnull=False).filter(_NearLine(field_point(), wkt, metres))
          .annotate(along=_Along(field_point(), wkt), off_m=_Offset(field_point(), wkt),
                    open_count=Count("internships", filter=live, distinct=True)))
    branches = (CompanyBranch.objects.filter(company__in=public).filter(_NearLine(field_point(), wkt, metres))
                .annotate(along=_Along(field_point(), wkt), off_m=_Offset(field_point(), wkt))
                .select_related("company"))
    found = {}
    for c in hq:
        found[c.pk] = {"company": c, "office": "Head office", "lat": float(c.latitude), "lng": float(c.longitude),
                       "along": c.along, "off_m": c.off_m, "open_count": c.open_count}
    branch_companies = {b.company_id for b in branches} - set(found)
    counts = dict(public.filter(pk__in=branch_companies).annotate(n=Count("internships", filter=live, distinct=True)).values_list("pk", "n"))
    for b in branches:
        cur = found.get(b.company_id)
        if cur is None or b.off_m < cur["off_m"]:
            found[b.company_id] = {"company": b.company, "office": b.name, "lat": float(b.latitude), "lng": float(b.longitude),
                                   "along": b.along, "off_m": b.off_m,
                                   "open_count": cur["open_count"] if cur else counts.get(b.company_id, 0)}
    rows = sorted(found.values(), key=lambda r: r["along"])[:60]
    return Response({"within_km": km, "results": [{
        "id": str(r["company"].pk), "name": r["company"].name, "slug": r["company"].slug, "logo": media_url(r["company"].logo),
        "office": r["office"], "location": {"lat": r["lat"], "lng": r["lng"]}, "open_count": r["open_count"],
        "along": round(r["along"], 4), "off_route_km": round(r["off_m"] / 1000, 2),
    } for r in rows]})
