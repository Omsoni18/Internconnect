import io

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image

from companies.models import CompanyPhoto

from .helpers import BaseTestCase


def jpeg_with_gps(name="office.jpg", size=(3000, 1500)):
    img = Image.new("RGB", size, (20, 60, 120))
    exif = Image.Exif()
    exif[0x8825] = {2: (12.0, 58.0, 0.0)}  # GPSInfo -> must be stripped
    buf = io.BytesIO()
    img.save(buf, "JPEG", exif=exif)
    return SimpleUploadedFile(name, buf.getvalue(), content_type="image/jpeg")


class GalleryTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.company = self.make_company()
        self.login(self.company)

    def test_upload_strips_metadata_resizes_and_lists_publicly(self):
        r = self.client.post(self.url("/company/photos/"), {"images": [jpeg_with_gps(), jpeg_with_gps("b.jpg")],
                                                           "kind": "workplace"}, format="multipart")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(len(r.json()["results"]), 2)
        p = CompanyPhoto.objects.first()
        with p.image.open("rb") as fh:
            img = Image.open(fh)
            self.assertEqual(max(img.size), 2000)
            self.assertNotIn(0x8825, img.getexif())
        pid = r.json()["results"][0]["id"]
        self.assertEqual(self.client.patch(self.url(f"/company/photos/{pid}/"), {"caption": "Our Pune floor"}, format="json").json()["caption"], "Our Pune floor")
        self.logout()
        prof = self.client.get(self.url(f"/companies/{self.company.company_profile.slug}/")).json()
        self.assertEqual([x["caption"] for x in prof["photos"]][0], "Our Pune floor")

    def test_rejects_non_images_and_other_companies(self):
        fake = SimpleUploadedFile("x.jpg", b"not an image", content_type="image/jpeg")
        self.assertEqual(self.client.post(self.url("/company/photos/"), {"images": [fake]}, format="multipart").status_code, 400)
        self.assertEqual(CompanyPhoto.objects.count(), 0)
        pid = self.client.post(self.url("/company/photos/"), {"images": [jpeg_with_gps()]}, format="multipart").json()["results"][0]["id"]
        self.login(self.make_company("hr@other.in", "Other"))
        self.assertEqual(self.client.delete(self.url(f"/company/photos/{pid}/")).status_code, 404)

    def test_cover_image(self):
        r = self.client.post(self.url("/company/profile/cover/"), {"image": jpeg_with_gps()}, format="multipart")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertTrue(r.json()["cover_image"].endswith(".jpg"))
        r = self.client.delete(self.url("/company/profile/cover/"))
        self.assertIsNone(r.json()["cover_image"])
