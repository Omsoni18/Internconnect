from pathlib import Path
import json
import tempfile
from io import StringIO

from django.core.management import call_command

from companies.models import CompanyPlace, PlaceClaim
from notifications.models import Notification

from .helpers import BaseTestCase

OVERPASS = {"elements": [
    {"type": "node", "id": 101, "lat": 19.0596, "lon": 72.8656,
     "tags": {"office": "it", "name": "Bandra Software Pvt Ltd", "addr:street": "BKC Road", "addr:city": "Mumbai",
              "website": "bandrasoft.example"}},
    {"type": "way", "id": 202, "center": {"lat": 19.0176, "lon": 72.8562},
     "tags": {"amenity": "hospital", "name": "Dadar General Hospital"}},
    {"type": "node", "id": 303, "lat": 19.1, "lon": 72.9, "tags": {"office": "it"}},  # no name -> skipped
    {"type": "node", "id": 404, "lat": 19.1, "lon": 72.9,
     "tags": {"office": "it", "name": "Closed Co", "disused:office": "it"}},  # disused -> skipped
    {"type": "node", "id": 505, "lat": 19.1, "lon": 72.9, "tags": {"office": "government", "name": "Ward Office"}},
]}
BBOX = "72.7,18.9,73.0,19.3"



def box_of(query):
    import re
    return [float(x) for x in re.search(r"\[bbox:([^\]]+)\]", query).group(1).split(",")]


def box_contains(query, city):
    s, w, n, e = box_of(query)
    return s <= float(city.latitude) <= n and w <= float(city.longitude) <= e


class PlacesTests(BaseTestCase):
    def import_file(self, data):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump(data, fh)
        out = StringIO()
        call_command("import_osm_places", "--city", "Mumbai", "--file", fh.name, stdout=out)
        return out.getvalue()

    def test_import_maps_categories_and_skips_unusable(self):
        out = self.import_file(OVERPASS)
        self.assertIn("2 new", out)
        it = CompanyPlace.objects.get(osm_id=101)
        self.assertEqual((it.category.slug, it.kind, it.city, it.website), ("computer-science-it", "it", self.mumbai,
                                                                           "https://bandrasoft.example"))
        self.assertIn("BKC Road", it.address)
        self.assertEqual(CompanyPlace.objects.get(osm_type="way", osm_id=202).category.slug, "healthcare")
        # Re-import without the hospital: it is hidden, the other is updated, nothing duplicated.
        out = self.import_file({"elements": OVERPASS["elements"][:1]})
        self.assertIn("0 new, 1 updated, 1 no longer on OSM", out)
        self.assertTrue(CompanyPlace.objects.get(osm_id=202).is_hidden)
        self.assertEqual(CompanyPlace.objects.count(), 2)

    def test_all_cities_continues_past_failures_and_resumes(self):
        """A failed city doesn't stop the import; --missing-only retries just the failed ones."""
        import io
        from unittest import mock

        from core.models import City
        calls = []

        def fake_urlopen(req, timeout=None):
            body = urllib.parse.parse_qs(req.data.decode())["data"][0]
            calls.append(req.full_url)
            if box_contains(body, self.pune):
                raise OSError("504 Gateway Timeout")
            return io.BytesIO(json.dumps(OVERPASS).encode())

        import urllib.parse
        with self.settings(OVERPASS_URL="https://a.example/api,https://b.example/api"), \
                mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), mock.patch("time.sleep"):
            out, err = StringIO(), StringIO()
            call_command("import_osm_places", "--all-cities", "--retries", "1", stdout=out, stderr=err)
        self.assertIn("Overpass request for Pune failed", err.getvalue())
        self.assertIn("1 failed", out.getvalue())
        self.assertTrue(any("b.example" in u for u in calls))  # retried on the fallback server
        self.assertIsNone(City.objects.get(pk=self.pune.pk).osm_imported_at)
        self.assertIsNotNone(City.objects.get(pk=self.mumbai.pk).osm_imported_at)
        self.assertGreater(CompanyPlace.objects.count(), 0)
        # Resume: only Pune is fetched again.
        calls.clear()
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps({"elements": []}).encode())) as m, \
                mock.patch("time.sleep"):
            call_command("import_osm_places", "--all-cities", "--missing-only", stdout=StringIO())
        self.assertEqual(m.call_count, 1)
        self.assertIsNotNone(City.objects.get(pk=self.pune.pk).osm_imported_at)
        out = StringIO()
        call_command("import_osm_places", "--all-cities", "--missing-only", stdout=out)
        self.assertIn("imported already", out.getvalue())

    def test_big_city_falls_back_to_four_tiles(self):
        """If the whole-city request times out, four smaller tiles are fetched and merged."""
        import io
        import urllib.parse
        from unittest import mock

        from core.models import City
        sizes = []

        def fake_urlopen(req, timeout=None):
            body = urllib.parse.parse_qs(req.data.decode())["data"][0]
            s, w, n, e = box_of(body)
            sizes.append(round(n - s, 3))
            if n - s > 0.2:  # the whole city
                raise TimeoutError("The read operation timed out")
            return io.BytesIO(json.dumps(OVERPASS).encode())  # every tile returns the same two places

        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), mock.patch("time.sleep"):
            err = StringIO()
            call_command("import_osm_places", "--city", "Mumbai", "--retries", "0", stdout=StringIO(), stderr=err)
        self.assertIn("trying 4 smaller tiles", err.getvalue())
        self.assertEqual(len(sizes), 5)
        self.assertEqual(CompanyPlace.objects.count(), 2)  # duplicates across tiles merged
        status = self.client.get("/api/v1/status/data/").json()
        self.assertIn("Run finished: 1 cities imported", status["office_import_now"]["note"])
        self.assertIsNotNone(City.objects.get(pk=self.mumbai.pk).osm_imported_at)

    def test_dump_then_import_from_saved_files(self):
        """GitHub Actions downloads the offices into files; the server imports them with no network."""
        import io
        import tempfile
        from unittest import mock

        from core.models import City
        with tempfile.TemporaryDirectory() as d:
            with mock.patch("urllib.request.urlopen", side_effect=lambda *a, **k: io.BytesIO(json.dumps(OVERPASS).encode())), \
                    mock.patch("time.sleep"):
                out = StringIO()
                call_command("import_osm_places", "--city", "Mumbai", "--dump-dir", d, stdout=out)
            self.assertIn("Saved 1 cities, 0 failed", out.getvalue())
            self.assertEqual(CompanyPlace.objects.count(), 0)  # dump only, nothing stored
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network")):
                call_command("import_osm_places", "--all-cities", "--missing-only", "--from-dir", d, stdout=StringIO())
                self.assertEqual(CompanyPlace.objects.filter(is_hidden=False).count(), 2)
                self.assertIsNotNone(City.objects.get(pk=self.mumbai.pk).osm_imported_at)
                self.assertIsNone(City.objects.get(pk=self.pune.pk).osm_imported_at)  # no file for Pune
                # Same files again: nothing to do.
                out = StringIO()
                call_command("import_osm_places", "--all-cities", "--missing-only", "--from-dir", d, stdout=out)
                self.assertIn("imported already", out.getvalue())
                # A newer download (new manifest stamp) refreshes the cities even though they were imported.
                (Path(d) / "manifest.json").write_text('{"generated_at": "2099-01-01T00:00:00Z"}')
                out = StringIO()
                call_command("import_osm_places", "--all-cities", "--missing-only", "--from-dir", d, stdout=out)
                self.assertIn("Mumbai: 0 new, 2 updated", out.getvalue())

    def test_refusing_server_is_dropped_and_working_one_preferred(self):
        import io
        import urllib.error
        from unittest import mock
        calls = []

        def fake_urlopen(req, timeout=None):
            calls.append(req.full_url)
            if "a.example" in req.full_url:
                raise urllib.error.HTTPError(req.full_url, 406, "Not Acceptable", {}, None)
            return io.BytesIO(json.dumps({"elements": []}).encode())

        with self.settings(OVERPASS_URL="https://a.example/api,https://b.example/api"), \
                mock.patch("urllib.request.urlopen", side_effect=fake_urlopen), mock.patch("time.sleep"):
            call_command("import_osm_places", "--all-cities", stdout=StringIO(), stderr=StringIO())
        self.assertEqual(sum("a.example" in u for u in calls), 1)  # refused once, never asked again

    def test_dump_from_osm_extract(self):
        """Offices cut out of a Geofabrik extract (osmium export) instead of Overpass."""
        import gzip
        import tempfile
        from unittest import mock

        from companies.management.commands.import_osm_places import city_file
        feats = [
            {"type": "Feature", "id": "n11", "geometry": {"type": "Point", "coordinates": [72.84, 19.06]},
             "properties": {"office": "it", "name": "Bandra Tech"}},
            {"type": "Feature", "id": "a44", "geometry": {"type": "Polygon", "coordinates": [[[72.85, 19.07], [72.86, 19.07], [72.86, 19.08], [72.85, 19.07]]]},
             "properties": {"amenity": "hospital", "name": "Area Hospital"}},
            {"type": "Feature", "id": "n12", "geometry": {"type": "Point", "coordinates": [72.84, 19.06]},
             "properties": {"office": "it"}},  # no name: skipped
            {"type": "Feature", "id": "n13", "geometry": {"type": "Point", "coordinates": [73.85, 18.52]},
             "properties": {"office": "lawyer", "name": "Pune Law"}},
        ]
        with tempfile.TemporaryDirectory() as d:
            src = Path(d) / "india.geojsonseq"
            src.write_text("".join("\x1e" + json.dumps(f) + "\n" for f in feats))
            out = StringIO()
            with mock.patch("urllib.request.urlopen", side_effect=AssertionError("no network")):
                call_command("import_osm_places", "--all-cities", "--dump-dir", d, "--from-geojsonseq", str(src), stdout=out)
            self.assertIn("3 named offices", out.getvalue())
            with gzip.open(city_file(d, self.mumbai), "rt") as fh:
                els = json.load(fh)["elements"]
            self.assertEqual({(e["type"], e["id"]) for e in els}, {("node", 11), ("way", 22)})
            call_command("import_osm_places", "--all-cities", "--from-dir", d, stdout=StringIO())
            self.assertEqual(CompanyPlace.objects.filter(is_hidden=False).count(), 3)

    def test_query_uses_bbox_not_around(self):
        from companies.management.commands.import_osm_places import bbox_around, overpass_query
        q = overpass_query(bbox_around(19.07, 72.87, 15000))
        self.assertIn("[bbox:", q)
        self.assertNotIn("around", q)
        self.assertIn('nwr["office"]["name"]', q)

    def test_map_api_bbox_and_filters(self):
        self.import_file(OVERPASS)
        r = self.client.get(self.url(f"/places/map/?bbox={BBOX}"))
        self.assertEqual(r.status_code, 200)
        names = {p["name"] for p in r.json()["results"]}
        self.assertEqual(names, {"Bandra Software Pvt Ltd", "Dadar General Hospital"})
        self.assertNotIn("website", r.json()["results"][0])
        self.assertEqual(len(self.client.get(self.url(f"/places/map/?bbox={BBOX}&category=healthcare")).json()["results"]), 1)
        self.assertEqual(len(self.client.get(self.url("/places/map/?bbox=77,12,77.5,12.5")).json()["results"]), 0)
        self.assertEqual(self.client.get(self.url("/places/map/?bbox=60,5,90,35")).status_code, 400)  # too large
        self.assertEqual(self.client.get(self.url("/places/map/?bbox=oops")).status_code, 400)

    def test_claim_flow(self):
        self.import_file(OVERPASS)
        place = CompanyPlace.objects.get(osm_id=101)
        company = self.make_company()
        rival = self.make_company("hr@rival.in", "Rival Ltd")
        admin = self.make_admin()
        student = self.make_student()

        self.login(student)
        self.assertEqual(self.client.post(self.url(f"/places/{place.id}/claim/")).status_code, 403)
        self.login(company)
        r = self.client.post(self.url(f"/places/{place.id}/claim/"), {"message": "We are Bandra Software"}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(self.client.post(self.url(f"/places/{place.id}/claim/")).status_code, 400)  # duplicate
        self.assertEqual(self.client.get(self.url(f"/places/{place.id}/")).json()["my_claim"]["status"], "pending")
        self.assertTrue(Notification.objects.filter(recipient=admin, link="/staff/claims").exists())
        self.login(rival)
        self.client.post(self.url(f"/places/{place.id}/claim/"), {}, format="json")

        self.login(admin)
        claims = self.client.get(self.url("/admin/place-claims/")).json()["results"]
        self.assertEqual(len(claims), 2)
        mine = next(c for c in claims if c["company"]["name"] == "Acme Labs")
        self.assertEqual(self.client.post(self.url(f"/admin/place-claims/{mine['id']}/"), {"decision": "reject"},
                                          format="json").status_code, 400)  # notes required
        r = self.client.post(self.url(f"/admin/place-claims/{mine['id']}/"), {"decision": "approve"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)

        place.refresh_from_db()
        cp = company.company_profile
        cp.refresh_from_db()
        self.assertEqual((place.claimed_by, place.is_hidden), (cp, True))
        self.assertEqual((float(cp.latitude), float(cp.longitude)), (19.0596, 72.8656))
        self.assertEqual(PlaceClaim.objects.get(company=rival.company_profile).status, "rejected")
        # Claimed office disappears from the unclaimed layer; the company itself shows with its exact pin.
        self.logout()
        names = {p["name"] for p in self.client.get(self.url(f"/places/map/?bbox={BBOX}")).json()["results"]}
        self.assertNotIn("Bandra Software Pvt Ltd", names)
        acme = next(c for c in self.client.get(self.url("/companies/map/")).json()["results"] if c["name"] == "Acme Labs")
        self.assertTrue(acme["location"]["precise"])
        self.assertEqual(self.client.get(self.url(f"/places/{place.id}/")).status_code, 404)


class StateListTests(BaseTestCase):
    def test_states_and_districts_query_only_distinct_values(self):
        from django.core.cache import cache
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        from core.models import City
        City.objects.create(name="Alpha", state="Kerala", district="Ernakulam", latitude=10, longitude=76)
        City.objects.create(name="Beta", state="Kerala", district="Ernakulam", latitude=10, longitude=76)
        City.objects.create(name="Gamma", state="Kerala", district="Thrissur", latitude=10, longitude=76)
        cache.clear()
        with CaptureQueriesContext(connection) as q:
            states = self.client.get(self.url("/meta/")).json()["states"]
            districts = self.client.get(self.url("/geo/districts/"), {"state": "kerala"}).json()["results"]
        self.assertEqual(states, sorted(set(states)))
        self.assertIn("Kerala", states)
        self.assertEqual(districts, ["Ernakulam", "Thrissur"])
        # The default ordering by name must not leak into SELECT DISTINCT (it made it scan every place).
        for sql in (x["sql"] for x in q.captured_queries if "DISTINCT" in x["sql"]):
            self.assertNotIn('"core_city"."name"', sql)
