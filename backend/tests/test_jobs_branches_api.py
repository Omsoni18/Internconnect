from datetime import timedelta

from django.utils import timezone

from internships.models import Internship

from .helpers import BaseTestCase


def job_payload(**kw):
    d = {"kind": "job", "title": "Junior Data Analyst", "category": None, "description": "Full-time role.",
         "work_mode": "onsite", "internship_type": "full_time", "salary_min": 400000, "salary_max": 600000,
         "experience": "fresher", "deadline": str(timezone.localdate() + timedelta(days=30)), "skills": ["SQL"],
         "publish": True}
    d.update(kw)
    return d


class JobsAndBranchesTests(BaseTestCase):
    def setUp(self):
        super().setUp()
        self.company = self.make_company()
        self.login(self.company)

    def branch(self, **kw):
        d = {"name": "Andheri office", "address": "Andheri East", "city": self.mumbai.id,
             "latitude": "19.115000", "longitude": "72.870000"}
        d.update(kw)
        return self.client.post(self.url("/company/branches/"), d, format="json")

    def test_branch_crud_and_validation(self):
        r = self.branch()
        self.assertEqual(r.status_code, 201, r.content)
        bid = r.json()["id"]
        self.assertEqual(self.branch().status_code, 400)  # duplicate name
        self.assertEqual(self.branch(name="London", latitude="51.5", longitude="-0.1").status_code, 400)
        self.assertEqual(len(self.client.get(self.url("/company/branches/")).json()["results"]), 1)
        # Moving the office to another city needs a pin in that city (pins must be within 75 km).
        self.assertEqual(self.client.patch(self.url(f"/company/branches/{bid}/"), {"city": self.pune.id}, format="json").status_code, 400)
        self.assertEqual(self.branch(name="Mis-tapped", city=self.mumbai.id, latitude="22.87", longitude="71.43").status_code, 400)
        r = self.client.patch(self.url(f"/company/branches/{bid}/"), {"city": self.pune.id, "latitude": "18.52",
                                                                       "longitude": "73.86"}, format="json")
        self.assertEqual(r.json()["city"], self.pune.id)
        other = self.make_company("hr@other.in", "Other Co")
        self.login(other)
        self.assertEqual(self.client.delete(self.url(f"/company/branches/{bid}/")).status_code, 404)

    def test_post_job_at_branch_and_search_by_kind(self):
        bid = self.branch().json()["id"]
        r = self.client.post(self.url("/company/internships/"), job_payload(category=self.cat_it.id, branch=bid), format="json")
        self.assertEqual(r.status_code, 201, r.content)
        job = r.json()
        self.assertEqual((job["kind"], job["status"], job["stipend"], job["branch_name"]),
                         ("job", "published", "₹4 - 6 LPA", "Andheri office"))
        self.assertIsNone(job["duration_months"])
        self.assertEqual(job["city"]["id"], self.mumbai.id)  # city taken from the office
        self.make_internship(self.company, title="Marketing Intern", category=self.cat_fin)
        names = lambda q: [i["title"] for i in self.client.get(self.url(f"/internships/?{q}")).json()["results"]]
        self.assertEqual(names("kind=job"), ["Junior Data Analyst"])
        self.assertEqual(names("kind=internship"), ["Marketing Intern"])
        self.assertEqual(names("kind=job&salary_min=800000"), [])
        self.assertEqual(len(self.client.get(self.url("/company/internships/?kind=job")).json()["results"]), 1)

    def test_job_validation(self):
        r = self.client.post(self.url("/company/internships/"), job_payload(category=self.cat_it.id, city=self.mumbai.id, salary_max=0), format="json")
        self.assertEqual(r.status_code, 400)
        other = self.make_company("hr@x.in", "X Co")
        self.login(other)
        foreign = self.client.post(self.url("/company/branches/"), {"name": "X", "address": "a", "city": self.pune.id,
                                   "latitude": "18.5", "longitude": "73.8"}, format="json").json()["id"]
        self.login(self.company)
        r = self.client.post(self.url("/company/internships/"), job_payload(category=self.cat_it.id, branch=foreign), format="json")
        self.assertEqual(r.status_code, 400)
        # Internships still need a duration; kind can't change after creation.
        r = self.client.post(self.url("/company/internships/"), job_payload(kind="internship", category=self.cat_it.id, city=self.mumbai.id,
                                                                            is_paid=True, stipend_max=5000), format="json")
        self.assertEqual(r.status_code, 400)
        jid = self.client.post(self.url("/company/internships/"), job_payload(category=self.cat_it.id, city=self.mumbai.id), format="json").json()["id"]
        self.assertEqual(self.client.patch(self.url(f"/company/internships/{jid}/"), {"kind": "internship"}, format="json").status_code, 400)

    def test_student_applies_to_job_and_company_tracks_by_kind(self):
        jid = self.client.post(self.url("/company/internships/"), job_payload(category=self.cat_it.id, city=self.mumbai.id), format="json").json()["id"]
        intern = self.make_internship(self.company)
        student = self.make_student()
        resume = self.add_resume(student)
        self.login(student)
        for lid in (jid, str(intern.id)):
            r = self.client.post(self.url("/applications/"), {"internship": lid, "resume": str(resume.id)}, format="json")
            self.assertEqual(r.status_code, 201, r.content)
        self.login(self.company)
        jobs = self.client.get(self.url("/company/applications/?kind=job")).json()["results"]
        self.assertEqual([a["internship"]["title"] for a in jobs], ["Junior Data Analyst"])
        stats = self.client.get(self.url("/company/dashboard/")).json()["stats"]
        self.assertEqual((stats["live_jobs"], stats["live_internships"], stats["job_applications"]), (1, 1, 1))

    def test_map_and_profile_show_jobs_and_branches(self):
        cp = self.company.company_profile
        cp.city = self.mumbai
        cp.save()
        self.branch()
        self.client.post(self.url("/company/internships/"), job_payload(category=self.cat_it.id, city=self.mumbai.id), format="json")
        self.make_internship(self.company)
        self.logout()
        c = self.client.get(self.url("/companies/map/")).json()["results"][0]
        self.assertEqual((c["open_count"], c["jobs_count"], c["internships_count"]), (2, 1, 1))
        self.assertEqual(c["branches"][0]["name"], "Andheri office")
        self.assertEqual({i["kind"] for i in c["internships"]}, {"job", "internship"})
        self.assertEqual(len(self.client.get(self.url("/companies/map/?kind=job")).json()["results"]), 1)
        prof = self.client.get(self.url(f"/companies/{cp.slug}/")).json()
        self.assertEqual({l["kind"] for l in prof["listings"]}, {"job", "internship"})
        self.assertEqual(len(prof["branches"]), 1)
