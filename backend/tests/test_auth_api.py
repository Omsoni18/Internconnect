import re
from unittest import mock

from django.core import mail
from django.test import override_settings

from accounts.models import PhoneOTP, User
from companies.models import CompanyProfile
from students.models import StudentProfile

from .helpers import SENT_SMS, BaseTestCase

XHR = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


class EmailAuthTests(BaseTestCase):
    def register(self, **kw):
        data = {"full_name": "Ravi Shah", "role": "student", "email": "ravi@example.com", "password": self.password}
        data.update(kw)
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post(self.url("/auth/register/"), data)

    def test_register_verify_login_refresh_logout(self):
        r = self.register()
        self.assertEqual(r.status_code, 201, r.content)
        self.assertTrue(r.json()["verification_required"])
        user = User.objects.get(email="ravi@example.com")
        self.assertTrue(StudentProfile.objects.filter(user=user).exists())
        self.assertNotEqual(user.password, self.password)

        # login blocked until verified
        r = self.client.post(self.url("/auth/login/"), {"email": "ravi@example.com", "password": self.password})
        self.assertEqual(r.status_code, 403)
        self.assertEqual(r.json()["code"], "email_not_verified")

        # verification link in the email points at the frontend
        self.assertEqual(len(mail.outbox), 1)
        link = re.search(r"https://app\.example\.com/verify-email\?token=(\S+)", mail.outbox[0].body)
        self.assertIsNotNone(link)
        from urllib.parse import unquote

        r = self.client.post(self.url("/auth/verify-email/"), {"token": unquote(link.group(1))})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertIn("access", r.json())
        cookie = r.cookies["ic_refresh"]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["path"], "/api/v1/auth/")

        # access token works
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {r.json()['access']}")
        self.assertEqual(self.client.get(self.url("/me/")).json()["role"], "student")
        self.client.credentials()

        # refresh requires X-Requested-With (CSRF defence) and rotates the cookie
        self.assertEqual(self.client.post(self.url("/auth/refresh/")).status_code, 403)
        r2 = self.client.post(self.url("/auth/refresh/"), **XHR)
        self.assertEqual(r2.status_code, 200)
        self.assertNotEqual(r2.cookies["ic_refresh"].value, cookie.value)
        # old refresh token is blacklisted after rotation
        self.client.cookies["ic_refresh"] = cookie.value
        self.assertEqual(self.client.post(self.url("/auth/refresh/"), **XHR).status_code, 401)

        # login + logout
        r = self.client.post(self.url("/auth/login/"), {"email": "RAVI@example.com", "password": self.password})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.client.post(self.url("/auth/logout/"), **XHR).status_code, 204)
        self.assertEqual(self.client.post(self.url("/auth/refresh/"), **XHR).status_code, 401)

    def test_refresh_rejects_foreign_origin(self):
        user = self.make_student()
        self.client.post(self.url("/auth/login/"), {"email": user.email, "password": self.password})
        r = self.client.post(self.url("/auth/refresh/"), HTTP_ORIGIN="https://evil.example", **XHR)
        self.assertEqual(r.status_code, 403)
        r = self.client.post(self.url("/auth/refresh/"), HTTP_ORIGIN="https://app.example.com", **XHR)
        self.assertEqual(r.status_code, 200)

    def test_company_register_and_validation(self):
        r = self.register(role="company", email="hr@corp.in")
        self.assertEqual(r.status_code, 400)
        self.assertIn("company_name", r.json())
        r = self.register(role="company", email="hr@corp.in", company_name="Corp Labs")
        self.assertEqual(r.status_code, 201)
        self.assertEqual(CompanyProfile.objects.get(user__email="hr@corp.in").name, "Corp Labs")
        r = self.register(email="hr@corp.in")
        self.assertEqual(r.status_code, 400)  # duplicate email
        r = self.register(email="weak@x.in", password="12345678")
        self.assertIn("password", r.json())

    def test_wrong_password(self):
        self.make_student()
        r = self.client.post(self.url("/auth/login/"), {"email": "student@example.com", "password": "nope-nope-1"})
        self.assertEqual(r.status_code, 401)

    def test_password_reset_flow(self):
        self.make_student()
        with self.captureOnCommitCallbacks(execute=True):
            r = self.client.post(self.url("/auth/password/reset/"), {"email": "student@example.com"})
        self.assertEqual(r.status_code, 200)
        # unknown email gets the same answer
        r2 = self.client.post(self.url("/auth/password/reset/"), {"email": "ghost@example.com"})
        self.assertEqual(r2.json(), r.json())
        m = re.search(r"reset-password\?uid=([^&]+)&token=(\S+)", mail.outbox[0].body)
        new = "An0ther-strong-pass!"
        r = self.client.post(self.url("/auth/password/reset/confirm/"),
                             {"uid": m.group(1), "token": m.group(2), "password": new})
        self.assertEqual(r.status_code, 200, r.content)
        r = self.client.post(self.url("/auth/password/reset/confirm/"),
                             {"uid": m.group(1), "token": m.group(2), "password": new})
        self.assertEqual(r.status_code, 400)  # single use
        self.assertEqual(self.client.post(self.url("/auth/login/"), {"email": "student@example.com",
                                                                     "password": new}).status_code, 200)

    def test_change_password_and_settings(self):
        user = self.make_student()
        self.login(user)
        r = self.client.post(self.url("/me/password/"), {"current_password": "wrong", "new_password": "Zx-91-new-pass"})
        self.assertEqual(r.status_code, 400)
        r = self.client.post(self.url("/me/password/"), {"current_password": self.password,
                                                         "new_password": "Zx-91-new-pass"})
        self.assertEqual(r.status_code, 200)
        r = self.client.patch(self.url("/me/"), {"full_name": "Asha K", "email_notifications": False})
        self.assertEqual(r.json()["full_name"], "Asha K")

    def test_deactivate(self):
        user = self.make_company()
        self.login(user)
        self.assertEqual(self.client.post(self.url("/me/deactivate/"), {"confirm": "nope"}).status_code, 400)
        self.assertEqual(self.client.post(self.url("/me/deactivate/"), {"confirm": "DELETE"}).status_code, 204)
        user.refresh_from_db()
        self.assertFalse(user.is_active)
        self.assertEqual(self.client.get(self.url("/me/")).status_code, 401)


class GoogleAuthTests(BaseTestCase):
    """The ID-token *verification* call is Google's library; we patch only that network call
    and test our own handling of the verified claims."""

    def claims(self, **kw):
        d = {"iss": "https://accounts.google.com", "sub": "1234567890", "email": "g.user@gmail.com",
             "email_verified": True, "name": "G User"}
        d.update(kw)
        return d

    def test_new_google_user_then_choose_role(self):
        with mock.patch("google.oauth2.id_token.verify_oauth2_token", return_value=self.claims()) as v:
            r = self.client.post(self.url("/auth/google/"), {"credential": "header.payload.sig"})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(v.call_args.args[2], "test-client.apps.googleusercontent.com")  # audience checked
        self.assertTrue(r.json()["is_new"])
        self.assertIsNone(r.json()["user"]["role"] or None)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {r.json()['access']}")
        r = self.client.post(self.url("/me/role/"), {"full_name": "G User", "role": "student"})
        self.assertEqual(r.json()["role"], "student")
        self.assertEqual(self.client.post(self.url("/me/role/"), {"full_name": "x", "role": "company",
                                                                  "company_name": "X"}).status_code, 400)

    def test_links_existing_email_account(self):
        user = self.make_student(email="g.user@gmail.com")
        with mock.patch("google.oauth2.id_token.verify_oauth2_token", return_value=self.claims()):
            r = self.client.post(self.url("/auth/google/"), {"credential": "t"})
        self.assertEqual(r.json()["user"]["id"], str(user.id))
        user.refresh_from_db()
        self.assertEqual(user.google_sub, "1234567890")

    def test_rejects_invalid_or_unverified(self):
        with mock.patch("google.oauth2.id_token.verify_oauth2_token", side_effect=ValueError("bad signature")):
            self.assertEqual(self.client.post(self.url("/auth/google/"), {"credential": "t"}).status_code, 401)
        with mock.patch("google.oauth2.id_token.verify_oauth2_token",
                        return_value=self.claims(email_verified=False)):
            self.assertEqual(self.client.post(self.url("/auth/google/"), {"credential": "t"}).status_code, 401)
        with mock.patch("google.oauth2.id_token.verify_oauth2_token", return_value=self.claims(iss="evil")):
            self.assertEqual(self.client.post(self.url("/auth/google/"), {"credential": "t"}).status_code, 401)

    @override_settings(GOOGLE_OAUTH_CLIENT_ID="")
    def test_disabled_when_not_configured(self):
        self.assertEqual(self.client.post(self.url("/auth/google/"), {"credential": "t"}).status_code, 400)


class PhoneOTPTests(BaseTestCase):
    phone = "+919876543210"

    def test_signup_flow(self):
        r = self.client.post(self.url("/auth/otp/request/"), {"phone": "98765 43210"})
        self.assertEqual(r.status_code, 200, r.content)
        phone, code = SENT_SMS[0]
        self.assertEqual(phone, self.phone)
        self.assertNotIn(code, PhoneOTP.objects.get(phone=phone).code_hash)
        r = self.client.post(self.url("/auth/otp/verify/"), {"phone": self.phone, "code": code})
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["is_new"])
        self.assertTrue(User.objects.get(phone=self.phone).phone_verified)
        # code is single-use
        r = self.client.post(self.url("/auth/otp/verify/"), {"phone": self.phone, "code": code})
        self.assertEqual(r.status_code, 400)

    def test_attempt_limit_and_cooldown(self):
        from accounts.api import OTPThrottle

        patcher = mock.patch.object(OTPThrottle, "get_rate", return_value="100/min")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.client.post(self.url("/auth/otp/request/"), {"phone": self.phone})
        r = self.client.post(self.url("/auth/otp/request/"), {"phone": self.phone})
        self.assertIn("wait", str(r.json()["phone"]))
        code = SENT_SMS[0][1]
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            self.client.post(self.url("/auth/otp/verify/"), {"phone": self.phone, "code": wrong})
        r = self.client.post(self.url("/auth/otp/verify/"), {"phone": self.phone, "code": code})
        self.assertEqual(r.status_code, 400)
        self.assertFalse(User.objects.filter(phone=self.phone).exists())

    def test_link_phone_to_account(self):
        user = self.make_student()
        self.login(user)
        self.client.post(self.url("/me/phone/request/"), {"phone": self.phone})
        r = self.client.post(self.url("/me/phone/verify/"), {"phone": self.phone, "code": SENT_SMS[0][1]})
        self.assertEqual(r.json()["phone"], self.phone)

    def test_console_backend_refuses_production(self):
        from django.core.exceptions import ImproperlyConfigured

        from accounts.sms import ConsoleSMSBackend

        with override_settings(DEBUG=False):
            with self.assertRaises(ImproperlyConfigured):
                ConsoleSMSBackend()


class SecurityTests(BaseTestCase):
    def test_role_permissions(self):
        self.login(self.make_student())
        self.assertEqual(self.client.get(self.url("/company/dashboard/")).status_code, 403)
        self.assertEqual(self.client.get(self.url("/admin/stats/")).status_code, 403)
        self.login(self.make_company())
        self.assertEqual(self.client.get(self.url("/student/dashboard/")).status_code, 403)
        self.logout()
        self.assertEqual(self.client.get(self.url("/student/dashboard/")).status_code, 401)

    def test_api_headers_and_cors(self):
        r = self.client.get(self.url("/meta/"), HTTP_ORIGIN="https://app.example.com")
        self.assertEqual(r["Access-Control-Allow-Origin"], "https://app.example.com")
        self.assertEqual(r["Access-Control-Allow-Credentials"], "true")
        r = self.client.get(self.url("/meta/"), HTTP_ORIGIN="https://evil.example")
        self.assertNotIn("Access-Control-Allow-Origin", r)
        r = self.client.get(self.url("/me/"))
        self.assertEqual(r["Cache-Control"], "private, no-store")
        self.assertEqual(r["X-Content-Type-Options"], "nosniff")

    def test_auth_throttle(self):
        from accounts.api import AuthThrottle

        with mock.patch.object(AuthThrottle, "get_rate", return_value="3/min"):
            codes = [self.client.post(self.url("/auth/login/"), {"email": "a@b.co", "password": "x"}).status_code
                     for _ in range(5)]
        self.assertEqual(codes[:3], [401, 401, 401])
        self.assertEqual(codes[-1], 429)


class LockoutTests(BaseTestCase):
    @override_settings(AXES_ENABLED=True, AXES_FAILURE_LIMIT=3)
    def test_lockout_after_failed_logins(self):
        from accounts.api import AuthThrottle
        from core.models import AuditLog

        user = self.make_student()
        with mock.patch.object(AuthThrottle, "get_rate", return_value="100/min"):
            for _ in range(3):
                r = self.client.post(self.url("/auth/login/"), {"email": user.email, "password": "wrong-pass-1"})
            r = self.client.post(self.url("/auth/login/"), {"email": user.email, "password": self.password})
        self.assertEqual(r.status_code, 429)
        self.assertGreaterEqual(AuditLog.objects.filter(action="auth.login_failed").count(), 3)


class BootstrapCommandTests(BaseTestCase):
    def test_creates_admin_once_from_env(self):
        import os
        from io import StringIO
        from unittest import mock

        from django.core.management import call_command

        env = {"ADMIN_EMAIL": "Owner@InternConnect.in", "ADMIN_PASSWORD": "Str0ng-Admin-Pass!"}
        with mock.patch.dict(os.environ, env):
            out = StringIO()
            call_command("bootstrap", stdout=out)
            self.assertIn("created admin", out.getvalue())
            out = StringIO()
            call_command("bootstrap", stdout=out)
            self.assertIn("already exists", out.getvalue())
        u = User.objects.get(email="owner@internconnect.in")
        self.assertTrue(u.is_superuser and u.check_password("Str0ng-Admin-Pass!"))
        with mock.patch.dict(os.environ, {"ADMIN_EMAIL": "x@y.in", "ADMIN_PASSWORD": "123"}):
            err = StringIO()
            call_command("bootstrap", stdout=StringIO(), stderr=err)
            self.assertIn("too weak", err.getvalue())
        self.assertFalse(User.objects.filter(email="x@y.in").exists())


class PingTests(BaseTestCase):
    def test_ping_never_queries_the_database(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as q:
            r = self.client.get("/api/v1/ping/", HTTP_HOST="internconnect-api.onrender.com")
        self.assertEqual((r.status_code, r.json()), (200, {"status": "ok"}))
        self.assertEqual(len(q), 0)
