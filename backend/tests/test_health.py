from unittest import mock

from django.db.utils import OperationalError

from .helpers import BaseTestCase


class HealthTests(BaseTestCase):
    def test_ping_never_touches_the_database(self):
        with mock.patch("django.db.backends.utils.CursorWrapper.execute", side_effect=AssertionError("no queries")):
            r = self.client.get("/api/v1/ping/")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), {"status": "ok"})

    def test_health_says_why_the_database_is_unavailable(self):
        with mock.patch("django.db.backends.utils.CursorWrapper.execute",
                        side_effect=OperationalError("ERROR: Your project has exceeded the compute time quota. host=ep-secret-123.neon.tech")):
            r = self.client.get("/api/v1/health/")
        self.assertEqual(r.status_code, 503)
        body = r.json()
        self.assertEqual((body["database"], body["reason"], body["error"]), ("unavailable", "quota", "OperationalError"))
        self.assertNotIn("neon.tech", r.content.decode())  # never the address or credentials

    def test_health_ok(self):
        self.assertEqual(self.client.get("/api/v1/health/").json(), {"status": "ok", "database": "ok"})
