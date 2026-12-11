import io
import json
from unittest import mock

from .helpers import BaseTestCase

PHOTON = {"features": [
    {"geometry": {"coordinates": [77.6245, 12.9352]},
     "properties": {"name": "Koramangala", "district": "Koramangala", "city": "Bengaluru", "state": "Karnataka",
                    "osm_key": "place", "osm_value": "suburb", "osm_type": "N", "osm_id": 245676}},
    {"geometry": {"coordinates": [71.5, 22.7]},
     "properties": {"name": "Gujarat", "country": "India", "osm_key": "boundary", "osm_value": "administrative",
                    "type": "state", "osm_type": "R", "osm_id": 1949080}},
    {"geometry": {"coordinates": [73.2, 22.3]},
     "properties": {"name": "Vadodara District", "state": "Gujarat", "osm_key": "boundary", "osm_value": "administrative",
                    "type": "county", "osm_type": "R", "osm_id": 1950012}},
    {"geometry": {"coordinates": [77.6, 12.9]}, "properties": {}},  # unnamed -> skipped
]}
OSRM = {"code": "Ok", "routes": [{"distance": 5321.4, "duration": 900.2,
        "geometry": {"type": "LineString", "coordinates": [[77.59, 12.97], [77.62, 12.93]]},
        "legs": [{"steps": [
            {"name": "MG Road", "distance": 400, "duration": 60, "maneuver": {"type": "depart", "bearing_after": 92}},
            {"name": "Hosur Road", "distance": 4900, "duration": 830, "maneuver": {"type": "turn", "modifier": "slight right"}},
            {"name": "", "distance": 0, "duration": 0, "maneuver": {"type": "roundabout", "exit": 2}},
            {"name": "", "distance": 0, "duration": 0, "maneuver": {"type": "arrive", "modifier": "left"}},
        ]}]}]}


def fake(payload):
    return mock.patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(payload).encode()))


class GeoTests(BaseTestCase):
    def test_search_normalises_and_caches(self):
        with fake(PHOTON) as m:
            r = self.client.get(self.url("/geo/search/?q=koramangala"))
            self.client.get(self.url("/geo/search/?q=koramangala"))
        self.assertEqual(r.status_code, 200)
        res = r.json()["results"]
        self.assertEqual(res[0], {"name": "Koramangala", "label": "Bengaluru, Karnataka", "lat": 12.9352, "lng": 77.6245,
                                  "type": "suburb", "area": "locality", "osm": "N245676"})
        # States and districts are administrative boundaries: their level comes from Photon's "type".
        self.assertEqual([(x["name"], x["area"], x["osm"]) for x in res[1:]],
                         [("Gujarat", "state", "R1949080"), ("Vadodara District", "district", "R1950012")])
        self.assertEqual(m.call_count, 1)
        url = m.call_args[0][0].full_url
        self.assertIn("photon.komoot.io", url)
        self.assertIn("bbox=68.0%2C6.0%2C97.5%2C37.6", url)
        self.assertEqual(self.client.get(self.url("/geo/search/?q=ab")).json()["results"], [])

    def test_route_with_turn_by_turn_steps(self):
        with fake(OSRM) as m:
            r = self.client.get(self.url("/geo/route/?from=12.97,77.59&to=12.93,77.62&mode=bike"))
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual((d["distance_m"], d["duration_s"], d["mode"]), (5321, 900, "bike"))
        self.assertEqual([s["instruction"] for s in d["steps"]], [
            "Head east on MG Road", "Turn slight right onto Hosur Road",
            "At the roundabout, take the 2nd exit", "Arrive at your destination, on the left"])
        self.assertIn("routed-bike/route/v1/driving/77.59,12.97;77.62,12.93", m.call_args[0][0].full_url)

    def test_route_validation_and_outage(self):
        self.assertEqual(self.client.get(self.url("/geo/route/?from=51.5,-0.1&to=12.93,77.62")).status_code, 400)
        self.assertEqual(self.client.get(self.url("/geo/route/?from=12.97,77.59&to=12.93,77.62&mode=jet")).status_code, 400)
        with fake({"code": "NoRoute", "routes": []}):
            self.assertEqual(self.client.get(self.url("/geo/route/?from=12.97,77.59&to=12.9,77.6")).status_code, 400)
        with mock.patch("urllib.request.urlopen", side_effect=OSError("down")):
            self.assertEqual(self.client.get(self.url("/geo/route/?from=12.97,77.59&to=12.8,77.6")).status_code, 503)

    def test_alternatives_and_no_google_modes(self):
        alt = json.loads(json.dumps(OSRM))
        second = dict(alt["routes"][0], distance=6100.0, duration=1010.0)
        alt["routes"].append(second)
        with fake(alt) as m:
            d = self.client.get(self.url("/geo/route/?from=12.97,77.59&to=12.93,77.62&mode=car")).json()
        self.assertIn("alternatives=2", m.call_args[0][0].full_url)
        self.assertEqual([a["distance_m"] for a in d["alternatives"]], [6100])
        self.assertNotIn("live_traffic", d)
        for mode in ("transit", "two_wheeler"):
            self.assertEqual(self.client.get(self.url(f"/geo/route/?from=12.97,77.59&to=12.93,77.62&mode={mode}")).status_code, 400)
        self.assertNotIn("google_routes", self.client.get(self.url("/auth/config/")).json())

    def test_search_leans_to_gujarat_without_location(self):
        with fake(PHOTON) as m:
            self.client.get(self.url("/geo/search/?q=dabhoi"))
        url = m.call_args[0][0].full_url
        self.assertIn("lat=22.6", url)
        self.assertIn("location_bias_scale", url)
        with fake(PHOTON) as m:
            self.client.get(self.url("/geo/search/?q=dabhoi&near=12.97,77.59"))
        self.assertIn("lat=12.97", m.call_args[0][0].full_url)

    def test_reverse_geocode(self):
        payload = {"features": [{"geometry": {"coordinates": [73.18, 22.31]}, "properties": {
            "name": "Alkapuri", "city": "Vadodara", "state": "Gujarat", "postcode": "390007"}}]}
        with fake(payload) as m:
            r = self.client.get(self.url("/geo/reverse/?at=22.31,73.18"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["result"]["city"], "Vadodara")
        self.assertIn("/reverse?lat=22.31", m.call_args[0][0].full_url)
        self.assertEqual(self.client.get(self.url("/geo/reverse/?at=51.5,-0.1")).status_code, 400)


NOMINATIM_CITY = {"name": "Vadodara", "display_name": "Vadodara, Vadodara District, Gujarat, India",
                  "addresstype": "city", "boundingbox": ["22.21", "22.39", "73.09", "73.27"],
                  "geojson": {"type": "Polygon", "coordinates": [[[73.09, 22.21], [73.27, 22.21], [73.27, 22.39],
                                                                    [73.09, 22.39], [73.09, 22.21]]]}}


class BoundaryTests(BaseTestCase):
    """OpenStreetMap lookups (the bundled municipal limits are switched off here)."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch("core.geo._city_outlines", return_value=[])
        patcher.start()
        self.addCleanup(patcher.stop)
        from django.core.cache import cache
        cache.clear()

    def get(self, **params):
        return self.client.get(self.url("/geo/boundary/"), params)

    def test_city_outline_is_returned_and_cached(self):
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(NOMINATIM_CITY).encode())) as m:
            r = self.get(at="22.3072,73.1812", kind="city")
            self.get(at="22.3072,73.1812", kind="city")
        self.assertEqual(r.status_code, 200)
        res = r.json()["result"]
        self.assertEqual((res["name"], res["type"], res["geometry"]["type"]), ("Vadodara", "city", "Polygon"))
        self.assertEqual(res["bbox"], [73.09, 22.21, 73.27, 22.39])
        self.assertEqual(m.call_count, 1)  # second call served from cache
        url = m.call_args[0][0].full_url
        self.assertIn("nominatim.openstreetmap.org/reverse", url)
        self.assertIn("zoom=10", url)
        self.assertIn("polygon_geojson=1", url)
        self.assertIn("InternConnect", m.call_args[0][0].get_header("User-agent"))

    def test_point_only_places_have_no_outline(self):
        village = {**NOMINATIM_CITY, "geojson": {"type": "Point", "coordinates": [73.1, 22.3]}}
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(village).encode())) as m:
            r = self.get(at="22.3,73.1", kind="village")
        self.assertIsNone(r.json()["result"])
        self.assertEqual(r.json()["approx_km"], 1.5)  # the map draws an approximate circle instead
        self.assertIn("zoom=14", m.call_args_list[0][0][0].full_url)

    def test_wrong_area_falls_back_to_the_named_place(self):
        # Reverse lookup lands on the neighbouring suburb; the search by name finds the right border.
        other = {**NOMINATIM_CITY, "name": "Sayajigunj", "addresstype": "suburb"}
        right = {**NOMINATIM_CITY, "name": "Alkapuri", "addresstype": "suburb"}
        far = {**NOMINATIM_CITY, "name": "Alkapuri", "addresstype": "suburb", "boundingbox": ["28.0", "28.1", "77.0", "77.1"]}
        replies = [io.BytesIO(json.dumps(x).encode()) for x in (other, [far, right])]
        with mock.patch("urllib.request.urlopen", side_effect=replies) as m:
            r = self.get(at="22.3,73.17", kind="locality", name="Alkapuri")
        self.assertEqual(r.json()["result"]["name"], "Alkapuri")
        self.assertIsNone(r.json()["approx_km"])
        url = m.call_args_list[1][0][0].full_url
        self.assertIn("/search?", url)
        self.assertIn("q=Alkapuri", url)
        self.assertIn("bounded=1", url)

    def test_exact_area_by_openstreetmap_id(self):
        state = {**NOMINATIM_CITY, "name": "Gujarat", "addresstype": "state", "boundingbox": ["20.1", "24.7", "68.1", "74.5"]}
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps([state]).encode())) as m:
            r = self.get(at="22.7,71.5", kind="state", name="Gujarat", osm="R1949080")
        self.assertEqual(r.json()["result"]["name"], "Gujarat")
        url = m.call_args[0][0].full_url
        self.assertIn("/lookup?", url)
        self.assertIn("osm_ids=R1949080", url)
        self.assertIn("polygon_threshold=0.01", url)  # big areas are simplified more
        self.assertEqual(m.call_count, 1)
        self.assertEqual(self.get(at="22.7,71.5", kind="state", osm="X1").status_code, 400)

    def test_matching_reverse_area_needs_no_search(self):
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(NOMINATIM_CITY).encode())) as m:
            r = self.get(at="22.3072,73.1812", kind="city", name="Vadodara")
        self.assertEqual(r.json()["result"]["name"], "Vadodara")
        self.assertEqual(m.call_count, 1)

    def test_never_shows_another_areas_border(self):
        # Nothing matches the village: no border at all (approximate circle), not the taluka's.
        other = {**NOMINATIM_CITY, "name": "Vadodara Taluka", "addresstype": "county"}
        replies = [io.BytesIO(json.dumps(x).encode()) for x in (other, [])]
        with mock.patch("urllib.request.urlopen", side_effect=replies):
            r = self.get(at="22.3,73.17", kind="village", name="Bajwa")
        self.assertIsNone(r.json()["result"])
        self.assertEqual(r.json()["approx_km"], 1.5)

    def test_city_and_its_district_get_their_own_borders(self):
        # Both are called "Vadodara" in OpenStreetMap. Around the city centre the reverse lookup
        # returns the district; the city must still get the city's (smaller) border, and the
        # district search must not return the city.
        district = {**NOMINATIM_CITY, "name": "Vadodara", "addresstype": "state_district", "place_rank": 12,
                    "boundingbox": ["21.8", "22.7", "72.8", "73.8"]}
        city = {**NOMINATIM_CITY, "addresstype": "city", "place_rank": 16}
        replies = [io.BytesIO(json.dumps(x).encode()) for x in (district, [district, city])]
        with mock.patch("urllib.request.urlopen", side_effect=replies):
            r = self.get(at="22.3072,73.1812", kind="city", name="Vadodara")
        self.assertEqual(r.json()["result"]["bbox"], [73.09, 22.21, 73.27, 22.39])  # the city
        replies = [io.BytesIO(json.dumps(x).encode()) for x in (city, [city], [city, district])]
        with mock.patch("urllib.request.urlopen", side_effect=replies) as m:
            r = self.get(at="22.3072,73.1812", kind="district", name="Vadodara")
        self.assertEqual(r.json()["result"]["bbox"], [72.8, 21.8, 73.8, 22.7])  # the district
        self.assertIn("q=Vadodara+district", m.call_args_list[2][0][0].full_url)

    def test_level_from_place_rank_when_no_addresstype(self):
        state = {**NOMINATIM_CITY, "name": "Kerala", "addresstype": "", "place_rank": 8}
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(state).encode())):
            r = self.get(at="10.5,76.2", kind="state", name="Kerala")
        self.assertEqual(r.json()["result"]["level"], "state")

    def test_validation_and_outage(self):
        self.assertEqual(self.get(at="51.5,-0.12", kind="city").status_code, 400)  # outside India
        self.assertEqual(self.get(at="22.3,73.1", kind="planet").status_code, 400)
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError("slow")):
            r = self.get(at="22.3,73.1", kind="town")
        # Map services down: no outline (the pin still shows), not an error.
        self.assertEqual((r.status_code, r.json()["result"]), (200, None))


def _osrm_route(distance, duration, roads):
    steps = [{"name": name, "distance": dist, "duration": dist / 10,
              "maneuver": {"type": "turn" if i else "depart", "modifier": "left", "location": [77.6 + i / 100, 12.9]}}
             for i, (name, dist) in enumerate(roads)]
    steps.append({"name": "", "distance": 0, "duration": 0, "maneuver": {"type": "arrive", "location": [77.62, 12.93]}})
    return {"distance": distance, "duration": duration, "legs": [{"steps": steps}],
            "geometry": {"type": "LineString", "coordinates": [[77.59, 12.97], [77.62, 12.93]]}}


class RouteComparisonTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        from django.core.cache import cache
        cache.clear()

    def test_fastest_and_shortest_come_from_real_numbers(self):
        data = {"code": "Ok", "routes": [
            _osrm_route(9000, 1200, [("Outer Ring Road", 6000), ("Hosur Road", 3000)]),   # fastest, longer
            _osrm_route(7000, 1500, [("Koramangala 80 Feet Road", 5000), ("MG Road", 2000)]),  # shortest, slower
        ]}
        with fake(data):
            d = self.client.get(self.url("/geo/route/?from=12.97,77.59&to=12.93,77.62&mode=car")).json()
        self.assertEqual(d["labels"], ["fastest"])
        self.assertEqual(d["alternatives"][0]["labels"], ["shortest"])
        self.assertEqual(d["main_roads"], ["Outer Ring Road", "Hosur Road"])
        self.assertEqual(d["steps"][1]["location"], [77.61, 12.9])
        self.assertEqual(d["steps"][1]["name"], "Hosur Road")
        self.assertIn("no live traffic", d["provider"])

    def test_single_route_gets_no_invented_labels(self):
        with fake({"code": "Ok", "routes": [_osrm_route(5000, 600, [("MG Road", 5000)])]}):
            d = self.client.get(self.url("/geo/route/?from=12.97,77.59&to=12.93,77.62&mode=foot")).json()
        self.assertEqual((d["labels"], d["alternatives"]), ([], []))


class StopsAndAlongRouteTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        from django.core.cache import cache
        cache.clear()

    def test_route_with_stops(self):
        data = {"code": "Ok", "routes": [{"distance": 9000, "duration": 1200,
                "geometry": {"type": "LineString", "coordinates": [[77.59, 12.97], [77.62, 12.93]]},
                "legs": [
                    {"distance": 4000, "duration": 500, "steps": [
                        {"name": "MG Road", "distance": 4000, "duration": 500, "maneuver": {"type": "depart", "bearing_after": 90, "location": [77.59, 12.97]}},
                        {"name": "", "distance": 0, "duration": 0, "maneuver": {"type": "arrive", "location": [77.60, 12.95]}}]},
                    {"distance": 5000, "duration": 700, "steps": [
                        {"name": "Hosur Road", "distance": 5000, "duration": 700, "maneuver": {"type": "depart", "location": [77.60, 12.95]}},
                        {"name": "", "distance": 0, "duration": 0, "maneuver": {"type": "arrive", "location": [77.62, 12.93]}}]}]}]}
        with fake(data) as m:
            r = self.client.get(self.url("/geo/route/?from=12.97,77.59&to=12.93,77.62&via=12.95,77.60&mode=car"))
        d = r.json()
        url = m.call_args[0][0].full_url
        self.assertIn("77.59,12.97;77.6,12.95;77.62,12.93", url)
        self.assertIn("alternatives=false", url)  # OSRM gives no alternatives with stops; none are invented
        self.assertEqual(d["stops"], 1)
        self.assertEqual([leg["distance_m"] for leg in d["legs"]], [4000, 5000])
        self.assertEqual([s["instruction"] for s in d["steps"]],
                         ["Head east on MG Road", "Arrive at stop 1", "Arrive at your destination"])
        too_many = ";".join(["12.95,77.60"] * 4)
        self.assertEqual(self.client.get(self.url(f"/geo/route/?from=12.97,77.59&to=12.93,77.62&via={too_many}")).status_code, 400)

    def test_companies_along_route(self):
        from companies.models import CompanyBranch
        near = self.make_company(email="hr@near.in", name="Near Labs")
        cp = near.company_profile
        cp.latitude, cp.longitude = "22.300500", "73.150000"   # ~55 m north of the route
        cp.save()
        self.make_internship(near)
        far = self.make_company(email="hr@far.in", name="Far Labs")
        fp = far.company_profile
        fp.latitude, fp.longitude = "22.400000", "73.150000"   # ~11 km away
        fp.save()
        from core.models import City
        city = City.objects.order_by("pk").first()
        CompanyBranch.objects.create(company=fp, name="Highway office", address="NH48", city=city, latitude="22.299000", longitude="73.190000")
        hidden = self.make_company(email="hr@hidden.in", name="Hidden Labs", verified=False)
        hidden.company_profile.latitude, hidden.company_profile.longitude = "22.300000", "73.120000"
        hidden.company_profile.save()
        line = [[73.10, 22.30], [73.20, 22.30]]
        r = self.client.post(self.url("/geo/along-route/"), {"coordinates": line, "within_km": 1}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        rows = r.json()["results"]
        self.assertEqual([x["name"] for x in rows], ["Near Labs", "Far Labs"])  # in route order; unverified excluded
        self.assertEqual((rows[0]["office"], rows[0]["open_count"]), ("Head office", 1))
        self.assertEqual(rows[1]["office"], "Highway office")
        self.assertLess(rows[0]["off_route_km"], 0.1)
        self.assertLess(rows[0]["along"], rows[1]["along"])
        self.assertEqual(self.client.post(self.url("/geo/along-route/"), {"coordinates": line, "within_km": 50}, format="json").status_code, 400)
        self.assertEqual(self.client.post(self.url("/geo/along-route/"), {"coordinates": [[0, 51], [1, 51]]}, format="json").status_code, 400)


class WeatherTests(BaseTestCase):
    WEATHER = {"current": {"time": "2026-12-06T16:30", "temperature_2m": 27.4, "apparent_temperature": 28.1,
                           "relative_humidity_2m": 60, "precipitation": 0.0, "weather_code": 2, "wind_speed_10m": 9.5}}
    AIR = {"current": {"us_aqi": 132, "pm2_5": 48.2, "pm10": 90.1}}

    def setUp(self):
        super().setUp()
        from django.core.cache import cache
        cache.clear()

    def get(self, at="19.076,72.8777"):
        return self.client.get(self.url("/geo/weather/"), {"at": at})

    def test_off_by_default(self):
        with mock.patch("urllib.request.urlopen") as m:
            r = self.get()
        self.assertEqual(r.json(), {"enabled": False})
        m.assert_not_called()

    def test_weather_and_air_quality(self):
        replies = [io.BytesIO(json.dumps(x).encode()) for x in (self.WEATHER, self.AIR)]
        with self.settings(WEATHER_ENABLED=True), mock.patch("urllib.request.urlopen", side_effect=replies) as m:
            r = self.get()
            again = self.get("19.0761,72.8779")  # same ~1 km cell: from cache
        res = r.json()["result"]
        self.assertTrue(r.json()["enabled"])
        self.assertEqual((res["temperature_c"], res["summary"], res["source"]), (27.4, "Partly cloudy", "Open-Meteo"))
        self.assertEqual(res["air"], {"us_aqi": 132, "label": "Unhealthy for sensitive groups", "pm2_5": 48.2, "pm10": 90.1})
        self.assertEqual(again.json()["result"], res)
        self.assertEqual(m.call_count, 2)
        self.assertIn("latitude=19.08", m.call_args_list[0][0][0].full_url)

    def test_air_quality_outage_still_returns_weather(self):
        with self.settings(WEATHER_ENABLED=True), mock.patch(
                "urllib.request.urlopen", side_effect=[io.BytesIO(json.dumps(self.WEATHER).encode()), TimeoutError("slow")]):
            r = self.get()
        self.assertIsNone(r.json()["result"]["air"])

    def test_weather_outage_and_validation(self):
        with self.settings(WEATHER_ENABLED=True):
            with mock.patch("urllib.request.urlopen", side_effect=TimeoutError("slow")):
                self.assertEqual(self.get().status_code, 503)
            self.assertEqual(self.get("51.5,-0.12").status_code, 400)


class CityOutlineTests(BaseTestCase):
    def test_city_with_only_a_point_in_osm_gets_its_municipal_limit(self):
        from django.core.cache import cache
        cache.clear()
        with mock.patch("urllib.request.urlopen") as m:
            r = self.client.get(self.url("/geo/boundary/"), {"at": "22.3072,73.1812", "kind": "city", "name": "Vadodara"})
            baroda = self.client.get(self.url("/geo/boundary/"), {"at": "22.30,73.19", "kind": "city", "name": "Baroda"})
        res = r.json()["result"]
        self.assertEqual((res["name"], res["level"]), ("Vadodara", "city"))
        self.assertIn(res["geometry"]["type"], ("Polygon", "MultiPolygon"))
        self.assertIn("DataMeet", res["source"])
        self.assertEqual(baroda.json()["result"]["name"], "Vadodara")  # other names work too
        m.assert_not_called()  # no Nominatim request for these

    def test_same_name_elsewhere_is_not_matched(self):
        from core.geo import _city_outline
        self.assertIsNone(_city_outline("Hyderabad", 25.39, 68.37))  # Hyderabad, Sindh-ish coordinates: not this one
        self.assertIsNotNone(_city_outline("Hyderabad", 17.385, 78.4867))


class PincodeSearchTests(BaseTestCase):
    def test_six_digit_pin_uses_postcode_search(self):
        from django.core.cache import cache
        cache.clear()
        hit = [{"lat": "22.3149", "lon": "73.1691", "address": {"suburb": "Alkapuri", "city": "Vadodara", "state": "Gujarat"}}]
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps(hit).encode())) as m:
            r = self.client.get(self.url("/geo/search/"), {"q": "390 007"})
        res = r.json()["results"]
        self.assertEqual(res[0]["name"], "PIN 390007 · Alkapuri")
        self.assertEqual((res[0]["label"], res[0]["type"]), ("Vadodara, Gujarat", "postcode"))
        url = m.call_args[0][0].full_url
        self.assertIn("postalcode=390007", url)
        self.assertIn("countrycodes=in", url)


class BuiltUpAreaTests(BaseTestCase):
    """No border in OpenStreetMap: the village's built-up area is outlined (no circle)."""

    def setUp(self):
        super().setUp()
        from django.core.cache import cache
        cache.clear()
        patcher = mock.patch("core.geo._city_outlines", return_value=[])
        patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def block(w, s, e, n):
        return {"type": "way", "geometry": [{"lon": w, "lat": s}, {"lon": e, "lat": s}, {"lon": e, "lat": n},
                                            {"lon": w, "lat": n}, {"lon": w, "lat": s}]}

    def test_village_without_border_gets_its_built_up_area(self):
        overpass = {"elements": [self.block(73.000, 22.000, 73.004, 22.004),   # the village core
                                 self.block(73.0045, 22.000, 73.008, 22.004),  # next block, 50 m away: merged
                                 self.block(73.030, 22.030, 73.032, 22.032)]}  # another hamlet 4 km off
        replies = [io.BytesIO(json.dumps(x).encode()) for x in ({"error": "Unable to geocode"}, [], overpass)]
        with mock.patch("urllib.request.urlopen", side_effect=replies) as m:
            r = self.client.get(self.url("/geo/boundary/"), {"at": "22.002,73.002", "kind": "village", "name": "Bajwa"})
        res = r.json()["result"]
        self.assertTrue(res["builtup"])
        self.assertEqual(res["label"], "Bajwa (built-up area)")
        self.assertEqual(res["geometry"]["type"], "Polygon")
        w, s, e, n = res["bbox"]
        self.assertTrue(72.999 < w < 73.001 and 73.007 < e < 73.009, res["bbox"])  # both blocks, not the far hamlet
        self.assertIn("interpreter?data=", m.call_args_list[2][0][0].full_url)
        self.assertIsNone(r.json()["approx_km"])

    def test_nothing_built_up_nearby_means_no_outline(self):
        replies = [io.BytesIO(json.dumps(x).encode()) for x in ({"error": "x"}, [], {"elements": []})]
        with mock.patch("urllib.request.urlopen", side_effect=replies):
            r = self.client.get(self.url("/geo/boundary/"), {"at": "22.002,73.002", "kind": "village", "name": "Bajwa"})
        self.assertIsNone(r.json()["result"])
