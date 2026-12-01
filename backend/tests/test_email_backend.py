import io
import json
from unittest import mock

from django.core.mail import get_connection, send_mail
from django.test import SimpleTestCase, override_settings


@override_settings(BREVO_API_KEY="xkeysib-test", DEFAULT_FROM_EMAIL="InternConnect <verify@internconnect.in>")
class BrevoBackendTests(SimpleTestCase):
    def test_sends_via_https_api(self):
        with mock.patch("urllib.request.urlopen", return_value=io.BytesIO(b'{"messageId":"1"}')) as m:
            n = send_mail("Verify your email", "Click the link", None, ["asha@example.com"],
                          connection=get_connection("core.email_backends.BrevoAPIBackend"))
        self.assertEqual(n, 1)
        req = m.call_args[0][0]
        self.assertEqual(req.full_url, "https://api.brevo.com/v3/smtp/email")
        self.assertEqual(req.get_header("Api-key"), "xkeysib-test")
        body = json.loads(req.data)
        self.assertEqual(body["sender"], {"email": "verify@internconnect.in", "name": "InternConnect"})
        self.assertEqual(body["to"], [{"email": "asha@example.com"}])
        self.assertEqual((body["subject"], body["textContent"]), ("Verify your email", "Click the link"))

    def test_errors_raise_unless_fail_silently(self):
        with mock.patch("urllib.request.urlopen", side_effect=OSError("down")):
            with self.assertRaises(OSError):
                send_mail("s", "b", None, ["a@b.in"], connection=get_connection("core.email_backends.BrevoAPIBackend"))
            quiet = get_connection("core.email_backends.BrevoAPIBackend", fail_silently=True)
            self.assertEqual(send_mail("s", "b", None, ["a@b.in"], connection=quiet), 0)
