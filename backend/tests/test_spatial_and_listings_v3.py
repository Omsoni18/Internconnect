"""PostGIS geographic search, listing lifecycle (pause/resume), multi-office roles and screening questions."""
from datetime import timedelta

from django.utils import timezone

from companies.models import CompanyBranch, CompanyPlace
from internships.models import Internship

from .helpers import BaseTestCase

# Mumbai, Bandra (~11 km north of the default Mumbai city centre seed) and Pune (~120 km away).
BANDRA = (19.0596, 72.8295)
MUMBAI_FORT = (18.9322, 72.8351)


class SpatialSearchTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.near = self.make_company(email="near@a.in", name="Fort Labs")
        cp = self.near.company_profile
        cp.city, cp.latitude, cp.longitude = self.mumbai, MUMBAI_FORT[0], MUMBAI_FORT[1]
        cp.save()
        self.far = self.make_company(email="far@b.in", name="Pune Works")
        cp = self.far.company_profile
        cp.city = self.pune  # no pin: located at the city centre
        cp.save()
        # The Pune company also has a Bandra office -> it is "near" Bandra through its branch.
        self.bandra_branch = CompanyBranch.objects.create(company=cp, name="Bandra office", address="Linking Rd",
                                                          city=self.mumbai, latitude=BANDRA[0], longitude=BANDRA[1])

    def test_radius_and_nearest_first_use_hq_and_branches(self):
        r = self.client.get(self.url(f"/companies/map/?near={BANDRA[0]},{BANDRA[1]}&radius_km=5"))
        self.assertEqual(r.status_code, 200)
        names = [c["name"] for c in r.json()["results"]]
        self.assertEqual(names, ["Pune Works"])  # only via its Bandra branch
        self.assertLess(r.json()["results"][0]["distance_km"], 0.1)
        r = self.client.get(self.url(f"/companies/map/?near={BANDRA[0]},{BANDRA[1]}&radius_km=25"))
        self.assertEqual([c["name"] for c in r.json()["results"]], ["Pune Works", "Fort Labs"])
        fort = r.json()["results"][1]
        self.assertTrue(13 < fort["distance_km"] < 16, fort["distance_km"])

    def test_bbox_viewport_and_validation(self):
        r = self.client.get(self.url("/companies/map/?bbox=73.7,18.4,74.0,18.7"))  # around Pune
        self.assertEqual([c["name"] for c in r.json()["results"]], ["Pune Works"])
        self.assertEqual(self.client.get(self.url("/companies/map/?near=51.5,-0.1")).status_code, 400)
        self.assertEqual(self.client.get(self.url("/companies/map/?near=19,72.8&radius_km=900")).status_code, 400)

    def test_osm_places_radius(self):
        CompanyPlace.objects.create(osm_type="node", osm_id=1, name="Bandra CA Firm", latitude=BANDRA[0] + 0.01,
                                    longitude=BANDRA[1])
        CompanyPlace.objects.create(osm_type="node", osm_id=2, name="Far Firm", latitude=18.52, longitude=73.85)
        r = self.client.get(self.url(f"/places/map/?near={BANDRA[0]},{BANDRA[1]}&radius_km=5"))
        self.assertEqual([p["name"] for p in r.json()["results"]], ["Bandra CA Firm"])
        self.assertAlmostEqual(r.json()["results"][0]["distance_km"], 1.11, delta=0.05)
        self.assertEqual(self.client.get(self.url("/places/map/")).status_code, 400)

    def test_nearby_listings_measure_to_office(self):
        self.make_internship(self.near, title="Fort role")
        self.make_internship(self.far, title="Bandra role", branch=self.bandra_branch, city=self.mumbai)
        self.make_internship(self.far, title="Pune role", city=self.pune)
        self.make_internship(self.far, title="Remote role", city=None, work_mode="remote")
        r = self.client.get(self.url(f"/internships/?near_point={BANDRA[0]},{BANDRA[1]}&distance=25&sort=distance"))
        self.assertEqual(r.status_code, 200)
        rows = r.json()["results"]
        self.assertEqual([x["title"] for x in rows], ["Bandra role", "Fort role"])
        self.assertEqual(r.json()["near"]["name"], "your location")
        self.assertEqual(self.client.get(self.url("/internships/?near_point=0,0")).status_code, 400)


class ListingLifecycleTests(BaseTestCase):
    def test_pause_resume_and_new_job_types(self):
        user = self.make_company()
        self.login(user)
        obj = self.make_internship(user, kind="job", salary_min=300000, salary_max=500000, duration_months=None,
                                   is_paid=True, stipend_min=0, stipend_max=0, internship_type="apprenticeship",
                                   department="Engineering")
        r = self.client.post(self.url(f"/company/internships/{obj.pk}/pause/"))
        self.assertEqual(r.json()["status"], "paused")
        self.assertFalse(Internship.objects.live().filter(pk=obj.pk).exists())
        self.assertEqual(self.client.post(self.url(f"/company/internships/{obj.pk}/pause/")).status_code, 400)
        r = self.client.post(self.url(f"/company/internships/{obj.pk}/resume/"))
        self.assertEqual(r.json()["status"], "published")
        self.logout()
        r = self.client.get(self.url("/internships/?kind=job&internship_type=apprenticeship"))
        self.assertEqual(r.json()["count"], 1)
        self.assertEqual(r.json()["results"][0]["department"], "Engineering")


class MultiOfficeAndQuestionsTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.company = self.make_company()
        cp = self.company.company_profile
        self.a = CompanyBranch.objects.create(company=cp, name="Andheri", address="A", city=self.mumbai,
                                              latitude=19.11, longitude=72.86)
        self.b = CompanyBranch.objects.create(company=cp, name="Pune office", address="B", city=self.pune,
                                              latitude=18.52, longitude=73.85)
        self.login(self.company)
        r = self.client.post(self.url("/company/internships/"), {
            "title": "Ops Intern", "category": self.cat_it.pk, "description": "Ops.", "work_mode": "onsite",
            "branch": str(self.a.pk), "locations": [str(self.b.pk)], "internship_type": "full_time", "is_paid": True,
            "stipend_min": 5000, "stipend_max": 8000, "duration_months": 2, "openings": 2, "qualification": "any",
            "experience": "fresher", "deadline": (timezone.localdate() + timedelta(days=10)).isoformat(),
            "questions": ["Why ops?", "  ", "Can you join in June?"], "working_hours": "Mon-Fri, 10-6",
            "show_recruiter": True, "publish": True}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.listing = r.json()
        cp.contact_name, cp.public_email = "Meera (HR)", "careers@acme.in"
        cp.save()
        self.student = self.make_student()
        self.resume = self.add_resume(self.student)
        self.login(self.student)

    def test_detail_shows_offices_questions_and_recruiter(self):
        d = self.client.get(self.url(f"/internships/{self.listing['id']}/")).json()
        self.assertEqual([o["name"] for o in d["offices"]], ["Andheri", "Pune office"])
        self.assertEqual(d["questions"], ["Why ops?", "Can you join in June?"])  # blanks dropped
        self.assertEqual(d["recruiter"], {"name": "Meera (HR)", "email": "careers@acme.in"})
        self.assertEqual(d["working_hours"], "Mon-Fri, 10-6")

    def test_apply_requires_office_choice_and_answers(self):
        base = {"internship": self.listing["id"], "resume": str(self.resume.pk)}
        r = self.client.post(self.url("/applications/"), base, format="json")
        self.assertIn("branch", r.json())
        r = self.client.post(self.url("/applications/"), {**base, "branch": str(self.b.pk), "answers": ["x"]}, format="json")
        self.assertIn("answers", r.json())
        r = self.client.post(self.url("/applications/"), {**base, "branch": str(self.b.pk),
                                                          "answers": ["I like logistics", "Yes"]}, format="json")
        self.assertEqual(r.status_code, 201, r.content)
        self.assertEqual(r.json()["branch_name"], "Pune office")
        self.assertEqual(r.json()["answers"][1], {"question": "Can you join in June?", "answer": "Yes"})
        # Duplicate application blocked; kind filter on the student's list.
        self.assertEqual(self.client.post(self.url("/applications/"), {**base, "branch": str(self.b.pk),
                                                                       "answers": ["a", "b"]}, format="json").status_code, 400)
        self.assertEqual(self.client.get(self.url("/applications/?kind=job")).json()["count"], 0)
        self.assertEqual(self.client.get(self.url("/applications/?kind=internship")).json()["count"], 1)
        # The company sees the chosen office and answers.
        self.login(self.company)
        rows = self.client.get(self.url("/company/applications/")).json()["results"]
        self.assertEqual((rows[0]["branch_name"], len(rows[0]["answers"])), ("Pune office", 2))

    def test_cannot_use_other_companys_office(self):
        other = self.make_company(email="o@o.in", name="Other")
        theirs = CompanyBranch.objects.create(company=other.company_profile, name="X", address="X", city=self.mumbai,
                                              latitude=19.0, longitude=72.8)
        self.login(self.company)
        r = self.client.patch(self.url(f"/company/internships/{self.listing['id']}/"), {"locations": [str(theirs.pk)]},
                              format="json")
        self.assertEqual(r.status_code, 400)


class TurnstileTests(BaseTestCase):
    def _fake(self, success):
        import io
        import json
        from unittest import mock
        return mock.patch("urllib.request.urlopen", return_value=io.BytesIO(json.dumps({"success": success}).encode()))

    def test_disabled_without_keys(self):
        r = self.client.post(self.url("/auth/register/"), {"email": "a@b.in", "password": "Str0ng-pass-word!",
                                                          "full_name": "A B", "role": "student"})
        self.assertEqual(r.status_code, 201, r.content)
        self.assertIsNone(self.client.get(self.url("/auth/config/")).json()["turnstile_site_key"])

    def test_signup_and_reset_need_valid_token(self):
        from django.test import override_settings
        body = {"email": "c@d.in", "password": "Str0ng-pass-word!", "full_name": "C D", "role": "student"}
        with override_settings(TURNSTILE_SECRET_KEY="s", TURNSTILE_SITE_KEY="site"):
            self.assertEqual(self.client.get(self.url("/auth/config/")).json()["turnstile_site_key"], "site")
            r = self.client.post(self.url("/auth/register/"), body)
            self.assertEqual((r.status_code, r.json()["code"]), (400, "turnstile_required"))
            with self._fake(False):
                self.assertEqual(self.client.post(self.url("/auth/register/"), {**body, "turnstile_token": "bad"}).status_code, 400)
            with self._fake(True) as m:
                self.assertEqual(self.client.post(self.url("/auth/register/"), {**body, "turnstile_token": "ok"}).status_code, 201)
            self.assertIn(b"secret=s", m.call_args[0][0].data)
            self.assertEqual(self.client.post(self.url("/auth/password/reset/"), {"email": "c@d.in"}).status_code, 400)

    def test_login_challenge_only_after_failures(self):
        from django.test import override_settings
        self.make_student(email="s@x.in")
        with override_settings(TURNSTILE_SECRET_KEY="s", TURNSTILE_SITE_KEY="site", AXES_ENABLED=True, AXES_FAILURE_LIMIT=5):
            for _ in range(2):
                self.assertEqual(self.client.post(self.url("/auth/login/"), {"email": "s@x.in", "password": "wrong"}).status_code, 401)
            r = self.client.post(self.url("/auth/login/"), {"email": "s@x.in", "password": self.password})
            self.assertEqual(r.json().get("code"), "turnstile_required")
            with self._fake(True):
                r = self.client.post(self.url("/auth/login/"), {"email": "s@x.in", "password": self.password, "turnstile_token": "t"})
            self.assertEqual(r.status_code, 200, r.content)


class AnalyticsTests(BaseTestCase):
    def test_company_analytics(self):
        company = self.make_company()
        obj = self.make_internship(company)
        student = self.make_student()
        resume = self.add_resume(student)
        self.login(student)
        self.client.post(self.url("/applications/"), {"internship": str(obj.pk), "resume": str(resume.pk)}, format="json")
        self.login(company)
        d = self.client.get(self.url("/company/analytics/")).json()
        self.assertEqual(d["reached"]["applied"], 1)
        self.assertEqual(d["listings"][0]["applications"], 1)
        self.assertEqual(len(d["weekly"]), 1)
        self.login(student)
        self.assertEqual(self.client.get(self.url("/company/analytics/")).status_code, 403)
