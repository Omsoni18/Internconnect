"""Shared test helpers. Only used by the test suite."""
import shutil
import tempfile
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework.test import APITestCase
from django.utils import timezone

from accounts.models import User
from accounts.roles import assign_role
from accounts.sms import BaseSMSBackend
from core.models import City
from internships.models import Category, Internship, Skill

SENT_SMS = []


class CaptureSMSBackend(BaseSMSBackend):
    """Test double: records the OTP instead of calling an SMS provider."""

    def send_otp(self, phone, code):
        SENT_SMS.append((phone, code))


MINIMAL_PDF = (
    b"%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n"
    b"3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 200]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF\n"
)


def pdf_upload(name="resume.pdf"):
    return SimpleUploadedFile(name, MINIMAL_PDF, content_type="application/pdf")


_TMP_PRIVATE = tempfile.mkdtemp(prefix="ic-private-")
_TMP_MEDIA = tempfile.mkdtemp(prefix="ic-media-")


@override_settings(
    SMS_BACKEND="tests.helpers.CaptureSMSBackend",
    PRIVATE_MEDIA_ROOT=_TMP_PRIVATE,
    MEDIA_ROOT=_TMP_MEDIA,
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    EMAIL_VERIFICATION="mandatory",
    FRONTEND_URL="https://app.example.com",
    FRONTEND_ORIGINS=["https://app.example.com"],
    CORS_ALLOWED_ORIGINS=["https://app.example.com"],
    AXES_ENABLED=False,
    GOOGLE_OAUTH_CLIENT_ID="test-client.apps.googleusercontent.com",
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    },
)
class BaseTestCase(APITestCase):
    password = "Str0ng-pass-word!"

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(_TMP_PRIVATE, ignore_errors=True)
        shutil.rmtree(_TMP_MEDIA, ignore_errors=True)

    def setUp(self):
        SENT_SMS.clear()
        from django.core.cache import cache

        cache.clear()  # reset throttling counters between tests
        from core.storage import private_storage

        from django.utils.functional import empty

        private_storage._wrapped = empty  # re-create lazily with the overridden PRIVATE_MEDIA_ROOT
        self.mumbai = City.objects.get(name="Mumbai")
        self.pune = City.objects.get(name="Pune")
        self.delhi = City.objects.get(name="New Delhi")
        self.cat_it = Category.objects.get(slug="computer-science-it")
        self.cat_fin = Category.objects.get(slug="finance")

    # ------------------------------------------------------------------ factories
    def make_student(self, email="student@example.com", name="Asha Kumar"):
        user = User.objects.create_user(email=email, password=self.password, full_name=name, email_verified=True)
        assign_role(user, User.Role.STUDENT)
        return user

    def make_company(self, email="hr@acme.in", name="Acme Labs", verified=True):
        user = User.objects.create_user(email=email, password=self.password, full_name="HR Lead", email_verified=True)
        assign_role(user, User.Role.COMPANY, company_name=name)
        cp = user.company_profile
        cp.is_verified = verified
        cp.save()
        return user

    def make_admin(self, email="admin@internconnect.in"):
        return User.objects.create_superuser(email=email, password=self.password)

    def make_internship(self, company_user, **kw):
        defaults = dict(
            title="Data Analyst Intern",
            category=self.cat_it,
            description="Work with real datasets.",
            work_mode=Internship.WorkMode.ONSITE,
            city=self.mumbai,
            is_paid=True,
            stipend_min=10000,
            stipend_max=15000,
            duration_months=3,
            deadline=timezone.localdate() + timedelta(days=20),
            status=Internship.Status.PUBLISHED,
        )
        skills = kw.pop("skills", ["Python", "Excel"])
        defaults.update(kw)
        obj = Internship.objects.create(company=company_user.company_profile, **defaults)
        obj.skills.set(Skill.from_names(skills))
        obj.refresh_search_vector()
        return obj

    def add_resume(self, student_user):
        from students.models import Resume

        f = pdf_upload()
        r = Resume.objects.create(
            student=student_user.student_profile, title="CV", file=f, original_filename="cv.pdf",
            content_type="application/pdf", size=len(MINIMAL_PDF),
        )
        r.make_default()
        return r

    def login(self, user):
        """Authenticate the test client with a real JWT access token."""
        from rest_framework_simplejwt.tokens import RefreshToken

        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {RefreshToken.for_user(user).access_token}")

    def logout(self):
        self.client.credentials()

    API = "/api/v1"

    def url(self, path):
        return f"{self.API}{path}"
