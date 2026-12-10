"""Load administrative borders (states, districts, talukas, city limits, wards) into PostGIS.

    python manage.py import_admin_areas --file data/osm/admin_areas.json.gz

The file is written by scripts/build_admin_areas.py in the monthly "OSM offices" GitHub Action
(OpenStreetMap, ODbL; some city limits from DataMeet, CC BY 4.0). Re-importing the same file is a
no-op; a newer file updates borders and removes areas that are no longer in it.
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


class Command(BaseCommand):
    help = "Import administrative borders for the map from a .json.gz built by scripts/build_admin_areas.py."

    def add_arguments(self, parser):
        parser.add_argument("--file", required=True)
        parser.add_argument("--force", action="store_true", help="Import even if this file was imported before")

    def handle(self, *args, **opts):
        path = Path(opts["file"])
        if not path.exists():
            raise CommandError(f"{path} not found")
        with gzip.open(path, "rb") as fh:
            raw = fh.read()
        stamp = hashlib.sha256(raw).hexdigest()[:16]  # of the content, not the gzip header's timestamp
        if not opts["force"] and DataImport.objects.filter(key="admin-areas", note=stamp).exists():
            self.stdout.write("Administrative borders are up to date.")
            return
        payload = json.loads(raw)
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
        # Parents (state > district > taluka > city > ward), as found by the build script.
        ids = dict(AdminArea.objects.values_list("key", "id"))
        links = []
        for key, r in seen.items():
            p = r.get("parents") or {}
            parent = next((p[lvl] for lvl in ("municipality", "subdistrict", "district", "state") if p.get(lvl)), None)
            links.append(AdminArea(id=ids[key], parent_id=ids.get(parent), state_id=ids.get(p.get("state")),
                                   district_id=ids.get(p.get("district"))))
        AdminArea.objects.bulk_update(links, ["parent", "state", "district"], batch_size=1000)
        return len(new), len(changed), len(gone)
