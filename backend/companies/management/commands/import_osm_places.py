"""Import real offices from OpenStreetMap as unclaimed company listings for the map.

    python manage.py import_osm_places --city Bengaluru --city Pune
    python manage.py import_osm_places --all-cities            # every city in the reference table
    python manage.py import_osm_places --all-cities --missing-only   # resume: skip cities already imported
    python manage.py import_osm_places --city Pune --file pune.json   # use a saved Overpass response

Data © OpenStreetMap contributors, available under the Open Database License (ODbL).
Imported places carry no internships, ratings or reviews: those only exist once the real
company joins InternConnect and is verified.
"""
import gzip
import json
import math
import os
from pathlib import Path
import time
import urllib.parse
import urllib.request
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from companies.models import CompanyPlace
from core.models import City
from internships.models import Category

# OSM tag -> InternConnect field (category slug). Only employers that plausibly take interns.
OFFICE_TYPES = {
    "it": "computer-science-it", "telecommunication": "computer-science-it", "company": "other",
    "lawyer": "law", "notary": "law", "accountant": "commerce", "tax_advisor": "commerce",
    "financial": "finance", "financial_advisor": "finance", "insurance": "finance",
    "consulting": "management", "logistics": "management", "employment_agency": "human-resources",
    "advertising_agency": "marketing", "architect": "architecture", "engineer": "engineering",
    "research": "science", "educational_institution": "education", "newspaper": "media-communication",
    "publisher": "media-communication", "design": "design", "ngo": "other",
}
OTHER_TYPES = {("amenity", "hospital"): "healthcare", ("man_made", "works"): "engineering",
               ("tourism", "hotel"): "hospitality"}


# Imported first so the map is useful early even if the server restarts mid-import:
# Gujarat (home region), then the largest hiring cities. Everything else follows alphabetically.
PRIORITY = ["Vadodara", "Ahmedabad", "Surat", "Gandhinagar", "Rajkot", "Anand", "Bharuch", "Dabhoi", "Mumbai",
            "Bengaluru", "Delhi", "New Delhi", "Pune", "Hyderabad", "Chennai", "Kolkata", "Noida", "Gurugram",
            "Jaipur", "Indore", "Chandigarh", "Kochi", "Coimbatore", "Lucknow", "Nagpur", "Bhubaneswar"]


def overpass_urls():
    """OVERPASS_URL may list several servers (comma separated); later ones are fallbacks."""
    return [u.strip() for u in settings.OVERPASS_URL.split(",") if u.strip()]


def bbox_around(lat, lng, radius_m):
    """(south, west, north, east) of a square that contains the circle."""
    lat, lng = float(lat), float(lng)
    dlat = radius_m / 111_320
    dlng = radius_m / (111_320 * max(0.2, math.cos(math.radians(lat))))
    return (round(lat - dlat, 5), round(lng - dlng, 5), round(lat + dlat, 5), round(lng + dlng, 5))


def quarters(box):
    s, w, n, e = box
    mlat, mlng = round((s + n) / 2, 5), round((w + e) / 2, 5)
    return [(s, w, mlat, mlng), (s, mlng, mlat, e), (mlat, w, n, mlng), (mlat, mlng, n, e)]


def overpass_query(box):
    """A bounding-box query is far cheaper for Overpass than "around" circles and a regex,
    so it finishes inside the time limit even for big cities. Office types are filtered
    in Python by classify()."""
    s, w, n, e = box
    parts = ['nwr["office"]["name"];'] + [f'nwr["{k}"="{v}"]["name"];' for k, v in OTHER_TYPES]
    return f"[out:json][timeout:90][bbox:{s},{w},{n},{e}];({''.join(parts)});out center tags;"


def classify(tags):
    if tags.get("office") in OFFICE_TYPES:
        return tags["office"], OFFICE_TYPES[tags["office"]]
    for (k, v), slug in OTHER_TYPES.items():
        if tags.get(k) == v:
            return v, slug
    return None, None


def clean_url(u):
    u = (u or "").strip().split(";")[0].strip()
    if not u:
        return ""
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    parsed = urllib.parse.urlparse(u)
    return u[:200] if parsed.netloc and "." in parsed.netloc else ""


def address_of(tags):
    street = " ".join(filter(None, [tags.get("addr:housenumber"), tags.get("addr:street")]))
    parts = [tags.get("addr:full") or street, tags.get("addr:suburb"), tags.get("addr:city"), tags.get("addr:postcode")]
    return ", ".join(p for p in parts if p)[:255]


def record_progress(msg):
    """What the import is doing right now, shown on /api/v1/status/data/."""
    from core.models import DataImport
    DataImport.objects.update_or_create(key="osm-progress", defaults={"note": msg[:255]})


def record_error(msg):
    from core.models import DataImport
    DataImport.objects.update_or_create(key="osm-last-error", defaults={"note": msg[:255]})


def city_file(directory, city):
    """data/osm/<city>-<state>.json.gz: one saved Overpass response per city."""
    from django.utils.text import slugify
    return Path(directory) / f"{slugify(city.name)}-{slugify(city.state)}.json.gz"


def flat_coords(c):
    if c and isinstance(c[0], (int, float)):
        yield c
    else:
        for part in c or []:
            yield from flat_coords(part)


def elements_from_geojsonseq(path):
    """osmium's GeoJSON features -> Overpass-style elements ({type, id, lat, lon, tags})."""
    kinds = {"n": "node", "w": "way", "r": "relation"}
    out = []
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip().lstrip("\x1e")
            if not line:
                continue
            f = json.loads(line)
            tags = f.get("properties") or {}
            if not tags.get("name") or not classify(tags)[0]:
                continue
            fid = str(f.get("id") or "")
            if fid[:1] == "a" and fid[1:].isdigit():  # osmium area id: way*2 or relation*2+1
                n = int(fid[1:])
                kind, osm_id = ("relation", n // 2) if n % 2 else ("way", n // 2)
            elif fid[:1] in kinds and fid[1:].isdigit():
                kind, osm_id = kinds[fid[0]], int(fid[1:])
            else:
                continue
            pts = list(flat_coords((f.get("geometry") or {}).get("coordinates")))
            if not pts:
                continue
            lon = sum(p[0] for p in pts) / len(pts)
            lat = sum(p[1] for p in pts) / len(pts)
            out.append({"type": kind, "id": osm_id, "lat": round(lat, 7), "lon": round(lon, 7), "tags": tags})
    return out


def manifest_stamp(directory):
    try:
        return json.loads((Path(directory) / "manifest.json").read_text())["generated_at"]
    except (OSError, ValueError, KeyError):
        return ""


class Command(BaseCommand):
    help = "Import real offices from OpenStreetMap (Overpass API) as unclaimed map listings."

    def add_arguments(self, parser):
        parser.add_argument("--city", action="append", default=[], help="City name from the reference table (repeatable)")
        parser.add_argument("--all-cities", action="store_true")
        parser.add_argument("--radius-km", type=float, default=15)
        parser.add_argument("--file", help="Read an Overpass JSON response from this file instead of the network")
        parser.add_argument("--pause", type=float, default=8, help="Seconds between Overpass requests (be polite)")
        parser.add_argument("--missing-only", action="store_true",
                            help="Skip cities imported before (resume an interrupted import)")
        parser.add_argument("--retries", type=int, default=2, help="Extra attempts per city across the Overpass servers")
        parser.add_argument("--dump-dir", help="Only download: save each city's Overpass response to this folder "
                                               "(run where Overpass is reachable, e.g. GitHub Actions)")
        parser.add_argument("--fresh-days", type=float, default=0,
                            help="With --dump-dir: skip cities whose saved file is newer than this many days")
        parser.add_argument("--skip-file", help="With --dump-dir: skip cities listed in this file and add failures to it")
        parser.add_argument("--max-cities", type=int, default=0, help="With --dump-dir: stop after this many cities")
        parser.add_argument("--from-geojsonseq", help="With --dump-dir: cut the cities out of an `osmium export -f "
                                                      "geojsonseq --add-unique-id=type_id` file instead of Overpass")
        parser.add_argument("--from-dir", help="Import the saved responses in this folder; no network requests")

    def handle(self, *args, **opts):
        if opts["all_cities"]:
            rank = {n.lower(): i for i, n in enumerate(PRIORITY)}
            # Major cities only: the gazetteer's 5 lakh towns and villages are far too many to query.
            cities = sorted(City.objects.filter(is_major=True), key=lambda c: (rank.get(c.name.lower(), len(rank)), c.name))
        else:
            cities = []
            for name in opts["city"]:
                c = City.objects.filter(name__iexact=name).order_by("-is_major", "-population").first()
                if not c:
                    raise CommandError(f"Unknown city {name!r}. Use a name from the cities table.")
                cities.append(c)
        if not cities:
            raise CommandError("Pass --city NAME (repeatable) or --all-cities.")
        if opts["file"] and len(cities) != 1:
            raise CommandError("--file works with exactly one --city.")

        if opts["dump_dir"]:
            return self.dump(cities, opts)
        from_dir = opts["from_dir"]
        stamp = manifest_stamp(from_dir) if from_dir else ""
        if from_dir:
            from core.models import DataImport
            seen = DataImport.objects.filter(key="osm-files").values_list("note", flat=True).first()
            if stamp and stamp != seen:
                # A newer download is in the repo: refresh every city from it, not just missing ones.
                opts["missing_only"] = False
            cities = [c for c in cities if city_file(from_dir, c).exists()]
            if not cities:
                self.stdout.write(f"No saved city files in {from_dir}.")
                return

        if opts["missing_only"]:
            cities = [c for c in cities if c.osm_imported_at is None]
            if not cities:
                self.stdout.write("Every city has been imported already.")
                return

        cats = {c.slug: c for c in Category.objects.all()}
        done = failed = 0
        for i, city in enumerate(cities):
            if i and not (opts["file"] or from_dir):
                time.sleep(opts["pause"])
            self.keep_awake()
            self.current = city.name
            try:
                data = self.load(city, opts)
            except CommandError as exc:
                if len(cities) == 1:
                    record_error(str(exc))
                    raise
                # One busy or failed request must not stop the whole import: log it and move on.
                # The city stays "not imported", so the next --missing-only run retries it.
                failed += 1
                self.stderr.write(str(exc))
                record_error(str(exc))
                continue
            created, updated, hidden = self.store(city, data.get("elements", []), cats)
            City.objects.filter(pk=city.pk).update(osm_imported_at=timezone.now())
            done += 1
            record_progress(f"{city.name}: done, {created} new offices ({i + 1}/{len(cities)} cities this run)")
            self.stdout.write(self.style.SUCCESS(
                f"{city.name}: {created} new, {updated} updated, {hidden} no longer on OSM (hidden)"))
        record_progress(f"Run finished: {done} cities imported, {failed} failed")
        if from_dir and stamp and not failed:
            from core.models import DataImport
            DataImport.objects.update_or_create(key="osm-files", defaults={"note": stamp})
        self.stdout.write(f"Imported {done} cities, {failed} failed (re-run with --missing-only to retry).")

    def keep_awake(self):
        """Free hosting plans sleep after ~15 minutes without visitors and kill this import.
        A request to our own public URL counts as a visit, so the import keeps the server up."""
        url = os.environ.get("RENDER_EXTERNAL_URL") or (
            f"https://{os.environ['RAILWAY_PUBLIC_DOMAIN']}" if os.environ.get("RAILWAY_PUBLIC_DOMAIN") else "")
        if not url:
            return
        try:
            urllib.request.urlopen(f"{url.rstrip('/')}/api/v1/ping/", timeout=10).close()
        except Exception:
            pass

    def dump(self, cities, opts):
        out = Path(opts["dump_dir"])
        out.mkdir(parents=True, exist_ok=True)
        if opts["fresh_days"]:
            cutoff = time.time() - opts["fresh_days"] * 86400
            cities = [c for c in cities if not (city_file(out, c).exists() and city_file(out, c).stat().st_mtime > cutoff)]
        skip_file = Path(opts["skip_file"]) if opts.get("skip_file") else None
        if skip_file and skip_file.exists():
            skipped = set(skip_file.read_text().splitlines())
            cities = [c for c in cities if c.name not in skipped]
        if opts["max_cities"]:
            cities = cities[:opts["max_cities"]]
        if not cities:
            self.stdout.write("Every city has a fresh file already.")
            return
        everything = None
        if opts.get("from_geojsonseq"):
            everything = elements_from_geojsonseq(opts["from_geojsonseq"])
            self.stdout.write(f"{len(everything)} named offices/hospitals/works/hotels in the extract")
        saved = failed = 0
        for i, city in enumerate(cities):
            if i and everything is None:
                time.sleep(opts["pause"])
            started = time.time()
            if everything is not None:
                s_, w_, n_, e_ = bbox_around(city.latitude, city.longitude, int(opts["radius_km"] * 1000))
                elements = [el for el in everything if s_ <= el["lat"] <= n_ and w_ <= el["lon"] <= e_]
                with gzip.open(city_file(out, city), "wt", encoding="utf-8") as fh:
                    json.dump({"elements": elements}, fh, separators=(",", ":"), sort_keys=True)
                saved += 1
                self.stdout.write(f"{city.name}: {len(elements)} places saved")
                continue
            self.current = city.name
            try:
                data = self.load(city, {**opts, "file": None, "from_dir": None})
            except CommandError as exc:
                failed += 1  # keep the previous file for this city, if any
                self.stderr.write(f"{city.name}: {exc}")
                if skip_file:
                    with skip_file.open("a") as fh:
                        fh.write(city.name + "\n")
                continue
            elements = [el for el in data.get("elements", []) if classify(el.get("tags") or {})[0]]
            with gzip.open(city_file(out, city), "wt", encoding="utf-8") as fh:
                json.dump({"elements": elements}, fh, separators=(",", ":"), sort_keys=True)
            saved += 1
            self.stdout.write(f"{city.name}: {len(elements)} places saved ({time.time() - started:.0f}s)", ending="\n")
            self.stdout.flush()
        if saved:
            (out / "manifest.json").write_text(json.dumps(
                {"generated_at": timezone.now().strftime("%Y-%m-%dT%H:%M:%SZ"), "source": "OpenStreetMap (ODbL)",
                 "cities": len(list(out.glob("*.json.gz")))}, indent=1) + "\n")
        self.stdout.write(f"Saved {saved} cities, {failed} failed.")


    def load(self, city, opts):
        if opts.get("from_dir"):
            with gzip.open(city_file(opts["from_dir"], city), "rt", encoding="utf-8") as fh:
                return json.load(fh)
        if opts["file"]:
            with open(opts["file"], encoding="utf-8") as fh:
                return json.load(fh)
        box = bbox_around(city.latitude, city.longitude, int(opts["radius_km"] * 1000))
        try:
            # One quick try for the whole city; on failure, smaller tiles (with full retries) instead.
            return self.fetch(box, opts, attempts=1)
        except CommandError as whole:
            # Big cities can be too much for one request on a busy server: try four smaller tiles.
            self.stderr.write(f"{city.name}: whole-city request failed ({whole}); trying 4 smaller tiles")
            seen, elements = set(), []
            for k, tile in enumerate(quarters(box), 1):
                try:
                    data = self.fetch(tile, opts, label=f"tile {k}/4")
                except CommandError as exc:
                    raise CommandError(f"Overpass request for {city.name} failed: {exc}. Try again later or use --file.")
                for el in data.get("elements", []):
                    key = (el.get("type"), el.get("id"))
                    if key not in seen:
                        seen.add(key)
                        elements.append(el)
            return {"elements": elements}

    def fetch(self, box, opts, label="whole city", attempts=None):
        q = urllib.parse.urlencode({"data": overpass_query(box)}).encode()
        # Servers that answered before go first; ones that refused us outright (4xx) are dropped.
        good, dead = self.__dict__.setdefault("good", []), self.__dict__.setdefault("dead", set())
        servers = [u for u in good if u not in dead] + [u for u in overpass_urls() if u not in good and u not in dead]
        if not servers:
            raise CommandError("Every Overpass server refused the request.")
        attempts = attempts or max(1, opts.get("retries", 2) + 1)
        last = None
        for n in range(attempts):
            url = servers[n % len(servers)]
            host = urllib.parse.urlsplit(url).hostname
            record_progress(f"{self.current}: {label} request {n + 1}/{attempts} to {host}")
            req = urllib.request.Request(url, data=q, headers={"User-Agent": f"InternConnect/1.0 (+{settings.FRONTEND_URL})"})
            try:
                with urllib.request.urlopen(req, timeout=100) as r:
                    data = json.load(r)
                if url in good:
                    good.remove(url)
                good.insert(0, url)
                return data
            except Exception as exc:  # network errors, 429/504 from a busy Overpass server
                last = exc
                code = getattr(exc, "code", None)
                if isinstance(code, int) and 400 <= code < 500 and code != 429:
                    dead.add(url)  # e.g. 406: this server won't serve us; don't waste retries on it
                self.stderr.write(f"{self.current}: {label} via {host}: {type(exc).__name__}: {exc}")
                self.keep_awake()
                if n + 1 < attempts:
                    time.sleep(min(60, 15 * (n + 1)))
        raise CommandError(f"{type(last).__name__}: {last}")

    @transaction.atomic
    def store(self, city, elements, cats):
        """Upsert one city's offices with a few bulk queries (fast on a remote database)."""
        rows = {}
        for el in elements:
            tags = el.get("tags") or {}
            if any(k.startswith(("disused", "abandoned", "was:")) for k in tags):
                continue
            kind, slug = classify(tags)
            name = (tags.get("name:en") or tags.get("name") or "").strip()
            lat = el.get("lat", (el.get("center") or {}).get("lat"))
            lng = el.get("lon", (el.get("center") or {}).get("lon"))
            if not kind or not name or lat is None or lng is None:
                continue
            rows[(el["type"], int(el["id"]))] = {
                "name": name[:200], "kind": kind, "category": cats.get(slug), "city": city,
                "address": address_of(tags), "website": clean_url(tags.get("website") or tags.get("contact:website")),
                "latitude": Decimal(str(lat)).quantize(Decimal("0.000001")),
                "longitude": Decimal(str(lng)).quantize(Decimal("0.000001")),
            }
        existing = {}
        ids = [k[1] for k in rows]
        for i in range(0, len(ids), 1000):
            for p in CompanyPlace.objects.filter(osm_id__in=ids[i:i + 1000]):
                existing[(p.osm_type, p.osm_id)] = p
        new, changed = [], []
        for key, d in rows.items():
            obj = existing.get(key)
            if obj is None:
                new.append(CompanyPlace(osm_type=key[0], osm_id=key[1], **d))
                continue
            for k, v in d.items():
                setattr(obj, k, v)
            if obj.claimed_by_id is None:
                obj.is_hidden = False
            changed.append(obj)
        CompanyPlace.objects.bulk_create(new, batch_size=500, ignore_conflicts=True)
        CompanyPlace.objects.bulk_update(changed, ["name", "kind", "category", "city", "address", "website",
                                                   "latitude", "longitude", "is_hidden"], batch_size=500)
        stale = [p.pk for p in CompanyPlace.objects.filter(city=city, claimed_by__isnull=True, is_hidden=False)
                 .only("osm_type", "osm_id") if (p.osm_type, p.osm_id) not in rows]
        CompanyPlace.objects.filter(pk__in=stale).update(is_hidden=True)
        return len(new), len(changed), len(stale)
