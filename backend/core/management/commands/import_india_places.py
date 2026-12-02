"""Import every Indian city, town and village (with district and state) from GeoNames.

    python manage.py import_india_places                 # download from GeoNames and import
    python manage.py import_india_places --dir /data/gn  # use IN.txt (or IN.zip), admin1CodesASCII.txt,
                                                         # admin2Codes.txt already on disk
    python manage.py import_india_places --skip-if-done  # used on boot: no-op once imported

GeoNames lists about 5.5 lakh populated places for India. Data © GeoNames, CC BY 4.0
(https://www.geonames.org). Re-running is safe: rows are keyed by GeoNames id, and the
curated major cities that already exist (and that listings point to) are matched and enriched
instead of duplicated.
"""
import csv
import io
import math
import os
import tempfile
import urllib.request
import zipfile
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from core.models import City, DataImport

STATE_ALIASES = {
    "orissa": "Odisha", "pondicherry": "Puducherry", "uttaranchal": "Uttarakhand",
    "nct of delhi": "Delhi", "national capital territory of delhi": "Delhi", "delhi": "Delhi",
    "andaman and nicobar": "Andaman and Nicobar Islands", "andaman & nicobar islands": "Andaman and Nicobar Islands",
    "dadra and nagar haveli": "Dadra and Nagar Haveli and Daman and Diu",
    "daman and diu": "Dadra and Nagar Haveli and Daman and Diu",
    "dadra and nagar haveli and daman and diu": "Dadra and Nagar Haveli and Daman and Diu",
    "jammu & kashmir": "Jammu and Kashmir",
}
SKIP_CODES = {"PPLH", "PPLQ", "PPLW", "PPLCH"}  # historical, abandoned, destroyed places
BATCH = 5000


def clean_district(name):
    """GeoNames spells some districts 'District Etawah' or 'Vadodara District': keep just the name."""
    for prefix in ("District ", "district "):
        name = name.removeprefix(prefix)
    return name.removesuffix(" District").removesuffix(" district").strip()


def state_name(raw):
    raw = (raw or "").strip()
    for prefix in ("State of ", "Union Territory of "):
        if raw.startswith(prefix):
            raw = raw[len(prefix):]
    return STATE_ALIASES.get(raw.lower(), raw)


def kind_of(code, population):
    if code in ("PPLC", "PPLA") or population >= 100_000:
        return City.Kind.CITY
    if code == "PPLX":
        return City.Kind.LOCALITY
    if code in ("PPLA2", "PPLA3") or population >= 10_000:
        return City.Kind.TOWN
    return City.Kind.VILLAGE


def keep_awake():
    """Free hosting sleeps after ~15 minutes without visitors; a request to our own URL counts."""
    url = os.environ.get("RENDER_EXTERNAL_URL") or (
        f"https://{os.environ['RAILWAY_PUBLIC_DOMAIN']}" if os.environ.get("RAILWAY_PUBLIC_DOMAIN") else "")
    if url:
        try:
            urllib.request.urlopen(f"{url.rstrip('/')}/api/v1/ping/", timeout=10).close()
        except Exception:
            pass


def km(lat1, lng1, lat2, lng2):
    h = (math.sin(math.radians(lat2 - lat1) / 2) ** 2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2))
         * math.sin(math.radians(lng2 - lng1) / 2) ** 2)
    return 2 * 6371 * math.asin(math.sqrt(h))


class Command(BaseCommand):
    help = "Import every Indian city, town and village (with district and state) from GeoNames."

    def add_arguments(self, parser):
        parser.add_argument("--dir", help="Folder with IN.txt or IN.zip, admin1CodesASCII.txt and admin2Codes.txt")
        parser.add_argument("--skip-if-done", action="store_true", help="Do nothing if the gazetteer is already imported")

    def handle(self, *args, **opts):
        if opts["skip_if_done"] and DataImport.objects.filter(key="geonames-in").exists():
            self.stdout.write("India places already imported.")
            return
        keep_awake()
        DataImport.objects.update_or_create(key="geonames-in-progress", defaults={"note": "downloading GeoNames"})
        folder = opts["dir"] or self.download()
        admin1 = self.codes(os.path.join(folder, "admin1CodesASCII.txt"), "IN.")
        admin2 = self.codes(os.path.join(folder, "admin2Codes.txt"), "IN.")

        # Pass 1: find the GeoNames row for each curated major city (same name or alternate
        # name, same state, within 25 km; the most populous wins) so existing ids are kept.
        majors = {}
        for c in City.objects.filter(geonames_id__isnull=True):
            majors.setdefault((c.name.lower(), c.state.lower()), []).append(c)
        best = {}  # major city pk -> (population, row)
        for row in self.rows(folder):
            state = state_name(admin1.get(row[10], ""))
            names = {row[1].lower(), row[2].lower(), *(n.strip().lower() for n in row[3].split(",") if n.strip())}
            for n in names:
                for c in majors.get((n, state.lower()), []):
                    if km(float(c.latitude), float(c.longitude), float(row[4]), float(row[5])) <= 25:
                        pop = int(row[14] or 0)
                        if c.pk not in best or pop > best[c.pk][0]:
                            best[c.pk] = (pop, row)
        matched = {}
        for pk, (pop, row) in best.items():
            matched[int(row[0])] = pk
        with transaction.atomic():
            for gid, pk in matched.items():
                row = best[pk][1]
                district = admin2.get(f"{row[10]}.{row[11]}", "")
                City.objects.filter(pk=pk).update(geonames_id=gid, district=district[:100],
                                                  population=int(row[14] or 0) or None)

        # Pass 2: insert everything else in batches (resumable: existing GeoNames ids are skipped).
        existing = set(City.objects.filter(geonames_id__isnull=False).values_list("geonames_id", flat=True))
        batch, created, skipped = [], 0, 0
        for row in self.rows(folder):
            gid = int(row[0])
            if gid in existing:
                continue
            state = state_name(admin1.get(row[10], ""))
            if not state or row[7] in SKIP_CODES:
                skipped += 1
                continue
            pop = int(row[14] or 0)
            batch.append(City(
                # GeoNames' ASCII spelling ("Kalyan", not "Kalyān"): what people type.
                name=(row[2] or row[1])[:100], district=admin2.get(f"{row[10]}.{row[11]}", "")[:100], state=state[:100],
                kind=kind_of(row[7], pop), population=pop or None, geonames_id=gid,
                latitude=Decimal(row[4]).quantize(Decimal("0.000001")),
                longitude=Decimal(row[5]).quantize(Decimal("0.000001"))))
            if len(batch) >= BATCH:
                City.objects.bulk_create(batch, ignore_conflicts=True)
                created += len(batch)
                batch = []
                self.stdout.write(f"  {created:,} places imported…")
                DataImport.objects.update_or_create(key="geonames-in-progress",
                                                    defaults={"note": f"{created:,} places added so far"})
                if created % (BATCH * 10) == 0:
                    keep_awake()
        if batch:
            City.objects.bulk_create(batch, ignore_conflicts=True)
            created += len(batch)
        DataImport.objects.update_or_create(key="geonames-in", defaults={"note": f"{created} places added"})
        from django.core.cache import cache
        cache.delete("geo:states")
        self.stdout.write(self.style.SUCCESS(
            f"India places: {created:,} added, {len(matched)} major cities enriched, {skipped:,} skipped "
            f"(historical or without a state). Data © GeoNames (CC BY 4.0)."))

    # ------------------------------------------------------------------ files

    def download(self):
        base = settings.GEONAMES_URL.rstrip("/") + "/"
        folder = tempfile.mkdtemp(prefix="geonames-")
        for name in ("IN.zip", "admin1CodesASCII.txt", "admin2Codes.txt"):
            self.stdout.write(f"Downloading {base}{name} …")
            req = urllib.request.Request(base + name, headers={"User-Agent": "InternConnect/1.0"})
            try:
                with urllib.request.urlopen(req, timeout=300) as r, open(os.path.join(folder, name), "wb") as fh:
                    while chunk := r.read(1 << 20):
                        fh.write(chunk)
            except Exception as exc:
                raise CommandError(f"Couldn't download {name} from GeoNames: {exc}")
        return folder

    def codes(self, path, prefix):
        """admin1/admin2 code files: 'IN.09<TAB>Gujarat…' -> {'09': 'Gujarat'} / {'09.474': 'Vadodara'}."""
        if not os.path.exists(path):
            raise CommandError(f"Missing {path}")
        out = {}
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                parts = line.rstrip("\n").split("\t")
                if len(parts) >= 3 and parts[0].startswith(prefix):
                    # Prefer the ASCII name; strip GeoNames' "District" suffix for nicer labels.
                    out[parts[0][len(prefix):]] = clean_district((parts[2] or parts[1]).strip())
        return out

    def rows(self, folder):
        """Populated places (feature class P) from IN.txt / IN.zip, as GeoNames column lists."""
        txt, zipped = os.path.join(folder, "IN.txt"), os.path.join(folder, "IN.zip")
        if os.path.exists(txt):
            fh = open(txt, encoding="utf-8")
        elif os.path.exists(zipped):
            fh = io.TextIOWrapper(zipfile.ZipFile(zipped).open("IN.txt"), encoding="utf-8")
        else:
            raise CommandError(f"No IN.txt or IN.zip in {folder}")
        with fh:
            for row in csv.reader(fh, delimiter="\t", quoting=csv.QUOTE_NONE):
                if len(row) >= 15 and row[6] == "P" and row[8] == "IN":
                    yield row
