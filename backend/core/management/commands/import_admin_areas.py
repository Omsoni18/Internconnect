"""Load administrative borders (states, districts, talukas, city limits, wards) into PostGIS.

    python manage.py import_admin_areas --file data/osm/admin_areas.json.gz [--file data/soi/admin_areas.json.gz]

data/osm is written by scripts/build_admin_areas.py in the monthly "OSM offices" GitHub Action
(OpenStreetMap, ODbL; some city limits from DataMeet, CC BY 4.0). data/soi is written by
scripts/build_soi_areas.py in the "Survey of India borders" Action: the official states, districts
and sub-districts (© Survey of India). A file that lists its "levels" is the source for those
levels, so OpenStreetMap areas of the same level are left out; OpenStreetMap still supplies city
limits and wards. Each area's parents (state > district > sub-district > city) are then found
from the borders themselves, so areas from different sources link up.
Re-importing the same files is a no-op; newer files update borders and remove areas no longer in them.
"""
import gzip
import hashlib
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from core.models import AdminArea, DataImport

FIELDS = ["level", "name", "name_local", "lgd_code", "wikidata", "west", "south", "east", "north",
          "geojson", "source", "license", "verification", "dataset_version"]


def merge(payloads):
    """One payload from several files: a file that names its "levels" owns them."""
    owned = {}
    for p in payloads:
        for level in p.get("levels") or []:
            owned.setdefault(level, id(p))
    areas, counts = [], {}
    for p in payloads:
        for r in p["areas"]:
            if owned.get(r["level"], id(p)) == id(p):
                r.setdefault("version", str(p.get("version", ""))[:20])
                areas.append(r)
                counts[r["level"]] = counts.get(r["level"], 0) + 1
    return {"version": " + ".join(str(p.get("version", "")) for p in payloads)[:60], "counts": counts, "areas": areas}


class Command(BaseCommand):
    help = "Import administrative borders for the map from a .json.gz built by scripts/build_admin_areas.py."

    def add_arguments(self, parser):
        parser.add_argument("--file", action="append", required=True, help="repeat for more files")
        parser.add_argument("--force", action="store_true", help="Import even if this file was imported before")

    def handle(self, *args, **opts):
        raws = []
        for name in opts["file"]:
            path = Path(name)
            if not path.exists():
                raise CommandError(f"{path} not found")
            with gzip.open(path, "rb") as fh:
                raws.append(fh.read())
        digest = hashlib.sha256()
        for raw in raws:
            digest.update(raw)  # the content, not the gzip header's timestamp
        stamp = digest.hexdigest()[:16]
        if not opts["force"] and DataImport.objects.filter(key="admin-areas", note=stamp).exists():
            self.stdout.write("Administrative borders are up to date.")
            return
        payload = merge([json.loads(raw) for raw in raws])
        added, updated, removed = self.store(payload)
        DataImport.objects.update_or_create(key="admin-areas", defaults={"note": stamp})
        self.stdout.write(self.style.SUCCESS(
            f"Borders {payload.get('version', '')}: {added} added, {updated} updated, {removed} removed "
            f"({', '.join(f'{v} {k}' for k, v in sorted(payload.get('counts', {}).items()))})"))

    @transaction.atomic
    def store(self, payload):
        rows = payload["areas"]
        version = str(payload.get("version", ""))[:20]
        existing = {a.key: a for a in AdminArea.objects.all()}
        seen, new, changed = {}, [], []
        for r in rows:
            if r["key"] in seen or r["level"] not in AdminArea.Level.values:
                continue
            w, s, e, n = r["bbox"]
            values = {"level": r["level"], "name": r["name"][:150], "name_local": (r.get("name_local") or "")[:150],
                      "lgd_code": (r.get("lgd") or "")[:20], "wikidata": (r.get("wikidata") or "")[:20],
                      "west": w, "south": s, "east": e, "north": n, "geojson": r.get("geometry_json") or json.dumps(r["geometry"], separators=(",", ":")),
                      "source": r.get("source", "OpenStreetMap contributors")[:160], "license": r.get("license", "ODbL 1.0")[:40],
                      "verification": r.get("verification", "community")[:20], "dataset_version": r.get("version", version)[:20]}
            seen[r["key"]] = r
            obj = existing.get(r["key"])
            if obj is None:
                new.append(AdminArea(key=r["key"], **values))
            elif any(getattr(obj, k) != v for k, v in values.items()):
                for k, v in values.items():
                    setattr(obj, k, v)
                changed.append(obj)
        AdminArea.objects.bulk_create(new, batch_size=500)
        AdminArea.objects.bulk_update(changed, FIELDS, batch_size=500)
        gone = [a.pk for key, a in existing.items() if key not in seen]
        AdminArea.objects.filter(pk__in=gone).delete()
        # PostGIS border + area from the outline; repair self-touching rings the simplification can leave.
        with connection.cursor() as cur:
            cur.execute("UPDATE core_adminarea SET geom = ST_Multi(ST_CollectionExtract(ST_MakeValid("
                        "ST_SetSRID(ST_GeomFromGeoJSON(geojson), 4326)), 3)) "
                        "WHERE geom IS NULL OR id = ANY(%s)", [[a.pk for a in changed]])
            cur.execute("UPDATE core_adminarea SET area_km2 = round((ST_Area(geom::geography) / 1e6)::numeric, 2) "
                        "WHERE geom IS NOT NULL")
        link_parents()
        return len(new), len(changed), len(gone)


# Coarser levels, nearest first, that can contain each level.
PARENTS = {"district": ["state"], "subdistrict": ["district", "state"],
           "municipality": ["subdistrict", "district", "state"], "ward": ["municipality", "subdistrict", "district", "state"]}


def link_parents():
    """state / district / parent of every area, from the borders: the smallest area of a coarser
    level that holds a point inside it. Works across sources (official districts, OSM city limits)."""
    def holder(levels):
        return ("(SELECT p.id FROM core_adminarea p WHERE p.level = ANY(%s) AND p.geom && a.geom "
                "AND ST_Intersects(p.geom, ST_PointOnSurface(a.geom)) "
                "ORDER BY array_position(%s, p.level::text), p.area_km2 LIMIT 1)", [levels, levels])
    with connection.cursor() as cur:
        cur.execute("UPDATE core_adminarea SET parent_id = NULL, state_id = NULL, district_id = NULL")
        for level, coarser in PARENTS.items():
            parent_sql, parent_args = holder(coarser)
            state_sql, state_args = holder(["state"])
            sets, args = [f"parent_id = {parent_sql}", f"state_id = {state_sql}"], parent_args + state_args
            if "district" in coarser:
                district_sql, district_args = holder(["district"])
                sets.append(f"district_id = {district_sql}")
                args += district_args
            cur.execute(f"UPDATE core_adminarea a SET {', '.join(sets)} WHERE a.level = %s AND a.geom IS NOT NULL",
                        args + [level])
