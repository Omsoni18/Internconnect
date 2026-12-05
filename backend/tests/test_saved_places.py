"""Saved places: favourite companies, shareable lists with notes, saved routes, home/college."""
from .helpers import BaseTestCase


class SavedPlacesTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.company = self.make_company()
        self.slug = self.company.company_profile.slug
        self.job = self.make_internship(self.company)
        self.student = self.make_student()
        self.login(self.student)

    def test_favourite_companies(self):
        url = self.url("/student/favourites/")
        self.assertEqual(self.client.post(url, {"company": self.slug, "note": "Visit on Monday"}, format="json").status_code, 201)
        self.assertEqual(self.client.post(url, {"company": self.slug}, format="json").status_code, 200)  # no duplicate
        d = self.client.get(url).json()
        self.assertEqual((d["slugs"], d["results"][0]["note"]), ([self.slug], "Visit on Monday"))
        self.client.patch(self.url(f"/student/favourites/{self.slug}/"), {"note": "HR is Priya"}, format="json")
        self.assertEqual(self.client.get(url).json()["results"][0]["note"], "HR is Priya")
        self.assertEqual(self.client.delete(self.url(f"/student/favourites/{self.slug}/")).status_code, 204)
        self.assertEqual(self.client.get(url).json()["results"], [])
        hidden = self.make_company(email="hr@hidden.in", name="Hidden Co", verified=False)
        self.assertEqual(self.client.post(url, {"company": hidden.company_profile.slug}, format="json").status_code, 404)

    def test_lists_items_notes_and_sharing(self):
        r = self.client.post(self.url("/student/lists/"), {"name": "Near college"}, format="json")
        self.assertEqual(r.status_code, 201)
        lid = r.json()["id"]
        self.assertEqual(self.client.post(self.url("/student/lists/"), {"name": "Near college"}, format="json").status_code, 400)
        items = self.url(f"/student/lists/{lid}/items/")
        self.assertEqual(self.client.post(items, {"kind": "company", "company": self.slug, "note": "Top pick"}, format="json").status_code, 201)
        self.assertEqual(self.client.post(items, {"kind": "opportunity", "opportunity": self.job.slug}, format="json").status_code, 201)
        self.assertEqual(self.client.post(items, {"kind": "place", "label": "MSU library", "lat": 22.31, "lng": 73.18}, format="json").status_code, 201)
        self.assertEqual(self.client.post(items, {"kind": "place", "label": "London", "lat": 51.5, "lng": -0.1}, format="json").status_code, 400)
        self.assertEqual(self.client.post(items, {"kind": "company", "company": self.slug}, format="json").status_code, 200)  # duplicate
        detail = self.client.get(self.url(f"/student/lists/{lid}/")).json()
        self.assertEqual([i["kind"] for i in detail["items"]], ["place", "opportunity", "company"])
        self.assertFalse(detail["shared"])

        # Share read-only by link; the job is paused later and drops out of the shared view.
        token = self.client.patch(self.url(f"/student/lists/{lid}/"), {"share": True}, format="json").json()["share_token"]
        self.assertTrue(token)
        self.logout()
        shared = self.client.get(self.url(f"/lists/shared/{token}/")).json()
        self.assertEqual((shared["name"], shared["owner"]), ("Near college", "Asha"))
        self.assertNotIn("share_token", shared)
        self.assertEqual(len(shared["items"]), 3)
        self.job.status = "paused"
        self.job.save()
        self.assertEqual(len(self.client.get(self.url(f"/lists/shared/{token}/")).json()["items"]), 2)
        # Other students can't see or change it.
        self.login(self.make_student(email="b@example.com", name="Bina Shah"))
        self.assertEqual(self.client.get(self.url(f"/student/lists/{lid}/")).status_code, 404)
        self.assertEqual(self.client.post(items, {"kind": "company", "company": self.slug}, format="json").status_code, 404)
        # Unsharing kills the link.
        self.login(self.student)
        self.client.patch(self.url(f"/student/lists/{lid}/"), {"share": False}, format="json")
        self.assertEqual(self.client.get(self.url(f"/lists/shared/{token}/")).status_code, 404)

    def test_saved_routes(self):
        url = self.url("/student/routes/")
        body = {"name": "Home to Acme", "from_label": "Home", "from_lat": 22.3, "from_lng": 73.18,
                "to_label": "Acme Labs", "to_lat": 19.07, "to_lng": 72.87, "mode": "car", "target": f"company={self.slug}"}
        r = self.client.post(url, body, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(self.client.post(url, {**body, "to_lat": 51.5, "to_lng": -0.1}, format="json").status_code, 400)
        self.assertEqual([x["name"] for x in self.client.get(url).json()["results"]], ["Home to Acme"])
        self.assertEqual(self.client.delete(self.url(f"/student/routes/{r.json()['id']}/")).status_code, 204)

    def test_home_and_college_on_profile(self):
        url = self.url("/student/profile/")
        r = self.client.patch(url, {"home_label": "Alkapuri", "home_lat": "22.3100", "home_lng": "73.1700"}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["home_label"], "Alkapuri")
        self.assertEqual(self.client.patch(url, {"college_lat": "22.3"}, format="json").status_code, 400)  # needs both
        self.assertEqual(self.client.patch(url, {"college_lat": "51.5", "college_lng": "-0.1"}, format="json").status_code, 400)
        r = self.client.patch(url, {"home_lat": None, "home_lng": None}, format="json")
        self.assertEqual((r.json()["home_lat"], r.json()["home_label"]), (None, ""))

    def test_only_students(self):
        self.login(self.company)
        self.assertEqual(self.client.get(self.url("/student/lists/")).status_code, 403)
        self.logout()
        self.assertIn(self.client.get(self.url("/student/favourites/")).status_code, (401, 403))
