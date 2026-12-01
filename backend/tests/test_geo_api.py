import io
import json
from unittest import mock

from .helpers import BaseTestCase

PHOTON = {"features": [
    {"geometry": {"coordinates": [77.6245, 12.9352]},
     "properties": {"name": "Koramangala", "district": "Koramangala", "city": "Bengaluru", "state": "Karnataka",
                    "osm_value": "suburb"}},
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
        self.assertEqual(r.json()["results"], [{"name": "Koramangala", "label": "Bengaluru, Karnataka",
                                                "lat": 12.9352, "lng": 77.6245, "type": "suburb"}])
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


GOOGLE = {"routes": [{"distanceMeters": 7400, "duration": "1860s",
          "polyline": {"geoJsonLinestring": {"type": "LineString", "coordinates": [[77.59, 12.97], [77.62, 12.93]]}},
          "legs": [{"steps": [
              {"distanceMeters": 300, "staticDuration": "240s", "travelMode": "WALK",
               "navigationInstruction": {"instructions": "Walk to MG Road Metro"}},
              {"distanceMeters": 6800, "staticDuration": "1380s", "travelMode": "TRANSIT",
               "transitDetails": {"headsign": "Whitefield", "stopCount": 5,
                                  "stopDetails": {"departureStop": {"name": "MG Road"}, "arrivalStop": {"name": "Indiranagar"}},
                                  "transitLine": {"nameShort": "Purple Line", "color": "#800080", "vehicle": {"type": "SUBWAY"}}}},
              {"distanceMeters": 300, "staticDuration": "240s", "travelMode": "WALK", "navigationInstruction": {}},
          ]}]}]}


class TransitTests(BaseTestCase):
    def test_disabled_without_key(self):
        self.assertFalse(self.client.get(self.url("/auth/config/")).json()["transit_directions"])
        r = self.client.get(self.url("/geo/route/?from=12.97,77.59&to=12.93,77.62&mode=transit"))
        self.assertEqual(r.status_code, 400)

    def test_transit_with_key(self):
        from django.test import override_settings
        with override_settings(GOOGLE_MAPS_API_KEY="server-key"), fake(GOOGLE) as m:
            self.assertTrue(self.client.get(self.url("/auth/config/")).json()["transit_directions"])
            r = self.client.get(self.url("/geo/route/?from=12.97,77.59&to=12.93,77.62&mode=transit"))
        self.assertEqual(r.status_code, 200, r.content)
        d = r.json()
        self.assertEqual((d["mode"], d["duration_s"], d["distance_m"]), ("transit", 1860, 7400))
        self.assertEqual(d["steps"][1]["instruction"],
                         "Take metro Purple Line towards Whitefield from MG Road to Indiranagar (5 stops)")
        self.assertEqual(d["steps"][0]["instruction"], "Walk to MG Road Metro")
        req = m.call_args[0][0]
        self.assertEqual(req.get_header("X-goog-api-key"), "server-key")
        self.assertIn("transitDetails", req.get_header("X-goog-fieldmask"))


GOOGLE_DRIVE = {"routes": [{"distanceMeters": 9100, "duration": "1500s", "staticDuration": "1200s",
                "polyline": {"geoJsonLinestring": {"type": "LineString", "coordinates": [[77.59, 12.97], [77.62, 12.93]]}},
                "legs": [{"steps": [
                    {"distanceMeters": 500, "staticDuration": "60s",
                     "navigationInstruction": {"maneuver": "DEPART", "instructions": "Head south on MG Road"}},
                    {"distanceMeters": 8600, "staticDuration": "1140s",
                     "navigationInstruction": {"maneuver": "TURN_SLIGHT_LEFT", "instructions": "Slight left onto Hosur Road"}},
                ]}]}]}


class GoogleRoadTests(BaseTestCase):
    def test_car_and_two_wheeler_use_google_with_traffic(self):
        import json as _json

        from django.test import override_settings
        for mode, travel in (("car", "DRIVE"), ("two_wheeler", "TWO_WHEELER")):
            with override_settings(GOOGLE_MAPS_API_KEY="k"), fake(GOOGLE_DRIVE) as m:
                r = self.client.get(self.url(f"/geo/route/?from=12.97,77.59&to=12.93,77.62&mode={mode}"))
            self.assertEqual(r.status_code, 200, r.content)
            d = r.json()
            self.assertEqual((d["mode"], d["duration_s"], d["traffic_delay_s"], d["live_traffic"]), (mode, 1500, 300, True))
            self.assertEqual(d["steps"][1]["modifier"], "turn slight left")
            self.assertEqual(d["steps"][-1]["type"], "arrive")
            sent = _json.loads(m.call_args[0][0].data)
            self.assertEqual((sent["travelMode"], sent["routingPreference"]), (travel, "TRAFFIC_AWARE"))

    def test_without_key_car_uses_osrm_and_two_wheeler_is_unavailable(self):
        with fake(OSRM) as m:
            self.assertEqual(self.client.get(self.url("/geo/route/?from=12.97,77.59&to=12.93,77.62&mode=car")).status_code, 200)
        self.assertIn("routed-car", m.call_args[0][0].full_url)
        self.assertEqual(self.client.get(self.url("/geo/route/?from=12.97,77.59&to=12.93,77.62&mode=two_wheeler")).status_code, 400)


class GoogleFallbackTests(BaseTestCase):
    def test_bad_key_falls_back_to_free_router_for_road_modes(self):
        import urllib.error

        from django.test import override_settings

        def fake_open(req, timeout=0):
            url = getattr(req, "full_url", req)
            if "googleapis" in url:
                raise urllib.error.HTTPError(url, 403, "API key not valid", {}, io.BytesIO(b"{}"))
            return io.BytesIO(json.dumps(OSRM).encode())

        with override_settings(GOOGLE_MAPS_API_KEY="demo-key"), mock.patch("urllib.request.urlopen", side_effect=fake_open):
            r = self.client.get(self.url("/geo/route/?from=12.97,77.59&to=12.93,77.62&mode=two_wheeler"))
            self.assertEqual(r.status_code, 200, r.content)
            self.assertEqual((r.json()["mode"], r.json()["fallback"]), ("two_wheeler", True))
            r = self.client.get(self.url("/geo/route/?from=12.97,77.59&to=12.93,77.62&mode=car"))
            self.assertEqual(r.status_code, 200)
            self.assertEqual(self.client.get(self.url("/geo/route/?from=12.97,77.59&to=12.93,77.62&mode=transit")).status_code, 503)
