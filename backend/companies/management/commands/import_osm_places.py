"""Import real offices from OpenStreetMap as unclaimed company listings for the map.

    python manage.py import_osm_places --city Bengaluru --city Pune
    python manage.py import_osm_places --all-cities            # every city in the reference table
    python manage.py import_osm_places --city Pune --file pune.json   # use a saved Overpass response

Data © OpenStreetMap contributors, available under the Open Database License (ODbL).
Imported places carry no internships, ratings or reviews: those only exist once the real
company joins InternConnect and is verified.
"""
import json
import time
import urllib.parse
import urllib.request
from decimal import Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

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


def overpass_query(lat, lng, radius_m):
    around = f"(around:{radius_m},{lat},{lng})"
    office = "|".join(sorted(OFFICE_TYPES))
    parts = [f'nwr["office"~"^({office})$"]["name"]{around};']
    parts += [f'nwr["{k}"="{v}"]["name"]{around};' for k, v in OTHER_TYPES]
    return f"[out:json][timeout:180];({''.join(parts)});out center tags;"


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


class Command(BaseCommand):
    help = "Import real offices from OpenStreetMap (Overpass API) as unclaimed map listings."

    def add_arguments(self, parser):
        parser.add_argument("--city", action="append", default=[], help="City name from the reference table (repeatable)")
        parser.add_argument("--all-cities", action="store_true")
        parser.add_argument("--radius-km", type=float, default=15)
        parser.add_argument("--file", help="Read an Overpass JSON response from this file instead of the network")
        parser.add_argument("--pause", type=float, default=8, help="Seconds between Overpass requests (be polite)")

    def handle(self, *args, **opts):
        if opts["all_cities"]:
            cities = list(City.objects.all())
        else:
            cities = []
            for name in opts["city"]:
                c = City.objects.filter(name__iexact=name).first()
                if not c:
                    raise CommandError(f"Unknown city {name!r}. Use a name from the cities table.")
                cities.append(c)
        if not cities:
            raise CommandError("Pass --city NAME (repeatable) or --all-cities.")
        if opts["file"] and len(cities) != 1:
            raise CommandError("--file works with exactly one --city.")

        cats = {c.slug: c for c in Category.objects.all()}
        for i, city in enumerate(cities):
            if i and not opts["file"]:
                time.sleep(opts["pause"])
            data = self.load(city, opts)
            created, updated, hidden = self.store(city, data.get("elements", []), cats)
            self.stdout.write(self.style.SUCCESS(
                f"{city.name}: {created} new, {updated} updated, {hidden} no longer on OSM (hidden)"))

    def load(self, city, opts):
        if opts["file"]:
            with open(opts["file"], encoding="utf-8") as fh:
                return json.load(fh)
        q = overpass_query(city.latitude, city.longitude, int(opts["radius_km"] * 1000))
        req = urllib.request.Request(
            settings.OVERPASS_URL, data=urllib.parse.urlencode({"data": q}).encode(),
            headers={"User-Agent": f"InternConnect/1.0 (+{settings.FRONTEND_URL})"})
        try:
            with urllib.request.urlopen(req, timeout=240) as r:
                return json.load(r)
        except Exception as exc:  # network errors, 429/504 from a busy Overpass server
            raise CommandError(f"Overpass request for {city.name} failed: {exc}. Try again later or use --file.")

    @transaction.atomic
    def store(self, city, elements, cats):
        created = updated = 0
        seen = set()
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
            key = (el["type"], int(el["id"]))
            seen.add(key)
            defaults = {
                "name": name[:200], "kind": kind, "category": cats.get(slug), "city": city,
                "address": address_of(tags), "website": clean_url(tags.get("website") or tags.get("contact:website")),
                "latitude": Decimal(str(lat)).quantize(Decimal("0.000001")),
                "longitude": Decimal(str(lng)).quantize(Decimal("0.000001")),
            }
            obj, was_created = CompanyPlace.objects.get_or_create(osm_type=key[0], osm_id=key[1], defaults=defaults)
            if was_created:
                created += 1
                continue
            for k, v in defaults.items():
                setattr(obj, k, v)
            if obj.claimed_by_id is None:
                obj.is_hidden = False
            obj.save()
            updated += 1
        stale = [p.pk for p in CompanyPlace.objects.filter(city=city, claimed_by__isnull=True, is_hidden=False)
                 .only("osm_type", "osm_id") if (p.osm_type, p.osm_id) not in seen]
        CompanyPlace.objects.filter(pk__in=stale).update(is_hidden=True)
        return created, updated, len(stale)
