"""Map contributions (moderated suggestions) and review photos."""
import io
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image

from companies.models import CompanyPlace, MapContribution, Review
from notifications.models import Notification

from .helpers import BaseTestCase


def jpeg(name="office.jpg", size=(64, 48)):
    b = io.BytesIO()
    Image.new("RGB", size, (200, 120, 40)).save(b, "JPEG")
    return SimpleUploadedFile(name, b.getvalue(), content_type="image/jpeg")


class ContributionTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.company = self.make_company()
        self.slug = self.company.company_profile.slug
        self.place = CompanyPlace.objects.create(osm_type="node", osm_id=42, name="Infocity Tower", latitude="23.190000", longitude="72.630000")
        self.student = self.make_student()
        self.login(self.student)
        self.url_ = self.url("/map/contributions/")

    def post(self, **body):
        return self.client.post(self.url_, body, format="json")

    def test_each_kind_needs_its_details(self):
        self.assertEqual(self.post(kind="missing_company", name="Shree Infotech").status_code, 400)  # where?
        self.assertEqual(self.post(kind="missing_company", name="Shree Infotech", latitude="22.31", longitude="73.18",
                                   address="Alkapuri, Vadodara").status_code, 201)
        self.assertEqual(self.post(kind="branch", company=self.slug, latitude="18.52", longitude="73.85").status_code, 400)  # name
        self.assertEqual(self.post(kind="branch", company=self.slug, name="Pune office", latitude="18.52", longitude="73.85").status_code, 201)
        self.assertEqual(self.post(kind="incorrect", place=str(self.place.pk)).status_code, 400)  # what's wrong?
        self.assertEqual(self.post(kind="incorrect", place=str(self.place.pk), details="Closed in 2025").status_code, 201)
        self.assertEqual(self.post(kind="location", place=str(self.place.pk), latitude="51.5", longitude="-0.1").status_code, 400)
        self.assertEqual(self.post(kind="missing_company", name="Shree Infotech", latitude="22.31", longitude="73.18").status_code, 400)  # duplicate
        self.assertEqual([c["kind"] for c in self.client.get(self.url("/map/contributions/mine/")).json()["results"]],
                         ["incorrect", "branch", "missing_company"])

    def test_admin_approves_location_fix_and_contributor_is_notified(self):
        r = self.post(kind="location", place=str(self.place.pk), latitude="23.195000", longitude="72.635000", details="Pin is on the road")
        cid = r.json()["id"]
        self.place.refresh_from_db()
        self.assertEqual(str(self.place.latitude), "23.190000")  # nothing changes before review
        self.assertEqual(self.client.post(self.url(f"/admin/map-contributions/{cid}/decide/"), {"decision": "approve"}, format="json").status_code, 403)
        self.login(self.make_admin())
        rows = self.client.get(self.url("/admin/map-contributions/")).json()["results"]
        self.assertEqual((rows[0]["place_name"], rows[0]["current"]), ("Infocity Tower", {"lat": 23.19, "lng": 72.63}))
        self.assertEqual(self.client.post(self.url(f"/admin/map-contributions/{cid}/decide/"), {"decision": "reject"}, format="json").status_code, 400)
        self.assertEqual(self.client.post(self.url(f"/admin/map-contributions/{cid}/decide/"), {"decision": "approve"}, format="json").status_code, 200)
        self.place.refresh_from_db()
        self.assertEqual(str(self.place.latitude), "23.195000")
        self.assertEqual(MapContribution.objects.get(pk=cid).status, "approved")
        self.assertTrue(Notification.objects.filter(recipient=self.student, title__icontains="improving the map").exists())
        self.assertEqual(self.client.post(self.url(f"/admin/map-contributions/{cid}/decide/"), {"decision": "approve"}, format="json").status_code, 400)

    @override_settings(TURNSTILE_SITE_KEY="site", TURNSTILE_SECRET_KEY="secret")
    def test_bot_check_when_enabled(self):
        r = self.post(kind="incorrect", place=str(self.place.pk), details="Wrong phone number")
        self.assertEqual((r.status_code, r.json().get("code")), (400, "turnstile_required"))

    def test_sign_in_required(self):
        self.logout()
        self.assertIn(self.post(kind="incorrect", place=str(self.place.pk), details="x").status_code, (401, 403))


@override_settings(MEDIA_ROOT=tempfile.mkdtemp())
class ReviewPhotoTests(BaseTestCase):
    def test_author_adds_photos_others_cannot(self):
        company = self.make_company()
        student = self.make_student()
        review = Review.objects.create(company=company.company_profile, student=student.student_profile, rating=4,
                                       title="Good mentors", body="Weekly 1:1s and real work.")
        url = self.url(f"/reviews/{review.pk}/photos/")
        self.login(self.make_student(email="other@example.com", name="Other Person"))
        self.assertEqual(self.client.post(url, {"image": jpeg()}, format="multipart").status_code, 404)
        self.login(student)
        bad = SimpleUploadedFile("x.jpg", b"not an image", content_type="image/jpeg")
        self.assertEqual(self.client.post(url, {"image": bad}, format="multipart").status_code, 400)
        ids = [self.client.post(url, {"image": jpeg()}, format="multipart").json()["id"] for _ in range(4)]
        self.assertEqual(self.client.post(url, {"image": jpeg()}, format="multipart").status_code, 400)  # max 4
        reviews = self.client.get(self.url(f"/companies/{company.company_profile.slug}/reviews/")).json()
        items = reviews["results"] if "results" in reviews else reviews["reviews"]["results"]
        self.assertEqual(len(items[0]["photos"]), 4)
        self.assertEqual(self.client.delete(self.url(f"/reviews/{review.pk}/photos/{ids[0]}/")).status_code, 204)
        self.assertEqual(review.photos.count(), 3)
