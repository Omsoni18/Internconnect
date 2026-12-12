import gzip
import json
import tempfile
from io import StringIO

from django.core.management import call_command

from core.models import AdminArea, DataImport

from .helpers import BaseTestCase


def square(w, s, e, n):
    return {"type": "Polygon", "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]]}


def area(key, level, name, box, parents=None, **kw):
    return {"key": key, "level": level, "name": name, "bbox": list(box), "geometry": square(*box),
            "parents": parents or {}, "source": "OpenStreetMap contributors", "license": "ODbL 1.0",
            "verification": "community", "version": "2026-12-01", **kw}


STATE = area("relation:1", "state", "Maharashtra", (72.0, 15.6, 80.9, 22.0))
DISTRICT = area("relation:2", "district", "Mumbai Suburban", (72.75, 19.0, 73.0, 19.3), {"state": "relation:1"})
TALUKA = area("relation:3", "subdistrict", "Andheri", (72.8, 19.08, 72.9, 19.15),
              {"district": "relation:2", "state": "relation:1"}, lgd="4000")
PAYLOAD = {"version": "2026-12-01", "counts": {"state": 1, "district": 1, "subdistrict": 1},
           "areas": [STATE, DISTRICT, TALUKA]}


class AdminAreaTests(BaseTestCase):
    def import_payload(self, payload=PAYLOAD):
        with tempfile.NamedTemporaryFile(suffix=".json.gz", delete=False) as fh:
            path = fh.name
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            json.dump(payload, fh)
        out = StringIO()
        call_command("import_admin_areas", "--file", path, stdout=out)
        return out.getvalue()

    def setUp(self):
        super().setUp()
        self.import_payload()
        self.state, self.district, self.taluka = (AdminArea.objects.get(key=k) for k in ("relation:1", "relation:2", "relation:3"))
        # One company pinned inside the district, one in Pune (same state, other district).
        self.inside = self.make_company("a@in.in", "Andheri Analytics")
        cp = self.inside.company_profile
        cp.latitude, cp.longitude = 19.11, 72.85
        cp.save()
        self.outside = self.make_company("p@pune.in", "Pune Works")
        cp = self.outside.company_profile
        cp.city = self.pune
        cp.save()
        self.make_internship(self.inside, title="Mapping Intern")
        self.make_internship(self.inside, title="GIS Analyst", kind="job")
        self.make_internship(self.outside, title="Pune Intern", city=self.pune)

    def test_import_links_parents_and_computes_size(self):
        self.assertEqual((self.taluka.parent, self.taluka.district, self.taluka.state), (self.district, self.district, self.state))
        self.assertEqual(self.district.parent, self.state)
        self.assertAlmostEqual(self.district.area_km2, 0.25 * 0.3 * 111.32 ** 2 * 0.945, delta=40)
        self.assertEqual(self.taluka.lgd_code, "4000")
        # Same file again: nothing to do. A newer file updates and removes.
        self.assertIn("up to date", self.import_payload())
        smaller = {**PAYLOAD, "areas": [STATE, {**DISTRICT, "name": "Mumbai Suburban District"}]}
        out = self.import_payload(smaller)
        self.assertIn("0 added, 1 updated, 1 removed", out)
        self.assertFalse(AdminArea.objects.filter(key="relation:3").exists())
        self.assertTrue(DataImport.objects.filter(key="admin-areas").exists())

    def test_shapes_by_level_and_view(self):
        r = self.client.get(self.url("/geo/areas/"), {"level": "district,subdistrict", "bbox": "72.7,18.9,73.1,19.4"})
        self.assertEqual(r.status_code, 200)
        data = json.loads(r.content)
        self.assertEqual({f["properties"]["name"] for f in data["features"]}, {"Mumbai Suburban", "Andheri"})
        self.assertEqual(data["features"][0]["geometry"]["type"], "Polygon")
        self.assertIn("max-age", r["Cache-Control"])
        # Talukas are skipped when the view is too big (whole country); states always come.
        r = self.client.get(self.url("/geo/areas/"), {"level": "state,subdistrict", "bbox": "60,5,100,38"})
        self.assertEqual([f["properties"]["name"] for f in json.loads(r.content)["features"]], ["Maharashtra"])
        # A view elsewhere: nothing.
        r = self.client.get(self.url("/geo/areas/"), {"level": "district", "bbox": "88,22,89,23"})
        self.assertEqual(json.loads(r.content)["features"], [])
        self.assertEqual(self.client.get(self.url("/geo/areas/"), {"level": "planet"}).status_code, 400)

    def test_detail_parents_children_and_opportunities(self):
        d = self.client.get(self.url(f"/geo/areas/{self.district.id}/")).json()
        self.assertEqual((d["name"], d["level_label"], d["state"]["name"]), ("Mumbai Suburban", "District", "Maharashtra"))
        self.assertEqual([c["name"] for c in d["children"]], ["Andheri"])
        self.assertEqual((d["companies"], d["internships"], d["jobs"]), (1, 1, 1))
        self.assertEqual(d["coverage"], {"subdistrict": True, "municipality": False, "ward": False})
        self.assertEqual((d["source"], d["license"], d["dataset_version"]), ("OpenStreetMap contributors", "ODbL 1.0", "2026-12-01"))
        s = self.client.get(self.url(f"/geo/areas/{self.state.id}/")).json()
        self.assertEqual(s["companies"], 2)  # Pune's city centre is in the state too
        self.assertEqual(self.client.get(self.url("/geo/areas/999999/")).status_code, 404)

    def test_map_and_search_filter_by_area(self):
        r = self.client.get(self.url("/companies/map/"), {"area": self.district.id}).json()
        self.assertEqual([c["name"] for c in r["results"]], ["Andheri Analytics"])
        r = self.client.get(self.url("/companies/map/"), {"area": self.state.id}).json()
        self.assertEqual(r["count"], 2)
        r = self.client.get(self.url("/internships/"), {"area": self.district.id, "kind": "internship"}).json()
        self.assertEqual([x["title"] for x in r["results"]], ["Mapping Intern"])

    def test_map_filters_by_work_type_and_duration(self):
        from internships.models import Internship
        Internship.objects.filter(title="Mapping Intern").update(internship_type="part_time", duration_months=2)
        r = self.client.get(self.url("/companies/map/"), {"internship_type": "part_time"}).json()
        self.assertEqual([c["name"] for c in r["results"]], ["Andheri Analytics"])
        r = self.client.get(self.url("/companies/map/"), {"duration": "2"}).json()
        self.assertEqual([c["name"] for c in r["results"]], ["Andheri Analytics"])
        r = self.client.get(self.url("/companies/map/"), {"duration": "1"}).json()
        self.assertEqual(r["results"], [])

    def test_searched_district_uses_the_imported_border(self):
        with self.settings(), __import__("unittest.mock").mock.patch("urllib.request.urlopen") as m:
            r = self.client.get(self.url("/geo/boundary/"), {"at": "19.11,72.85", "kind": "district", "name": "Mumbai Suburban"})
        res = r.json()["result"]
        self.assertEqual((res["name"], res["admin_area"]), ("Mumbai Suburban", self.district.id))
        m.assert_not_called()

    def test_coverage(self):
        c = self.client.get(self.url("/geo/areas/coverage/")).json()
        self.assertEqual(c["counts"], {"state": 1, "district": 1, "subdistrict": 1, "municipality": 0, "ward": 0})
        self.assertEqual(c["detail_states"], ["Maharashtra"])
        stamp = DataImport.objects.get(key="admin-areas").note
        self.assertTrue(stamp)
        self.assertEqual(c["stamp"], stamp)  # changes with each import, so the map refetches borders


class OfficialBordersTests(BaseTestCase):
    """Survey of India states/districts/sub-districts replace OpenStreetMap's; OSM city limits stay
    and link to the official district by position."""

    def write(self, payload):
        with tempfile.NamedTemporaryFile(suffix=".json.gz", delete=False) as fh:
            path = fh.name
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            json.dump(payload, fh)
        return path

    def test_official_levels_win_and_parents_link_across_sources(self):
        city = area("relation:9", "municipality", "Mumbai", (72.8, 19.0, 72.95, 19.25), {"district": "relation:2"})
        osm = self.write({**PAYLOAD, "areas": [STATE, DISTRICT, TALUKA, city]})
        soi_state = area("soi:state:27", "state", "Maharashtra", (72.0, 15.6, 80.9, 22.0), source="Survey of India", lgd="27")
        soi_district = area("soi:district:519", "district", "Mumbai Suburban", (72.7, 18.95, 73.05, 19.3), source="Survey of India")
        soi = self.write({"version": "2026-12-11", "levels": ["district", "state", "subdistrict"],
                          "areas": [soi_state, soi_district]})
        out = StringIO()
        call_command("import_admin_areas", "--file", osm, "--file", soi, stdout=out)
        self.assertEqual(set(AdminArea.objects.values_list("key", flat=True)), {"soi:state:27", "soi:district:519", "relation:9"})
        mumbai = AdminArea.objects.get(key="relation:9")
        self.assertEqual((mumbai.parent.key, mumbai.district.key, mumbai.state.key), ("soi:district:519",) * 2 + ("soi:state:27",))
        self.assertEqual(AdminArea.objects.get(key="soi:district:519").parent.key, "soi:state:27")
        self.assertEqual(AdminArea.objects.get(key="soi:state:27").source, "Survey of India")
        # Same two files: nothing to do.
        out = StringIO()
        call_command("import_admin_areas", "--file", osm, "--file", soi, stdout=out)
        self.assertIn("up to date", out.getvalue())


class LongKeyTests(BaseTestCase):
    def test_long_keys_are_shortened_consistently(self):
        from core.management.commands.import_admin_areas import short_key
        long = "soi:subdistrict:andhra pradesh/sri potti sriramulu nellore/nellore (rural)"
        self.assertLessEqual(len(short_key(long)), 40)
        self.assertEqual(short_key(long), short_key(long))
        self.assertEqual(short_key("soi:district:519"), "soi:district:519")


class JsonLinesFileTests(BaseTestCase):
    def test_imports_the_json_lines_layout(self):
        with tempfile.NamedTemporaryFile(suffix=".json.gz", delete=False) as fh:
            path = fh.name
        rows = [area("soi:state:24", "state", "Gujarat", (68.1, 20.1, 74.5, 24.7), source="Survey of India")]
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            fh.write(json.dumps({"format": "lines", "version": "2026-12-11", "levels": ["state"]}) + "\n")
            for r in rows:
                fh.write(json.dumps(r) + "\n")
        call_command("import_admin_areas", "--file", path, stdout=StringIO())
        self.assertEqual(AdminArea.objects.get(key="soi:state:24").name, "Gujarat")


class CountryOutlineTests(BaseTestCase):
    def test_india_is_its_states_merged(self):
        from django.core.cache import cache
        cache.delete("geo:india-outline:v1")
        with tempfile.NamedTemporaryFile(suffix=".json.gz", delete=False) as fh:
            path = fh.name
        with gzip.open(path, "wt", encoding="utf-8") as fh:
            json.dump({**PAYLOAD, "areas": [STATE, area("relation:9", "state", "Goa", (73.6, 14.9, 74.3, 15.8))]}, fh)
        call_command("import_admin_areas", "--file", path, stdout=StringIO())
        r = self.client.get(self.url("/geo/boundary/"), {"at": "20.5,78.9", "kind": "country", "name": "India"}).json()
        self.assertEqual(r["result"]["name"], "India")
        self.assertIn(r["result"]["geometry"]["type"], ("Polygon", "MultiPolygon"))
        self.assertAlmostEqual(r["result"]["bbox"][0], 72.0)
        r = self.client.get(self.url("/geo/boundary/"), {"at": "28,84", "kind": "country", "name": "Nepal"}).json()
        self.assertIsNone(r["result"])
