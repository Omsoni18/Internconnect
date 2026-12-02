"""India gazetteer import (GeoNames format) and the type-to-search places API."""
import os
import tempfile
from io import StringIO

from django.core.management import call_command

from core.models import City, DataImport
from internships.models import Internship

from .helpers import BaseTestCase


def gn(gid, name, lat, lng, code, admin1, admin2, pop=0, alt="", ascii=None):
    """One line of GeoNames' IN.txt (19 tab-separated columns)."""
    cols = [str(gid), name, ascii or name, alt, str(lat), str(lng), "P", code, "IN", "", admin1, admin2, "", "",
            str(pop), "", "", "Asia/Kolkata", "2024-01-01"]
    return "\t".join(cols)


ROWS = [
    # The seeded major city Vadodara: matched by its alternate name, enriched, id kept.
    gn(1253573, "Vadodara", 22.2994, 73.2081, "PPLA2", "09", "474", 1_409_476, alt="Baroda,Barodā"),
    gn(1273000, "Dabhoi", 22.1833, 73.4333, "PPL", "09", "474", 56_000),
    gn(1273001, "Chandod", 21.9833, 73.45, "PPL", "09", "474", 3_000),
    gn(1273002, "Dabka", 22.4, 73.0, "PPL", "09", "474"),
    gn(1273003, "Alkapuri", 22.31, 73.17, "PPLX", "09", "474"),
    gn(1273004, "Old Fort", 22.3, 73.2, "PPLH", "09", "474"),          # historical -> skipped
    gn(1273005, "Puri", 19.8, 85.83, "PPLA2", "21", "1", 200_000),      # Orissa -> Odisha, a city
    gn(1273006, "Dabholi", 18.6, 73.1, "PPL", "16", "", 900),           # no district
    gn(1273007, "Kalyān", 19.24, 73.13, "PPL", "16", "", 1000, ascii="Kalyan"),
    gn(1273008, "Navi Vadodara", 22.35, 73.15, "PPL", "09", "474", 500),
]
ADMIN1 = "IN.09\tGujarat\tGujarat\t1270770\nIN.21\tOrissa\tOrissa\t1261029\nIN.16\tMaharashtra\tMaharashtra\t1264418\n"
ADMIN2 = "IN.09.474\tVadodara\tVadodara District\t1253572\nIN.21.1\tDistrict Puri\tDistrict Puri\t1259184\n"


class IndiaPlacesTests(BaseTestCase):
    def import_sample(self, rows=ROWS):
        folder = tempfile.mkdtemp()
        with open(os.path.join(folder, "IN.txt"), "w", encoding="utf-8") as fh:
            fh.write("\n".join(rows) + "\n")
        with open(os.path.join(folder, "admin1CodesASCII.txt"), "w", encoding="utf-8") as fh:
            fh.write(ADMIN1)
        with open(os.path.join(folder, "admin2Codes.txt"), "w", encoding="utf-8") as fh:
            fh.write(ADMIN2)
        out = StringIO()
        call_command("import_india_places", "--dir", folder, stdout=out)
        return out.getvalue()

    def test_import_enriches_majors_and_adds_everything_else(self):
        vadodara = City.objects.get(name="Vadodara")
        before = City.objects.count()
        out = self.import_sample()
        self.assertIn("8 added, 1 major cities enriched, 1 skipped", out)
        self.assertEqual(City.objects.count(), before + 8)
        self.assertTrue(City.objects.filter(name="Kalyan").exists())  # ASCII spelling stored
        vadodara.refresh_from_db()
        self.assertEqual((vadodara.geonames_id, vadodara.district, vadodara.is_major), (1253573, "Vadodara", True))
        dabhoi = City.objects.get(name="Dabhoi")
        self.assertEqual((dabhoi.kind, dabhoi.district, dabhoi.state, dabhoi.is_major), ("town", "Vadodara", "Gujarat", False))
        self.assertEqual(str(dabhoi), "Dabhoi, Vadodara, Gujarat")
        self.assertEqual(City.objects.get(name="Chandod").kind, "village")
        self.assertEqual(City.objects.get(name="Alkapuri").kind, "locality")
        puri = City.objects.get(name="Puri")
        self.assertEqual((puri.state, puri.kind, puri.district), ("Odisha", "city", "Puri"))
        self.assertFalse(City.objects.filter(name="Old Fort").exists())
        self.assertTrue(DataImport.objects.filter(key="geonames-in").exists())
        # Re-running adds nothing; --skip-if-done is a no-op.
        self.assertIn("0 added", self.import_sample())
        out = StringIO()
        call_command("import_india_places", "--skip-if-done", stdout=out)
        self.assertIn("already imported", out.getvalue())

    def test_places_search_states_districts(self):
        self.import_sample()
        r = self.client.get(self.url("/geo/places/?q=dab"))
        self.assertEqual(r.status_code, 200)
        names = [p["name"] for p in r.json()["results"]]
        self.assertEqual(names[:3], ["Dabhoi", "Dabholi", "Dabka"])  # town first, then villages by population/name
        self.assertEqual(r.json()["results"][0]["label"], "Dabhoi, Vadodara, Gujarat")
        exact = self.client.get(self.url("/geo/places/?q=vadodara")).json()["results"][0]
        self.assertEqual((exact["name"], exact["is_major"]), ("Vadodara", True))
        self.assertEqual(self.client.get(self.url("/geo/places/?q=d")).status_code, 400)
        r = self.client.get(self.url("/geo/places/?state=Gujarat&district=Vadodara&kind=village"))
        self.assertEqual([p["name"] for p in r.json()["results"]], ["Chandod", "Dabka", "Navi Vadodara"])
        self.assertEqual(r.json()["count"], 3)
        page2 = self.client.get(self.url("/geo/places/?state=Gujarat&district=Vadodara&kind=village&limit=2&offset=2")).json()
        self.assertEqual([p["name"] for p in page2["results"]], ["Navi Vadodara"])
        # A later word in the name matches too; the ASCII spelling is searchable.
        names = [p["name"] for p in self.client.get(self.url("/geo/places/?q=vadodara")).json()["results"]]
        self.assertEqual(names[:2], ["Vadodara", "Navi Vadodara"])
        self.assertEqual(self.client.get(self.url("/geo/places/?q=kalyan")).json()["results"][0]["name"], "Kalyan")
        pk = City.objects.get(name="Chandod").pk
        self.assertEqual(self.client.get(self.url(f"/geo/places/{pk}/")).json()["district"], "Vadodara")
        states = self.client.get(self.url("/geo/states/")).json()["results"]
        self.assertIn("Odisha", states)
        self.assertNotIn("Orissa", states)
        self.assertIn("Vadodara", self.client.get(self.url("/geo/districts/?state=Gujarat")).json()["results"])
        # /meta/ only ships the major cities.
        meta = self.client.get(self.url("/meta/")).json()
        self.assertNotIn("Chandod", [c["name"] for c in meta["cities"]])
        self.assertIn("Odisha", meta["states"])

    def test_village_listing_and_district_filter(self):
        self.import_sample()
        company = self.make_company()
        village = City.objects.get(name="Chandod")
        self.make_internship(company, title="Farm data intern", city=village)
        self.make_internship(company, title="Mumbai intern", city=self.mumbai)
        r = self.client.get(self.url("/internships/?state=Gujarat&district=Vadodara"))
        self.assertEqual([x["title"] for x in r.json()["results"]], ["Farm data intern"])
        self.assertIn("Chandod", r.json()["results"][0]["city"]["name"] if isinstance(r.json()["results"][0]["city"], dict)
                      else str(r.json()["results"][0]["city"]))
        # Nearby search measures from a village too.
        r = self.client.get(self.url(f"/internships/?near={City.objects.get(name='Dabhoi').pk}&distance=50&sort=distance"))
        self.assertEqual(r.json()["results"][0]["title"], "Farm data intern")
        self.assertEqual(Internship.objects.count(), 2)
