from companies.models import Review

from .helpers import BaseTestCase


class CompanyMapTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.acme = self.make_company()
        cp = self.acme.company_profile
        cp.city = self.mumbai
        cp.address, cp.address_public = "Bandra Kurla Complex, Mumbai", True
        cp.latitude, cp.longitude = "19.066000", "72.868000"
        cp.save()
        self.make_internship(self.acme, title="Finance Intern", category=self.cat_fin)

        self.beta = self.make_company("hr@beta.in", "Beta Works")
        self.beta.company_profile.city = self.pune
        self.beta.company_profile.address = "Private street 1"
        self.beta.company_profile.save()

        hidden = self.make_company("hr@hidden.in", "Hidden Co", verified=False)
        hidden.company_profile.city = self.delhi
        hidden.company_profile.save()

    def test_lists_verified_companies_with_location_rating_and_jobs(self):
        student = self.make_student()
        Review.objects.create(company=self.acme.company_profile, student=student.student_profile, rating=4,
                              title="Good", body="Learned a lot")
        r = self.client.get(self.url("/companies/map/"))
        self.assertEqual(r.status_code, 200)
        self.assertIn("public", r["Cache-Control"])
        by_name = {c["name"]: c for c in r.json()["results"]}
        self.assertEqual(set(by_name), {"Acme Labs", "Beta Works"})  # unverified company hidden
        acme, beta = by_name["Acme Labs"], by_name["Beta Works"]
        self.assertEqual(acme["location"], {"lat": 19.066, "lng": 72.868, "precise": True})
        self.assertEqual(acme["open_count"], 1)
        self.assertEqual(acme["internships"][0]["title"], "Finance Intern")
        self.assertEqual((acme["average_rating"], acme["review_count"]), (4.0, 1))
        self.assertEqual(acme["address"], "Bandra Kurla Complex, Mumbai")
        # No pin -> city centre, flagged approximate; private address never leaks.
        self.assertFalse(beta["location"]["precise"])
        self.assertAlmostEqual(beta["location"]["lat"], float(self.pune.latitude))
        self.assertEqual(beta["address"], "")

    def test_filters(self):
        get = lambda q: {c["name"] for c in self.client.get(self.url(f"/companies/map/?{q}")).json()["results"]}
        self.assertEqual(get("hiring=1"), {"Acme Labs"})
        self.assertEqual(get("category=finance"), {"Acme Labs"})
        self.assertEqual(get("q=beta"), {"Beta Works"})
        self.assertEqual(get(f"city={self.pune.id}"), {"Beta Works"})

    def test_suspended_company_hidden(self):
        cp = self.beta.company_profile
        cp.is_suspended = True
        cp.save()
        names = {c["name"] for c in self.client.get(self.url("/companies/map/")).json()["results"]}
        self.assertNotIn("Beta Works", names)

    def test_public_profile_exposes_location_but_not_private_address(self):
        r = self.client.get(self.url(f"/companies/{self.beta.company_profile.slug}/")).json()
        self.assertEqual(r["address"], "")
        self.assertFalse(r["location"]["precise"])
        r = self.client.get(self.url(f"/companies/{self.acme.company_profile.slug}/")).json()
        self.assertEqual(r["address"], "Bandra Kurla Complex, Mumbai")
        self.assertTrue(r["location"]["precise"])
        self.assertNotIn("contact_phone", r)

    def test_company_sets_office_pin(self):
        self.login(self.beta)
        r = self.client.patch(self.url("/company/profile/"), {"latitude": "18.520400", "longitude": "73.856700",
                                                              "address_public": True}, format="json")
        self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(r.json()["latitude"], "18.520400")
        # Outside India and half-set pins are rejected.
        r = self.client.patch(self.url("/company/profile/"), {"latitude": "51.5", "longitude": "-0.12"}, format="json")
        self.assertEqual(r.status_code, 400)
        self.assertIn("latitude", r.json()["errors"] if "errors" in r.json() else r.json())
        r = self.client.patch(self.url("/company/profile/"), {"latitude": None}, format="json")
        self.assertEqual(r.status_code, 400)
        r = self.client.patch(self.url("/company/profile/"), {"latitude": None, "longitude": None}, format="json")
        self.assertEqual(r.status_code, 200)
