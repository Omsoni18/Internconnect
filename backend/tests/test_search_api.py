from datetime import timedelta

from django.utils import timezone

from internships.models import Internship

from .helpers import BaseTestCase


class SearchAPITests(BaseTestCase):
    def setUp(self):
        super().setUp()
        c1 = self.make_company()
        c2 = self.make_company(email="jobs@ledger.in", name="Ledger & Co")
        self.analyst = self.make_internship(c1, title="Data Analyst Intern", city=self.mumbai, stipend_max=15000)
        self.web = self.make_internship(c1, title="Web Developer Intern", city=self.pune, stipend_min=20000,
                                        stipend_max=25000, skills=["Django", "JavaScript"], duration_months=6)
        self.audit = self.make_internship(c2, title="Audit Assistant", category=self.cat_fin, city=self.delhi,
                                          is_paid=False, stipend_min=0, stipend_max=0, skills=["Tally", "GST"])
        self.remote = self.make_internship(c2, title="Content Writer", work_mode="remote", city=None,
                                           stipend_min=3000, stipend_max=5000, skills=["Content Writing"])
        self.draft = self.make_internship(c1, title="Draft Analyst", status=Internship.Status.DRAFT)
        self.expired = self.make_internship(c1, title="Old Analyst")
        Internship.objects.filter(pk=self.expired.pk).update(deadline=timezone.localdate() - timedelta(days=1))

    def ids(self, **params):
        r = self.client.get(self.url("/internships/"), params)
        self.assertEqual(r.status_code, 200, r.content)
        return [x["id"] for x in r.json()["results"]]

    def s(self, *objs):
        return {str(o.pk) for o in objs}

    def test_only_live(self):
        self.assertEqual(set(self.ids()), self.s(self.analyst, self.web, self.audit, self.remote))

    def test_text_and_skills(self):
        self.assertEqual(self.ids(q="analy"), [str(self.analyst.pk)])
        self.assertEqual(self.ids(q="djang"), [str(self.web.pk)])
        self.assertEqual(self.ids(skills="tally"), [str(self.audit.pk)])

    def test_filters(self):
        self.assertEqual(set(self.ids(paid="unpaid")), self.s(self.audit))
        self.assertEqual(set(self.ids(stipend_min="15000")), self.s(self.analyst, self.web))
        self.assertEqual(self.ids(work_mode="remote"), [str(self.remote.pk)])
        self.assertEqual(self.ids(location="Pune"), [str(self.web.pk)])
        self.assertEqual(self.ids(state="Delhi"), [str(self.audit.pk)])
        self.assertEqual(set(self.ids(duration="3")), self.s(self.analyst, self.audit, self.remote))
        self.assertEqual(set(self.ids(category="finance")), self.s(self.audit))

    def test_distance(self):
        self.assertEqual(set(self.ids(near=self.mumbai.pk, distance="250")), self.s(self.analyst, self.web))
        r = self.client.get(self.url("/internships/"), {"near": self.mumbai.pk, "sort": "distance"}).json()
        self.assertEqual(r["results"][0]["id"], str(self.analyst.pk))
        self.assertAlmostEqual(r["results"][1]["distance_km"], 120, delta=15)
        self.assertEqual(r["near"]["name"], "Mumbai")

    def test_sort_and_pagination(self):
        self.assertEqual(self.ids(sort="stipend")[0], str(self.web.pk))
        r = self.client.get(self.url("/internships/"), {"page_size": 2, "page": 99}).json()
        self.assertEqual(r["page"], 2)
        self.assertEqual(r["num_pages"], 2)

    def test_bad_filter_values(self):
        r = self.client.get(self.url("/internships/"), {"distance": "abc"})
        self.assertEqual(r.status_code, 400)

    def test_detail_and_views(self):
        r = self.client.get(self.url(f"/internships/{self.analyst.pk}/"))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["skills"], ["Excel", "Python"])
        self.assertEqual(self.client.get(self.url(f"/internships/{self.draft.pk}/")).status_code, 404)
        self.analyst.refresh_from_db()
        self.assertEqual(self.analyst.views_count, 1)

    def test_save_and_saved_list(self):
        student = self.make_student()
        self.login(student)
        r = self.client.post(self.url(f"/internships/{self.analyst.pk}/save/"))
        self.assertEqual(r.json(), {"saved": True})
        self.assertTrue(self.client.get(self.url("/internships/")).json()["results"])
        saved = self.client.get(self.url("/student/saved/")).json()
        self.assertEqual(saved["count"], 1)
        self.assertEqual(self.client.post(self.url(f"/internships/{self.analyst.pk}/save/")).json(), {"saved": False})

    def test_home_and_meta(self):
        home = self.client.get(self.url("/home/")).json()
        self.assertEqual(home["stats"]["internships"], 4)
        self.assertEqual(home["categories"][0]["name"], "Engineering")
        meta = self.client.get(self.url("/meta/")).json()
        self.assertEqual(len(meta["cities"]), 81)
        self.assertIn("Maharashtra", meta["states"])
