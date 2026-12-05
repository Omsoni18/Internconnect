"""Cloudflare Turnstile verification and R2 storage configuration."""
import io
import json
from unittest import mock

from django.core.cache import cache
from django.core.checks import run_checks
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings

from applications.models import Application

from .helpers import BaseTestCase

KEYS = {"TURNSTILE_SECRET_KEY": "secret", "TURNSTILE_SITE_KEY": "site",
        "FRONTEND_URL": "https://internconnect-go.vercel.app",
        "FRONTEND_ORIGINS": ["https://internconnect-go.vercel.app"]}


def siteverify(**answer):
    """Fake Cloudflare Siteverify answer; returns the patch and records each request body."""
    answer.setdefault("success", True)
    answer.setdefault("hostname", "internconnect-go.vercel.app")
    return mock.patch("urllib.request.urlopen", side_effect=lambda *a, **k: io.BytesIO(json.dumps(answer).encode()))


@override_settings(**KEYS)
class TurnstileVerificationTests(BaseTestCase):
    body = {"email": "new@example.com", "password": "Str0ng-pass-word!", "full_name": "New User", "role": "student"}

    def setUp(self):
        super().setUp()
        cache.clear()

    def signup(self, token="tok", **extra):
        return self.client.post(self.url("/auth/register/"), {**self.body, **extra, "turnstile_token": token})

    def code(self, r):
        return (r.status_code, r.json().get("code"))

    def test_valid_token_and_secret_sent_server_side(self):
        with siteverify(action="signup") as m:
            self.assertEqual(self.signup().status_code, 201)
        req = m.call_args[0][0]
        self.assertEqual(req.full_url, "https://challenges.cloudflare.com/turnstile/v0/siteverify")
        self.assertIn(b"secret=secret", req.data)
        self.assertIn(b"response=tok", req.data)
        self.assertEqual(m.call_args[1]["timeout"], 6)

    def test_missing_invalid_and_overlong_tokens(self):
        self.assertEqual(self.code(self.client.post(self.url("/auth/register/"), self.body)), (400, "turnstile_required"))
        with siteverify(success=False, **{"error-codes": ["invalid-input-response"]}):
            self.assertEqual(self.code(self.signup()), (400, "turnstile_required"))
        with siteverify() as m:
            self.assertEqual(self.code(self.signup(token="x" * 3000)), (400, "turnstile_required"))
        m.assert_not_called()

    def test_expired_or_duplicate_token(self):
        with siteverify(success=False, **{"error-codes": ["timeout-or-duplicate"]}):
            r = self.signup()
        self.assertEqual(self.code(r), (400, "turnstile_required"))
        self.assertIn("expired", r.json()["detail"])

    def test_reused_token_rejected_without_asking_cloudflare(self):
        with siteverify(action="signup"):
            self.assertEqual(self.signup().status_code, 201)
        with siteverify() as m:
            r = self.signup(email="other@example.com")
        self.assertEqual(self.code(r), (400, "turnstile_required"))
        self.assertIn("already used", r.json()["detail"])
        m.assert_not_called()

    def test_wrong_hostname_and_action_rejected(self):
        with siteverify(hostname="evil.example"):
            self.assertEqual(self.code(self.signup(token="a")), (400, "turnstile_required"))
        with siteverify(action="review"):
            self.assertEqual(self.code(self.signup(token="b")), (400, "turnstile_required"))
        with override_settings(TURNSTILE_ALLOWED_HOSTNAMES=["preview.vercel.app"]), siteverify(hostname="preview.vercel.app"):
            self.assertEqual(self.signup(token="c").status_code, 201)

    def test_cloudflare_unreachable_fails_closed(self):
        with mock.patch("urllib.request.urlopen", side_effect=TimeoutError("timed out")):
            r = self.signup()
        self.assertEqual(self.code(r), (400, "turnstile_required"))
        self.assertIn("unavailable", r.json()["detail"])

    def test_company_signup_password_reset_and_otp_are_protected(self):
        company = {**self.body, "email": "hr@new.in", "role": "company", "company_name": "New Co"}
        self.assertEqual(self.code(self.client.post(self.url("/auth/register/"), company)), (400, "turnstile_required"))
        with siteverify(action="signup"):
            self.assertEqual(self.client.post(self.url("/auth/register/"), {**company, "turnstile_token": "co"}).status_code, 201)
        self.assertEqual(self.code(self.client.post(self.url("/auth/password/reset/"), {"email": "hr@new.in"})),
                         (400, "turnstile_required"))
        with siteverify(action="password_reset"):
            self.assertEqual(self.client.post(self.url("/auth/password/reset/"),
                                              {"email": "hr@new.in", "turnstile_token": "pr"}).status_code, 200)
        self.assertEqual(self.code(self.client.post(self.url("/auth/otp/request/"), {"phone": "98765 43210"})),
                         (400, "turnstile_required"))
        with siteverify(action="otp"):
            self.assertEqual(self.client.post(self.url("/auth/otp/request/"),
                                              {"phone": "98765 43210", "turnstile_token": "otp"}).status_code, 200)

    def test_reviews_are_protected(self):
        company = self.make_company()
        student = self.make_student()
        Application.objects.create(student=student.student_profile, internship=self.make_internship(company),
                                   resume=self.add_resume(student), status="selected")
        self.login(student)
        url = self.url(f"/companies/{company.company_profile.slug}/reviews/")
        review = {"rating": 4, "title": "Good mentors", "body": "Weekly 1:1s and real projects."}
        self.assertEqual(self.code(self.client.post(url, review, format="json")), (400, "turnstile_required"))
        with siteverify(action="review"):
            self.assertEqual(self.client.post(url, {**review, "turnstile_token": "rv"}, format="json").status_code, 201)

    def test_site_key_only_published_when_both_keys_set(self):
        self.assertEqual(self.client.get(self.url("/auth/config/")).json()["turnstile_site_key"], "site")
        with override_settings(TURNSTILE_SECRET_KEY=""):
            self.assertIsNone(self.client.get(self.url("/auth/config/")).json()["turnstile_site_key"])
            # Half-configured is treated as off, never as "widget shown but not verified".
            self.assertEqual(self.client.post(self.url("/auth/register/"), self.body).status_code, 201)
        self.assertNotIn("secret", self.client.get(self.url("/auth/config/")).content.decode())


class DeployChecksTests(BaseTestCase):
    def ids(self):
        return {m.id for m in run_checks(include_deployment_checks=True) if m.id.startswith("internconnect")}

    def test_half_configured_turnstile_is_an_error(self):
        with override_settings(TURNSTILE_SITE_KEY="site", TURNSTILE_SECRET_KEY=""):
            self.assertIn("internconnect.E001", self.ids())
        with override_settings(TURNSTILE_SITE_KEY="", TURNSTILE_SECRET_KEY="secret"):
            self.assertIn("internconnect.E002", self.ids())
        with override_settings(TURNSTILE_SITE_KEY="", TURNSTILE_SECRET_KEY=""):
            self.assertIn("internconnect.W001", self.ids())  # off is reported, not silent
        with override_settings(TURNSTILE_SITE_KEY="site", TURNSTILE_SECRET_KEY="secret"):
            self.assertFalse(self.ids() & {"internconnect.E001", "internconnect.E002", "internconnect.W001"})

    def test_local_disk_storage_is_reported(self):
        with override_settings(USE_S3=False):
            self.assertIn("internconnect.W002", self.ids())
        with override_settings(USE_S3=True):
            self.assertNotIn("internconnect.W002", self.ids())


R2 = {"AWS_STORAGE_BUCKET_NAME": "internconnect-media", "AWS_ACCESS_KEY_ID": "key", "AWS_SECRET_ACCESS_KEY": "secret",
      "AWS_S3_ENDPOINT_URL": "https://acc.r2.cloudflarestorage.com", "AWS_S3_REGION_NAME": "auto"}


class StorageConfigTests(BaseTestCase):
    def test_private_storage_on_r2_is_private_and_signed(self):
        from core.storage import _PrivateStorage
        with override_settings(USE_S3=True, **R2):
            st = _PrivateStorage()
            st._setup()
            inner = st._wrapped
            self.assertEqual(type(inner).__name__, "S3Storage")
            self.assertEqual(inner.location, "private")
            self.assertIsNone(inner.default_acl)
            self.assertTrue(inner.querystring_auth)
            self.assertEqual(inner.bucket_name, "internconnect-media")
            self.assertEqual(inner.endpoint_url, "https://acc.r2.cloudflarestorage.com")

    def test_uploads_get_random_names(self):
        from core.validators import RandomFilename
        a = RandomFilename("resumes")(None, "My Resume (final).pdf")
        b = RandomFilename("resumes")(None, "My Resume (final).pdf")
        self.assertNotEqual(a, b)
        self.assertNotIn("Resume", a)
        self.assertTrue(a.startswith("resumes/") and a.endswith(".pdf"))

    def test_settings_refuse_use_s3_without_credentials(self):
        import os
        import subprocess
        import sys
        env = {**os.environ, "USE_S3": "True", "AWS_STORAGE_BUCKET_NAME": "", "AWS_ACCESS_KEY_ID": "",
               "AWS_SECRET_ACCESS_KEY": "", "DJANGO_SETTINGS_MODULE": "config.settings"}
        r = subprocess.run([sys.executable, "-c", "import django; django.setup()"], env=env, capture_output=True, text=True)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("USE_S3=True but AWS_STORAGE_BUCKET_NAME", r.stderr)

    def test_r2_region_defaults_to_auto(self):
        import os
        import subprocess
        import sys
        env = {**os.environ, "USE_S3": "False", "AWS_S3_ENDPOINT_URL": "https://acc.r2.cloudflarestorage.com",
               "AWS_S3_REGION_NAME": "", "DJANGO_SETTINGS_MODULE": "config.settings"}
        r = subprocess.run([sys.executable, "-c", "import django; django.setup(); from django.conf import settings; "
                            "print(settings.AWS_S3_REGION_NAME)"], env=env, capture_output=True, text=True)
        self.assertEqual(r.stdout.strip(), "auto", r.stderr)


class FakeStorage:
    """In-memory stand-in for S3Storage used by check_storage."""

    def __init__(self, public=False):
        self.files, self.public = {}, public

    def save(self, name, content):
        self.files[name] = content.read()
        return name

    def open(self, name, mode="rb"):
        return io.BytesIO(self.files[name])

    def url(self, name):
        return f"https://acc.r2.cloudflarestorage.com/internconnect-media/private/{name}?X-Amz-Signature=x"

    def delete(self, name):
        self.files.pop(name, None)

    def exists(self, name):
        return name in self.files


class CheckStorageCommandTests(BaseTestCase):
    def status(self):
        return self.client.get(self.url("/status/data/")).json()["storage"]

    def run_with(self, fake, http_status):
        import urllib.error

        def unsigned_get(url, timeout=None):
            self.assertNotIn("Signature", url)  # the privacy probe must not use a signed URL
            if http_status == 200:
                return io.BytesIO(b"public!")
            raise urllib.error.HTTPError(url, http_status, "denied", {}, None)

        with override_settings(**R2), \
                mock.patch("core.management.commands.check_storage.Command.storage", return_value=fake), \
                mock.patch("urllib.request.urlopen", side_effect=unsigned_get):
            out = io.StringIO()
            call_command("check_storage", stdout=out)
            return out.getvalue()

    def test_private_bucket_passes_and_cleans_up(self):
        fake = FakeStorage()
        out = self.run_with(fake, 400)
        self.assertIn("reachable, private", out)
        self.assertEqual(fake.files, {})
        self.assertTrue(self.status()["check"]["note"].startswith("OK:"))
        self.assertEqual(self.status()["backend"], "local disk")

    def test_public_bucket_fails(self):
        class Public(FakeStorage):
            pass
        fake = Public()
        import urllib.request
        with self.assertRaises(CommandError) as ctx:
            with override_settings(**R2), \
                    mock.patch("core.management.commands.check_storage.Command.storage", return_value=fake), \
                    mock.patch.object(urllib.request, "urlopen", return_value=mock.MagicMock(
                        __enter__=lambda s: mock.Mock(status=200), __exit__=lambda *a: False)):
                call_command("check_storage", stdout=io.StringIO())
        self.assertIn("PUBLIC", str(ctx.exception))
        self.assertEqual(fake.files, {})  # test file removed even on failure
        self.assertTrue(self.status()["check"]["note"].startswith("FAILED:"))

    def test_missing_settings_reported(self):
        with override_settings(AWS_ACCESS_KEY_ID=""), self.assertRaises(CommandError):
            call_command("check_storage", stdout=io.StringIO())
        self.assertIn("missing", self.status()["check"]["note"])

    def test_status_reports_turnstile(self):
        self.assertFalse(self.client.get(self.url("/status/data/")).json()["turnstile"])
        with override_settings(**KEYS):
            self.assertTrue(self.client.get(self.url("/status/data/")).json()["turnstile"])


class PrivateDocumentAccessTests(BaseTestCase):
    """Verification documents live in private storage and only platform admins can download them."""

    def test_only_admins_download_verification_documents(self):
        from companies.models import CompanyVerification

        from .helpers import MINIMAL_PDF, pdf_upload
        company = self.make_company(verified=False)
        v = CompanyVerification.objects.create(company=company.company_profile, legal_name="Acme Labs Pvt Ltd",
                                               document_type="coi", document=pdf_upload(),
                                               official_email="hr@acme.in")
        self.assertTrue(v.document.name.startswith("verification/"))
        self.assertNotIn("/media/", v.document.storage.path(v.document.name))  # not under public media
        url = self.url(f"/admin/verifications/{v.pk}/document/")
        self.assertIn(self.client.get(url).status_code, (401, 403))
        for user in (company, self.make_student()):
            self.login(user)
            self.assertEqual(self.client.get(url).status_code, 403)
        self.login(self.make_admin())
        r = self.client.get(url)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r["Cache-Control"], "private, no-store")
        self.assertEqual(b"".join(r.streaming_content), MINIMAL_PDF)
