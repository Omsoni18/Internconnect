"""Nearby colleges, coworking spaces, libraries, hostels and stations (OpenStreetMap)."""
import json
import tempfile
from io import StringIO
from pathlib import Path

from django.core.management import call_command

from core.management.commands.import_amenities import classify
from core.models import Amenity

from .helpers import BaseTestCase

FEATURES = [
    {"id": "n1", "geometry": {"type": "Point", "coordinates": [73.1812, 22.3072]},
     "properties": {"amenity": "university", "name": "MSU Baroda", "addr:city": "Vadodara"}},
    {"id": "a10", "geometry": {"type": "Polygon", "coordinates": [[[73.19, 22.31], [73.20, 22.31], [73.20, 22.32], [73.19, 22.31]]]},
     "properties": {"amenity": "library", "name": "Central Library", "website": "https://lib.example.in"}},
    {"id": "n2", "geometry": {"type": "Point", "coordinates": [73.17, 22.30]},
     "properties": {"railway": "station", "name": "Vadodara Junction"}},
    {"id": "n3", "geometry": {"type": "Point", "coordinates": [72.87, 19.07]},
     "properties": {"amenity": "coworking_space", "name": "Desk Hub Mumbai"}},
    {"id": "n4", "geometry": {"type": "Point", "coordinates": [73.18, 22.30]},
     "properties": {"amenity": "library"}},                                   # no name: skipped
    {"id": "n5", "geometry": {"type": "Point", "coordinates": [73.18, 22.30]},
     "properties": {"amenity": "cafe", "name": "Chai Point"}},                # not an amenity we keep
]


class AmenityTests(BaseTestCase):
    def load(self):
        d = tempfile.mkdtemp()
        src = Path(d) / "a.geojsonseq"
        src.write_text("".join("\x1e" + json.dumps(f) + "\n" for f in FEATURES))
        dump = Path(d) / "amenities.json.gz"
        call_command("import_amenities", "--from-geojsonseq", str(src), "--dump", str(dump), stdout=StringIO())
        return dump

    def test_classify(self):
        self.assertEqual(classify({"amenity": "college"}), "college")
        self.assertEqual(classify({"office": "coworking"}), "coworking")
        self.assertEqual(classify({"tourism": "hostel"}), "hostel")
        self.assertEqual(classify({"public_transport": "station"}), "station")
        self.assertIsNone(classify({"amenity": "cafe"}))

    def test_dump_then_import_is_idempotent(self):
        dump = self.load()
        self.assertEqual(Amenity.objects.count(), 0)  # dump only
        out = StringIO()
        call_command("import_amenities", "--file", str(dump), stdout=out)
        self.assertIn("4 added", out.getvalue())
        lib = Amenity.objects.get(name="Central Library")
        self.assertEqual((lib.osm_type, lib.osm_id, lib.kind, lib.website), ("way", 5, "library", "https://lib.example.in"))
        out = StringIO()
        call_command("import_amenities", "--file", str(dump), stdout=out)
        self.assertIn("up to date", out.getvalue())

    def test_api_viewport_and_nearby(self):
        call_command("import_amenities", "--file", str(self.load()), stdout=StringIO())
        url = self.url("/geo/amenities/")
        r = self.client.get(url, {"bbox": "73.0,22.2,73.4,22.5"})
        self.assertEqual(sorted(x["name"] for x in r.json()["results"]), ["Central Library", "MSU Baroda", "Vadodara Junction"])
        r = self.client.get(url, {"bbox": "73.0,22.2,73.4,22.5", "kinds": "station"})
        self.assertEqual([x["kind_label"] for x in r.json()["results"]], ["Station"])
        r = self.client.get(url, {"bbox": "68,8,97,37"})  # all of India: zoom in first
        self.assertTrue(r.json()["zoom_in"])
        r = self.client.get(url, {"near": "22.3072,73.1812", "radius_km": "5"})
        names = [x["name"] for x in r.json()["results"]]
        self.assertEqual(names[0], "MSU Baroda")
        self.assertNotIn("Desk Hub Mumbai", names)
        self.assertLess(r.json()["results"][0]["distance_km"], 0.1)
        self.assertEqual(self.client.get(url, {"kinds": "pub", "bbox": "73,22,73.4,22.5"}).status_code, 400)
        self.assertEqual(self.client.get(url).status_code, 400)
