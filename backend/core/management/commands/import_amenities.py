"""Import colleges, coworking spaces, libraries, hostels and stations from OpenStreetMap.

    # on a machine that can download the India extract (the "OSM offices" GitHub Action does this):
    python manage.py import_amenities --from-geojsonseq /tmp/amenities.geojsonseq --dump data/osm/amenities.json.gz
    # on the server, no network needed:
    python manage.py import_amenities --file data/osm/amenities.json.gz

The geojsonseq comes from ``osmium tags-filter`` + ``osmium export --add-unique-id=type_id`` (see
.github/workflows/osm-offices.yml). Re-importing the same file is a no-op; a newer file updates
names and positions and removes places that disappeared from OpenStreetMap.
Data © OpenStreetMap contributors, ODbL.
"""
import gzip
import hashlib
import json
from pathlib import Path

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import Amenity, DataImport


def classify(tags):
    """OSM tags -> Amenity.Kind value, or None."""
    a, t, o = tags.get("amenity"), tags.get("tourism"), tags.get("office")
    if a in ("college", "university"):
        return "college"
    if a == "coworking_space" or o == "coworking":
        return "coworking"
    if a == "library":
        return "library"
    if t == "hostel" or a == "student_accommodation" or tags.get("building") == "dormitory":
        return "hostel"
    if tags.get("railway") in ("station", "halt") or a == "bus_station" or tags.get("public_transport") == "station":
        return "station"
    return None


def _address(tags):
    parts = [" ".join(filter(None, [tags.get("addr:housenumber"), tags.get("addr:street")])),
             tags.get("addr:suburb"), tags.get("addr:city"), tags.get("addr:postcode")]
    return ", ".join(p for p in parts if p)[:255]


def rows_from_geojsonseq(path):
    from companies.management.commands.import_osm_places import flat_coords
    kinds = {"n": "node", "w": "way", "r": "relation"}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip().lstrip("\x1e")
            if not line:
                continue
            f = json.loads(line)
            tags = f.get("properties") or {}
            kind = classify(tags)
            name = (tags.get("name:en") or tags.get("name") or "").strip()
            if not kind or not name:
                continue
            fid = str(f.get("id") or "")
            if fid[:1] == "a" and fid[1:].isdigit():
                n = int(fid[1:])
                osm_type, osm_id = ("relation", n // 2) if n % 2 else ("way", n // 2)
            elif fid[:1] in kinds and fid[1:].isdigit():
                osm_type, osm_id = kinds[fid[0]], int(fid[1:])
            else:
                continue
            pts = list(flat_coords((f.get("geometry") or {}).get("coordinates")))
            if not pts:
                continue
            lng = sum(p[0] for p in pts) / len(pts)
            lat = sum(p[1] for p in pts) / len(pts)
            if not (6.0 <= lat <= 37.6 and 68.0 <= lng <= 97.5):
                continue
            yield {"osm_type": osm_type, "osm_id": osm_id, "kind": kind, "name": name[:200],
                   "address": _address(tags), "website": (tags.get("website") or "")[:200] if
                   (tags.get("website") or "").startswith(("http://", "https://")) else "",
                   "lat": round(lat, 6), "lng": round(lng, 6)}


class Command(BaseCommand):
    help = "Import colleges, coworking spaces, libraries, hostels and stations from OpenStreetMap."

    def add_arguments(self, parser):
        parser.add_argument("--from-geojsonseq", help="osmium export of the India extract")
        parser.add_argument("--dump", help="With --from-geojsonseq: write the rows to this .json.gz instead of the database")
        parser.add_argument("--file", help="Import rows from a .json.gz written by --dump")

    def handle(self, *args, **opts):
        if opts["from_geojsonseq"]:
            rows = list(rows_from_geojsonseq(opts["from_geojsonseq"]))
            if opts["dump"]:
                out = Path(opts["dump"])
                out.parent.mkdir(parents=True, exist_ok=True)
                with gzip.open(out, "wt", encoding="utf-8") as fh:
                    json.dump(sorted(rows, key=lambda r: (r["osm_type"], r["osm_id"])), fh, separators=(",", ":"))
                self.stdout.write(f"Saved {len(rows)} places to {out}")
                return
        elif opts["file"]:
            path = Path(opts["file"])
            if not path.exists():
                raise CommandError(f"{path} not found")
            stamp = hashlib.sha256(path.read_bytes()).hexdigest()[:16]
            if DataImport.objects.filter(key="amenities", note=stamp).exists():
                self.stdout.write("Amenities are up to date.")
                return
            with gzip.open(path, "rt", encoding="utf-8") as fh:
                rows = json.load(fh)
        else:
            raise CommandError("Give --from-geojsonseq or --file.")
        added, updated, removed = self.store(rows)
        if opts.get("file"):
            DataImport.objects.update_or_create(key="amenities", defaults={"note": stamp})
        self.stdout.write(self.style.SUCCESS(f"Amenities: {added} added, {updated} updated, {removed} removed"))

    @transaction.atomic
    def store(self, rows):
        existing = {(a.osm_type, a.osm_id): a for a in Amenity.objects.all()}
        seen, new, changed = set(), [], []
        for r in rows:
            key = (r["osm_type"], r["osm_id"])
            if key in seen:
                continue
            seen.add(key)
            values = {"kind": r["kind"], "name": r["name"], "address": r["address"], "website": r["website"],
                      "latitude": r["lat"], "longitude": r["lng"]}
            obj = existing.get(key)
            if obj is None:
                new.append(Amenity(osm_type=key[0], osm_id=key[1], **values))
            elif any(str(getattr(obj, k)) != str(v) for k, v in values.items()):
                for k, v in values.items():
                    setattr(obj, k, v)
                changed.append(obj)
        Amenity.objects.bulk_create(new, batch_size=2000)
        Amenity.objects.bulk_update(changed, ["kind", "name", "address", "website", "latitude", "longitude"], batch_size=2000)
        gone = [a.pk for key, a in existing.items() if key not in seen]
        Amenity.objects.filter(pk__in=gone).delete()
        return len(new), len(changed), len(gone)
