"""PostGIS helpers for geographic search (nearby, radius, viewport).

Locations are stored as plain latitude/longitude decimals; PostGIS works on
``geography`` points built from them. Each located table has a GiST expression index
on exactly the expression :class:`GeogPoint` emits (migration core.0004), so radius
and bounding-box filters use the index instead of scanning every row.

No GeoDjango / GDAL needed: only the ``postgis`` extension in the database
(available on Neon, Render, Railway, Supabase and the postgis/postgis Docker image).
"""
from django.db.models import BooleanField, F, FloatField, Func, Value
from django.db.models.functions import Least

EARTH_KM = 1000.0
RADIUS_CHOICES = (5, 10, 25, 50, 100)
MAX_RADIUS_KM = 250


class GeogPoint(Func):
    """geography(Point) from a longitude and a latitude expression (or field names)."""

    template = "(ST_SetSRID(ST_MakePoint(%(expressions)s), 4326)::geography)"
    output_field = FloatField()  # opaque to Django; only ever passed to other PostGIS functions

    def __init__(self, lng, lat):
        super().__init__(_expr(lng), _expr(lat))


def _expr(v):
    if isinstance(v, str):
        return F(v)
    if isinstance(v, (int, float)):
        return Value(float(v))
    return v


def point(lat, lng):
    return GeogPoint(Value(float(lng)), Value(float(lat)))


def field_point(prefix=""):
    """GeogPoint for a model's latitude/longitude, optionally through a relation (``"branch__"``)."""
    return GeogPoint(F(f"{prefix}longitude"), F(f"{prefix}latitude"))


class DistanceKm(Func):
    template = "(ST_Distance(%(expressions)s) / 1000.0)"
    output_field = FloatField()


class DWithin(Func):
    """True when two geography points are within ``km`` kilometres (index-assisted)."""

    template = "ST_DWithin(%(expressions)s)"
    output_field = BooleanField()

    def __init__(self, a, b, km):
        super().__init__(a, b, Value(float(km) * EARTH_KM))


class InEnvelope(Func):
    """True when a geography point lies inside the west,south,east,north box (index-assisted)."""

    template = "(%(expressions)s && ST_MakeEnvelope(%(w)s, %(s)s, %(e)s, %(n)s, 4326)::geography)"
    output_field = BooleanField()

    def __init__(self, geog, w, s, e, n):
        # Plain floats (validated by the caller) formatted straight into the template.
        super().__init__(geog, w=float(w), s=float(s), e=float(e), n=float(n))


def parse_point(raw, name="near"):
    """'lat,lng' -> (lat, lng) inside India, or ValueError."""
    lat, lng = (float(x) for x in (raw or "").split(","))
    if not (6.0 <= lat <= 37.6 and 68.0 <= lng <= 97.5):
        raise ValueError(f"{name} must be in India")
    return lat, lng


def parse_radius(raw, default=None):
    if raw in (None, ""):
        return default
    km = float(raw)
    if not 0 < km <= MAX_RADIUS_KM:
        raise ValueError(f"radius must be between 1 and {MAX_RADIUS_KM} km")
    return km


def nearest(*distances):
    """Smallest of several distance expressions; PostgreSQL LEAST() ignores NULLs."""
    return Least(*distances, output_field=FloatField()) if len(distances) > 1 else distances[0]


class InArea(Func):
    """True when a geography point lies inside the border of AdminArea ``area_id`` (PostGIS)."""

    template = "ST_Intersects((SELECT geom FROM core_adminarea WHERE id = %(area)s), (%(expressions)s)::geometry)"
    output_field = BooleanField()

    def __init__(self, geog, area_id):
        super().__init__(geog, area=int(area_id))
