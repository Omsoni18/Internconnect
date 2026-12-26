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

    def test_auth_failure_is_not_read_as_quota(self):
        for user in ("app_user", "limited_user"):
            with mock.patch("django.db.backends.utils.CursorWrapper.execute",
                            side_effect=OperationalError(f'password authentication failed for user "{user}"')):
                self.assertEqual(self.client.get("/api/v1/health/").json()["reason"], "auth")

    def test_health_ok(self):
        self.assertEqual(self.client.get("/api/v1/health/").json(), {"status": "ok", "database": "ok"})
